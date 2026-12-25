# pathlib-extensions

[![Python Tests](https://github.com/liboyin/pathlib-extensions/actions/workflows/python-tests.yml/badge.svg?branch=main&event=push)](https://github.com/liboyin/pathlib-extensions/actions/workflows/python-tests.yml)

Utilities to make working with Python's built-in pathlib easier.

## Development

Development happens in the dev container of this repository. Its creation hook installs the package in editable mode with the development dependencies. To repeat that step, run `pip install -e .[dev]`.

Run the gates before a commit:

```sh
scripts/run-gates.sh
```

- The script checks the synced workflow files and the documentation. It then runs Ruff, mypy and pytest with the coverage gate.
- The coverage gate refuses a Python version that [.python-version](.python-version) does not pin. CI runs the same script on every supported version.
- For a quick run of the tests alone, use `pytest`. Reproduce a failure that depends on the order with the printed seed, as in `pytest --randomly-seed=<seed>`.

[AGENTS.md](AGENTS.md) and [WORKFLOW.md](WORKFLOW.md) own the rules for a change, and [DESIGN.md](DESIGN.md) owns the design. WORKFLOW.md and the other shared files come from [agent-workflow-common](https://github.com/liboyin/agent-workflow-common). To update them, follow [Conform to the release](.agents/README.md#conform-to-the-release).
