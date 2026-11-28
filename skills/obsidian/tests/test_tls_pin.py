#!/usr/bin/env python3
"""TLS certificate pinning (trust on first use) against a throwaway HTTPS server."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import SCRIPT, assert_eq, assert_in, assert_not_in
from mock_server import QuickHTTPServer

TESTS: list[tuple[str, ...]] = []
KEY = "tls-test-key-1234567890abcdef"


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = json.dumps({"status": "OK"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def make_cert(d: Path, name: str) -> tuple[Path, Path, str]:
    cert, key = d / f"{name}.pem", d / f"{name}.key"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", f"/CN={name}", "-keyout", str(key), "-out", str(cert)],
        check=True, capture_output=True,
    )
    der = ssl.PEM_cert_to_DER_cert(cert.read_text())
    return cert, key, hashlib.sha256(der).hexdigest()


class TlsServer:
    def __init__(self, cert: Path, key: Path, port: int = 0):
        self.httpd = QuickHTTPServer(("127.0.0.1", port), _Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def cli(config_dir: str, port: int, *args: str):
    env = {k: v for k, v in os.environ.items() if k != "OBSIDIAN_API_KEY"}
    env["OBSIDIAN_CONFIG_DIR"] = config_dir
    env["OBSIDIAN_API_KEY"] = KEY
    env["PATH"] = "/nonexistent"
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--url", f"https://127.0.0.1:{port}", *args],
        capture_output=True, encoding="utf-8", errors="replace", env=env,
    )


def pinned(config_dir: str) -> str | None:
    p = Path(config_dir) / "config.json"
    return json.loads(p.read_text()).get("cert_sha256") if p.exists() else None


@test("first connection pins the certificate; later connections succeed")
def _():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as c:
        cert, key, fp = make_cert(Path(c), "a")
        srv = TlsServer(cert, key)
        try:
            r = cli(d, srv.port, "setup")
            assert_eq(r.returncode, 0, r.stdout + r.stderr)
            assert_eq(pinned(d), fp, "pinned fingerprint")
            assert_in("Pinned Obsidian's TLS certificate", r.stderr)
            r = cli(d, srv.port, "setup")
            assert_eq(r.returncode, 0, r.stdout + r.stderr)
            assert_not_in("Pinned Obsidian's", r.stderr, "should not re-pin")
        finally:
            srv.stop()


@test("a different certificate is refused (exit 5) before any request is sent")
def _():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as c:
        cert_a, key_a, _fp = make_cert(Path(c), "a")
        cert_b, key_b, _fp2 = make_cert(Path(c), "b")
        srv = TlsServer(cert_a, key_a)
        port = srv.port
        try:
            assert_eq(cli(d, port, "setup").returncode, 0)
        finally:
            srv.stop()
        srv = TlsServer(cert_b, key_b, port)
        try:
            r = cli(d, port, "tags")
            assert_eq(r.returncode, 5, r.stdout + r.stderr)
            assert_in("auth trust --reset", r.stderr)
            assert_not_in(KEY, r.stdout + r.stderr)
            assert_eq(r.stderr.strip(), "Obsidian's TLS certificate does not match the pinned fingerprint. "
                      "If you regenerated it, run: auth trust --reset")
        finally:
            srv.stop()


@test("setup against a different certificate prints its report, then exits 5")
def _():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as c:
        cert_a, key_a, _fp = make_cert(Path(c), "a")
        cert_b, key_b, _fp2 = make_cert(Path(c), "b")
        srv = TlsServer(cert_a, key_a)
        port = srv.port
        try:
            assert_eq(cli(d, port, "setup").returncode, 0)
        finally:
            srv.stop()
        srv = TlsServer(cert_b, key_b, port)
        try:
            r = cli(d, port, "setup")
            assert_eq(r.returncode, 5, r.stdout + r.stderr)
            assert_in("does not match the pinned fingerprint", r.stdout)
            assert_in("auth trust --reset", r.stderr)
        finally:
            srv.stop()


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@test("setup with Obsidian offline (nothing pinned yet) prints its report, then exits 3")
def _():
    with tempfile.TemporaryDirectory() as d:
        r = cli(d, _closed_port(), "setup")
        assert_eq(r.returncode, 3, r.stdout + r.stderr)
        assert_in("Cannot reach Obsidian", r.stdout)
        assert_in("Setup incomplete", r.stdout)
        assert_in("Cannot connect", r.stderr)


@test("setup with Obsidian offline (certificate already pinned) prints its report, then exits 3")
def _():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as c:
        cert, key, _fp = make_cert(Path(c), "a")
        srv = TlsServer(cert, key)
        port = srv.port
        try:
            assert_eq(cli(d, port, "setup").returncode, 0)
        finally:
            srv.stop()
        r = cli(d, port, "setup")
        assert_eq(r.returncode, 3, r.stdout + r.stderr)
        assert_in("Setup incomplete", r.stdout)


@test("auth trust --reset clears the pin so the new certificate is pinned")
def _():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as c:
        cert_a, key_a, _fp = make_cert(Path(c), "a")
        cert_b, key_b, fp_b = make_cert(Path(c), "b")
        srv = TlsServer(cert_a, key_a)
        port = srv.port
        try:
            cli(d, port, "setup")
        finally:
            srv.stop()
        assert_eq(cli(d, port, "auth", "trust", "--reset").returncode, 0)
        assert_eq(pinned(d), None, "pin cleared")
        srv = TlsServer(cert_b, key_b, port)
        try:
            assert_eq(cli(d, port, "setup").returncode, 0)
            assert_eq(pinned(d), fp_b, "new certificate pinned")
        finally:
            srv.stop()


@test("a corrupt config.json is never overwritten when the pin is saved: exit 1 naming the file, bytes kept")
def _():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as c:
        cert, key, _fp = make_cert(Path(c), "a")
        srv = TlsServer(cert, key)
        bad = '{"identity_path": "me/x.md",}\n'
        (Path(d) / "config.json").write_text(bad)
        try:
            r = cli(d, srv.port, "setup")
            assert_eq(r.returncode, 1, r.stdout + r.stderr)
            assert_in("config.json", r.stderr)
            assert_not_in("Traceback", r.stderr)
            assert_eq((Path(d) / "config.json").read_text(), bad)
            r = cli(d, srv.port, "auth", "trust", "--reset")
            assert_eq(r.returncode, 1, r.stdout + r.stderr)
            assert_eq((Path(d) / "config.json").read_text(), bad)
        finally:
            srv.stop()


@test("a valid config.json keeps its other keys when the pin is saved")
def _():
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as c:
        cert, key, fp = make_cert(Path(c), "a")
        srv = TlsServer(cert, key)
        (Path(d) / "config.json").write_text('{"identity_path": "me/x.md"}\n')
        try:
            assert_eq(cli(d, srv.port, "setup").returncode, 0)
            saved = json.loads((Path(d) / "config.json").read_text())
            assert_eq(saved, {"identity_path": "me/x.md", "cert_sha256": fp})
        finally:
            srv.stop()


if __name__ == "__main__":
    if not shutil.which("openssl"):
        print("SKIP  openssl not found; TLS pin tests need it to create a certificate")
        sys.exit(0)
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
