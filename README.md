# pathlib-extensions

[![Python Tests](https://github.com/liboyin/pathlib-extensions/actions/workflows/python-tests.yml/badge.svg?branch=main&event=push)](https://github.com/liboyin/pathlib-extensions/actions/workflows/python-tests.yml)

Small helpers for Python's `pathlib`: build file names that are safe on every OS, check paths before use, and write files without damage to an existing one. The library has no dependencies. It supports Python 3.11 and later on Linux, macOS and Windows.

## Install

Install a release from its Git tag. [CHANGELOG.md](CHANGELOG.md) lists the releases.

```sh
uv add "git+https://github.com/liboyin/pathlib-extensions@v1.0.0"
```

With pip, run `pip install "git+https://github.com/liboyin/pathlib-extensions@v1.0.0"`.

**Do not install it by its name alone.** On PyPI, `pathlib-extensions` is a different package by another author. A project that depends on this library must therefore name the Git address too:

```toml
[project]
dependencies = ["pathlib-extensions @ git+https://github.com/liboyin/pathlib-extensions@v1.0.0"]
```

## Use

Import every name from `pathlib_extensions`. The docstrings give the exact behavior and the exceptions of each one.

| Task | Names |
|---|---|
| Build a safe file name from free text | `build_filename`, `replace_os_reserved_chars` |
| Shorten or number a file name, and keep its extension | `truncate_filename`, `get_numbered_path`, `get_first_available_path`, `get_extension_suffix` |
| Check a path before you read from it or write to it | `prepare_input_file`, `prepare_input_dir`, `prepare_output_file`, `prepare_output_dir` |
| Decide what happens to an existing file | `OverwritePolicy` |
| Write a file so that a failure leaves no partial result | `StagedFile` |

**Build a file name.** Only the title is shortened. The tag and the extension always stay whole:

```python
from pathlib_extensions import build_filename

build_filename('AC/DC: Live?', '.mp4', tag=' [abc123]')    # 'AC_DC_ Live_ [abc123].mp4'
build_filename('x' * 300, '.mp4', tag=' [abc123]')         # 255 bytes, and still ends in ' [abc123].mp4'
build_filename('nul', '.txt')                              # 'nul_.txt', because Windows reserves 'nul.txt'
```

**Check a path.** Each function returns a `Path`, or raises an exception that names the problem:

```python
from pathlib_extensions import prepare_input_file, prepare_output_file

source = prepare_input_file('notes.md', check_suffix='.md')    # it must exist and be readable
target = prepare_output_file('build/html/notes.html')          # creates build/html, but not the file
```

**Write a file safely.** `resolve` decides before the work starts, and `StagedFile` publishes the finished file:

```python
from pathlib_extensions import OverwritePolicy, StagedFile

policy = OverwritePolicy('rename')            # or 'always' or 'never', such as from a command-line option
target = policy.resolve('report.txt')         # report.1.txt if report.txt exists
if target is not None:                        # None means that 'never' keeps the existing file
    with StagedFile(target, policy) as staged:
        staged.path.write_text('finished')    # an exception here leaves no report behind
    print(staged.published)
```

Two limits matter most. Under `never` and `rename`, Linux and macOS need a filesystem with hard links. On Windows, `always` fails while another program has the old file open. The docstring of `StagedFile` describes both.

The library logs its decisions at the level INFO, under the logger `pathlib_extensions`.

## License

[AGPL-3.0](LICENSE).

## Development

Development happens in the dev container of this repository. Its [image](.devcontainer/Dockerfile) holds Python and the GitHub CLI, `gh`. The image takes the install script of `gh` from [docker-build-common](https://github.com/liboyin/docker-build-common), so a build needs access to GitHub.

The creation hook installs two things:

- The package in editable mode, with the development dependencies that `uv.lock` pins, in the virtual environment `~/.venv`. To repeat that step, run `uv sync --locked`.
- Claude Code, Codex and Antigravity CLI. To repeat that step, run `scripts/install-agent-clis.sh`.

The container puts `~/.venv/bin` first on `PATH`, so `python`, `pytest` and the gates use that environment. It lies outside the checkout, so a rebuild never touches an environment that the host keeps there.

To move the development dependencies to newer versions, run [scripts/update-dependencies.sh](scripts/update-dependencies.sh). [The Python guide](.agents/languages/python.md#updating-dependencies) describes it.

Two Docker volumes keep the logins, settings and sessions of the three agent CLIs, and the login of `gh`, across rebuilds of the container. Sign in to each one once for this project.

For `gh`, run `gh auth login --git-protocol ssh`, and decline the offer to generate or upload an SSH key. Git then keeps using the SSH configuration of the host. With HTTPS, `gh` would try to change `~/.gitconfig`, which is read-only here.

| Volume | Mount point | State |
|---|---|---|
| `pathlib-extensions_dev_persist` | `~/persist` | Claude Code in `claude/`, through `CLAUDE_CONFIG_DIR`, Codex in `codex/`, through `CODEX_HOME`, and `gh` in `gh/`, through `GH_CONFIG_DIR` |
| `pathlib-extensions_dev_gemini` | `~/.gemini` | Antigravity CLI |

The volumes stay on one machine. If you delete a volume, its logins and sessions are gone. The container has no keyring, so `gh` keeps its token there as plain text, which only your user can read.

Run the gates before a commit:

```sh
scripts/run-gates.sh
```

- The script checks the synced workflow files and the documentation. It then runs Ruff, mypy and pytest with the coverage gate.
- The coverage gate refuses a Python version that [.python-version](.python-version) does not pin. CI runs the same script on every supported version.
- CI also runs the tests on Windows and macOS, with the oldest and the newest supported version.
- For a quick run of the tests alone, use `pytest`, or `pytest tests/test_naming.py` for one file. It measures no coverage. Reproduce a failure that depends on the order with the printed seed, as in `pytest --randomly-seed=<seed>`.

[AGENTS.md](AGENTS.md) and [WORKFLOW.md](WORKFLOW.md) own the rules for a change, and [DESIGN.md](DESIGN.md) owns the design. WORKFLOW.md and the other shared files come from [agent-workflow-common](https://github.com/liboyin/agent-workflow-common). To update them, follow [Conform to the release](.agents/README.md#conform-to-the-release).

## Make a release

A release is an annotated Git tag `vMAJOR.MINOR.PATCH` on `main`. The procedure follows the one of `agent-workflow-common`. It needs `gh`, signed in to an account that can write to the repository. [AGENTS.md](AGENTS.md#releases-and-tags) owns the approval rules.

1. Prepare the release on a branch named `release/vMAJOR.MINOR.PATCH`, from local `main`.
   - Set the version in `pyproject.toml`, and run `uv lock`. Update the tags in [Install](#install).
   - Rename `## Unreleased` in [CHANGELOG.md](CHANGELOG.md) to the version.
   - Put the preparation in the candidate of the last change that the release ships, so that one review covers both.
2. Run the gates and complete the [review procedure](.agents/skills/adversarial-review/SKILL.md#procedure) up to its evidence commit.
3. With the user's approval, push the release branch and open a draft pull request. CI tests it, and every job must pass on the evidence commit.

   ```sh
   gh pr create --draft --repo github.com/liboyin/pathlib-extensions --base main --head release/vMAJOR.MINOR.PATCH
   gh pr checks release/vMAJOR.MINOR.PATCH --repo github.com/liboyin/pathlib-extensions
   ```

   - If a job never got a machine, rerun it on the same commit. If a job fails for another reason, fix the cause in a new commit, and return to step 2 for a follow-up review.
   - Never merge the pull request on GitHub. Each of its merge methods creates a new commit, so `main` and the tag would not point to the reviewed one.
4. Land the evidence commit on local `main` with `worktree_gates.py land`. With the user's approval, push `main`. GitHub then marks the pull request as merged.
5. With the user's approval, create the tag with `git tag -a vMAJOR.MINOR.PATCH <evidence-sha>`. Its message summarizes the release and points to its section in CHANGELOG.md. Check that `main` on GitHub and the tag name the same commit.
6. With the user's approval, push the tag. Then install the release from it in an empty environment, and import the package.
7. Delete the release branch, locally and on GitHub.
