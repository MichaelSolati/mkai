#!/usr/bin/env python3
"""Whole-branch fixes: fatal statuses at the CLI, probes that fail closed, symlinked credentials.

A small proxy sits in front of the mock server and answers chosen requests with a
chosen status, or drops the connection, so the real CLI sees partial failures.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from helpers import SCRIPT, config_env, make_config_dir, make_seed, start_server, assert_eq, assert_in, assert_not_in, assert_mode, POSIX
from mock_server import QuickThreadingHTTPServer

TESTS: list[tuple[str, ...]] = []


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


class _Proxy(BaseHTTPRequestHandler):
    """Forwards to the mock server unless a rule matches ``(method, path)``.

    A rule returns a status to answer with, ``"drop"`` to close the connection, or None to pass.
    """

    def _go(self):
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n) if n else None
        verdict = next((v for v in (r(self.command, self.path) for r in self.server.rules) if v), None)
        if verdict == "drop":
            self.close_connection = True
            self.connection.close()
            return
        if verdict:
            self.send_response(verdict)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        conn = HTTPConnection("127.0.0.1", self.server.upstream)
        conn.request(self.command, self.path, body=body, headers=dict(self.headers))
        resp = conn.getresponse()
        data = resp.read()
        self.send_response(resp.status)
        for k, v in resp.getheaders():
            if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        conn.close()

    do_GET = do_PUT = do_POST = do_PATCH = do_DELETE = do_MOVE = do_COPY = _go

    def log_message(self, *_):
        pass


@contextmanager
def flaky():
    """Yield ``(cli, seed, vault, rules)``. Append callables to *rules* to inject failures."""
    proc, port = start_server()
    srv = QuickThreadingHTTPServer(("127.0.0.1", 0), _Proxy)
    srv.upstream, srv.rules = port, []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    env = {**os.environ, "OBSIDIAN_CONFIG_DIR": make_config_dir()}
    env.pop("OBSIDIAN_API_KEY", None)
    url = f"http://127.0.0.1:{srv.server_address[1]}"

    def cli(*args: str, env_extra: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "--url", url, *args],
                              capture_output=True, encoding="utf-8", errors="replace", env={**env, **(env_extra or {})})

    def vault(path: str) -> str | None:
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/vault/{path}",
                                         headers={"Accept": "text/markdown"})
            with urllib.request.urlopen(req) as r:
                return r.read().decode()
        except urllib.error.HTTPError:
            return None

    try:
        yield cli, make_seed(port), vault, srv.rules
    finally:
        srv.shutdown()
        srv.server_close()
        proc.terminate()
        proc.wait(timeout=5)


def get_note(status):
    """A rule: answer GET of a single note (a path ending in .md) with *status*."""
    return lambda m, p: status if m == "GET" and p.split("?")[0].endswith(".md") else None


def get_listing(status):
    """A rule: answer GET of a folder listing (a path ending in /) with *status*."""
    return lambda m, p: status if m == "GET" and p.split("?")[0].endswith("/") else None


def on(method: str, needle: str, status):
    return lambda m, p: status if m == method and needle in p else None


EXIT_FOR = {3: 3, 401: 4, 403: 4}
FATAL_RULES = (("drop", 3), (401, 4), (403, 4))


# -- G11 / G1: fatal statuses reach the CLI exit codes ---------------------

@test("cli: a 403 exits 4 for read, write and an ordinary command")
def _():
    for status in (401, 403):
        with flaky() as (cli, seed, vault, rules):
            seed({"a.md": "alpha"})
            rules.append(lambda m, p: status if p.startswith("/vault/") else None)
            for args in (("read", "a.md"), ("write", "n.md", "--content", "x"), ("list",)):
                r = cli(*args)
                assert_eq(r.returncode, 4, f"{status} {args}: {r.stdout}{r.stderr}")
                assert_in("rejected the API key", r.stderr)


RELATED = {
    "a.md": "---\ntags: [alpha]\n---\n# A\nalpha text\n",
    "b.md": "---\ntags: [alpha]\n---\n# B\nalpha text\n",
}


@test("cli: refresh-links works against the mock (the probe the failure tests rely on)")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(RELATED)
        r = cli("refresh-links", "a.md", "--bidirectional")
        assert_eq(r.returncode, 0, r.stderr)
        assert_in("Updated related", r.stdout)
        assert_in("+ backlink in b.md", r.stdout)


@test("cli: refresh-links exits 3, 4 or 5-class codes when the related: write hits a fatal error")
def _():
    for verdict, code in FATAL_RULES:
        with flaky() as (cli, seed, vault, rules):
            seed(RELATED)
            rules.append(on("PATCH", "/vault/a.md", verdict))
            r = cli("refresh-links", "a.md")
            assert_eq(r.returncode, code, f"{verdict}: {r.stdout}{r.stderr}")
            assert_not_in("Failed to update related", r.stderr)


@test("cli: refresh-links --bidirectional exits 4 or 3 when a back-link write is rejected or dropped")
def _():
    for verdict, code in FATAL_RULES:
        with flaky() as (cli, seed, vault, rules):
            seed(RELATED)
            rules.append(on("PATCH", "/vault/b.md", verdict))
            r = cli("refresh-links", "a.md", "--bidirectional")
            assert_eq(r.returncode, code, f"{verdict}: {r.stdout}{r.stderr}")


@test("cli: refresh-links --bidirectional with a 500 on the back-link says so and does not claim success")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(RELATED)
        rules.append(on("PATCH", "/vault/b.md", 500))
        r = cli("refresh-links", "a.md", "--bidirectional")
        assert_eq(r.returncode, 0, r.stderr)
        assert_not_in("+ backlink in b.md", r.stdout)
        assert_in("Could not add the back-link", r.stderr)


# -- G9: an existence probe never reads an error as "not found" ------------

EXISTING = {"notes/my-note.md": "keep me", "x/a.md": "move me", "y/index.md": "# Y\n"}


@test("write: a 500 while checking whether the note exists does not overwrite it")
def _():
    for rule in (get_note(500), get_listing(500)):
        with flaky() as (cli, seed, vault, rules):
            seed(EXISTING)
            rules.append(rule)
            r = cli("write", "notes/My Note", "--content", "clobbered")
            assert r.returncode != 0, f"write went through: {r.stdout}{r.stderr}"
            assert_eq(vault("notes/my-note.md"), "keep me")
            assert_not_in("Traceback", r.stderr)


@test("write: a 500 on a folder listing does not slugify past a folder that exists")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed({"Projects/Old Note.md": "old"})
        rules.append(get_listing(500))
        r = cli("write", "Projects/My Idea", "--content", "x")
        assert r.returncode != 0, f"{r.stdout}{r.stderr}"
        assert_eq(vault("projects/my-idea.md"), None)
        assert_eq(vault("Projects/my-idea.md"), None)


@test("append and init: a 500 on the existence probe stops the command")
def _():
    cases = (
        (("append", "notes/My Note", "--content", "more"), "notes/my-note.md"),
        (("init", "notes/My Note"), "notes/my-note.md"),
    )
    for args, path in cases:
        with flaky() as (cli, seed, vault, rules):
            seed(EXISTING)
            rules.append(get_note(500))
            r = cli(*args)
            assert r.returncode != 0, f"{args}: {r.stdout}{r.stderr}"
            assert_eq(vault(path), "keep me", str(args))


@test("brain: a 500 while picking a free name does not overwrite today's note")
def _():
    with flaky() as (cli, seed, vault, rules):
        first = cli("brain", "decision", "--scope", "global", "--title", "Pick", "--content", "original")
        assert_eq(first.returncode, 0, first.stderr)
        path = next(w for w in first.stdout.split() if w.endswith(".md"))
        rules.append(get_note(500))
        r = cli("brain", "decision", "--scope", "global", "--title", "Pick", "--content", "second")
        assert r.returncode != 0, f"{r.stdout}{r.stderr}"
        assert_in("original", vault(path) or "")


@test("move and rename: a 500 is not reported as 'not found' and nothing moves")
def _():
    for args in (("move", "x/a.md", "--to", "y"), ("rename", "x/a.md", "--to", "b")):
        for rule in (get_note(500),):
            with flaky() as (cli, seed, vault, rules):
                seed(EXISTING)
                rules.append(rule)
                r = cli(*args)
                assert r.returncode != 0, f"{args}: {r.stdout}{r.stderr}"
                assert_not_in("not found", r.stdout + r.stderr)
                assert_eq(vault("x/a.md"), "move me")


@test("move: a missing source is still reported as not found")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(EXISTING)
        r = cli("move", "x/gone.md", "--to", "y")
        assert_eq(r.returncode, 1)
        assert_in("not found", r.stderr)


@test("folder-create and folder-move: a 500 on the existence probe stops the command")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(EXISTING)
        rules.append(on("GET", "/vault/y/index.md", 500))
        r = cli("folder-create", "y")
        assert r.returncode != 0, f"{r.stdout}{r.stderr}"
        assert_eq(vault("y/index.md"), "# Y\n")
    with flaky() as (cli, seed, vault, rules):
        seed({"s/a.md": "a", "t/s/a.md": "other"})
        rules.append(on("GET", "/vault/t/s/a.md", 500))
        r = cli("folder-move", "s", "--to", "t")
        assert r.returncode != 0, f"{r.stdout}{r.stderr}"
        assert_eq(vault("t/s/a.md"), "other")
        assert_eq(vault("s/a.md"), "a")


@test("write: offline, rejected-key and TLS-class errors on the probe keep their exit codes")
def _():
    for verdict, code in FATAL_RULES:
        with flaky() as (cli, seed, vault, rules):
            seed(EXISTING)
            rules.append(get_note(verdict))
            r = cli("write", "notes/My Note", "--content", "x")
            assert_eq(r.returncode, code, f"{verdict}: {r.stdout}{r.stderr}")
            assert_eq(vault("notes/my-note.md"), "keep me")


@test("write: a note that really is missing (404) is created")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(EXISTING)
        r = cli("write", "notes/Fresh Note", "--content", "hi")
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(vault("notes/fresh-note.md"), "hi")


# -- G5: a symlinked credential file stays a link ---------------------------

@test("write_private: writes through a symlinked .env, keeps the link, leaves the target 0600")
def _():
    from scripts import auth
    with tempfile.TemporaryDirectory() as d:
        real = Path(d) / "dotfiles" / ".env"
        real.parent.mkdir()
        real.write_text("OBSIDIAN_API_KEY=old\n")
        real.chmod(0o644)
        link = Path(d) / "config" / ".env"
        link.parent.mkdir()
        link.symlink_to(real)
        auth.write_private(link, "OBSIDIAN_API_KEY=new\n")
        assert link.is_symlink(), "the link was replaced by a regular file"
        assert_eq(real.read_text(), "OBSIDIAN_API_KEY=new\n")
        assert_mode(real, 0o600)
        assert_eq(sorted(p.name for p in real.parent.iterdir()), [".env"])


@test("write_private: a new file is created 0600")
def _():
    from scripts import auth
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "config.json"
        auth.write_private(p, "{}")
        assert_mode(p, 0o600)


# -- G10: delete does not list the entry it removes itself ------------------

@test("delete: the note's own folder-index entry is not a backlink to review, other backlinks are")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed({
            "docs/beta.md": "beta",
            "docs/index.md": "# Docs\n\n- [[docs/alpha|Alpha]]\n- [[docs/beta|Beta]]\n",
            "docs/alpha.md": "see [[docs/beta]]\n",
            "other/index.md": "# Other\n\n- [[docs/beta|Beta elsewhere]]\n",
        })
        for extra in (("--dry-run",), ()):
            r = cli("delete", *extra, "docs/beta.md")
            assert_eq(r.returncode, 0, r.stderr)
            assert_in("docs/alpha.md:1", r.stdout)
            assert_in("other/index.md:3", r.stdout)
            assert_not_in("docs/index.md", r.stdout)
        assert_not_in("[[docs/beta", vault("docs/index.md") or "")


@test("delete: with only its own index entry pointing at it, no backlink section is printed")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed({"docs/beta.md": "beta", "docs/index.md": "# Docs\n\n- [[docs/beta|Beta]]\n"})
        r = cli("delete", "docs/beta.md")
        assert_eq(r.returncode, 0, r.stderr)
        assert_not_in("Backlinks", r.stdout)


# -- D2/D3: './' and titled Markdown links count and follow a move ------------

@test("delete and move: './' and titled Markdown links are backlinks, and a move keeps them pointing at the file")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed({"m1.md": "one", "m2.md": '[x](m1.md "t")\n[y](./m1.md)\n'})
        r = cli("delete", "--dry-run", "m1.md")
        assert_in("m2.md:1", r.stdout)
        assert_in("m2.md:2", r.stdout)
        r = cli("move", "m1.md", "--to", "sub")
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(vault("m2.md"), '[x](sub/m1.md "t")\n[y](./sub/m1.md)\n')


# -- G3, G13: the docs say what the code does --------------------------------

@test("docs: auth status shows the last 4 key characters and the docs say so; exit 1 is not 'all JSON'")
def _():
    root = Path(__file__).resolve().parent.parent
    for name in ("README.md", "SKILL.md"):
        text = (root / name).read_text()
        assert_in("last 4 characters", text, name)
        assert_not_in("never reveals the key", text, name)
        assert_not_in("doesn't print the key", text, name)
        assert_not_in("Most commands print JSON", text, name)
        assert_in("Refused input", text, name)
    with flaky() as (cli, seed, vault, rules):
        r = cli("auth", "status")
        assert_eq(json.loads(r.stdout)["key"], "\u20260000")  # the dummy key ends in 0000


# -- index step failures: warn, and the link rewrite still runs --------------

INDEX_VAULT = {"box/a.md": "alpha", "box/index.md": "# Box\n\n- [[box/a|A]]\n", "other/x.md": "x", "other/index.md": "# Other\n"}


def warns(r) -> int:
    return r.stderr.count("[obsidian] Index not updated")


@test("rename: a key or connection failure on the index warns and sets the exit code")
def _():
    for rule, code in (((lambda: on("GET", "/box/index.md", 401)), 4), ((lambda: on("GET", "/box/index.md", "drop")), 3)):
        with flaky() as (cli, seed, vault, rules):
            seed(INDEX_VAULT)
            rules.append(rule())
            r = cli("rename", "box/a.md", "--to", "b.md")
            assert_eq(r.returncode, code, r.stderr)
            assert_eq(warns(r), 1, r.stderr)
            assert_eq(vault("box/b.md"), "alpha")


@test("move: a failure reading the old index warns once and exits 4 or 3")
def _():
    for status, code in ((401, 4), ("drop", 3)):
        with flaky() as (cli, seed, vault, rules):
            seed(INDEX_VAULT)
            rules.append(on("GET", "/box/index.md", status))
            r = cli("move", "box/a.md", "--to", "other")
            assert_eq(r.returncode, code, r.stderr)
            assert_eq(warns(r), 1, r.stderr)
            assert_eq(vault("other/a.md"), "alpha")


@test("move: a failure reading the new index warns once and exits 4 or 3")
def _():
    for status, code in ((401, 4), ("drop", 3)):
        with flaky() as (cli, seed, vault, rules):
            seed(INDEX_VAULT)
            rules.append(on("GET", "/other/index.md", status))
            r = cli("move", "box/a.md", "--to", "other")
            assert_eq(r.returncode, code, r.stderr)
            assert_eq(warns(r), 1, r.stderr)
            assert_eq(vault("other/a.md"), "alpha")


@test("move: when the move fails, the rolled-back index entry warns as well")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(INDEX_VAULT)
        rules.append(on("GET", "/box/index.md", 401))
        rules.append(on("MOVE", "/box/a.md", 500))
        r = cli("move", "box/a.md", "--to", "other")
        assert r.returncode != 0, r.stdout
        assert_eq(warns(r), 2, r.stderr)


@test("an unwritable config folder gives a clean exit-1 error from auth set and auth trust --reset")
def _():
    if not POSIX:
        return  # a Windows folder can't be made read-only by mode
    if os.getuid() == 0:
        return
    with tempfile.TemporaryDirectory() as d:
        locked = Path(d) / "locked"
        locked.mkdir()
        locked.chmod(0o555)
        env = {k: v for k, v in os.environ.items() if k != "OBSIDIAN_API_KEY"}
        env.update(OBSIDIAN_CONFIG_DIR=str(locked / "cfg"), PATH="/nonexistent")
        try:
            for args, stdin in ((("auth", "set"), "key-1234567890abcdef\n"), (("auth", "trust", "--reset"), "")):
                r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, encoding="utf-8", errors="replace",
                                   env=env, input=stdin)
                assert_eq(r.returncode, 1, " ".join(args) + r.stdout + r.stderr)
                assert_not_in("Traceback", r.stderr)
                assert_in("config", r.stderr)
        finally:
            locked.chmod(0o755)


@test("print_note shows a list value as 'a, b', like whoami does")
def _():
    import io
    from contextlib import redirect_stdout
    sys.path.insert(0, str(SCRIPT.parent.parent))
    from scripts.utils import print_note
    buf = io.StringIO()
    with redirect_stdout(buf):
        print_note({"path": "n.md", "content": "x", "frontmatter": {"tags": ["a", "b"], "n": 3}})
    assert_in("  tags: a, b", buf.getvalue())
    assert_not_in("['a'", buf.getvalue())


# -- batch 3: core CLI ---------------------------------------------------

def _config_run(cfg_dir: str, *args: str, env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "OBSIDIAN_CONFIG_DIR": cfg_dir, "PATH": "/nonexistent", **(env_extra or {})}
    env.pop("OBSIDIAN_API_KEY", None)
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, encoding="utf-8", errors="replace", env=env, input="key-1234567890abcdef\n")


@test("config.json: a non-UTF-8 file is refused like invalid JSON, never overwritten, no traceback")
def _():
    with tempfile.TemporaryDirectory() as d:
        cfg = Path(d) / "config.json"
        bad = b"{\"url\": \"https://x\xff\"}"
        cfg.write_bytes(bad)
        r = _config_run(d, "auth", "trust", "--reset")
        assert_not_in("Traceback", r.stderr)
        assert_in("isn't valid JSON", r.stderr)
        assert_eq(cfg.read_bytes(), bad)


@test("config.json: a UTF-8 byte-order mark is read, not treated as corrupt")
def _():
    sys.path.insert(0, str(SCRIPT.parent.parent))
    from scripts import settings
    with config_env() as d:
        (d / "config.json").write_bytes(b"\xef\xbb\xbf{\"url\": \"https://h:1\"}")
        assert_eq(settings.load_settings(), {"url": "https://h:1"})
        settings.save_settings({"port": 2})  # a corrupt file would raise SettingsError here
        assert_eq(settings.load_settings(), {"url": "https://h:1", "port": 2})


def _listing(path: str):
    """A rule: answer GET of the folder listing at *path* (like ``sub/``) with a 500."""
    return lambda m, p: 500 if m == "GET" and p.split("?")[0] == f"/vault/{path}" else None


SCAN = {"a.md": "alpha", "sub/b.md": "see [[a]]", "other/c.md": "x"}
SCAN_WARN = "[obsidian] could not list sub: "
SCAN_TAIL = ", so what is under it was not checked."


@test("link scan: backlinks warns once for a folder it could not list")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(SCAN)
        rules.append(_listing("sub/"))
        r = cli("backlinks", "a.md")
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(r.stderr.count(SCAN_WARN), 1, r.stderr)
        assert_in(SCAN_TAIL, r.stderr)


@test("link scan: delete --dry-run warns for a folder it could not list")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(SCAN)
        rules.append(_listing("sub/"))
        r = cli("delete", "a.md", "--dry-run")
        assert_eq(r.returncode, 0, r.stderr)
        assert_in(SCAN_WARN, r.stderr)


@test("link scan: link-health warns for a folder it could not list")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(SCAN)
        rules.append(_listing("sub/"))
        r = cli("link-health")
        assert_eq(r.returncode, 0, r.stderr)
        assert_in(SCAN_WARN, r.stderr)


@test("link scan: a move with auto_update_links off warns and still moves")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed({"__config__": {"auto_update_links": False}, **SCAN})
        rules.append(_listing("sub/"))
        r = cli("move", "a.md", "--to", "dest")
        assert_eq(r.returncode, 0, r.stderr)
        assert_in(SCAN_WARN, r.stderr)
        assert_eq(vault("dest/a.md"), "alpha")


@test("link scan: a healthy vault stays quiet; a fatal listing error still exits 4 without the warning")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed(SCAN)
        r = cli("backlinks", "a.md")
        assert_not_in("could not list", r.stderr)
    with flaky() as (cli, seed, vault, rules):
        seed(SCAN)
        rules.append(lambda m, p: 403 if m == "GET" and p.split("?")[0] == "/vault/sub/" else None)
        r = cli("backlinks", "a.md")
        assert_eq(r.returncode, 4, r.stderr)
        assert_not_in("could not list", r.stderr)


@test("link scan: a folder that does not exist (404 at the top) is quiet, a 500 there is named")
def _():
    import io
    from contextlib import redirect_stderr
    sys.path.insert(0, str(SCRIPT.parent.parent))
    from scripts.client import ObsidianError
    from scripts.utils import list_all_files

    class Gone:
        def __init__(self, status):
            self.status = status

        def request(self, method, path, **kw):
            raise ObsidianError(self.status, "nope")

    for status, warned in ((404, False), (500, True)):
        err = io.StringIO()
        with redirect_stderr(err):
            assert_eq(list_all_files(Gone(status), "nofolder"), [])
        assert_eq("could not list nofolder: nope" in err.getvalue(), warned, err.getvalue())


@test("link-health: an unreadable note is named on stderr after the report, exit 0")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed({"a.md": "see [[b]]", "b.md": "x", "c.md": "links [[a]]"})
        rules.append(lambda m, p: 500 if m == "GET" and p.split("?")[0] == "/vault/c.md" else None)
        r = cli("link-health")
        assert_eq(r.returncode, 0, r.stderr)
        assert_in("could not read 1 note(s), so orphans may be wrong: c.md", r.stderr)
        assert_in("Orphaned notes:", r.stdout)


@test("link-health: an empty note is not reported as unreadable")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed({"a.md": "", "b.md": "x"})
        r = cli("link-health")
        assert_eq(r.returncode, 0, r.stderr)
        assert_not_in("could not read", r.stderr)


@test("output: a console that can't encode a note's characters prints replacements, no traceback")
def _():
    proc, port = start_server()
    try:
        make_seed(port)({"u.md": "caf\u00e9 \u4e2d\u6587\n"})
        env = {**os.environ, "OBSIDIAN_CONFIG_DIR": make_config_dir(), "PYTHONIOENCODING": "cp1252:strict"}
        env.pop("OBSIDIAN_API_KEY", None)
        r = subprocess.run([sys.executable, str(SCRIPT), "--url", f"http://127.0.0.1:{port}", "read", "u.md"],
                           capture_output=True, env=env)
        err = r.stderr.decode("cp1252", "replace")
        assert_eq(r.returncode, 0, err)
        assert_not_in("Traceback", err)
        assert_in("caf\u00e9 ??", r.stdout.decode("cp1252"))
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@test("output: a console that can't encode a warning on stderr prints replacements, no traceback, same exit code")
def _():
    with flaky() as (cli, seed, vault, rules):
        seed({"a.md": "see [[b]]", "b.md": "x", "caf\u00e9.md": "links [[a]]"})
        rules.append(lambda m, p: 500 if m == "GET" and "caf" in p and p.endswith(".md") and "/vault/" in p else None)
        r = cli("link-health", env_extra={"PYTHONIOENCODING": "ascii:strict"})
        assert_eq(r.returncode, 0, r.stderr)
        assert_not_in("Traceback", r.stderr)
        assert_in("could not read 1 note(s), so orphans may be wrong: caf?.md", r.stderr)


@test("delete and move: a rejected key while checking the emptied folder exits 4 after the note is gone")
def _():
    for cmd, args, moved in (("delete", ("a/k.md",), None), ("move", ("a/k.md", "--to", "b"), "b/k.md")):
        with flaky() as (cli, seed, vault, rules):
            seed({"a/k.md": "x", "b/j.md": "y"})
            done = {"yes": False}

            def rule(m, p, done=done, cmd=cmd):
                if m == ("DELETE" if cmd == "delete" else "MOVE"):
                    done["yes"] = True
                if done["yes"] and m == "GET" and p.split("?")[0] == "/vault/a/":
                    return 401

            rules.append(rule)
            r = cli(cmd, *args)
            assert_eq(r.returncode, 4, r.stderr)
            assert_eq(vault("a/k.md"), None)
            if moved:
                assert_eq(vault(moved), "x")


@test("scripts: no f-string expression holds a backslash (Python 3.10 rejects it)")
def _():
    import ast
    bad = []
    for path in sorted((Path(__file__).resolve().parent.parent / "scripts").glob("*.py")):
        src = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.FormattedValue):
                seg = ast.get_source_segment(src, node.value) or ""
                if "\\" in seg:
                    bad.append(f"{path.name}:{node.lineno}")
    assert_eq(bad, [], "backslash in an f-string expression")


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
