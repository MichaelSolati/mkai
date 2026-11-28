#!/usr/bin/env python3
"""Credential handling: lookup order, file permissions, no key on argv, no key in output."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from helpers import SCRIPT, assert_eq, assert_in, assert_not_in, assert_mode, POSIX
from test_client_hardening import config_dir
from scripts import auth

TESTS: list[tuple[str, ...]] = []
KEY = "unit-test-key-1234567890abcdef"
OTHER = "env-test-key-fedcba0987654321"


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def cli(config_dir: str, *args: str, env_extra: dict | None = None, stdin: str | None = None):
    env = {k: v for k, v in os.environ.items() if k != "OBSIDIAN_API_KEY"}
    env["OBSIDIAN_CONFIG_DIR"] = config_dir
    env["PATH"] = "/nonexistent"  # hide secret-tool/security so the keychain is skipped
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, encoding="utf-8", errors="replace", env=env, input=stdin,
    )


def write_cred(d: str, name: str, text: str, mode: int = 0o600) -> Path:
    path = Path(d) / name
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    os.chmod(path, mode)
    return path


@test("no key: exits 4 with a structured error that says how to fix it")
def _():
    with tempfile.TemporaryDirectory() as d:
        r = cli(d, "--url", "http://127.0.0.1:1", "tags")
        assert_eq(r.returncode, 4, "exit code")
        err = json.loads(r.stderr)
        assert_eq(err["error"], "no_api_key")
        assert_in("auth set", " ".join(err["fix"]))


@test("--key is not accepted on the command line")
def _():
    with tempfile.TemporaryDirectory() as d:
        for argv in (["--key", KEY, "tags"], [f"--key={KEY}", "tags"]):
            r = cli(d, *argv)
            assert_eq(r.returncode, 2, "--key should be rejected")
            assert_eq(json.loads(r.stderr)["error"], "key_flag_removed")
            assert_not_in(KEY, r.stdout + r.stderr, "key must not be echoed")


@test("auth set: reads the key from stdin, writes a 0600 file, never prints the key")
def _():
    with tempfile.TemporaryDirectory() as d:
        r = cli(d, "auth", "set", stdin=KEY + "\n")
        assert_eq(r.returncode, 0, r.stderr)
        assert_not_in(KEY, r.stdout + r.stderr)
        path = Path(d) / ".env"
        assert_mode(path, 0o600, "file mode")
        assert_mode(d, 0o700, "dir mode")
        assert_in(KEY, path.read_text())


@test("auth set: rejects empty and whitespace keys")
def _():
    with tempfile.TemporaryDirectory() as d:
        for bad in ("\n", "two words\n"):
            r = cli(d, "auth", "set", stdin=bad)
            assert_eq(r.returncode, 4, f"{bad!r} should be rejected")
        assert_eq((Path(d) / ".env").exists(), False)


@test("auth status: reports the source and masks the key")
def _():
    with tempfile.TemporaryDirectory() as d:
        write_cred(d, ".env", f"OBSIDIAN_API_KEY={KEY}\n")
        r = cli(d, "auth", "status")
        out = json.loads(r.stdout)
        assert_eq(out["configured"], True)
        assert_in("file:", out["source"])
        assert_not_in(KEY, r.stdout)
        assert_eq(out["key"], "…" + KEY[-4:])


@test("lookup order: .env file beats the environment variable")
def _():
    with tempfile.TemporaryDirectory() as d:
        write_cred(d, ".env", f"OBSIDIAN_API_KEY={KEY}\n")
        r = cli(d, "auth", "status", env_extra={"OBSIDIAN_API_KEY": OTHER})
        out = json.loads(r.stdout)
        assert_in("file:", out["source"])
        assert_eq(out["key"], "…" + KEY[-4:])


@test("lookup order: environment variable is the fallback")
def _():
    with tempfile.TemporaryDirectory() as d:
        r = cli(d, "auth", "status", env_extra={"OBSIDIAN_API_KEY": OTHER})
        out = json.loads(r.stdout)
        assert_eq(out["source"], "env:OBSIDIAN_API_KEY")


@test("a .env file readable by others is refused")
def _():
    if not POSIX:
        return  # Windows has no mode bits, so auth.py skips this check there
    with tempfile.TemporaryDirectory() as d:
        write_cred(d, ".env", f"OBSIDIAN_API_KEY={KEY}\n", mode=0o644)
        r = cli(d, "--url", "http://127.0.0.1:1", "tags")
        assert_eq(r.returncode, 4, "exit code")
        err = json.loads(r.stderr)
        assert_eq(err["error"], "insecure_permissions")
        assert_in("chmod 600", " ".join(err["fix"]))
        assert_not_in(KEY, r.stderr)


@test("auth set keeps other lines in .env and replaces an existing key")
def _():
    with tempfile.TemporaryDirectory() as d:
        write_cred(d, ".env", "FOO=bar\nOBSIDIAN_API_KEY=old-key-0000\n")
        r = cli(d, "auth", "set", stdin=KEY + "\n")
        assert_eq(r.returncode, 0, r.stderr)
        text = (Path(d) / ".env").read_text()
        assert_in("FOO=bar", text)
        assert_in(f"OBSIDIAN_API_KEY={KEY}", text)
        assert_not_in("old-key-0000", text)
        r = cli(d, "auth", "clear")
        text = (Path(d) / ".env").read_text()
        assert_eq(text, "FOO=bar\n", "clear removes only the key line")


@test("auth clear: removes the .env file")
def _():
    with tempfile.TemporaryDirectory() as d:
        write_cred(d, ".env", f"OBSIDIAN_API_KEY={KEY}\n")
        r = cli(d, "auth", "clear")
        assert_eq(r.returncode, 0)
        assert_eq((Path(d) / ".env").exists(), False)


@test("plain HTTP to a non-local host is refused before the key is sent")
def _():
    with tempfile.TemporaryDirectory() as d:
        write_cred(d, ".env", f"OBSIDIAN_API_KEY={KEY}\n")
        r = cli(d, "--url", "http://example.com:27123", "tags")
        assert_eq(r.returncode, 1)
        assert_in("plain HTTP", r.stderr)


FAKE_SECRET_TOOL = """#!/bin/sh
case "$1" in
  store) cat > "$FAKE_STORE" ;;
  lookup) [ -s "$FAKE_STORE" ] && cat "$FAKE_STORE" || exit 1 ;;
  clear) rm -f "$FAKE_STORE" ;;
esac
"""


def keychain_cli(config_dir: str, bindir: str, *args: str, env_extra: dict | None = None, stdin: str | None = None):
    path = Path(bindir) / "secret-tool"
    if not path.exists():
        path.write_text(FAKE_SECRET_TOOL)
        path.chmod(0o755)
    extra = {"PATH": f"{bindir}:/usr/bin:/bin", "FAKE_STORE": str(Path(bindir) / "store"), **(env_extra or {})}
    return cli(config_dir, *args, env_extra=extra, stdin=stdin)


@test("keychain: set --keychain stores the key, and lookup order is .env > keychain > env var")
def _():
    if not sys.platform.startswith("linux"):
        return
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as b:
        r = keychain_cli(d, b, "auth", "set", "--keychain", stdin=KEY + "\n")
        assert_eq(r.returncode, 0, r.stderr)
        assert_in('"location": "keychain"', r.stdout)
        assert_not_in(KEY, r.stdout + r.stderr)
        env = {"OBSIDIAN_API_KEY": OTHER}
        st = json.loads(keychain_cli(d, b, "auth", "status", env_extra=env).stdout)
        assert_eq(st["source"], "keychain", "keychain beats the env var")
        write_cred(d, ".env", f"OBSIDIAN_API_KEY={OTHER}\n")
        st = json.loads(keychain_cli(d, b, "auth", "status").stdout)
        assert st["source"].startswith("file:"), st


@test("keychain: set --keychain warns when a .env key would shadow it, and clear removes both")
def _():
    if not sys.platform.startswith("linux"):
        return
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as b:
        write_cred(d, ".env", f"OBSIDIAN_API_KEY={OTHER}\n")
        r = keychain_cli(d, b, "auth", "set", "--keychain", stdin=KEY + "\n")
        assert_in("takes priority", json.loads(r.stdout)["warning"])
        r = keychain_cli(d, b, "auth", "clear")
        assert_eq(sorted(json.loads(r.stdout)["cleared"]), sorted([f"file:{Path(d) / '.env'}", "keychain"]))
        st = json.loads(keychain_cli(d, b, "auth", "status").stdout)
        assert_eq(st["configured"], False)


# ---- A7: keychain probe --------------------------------------------------------


@test("the keychain is asked once per process and with a short timeout")
def _():
    calls = []

    def fake_run(cmd, *, stdin=None, timeout=10):
        calls.append(timeout)
        return subprocess.CompletedProcess(cmd, 0, stdout="from-keychain\n", stderr="")

    auth._lookup_cache.clear()
    with config_dir(), mock.patch.object(auth, "_backend", lambda: "linux"), \
            mock.patch.object(auth, "_run", fake_run), mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("OBSIDIAN_API_KEY", None)
        for _ in range(3):
            assert_eq(auth.resolve_key(), ("from-keychain", "keychain"))
        assert_eq(len(calls), 1, "probe repeated")
        assert calls[0] <= 10, f"timeout {calls[0]}"
        auth.keychain_delete()  # the answer may have changed
        auth.resolve_key()
        assert_eq(len(calls), 3, "cache survived keychain_delete (delete + lookup)")
    auth._lookup_cache.clear()


@test("keychain_set clears the lookup cache so the next lookup sees the new key")
def _():
    store = {"v": "old"}

    def fake_run(cmd, *, stdin=None, timeout=10):
        if "store" in cmd:
            store["v"] = stdin
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout=store["v"] + "\n", stderr="")

    auth._lookup_cache.clear()
    with mock.patch.object(auth, "_backend", lambda: "linux"), mock.patch.object(auth, "_run", fake_run):
        assert_eq(auth.keychain_get(), "old")
        auth.keychain_set("new")
        assert_eq(auth.keychain_get(), "new")
    auth._lookup_cache.clear()


@test("keychain_set: a failing tool that echoes the key does not leak it into the fix text")
def _():
    if os.name == "nt" or sys.platform == "darwin":
        return
    with tempfile.TemporaryDirectory() as d, config_dir() as cfg:
        tool = Path(d) / "secret-tool"
        tool.write_text('#!/bin/sh\nk=$(cat)\necho "cannot store $k" >&2\nexit 1\n')
        tool.chmod(0o755)
        env = {**os.environ, "PATH": f"{d}:/usr/bin:/bin", "OBSIDIAN_CONFIG_DIR": str(cfg)}
        env.pop("OBSIDIAN_API_KEY", None)
        r = subprocess.run([sys.executable, str(SCRIPT), "auth", "set", "--keychain"], capture_output=True,
                           encoding="utf-8", errors="replace", env=env, input=KEY + "\n", timeout=30)
        assert r.returncode != 0, r.stdout
        assert_in("rejected the key", r.stdout + r.stderr)
        assert_not_in(KEY, r.stdout + r.stderr)


def keychain_set_with_tool(script: str):
    """`auth set --keychain` with a fake secret-tool made from *script*; returns the process and the config folder."""
    with tempfile.TemporaryDirectory() as d, config_dir() as cfg:
        tool = Path(d) / "secret-tool"
        tool.write_text(script)
        tool.chmod(0o755)
        env = {**os.environ, "PATH": f"{d}:/usr/bin:/bin", "OBSIDIAN_CONFIG_DIR": str(cfg)}
        env.pop("OBSIDIAN_API_KEY", None)
        return subprocess.run([sys.executable, str(SCRIPT), "auth", "set", "--keychain"], capture_output=True,
                              encoding="utf-8", errors="replace", env=env, input=KEY + "\n", timeout=60)


@test("auth set --keychain: a keychain that does not answer in time ends with a one-line error, exit 4")
def _():
    if os.name == "nt" or sys.platform == "darwin":
        return
    r = keychain_set_with_tool("#!/bin/sh\nsleep 30\n")
    assert_eq(r.returncode, 4, r.stdout + r.stderr)
    assert_not_in("Traceback", r.stderr)
    assert_in("keychain_failed", r.stderr)
    assert_in("did not answer", r.stderr)
    assert_not_in(KEY, r.stdout + r.stderr)


@test("auth set --keychain: a keychain tool that cannot run is a keychain error, not a config folder error")
def _():
    if os.name == "nt" or sys.platform == "darwin":
        return
    r = keychain_set_with_tool("#!/nonexistent/interpreter\n")
    assert_eq(r.returncode, 4, r.stdout + r.stderr)
    assert_not_in("Traceback", r.stderr)
    assert_in("keychain_failed", r.stderr)
    assert_not_in("config folder", r.stderr)
    assert_not_in(KEY, r.stdout + r.stderr)


@test("a hung keychain tool is cut off after 10 s and the env var still wins after it")
def _():
    if os.name == "nt" or sys.platform == "darwin":
        return
    with tempfile.TemporaryDirectory() as d, config_dir() as cfg:
        tool = Path(d) / "secret-tool"
        tool.write_text("#!/bin/sh\nsleep 30\n")
        tool.chmod(0o755)
        env = {**os.environ, "PATH": f"{d}:{os.environ.get('PATH', '')}", "OBSIDIAN_CONFIG_DIR": str(cfg),
               "OBSIDIAN_API_KEY": KEY}
        t0 = time.time()
        r = subprocess.run([sys.executable, str(SCRIPT), "auth", "status"], capture_output=True, encoding="utf-8", errors="replace",
                           env=env, timeout=60)
        took = time.time() - t0
        assert_in("env:OBSIDIAN_API_KEY", r.stdout)
        assert took < 15, f"auth status took {took:.1f}s"


@test("lookup order stays .env > keychain > env var")
def _():
    auth._lookup_cache.clear()
    with config_dir() as d, mock.patch.object(auth, "_backend", lambda: "linux"), \
            mock.patch.object(auth, "_run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "kc\n", "")), \
            mock.patch.dict(os.environ, {"OBSIDIAN_API_KEY": "from-env"}):
        assert_eq(auth.resolve_key(), ("kc", "keychain"))
        auth.write_private(d / ".env", "OBSIDIAN_API_KEY=from-file\n")
        assert_eq(auth.resolve_key()[0], "from-file")
    auth._lookup_cache.clear()


@test("the keychain lookup times out after 10 s on Linux and macOS, so an unlock or access prompt can be answered")
def _():
    seen = {}

    def fake_run(cmd, *, stdin=None, timeout=10):
        seen[backend] = timeout
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")

    for backend in ("linux", "macos"):
        auth._lookup_cache.clear()
        with mock.patch.object(auth, "_backend", lambda b=backend: b), mock.patch.object(auth, "_run", fake_run):
            auth.keychain_get()
    auth._lookup_cache.clear()
    assert_eq(seen, {"linux": 10, "macos": 10})


@test("resolve_key then require_key asks the keychain once (setup used to probe twice)")
def _():
    calls = []
    auth._lookup_cache.clear()
    with config_dir(), mock.patch.object(auth, "_backend", lambda: "linux"), \
            mock.patch.object(auth, "_run", lambda cmd, **k: calls.append(cmd) or subprocess.CompletedProcess(cmd, 1, "", "")), \
            mock.patch.dict(os.environ, {"OBSIDIAN_API_KEY": "from-env-123456"}):
        auth.resolve_key()
        assert_eq(auth.require_key(), ("from-env-123456", "env:OBSIDIAN_API_KEY"))
    auth._lookup_cache.clear()
    assert_eq(len(calls), 1)


@test("setup runs the keychain tool once, even when it hangs")
def _():
    if os.name == "nt" or sys.platform == "darwin":
        return
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as cfg:
        log = Path(d) / "calls"
        tool = Path(d) / "secret-tool"
        tool.write_text(f"#!/bin/sh\necho x >> {log}\nexit 1\n")
        tool.chmod(0o755)
        cli(cfg, "--url", "http://127.0.0.1:1", "setup", env_extra={"PATH": f"{d}:/usr/bin:/bin"})
        assert_eq(len(log.read_text().split()), 1, "secret-tool was started more than once")


@test("usage errors never echo what the user typed (a key after `auth set`), and still exit 2")
def _():
    secret = "SECRETKEY9876543210zz"
    cases = (
        ("auth", "set", secret),
        ("auth", secret),
        (secret,),
        ("relate", "a.md", "--top", secret),
        ("brain", secret),
        ("auth", "set", "--keychai", secret),
        # a value glued to a flag that takes none, in the forms argparse reports as "ignored explicit argument"
        ("auth", "set", f"--keychain={secret}"),
        ("auth", "set", f"--keychai={secret}"),
        ("auth", "trust", f"--reset={secret}"),
        ("delete", "a.md", f"--dry-run={secret}"),
        ("read", "a.md", f"--map={secret}"),
        ("meta", "a.md", f"--show={secret}"),
        ("read", "a.md", f"--he={secret}"),
        (f"-h={secret}",),
        ("auth", f"-h={secret}"),
        ("search", f"--context-length={secret}", "q"),
        ("init", "a.md", "--type", secret),
        ("init", "a.md", f"--type=x (choose from {secret}"),
        (f"--{secret}",),
        (f"-{secret}",),
        ("auth", "set", f"-x={secret}"),
    )
    with tempfile.TemporaryDirectory() as d:
        for args in cases:
            r = cli(d, *args)
            assert_eq(r.returncode, 2, f"{args}: {r.stderr}")
            assert_not_in(secret, r.stdout + r.stderr, f"{args} echoed the token")
            assert_in("error:", r.stderr)


@test("a usage error in wording the parser doesn't know is replaced, not passed through")
def _():
    from scripts import obsidian
    parser = obsidian._QuietParser(prog="p")
    with mock.patch.object(parser, "exit", side_effect=SystemExit) as ex, mock.patch.object(parser, "print_usage"):
        for message in ("something new about 'SECRETKEY'", "invalid choice 'SECRETKEY'"):
            try:
                parser.error(message)
            except SystemExit:
                pass
            assert_eq(ex.call_args.args, (2, "p: error: invalid usage\n"))


@test("a value glued to a flag that takes none is refused, naming the flag but not the value")
def _():
    with tempfile.TemporaryDirectory() as d:
        r = cli(d, "auth", "set", "--keychain=whatever")
        assert_eq(r.returncode, 2, r.stderr)
        assert_in("argument --keychain: ignored explicit argument\n", r.stderr)


@test("a count below 1 is refused without repeating the number")
def _():
    with tempfile.TemporaryDirectory() as d:
        r = cli(d, "relate", "a.md", "--top", "0")
        assert_eq(r.returncode, 2, r.stderr)
        assert_in("must be 1 or more", r.stderr)
        assert_not_in("got", r.stderr)


@test("a quiet usage error keeps the list of valid choices")
def _():
    with tempfile.TemporaryDirectory() as d:
        r = cli(d, "auth", "bogus")
        assert_eq(r.returncode, 2)
        assert_in("invalid choice (choose from", r.stderr)
        assert_in("status", r.stderr)
        assert_not_in("bogus", r.stderr)


@test("a closed stdout pipe ends the run quietly with exit 0")
def _():
    with tempfile.TemporaryDirectory() as d:
        # Unbuffered, so the write meets the closed pipe inside the command, as with output larger than the buffer.
        env = {**os.environ, "OBSIDIAN_CONFIG_DIR": d, "PYTHONUNBUFFERED": "1"}
        p = subprocess.Popen([sys.executable, str(SCRIPT), "auth", "status"], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=env)
        p.stdout.close()
        err = p.stderr.read().decode()
        p.stderr.close()
        assert_eq(p.wait(), 0, err)
        assert_not_in("Traceback", err)
        assert_not_in("BrokenPipe", err)


@test("a closed pipe is EPIPE everywhere and also EINVAL on Windows, and nothing else")
def _():
    import errno
    from scripts import obsidian
    einval, enoent = OSError(errno.EINVAL, "x"), OSError(errno.ENOENT, "x")
    with mock.patch.object(os, "name", "nt"):
        assert obsidian._closed_pipe(BrokenPipeError()), "EPIPE on Windows"
        assert obsidian._closed_pipe(einval), "EINVAL on Windows is a closed pipe"
        assert not obsidian._closed_pipe(enoent), "an unrelated error must still surface"
    with mock.patch.object(os, "name", "posix"):
        assert obsidian._closed_pipe(BrokenPipeError()), "EPIPE on POSIX"
        assert not obsidian._closed_pipe(einval), "EINVAL elsewhere is a real error"


@test("output: Windows pipes get UTF-8, unless PYTHONIOENCODING is set; every platform replaces what can't be encoded")
def _():
    from scripts import obsidian

    class Stream:
        def __init__(self):
            self.options = None

        def reconfigure(self, **options):
            self.options = options

    def configured(name: str, env: dict) -> dict:
        out, err = Stream(), Stream()
        with mock.patch.object(os, "name", name), mock.patch.dict(os.environ, env), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            if "PYTHONIOENCODING" not in env:
                os.environ.pop("PYTHONIOENCODING", None)
            obsidian._configure_output()
        assert_eq(out.options, err.options)
        return out.options

    assert_eq(configured("nt", {}), {"errors": "replace", "encoding": "utf-8"})
    assert_eq(configured("nt", {"PYTHONIOENCODING": "ascii"}), {"errors": "replace"})
    assert_eq(configured("posix", {}), {"errors": "replace"})


@test("a closed stdout pipe stays quiet when the run ends with SystemExit after output")
def _():
    code = ("import sys; sys.path.insert(0, %r); import scripts.obsidian as o\n"
            "def run():\n    print('x' * 100)\n    raise SystemExit(3)\n"
            "o._main = run\no.main()\n") % str(SCRIPT.parent.parent)
    env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}  # buffered: the write fails at the flush
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    p.stdout.close()
    err = p.stderr.read().decode()
    p.stderr.close()
    assert_eq(p.wait(), 3, err)
    assert_not_in("Exception ignored", err)
    assert_not_in("BrokenPipe", err)


@test("ensure_config_dir locks a folder it uses by default, but not an existing OBSIDIAN_CONFIG_DIR")
def _():
    if os.name == "nt":
        return
    with tempfile.TemporaryDirectory() as d:
        shared = Path(d) / "shared"
        shared.mkdir()
        shared.chmod(0o755)
        with mock.patch.dict(os.environ, {"OBSIDIAN_CONFIG_DIR": str(shared)}):
            auth.ensure_config_dir()
        assert_mode(shared, 0o755, "an existing override was chmod'd")
        fresh = Path(d) / "fresh"
        with mock.patch.dict(os.environ, {"OBSIDIAN_CONFIG_DIR": str(fresh)}):
            auth.ensure_config_dir()
        assert_mode(fresh, 0o700, "a new override folder is private")
        env = {k: v for k, v in os.environ.items() if k != "OBSIDIAN_CONFIG_DIR"}
        env["XDG_CONFIG_HOME"] = d
        default = Path(d) / "obsidian-skill"
        default.mkdir()
        default.chmod(0o755)
        with mock.patch.dict(os.environ, env, clear=True):
            auth.ensure_config_dir()
        assert_mode(default, 0o700, "the default folder is locked")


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
