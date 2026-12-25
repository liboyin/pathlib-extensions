"""Tests of the package root, `pathlib_extensions/__init__.py`."""
import importlib
from importlib.resources import files
from typing import Any

import pathlib_extensions as testee

MODULES = ['naming', 'overwrite', 'prepare', 'publication', 'staging']


def import_module(name: str) -> Any:
    """Import a module of the package by its short name."""
    return importlib.import_module(f'pathlib_extensions.{name}')


def test_package_exports_exactly_what_its_modules_export():
    """The package's `__all__` holds each name of every module's `__all__` once, and binds it to the same object."""
    exported = {name: getattr(module, name) for module in map(import_module, MODULES) for name in module.__all__}
    assert sorted(testee.__all__) == sorted(exported)
    assert all(getattr(testee, name) is value for name, value in exported.items())


def test_star_import_binds_only_the_public_api():
    """A star import of the package binds the public names and no submodule."""
    namespace: dict[str, Any] = {}
    # Python allows a star import only at module level, so the statement runs in a namespace of its own.
    exec('from pathlib_extensions import *', namespace)  # noqa: S102
    assert set(namespace) - {'__builtins__'} == set(testee.__all__)
    assert not set(namespace) & set(MODULES)


def test_package_holds_a_type_marker():
    """The package holds `py.typed`, without which type checkers ignore the annotations of the installed package."""
    assert files(testee).joinpath('py.typed').is_file()
