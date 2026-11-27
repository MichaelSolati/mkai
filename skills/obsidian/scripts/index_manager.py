"""index_manager.py — Two-layer index maintenance for the Obsidian skill.

Manages per-folder index.md files (parent-folder layer) and the vault-wide
_meta/index.md map (vault-map layer).

Imported by files.py, brain.py, folders.py.  NOT a top-level command module
in itself — but also exposes cmd_index_update() for registration in DISPATCH.

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path
from string import capwords

from .client import BRAIN_TYPE_DIRS, ObsidianClient, ObsidianError
from .utils import frontmatter_end, iter_headings, load_skill_ignore, matches_skill_ignore, read_raw, strip_md

# ---------------------------------------------------------------------------
# Public: should_auto_index
# ---------------------------------------------------------------------------


def should_auto_index(path: str, patterns: list[str]) -> bool:
    """Return True if *path* should be auto-tracked in the parent index.

    Returns False when:
    - the path has fewer than 2 segments (root-level file, e.g. ``a.md``)
    - the file is itself a folder index (``index.md``)
    - the path matches any skill-ignore pattern

    Everything else returns True.
    """
    # Root-level files have no parent folder — nothing to index into
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2 or parts[-1] == "index.md":
        return False

    if matches_skill_ignore(path, patterns):
        return False

    return True


def warn_swallowed(exc: BaseException) -> None:
    """Print one stderr line when a best-effort index update dies on offline, TLS pin or key errors.

    The note write already succeeded, so the exit code stays 0. Other failures stay quiet.
    """
    if isinstance(exc, ObsidianError) and exc.fatal:
        print(f"[obsidian] Index not updated: {exc.message}", file=sys.stderr)


def best_effort(fn, *args, **kwargs) -> bool:
    """Call ``fn(*args, **kwargs)`` for an index step that must not fail the command.

    Any ``Exception`` is caught and passed to :func:`warn_swallowed`, so the exit code
    stays 0. Returns True if the call finished, False if it failed.
    """
    try:
        fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001
        warn_swallowed(e)
        return False
    return True


def _parent_index_path(path: str) -> str:
    """Path of the index.md in the folder that holds *path*."""
    parts = [p for p in path.split("/") if p]
    return "/".join(parts[:-1]) + "/index.md"


def _link_targets(stem: str) -> str:
    """Regex for the ways an index links to *stem*: full path, with ``.md``, or the bare file name."""
    name = stem.rsplit("/", 1)[-1]
    forms = {stem, stem + ".md", name, name + ".md"}
    return "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))


def _entry_re(stem: str) -> re.Pattern[str]:
    """Match a wikilink to *stem* exactly, so ``notes/a`` never matches ``notes/ab``.

    Also matches ``[[notes/a.md]]`` and the bare ``[[a]]`` that Obsidian writes by default.
    """
    return re.compile(r"\[\[(?:" + _link_targets(stem) + r")(?=[|\]#])")


def _list_item_re(stem: str) -> re.Pattern[str]:
    """Match a whole line that is a list item holding only a link to *stem*."""
    return re.compile(
        r"^[ \t]*[-*+][ \t]+\[\[(?:" + _link_targets(stem) + r")(?:#[^\]|]*)?(?:\|[^\]]*)?\]\][ \t]*\r?$"
    )


def is_own_entry(note_path: str, index_note: str, line: str) -> bool:
    """True if *line* of *index_note* is the folder-index entry that ``index_remove`` drops for *note_path*."""
    return index_note == _parent_index_path(note_path) and bool(_list_item_re(strip_md(note_path)).match(line))


def _clean_title(title: str, path: str) -> str:
    """Make *title* safe inside ``[[stem|title]]``: no ``|``, ``[`` or ``]``, one line."""
    title = re.sub(r"[\[\]]", "", title.replace("|", "-"))
    title = " ".join(title.split())
    return title or title_from_path(path)


# ---------------------------------------------------------------------------
# Public: title_from_path
# ---------------------------------------------------------------------------


def title_from_path(path: str) -> str:
    """Derive a human-readable title from a vault path basename.

    Rules:
    1. Take the basename without ``.md``.
    2. Strip a leading ``YYYY-MM-DD-`` or ``YYYY-MM-DD_`` date prefix.
    3. Replace ``-`` and ``_`` with spaces.
    4. Capitalize each word, so ``it's-done`` is ``It's Done`` and ``3rd-try`` is ``3rd Try``.
    """
    stem = Path(path).stem
    # Strip leading date prefix: YYYY-MM-DD- or YYYY-MM-DD_
    stem = re.sub(r"^\d{4}-\d{2}-\d{2}[-_]?", "", stem)
    # Replace hyphens and underscores with spaces
    stem = stem.replace("-", " ").replace("_", " ")
    return capwords(stem) if stem else Path(path).stem


# ---------------------------------------------------------------------------
# Public: index_add
# ---------------------------------------------------------------------------


def index_add(client: ObsidianClient, path: str, title: str | None = None) -> None:
    """Append a wikilink entry for *path* to its parent folder's index.md.

    *title* is the display text. It defaults to one derived from the file name.

    Skips silently when:
    - ``should_auto_index`` returns False
    - the entry is already present in the index

    If the index file does not exist it is created with a ``# FolderName``
    heading stub before appending the new entry.
    """
    patterns = load_skill_ignore(client)
    if not should_auto_index(path, patterns):
        return

    index_path = _parent_index_path(path)
    parent_dir = index_path.rsplit("/", 1)[0]

    stem_no_ext = strip_md(path)
    title = _clean_title(title, path) if title else title_from_path(path)

    # Only a 404 means "no index yet". Any other failed read must not lead to a write.
    try:
        existing = client.request("GET", f"/vault/{index_path}", accept="text/markdown")
    except ObsidianError as e:
        if e.fatal:
            raise
        if e.status != 404:
            print(f"[obsidian] Index not updated: could not read {index_path} ({e.message})", file=sys.stderr)
            return
        existing = None
    if existing is not None and not isinstance(existing, str):
        existing = ""

    if existing is not None and _entry_re(stem_no_ext).search(existing):
        return  # already indexed

    entry = f"- [[{stem_no_ext}|{title}]]"
    try:
        if existing is None:
            # One POST creates the file and appends. A PUT would overwrite an index another
            # writer made since our GET; with POST the worst case is a second heading.
            client.append_file(index_path, f"# {folder_title(parent_dir.split('/')[-1])}\n\n{entry}\n")
        else:
            # Match the file's line endings, and start on a fresh line
            eol = "\r\n" if "\r\n" in existing else "\n"
            lead = "" if not existing or existing.endswith("\n") else eol
            client.append_file(index_path, lead + entry + eol)
    except Exception as e:  # noqa: BLE001
        warn_swallowed(e)  # best effort: the note itself is already written


# ---------------------------------------------------------------------------
# Public: folder_title, retitle_folder_index
# ---------------------------------------------------------------------------


def folder_title(name: str) -> str:
    """The heading the skill gives a folder's index: ``my-folder`` becomes ``My Folder``."""
    return capwords(name.replace("-", " ").replace("_", " "))


def retitle_folder_index(client: ObsidianClient, folder: str, old_name: str, new_name: str) -> None:
    """After a folder rename, change the index heading the skill wrote for *old_name* to match *new_name*.

    Only the first heading changes, and only when it is exactly ``# `` plus ``folder_title(old_name)``
    or the same name run through ``str.title()``, which older versions wrote (``3D Printing``).
    A heading you wrote or edited stays. Best effort: any failure leaves the index as it was.
    """
    old_title, new_title = folder_title(old_name), folder_title(new_name)
    ours = {old_title, old_name.replace("-", " ").replace("_", " ").title()}
    if old_title == new_title:
        return
    index_path = f"{folder.strip('/')}/index.md"
    try:
        text = read_raw(client, index_path)
        if text is None:
            return
        lines = text.split("\n")
        for i, _level, _title in iter_headings(lines):
            if lines[i].rstrip("\r") in {f"# {t}" for t in ours}:
                cr = "\r" if lines[i].endswith("\r") else ""
                lines[i] = f"# {new_title}{cr}"
                client.write_file(index_path, "\n".join(lines))
            break  # only the first heading can be the one the skill wrote
    except Exception as e:  # noqa: BLE001
        warn_swallowed(e)


# ---------------------------------------------------------------------------
# Public: is_stub_index
# ---------------------------------------------------------------------------


_STUB_KEYS = {"type", "created", "updated"}


def is_stub_index(text: str) -> bool:
    """True when an index file holds nothing the skill didn't create.

    A stub is optional frontmatter (only the keys ``folder-create`` writes) plus at most one ``# Heading``. Any entry, paragraph,
    or extra heading means someone wrote there, so the file isn't a stub.
    """
    all_lines = text.splitlines()
    end = frontmatter_end(all_lines)
    # Only the keys folder-create writes. Your own keys (aliases, tags) make it yours.
    for ln in all_lines[1:end - 1] if end else []:
        if ln.strip() and ln.split(":", 1)[0].strip() not in _STUB_KEYS:
            return False
    lines = [ln for ln in all_lines[end:] if ln.strip()]
    return len(lines) == 0 or (len(lines) == 1 and lines[0].startswith("# "))


# ---------------------------------------------------------------------------
# Public: index_remove
# ---------------------------------------------------------------------------


def index_remove(client: ObsidianClient, path: str) -> None:
    """Remove the wikilink entry for *path* from its parent folder's index.md.

    Reads the parent index, drops each list item that holds only a link to the
    note, then PUTs the result back.  Lines with other text or other links stay.
    No-ops if the index is missing or the entry is not there.
    """
    patterns = load_skill_ignore(client)
    if not should_auto_index(path, patterns):
        return

    index_path = _parent_index_path(path)

    raw = read_raw(client, index_path)
    if not raw:
        return

    stem = strip_md(path)
    original_lines = raw.split("\n")
    entry = _list_item_re(stem)
    new_lines = [ln for ln in original_lines if not entry.match(ln)]

    if len(new_lines) != len(original_lines):
        best_effort(client.write_file, index_path, "\n".join(new_lines))


# ---------------------------------------------------------------------------
# Public: index_update_entry
# ---------------------------------------------------------------------------


def index_update_entry(
    client: ObsidianClient,
    old_path: str,
    new_path: str,
) -> None:
    """Replace references to *old_path* with *new_path* in the parent index.

    Rewrites each wikilink to the old path stem so it points at the new stem,
    then PUTs back only if changed.
    """
    patterns = load_skill_ignore(client)
    if not should_auto_index(old_path, patterns):
        return

    index_path = _parent_index_path(old_path)

    content = read_raw(client, index_path)
    if not content:
        return

    old_stem = strip_md(old_path)
    new_stem = strip_md(new_path)

    updated = _entry_re(old_stem).sub(lambda _m: f"[[{new_stem}", content)

    if updated != content:
        best_effort(client.write_file, index_path, updated)


# ---------------------------------------------------------------------------
# Internal: build_vault_index_content
# ---------------------------------------------------------------------------


def _typed_folders_with_index(client: ObsidianClient, folder: str, items: list[str], hidden) -> list[str]:
    """Type folders (``decisions``, ...) listed in *items* of *folder* that hold an ``index.md``."""
    return [
        td for td in sorted(set(BRAIN_TYPE_DIRS.values()))
        if f"{td}/" in items and not hidden(f"{folder}/{td}")
        and "index.md" in client.list_folder(f"{folder}/{td}")
    ]


def _build_vault_index_content(client: ObsidianClient, *, seed: bool = True) -> str:
    """Build the full text of ``_meta/index.md`` (the Vault Map).

    - Walks the vault root to find top-level sphere folders.
    - Skips ``_meta`` and every folder, at any depth, that a skill-ignore pattern matches.
    - For each sphere: links its ``index.md``, each type folder that has an ``index.md``
      (``decisions/index.md``), and one level of sub-folders that have an index or typed folders.
    - Appends a ``## Sessions`` section when session files are present.
    - With ``seed=False`` it never writes to the vault (not even the skill-ignore file).
    - Writes ``---\\nupdated: YYYY-MM-DD\\n---\\n`` frontmatter.
    """
    ignore_patterns = load_skill_ignore(client, seed=seed)

    def hidden(folder: str) -> bool:
        return folder.split("/")[0] == "_meta" or matches_skill_ignore(folder, ignore_patterns, is_dir=True)

    type_dirs = set(BRAIN_TYPE_DIRS.values())

    # GET vault root listing
    root_files: list[str] = client.list_folder()

    today_str = date.today().isoformat()
    lines: list[str] = [f"---\nupdated: {today_str}\n---\n", "# Vault Map\n"]

    # Collect sphere folders (items ending with "/")
    spheres = sorted(
        item.rstrip("/")
        for item in root_files
        if item.endswith("/") and not hidden(item.rstrip("/"))
    )

    for sphere in spheres:
        # List sphere contents
        sphere_items: list[str] = client.list_folder(sphere)

        sphere_files = {
            f"{sphere}/{item}"
            for item in sphere_items
            if not item.endswith("/")
        }
        sphere_subdirs = [
            item.rstrip("/")
            for item in sphere_items
            if item.endswith("/") and not item.startswith("_") and item.rstrip("/") not in type_dirs
            and not hidden(f"{sphere}/{item.rstrip('/')}")
        ]

        # Section heading
        heading = sphere[0].upper() + sphere[1:]
        lines.append(f"## {heading}")

        # Overview link
        if f"{sphere}/index.md" in sphere_files:
            lines.append(f"- [[{sphere}/index|Overview]]")

        # Type folders with an index, such as decisions/index.md
        for td in _typed_folders_with_index(client, sphere, sphere_items, hidden):
            lines.append(f"- [[{sphere}/{td}/index|{td.capitalize()}]]")

        # One level of subdirectories
        for sub in sorted(sphere_subdirs):
            sub_items: list[str] = client.list_folder(f"{sphere}/{sub}")
            has_index = "index.md" in sub_items
            typed = _typed_folders_with_index(client, f"{sphere}/{sub}", sub_items, hidden)

            if has_index or typed:
                label = folder_title(sub)
                entry = f"[[{sphere}/{sub}/index|{label}]]" if has_index else label
                lines.append(f"- {entry}")
                for td in typed:
                    lines.append(f"  - [[{sphere}/{sub}/{td}/index|{td.capitalize()}]]")

        lines.append("")

    # Sessions section
    try:
        sess_files = client.list_folder("_meta/sessions")
        n_sessions = sum(1 for f in sess_files if f.endswith(".md"))
        if n_sessions:
            lines.append("## Sessions")
            lines.append(f"- {n_sessions} session file(s) in `_meta/sessions/`")
            lines.append("")
    except ObsidianError as e:
        if e.fatal:
            raise
    except Exception as e:  # noqa: BLE001
        warn_swallowed(e)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public: rebuild_vault_index
# ---------------------------------------------------------------------------


def rebuild_vault_index(client: ObsidianClient) -> None:
    """Write (or overwrite) ``_meta/index.md`` with the current vault map.

    This is a best-effort operation: the entire function is wrapped in a
    ``try/except Exception`` so it never breaks the primary operation that
    called it. Offline, TLS pin and key errors print one stderr warning.
    """
    best_effort(lambda: client.write_file("_meta/index.md", _build_vault_index_content(client)))


# ---------------------------------------------------------------------------
# Top-level command: cmd_index_update
# ---------------------------------------------------------------------------


def cmd_index_update(client: ObsidianClient, args, **_kw) -> None:
    """Rebuild ``_meta/index.md`` from current vault state.

    Args checked
    ------------
    args.dry_run : bool
        When True, print the would-be content to stdout instead of writing.
    """
    dry_run: bool = getattr(args, "dry_run", False)

    content = _build_vault_index_content(client, seed=not dry_run)

    if dry_run:
        print("[dry-run] Would update _meta/index.md")
        print()
        print(content)
        return

    client.write_file("_meta/index.md", content)
    print("Vault index updated.")
