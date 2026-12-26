# Writing tests

This file owns the conventions for the tests of this project. [WORKFLOW.md](../WORKFLOW.md#tests) and [AGENTS.md](../AGENTS.md#tests) own the rules that they apply.

## Layout

- Each module `pathlib_extensions/<module>.py` has one test file, `tests/test_<module>.py`. The order of the test functions follows the source file.
- A new or changed test MUST import the module under test as `import pathlib_extensions.<module> as testee`, and call it as `testee.<function>`.
- Patch the module under test with `patch.object(testee, '<attribute>', ...)`.
- The name of a test describes the behavior that it protects. Each test has a docstring of one line.

## What to test

- Cover boundaries, failure paths and compatibility contracts.
- Assert public results, exceptions and side effects, not only internal calls.
- A bug fix SHOULD include a regression test that fails with the original defect and passes with the fix. If you cannot demonstrate the original failure, report that.
- Test a filesystem contract with real operations on test-owned files. Where relevant, include link targets, permissions, collisions and the cleanup after a failure.
- Use a mock to inject a fault or to replace a capability that is not available. A mock alone does not show that filesystem behavior works.

## Platforms

- The tests run on Linux, macOS and Windows. A test that cannot run on one of them skips there with a reason.
- Windows keeps only the write bit of a mode. Read a mode back after `chmod`, and compare with that value.
- Pass a `Path` to `symlink_to` if the target has several components. Windows cannot follow a link whose text holds a `/`.
- Before you rely on a new assumption about Windows, run the test there, because a mock cannot confirm it.

## Owned state

- Each test keeps every file that it reads or writes under its own `tmp_path`. This includes the targets of symlinks and hard links, and it holds on failure paths too.
- Use fixtures that own their teardown, such as `tmp_path` and `monkeypatch`. Leave no file, environment variable or change of the working directory behind.
- A test that needs an enforced permission uses the `restrict` fixture. It changes a mode, restores access after the test, and skips the test where modes are not enforced, such as on Windows or for root.
- The `package_logs` fixture captures the records of every module's logger. Use it to assert a message, or to assert that nothing is logged.
- `pytest-randomly` sets a random order. A failure that depends on the order is a defect, not a flake.

## Coverage

- `scripts/run-gates.sh` requires 90% statement coverage and 90% branch coverage, for each file and for the project.
- A passing total does not excuse changed behavior without a test. Inspect the uncovered branches of the code that you change, and explain them.
- A coverage exclusion or a skipped test needs a narrow reason. Do not lower the gate or exclude library code only to make a check pass.
- If you consolidate tests and keep the same cases and assertions, you need no mutation evidence for each removed test body.
