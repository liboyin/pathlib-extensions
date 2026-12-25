#! /bin/bash
# The gates: CI, the main agent and the review procedure run this script and nothing else.
set -euo pipefail
CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
.agents/tools/sync.py --check
.agents/tools/check_docs.py
ruff check .
# The whole tree, not only the package, so that the tests stay type-checked.
mypy .
.agents/tools/check_coverage.py
