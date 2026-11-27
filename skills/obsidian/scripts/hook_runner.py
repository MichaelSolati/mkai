"""hook_runner.py — What the agents execute when an installed hook fires.

``obsidian.py hook run MichaelSolati/mkai:obsidian/<name> --agent claude|universal``
reads the agent's JSON payload on stdin and prints that agent's reply on stdout.

Hooks fail open: an offline vault, a missing key, or any other error exits 0 with
no output, so a hook can never block or break a session.

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shlex
import sys
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from . import session
from .client import ObsidianError, make_client
from .settings import load_settings

NAMESPACE = "MichaelSolati/mkai:obsidian/"
OFFLINE_NOTE = "[Obsidian offline: start Obsidian to enable vault context]"
NO_SESSIONS = "No session files found"

NATIVE_MEMORY = [
    re.compile(r"(^|[/\\])\.(claude|gemini)[/\\](projects[/\\][^/\\]+[/\\])?memory[/\\]", re.I),
]
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit", "write_file", "create_file",
               "update_file", "str_replace_editor", "write_to_file", "replace_file_content"}
SHELL_TOOLS = {"Bash", "run_command", "run_shell_command"}
_TARGET = r"""("[^"]*"|'[^']*'|[^\s|;&]+)"""  # a quoted path may hold spaces
REDIRECT = re.compile(r">>?\s*" + _TARGET)
TEE = re.compile(r"\btee\b(?:\s+-\w+)*\s+" + _TARGET)
SEGMENT = re.compile(r"[|;&\n]+")
REDIRECT_TOKEN = re.compile(r"\d*[<>]")
BARE_REDIRECT = re.compile(r"\d*[<>]+&?")
SED_I = re.compile(r"\bsed\s+-[A-Za-z]*i[^|;&]*?\s([^\s|;&]+)\s*(?:[|;&]|$)")


def _copy_targets(cmd: str) -> list[str]:
    """The destination (last argument) of each cp or mv, ignoring flags and redirects like `2>&1`."""
    out = []
    for seg in SEGMENT.split(cmd):
        try:
            toks = shlex.split(seg)
        except ValueError:
            toks = seg.split()
        for i, t in enumerate(toks):
            if Path(t).name not in ("cp", "mv"):
                continue
            rest, skip = [], False
            for a in toks[i + 1:]:
                if skip:
                    skip = False
                elif REDIRECT_TOKEN.match(a):
                    skip = bool(BARE_REDIRECT.fullmatch(a)) and not a.endswith("&")
                elif not a.startswith("-"):
                    rest.append(a)
            if rest:
                out.append(rest[-1])
            break
    return out


def shell_write_targets(cmd: str) -> list[str]:
    """Paths a shell command writes to: redirects, tee, sed -i, and the last argument of cp and mv.

    Reading a path (cat, cp from it) isn't a write, so it isn't listed. Best effort: see
    references/hooks.md for the forms it doesn't catch.
    """
    out = [m.strip("'\"") for rx in (REDIRECT, TEE, SED_I) for m in rx.findall(cmd)]
    return out + _copy_targets(cmd)


def hook_name(hook_id: str) -> str | None:
    """Return the catalog name from a namespaced hook id, or None if it isn't ours."""
    if not hook_id.startswith(NAMESPACE):
        return None
    return hook_id[len(NAMESPACE):] or None


# ---------------------------------------------------------------------------
# Output dialects
# ---------------------------------------------------------------------------


def _inject(agent: str, event: str, text: str) -> str:
    if agent == "claude":
        return json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}})
    return json.dumps({"injectSteps": [{"systemMessage": text}]})


def _deny(agent: str, reason: str) -> str:
    if agent == "claude":
        return json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }})
    return json.dumps({"decision": "deny", "reason": reason})


# ---------------------------------------------------------------------------
# Hook bodies
# ---------------------------------------------------------------------------


def _capture(fn, *a, **kw) -> str:
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(*a, **kw)
    return buf.getvalue().strip()


def _context(agent: str, payload: dict, heading: str | None = None, api_url: str | None = None) -> str | None:
    cfg = load_settings()
    try:
        client = make_client(SimpleNamespace(api_url=api_url), cfg)
        who = _capture(session.cmd_whoami, client, SimpleNamespace(), cfg=cfg)
        recent = _capture(session.cmd_recent_sessions, client, SimpleNamespace(top=3))
    except ObsidianError as e:
        return OFFLINE_NOTE if e.kind == "offline" else None
    except Exception:
        return None
    parts = [heading] if heading else []
    if who:
        parts.append(who)
    if recent and NO_SESSIONS not in recent:
        parts += ["", "=== RECENT SESSIONS ===", recent]
    return "\n".join(parts) if parts else None


def _session_context(agent: str, payload: dict, api_url: str | None = None) -> str | None:
    text = _context(agent, payload, api_url=api_url)
    return _inject(agent, "SessionStart", text) if text else None


def _compact_context(agent: str, payload: dict, api_url: str | None = None) -> str | None:
    text = _context(agent, payload, "=== CONTEXT RESTORED AFTER COMPACTION ===", api_url)
    return _inject(agent, "SessionStart", text) if text else None


def _workdir(agent: str, payload: dict) -> str:
    if agent == "claude":
        return payload.get("cwd") or ""
    paths = payload.get("workspacePaths") or []
    return paths[0] if paths else ""


def _session_stub(agent: str, payload: dict, api_url: str | None = None) -> str | None:
    if agent != "claude" and not payload.get("fullyIdle", True):
        return None
    cwd = _workdir(agent, payload)
    sid = str(payload.get("session_id") or payload.get("conversationId") or "")
    sid = re.sub(r"[^A-Za-z0-9_-]", "", sid)[:12]
    now = datetime.now()
    if not sid:  # no session id: one note per project per day instead of one per reply
        sid = hashlib.sha1(f"{cwd}\n{now.date().isoformat()}".encode()).hexdigest()[:12]
    stamp = now.strftime("%Y-%m-%d-%H%M%S")
    path = f"_meta/sessions/{stamp}-{sid}.md"
    repo = Path(cwd).name if cwd else "unknown"
    body = "\n".join([
        "---", "type: session", f"date: {now.date().isoformat()}", "spheres: []", "---",
        f"# Session {stamp}", "", "## Focus", f"repo: {repo}", f"cwd: {cwd}", "",
        "## Changes", "", "## Open", "", "",
    ])
    cfg = load_settings()
    client = make_client(SimpleNamespace(api_url=api_url), cfg)
    if _stub_exists(client, sid):
        return None
    client.request("PUT", f"/vault/{path}", body=body, content_type="text/markdown")
    return None


def _stub_exists(client, sid: str) -> bool:
    try:
        res = client.request("GET", "/vault/_meta/sessions/")
    except ObsidianError:
        return False
    names = res.get("files", []) if isinstance(res, dict) else []
    return any(n.endswith(f"-{sid}.md") for n in names)


def _memory_guard(agent: str, payload: dict, api_url: str | None = None) -> str | None:
    if agent == "claude":
        tool, targs = payload.get("tool_name"), payload.get("tool_input") or {}
    else:
        call = payload.get("toolCall") or {}
        tool, targs = call.get("name"), call.get("args") or {}
    if not tool or not isinstance(targs, dict):
        return None
    if tool in WRITE_TOOLS:
        targets = [str(targs.get("file_path") or targs.get("notebook_path") or targs.get("path")
                       or targs.get("TargetFile") or "")]
    elif tool in SHELL_TOOLS:
        targets = shell_write_targets(str(targs.get("command") or targs.get("CommandLine") or ""))
    else:
        return None
    if any(rx.search(t) for t in targets for rx in NATIVE_MEMORY):
        return _deny(
            agent,
            "Native memory is disabled. Use the obsidian skill for persistent memory: "
            "run `obsidian.py brain` to save knowledge or `obsidian.py search` to find it.",
        )
    return None


HOOKS = {
    "session-context": _session_context,
    "compact-context": _compact_context,
    "session-stub": _session_stub,
    "memory-guard": _memory_guard,
}


def read_stdin() -> str:
    """The agent's payload. Undecodable bytes become U+FFFD instead of an error."""
    if sys.stdin is None or sys.stdin.isatty():
        return ""
    return sys.stdin.buffer.read().decode("utf-8", errors="replace")


def run(hook_id: str, agent: str, stdin_text: str | None = None, api_url: str | None = None) -> None:
    """Run one hook. Never raises and never exits non-zero.

    Without ``stdin_text`` the payload is read from stdin, inside the guard.
    ``api_url`` is the CLI's global ``--url``; without it the settings decide.
    """
    try:
        if stdin_text is None:
            stdin_text = read_stdin()
        fn = HOOKS.get(hook_name(hook_id) or "")
        if fn is None:
            return
        try:
            payload = json.loads(stdin_text) if stdin_text.strip() else {}
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        out = fn(agent, payload, api_url)
        if out:
            sys.stdout.write(out + "\n")
    except BaseException:  # fail open, including SystemExit from deep helpers
        return
