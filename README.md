# pathlib-extensions

[![Python Tests](https://github.com/liboyin/pathlib-extensions/actions/workflows/python-tests.yml/badge.svg?branch=main&event=push)](https://github.com/liboyin/pathlib-extensions/actions/workflows/python-tests.yml)

Utilities to make working with Python's built-in pathlib easier.

## Development

Development happens in the dev container of this repository. Its creation hook installs two things:

- The package in editable mode, with the development dependencies, in the virtual environment `~/.venv`. To repeat that step, run `pip install -e '.[dev]'`.
- Claude Code, Codex and Antigravity CLI. To repeat that step, run `scripts/install-agent-clis.sh`.

The container puts `~/.venv/bin` first on `PATH`, so `python`, `pytest` and the gates use that environment. It lies outside the checkout, so a rebuild never touches an environment that the host keeps there.

The project installs its dependencies with `pip` and has no `uv.lock`. The synced script `scripts/update-dependencies.sh` needs `uv`, so this project does not use it.

Two Docker volumes keep the logins, settings and sessions of the three CLIs across rebuilds of the container. Sign in to each CLI once for this project.

| Volume | Mount point | State |
|---|---|---|
| `pathlib-extensions_dev_persist` | `~/persist` | Claude Code in `claude/`, through `CLAUDE_CONFIG_DIR`, and Codex in `codex/`, through `CODEX_HOME` |
| `pathlib-extensions_dev_gemini` | `~/.gemini` | Antigravity CLI |

The volumes stay on one machine. If you delete a volume, its logins and sessions are gone.

Run the gates before a commit:

```sh
scripts/run-gates.sh
```

- The script checks the synced workflow files and the documentation. It then runs Ruff, mypy and pytest with the coverage gate.
- The coverage gate refuses a Python version that [.python-version](.python-version) does not pin. CI runs the same script on every supported version.
- For a quick run of the tests alone, use `pytest`, or `pytest tests/test_naming.py` for one file. It measures no coverage. Reproduce a failure that depends on the order with the printed seed, as in `pytest --randomly-seed=<seed>`.

[AGENTS.md](AGENTS.md) and [WORKFLOW.md](WORKFLOW.md) own the rules for a change, and [DESIGN.md](DESIGN.md) owns the design. WORKFLOW.md and the other shared files come from [agent-workflow-common](https://github.com/liboyin/agent-workflow-common). To update them, follow [Conform to the release](.agents/README.md#conform-to-the-release).
