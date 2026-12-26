# TODO — Open work

This file holds the recommended order, the constraints that several tasks share, the index of open tasks and the index of deferred findings. [README.md](README.md) owns how tasks are recorded, bounded and closed.

## Recommended order

No task is open.

## Shared constraints

- Do not create the tag `v1.0.0` before the user confirms that `podcast-transcript` no longer uses `OverwriteMode`. [T5](closed/T5.md#callers-in-the-users-other-projects) lists the callers. Remove this line when the user confirms it.

## Open tasks


## Deferred findings

- Three host checks need a rebuild of the dev container. The image builds, `gh` runs and it keeps its login ([T8](closed/T8.md#host-checks)). `uv` runs and `~/.venv/bin` comes first on `PATH` ([T7](closed/T7.md#host-checks)). All three agent CLIs keep their logins and sessions ([T3](closed/T3.md#host-checks)). Revisit at the next rebuild, and remove this line when all pass.
