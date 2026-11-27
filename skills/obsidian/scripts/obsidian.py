#!/usr/bin/env python3
"""Obsidian — Zero-dependency CLI for querying your Obsidian vault
via the Local REST API plugin.

Usage:
  obsidian search <query...>                 [--context-length N] [--in FOLDER]
  obsidian context <query...>                [--top N]
  obsidian relate <path>                     [--top N] [--dry-run] [--bidirectional]
  obsidian tags
  obsidian dql <query...>
  obsidian jsonlogic <expression>

  obsidian read <path>                       [--heading X | --frontmatter key | --map]
  obsidian write <path>                      [--content TEXT | --file FILE] [--force]
  obsidian append <path>                     [--content TEXT | --file FILE] [--force]
  obsidian patch <path>                      --target-type TYPE --target NAME
                                             [--content TEXT | --file FILE]
                                             [--operation append|prepend|replace]
                                             [--create-if-missing]
  obsidian delete <path>                     [--dry-run] [--prune]
  obsidian rename <path>                     --to <name>
  obsidian move <path>                       --to <folder> [--prune]
  obsidian list [folder]
  obsidian init <path>                       [--type TYPE] [--title TITLE] [--status STATUS]
                                             [--content TEXT | --file FILE] [--force]
  obsidian meta <path>                       [--set KEY=VALUE...] [--show]
  obsidian toc <path>

  obsidian inject <path>                     --position before|after --heading H
                                             [--content TEXT | --file FILE]
  obsidian section-delete <path>             --heading H
  obsidian section-rename <path>             --from H --to H
  obsidian section-move <path>               --heading H --after H

  obsidian folder-create <path>
  obsidian folder-delete <path>              [--force]
  obsidian folder-rename <path>              --to <name>
  obsidian folder-move <path>                --to <parent>

  obsidian backlinks <path>
  obsidian add-link <path>                   --to <target> [--bidirectional]
  obsidian refresh-links <path>              [--top N] [--bidirectional] [--dry-run]

  obsidian brain <type>                      --scope SCOPE [--title TITLE]
                                             [--content TEXT | --file FILE] [--tags t1,t2]

  obsidian active
  obsidian whoami
  obsidian recent-sessions                   [--top N]
  obsidian periodic <period>                 [--date YYYY-MM-DD]
  obsidian commands                          [--exec ID]
  obsidian open <path>                       [--new-leaf]

  obsidian vault-status
  obsidian link-health                       [--top N]
  obsidian index-update                      [--dry-run]
  obsidian setup

  obsidian auth set [--keychain]             Save the API key (prompts; never an argument)
  obsidian auth status | clear
  obsidian auth trust [--reset]              Show or reset the pinned TLS certificate

  obsidian hooks status                      [--json] [--project-dir DIR]
  obsidian hooks install <name...|--all>     [--agent claude|universal|all] [--scope global|project]
                                             [--project-dir DIR] [--dry-run] [--force]
  obsidian hooks uninstall <name...|--all>   [--agent ...] [--scope global|project|all]
                                             [--project-dir DIR] [--dry-run]

Configuration:
  The API key and settings live in the config folder, outside the skill folder
  (~/.config/obsidian-skill/ by default; override with OBSIDIAN_CONFIG_DIR).
  Run `obsidian auth set` to store the key, then `obsidian setup` to verify.
"""

from __future__ import annotations

import argparse
import errno
import inspect
import json
import os
import re
import sys
from argparse import ArgumentParser, RawDescriptionHelpFormatter

if __name__ == "__main__" and __package__ is None:
    _scripts_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.dirname(_scripts_dir))
    __package__ = "scripts"

from .auth import AuthError, config_dir
from .authcmd import cmd_auth
from .client import (
    VALID_STATUSES,
    VALID_TYPES,
    ObsidianError,
    make_client,
)
from .settings import SettingsError, load_settings
from .utils import add_content_args
from . import brain, files, folders, health, hook_runner, hooks, index_manager, links, search, sections, session


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------


def _positive_int(text: str) -> int:
    """argparse type for counts such as --top: a whole number, 1 or more."""
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {text!r}") from None
    if n < 1:
        raise argparse.ArgumentTypeError(f"must be 1 or more, got {n}")
    return n


def _err(msg: str) -> None:
    print(json.dumps({"error": msg}), file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


# argparse echoes the offending token. A key typed in the wrong place (`auth set <KEY>`) would land
# in a terminal log or an agent transcript, so these patterns drop the token and keep the rest.
_ECHOED = (
    (re.compile(r"^unrecognized arguments:.*$", re.DOTALL), "unrecognized arguments"),
    (re.compile(r"invalid choice: .*? \(choose from"), "invalid choice (choose from"),
    (re.compile(r"(invalid \S+ value|ambiguous option): .*$", re.DOTALL), r"\1"),
)


class _QuietParser(ArgumentParser):
    """An ArgumentParser whose usage errors never repeat what the user typed. Exit code stays 2."""

    def error(self, message: str):
        for pattern, repl in _ECHOED:
            message = pattern.sub(repl, message)
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n")


def _build_parser() -> ArgumentParser:
    p = _QuietParser(
        prog="obsidian",
        description=__doc__,
        formatter_class=RawDescriptionHelpFormatter,
    )
    p.add_argument("--url", dest="api_url", default=None, help="Base URL (overrides config.json)")

    sub = p.add_subparsers(dest="command", parser_class=_QuietParser)

    # --- Search ---
    s = sub.add_parser("search", help="Full-text search")
    s.add_argument("query", nargs="+")
    s.add_argument("--context-length", type=int, default=100)
    s.add_argument("--in", dest="in_folder", help="Limit to folder prefix")

    s = sub.add_parser("context", help="Search + auto-read top N results")
    s.add_argument("query", nargs="+")
    s.add_argument("--top", type=_positive_int, default=3)

    s = sub.add_parser("relate", help="Find related notes and write them to the related: field")
    s.add_argument("path")
    s.add_argument("--top", type=_positive_int, default=10)
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--bidirectional", action="store_true")

    sub.add_parser("tags", help="List all vault tags with counts")

    s = sub.add_parser("dql", help="Run a Dataview DQL query")
    s.add_argument("query", nargs="+")

    s = sub.add_parser("jsonlogic", help="Run a JsonLogic filter")
    s.add_argument("expression")

    # --- Notes ---
    s = sub.add_parser("read", help="Read a note")
    s.add_argument("path")
    s.add_argument("--heading")
    s.add_argument("--frontmatter")
    s.add_argument("--map", action="store_true")

    s = sub.add_parser("write", help="Create a note, or replace one at the exact path you give")
    s.add_argument("path")
    add_content_args(s)
    s.add_argument("--force", action="store_true", help="Overwrite an existing note at the slugified path")

    s = sub.add_parser("append", help="Append to a note")
    s.add_argument("path")
    add_content_args(s)
    s.add_argument("--force", action="store_true", help="Overwrite even if the slugified path already exists")

    s = sub.add_parser("patch", help="Targeted insert/replace within a note")
    s.add_argument("path")
    add_content_args(s)
    s.add_argument("--target-type", required=True, choices=["heading", "block", "frontmatter"])
    s.add_argument("--target", required=True)
    s.add_argument("--operation", choices=["append", "prepend", "replace"], default="replace")
    s.add_argument("--create-if-missing", action="store_true")

    s = sub.add_parser("delete", help="Delete a note")
    s.add_argument("path")
    s.add_argument("--dry-run", action="store_true", help="List backlinks and show what would be deleted")
    s.add_argument("--prune", action="store_true", help="Also remove the folder if only an untouched index is left")

    s = sub.add_parser("rename", help="Rename a note within its folder (new name is slugified; links are fixed)")
    s.add_argument("path")
    s.add_argument("--to", required=True, help="New filename (no path)")

    s = sub.add_parser("move", help="Move a note to a different folder (new folders are slugified; links are fixed)")
    s.add_argument("path")
    s.add_argument("--to", required=True, help="Destination folder path")
    s.add_argument("--prune", action="store_true", help="Also remove the source folder if only an untouched index is left")

    s = sub.add_parser("list", help="List files in a folder")
    s.add_argument("folder", nargs="?")

    s = sub.add_parser("init", help="Create a note with standard frontmatter (refuses to replace an existing note)")
    s.add_argument("path")
    s.add_argument("--type", dest="note_type", choices=sorted(VALID_TYPES), default="note")
    s.add_argument("--title")
    s.add_argument("--status", choices=sorted(VALID_STATUSES), default="draft")
    add_content_args(s)
    s.add_argument("--force", action="store_true", help="Append to an existing note at the slugified path")

    s = sub.add_parser("meta", help="Inspect or update note frontmatter")
    s.add_argument("path")
    s.add_argument("--set", nargs="+", metavar="KEY=VALUE")
    s.add_argument("--show", action="store_true")

    s = sub.add_parser("toc", help="Print heading outline")
    s.add_argument("path")

    # --- Sections ---
    s = sub.add_parser("inject", help="Insert content before/after a heading section")
    s.add_argument("path")
    add_content_args(s)
    s.add_argument("--position", required=True, choices=["before", "after"])
    s.add_argument("--heading", required=True)

    s = sub.add_parser("section-delete", help="Delete a heading and its content")
    s.add_argument("path")
    s.add_argument("--heading", required=True)

    s = sub.add_parser("section-rename", help="Rename a heading")
    s.add_argument("path")
    s.add_argument("--from", dest="from_heading", required=True)
    s.add_argument("--to", dest="to_heading", required=True)

    s = sub.add_parser("section-move", help="Move a section after another heading")
    s.add_argument("path")
    s.add_argument("--heading", required=True)
    s.add_argument("--after", required=True)

    # --- Folders ---
    s = sub.add_parser("folder-create", help="Create a folder with an index stub (new name is slugified)")
    s.add_argument("path")

    s = sub.add_parser("folder-delete", help="Delete a folder")
    s.add_argument("path")
    s.add_argument("--force", action="store_true")

    s = sub.add_parser("folder-rename", help="Rename a folder in place (new name is slugified; links are fixed)")
    s.add_argument("path")
    s.add_argument("--to", required=True)

    s = sub.add_parser("folder-move", help="Move a folder under a new parent (new folders are slugified; links are fixed)")
    s.add_argument("path")
    s.add_argument("--to", required=True)

    # --- Links ---
    s = sub.add_parser("backlinks", help="List notes that link to this note")
    s.add_argument("path")

    s = sub.add_parser("add-link", help="Add a wikilink to a note's related field")
    s.add_argument("path")
    s.add_argument("--to", required=True)
    s.add_argument("--bidirectional", action="store_true")

    s = sub.add_parser("refresh-links", help="Recompute related wikilinks from vault context")
    s.add_argument("path")
    s.add_argument("--top", type=_positive_int, default=5)
    s.add_argument("--bidirectional", action="store_true")
    s.add_argument("--dry-run", action="store_true")

    # --- Brain ---
    s = sub.add_parser("brain", help="Capture a scoped knowledge note")
    s.add_argument("type", choices=["decision", "pattern", "mistake", "question", "learning"])
    s.add_argument("--scope", required=True)
    s.add_argument("--title")
    s.add_argument("--tags")
    add_content_args(s)

    # --- Session ---
    sub.add_parser("active", help="Read the currently focused note in Obsidian")
    sub.add_parser("whoami", help="Print the identity note's frontmatter")

    s = sub.add_parser("recent-sessions", help="Print the most recent session notes")
    s.add_argument("--top", type=_positive_int, default=3)

    s = sub.add_parser("periodic", help="Read a periodic note (daily/weekly/...)")
    s.add_argument("period", choices=["daily", "weekly", "monthly", "quarterly", "yearly"])
    s.add_argument("--date", help="YYYY-MM-DD (default: today)")

    s = sub.add_parser("commands", help="List or execute Obsidian commands")
    s.add_argument("--exec", dest="exec_id")

    s = sub.add_parser("open", help="Open a note in the Obsidian UI")
    s.add_argument("path")
    s.add_argument("--new-leaf", action="store_true")

    # --- Vault / maintenance ---
    sub.add_parser("vault-status", help="Print vault folder breakdown")

    s = sub.add_parser("link-health", help="Find orphaned notes and broken wikilinks")
    s.add_argument("--top", type=_positive_int, default=10)

    s = sub.add_parser("index-update", help="Rebuild _meta/index.md vault map")
    s.add_argument("--dry-run", action="store_true")

    sub.add_parser("setup", help="Check credentials, TLS pin, and Obsidian connectivity")

    # --- Hooks ---
    h = sub.add_parser("hooks", help="Show, install, or remove the optional agent hooks")
    hsub = h.add_subparsers(dest="hooks_action", required=True, parser_class=_QuietParser)
    s = hsub.add_parser("status", help="Show which hooks are installed, globally and for this project")
    s.add_argument("--json", action="store_true")
    s.add_argument("--project-dir")
    for action in ("install", "uninstall"):
        s = hsub.add_parser(action, help=f"{action.capitalize()} hooks")
        s.add_argument("names", nargs="*", help="Hook names (see `hooks status`)")
        s.add_argument("--all", action="store_true")
        s.add_argument("--agent", choices=["claude", "universal", "all"], default="all")
        s.add_argument("--scope", choices=["global", "project"] + (["all"] if action == "uninstall" else []),
                       default="global" if action == "install" else "all")
        s.add_argument("--project-dir")
        s.add_argument("--dry-run", action="store_true")
        if action == "install":
            s.add_argument("--force", action="store_true", help="Overwrite a hook edited by hand")

    # Run by the agents themselves; not for people.
    r = sub.add_parser("hook", help=argparse.SUPPRESS)
    rsub = r.add_subparsers(dest="hook_action", required=True, parser_class=_QuietParser)
    s = rsub.add_parser("run")
    s.add_argument("hook_id")
    s.add_argument("--agent", choices=["claude", "universal"], required=True)

    # --- Credentials ---
    a = sub.add_parser("auth", help="Manage the API key and pinned certificate")
    asub = a.add_subparsers(dest="auth_action", required=True, parser_class=_QuietParser)
    s = asub.add_parser("set", help="Save the API key (prompts without echo)")
    s.add_argument("--keychain", action="store_true", help="Use the OS keychain instead of a file")
    asub.add_parser("status", help="Show where the key comes from (never the key)")
    asub.add_parser("clear", help="Remove stored credentials")
    s = asub.add_parser("trust", help="Show or reset the pinned TLS certificate")
    s.add_argument("--reset", action="store_true")

    # `hook` is run by the agents, so keep it out of the {...} list in --help.
    sub.metavar = "{" + ",".join(c for c in sub.choices if c != "hook") + "}"
    return p


# ---------------------------------------------------------------------------
# DISPATCH
# ---------------------------------------------------------------------------

# main() handles setup, auth, hooks and hook itself, before it looks here.
DISPATCH: dict[str, object] = {
    # search
    "search":          search.cmd_search,
    "context":         search.cmd_context,
    "relate":          search.cmd_relate,
    "tags":            search.cmd_tags,
    "dql":             search.cmd_dql,
    "jsonlogic":       search.cmd_jsonlogic,
    # notes
    "read":            files.cmd_read,
    "write":           files.cmd_write,
    "append":          files.cmd_append,
    "patch":           files.cmd_patch,
    "delete":          files.cmd_delete,
    "rename":          files.cmd_rename,
    "move":            files.cmd_move,
    "list":            files.cmd_list,
    "init":            files.cmd_init,
    "meta":            files.cmd_meta,
    "toc":             files.cmd_toc,
    # sections
    "inject":          sections.cmd_inject,
    "section-delete":  sections.cmd_section_delete,
    "section-rename":  sections.cmd_section_rename,
    "section-move":    sections.cmd_section_move,
    # folders
    "folder-create":   folders.cmd_folder_create,
    "folder-delete":   folders.cmd_folder_delete,
    "folder-rename":   folders.cmd_folder_rename,
    "folder-move":     folders.cmd_folder_move,
    # links
    "backlinks":       links.cmd_backlinks,
    "add-link":        links.cmd_add_link,
    "refresh-links":   links.cmd_refresh_links,
    # brain
    "brain":           brain.cmd_brain,
    # session
    "active":          session.cmd_active,
    "whoami":          session.cmd_whoami,
    "recent-sessions": session.cmd_recent_sessions,
    "periodic":        session.cmd_periodic,
    "commands":        session.cmd_commands,
    "open":            session.cmd_open,
    # vault
    "vault-status":    health.cmd_vault_status,
    "link-health":     health.cmd_link_health,
    "index-update":    index_manager.cmd_index_update,
}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def _fail_auth(e: AuthError) -> None:
    """Print a structured, actionable credential error and exit 4."""
    print(json.dumps({"error": e.code, "message": e.message, "fix": e.fix}, indent=2), file=sys.stderr)
    raise SystemExit(4)


def _call(fn, client, args, cfg: dict) -> None:
    """Run a command, passing `cfg` only to the ones that take it."""
    params = inspect.signature(fn).parameters
    takes_cfg = "cfg" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    fn(client, args, **({"cfg": cfg} if takes_cfg else {}))


def _fail_obsidian(e: ObsidianError) -> None:
    """Map a client error to its exit code: 3 offline, 5 TLS pin, 4 key rejected, else 1."""
    if e.kind in ("offline", "tls"):
        print(e.message, file=sys.stderr)
        raise SystemExit(3 if e.kind == "offline" else 5)
    if e.kind == "auth":
        _fail_auth(AuthError("api_key_rejected", e.message, [
            "Check the key in Obsidian > Settings > Community plugins > Local REST API.",
            "Then run this yourself to save it: obsidian.py auth set",
        ]))
    _err(e.message)


_KEY_FLAGS = ("--key", "--api-key", "--apikey")


def _reject_key_flags(argv: list[str]) -> None:
    """Refuse key flags before argparse sees them, so a typo can't echo the key back."""
    if any(a == f or a.startswith(f + "=") for a in argv for f in _KEY_FLAGS):
        print(
            json.dumps({
                "error": "key_flag_removed",
                "message": "The API key can't be passed as an argument; it would leak into shell history and logs.",
                "fix": ["Run: obsidian.py auth set"],
            }, indent=2),
            file=sys.stderr,
        )
        raise SystemExit(2)


def _closed_pipe(e: OSError) -> bool:
    """True when `obsidian ... | head` closed our stdout. Windows reports that as EINVAL, not EPIPE."""
    return isinstance(e, BrokenPipeError) or (os.name == "nt" and e.errno == errno.EINVAL)


def main() -> None:
    code = 0
    try:
        try:
            _main()
        except SystemExit as e:  # flush below too, so an exit after output can't fail at interpreter exit
            code = e.code
        sys.stdout.flush()  # buffered output hits a closed pipe here, not at interpreter exit
    except OSError as e:
        if not _closed_pipe(e):
            raise
        # `obsidian ... | head` closed the pipe. Point stdout at devnull so the flush at exit stays quiet.
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass
    sys.exit(code)


def _configure_output() -> None:
    """A console that can't encode a note prints "?", not a traceback.

    A Windows pipe defaults to the ANSI code page, which would turn a note name in another script
    into "?", and agents read our output as UTF-8. Use UTF-8 there, unless PYTHONIOENCODING says otherwise.
    """
    options: dict = {"errors": "replace"}
    if os.name == "nt" and "PYTHONIOENCODING" not in os.environ:
        options["encoding"] = "utf-8"
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(**options)


def _main() -> None:
    _configure_output()
    _reject_key_flags(sys.argv[1:])
    parser = _build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        raise SystemExit(0)

    if args.command == "hook":
        # Run by the agents: must never fail, so it reads stdin and loads settings inside its own guard.
        hook_runner.run(args.hook_id, args.agent, api_url=args.api_url)
        return

    cfg = load_settings()

    try:
        # These run without a working client.
        if args.command == "auth":
            try:
                cmd_auth(args, cfg)
            except OSError as e:
                if _closed_pipe(e):
                    raise  # `auth status | head`: main() ends the run quietly, it isn't a config folder problem
                _err(f"Can't use the config folder {config_dir()}: {e}")
            return
        if args.command == "hooks":
            hooks.cmd_hooks(args, cfg)
            return
        if args.command == "setup":
            _call(health.cmd_setup, None, args, cfg)
            return

        client = make_client(args, cfg)
        _call(DISPATCH[args.command], client, args, cfg)
    except AuthError as e:
        _fail_auth(e)
    except ObsidianError as e:
        _fail_obsidian(e)
    except SettingsError as e:
        _err(str(e))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
