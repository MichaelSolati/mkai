#!/usr/bin/env bash
# Run the slopgate tests.
# Usage: bash tests/run.sh
#        SLOPGATE_E2E=1 bash tests/run.sh   # also install the latest tooling and run the full gate
# Exit code: 0 if all pass, 1 if any fail.
set -euo pipefail

TESTS_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PYTHON:-python3}"
export PYTHONIOENCODING=utf-8

"$PYTHON" "$TESTS_DIR/test_scripts.py"

if [ "${SLOPGATE_E2E:-0}" = "1" ]; then
    "$PYTHON" "$TESTS_DIR/e2e.py" ${SLOPGATE_EXTRA:+--extra-install "$SLOPGATE_EXTRA"}
else
    echo "Skipping end-to-end run (set SLOPGATE_E2E=1 to install tooling and run the gate)."
fi
