#!/usr/bin/env bash
# Run all obsidian skill tests.
# Usage: bash skills/obsidian/tests/run.sh
# Exit code: 0 if all pass, 1 if any fail.
set -euo pipefail

TESTS_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PYTHON:-python3}"
# Test names and CLI output hold characters such as an arrow; a Windows pipe would otherwise use the ANSI code page.
export PYTHONIOENCODING=utf-8

PASSED=0
FAILED=0
SUITES=(
    "test_dql_fallback.py"
    "test_brain_routing.py"
    "test_paths.py"
    "test_link_cleanup.py"
    "test_url_encoding.py"
    "test_encoding_correctness.py"
    "test_new_commands.py"
    "test_auth.py"
    "test_tls_pin.py"
    "test_client_hardening.py"
    "test_slugs.py"
    "test_collisions.py"
    "test_doc_claims.py"
    "test_moves.py"
    "test_folder_safety.py"
    "test_links_sections.py"
    "test_indexes.py"
    "test_hooks.py"
    "test_search_session_health.py"
    "test_final_fixes.py"
)

# Every test_*.py file must be listed exactly once, so a new suite can't be skipped by accident.
UNLISTED=()
for file in "$TESTS_DIR"/test_*.py; do
    name="$(basename "$file")"
    count=0
    for suite in "${SUITES[@]}"; do
        if [ "$suite" = "$name" ]; then count=$((count + 1)); fi
    done
    if [ "$count" -ne 1 ]; then UNLISTED+=("$name (listed $count times)"); fi
done
if [ "${#UNLISTED[@]}" -gt 0 ]; then
    printf 'run.sh: fix the SUITES list: %s\n' "${UNLISTED[@]}" >&2
    exit 1
fi

SUMMARY=()
for suite in "${SUITES[@]}"; do
    echo "=== $suite ==="
    LOG="$(mktemp)"
    if "$PYTHON" "$TESTS_DIR/$suite" 2>&1 | tee "$LOG"; then
        PASSED=$((PASSED + 1))
        STATUS="ok  "
    else
        FAILED=$((FAILED + 1))
        STATUS="FAIL"
    fi
    COUNTS="$(grep -E '^[0-9]+ passed, [0-9]+ failed' "$LOG" | tail -1 || true)"
    SUMMARY+=("$STATUS $suite: ${COUNTS:-no result line}")
    rm -f "$LOG"
    echo ""
done

echo "==============================="
printf '%s\n' "${SUMMARY[@]}"
echo "Suites: $PASSED passed, $FAILED failed"
echo "==============================="

if [ "$FAILED" -gt 0 ]; then
    exit 1
fi
