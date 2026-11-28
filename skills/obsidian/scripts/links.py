"""links.py — Backlink and related-link commands for the Obsidian CLI skill.

Commands exported (registered in obsidian.py DISPATCH):
  backlinks, add-link, refresh-links

Shared helper (used by files.py, folders.py and sections.py):
  rewrite_links(client, moves) -> (changed, failed)
  rewrite_heading_links(client, path, old, new) -> (changed, failed)
  rewrite_text(text, links, note)   -> text with links rewritten (links is a _LinkMap)
  find_linking_notes(client, paths) -> notes that link to any of paths
  find_link_lines(client, paths)    -> (note, line_no, text) for each line that links to them
  WIKILINK_RE, MDLINK_RE, outside_code_spans(line) -- link scanning shared with health.py
"""

from __future__ import annotations

import posixpath
import re
import sys
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from .client import ObsidianClient, ObsidianError
from .paths import normalize_path
from .utils import (
    append_related_link, iter_fenced, list_all_files, list_all_notes,
    report_failed_backlinks, strip_md,
)
from .search import find_related


# ---------------------------------------------------------------------------
# Shared helper: rewrite_links
# ---------------------------------------------------------------------------

# [[target#heading|alias]], ![[target]], [[target\|alias]] (the table form), [[#heading]]
# -- groups: opener, target (may be empty), heading or block, alias (keeps its backslash), closer
# Each part is capped at 1000 characters: unclosed openers on one long line would otherwise cost
# quadratic time, and a link target past the cap is not recognized.
WIKILINK_RE = re.compile(r"(!?\[\[)([^\]|#^\\]{0,1000})([#^](?:[^\]|\\]|\\(?!\|)){0,1000})?(\\?\|[^\]]{0,1000})?(\]\])")
# [text](path/to/note.md#heading "title"), [text](<path with spaces.md>)
# -- groups: opener, target, heading, title, closer
MDLINK_RE = re.compile(r"""(\]\()(<[^>\n]{1,1000}>|[^)#\s]{1,1000})(#[^)\n]{0,1000})?(\s+(?:"[^"\n]*"|'[^'\n]*'))?(\))""")

_CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")


def outside_code_spans(line: str) -> list[str]:
    """Split *line* on inline code spans; the even-numbered pieces are the text outside them.

    A span opens with a run of backticks and closes at the next run of the same length, so
    ``` ``a`b`` ``` is one span. A run with no match is plain text.
    """
    pieces: list[str] = []
    last = 0
    for m in _CODE_SPAN_RE.finditer(line):
        pieces += [line[last:m.start()], m.group(0)]
        last = m.end()
    return pieces + [line[last:]]


def _restyle(written: str, old: str, new: str) -> str:
    """Spell *new* in the casing style the author used for *old*.

    A link written as ``old`` becomes ``new``. One written all lower case, all upper case, or
    with only the first letter raised follows suit. Any other mix gets *new* as is.
    """
    if written == old:
        return new
    if written == old.lower():
        return new.lower()
    if written == old.upper():
        return new.upper()
    if written == old[:1].upper() + old[1:]:
        return new[:1].upper() + new[1:]
    return new


class _LinkMap:
    """Resolves a link target to its new spelling.

    Matching is by whole path or whole name, never by substring, and ignores case like
    Obsidian does. When two notes differ only in case, a path matches only as written and a
    bare name is left alone.
    """

    def __init__(self, moves: dict[str, str], current_notes: list[str]) -> None:
        self.pairs: dict[str, tuple[str, str]] = {}  # old path as written -> (old, new)
        self.ci: dict[str, tuple[str, str]] = {}  # the same, by lower-case old path
        self.name: dict[str, tuple[str, str]] = {}  # lower-case old name -> (old name, new name or path)
        self.origin = {new: old for old, new in moves.items()}  # where a moved note was before
        self.known = {strip_md(p).lower() for p in current_notes if p.endswith(".md")}
        # Count paths and names as they were before the move, so a bare [[name]] is rewritten
        # only when it could only have meant the note that moved.
        before = [p for p in current_notes if p not in moves.values()] + list(moves)
        paths: dict[str, int] = {}
        names: dict[str, int] = {}
        for p in before:
            low = strip_md(p).lower()
            paths[low] = paths.get(low, 0) + 1
            names[posixpath.basename(low)] = names.get(posixpath.basename(low), 0) + 1
        # After the move, a bare new name that two notes share would stop meaning one note.
        after: dict[str, int] = {}
        for p in current_notes:
            low = posixpath.basename(strip_md(p).lower())
            after[low] = after.get(low, 0) + 1

        for old, new in moves.items():
            forms = [(old, new)] + ([(strip_md(old), strip_md(new))] if old.endswith(".md") else [])
            for o, n in forms:
                self.pairs[o] = (o, n)
                if paths[strip_md(old).lower()] == 1:
                    self.ci[o.lower()] = (o, n)
            old_name, new_name = Path(old).name, Path(new).name
            if old_name != new_name and names[strip_md(old_name).lower()] == 1:
                ambiguous = after.get(strip_md(new_name).lower(), 0) > 1
                self.name[old_name.lower()] = (old_name, new if ambiguous else new_name)
                if old.endswith(".md"):
                    self.name[strip_md(old_name).lower()] = (
                        strip_md(old_name), strip_md(new) if ambiguous else strip_md(new_name),
                    )

    def entry(self, path: str) -> tuple[str, str] | None:
        """The ``(old, new)`` pair for a vault path as written, matching exactly first."""
        return self.pairs.get(path) or self.ci.get(path.lower())

    def lookup(self, target: str) -> str | None:
        target = target.strip()
        if not target:
            return None
        hit = self.entry(target) or self.name.get(target.lower())
        return _restyle(target, *hit) if hit else None

    def lookup_md(self, raw: str, note: str = "") -> str | None:
        """New spelling for a Markdown link target as written (``<...>`` and ``%20`` allowed).

        A target is read two ways: as a path from the vault root, and as a path relative to
        the folder of *note* (``./x.md``, ``../x.md``, or a bare name beside it). A relative
        link gets a relative answer, so it keeps pointing at the file. In a note that was
        itself moved, a ``./`` or ``../`` link is read from the folder the note came from.
        """
        target = urllib.parse.unquote(raw[1:-1] if raw.startswith("<") else raw)
        relative = target.startswith(("./", "../"))
        was = self.origin.get(note)
        if relative and was is not None:
            return self._rebase(target, was, note)
        hit = None if relative else self.entry(target)
        if hit:
            return _restyle(target, *hit)
        folder = posixpath.dirname(note)
        resolved = posixpath.normpath(posixpath.join(folder, target))
        hit = None if resolved.startswith("../") else self.entry(resolved)
        if hit is None:
            return None
        old_rel, new_rel = (posixpath.relpath(x, folder or ".") for x in hit)
        new = _restyle(posixpath.normpath(target), old_rel, new_rel)
        return f"./{new}" if target.startswith("./") and not new.startswith(".") else new

    def _rebase(self, target: str, was: str, note: str) -> str | None:
        """Point a relative link in a moved note at the same file from the note's new folder.

        Only links to notes, and only ones that no longer resolve from the new folder: if
        Obsidian already fixed the link, it stays as it is.
        """
        old_folder, new_folder = posixpath.dirname(was), posixpath.dirname(note)
        old_resolved = posixpath.normpath(posixpath.join(old_folder, target))
        new_resolved = posixpath.normpath(posixpath.join(new_folder, target))
        if old_resolved.startswith("../") or strip_md(new_resolved).lower() in self.known:
            return None
        hit = self.entry(old_resolved)
        if hit:
            dest = hit[1]
        elif strip_md(old_resolved).lower() in self.known:
            dest = old_resolved
        else:
            return None
        new = posixpath.relpath(dest, new_folder or ".")
        if target.startswith("./") and not new.startswith("."):
            new = f"./{new}"
        return None if new == target else new


def _sub_links(line: str, wiki: Callable, md: Callable) -> str:
    """Apply *wiki* and *md* (re.sub callbacks) to the links in *line*, leaving inline code alone."""
    pieces = outside_code_spans(line)
    for i in range(0, len(pieces), 2):
        pieces[i] = MDLINK_RE.sub(md, WIKILINK_RE.sub(wiki, pieces[i]))
    return "".join(pieces)


def _map_lines(text: str, fn: Callable[[str], str]) -> str:
    """Apply *fn* to each line of *text* outside fenced code."""
    return "\n".join(line if in_code else fn(line) for _i, line, in_code in iter_fenced(text.split("\n")))


def _rewrite_line(line: str, links: _LinkMap, note: str = "") -> str:
    def wiki(m: re.Match[str]) -> str:
        new = links.lookup(m.group(2))
        if new is None:
            return m.group(0)
        return f"{m.group(1)}{new}{m.group(3) or ''}{m.group(4) or ''}{m.group(5)}"

    def md(m: re.Match[str]) -> str:
        raw = m.group(2)
        new = links.lookup_md(raw, note)
        if new is None:
            return m.group(0)
        if raw.startswith("<"):
            new = f"<{new}>"
        elif "%" in raw:
            new = urllib.parse.quote(new, safe="/")
        return f"{m.group(1)}{new}{m.group(3) or ''}{m.group(4) or ''}{m.group(5)}"

    return _sub_links(line, wiki, md)


def rewrite_text(text: str, links: _LinkMap, note: str = "") -> str:
    """Rewrite links in *text* (the content of vault path *note*), skipping fenced code and inline code."""
    return _map_lines(text, lambda line: _rewrite_line(line, links, note))


def _has_link(line: str, links: _LinkMap, note: str = "") -> bool:
    """True if *line* links to a file in *links*, outside inline code."""
    for piece in outside_code_spans(line)[::2]:
        if any(links.lookup(m.group(2)) for m in WIKILINK_RE.finditer(piece)):
            return True
        if any(links.lookup_md(m.group(2), note) for m in MDLINK_RE.finditer(piece)):
            return True
    return False


def _read_note(client: ObsidianClient, note: str) -> str | None:
    """Read *note* for a scan: its text, ``""`` if it is gone (404), None if Obsidian failed to read it.

    Offline, TLS-pin and rejected-key errors propagate.
    """
    try:
        text = client.request("GET", f"/vault/{note}", accept="text/markdown")
    except ObsidianError as e:
        if e.fatal:
            raise
        return "" if e.status == 404 else None
    return text if isinstance(text, str) else ""


def find_link_lines(client: ObsidianClient, paths: list[str]) -> list[tuple[str, int, str]]:
    """Return ``(note, line_no, text)`` for each line outside *paths* that links to any of *paths*.

    Matching is like ``rewrite_links``: whole paths and names, ignoring case. A bare
    ``[[name]]`` counts only when no other note shares the name, and code is skipped. A note
    that can't be read is named on stderr and left out; offline, TLS-pin and rejected-key
    errors propagate.
    """
    targets = set(paths)
    notes = list_all_notes(client)
    # The targets are still in the vault, so leave them out of the name count. An attachment's
    # name is counted against every file, as a note's is against every note.
    counted = list_all_files(client) if any(not p.endswith(".md") for p in paths) else notes
    links = _LinkMap({p: p + ".gone" for p in paths}, [n for n in counted if n not in targets])
    found: list[tuple[str, int, str]] = []
    for note in notes:
        if note in targets:
            continue
        raw = _read_note(client, note)
        if raw is None:
            print(f"  [warn] could not read {note}, so its links were not checked", file=sys.stderr)
            continue
        for i, line, in_code in iter_fenced(raw.splitlines()):
            if not in_code and _has_link(line, links, note):
                found.append((note, i + 1, line.strip()))
    return found


def find_linking_notes(client: ObsidianClient, paths: list[str]) -> list[str]:
    """Return the notes outside *paths* that contain a link to any of *paths*, matched exactly."""
    return list(dict.fromkeys(note for note, _line, _text in find_link_lines(client, paths)))


def _rewrite_notes(
    client: ObsidianClient, notes: list[str], transform: Callable[[str, str], str]
) -> tuple[list[str], list[str]]:
    """Write ``transform(note, raw)`` back to each of *notes* that it changes; return (changed, failed)."""
    changed: list[str] = []
    failed: list[str] = []
    for note in notes:
        raw = _read_note(client, note)
        if raw is None:
            failed.append(note)  # a note we couldn't read may still hold stale links
            continue
        if "[[" not in raw and "](" not in raw:
            continue
        updated = transform(note, raw)
        if updated == raw:
            continue
        try:
            client.write_file(note, updated)
            changed.append(note)
        except ObsidianError as e:
            if e.fatal:
                raise
            failed.append(note)
    return changed, failed


def rewrite_links(client: ObsidianClient, moves: dict[str, str]) -> tuple[list[str], list[str]]:
    """Point every link to a moved file at its new path or name.

    *moves* maps each old vault path to its new path. Call this after the files have moved.
    It reads every note once, so one call handles any number of moves. Links match whole
    paths and names, ignoring case, so moving ``notes/a`` never touches a link to ``notes/ab``
    and ``[[Notes/A]]`` is rewritten as ``[[Archive/A]]``. It handles ``[[wikilinks]]``,
    ``![[embeds]]``, and Markdown links, keeps headings and aliases, and skips code. A moved
    note's own ``./`` and ``../`` Markdown links to other notes are rebased to its new folder.

    Returns ``(changed, failed)``: the notes that were rewritten, and the notes it couldn't read or write.
    Offline, TLS-pin and rejected-key errors propagate.
    """
    moves = {old: new for old, new in moves.items() if old != new}
    if not moves:
        return [], []
    notes = list_all_notes(client)
    # A moved attachment's bare name is counted against every file, not only the notes.
    counted = list_all_files(client) if any(not new.endswith(".md") for new in moves.values()) else notes
    links = _LinkMap(moves, counted)
    return _rewrite_notes(client, notes, lambda note, raw: rewrite_text(raw, links, note))


def _heading_text(text: str) -> str:
    """A heading as Obsidian writes it in a link: ``#|^:%[]\\`` become spaces, runs of space collapse."""
    return " ".join(re.sub(r"[#|^:%\[\]\\]", " ", text).split())


def rewrite_heading_links(
    client: ObsidianClient, path: str, old: str, new: str
) -> tuple[list[str], list[str]]:
    """Point ``[[path#old]]`` links (and ``[[#old]]`` inside *path*) at the heading's new title.

    Also handles aliases, embeds and Markdown links (``%20`` stays encoded). Only the last
    heading in a ``#A#B`` chain is compared. Returns ``(changed, failed)`` like ``rewrite_links``.
    """
    notes = list_all_notes(client)
    links = _LinkMap({path: path + ".gone"}, [n for n in notes if n != path])
    old_key, new_text = _heading_text(old).lower(), _heading_text(new)

    def swap(frag: str | None, quoted: bool) -> str | None:
        # *quoted*: a Markdown link, where the title is percent-encoded so a space can't end the link.
        if not frag or frag[0] != "#":
            return None
        parts = frag[1:].split("#")
        if _heading_text(urllib.parse.unquote(parts[-1]) if quoted else parts[-1]).lower() != old_key:
            return None
        parts[-1] = urllib.parse.quote(new_text, safe="") if quoted else new_text
        return "#" + "#".join(parts)

    def line_fn(note: str) -> Callable[[str], str]:
        def wiki(m: re.Match[str]) -> str:
            target = m.group(2).strip()
            frag = swap(m.group(3), False)
            if frag is None or not (links.lookup(target) if target else note == path):
                return m.group(0)
            return f"{m.group(1)}{m.group(2)}{frag}{m.group(4) or ''}{m.group(5)}"

        def md(m: re.Match[str]) -> str:
            frag = swap(m.group(3), True)
            if frag is None or links.lookup_md(m.group(2), note) is None:
                return m.group(0)
            return f"{m.group(1)}{m.group(2)}{frag}{m.group(4) or ''}{m.group(5)}"

        return lambda line: _sub_links(line, wiki, md)

    return _rewrite_notes(client, notes, lambda note, raw: _map_lines(raw, line_fn(note)))


# ---------------------------------------------------------------------------
# cmd_backlinks
# ---------------------------------------------------------------------------


def cmd_backlinks(client: ObsidianClient, args) -> None:
    """List the notes that link to *args.path*, in path order, one per line:

        Backlinks for [[stem]]:
          - folder/note.md

    It reads every note (like ``delete``) and finds ``[[stem]]``, ``[[full/path]]``, embeds
    and Markdown links, ignoring case and code. If nothing is found:

        No backlinks found for [[stem]]
    """
    vault_path = normalize_path(args.path, "note")
    stem = Path(vault_path).stem
    found = sorted(find_linking_notes(client, [vault_path]))

    if not found:
        print(f"No backlinks found for [[{stem}]]")
        return
    print(f"Backlinks for [[{stem}]]:")
    for fname in found:
        print(f"  - {fname}")


# ---------------------------------------------------------------------------
# cmd_add_link
# ---------------------------------------------------------------------------


def cmd_add_link(client: ObsidianClient, args) -> None:
    """Add a wikilink to the ``related`` frontmatter of a note.

    args:
      path           -- source note
      to             -- target note (the link destination)
      bidirectional  -- if True, also add the reverse link
    """
    vault_path = normalize_path(args.path, "note")
    target = normalize_path(args.to, "note")
    if target == vault_path:
        raise SystemExit(f"Cannot link {vault_path} to itself")

    if not append_related_link(client, vault_path, target):
        raise SystemExit(f"Could not add the link to {vault_path}")
    print(f"Linked: {vault_path} → [[{strip_md(target)}]]")

    if getattr(args, "bidirectional", False):
        if not append_related_link(client, target, vault_path):
            raise SystemExit(f"Could not add the link to {target}")
        print(f"Linked: {target} → [[{strip_md(vault_path)}]]")


# ---------------------------------------------------------------------------
# cmd_refresh_links
# ---------------------------------------------------------------------------


def cmd_refresh_links(client: ObsidianClient, args) -> None:
    """Rewrite the ``related`` frontmatter of a note using semantic search.

    Uses ``search.find_related`` to discover the top-N most related notes,
    then replaces the ``related`` frontmatter list with fresh wikilinks.

    args:
      path           -- note to refresh
      top            -- max related notes to fetch (default 5)
      bidirectional  -- if True, also append a back-link on each related note
      dry_run        -- if True, print what would change without writing
    """
    vault_path = normalize_path(args.path, "note")
    top = getattr(args, "top", 5) or 5

    related = find_related(client, vault_path, top=top)
    new_links = [
        f'"[[{strip_md(fname)}]]"'
        for fname, _snippet in related
    ]

    if getattr(args, "dry_run", False):
        print(f"Would set related: on {vault_path}:")
        for link in new_links:
            print(f"  {link}")
        return

    try:
        client.patch_frontmatter(vault_path, "related", new_links, operation="replace", create_if_missing=True)
    except ObsidianError as exc:
        if exc.fatal:
            raise
        raise SystemExit(f"Failed to update related: on {vault_path}: {exc}") from exc

    print(f"Updated related: on {vault_path} ({len(new_links)} links)")

    if getattr(args, "bidirectional", False):
        failed: list[str] = []
        for fname, _snippet in related:
            if append_related_link(client, fname, vault_path):
                print(f"  + backlink in {fname}")
            else:
                failed.append(fname)
        report_failed_backlinks(failed, len(related))
