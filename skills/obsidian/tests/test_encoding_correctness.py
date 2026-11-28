#!/usr/bin/env python3
"""Tests for URL encoding correctness in the obsidian CLI.

These tests assert the exact URL path received by the server, to catch
specific encoding bugs like double-encoding (%20 -> %2520) in subpart URLs.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts import utils
from helpers import assert_in, assert_not_in, harness_with_port, get_last_request

TESTS: list[tuple[str, ...]] = []
PASSED = FAILED = 0


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


# ---------------------------------------------------------------------------
# Subpart URL encoding tests (the double-encode bug)
# ---------------------------------------------------------------------------

@test("read --heading: space in heading sent as %20, not double-encoded %2520")
def _():
    """read_subpart must send /vault/note.md/heading/Doc/My%20Section, not /vault/note.md/heading/My%2520Section."""
    with harness_with_port() as (run, seed_vault, port):
        seed_vault({"notes/doc.md": "# Doc\n\n## My Section\n\ncontent here"})
        run("read", "notes/doc.md", "--heading", "My Section", expect_ok=False)
        last = get_last_request(port)
        # Must contain single-encoded %20, not double-encoded %2520
        assert_in("/heading/Doc/My%20Section", last,
                  f"heading with space should be single-encoded; got: {last!r}")
        assert_not_in("%2520", last,
                      f"double-encoding detected (%2520 found); got: {last!r}")


@test("read --heading: non-ASCII heading sent as single-encoded UTF-8, not double-encoded")
def _():
    with harness_with_port() as (run, seed_vault, port):
        seed_vault({"notes/doc.md": "# Doc\n\n## Décision\n\ncontent"})
        run("read", "notes/doc.md", "--heading", "Décision", expect_ok=False)
        last = get_last_request(port)
        assert_in("/heading/", last, f"should contain /heading/ segment; got: {last!r}")
        assert_not_in("%25", last,
                      f"double-encoding detected (%25 found in encoded segment); got: {last!r}")


@test("read --frontmatter: key sent at correct URL path, no double-encoding")
def _():
    with harness_with_port() as (run, seed_vault, port):
        seed_vault({"notes/doc.md": "---\nstatus: active\n---\n# Doc\n"})
        run("read", "notes/doc.md", "--frontmatter", "status", expect_ok=False)
        last = get_last_request(port)
        assert_in("/frontmatter/status", last,
                  f"should contain /frontmatter/status; got: {last!r}")
        assert_not_in("%2520", last,
                      f"double-encoding detected; got: {last!r}")


@test("read --heading: heading with slash sent as %2F within segment, not as real path separator")
def _():
    """A heading named 'TODO/DONE' must become /heading/Doc/TODO%2FDONE, not /heading/TODO/DONE."""
    with harness_with_port() as (run, seed_vault, port):
        seed_vault({"notes/doc.md": "# Doc\n\n## TODO/DONE\n\ncontent"})
        run("read", "notes/doc.md", "--heading", "TODO/DONE", expect_ok=False)
        last = get_last_request(port)
        assert_in("/heading/Doc/TODO%2FDONE", last,
                  f"slash in heading should be encoded as %2F; got: {last!r}")
        # The raw slash would split into extra path segments — that's the bug
        assert_not_in("/heading/Doc/TODO/DONE", last,
                      f"slash in heading should NOT appear as a real path separator; got: {last!r}")


@test("read plain path: regular vault path still encoded correctly (no regression)")
def _():
    """Existing plain read should still work — no regression from the encoding fix."""
    with harness_with_port() as (run, seed_vault, port):
        seed_vault({"notes/my note.md": "# My Note\n\ncontent"})
        run("read", "notes/my note.md", expect_ok=False)
        last = get_last_request(port)
        assert_in("/vault/notes/my%20note.md", last,
                  f"space in plain path should be encoded as %20; got: {last!r}")
        assert_not_in("%2520", last,
                      f"double-encoding detected in plain path; got: {last!r}")


# ---------------------------------------------------------------------------
# --file keeps the bytes it was given
# ---------------------------------------------------------------------------

def _raw(port: int, path: str) -> bytes:
    import urllib.request
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/vault/{path}",
        headers={"Authorization": "Bearer test-api-key-0000000000000000", "Accept": "text/markdown"},
    )
    return urllib.request.urlopen(req).read()


def _file_with(data: bytes) -> str:
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".md", delete=False) as tf:
        tf.write(data)
    return tf.name


@test("write, append, init, patch and brain --file: CRLF and a lone CR are stored as given")
def _():
    import os
    f = _file_with("a\r\nb\r\nc\rd \u00e9\r\n".encode())
    want = b"a\r\nb\r\nc\rd \xc3\xa9\r\n"
    try:
        with harness_with_port() as (run, seed_vault, port):
            seed_vault({"p.md": "# H\n\ntext\n"})
            run("write", "w.md", "--file", f)
            assert _raw(port, "w.md") == want, _raw(port, "w.md")
            run("append", "w.md", "--file", f)
            assert _raw(port, "w.md") == want + want, _raw(port, "w.md")
            run("init", "i.md", "--file", f)
            assert_in(want, _raw(port, "i.md"))
            run("patch", "p.md", "--target-type", "heading", "--target", "H", "--operation", "append", "--file", f)
            assert_in(want, _raw(port, "p.md"))
            out = run("brain", "decision", "--scope", "global", "--title", "T", "--file", f).stdout
            saved = out.split("Saved:")[1].split()[0]
            assert_in(want, _raw(port, saved))
    finally:
        os.unlink(f)


@test("--file with bytes that are not UTF-8 stops with a message, not a traceback")
def _():
    import os
    f = _file_with(b"ok \xff bad")
    try:
        with harness_with_port() as (run, _seed, _port):
            r = run("write", "bad.md", "--file", f, expect_ok=False)
            assert r.returncode == 1
            assert_in("isn't valid UTF-8", r.stderr)
            assert_not_in("Traceback", r.stderr)
    finally:
        os.unlink(f)


@test("--file and --content: the flag listed first wins, in every spelling")
def _():
    import os
    from scripts import obsidian
    f = _file_with(b"from file")
    try:
        for argv, want in [
            (["write", "x", "--file", f, "--content", "from flag"], "from file"),
            (["write", "x", "--content", "from flag", "--file", f], "from flag"),
            (["write", "x", f"--file={f}", "--content=from flag"], "from file"),
            (["write", "x", "--content=from flag", f"--file={f}"], "from flag"),
            (["write", "x", f"--file={f}", "--content", "from flag"], "from file"),
            (["write", "x", "--content=from flag", "--file", f], "from flag"),
            (["write", "x", "--cont", "from flag", "--file", f], "from flag"),
            (["write", "x", "--fi", f, "--content", "from flag"], "from file"),
            (["write", "x", "--content", "", "--file", f], ""),
        ]:
            args = obsidian._build_parser().parse_args(argv)
            got = utils.resolve_content(args)
            assert got == want, f"{argv}: expected {want!r}, got {got!r}"
    finally:
        os.unlink(f)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def main() -> None:
    global PASSED, FAILED
    print("=== test_encoding_correctness.py ===")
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
