#! /bin/bash
set -euo pipefail
# uv goes into ~/.local/bin, which devcontainer.json has on PATH. The path of the image's Python is absolute, because on
# a second run ~/.venv/bin comes first on PATH, and that environment has no pip.
/usr/local/bin/python -m pip --disable-pip-version-check --no-cache-dir install --user uv
# The development dependencies go into ~/.venv, which devcontainer.json names in UV_PROJECT_ENVIRONMENT and puts first on
# PATH. The environment is not in the checkout, because the host shares that directory and can keep an environment of its
# own there.
"$HOME/.local/bin/uv" sync --locked
# devcontainer.json sets these variables to directories on a volume. Codex installs into CODEX_HOME, so it must exist. gh
# keeps its token as plain text in GH_CONFIG_DIR, because the container has no keyring, so only the user may read it.
install -d -m 700 "$CLAUDE_CONFIG_DIR" "$CODEX_HOME" "$GH_CONFIG_DIR"
# Install Claude Code, Codex and Antigravity CLI. This step is last, so that its failure hides no other step.
scripts/install-agent-clis.sh
