# Review Profile

This file names the review focus areas and the scratch-copy safety rules of this project. The [review skill](skills/adversarial-review/SKILL.md) tells the reviewer to read it. It is local to this project, and a sync never touches it.

## Focus areas

- **File names:** UTF-8 byte limits, character boundaries and the handling of suffixes.
- **Overwrite decisions:** which existing entry is kept, replaced or avoided under each policy.
- **Links:** the behavior of symlinks, dangling symlinks and hard links.
- **Permissions:** the preservation of permission bits, and the checks of read, write and search access.
- **Publication:** races with a competing file, and the cleanup after a failure or an interruption. Distinguish an atomic replacement from durability after a power loss.
- **Compatibility:** the public API, and support for every Python version in `requires-python`.
- **Platforms:** the behavior on Windows and macOS, which differs in names, links, permissions and open files.

## Risk appetite

Classify findings against realistic use of this project:

- A finding is Blocking only if realistic use can corrupt or lose data, break a public contract, weaken security or certify the wrong work.
- A finding that needs an unusual environment outside this project's documented assumptions is at most Non-blocking.
- A visible failure that stops clearly and succeeds on a retry after a fix is at most Non-blocking.

## Scratch-copy safety

- A scratch copy does not isolate settings, services or host data. The safety rules of [AGENTS.md](../AGENTS.md#safety) apply to every scratch run.
- Before a mutant runs, confirm that the selected test owns every path that the mutant can reach, even if the mutant bypasses validation. This includes the destinations and the targets of links.
- A mutant of an overwrite or publication rule MUST perform the side effect, such as replacing a file that the policy keeps. A mutant that only prepares it proves nothing.
- The editable install points to the original checkout. `mutate.py` sets `PYTHONPATH` to the scratch copy. A run by hand MUST do the same, or it tests the original code and every mutant seems to survive.
- If a tracked symlink of the candidate leads out of the scratch copy, do not follow it. If the run needs its target, return `Review blocked`.
