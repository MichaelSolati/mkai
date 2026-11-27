"""Non-secret settings for the Obsidian skill, stored as JSON next to the ``.env`` file.

Supported keys (all optional):

* ``url``           Full base URL, e.g. ``https://127.0.0.1:27124``
* ``host``/``port`` Used when ``url`` is not set
* ``cert_sha256``   Pinned SHA-256 fingerprint of Obsidian's TLS certificate
* ``identity_path`` Vault path of the identity note (default ``identity/me.md``)
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

from .auth import config_dir, ensure_config_dir, write_private

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 27124
DEFAULT_IDENTITY_PATH = "identity/me.md"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class SettingsError(OSError):
    """config.json can't be read or written safely. An OSError, so code that catches write failures keeps working."""


def settings_path() -> Path:
    return config_dir() / "config.json"


def load_settings() -> dict:
    path = settings_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):  # ValueError covers bad JSON and bytes that aren't UTF-8
        return {}
    return data if isinstance(data, dict) else {}


def _refuse_corrupt(path: Path) -> None:
    """Raise when *path* holds text that isn't a JSON object: saving would silently replace it."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return
    except UnicodeDecodeError:
        text = None  # not text: treated like invalid JSON below
    except OSError as e:
        raise SettingsError(f"Can't read {path}: {e}") from None
    if text is not None and not text.strip():
        return
    try:
        ok = text is not None and isinstance(json.loads(text), dict)
    except json.JSONDecodeError:
        ok = False
    if not ok:
        raise SettingsError(f"{path} isn't valid JSON, so the skill won't overwrite it. Fix it or delete it, then run this again.")


def save_settings(values: dict) -> None:
    path = settings_path()
    _refuse_corrupt(path)
    merged = {**load_settings(), **values}
    merged = {k: v for k, v in merged.items() if v is not None}
    try:
        ensure_config_dir()
        write_private(path, json.dumps(merged, indent=2) + "\n")
    except OSError as e:
        raise SettingsError(f"Can't write {path}: {e}") from None


def get_api_url(cfg: dict, override: str | None = None) -> str:
    if override:
        return override
    if cfg.get("url"):
        return str(cfg["url"])
    host = cfg.get("host", DEFAULT_HOST)
    port = cfg.get("port", DEFAULT_PORT)
    return f"https://{host}:{port}"


def get_identity_path(cfg: dict) -> str:
    return str(cfg.get("identity_path") or DEFAULT_IDENTITY_PATH)


def split_url(api_url: str) -> tuple[str, str, int]:
    """Return ``(scheme, host, port)`` for *api_url*."""
    u = urlparse(api_url)
    scheme = u.scheme or "https"
    host = u.hostname or DEFAULT_HOST
    port = u.port or (443 if scheme == "https" else 80)
    return scheme, host, port
