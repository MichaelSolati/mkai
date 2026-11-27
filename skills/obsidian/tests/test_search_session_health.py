#!/usr/bin/env python3
"""search, session, brain and health: fatal errors surface, setup rejects bad URLs, link-health matches links.py.

Failures the mock server can't produce come from a stub client or a throwaway HTTP server.
"""
from __future__ import annotations

import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import threading
from argparse import Namespace
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from helpers import SCRIPT, assert_eq, assert_in, assert_not_in, dead_port, harness_full
from mock_server import QuickHTTPServer
from test_folder_safety import StubClient
from scripts import brain, health, search, session
from scripts.client import FATAL_STATUSES, ObsidianClient, ObsidianError

TESTS: list[tuple[str, ...]] = []
KEY = "search-test-key-1234567890abcdef"


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def capture(fn) -> tuple[str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        fn()
    return out.getvalue(), err.getvalue()


def raises(fn, exc=ObsidianError):
    try:
        capture(fn)
    except exc as e:
        return e
    raise AssertionError(f"no {exc.__name__} was raised")


class Sim(ObsidianClient):
    """A vault of notes plus canned search results. ``fail(method, path)`` returns a status or None."""

    def __init__(self, notes: dict[str, dict] | None = None, hits: list[dict] | None = None) -> None:
        self.notes = notes or {}  # path -> {"tags": [...], "frontmatter": {...}, "text": "..."}
        self.hits = hits or []
        self.fail = lambda method, path: None
        self.patched: list[tuple[str, list]] = []

    def request(self, method, path, *, body=None, headers=None, accept="application/json", **kw):
        status = self.fail(method, path)
        if status:
            raise ObsidianError(status, f"stub failure {status}")
        if method == "POST" and path.startswith("/search/simple/"):
            return self.hits
        if method == "PATCH":
            self.patched.append((path[len("/vault/"):], body["value"]))
            return {}
        rel = path[len("/vault/"):]
        note = self.notes.get(rel)
        if note is None:
            raise ObsidianError(404, "not found")
        if "note+json" in accept:
            return {"path": rel, "content": note.get("text", ""), "tags": note.get("tags", []),
                    "frontmatter": note.get("frontmatter", {})}
        return note.get("text", "")


def hit(name: str, score: float = 1.0) -> dict:
    return {"filename": name, "score": score, "matches": []}


def only(status: int, *needles: str):
    """A fail() that returns *status* for requests whose method and path start with a needle."""
    def fail(method, path):
        return status if any(f"{method} {path}".startswith(n) for n in needles) else None
    return fail


def ns(**kw) -> Namespace:
    return Namespace(**kw)


# -- D1: search handlers re-raise fatal statuses ----------------------------

NOTE = {"a.md": {"tags": ["alpha"], "text": "# A\n\nfirst line\n"}, "b.md": {"text": "# B\n\nbee text"}}


@test("find_related: a fatal status reading the note propagates; a 500 returns []")
def _():
    for status in FATAL_STATUSES:
        c = Sim(NOTE, [hit("b.md")])
        c.fail = only(status, "GET /vault/a.md")
        assert_eq(raises(lambda: search.find_related(c, "a.md")).status, status)
    c = Sim(NOTE, [hit("b.md")])
    c.fail = only(500, "GET /vault/a.md")
    assert_eq(search.find_related(c, "a.md"), [])


@test("find_related: a fatal status in the tag search or the title search propagates")
def _():
    notes = {"2026-01-01-long-title.md": {"tags": ["alpha"], "text": "x"}}
    for status in FATAL_STATUSES:
        c = Sim(notes, [hit("b.md")])
        c.fail = only(status, "POST /search/simple/?query=alpha")  # pass 1 only
        assert_eq(raises(lambda: search.find_related(c, "2026-01-01-long-title.md")).status, status)
        c = Sim({"2026-01-01-long-title.md": {"text": "x"}}, [hit("b.md")])
        c.fail = only(status, "POST /search/simple/?query=long")  # pass 2 only
        assert_eq(raises(lambda: search.find_related(c, "2026-01-01-long-title.md")).status, status)


@test("find_related: a 500 from search still gives an empty list")
def _():
    c = Sim({"2026-01-01-long-title.md": {"tags": ["alpha"], "text": "x"}}, [hit("b.md")])
    c.fail = only(500, "POST /search/simple/")
    assert_eq(search.find_related(c, "2026-01-01-long-title.md"), [])


@test("_fetch_snippet: a fatal status propagates; a 404 gives an empty snippet")
def _():
    for status in FATAL_STATUSES:
        c = Sim(NOTE)
        c.fail = only(status, "GET /vault/b.md")
        assert_eq(raises(lambda: search._fetch_snippet(c, "b.md")).status, status)
    assert_eq(search._fetch_snippet(Sim(NOTE), "missing.md"), "")


@test("context: a fatal status reading a hit propagates; a 404 prints '(Error reading ...)'")
def _():
    for status in FATAL_STATUSES:
        # The failing hit is the second one, so only the per-hit read can see it.
        c = Sim({**NOTE, "c.md": {"text": "c"}}, [hit("a.md"), hit("c.md")])
        c.fail = only(status, "GET /vault/c.md")
        assert_eq(raises(lambda: search.cmd_context(c, ns(query=["q"], top=3))).status, status)
    out, _err = capture(lambda: search.cmd_context(Sim(NOTE, [hit("gone.md")]), ns(query=["q"], top=3)))
    assert_in("(Error reading:", out)


@test("context: a fatal status in the 'See also' lookup propagates")
def _():
    c = Sim({"a.md": {"tags": ["alpha"], "text": "x"}}, [hit("a.md")])
    c.fail = only(401, "POST /search/simple/?query=alpha")
    assert_eq(raises(lambda: search.cmd_context(c, ns(query=["q"], top=3))).status, 401)


@test("relate --bidirectional: a fatal status on a peer propagates")
def _():
    for status in FATAL_STATUSES:
        c = Sim(NOTE, [hit("b.md")])
        c.fail = only(status, "GET /vault/b.md")
        # The snippet read also hits b.md, so a fatal status stops the run before any write.
        assert_eq(raises(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=True))).status, status)
    # Fail only the peer's PATCH
    c = Sim(NOTE, [hit("b.md")])
    c.fail = lambda m, p: 401 if m == "PATCH" and p == "/vault/b.md" else None
    assert_eq(raises(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=True))).status, 401)


@test("relate --bidirectional: a failed peer write is reported on stderr, not hidden")
def _():
    c = Sim(NOTE, [hit("b.md")])
    c.fail = lambda m, p: 500 if m == "PATCH" and p == "/vault/b.md" else None
    out, err = capture(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=True)))
    assert_in("Updated related: 1 links", out)
    assert_in("b.md", err)
    assert_in("1 of 1", err)


@test("relate --bidirectional: writes the back-link and skips a peer that already has it")
def _():
    notes = {**NOTE, "b.md": {"text": "bee", "frontmatter": {"related": ["[[x]]"]}}}
    c = Sim(notes, [hit("b.md")])
    capture(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=True)))
    assert_eq(c.patched[-1], ("b.md", ["[[x]]", '"[[a]]"']))
    notes["b.md"]["frontmatter"]["related"] = ['"[[a]]"']
    c = Sim(notes, [hit("b.md")])
    capture(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=True)))
    assert_eq([p for p, _ in c.patched], ["a.md"])


@test("relate --bidirectional: a peer that already links as parsed YAML (no quotes) gets no second copy")
def _():
    for existing in (["[[a]]"], ["[[A.md|x]]"]):
        notes = {**NOTE, "b.md": {"text": "bee", "frontmatter": {"related": existing}}}
        c = Sim(notes, [hit("b.md")])
        capture(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=True)))
        assert_eq([p for p, _ in c.patched], ["a.md"], repr(existing))


@test("relate --bidirectional: a peer that links to [[ab]] still gets [[a]]")
def _():
    notes = {**NOTE, "b.md": {"text": "bee", "frontmatter": {"related": ["[[ab]]", "[[x/a]]"]}}}
    c = Sim(notes, [hit("b.md")])
    capture(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=True)))
    assert_eq(c.patched[-1], ("b.md", ["[[ab]]", "[[x/a]]", '"[[a]]"']))


@test("relate: a failed related: write exits with a message, and a fatal status propagates")
def _():
    c = Sim(NOTE, [hit("b.md")])
    c.fail = only(500, "PATCH /vault/a.md")
    e = raises(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=False)), SystemExit)
    assert_in("Failed to update related: on a.md", str(e))
    for status in FATAL_STATUSES:
        c = Sim(NOTE, [hit("b.md")])
        c.fail = only(status, "PATCH /vault/a.md")
        e = raises(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=False)))
        assert_eq(e.status, status)


@test("relate and refresh-links print the same back-link failure message")
def _():
    from scripts import links
    msgs = []
    for run in (
        lambda c: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=True)),
        lambda c: links.cmd_refresh_links(c, ns(path="a.md", top=5, dry_run=False, bidirectional=True)),
    ):
        c = Sim(NOTE, [hit("b.md")])
        c.fail = only(500, "PATCH /vault/b.md")
        msgs.append(capture(lambda: run(c))[1])
    assert_eq(msgs[0], msgs[1])
    assert_eq(msgs[0], "[obsidian] Could not add the back-link to 1 of 1 notes: b.md\n")


@test("relate --bidirectional on the mock server: running it again adds no second back-link")
def _():
    with harness_full() as (run, seed):
        seed({"a.md": "---\ntags: topic\n---\nalpha topic", "b.md": "---\ntags: topic\n---\nbeta topic"})
        for _i in range(3):
            run("relate", "a.md", "--bidirectional")
        assert_eq(run("read", "b.md").stdout.count('"[[a]]"'), 1)



class _Reject(BaseHTTPRequestHandler):
    def _any(self):
        body = b'{"message": "Authorization required"}'
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = _any

    def log_message(self, *_):
        pass


@contextlib.contextmanager
def rejecting_server():
    httpd = QuickHTTPServer(("127.0.0.1", 0), _Reject)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def cli(url: str, *args: str, stdin_key: bool = True) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as d:
        env = {k: v for k, v in os.environ.items() if k != "OBSIDIAN_API_KEY"}
        env["OBSIDIAN_CONFIG_DIR"] = d
        if stdin_key:
            env["OBSIDIAN_API_KEY"] = KEY
        return subprocess.run([sys.executable, str(SCRIPT), "--url", url, *args],
                              capture_output=True, encoding="utf-8", errors="replace", env=env)


@test("cli: relate, context and refresh-links with Obsidian closed exit 3, not 'No related notes found'")
def _():
    url = f"http://127.0.0.1:{dead_port()}"
    for args in (("relate", "a.md"), ("context", "topic"), ("refresh-links", "a.md")):
        r = cli(url, *args)
        assert_eq(r.returncode, 3, f"{args}: {r.stdout}{r.stderr}")
        assert_not_in("No related notes found", r.stdout)


@test("cli: relate, context and recent-sessions with a rejected key fail loudly")
def _():
    with rejecting_server() as port:
        url = f"http://127.0.0.1:{port}"
        for args in (("relate", "a.md"), ("context", "topic"), ("recent-sessions",), ("whoami",)):
            r = cli(url, *args)
            assert_eq(r.returncode, 4, f"{args}: {r.stdout}{r.stderr}")
            assert_in("rejected the API key", r.stderr + r.stdout)
            assert_not_in("No related notes found", r.stdout)
            assert_not_in("No session files found", r.stdout)
            assert_not_in(KEY, r.stdout + r.stderr)


@test("refresh-links: a fatal status in find_related propagates")
def _():
    from scripts import links
    c = Sim({"a.md": {"tags": ["alpha"], "text": "x"}, "b.md": {"text": "y"}}, [hit("b.md")])
    c.fail = only(401, "POST /search/simple/")
    assert_eq(raises(lambda: links.cmd_refresh_links(c, ns(path="a.md", top=5, dry_run=False))).status, 401)


@test("refresh-links: a fatal status on the related: write propagates; a 500 exits with a message")
def _():
    from scripts import links
    for status in FATAL_STATUSES:
        c = Sim(NOTE, [hit("b.md")])
        c.fail = only(status, "PATCH /vault/a.md")
        e = raises(lambda: links.cmd_refresh_links(c, ns(path="a.md", top=5, dry_run=False)))
        assert_eq(e.status, status)
    c = Sim(NOTE, [hit("b.md")])
    c.fail = only(500, "PATCH /vault/a.md")
    e = raises(lambda: links.cmd_refresh_links(c, ns(path="a.md", top=5, dry_run=False)), SystemExit)
    assert_in("Failed to update related", str(e))


@test("refresh-links --bidirectional: a failed back-link is reported, not printed as added")
def _():
    from scripts import links
    c = Sim(NOTE, [hit("b.md")])
    c.fail = only(500, "PATCH /vault/b.md")
    out, err = capture(lambda: links.cmd_refresh_links(
        c, ns(path="a.md", top=5, dry_run=False, bidirectional=True)))
    assert_not_in("+ backlink in b.md", out)
    assert_in("b.md", err)
    c = Sim(NOTE, [hit("b.md")])
    out, err = capture(lambda: links.cmd_refresh_links(
        c, ns(path="a.md", top=5, dry_run=False, bidirectional=True)))
    assert_in("+ backlink in b.md", out)
    assert_eq(err, "")


# -- D2: brain titles with no usable characters -----------------------------

@test("brain: a title with no ASCII letters or digits is refused, like a note name, and nothing is written")
def _():
    with harness_full() as (run, _seed):
        for title in ("日本語", "!!!"):
            r = run("brain", "decision", "--scope", "global", "--title", title, "--content", "x", expect_ok=False)
            assert_eq(r.returncode, 1, r.stdout + r.stderr)
            assert_in("No usable characters", r.stderr)
            assert_in(title, r.stderr)
            assert_not_in("Saved:", r.stdout)


@test("brain: a missing or blank title becomes 'untitled'")
def _():
    from datetime import date
    want = f"Saved: global/decisions/{date.today().isoformat()}-untitled.md"
    for title in (None, "", "   "):
        with harness_full() as (run, _seed):  # a fresh vault, so the name is never suffixed -2
            extra = () if title is None else ("--title", title)
            r = run("brain", "decision", "--scope", "global", *extra, "--content", "x")
            assert_eq(r.stdout.splitlines()[0], want, repr(title))


@test("brain: cli --title 日本語 exits 1 and writes nothing")
def _():
    with harness_full() as (run, _seed):
        r = run("brain", "decision", "--scope", "global", "--title", "日本語", "--content", "x", expect_ok=False)
        assert_eq(r.returncode, 1, r.stdout + r.stderr)
        assert_in("No usable characters", r.stderr)
        assert_not_in("Saved:", r.stdout)
        listing = run("list", "global/decisions", expect_ok=False)
        assert_not_in(".md", listing.stdout.replace("index.md", ""))


# -- D9: brain's related search ---------------------------------------------

@test("brain: a fatal status in the related-notes search propagates; a 500 gives no links")
def _():
    for status in FATAL_STATUSES:
        c = Sim()
        c.fail = only(status, "POST /search/simple/")
        assert_eq(raises(lambda: brain._find_related_for_brain(c, "n.md", "title", "body")).status, status)
    c = Sim()
    c.fail = only(500, "POST /search/simple/")
    assert_eq(brain._find_related_for_brain(c, "n.md", "title", "body"), [])


@test("brain: the related-notes search asks for no context snippets")
def _():
    seen = []
    c = Sim(hits=[{"filename": "a/b.md"}])
    c.fail = lambda method, path: seen.append(path) and None
    assert_eq(brain._find_related_for_brain(c, "n.md", "title", "body"), ["a/b.md"])
    assert_eq(seen, ["/search/simple/?query=title&contextLength=0", "/search/simple/?query=body&contextLength=0"])


# -- Batch D: search --in, find_related per tag, whoami lists, --top, list 404 -------

@test("search --in: filters before the empty check and names the folder")
def _():
    c = Sim(hits=[hit("other/a.md")])
    out, _e = capture(lambda: search.cmd_search(c, ns(query=["q"], context_length=10, in_folder="notes")))
    assert_eq(out, "No results found in notes/.\n")
    out, _e = capture(lambda: search.cmd_search(Sim(hits=[]), ns(query=["q"], context_length=10, in_folder=None)))
    assert_eq(out, "No results found.\n")
    c = Sim(hits=[hit("notes/a.md"), hit("other/b.md")])
    out, _e = capture(lambda: search.cmd_search(c, ns(query=["q"], context_length=10, in_folder="/notes/")))
    assert_in("notes/a.md", out)
    assert_not_in("other/b.md", out)
    assert_in("1 result(s)", out)


@test("find_related: one search per tag, not one 'a OR b' query")
def _():
    queries: list[str] = []

    class Rec(Sim):
        def request(self, method, path, **kw):
            if path.startswith("/search/simple/"):
                queries.append(urllib.parse.parse_qs(path.split("?", 1)[1])["query"][0])
                return {"a": [hit("x.md", 3)], "b": [hit("y.md", 5)]}.get(queries[-1], [])
            return super().request(method, path, **kw)

    c = Rec({"n.md": {"tags": ["#a", "b"]}})
    got = search.find_related(c, "n.md", top=5)
    assert_eq([q for q in queries if q in ("a", "b")], ["a", "b"])
    assert not any(" OR " in q for q in queries), queries
    assert_eq([fn for fn, _s in got], ["y.md", "x.md"])


@test("find_related: tags are deduplicated after stripping #, and a bare # is never searched")
def _():
    queries: list[str] = []

    class Rec(Sim):
        def request(self, method, path, **kw):
            if path.startswith("/search/simple/"):
                queries.append(urllib.parse.parse_qs(path.split("?", 1)[1], keep_blank_values=True)["query"][0])
                return []
            return super().request(method, path, **kw)

    c = Rec({"n.md": {"tags": ["#a", "a", "#", "", "##", "b"]}})
    search.find_related(c, "n.md", top=5)
    assert_eq([q for q in queries if q in ("a", "b", "", "#")], ["a", "b"])


@test("find_related: at most MAX_TAG_QUERIES tag searches, and a score is the max across tags")
def _():
    queries: list[str] = []

    class Rec(Sim):
        def request(self, method, path, **kw):
            if path.startswith("/search/simple/"):
                q = urllib.parse.parse_qs(path.split("?", 1)[1])["query"][0]
                queries.append(q)
                return {"t0": [hit("x.md", 9)], "t1": [hit("x.md", 2)]}.get(q, [])
            return super().request(method, path, **kw)

    c = Rec({"n.md": {"tags": [f"t{i}" for i in range(50)]}})
    got = search.find_related(c, "n.md", top=5)
    assert_eq([q for q in queries if q.startswith("t")], [f"t{i}" for i in range(5)])
    assert_eq(search.MAX_TAG_QUERIES, 5)
    assert_eq(got[0][0], "x.md")
    # a later, lower score must not overwrite the earlier higher one
    seen = {}
    class Rec2(Sim):
        def request(self, method, path, **kw):
            if path.startswith("/search/simple/"):
                q = urllib.parse.parse_qs(path.split("?", 1)[1])["query"][0]
                return {"t0": [hit("x.md", 9), hit("y.md", 5)], "t1": [hit("x.md", 2)]}.get(q, [])
            return super().request(method, path, **kw)
    got = search.find_related(Rec2({"n.md": {"tags": ["t0", "t1"]}}), "n.md", top=5)
    assert_eq([fn for fn, _s in got], ["x.md", "y.md"])


@test("search: a non-list reply from the server prints 'No results found.'")
def _():
    class Odd(Sim):
        def request(self, method, path, **kw):
            return {"error": "x"}
    out, _e = capture(lambda: search.cmd_search(Odd(), ns(query=["q"], context_length=10, in_folder=None)))
    assert_eq(out, "No results found.\n")
    out, _e = capture(lambda: search.cmd_search(Odd(), ns(query=["q"], context_length=10, in_folder="notes")))
    assert_eq(out, "No results found in notes/.\n")


@test("whoami: list and mapping values print as plain text")
def _():
    c = Sim({"identity/me.md": {"frontmatter": {"roles": ["dev", "writer"], "empty": [], "geo": {"city": "X"}}}})
    out, _e = capture(lambda: session.cmd_whoami(c, ns(), cfg={}))
    assert_in("  roles: dev, writer\n", out)
    assert_in("  empty: []\n", out)
    assert_in('  geo: {"city": "X"}\n', out)


@test("cli: --top below 1 is a usage error (exit 2) on every command that takes it")
def _():
    with harness_full() as (run, _seed):
        for cmd in (("recent-sessions",), ("context", "q"), ("relate", "a.md"), ("refresh-links", "a.md"), ("link-health",)):
            for bad in ("-1", "0", "x"):
                r = run(*cmd, "--top", bad, expect_ok=False)
                assert_eq(r.returncode, 2, f"{cmd} {bad}")
                assert_in("--top", r.stderr)


@test("dql (CLI): the fallback prints its warnings on stderr and still lists notes")
def _():
    with harness_full() as (run, seed):
        seed({"n/a.md": "---\ntags: [t]\n---\nbody"})
        r = run("dql", 'LIST FROM #t OR #u AND "x" SORT file.name WHERE contains(tags, "t")')
        assert_in("falling back to jsonlogic", r.stderr)
        assert_in("NOT limited", r.stderr)
        assert_in("SORT ignored", r.stderr)
        assert_in("n/a.md", r.stdout)
        assert_not_in("NOT limited", r.stdout)


@test("dql: only HTTP 400 means Dataview is missing; text in other errors does not trigger the fallback")
def _():
    c = Sim(hits=[])
    c.fail = only(500, "POST /search/")  # message: "stub failure 500"
    e = raises(lambda: search.cmd_dql(c, ns(query=["LIST"])))
    assert_eq(e.status, 500)

    class Msg(Sim):
        def request(self, method, path, **kw):
            if "dql" in (kw.get("content_type") or ""):
                raise ObsidianError(500, "HTTP 500: errorCode 400 dataview tryQuery")
            return []  # a fallback query would succeed
    assert_eq(raises(lambda: search.cmd_dql(Msg(), ns(query=["LIST"]))).status, 500)


@test("list: a missing folder is 'Folder not found', exit 1, no raw JSON")
def _():
    from scripts import files
    c = Sim()
    try:
        capture(lambda: files.cmd_list(c, ns(folder="_meta/nosuch")))
    except SystemExit as e:
        assert_eq(str(e), "Folder not found: _meta/nosuch/")
    else:
        raise AssertionError("no SystemExit")


# -- D3: recent-sessions and whoami -----------------------------------------

SESSIONS = {"_meta/sessions/20260101-000000.md": "one", "_meta/sessions/20260102-000000.md": "two"}


@test("recent-sessions: a fatal status listing or reading propagates")
def _():
    for status in FATAL_STATUSES:
        c = StubClient(SESSIONS)
        c.fail[("GET", "_meta/sessions/")] = status
        assert_eq(raises(lambda: session.cmd_recent_sessions(c, ns(top=3))).status, status)
        c = StubClient(SESSIONS)
        c.fail[("GET", "_meta/sessions/20260102-000000.md")] = status
        assert_eq(raises(lambda: session.cmd_recent_sessions(c, ns(top=3))).status, status)


@test("recent-sessions: output contract for the normal and empty cases")
def _():
    out, _err = capture(lambda: session.cmd_recent_sessions(StubClient({}), ns(top=3)))
    assert_eq(out, "No session files found in _meta/sessions/.\n")
    out, _err = capture(lambda: session.cmd_recent_sessions(StubClient(SESSIONS), ns(top=1)))
    assert_in("# _meta/sessions/20260102-000000.md", out)
    assert_in("two", out)
    assert_not_in("20260101", out)
    c = StubClient(SESSIONS)
    c.fail[("GET", "_meta/sessions/20260102-000000.md")] = 500
    out, _err = capture(lambda: session.cmd_recent_sessions(c, ns(top=1)))
    assert_in("(Error reading _meta/sessions/20260102-000000.md:", out)


@test("whoami: prints the identity frontmatter; 404 prints the hint; a fatal status propagates")
def _():
    c = Sim({"identity/me.md": {"frontmatter": {"name": "Ada", "role": "dev"}}})
    out, _err = capture(lambda: session.cmd_whoami(c, ns(), cfg={}))
    assert_eq(out, "Identity: identity/me.md\n  name: Ada\n  role: dev\n")
    out, _err = capture(lambda: session.cmd_whoami(Sim(), ns(), cfg={}))
    assert_in("Identity note not found at identity/me.md", out)
    for status in FATAL_STATUSES:
        c = Sim({"identity/me.md": {}})
        c.fail = only(status, "GET /vault/identity/me.md")
        assert_eq(raises(lambda: session.cmd_whoami(c, ns(), cfg={})).status, status)


# -- D4/D5: setup validates the URL -----------------------------------------

BAD_URLS = [
    ("https://127.0.0.1:abc", "Invalid URL"),
    ("https://127.0.0.1:99999", "Invalid URL"),
    ("http://[::1", "Invalid URL"),
    ("localhost:27123", "must start with http:// or https://"),
    ("http://example.com:1", "Refusing to send the API key over plain HTTP"),
]


@test("setup: a bad or unsafe URL exits 1 with a clear message, no traceback, no key")
def _():
    for url, needle in BAD_URLS:
        r = cli(url, "setup")
        both = r.stdout + r.stderr
        assert_eq(r.returncode, 1, f"{url}: {both}")
        assert_not_in("Traceback", both, url)
        assert_in(needle, both, url)
        assert_not_in("Cannot reach Obsidian", both, url)
        assert_not_in("[OK] Using plain HTTP", both, url)
        assert_not_in(KEY, both, url)


@test("validate_url and setup: a non-http(s) scheme like ftp:// is rejected cleanly")
def _():
    from scripts.client import validate_url
    assert_in("Unsupported URL scheme", raises(lambda: validate_url("ftp://x")).message)
    r = cli("ftp://x", "setup")
    assert_eq(r.returncode, 1, r.stdout + r.stderr)
    assert_in("Unsupported URL scheme", r.stdout + r.stderr)
    assert_not_in("Traceback", r.stdout + r.stderr)
    assert_not_in(KEY, r.stdout + r.stderr)


@test("setup: a valid loopback http URL still passes against the mock server")
def _():
    with harness_full() as (run, _seed):
        r = run("setup")
        assert_in("[OK] Using plain HTTP", r.stdout)
        assert_in("Setup complete", r.stdout)


@test("setup: a non-loopback URL with no key still reports the key problem too")
def _():
    r = cli("http://example.com:1", "setup", stdin_key=False)
    assert_eq(r.returncode, 1)
    assert_in("[!!]", r.stdout)
    assert_in("Refusing to send the API key over plain HTTP", r.stdout + r.stderr)


# -- D7: link-health resolves like links.py --------------------------------

def link_health(vault: dict[str, str], top: int = 50) -> str:
    out, _err = capture(lambda: health.cmd_link_health(StubClient(vault), ns(top=top)))
    return out


@test("link-health: an escaped pipe in a table is not a broken link or an orphan")
def _():
    out = link_health({"tbl.md": "t", "n.md": "| [[tbl\\|alias]] |"})
    assert_in("Broken links: 0", out)
    assert_not_in("  tbl.md", out)


@test("link-health: links match case-insensitively")
def _():
    out = link_health({"case.md": "t", "n.md": "[[Case]]"})
    assert_in("Broken links: 0", out)
    assert_not_in("  case.md", out)
    out = link_health({"x/case.md": "t", "n.md": "[[Case]]"})  # found by name, not by path
    assert_in("Broken links: 0", out)
    assert_not_in("  x/case.md", out)


@test("link-health: a dotted title like 'Python 3.12' counts as a backlink and a missing one is broken")
def _():
    out = link_health({"Python 3.12.md": "t", "n.md": "[[Python 3.12]] and [[Gone 3.12]]"})
    assert_in("Broken links: 1", out)
    assert_in("n.md: [[Gone 3.12]]", out)
    assert_not_in("  Python 3.12.md", out)


@test("link-health: a dotted product name is a note title, so a missing one is broken and a present one counts")
def _():
    out = link_health({"Node.js.md": "t", "n.md": "[[Node.js]] and [[ASP.NET]] and ![[pic.PNG]]"})
    assert_in("Broken links: 1", out)
    assert_in("n.md: [[ASP.NET]]", out)
    assert_not_in("  Node.js.md", out)


@test("link-health: a Markdown link counts as a backlink; external and image links are ignored")
def _():
    out = link_health({"md-only.md": "t", "n.md": "[x](md-only.md) [web](https://example.com/a.md) ![i](pic.png)"})
    assert_in("Broken links: 0", out)
    assert_not_in("  md-only.md", out)


@test("link-health: headings, aliases, embeds of images, code and a missing note")
def _():
    vault = {"a.md": "t", "b.md": "[[a#h|al]] ![[pic.png]] `[[nope]]`\n```\n[[nope2]]\n```\n[[missing]]"}
    out = link_health(vault)
    assert_in("Broken links: 1", out)
    assert_in("b.md: [[missing]]", out)
    assert_in("Orphaned notes: 1", out)
    assert_in("  b.md", out)
    assert_not_in("  a.md", out)


@test("link-health: a Markdown link relative to a subfolder note resolves")
def _():
    out = link_health({"x.md": "t", "sub/n.md": "[t](../x.md)"})
    assert_not_in("  x.md", out)  # x.md has a backlink, so it is not an orphan


@test("link-health: a %20-encoded Markdown link resolves to the note with a space")
def _():
    out = link_health({"my note.md": "t", "n.md": "[t](my%20note.md)"})
    assert_not_in("  my note.md", out)


@test("link-health: an <angle-bracket> Markdown link resolves")
def _():
    out = link_health({"my note.md": "t", "n.md": "[t](<my note.md>)"})
    assert_not_in("  my note.md", out)


@test("link-health: a Markdown link to a missing note is not reported as broken")
def _():
    out = link_health({"n.md": "[t](gone.md)"})
    assert_in("Broken links: 0", out)


@test("link-health: an external https .md link is neither broken nor a backlink")
def _():
    # a note at the odd path "https:/example.com/x.md" would match if the link were not filtered out
    out = link_health({"https:/example.com/x.md": "t", "x.md": "t", "n.md": "[t](https://example.com/x.md)"})
    assert_in("Broken links: 0", out)
    assert_in("  https:/example.com/x.md", out)  # still an orphan: the external link is not a backlink


# -- untested commands: behavior -------------------------------------------

@test("vault-status: counts notes by top-level folder")
def _():
    c = StubClient({"a/x.md": "t", "a/y.md": "t", "b/z.md": "t", "root.md": "t"})
    out, _err = capture(lambda: health.cmd_vault_status(c, ns()))
    assert_in("Vault: 4 notes", out)
    assert_in("a                    2", out)
    assert_in("(root)               1", out)


@test("vault-status and link-health: a fatal status propagates")
def _():
    for status in FATAL_STATUSES:
        c = StubClient({"a.md": "t"})
        c.fail[("GET", "")] = status
        assert_eq(raises(lambda: health.cmd_vault_status(c, ns())).status, status)
        assert_eq(raises(lambda: health.cmd_link_health(c, ns(top=5))).status, status)


@test("backlinks: lists the notes that mention the stem, and says so when none do")
def _():
    with harness_full() as (run, seed):
        seed({"notes/target.md": "t", "notes/other.md": "see [[target]] here", "notes/lone.md": "nothing"})
        out = run("backlinks", "notes/target.md").stdout
        assert_in("Backlinks for [[target]]:", out)
        assert_in("notes/other.md", out)
        out = run("backlinks", "notes/lone.md").stdout
        assert_in("No backlinks found for [[lone]]", out)


@test("relate: prints matches, --dry-run writes nothing, a real run writes related")
def _():
    c = Sim(NOTE, [hit("b.md")])
    out, _err = capture(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=True, bidirectional=False)))
    assert_in("Found 1 related note(s):", out)
    assert_in("  - [[b.md]] — bee text", out)
    assert_in("(dry run", out)
    assert_eq(c.patched, [])
    c = Sim(NOTE, [hit("b.md")])
    out, _err = capture(lambda: search.cmd_relate(c, ns(path="a.md", top=10, dry_run=False, bidirectional=False)))
    assert_in("Updated related: 1 links", out)
    assert_eq(c.patched, [("a.md", ['"[[b]]"'])])
    out, _err = capture(lambda: search.cmd_relate(Sim({"a.md": {"text": "x"}}), ns(path="a.md", top=10, dry_run=True, bidirectional=False)))
    assert_in("No related notes found.", out)


@test("context: prints the top hit and a 'See also' section")
def _():
    c = Sim({"alpha-note.md": {"text": "alpha body", "tags": ["t"]}, "c.md": {"text": "see me"}},
            [hit("alpha-note.md", 2), hit("c.md", 1)])
    out, _err = capture(lambda: search.cmd_context(c, ns(query=["q"], top=1)))
    assert_in("# alpha-note.md  (score: 2)", out)
    assert_in("--- See also ---", out)
    assert_in("[[c.md]]", out)


@test("recent-sessions: a 500 listing the folder warns with the error and is not reported as empty")
def _():
    c = StubClient(SESSIONS)
    c.fail[("GET", "_meta/sessions/")] = 500
    out, err = capture(lambda: session.cmd_recent_sessions(c, ns(top=3)))
    assert_not_in("No session files found", out)
    assert_not_in("No session files found", err)
    assert_in("stub failure 500", err)
    c = StubClient({})  # a missing folder (404) keeps the contract text
    out, _err = capture(lambda: session.cmd_recent_sessions(c, ns(top=3)))
    assert_eq(out, "No session files found in _meta/sessions/.\n")


@test("find_related: the snippet skips frontmatter and horizontal rules, and keeps text between two rules")
def _():
    notes = {"a.md": {"tags": ["alpha"], "text": "x"},
             "fm.md": {"text": "---\ntitle: T\n---\n\n# H\nbody one\n"},
             "dots.md": {"text": "---\ntitle: T\n...\nbody dots\n"},
             "hr.md": {"text": "# T\n---\nbetween rules\n---\nafter\n"},
             "plain.md": {"text": "just text\nmore\n"}}
    c = Sim(notes, [hit(n) for n in ("fm.md", "dots.md", "hr.md", "plain.md")])
    got = dict(search.find_related(c, "a.md"))
    assert_eq(got, {"fm.md": "body one", "dots.md": "body dots", "hr.md": "between rules", "plain.md": "just text"})


@test("context: a response that is not a list reads as no results, with no traceback")
def _():
    out, _err = capture(lambda: search.cmd_context(Sim(NOTE, {"message": "oops"}), ns(query=["q"], top=3)))
    assert_in("No results found.", out)


@test("tags: a malformed entry in the list form is skipped, not a KeyError")
def _():
    class Tags(Sim):
        def request(self, method, path, **kw):
            return {"tags": [{"name": "ok", "count": 2}, {"count": 5}, {"name": "nocount"}, "junk"]}
    out, _err = capture(lambda: search.cmd_tags(Tags(), ns()))
    assert_in("#ok", out)
    assert_in("#nocount", out)
    assert_not_in("junk", out)


@test("recent-sessions: a file without a timestamp name (README.md) is left out")
def _():
    with harness_full() as (run, seed):
        seed({"_meta/sessions/2026-11-21-100000.md": "# Stamped\n", "_meta/sessions/README.md": "# Readme\n"})
        out = run("recent-sessions", "--top", "3").stdout
        heads = list(dict.fromkeys(re.findall(r"^# (_meta/sessions/\S+)", out, re.M)))
        assert_eq(heads, ["_meta/sessions/2026-11-21-100000.md"])


@test("--help shows the usage text, the usage includes search --in, and no hook command is left")
def _():
    with harness_full() as (run, _seed):
        out = run("--help").stdout
        assert_in("obsidian search <query...>", out)
        assert_in("--in", out.split("obsidian context")[0])
        assert_not_in("hook", out.lower())


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in TESTS:
        try:
            fn()
            print(f"  PASS  {name}")
            passed += 1
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL  {name}\n        {type(e).__name__}: {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
