"""hooks.py — Install, remove, and report the skill's optional agent hooks.

Commands exported (handled before a vault client is built):
  hooks status | install | uninstall

Two adapters: ``claude`` (Claude Code settings.json) and ``universal`` (the shared
``.agents/hooks.json`` format), each at ``global`` and ``project`` scope.

Ownership: the hook command carries the namespaced id
``MichaelSolati/mkai:obsidian/<name>``. Only entries with that id are ever changed
or removed. Foreign entries keep every key and value. The file is rewritten with 2-space
indents and non-ASCII as characters; the ``.obsidian-bak`` copy of the original is exact.

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import copy
import difflib
import json
import os
import re
import shlex
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .auth import AuthError, config_dir, ensure_config_dir, require_key
from .hook_runner import NAMESPACE
from .jsonfile import check_json, read_json, render, write_atomic, write_backup

SCRIPT = Path(__file__).resolve().parent / "obsidian.py"
BACKUP_SUFFIX = ".obsidian-bak"
TIMEOUT = 15  # seconds, for every handler we write
UNIVERSAL_KEY_PREFIX = "mkai-obsidian-"
AGENTS = ("claude", "universal")
AGENT_LABEL = {"claude": "Claude Code", "universal": "Universal"}
SCOPES = ("global", "project")

# name -> description and per-agent (event, matcher). None means the agent has no such event.
CATALOG: dict[str, dict] = {
    "session-context": {
        "desc": "Load your identity and the last 3 session notes when a session starts.",
        "claude": ("SessionStart", "startup|resume|clear"),
        "universal": ("SessionStart", None),
    },
    "compact-context": {
        "desc": "Load the same context again after the conversation is compacted.",
        "claude": ("SessionStart", "compact"),
        "universal": None,
    },
    "session-stub": {
        "desc": "Write a short note in _meta/sessions/ after the first reply of each session.",
        "claude": ("Stop", None),
        "universal": ("Stop", None),
    },
    "memory-guard": {
        "desc": "Block writes to the agent's native memory folders and point to `brain`.",
        "claude": ("PreToolUse", "Write|Edit|MultiEdit|NotebookEdit|Bash"),
        "universal": ("PreToolUse", "*"),
    },
}

_ID_RE = re.compile(r"hook run " + re.escape(NAMESPACE) + r"([a-z-]+)(?:\s|$)")
# "<interpreter> <script>" then the part that carries our id. The prefix may be quoted for sh or
# for Windows, or double-quoted by an earlier version of this skill.
_COMMAND_RE = re.compile(r"^(.*?) (hook run " + re.escape(NAMESPACE) + r"[a-z-]+ --agent \w+)$")


class HooksError(Exception):
    pass


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------


def _quote(path: str) -> str:
    # Always double-quote on Windows: Git Bash treats bare backslashes as escapes, and cmd is fine with quotes.
    return f'"{path}"' if os.name == "nt" else shlex.quote(path)


def hook_command(name: str, agent: str) -> str:
    return f"{_quote(sys.executable)} {_quote(str(SCRIPT))} hook run {NAMESPACE}{name} --agent {agent}"


def our_name(command: object) -> str | None:
    """Return the catalog name if this command is one of ours, else None."""
    if not isinstance(command, str):
        return None
    m = _ID_RE.search(command)
    return m.group(1) if m and m.group(1) in CATALOG else None


def _split(command: str) -> tuple[list[str], str] | None:
    """Return ([interpreter, script], the id part), or None when the command isn't in our shape."""
    m = _COMMAND_RE.match(command)
    if not m:
        return None
    try:
        parts = shlex.split(m.group(1), posix=os.name != "nt")
    except ValueError:
        return None
    parts = [p[1:-1] if len(p) > 1 and p[0] == p[-1] == '"' else p for p in parts]
    return (parts, m.group(2)) if len(parts) == 2 else None


def _normalized(command: str) -> str:
    """Command with the interpreter and script path removed, for comparisons."""
    split = _split(command)
    return split[1] if split else command


def _script_of(command: str) -> str | None:
    split = _split(command)
    return split[0][1] if split else None


def _interpreter_of(command: str) -> str | None:
    split = _split(command)
    return split[0][0] if split else None


def _runnable(interpreter: str) -> bool:
    """True when the interpreter is an executable file, or a bare name found on PATH."""
    found = shutil.which(interpreter)
    if found is None:
        return False
    if os.name == "nt":  # which() before Python 3.12 accepts any file there; Windows runs only PATHEXT extensions
        pathext = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").lower().split(";")
        return os.path.splitext(found)[1].lower() in pathext
    return True


def _handler(name: str, agent: str) -> dict:
    return {"type": "command", "command": hook_command(name, agent), "timeout": TIMEOUT}


# ---------------------------------------------------------------------------
# Adapters
# ---------------------------------------------------------------------------


def project_dir(override: str | None = None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    cwd = Path.cwd().resolve()
    for d in (cwd, *cwd.parents):
        if (d / ".git").exists():
            return d
    return cwd


@dataclass
class Hit:
    """One entry of ours found in a file."""
    command: str
    shape: dict          # the entry with interpreter and script path factored out
    ref: object          # adapter-specific handle for deleting it
    hint: object = None  # adapter-specific position, used to put a replacement in the same place
    in_place: bool = True


def _shape(event: str, matcher, handler: dict) -> dict:
    """What a Claude entry looks like with the interpreter and script path factored out."""
    rest = {k: v for k, v in handler.items() if k != "command"}
    return {"event": event, "matcher": matcher, "handler": rest, "command": _normalized(handler.get("command", ""))}


class Adapter:
    """An agent's hook file format.

    Subclasses say where the file is and how to walk, delete, and add entries. The ownership rules
    (find by id, collapse duplicates, classify, never touch foreign entries) live here once.
    """

    agent = ""

    def __init__(self, proj: Path):
        self.proj = proj

    def files(self, scope: str) -> list[Path]:
        """Files to read; the first is where installs go."""
        raise NotImplementedError

    def config_dir(self, scope: str) -> Path:
        return self.files(scope)[0].parent

    def supports(self, name: str) -> bool:
        return CATALOG[name][self.agent] is not None

    def expected_shape(self, name: str) -> dict:
        raise NotImplementedError

    def find(self, data: dict, name: str) -> list[Hit]:
        """Every entry of ours for this hook, in file order."""
        raise NotImplementedError

    def units(self, data: dict) -> list[list[object]]:
        """The commands of each independently removable unit in the file, ours or not."""
        raise NotImplementedError

    def delete(self, data: dict, hit: Hit) -> None:
        raise NotImplementedError

    def put(self, data: dict, name: str, first: Hit | None) -> None:
        """Write the entry, in `first`'s place when it exists."""
        raise NotImplementedError

    def prune(self, data: dict) -> None:
        """Drop empty containers that removing an entry leaves behind (or that were already there)."""

    def foreign_count(self, data: dict) -> int:
        return sum(1 for cmds in self.units(data) if not any(our_name(c) for c in cmds))

    def remove(self, data: dict, name: str) -> bool:
        found = self.find(data, name)
        for hit in found:
            self.delete(data, hit)
        return bool(found)

    def upsert(self, data: dict, name: str, force: bool) -> str:
        found = self.find(data, name)
        if found and self.classify(data, name) == "modified" and not force:
            return "modified"
        for hit in found[1:]:
            self.delete(data, hit)
        self.put(data, name, found[0] if found else None)
        return "updated" if found else "added"

    def classify(self, data: dict, name: str) -> str:
        found = self.find(data, name)
        if not found:
            return "-"
        first = next((h for h in found if h.in_place), found[0])
        if not first.in_place or first.shape != self.expected_shape(name):
            return "modified"
        script, interpreter = _script_of(first.command), _interpreter_of(first.command)
        ok = script == str(SCRIPT) and Path(script).exists() and _runnable(interpreter)
        return "installed" if ok else "stale path"


class ClaudeAdapter(Adapter):
    agent = "claude"

    def files(self, scope: str) -> list[Path]:
        if scope == "global":
            base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
            return [base / "settings.json"]
        return [self.proj / ".claude" / "settings.local.json", self.proj / ".claude" / "settings.json"]

    def expected_shape(self, name: str) -> dict:
        event, matcher = CATALOG[name]["claude"]
        return _shape(event, matcher, _handler(name, "claude"))

    def _handlers(self, data: dict):
        """Yield (event, groups, group_index, group, handler) for every handler in the file."""
        hooks = data.get("hooks")
        for event, groups in (hooks.items() if isinstance(hooks, dict) else ()):
            for gi, group in enumerate(groups if isinstance(groups, list) else ()):
                handlers = group.get("hooks") if isinstance(group, dict) else None
                for h in handlers if isinstance(handlers, list) else ():
                    yield event, groups, gi, group, h

    def find(self, data: dict, name: str) -> list[Hit]:
        return [Hit(h["command"], _shape(event, group.get("matcher"), h), ref=(groups, group, h),
                    hint=(event, gi))
                for event, groups, gi, group, h in self._handlers(data)
                if isinstance(h, dict) and our_name(h.get("command")) == name]

    def units(self, data: dict) -> list[list[object]]:
        return [[h.get("command") if isinstance(h, dict) else None]
                for _e, _gs, _gi, _g, h in self._handlers(data)]

    def delete(self, data: dict, hit: Hit) -> None:
        groups, group, handler = hit.ref
        group["hooks"] = [h for h in group["hooks"] if h is not handler]
        if not group["hooks"]:
            groups[:] = [g for g in groups if g is not group]
        hooks = data.get("hooks", {})
        event = hit.hint[0]
        if not groups and event in hooks:
            del hooks[event]
        if not hooks:
            data.pop("hooks", None)

    def prune(self, data: dict) -> None:
        hooks = data.get("hooks")
        if isinstance(hooks, dict):
            for event in [e for e, groups in hooks.items() if groups == []]:
                del hooks[event]
            if not hooks:
                data.pop("hooks")

    def put(self, data: dict, name: str, first: Hit | None) -> None:
        event, matcher = CATALOG[name]["claude"]
        if first:
            self.delete(data, first)
        groups = data.setdefault("hooks", {}).setdefault(event, [])
        idx = min(first.hint[1], len(groups)) if first and first.hint[0] == event else len(groups)
        group = {"hooks": [_handler(name, "claude")]}
        groups.insert(idx, {"matcher": matcher, **group} if matcher is not None else group)


class UniversalAdapter(Adapter):
    agent = "universal"

    def files(self, scope: str) -> list[Path]:
        if scope == "global":
            return [Path.home() / ".agents" / "hooks.json"]
        return [self.proj / ".agents" / "hooks.json"]

    @staticmethod
    def key(name: str) -> str:
        return UNIVERSAL_KEY_PREFIX + name

    def _entry(self, name: str) -> dict:
        event, matcher = CATALOG[name]["universal"]
        handler = _handler(name, "universal")
        body = [{"matcher": matcher, "hooks": [handler]}] if event == "PreToolUse" else [handler]
        return {event: body}

    def expected_shape(self, name: str) -> dict:
        return self._shape_of(self._entry(name))

    def _shape_of(self, entry: dict) -> dict:
        canon = copy.deepcopy(entry)
        for h in self._handlers(canon):
            h["command"] = _normalized(h["command"])
        return canon

    @staticmethod
    def _handlers(entry: object):
        """Yield every handler dict that has a string command, skipping hand-edited shapes it can't walk."""
        if not isinstance(entry, dict):
            return
        for items in entry.values():
            for item in items if isinstance(items, list) else ():
                inner = item.get("hooks", [item]) if isinstance(item, dict) else None
                for h in inner if isinstance(inner, list) else ():
                    if isinstance(h, dict) and isinstance(h.get("command"), str):
                        yield h

    def _commands(self, entry: object) -> list[str]:
        return [h["command"] for h in self._handlers(entry)]

    def find(self, data: dict, name: str) -> list[Hit]:
        hits = []
        for key, entry in data.items():
            cmds = [c for c in self._commands(entry) if our_name(c) == name]
            if cmds:
                hits.append(Hit(cmds[0], self._shape_of(entry), ref=key, in_place=(key == self.key(name))))
        return hits

    def units(self, data: dict) -> list[list[object]]:
        return [self._commands(v) for v in data.values()]

    def delete(self, data: dict, hit: Hit) -> None:
        data.pop(hit.ref, None)

    def put(self, data: dict, name: str, first: Hit | None) -> None:
        if first and not first.in_place:  # filed under another key
            self.delete(data, first)
        data[self.key(name)] = self._entry(name)


def adapters(proj: Path) -> dict[str, Adapter]:
    return {"claude": ClaudeAdapter(proj), "universal": UniversalAdapter(proj)}


# ---------------------------------------------------------------------------
# File access
# ---------------------------------------------------------------------------


def _foreign_view(adapter: Adapter, data: dict) -> dict:
    """The file with every entry of ours removed; must not change across a write."""
    view = copy.deepcopy(data)
    for name in CATALOG:
        adapter.remove(view, name)
    adapter.prune(view)  # an empty "hooks" the file already had must not read as a change
    return view


# ---------------------------------------------------------------------------
# Manifest (where we've installed; a hint, never the authority)
# ---------------------------------------------------------------------------


def _manifest_path() -> Path:
    return config_dir() / "hooks-installed.json"


def load_manifest() -> list[dict]:
    try:
        data = json.loads(_manifest_path().read_text(encoding="utf-8"))
        recs = data.get("installs", [])
        return [r for r in recs if isinstance(r, dict)]
    except (OSError, ValueError, AttributeError):
        return []


def save_manifest(recs: list[dict]) -> None:
    try:
        ensure_config_dir()
        write_atomic(_manifest_path(), json.dumps({"installs": recs}, indent=2) + "\n")
    except OSError as e:
        print(f"Warning: could not update {_manifest_path()}: {e}", file=sys.stderr)


def _record(recs: list[dict], agent: str, scope: str, file: Path, proj: Path, name: str, created: bool) -> None:
    key = (agent, scope, str(file), str(proj) if scope == "project" else "", name)
    for r in recs:
        if (r.get("agent"), r.get("scope"), r.get("file"), r.get("project", ""), r.get("hook")) == key:
            return
    recs.append({"agent": agent, "scope": scope, "file": str(file),
                 "project": str(proj) if scope == "project" else "", "hook": name,
                 "created_file": created,
                 "installed": datetime.now(timezone.utc).isoformat(timespec="seconds")})


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------


def _short(p: Path, proj: Path) -> str:
    try:
        return "./" + str(p.relative_to(proj))
    except ValueError:
        pass
    try:
        return "~/" + str(p.relative_to(Path.home()))
    except ValueError:
        return str(p)


def _scope_states(ad: Adapter, scope: str, files: list[dict], legacy: list[str],
                  where: dict[tuple[str, str], list[str]]) -> dict[str, str]:
    """State of every hook for one agent and scope; appends each file read to `files`.

    `where` collects, per (agent, hook), every file that holds an entry of ours.
    """
    states = {n: ("n/a" if not ad.supports(n) else "-") for n in CATALOG}
    for path in ad.files(scope):
        entry = {"agent": ad.agent, "scope": scope, "file": str(path), "exists": path.is_file(),
                 "valid": True, "foreign": 0}
        files.append(entry)
        data = read_json(path)
        if data is None:
            entry["valid"] = False
            for n in CATALOG:
                if ad.supports(n):
                    states[n] = "invalid file"
            continue
        entry["foreign"] = ad.foreign_count(data) if path.is_file() else 0
        for n in CATALOG:
            if ad.supports(n):
                st = ad.classify(data, n)
                if st != "-":  # a later file never hides an install found in an earlier one
                    states[n] = st
                    where.setdefault((ad.agent, n), []).append(str(path))
        if "mkai dispatch" in json.dumps(data):
            legacy.append(str(path))
    return states


def _other_repo_installs(proj: Path, ads: dict[str, Adapter]) -> list[dict]:
    """Installs the manifest knows about in other repos that are still in place."""
    found, seen = [], set()
    for r in load_manifest():
        if r.get("scope") != "project" or r.get("project") == str(proj):
            continue
        if not all(isinstance(r.get(k), str) for k in ("project", "agent", "hook", "file")):
            continue  # a hand-edited or damaged record; the manifest is only a hint
        key = (r["project"], r["agent"], r["hook"])
        if key in seen:
            continue
        seen.add(key)
        ad = ads.get(r["agent"])
        data = read_json(Path(r["file"]))
        if ad and data and ad.find(data, r["hook"]):
            found.append({"project": r["project"], "agent": r["agent"], "hook": r["hook"]})
    return found


def collect_status(proj: Path) -> dict:
    """The data behind `hooks status`; `--json` prints it as is."""
    ads = adapters(proj)
    report: dict = {"project": str(proj), "files": [], "hooks": {}, "other_repos": [], "legacy": [],
                    "duplicates": []}
    where: dict[tuple[str, str], list[str]] = {}
    for name, meta in CATALOG.items():
        report["hooks"][name] = {
            "event": {a: (meta[a][0] if meta[a] else None) for a in AGENTS},
            "states": {},
            "desc": meta["desc"],
        }
    for agent, ad in ads.items():
        for scope in SCOPES:
            states = _scope_states(ad, scope, report["files"], report["legacy"], where)
            for n in CATALOG:
                report["hooks"][n]["states"][f"{agent}:{scope}"] = states[n]
    report["other_repos"] = _other_repo_installs(proj, ads)
    report["duplicates"] = [{"agent": a, "hook": n, "files": sorted(set(fs))}
                            for (a, n), fs in where.items() if len(set(fs)) > 1]
    return report


def _print_stale_warnings(report: dict, cols: list[tuple[str, str]]) -> None:
    for name, h in report["hooks"].items():
        for a, s in cols:
            if h["states"][f"{a}:{s}"] != "stale path":
                continue
            event = h["event"][a]
            if a == "claude" and event == "PreToolUse":
                effect = ("as a PreToolUse hook it blocks every Write, Edit and Bash call when the script is "
                          "missing (Python exits 2, which Claude Code treats as a block), and runs with no "
                          "memory guard when the interpreter is missing (the shell exits 127, a non-blocking error)")
            else:
                effect = f"it fails at every {event}"
            print(f"\nWarning: {name} ({AGENT_LABEL[a]} {s}) points to a script or interpreter that is gone; {effect}. "
                  "Fix: run `obsidian.py hooks install` from the current skill folder, or `hooks uninstall`.")


def print_status(report: dict) -> None:
    proj = Path(report["project"])
    print(f"Project: {proj}   (nearest parent with .git; change with --project-dir)\n")
    by_agent: dict[str, list[dict]] = {}
    for f in report["files"]:
        by_agent.setdefault(f["agent"], []).append(f)
    for agent in AGENTS:
        print(AGENT_LABEL[agent])
        for f in by_agent.get(agent, []):
            if not f["valid"]:
                note = "can't be edited safely (not touched)"
            elif not f["exists"]:
                note = "not found"
            else:
                note = f"{f['foreign']} other hook(s), not managed here"
            print(f"  {f['scope']:<8} {_short(Path(f['file']), proj):<36} {note}")
    cols = [(a, s) for a in AGENTS for s in SCOPES]
    head = ["Hook", "Event"] + [f"{AGENT_LABEL[a]} {s}" for a, s in cols]
    rows = []
    for name, h in report["hooks"].items():
        ev = h["event"]["claude"] or h["event"]["universal"]
        rows.append([name, ev] + [h["states"][f"{a}:{s}"] for a, s in cols])
    widths = [max(len(str(r[i])) for r in [head] + rows) for i in range(len(head))]
    print()
    for r in [head] + rows:
        print("  ".join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip())
    print()
    for name, h in report["hooks"].items():
        print(f"  {name}: {h['desc']}")
    _print_stale_warnings(report, cols)
    for d in report["duplicates"]:
        print(f"\nWarning: {d['hook']} ({AGENT_LABEL[d['agent']]}) is installed in {len(d['files'])} files "
              f"({', '.join(d['files'])}), so it fires {len(d['files'])} times. Remove one copy with "
              f"`obsidian.py hooks uninstall {d['hook']} --agent {d['agent']} --scope global|project`.")
    if report["other_repos"]:
        print("\nAlso installed by this skill in other repos:")
        for o in report["other_repos"]:
            print(f"  {o['project']} ({AGENT_LABEL[o['agent']]} project: {o['hook']})")
    for path in dict.fromkeys(report["legacy"]):
        print(f"\nLegacy mkai hooks found in {path}; remove them by hand.")
    print("\nNext: obsidian.py hooks install <name...|--all> [--agent claude|universal|all] "
          "[--scope global|project] [--dry-run]")
    print("      obsidian.py hooks uninstall <name...|--all> [--agent ...] [--scope global|project|all]")


# ---------------------------------------------------------------------------
# Install / uninstall
# ---------------------------------------------------------------------------


def _pick_names(args) -> list[str]:
    if getattr(args, "all", False):
        return list(CATALOG)
    names = list(args.names or [])
    if not names:
        raise HooksError("Name the hooks to change, or pass --all. Available: " + ", ".join(CATALOG))
    bad = [n for n in names if n not in CATALOG]
    if bad:
        raise HooksError(f"Unknown hook(s): {', '.join(bad)}. Available: {', '.join(CATALOG)}")
    return names


def _pick_agents(args, ads: dict[str, Adapter], scopes: list[str], *, install: bool) -> list[str]:
    want = getattr(args, "agent", "all")
    if want != "all":
        return [want]
    found = [a for a, ad in ads.items() if any(ad.config_dir(s).exists() for s in scopes)]
    if install and not found:
        raise HooksError("No agent config found for this scope. Pass --agent claude or --agent universal.")
    return found if install else list(ads)


def _diff(path: Path, before: str, after: str) -> str:
    return "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                        f"{path} (before)", f"{path} (after)"))


def _edit(ad: Adapter, new: dict, path: Path, names: list[str], mode: str, args) -> list[str]:
    """Install or remove each hook in `new`, in memory. Returns the names that changed."""
    changed: list[str] = []
    for name in names:
        if mode == "uninstall":
            if ad.remove(new, name):
                changed.append(name)
            continue
        if not ad.supports(name):
            print(f"  {name}: not available for {AGENT_LABEL[ad.agent]}; skipped")
            continue
        res = ad.upsert(new, name, getattr(args, "force", False))
        if res == "modified":
            print(f"  {name}: edited by hand in {path}; left as is (use --force to overwrite)")
            continue
        if ad.classify(new, name) != "installed":
            raise HooksError(f"Internal error: {name} did not install cleanly")
        changed.append(name)
    return changed


def _written_correctly(ad: Adapter, path: Path, empty: bool, mode: str, changed: list[str],
                       foreign_before: dict) -> bool:
    """Read the file back: one entry per installed id, none left after uninstall, nothing foreign touched."""
    check = {} if empty else read_json(path)
    if check is None or _foreign_view(ad, check) != foreign_before:
        return False
    if mode == "install":
        return all(len(ad.find(check, n)) == 1 for n in changed)
    return all(not ad.find(check, n) for n in changed)


def _apply(ad: Adapter, path: Path, scope: str, names: list[str], mode: str, args, recs: list[dict],
           proj: Path) -> int:
    """Change one file. Returns the number of hooks that changed, or -1 when the file was skipped."""
    data, why = check_json(path)
    if data is None:
        print(f"Skipped {path}: {why}. Fix it by hand, then run this again.", file=sys.stderr)
        return -1
    before_text = path.read_text(encoding="utf-8") if path.is_file() else ""
    created = not path.is_file()
    foreign_before = _foreign_view(ad, data)
    new = copy.deepcopy(data)
    changed = _edit(ad, new, path, names, mode, args)
    after_text = render(new)
    if not changed:
        return 0
    if mode == "install" and after_text == before_text:
        print(f"  {', '.join(changed)}: already installed in {path}")
        return 0
    empty = mode == "uninstall" and not new and any(
        r.get("file") == str(path) and r.get("created_file") for r in recs)
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if path.is_file() and not empty and os.path.islink(backup):  # writing a backup would follow it
        print(f"Skipped {path}: {backup} is a link. Remove it, then run this again.", file=sys.stderr)
        return -1
    print(f"{'Would change' if args.dry_run else 'Changing'} {path}: "
          f"{mode} {', '.join(changed)}" + (" (file removed: it's empty)" if empty else ""))
    diff = _diff(path, before_text, "" if empty else after_text)
    if args.dry_run:
        print(diff.rstrip())
        return len(changed)
    if path.is_file() and not empty:  # a file we made and are removing needs none
        write_backup(path, backup, path.read_bytes())
    if empty:
        path.unlink()
    else:
        write_atomic(path, after_text)
    if not _written_correctly(ad, path, empty, mode, changed, foreign_before):
        if before_text or not created:
            try:
                write_atomic(path, before_text)
            except OSError as e:
                raise HooksError(f"Verification failed after writing {path}, and the restore failed ({e}). "
                                 f"The original is at {backup}.") from e
        elif path.exists():
            path.unlink()
        raise HooksError(f"Verification failed after writing {path}; restored the original.")
    for name in changed:
        if mode == "install":
            _record(recs, ad.agent, scope, path, proj, name, created)
        else:
            recs[:] = [r for r in recs if not (r.get("file") == str(path) and r.get("hook") == name)]
    return len(changed)


def _targets(ad: Adapter, scope: str, names: list[str], mode: str) -> list[tuple[Path, list[str]]]:
    """The files to change and which hooks go to each.

    Uninstall cleans every file that exists. Install writes the first file, except that a hook
    already installed in another file of the same scope is updated there, so a project never ends
    up with a second copy in settings.json and settings.local.json. Warns about copies elsewhere.
    """
    files = ad.files(scope)
    if mode == "uninstall":
        return [(p, names) for p in files if p.is_file()]

    def holds(p: Path, name: str) -> bool:
        data = read_json(p)
        return bool(data) and bool(ad.find(data, name))

    groups: dict[Path, list[str]] = {}
    for name in names:
        homes = [p for p in files if holds(p, name)]
        target = homes[0] if homes else files[0]
        groups.setdefault(target, []).append(name)
        elsewhere = [p for sc in SCOPES for p in ad.files(sc) if p != target and holds(p, name)]
        if elsewhere:
            print(f"Note: {name} is also installed in {', '.join(map(str, elsewhere))}; "
                  "it will run once per copy. Remove one with `hooks uninstall`.", file=sys.stderr)
    return list(groups.items())


def _change_hooks(args, proj: Path, mode: str) -> int:
    """Install or uninstall across the chosen agents and scopes. Returns how many hooks changed."""
    ads = adapters(proj)
    names = _pick_names(args)
    if mode == "install":
        scopes = [args.scope]
        try:
            require_key()
        except AuthError:
            print("Note: no API key is set yet, so the hooks will stay silent until you run: "
                  "obsidian.py auth set", file=sys.stderr)
    else:
        scopes = list(SCOPES) if args.scope == "all" else [args.scope]
    agents = _pick_agents(args, ads, scopes, install=(mode == "install"))
    recs = load_manifest()
    total = skipped = 0
    try:
        for agent in agents:
            ad = ads[agent]
            for scope in scopes:
                for path, path_names in _targets(ad, scope, names, mode):
                    n = _apply(ad, path, scope, path_names, mode, args, recs, proj)
                    skipped += n < 0
                    total += max(n, 0)
    finally:  # an error in a later file must not leave the earlier files unrecorded
        if not args.dry_run:
            save_manifest(recs)
    if skipped:
        raise HooksError(f"{skipped} file(s) skipped (see above); nothing else was wrong.")
    return total


def cmd_hooks(args, cfg: dict | None = None) -> None:
    """Entry point for ``obsidian.py hooks <action>``."""
    proj = project_dir(getattr(args, "project_dir", None))
    if args.hooks_action == "status":
        report = collect_status(proj)
        if getattr(args, "json", False):
            print(json.dumps(report, indent=2))
        else:
            print_status(report)
        return
    try:
        total = _change_hooks(args, proj, args.hooks_action)
    except (HooksError, OSError) as e:  # OSError: a read-only or unreadable settings file or folder
        print(f"Error: {e}", file=sys.stderr)
        raise SystemExit(1)
    if total == 0:
        print("Nothing to change.")
    elif not args.dry_run:
        print("Done. Restart the agent for the change to take effect. "
              "Check with: obsidian.py hooks status")
