import errno
import logging
import os
from pathlib import Path

import pytest

import pathlib_extensions.staging as testee
from pathlib_extensions.overwrite import OverwritePolicy
from pathlib_extensions.prepare import NotAFileError


def entries(directory: Path) -> list[str]:
    """List a directory's entry names, sorted, to detect leftovers."""
    return sorted(p.name for p in directory.iterdir())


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
    assert real.stat().st_mode & 0o7777 == 0o640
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
    with testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
        assert target.read_bytes() == b'old'
    assert staged.published == target
    assert target.read_bytes() == b'new'
    assert target.stat().st_mode & 0o7777 == mode
    assert entries(tmp_path) == ['hello.mp4']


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
    # Before Python 3.13, Path.resolve() itself reports the loop, as a RuntimeError.
    with pytest.raises((OSError, RuntimeError), match='Symlink loop|symbolic links'), testee.StagedFile(loop, policy):
        pytest.fail('the body must not run')
    assert entries(tmp_path) == ['a.bin', 'b.bin']


def test_staged_file_never_keeps_file_that_appeared_meanwhile(tmp_path):
    """NEVER keeps a file that appeared during the body and reports nothing published."""
    target = tmp_path / 'hello.mp4'
    with testee.StagedFile(target, OverwritePolicy.NEVER) as staged:
        staged.path.write_bytes(b'new')
        target.write_bytes(b'competitor')
    assert staged.published is None
    assert target.read_bytes() == b'competitor'
    assert entries(tmp_path) == ['hello.mp4']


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


@pytest.mark.skipif(os.name != 'posix' or os.geteuid() == 0, reason='POSIX permission bits are only enforced for non-root users')
@pytest.mark.parametrize(('policy', 'expected'), [(OverwritePolicy.NEVER, None), (OverwritePolicy.RENAME, 'hello.1.mp4')])
def test_staged_file_keeping_policies_accept_read_only_target_and_copy_no_mode(policy, expected, tmp_path):
    """Under NEVER and RENAME a read-only file at the target is kept as is, and its mode is not given to the new file."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    target.chmod(0o400)
    with testee.StagedFile(target, policy) as staged:
        staged.path.write_bytes(b'new')
        staged.path.chmod(0o604)
    if expected is None:
        assert staged.published is None
    else:
        assert staged.published == tmp_path / expected
        assert staged.published is not None
        assert staged.published.read_bytes() == b'new'
        assert staged.published.stat().st_mode & 0o7777 == 0o604
    assert target.read_bytes() == b'old'
    assert target.stat().st_mode & 0o7777 == 0o400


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


def make_unremovable(stage_dir: Path) -> Path:
    """Put a file in a read-only subdirectory of the stage directory so removing it fails; return the subdirectory."""
    locked = stage_dir / 'locked'
    locked.mkdir()
    (locked / 'tool.tmp').write_bytes(b'x')
    locked.chmod(0o500)
    return locked


@pytest.mark.skipif(os.name != 'posix' or os.geteuid() == 0, reason='POSIX permission bits are only enforced for non-root users')
def test_staged_file_body_failure_is_not_hidden_by_cleanup_failure(tmp_path):
    """If the stage cannot be removed after the body failed, the body's exception still propagates."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    locked = None
    try:
        with pytest.raises(ValueError, match='download failed'), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
            staged.path.write_bytes(b'partial')
            locked = make_unremovable(staged.path.parent)
            raise ValueError('download failed')
        assert staged.published is None
        assert target.read_bytes() == b'old'
    finally:
        if locked is not None:
            locked.chmod(0o700)


@pytest.mark.skipif(os.name != 'posix' or os.geteuid() == 0, reason='POSIX permission bits are only enforced for non-root users')
def test_staged_file_exit_failure_is_not_hidden_by_cleanup_failure(tmp_path):
    """If nothing was staged and the stage cannot be removed, FileNotFoundError still propagates."""
    target = tmp_path / 'hello.mp4'
    locked = None
    try:
        with pytest.raises(FileNotFoundError, match='Nothing was staged'), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
            locked = make_unremovable(staged.path.parent)
        assert not target.exists()
    finally:
        if locked is not None:
            locked.chmod(0o700)


@pytest.mark.skipif(os.name != 'posix' or os.geteuid() == 0, reason='POSIX permission bits are only enforced for non-root users')
def test_staged_file_cleanup_failure_after_publication_is_raised(tmp_path):
    """After a clean exit, a failure to remove the stage is raised, although the file is already published."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    locked = None
    try:
        with pytest.raises(PermissionError), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
            staged.path.write_bytes(b'new')
            locked = make_unremovable(staged.path.parent)
        assert staged.published == target
        assert target.read_bytes() == b'new'
    finally:
        if locked is not None:
            locked.chmod(0o700)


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
    with pytest.raises(PermissionError, match='chmod failed'), testee.StagedFile(target, OverwritePolicy.ALWAYS) as staged:
        staged.path.write_bytes(b'new')
        mocker.patch.object(Path, 'chmod', side_effect=PermissionError('chmod failed'))
    assert staged.published is None
    assert target.read_bytes() == b'old'
    assert target.stat().st_mode & 0o7777 == 0o640
    assert entries(tmp_path) == ['hello.mp4']


def test_staged_file_publication_failure_propagates_and_cleans_up(mocker, tmp_path):
    """A failed publication propagates, leaves the target absent and removes the stage."""
    target = tmp_path / 'hello.mp4'
    mocker.patch.object(os, 'link', side_effect=OSError(errno.EOPNOTSUPP, 'unsupported link'))
    with pytest.raises(OSError, match='unsupported link'), testee.StagedFile(target, OverwritePolicy.NEVER) as staged:
        staged.path.write_bytes(b'new')
    assert staged.published is None
    assert entries(tmp_path) == []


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


def test_staged_file_rejects_directory_target_before_staging(tmp_path):
    """A destination that is a directory raises on entry, before any stage exists."""
    target = tmp_path / 'hello.mp4'
    target.mkdir()
    with pytest.raises(NotAFileError), testee.StagedFile(target, OverwritePolicy.ALWAYS):
        pytest.fail('the body must not run')
    assert entries(tmp_path) == ['hello.mp4']


@pytest.mark.skipif(os.name != 'posix' or os.geteuid() == 0, reason='POSIX permission bits are only enforced for non-root users')
def test_staged_file_always_rejects_read_only_target_before_staging(tmp_path):
    """ALWAYS raises PermissionError on entry for a read-only existing file, which is left as it was."""
    target = tmp_path / 'hello.mp4'
    target.write_bytes(b'old')
    target.chmod(0o400)
    with pytest.raises(PermissionError), testee.StagedFile(target, OverwritePolicy.ALWAYS):
        pytest.fail('the body must not run')
    assert target.read_bytes() == b'old'
    assert target.stat().st_mode & 0o7777 == 0o400
    assert entries(tmp_path) == ['hello.mp4']


@pytest.mark.skipif(os.name != 'posix' or os.geteuid() == 0, reason='POSIX permission bits are only enforced for non-root users')
@pytest.mark.parametrize('via_symlink', [False, True], ids=['direct', 'symlink'])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_rejects_target_directory_that_cannot_hold_a_stage(policy, via_symlink, tmp_path):
    """A writable target in a directory that cannot take new entries is rejected on entry with PermissionError naming that directory."""
    directory = tmp_path / 'out'
    directory.mkdir()
    real = directory / 'hello.mp4'
    real.write_bytes(b'old')
    path = real
    if via_symlink:
        path = tmp_path / 'link.mp4'
        path.symlink_to(real)
    directory.chmod(0o500)
    try:
        with pytest.raises(PermissionError) as excinfo, testee.StagedFile(path, policy):
            pytest.fail('the body must not run')
    finally:
        directory.chmod(0o700)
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


@pytest.mark.filterwarnings('error')
@pytest.mark.parametrize('existing', [False, True])
@pytest.mark.parametrize('policy', list(OverwritePolicy))
def test_staged_file_emits_no_warning(policy, existing, tmp_path):
    """StagedFile does not go through the deprecated publication functions, so it emits no warning."""
    target = tmp_path / 'hello.mp4'
    if existing:
        target.write_bytes(b'old')
    with testee.StagedFile(target, policy) as staged:
        staged.path.write_bytes(b'new')
    published = {OverwritePolicy.ALWAYS: target, OverwritePolicy.NEVER: None, OverwritePolicy.RENAME: tmp_path / 'hello.1.mp4'}
    assert staged.published == (published[policy] if existing else target)


def test_staged_file_is_exported_from_package():
    """StagedFile is part of the package's public API."""
    import pathlib_extensions
    assert pathlib_extensions.StagedFile is testee.StagedFile
    assert testee.__all__ == ['StagedFile']
