#!/usr/bin/env python3
"""Test brain scope routing and normalisation.

Asserts that `brain --scope <scope>` writes to the correct vault path and
that invalid scopes are rejected cleanly.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import assert_eq, assert_in, assert_exits_nonzero, assert_not_in, harness, harness_full

TESTS: list[tuple[str, ...]] = []
PASSED = FAILED = 0


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BASE_BRAIN_ARGS = ["--title", "test-entry"]


def _brain(run, scope: str, entry_type: str = "decision") -> str:
    """Run brain and return stdout+stderr."""
    r = run(
        "brain", entry_type,
        "--scope", scope,
        "--content", "test content",
        *_BASE_BRAIN_ARGS,
        expect_ok=False,
    )
    return r.stdout + r.stderr


# ---------------------------------------------------------------------------
# Scope routing
# ---------------------------------------------------------------------------

@test("brain: scope is lowercased and hyphenated; GLOBAL means global")
def _():
    with harness() as run:
        out = _brain(run, "My_Repo Name")
        assert_in("projects/my-repo-name/decisions/", out)
        out = _brain(run, "GLOBAL")
        assert_in("global/decisions/", out)
        out = _brain(run, "My Repo/Feat X")
        assert_in("projects/my-repo/branches/feat-x/", out)


@test("brain: global scope → global/decisions/...")
def _():
    with harness() as run:
        out = _brain(run, "global")
        assert_in("global/decisions/", out)


@test("brain: repo scope → projects/<repo>/decisions/...")
def _():
    with harness() as run:
        out = _brain(run, "myrepo")
        assert_in("projects/myrepo/decisions/", out)


@test("brain: repo scope for question → projects/<repo>/questions/...")
def _():
    with harness() as run:
        out = _brain(run, "myrepo", "question")
        assert_in("projects/myrepo/questions/", out)
        # Must NOT go to global _meta/ anymore
        assert "/_meta/" not in out and "_meta/open" not in out, (
            f"question should route to repo, not _meta/: {out}"
        )


@test("brain: branch scope → projects/<repo>/branches/<branch>/...")
def _():
    with harness() as run:
        out = _brain(run, "myrepo/feat-x")
        assert_in("projects/myrepo/branches/feat-x/", out)


@test("brain: branch scope with slash in name → projects/<repo>/branches/<branch>/...")
def _():
    with harness() as run:
        out = _brain(run, "myrepo/feat/sub")
        assert_in("projects/myrepo/branches/feat/sub/", out)


@test("brain: pattern type → patterns/...")
def _():
    with harness() as run:
        out = _brain(run, "myrepo", "pattern")
        assert_in("projects/myrepo/patterns/", out)


@test("brain: mistake type → mistakes/...")
def _():
    with harness() as run:
        out = _brain(run, "global", "mistake")
        assert_in("global/mistakes/", out)


@test("brain: learning type → learnings/...")
def _():
    with harness() as run:
        out = _brain(run, "global", "learning")
        assert_in("global/learnings/", out)


# ---------------------------------------------------------------------------
# Scope validation
# ---------------------------------------------------------------------------

@test("brain: --scope global/foo is rejected (reserved keyword)")
def _():
    with harness() as run:
        r = assert_exits_nonzero(run, "brain", "decision", "--scope", "global/foo", "--title", "t", "--content", "x")
        combined = r.stdout + r.stderr
        assert_in("reserved", combined.lower(), "Expected 'reserved' in error message")


@test("brain: --scope repo/ (trailing slash) is rejected")
def _():
    with harness() as run:
        r = assert_exits_nonzero(run, "brain", "decision", "--scope", "repo/", "--title", "t", "--content", "x")
        combined = r.stdout + r.stderr
        assert_in("empty", combined.lower(), "Expected 'empty branch' error")


@test("brain: empty --scope is rejected")
def _():
    with harness() as run:
        r = assert_exits_nonzero(run, "brain", "decision", "--scope", "", "--title", "t", "--content", "x")
        combined = r.stdout + r.stderr
        assert ("empty" in combined.lower() or "must not" in combined.lower()), (
            f"Expected empty-scope error, got: {combined}"
        )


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


# ---------------------------------------------------------------------------
# related: up to 3 links from simple search, written as full paths, else []
# ---------------------------------------------------------------------------

@test("brain: related takes at most 3 matches, skips index files, and links the full dated path")
def _():
    with harness_full() as (run, seed):
        seed({f"projects/r/decisions/2026-01-0{i}-old-{i}.md": "We chose the zebra quartz plan" for i in range(1, 6)}
             | {"projects/r/decisions/index.md": "zebra quartz plan index"})
        out = run("brain", "decision", "--scope", "r", "--title", "zebra quartz plan", "--content", "x").stdout
        saved = out.split("Saved:")[1].split()[0]
        text = run("read", saved).stdout
        links = [ln for ln in text.split("## Related")[1].splitlines() if ln.startswith("- [[")]
        assert_eq(len(links), 3)
        for ln in links:
            assert_in("- [[projects/r/decisions/2026-01-0", ln)
            assert_not_in("index", ln)


@test("brain: related is [] and the Related section is omitted when nothing matches")
def _():
    with harness_full() as (run, seed):
        seed({"projects/r/decisions/2026-01-01-old.md": "something else"})
        out = run("brain", "decision", "--scope", "r", "--title", "qwxz unmatched", "--content", "x").stdout
        saved = out.split("Saved:")[1].split()[0]
        text = run("read", saved).stdout
        assert_in("related: []", text)
        assert_not_in("## Related", text)


if __name__ == "__main__":
    main()
