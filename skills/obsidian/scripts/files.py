"""files.py — File-level vault commands for the Obsidian CLI skill.

Commands exported (registered in obsidian.py DISPATCH):
  read, write, append, patch, delete, rename, move, list, init, meta, toc
"""

from __future__ import annotations

import json
import posixpath
import sys
from datetime import date
from pathlib import Path

from .client import ObsidianClient, ObsidianError
from .paths import (
    checked_segment, join_path, notice, resolve_destination_folder, resolve_new_path, split_extension,
)
from .utils import (
    case_only, iter_headings, move_note, name_is_listed, normalize_path, note_exists, one_line,
    format_value, print_note, resolve_content, yaml_quote,
)
from . import folders, index_manager, links


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _is_new_file(client: ObsidianClient, path: str) -> bool:
    """Return True if path does not yet exist in the vault."""
    return not note_exists(client, path)


def _creation_path(client: ObsidianClient, raw: str, *, force: bool = False) -> tuple[str, bool]:
    """Resolve the path for a note that write, append, or init is about to create.

    Returns ``(path, exists)``. A path you typed that already exists is used as-is,
    so editing a note in place works. If your path doesn't exist but slugifying it
    lands on a note that does, the command stops instead of touching that note,
    unless *force* is set.
    """
    typed = normalize_path(raw, "note", notify=False)
    path = resolve_new_path(client, typed, original=raw)  # one notice for the whole change
    exists = not _is_new_file(client, path)
    if exists and path != typed and not force:
        raise SystemExit(
            f"{typed!r} would write to {path}, which already exists.\n"
            f"Use {path!r} to update that note, pass --force to overwrite it, "
            "or pick a different name."
        )
    return path, exists


def _index_new_note(client: ObsidianClient, path: str) -> None:
    """Add a new note to its folder index and refresh the vault index.

    Failures never fail the command. Offline, TLS pin and key errors print one stderr warning.
    """
    index_manager.best_effort(index_manager.index_add, client, path)
    folders.rebuild_index(client)


def _parse_meta_value(val: str):
    """Parse a meta --set value: list / bool / int / string."""
    # List: [a,b,c]
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [item.strip() for item in inner.split(",")]
    # Boolean
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    # Integer
    try:
        return int(val)
    except ValueError:
        pass
    return val


# ---------------------------------------------------------------------------
# cmd_read
# ---------------------------------------------------------------------------

def cmd_read(
    client: ObsidianClient,
    args,
) -> None:
    """Read a note (with optional heading/frontmatter filter or document map)."""

    if args.map:
        result = client.read_document_map(normalize_path(args.path, "note"))
        print(json.dumps(result, indent=2))
    elif getattr(args, "heading", None):
        result = client.read_subpart(normalize_path(args.path, "note"), "heading", args.heading)
        print_note(result)
    elif getattr(args, "frontmatter", None):
        result = client.read_subpart(normalize_path(args.path, "note"), "frontmatter", args.frontmatter)
        # frontmatter field returns a plain value — print as JSON
        print(json.dumps(result, indent=2, default=str))
    else:
        note = client.read_note_json(normalize_path(args.path, "note"))
        print_note(note)


# ---------------------------------------------------------------------------
# cmd_write
# ---------------------------------------------------------------------------

def cmd_write(
    client: ObsidianClient,
    args,
) -> None:
    """Create a note, or update one at the exact path you give. Slug collisions need --force."""
    content = resolve_content(args)
    path, exists = _creation_path(client, args.path, force=getattr(args, "force", False))

    client.request("PUT", f"/vault/{path}", body=content, content_type="text/markdown")
    print(f"Written: {path}")

    if not exists:
        _index_new_note(client, path)


# ---------------------------------------------------------------------------
# cmd_append
# ---------------------------------------------------------------------------

def cmd_append(
    client: ObsidianClient,
    args,
) -> None:
    """Append content to a note."""
    content = resolve_content(args)
    path, exists = _creation_path(client, args.path, force=getattr(args, "force", False))

    client.request("POST", f"/vault/{path}", body=content, content_type="text/markdown")
    print(f"Appended to: {path}")

    if not exists:
        _index_new_note(client, path)


# ---------------------------------------------------------------------------
# cmd_patch
# ---------------------------------------------------------------------------

def cmd_patch(
    client: ObsidianClient,
    args,
) -> None:
    """Targeted insert/replace within a note using a JSON instruction body."""
    path = normalize_path(args.path, "note")
    content = resolve_content(args, required=False)

    target = args.target
    if args.target_type == "heading":
        # The API wants every heading level from the top: "Alpha" under "Top" is ["Top", "Alpha"].
        target = client.resolve_heading(path, args.target, must_exist=not args.create_if_missing)

    instruction = {
        "targetType": args.target_type,
        "target": target,
        "operation": args.operation,
        "createTargetIfMissing": args.create_if_missing,
    }
    # frontmatter uses value (typed JSON), heading/block uses content (markdown string)
    if args.target_type == "frontmatter":
        # try to parse as JSON for typed values, fall back to string
        try:
            instruction["value"] = json.loads(content) if content else None
        except (json.JSONDecodeError, TypeError):
            instruction["value"] = content
    else:
        instruction["content"] = content or ""

    client.patch_instruction(path, instruction)
    print(f"Patched: {path} [{args.target_type}:{args.target}]")


# ---------------------------------------------------------------------------
# cmd_delete
# ---------------------------------------------------------------------------

def cmd_delete(
    client: ObsidianClient,
    args,
) -> None:
    """Delete a note; report backlinks but do not auto-fix them."""
    path = normalize_path(args.path, "note")
    dry_run = getattr(args, "dry_run", False)

    # The command drops the note's own folder-index entry, so that is not one to review.
    backlinks_found = [
        (note, no, text) for note, no, text in links.find_link_lines(client, [path])
        if not index_manager.is_own_entry(path, note, text)
    ]

    if backlinks_found:
        print(f"Backlinks pointing at {path} (manual review needed):")
        for bl_file, bl_line, bl_text in backlinks_found:
            print(f"  {bl_file}:{bl_line}  {bl_text}")

    if dry_run:
        print(f"Would delete: {path}")
        return

    client.request("DELETE", f"/vault/{path}")
    print(f"Deleted: {path}")

    index_manager.best_effort(index_manager.index_remove, client, path)
    _report_leftover_folder(client, path, getattr(args, "prune", False))
    folders.rebuild_index(client)


# ---------------------------------------------------------------------------
# Move and rename helpers
# ---------------------------------------------------------------------------

def _ensure_free(client: ObsidianClient, new_path: str, old_path: str) -> None:
    """Stop before a move or rename would land on a different, existing note."""
    if new_path == old_path:
        raise SystemExit(f"{old_path} is already at that path.")
    if case_only(old_path, new_path):
        # On a case-insensitive vault this is the same file, so only an exact listed name is a clash.
        taken = name_is_listed(client, new_path)
    else:
        taken = not _is_new_file(client, new_path)
    if taken:
        raise SystemExit(f"{new_path} already exists. Pick a different name, or delete it first.")


def _report_leftover_folder(client: ObsidianClient, note_path: str, prune: bool) -> None:
    """After a note leaves its folder, remove the folder if asked to, or say it is nearly empty."""
    parent = posixpath.dirname(note_path)
    if not parent:
        return
    try:
        if prune:
            removed = folders.prune_empty_folders(client, parent)
            for folder in removed:
                print(f"Removed empty folder: {folder}/")
            if not removed:
                kept = folders.leftover_hint(client, parent, pruned=True)
                if kept and "your own writing" in kept:
                    print(kept)
        else:
            hint = folders.leftover_hint(client, parent)
            if hint:
                print(hint)
    except Exception as e:  # noqa: BLE001
        if isinstance(e, ObsidianError) and e.fatal:
            raise
        # a hint or a prune that failed for any other reason is not worth failing the command


def _after_move(client: ObsidianClient, moves: dict[str, str]) -> None:
    """Fix links to moved notes, then refresh the indexes, and report what changed."""
    folders.fix_links_after_move(client, moves)


# ---------------------------------------------------------------------------
# cmd_rename
# ---------------------------------------------------------------------------

def cmd_rename(
    client: ObsidianClient,
    args,
) -> None:
    """Rename a note within its current folder, then fix links to it.

    --to must be a bare filename (no path separator). The new name is slugified
    and keeps its extension. When it has none, a note gets ``.md`` and an attachment
    keeps its own extension.
    """
    old_path = normalize_path(args.path, "note")
    to_name: str = args.to

    if "/" in to_name or "\\" in to_name:
        raise SystemExit(
            f"--to must be a filename only (no path separators); got: {to_name!r}\n"
            "Use 'move' to relocate a note to a different folder."
        )

    src_ext = split_extension(old_path)[1]
    if src_ext.lower() != ".md" and not split_extension(to_name)[1]:
        to_name += src_ext  # a bare name on an attachment keeps its extension
    new_name = checked_segment(normalize_path(to_name, "note"), keep_ext=True)
    parent = posixpath.dirname(old_path)
    new_path = join_path(parent, new_name)
    notice(join_path(parent, to_name), new_path, "new name slugified")
    _ensure_free(client, new_path, old_path)

    move_note(client, old_path, new_path)
    index_manager.best_effort(index_manager.index_update_entry, client, old_path, new_path)

    print(f"Renamed: {old_path} → {new_path}")
    _after_move(client, {old_path: new_path})


# ---------------------------------------------------------------------------
# cmd_move
# ---------------------------------------------------------------------------

def cmd_move(
    client: ObsidianClient,
    args,
) -> None:
    """Move a note to a different folder, then fix links to it.

    --to is the destination folder (e.g. 'projects/my-repo', or '/' for the vault root).
    Folders that don't exist yet are slugified, and the file keeps its name.
    """
    old_path = normalize_path(args.path, "note")
    to_folder = resolve_destination_folder(client, args.to, normalize_path)
    new_path = join_path(to_folder, Path(old_path).name)
    _ensure_free(client, new_path, old_path)
    if _is_new_file(client, old_path):
        raise SystemExit(f"{old_path} not found.")

    # Obsidian rewrites links as it moves, including the entry in the old folder's index,
    # so take that entry out first.
    index_manager.best_effort(index_manager.index_remove, client, old_path)
    try:
        client.move_file(old_path, new_path)
    except BaseException:
        index_manager.best_effort(index_manager.index_add, client, old_path)
        raise
    index_manager.best_effort(index_manager.index_add, client, new_path)

    print(f"Moved: {old_path} → {new_path}")
    _report_leftover_folder(client, old_path, getattr(args, "prune", False))
    _after_move(client, {old_path: new_path})


# ---------------------------------------------------------------------------
# cmd_list
# ---------------------------------------------------------------------------

def cmd_list(
    client: ObsidianClient,
    args,
) -> None:
    """List files in the vault root or a sub-folder."""
    if getattr(args, "folder", None):
        folder = normalize_path(args.folder, "folder")
        api_path = f"/vault/{folder}"
    else:
        api_path = "/vault/"

    try:
        result = client.request("GET", api_path)
    except ObsidianError as e:
        if e.status == 404 and getattr(args, "folder", None):
            raise SystemExit(f"Folder not found: {args.folder.strip('/')}/") from None
        raise
    if isinstance(result, dict) and "files" in result:
        for f in result["files"]:
            print(f"  {f}")
        print(f"\n{len(result['files'])} file(s)")
    else:
        print(json.dumps(result, indent=2))


# ---------------------------------------------------------------------------
# cmd_init
# ---------------------------------------------------------------------------

def cmd_init(
    client: ObsidianClient,
    args,
) -> None:
    """Create a note with standardized frontmatter.

    Emits only: title, type, created, updated, status, related.
    Content body comes from --content / --file (optional).
    """
    today = date.today().isoformat()
    force = getattr(args, "force", False)
    path, exists = _creation_path(client, args.path, force=force)
    if exists and not force:
        raise SystemExit(
            f"{path} already exists. Use write to replace it, "
            "meta to change its frontmatter, or pass --force to overwrite it."
        )

    # Derive title from filename when not supplied
    title = one_line(getattr(args, "title", None) or "") or index_manager.title_from_path(path)

    doc_type = getattr(args, "note_type", "note") or "note"
    status = getattr(args, "status", "draft") or "draft"

    fm_lines = [
        "---",
        f"title: {yaml_quote(title)}",
        f"type: {doc_type}",
        f"created: {today}",
        f"updated: {today}",
        f"status: {status}",
        "related: []",
        "---",
    ]

    # Resolve optional body content (not required for init)
    body = resolve_content(args, required=False) or ""

    content = "\n".join(fm_lines) + f"\n\n# {title}\n\n{body}"

    client.request("PUT", f"/vault/{path}", body=content, content_type="text/markdown")
    print(f"Initialized: {path} (type: {doc_type}, status: {status})")

    if not exists:
        _index_new_note(client, path)


# ---------------------------------------------------------------------------
# cmd_meta
# ---------------------------------------------------------------------------

def cmd_meta(
    client: ObsidianClient,
    args,
) -> None:
    """Inspect or bulk-update frontmatter fields.

    --set KEY=VALUE ...: for each pair, PATCH the frontmatter field with the
      parsed value (list / bool / int / string) and also bump 'updated' to today.
    --show: print all frontmatter.
    """
    path = normalize_path(args.path, "note")

    if getattr(args, "set", None):
        for kv in (args.set or []):
            if "=" not in kv:
                print(f"Skipping invalid --set value: {kv!r}", file=sys.stderr)
                continue
            key, _, raw_val = kv.partition("=")
            key = key.strip()
            # parse value: try JSON types, fall back to string
            val = _parse_meta_value(raw_val.strip())
            client.patch_frontmatter(path, key, val)
            print(f"Set {key}={val!r}")

        # auto-bump updated
        client.patch_frontmatter(path, "updated", str(date.today()))
        print(f"Set updated={str(date.today())!r}")
        print(f"\nUpdated: {path}")

    if getattr(args, "show", False) or not getattr(args, "set", None):
        note = client.request(
            "GET", f"/vault/{path}",
            accept="application/vnd.olrapi.note+json",
        )
        fm = note.get("frontmatter", {}) if isinstance(note, dict) else {}
        if not fm:
            print(f"No frontmatter found in {path}")
            return

        print(f"Frontmatter for {path}:")
        for key, val in fm.items():
            print(f"  {key}: {format_value(val)}")


# ---------------------------------------------------------------------------
# cmd_toc
# ---------------------------------------------------------------------------

def cmd_toc(
    client: ObsidianClient,
    args,
) -> None:
    """Print the heading outline (table of contents) for a note.

    Output format per line:
      L{line_num}   {'  ' * (level-1)}{hashes} {title}
    """
    path = normalize_path(args.path, "note")
    raw = client.request("GET", f"/vault/{path}", accept="text/markdown")
    if not isinstance(raw, str):
        print("(no content)")
        return

    found = False
    for i, level, title in iter_headings(raw.splitlines()):
        print(f"  L{i + 1} {'  ' * (level - 1)}{'#' * level} {title}")
        found = True

    if not found:
        print(f"No headings found in {path}")
