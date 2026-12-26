import logging
import stat
from enum import StrEnum
from pathlib import Path

from pathlib_extensions.naming import get_first_available_path
from pathlib_extensions.prepare import NotAFileError, _get_mode, _to_file_path

__all__ = ['OverwritePolicy']

logger = logging.getLogger(__name__)


class OverwritePolicy(StrEnum):
    """
    How to treat an existing file at a destination, as selected by a user.

    Members are strings, and `str()` gives their value, so that `values()` can serve as
    command-line choices.

    Destinations are files: see `resolve` for symlinks and other kinds of existing entry.

    Attributes:
        ALWAYS: Always overwrite an existing file.
        NEVER: Never overwrite an existing file.
        RENAME: Never overwrite an existing file, but instead rename the new file.
    """

    ALWAYS = "always"
    NEVER = "never"
    RENAME = "rename"

    @classmethod
    def values(cls) -> tuple[str, ...]:
        """Return every policy's string value in declaration order."""
        return tuple(policy.value for policy in cls)

    def resolve(self, path: str | Path, max_length: int = 255, max_attempts: int = 10) -> Path | None:
        """
        Decide before any expensive work where, if anywhere, the file for `path` may be written.

        ALWAYS returns `path`. NEVER returns None when a file, or a symlink to one, exists at
        `path`, and `path` otherwise. Under both, a dangling symlink counts as no file, since
        the writer creates its target, while anything else that is not a file, such as a
        directory, raises before work is wasted on an output that cannot be written. RENAME
        returns `get_first_available_path(path, max_length, max_attempts)`: `path` itself when
        nothing at all exists there, otherwise its lowest free numbered variant, such as
        `hello.1.mp4`; any entry counts as taken.

        The answer is only a snapshot. Under NEVER and RENAME the writer should still create
        the file exclusively, in case a file appears at the returned path meanwhile.

        Args:
            path (str | Path): Destination of the planned write.
            max_length (int, optional): Under RENAME, the maximum number of bytes for a
                numbered name. Defaults to 255 for ext4.
            max_attempts (int, optional): Under RENAME, how many names to check in total,
                `path` included. Defaults to 10.

        Returns:
            Path | None: Where to write, or None when an existing file must be kept.

        Raises:
            NotAFileError: If `path` is one such as 'out/' or 'out/..', which can only name a directory.
                Under ALWAYS and NEVER also if something other than a file exists at `path`,
                following symlinks.
            FileExistsError: Under RENAME, if all `max_attempts` names are taken.
            ValueError: Under RENAME, if `max_attempts` is less than 1, or `path` is taken and
                no stem character fits beside a numbered suffix within `max_length` bytes.
            OSError: If `path`, or under RENAME a candidate, cannot be checked.
        """
        path = _to_file_path(path)
        if self is OverwritePolicy.RENAME:
            available = get_first_available_path(path, max_length, max_attempts)
            if available != path:
                logger.info('Not overwriting path: %s, writing to: %s', path, available)
            return available
        try:
            mode = _get_mode(path)
        except FileNotFoundError:
            return path
        if not stat.S_ISREG(mode):
            raise NotAFileError(path)
        if self is OverwritePolicy.ALWAYS:
            logger.info('Overwriting path: %s', path)
            return path
        logger.info('Not overwriting path: %s', path)
        return None
