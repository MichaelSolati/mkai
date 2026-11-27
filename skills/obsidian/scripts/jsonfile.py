"""jsonfile.py — Read, render, and write JSON settings files without changing anything but what the caller edits.

A file is editable only when a rewrite (2-space indent, non-ASCII kept as characters) would keep every
key, value, and number. Anything else is reported, never rewritten. Leaf module: no imports from this package.

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


class _Unsafe(ValueError):
    """The file parses, but rewriting it would change something other than our entries."""


def _object(pairs: list[tuple[str, object]]) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise _Unsafe(f"it has the key {k!r} more than once, and a rewrite would keep only the last")
        out[k] = v
    return out


def _number(text: str) -> float:
    """A float literal that json.dumps would write differently (1e5 becomes 100000.0) is refused."""
    value = float(text)
    if repr(value) != text:
        raise _Unsafe(f"it holds the number {text}, which a rewrite would write as {value!r}")
    return value


def check_json(path: Path) -> tuple[dict | None, str]:
    """(parsed object, "") or (None, why it can't be edited). {} when the file is missing or blank."""
    if not path.is_file():
        return {}, ""
    try:
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            return {}, ""
        data = json.loads(text, object_pairs_hook=_object, parse_float=_number)
        render(data).encode("utf-8")
    except _Unsafe as e:
        return None, str(e)
    except UnicodeEncodeError:
        return None, "it holds an unpaired surrogate escape, which a rewrite can't save"
    except (OSError, ValueError, RecursionError):
        return None, "it isn't valid JSON"
    return (data, "") if isinstance(data, dict) else (None, "it isn't a JSON object")


def read_json(path: Path) -> dict | None:
    """Parsed object, {} when the file is missing, None when it can't be edited safely."""
    return check_json(path)[0]


def render(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def write_atomic(path: Path, text: str) -> None:
    path = Path(os.path.realpath(path))  # write through a symlink; the link itself stays
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_backup(path: Path, backup: Path, data: bytes) -> None:
    """Exact copy of `path` (passed as bytes) at `backup`, with its mode; private from the first byte.

    Never follows a link and never replaces a file: an existing `backup` (first copy wins) is left alone.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(backup, flags, 0o600)
    except FileExistsError:
        return
    with os.fdopen(fd, "wb") as fh:
        os.chmod(backup, path.stat().st_mode & 0o777)
        fh.write(data)
