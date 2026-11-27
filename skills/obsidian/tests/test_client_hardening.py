#!/usr/bin/env python3
"""Client and credential hardening: error propagation, no silent overwrite, bad input, atomic writes."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from helpers import SCRIPT, assert_eq, assert_in, assert_not_in, config_env, dead_port, assert_mode, POSIX
from mock_server import QuickHTTPServer
from test_tls_pin import TlsServer, make_cert
from scripts import auth, settings, utils
from scripts.client import ObsidianClient, ObsidianError, validate_url
from scripts.search import simple_search

TESTS: list[tuple[str, ...]] = []
KEY = "hardening-key-1234567890abcdef"


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


class _Fake(BaseHTTPRequestHandler):
    """Answers every request with the status and body in ``server.reply``; logs (method, path)."""

    def _go(self):
        n = int(self.headers.get("Content-Length", 0))
        if n:
            self.rfile.read(n)
        self.server.log.append((self.command, self.path))
        status, body = self.server.reply(self.command, self.path)
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_PUT = do_POST = _go

    def log_message(self, *_):
        pass


@contextmanager
def fake(reply):
    srv = QuickHTTPServer(("127.0.0.1", 0), _Fake)
    srv.reply, srv.log = reply, []
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv, ObsidianClient(f"http://127.0.0.1:{srv.server_address[1]}", KEY)
    finally:
        srv.shutdown()
        srv.server_close()


def dead_client() -> ObsidianClient:
    """A client pointed at a port nothing listens on (Obsidian offline)."""
    return ObsidianClient(f"http://127.0.0.1:{dead_port()}", KEY)


def raises(fn, status: int) -> ObsidianError:
    try:
        fn()
    except ObsidianError as e:
        assert_eq(e.status, status, f"status ({e.message})")
        return e
    raise AssertionError("expected ObsidianError, nothing was raised")


config_dir = config_env


def cli(d: str, *args: str, url: str | None = None):
    env = {k: v for k, v in os.environ.items() if k != "OBSIDIAN_API_KEY"}
    env["OBSIDIAN_CONFIG_DIR"] = d
    env["PATH"] = "/nonexistent"
    cmd = [sys.executable, str(SCRIPT)] + (["--url", url] if url else []) + list(args)
    return subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", env=env)


# ---- A1: request_or ---------------------------------------------------------


@test("request_or re-raises offline (status 3)")
def _():
    raises(lambda: dead_client().request_or("GET", "/vault/", default={}), 3)


@test("request_or re-raises 401 and 403, and returns the default for 404 and 500")
def _():
    for code in (401, 403):
        with fake(lambda m, p, c=code: (c, b"no")) as (_s, c):
            raises(lambda: c.request_or("GET", "/vault/", default={}), code)
    for code in (404, 500):
        with fake(lambda m, p, c=code: (c, b"no")) as (_s, c):
            assert_eq(c.request_or("GET", "/vault/", default="dflt"), "dflt")


@test("a pinned-certificate mismatch is not swallowed by list_all_notes, read_raw or search")
def _():
    with tempfile.TemporaryDirectory() as t:
        cert, key, _fp = make_cert(Path(t), "a")
        srv = TlsServer(cert, key)
        try:
            c = ObsidianClient(f"https://127.0.0.1:{srv.port}", KEY, fingerprint="0" * 64)
            raises(lambda: utils.list_all_notes(c), 5)
            raises(lambda: utils.read_raw(c, "a.md"), 5)
            raises(lambda: simple_search(c, "x"), 5)
        finally:
            srv.stop()


# ---- A2: skill-ignore seeding -----------------------------------------------


def _ignore(client):
    utils._skill_ignore_cache = None
    try:
        return utils.load_skill_ignore(client)
    finally:
        utils._skill_ignore_cache = None


@test("load_skill_ignore does not PUT the template when the GET fails with 500")
def _():
    with fake(lambda m, p: (500, b"boom")) as (srv, c):
        _ignore(c)
        assert_eq([m for m, _p in srv.log if m != "GET"], [], "no write after a failed GET")


@test("load_skill_ignore propagates 401 and offline instead of writing")
def _():
    with fake(lambda m, p: (401, b"")) as (srv, c):
        raises(lambda: _ignore(c), 401)
        assert_eq([m for m, _p in srv.log if m != "GET"], [])
    raises(lambda: _ignore(dead_client()), 3)


@test("load_skill_ignore seeds the template on a real 404")
def _():
    with fake(lambda m, p: (404, b"")) as (srv, c):
        _ignore(c)
        assert_eq([m for m, _p in srv.log], ["GET", "PUT"])


# ---- A3: non-UTF-8 bodies ---------------------------------------------------


@test("a non-UTF-8 200 body is returned with replacement characters, not a traceback")
def _():
    with fake(lambda m, p: (200, b"caf\xe9 note")) as (_s, c):
        assert_eq(c.request("GET", "/vault/a.md", accept="text/markdown"), "caf� note")


@test("a non-UTF-8 error body gives a clean ObsidianError")
def _():
    with fake(lambda m, p: (500, b"bad \xff\xfe body")) as (_s, c):
        e = raises(lambda: c.request("GET", "/vault/a.md"), 500)
        assert_in("HTTP 500", e.message)


# ---- A4: URL scheme handling ------------------------------------------------


@test("an upper-case HTTPS:// URL still gets the pinned handler")
def _():
    c = ObsidianClient("HTTPS://127.0.0.1:1", KEY, fingerprint="0" * 64)
    assert_in("_PinnedHandler", [type(h).__name__ for h in c._opener.handlers])
    try:
        ObsidianClient("HTTPS://127.0.0.1:1", KEY)
    except ValueError:
        return
    raise AssertionError("HTTPS:// without a fingerprint must be refused")


@test("--url with no scheme or a bad port exits 1 with a JSON error, no traceback")
def _():
    with tempfile.TemporaryDirectory() as d:
        auth_file = Path(d) / ".env"
        fd = os.open(auth_file, os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(f"OBSIDIAN_API_KEY={KEY}\n")
        for url in ("127.0.0.1:27124", "https://127.0.0.1:99999"):
            r = cli(d, "tags", url=url)
            assert_eq(r.returncode, 1, f"{url}: {r.stderr}")
            assert_not_in("Traceback", r.stderr, url)
            assert_in("Invalid URL", json.loads(r.stderr)["error"])


# ---- A6: unreadable .env ----------------------------------------------------


@test("a non-UTF-8 .env gives an unreadable_env error (exit 4), not a traceback")
def _():
    with tempfile.TemporaryDirectory() as d:
        fd = os.open(Path(d) / ".env", os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write("OBSIDIAN_API_KEY=k\n".encode("utf-16"))
        st = json.loads(cli(d, "auth", "status").stdout)
        assert_eq(st["error"], "unreadable_env")
        r = cli(d, "tags", url="http://127.0.0.1:1")
        assert_eq(r.returncode, 4, r.stderr)
        assert_not_in("Traceback", r.stderr)
        assert_in("auth set", " ".join(json.loads(r.stderr)["fix"]))


# ---- A8: atomic writes ------------------------------------------------------


@contextmanager
def failing_replace():
    calls = []
    real = os.replace

    def boom(src, dst, *a, **k):
        calls.append(dst)
        raise OSError("simulated crash before the swap")

    os.replace = boom
    try:
        yield calls
    finally:
        os.replace = real


@test("save_settings goes through os.replace, so a failed write keeps the old file")
def _():
    with config_dir() as d:
        settings.save_settings({"url": "https://a:1", "cert_sha256": "ab"})
        before = (d / "config.json").read_text()
        with failing_replace() as calls:
            try:
                settings.save_settings({"url": "https://b:2"})
            except OSError:
                pass
            else:
                raise AssertionError("save_settings should write through os.replace")
        assert_eq(len(calls), 1)
        assert_eq((d / "config.json").read_text(), before, "old config intact")
        assert_eq([p.name for p in d.iterdir()], ["config.json"], "temp file cleaned up")


@test("save_settings tightens an existing config.json to 0600 and merges values")
def _():
    with config_dir() as d:
        p = d / "config.json"
        p.write_text(json.dumps({"url": "https://a:1"}))
        os.chmod(p, 0o644)
        settings.save_settings({"cert_sha256": "ab"})
        assert_eq(json.loads(p.read_text()), {"url": "https://a:1", "cert_sha256": "ab"})
        assert_mode(p, 0o600)


@test(".env writes go through os.replace, keep 0600 and keep other lines")
def _():
    with config_dir() as d:
        p = d / ".env"
        p.write_text("OTHER=1\nOBSIDIAN_API_KEY=old\n")
        os.chmod(p, 0o600)
        with failing_replace():
            try:
                auth.set_key("newkey-1234567890abcdef")
            except OSError:
                pass
            else:
                raise AssertionError("set_key should write through os.replace")
        assert_in("OBSIDIAN_API_KEY=old", p.read_text())
        auth.set_key("newkey-1234567890abcdef")
        assert_eq(p.read_text(), "OTHER=1\nOBSIDIAN_API_KEY=newkey-1234567890abcdef\n")
        assert_mode(p, 0o600)
        auth.clear_key()
        assert_eq(p.read_text(), "OTHER=1\n")
        assert_mode(p, 0o600)


# ---- A10: group-readable .env -----------------------------------------------


@test("a .env readable by group (0640) or other (0604) is refused as insecure_permissions")
def _():
    if not POSIX:
        return  # Windows has no mode bits, so auth.py skips this check there
    for mode in (0o640, 0o604):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text(f"OBSIDIAN_API_KEY={KEY}\n")
            os.chmod(p, mode)
            st = json.loads(cli(d, "auth", "status").stdout)
            assert_eq(st["error"], "insecure_permissions", oct(mode))


# ---- A11 / M2: redaction and 403 --------------------------------------------


@test("a key echoed in an HTTP error body is redacted")
def _():
    with fake(lambda m, p: (500, f"oops {KEY} oops".encode())) as (_s, c):
        e = raises(lambda: c.request("GET", "/vault/a.md"), 500)
        assert_in("[redacted]", e.message)
        assert_not_in(KEY, e.message)


@test("403 and 401 both map to the 'run auth set' message")
def _():
    for code in (401, 403):
        with fake(lambda m, p, c=code: (c, b"")) as (_s, c):
            e = raises(lambda: c.request("GET", "/vault/a.md"), code)
            assert_in("auth set", e.message)


def _ok(_m, _p):
    return 200, b'{"ok": true}'


# ---- A5: redirects and proxies ------------------------------------------------


@test("a redirect is not followed, so the key never reaches the other host")
def _():
    with fake(_ok) as (other, _c):
        target = f"http://127.0.0.1:{other.server_address[1]}/y"

        def redirect(_m, _p):
            return 302, b""

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", target)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_):
                pass

        srv = QuickHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            c = ObsidianClient(f"http://127.0.0.1:{srv.server_address[1]}", KEY)
            try:
                c.request("GET", "/x")
            except ObsidianError as e:
                assert_eq((e.status, e.kind), (302, "http"))
                assert_in("redirect", e.message)
                assert_not_in(KEY, e.message)
            else:
                raise AssertionError("a redirect should surface as an error")
            assert_eq(other.log, [], "the redirect target was contacted")
        finally:
            srv.shutdown()
            srv.server_close()


@test("a pinned https server cannot redirect the client to plain http")
def _():
    with tempfile.TemporaryDirectory() as d, fake(_ok) as (plain, _c):
        cert, key, fp = make_cert(Path(d), "r")
        target = f"http://127.0.0.1:{plain.server_address[1]}/y"
        srv = TlsServer(cert, key)

        class Redirect(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(307)
                self.send_header("Location", target)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_):
                pass

        srv.httpd.RequestHandlerClass = Redirect
        try:
            c = ObsidianClient(f"https://127.0.0.1:{srv.port}", KEY, fp)
            try:
                c.request("GET", "/x")
            except ObsidianError as e:
                assert_eq(e.status, 307)
            else:
                raise AssertionError("expected an error")
            assert_eq(plain.log, [], "the plain-http host was contacted")
        finally:
            srv.stop()


@test("the client ignores http_proxy: the key goes to Obsidian, not to a proxy")
def _():
    with fake(_ok) as (proxy, _c), fake(_ok) as (real, _c2):
        with mock.patch.dict(os.environ, {"http_proxy": f"http://127.0.0.1:{proxy.server_address[1]}",
                                          "HTTP_PROXY": f"http://127.0.0.1:{proxy.server_address[1]}"}):
            for var in ("no_proxy", "NO_PROXY"):
                os.environ.pop(var, None)
            client = ObsidianClient(f"http://127.0.0.1:{real.server_address[1]}", KEY)  # reads the env now
            client.request("GET", "/x")
        assert_eq(len(real.log), 1, "request reached Obsidian")
        assert_eq(proxy.log, [], "request went through the proxy")


# ---- error kinds ---------------------------------------------------------------


def _kind_of(fn) -> tuple[str, int]:
    try:
        fn()
    except ObsidianError as e:
        return e.kind, e.status
    raise AssertionError("expected ObsidianError")


@test("every raise site sets a kind: offline, auth, http, config, tls, timeout")
def _():
    assert_eq(_kind_of(lambda: dead_client().request("GET", "/x")), ("offline", 3))
    with fake(lambda m, p: (401, b"no")) as (_s, c):
        assert_eq(_kind_of(lambda: c.request("GET", "/x")), ("auth", 401))
    with fake(lambda m, p: (403, b"no")) as (_s, c):
        assert_eq(_kind_of(lambda: c.request("GET", "/x")), ("auth", 403))
    with fake(lambda m, p: (500, b"boom")) as (_s, c):
        assert_eq(_kind_of(lambda: c.request("GET", "/x")), ("http", 500))
    with fake(lambda m, p: (404, b"")) as (_s, c):
        assert_eq(_kind_of(lambda: c.request("GET", "/x")), ("http", 404))
    assert_eq(_kind_of(lambda: validate_url("nope")), ("config", 1))
    assert_eq(_kind_of(lambda: validate_url("http://example.com:1")), ("config", 1))

    def slow(_m, _p):
        time.sleep(1)
        return 200, b"{}"

    with fake(slow) as (_s, c):
        assert_eq(_kind_of(lambda: c.request("GET", "/x", timeout=0.2)), ("offline", 3))


@test("a pin mismatch is kind tls and fatal")
def _():
    with tempfile.TemporaryDirectory() as d:
        cert, key, _fp = make_cert(Path(d), "a")
        srv = TlsServer(cert, key)
        try:
            c = ObsidianClient(f"https://127.0.0.1:{srv.port}", KEY, "00" * 32)
            assert_eq(_kind_of(lambda: c.request("GET", "/x")), ("tls", 5))
        finally:
            srv.stop()


@test("fatal is true for offline, tls and auth only; request_or re-raises exactly those")
def _():
    for status, fatal in ((3, True), (5, True), (401, True), (403, True), (1, False), (404, False), (500, False)):
        assert_eq(ObsidianError(status, "x").fatal, fatal, str(status))
    with fake(lambda m, p: (500, b"x")) as (_s, c):
        assert_eq(c.request_or("GET", "/x", default="d"), "d")
    with fake(lambda m, p: (403, b"x")) as (_s, c):
        try:
            c.request_or("GET", "/x", default="d")
        except ObsidianError:
            pass
        else:
            raise AssertionError("403 must propagate")


@test("exit codes are unchanged: 3 offline, 4 rejected key, 1 other HTTP error")
def _():
    with config_dir() as d, tempfile.TemporaryDirectory():
        env = {k: v for k, v in os.environ.items() if k != "OBSIDIAN_API_KEY"}
        env.update(OBSIDIAN_CONFIG_DIR=str(d), OBSIDIAN_API_KEY=KEY, PATH="/nonexistent")

        def code(url):
            return subprocess.run([sys.executable, str(SCRIPT), "--url", url, "list"],
                                  capture_output=True, encoding="utf-8", errors="replace", env=env).returncode

        assert_eq(code(f"http://127.0.0.1:{dead_port()}"), 3)
        for status, want in ((401, 4), (403, 4), (500, 1)):
            with fake(lambda m, p, st=status: (st, b"x")) as (srv, _c):
                assert_eq(code(f"http://127.0.0.1:{srv.server_address[1]}"), want, str(status))


# ---- write_private ---------------------------------------------------------------


@test("write_private ignores a leftover or planted temp file at the old predictable name")
def _():
    with config_dir() as d:
        p = d / ".env"
        victim = d / "victim"
        victim.write_text("keep me")
        for name in (f"..env.{os.getpid()}.tmp",):
            os.symlink(victim, d / name)
        loose = d / "..env.0.tmp"
        loose.write_text("old")
        os.chmod(loose, 0o644)
        auth.write_private(p, "OBSIDIAN_API_KEY=abcdefghij\n")
        assert_eq(victim.read_text(), "keep me", "wrote through a planted link")
        assert_mode(p, 0o600)
        assert_eq(p.read_text(), "OBSIDIAN_API_KEY=abcdefghij\n")


@test("write_private names its temp file unpredictably and creates it 0600")
def _():
    seen = []
    real = os.replace

    def spy(src, dst, *a, **k):
        seen.append((Path(src).name, os.stat(src).st_mode & 0o777))
        return real(src, dst, *a, **k)

    with config_dir() as d, mock.patch("os.replace", spy):
        auth.write_private(d / ".env", "x\n")
        auth.write_private(d / ".env", "y\n")
    assert_eq(len({n for n, _m in seen}), 2, "temp name repeats")
    if POSIX:
        assert_eq({m for _n, m in seen}, {0o600})
    assert all(str(os.getpid()) not in n for n, _m in seen), "temp name is built from the pid"


@test("clear_key is atomic: a failed swap keeps the old .env whole")
def _():
    with config_dir() as d:
        p = d / ".env"
        p.write_text("OTHER=1\nOBSIDIAN_API_KEY=old-key-1234567\n")
        os.chmod(p, 0o600)
        before = p.read_text()
        with failing_replace():
            try:
                auth.clear_key()
            except OSError:
                pass
            else:
                raise AssertionError("clear_key should write through os.replace")
        assert_eq(p.read_text(), before)
        assert_eq([x.name for x in d.iterdir()], [".env"], "temp file left behind")


@test("a request URL http.client rejects is a config error (kind config, status 1), not offline")
def _():
    c = dead_client()
    assert_eq(_kind_of(lambda: c.request("GET", "/x?q=a b")), ("config", 1))


# ---- redirect range, Location redaction, status -> kind -> exit code -----------


class _ByPath(BaseHTTPRequestHandler):
    """GET /<status> answers with that status and a Location header that carries the API key."""

    def do_GET(self):
        self.send_response(int(self.path.strip("/")))
        self.send_header("Location", f"http://elsewhere.invalid/?k={KEY}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


@contextmanager
def by_path_client():
    srv = QuickHTTPServer(("127.0.0.1", 0), _ByPath)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield ObsidianClient(f"http://127.0.0.1:{srv.server_address[1]}", KEY)
    finally:
        srv.shutdown()
        srv.server_close()


@test("every 3xx (300-399) is a refused redirect; 400 is a plain HTTP error")
def _():
    with by_path_client() as c:
        for code in range(300, 400):
            kind, status = _kind_of(lambda: c.request("GET", f"/{code}"))
            assert_eq((kind, status), ("http", code))
            try:
                c.request("GET", f"/{code}")
            except ObsidianError as e:
                assert_in("answered with a redirect", e.message, str(code))
        try:
            c.request("GET", "/400")
        except ObsidianError as e:
            assert_eq(e.message.startswith("HTTP 400"), True, e.message)


@test("the Location header in a 3xx message is shown, with the API key redacted")
def _():
    with by_path_client() as c:
        try:
            c.request("GET", "/302")
        except ObsidianError as e:
            assert_in("HTTP 302 to http://elsewhere.invalid/?k=[redacted]", e.message)
            assert_not_in(KEY, e.message)
        else:
            raise AssertionError("expected an error")


@test("a status maps to a kind and an exit code: 3 offline, 5 tls, 401 and 403 auth (exit 4), the rest exit 1")
def _():
    from scripts import obsidian
    table = {3: ("offline", 3), 5: ("tls", 5), 401: ("auth", 4), 403: ("auth", 4),
             1: ("config", 1), 404: ("http", 1), 500: ("http", 1), 302: ("http", 1)}
    for status, (kind, code) in table.items():
        e = ObsidianError(status, "boom")
        assert_eq(e.kind, kind, str(status))
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                obsidian._fail_obsidian(e)
        except SystemExit as exit_:
            assert_eq(exit_.code, code, f"exit code for {status}")
        else:
            raise AssertionError(f"{status} did not exit")


# ---- config.json: corrupt files and write errors ---------------------------------


@contextmanager
def settings_in(text: str | bytes | None):
    """Point the config folder at a temp dir whose config.json holds *text* (None: no file)."""
    with tempfile.TemporaryDirectory() as d:
        cfg = Path(d) / "config.json"
        if isinstance(text, bytes):
            cfg.write_bytes(text)
        elif text is not None:
            cfg.write_text(text)
        with mock.patch.dict(os.environ, {"OBSIDIAN_CONFIG_DIR": d}):
            yield cfg


@test("save_settings refuses a config.json that is a JSON array or scalar, and leaves it as it was")
def _():
    for text in ("[1, 2]\n", "3", '"x"', "null"):
        with settings_in(text) as cfg:
            try:
                settings.save_settings({"url": "http://127.0.0.1:1"})
            except settings.SettingsError as e:
                assert_in("isn't valid JSON", str(e))
            else:
                raise AssertionError(f"{text!r} was overwritten")
            assert_eq(cfg.read_text(), text)


@test("save_settings treats a blank or whitespace-only config.json as empty and writes it")
def _():
    for text in ("", " \n\t\n"):
        with settings_in(text) as cfg:
            settings.save_settings({"url": "http://127.0.0.1:1"})
            assert_eq(json.loads(cfg.read_text()), {"url": "http://127.0.0.1:1"})


@test("save_settings wraps a failed write or folder creation in SettingsError (still an OSError)")
def _():
    for name in ("write_private", "ensure_config_dir"):
        with settings_in(None) as cfg, mock.patch.object(settings, name, side_effect=PermissionError("denied")):
            try:
                settings.save_settings({"url": "http://127.0.0.1:1"})
            except settings.SettingsError as e:
                assert_eq(isinstance(e, OSError), True)
                assert_in(f"Can't write {cfg}: denied", str(e))
            else:
                raise AssertionError(f"{name} failure was swallowed")


@test("save_settings wraps an unreadable config.json in SettingsError")
def _():
    with settings_in(None) as cfg:
        cfg.mkdir()  # reading a folder as a file fails with an OSError that is not "not found"
        try:
            settings.save_settings({"url": "http://127.0.0.1:1"})
        except settings.SettingsError as e:
            assert_in(f"Can't read {cfg}", str(e))
        else:
            raise AssertionError("an unreadable config.json was not reported")


if __name__ == "__main__":
    if not shutil.which("openssl"):
        print("SKIP  openssl not found; the pin tests need it to create a certificate")
        sys.exit(0)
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
