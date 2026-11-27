"""health.py — Vault health diagnostics and setup verification.

Commands exported (registered in DISPATCH):
  vault-status, link-health, setup

(index-update is in index_manager.py)

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import posixpath
import re
import sys
import urllib.parse
from pathlib import Path

from . import auth
from .client import ObsidianClient, ObsidianError, ensure_pin, make_client, validate_url
from .links import MDLINK_RE, WIKILINK_RE, outside_code_spans
from .paths import split_extension
from .settings import get_api_url, settings_path
from .utils import iter_fenced, list_all_notes, read_raw, strip_md


# ---------------------------------------------------------------------------
# cmd_vault_status
# ---------------------------------------------------------------------------


def cmd_vault_status(client, args, **_kw):
    all_notes = list_all_notes(client)

    # Count by top-level sphere (first path segment)
    counts: dict[str, int] = {}
    for path in all_notes:
        sphere = path.split("/")[0] if "/" in path else "(root)"
        counts[sphere] = counts.get(sphere, 0) + 1

    total = len(all_notes)
    print(f"Vault: {total} notes")
    for sphere, count in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"  {sphere:<20} {count}")


# ---------------------------------------------------------------------------
# cmd_link_health
# ---------------------------------------------------------------------------

_EXTERNAL_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)  # https:, mailto:, ...


def _link_targets(raw: str, note_path: str) -> list[tuple[str, bool]]:
    """Return ``(target, is_markdown)`` for each link in *raw* outside code.

    Uses the same link patterns as ``links.py``, so escaped pipes, headings, aliases and
    Markdown links read the same here as when a note moves.
    """
    found: list[tuple[str, bool]] = []
    for _i, line, in_code in iter_fenced(raw.splitlines()):
        if in_code:
            continue
        for piece in outside_code_spans(line)[::2]:
            found += [(m.group(2).strip(), False) for m in WIKILINK_RE.finditer(piece)]
            for m in MDLINK_RE.finditer(piece):
                target = m.group(2)
                target = target[1:-1] if target.startswith("<") else target
                target = urllib.parse.unquote(target)
                if target and not _EXTERNAL_RE.match(target):
                    found.append((target, True))
    return found


def cmd_link_health(
    client: ObsidianClient,
    args,
    **_kw,
) -> None:
    """Crawl all vault notes and report broken links and orphaned notes.

    - For each note: extract ``[[link]]`` patterns, drop any ``#heading`` or
      ``^block`` part, and check whether the target exists in the vault (by
      full path, full path + ``.md``, or file name, ignoring case). Markdown
      links to notes count as backlinks but are never reported as broken.
    - Embeds of non-note files such as ``![[image.png]]`` are skipped.
    - Orphans: notes that have no backlinks AND are not under ``_meta/`` or
      ``templates/``.
    - Caps output at ``--top N`` entries per section (default 10).

    Output format:
        Broken links: 3
          notes/foo.md: [[missing-note]]
        Orphaned notes: 5 (no backlinks)
          notes/old-note.md
    """
    top: int = getattr(args, "top", None) or 10

    all_notes = list_all_notes(client)
    # Obsidian matches links case-insensitively
    by_path: dict[str, str] = {}
    by_stem: dict[str, str] = {}
    for p in all_notes:
        by_path.setdefault(p.lower(), p)
        by_stem.setdefault(Path(strip_md(p)).name.lower(), p)

    # Track incoming backlinks for each note
    backward: dict[str, list[str]] = {p: [] for p in all_notes}
    # Collect broken (unresolved) links
    broken: list[tuple[str, str]] = []  # (file, raw_link_target)

    unreadable: list[str] = []
    for note_path in all_notes:
        raw = read_raw(client, note_path)
        if raw is None:
            unreadable.append(note_path)
        if not raw:
            continue

        for target_raw, is_md in _link_targets(raw, note_path):
            if not is_md:
                target_raw = re.split(r"[#^]", target_raw, maxsplit=1)[0].strip()
            if not target_raw:
                continue
            ext = split_extension(target_raw)[1].lower()
            if ext and ext != ".md":
                continue

            # Resolve: exact path, with .md, relative to this note (Markdown links), or by name
            key = target_raw.lower()
            candidates = [key, key + ".md"]
            if is_md:
                rel = posixpath.normpath(posixpath.join(posixpath.dirname(note_path), target_raw)).lower()
                candidates += [rel, rel + ".md"]
            resolved = next((by_path[c] for c in candidates if c in by_path), None)
            if resolved is None and not is_md:
                resolved = by_stem.get(Path(strip_md(target_raw)).name.lower())

            if resolved:
                if note_path not in backward[resolved]:
                    backward[resolved].append(note_path)
            elif not is_md:
                broken.append((note_path, target_raw))

    # Orphans: no backlinks, not in meta/template folders
    orphans: list[str] = [
        p for p in all_notes
        if not backward.get(p)
        and not p.startswith("_meta/")
        and not p.startswith("templates/")
    ]

    # Print broken links section
    print(f"Broken links: {len(broken)}")
    for note_path, link_target in broken[:top]:
        print(f"  {note_path}: [[{link_target}]]")
    if len(broken) > top:
        print(f"  ... and {len(broken) - top} more")

    # Print orphans section
    print(f"Orphaned notes: {len(orphans)} (no backlinks)")
    for p in orphans[:top]:
        print(f"  {p}")
    if len(orphans) > top:
        print(f"  ... and {len(orphans) - top} more")

    if unreadable:
        print(f"[obsidian] could not read {len(unreadable)} note(s), so orphans may be wrong: " + ", ".join(unreadable), file=sys.stderr)


# ---------------------------------------------------------------------------
# cmd_setup
# ---------------------------------------------------------------------------


def cmd_setup(
    client_or_none,  # unused; setup builds its own client step by step
    args,
    cfg: dict | None = None,
    **_kw,
) -> None:
    """Verify credentials, TLS pin, and connectivity, one step at a time.

    Prints ``[OK]`` or ``[!!]`` for each item with the exact fix for anything
    that fails. Exits 1 when any item fails, except offline (3),
    a changed certificate (5) and a rejected key (4), which main() maps.
    """
    cfg = cfg if cfg is not None else {}
    issues: list[str] = []
    fatal: ObsidianError | None = None  # re-raised after the report so main() picks the exit code

    # 1. API key
    try:
        found = auth.resolve_key()
    except auth.AuthError as e:
        found = None
        print(f"[!!] {e.message}")
        issues.extend(e.fix)
    else:
        if found:
            print(f"[OK] API key found ({found[1]}, {auth.mask(found[0])})")
        else:
            err = auth.no_key_error()
            print(f"[!!] {err.message}")
            issues.extend(err.fix)

    # 2. URL and TLS pin
    api_url = get_api_url(cfg, getattr(args, "api_url", None))
    try:
        scheme, host, port = validate_url(api_url)
        url_error = None
    except ObsidianError as e:
        scheme, host, port = "", "", 0
        url_error = e.message
    pinned = False
    if url_error:
        issues.append(url_error)  # the summary below shows the message
    elif scheme == "https":
        try:
            fp = ensure_pin(host, port, cfg)
            print(f"[OK] TLS certificate pinned (sha256:{fp[:16]}…)")
            pinned = True
        except ObsidianError as e:
            print(f"[!!] Cannot reach Obsidian at {api_url}")
            issues.append(_offline_hint(e.message))
            fatal = e if e.kind == "offline" else None
    else:
        print(f"[OK] Using plain HTTP at {api_url} (loopback only; HTTPS on port 27124 is recommended)")

    # 3. Authenticated request
    if found and (pinned or scheme == "http"):
        try:
            client = make_client(args, cfg)
            client.request("GET", "/", timeout=5)
            print(f"[OK] Obsidian accepted the key at {api_url}")
        except ObsidianError as e:
            if e.kind == "auth":
                print("[!!] Obsidian rejected the API key")
                issues.append(e.message)
                fatal = e
            elif e.kind == "tls":
                print("[!!] Certificate does not match the pinned fingerprint")
                issues.append(e.message)
                fatal = e
            else:
                print(f"[!!] Cannot reach Obsidian at {api_url}")
                issues.append(_offline_hint(e.message))
                fatal = e if e.kind == "offline" else None

    print(f"\nConfig folder: {settings_path().parent}")
    if issues:
        print("\nSetup incomplete. Fix the [!!] items above:")
        for issue in issues:
            print(f"\n  - {issue}")
        if fatal:
            raise fatal  # main() turns this into exit 3, 4 or 5
        raise SystemExit(1)
    print("\nSetup complete")


def _offline_hint(detail: str) -> str:
    return (
        f"{detail}\n"
        "  1. Open Obsidian.\n"
        "  2. Settings → Community plugins → Local REST API → Enable.\n"
        "  3. Keep the encrypted server (port 27124) enabled."
    )
