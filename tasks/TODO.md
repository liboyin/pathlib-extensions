# TODO — Open work

This file holds the recommended order, the constraints that several tasks share, the index of open tasks and the index of deferred findings. [README.md](README.md) owns how tasks are recorded, bounded and closed.

## Recommended order

These tasks plan the strategic proposals of the [project review](../project-reviews.md#strategic-proposals). Each one names the decisions that it needs from the user.

1. T4 (public contracts) comes first, because its changes are cheapest before a first release.
2. T5 (duplicated tests) comes next. The user's decision on the deprecated API sets its size.
3. T6 (README for users) follows T4 and T5, so that it describes the final API.
4. T7 (uv) is independent of the others.

## Shared constraints

None.

## Open tasks

- [T4](open/T4.md) (high): Align the public contracts with their platform and type claims
- [T5](open/T5.md) (medium): Remove duplicated test code
- [T6](open/T6.md) (medium): Write a README for users of the package
- [T7](open/T7.md) (low): Decide whether to manage the development environment with uv

## Deferred findings

- Two host checks need a rebuild of the dev container: `~/.venv/bin` comes first on `PATH`, and all three agent CLIs keep their logins and sessions. [T3](closed/T3.md#host-checks) describes both. Revisit at the next rebuild, and remove this line when both pass.
- `prepare_output_file` does not check an entry that the creation of a missing directory before a `..` reveals. [T3](closed/T3.md#review) deferred it. Revisit when `prepare_output_file` changes, or when a caller meets it.
