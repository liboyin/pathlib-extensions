# Design

This file owns the product requirements, the architecture, the product contracts, the design rationale and the user's accepted decisions. The docstrings own the exact contract of each function and class.

## 1. Requirements

`pathlib-extensions` gives Python programs small helpers that make `pathlib` easier to use for file names and for safe output:

- Build, truncate and number file names within a byte limit, without breaking a UTF-8 character or an extension. A built name is valid on every supported OS.
- Check and prepare input and output paths, with an exception that names the actual problem.
- Decide before any expensive work whether a file may be written, and where.
- Write a file so that an interrupted program leaves the destination untouched.

It supports Linux, macOS and Windows.

## 2. Architecture

The library is one package at the root of the repository, `pathlib_extensions`. It has no command line and no configuration.

| Module | Responsibility |
|---|---|
| `naming` | Transforms file names. Only `get_first_available_path` reads the filesystem. |
| `prepare` | Checks input and output paths, and creates output directories. |
| `overwrite` | Decides what happens to an existing destination, through `OverwritePolicy`. |
| `staging` | Holds `StagedFile`, which stages a file beside its destination and publishes it on success. |

`OverwritePolicy.resolve` answers with a snapshot. `StagedFile` therefore enforces the policy again when it publishes.

| Policy | How `StagedFile` publishes |
|---|---|
| `ALWAYS` | It atomically replaces the target and keeps the target's permission bits. |
| `NEVER` | It takes the target's name in one step that never replaces a file. If a file appeared meanwhile, that file stays. |
| `RENAME` | It takes the target's name in the same way. If an entry is already there, it uses the first free numbered name. |

The step that never replaces a file is a hard link on Linux and macOS, and a rename on Windows ([D9](#d9)).

## 3. Decisions

D1 to D4 restate decisions that the commit history and the earlier AGENTS.md already held.

<a id="d1"></a>**D1: the public API is what each module exports in `__all__`, re-exported from the package.** Callers import from `pathlib_extensions`, not from its modules, so a module can be renamed without a breaking change. Commit `6b7c8ac` recorded this on 2026-10-18.

<a id="d2"></a>**D2: the library has no runtime dependency and supports Python 3.11 and later.** Python 3.10 reached its end of life in October 2026. Commits `212c185` and `179ad5a` recorded this on 2026-10-18.

<a id="d3"></a>**D3: messages go through module loggers at the level INFO.** The library sets no handler and no level, because the application owns them. Commit `b625087` recorded this on 2026-10-24.

<a id="d4"></a>**D4: publication never replaces a competing file silently, unless the caller opts in.** On Linux and macOS, `NEVER` and `RENAME` need hard links, and neither falls back to a copy. [D9](#d9) describes Windows.

- With `rename_fallback`, `NEVER` checks the target and then renames the stage. A caller that opts in accepts that a file which appears between the two steps is replaced.
- Publication protects against an interrupted process, not against a power loss. Nothing is flushed with `fsync`.
- Commits `354f050` (2026-10-22) and `f9adcc8` (2026-11-17) recorded this.

<a id="d5"></a>**D5: `OverwriteMode`, its helpers and the `publication` module are removed.** `OverwritePolicy` and `StagedFile` replaced them. They were deprecated on 2026-10-23, in commit `c679a0e`. The user decided on 2026-12-26 to delete them, so version 1.0.0 ships without them ([T5](tasks/closed/T5.md)).

<a id="d6"></a>**D6: the project follows the shared workflow of `agent-workflow-common`.** The user asked for the install on 2026-12-25. [T1](tasks/closed/T1.md) holds the record.

- The package lies at the root of the repository, because the shared Python tools support no `src/` layout. The import name and the public API stay the same.
- `.python-version` pins the Python of the dev container. CI tests every supported minor version, and each job replaces the pin with its own version, so every version passes the same gates.

<a id="d7"></a>**D7: the dev container installs the agent CLIs with the shared script and keeps their state on named volumes.** The user accepted this on 2026-12-25. [T2](tasks/closed/T2.md) holds the record.

- Before this change, each rebuild deleted the logins and the sessions of the CLIs, and one failed installer left the later CLIs missing.
- The volumes belong to this project alone, so an agent in another project cannot read its logins and sessions.
- [install-agent-clis.sh](.agents/README.md#install-agent-clissh) describes what the script and the container's configuration each own.

The user accepted D8 to D14 on 2026-12-26.

<a id="d8"></a>**D8: every public function and class that takes a path accepts `str` and `Path`.** Before, `OverwritePolicy.resolve` accepted a `str` under one policy only. `OverwritePolicy` is a `StrEnum`, so it formats as its value, such as `always`, which suits a command-line option. [T4](tasks/closed/T4.md) holds the record.

<a id="d9"></a>**D9: Windows is a supported platform, because the package has users there.** CI runs the tests on it. [T4](tasks/closed/T4.md) holds the experiments behind these rules:

- `StagedFile` publishes under `NEVER` and `RENAME` with a rename, which never replaces an entry on Windows. A hard link would fail on FAT, and it would leave a second link to a read-only file that Windows refuses to delete.
- The stage directory inherits the access rules of its parent. The private directory of `tempfile.mkdtemp` would lock other users out of the published file, because a moved file keeps its rules.
- `ALWAYS` fails with `PermissionError` while another program has the target open. The library does not retry, because it cannot know how long that lasts.
- Permission checks see only the read-only attribute of a file. They do not evaluate access control lists.

<a id="d10"></a>**D10: `build_filename` returns the same name on every OS, and that name is valid on Windows.** A file often moves between systems, so a rule for Windows alone would only delay the failure. The rule replaces control characters, drops trailing dots and spaces, and changes the names of devices. `truncate_filename` never changes a name that fits the limit, because a caller may have to match an existing file.

<a id="d11"></a>**D11: uv manages the development environment, and `uv.lock` pins it.** The user's other projects already use uv. The lock pins only development tools, because the library has no runtime dependency. [T7](tasks/closed/T7.md) holds the record.

<a id="d12"></a>**D12: the license is AGPL-3.0.** The package metadata says `AGPL-3.0-only`, because the user named no later version.

<a id="d13"></a>**D13: a release is an annotated Git tag on `main`, and users install from it.** [README.md](README.md#make-a-release) owns the procedure, which follows the one of `agent-workflow-common`. [T6](tasks/closed/T6.md) holds the record.

- The package is not on PyPI, where another author's package already has the name `pathlib-extensions`.
- A draft pull request runs CI before the release reaches `main`. It is never merged on GitHub, so `main` and the tag name the exact commit that was reviewed.

<a id="d14"></a>**D14: the image of the dev container installs the GitHub CLI with `gh_install.sh` of [docker-build-common](https://github.com/liboyin/docker-build-common).** The release procedure needs `gh`, and several projects of the user share this helper. The build pins the helper at a release tag. The login of `gh` survives a rebuild on the volume of [D7](#d7), as in `youtube-collector`. [T8](tasks/closed/T8.md) holds the record.
