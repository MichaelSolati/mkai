"""session.py — Active note, identity, periodic note, commands, and open operations.

Commands exported (registered in obsidian.py; whoami is called there with the settings):
  active, whoami, periodic, commands, open

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import re
import sys
from datetime import date

from .client import ObsidianClient, ObsidianError
from .settings import get_identity_path
from .paths import normalize_path
from .utils import format_value, print_note

# ---------------------------------------------------------------------------
# cmd_active
# ---------------------------------------------------------------------------


def cmd_active(
    client: ObsidianClient,
    args,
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
    cfg: dict,
) -> None:
    """Print the identity note's frontmatter (default ``identity/me.md``).

    A missing note is not an error: print a hint on stdout and exit 0.
    """
    id_path = get_identity_path(cfg)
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
# cmd_periodic
# ---------------------------------------------------------------------------

def cmd_periodic(
    client: ObsidianClient,
    args,
) -> None:
    """Print a periodic note (daily, weekly, monthly, quarterly, yearly).

    Args consumed
    -------------
    args.period : str  — one of daily|weekly|monthly|quarterly|yearly
    args.date   : str | None  — optional ``YYYY-MM-DD`` date string.
                  When provided the request goes to
                  ``/periodic/{period}/{year}/{month}/{day}/``;
                  otherwise to ``/periodic/{period}/``.

    A 404 prints a hint on stderr and exits 1.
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
            print("Periodic note not found. The /periodic/ endpoint may not be available "
                  "in your plugin version. Try: obsidian commands --exec <periodic-notes-id>",
                  file=sys.stderr)
            raise SystemExit(1)
        raise


# ---------------------------------------------------------------------------
# cmd_commands
# ---------------------------------------------------------------------------


def cmd_commands(
    client: ObsidianClient,
    args,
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
