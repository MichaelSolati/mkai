#!/usr/bin/env python3
"""Shared test infrastructure for obsidian skill tests.

Provides:
  - harness(), harness_full(), harness_with_port() — context managers that start
    the mock server and yield run() (invokes obsidian.py), then (run, seed_vault),
    then (run, seed_vault, port).
  - start_server, make_config_dir, make_seed, config_env, dead_port — the pieces
    the harnesses are built from, for tests that need their own wiring.
  - assert_eq, assert_in, assert_not_in, assert_exits_nonzero, assert_mode,
    assert_within, get_last_request — assertion and inspection helpers.
  - CI_TIME_SCALE, FATAL_STATUSES, POSIX, SCRIPT — shared constants.
"""
from __future__ import annotations

import faulthandler
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
SCRIPT = TESTS_DIR.parent / "scripts" / "obsidian.py"
MOCK_SERVER = TESTS_DIR / "mock_server.py"

_DUMMY_KEY = "test-api-key-0000000000000000"

# Statuses of fatal errors (`ObsidianError.fatal`): offline (3), TLS pin mismatch (5), rejected key (401, 403).
FATAL_STATUSES = (3, 5, 401, 403)

# A suite that hangs dies after five minutes with every thread's stack, not as a silent CI timeout.
faulthandler.dump_traceback_later(300, exit=True)
# A Windows console can't print every test name or CLI line (such as an arrow); print "?" instead of crashing.
for _stream in (sys.stdout, sys.stderr):
    _stream.reconfigure(errors="replace")

# Windows has no 0600 or 0555: file modes, read-only folders and the root check are POSIX-only.
POSIX = os.name != "nt"

# Shared CI VMs (especially macOS) run CPU-bound tests 2-4x slower than a dev box.
CI_TIME_SCALE = 2.0 if os.environ.get("CI") else 1.0


_DEAD_SOCKETS: list = []


def assert_mode(path, expected: int, msg: str = "") -> None:
    """Assert a POSIX permission mode. Windows has none, so the check is skipped there."""
    if POSIX:
        assert_eq(Path(path).stat().st_mode & 0o777, expected, msg)


@contextmanager
def assert_within(seconds: float, msg: str = ""):
    """Fail if the wrapped block takes at least *seconds* of monotonic time."""
    start = time.monotonic()
    yield
    elapsed = time.monotonic() - start
    if elapsed >= seconds:
        raise AssertionError(f"{msg + ': ' if msg else ''}{elapsed:.1f}s (limit {seconds:.1f}s)")


def dead_port() -> int:
    """A port that refuses connections now and until this process exits.

    Binding without listening keeps the port reserved, so no parallel test can
    start a server on it between the choice and the connect (a port closed
    before use can be taken by another test's mock server or ephemeral socket).
    """
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    _DEAD_SOCKETS.append(sock)
    return sock.getsockname()[1]


def start_server():
    proc = subprocess.Popen(
        [sys.executable, str(MOCK_SERVER)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    watchdog = threading.Timer(60, proc.kill)  # a server that never announces itself fails this test, not the job
    watchdog.start()
    try:
        line = proc.stdout.readline().decode().strip()
    finally:
        watchdog.cancel()
    assert line.startswith("PORT "), f"Mock server did not announce port, got: {line!r}; stderr: {proc.stderr.read().decode()[:500]}"
    port = int(line.split()[1])
    return proc, port


def make_config_dir() -> str:
    """Create a throwaway config folder holding a .env file (mode 0600)."""
    d = tempfile.mkdtemp(prefix="obsidian-test-")
    cred = Path(d) / ".env"
    fd = os.open(cred, os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(f"OBSIDIAN_API_KEY={_DUMMY_KEY}\n")
    return d


def _make_run(port: int):
    base_url = f"http://127.0.0.1:{port}"
    env = {**os.environ, "OBSIDIAN_CONFIG_DIR": make_config_dir()}
    env.pop("OBSIDIAN_API_KEY", None)

    def run(
        *args: str,
        expect_ok: bool = True,
        content: str | None = None,
    ) -> subprocess.CompletedProcess:
        cmd = [
            sys.executable, str(SCRIPT),
            "--url", base_url,
            *args,
        ]
        kwargs: dict = {"capture_output": True, "encoding": "utf-8", "errors": "replace", "env": env, "timeout": 60}
        if content is not None:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".md", delete=False) as tf:
                tf.write(content)
            cmd += ["--file", tf.name]  # closed first: Windows can't delete a file that is still open
            try:
                result = _run_timed(cmd, args, kwargs)
            finally:
                os.unlink(tf.name)
        else:
            result = _run_timed(cmd, args, kwargs)

        if expect_ok and result.returncode != 0:
            raise AssertionError(
                f"Command {args!r} exited {result.returncode}.\n"
                f"stdout: {result.stdout}\n"
                f"stderr: {result.stderr}"
            )
        return result

    return run


def _run_timed(cmd: list, args, kwargs: dict) -> subprocess.CompletedProcess:
    """Run the CLI; a command that hangs fails its own test, with what it printed, instead of the whole job."""
    try:
        return subprocess.run(cmd, **kwargs)
    except subprocess.TimeoutExpired as e:
        def text(b):
            return b.decode("utf-8", "replace") if isinstance(b, bytes) else (b or "")
        raise AssertionError(f"Command {args!r} did not finish in {e.timeout}s.\n"
                             f"stdout: {text(e.stdout)}\nstderr: {text(e.stderr)}") from None


def make_seed(port: int):
    base_url = f"http://127.0.0.1:{port}"

    def seed_vault(payload: dict[str, str]) -> None:
        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            f"{base_url}/__test__/seed",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            assert r.status == 200, f"seed_vault failed: {r.status}"

    return seed_vault


@contextmanager
def config_env():
    """Point OBSIDIAN_CONFIG_DIR at a fresh temp folder for in-process tests; yield its Path."""
    with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"OBSIDIAN_CONFIG_DIR": d}):
        yield Path(d)


@contextmanager
def harness_with_port():
    """Start the mock server, yield (run, seed_vault, port) — port for last-request introspection."""
    proc, port = start_server()
    try:
        yield _make_run(port), make_seed(port), port
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


@contextmanager
def harness():
    """Start the mock server, yield run()."""
    with harness_with_port() as (run, _seed, _port):
        yield run


@contextmanager
def harness_full():
    """Start the mock server, yield (run, seed_vault) for stateful tests."""
    with harness_with_port() as (run, seed, _port):
        yield run, seed


def assert_eq(actual, expected, msg: str = "") -> None:
    if actual != expected:
        raise AssertionError(
            f"{msg + ': ' if msg else ''}expected {expected!r}, got {actual!r}"
        )


def assert_in(needle, haystack, msg: str = "") -> None:
    if needle not in haystack:
        raise AssertionError(
            f"{msg + ': ' if msg else ''}{needle!r} not found in {haystack!r}"
        )


def assert_not_in(needle, haystack, msg: str = "") -> None:
    if needle in haystack:
        raise AssertionError(
            f"{msg + ': ' if msg else ''}{needle!r} unexpectedly found in {haystack!r}"
        )


def get_last_request(port: int) -> str:
    """Return the raw path of the last request received by the mock server."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}/__test__/last-request")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["path"]


def assert_exits_nonzero(run, *args) -> subprocess.CompletedProcess:
    result = run(*args, expect_ok=False)
    if result.returncode == 0:
        raise AssertionError(
            f"Expected non-zero exit for {args!r}, but it succeeded.\n"
            f"stdout: {result.stdout}"
        )
    return result
