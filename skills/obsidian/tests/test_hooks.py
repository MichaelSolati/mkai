#!/usr/bin/env python3
"""Tests for `obsidian.py hooks ...` and the `hook run` runner.

Everything runs against a throwaway HOME, config folder, and project, never the
real ~/.claude or ~/.agents.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import SCRIPT, assert_eq, assert_in, assert_not_in, assert_mode, POSIX
from mock_server import QuickHTTPServer

TESTS: list[tuple[str, ...]] = []
PASSED = FAILED = 0
NS = "MichaelSolati/mkai:obsidian/"


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


class Env:
    def __init__(self, root: Path):
        self.root = root
        self.home = root / "home"
        self.proj = root / "proj"
        self.cfg = root / "cfg"
        for d in (self.home, self.proj / ".git", self.cfg):
            d.mkdir(parents=True)
        self.claude_global = self.home / ".claude" / "settings.json"
        self.claude_proj = self.proj / ".claude" / "settings.local.json"
        self.uni_global = self.home / ".agents" / "hooks.json"
        self.uni_proj = self.proj / ".agents" / "hooks.json"

    def env(self, **extra) -> dict:
        e = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
             "OBSIDIAN_CONFIG_DIR": str(self.cfg), **extra}
        e.pop("OBSIDIAN_API_KEY", None)
        return e

    def run(self, *args: str, stdin: str = "", env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, encoding="utf-8", errors="replace",
                              cwd=self.proj, env=env or self.env(), input=stdin, timeout=60)

    def hooks(self, *args: str) -> subprocess.CompletedProcess:
        return self.run("hooks", *args)

    def status(self) -> dict:
        r = self.hooks("status", "--json")
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)

    def state(self, hook: str, col: str) -> str:
        return self.status()["hooks"][hook]["states"][col]


@contextmanager
def env():
    with tempfile.TemporaryDirectory(prefix="obsidian-hooks-") as d:
        yield Env(Path(d).resolve())


def jtext(path: str) -> str:
    """A path as it appears inside JSON text (a Windows path has its backslashes doubled)."""
    return json.dumps(path)[1:-1]


def load(p: Path) -> dict:
    return json.loads(p.read_text())


def ours(data: dict) -> int:
    return json.dumps(data).count(NS)


FOREIGN_CLAUDE = {
    "model": "x",
    "hooks": {
        "SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "echo mine"}]}],
        "PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": "python3 /other/obsidian.py hook run session-context"},
            {"type": "command", "command": "mkai dispatch PreToolUse --platform claude"}]}],
    },
}


def seed(path: Path, data: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2) + "\n"
    path.write_text(text)
    return text


# ---------------------------------------------------------------------------
# Install / uninstall safety
# ---------------------------------------------------------------------------

@test("install then uninstall restores the original file byte for byte")
def _():
    with env() as e:
        original = seed(e.claude_global, FOREIGN_CLAUDE)
        r = e.hooks("install", "--all", "--agent", "claude")
        assert_eq(r.returncode, 0, r.stderr)
        data = load(e.claude_global)
        assert_eq(ours(data) > 0, True)
        assert_in("echo mine", json.dumps(data))
        r = e.hooks("uninstall", "--all", "--agent", "claude")
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(e.claude_global.read_text(), original, "file differs after round trip")


@test("install is idempotent: three runs leave one entry per hook")
def _():
    with env() as e:
        for _i in range(3):
            for agent in ("claude", "universal"):
                assert_eq(e.hooks("install", "--all", "--agent", agent, "--scope", "project").returncode, 0)
        for p in (e.claude_proj, e.uni_proj):
            text = p.read_text()
            for name in ("session-stub", "memory-guard", "session-context"):
                assert_eq(text.count(NS + name + " "), 1, f"{p.name}:{name}")


@test("--agent all targets only agents whose config folder exists, and errors when none do")
def _():
    with env() as e:
        r = e.hooks("install", "--all")
        assert_eq(r.returncode, 1)
        assert_in("No agent config found", r.stderr)
        (e.home / ".claude").mkdir()
        assert_eq(e.hooks("install", "session-stub").returncode, 0)
        assert_eq(e.claude_global.exists(), True)
        assert_eq(e.uni_global.exists(), False)


@test("hand-made duplicates collapse to one on install")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "claude")
        data = load(e.claude_global)
        group = data["hooks"]["Stop"][0]
        data["hooks"]["Stop"].append(json.loads(json.dumps(group)))
        data["hooks"]["Stop"][0]["hooks"].append(dict(group["hooks"][0]))
        seed(e.claude_global, data)
        assert_eq(ours(load(e.claude_global)), 3)
        assert_eq(e.hooks("install", "session-stub", "--agent", "claude").returncode, 0)
        assert_eq(ours(load(e.claude_global)), 1)


@test("look-alike hooks without our id are never changed or removed")
def _():
    with env() as e:
        original = seed(e.claude_global, FOREIGN_CLAUDE)
        e.hooks("install", "session-context", "memory-guard", "--agent", "claude")
        e.hooks("uninstall", "--all", "--agent", "claude")
        assert_eq(e.claude_global.read_text(), original)
        assert_in("python3 /other/obsidian.py hook run session-context", e.claude_global.read_text())


@test("uninstalling one hook leaves the others and sibling handlers in the group")
def _():
    with env() as e:
        e.hooks("install", "--all", "--agent", "claude")
        data = load(e.claude_global)
        data["hooks"]["Stop"][0]["hooks"].append({"type": "command", "command": "echo sibling"})
        seed(e.claude_global, data)
        e.hooks("uninstall", "session-stub", "--agent", "claude")
        after = load(e.claude_global)
        assert_in("echo sibling", json.dumps(after))
        assert_not_in(NS + "session-stub", json.dumps(after))
        assert_in(NS + "memory-guard", json.dumps(after))


@test("--dry-run writes nothing, not even the manifest or a new file")
def _():
    with env() as e:
        r = e.hooks("install", "--all", "--agent", "claude", "--dry-run")
        assert_eq(r.returncode, 0, r.stderr)
        assert_in("Would change", r.stdout)
        assert_eq(e.claude_global.exists() or e.uni_global.exists(), False)
        assert_eq((e.cfg / "hooks-installed.json").exists(), False)


@test("a backup is made once, before the first change")
def _():
    with env() as e:
        original = seed(e.claude_global, FOREIGN_CLAUDE)
        e.hooks("install", "session-stub", "--agent", "claude")
        bak = e.claude_global.with_name("settings.json.obsidian-bak")
        assert_eq(bak.read_text(), original)
        e.hooks("install", "memory-guard", "--agent", "claude")
        assert_eq(bak.read_text(), original, "backup was overwritten")


@test("invalid JSON is refused and left untouched")
def _():
    with env() as e:
        e.claude_global.parent.mkdir(parents=True)
        e.claude_global.write_text("{ nope")
        r = e.hooks("install", "--all", "--agent", "claude")
        assert_in("isn't valid JSON", r.stderr)
        assert_eq(e.claude_global.read_text(), "{ nope")
        assert_eq(e.state("session-stub", "claude:global"), "invalid file")


@test("a file we created is removed when uninstall empties it; a pre-existing one stays")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "universal")
        assert_eq(e.uni_global.exists(), True)
        e.hooks("uninstall", "--all", "--agent", "universal")
        assert_eq(e.uni_global.exists(), False)
        seed(e.uni_global, {})
        e.hooks("install", "session-stub", "--agent", "universal")
        e.hooks("uninstall", "--all", "--agent", "universal")
        assert_eq(load(e.uni_global), {})


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

@test("removing a file we created leaves no backup behind")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "claude")
        e.hooks("uninstall", "--all", "--agent", "claude")
        assert_eq(e.claude_global.exists(), False)
        assert_eq(list(e.claude_global.parent.glob("*.obsidian-bak")), [])


@test("a hand-edited entry reports modified; install skips it without --force")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "claude")
        data = load(e.claude_global)
        data["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 999
        seed(e.claude_global, data)
        assert_eq(e.state("session-stub", "claude:global"), "modified")
        r = e.hooks("install", "session-stub", "--agent", "claude")
        assert_in("edited by hand", r.stdout)
        assert_eq(load(e.claude_global)["hooks"]["Stop"][0]["hooks"][0]["timeout"], 999)
        e.hooks("install", "session-stub", "--agent", "claude", "--force")
        assert_eq(e.state("session-stub", "claude:global"), "installed")


@test("a moved script path reports stale path and install repairs it")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "claude")
        text = e.claude_global.read_text().replace("obsidian.py", "gone/obsidian.py")
        e.claude_global.write_text(text)
        assert_eq(e.state("session-stub", "claude:global"), "stale path")
        e.hooks("install", "session-stub", "--agent", "claude")
        assert_eq(e.state("session-stub", "claude:global"), "installed")
        assert_eq(ours(load(e.claude_global)), 1)


@test("an entry quoted the old way still counts as installed, not modified")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "claude")
        data = load(e.claude_global)
        h = data["hooks"]["Stop"][0]["hooks"][0]
        py, script, rest = h["command"].split(" ", 2) if '"' not in h["command"] else (None, None, None)
        if py is not None:
            h["command"] = f'"{py}" "{script}" {rest}'
            e.claude_global.write_text(json.dumps(data, indent=2) + "\n")
        assert_eq(e.state("session-stub", "claude:global"), "installed")


@test("paths with spaces and shell characters are quoted and parsed back")
def _():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts import hooks as H
    path = "/tmp/a b$c`d'e/obsidian.py"
    if os.name != "nt":
        out = subprocess.run(["sh", "-c", f"printf %s {H._quote(path)}"], capture_output=True, encoding="utf-8", errors="replace").stdout
        assert_eq(out, path)
    cmd = f"{H._quote(sys.executable)} {H._quote(path)} hook run {NS}session-stub --agent claude"
    assert_eq(H._script_of(cmd), path)
    assert_eq(H.our_name(cmd), "session-stub")


@test("compact-context is skipped for universal with a clear message")
def _():
    with env() as e:
        r = e.hooks("install", "compact-context", "--agent", "universal")
        assert_in("not available for Universal", r.stdout)
        assert_eq(e.uni_global.exists(), False)
        assert_eq(e.state("compact-context", "universal:global"), "n/a")


@test("both adapters work at both scopes; universal entries sit under our own key")
def _():
    with env() as e:
        for scope in ("global", "project"):
            for agent in ("claude", "universal"):
                r = e.hooks("install", "--all", "--agent", agent, "--scope", scope)
                assert_eq(r.returncode, 0, r.stderr)
        st = e.status()["hooks"]["session-context"]["states"]
        for col in ("claude:global", "claude:project", "universal:global", "universal:project"):
            assert_eq(st[col], "installed", col)
        assert_in("mkai-obsidian-session-context", load(e.uni_proj))
        assert_in("mkai-obsidian-memory-guard", load(e.uni_global))
        pre = load(e.uni_proj)["mkai-obsidian-memory-guard"]["PreToolUse"][0]
        assert_eq(pre["matcher"], "*")


@test("universal install leaves other skills' named hooks alone")
def _():
    with env() as e:
        other = {"other-skill": {"Stop": [{"type": "command", "command": "echo hi"}]}}
        original = seed(e.uni_proj, other)
        e.hooks("install", "--all", "--agent", "universal", "--scope", "project")
        assert_eq(load(e.uni_proj)["other-skill"], other["other-skill"])
        e.hooks("uninstall", "--all", "--agent", "universal", "--scope", "project")
        assert_eq(e.uni_proj.read_text(), original)


# ---------------------------------------------------------------------------
# Status from a plain terminal
# ---------------------------------------------------------------------------

@test("status works with no agent: names the project, every file, and counts foreign hooks")
def _():
    with env() as e:
        seed(e.claude_global, FOREIGN_CLAUDE)
        r = e.hooks("status")
        assert_eq(r.returncode, 0, r.stderr)
        assert_in(f"Project: {e.proj}", r.stdout)
        assert_in("3 other hook(s), not managed here", r.stdout)
        assert_in("Legacy mkai hooks found", r.stdout)
        for col in ("Claude Code global", "Claude Code project", "Universal global", "Universal project"):
            assert_in(col, r.stdout)


@test("status resolves the repo root from a subdirectory and honors --project-dir")
def _():
    with env() as e:
        sub = e.proj / "a" / "b"
        sub.mkdir(parents=True)
        r = subprocess.run([sys.executable, str(SCRIPT), "hooks", "status", "--json"], capture_output=True,
                           encoding="utf-8", errors="replace", cwd=sub, env=e.env())
        assert_eq(json.loads(r.stdout)["project"], str(e.proj))
        other = e.root / "elsewhere"
        other.mkdir()
        r = e.hooks("status", "--json", "--project-dir", str(other))
        assert_eq(json.loads(r.stdout)["project"], str(other))


@test("status lists project installs made in other repos from the manifest")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "claude", "--scope", "project")
        elsewhere = e.root / "else"
        (elsewhere / ".git").mkdir(parents=True)
        st = e.hooks("status", "--json", "--project-dir", str(elsewhere))
        other = json.loads(st.stdout)["other_repos"]
        assert_eq(other[0]["project"], str(e.proj))
        assert_eq(other[0]["hook"], "session-stub")


@test("status doesn't list the current project's own install under other repos")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "claude", "--scope", "project")
        assert_eq(e.state("session-stub", "claude:project"), "installed")
        assert_eq(e.status()["other_repos"], [])
        assert_not_in("other repos", e.hooks("status").stdout)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def hook_id(name: str) -> str:
    return NS + name


@test("runner: garbage stdin, unknown ids, and no key all exit 0 with no output")
def _():
    with env() as e:
        for ident in (hook_id("session-context"), hook_id("nope"), "other/repo:obsidian/session-context"):
            r = e.run("hook", "run", ident, "--agent", "claude", stdin="not json")
            assert_eq((r.returncode, r.stdout), (0, ""), ident)


@test("runner: memory-guard denies writes to native memory in each dialect and allows the rest")
def _():
    with env() as e:
        target = "/home/me/.claude/projects/foo/memory/note.md"
        r = e.run("hook", "run", hook_id("memory-guard"), "--agent", "claude",
                  stdin=json.dumps({"tool_name": "Write", "tool_input": {"file_path": target}}))
        out = json.loads(r.stdout)["hookSpecificOutput"]
        assert_eq(out["permissionDecision"], "deny")
        r = e.run("hook", "run", hook_id("memory-guard"), "--agent", "universal",
                  stdin=json.dumps({"toolCall": {"name": "write_to_file", "args": {"path": target}}}))
        assert_eq(json.loads(r.stdout)["decision"], "deny")
        for payload in (
            {"tool_name": "Read", "tool_input": {"file_path": target}},
            {"tool_name": "Write", "tool_input": {"file_path": "/home/me/code/a.md"}},
            {"tool_name": "Bash", "tool_input": {"command": f"cat {target}"}},
            {"tool_name": "Write", "tool_input": {"file_path": "/x/a.md", "content": ".claude/memory/"}},
        ):
            r = e.run("hook", "run", hook_id("memory-guard"), "--agent", "claude", stdin=json.dumps(payload))
            assert_eq((r.returncode, r.stdout), (0, ""), str(payload))
        r = e.run("hook", "run", hook_id("memory-guard"), "--agent", "claude",
                  stdin=json.dumps({"tool_name": "Bash", "tool_input": {"command": f"echo x > {target}"}}))
        assert_in("deny", r.stdout)


@test("runner: memory-guard checks write targets only, and catches relative paths")
def _():
    with env() as e:
        mem = "~/.claude/projects/x/memory/a.md"

        def verdict(tool, args):
            r = e.run("hook", "run", hook_id("memory-guard"), "--agent", "claude",
                      stdin=json.dumps({"tool_name": tool, "tool_input": args}))
            return "deny" if "deny" in r.stdout else "allow"

        assert_eq(verdict("Bash", {"command": f"cp {mem} /tmp/"}), "allow", "cp from memory is a read")
        assert_eq(verdict("Bash", {"command": f"cat {mem} | grep x > /tmp/o"}), "allow")
        assert_eq(verdict("Bash", {"command": f"cp /tmp/a.md {mem}"}), "deny")
        assert_eq(verdict("Bash", {"command": f"mv /tmp/a.md {mem}"}), "deny")
        assert_eq(verdict("Bash", {"command": f"echo hi | tee -a {mem}"}), "deny")
        assert_eq(verdict("Bash", {"command": f"sed -i s/a/b/ {mem}"}), "deny")
        assert_eq(verdict("Bash", {"command": f"echo hi > {mem}"}), "deny")
        assert_eq(verdict("Write", {"file_path": ".claude/memory/a.md"}), "deny")
        assert_eq(verdict("Write", {"file_path": ".claude/projects/p/memory/a.md"}), "deny")
        assert_eq(verdict("Write", {"file_path": "docs/not.claude/memory/a.md"}), "allow")


@test("uninstall --scope all removes entries from both Claude project files")
def _():
    with env() as e:
        e.hooks("install", "session-stub", "--agent", "claude", "--scope", "project")
        shared = e.proj / ".claude" / "settings.json"
        local = load(e.claude_proj)
        seed(shared, local)
        assert_eq(ours(load(shared)), 1)
        e.hooks("uninstall", "--all", "--agent", "claude")
        assert_eq(ours(load(shared)) + (ours(load(e.claude_proj)) if e.claude_proj.exists() else 0), 0)


@test("runner: session-context prints each agent's dialect; offline gives one note")
def _():
    from helpers import start_server, make_seed
    proc, port = start_server()
    try:
        make_seed(port)({"identity/me.md": "---\nname: Tester\n---\n# Me\n",
                          "_meta/sessions/20260101-000000.md": "# S\n"})
        with env() as e:
            (e.cfg / ".env").write_text("OBSIDIAN_API_KEY=test-api-key-0000000000000000\n")
            (e.cfg / ".env").chmod(0o600)
            (e.cfg / "config.json").write_text(json.dumps({"url": f"http://127.0.0.1:{port}"}))
            r = e.run("hook", "run", hook_id("session-context"), "--agent", "claude", stdin="{}")
            ctx = json.loads(r.stdout)["hookSpecificOutput"]
            assert_eq(ctx["hookEventName"], "SessionStart")
            assert_in("name: Tester", ctx["additionalContext"])
            assert_in("RECENT SESSIONS", ctx["additionalContext"])
            r = e.run("hook", "run", hook_id("session-context"), "--agent", "universal", stdin="{}")
            assert_in("Tester", json.loads(r.stdout)["injectSteps"][0]["systemMessage"])
            r = e.run("hook", "run", hook_id("compact-context"), "--agent", "claude", stdin="{}")
            assert_in("RESTORED AFTER COMPACTION", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])
            (e.cfg / "config.json").write_text(json.dumps({"url": "http://127.0.0.1:9"}))
            r = e.run("hook", "run", hook_id("session-context"), "--agent", "claude", stdin="{}")
            assert_in("Obsidian offline", r.stdout)
            assert_eq(r.returncode, 0)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@test("hook run: the global --url beats the settings; an unreachable --url gives the offline note")
def _():
    from helpers import start_server, make_seed
    proc, port = start_server()
    try:
        make_seed(port)({"identity/me.md": "---\nname: Tester\n---\n# Me\n"})
        with env() as e:
            (e.cfg / ".env").write_text("OBSIDIAN_API_KEY=test-api-key-0000000000000000\n")
            (e.cfg / ".env").chmod(0o600)
            (e.cfg / "config.json").write_text(json.dumps({"url": "http://127.0.0.1:9"}))  # dead
            hid = hook_id("session-context")
            r = e.run("--url", f"http://127.0.0.1:{port}", "hook", "run", hid, "--agent", "claude", stdin="{}")
            assert_in("name: Tester", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])
            r = e.run("--url", "https://127.0.0.1:1", "hook", "run", hid, "--agent", "claude", stdin="{}")
            assert_eq(r.returncode, 0)
            assert_in("Obsidian offline", r.stdout)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@test("hook run: session-stub writes to the global --url, not the one in the settings")
def _():
    from helpers import start_server
    import urllib.request
    proc, port = start_server()
    try:
        with env() as e:
            (e.cfg / ".env").write_text("OBSIDIAN_API_KEY=test-api-key-0000000000000000\n")
            (e.cfg / ".env").chmod(0o600)
            (e.cfg / "config.json").write_text(json.dumps({"url": "http://127.0.0.1:9"}))  # dead
            payload = json.dumps({"session_id": "urlsid", "cwd": "/work/repo"})
            for flag in (["--url", f"http://127.0.0.1:{port}"],):
                e.run(*flag, "hook", "run", hook_id("session-stub"), "--agent", "claude", stdin=payload)
            req = urllib.request.Request(f"http://127.0.0.1:{port}/vault/_meta/sessions/",
                                         headers={"Authorization": "Bearer test-api-key-0000000000000000"})
            files = json.loads(urllib.request.urlopen(req).read())["files"]
            assert_eq(len([f for f in files if f.endswith("-urlsid.md")]), 1)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@test("runner: session-stub writes one note per session and skips non-idle universal stops")
def _():
    from helpers import start_server
    import urllib.request
    proc, port = start_server()
    try:
        with env() as e:
            (e.cfg / ".env").write_text("OBSIDIAN_API_KEY=test-api-key-0000000000000000\n")
            (e.cfg / ".env").chmod(0o600)
            (e.cfg / "config.json").write_text(json.dumps({"url": f"http://127.0.0.1:{port}"}))

            def listing() -> list[str]:
                req = urllib.request.Request(f"http://127.0.0.1:{port}/vault/_meta/sessions/",
                                             headers={"Authorization": "Bearer test-api-key-0000000000000000"})
                try:
                    return json.loads(urllib.request.urlopen(req).read())["files"]
                except Exception:
                    return []

            payload = json.dumps({"session_id": "abc123", "cwd": "/work/repo"})
            for _i in range(2):
                r = e.run("hook", "run", hook_id("session-stub"), "--agent", "claude", stdin=payload)
                assert_eq((r.returncode, r.stdout), (0, ""))
            assert_eq(len([f for f in listing() if f.endswith("-abc123.md")]), 1)
            busy = json.dumps({"conversationId": "zzz", "fullyIdle": False, "workspacePaths": ["/w/r"]})
            e.run("hook", "run", hook_id("session-stub"), "--agent", "universal", stdin=busy)
            assert_eq([f for f in listing() if "zzz" in f], [])
    finally:
        proc.terminate()
        proc.wait(timeout=5)


# ---------------------------------------------------------------------------
# Polish: names, fail-open, exit codes, symlinks, modes, shell forms, Windows
# ---------------------------------------------------------------------------

import re
import threading
import types
from datetime import datetime as _dt
from http.server import BaseHTTPRequestHandler
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts import hook_runner, hooks  # noqa: E402
from scripts.client import ObsidianError  # noqa: E402
from scripts.auth import AuthError  # noqa: E402

KEY = "test-api-key-0000000000000000"


class FakeVault:
    """Stands in for the REST client: PUTs land in `files`, listings show them."""

    def __init__(self, existing=()):
        self.files = {f"_meta/sessions/{n}": "" for n in existing}
        self.puts: list[str] = []

    def request(self, method, path, **kw):
        if method == "PUT":
            self.puts.append(path)
            self.files[path[len("/vault/"):]] = kw.get("body", "")
            return {}
        names = [k[len("_meta/sessions/"):] for k in self.files if k.startswith("_meta/sessions/")]
        return {"files": names}


def _clock(*stamps):
    """A datetime stand-in whose now() walks through the given datetimes."""
    it = iter(stamps)

    class _C(_dt):
        @classmethod
        def now(cls, tz=None):
            return next(it)
    return _C


def _stub(vault, payload, clock):
    with mock.patch.object(hook_runner, "make_client", lambda *a, **k: vault), \
            mock.patch.object(hook_runner, "load_settings", lambda: {}), \
            mock.patch.object(hook_runner, "datetime", clock):
        hook_runner._session_stub("claude", payload)


@test("session-stub names the note YYYY-MM-DD-HHMMSS-sid.md, like the docs and session.py")
def _():
    v = FakeVault()
    _stub(v, {"session_id": "abc123", "cwd": "/w/r"}, _clock(_dt(2026, 11, 21, 10, 0, 5)))
    assert_eq(v.puts, ["/vault/_meta/sessions/2026-11-21-100005-abc123.md"])
    assert_in("# Session 2026-11-21-100005", v.files["_meta/sessions/2026-11-21-100005-abc123.md"])


@test("session-stub: a second Stop in a later second doesn't write a second note")
def _():
    v = FakeVault()
    c = _clock(_dt(2026, 11, 21, 10, 0, 5), _dt(2026, 11, 21, 10, 0, 9))
    _stub(v, {"session_id": "abc123"}, c)
    _stub(v, {"session_id": "abc123"}, c)
    assert_eq(len(v.puts), 1)


@test("session-stub: a note an older version wrote with the compact name still counts as the session's note")
def _():
    v = FakeVault(["20261119-100000-abc123.md"])
    _stub(v, {"session_id": "abc123"}, _clock(_dt(2026, 11, 21, 10, 0, 5)))
    assert_eq(v.puts, [])


@test("session-stub: a path-traversal session id can't leave _meta/sessions/")
def _():
    v = FakeVault()
    _stub(v, {"session_id": "../../x"}, _clock(_dt(2026, 11, 21, 10, 0, 5)))
    assert_eq(v.puts, ["/vault/_meta/sessions/2026-11-21-100005-x.md"])


@test("recent-sessions: dashed and older compact names order by date, newest first")
def _():
    from helpers import start_server, make_seed
    proc, port = start_server()
    try:
        make_seed(port)({"_meta/sessions/2026-11-21-100000.md": "# New\n",
                          "_meta/sessions/20261119-100000-ab12.md": "# Old\n",
                          "_meta/sessions/20261122-090000-cd34.md": "# Newest\n"})
        with env() as e:
            (e.cfg / ".env").write_text(f"OBSIDIAN_API_KEY={KEY}\n")
            (e.cfg / ".env").chmod(0o600)
            r = e.run("--url", f"http://127.0.0.1:{port}", "recent-sessions", "--top", "2")
            assert_eq(r.returncode, 0, r.stderr)
            heads = list(dict.fromkeys(re.findall(r"^# (_meta/sessions/\S+)", r.stdout, re.M)))
            assert_eq(heads, ["_meta/sessions/20261122-090000-cd34.md", "_meta/sessions/2026-11-21-100000.md"])
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@test("recent-sessions: a file without a timestamp name (README.md) is left out")
def _():
    from helpers import start_server, make_seed
    proc, port = start_server()
    try:
        make_seed(port)({"_meta/sessions/2026-11-21-100000.md": "# Stamped\n",
                          "_meta/sessions/README.md": "# Readme\n"})
        with env() as e:
            (e.cfg / ".env").write_text(f"OBSIDIAN_API_KEY={KEY}\n")
            (e.cfg / ".env").chmod(0o600)
            r = e.run("--url", f"http://127.0.0.1:{port}", "recent-sessions", "--top", "3")
            assert_eq(r.returncode, 0, r.stderr)
            heads = list(dict.fromkeys(re.findall(r"^# (_meta/sessions/\S+)", r.stdout, re.M)))
            assert_eq(heads, ["_meta/sessions/2026-11-21-100000.md"])
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def _ctx(make_client):
    with mock.patch.object(hook_runner, "make_client", make_client), \
            mock.patch.object(hook_runner, "load_settings", lambda: {}):
        return hook_runner._context("claude", {})


def _raiser(exc):
    def f(*a, **k):
        raise exc
    return f


@test("runner: the offline note appears for status 3 only, not for a rejected key or a pin mismatch")
def _():
    assert_in("Obsidian offline", _ctx(_raiser(ObsidianError(3, "down"))))
    for status in (401, 403, 5, 500):
        assert_eq(_ctx(_raiser(ObsidianError(status, "x"))), None, str(status))


@test("runner: run() swallows AuthError, ObsidianError(5), and SystemExit from make_client")
def _():
    for exc in (AuthError("no_api_key", "m"), ObsidianError(5, "pin"), SystemExit(4), KeyboardInterrupt()):
        for name in ("session-context", "compact-context", "session-stub"):
            with mock.patch.object(hook_runner, "make_client", _raiser(exc)), \
                    mock.patch.object(hook_runner, "load_settings", lambda: {}):
                hook_runner.run(NS + name, "claude", json.dumps({"session_id": "a"}))


@test("runner: load_settings failing doesn't escape run()")
def _():
    with mock.patch.object(hook_runner, "load_settings", _raiser(RuntimeError("boom"))):
        hook_runner.run(NS + "session-context", "claude", "{}")


@test("hook run: undecodable stdin, a corrupt config, and a missing key all exit 0 with no output")
def _():
    with env() as e:
        ev = e.env(PYTHONIOENCODING="utf-8", PYTHONUTF8="0", LC_ALL="C.UTF-8")
        cmd = [sys.executable, str(SCRIPT), "hook", "run", hook_id("session-context"), "--agent", "claude"]
        r = subprocess.run(cmd, input=b"\xff\xfe\x00bad", capture_output=True, cwd=e.proj, env=ev, timeout=60)
        assert_eq((r.returncode, r.stdout, b"Traceback" in r.stderr), (0, b"", False), r.stderr.decode())
        (e.cfg / "config.json").write_bytes(b"\xff\xfe{not json")
        r = subprocess.run(cmd, input=b"{}", capture_output=True, cwd=e.proj, env=ev, timeout=60)
        assert_eq((r.returncode, r.stdout), (0, b""), r.stderr.decode())


@test("hook run: a stray invalid UTF-8 byte inside a JSON string doesn't hide a memory-guard deny")
def _():
    with env() as e:
        payload = b'{"tool_name": "Bash", "tool_input": {"command": "echo \xff > /h/.claude/memory/f"}}'
        cmd = [sys.executable, str(SCRIPT), "hook", "run", hook_id("memory-guard"), "--agent", "claude"]
        r = subprocess.run(cmd, input=payload, capture_output=True, cwd=e.proj, env=e.env(), timeout=60)
        assert_eq(r.returncode, 0, r.stderr.decode())
        assert_in(b"deny", r.stdout)


@test("hook run: a stdin that fails to read exits 0 with no output and no traceback")
def _():
    with env() as e:
        cmd = [sys.executable, str(SCRIPT), "hook", "run", hook_id("memory-guard"), "--agent", "claude"]
        fd = os.open(str(e.root / "wo"), os.O_WRONLY | os.O_CREAT)  # reading a write-only fd raises OSError
        try:
            r = subprocess.run(cmd, stdin=fd, capture_output=True, cwd=e.proj, env=e.env(), timeout=60)
        finally:
            os.close(fd)
        assert_eq((r.returncode, r.stdout, b"Traceback" in r.stderr), (0, b"", False), r.stderr.decode())


# ---- exit 4 for a rejected key ----------------------------------------------


class _Rejecter(BaseHTTPRequestHandler):
    def _go(self):
        self.send_response(self.server.code)
        self.send_header("Content-Length", "0")
        self.end_headers()
    do_GET = do_POST = do_PUT = _go

    def log_message(self, *a):
        pass


@contextmanager
def rejecting_server(code):
    srv = QuickHTTPServer(("127.0.0.1", 0), _Rejecter)
    srv.code = code
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()


@test("a key Obsidian rejects (401 or 403) exits 4 with the same JSON shape and a fix list, in list and setup")
def _():
    for code in (401, 403):
        with rejecting_server(code) as port, env() as e:
            (e.cfg / ".env").write_text(f"OBSIDIAN_API_KEY={KEY}\n")
            (e.cfg / ".env").chmod(0o600)
            for args in (("list",), ("setup",)):
                r = e.run("--url", f"http://127.0.0.1:{port}", *args)
                assert_eq(r.returncode, 4, f"{code} {args}: {r.stdout}{r.stderr}")
                err = json.loads(r.stderr[r.stderr.index("{"):])
                assert_eq(sorted(err), ["error", "fix", "message"], f"{code} {args}")
                assert_eq(bool(err["fix"]) and "auth set" in " ".join(err["fix"]), True)
                assert_not_in(KEY, r.stderr + r.stdout)


@test("--help lists no hidden hook command, shows the usage text, and the usage includes search --in")
def _():
    with env() as e:
        out = e.run("--help").stdout
        choices = re.search(r"\{([a-z,-]+)\}", out).group(1).split(",")
        assert_not_in("hook", choices)
        assert_in("obsidian search <query...>", out)
        assert_in("--in", out.split("obsidian context")[0])
        assert_not_in("hook run", out)


# ---- symlinks and modes -----------------------------------------------------


@test("install and uninstall write through a symlinked settings file and keep the link")
def _():
    with env() as e:
        real = e.root / "dots" / "settings.json"
        seed(real, FOREIGN_CLAUDE)
        real.chmod(0o600)
        e.claude_global.parent.mkdir(parents=True, exist_ok=True)
        e.claude_global.symlink_to(real)
        original = real.read_text()
        r = e.hooks("install", "memory-guard", "--agent", "claude")
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(e.claude_global.is_symlink(), True, "link replaced by a file")
        assert_in(NS + "memory-guard", real.read_text())
        assert_mode(real, 0o600)
        r = e.hooks("uninstall", "memory-guard", "--agent", "claude")
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(e.claude_global.is_symlink(), True)
        assert_eq(real.read_text(), original)


@test("install keeps the file's mode and makes the backup with the same mode (0600 stays 0600)")
def _():
    with env() as e:
        seed(e.claude_global, FOREIGN_CLAUDE)
        e.claude_global.chmod(0o600)
        assert_eq(e.hooks("install", "memory-guard", "--agent", "claude").returncode, 0)
        bak = e.claude_global.with_name("settings.json.obsidian-bak")
        assert_mode(e.claude_global, 0o600)
        assert_mode(bak, 0o600)
        e.claude_global.chmod(0o640)
        assert_eq(e.hooks("install", "session-stub", "--agent", "claude").returncode, 0)
        assert_mode(e.claude_global, 0o640)
    with env() as e:  # a mode other than 0600: the backup copies it
        seed(e.claude_global, FOREIGN_CLAUDE)
        e.claude_global.chmod(0o640)
        assert_eq(e.hooks("install", "memory-guard", "--agent", "claude").returncode, 0)
        bak = e.claude_global.with_name("settings.json.obsidian-bak")
        assert_mode(bak, 0o640)


@test("install restores the original when the written file fails the read-back")
def _():
    with env() as e:
        original = seed(e.claude_global, FOREIGN_CLAUDE)
        real_write = hooks.write_atomic
        calls = []

        def bad(path, text):
            calls.append(1)
            if len(calls) == 1:  # the first write drops a foreign key; the restore writes truthfully
                d = json.loads(text)
                d.pop("model")
                text = json.dumps(d)
            real_write(path, text)

        ad = hooks.ClaudeAdapter(e.proj)
        args = types.SimpleNamespace(dry_run=False, force=False)
        with mock.patch.object(hooks, "write_atomic", bad), mock.patch.dict(os.environ, e.env()):
            try:
                hooks._apply(ad, e.claude_global, "global", ["memory-guard"], "install", args, [], e.proj)
            except hooks.HooksError as exc:
                assert_in("restored the original", str(exc))
            else:
                raise AssertionError("no HooksError")
        assert_eq(e.claude_global.read_text(), original)


@test("install restores the original when the read-back shows a duplicate entry")
def _():
    with env() as e:
        original = seed(e.claude_global, FOREIGN_CLAUDE)
        real_write = hooks.write_atomic
        calls = []

        def doubled(path, text):
            calls.append(1)
            if len(calls) == 1:  # the first write lists our entry twice; the restore writes truthfully
                d = json.loads(text)
                for groups in d["hooks"].values():
                    groups += [g for g in groups if NS in json.dumps(g)]
                text = json.dumps(d)
            real_write(path, text)

        ad = hooks.ClaudeAdapter(e.proj)
        args = types.SimpleNamespace(dry_run=False, force=False)
        recs: list = []
        with mock.patch.object(hooks, "write_atomic", doubled), mock.patch.dict(os.environ, e.env()):
            try:
                hooks._apply(ad, e.claude_global, "global", ["memory-guard"], "install", args, recs, e.proj)
            except hooks.HooksError as exc:
                assert_in("restored the original", str(exc))
            else:
                raise AssertionError("no HooksError")
        assert_eq(e.claude_global.read_text(), original)
        assert_eq(recs, [], "nothing recorded for a rolled-back install")


@test("install and uninstall exit 1 with a clean error when the settings folder is read-only")
def _():
    if not POSIX:
        return  # a Windows folder can't be made read-only by mode
    with env() as e:
        original = seed(e.claude_global, FOREIGN_CLAUDE)
        assert_eq(e.hooks("install", "memory-guard", "--agent", "claude").returncode, 0)
        installed = e.claude_global.read_text()
        e.claude_global.parent.chmod(0o500)
        try:
            r = e.hooks("uninstall", "memory-guard", "--agent", "claude")
            assert_eq(r.returncode, 1, r.stdout + r.stderr)
            assert_in("Error:", r.stderr)
            assert_not_in("Traceback", r.stderr)
            assert_eq(e.claude_global.read_text(), installed, "file changed")
        finally:
            e.claude_global.parent.chmod(0o700)
        e.claude_global.write_text(original)
        e.claude_global.parent.chmod(0o500)
        try:
            r = e.hooks("install", "session-stub", "--agent", "claude")
            assert_eq(r.returncode, 1, r.stdout + r.stderr)
            assert_in("Error:", r.stderr)
            assert_not_in("Traceback", r.stderr)
            assert_eq(e.claude_global.read_text(), original, "file changed")
        finally:
            e.claude_global.parent.chmod(0o700)


# ---- status warning ----------------------------------------------------------


@test("status warns in one line that a stale memory-guard blocks tool calls, and says how to fix it")
def _():
    with env() as e:
        e.hooks("install", "memory-guard", "session-stub", "--agent", "claude")
        text = e.claude_global.read_text().replace(jtext(str(SCRIPT)), "/gone/obsidian.py")
        e.claude_global.write_text(text)
        out = e.hooks("status").stdout
        warns = [ln for ln in out.splitlines() if ln.startswith("Warning:")]
        lines = [ln for ln in warns if "memory-guard" in ln]
        assert_eq(len(lines), 1, out)
        assert_in("PreToolUse", lines[0])
        assert_in("blocks", lines[0])
        assert_in("hooks uninstall", lines[0])
        assert_eq(any("session-stub" in ln for ln in warns), True, out)


# ---- memory-guard shell forms ----------------------------------------------


@test("memory-guard: NotebookEdit's notebook_path, trailing redirects, and quoted paths with spaces are caught")
def _():
    with env() as e:
        def verdict(tool, args):
            r = e.run("hook", "run", hook_id("memory-guard"), "--agent", "claude",
                      stdin=json.dumps({"tool_name": tool, "tool_input": args}))
            return "deny" if "deny" in r.stdout else "allow"
        mem = "~/.claude/memory/b"
        assert_eq(verdict("NotebookEdit", {"notebook_path": "/h/.claude/memory/n.ipynb"}), "deny")
        assert_eq(verdict("NotebookEdit", {"notebook_path": "/h/proj/n.ipynb"}), "allow")
        for cmd in (f"cp a {mem} 2>&1", f"cp a {mem} 2>/dev/null", f"mv -f a {mem} &> /dev/null",
                    'cp a "$HOME/.claude/memory/b c"', "cp a '/h/.claude/memory/b c' 2>&1",
                    'echo x > "/h/.claude/memory/a b.md"', f"cp a {mem}\nls"):
            assert_eq(verdict("Bash", {"command": cmd}), "deny", cmd)
        for cmd in (f"cp {mem} /tmp/x 2>&1", f"cat {mem} 2>/dev/null", 'cp "/h/.claude/memory/b c" /tmp/o',
                    "cp a b 2>&1", f"ls {mem} && cp a /tmp/b"):
            assert_eq(verdict("Bash", {"command": cmd}), "allow", cmd)


@test("memory-guard: redirect and tee targets in single or double quotes with spaces are caught; reads stay allowed")
def _():
    with env() as e:
        def verdict(cmd):
            r = e.run("hook", "run", hook_id("memory-guard"), "--agent", "claude",
                      stdin=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}))
            return "deny" if "deny" in r.stdout else "allow"
        for cmd in ('echo x > "/My Docs/.claude/memory/f"', "echo x >> '/My Docs/.claude/memory/f'",
                    'echo x | tee "/My Docs/.claude/memory/f"', "echo x | tee -a '/My Docs/.claude/memory/f' >/dev/null",
                    'echo x 2> "/My Docs/.claude/memory/f"', 'echo x |tee  "/My Docs/.claude/projects/a b/memory/f"'):
            assert_eq(verdict(cmd), "deny", cmd)
        for cmd in ('cat "/My Docs/.claude/memory/f"', "cat '/My Docs/.claude/memory/f' | tee /tmp/out",
                    'echo x > "/My Docs/notes/f"', "echo x | tee '/My Docs/notes/f'",
                    'echo "a > b"'):
            assert_eq(verdict(cmd), "allow", cmd)


# ---- Windows quoting -----------------------------------------------------------


@test("on Windows both paths are always double-quoted, and the command still parses and classifies")
def _():
    fake_os = types.SimpleNamespace(name="nt")
    exe, script = r"C:\Python312\python.exe", r"C:\skills\obsidian\scripts\obsidian.py"
    with mock.patch.object(hooks, "os", fake_os), mock.patch.object(hooks.sys, "executable", exe), \
            mock.patch.object(hooks, "SCRIPT", script):
        cmd = hooks.hook_command("memory-guard", "claude")
        assert_eq(cmd, f'"{exe}" "{script}" hook run {NS}memory-guard --agent claude')
        assert_eq(hooks.our_name(cmd), "memory-guard")
        assert_eq(hooks._split(cmd)[0], [exe, script])
        assert_eq(hooks._script_of(cmd), script)
        old = f'{exe} "{script}" hook run {NS}memory-guard --agent claude'  # earlier, partly quoted form
        assert_eq(hooks._split(old)[0], [exe, script])
        assert_eq(hooks._normalized(old), hooks._normalized(cmd))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    global PASSED, FAILED
    print("=== test_hooks.py ===")
    for name, fn in TESTS:
        try:
            fn()
            print(f"  PASS  {name}")
            PASSED += 1
        except Exception as exc:
            print(f"  FAIL  {name}")
            print(f"        {exc!r}")
            FAILED += 1
    print(f"\n{PASSED} passed, {FAILED} failed")
    sys.exit(1 if FAILED else 0)


# ---- hooks: file safety ------------------------------------------------------------


def _install(e: Env, *a: str):
    return e.hooks("install", "session-stub", "--agent", "claude", "--scope", "global", *a)


@test("a settings file with a duplicate key is refused: exit 1, key named, file and folder untouched")
def _():
    with env() as e:
        e.claude_global.parent.mkdir(parents=True)
        text = '{\n  "model": "a",\n  "model": "b"\n}\n'
        e.claude_global.write_text(text)
        for r in (_install(e), e.hooks("uninstall", "--all", "--agent", "claude", "--scope", "global")):
            assert_eq(r.returncode, 1, r.stdout + r.stderr)
            assert_in("'model'", r.stderr)
            assert_eq(e.claude_global.read_text(), text)
        assert_eq(sorted(p.name for p in e.claude_global.parent.iterdir()), ["settings.json"])


@test("a float the rewrite would change (1e5, 1.50) is refused; one that round-trips (1.0, 0.25) is fine")
def _():
    with env() as e:
        e.claude_global.parent.mkdir(parents=True)
        for lit in ("1e5", "1.50", "1E-3"):
            e.claude_global.write_text('{"n": %s}\n' % lit)
            r = _install(e)
            assert_eq(r.returncode, 1, lit + r.stderr)
            assert_in(lit, r.stderr)
            assert_eq(e.claude_global.read_text(), '{"n": %s}\n' % lit)
        e.claude_global.write_text('{"a": 1.0, "b": 0.25, "c": 12345678901234567890123}\n')
        r = _install(e)
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(load(e.claude_global)["c"], 12345678901234567890123)


@test("a settings file with an unpaired surrogate escape is refused, not crashed on, and left untouched")
def _():
    with env() as e:
        e.claude_global.parent.mkdir(parents=True)
        text = '{"x": "\\ud83d lone"}\n'
        e.claude_global.write_text(text)
        r = _install(e)
        assert_eq(r.returncode, 1, r.stdout + r.stderr)
        assert_not_in("Traceback", r.stderr)
        assert_in("surrogate", r.stderr)
        assert_eq(e.claude_global.read_text(), text)
        assert_eq(sorted(p.name for p in e.claude_global.parent.iterdir()), ["settings.json"])


@test("an unparseable settings file exits 1, not 0 with 'Nothing to change'")
def _():
    with env() as e:
        e.claude_global.parent.mkdir(parents=True)
        e.claude_global.write_text("{ nope")
        r = _install(e)
        assert_eq(r.returncode, 1, r.stdout + r.stderr)
        assert_not_in("Nothing to change", r.stdout)
        assert_eq(e.claude_global.read_text(), "{ nope")


@test("an empty \"hooks\" object or an empty event list in the file doesn't block an install")
def _():
    for body in ('{"hooks": {}}', '{"hooks": {"Stop": []}}', '{"hooks": {"SessionStart": []}}'):
        with env() as e:
            e.claude_global.parent.mkdir(parents=True)
            e.claude_global.write_text(body)
            r = e.hooks("install", "--all", "--agent", "claude", "--scope", "global")
            assert_eq(r.returncode, 0, body + r.stderr)
            assert_eq(e.state("session-stub", "claude:global"), "installed", body)


# ---- hooks: status and scope ------------------------------------------------------------


@test("status reports a missing interpreter as stale path and warns")
def _():
    with env() as e:
        _install(e)
        text = e.claude_global.read_text()
        e.claude_global.write_text(text.replace(jtext(sys.executable), "/nonexistent/venv/bin/python"))
        assert_eq(e.state("session-stub", "claude:global"), "stale path")
        r = e.hooks("status")
        assert_in("interpreter", r.stdout)
        # install repairs it
        assert_eq(_install(e).returncode, 0)
        assert_eq(e.state("session-stub", "claude:global"), "installed")


@test("status warns when a hook is installed at both global and project scope")
def _():
    with env() as e:
        _install(e)
        e.hooks("install", "session-stub", "--agent", "claude", "--scope", "project")
        rep = e.status()
        assert_eq([(d["agent"], d["hook"], len(d["files"])) for d in rep["duplicates"]],
                  [("claude", "session-stub", 2)])
        assert_in("fires 2 times", e.hooks("status").stdout)
        e.hooks("uninstall", "session-stub", "--agent", "claude", "--scope", "project")
        assert_eq(e.status()["duplicates"], [])


@test("install --scope project updates the entry in settings.json instead of adding a copy to settings.local.json")
def _():
    with env() as e:
        stale = json.dumps({"hooks": {"Stop": [{"hooks": [{
            "type": "command", "timeout": 15,
            "command": f"/nonexistent/python {hooks.SCRIPT} hook run {NS}session-stub --agent claude"}]}]}})
        side = e.proj / ".claude" / "settings.json"
        side.parent.mkdir(parents=True)
        side.write_text(stale)
        r = e.hooks("install", "session-stub", "--agent", "claude", "--scope", "project")
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(e.claude_proj.exists(), False, "second copy created")
        assert_in(jtext(sys.executable), side.read_text())
        assert_eq(e.status()["duplicates"], [])


@test("install warns on stderr when the hook already runs from another scope")
def _():
    with env() as e:
        _install(e)
        r = e.hooks("install", "session-stub", "--agent", "claude", "--scope", "project")
        assert_eq(r.returncode, 0)
        assert_in("also installed in", r.stderr)


@test("a manifest record with missing fields doesn't crash `hooks status`")
def _():
    with env() as e:
        (e.cfg / "hooks-installed.json").write_text(json.dumps({"installs": [{"scope": "project"}, {"scope": "project", "project": 5}]}))
        assert_eq(e.hooks("status").returncode, 0)


@test("a failure on a later file still records the earlier files in the manifest")
def _():
    if not POSIX:
        return  # a Windows folder can't be made read-only by mode
    if os.getuid() == 0:
        return
    with env() as e:
        e.claude_global.parent.mkdir(parents=True)
        e.claude_global.write_text("{}")
        e.uni_global.parent.mkdir(parents=True)
        e.uni_global.write_text("{}")
        os.chmod(e.uni_global.parent, 0o555)
        try:
            r = e.hooks("install", "session-stub", "--agent", "all", "--scope", "global")
        finally:
            os.chmod(e.uni_global.parent, 0o755)
        assert_eq(r.returncode, 1, r.stdout + r.stderr)
        recs = json.loads((e.cfg / "hooks-installed.json").read_text())["installs"]
        assert_eq([(x["agent"], x["hook"]) for x in recs], [("claude", "session-stub")])


@test("status warns when a hook sits in both project files (settings.json and settings.local.json)")
def _():
    with env() as e:
        entry = json.dumps({"hooks": {"Stop": [{"hooks": [{
            "type": "command", "timeout": 15,
            "command": f"{sys.executable} {hooks.SCRIPT} hook run {NS}session-stub --agent claude"}]}]}})
        side = e.proj / ".claude" / "settings.json"
        side.parent.mkdir(parents=True)
        side.write_text(entry)
        e.claude_proj.write_text(entry)
        rep = e.status()
        assert_eq([(d["hook"], len(d["files"])) for d in rep["duplicates"]], [("session-stub", 2)])
        assert_in("fires 2 times", e.hooks("status").stdout)


@test("uninstall --all with the default --agent exits 1 when an unrelated hooks file is broken, after cleaning the others")
def _():
    with env() as e:
        assert_eq(_install(e).returncode, 0)
        e.uni_global.parent.mkdir(parents=True)
        e.uni_global.write_text("{ nope")
        r = e.hooks("uninstall", "--all", "--scope", "global")
        assert_eq(r.returncode, 1, r.stdout + r.stderr)
        assert_in(str(e.uni_global), r.stderr)
        assert_eq(e.claude_global.exists(), False, "the readable file was still cleaned")
        assert_eq(e.uni_global.read_text(), "{ nope")


# ---- F14: session-stub id ------------------------------------------------------------


@test("session-stub without a session id writes one note per project per day")
def _():
    v = FakeVault()
    _stub(v, {"cwd": "/work/a"}, _clock(_dt(2026, 11, 23, 10, 0, 1)))
    _stub(v, {"cwd": "/work/a"}, _clock(_dt(2026, 11, 23, 10, 5, 2)))
    _stub(v, {"cwd": "/work/a"}, _clock(_dt(2026, 11, 23, 11, 0, 3)))
    assert_eq(len(v.puts), 1, str(v.puts))
    _stub(v, {"cwd": "/work/b"}, _clock(_dt(2026, 11, 23, 11, 1, 0)))
    assert_eq(len(v.puts), 2, "a second project gets its own note")
    _stub(v, {"cwd": "/work/a"}, _clock(_dt(2026, 11, 24, 9, 0, 0)))
    assert_eq(len(v.puts), 3, "a new day gets a new note")


@test("session-stub with a session id still dedupes by that id")
def _():
    v = FakeVault()
    for sec in (1, 2):
        _stub(v, {"cwd": "/work/a", "session_id": "abc-123"}, _clock(_dt(2026, 11, 23, 10, 0, sec)))
    _stub(v, {"cwd": "/work/a", "session_id": "def-456"}, _clock(_dt(2026, 11, 23, 10, 0, 3)))
    assert_eq(len(v.puts), 2)


# ---- polish 2: backup, walk guards, probes --------------------------------------------


@test("install refuses a dangling link at the backup name: exit 1, nothing written through it, other files still done")
def _():
    with env() as e:
        original = seed(e.claude_global, FOREIGN_CLAUDE)
        e.uni_global.parent.mkdir(parents=True)
        victim = e.root / "victim.txt"
        bak = e.claude_global.with_name("settings.json.obsidian-bak")
        bak.symlink_to(victim)
        r = e.hooks("install", "session-stub", "--agent", "all", "--scope", "global")
        assert_eq(r.returncode, 1, r.stderr)
        assert_in("is a link", r.stderr)
        assert_in(str(bak), r.stderr)
        assert_eq(victim.exists(), False)
        assert_eq(e.claude_global.read_text(), original)
        assert_in(NS, e.uni_global.read_text())  # the other file was still processed


@test("the backup is a byte copy of the original, CRLF included")
def _():
    with env() as e:
        raw = json.dumps(FOREIGN_CLAUDE, indent=2).replace("\n", "\r\n").encode() + b"\r\n"
        e.claude_global.parent.mkdir(parents=True)
        e.claude_global.write_bytes(raw)
        assert_eq(e.hooks("install", "session-stub", "--agent", "claude", "--scope", "global").returncode, 0)
        bak = e.claude_global.with_name("settings.json.obsidian-bak")
        assert_eq(bak.read_bytes(), raw)


@test("an existing regular backup is kept: the first backup wins")
def _():
    with env() as e:
        seed(e.claude_global, FOREIGN_CLAUDE)
        bak = e.claude_global.with_name("settings.json.obsidian-bak")
        bak.write_text("first\n")
        assert_eq(e.hooks("install", "session-stub", "--agent", "claude", "--scope", "global").returncode, 0)
        assert_eq(bak.read_text(), "first\n")


@test("hand-edited universal entries with non-dict items or a non-list hooks field are reported, not a crash")
def _():
    with env() as e:
        e.uni_global.parent.mkdir(parents=True)
        ours_handler = {"type": "command", "command": hooks.hook_command("session-stub", "universal")}
        e.uni_global.write_text(json.dumps({
            "mkai-obsidian-session-stub": {"Stop": [ours_handler, 5, "text", {"hooks": 5}]},
        }))
        r = e.hooks("status", "--json")
        assert_eq(r.returncode, 0, r.stderr)
        assert_eq(json.loads(r.stdout)["hooks"]["session-stub"]["states"]["universal:global"], "modified")
        r = e.hooks("install", "session-stub", "--agent", "universal", "--scope", "global")
        assert_not_in("Traceback", r.stderr)
        assert_eq(r.returncode, 0, r.stderr)
        assert_in("left as is", r.stdout)


@test("_runnable: a directory or a non-executable file is not an interpreter")
def _():
    with env() as e:
        plain = e.root / "plain.txt"
        plain.write_text("x")
        plain.chmod(0o644)
        assert_eq(hooks._runnable(str(e.root)), False)
        assert_eq(hooks._runnable(str(plain)), False)
        assert_eq(hooks._runnable(sys.executable), True)


@test("_runnable: on Windows only a PATHEXT extension counts, even when which() returns any file")
def _():
    def runnable(found: str | None) -> bool:
        with mock.patch.object(os, "name", "nt"), mock.patch.dict(os.environ, {"PATHEXT": ".COM;.EXE;.CMD"}), \
                mock.patch.object(hooks.shutil, "which", return_value=found):
            return hooks._runnable("anything")
    assert_eq(runnable("C:\\py\\python.EXE"), True)
    assert_eq(runnable("C:\\py\\tool.cmd"), True)
    assert_eq(runnable("C:\\notes\\plain.txt"), False)
    assert_eq(runnable("C:\\notes"), False)
    assert_eq(runnable(None), False)


@test("_runnable: a bare name counts when an executable of that name is on PATH, and only then")
def _():
    with env() as e:
        bin_dir = e.root / "bin"
        bin_dir.mkdir()
        # Windows finds a bare name through PATHEXT, so the tool needs an executable extension there.
        tool = bin_dir / ("fake-python.cmd" if os.name == "nt" else "fake-python")
        tool.write_text("@echo off\n" if os.name == "nt" else "#!/bin/sh\n")
        tool.chmod(0o755)
        plain = bin_dir / "not-exec"
        plain.write_text("x")
        plain.chmod(0o644)
        with mock.patch.dict(os.environ, {"PATH": str(bin_dir)}):
            assert_eq(hooks._runnable("fake-python"), True)
            assert_eq(hooks._runnable("not-exec"), False)
            assert_eq(hooks._runnable("no-such-interpreter"), False)
        with mock.patch.dict(os.environ, {"PATH": str(e.root)}):
            assert_eq(hooks._runnable("fake-python"), False)


@test("the manifest record's file field is the exact settings file the hook went into, per scope")
def _():
    with env() as e:
        for scope, path in (("global", e.claude_global), ("project", e.claude_proj)):
            r = e.hooks("install", "session-stub", "--agent", "claude", "--scope", scope)
            assert_eq(r.returncode, 0, r.stderr)
            recs = json.loads((e.cfg / "hooks-installed.json").read_text())["installs"]
            rec = [x for x in recs if x["scope"] == scope]
            assert_eq([x["file"] for x in rec], [str(path)])
            assert_eq(rec[0]["project"], str(e.proj) if scope == "project" else "")


@test("check_json reports a deeply nested file as invalid instead of raising")
def _():
    with env() as e:
        deep = e.root / "deep.json"
        deep.write_text("[" * 200000)
        data, why = hooks.check_json(deep)
        assert_eq(data, None)
        assert_in("valid JSON", why)


@test("check_json refuses a repeated key in a large object quickly")
def _():
    with env() as e:
        f = e.root / "dup.json"
        f.write_text("{" + ",".join(f'"k{i}": 1' for i in range(50000)) + ', "k7": 2}')
        data, why = hooks.check_json(f)
        assert_eq(data, None)
        assert_in("more than once", why)


@test("a failed restore after a failed read-back names the .obsidian-bak copy")
def _():
    with env() as e:
        original = seed(e.claude_global, FOREIGN_CLAUDE)
        real_write = hooks.write_atomic
        calls = []

        def bad(path, text):
            calls.append(1)
            if len(calls) == 1:
                d = json.loads(text)
                d.pop("model")
                text = json.dumps(d)
                return real_write(path, text)
            raise OSError("disk full")

        ad = hooks.ClaudeAdapter(e.proj)
        args = types.SimpleNamespace(dry_run=False, force=False)
        with mock.patch.object(hooks, "write_atomic", bad), mock.patch.dict(os.environ, e.env()):
            try:
                hooks._apply(ad, e.claude_global, "global", ["memory-guard"], "install", args, [], e.proj)
            except hooks.HooksError as exc:
                assert_in("restore failed", str(exc))
                assert_in("settings.json.obsidian-bak", str(exc))
            else:
                raise AssertionError("no HooksError")
        bak = e.claude_global.with_name("settings.json.obsidian-bak")
        assert_eq(bak.read_text(), original)


@test("the stale-path warning says a missing script blocks and a missing interpreter does not")
def _():
    with env() as e:
        e.hooks("install", "memory-guard", "--agent", "claude")
        text = e.claude_global.read_text().replace(jtext(str(SCRIPT)), "/gone/obsidian.py")
        e.claude_global.write_text(text)
        out = e.hooks("status").stdout
        line = [ln for ln in out.splitlines() if ln.startswith("Warning:") and "memory-guard" in ln][0]
        assert_in("script is missing", line)
        assert_in("interpreter is missing", line)
        assert_in("127", line)


@test("the stale-path warning gives a universal PreToolUse hook the generic text, not the Claude block text")
def _():
    with env() as e:
        e.hooks("install", "memory-guard", "--agent", "universal")
        path = e.home / ".agents" / "hooks.json"
        path.write_text(path.read_text().replace(jtext(str(SCRIPT)), "/gone/obsidian.py"))
        out = e.hooks("status").stdout
        line = [ln for ln in out.splitlines() if ln.startswith("Warning:") and "memory-guard" in ln][0]
        assert_in("it fails at every PreToolUse", line)
        assert_not_in("blocks every Write", line)


@test("the universal _handlers walk skips non-dict items and non-list hooks fields")
def _():
    sys.path.insert(0, str(SCRIPT.parent.parent))
    from scripts import hooks
    good = {"command": "x"}
    entry = {"PreToolUse": ["junk", 3, {"hooks": "no"}, {"hooks": [7, {"command": 5}, good]}, good], "n": 1}
    assert_eq(list(hooks.UniversalAdapter._handlers(entry)), [good, good])
    assert_eq(list(hooks.UniversalAdapter._handlers("junk")), [])


if __name__ == "__main__":
    main()
