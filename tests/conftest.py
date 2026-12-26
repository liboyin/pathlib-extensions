import logging
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest


@pytest.fixture
def package_logs(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    """Capture INFO and higher records from every pathlib_extensions logger, so silence checks cover all modules."""
    caplog.set_level(logging.INFO, logger='pathlib_extensions')
    return caplog


@pytest.fixture
def restrict() -> Iterator[Callable[[Path, int], None]]:
    """Change path modes for a test, and restore owner access before the cleanup; skip where modes are not enforced."""
    if os.name != 'posix' or os.geteuid() == 0:
        pytest.skip('POSIX permission bits are only enforced for non-root users')
    changed: list[Path] = []

    def apply(path: Path, mode: int) -> None:
        path.chmod(mode)
        changed.append(path)

    yield apply
    for path in reversed(changed):
        path.chmod(0o700)
