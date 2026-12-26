import logging
import os

import pytest

import pathlib_extensions.overwrite as testee
from pathlib_extensions.prepare import NotAFileError


def test_overwrite_policy_values_are_the_choices_in_declaration_order():
    """values() lists every policy's string value in declaration order."""
    assert testee.OverwritePolicy.values() == ('always', 'never', 'rename')


@pytest.mark.parametrize('policy', list(testee.OverwritePolicy))
def test_overwrite_policy_formats_as_its_value(policy):
    """A policy is a str that formats as its value, so it needs no `.value` in a command line or a message."""
    assert str(policy) == f'{policy}' == policy == policy.value
    assert testee.OverwritePolicy(str(policy)) is policy


@pytest.mark.parametrize('policy', list(testee.OverwritePolicy))
def test_overwrite_policy_resolve_accepts_str(policy, tmp_path):
    """Every policy accepts a str path and returns a Path."""
    path = tmp_path / 'hello.mp4'
    assert policy.resolve(str(path)) == path
    path.write_bytes(b'old')
    expected = {'always': path, 'never': None, 'rename': tmp_path / 'hello.1.mp4'}
    assert policy.resolve(str(path)) == expected[policy]


@pytest.mark.parametrize('ending', ['/', '/.', '/..'])
@pytest.mark.parametrize('policy', list(testee.OverwritePolicy))
def test_overwrite_policy_resolve_rejects_str_that_names_a_directory(policy, ending, tmp_path):
    """A string that ends like a directory never stands for the file of that name, which a Path would make of it."""
    (tmp_path / 'out').write_bytes(b'old')
    with pytest.raises(NotAFileError):
        policy.resolve(f'{tmp_path / "out"}{ending}')


@pytest.mark.parametrize('policy', list(testee.OverwritePolicy))
def test_overwrite_policy_resolve_returns_absent_path_silently(policy, tmp_path, package_logs):
    """Every policy writes to a path with nothing at it, without a log message or any filesystem change."""
    path = tmp_path / 'hello.mp4'
    assert policy.resolve(path) == path
    assert package_logs.record_tuples == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('via_symlink', [False, True], ids=['file', 'symlink'])
def test_overwrite_policy_resolve_always_overwrites_existing_file(via_symlink, tmp_path, package_logs):
    """ALWAYS returns the path of a file, or a symlink to one, and logs that it will overwrite it."""
    real = tmp_path / 'hello.mp4'
    real.write_bytes(b'old')
    path = real
    if via_symlink:
        path = tmp_path / 'link.mp4'
        path.symlink_to(real.name)
    assert testee.OverwritePolicy.ALWAYS.resolve(path) == path
    assert package_logs.record_tuples == [(testee.__name__, logging.INFO, f'Overwriting path: {path}')]
    assert real.read_bytes() == b'old'


@pytest.mark.parametrize('via_symlink', [False, True], ids=['file', 'symlink'])
def test_overwrite_policy_resolve_never_keeps_existing_file(via_symlink, tmp_path, package_logs):
    """NEVER returns None for a file, or a symlink to one, and logs that it will not overwrite."""
    real = tmp_path / 'hello.mp4'
    real.write_bytes(b'old')
    path = real
    if via_symlink:
        path = tmp_path / 'link.mp4'
        path.symlink_to(real.name)
    assert testee.OverwritePolicy.NEVER.resolve(path) is None
    assert package_logs.record_tuples == [(testee.__name__, logging.INFO, f'Not overwriting path: {path}')]
    assert real.read_bytes() == b'old'


@pytest.mark.parametrize('policy', [testee.OverwritePolicy.ALWAYS, testee.OverwritePolicy.NEVER])
def test_overwrite_policy_resolve_writes_through_dangling_symlink(policy, tmp_path, package_logs):
    """Under ALWAYS and NEVER a dangling symlink holds no file, so its path is returned without a log message."""
    path = tmp_path / 'hello.mp4'
    path.symlink_to('missing.mp4')
    assert policy.resolve(path) == path
    assert package_logs.record_tuples == []
    assert path.is_symlink() and not (tmp_path / 'missing.mp4').exists()


@pytest.mark.parametrize('policy', [testee.OverwritePolicy.ALWAYS, testee.OverwritePolicy.NEVER])
@pytest.mark.parametrize('entry', ['directory', 'directory-symlink', 'fifo'])
def test_overwrite_policy_resolve_rejects_existing_non_file(policy, entry, tmp_path, package_logs):
    """Under ALWAYS and NEVER a directory, symlink to one, or FIFO raises NotAFileError, untouched."""
    path = tmp_path / 'hello.mp4'
    if entry == 'directory':
        path.mkdir()
    elif entry == 'directory-symlink':
        (tmp_path / 'dir').mkdir()
        path.symlink_to('dir')
    else:
        if not hasattr(os, 'mkfifo'):
            pytest.skip('FIFOs need os.mkfifo')
        os.mkfifo(path)
    before = sorted(p.name for p in tmp_path.iterdir())
    with pytest.raises(NotAFileError):
        policy.resolve(path)
    assert package_logs.record_tuples == []
    assert sorted(p.name for p in tmp_path.iterdir()) == before


@pytest.mark.parametrize('policy', [testee.OverwritePolicy.ALWAYS, testee.OverwritePolicy.NEVER])
def test_overwrite_policy_resolve_raises_when_path_cannot_be_checked(policy, tmp_path, restrict):
    """An unsearchable directory raises PermissionError instead of being treated as no file."""
    directory = tmp_path / 'locked'
    directory.mkdir()
    restrict(directory, 0o600)
    with pytest.raises(PermissionError):
        policy.resolve(directory / 'hello.mp4')


@pytest.mark.parametrize('entry', ['file', 'directory', 'dangling-symlink'])
def test_overwrite_policy_resolve_rename_numbers_beside_any_existing_entry(entry, tmp_path, package_logs):
    """RENAME treats any entry as taken and returns the first free numbered path, logging so."""
    path = tmp_path / 'hello.mp4'
    if entry == 'file':
        path.write_bytes(b'old')
    elif entry == 'directory':
        path.mkdir()
    else:
        path.symlink_to('missing.mp4')
    (tmp_path / 'hello.1.mp4').write_bytes(b'one')
    before = sorted(p.name for p in tmp_path.iterdir())
    assert testee.OverwritePolicy.RENAME.resolve(path) == tmp_path / 'hello.2.mp4'
    assert package_logs.record_tuples == [(testee.__name__, logging.INFO, f'Not overwriting path: {path}, writing to: {tmp_path / "hello.2.mp4"}')]
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_overwrite_policy_resolve_rename_raises_when_every_attempt_is_taken(tmp_path):
    """RENAME raises FileExistsError when the path and its numbered variants are all taken."""
    for name in ['hello.mp4'] + [f'hello.{n}.mp4' for n in range(1, 10)]:
        (tmp_path / name).write_bytes(b'x')
    with pytest.raises(FileExistsError):
        testee.OverwritePolicy.RENAME.resolve(tmp_path / 'hello.mp4')


def test_overwrite_policy_resolve_rename_honours_max_length(tmp_path):
    """Under RENAME, max_length bounds the numbered name in bytes."""
    path = tmp_path / 'abcdef.mp4'
    path.write_bytes(b'old')
    assert testee.OverwritePolicy.RENAME.resolve(path, max_length=10) == tmp_path / 'abcd.1.mp4'


@pytest.mark.parametrize(('max_attempts', 'expected'), [(1, None), (2, 'hello.1.mp4')])
def test_overwrite_policy_resolve_rename_honours_max_attempts(max_attempts, expected, tmp_path):
    """Under RENAME, max_attempts bounds how many names are checked."""
    path = tmp_path / 'hello.mp4'
    path.write_bytes(b'old')
    if expected is None:
        with pytest.raises(FileExistsError):
            testee.OverwritePolicy.RENAME.resolve(path, max_attempts=max_attempts)
    else:
        assert testee.OverwritePolicy.RENAME.resolve(path, max_attempts=max_attempts) == tmp_path / expected


@pytest.mark.parametrize('policy', [testee.OverwritePolicy.ALWAYS, testee.OverwritePolicy.NEVER])
def test_overwrite_policy_resolve_ignores_rename_limits_for_other_policies(policy, tmp_path):
    """max_length and max_attempts only matter under RENAME."""
    path = tmp_path / 'hello.mp4'
    assert policy.resolve(path, max_length=1, max_attempts=1) == path
