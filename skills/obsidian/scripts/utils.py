"""Obsidian skill — shared utilities.

Path normalization, frontmatter stripping, skill-ignore,
and the print_note helper.  Stdlib only, Python 3.10+.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
import uuid
from pathlib import Path

from .client import ObsidianError
from .paths import notice
from .paths import split_extension

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_SKILL_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Path normalization
# ---------------------------------------------------------------------------


def normalize_path(
    path: str,
    kind: str = "note",
    *,
    notify: bool = True,
) -> str:
    """Make a vault-relative path safe to embed in a REST URL.

    This never changes names, so it is right for paths that already exist. To
    create a new path, call it first and then ``paths.resolve_new_path``.

    Parameters
    ----------
    path:
        Raw vault path supplied by the caller.
    kind:
        ``"note"`` — strips trailing ``/``, appends ``.md`` if no extension.
        ``"folder"`` — ensures a trailing ``/``.
        Any other value — returned as-is after common checks.
    notify:
        Print a stderr notice for each change. A caller that reports the whole change
        itself (``files._creation_path``) turns this off.

    Raises
    ------
    SystemExit
        On empty paths, ``?``/``#`` characters, or ``..`` traversal segments.
    """
    original = path
    path = path.strip()
    _warn_normalized = notice if notify else (lambda *_: None)

    if not path:
        raise SystemExit("Path must not be empty")

    # Block URL-breaking and traversal characters
    if any(c in path for c in ("?", "#")):
        raise SystemExit(
            f"Path contains URL-breaking characters (?, #): {path!r}\n"
            "Use percent-encoding or rename the file."
        )
    if "\\" in path:
        path = path.replace("\\", "/")
        _warn_normalized(original, path, "backslash read as '/'")
    for seg in path.split("/"):
        if seg == "..":
            raise SystemExit(f"Path traversal not allowed: {path!r}")

    # Strip leading slash
    if path.startswith("/"):
        path = path.lstrip("/")
        _warn_normalized(original, path, "leading '/' stripped")

    if not path:
        raise SystemExit("Path resolves to empty after stripping leading '/'")

    # Drop '.' and empty segments ('docs/./c.md', 'docs//c.md'); keep a trailing '/'
    parts = [seg for seg in path.split("/") if seg not in ("", ".")]
    if not parts:
        raise SystemExit(f"Path resolves to empty: {original.strip()!r}")
    collapsed = "/".join(parts) + ("/" if path.endswith("/") else "")
    if collapsed != path:
        path = collapsed
        _warn_normalized(original, path, "'.' and empty segments removed")

    if kind == "note":
        if path.endswith("/"):
            path = path.rstrip("/")
            _warn_normalized(original, path, "trailing '/' stripped — interpreting as a note path")
        if not split_extension(Path(path).name)[1]:
            path = path + ".md"
            _warn_normalized(original, path, "'.md' extension added")
    elif kind == "folder":
        if not path.endswith("/"):
            path = path + "/"

    return path


# ---------------------------------------------------------------------------
# Content resolution (--content / --file first-wins by argv position)
# ---------------------------------------------------------------------------


def _read_content_file(name: str) -> str:
    # Read bytes, not text: text mode turns CRLF and a lone CR into LF, and the locale picks the encoding.
    try:
        with open(os.path.expanduser(name), "rb") as fh:
            data = fh.read()
    except OSError as e:
        raise SystemExit(f"Can't read --file {name!r}: {e.strerror or e}") from None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise SystemExit(f"Can't read --file {name!r}: it isn't valid UTF-8.") from None


class RecordFirst(argparse.Action):
    """Store a value and remember which of ``--content`` / ``--file`` was given first."""

    def __call__(self, parser, namespace, values, option_string=None):
        setattr(namespace, self.dest, values)
        if getattr(namespace, "first_content_flag", None) is None:
            namespace.first_content_flag = self.dest


def add_content_args(parser) -> None:
    """Add ``--content`` and ``--file``; ``resolve_content`` reads whichever came first."""
    parser.add_argument("--content", default=None, action=RecordFirst)
    parser.add_argument("--file", dest="content_file", action=RecordFirst)


def resolve_content(args, *, required: bool = True) -> str | None:
    """Return content from ``--file`` or ``--content``.

    When both are given, the flag that came first on the command line wins
    (argparse records the order, so abbreviations and ``--flag=value`` count).
    If neither is present, returns *None* when ``required=False``, or
    raises :exc:`SystemExit` when ``required=True``.
    """
    content = getattr(args, "content", None)
    content_file = getattr(args, "content_file", None) or getattr(args, "file", None)
    first = getattr(args, "first_content_flag", None)
    if content_file and (content is None or first != "content"):
        return _read_content_file(content_file)
    if content is not None:
        return content
    if required:
        raise SystemExit("Either content argument or --file flag is required")
    return None


# ---------------------------------------------------------------------------
# Frontmatter helpers
# ---------------------------------------------------------------------------


# A code fence opens with 3+ backticks or tildes, indented at most 3 spaces (CommonMark).
_FENCE_RE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")


def iter_fenced(lines: list[str]):
    """Yield ``(index, line, in_code)`` for each line; fence lines and fenced lines are code.

    A fence closes only on a line of the same character, at least as long as the opener,
    with nothing after it. A shorter or different fence inside a block is just text.
    """
    fence: tuple[str, int] | None = None
    for i, line in enumerate(lines):
        m = _FENCE_RE.match(line)
        if fence is None:
            # A backtick fence can't have a backtick in its info string, or it's inline code.
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                fence = (m.group(1)[0], len(m.group(1)))
            yield i, line, fence is not None
        else:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not m.group(2).strip():
                fence = None
            yield i, line, True


# An ATX heading: 1-6 hashes, at most 3 spaces of indent, then a space, a tab or the end of the
# line. An optional closing run of hashes, set off by a space, is not part of the title.
_ATX_RE = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_SETEXT_RE = re.compile(r" {0,3}(=+|-+)[ \t]*$")
# A line that can't be the one-line paragraph above a setext underline.
_NOT_PARAGRAPH_RE = re.compile(r" {4}|\s*(?:[-*+>]|\d+[.)])(?:\s|$)|\s*<|\s*\|")


def frontmatter_end(lines: list[str]) -> int:
    """Index of the line after the leading ``---`` block, or 0 when the note has none."""
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                return i + 1
    return 0


def iter_headings(lines: list[str]):
    """Yield ``(index, level, title)`` for each heading, skipping frontmatter and fenced code.

    ATX headings follow CommonMark: up to 3 spaces of indent, a closing run of hashes is
    dropped (``# A #`` is ``A``). A setext heading (a one-line paragraph over ``===`` or
    ``---``) reports the index of its text line. A trailing ``\\r`` (a CRLF note split on
    ``\\n``) is not part of the line.
    """
    start = frontmatter_end(lines)
    para: list[int] = []  # the paragraph lines just above the current line
    for i, line, in_code in iter_fenced(lines):
        if i < start:
            continue
        if in_code:
            para = []
            continue
        line = line.rstrip("\r")
        m = _ATX_RE.match(line)
        if m:
            para = []
            if m.group(2) and m.group(2).strip():
                yield i, len(m.group(1)), m.group(2).strip()
            continue
        u = _SETEXT_RE.match(line)
        if u and len(para) == 1:
            yield para[0], 1 if u.group(1)[0] == "=" else 2, lines[para[0]].strip()
            para = []
        elif not line.strip() or _NOT_PARAGRAPH_RE.match(line):
            para = []
        else:
            para.append(i)


def strip_md(path: str) -> str:
    """*path* without a trailing ``.md``."""
    return path[:-3] if path.endswith(".md") else path


def one_line(text: str) -> str:
    """Collapse all whitespace, including newlines, so *text* can sit on one frontmatter line."""
    return " ".join(text.split())


def yaml_quote(text: str) -> str:
    """Return *text* as a double-quoted YAML scalar on a single line."""
    text = one_line(text)
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ---------------------------------------------------------------------------
# Skill-ignore
# ---------------------------------------------------------------------------

_skill_ignore_cache: list[str] | None = None

_SKILL_IGNORE_VAULT_PATH = "_meta/skill-ignore.md"
_SKILL_IGNORE_TEMPLATE_PATH = _SKILL_DIR / "references" / "skill-ignore-template.md"


def load_skill_ignore(client: "ObsidianClient", seed: bool = True) -> list[str]:
    """Load skill-ignore patterns from ``_meta/skill-ignore.md`` in the vault.

    On first call the result is cached in :data:`_skill_ignore_cache`.

    If the vault note is missing:

    1. Reads the local template from
       ``references/skill-ignore-template.md``.
    2. PUTs it into the vault at ``_meta/skill-ignore.md``.
    3. Parses and returns the patterns from the template.

    Pattern lines are non-blank, non-comment (``#``), and have no
    leading whitespace.

    With ``seed=False`` the vault is never written (use it for dry runs): a
    missing note falls back to the template patterns, and that result is not cached.
    """
    global _skill_ignore_cache

    if _skill_ignore_cache is not None:
        return _skill_ignore_cache

    raw: str | None = None
    missing = False
    try:
        result = client.request("GET", f"/vault/{_SKILL_IGNORE_VAULT_PATH}", accept="text/markdown")
        if isinstance(result, str):
            raw = result
    except ObsidianError as e:
        # Only a missing note is seeded. Offline, TLS pin and key errors propagate;
        # any other failure uses the template for this run without touching the vault.
        if e.fatal:
            raise
        missing = e.status == 404

    if raw is None:
        # Seed from local template
        template_raw = ""
        if _SKILL_IGNORE_TEMPLATE_PATH.exists():
            template_raw = _SKILL_IGNORE_TEMPLATE_PATH.read_text(encoding="utf-8")
        raw = template_raw
        # PUT into vault so future calls read from there
        if template_raw and missing and seed:
            try:
                client.request(
                    "PUT",
                    f"/vault/{_SKILL_IGNORE_VAULT_PATH}",
                    body=template_raw,
                    content_type="text/markdown",
                )
            except Exception as e:  # noqa: BLE001
                if isinstance(e, ObsidianError) and e.fatal:
                    raise
                # any other failure: this run still uses the template

    patterns = _parse_ignore_patterns(raw or "")
    if seed:
        _skill_ignore_cache = patterns
    return patterns


def _parse_ignore_patterns(text: str) -> list[str]:
    """Extract active pattern lines from skill-ignore content.

    Skips frontmatter, blank lines, comment lines (``#``), and lines
    with leading whitespace.
    """
    lines = text.splitlines()
    patterns: list[str] = []
    for line in lines[frontmatter_end(lines):]:
        # Must be non-empty, no leading whitespace, not a comment
        if line and not line[0].isspace() and not line.startswith("#"):
            patterns.append(line.rstrip())
    return patterns


def matches_skill_ignore(path: str, patterns: list[str], is_dir: bool = False) -> bool:
    """Return *True* if *path*, or a folder above it, matches any pattern.

    Pass ``is_dir=True`` when *path* is a folder, so a ``dir/`` pattern can match it.

    * A pattern with a ``/`` before its end (``projects/secret/``, ``/drafts``, ``a/*/b``)
      is anchored: it matches the whole path from the vault root.
    * A pattern without one (``drafts``, ``*.tmp``, ``scratch.md``) matches a file or
      folder name at any depth.
    * A trailing ``/`` limits the pattern to folders.
    * ``*`` and ``?`` are :func:`fnmatch.fnmatchcase` globs. In an anchored pattern ``*`` also
      crosses ``/``.
    * Whatever sits under a matching folder is ignored too.
    """
    parts = [p for p in path.split("/") if p]
    for pattern in patterns:
        core = pattern.rstrip("/")
        anchored = "/" in core
        core = core.lstrip("/")
        if not core:
            continue
        folder_only = pattern.endswith("/")
        for i, name in enumerate(parts):
            if folder_only and i == len(parts) - 1 and not is_dir:
                continue
            subject = "/".join(parts[: i + 1]) if anchored else name
            if fnmatch.fnmatchcase(subject, core):
                return True
    return False


# ---------------------------------------------------------------------------
# Vault I/O helpers
# ---------------------------------------------------------------------------


def read_raw(client, path: str) -> str | None:
    """GET a vault file as text/markdown. Returns None on non-fatal errors.

    Always re-raises fatal errors (``.fatal``: offline, TLS pin, rejected key). Don't use this to
    ask whether a file exists, since a 500 also returns None; use ``note_exists``.
    """
    result = client.request_or("GET", f"/vault/{path}", default=None,
                               accept="text/markdown")
    return result if isinstance(result, str) else None


def note_exists(client, path: str) -> bool:
    """True if the vault has a file at *path*, False only when Obsidian answers 404.

    Any other error (a 500, say) raises instead of reading as "not there", so a caller
    that is about to create or move something never acts on a guess. Offline, TLS-pin
    and rejected-key errors (``.fatal``) keep their own status.
    """
    try:
        client.request("GET", f"/vault/{path}", accept="text/markdown")
    except ObsidianError as e:
        if e.status == 404:
            return False
        if e.fatal:
            raise
        raise ObsidianError(e.status, f"Could not check whether {path} exists: {e.message}") from None
    return True


def case_only(old: str, new: str) -> bool:
    """True when *old* and *new* differ only in letter case."""
    return old != new and old.lower() == new.lower()


def name_is_listed(client, path: str, *, folder: bool = False) -> bool:
    """True when the listing of *path*'s parent shows exactly this name (a folder ends in ``/``).

    A case-insensitive vault lists the one spelling it stores; a case-sensitive vault that
    holds both ``Foo.md`` and ``foo.md`` lists both. That tells a case-only rename of the
    same file from a clash with another one. A parent that can't be listed raises.
    """
    path = path.rstrip("/")
    parent, _, name = path.rpartition("/")
    return (name + "/" if folder else name) in client.list_folder(parent)


def move_note(client, old: str, new: str) -> None:
    """MOVE *old* to *new*. A case-only pair goes through a temporary name in the same folder.

    A case-insensitive vault refuses a rename onto what it sees as the same name. If the
    second hop fails, the note goes back to *old* and the error is raised again.
    """
    if not case_only(old, new):
        client.move_file(old, new)
        return
    parent, _, name = old.rpartition("/")
    stem, ext = split_extension(name)
    tmp = f"{parent}/" if parent else ""
    tmp += f"{stem}-rename-{uuid.uuid4().hex[:8]}{ext}"
    client.move_file(old, tmp)
    try:
        client.move_file(tmp, new)
    except BaseException:
        try:
            client.move_file(tmp, old)
        except Exception:  # noqa: BLE001
            print(f"[obsidian] The note is now at {tmp}; move it back by hand.", file=sys.stderr)
        raise


def _related_key(value) -> str:
    """The note a ``related`` entry points at, so ``"[[A/b.md|x]]"`` and ``[[a/b]]`` compare equal."""
    text = str(value).strip().strip("\"'")
    m = re.fullmatch(r"\[\[([^\]|#^]*)[^\]]*\]\]", text)
    return strip_md((m.group(1) if m else text).strip()).lower()


def append_related_link(client, vault_path: str, link_path: str) -> bool:
    """Add ``[[link_path]]`` to the ``related`` frontmatter list of *vault_path*.

    Skips the write when an entry already links to the same note (an exact match, ignoring
    case, ``.md``, quotes, headings and aliases; ``[[ab]]`` is not ``[[a]]``).

    Returns True when the link is in place, False when the note couldn't be read or
    patched. Offline, TLS-pin and rejected-key errors propagate.
    """
    try:
        note = client.request("GET", f"/vault/{vault_path}", accept="application/vnd.olrapi.note+json")
    except ObsidianError as e:
        if e.fatal:
            raise
        return False
    if not isinstance(note, dict):
        return False

    fm = note.get("frontmatter")
    rel = fm.get("related") if isinstance(fm, dict) else None
    current = list(rel) if isinstance(rel, list) else [rel] if rel else []
    stem = strip_md(link_path)
    if any(_related_key(v) == stem.lower() for v in current):
        return True

    # Quoted so YAML stores a string, not a flow sequence.
    current.append(f'"[[{stem}]]"')
    try:
        client.patch_frontmatter(vault_path, "related", current, operation="replace", create_if_missing=True)
    except ObsidianError as e:
        if e.fatal:
            raise
        return False
    return True


def report_failed_backlinks(failed: list[str], total: int) -> None:
    """Say on stderr which of *total* notes didn't get a back-link; print nothing when none failed."""
    if failed:
        print(
            f"[obsidian] Could not add the back-link to {len(failed)} of {total} notes: " + ", ".join(failed),
            file=sys.stderr,
        )


def list_all_notes(client, folder: str = "") -> list[str]:
    """Recursively list all .md file paths under folder (default: vault root).

    A folder that can't be listed is named on stderr and skipped, so what is under it is not
    checked. Re-raises fatal errors (``.fatal``).
    """
    return _list_notes_recursive(client, folder, depth=0, visited=set())


MAX_LIST_DEPTH = 50  # folders below the starting folder that a recursive listing reads


def list_all_files(client, folder: str = "", *, strict: bool = False) -> list[str]:
    """Recursively list every file path under folder, not just notes.

    A listing that fails is named on stderr and skipped. With *strict*, a failed
    sub-listing raises instead, so a caller that is about to delete can tell "empty"
    from "couldn't look". A *folder* that doesn't exist still returns ``[]``. A tree nested
    deeper than ``MAX_LIST_DEPTH`` is cut off: *strict* raises, otherwise a warning goes to stderr.
    """
    return _list_notes_recursive(client, folder, depth=0, visited=set(), notes_only=False, strict=strict)


def _list_notes_recursive(
    client, folder: str, depth: int, visited: set[str], notes_only: bool = True, strict: bool = False
) -> list[str]:
    if folder in visited:
        return []
    if depth > MAX_LIST_DEPTH:
        text = f"{folder}/ is nested more than {MAX_LIST_DEPTH} folders deep, so what is below it was not listed."
        if strict:
            raise ObsidianError(1, text)
        print(f"[obsidian] {text}", file=sys.stderr)
        return []
    visited.add(folder)

    api_path = f"/vault/{folder}/" if folder else "/vault/"
    try:
        resp = client.request("GET", api_path)
    except ObsidianError as e:
        if depth == 0 and e.status == 404:
            return []
        if strict or e.fatal:
            raise
        print(f"[obsidian] could not list {folder or '/'}: {e.message}, so what is under it was not checked.", file=sys.stderr)
        return []
    files = resp.get("files", []) if isinstance(resp, dict) else []
    results: list[str] = []
    for item in files:
        if item.endswith("/"):
            sub = f"{folder}/{item.rstrip('/')}" if folder else item.rstrip("/")
            results.extend(_list_notes_recursive(client, sub, depth + 1, visited, notes_only, strict))
        elif item.endswith(".md") or not notes_only:
            results.append(f"{folder}/{item}" if folder else item)
    return results


# ---------------------------------------------------------------------------
# print_note helper
# ---------------------------------------------------------------------------


def format_value(val) -> str:
    """A frontmatter value for display: lists as ``a, b``, mappings as JSON, the rest as text."""
    if isinstance(val, (list, tuple)):
        return ", ".join(format_value(v) for v in val) if val else "[]"
    if isinstance(val, dict):
        return json.dumps(val, ensure_ascii=False)
    return str(val)


def print_note(note: dict | str) -> None:
    """Pretty-print a note response from the Obsidian REST API.

    * ``str`` — printed as-is.
    * ``dict`` with a ``"content"`` key — prints path, tags, frontmatter
      block, and body.
    * Anything else — JSON-dumped with indentation.
    """
    if isinstance(note, str):
        print(note)
        return

    if isinstance(note, dict) and "content" in note:
        if note.get("path"):
            print(f"# {note['path']}")
        if note.get("tags"):
            print(f"Tags: {', '.join(note['tags'])}")
        fm = note.get("frontmatter")
        if fm and isinstance(fm, dict):
            print("Frontmatter:")
            for key, val in fm.items():
                print(f"  {key}: {format_value(val)}")
        stat = note.get("stat")
        if stat:
            print(
                f"Stat: ctime={stat.get('ctime')}  "
                f"mtime={stat.get('mtime')}  "
                f"size={stat.get('size')}"
            )
        print()
        print(note["content"])
        return

    print(json.dumps(note, indent=2))
