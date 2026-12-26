import contextlib
import errno
import logging
import os
import shutil
import stat
import uuid
from pathlib import Path
from types import TracebackType
from typing import Self

from pathlib_extensions.naming import get_numbered_path
from pathlib_extensions.overwrite import OverwritePolicy
from pathlib_extensions.prepare import (
    NotAFileError,
    _get_mode,
    _to_file_path,
    prepare_output_dir,
    prepare_output_file,
)

__all__ = ['StagedFile']

logger = logging.getLogger(__name__)

_ON_WINDOWS = os.name == 'nt'

_LINK_UNSUPPORTED = frozenset({errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP})
"""`os.link` errors that mean the filesystem offers no hard links, such as a macOS SMB mount."""


class StagedFile:
    """
    Context manager that stages a file beside its destination and publishes it on success.

    On entry the destination is resolved through symlinks and prepared for output, and
    a hidden directory is created beside the resolved target. The body writes the
    file at `path`, which is inside that directory and does not exist yet, so external tools
    can write to it by path and keep their own temporary files there. The file is named like
    the target unless `name` chooses another name, for tools that pick a format from the file
    name or expand templates in it.
    On a clean exit the file must be a regular file; it is then published to the target
    under `policy`, and the result is stored in `published`. If the
    body raises, nothing is published and the target is left untouched. The stage directory
    is removed on every exit. A process that is killed outright can leave it behind.

    A destination that the OS cannot follow is rejected on entry, even if it would resolve to a
    file. Examples are a symlink loop, and `missing/../file` without the directory `missing`.
    Missing parents of the resolved target can already exist then, because they are created first.

    NEVER and RENAME publish in one step that never replaces a file. On Windows, that step is a rename.
    Elsewhere it is a hard link, because a rename there replaces an existing file. A filesystem
    without hard links, such as a macOS SMB mount, refuses it. With `rename_fallback`, NEVER then checks
    that no file is at the target and renames the stage there. A file that appears between the check
    and the rename is replaced, so only callers that accept that race opt in.

    On Windows, ALWAYS raises PermissionError while another program has the target open. The work is then
    lost, because the stage is removed.

    RENAME tries the target's own name first, and then numbered names from 1 upwards without an upper
    bound, so that finished work is never dropped because many names are taken. Each numbered name is
    fitted in 255 bytes, the limit of ext4 and most other filesystems. Neither limit can be changed
    here: `max_length` and `max_attempts` of `OverwritePolicy.resolve` apply only to its own answer.

    Decide first with `OverwritePolicy.resolve`, so that no work is done when an existing
    file must be kept:

        target = policy.resolve(path)
        if target is not None:
            with StagedFile(target, policy) as staged:
                download(url, staged.path)
            print(staged.published)

    An instance can be entered only once.

    Attributes:
        policy (OverwritePolicy): How the file is published.
        target (Path): The resolved destination, set on entry.
        path (Path): Where the body writes the file, set on entry: inside the stage
            directory, named `name` if given and like the target otherwise.
        published (Path | None): Where the file was published, set on a clean exit: the
            target, or under RENAME a numbered name beside it; None under NEVER when a file
            appeared at the target meanwhile and was kept, and before publication.
    """

    target: Path
    path: Path

    def __init__(
        self, path: str | Path, policy: OverwritePolicy, *, name: str | None = None, rename_fallback: bool = False,
    ) -> None:
        """
        Remember the destination, policy and stage file name; nothing is touched until entry.

        Args:
            path (str | Path): Destination, normally returned by `OverwritePolicy.resolve`.
            policy (OverwritePolicy): How the file is published.
            name (str | None, optional): Name of the file at `path` inside the stage directory.
                It affects only staging: the file is still published to the target. Defaults
                to None, which names it like the target.
            rename_fallback (bool, optional): Under NEVER, when the filesystem refuses hard
                links, publish by a check followed by a rename instead of raising. A file that
                appears between the two is replaced. Other policies ignore it, and Windows does
                too, because it needs no hard links. Defaults to False, which raises when hard links
                are unsupported.

        Raises:
            NotAFileError: If `path` is one such as 'out/' or 'out/..', which can only name a directory.
            ValueError: If `name` is not a single plain path component: empty, `.` or `..`,
                or containing a path separator or NUL, or on Windows a colon, which names a drive or
                an alternate data stream.
        """
        if name is not None:
            separators = [sep for sep in (os.sep, os.altsep, ':' if _ON_WINDOWS else None) if sep]
            if name in ('', '.', '..') or '\0' in name or any(sep in name for sep in separators):
                raise ValueError(f'A stage file name must be a single path component: {name!r}')
        self.policy = policy
        self.published: Path | None = None
        self._destination = _to_file_path(path)
        self._name = name
        self._rename_fallback = rename_fallback
        self._mode: int | None = None
        self._stage_dir: Path | None = None
        self._entered = False

    def __enter__(self) -> Self:
        """
        Prepare the target and create the stage directory beside it.

        Returns:
            StagedFile: This instance, with `target` and `path` set.

        Raises:
            RuntimeError: If this instance was entered before.
            FileNotFoundError: If the OS cannot follow the destination, because a directory in front
                of a '..' is missing.
            NotAFileError: If the resolved target exists but is not a file.
            PermissionError: As raised by `_resolve_publication_target`.
            OSError: If the target cannot be checked, or the stage directory cannot be created.
        """
        if self._entered:
            raise RuntimeError('A StagedFile can be entered only once')
        self._entered = True
        self.target, self._mode = _resolve_publication_target(self._destination, self.policy)
        self._stage_dir = _make_stage_dir(self.target.parent)
        self.path = self._stage_dir / (self.target.name if self._name is None else self._name)
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        """
        Publish the staged file after a clean exit, then remove the stage directory.

        Exceptions from the body propagate unchanged; failing to remove the stage directory
        then is ignored so that it does not hide them. After a clean exit, a cleanup failure
        is raised, even though the file may already be published.

        Raises:
            FileNotFoundError: If the body left no file at `path`.
            NotAFileError: If the body left something other than a regular file at `path`.
            OSError: As raised by `_publish_staged_file`, or if the stage directory cannot be
                removed.
        """
        assert self._stage_dir is not None  # set by __enter__
        try:
            if exc_type is None:
                try:
                    mode = self.path.lstat().st_mode
                except FileNotFoundError:
                    raise FileNotFoundError(f'Nothing was staged at {self.path}') from None
                if not stat.S_ISREG(mode):
                    raise NotAFileError(self.path)
                self.published = _publish_staged_file(
                    self.path, self.target, self._mode, self.policy, rename_fallback=self._rename_fallback,
                )
        except BaseException:
            self._remove_stage_dir(ignore_errors=True)
            raise
        self._remove_stage_dir(ignore_errors=exc_type is not None)

    def _remove_stage_dir(self, *, ignore_errors: bool) -> None:
        """
        Remove the stage directory, with a stage file that was not published.

        Windows refuses to delete a read-only file, so the stage file is made writable there first. If the
        body made it a hard link of another file, it stays read-only, because all links share that attribute.
        """
        assert self._stage_dir is not None  # set by __enter__
        if _ON_WINDOWS:
            with contextlib.suppress(OSError):
                status = self.path.lstat()
                if stat.S_ISREG(status.st_mode) and status.st_nlink == 1:
                    self.path.chmod(stat.S_IREAD | stat.S_IWRITE)
        shutil.rmtree(self._stage_dir, ignore_errors=ignore_errors)


def _make_stage_dir(parent: Path) -> Path:
    """
    Create an empty stage directory with a unique name in `parent`, and return its path.

    Only the user can open it, except on Windows, where it inherits the access rules of `parent`. A
    published file keeps the rules that it inherited from the stage directory. `tempfile.mkdtemp` would
    therefore lock other users out of the published file, because on Windows it makes a private directory.
    """
    stage_dir = parent / f'.staging-{uuid.uuid4().hex}'
    stage_dir.mkdir(mode=0o777 if _ON_WINDOWS else 0o700)
    return stage_dir


def _resolve_publication_target(path: Path, policy: OverwritePolicy) -> tuple[Path, int | None]:
    """
    Resolve a prepared destination through symlinks and capture its permission bits.

    Call this before writing a stage, so that the stage can be created beside the real
    target and receive the target's existing mode when it is published. NEVER and RENAME
    never write over an existing file, so under them a file already at the target need not
    be writable and its mode is not captured: any published output is a new file and keeps
    the stage's own mode.

    Args:
        path (Path): Literal destination, normally returned by `OverwritePolicy.resolve`.
        policy (OverwritePolicy): The policy the stage will be published under.

    Returns:
        tuple[Path, int | None]: The resolved target, prepared for output with parents
        created as needed, and its existing permission bits, or None when no file exists
        there yet or `policy` is not ALWAYS.

    Raises:
        FileNotFoundError: If the OS cannot follow `path` to the target, because a directory in
            front of a '..' is missing.
        NotAFileError: If the resolved target exists but is not a file.
        PermissionError: If the resolved target exists, is not writable and `policy` is
            ALWAYS, or its directory cannot accept the new entries that staging and
            publication need.
        OSError: If the OS cannot follow `path` for another reason, such as a symlink loop.
    """
    keeping = policy is not OverwritePolicy.ALWAYS
    # Reject a symlink loop before anything is created. A missing path is checked again below.
    with contextlib.suppress(FileNotFoundError):
        _get_mode(path)
    target = path.resolve()
    # resolve() drops a loop or a missing directory in front of a '..', and also the end of a link such as 'file/'. The
    # OS does not, so `path` can lead nowhere although the target exists. The path as given is therefore checked too.
    if keeping and target.is_file():
        # A file that will be kept is only checked to be a file; its own write permission is irrelevant.
        _get_mode(path)
    else:
        prepare_output_file(target)
        prepare_output_file(path, create=False)
    # The stage is created beside the target and then linked or renamed over it, so the directory
    # must accept new entries even when an existing target is itself writable in place.
    prepare_output_dir(target.parent, create=False)
    if keeping:
        return target, None
    try:
        mode: int | None = stat.S_IMODE(target.stat().st_mode)
    except FileNotFoundError:
        mode = None
    return target, mode


def _publish_staged_file(
    stage: Path, target: Path, mode: int | None, policy: OverwritePolicy, *, rename_fallback: bool = False,
) -> Path | None:
    """
    Publish a completed stage file to its resolved target.

    The stage must be a completed regular file on the same filesystem as the target,
    normally a sibling created by the caller. Captured mode bits are applied to the stage
    first. NEVER publishes with `_create_if_absent`: if a file (or a symlink to one)
    appeared at the target meanwhile, it is kept, the stage is not published and None is
    returned; any other collision raises. RENAME uses the same function, but on any
    collision moves on to the next numbered name beside the target (see
    `get_numbered_path`), so nothing existing is touched and a name taken during the
    caller's work is still avoided. ALWAYS atomically replaces the target inode, so
    hardlinked aliases keep the old contents and ownership, ACLs and extended attributes
    may change. When hard links are needed but unsupported, NEVER raises unless `rename_fallback` is
    set; then it checks and renames, as `_rename_if_absent` describes. There is no fallback
    for RENAME, and no copying fallback, because copying could overwrite a competing file.
    Replacement consumes the stage pathname; callers
    remove any stage left behind. This protects against process interruption, not power
    loss: nothing is fsynced.

    Args:
        stage (Path): Completed, caller-owned stage beside the target.
        target (Path): Destination returned by `_resolve_publication_target`.
        mode (int | None): Permission bits to retain, or None to keep the stage's.
        policy (OverwritePolicy): The policy `target` was resolved under.
        rename_fallback (bool, optional): Under NEVER, fall back to a check and a rename when
            the filesystem refuses hard links. Defaults to False.

    Returns:
        Path | None: Where the stage was published: the target, or under RENAME a numbered
        name beside it when the target was taken; None when NEVER kept a competing file.

    Raises:
        ValueError: If a numbered name cannot be fitted in 255 bytes.
        FileExistsError: If create-if-absent under NEVER collides with something other than
            a file.
        OSError: If mode restoration, linking (including unsupported hard links) or
            replacement fails, or if the stage has another hard link and needs another mode.
    """
    if mode is not None:
        status = stage.stat()
        if status.st_nlink > 1 and stat.S_IMODE(status.st_mode) != mode:
            raise OSError(errno.EMLINK, "Another hard link of the staged file would get the target's mode too", str(stage))
        stage.chmod(mode)
    if policy is OverwritePolicy.ALWAYS:
        stage.replace(target)
        return target
    if policy is OverwritePolicy.NEVER:
        try:
            _create_if_absent(stage, target)
        except FileExistsError:
            if not target.is_file():
                raise
            return None
        except OSError as error:
            if not (rename_fallback and error.errno in _LINK_UNSUPPORTED):
                raise
            return _rename_if_absent(stage, target)
        return target
    return _publish_at_free_name(stage, target)


def _create_if_absent(stage: Path, target: Path) -> None:
    """
    Give the stage file the name `target` in one step that never replaces an entry.

    On Windows, a rename never replaces an entry. It also works on filesystems without hard links, such as
    FAT, and with a read-only stage file, whose second link Windows would refuse to delete. A POSIX rename
    replaces a file, so a hard link is used there, and the stage pathname stays.

    Raises:
        FileExistsError: If any entry is at the target, such as a directory or a dangling symlink.
        OSError: If the filesystem refuses the operation, such as an unsupported hard link.
    """
    if _ON_WINDOWS:
        stage.rename(target)
    else:
        os.link(stage, target)


def _publish_at_free_name(stage: Path, target: Path) -> Path:
    """
    Publish `stage` at `target`, or at its first free numbered name, and return that path.

    Any existing entry, whether a file, directory or dangling symlink, counts as taken and
    is left untouched.
    """
    candidate = target
    number = 0
    while True:
        try:
            _create_if_absent(stage, candidate)
        except FileExistsError:
            number += 1
            candidate = get_numbered_path(target, number)
        else:
            if number:
                logger.info('Renamed path: %s -> %s', target, candidate)
            return candidate


def _rename_if_absent(stage: Path, target: Path) -> Path | None:
    """
    Publish `stage` at `target` by a rename, unless an entry is already there; NEVER without hard links.

    No portable primitive renames without replacing: a plain rename replaces an existing file,
    and filesystems such as a macOS SMB mount refuse exclusive renames as well as hard links.
    The target is therefore checked first. A file that appears between the check and the rename
    is replaced; the caller accepted that by choosing `rename_fallback`. The outcomes otherwise
    match the hard-link path: a file, or a symlink to one, is kept and any other entry raises.

    Args:
        stage (Path): Completed, caller-owned stage beside the target.
        target (Path): Destination returned by `_resolve_publication_target`.

    Returns:
        Path | None: `target` when the stage was renamed there, or None when a file was kept.

    Raises:
        FileExistsError: If something other than a file, or a symlink to one, is at the target.
        OSError: If the check or the rename fails.
    """
    try:
        target.lstat()
    except FileNotFoundError:
        stage.rename(target)
        logger.info('Hard links are unsupported; published by rename after checking: %s', target)
        return target
    if not target.is_file():
        raise FileExistsError(errno.EEXIST, 'Something other than a file is at the target', str(target))
    return None
