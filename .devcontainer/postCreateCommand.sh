#! /bin/bash
set -euo pipefail
# The development dependencies go into ~/.venv, which devcontainer.json puts first on PATH. A user installation in
# ~/.local is invisible to mutate.py, because it gives every test run an empty home directory. The environment is not in
# the checkout, because the host shares that directory and can keep an environment of its own there.
python -m venv "$HOME/.venv"
"$HOME/.venv/bin/pip" --disable-pip-version-check --no-cache-dir install -e .[dev]
# devcontainer.json sets both variables to directories on a volume. Codex installs into CODEX_HOME, so it must exist.
install -d -m 700 "$CLAUDE_CONFIG_DIR" "$CODEX_HOME"
# Install Claude Code, Codex and Antigravity CLI. This step is last, so that its failure hides no other step.
scripts/install-agent-clis.sh
