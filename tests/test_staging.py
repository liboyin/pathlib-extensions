import contextlib
import errno
import logging
import os
import shutil
import stat
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

import pathlib_extensions.staging as testee
from pathlib_extensions.overwrite import OverwritePolicy
from pathlib_extensions.prepare import NotAFileError


def entries(directory: Path) -> list[str]:
    """List a directory's entry names, sorted, to detect leftovers."""
    return sorted(p.name for p in directory.iterdir())


def mode_of(path: Path) -> int:
    """Return a file's permission bits. Windows keeps only the write bit, so read a mode back after `chmod`."""
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture(params=['native', 'windows'])
def _create_if_absent_by(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run a test with the platform's own way to publish, and on POSIX also with the way that Windows uses."""
    if request.param == 'native':
        return
    if os.name == 'nt':
        pytest.skip('The native way is the Windows way')
    real_rename = Path.rename

    def rename(self: Path, target: Path) -> Path:
        if os.path.lexists(target):
            raise FileExistsError(errno.EEXIST, 'Cannot create a file when that file already exists', str(target))
        return real_rename(self, target)

    real_rmtree = shutil.rmtree

    def rmtree(path: Path, ignore_errors: bool = False) -> None:
        for entry in path.rglob('*'):
            if entry.is_file() and not mode_of(entry) & stat.S_IWRITE:
                if ignore_errors:
                    return
                raise PermissionError(errno.EACCES, 'Access is denied', str(entry))
        real_rmtree(path, ignore_errors=ignore_errors)

    monkeypatch.setattr(testee, '_ON_WINDOWS', True)
    monkeypatch.setattr(shutil, 'rmtree', rmtree)
    monkeypatch.setattr(Path, 'rename', rename)
    monkeypatch.setattr(os, 'link', lambda *_: pytest.fail('Windows publishes without a hard link'))


create_if_absent_both_ways = pytest.mark.usefixtures('_create_if_absent_by')
uses_hard_links = pytest.mark.skipif(os.name == 'nt', reason='Windows publishes by a rename, without a hard link')


@pytest.mark.parametrize('name', ['', '.', '..', 'a/b', '/video.mp4', 'video/', 'video\0.mp4'])
def test_staged_file_rejects_name_that_is_not_one_path_component(name, tmp_path):
    """An empty, `.` or `..` name, or one with a separator or NUL, raises ValueError before anything is created."""
    target = tmp_path / 'out' / 'hello.mp4'
    with pytest.raises(ValueError, match='single path component'):
        testee.StagedFile(target, OverwritePolicy.ALWAYS, name=name)
    assert entries(tmp_path) == []


def test_staged_file_rejects_name_containing_alternative_separator(monkeypatch, tmp_path):
    """Where the platform has an alternative separator, a name containing it is rejected too."""
    monkeypatch.setattr(testee.os, 'altsep', '\\')
    with pytest.raises(ValueError, match='single path component'):
        testee.StagedFile(tmp_path / 'hello.mp4', OverwritePolicy.ALWAYS, name='a\\b')
    assert entries(tmp_path) == []


def test_staged_file_rejects_name_containing_colon_on_windows(monkeypatch, tmp_path):
    """On Windows a colon names a drive or an alternate data stream, so it is rejected there only."""
    monkeypatch.setattr(testee, '_ON_WINDOWS', True)
    with pytest.raises(ValueError, match='single path component'):
        testee.StagedFile(tmp_path / 'hello.mp4', OverwritePolicy.ALWAYS, name='a:b')
    monkeypatch.setattr(testee, '_ON_WINDOWS', False)
    testee.StagedFile(tmp_path / 'hello.mp4', OverwritePolicy.ALWAYS, name='a:b')
    assert entries(tmp_path) == []


@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_accepts_str(policy, tmp_path):
    """A str destination is accepted under every policy."""
    target = tmp_path / 'hello.mp4'
    with testee.StagedFile(str(target), policy) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published == target
    assert target.read_bytes() == b'new'


@pytest.mark.parametrize('ending', ['/', '/.', '/..'])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_str_that_names_a_directory(policy, ending, tmp_path):
    """A string that ends like a directory never stands for the file of that name, which stays as it was."""
    out = tmp_path / 'out'
    out.write_bytes(b'old')
    with pytest.raises(NotAFileError):
        testee.StagedFile(f'{out}{ending}', policy)
    assert out.read_bytes() == b'old'
    assert entries(tmp_path) == ['out']


def test_staged_file_stages_a_fresh_path_named_like_the_target_beside_it(tmp_path):
    """The body gets a not-yet-existing path named like the target, in a hidden directory beside it."""
    target = tmp_path / 'hello.en.srt'
    with testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        assert staged.target == target
        assert staged.path.name == 'hello.en.srt'
        assert staged.path.parent.parent == tmp_path
        assert staged.path.parent.name.startswith('.staging-')
        assert not staged.path.exists()
        staged.path.write_text('new')
    assert target.read_text() == 'new'


@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_with_name_stages_under_that_name_and_publishes_to_target(policy, tmp_path, package_logs):
    """A named stage file sits in the stage directory under that name, is published to the target and leaves no stage behind."""
    target = tmp_path / 'Title [abc].mp4'
    unrelated = tmp_path / 'video.mp4'
    unrelated.write_bytes(b'unrelated')
    with testee.StagedFile(target, policy, name='video.mp4') as staged:
        assert staged.target == target
        assert staged.path.name == 'video.mp4'
        assert staged.path.parent.parent == tmp_path
        assert staged.path.parent.name.startswith('.staging-')
        assert not staged.path.exists()
        staged.path.write_bytes(b'new')
        (staged.path.parent / 'video.mp4.part').write_bytes(b'tool temp file')
    assert staged.published == target
    assert target.read_bytes() == b'new'
    assert unrelated.read_bytes() == b'unrelated'
    assert entries(tmp_path) == ['Title [abc].mp4', 'video.mp4']
    assert package_logs.record_tuples == []


def test_staged_file_with_name_always_replaces_symlinked_file_with_another_suffix(tmp_path):
    """A name taken from a symlink whose target has another suffix still replaces the real file, keeping its mode and the link."""
    real_dir = tmp_path / 'real'
    real_dir.mkdir()
    real = real_dir / 'audio.data'
    real.write_bytes(b'old')
    real.chmod(0o640)
    mode = mode_of(real)
    link = tmp_path / 'audio.wav'
    link.symlink_to(real)
    with testee.StagedFile(link, OverwritePolicy.ALWAYS, name=link.name) as staged:
        assert staged.target == real
        assert staged.path.name == 'audio.wav'
        assert staged.path.parent.parent == real_dir
        staged.path.write_bytes(b'new')
        assert real.read_bytes() == b'old'
    assert staged.published == real
    assert link.is_symlink() and link.read_bytes() == b'new'
    assert mode_of(real) == mode
    assert entries(real_dir) == ['audio.data']


def test_staged_file_with_name_never_keeps_file_that_appeared_at_target(tmp_path):
    """Under NEVER a named stage still checks the target, not its own name, and keeps a file that appeared there."""
    target = tmp_path / 'hello.mp4'
    with testee.StagedFile(target, OverwritePolicy.NEVER, name='video.mp4') as staged:
        staged.path.write_bytes(b'new')
        target.write_bytes(b'competitor')
    assert staged.published is None
    assert target.read_bytes() == b'competitor'
    assert entries(tmp_path) == ['hello.mp4']


@create_if_absent_both_ways
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_publishes_to_absent_target_and_cleans_up(policy, tmp_path, package_logs):
    """Every policy publishes to a free target and leaves no stage behind."""
    target = tmp_path / 'hello.mp4'
    with testee.StagedFile(target, policy) as staged:
        staged.path.write_bytes(b'new')
        (staged.path.parent / 'hello.mp4.part').write_bytes(b'tool temp file')
    assert staged.published == target
    assert target.read_bytes() == b'new'
    assert entries(tmp_path) == ['hello.mp4']
    assert package_logs.record_tuples == []


@pytest.mark.parametrize('mode', [0o640, 0o2640], ids=['plain', 'setgid'])
def test_staged_file_always_replaces_existing_file_keeping_its_mode(mode, tmp_path):
    """ALWAYS replaces an existing file atomically and keeps its permission bits, special bits included."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    target.chmod(mode)
    if os.name != 'nt':
        assert mode_of(target) == mode
    mode = mode_of(target)
    with testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
        assert target.read_bytes() == b'old'
    assert staged.published == target
    assert target.read_bytes() == b'new'
    assert mode_of(target) == mode
    assert entries(tmp_path) == ['hello.mp4']


@pytest.mark.parametrize('mode', [0o604, 0o444], ids=['plain', 'read-only'])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_publishes_new_file_with_the_mode_of_the_stage(policy, mode, tmp_path):
    """Without an old file, every policy keeps the mode that the body gave the file, and still removes the stage."""
    target = tmp_path / 'hello.mp4'
    with testee.StagedFile(target, policy) as staged:
        staged.path.write_bytes(b'new')
        staged.path.chmod(mode)
        mode = mode_of(staged.path)
    assert staged.published == target
    assert mode_of(target) == mode
    assert entries(tmp_path) == ['hello.mp4']


@pytest.mark.skipif(os.name != 'posix', reason='Only POSIX modes make the stage directory private')
def test_staged_file_stages_in_directory_that_only_the_user_can_open(tmp_path):
    """Other users cannot read unfinished work, whatever the umask allows."""
    with testee.StagedFile(tmp_path / 'hello.mp4', OverwritePolicy.ALWAYS) as staged:
        assert mode_of(staged.path.parent) == 0o700
        staged.path.write_bytes(b'new')


@pytest.mark.skipif(os.name != 'nt', reason='Only Windows files inherit access rules from their directory')
def test_staged_file_publishes_file_with_the_access_rules_of_its_directory(tmp_path):
    """On Windows a published file has the same access rules as a file that was created at the target."""
    def icacls(*args: str) -> str:
        return subprocess.run(['icacls', *args], cwd=tmp_path, capture_output=True, check=True, text=True).stdout

    # tmp_path is private. S-1-1-0 is the group of all users, and its rule passes on to new files and directories.
    icacls('.', '/grant', '*S-1-1-0:(OI)(CI)R')
    direct = tmp_path / 'a.mp4'
    direct.write_bytes(b'direct')
    target = tmp_path / 'b.mp4'
    with testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
    rules = icacls(direct.name).replace(direct.name, '')
    assert '(I)(R)' in rules
    assert icacls(target.name).replace(target.name, '') == rules


def test_staged_file_always_replaces_target_inode_leaving_hardlink_alias_old(tmp_path):
    """ALWAYS swaps in a new inode instead of writing the old one in place, so a hard-linked alias keeps the old bytes."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    alias = tmp_path / 'alias.mp4'
    os.link(target, alias)
    old_inode = target.stat().st_ino
    with testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published == target
    assert target.read_bytes() == b'new'
    assert target.stat().st_ino != old_inode
    assert alias.read_bytes() == b'old'
    assert alias.stat().st_ino == old_inode
    assert entries(tmp_path) == ['alias.mp4', 'hello.mp4']


def test_staged_file_always_through_symlink_replaces_real_file_and_keeps_link(tmp_path):
    """A symlinked destination is resolved: the real file is replaced and the link kept."""
    real_dir = tmp_path / 'real'
    real_dir.mkdir()
    real = real_dir / 'hello.mp4'
    real.write_bytes(b'old')
    link = tmp_path / 'link.mp4'
    link.symlink_to(real)
    with testee.StagedFile(link, OverwritePolicy.ALWAYS) as staged:
        assert staged.target == real
        assert staged.path.parent.parent == real_dir
        staged.path.write_bytes(b'new')
    assert staged.published == real
    assert link.is_symlink() and link.read_bytes() == b'new'
    assert entries(real_dir) == ['hello.mp4']


@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_through_dangling_symlink_creates_its_target_and_parent(policy, tmp_path):
    """Every policy publishes through a dangling symlink to its missing target, whose parent is created, and keeps the link."""
    real = tmp_path / 'missing' / 'real.bin'
    link = tmp_path / 'link.bin'
    link.symlink_to(real)
    with testee.StagedFile(link, policy) as staged:
        assert staged.target == real
        assert staged.path.parent.parent == real.parent
        staged.path.write_bytes(b'new')
    assert staged.published == real
    assert link.is_symlink() and link.read_bytes() == b'new'
    assert entries(real.parent) == ['real.bin']


@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_symlink_loop_before_staging(policy, tmp_path):
    """A destination in a symlink loop raises on entry under every policy, before any work is done."""
    loop = tmp_path / 'a.bin'
    loop.symlink_to('b.bin')
    (tmp_path / 'b.bin').symlink_to('a.bin')
    # The second text is that of Windows.
    with pytest.raises(OSError, match='symbolic links|cannot be resolved by the system'), testee.StagedFile(loop, policy):
        pytest.fail('the body must not run')
    assert entries(tmp_path) == ['a.bin', 'b.bin']


@pytest.mark.skipif(os.name == 'nt', reason='Windows drops a component before a `..` without looking at it')
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_path_through_symlink_loop(policy, tmp_path):
    """A loop in front of a `..` makes the path invalid for the OS, so the file behind it is never taken for the target."""
    (tmp_path / 'loop').symlink_to('loop')
    out = tmp_path / 'out.bin'
    out.write_bytes(b'old')
    with pytest.raises(OSError, match='symbolic links'), testee.StagedFile(tmp_path / 'loop' / '..' / 'out.bin', policy):
        pytest.fail('the body must not run')
    assert out.read_bytes() == b'old'
    assert entries(tmp_path) == ['loop', 'out.bin']


@pytest.mark.skipif(os.name == 'nt', reason='Windows drops a component before a `..` without looking at it')
@pytest.mark.parametrize(('target', 'via_link'), [
    ('missing/../out.bin', False),
    ('missing/../new.bin', False),
    ('missing/../loop/../out.bin', False),
    ('missing/../out.bin', True),
    ('missing/../new.bin', True),
    ('missing/../loop/../out.bin', True),
    ('missing/../out.bin/', True),
    ('missing/../out.bin/.', True),
    ('out.bin/', True),
])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_path_that_the_os_cannot_follow(policy, target, via_link, tmp_path):
    """A path that leads nowhere for the OS is rejected, even if it would resolve to a file, which stays as it was."""
    (tmp_path / 'loop').symlink_to('loop')
    out = tmp_path / 'out.bin'
    out.write_bytes(b'old')
    path = tmp_path / target
    if via_link:
        path = tmp_path / 'link.bin'
        path.symlink_to(target)
    before = entries(tmp_path)
    with pytest.raises((FileNotFoundError, NotADirectoryError, NotAFileError)), testee.StagedFile(path, policy):
        pytest.fail('the body must not run')
    assert out.read_bytes() == b'old'
    assert entries(tmp_path) == before


@pytest.mark.parametrize('ending', [os.sep, os.sep + '.', os.sep + '..'])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_dangling_link_to_directory_path(policy, ending, tmp_path):
    """A dangling link that can only lead to a directory is rejected, instead of a file being published at its target."""
    link = tmp_path / 'latest'
    link.symlink_to('run' + ending)
    with pytest.raises(NotAFileError), testee.StagedFile(link, policy):
        pytest.fail('the body must not run')
    assert entries(tmp_path) == ['latest']


@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_creates_directory_behind_dangling_link_in_the_path(policy, tmp_path):
    """If a directory of the destination is a link to a missing directory, that directory is created."""
    latest = tmp_path / 'latest'
    latest.symlink_to('run-1', target_is_directory=True)
    with testee.StagedFile(latest / 'report.txt', policy) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published == tmp_path / 'run-1' / 'report.txt'
    assert latest.is_symlink() and (latest / 'report.txt').read_bytes() == b'new'


@pytest.mark.skipif(hasattr(os, 'geteuid') and os.geteuid() == 0, reason='Root may write to a read-only file')
def test_staged_file_always_checks_the_resolved_file_if_the_link_changes(mocker, tmp_path):
    """The file that would be replaced is checked itself, so a link that is redirected meanwhile cannot hide it."""
    protected = tmp_path / 'protected.bin'
    protected.write_bytes(b'old')
    protected.chmod(0o400)
    link = tmp_path / 'link.bin'
    link.symlink_to(protected.name)
    real_resolve = Path.resolve

    def resolve(self: Path, strict: bool = False) -> Path:
        target = real_resolve(self, strict=strict)
        if self == link:
            link.unlink()
            link.symlink_to('absent.bin')
        return target

    mocker.patch.object(Path, 'resolve', resolve)
    with pytest.raises(PermissionError), testee.StagedFile(link, OverwritePolicy.ALWAYS):
        pytest.fail('the body must not run')
    assert protected.read_bytes() == b'old'


@create_if_absent_both_ways
@pytest.mark.parametrize('competitor', ['file', 'symlink-to-file'])
def test_staged_file_never_keeps_file_that_appeared_meanwhile(competitor, tmp_path):
    """NEVER keeps a file, or a symlink to one, that appeared during the body and reports nothing published."""
    target = tmp_path / 'hello.mp4'
    other = tmp_path / 'other.mp4'
    other.write_bytes(b'competitor')
    with testee.StagedFile(target, OverwritePolicy.NEVER) as staged:
        staged.path.write_bytes(b'new')
        if competitor == 'file':
            target.write_bytes(b'competitor')
        else:
            target.symlink_to(other.name)
    assert staged.published is None
    assert target.is_symlink() == (competitor == 'symlink-to-file')
    assert target.read_bytes() == other.read_bytes() == b'competitor'
    assert entries(tmp_path) == ['hello.mp4', 'other.mp4']


@create_if_absent_both_ways
@pytest.mark.parametrize('outcome', ['kept', 'body-failed'])
def test_staged_file_removes_read_only_stage_that_is_not_published(outcome, tmp_path):
    """A read-only stage file leaves no stage behind, although Windows refuses to delete such a file."""
    target = tmp_path / 'hello.mp4'
    with contextlib.suppress(ValueError), testee.StagedFile(target, OverwritePolicy.NEVER) as staged:
        staged.path.write_bytes(b'new')
        staged.path.chmod(0o444)
        target.write_bytes(b'competitor')
        target.chmod(0o444)
        if outcome == 'body-failed':
            raise ValueError('download failed')
    assert staged.published is None
    assert target.read_bytes() == b'competitor'
    assert not mode_of(target) & stat.S_IWRITE
    assert entries(tmp_path) == ['hello.mp4']


def test_staged_file_cleanup_never_changes_file_that_the_stage_links_to(monkeypatch, tmp_path):
    """If the body stages a hard link of a read-only file, the cleanup for Windows leaves that file read-only."""
    monkeypatch.setattr(testee, '_ON_WINDOWS', True)
    source = tmp_path / 'source.mp4'
    source.write_bytes(b'source')
    source.chmod(0o444)
    mode = mode_of(source)
    with pytest.raises(ValueError, match='failed'), testee.StagedFile(tmp_path / 'hello.mp4', OverwritePolicy.NEVER) as staged:
        staged.path.hardlink_to(source)
        raise ValueError('failed')
    assert source.read_bytes() == b'source'
    assert mode_of(source) == mode


@create_if_absent_both_ways
@pytest.mark.parametrize('competitor', ['directory', 'dangling-symlink'])
def test_staged_file_never_raises_for_non_file_that_appeared_at_target(competitor, tmp_path):
    """Under NEVER a directory or dangling symlink that appeared at the target is not a kept file: FileExistsError, untouched."""
    target = tmp_path / 'hello.mp4'
    with pytest.raises(FileExistsError), testee.StagedFile(target, OverwritePolicy.NEVER) as staged:
        staged.path.write_bytes(b'new')
        if competitor == 'directory':
            target.mkdir()
        else:
            target.symlink_to('missing.mp4')
    assert staged.published is None
    if competitor == 'directory':
        assert target.is_dir() and entries(target) == []
    else:
        assert target.is_symlink() and not (tmp_path / 'missing.mp4').exists()
    assert entries(tmp_path) == ['hello.mp4']


@create_if_absent_both_ways
def test_staged_file_rename_publishes_beside_file_that_appeared_meanwhile(tmp_path, package_logs):
    """RENAME publishes under the next numbered name when the target was taken during the body."""
    target = tmp_path / 'hello.mp4'
    with testee.StagedFile(target, OverwritePolicy.RENAME) as staged:
        staged.path.write_bytes(b'new')
        target.write_bytes(b'competitor')
    assert staged.published == tmp_path / 'hello.1.mp4'
    assert staged.published is not None
    assert staged.published.read_bytes() == b'new'
    assert target.read_bytes() == b'competitor'
    assert entries(tmp_path) == ['hello.1.mp4', 'hello.mp4']
    assert package_logs.record_tuples == [(testee.__name__, logging.INFO, f'Renamed path: {target} -> {staged.published}')]


@create_if_absent_both_ways
def test_staged_file_rename_skips_every_taken_name_untouched(tmp_path):
    """RENAME passes over a file, a directory and a dangling symlink, leaving each as it was."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    (tmp_path / 'hello.1.mp4').write_bytes(b'one')
    (tmp_path / 'hello.2.mp4').mkdir()
    (tmp_path / 'hello.3.mp4').symlink_to('missing.mp4')
    with testee.StagedFile(target, OverwritePolicy.RENAME) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published == tmp_path / 'hello.4.mp4'
    assert staged.published is not None
    assert staged.published.read_bytes() == b'new'
    assert target.read_bytes() == b'old'
    assert (tmp_path / 'hello.1.mp4').read_bytes() == b'one'
    assert entries(tmp_path / 'hello.2.mp4') == []
    assert (tmp_path / 'hello.3.mp4').is_symlink() and not (tmp_path / 'missing.mp4').exists()
    assert entries(tmp_path) == ['hello.1.mp4', 'hello.2.mp4', 'hello.3.mp4', 'hello.4.mp4', 'hello.mp4']


def test_staged_file_rename_tries_more_names_than_resolve_does(tmp_path):
    """RENAME has no attempt limit, so finished work is published although more than ten names are taken."""
    target = tmp_path / 'hello.mp4'
    taken = ['hello.mp4'] + [f'hello.{n}.mp4' for n in range(1, 12)]
    for name in taken:
        (tmp_path / name).write_bytes(b'old')
    with testee.StagedFile(target, OverwritePolicy.RENAME) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published == tmp_path / 'hello.12.mp4'
    assert all((tmp_path / name).read_bytes() == b'old' for name in taken)


def test_staged_file_rename_raises_when_no_numbered_name_fits(tmp_path):
    """RENAME raises ValueError when the suffix run leaves no room in 255 bytes, keeps the target and removes the stage."""
    target = tmp_path / ('a' + '.x' * 127)
    assert len(target.name.encode('utf-8')) == 255
    target.write_bytes(b'old')
    with pytest.raises(ValueError, match='Not possible to truncate'), testee.StagedFile(target, OverwritePolicy.RENAME) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published is None
    assert target.read_bytes() == b'old'
    assert entries(tmp_path) == [target.name]


def test_staged_file_rename_numbers_from_resolved_name_when_it_is_taken_meanwhile(tmp_path):
    """If the name that OverwritePolicy.resolve returned is taken during the body, RENAME numbers from that name and keeps both files."""
    path = tmp_path / 'movie.mp4'
    path.write_bytes(b'old')
    resolved = OverwritePolicy.RENAME.resolve(path)
    assert resolved == tmp_path / 'movie.1.mp4'
    assert resolved is not None
    with testee.StagedFile(resolved, OverwritePolicy.RENAME) as staged:
        staged.path.write_bytes(b'new')
        resolved.write_bytes(b'competitor')
    assert staged.published == tmp_path / 'movie.1.1.mp4'
    assert staged.published is not None
    assert staged.published.read_bytes() == b'new'
    assert resolved.read_bytes() == b'competitor'
    assert path.read_bytes() == b'old'
    assert entries(tmp_path) == ['movie.1.1.mp4', 'movie.1.mp4', 'movie.mp4']


@pytest.mark.parametrize(('policy', 'expected'), [(OverwritePolicy.NEVER, None), (OverwritePolicy.RENAME, 'hello.1.mp4')])
def test_staged_file_keeping_policies_accept_read_only_target_and_copy_no_mode(policy, expected, tmp_path):
    """Under NEVER and RENAME a read-only file at the target is kept as is, and its mode is not given to the new file."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    target.chmod(0o400)
    old_mode = mode_of(target)
    with testee.StagedFile(target, policy) as staged:
        staged.path.write_bytes(b'new')
        staged.path.chmod(0o604)
        new_mode = mode_of(staged.path)
    if expected is None:
        assert staged.published is None
    else:
        assert staged.published == tmp_path / expected
        assert staged.published is not None
        assert staged.published.read_bytes() == b'new'
        assert mode_of(staged.published) == new_mode
    assert target.read_bytes() == b'old'
    assert mode_of(target) == old_mode


@pytest.mark.parametrize('error', [ValueError('download failed'), KeyboardInterrupt()])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_body_failure_publishes_nothing_and_cleans_up(policy, error, tmp_path):
    """An exception, or an interrupt, in the body propagates, leaves the target as it was and removes the stage."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    with pytest.raises(type(error)), testee.StagedFile(target, policy) as staged:
        staged.path.write_bytes(b'partial')
        raise error
    assert staged.published is None
    assert target.read_bytes() == b'old'
    assert entries(tmp_path) == ['hello.mp4']


def make_unremovable(stage_dir: Path, restrict: Callable[[Path, int], None]) -> None:
    """Put a file in a read-only subdirectory of the stage directory so that removing it fails."""
    locked = stage_dir / 'locked'
    locked.mkdir()
    (locked / 'tool.tmp').write_bytes(b'x')
    restrict(locked, 0o500)


def test_staged_file_body_failure_is_not_hidden_by_cleanup_failure(tmp_path, restrict):
    """If the stage cannot be removed after the body failed, the body's exception still propagates."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    with pytest.raises(ValueError, match='download failed'), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'partial')
        make_unremovable(staged.path.parent, restrict)
        raise ValueError('download failed')
    assert staged.published is None
    assert target.read_bytes() == b'old'


def test_staged_file_exit_failure_is_not_hidden_by_cleanup_failure(tmp_path, restrict):
    """If nothing was staged and the stage cannot be removed, FileNotFoundError still propagates."""
    target = tmp_path / 'hello.mp4'
    with pytest.raises(FileNotFoundError, match='Nothing was staged'), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        make_unremovable(staged.path.parent, restrict)
    assert not target.exists()


def test_staged_file_cleanup_failure_after_publication_is_raised(tmp_path, restrict):
    """After a clean exit, a failure to remove the stage is raised, although the file is already published."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    with pytest.raises(PermissionError), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
        make_unremovable(staged.path.parent, restrict)
    assert staged.published == target
    assert target.read_bytes() == b'new'


@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_raises_when_body_staged_nothing(policy, tmp_path):
    """A clean exit without a staged file raises FileNotFoundError and publishes nothing."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    with pytest.raises(FileNotFoundError, match='Nothing was staged'), testee.StagedFile(target, policy) as staged:
        pass
    assert staged.published is None
    assert target.read_bytes() == b'old'
    assert entries(tmp_path) == ['hello.mp4']


@pytest.mark.parametrize('entry', ['directory', 'file-symlink', 'dangling-symlink'])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_staged_entry_that_is_not_a_regular_file(policy, entry, tmp_path):
    """A staged directory or symlink raises NotAFileError; nothing is published and the link target is untouched."""
    target = tmp_path / 'hello.mp4'
    outside = tmp_path / 'outside.mp4'
    outside.write_bytes(b'outside')
    with pytest.raises(NotAFileError), testee.StagedFile(target, policy) as staged:
        if entry == 'directory':
            staged.path.mkdir()
        elif entry == 'file-symlink':
            staged.path.symlink_to(outside)
        else:
            staged.path.symlink_to(tmp_path / 'missing.mp4')
    assert staged.published is None
    assert not target.exists() and not target.is_symlink()
    assert outside.read_bytes() == b'outside'
    assert entries(tmp_path) == ['outside.mp4']


def test_staged_file_mode_restoration_failure_publishes_nothing_and_cleans_up(mocker, tmp_path):
    """Under ALWAYS, failing to give the staged file the target's mode propagates, leaves the target as it was and removes the stage."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    target.chmod(0o640)
    mode = mode_of(target)
    with pytest.raises(PermissionError, match='chmod failed'), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
        mocker.patch.object(Path, 'chmod', side_effect=PermissionError('chmod failed'))
    assert staged.published is None
    assert target.read_bytes() == b'old'
    assert mode_of(target) == mode
    assert entries(tmp_path) == ['hello.mp4']


def test_staged_file_always_rejects_hard_linked_stage_that_needs_another_mode(tmp_path):
    """All links of a file share its mode, so a staged hard link of a read-only file raises, and neither file changes."""
    source = tmp_path / 'source.mp4'
    source.write_bytes(b'new')
    source.chmod(0o444)
    mode = mode_of(source)
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    with pytest.raises(OSError, match='hard link') as excinfo, testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.hardlink_to(source)
    assert excinfo.value.errno == errno.EMLINK
    assert staged.published is None
    assert target.read_bytes() == b'old'
    assert mode_of(source) == mode


def test_staged_file_always_publishes_hard_linked_stage_with_the_same_mode(tmp_path):
    """A staged hard link that already has the target's mode is published, and its source stays."""
    source = tmp_path / 'source.mp4'
    source.write_bytes(b'new')
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    with testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.hardlink_to(source)
    assert staged.published == target
    assert target.read_bytes() == source.read_bytes() == b'new'


def test_staged_file_replacement_failure_keeps_old_file_and_cleans_up(mocker, tmp_path):
    """Under ALWAYS a failed replacement propagates, leaves the target as it was and removes the stage."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    mocker.patch.object(Path, 'replace', side_effect=PermissionError('target is open'))
    with pytest.raises(PermissionError, match='target is open'), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published is None
    assert target.read_bytes() == b'old'
    assert entries(tmp_path) == ['hello.mp4']


@pytest.mark.skipif(os.name != 'nt', reason='Only Windows refuses to replace an open file')
def test_staged_file_always_keeps_file_that_is_open_on_windows(tmp_path):
    """On Windows a target that is still open cannot be replaced: PermissionError, and the file stays as it was."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    with target.open('rb'), pytest.raises(PermissionError), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published is None
    assert target.read_bytes() == b'old'
    assert entries(tmp_path) == ['hello.mp4']


@uses_hard_links
def test_staged_file_link_failure_propagates_and_cleans_up(mocker, tmp_path):
    """A failed hard link propagates, leaves the target absent and removes the stage."""
    target = tmp_path / 'hello.mp4'
    mocker.patch.object(os, 'link', side_effect=OSError(errno.EOPNOTSUPP, 'unsupported link'))
    with pytest.raises(OSError, match='unsupported link'), testee.StagedFile(target, OverwritePolicy.NEVER) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published is None
    assert entries(tmp_path) == []


@uses_hard_links
@pytest.mark.parametrize('code', [errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP])
def test_staged_file_rename_fallback_publishes_absent_target_when_links_are_unsupported(code, mocker, tmp_path, package_logs):
    """With rename_fallback, NEVER publishes by rename when the filesystem refuses hard links, and logs it."""
    target = tmp_path / 'hello.srt'
    mocker.patch.object(os, 'link', side_effect=OSError(code, 'unsupported link'))
    with testee.StagedFile(target, OverwritePolicy.NEVER, rename_fallback=True) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published == target
    assert target.read_bytes() == b'new'
    assert entries(tmp_path) == ['hello.srt']
    assert [r.getMessage() for r in package_logs.records] == [
        f'Hard links are unsupported; published by rename after checking: {target}'
    ]


@uses_hard_links
@pytest.mark.parametrize('competitor', ['file', 'symlink-to-file'])
def test_staged_file_rename_fallback_keeps_file_that_appeared_meanwhile(competitor, mocker, tmp_path):
    """Without hard links, a file or a symlink to one that appeared during the body is kept, as with links."""
    target = tmp_path / 'hello.srt'
    other = tmp_path / 'other.srt'
    mocker.patch.object(os, 'link', side_effect=OSError(errno.ENOTSUP, 'unsupported link'))
    with testee.StagedFile(target, OverwritePolicy.NEVER, rename_fallback=True) as staged:
        staged.path.write_bytes(b'new')
        if competitor == 'file':
            target.write_bytes(b'competitor')
        else:
            other.write_bytes(b'competitor')
            target.symlink_to(other.name)
    assert staged.published is None
    assert target.read_bytes() == b'competitor'
    assert target.is_symlink() == (competitor == 'symlink-to-file')
    assert not [name for name in entries(tmp_path) if name.startswith('.staging-')]


@uses_hard_links
@pytest.mark.parametrize('competitor', ['directory', 'dangling-symlink'])
def test_staged_file_rename_fallback_raises_for_non_file_that_appeared_at_target(competitor, mocker, tmp_path):
    """Without hard links, a directory or dangling symlink at the target raises FileExistsError and stays untouched."""
    target = tmp_path / 'hello.srt'
    mocker.patch.object(os, 'link', side_effect=OSError(errno.ENOTSUP, 'unsupported link'))
    with pytest.raises(FileExistsError), testee.StagedFile(target, OverwritePolicy.NEVER, rename_fallback=True) as staged:
        staged.path.write_bytes(b'new')
        if competitor == 'directory':
            target.mkdir()
        else:
            target.symlink_to('missing.srt')
    assert staged.published is None
    if competitor == 'directory':
        assert target.is_dir() and entries(target) == []
    else:
        assert target.is_symlink() and not (tmp_path / 'missing.srt').exists()
    assert entries(tmp_path) == ['hello.srt']


@uses_hard_links
def test_staged_file_rename_fallback_does_not_hide_other_link_failures(mocker, tmp_path):
    """A link failure other than unsupported hard links propagates even with rename_fallback, and nothing is published."""
    target = tmp_path / 'hello.srt'
    mocker.patch.object(os, 'link', side_effect=OSError(errno.EIO, 'input/output error'))
    with (
        pytest.raises(OSError, match='input/output error'),
        testee.StagedFile(target, OverwritePolicy.NEVER, rename_fallback=True) as staged,
    ):
        staged.path.write_bytes(b'new')
    assert staged.published is None
    assert entries(tmp_path) == []


@uses_hard_links
def test_staged_file_rename_fallback_does_not_apply_to_rename_policy(mocker, tmp_path):
    """RENAME has no fallback: unsupported hard links still raise, so no numbered name is replaced by a rename."""
    target = tmp_path / 'hello.srt'
    mocker.patch.object(os, 'link', side_effect=OSError(errno.ENOTSUP, 'unsupported link'))
    with (
        pytest.raises(OSError, match='unsupported link'),
        testee.StagedFile(target, OverwritePolicy.RENAME, rename_fallback=True) as staged,
    ):
        staged.path.write_bytes(b'new')
    assert staged.published is None
    assert entries(tmp_path) == []


@uses_hard_links
def test_staged_file_rename_fallback_reports_nothing_when_the_rename_fails(mocker, tmp_path, package_logs):
    """A failed fallback rename propagates, publishes nothing, cleans up and logs no publication."""
    target = tmp_path / 'hello.srt'
    mocker.patch.object(os, 'link', side_effect=OSError(errno.ENOTSUP, 'unsupported link'))
    mocker.patch.object(Path, 'rename', side_effect=OSError(errno.EIO, 'rename failed'))
    with (
        pytest.raises(OSError, match='rename failed'),
        testee.StagedFile(target, OverwritePolicy.NEVER, rename_fallback=True) as staged,
    ):
        staged.path.write_bytes(b'new')
    assert staged.published is None
    assert entries(tmp_path) == []
    assert package_logs.records == []


@uses_hard_links
def test_staged_file_rename_fallback_with_real_hard_links_still_links(mocker, tmp_path, package_logs):
    """Where hard links work, rename_fallback changes nothing: NEVER publishes an absent target by a real link."""
    target = tmp_path / 'hello.srt'
    link = mocker.patch.object(os, 'link', wraps=os.link)
    rename = mocker.patch.object(Path, 'rename', wraps=Path.rename, autospec=True)
    with testee.StagedFile(target, OverwritePolicy.NEVER, rename_fallback=True) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published == target
    assert target.read_bytes() == b'new'
    link.assert_called_once_with(staged.path, target)
    rename.assert_not_called()
    assert package_logs.records == []
    assert entries(tmp_path) == ['hello.srt']


@pytest.mark.parametrize('via_symlink', [False, True], ids=['direct', 'symlink'])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_directory_target_before_staging(policy, via_symlink, tmp_path):
    """A destination that is a directory, or a symlink to one, raises on entry under every policy, before any stage exists."""
    target = tmp_path / 'hello.mp4'
    target.mkdir()
    path = target
    if via_symlink:
        path = tmp_path / 'link.mp4'
        path.symlink_to(target)
    before = entries(tmp_path)
    with pytest.raises(NotAFileError), testee.StagedFile(path, policy):
        pytest.fail('the body must not run')
    assert entries(tmp_path) == before


@pytest.mark.skipif(hasattr(os, 'geteuid') and os.geteuid() == 0, reason='Root may write to a read-only file')
def test_staged_file_always_rejects_read_only_target_before_staging(tmp_path):
    """ALWAYS raises PermissionError on entry for a read-only existing file, which is left as it was."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    target.chmod(0o400)
    mode = mode_of(target)
    with pytest.raises(PermissionError), testee.StagedFile(target, OverwritePolicy.ALWAYS):
        pytest.fail('the body must not run')
    assert target.read_bytes() == b'old'
    assert mode_of(target) == mode
    assert entries(tmp_path) == ['hello.mp4']


@pytest.mark.parametrize('via_symlink', [False, True], ids=['direct', 'symlink'])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_target_directory_that_cannot_hold_a_stage(policy, via_symlink, tmp_path, restrict):
    """A writable target in a directory that cannot take new entries is rejected on entry with PermissionError naming that directory."""
    directory = tmp_path / 'out'
    directory.mkdir()
    real = directory / 'hello.mp4'
    real.write_bytes(b'old')
    path = real
    if via_symlink:
        path = tmp_path / 'link.mp4'
        path.symlink_to(real)
    restrict(directory, 0o500)
    with pytest.raises(PermissionError) as excinfo, testee.StagedFile(path, policy):
        pytest.fail('the body must not run')
    # The directory check names the directory; failing later, when creating the stage, would name the stage instead.
    assert excinfo.value.args == (directory,)
    assert real.read_bytes() == b'old'
    assert entries(directory) == ['hello.mp4']


def test_staged_file_creates_missing_parent_directories(tmp_path):
    """Missing parents of the destination are created on entry."""
    target = tmp_path / 'a' / 'b' / 'hello.mp4'
    with testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
    assert target.read_bytes() == b'new'
    assert entries(target.parent) == ['hello.mp4']


def test_staged_file_can_be_entered_only_once(tmp_path):
    """Entering the same instance again raises RuntimeError without touching the published file."""
    target = tmp_path / 'hello.mp4'
    staged = testee.StagedFile(target, OverwritePolicy.ALWAYS)
    with staged:
        staged.path.write_bytes(b'new')
    with pytest.raises(RuntimeError), staged:
        pytest.fail('the body must not run')
    assert target.read_bytes() == b'new'
    assert entries(tmp_path) == ['hello.mp4']
