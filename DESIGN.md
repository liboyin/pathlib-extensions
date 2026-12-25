# Design

This file owns the product requirements, the architecture, the product contracts, the design rationale and the user's accepted decisions. The docstrings own the exact contract of each function and class.

## 1. Requirements

`pathlib-extensions` gives Python programs small helpers that make `pathlib` easier to use for file names and for safe output:

- Build, truncate and number file names within a byte limit, without breaking a UTF-8 character or an extension.
- Check and prepare input and output paths, with an exception that names the actual problem.
- Decide before any expensive work whether a file may be written, and where.
- Write a file so that an interrupted program leaves the destination untouched.

## 2. Architecture

The library is one package at the root of the repository, `pathlib_extensions`. It has no command line and no configuration.

| Module | Responsibility |
|---|---|
| `naming` | Transforms file names. Only `get_first_available_path` reads the filesystem. |
| `prepare` | Checks input and output paths, and creates output directories. |
| `overwrite` | Decides what happens to an existing destination, through `OverwritePolicy`. It also holds the deprecated `OverwriteMode` helpers. |
| `staging` | Holds `StagedFile`, which stages a file beside its destination and publishes it on success. |
| `publication` | Holds deprecated wrappers around the private helpers of `staging`. |

`OverwritePolicy.resolve` answers with a snapshot. `StagedFile` therefore enforces the policy again when it publishes.

| Policy | How `StagedFile` publishes |
|---|---|
| `ALWAYS` | It atomically replaces the target and keeps the target's permission bits. |
| `NEVER` | It creates a hard link, which never replaces a file. If a file appeared meanwhile, that file stays. |
| `RENAME` | It creates a hard link at the target. If an entry is already there, it uses the first free numbered name. |

## 3. Decisions

D1 to D5 restate decisions that the commit history and the earlier AGENTS.md already held.

<a id="d1"></a>**D1: the public API is what each module exports in `__all__`, re-exported from the package.** Callers import from `pathlib_extensions`, not from its modules, so a module can be renamed without a breaking change. Commit `6b7c8ac` recorded this on 2026-10-18.

<a id="d2"></a>**D2: the library has no runtime dependency and supports Python 3.11 and later.** Python 3.10 reached its end of life in October 2026. Commits `212c185` and `179ad5a` recorded this on 2026-10-18.

<a id="d3"></a>**D3: messages go through module loggers at the level INFO.** The library sets no handler and no level, because the application owns them. Commit `b625087` recorded this on 2026-10-24.

<a id="d4"></a>**D4: publication never replaces a competing file silently, unless the caller opts in.** `NEVER` and `RENAME` need hard links, and neither falls back to a copy.

- With `rename_fallback`, `NEVER` checks the target and then renames the stage. A caller that opts in accepts that a file which appears between the two steps is replaced.
- Publication protects against an interrupted process, not against a power loss. Nothing is flushed with `fsync`.
- Commits `354f050` (2026-10-22) and `f9adcc8` (2026-11-17) recorded this.

<a id="d5"></a>**D5: `OverwriteMode`, its helpers and the `publication` module are deprecated.** `OverwritePolicy` and `StagedFile` replace them. Each deprecated call emits one `DeprecationWarning`, and every export stays until the user decides to remove it. Commit `c679a0e` recorded this on 2026-10-23.

<a id="d6"></a>**D6: the project follows the shared workflow of `agent-workflow-common`.** The user asked for the install on 2026-12-25. [T1](tasks/closed/T1.md) holds the record.

- The package lies at the root of the repository, because the shared Python tools support no `src/` layout. The import name and the public API stay the same.
- `.python-version` pins the Python of the dev container. CI tests every supported minor version, and each job replaces the pin with its own version, so every version passes the same gates.

<a id="d7"></a>**D7: the dev container installs the agent CLIs with the shared script and keeps their state on named volumes.** The user accepted this on 2026-12-25. [T2](tasks/closed/T2.md) holds the record.

- Before this change, each rebuild deleted the logins and the sessions of the CLIs, and one failed installer left the later CLIs missing.
- The volumes belong to this project alone, so an agent in another project cannot read its logins and sessions.
- [install-agent-clis.sh](.agents/README.md#install-agent-clissh) describes what the script and the container's configuration each own.
