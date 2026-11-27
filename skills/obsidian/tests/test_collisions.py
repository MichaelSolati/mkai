#!/usr/bin/env python3
"""New content never overwrites an existing note by accident."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import assert_eq, assert_in, assert_not_in, harness_full

TESTS: list[tuple[str, ...]] = []


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def body(run, path: str) -> str:
    return run("read", path).stdout


@test("write: a slug collision is refused and the existing note is untouched")
def _():
    with harness_full() as (run, seed):
        seed({"notes/my-note.md": "ORIGINAL"})
        r = run("write", "notes/My Note", "--content", "CLOBBER", expect_ok=False)
        assert_eq(r.returncode, 1, "exit code")
        assert_in("notes/my-note.md", r.stderr)
        assert_in("--force", r.stderr)
        assert_in("ORIGINAL", body(run, "notes/my-note.md"))
        assert_not_in("CLOBBER", body(run, "notes/my-note.md"))


@test("write --force: overwrites the note at the slugified path")
def _():
    with harness_full() as (run, seed):
        seed({"notes/my-note.md": "ORIGINAL"})
        r = run("write", "notes/My Note", "--content", "REPLACED", "--force")
        assert_in("Written: notes/my-note.md", r.stdout)
        assert_in("REPLACED", body(run, "notes/my-note.md"))


@test("write: the exact existing path is still updated in place")
def _():
    with harness_full() as (run, seed):
        seed({"notes/my-note.md": "ORIGINAL"})
        r = run("write", "notes/my-note.md", "--content", "UPDATED")
        assert_in("UPDATED", body(run, "notes/my-note.md"))


@test("append: a slug collision is refused")
def _():
    with harness_full() as (run, seed):
        seed({"notes/my-note.md": "ORIGINAL"})
        r = run("append", "notes/My Note", "--content", "MORE", expect_ok=False)
        assert_eq(r.returncode, 1)
        assert_not_in("MORE", body(run, "notes/my-note.md"))


@test("init: refuses to replace an existing note")
def _():
    with harness_full() as (run, seed):
        seed({"notes/existing.md": "KEEP ME"})
        r = run("init", "notes/existing.md", "--title", "X", expect_ok=False)
        assert_eq(r.returncode, 1)
        assert_in("already exists", r.stderr)
        assert_in("KEEP ME", body(run, "notes/existing.md"))


@test("init --force: replaces the note")
def _():
    with harness_full() as (run, seed):
        seed({"notes/existing.md": "KEEP ME"})
        r = run("init", "notes/existing.md", "--title", "Fresh", "--force")
        assert_in("Initialized: notes/existing.md", r.stdout)
        assert_not_in("KEEP ME", body(run, "notes/existing.md"))


@test("init: a slug collision is refused")
def _():
    with harness_full() as (run, seed):
        seed({"notes/my-note.md": "KEEP ME"})
        r = run("init", "notes/My Note", expect_ok=False)
        assert_eq(r.returncode, 1)
        assert_in("KEEP ME", body(run, "notes/my-note.md"))


@test("brain: the same title on the same day gets -2, -3 and never overwrites")
def _():
    with harness_full() as (run, _seed):
        paths = []
        for n, text in enumerate(("FIRST", "SECOND", "THIRD"), start=1):
            r = run("brain", "decision", "--scope", "r", "--title", "Same Title", "--content", text)
            paths.append(re.search(r"Saved: (\S+)", r.stdout).group(1))
        assert_eq(paths[1], paths[0][:-3] + "-2.md")
        assert_eq(paths[2], paths[0][:-3] + "-3.md")
        for path, text in zip(paths, ("FIRST", "SECOND", "THIRD")):
            assert_in(text, body(run, path))


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in TESTS:
        try:
            fn()
            print(f"  PASS  {name}")
            passed += 1
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL  {name}\n        {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
