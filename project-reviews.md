# Project reviews

This file preserves project-review evidence and finding provenance. Historical findings do not certify current behavior. [tasks/](tasks/) owns task state, and [DESIGN.md](DESIGN.md) owns accepted decisions.

Each new review adds a dated section with its revision, scope, environment, checks, findings and limitations. Earlier review text remains historical evidence.

## 2026-12-26

- **Target:** `4f07639` on `main` (whole repository)
- **Reviewer:** Antigravity CLI (main agent), Gemini (High effort)
- **Environment:** Repository dev container on Linux with Python 3.15.0

**Summary:** The codebase is small, clean and well-governed, with all five gates passing in 3.9 seconds (339 tests, 100.0% statement coverage and 99.2% branch coverage) and lean progressive disclosure across local documents. Before a release or the next code change, two issues stand out. First, `pathlib_extensions/prepare.py` misreports permission, file-ancestor and symlink-loop errors on Python 3.13 and later. Second, the required scratch runner `mutate.py` fails in the dev container because dependencies are installed into `~/.local` rather than a virtual environment.

### Findings

#### 1. Blocking — `prepare_input_dir`, `prepare_input_file` and `prepare_output_file` misreport errors via `exists()`, `is_dir()` and `is_file()`

- **Locations:** `pathlib_extensions/prepare.py:36-39` (`prepare_input_dir`), `pathlib_extensions/prepare.py:72-75` (`prepare_input_file`), `pathlib_extensions/prepare.py:148-154` (`prepare_output_file`).
- **Cause:** `prepare_output_dir` (`pathlib_extensions/prepare.py:100-108`) switched to `p.stat().st_mode` because Python 3.13 and later `Path.exists()`, `is_dir()` and `is_file()` swallow `PermissionError`, `NotADirectoryError` and `OSError(ELOOP)` and return `False`. The other three functions still rely on those helpers. This breaks the contract in [DESIGN.md](DESIGN.md) ("with an exception that names the actual problem") and lets `prepare_output_file` accept an unusable path.
- **Reproduce (verified on Python 3.15.0):**

```python
import tempfile
from pathlib import Path
import pathlib_extensions as pe

with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    locked = root / 'locked'
    locked.mkdir()
    (locked / 'sub').mkdir()
    (locked / 'f.txt').write_text('hi')
    locked.chmod(0o600)
    try:
        pe.prepare_input_dir(locked / 'sub')    # raises FileNotFoundError; expected PermissionError
        pe.prepare_input_file(locked / 'f.txt') # raises FileNotFoundError; expected PermissionError
    finally:
        locked.chmod(0o700)

    blocker = root / 'blocker'
    blocker.write_text('x')
    pe.prepare_input_dir(blocker / 'sub')       # raises FileNotFoundError; expected NotADirectoryError
    pe.prepare_input_file(blocker / 'f.txt')    # raises FileNotFoundError; expected NotADirectoryError

    a, b = root / 'a', root / 'b'
    a.symlink_to(b)
    b.symlink_to(a)
    pe.prepare_input_dir(a)                     # raises FileNotFoundError; expected OSError (ELOOP)
    pe.prepare_input_file(a)                    # raises FileNotFoundError; expected OSError (ELOOP)
    pe.prepare_output_file(a, create=False)     # returns a without error; expected OSError (ELOOP)
```

- **Related edge case:** A dangling symlink `dangling -> no_such_dir/real.txt` passed to `prepare_output_file(dangling, create=True)` returns `dangling` without creating `no_such_dir`, because `dangling.exists()` is `False` and `prepare_output_dir` checks only `dangling.parent`. Confirm whether that behavior should remain or be documented.
- **Fix direction:** Replace `exists()`, `is_dir()` and `is_file()` checks in all three functions with `p.stat().st_mode` plus `stat.S_ISDIR` or `stat.S_ISREG`, catching only `FileNotFoundError` (matching `prepare_output_dir` and `OverwritePolicy.resolve`). Update docstrings for the raised exception types and add regression tests for all three functions.

#### 2. Non-blocking — `mutate.py` cannot run in the dev container

- **Locations:** `.devcontainer/devcontainer.json:8`, `.devcontainer/postCreateCommand.sh:4`, `.agents/skills/adversarial-review/references/mutate.py:502-508`.
- **Cause:** The dev container runs as `vscode` (`remoteUser`) and `.devcontainer/postCreateCommand.sh:4` runs `pip install -e .[dev]` with no virtual environment. Pip installs dev dependencies into user site-packages at `/home/vscode/.local/lib/python3.15/site-packages` (verified via `site.getusersitepackages()` and `pytest.__file__`). Because synced `mutate.py` builds a minimal child environment with `HOME` set to a fresh temporary directory and without `PYTHONUSERBASE`, the child `/usr/local/bin/python -m pytest` cannot see `~/.local` and fails immediately.
- **Reproduce:**

```sh
python .agents/skills/adversarial-review/references/mutate.py \
    --tests tests/test_naming.py --repo . --evidence /tmp/mutate-check.txt
```

- **Observed result:** Exits 2 with `mutate: Baseline did not pass cleanly: /usr/local/bin/python: No module named pytest`.
- **Impact:** Any future change touching the four high-impact invariants in [AGENTS.md](AGENTS.md#tests) cannot produce required mutation evidence in the documented development environment.
- **Fix direction:** Do not edit synced `mutate.py`. Instead, install dev dependencies in the dev container into a dedicated virtual environment (such as `.venv` or `/opt/venv`, placed on `PATH` in `devcontainer.json` `containerEnv`), or install into system site-packages. Verify that `mutate.py --tests tests/test_naming.py` exits 0 with verified provenance.

#### 3. Non-blocking — `prepare_input_file` `with_suffix` is unprotected by tests and misdescribed in docstrings

- **Locations:** `tests/test_prepare.py:87-88`, `pathlib_extensions/prepare.py:50-51`, `pathlib_extensions/prepare.py:70-71`, `pathlib_extensions/prepare.py:119-120`, `pathlib_extensions/prepare.py:146-147`.
- **Cause:** `test_prepare_input_file_with_suffix` runs `testee.prepare_input_file(__file__, with_suffix='.py') == Path(__file__)`. Because `__file__` already ends in `.py`, `p.with_suffix('.py')` is a no-op. In addition, both `prepare_input_file` and `prepare_output_file` docstrings say `"Suffix to add if missing."`, whereas `Path.with_suffix` replaces an existing suffix (verified: `doc.backup` with `with_suffix='.txt'` resolves to `doc.txt`) and removes it for `''`. Both docstrings also use stale `Union[str, None]` instead of `str | None`.
- **Reproduce:** In a scratch copy, replace `p = p.with_suffix(with_suffix)` with `pass` inside `prepare_input_file` (`pathlib_extensions/prepare.py:71`) and run `pytest -q --no-cov tests/test_prepare.py`. All 38 tests pass, proving the mutant survives.
- **Fix direction:** Replace the no-op test with `tmp_path` tests covering both adding a suffix to a suffixless name (`file` to `file.txt`) and replacing an existing suffix (`file.old` to `file.txt`). Update both docstrings to match `Path.with_suffix` semantics and `str | None`.

#### 4. Non-blocking — `test_prepare.py` and `test_overwrite.py` use non-test-owned paths outside `tmp_path`

- **Locations:** `tests/test_prepare.py:28-40`, `tests/test_prepare.py:63-93`, `tests/test_prepare.py:106-113`, `tests/test_prepare.py:165-166`, `tests/test_overwrite.py:48-105`.
- **Cause:** `test_prepare_output_dir_valid` passes `Path.cwd()` to `prepare_output_dir` (default `create=True`). `test_prepare_output_file_valid` requests `tmp_path`, ignores it and passes `__file__` to `prepare_output_file`. Sibling tests in `tests/test_prepare.py` rely on `Path.cwd()`, `__file__` and relative missing paths under `cwd` (`'path/that/does/not/exist'` and `'file/that/does/not/exist'`). Older tests in `tests/test_overwrite.py` patch `Path.exists` against `Path("/dummy/file.path")` instead of using real files in `tmp_path`. This violates [WORKFLOW.md](WORKFLOW.md#tests), [tests/README.md](tests/README.md#owned-state) and [review-profile.md](.agents/review-profile.md#scratch-copy-safety), where a mutant bypassing validation would target the repository itself.
- **Reproduce:**

```sh
ro="$(mktemp -d)/ro"
git clone --quiet --no-hardlinks . "$ro"
chmod -R a-w "$ro"
(cd "$ro" && PYTHONPATH="$ro" pytest -q --no-cov -p no:cacheprovider tests/test_prepare.py)
chmod -R u+w "$ro" && rm -rf "$(dirname "$ro")"
```

- **Observed result:** `test_prepare_output_dir_valid` and `test_prepare_output_file_valid` fail with `PermissionError` on the read-only checkout directory and `tests/test_prepare.py`.
- **Fix direction:** Rewrite those tests to use only files and directories created under `tmp_path`, and replace the mocked `/dummy/file.path` tests in `tests/test_overwrite.py` with real files in `tmp_path`.

#### 5. Non-blocking — Package root leaks submodule names on star import and lacks a PEP 561 `py.typed` marker

- **Locations:** `pathlib_extensions/__init__.py:1-5`, `pathlib_extensions/` (missing `py.typed`).
- **Cause:** `__init__.py` executes five `from pathlib_extensions.<module> import *` statements without defining `__all__`. Python binds the imported submodule objects on `pathlib_extensions`, so `from pathlib_extensions import *` exports `naming`, `overwrite`, `prepare`, `publication` and `staging`, contradicting [DESIGN.md](DESIGN.md#d1). Because the package also ships no `py.typed` marker, PEP 561 type checkers ignore its annotations when installed in `site-packages`.
- **Reproduce:**

```sh
python -c "ns={}; exec('from pathlib_extensions import *', ns); print([k for k in ('naming','overwrite','prepare','publication','staging') if k in ns])"
```

- **Observed result:** Prints `['naming', 'overwrite', 'prepare', 'publication', 'staging']`. For PEP 561, copying `pathlib_extensions` into a fresh virtual environment's `site-packages` and running `mypy --config-file /dev/null --python-executable <venv>/bin/python app.py` from outside the repository fails with `error: Skipping analyzing "pathlib_extensions": module is installed, but missing library stubs or py.typed marker [import-untyped]`. Adding an empty `py.typed` file makes `mypy --strict` pass.
- **Fix direction:** Define `__all__` in `pathlib_extensions/__init__.py` from the submodule `__all__` exports, add an empty `pathlib_extensions/py.typed` (confirm wheel inclusion with `pip wheel`) and add one package-level export test verifying `__all__` excludes submodule names.

#### 6. Non-blocking — `replace_os_reserved_chars` and `build_filename` do not handle NUL (`\0`)

- **Locations:** `pathlib_extensions/naming.py:10`, `pathlib_extensions/naming.py:15-17`, `pathlib_extensions/naming.py:190-221`, compared with `pathlib_extensions/staging.py:94`.
- **Cause:** `_RESERVED_CHARS = re.compile(r'[\\/*?:"<>|]')` omits `\0` despite claiming `"Should work on Windows, Linux, and macOS."` `StagedFile.__init__` explicitly rejects `\0`, creating an inconsistency inside the package.
- **Reproduce:**

```sh
python -c "import pathlib_extensions as pe; print(repr(pe.replace_os_reserved_chars('a\x00b')), repr(pe.build_filename('a\x00b', '.mp4')))"
```

- **Observed result:** Prints `'a\x00b' 'a\x00b.mp4'`, which raises `ValueError: embedded null byte` on every OS when used as a path.
- **Fix direction:** Changing `_RESERVED_CHARS` or raising `ValueError` is user-visible ([AGENTS.md](AGENTS.md#public-interfaces)), so confirm the contract with the user before changing it.

#### 7. Non-blocking — Several `StagedFile` invariants are tested only through deprecated `publication` tests

- **Locations:** `tests/test_publication.py:37-43`, `tests/test_publication.py:57-63`, `tests/test_publication.py:282-310`, `tests/test_publication.py:361-379`, compared with `tests/test_staging.py`.
- **Cause:** `pathlib_extensions/publication.py` only wraps private helpers of `staging.py`, yet five `staging` behaviors are tested only in `tests/test_publication.py` and never through `StagedFile`:
  - Special permission bits (`0o2640` SGID preservation), whereas `tests/test_staging.py` tests only `0o640`.
  - Dangling-symlink target parent creation (`link -> missing/real.bin`).
  - `RENAME` skipping a mix of file, directory and dangling symlink (`hello.1..3.mp4` to `hello.4.mp4`).
  - `RENAME` raising `ValueError` when no numbered name fits in 255 bytes (`'a' + '.x' * 127`).
  - End-to-end `OverwritePolicy.RENAME.resolve` followed by a race producing `movie.1.1.mp4`.
- **Impact:** Retiring the deprecated `publication` module later ([DESIGN.md](DESIGN.md#d5)) would silently drop coverage for those `StagedFile` invariants.
- **Fix direction:** Add direct `StagedFile` tests for all five behaviors in `tests/test_staging.py`.

#### 8. Non-blocking — `pyproject.toml` `addopts` duplicates `check_coverage.py` and breaks single-file `pytest` runs

- **Location:** `pyproject.toml:45`.
- **Cause:** `addopts = "--cov=pathlib_extensions --cov-report=term-missing --cov-fail-under=90"` duplicates `.agents/tools/check_coverage.py`, which already passes `--cov=pathlib_extensions` and enforces 90% statement coverage and 90% branch coverage per file and in total.
- **Reproduce:** Run `pytest -q tests/test_naming.py`. All 102 tests pass, then pytest exits 1 with `ERROR: Coverage failure: total of 36 is less than fail-under=90`.
- **Fix direction:** Remove `--cov=pathlib_extensions --cov-report=term-missing --cov-fail-under=90` from `[tool.pytest.ini_options].addopts`, keeping `[tool.coverage.run] branch = true` and `check_coverage.py` as the single coverage gate.

#### 9. Nit — `scripts/update-dependencies.sh` is unused and fails in this `pip`-based setup

- **Location:** `scripts/update-dependencies.sh:38-41`.
- **Cause:** Synced from `agent-workflow-common` `v5.9.0`, the script runs `uv lock` and `uv sync --locked`. [T1 (shared workflow install)](tasks/closed/T1.md) excluded `uv` and `uv.lock`, and `command -v uv` prints nothing in the dev container.
- **Fix direction:** Either adopt `uv` and `uv.lock` (see Strategic proposal 1) or document in [README.md](README.md) that this project uses `pip` and leaves `scripts/update-dependencies.sh` unused.

#### 10. Nit — `StagedFile` under `RENAME` hardcodes a 255-byte limit and unbounded numbering

- **Location:** `pathlib_extensions/staging.py:262-280` (`_link_to_free_name`).
- **Cause:** `_link_to_free_name` calls `get_numbered_path(target, number)` with the default `max_length=255` (`staging.py:276`) and loops `while True` (`staging.py:271`) with no `max_attempts`, whereas `OverwritePolicy.RENAME.resolve` (`pathlib_extensions/overwrite.py:163`) lets callers set both `max_length` and `max_attempts`. Callers targeting shorter-limit filesystems (such as eCryptfs at 143 bytes) cannot pass `max_length` to `StagedFile`.
- **Fix direction:** Confirm with the user whether to add optional `max_length` and `max_attempts` parameters to `StagedFile` (a user-visible signature change) or document the 255-byte default explicitly in `StagedFile`'s docstring.

#### 11. Nit — Uncompleted T2 rebuild host check is not tracked in `tasks/TODO.md`

- **Locations:** [T2 (CLI persistence)](tasks/closed/T2.md#host-checks), [tasks/TODO.md](tasks/TODO.md).
- **Cause:** T2 records one remaining host check for the next container rebuild: verifying Claude Code, Codex and Antigravity CLI keep logins and sessions without copying state, after Antigravity CLI's first sign-in. However, `tasks/TODO.md` lists nothing open or deferred.
- **Fix direction:** Track the remaining host check in `tasks/TODO.md` or complete it on the next rebuild and update `T2.md`.

#### 12. Nit — Minor hygiene drift in older tests and the dev-container hook

- **Locations:** `tests/test_naming.py:10-124`, `tests/test_prepare.py:28-192`, `tests/test_overwrite.py:25-105`, `.devcontainer/postCreateCommand.sh:3`, `.devcontainer/devcontainer.json:26`.
- **Details:** Older test functions in those line ranges omit the one-line docstrings and behavioral names that [tests/README.md](tests/README.md#layout) requires. In `.devcontainer/postCreateCommand.sh:3`, the comment says `deployment dependencies are installed as root, but current user is vscode`, whereas they are development dependencies installed as `vscode` into `~/.local`. In `.devcontainer/devcontainer.json:26`, `postCreateCommand` runs `chmod +x .devcontainer/postCreateCommand.sh`, even though `git ls-files -s` already records mode `100755`.

### Strategic proposals

1. **Move dev-container dependency installation into a project virtual environment (or adopt `uv` and `uv.lock`):** Create a `.venv` in `.devcontainer/postCreateCommand.sh` (or switch to `uv sync` with `uv.lock`). This resolves Finding 2 (`mutate.py` under isolated `HOME`), makes `scripts/update-dependencies.sh` work as [the Python guide](.agents/languages/python.md#updating-dependencies) describes and pins development tools deterministically.
2. **Make `README.md` user-facing:** `pyproject.toml:8` publishes [README.md](README.md) as the package's `long_description`, yet it currently covers only dev-container volumes and gates with no user installation instructions, feature summary or code examples. Add a concise usage overview (`build_filename`, `prepare_output_file`, `OverwritePolicy.resolve` and `StagedFile`) above the development section.
3. **Deduplicate test scaffolding and relax `pyproject.toml` `addopts`:** Remove `--cov` and `--cov-fail-under=90` from `addopts` (Finding 8) so focused `pytest` runs succeed out of the box. Move `requires_permission_enforcement` and the `restrict` fixture from `tests/test_prepare.py:9-26` into `tests/conftest.py` to remove 14 repeated `skipif` decorators and manual `chmod(0o700)` teardown blocks across all five test modules.
4. **Align public API contracts and platform claims in `DESIGN.md`:** Implement Finding 5 (`__all__` in `pathlib_extensions/__init__.py` and `pathlib_extensions/py.typed`), backed by one package-level export test that replaces scattered per-function export tests. Record explicit decisions in [DESIGN.md](DESIGN.md) on `str | Path` for `OverwritePolicy.resolve` and `StagedFile`, and on inheriting `OverwritePolicy` from `enum.StrEnum` (under `(str, Enum)`, `str(OverwritePolicy.ALWAYS)` is `'OverwritePolicy.ALWAYS'`). Also decide whether Windows support in `pathlib_extensions/naming.py:17` should be tested in CI or narrowed to POSIX.
5. **Migrate unique `staging` edge-case tests out of `test_publication.py`:** Port the five `StagedFile` cases listed in Finding 7 into `tests/test_staging.py`. Trim `tests/test_publication.py` to deprecation-warning and wrapper-forwarding checks to remove roughly 200 lines of duplicated test maintenance and protect `StagedFile` when D5 deprecations are retired.

### Verification and limits

- **Read:** Every tracked source, test, documentation, workflow, dev-container, task and configuration file in `HEAD` (`4f07639`), plus the synced tools (`sync.py`, `conformance.py`, `check_docs.py`, `check_coverage.py`, `dispatch.py` and `mutate.py`).
- **Gates in scratch clone (Python 3.15.0, `PYTHONPATH` set to clone):** Ran `sync.py --check` (259 ms), `check_docs.py` (269 ms, 21 files, 0 problems), `ruff check .` (13 ms) and `mypy .` (1679 ms, 12 files). `check_coverage.py` took 1719 ms with 339 passed, 100.0% statement coverage and 99.2% branch coverage (sole uncovered branch `overwrite.py:107->exit`). Total wall time was 3.94 seconds.
- **Behavioral probes in scratch:** Tested `prepare_input_dir`, `prepare_input_file`, `prepare_output_dir`, `prepare_output_file`, `OverwritePolicy.resolve` and `StagedFile` under a `0o600` unsearchable ancestor, a regular-file ancestor, a symlink loop and a dangling symlink. Also verified `with_suffix` replacement, `\0` handling in `naming`, `from pathlib_extensions import *` leakage and `str(OverwritePolicy.ALWAYS)`.
- **Environment and test probes in scratch:** Ran `mutate.py` against `HEAD` (confirmed exit 2 `No module named pytest` due to `~/.local` user site-packages). Ran a manual scratch mutant dropping `p = p.with_suffix(with_suffix)` in `prepare_input_file` (survived: all 38 tests passed). Verified read-only checkout failures in `tests/test_prepare.py` (2 failed), single-file `pytest tests/test_naming.py` failure (exit 1 on coverage threshold), downstream `mypy` with and without `py.typed` in an external virtual environment, `codex exec --help` support for `--effort` and absence of `uv`.
- **Unchecked:** Live GitHub Actions runs across Python 3.11 through 3.14, macOS and Windows filesystems, and container rebuild host checks (no Docker daemon in the container).
- **Cleanup:** All scratch directories were created under `/tmp` and removed on exit via `trap`, and no background processes remain.
