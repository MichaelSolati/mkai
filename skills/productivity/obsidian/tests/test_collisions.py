#!/usr/bin/env python3
"""New content never overwrites an existing note by accident."""
from __future__ import annotations

import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import SCRIPT, assert_eq, assert_in, assert_not_in, harness_full
from mock_server import QuickHTTPServer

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
        run("write", "notes/my-note.md", "--content", "UPDATED")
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


@test("brain: on a case-insensitive vault a note that differs only in case is not overwritten")
def _():
    import datetime
    stamp = datetime.date.today().isoformat()
    with harness_full() as (run, seed):
        seed({"__config__": {"case_insensitive": True}, f"global/decisions/{stamp}-Pick.md": "ORIGINAL"})
        r = run("brain", "decision", "--scope", "global", "--title", "Pick", "--content", "NEW")
        saved = re.search(r"Saved: (\S+)", r.stdout).group(1)
        assert_eq(saved, f"global/decisions/{stamp}-pick-2.md")
        original = body(run, f"global/decisions/{stamp}-Pick.md")
        assert_in("ORIGINAL", original)
        assert_not_in("NEW", original)


class _Everything(BaseHTTPRequestHandler):
    """A server that is not a vault: every request gets the same status and body, and is counted."""
    status, payload, hits = 200, b"", 0

    def _any(self):
        type(self).hits += 1
        self.send_response(self.status)
        self.send_header("Content-Length", str(len(self.payload)))
        self.end_headers()
        self.wfile.write(self.payload)

    do_GET = do_PUT = do_POST = do_PATCH = do_DELETE = _any

    def log_message(self, *_):
        pass


@test("brain: a server that answers every GET with 200 or 204 ends in a few requests, never a loop")
def _():
    for status, payload in ((200, b"x"), (200, b""), (204, b"")):
        handler = type("H", (_Everything,), {"status": status, "payload": payload, "hits": 0})
        httpd = QuickHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            r = subprocess.run(
                [sys.executable, str(SCRIPT), "--url", f"http://127.0.0.1:{httpd.server_address[1]}",
                 "brain", "decision", "--scope", "global", "--content", "x"],
                capture_output=True, encoding="utf-8", errors="replace", timeout=20,
                env={"PATH": "/nonexistent", "OBSIDIAN_API_KEY": "k" * 24, "OBSIDIAN_CONFIG_DIR": "/nonexistent/c"},
            )
        finally:
            httpd.shutdown()
            httpd.server_close()
        assert_not_in("Traceback", r.stderr, f"{status}")
        assert handler.hits < 50, f"{status} {payload!r}: {handler.hits} requests"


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
