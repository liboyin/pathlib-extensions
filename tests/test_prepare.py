import errno
import os
from pathlib import Path

import pytest

import pathlib_extensions.prepare as testee

LOOP_ERRNO = errno.EINVAL if os.name == 'nt' else errno.ELOOP
"""The error number of a symlink loop, which Windows has no error number of its own for."""


def make_file(path: Path, content: bytes = b'keep') -> Path:
    """Create a file with known content, so that a test can detect a change to it."""
    path.write_bytes(content)
    return path


def make_symlink_loop(directory: Path) -> Path:
    """Create two symlinks that point to each other and return one of them."""
    loop = directory / 'loop.txt'
    loop.symlink_to('back.txt')
    (directory / 'back.txt').symlink_to(loop.name)
    return loop


def test_prepare_input_dir_returns_existing_directory(tmp_path):
    """A readable directory is returned as the same object."""
    assert testee.prepare_input_dir(tmp_path) is tmp_path


def test_prepare_input_dir_accepts_str(tmp_path):
    """A str path is accepted and returned as a Path."""
    assert testee.prepare_input_dir(str(tmp_path)) == tmp_path


def test_prepare_input_dir_file_raises_not_a_directory(tmp_path):
    """A regular file is not accepted as a directory."""
    with pytest.raises(NotADirectoryError):
        testee.prepare_input_dir(make_file(tmp_path / 'in.txt'))


@pytest.mark.parametrize('entry', ['missing', 'dangling-symlink'])
def test_prepare_input_dir_missing_raises_file_not_found(entry, tmp_path):
    """A missing directory, or a symlink to one, is reported as missing under the given path."""
    d = tmp_path / 'in'
    if entry == 'dangling-symlink':
        d.symlink_to('missing')
    with pytest.raises(FileNotFoundError) as excinfo:
        testee.prepare_input_dir(d)
    assert excinfo.value.args == (d,)


def test_prepare_input_dir_file_ancestor_raises_not_a_directory(tmp_path):
    """A path below a regular file is reported as such, not as missing."""
    with pytest.raises(NotADirectoryError):
        testee.prepare_input_dir(make_file(tmp_path / 'blocker') / 'sub')


def test_prepare_input_dir_file_ancestor_reported_as_missing_raises_not_a_directory(mocker, tmp_path):
    """Where the OS reports a path below a regular file as missing, as Windows does, the file is still found."""
    d = make_file(tmp_path / 'blocker') / 'sub' / 'sub'
    real_stat = Path.stat

    def stat(self: Path, **kwargs: bool) -> os.stat_result:
        if tmp_path / 'blocker' in self.parents:
            raise FileNotFoundError(errno.ENOENT, 'The system cannot find the path specified')
        return real_stat(self, **kwargs)

    mocker.patch.object(Path, 'stat', stat)
    with pytest.raises(NotADirectoryError) as excinfo:
        testee.prepare_input_dir(d)
    assert excinfo.value.args == (d,)


def test_prepare_input_dir_symlink_loop_raises_os_error(tmp_path):
    """A symlink loop is reported as such, not as a missing directory."""
    with pytest.raises(OSError) as excinfo:
        testee.prepare_input_dir(make_symlink_loop(tmp_path))
    assert excinfo.value.errno == LOOP_ERRNO


def test_prepare_input_dir_unsearchable_ancestor_raises_permission_error(tmp_path, restrict):
    """An existing directory behind an unsearchable ancestor is a permission problem, not a missing path."""
    parent = tmp_path / 'parent'
    (parent / 'sub').mkdir(parents=True)
    restrict(parent, 0o600)
    with pytest.raises(PermissionError):
        testee.prepare_input_dir(parent / 'sub')


@pytest.mark.parametrize('mode', [0o100, 0o400], ids=['search-only', 'list-only'])
def test_prepare_input_dir_requires_read_and_search_permission(mode, tmp_path, restrict):
    """A directory that cannot be both listed and searched is rejected."""
    d = tmp_path / 'in'
    d.mkdir()
    restrict(d, mode)
    with pytest.raises(PermissionError):
        testee.prepare_input_dir(d)


def test_prepare_input_dir_accepts_unwritable_directory(tmp_path, restrict):
    """Reading a directory does not require write permission to it."""
    d = tmp_path / 'in'
    d.mkdir()
    restrict(d, 0o500)
    assert testee.prepare_input_dir(d) is d


def test_prepare_input_file_returns_existing_file(tmp_path):
    """A readable file is returned as the same object."""
    p = make_file(tmp_path / 'in.txt')
    assert testee.prepare_input_file(p) is p


def test_prepare_input_file_accepts_str(tmp_path):
    """A str path is accepted and returned as a Path."""
    p = make_file(tmp_path / 'in.txt')
    assert testee.prepare_input_file(str(p)) == p


@pytest.mark.parametrize('ending', ['/', '/.', '/..'])
@pytest.mark.parametrize('options', [{}, {'check_suffix': '.txt'}, {'with_suffix': '.txt'}], ids=['plain', 'check', 'change'])
def test_prepare_input_file_str_that_names_a_directory_raises_not_a_file(options, ending, tmp_path):
    """A string that ends like a directory never stands for the file of that name, with every suffix option."""
    p = make_file(tmp_path / 'in.txt')
    with pytest.raises(testee.NotAFileError):
        testee.prepare_input_file(f'{p}{ending}', **options)


def test_prepare_input_file_directory_raises_not_a_file(tmp_path):
    """A directory is not accepted as a file."""
    with pytest.raises(testee.NotAFileError):
        testee.prepare_input_file(tmp_path)


@pytest.mark.parametrize('entry', ['missing', 'dangling-symlink'])
def test_prepare_input_file_missing_raises_file_not_found(entry, tmp_path):
    """A missing file, or a symlink to one, is reported as missing under the given path."""
    p = tmp_path / 'in.txt'
    if entry == 'dangling-symlink':
        p.symlink_to('missing.txt')
    with pytest.raises(FileNotFoundError) as excinfo:
        testee.prepare_input_file(p)
    assert excinfo.value.args == (p,)


def test_prepare_input_file_file_ancestor_raises_not_a_directory(tmp_path):
    """A path below a regular file is reported as such, not as missing."""
    with pytest.raises(NotADirectoryError):
        testee.prepare_input_file(make_file(tmp_path / 'blocker') / 'in.txt')


def test_prepare_input_file_symlink_loop_raises_os_error(tmp_path):
    """A symlink loop is reported as such, not as a missing file."""
    with pytest.raises(OSError) as excinfo:
        testee.prepare_input_file(make_symlink_loop(tmp_path))
    assert excinfo.value.errno == LOOP_ERRNO


def test_prepare_input_file_unsearchable_directory_raises_permission_error(tmp_path, restrict):
    """An existing file in an unsearchable directory is a permission problem, not a missing file."""
    parent = tmp_path / 'parent'
    parent.mkdir()
    p = make_file(parent / 'in.txt')
    restrict(parent, 0o600)
    with pytest.raises(PermissionError):
        testee.prepare_input_file(p)


def test_prepare_input_file_other_check_suffix_raises_suffix_error(tmp_path):
    """A file whose suffix differs from the expected suffix is rejected."""
    with pytest.raises(testee.SuffixError):
        testee.prepare_input_file(make_file(tmp_path / 'in.py'), check_suffix='.txt')


def test_prepare_input_file_matching_check_suffix_is_accepted(tmp_path):
    """A file whose suffix matches the expected suffix is returned unchanged."""
    p = make_file(tmp_path / 'in.py')
    assert testee.prepare_input_file(p, check_suffix='.py') is p


@pytest.mark.parametrize(('given', 'with_suffix', 'expected'), [
    ('file', '.txt', 'file.txt'),
    ('file.old', '.txt', 'file.txt'),
    ('file.tar.gz', '.txt', 'file.tar.txt'),
    ('file.old', '', 'file'),
], ids=['added', 'replaced', 'last-replaced', 'removed'])
def test_prepare_input_file_with_suffix_checks_and_returns_the_changed_path(given, with_suffix, expected, tmp_path):
    """with_suffix adds, replaces or removes the last suffix, and only the resulting path has to exist."""
    make_file(tmp_path / expected)
    assert testee.prepare_input_file(tmp_path / given, with_suffix=with_suffix) == tmp_path / expected


def test_prepare_input_file_rejects_check_suffix_with_with_suffix(tmp_path):
    """check_suffix and with_suffix exclude each other."""
    with pytest.raises(ValueError, match='At most one'):
        testee.prepare_input_file(make_file(tmp_path / 'in.txt'), check_suffix='.txt', with_suffix='.txt')


def test_prepare_input_file_unreadable_raises_permission_error(tmp_path, restrict):
    """An existing file without read permission is rejected."""
    p = tmp_path / 'in.txt'
    p.touch()
    restrict(p, 0o200)
    with pytest.raises(PermissionError):
        testee.prepare_input_file(p)


def test_prepare_output_dir_returns_existing_directory(tmp_path):
    """A writable directory is returned as the same object."""
    assert testee.prepare_output_dir(tmp_path) is tmp_path


def test_prepare_output_dir_file_raises_not_a_directory(tmp_path):
    """A regular file is not accepted as a directory and is left unchanged."""
    p = make_file(tmp_path / 'out.txt')
    with pytest.raises(NotADirectoryError):
        testee.prepare_output_dir(str(p))
    assert p.read_bytes() == b'keep'


def test_prepare_output_dir_creates_missing_parents(tmp_path):
    """A missing directory is created together with its missing parents."""
    d = tmp_path / "sub1" / "sub2"
    assert testee.prepare_output_dir(d, create=True) is d
    assert d.is_dir()


def test_prepare_output_dir_missing_without_create_raises_file_not_found(tmp_path):
    """A missing directory is reported as missing, not created, when creation is disabled."""
    d = tmp_path / 'missing'
    with pytest.raises(FileNotFoundError) as excinfo:
        testee.prepare_output_dir(d, create=False)
    assert excinfo.value.args == (d,)
    assert not d.exists()


@pytest.mark.parametrize('create', [True, False])
def test_prepare_output_dir_file_ancestor_raises_not_a_directory(create, tmp_path):
    """A regular file in the ancestry is reported as such and left unchanged."""
    blocker = tmp_path / 'blocker'
    blocker.write_bytes(b'keep')
    with pytest.raises(NotADirectoryError):
        testee.prepare_output_dir(blocker / 'sub', create=create)
    assert blocker.read_bytes() == b'keep'


@pytest.mark.parametrize('mode', [0o500, 0o600], ids=['no-write', 'no-search'])
def test_prepare_output_dir_requires_write_and_search_permission(mode, tmp_path, restrict):
    """An existing directory that cannot accept new entries is rejected."""
    d = tmp_path / 'out'
    d.mkdir()
    restrict(d, mode)
    with pytest.raises(PermissionError):
        testee.prepare_output_dir(d)


@pytest.mark.parametrize('create', [True, False])
def test_prepare_output_dir_unsearchable_ancestor_raises_permission_error(create, tmp_path, restrict):
    """A directory behind an unsearchable ancestor is a permission problem, not a missing path."""
    parent = tmp_path / 'parent'
    parent.mkdir()
    restrict(parent, 0o600)
    with pytest.raises(PermissionError):
        testee.prepare_output_dir(parent / 'sub', create=create)
    parent.chmod(0o700)
    assert not (parent / 'sub').exists()


def test_prepare_output_file_returns_existing_file_unchanged(tmp_path):
    """A writable file is accepted as a str or a Path, and its content is left alone."""
    p = make_file(tmp_path / 'out.txt')
    assert testee.prepare_output_file(p) is p
    assert testee.prepare_output_file(str(p)) == p
    assert p.read_bytes() == b'keep'


@pytest.mark.parametrize('ending', ['/', '/.', '/..'])
@pytest.mark.parametrize('options', [{}, {'check_suffix': '.txt'}, {'with_suffix': '.txt'}], ids=['plain', 'check', 'change'])
def test_prepare_output_file_str_that_names_a_directory_raises_not_a_file(options, ending, tmp_path):
    """A string that ends like a directory never stands for a file of that name, and no directory is created for it."""
    with pytest.raises(testee.NotAFileError):
        testee.prepare_output_file(f'{tmp_path / "sub" / "out.txt"}{ending}', **options)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('function', [testee.prepare_input_file, testee.prepare_output_file])
def test_prepare_file_with_suffix_rejects_path_that_ends_in_parent_reference(function, tmp_path):
    """A `Path` that ends in `..` is rejected too, because a new suffix would turn it into the name of a file."""
    hidden = tmp_path / 'sub' / '...txt'
    hidden.parent.mkdir()
    make_file(hidden)
    with pytest.raises(testee.NotAFileError):
        function(tmp_path / 'sub' / '..', with_suffix='.txt')


@pytest.mark.parametrize('function', [testee.prepare_input_file, testee.prepare_output_file])
def test_prepare_file_accepts_parent_reference_inside_path(function, tmp_path):
    """A `..` before the name of the file is an ordinary part of a path, also in a string."""
    (tmp_path / 'sub').mkdir()
    make_file(tmp_path / 'report.txt')
    p = tmp_path / 'sub' / '..' / 'report.txt'
    assert function(str(p)) == p


def test_prepare_output_file_directory_raises_not_a_file(tmp_path):
    """A directory is not accepted as a file."""
    with pytest.raises(testee.NotAFileError):
        testee.prepare_output_file(tmp_path)


def test_prepare_output_file_other_check_suffix_raises_suffix_error(tmp_path):
    """An output file whose suffix differs from the expected suffix is rejected."""
    p = tmp_path / "testfile.txt"
    p.touch()
    with pytest.raises(testee.SuffixError):
        testee.prepare_output_file(p, check_suffix='.py')


def test_prepare_output_file_matching_check_suffix_is_accepted(tmp_path):
    """An output file whose suffix matches the expected suffix is returned unchanged."""
    p = tmp_path / "testfile.txt"
    assert testee.prepare_output_file(p, check_suffix='.txt') == p


@pytest.mark.parametrize(('given', 'with_suffix', 'expected'), [
    ('file', '.txt', 'file.txt'),
    ('file.old', '.txt', 'file.txt'),
    ('file.old', '', 'file'),
], ids=['added', 'replaced', 'removed'])
def test_prepare_output_file_with_suffix_returns_the_changed_path(given, with_suffix, expected, tmp_path):
    """with_suffix adds, replaces or removes the suffix of the returned path."""
    assert testee.prepare_output_file(tmp_path / given, with_suffix=with_suffix) == tmp_path / expected


def test_prepare_output_file_rejects_check_suffix_with_with_suffix(tmp_path):
    """check_suffix and with_suffix exclude each other."""
    p = tmp_path / "testfile"
    p.touch()
    with pytest.raises(ValueError, match='At most one'):
        testee.prepare_output_file(p, check_suffix='.txt', with_suffix='.txt')


def test_prepare_output_file_existing_unwritable_file_raises_permission_error(tmp_path, restrict):
    """An existing file without write permission is rejected."""
    p = tmp_path / 'out.txt'
    p.touch()
    restrict(p, 0o400)
    with pytest.raises(PermissionError):
        testee.prepare_output_file(p)


def test_prepare_output_file_existing_file_in_unwritable_directory_is_accepted(tmp_path, restrict):
    """A writable existing file only needs in-place write access, not a writable directory."""
    p = tmp_path / 'out.txt'
    p.touch()
    restrict(tmp_path, 0o500)
    assert testee.prepare_output_file(p) == p


@pytest.mark.parametrize('mode', [0o500, 0o600], ids=['no-write', 'no-search'])
def test_prepare_output_file_new_file_requires_parent_write_and_search_permission(mode, tmp_path, restrict):
    """A new file is rejected when its parent directory cannot accept new entries."""
    d = tmp_path / 'out'
    d.mkdir()
    restrict(d, mode)
    with pytest.raises(PermissionError):
        testee.prepare_output_file(d / 'new.txt')


def test_prepare_output_file_creates_missing_parents_but_not_file(tmp_path):
    """Missing parents of a new file are created, while the file itself is not."""
    p = tmp_path / 'a' / 'b' / 'new.txt'
    assert testee.prepare_output_file(p) == p
    assert p.parent.is_dir()
    assert not p.exists()


@pytest.mark.parametrize('entry', ['file', 'directory', 'dangling-symlink'])
def test_prepare_output_file_checks_entry_behind_created_directory(entry, tmp_path):
    """The entry that a missing directory before a `..` hides is checked like any other, once the directory exists."""
    p = tmp_path / 'missing' / '..' / 'out.txt'
    if entry == 'directory':
        (tmp_path / 'out.txt').mkdir()
        with pytest.raises(testee.NotAFileError):
            testee.prepare_output_file(p)
        return
    if entry == 'file':
        make_file(tmp_path / 'out.txt')
    else:
        (tmp_path / 'out.txt').symlink_to(Path('sub', 'real.txt'))
    assert testee.prepare_output_file(p) == p
    p.write_bytes(b'new')
    assert (tmp_path / 'out.txt').read_bytes() == b'new'


def test_prepare_output_file_missing_parent_without_create_raises_file_not_found(tmp_path):
    """A new file under a missing parent is rejected, without creating it, when creation is disabled."""
    p = tmp_path / 'missing' / 'new.txt'
    with pytest.raises(FileNotFoundError):
        testee.prepare_output_file(p, create=False)
    assert not p.parent.exists()


@pytest.mark.parametrize('create', [True, False])
def test_prepare_output_file_parent_is_file_raises_not_a_directory(create, tmp_path):
    """A new file whose parent path is a regular file is rejected and the file left unchanged."""
    blocker = tmp_path / 'blocker'
    blocker.write_bytes(b'keep')
    with pytest.raises(NotADirectoryError):
        testee.prepare_output_file(blocker / 'new.txt', create=create)
    assert blocker.read_bytes() == b'keep'


@pytest.mark.parametrize('create', [True, False])
def test_prepare_output_file_symlink_loop_raises_os_error(create, tmp_path):
    """A symlink loop can never be written through, so it is rejected instead of being taken for a new file."""
    with pytest.raises(OSError) as excinfo:
        testee.prepare_output_file(make_symlink_loop(tmp_path), create=create)
    assert excinfo.value.errno == LOOP_ERRNO


@pytest.mark.parametrize('create', [True, False])
def test_prepare_output_file_unsearchable_ancestor_raises_permission_error(create, tmp_path, restrict):
    """A file behind an unsearchable ancestor is a permission problem, and nothing is created there."""
    parent = tmp_path / 'parent'
    parent.mkdir()
    restrict(parent, 0o600)
    with pytest.raises(PermissionError):
        testee.prepare_output_file(parent / 'sub' / 'new.txt', create=create)
    parent.chmod(0o700)
    assert not (parent / 'sub').exists()


@pytest.mark.parametrize('relative', [False, True], ids=['absolute', 'relative'])
def test_prepare_output_file_dangling_symlink_creates_parent_of_its_target(relative, tmp_path):
    """The directory of a dangling link's target is created, so that writing through the link works."""
    links = tmp_path / 'links'
    links.mkdir()
    real = tmp_path / 'missing' / 'sub' / 'real.txt'
    link = links / 'link.txt'
    link.symlink_to(Path('..', 'missing', 'sub', 'real.txt') if relative else real)
    assert testee.prepare_output_file(link) is link
    assert link.is_symlink() and not real.exists()
    link.write_bytes(b'new')
    assert real.read_bytes() == b'new'


@pytest.mark.parametrize('targets', [['missing/../real.txt'], ['sub/next.txt', '../missing/real.txt']], ids=['parent-reference', 'chain'])
def test_prepare_output_file_dangling_symlink_is_followed_as_the_os_does(targets, tmp_path):
    """Every directory that the OS passes through is created, also before a `..` and behind a second link."""
    (tmp_path / 'sub').mkdir()
    link = tmp_path / 'link.txt'
    for path, target in zip([link, tmp_path / 'sub' / 'next.txt'], targets, strict=False):
        path.symlink_to(Path(target))
    assert testee.prepare_output_file(link) is link
    link.write_bytes(b'new')
    assert link.is_symlink() and link.read_bytes() == b'new'


@pytest.mark.parametrize('target', ['missing/', 'missing/.', 'sub/missing/', 'missing/..'])
def test_prepare_output_file_dangling_symlink_to_directory_path_raises_not_a_file(target, tmp_path):
    """A dangling link whose text can only name a directory is rejected, because no file can be written through it."""
    link = tmp_path / 'link.txt'
    link.symlink_to(target.replace('/', os.sep))
    with pytest.raises(testee.NotAFileError) as excinfo:
        testee.prepare_output_file(link)
    assert excinfo.value.args == (link,)
    assert [p.name for p in tmp_path.iterdir()] == ['link.txt']


def test_prepare_output_file_dangling_symlink_without_create_raises_file_not_found(tmp_path):
    """A dangling link whose target has no directory is rejected, without creating it, when creation is disabled."""
    link = tmp_path / 'link.txt'
    link.symlink_to(tmp_path / 'missing' / 'real.txt')
    with pytest.raises(FileNotFoundError):
        testee.prepare_output_file(link, create=False)
    assert link.is_symlink() and not (tmp_path / 'missing').exists()


def test_prepare_output_file_dangling_symlink_requires_writable_target_directory(tmp_path, restrict):
    """The permission check covers the directory of the link's target, which receives the new file."""
    locked = tmp_path / 'locked'
    locked.mkdir()
    link = tmp_path / 'link.txt'
    link.symlink_to(locked / 'real.txt')
    restrict(locked, 0o500)
    with pytest.raises(PermissionError):
        testee.prepare_output_file(link)


def test_prepare_output_file_dangling_symlink_in_read_only_directory_is_accepted(tmp_path, restrict):
    """Writing through a dangling link adds no entry beside the link, so the link's own directory may be read-only."""
    links = tmp_path / 'links'
    links.mkdir()
    link = links / 'link.txt'
    link.symlink_to(tmp_path / 'real.txt')
    restrict(links, 0o500)
    assert testee.prepare_output_file(link) is link
