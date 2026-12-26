This file owns the working principles of this project and the standards that every change must meet.

- All agents MUST read [WORKFLOW.md](WORKFLOW.md), and follow it, this file and the user's explicit instructions.
- Platform instructions with a higher priority prevail.
- The capitalized requirement words, such as MUST and MAY, have the meanings that BCP 14 (RFC 2119 and RFC 8174) defines.

# This Project

This is a small, dependency-free library of helpers for Python's `pathlib`. The sections below add what is specific to it.

## Environment

- Development happens in the repository's dev container, with the harness permissions set to Full Access or bypass.
- If you do not run in a Docker container, stop and confirm with the user before you continue.

## Documents

- [DESIGN.md](DESIGN.md) owns the product requirements, the architecture and the user's accepted decisions.
- [pyproject.toml](pyproject.toml) owns the package metadata, the supported Python versions, the development dependencies, and the pytest, mypy and Ruff settings.
- [.github/workflows/python-tests.yml](.github/workflows/python-tests.yml) owns the matrix of Python versions and platforms that CI tests.
- [CHANGELOG.md](CHANGELOG.md) owns the list of changes that a user of the package can see.

## Public interfaces

The public API is what each module exports in `__all__`, re-exported from [`pathlib_extensions`](pathlib_extensions/__init__.py) ([D1](DESIGN.md#d1)).

- A change to an exported name, a signature, a return value, a raised exception, path semantics, a filesystem side effect or a logged message is user-visible.
- Confirm each breaking change with the user before you implement it.
- A user-visible change adds its lines to `## Unreleased` in [CHANGELOG.md](CHANGELOG.md), in the same commit.
- Library code MUST run on every Python version in `requires-python` and in the CI matrix. Do not use newer syntax or a newer standard-library feature unless the user confirms a support change.
- Do not add a runtime dependency without the user's confirmation.
- The library MUST work on Linux, macOS and Windows ([D9](DESIGN.md#d9)). Filesystem behavior is not portable by assumption. Verify an assumption about a Python version, a platform or a filesystem by experiment, or against documentation for that version.
- A new or changed docstring MUST use the Google style.

## Gates

`scripts/run-gates.sh` is the default script with one change: `mypy .` checks the tests too, not only the package. CI runs the script on Linux with every Python version of its matrix, and each job first writes its own version to `.python-version` ([D6](DESIGN.md#d6)). On Windows and macOS, CI runs only the tests.

## Tests

- No test reaches an external service, a real user file, or the Git and SSH configuration of the host.
- These high-impact invariants need mutation evidence: overwrite decisions, staged publication, permission handling and directory creation.
- [tests/README.md](tests/README.md) owns the conventions for writing tests. Read it before you add or change one.

## Review

The project uses Claude Code, Codex and Antigravity CLI as main harnesses. Every formal review uses Codex.

- Under Codex, the main agent starts the reviewer as a Codex subagent.
- Under Claude Code or Antigravity CLI, `dispatch.py` runs the Codex CLI without its sandbox, in the dev container. The user accepted that on 2026-10-18.
- If you are not sure whether a change is non-trivial, review it.

## Releases and tags

- [README.md](README.md#make-a-release) describes the release procedure.
- A release is an annotated tag `vMAJOR.MINOR.PATCH` on `main`. Users install the package by its tag, so a tag MUST NOT move once it is pushed.
- Ask the user before you create a tag, and before every push. One question MAY cover several of these actions if it names each action, its target and the tag's message.

## Safety

- The host data is every real user file and all mounted data outside the repository. It includes the Git and SSH configuration that the dev container mounts at `~/.gitconfig` and `~/.ssh`. The volumes at `~/persist` and `~/.gemini` hold the logins and sessions of the agent CLIs and of the GitHub CLI `gh`, and they are host data too. No development run or test run reads or writes host data.
- Git itself MAY use the Git and SSH configuration for the version control operations that the user authorized. Each agent CLI and `gh` MAY use its own state.
- A destructive operation on user data needs the user's explicit authorization.
- Never read a `.env` file. Treat credentials as secrets: do not echo, log, commit or transmit them.
