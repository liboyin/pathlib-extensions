#! /bin/bash
set -euo pipefail
# The development dependencies go into .venv, which devcontainer.json puts first on PATH. A user installation in ~/.local
# is invisible to mutate.py, because it gives every test run an empty home directory.
# The image's Python is named by its path, because on a rebuild `python` can be the one in the old .venv.
/usr/local/bin/python -m venv --clear .venv
.venv/bin/pip --disable-pip-version-check --no-cache-dir install -e .[dev]
# devcontainer.json sets both variables to directories on a volume. Codex installs into CODEX_HOME, so it must exist.
install -d -m 700 "$CLAUDE_CONFIG_DIR" "$CODEX_HOME"
# Install Claude Code, Codex and Antigravity CLI. This step is last, so that its failure hides no other step.
scripts/install-agent-clis.sh
