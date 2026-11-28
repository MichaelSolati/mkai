"""sections.py — Section-level vault commands for the Obsidian CLI skill.

Commands exported (registered in obsidian.py DISPATCH):
  inject, section-delete, section-rename, section-move
"""

from __future__ import annotations

import re
import sys

from . import links
from .client import ObsidianClient
from .paths import normalize_path
from .utils import iter_headings, resolve_content


# ---------------------------------------------------------------------------
# Low-level helpers: raw line I/O
# ---------------------------------------------------------------------------


class _Note:
    """A note's lines, with the line ending and final newline it was read with.

    Lines are split on ``\\n`` and keep any ``\\r``. ``new`` builds a line that matches the
    note's endings, and ``write`` puts back exactly what was read plus the edits.
    """

    def __init__(self, raw: str) -> None:
        self.final = raw.endswith("\n")
        self.lines = (raw[:-1] if self.final else raw).split("\n")
        self.cr = "\r" if "\r\n" in raw else ""
        if not self.final and self.cr:
            self.lines[-1] += self.cr  # the last line has no ending to carry the \r; write drops it again

    def new(self, text: str) -> str:
        return text + self.cr

    def splice(self, at: int, block: list[str]) -> None:
        """Insert *block* at *at*, with one blank line between it and each neighbour."""
        lead = [] if at == 0 or not self.lines[at - 1].strip() else [self.new("")]
        trail = [] if at >= len(self.lines) or not self.lines[at].strip() else [self.new("")]
        self.lines[at:at] = lead + block + trail


def _read_note(client: ObsidianClient, vault_path: str) -> _Note:
    """GET the file as text/markdown."""
    raw = client.request("GET", f"/vault/{vault_path}", accept="text/markdown")
    if not isinstance(raw, str):
        raise SystemExit(f"Could not read {vault_path!r} as text")
    return _Note(raw)


def _write_note(client: ObsidianClient, vault_path: str, note: _Note) -> None:
    """PUT the note back, ending it with a newline only if it had one."""
    text = "\n".join(note.lines)
    if note.final:
        text += "\n"
    elif note.cr and text.endswith("\r"):
        text = text[:-1]  # the last line of a note with no final newline has no ending
    client.request(
        "PUT",
        f"/vault/{vault_path}",
        body=text,
        content_type="text/markdown",
    )


# ---------------------------------------------------------------------------
# Core algorithm: find section bounds
# ---------------------------------------------------------------------------


def find_section_bounds(lines: list[str], heading: str) -> tuple[int, int]:
    """Return (start_idx, end_idx) for the section introduced by *heading*.

    Headings inside fenced code blocks and frontmatter are ignored. The match is a
    case-insensitive comparison of the trimmed title text. When several headings match,
    the first one wins (see ``_locate`` for the notice).

    The section runs from *start_idx* (the heading line) up to but not
    including the next heading whose level is <= the target level, or EOF.

    Returns (-1, -1) when the heading is not found.
    """
    target_level: int | None = None
    start = -1
    wanted = heading.strip().lower()

    for i, level, title in iter_headings(lines):
        if target_level is None:
            if title.lower() == wanted:
                target_level = level
                start = i
        elif level <= target_level:
            return (start, i)

    if start != -1:
        return (start, len(lines))
    return (-1, -1)


def _locate(lines: list[str], heading: str, label: str = "Heading") -> tuple[int, int]:
    """``find_section_bounds`` that exits when the heading is missing and warns on a duplicate."""
    start, end = find_section_bounds(lines, heading)
    if start == -1:
        hint = ""
        if re.match(r"#{1,6}\s", heading.strip()):
            hint = ". Give the heading text without the leading # characters"
        raise SystemExit(f"{label} not found: {heading!r}{hint}")
    wanted = heading.strip().lower()
    found = [i + 1 for i, _level, title in iter_headings(lines) if title.lower() == wanted]
    if len(found) > 1:
        print(
            f"[obsidian] {len(found)} headings match {heading!r} (lines {', '.join(map(str, found))}); "
            f"using the first.",
            file=sys.stderr,
        )
    return start, end


# ---------------------------------------------------------------------------
# cmd_inject
# ---------------------------------------------------------------------------


def cmd_inject(client: ObsidianClient, args) -> None:
    """Inject a content block before or after a named section.

    Positional/keyword args consumed from *args*:
      path       -- vault-relative note path
      heading    -- target section heading text (exact, case-insensitive)
      position   -- "before" | "after"
      content    -- inline content string (mutually exclusive with file)
      file       -- path to a file to read content from
    """
    vault_path = normalize_path(args.path, "note")
    content = resolve_content(args).rstrip("\n")

    note = _read_note(client, vault_path)
    start, end = _locate(note.lines, args.heading)

    insert_at = start if args.position == "before" else end
    note.splice(insert_at, [note.new(ln) for ln in content.replace("\r\n", "\n").split("\n")])

    _write_note(client, vault_path, note)
    print(f"Injected {args.position} [{args.heading}] in {vault_path}")


# ---------------------------------------------------------------------------
# cmd_section_delete
# ---------------------------------------------------------------------------


def cmd_section_delete(client: ObsidianClient, args) -> None:
    """Delete the named section (heading + all content until next same-level heading).

    args: path, heading
    """
    vault_path = normalize_path(args.path, "note")

    note = _read_note(client, vault_path)
    start, end = _locate(note.lines, args.heading)

    del note.lines[start:end]
    _write_note(client, vault_path, note)
    print(f"Deleted section [{args.heading}] ({end - start} lines) from {vault_path}")


# ---------------------------------------------------------------------------
# cmd_section_rename
# ---------------------------------------------------------------------------


def cmd_section_rename(client: ObsidianClient, args) -> None:
    """Rename a heading in place, preserving the leading ``#`` characters.

    args: path, from_heading (old text), to_heading (new text)
    """
    vault_path = normalize_path(args.path, "note")

    note = _read_note(client, vault_path)
    old_title = args.from_heading.strip()
    new_title = args.to_heading.strip()
    if not new_title:
        raise SystemExit("The new heading must not be empty.")
    if len(new_title.splitlines()) > 1:
        raise SystemExit("The new heading must be one line.")
    start, _end = _locate(note.lines, old_title)
    level = next(lvl for i, lvl, _t in iter_headings(note.lines) if i == start)
    setext = not note.lines[start].lstrip().startswith("#")  # the underline stays; only the text changes
    note.lines[start] = note.new(new_title if setext else "#" * level + " " + new_title)

    _write_note(client, vault_path, note)
    print(f"Renamed [{old_title}] → [{new_title}] in {vault_path}")

    # Links to the old title, in this note and the rest of the vault, would now point nowhere.
    changed, failed = links.rewrite_heading_links(client, vault_path, old_title, new_title)
    if changed:
        print(f"Updated heading links in {len(changed)} note(s).")
    for path in failed:
        print(f"  [warn] could not update heading links in: {path}", file=sys.stderr)


# ---------------------------------------------------------------------------
# cmd_section_move
# ---------------------------------------------------------------------------


def cmd_section_move(client: ObsidianClient, args) -> None:
    """Move a section to immediately after another section.

    args: path, heading (section to move), after_heading (insert point)
    """
    vault_path = normalize_path(args.path, "note")

    note = _read_note(client, vault_path)

    # Extract the source section, without its trailing blank lines
    src_start, src_end = _locate(note.lines, args.heading, "Source heading")
    after_start, _ = find_section_bounds(note.lines, args.after)
    if src_start <= after_start < src_end:
        raise SystemExit(f"Cannot move [{args.heading}] after [{args.after}]: that heading is inside the section being moved.")

    section = note.lines[src_start:src_end]
    while len(section) > 1 and not section[-1].strip():
        section.pop()
    del note.lines[src_start:src_end]

    # Find the after-heading in the modified list
    _after_start, after_end = _locate(note.lines, args.after, "Target heading")

    note.splice(after_end, section)

    _write_note(client, vault_path, note)
    print(f"Moved [{args.heading}] to after [{args.after}] in {vault_path}")
