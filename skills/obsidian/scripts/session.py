"""session.py — Session, periodic, commands, and open operations.

Commands exported (registered in DISPATCH):
  active, recent-sessions, whoami, periodic, commands, open

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import re
import sys
from datetime import date

from .client import ObsidianClient, ObsidianError
from .settings import get_identity_path
from .utils import format_value, normalize_path, print_note

# ---------------------------------------------------------------------------
# cmd_active
# ---------------------------------------------------------------------------


def cmd_active(
    client: ObsidianClient,
    args,
    **_kw,
) -> None:
    """Print the currently active (open) note in Obsidian."""
    note = client.request(
        "GET",
        "/active/",
        accept="application/vnd.olrapi.note+json",
    )
    print_note(note)


# ---------------------------------------------------------------------------
# cmd_whoami
# ---------------------------------------------------------------------------


def cmd_whoami(
    client: ObsidianClient,
    args,
    cfg: dict | None = None,
    **_kw,
) -> None:
    """Print the identity note's frontmatter (default ``identity/me.md``)."""
    id_path = get_identity_path(cfg or {})
    try:
        note = client.request(
            "GET",
            f"/vault/{id_path}",
            accept="application/vnd.olrapi.note+json",
        )
    except ObsidianError as e:
        if e.status == 404:
            print(f'Identity note not found at {id_path}. Run: obsidian init "{id_path}"')
            return
        raise
    fm = note.get("frontmatter", {}) if isinstance(note, dict) else {}
    print(f"Identity: {id_path}")
    for key, val in fm.items():
        print(f"  {key}: {format_value(val)}")


# ---------------------------------------------------------------------------
# cmd_recent_sessions
# ---------------------------------------------------------------------------


_STAMP = re.compile(r"^(\d{4})-?(\d{2})-?(\d{2})-(\d{6})")


def _session_sort_key(path: str) -> str:
    """Sort key that reads ``YYYY-MM-DD-HHMMSS`` and the older ``YYYYMMDD-HHMMSS`` alike."""
    name = path.rsplit("/", 1)[-1]
    m = _STAMP.match(name)
    return "".join(m.groups()) + name[m.end():]


def cmd_recent_sessions(
    client: ObsidianClient,
    args,
    **_kw,
) -> None:
    """Print the N most-recent session files from ``_meta/sessions/``.

    Args consumed
    -------------
    args.top : int  (default 3)
        How many session files to fetch and print.

    Session files are named ``YYYY-MM-DD-HHMMSS.md``; sorting them
    descending by filename gives newest-first ordering. A file without
    that timestamp (a README, say) is not a session and is left out.
    """
    top: int = getattr(args, "top", None) or 3

    try:
        res = client.request("GET", "/vault/_meta/sessions/")
    except ObsidianError as e:
        if e.fatal:
            raise
        if e.status != 404:  # a failed listing is not an empty folder
            print(f"[warn] Could not list _meta/sessions/: {e}", file=sys.stderr)
            return
        print("No session files found in _meta/sessions/.")
        return

    raw_files: list[str] = res.get("files", []) if isinstance(res, dict) else []  # type: ignore[union-attr]

    # Keep only timestamp-named .md files (not a README), build full vault paths, sort desc (newest first)
    session_files = sorted(
        [f"_meta/sessions/{f}" for f in raw_files if f.endswith(".md") and _STAMP.match(f)],
        key=_session_sort_key,
        reverse=True,
    )[:top]

    if not session_files:
        print("No session files found in _meta/sessions/.")
        return

    for path in session_files:
        print(f"\n{'=' * 60}")
        print(f"# {path}")
        print("=" * 60)
        try:
            note = client.request(
                "GET",
                f"/vault/{path}",
                accept="application/vnd.olrapi.note+json",
            )
            print_note(note)
        except ObsidianError as e:
            if e.fatal:
                raise
            print(f"  (Error reading {path}: {e})")


# ---------------------------------------------------------------------------
# cmd_periodic
# ---------------------------------------------------------------------------

def cmd_periodic(
    client: ObsidianClient,
    args,
    **_kw,
) -> None:
    """Print a periodic note (daily, weekly, monthly, quarterly, yearly).

    Args consumed
    -------------
    args.period : str  — one of daily|weekly|monthly|quarterly|yearly
    args.date   : str | None  — optional ``YYYY-MM-DD`` date string.
                  When provided the request goes to
                  ``/periodic/{period}/{year}/{month}/{day}/``;
                  otherwise to ``/periodic/{period}/``.
    """
    period: str = args.period

    raw_date: str | None = getattr(args, "date", None)

    if raw_date:
        try:
            d = date.fromisoformat(raw_date)
        except ValueError:
            raise SystemExit(
                f"Invalid date {raw_date!r} — expected YYYY-MM-DD"
            ) from None
        # Pass unpadded month/day — the API expects raw integers (e.g. 7, not 07)
        url_path = f"/periodic/{period}/{d.year}/{d.month}/{d.day}/"
    else:
        url_path = f"/periodic/{period}/"

    try:
        result = client.request("GET", url_path, accept="application/vnd.olrapi.note+json")
        print_note(result)
    except ObsidianError as e:
        if e.status == 404:
            print(f"Periodic note not found. The /periodic/ endpoint may not be available "
                  f"in your plugin version. Try: obsidian commands --exec <periodic-notes-id>",
                  file=sys.stderr)
            raise SystemExit(1)
        raise


# ---------------------------------------------------------------------------
# cmd_commands
# ---------------------------------------------------------------------------


def cmd_commands(
    client: ObsidianClient,
    args,
    **_kw,
) -> None:
    """List available Obsidian commands, or execute one by ID.

    Args consumed
    -------------
    args.exec_id : str | None
        When set, POST to ``/commands/{id}/`` and print ``Executed: {id}``.
        When absent, GET ``/commands/`` and print each command as
        ``  {id}  {name}``.
    """
    exec_id: str | None = getattr(args, "exec_id", None)

    if exec_id:
        if not re.fullmatch(r"[A-Za-z0-9_.:-]+", exec_id) or ".." in exec_id:
            raise SystemExit(
                f"Invalid command id {exec_id!r}. Ids look like 'editor:toggle-bold'; "
                "run `commands` to list them."
            )
        client.request("POST", f"/commands/{exec_id}/")
        print(f"Executed: {exec_id}")
        return

    result = client.request("GET", "/commands/")
    cmds: list = []
    if isinstance(result, dict):
        cmds = result.get("commands", [])
    elif isinstance(result, list):
        cmds = result

    for c in cmds:
        cmd_id = c.get("id", "") if isinstance(c, dict) else str(c)
        cmd_name = c.get("name", "") if isinstance(c, dict) else ""
        print(f"  {cmd_id}  {cmd_name}")


# ---------------------------------------------------------------------------
# cmd_open
# ---------------------------------------------------------------------------


def cmd_open(
    client: ObsidianClient,
    args,
    **_kw,
) -> None:
    """Open a vault file in the Obsidian UI.

    Args consumed
    -------------
    args.path      : str   — vault-relative path to open
    args.new_leaf  : bool  — when True, open in a new pane/leaf
    """
    path: str = args.path
    new_leaf: bool = getattr(args, "new_leaf", False)

    path = normalize_path(path, "note")

    qs = "?newLeaf=true" if new_leaf else ""
    client.request("POST", f"/open/{path}{qs}")
    print(f"Opened: {path}")
