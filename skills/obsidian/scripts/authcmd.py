"""authcmd.py — The ``auth`` command group: set, status, clear, trust.

None of these need a working Obsidian connection, and none ever print the key.

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import getpass
import json
import sys

from . import auth
from .settings import get_api_url, load_settings, save_settings


def _print(data: dict) -> None:
    print(json.dumps(data, indent=2))


def _read_key() -> str:
    """Read the key without echo. Never from argv."""
    if sys.stdin.isatty():
        return getpass.getpass(f"Paste your API key ({auth.GET_KEY_HINT}): ")
    # Piped input (e.g. `pbpaste | obsidian.py auth set`) keeps the key out of argv.
    return sys.stdin.readline()


def cmd_auth(args, cfg: dict | None = None) -> None:
    cfg = cfg if cfg is not None else load_settings()
    action = args.auth_action

    if action == "set":
        where = auth.set_key(_read_key(), keychain=args.keychain)
        result = {"saved": True, "location": where, "next": "Run `setup` to verify the connection."}
        if args.keychain and auth.file_has_key():
            result["warning"] = (
                f"The {auth.ENV_FILE} file in {auth.config_dir()} also holds a key and takes priority. "
                "Run `auth clear` first, or edit that file, to use the keychain key."
            )
        _print(result)
        return

    if action == "status":
        _print(auth.status())
        return

    if action == "clear":
        removed = auth.clear_key()
        _print({"cleared": removed, "note": f"{auth.ENV_VAR} in your shell is not touched."})
        return

    if action == "trust":
        if args.reset:
            save_settings({"cert_sha256": None})
            _print({"pinned": None, "note": "The next connection pins Obsidian's current certificate."})
            return
        _print({"pinned": cfg.get("cert_sha256"), "url": get_api_url(cfg)})
        return

    raise SystemExit(f"Unknown auth action: {action}")
