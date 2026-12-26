# TODO — Open work

This file holds the recommended order, the constraints that several tasks share, the index of open tasks and the index of deferred findings. [README.md](README.md) owns how tasks are recorded, bounded and closed.

## Recommended order

No task is open.

## Shared constraints

No constraint is shared.

## Open tasks


## Deferred findings

- Three host checks need a rebuild of the dev container. The image builds, `gh` runs and it keeps its login ([T8](closed/T8.md#host-checks)). `uv` runs and `~/.venv/bin` comes first on `PATH` ([T7](closed/T7.md#host-checks)). All three agent CLIs keep their logins and sessions ([T3](closed/T3.md#host-checks)). Revisit at the next rebuild, and remove this line when all pass.
- `truncate_filename` and `get_numbered_path` can cut a name down to that of a Windows device, such as `NUL` ([T4](closed/T4.md#review-of-the-later-decision)). Revisit when a caller sets a limit of a few bytes, or when the truncation in `naming` changes.
