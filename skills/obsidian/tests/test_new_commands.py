#!/usr/bin/env python3
"""Tests for the rename, section, toc, and meta commands: rename, section-delete, toc, meta --set.

These commands were added in the modular rewrite and were not tested before.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import assert_eq, assert_in, assert_not_in, harness_full

TESTS: list[tuple[str, ...]] = []
PASSED = FAILED = 0


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


# ---------------------------------------------------------------------------
# rename
# ---------------------------------------------------------------------------

NOTE_WITH_HEADINGS = (
    "---\ntitle: Test Note\ntype: note\ntags: [test]\n---\n\n"
    "# Test Note\n\nIntro paragraph.\n\n"
    "## Section Alpha\n\nAlpha content here.\n\n"
    "## Section Beta\n\nBeta content here.\n"
)


@test("rename: old path returns 404 after rename")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/old-name.md": NOTE_WITH_HEADINGS})
        r = run("rename", "Memory/notes/old-name.md", "--to", "new-name.md")
        assert_eq(r.returncode, 0, "rename should succeed")

        # Old path should be gone
        check = run("read", "Memory/notes/old-name.md", expect_ok=False)
        assert check.returncode != 0, "old path should not exist after rename"


@test("rename: new path is readable after rename")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/old-name.md": NOTE_WITH_HEADINGS})
        r = run("rename", "Memory/notes/old-name.md", "--to", "new-name.md")
        assert_eq(r.returncode, 0, "rename should succeed")

        # New path should exist
        check = run("read", "Memory/notes/new-name.md")
        assert_eq(check.returncode, 0, "new path should be readable")


@test("rename: output mentions new path")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/old-name.md": NOTE_WITH_HEADINGS})
        r = run("rename", "Memory/notes/old-name.md", "--to", "new-name.md")
        assert_eq(r.returncode, 0)
        assert_in("new-name.md", r.stdout, "output should mention the new filename")


@test("rename: .md extension auto-appended when missing")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/old-note.md": "# Old\n\ncontent"})
        r = run("rename", "Memory/notes/old-note.md", "--to", "new-note")
        assert_eq(r.returncode, 0)
        assert_in("new-note.md", r.stdout)


# ---------------------------------------------------------------------------
# section-delete
# ---------------------------------------------------------------------------

@test("section-delete: removes the named section heading and body")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/test-note.md": NOTE_WITH_HEADINGS})
        r = run(
            "section-delete", "Memory/notes/test-note.md",
            "--heading", "Section Alpha",
        )
        assert_eq(r.returncode, 0, "section-delete should succeed")

        # Read back and verify
        check = run("read", "Memory/notes/test-note.md")
        assert_not_in("Section Alpha", check.stdout,
                       "Section Alpha should be gone after section-delete")
        # Beta should still be there
        assert_in("Section Beta", check.stdout,
                  "Section Beta should remain after deleting Section Alpha")


@test("section-delete: exit non-zero when heading not found")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/test-note.md": NOTE_WITH_HEADINGS})
        r = run(
            "section-delete", "Memory/notes/test-note.md",
            "--heading", "Nonexistent Section",
            expect_ok=False,
        )
        assert r.returncode != 0, "section-delete should fail for missing heading"


# ---------------------------------------------------------------------------
# toc
# ---------------------------------------------------------------------------

@test("toc: prints heading outline with level markers")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/test-note.md": NOTE_WITH_HEADINGS})
        r = run("toc", "Memory/notes/test-note.md")
        assert_eq(r.returncode, 0, "toc should succeed")
        # Should include both headings
        assert_in("Section Alpha", r.stdout)
        assert_in("Section Beta", r.stdout)


@test("toc: output includes # markers and line numbers")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/test-note.md": NOTE_WITH_HEADINGS})
        r = run("toc", "Memory/notes/test-note.md")
        assert_eq(r.returncode, 0)
        # Each toc line should have ## for level-2 headings
        assert_in("##", r.stdout, "toc should show ## for level-2 headings")
        # Line numbers in L<N> format
        assert_in("L", r.stdout, "toc should show line numbers")


@test("toc: 'No headings found' when note has no headings")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/no-headings.md": "Just some plain text.\n"})
        r = run("toc", "Memory/notes/no-headings.md")
        assert_eq(r.returncode, 0)
        assert_in("No headings found", r.stdout)


# ---------------------------------------------------------------------------
# meta --set
# ---------------------------------------------------------------------------

META_NOTE = (
    "---\ntitle: Meta Test\ntype: note\nstatus: draft\ntags: [test]\n---\n\n"
    "# Meta Test\n\nSome content.\n"
)


@test("meta --set: exits zero and prints confirmation")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/meta-test.md": META_NOTE})
        r = run(
            "meta", "Memory/notes/meta-test.md",
            "--set", "status=active",
        )
        assert_eq(r.returncode, 0, "meta --set should succeed")
        assert_in("status", r.stdout, "output should mention the key that was set")


@test("meta --set: output path echoed back")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/meta-test.md": META_NOTE})
        r = run(
            "meta", "Memory/notes/meta-test.md",
            "--set", "priority=high",
        )
        assert_eq(r.returncode, 0)
        assert_in("meta-test.md", r.stdout, "output should echo the note path")


@test("meta --show: prints frontmatter fields")
def _():
    with harness_full() as (run, seed):
        seed({"Memory/notes/meta-test.md": META_NOTE})
        r = run("meta", "Memory/notes/meta-test.md", "--show")
        assert_eq(r.returncode, 0)
        assert_in("title", r.stdout, "--show should print frontmatter keys")
        assert_in("Meta Test", r.stdout, "--show should print frontmatter values")


@test("mock server: a frontmatter replace of a list key drops the old items, so two add-links give two entries")
def _():
    with harness_full() as (run, seed):
        seed({"a.md": "---\ntitle: A\n---\n\nbody\n", "b.md": "b", "c.md": "c"})
        run("add-link", "a.md", "--to", "b.md")
        run("add-link", "a.md", "--to", "c.md")
        text = run("read", "a.md").stdout
        assert_eq(text.count("\n  - "), 2, text)
        assert_eq(text.count("related:\n"), 1, text)
        assert_in("[[b]]", text)
        assert_in("[[c]]", text)


@test("add-link: a note cannot link to itself, and nothing is written")
def _():
    with harness_full() as (run, seed):
        seed({"a.md": "---\ntitle: A\n---\n\nbody\n"})
        r = run("add-link", "a.md", "--to", "a.md", expect_ok=False)
        assert_eq(r.returncode, 1)
        assert_in("itself", r.stderr + r.stdout)
        assert_not_in("related", run("read", "a.md").stdout)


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
