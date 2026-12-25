#! /bin/bash
set -euo pipefail
# deployment dependencies are installed as root, but current user is vscode
pip --disable-pip-version-check --no-cache-dir install -e .[dev]
# devcontainer.json sets both variables to directories on a volume. Codex installs into CODEX_HOME, so it must exist.
install -d -m 700 "$CLAUDE_CONFIG_DIR" "$CODEX_HOME"
# Install Claude Code, Codex and Antigravity CLI. This step is last, so that its failure hides no other step.
scripts/install-agent-clis.sh
