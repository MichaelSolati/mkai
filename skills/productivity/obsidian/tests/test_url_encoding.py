#!/usr/bin/env python3
"""Test that ObsidianClient.request() preserves query strings and encodes vault paths correctly.

Regression coverage for the bug where safe_chars="/" caused "?" and "=" to be
percent-encoded, turning /search/simple/?query=foo into /search/simple/%3Fquery%3Dfoo
and producing 404s on every search/context call.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import assert_eq, assert_in, harness_full

TESTS: list[tuple[str, ...]] = []
PASSED = FAILED = 0


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@test("search: query string is preserved (? and = not percent-encoded)")
def _():
    with harness_full() as (run, seed_vault):
        seed_vault({"Projects/alpha.md": "# Alpha\n\nalpha content here"})
        r = run("search", "alpha", expect_ok=False)
        assert_eq(r.returncode, 0, "search should succeed")
        assert_in("alpha", r.stdout.lower(), "result should contain matched note")


@test("context: query string is preserved (regression for 404 on /search/simple/)")
def _():
    with harness_full() as (run, seed_vault):
        seed_vault({"Memory/user/role.md": "# Role\n\nI am a software engineer"})
        r = run("context", "software engineer", "--top", "1", expect_ok=False)
        assert_eq(r.returncode, 0, "context should not 404")
        assert_in("Searching for:", r.stdout)


@test("search: multi-word query with spaces is sent correctly")
def _():
    with harness_full() as (run, seed_vault):
        seed_vault({"Notes/planning.md": "# Planning\n\nrate limiting strategy"})
        r = run("search", "rate limiting", expect_ok=False)
        assert_eq(r.returncode, 0, "multi-word search should succeed")


@test("read: unicode in vault path is percent-encoded correctly")
def _():
    with harness_full() as (run, seed_vault):
        seed_vault({"Notes/café.md": "# Café\n\ncontent"})
        r = run("read", "Notes/café.md", expect_ok=False)
        assert_eq(r.returncode, 0, "unicode vault path should be readable")


@test("read: spaces in vault path are percent-encoded correctly")
def _():
    with harness_full() as (run, seed_vault):
        seed_vault({"My Notes/hello world.md": "# Hello\n\ncontent"})
        r = run("read", "My Notes/hello world.md", expect_ok=False)
        assert_eq(r.returncode, 0, "spaces in vault path should be encoded, not break request")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def main() -> None:
    global PASSED, FAILED
    for name, fn in TESTS:
        try:
            fn()
            print(f"  PASS  {name}")
            PASSED += 1
        except Exception as exc:
            print(f"  FAIL  {name}")
            print(f"        {exc}")
            FAILED += 1

    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
