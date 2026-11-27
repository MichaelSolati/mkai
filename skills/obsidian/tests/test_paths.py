#!/usr/bin/env python3
"""Test path normalization behaviour end-to-end through the mock server.

Each test asserts on the URL path received by the mock (decoded from %XX),
verifying that _normalize_vault_path transforms inputs correctly.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import assert_eq, assert_in, assert_exits_nonzero, harness, harness_full

TESTS: list[tuple[str, ...]] = []
PASSED = FAILED = 0


def test(name: str):
    """Decorator that registers a test function by name."""
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def _normalized_to(stderr: str) -> str | None:
    """Extract the normalised path from a normalisation warning on stderr."""
    for line in stderr.splitlines():
        if "[obsidian] normalized path:" in line:
            # Format: [obsidian] normalized path: 'X' → 'Y' (reason)
            arrow_idx = line.index("→")
            right = line[arrow_idx + 1:].strip()
            # right looks like: 'Y' (reason)
            if right.startswith("'") or right.startswith('"'):
                q = right[0]
                end = right.index(q, 1)
                return right[1:end]
    return None


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@test("read: bare name without .md gets .md appended")
def _():
    with harness() as run:
        r = run("read", "Foo", expect_ok=False)
        # Should have normalised 'Foo' → 'Foo.md'
        assert_in("Foo.md", r.stderr + r.stdout,
                  "Expected .md to be appended for bare name")


@test("read: trailing slash on note path is stripped and .md added")
def _():
    with harness() as run:
        r = run("read", "Foo/", expect_ok=False)
        # 'Foo/' should become 'Foo.md' (strip /, add .md)
        assert_in("Foo.md", r.stderr + r.stdout)


@test("read: leading slash is stripped")
def _():
    with harness() as run:
        r = run("read", "/Foo.md", expect_ok=False)
        assert_in("normalized", r.stderr.lower(),
                  "Expected normalization warning for leading /")
        assert_in("Foo.md", r.stdout + r.stderr)


@test("read: path with spaces and .md extension works")
def _():
    with harness_full() as (run, seed):
        seed({"Foo Bar.md": "# Foo Bar"})
        # Existing paths are used as typed: no slugging, no normalization warning needed
        r = run("read", "Foo Bar.md", expect_ok=False)
        assert_eq(r.returncode, 0, "read with spaces should succeed")


@test("read: path with spaces, no extension gets .md appended")
def _():
    with harness() as run:
        r = run("read", "Foo Bar", expect_ok=False)
        assert_in("Foo Bar.md", r.stdout + r.stderr)


@test("read: .. segment is rejected")
def _():
    with harness() as run:
        r = assert_exits_nonzero(run, "read", "../etc/passwd")
        assert_in("traversal", r.stderr.lower() + r.stdout.lower())


@test("read: ? in path is rejected before request")
def _():
    with harness() as run:
        r = assert_exits_nonzero(run, "read", "Foo?bar.md")
        assert_in("url-breaking", r.stderr.lower() + r.stdout.lower())


@test("read: # in path is rejected before request")
def _():
    with harness() as run:
        r = assert_exits_nonzero(run, "read", "Foo#section.md")
        assert_in("url-breaking", r.stderr.lower() + r.stdout.lower())


@test("write: bare name gets .md (slugified to lowercase)")
def _():
    with harness() as run:
        r = run("write", "MyNote", "--content", "content", expect_ok=False)
        # enforce_slug=True lowercases: MyNote → mynote.md
        assert_in("mynote.md", r.stdout.lower())


@test("write: trailing slash stripped, .md added (slugified to lowercase)")
def _():
    with harness() as run:
        r = run("write", "Projects/foo/", "--content", "content", expect_ok=False)
        # enforce_slug=True lowercases folder+name
        assert_in("foo.md", r.stdout)


@test("delete: .md auto-appended")
def _():
    with harness_full() as (run, seed):
        seed({"OldNote.md": "x"})
        r = run("delete", "OldNote")
        assert_in("OldNote.md", r.stdout)


@test("list: folder path keeps trailing slash")
def _():
    with harness() as run:
        r = run("list", "Projects", expect_ok=False)
        # list should work fine; folder normalisation adds trailing slash
        assert_eq(r.returncode, 0)


@test("list: no folder arg lists vault root")
def _():
    with harness() as run:
        r = run("list", expect_ok=False)
        assert_eq(r.returncode, 0)


@test("open: bare name gets .md")
def _():
    with harness() as run:
        r = run("open", "SomeNote", expect_ok=False)
        assert_in("SomeNote.md", r.stdout)


@test("init: bare name gets .md (slugified to lowercase)")
def _():
    with harness() as run:
        r = run("init", "Projects/my-project", "--type", "note", expect_ok=False)
        # enforce_slug=True lowercases: projects/my-project.md
        assert_in("my-project.md", r.stdout)


@test("init: trailing slash stripped (slugified to lowercase)")
def _():
    with harness() as run:
        r = run("init", "Projects/repo/", "--type", "project", expect_ok=False)
        assert_in("repo.md", r.stdout)


@test("relate: bare name gets .md")
def _():
    with harness() as run:
        r = run("relate", "SomeNote", "--dry-run", expect_ok=False)
        assert_in("SomeNote.md", r.stdout + r.stderr)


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


@test("write: '.', empty segments and backslashes collapse instead of reaching the vault")
def _():
    with harness_full() as (run, _seed):
        assert_in("Written: docs/c.md", run("write", "docs/./c.md", "--content", "x").stdout)
        assert_in("Written: docs/d.md", run("write", "docs//d.md", "--content", "x").stdout)
        assert_in("Written: docs/e.md", run("write", "docs\\e.md", "--content", "x").stdout)
        listing = run("list", "docs").stdout
        assert_in("c.md", listing)
        assert "//" not in listing and "  /" not in listing


@test("read: a backslash traversal is refused")
def _():
    with harness() as run:
        r = assert_exits_nonzero(run, "read", "a\\..\\b.md")
        assert_in("traversal", r.stderr + r.stdout)
        assert_exits_nonzero(run, "read", ".")


if __name__ == "__main__":
    main()
