import os
import stat
from pathlib import Path

__all__ = ['NotAFileError', 'SuffixError', 'prepare_input_dir', 'prepare_input_file', 'prepare_output_dir', 'prepare_output_file']


class NotAFileError(OSError):
    """Raised when expecting a file, but encountering a different type of path.

    This class serves as the logical counterpart of the built-in `NotADirectoryError`.
    """


class SuffixError(Exception):
    """Raised when the file suffix does not meet the expected criteria."""


def _names_directory(text: str) -> bool:
    """Return whether a path such as 'out/', 'out/.' or 'out/..' can only name a directory."""
    return os.path.basename(text) in ('', '.', '..')


def _to_file_path(p: str | Path) -> Path:
    """Convert the path of a file to a `Path`.

    `Path` drops the end of 'out/', so that a file at 'out' would be taken for it. It keeps the end of 'out/..',
    but a suffix or a number would turn that into the name of a file, such as '...txt'.

    Raises:
        NotAFileError: If `p` can only name a directory.
    """
    if _names_directory(os.fspath(p)):
        raise NotAFileError(p)
    return Path(p) if isinstance(p, str) else p


def _get_mode(p: Path) -> int:
    """Return the `st_mode` of a path, following symlinks.

    This uses `stat()`, because `exists()`, `is_dir()` and `is_file()` return False for a path that they
    cannot check: one below a regular file or in a symlink loop and, since Python 3.14, one behind an
    unsearchable directory. Such a path would then be reported as missing.

    Args:
        p (Path): The path to check.

    Returns:
        int: The file type and permission bits.

    Raises:
        FileNotFoundError: If nothing exists at the path. A dangling symlink counts as nothing.
        NotADirectoryError: If one of the ancestors of the path is not a directory.
        OSError: If the path cannot be checked.
    """
    try:
        return p.stat().st_mode
    except FileNotFoundError:
        # Windows reports a path below a regular file as missing, so look for that file.
        for ancestor in p.parents:
            try:
                mode = ancestor.stat().st_mode
            except FileNotFoundError:
                continue
            if not stat.S_ISDIR(mode):
                raise NotADirectoryError(p) from None
            break
        raise FileNotFoundError(p) from None


def prepare_input_dir(p: str | Path) -> Path:
    """Prepare the target directory path for reading.

    Args:
        p (str | Path): The target directory path.

    Returns:
        Path: The verified directory path.

    Raises:
        FileNotFoundError: If the target path does not exist.
        NotADirectoryError: If the target path or one of its ancestors exists but is not a directory.
        PermissionError: If the current user cannot reach the target path, or cannot list or search the
            target directory; search permission is needed to open its entries.
        OSError: If the target path cannot be checked for another reason, such as a symlink loop.
    """
    if isinstance(p, str):
        p = Path(p)
    if not stat.S_ISDIR(_get_mode(p)):
        raise NotADirectoryError(p)
    if not os.access(p, os.R_OK | os.X_OK):
        raise PermissionError(p)
    return p


def prepare_input_file(p: str | Path, check_suffix: str | None = None, with_suffix: str | None = None) -> Path:
    """Prepare the target file path for reading.

    Args:
        p (str | Path): The target file path.
        check_suffix (str | None, optional): Expected suffix for the file. Defaults to None.
        with_suffix (str | None, optional): Suffix that replaces the last suffix of the path, or is added if
            it has none, as `Path.with_suffix` does; '' removes the suffix. Defaults to None.

    Returns:
        Path: The verified file path.

    Raises:
        FileNotFoundError: If the target path does not exist.
        NotAFileError: If the target path exists but is not a file, or is a path such as 'in/' or 'in/..',
            which can only name a directory.
        SuffixError: If the file suffix does not meet the expected criteria.
        ValueError: If both `check_suffix` and `with_suffix` are specified.
        NotADirectoryError: If one of the ancestors of the target path is not a directory.
        PermissionError: If the current user cannot reach the target path, or has no read permission to
            the target file.
        OSError: If the target path cannot be checked for another reason, such as a symlink loop.
    """
    p = _to_file_path(p)
    if check_suffix is not None:
        if with_suffix is not None:
            raise ValueError('At most one of check_suffix and with_suffix can be specified')
        if p.suffix != check_suffix:
            raise SuffixError(check_suffix, p)
    if with_suffix is not None:
        p = p.with_suffix(with_suffix)
    if not stat.S_ISREG(_get_mode(p)):
        raise NotAFileError(p)
    if not os.access(p, os.R_OK):
        raise PermissionError(p)
    return p


def prepare_output_dir(p: str | Path, create: bool = True) -> Path:
    """Prepare the target directory path for writing.

    Args:
        p (str | Path): The target directory path.
        create (bool, optional): Whether to create the directory and its missing parents if it
            doesn't exist. Defaults to True.

    Returns:
        Path: The verified or created directory path.

    Raises:
        FileNotFoundError: If the target path does not exist and `create` is False.
        NotADirectoryError: If the target path or one of its ancestors exists but is not a directory.
        PermissionError: If the current user cannot reach the target path, or cannot create entries in
            the target directory (which needs both write and search permission).
        OSError: If the target path cannot be checked for another reason, such as a symlink loop.
    """
    if isinstance(p, str):
        p = Path(p)
    try:
        mode = _get_mode(p)
    except FileNotFoundError:
        if not create:
            raise
        p.mkdir(parents=True, exist_ok=True)
    else:
        if not stat.S_ISDIR(mode):
            raise NotADirectoryError(p)
    if not os.access(p, os.W_OK | os.X_OK):
        raise PermissionError(p)
    return p


def prepare_output_file(p: str | Path, check_suffix: str | None = None, with_suffix: str | None = None, create: bool = True) -> Path:
    """Prepare the target file path for writing.

    A dangling symlink counts as a missing file. A writer creates such a file at the target of the link,
    so the directory of that target is prepared instead of the directory of the link.

    Args:
        p (str | Path): The target file path.
        check_suffix (str | None, optional): Expected suffix for the file. Defaults to None.
        with_suffix (str | None, optional): Suffix that replaces the last suffix of the path, or is added if
            it has none, as `Path.with_suffix` does; '' removes the suffix. Defaults to None.
        create (bool, optional): Whether to create the parent directory and its missing parents if the
            target file doesn't exist. Defaults to True.

    Returns:
        Path: The verified or updated file path.

    Raises:
        FileNotFoundError: If neither the target file nor its parent directory exists and `create` is
            False.
        NotAFileError: If the target path exists but is not a file. Also if it is a path such as 'out/' or
            'out/..', which can only name a directory, or a dangling symlink to such a path.
        NotADirectoryError: If one of the ancestors of the target file is not a directory.
        ValueError: If both `check_suffix` and `with_suffix` are specified.
        SuffixError: If the file suffix does not meet the expected criteria.
        PermissionError: If the target file exists and the current user has no write permission to it,
            or if it does not exist and the user cannot create entries in its parent directory. An
            existing file is checked for in-place writing only: its directory may be read-only.
        OSError: If the target path cannot be checked for another reason, such as a symlink loop.
    """
    p = _to_file_path(p)
    if check_suffix is not None:
        if with_suffix is not None:
            raise ValueError('At most one of check_suffix and with_suffix can be specified')
        if p.suffix != check_suffix:
            raise SuffixError(check_suffix, p)
    if with_suffix is not None:
        p = p.with_suffix(with_suffix)
    try:
        mode = _get_mode(p)
    except FileNotFoundError:
        if p.is_symlink():
            # One link at a time, as the OS does. resolve() would drop a missing directory before a '..'.
            target = os.readlink(p)
            if _names_directory(target):
                raise NotAFileError(p)
            prepare_output_file(p.parent / target, create=create)
        else:
            prepare_output_dir(p.parent, create)
            # A directory that was missing before a '..' hid what follows. Now that it exists, check that entry.
            if os.path.lexists(p):
                prepare_output_file(p, create=create)
        return p
    if not stat.S_ISREG(mode):
        raise NotAFileError(p)
    if not os.access(p, os.W_OK):
        raise PermissionError(p)
    return p
