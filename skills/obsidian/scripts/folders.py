"""folders.py — Folder-level vault commands for the Obsidian CLI skill.

Commands exported (registered in obsidian.py DISPATCH):
  folder-create, folder-delete, folder-rename, folder-move

Shared helper:
  folder_relocate(client, old_folder, new_folder) -> dict
"""

from __future__ import annotations

import posixpath
import sys
from datetime import date
from pathlib import Path

from .client import ObsidianClient, ObsidianError
from .paths import checked_segment, join_path, notice, resolve_destination_folder, resolve_new_path
from .utils import case_only, list_all_files, move_note, name_is_listed, normalize_path, note_exists, read_raw
from . import index_manager, links


def _attempt(action, *args) -> bool:
    """Run ``action(*args)``: True on success, False on a failure that only costs this file.

    Offline, TLS-pin and rejected-key errors (``.fatal``) propagate so the run stops.
    """
    try:
        action(*args)
    except ObsidianError as e:
        if e.fatal:
            raise
        return False
    except OSError:
        return False
    return True


def _failure_lines(headline: str, paths: list[str], retry: str = "") -> list[str]:
    """Format a failure list: *headline*, one indented path per line, then an optional retry sentence."""
    lines = [headline, *[f"  {path}" for path in paths]]
    if retry:
        lines.append(f"Fix the cause and run the same command again. It {retry} what is left.")
    return lines


def rebuild_index(client: ObsidianClient) -> None:
    """Refresh the vault index; a failure here never fails the command."""
    index_manager.rebuild_vault_index(client)

# ---------------------------------------------------------------------------
# Shared helper: folder_relocate
# ---------------------------------------------------------------------------


def folder_relocate(
    client: ObsidianClient,
    old_folder: str,
    new_folder: str,
    verb: str = "Moved",
    after_moves=None,
) -> dict:
    """Move every file under *old_folder* to *new_folder* using native MOVE.

    Moves notes and attachments alike. Nothing moves if any target already exists.

    Links to the moved files are rewritten before the folder indexes are filled: a vault that
    does not rewrite links itself would otherwise leave each new entry twice.

    Returns ``{"files": <moved count>, "failed": [<path>, ...], "moves": {old: new},
    "old_folder": <old_folder without a trailing slash>, "changed": [<notes with links rewritten>],
    "failed_links": [<notes whose links could not be rewritten>]}``.
    Raises SystemExit if no files are found under old_folder, or if a target exists. A fatal
    error stops the run after it reports what moved; *verb* names the move in that report, and
    *after_moves* (a no-argument callable) runs first, as the caller's own follow-up would have.
    """
    old_prefix = old_folder.rstrip("/")
    new_prefix = new_folder.rstrip("/")
    if old_prefix == new_prefix:
        raise SystemExit(f"{old_prefix}/ is already at that path.")
    if new_prefix.startswith(old_prefix + "/"):
        raise SystemExit(f"Can't move {old_prefix}/ into itself ({new_prefix}/).")

    all_files = _list_before_move(client, old_prefix)
    if not all_files:
        raise SystemExit(f"No files found under {old_prefix}/")

    plan = {old: new_prefix + old[len(old_prefix):] for old in all_files}
    # One listing of the destination covers every target. A case-only rename clashes only if the
    # parent lists both spellings; on a case-insensitive vault it holds one, and the listing would
    # find every file under the new spelling. Names compare without case, so a case-sensitive vault
    # that holds both A.md and a.md refuses a move onto either.
    same_file = case_only(old_prefix, new_prefix) and not name_is_listed(client, new_prefix, folder=True)
    taken = set() if same_file else {p.lower() for p in _list_before_move(client, new_prefix, f"Could not check whether {new_prefix}/ exists: ")}
    clashes = [new for new in plan.values() if new.lower() in taken]
    if clashes:
        shown = ", ".join(clashes[:3]) + (" ..." if len(clashes) > 3 else "")
        raise SystemExit(f"Nothing moved. These already exist: {shown}")

    moves: dict[str, str] = {}
    failed: list[str] = []

    try:
        for old_path, new_path in plan.items():
            if not _attempt(move_note, client, old_path, new_path):
                failed.append(old_path)
                continue

            moves[old_path] = new_path
    except ObsidianError:
        _report_interrupted(client, plan, moves)
        raise

    try:
        changed, failed_links = links.rewrite_links(client, moves) if moves else ([], [])
    except ObsidianError:
        # Every move is done; stopping here must not lose the report or the index entries.
        _index_moved(client, plan, moves, stop_on_error=True)
        if after_moves:
            after_moves()
        _print_moved(client, verb, old_prefix, new_prefix, len(moves), failed)
        raise
    _index_moved(client, plan, moves)
    return {"files": len(moves), "failed": failed, "moves": moves, "old_folder": old_prefix,
            "changed": changed, "failed_links": failed_links}


def _list_before_move(client: ObsidianClient, folder: str, context: str = "") -> list[str]:
    """List every file under *folder* before a move; any listing failure refuses the move.

    The error says nothing moved, and *context* says what was being checked. Fatal errors
    keep their own status and message.
    """
    try:
        return list_all_files(client, folder, strict=True)
    except ObsidianError as e:
        if e.fatal:
            raise
        raise ObsidianError(e.status, f"Nothing moved. {context}{e.message}") from None


def _index_moved(client: ObsidianClient, plan: dict[str, str], moves: dict[str, str], *, stop_on_error: bool = False) -> None:
    """Add the files that moved to their folder indexes, once every move has been tried.

    Adding a file creates its folder's ``index.md`` when none exists. So a folder whose own
    ``index.md`` has not moved yet is skipped: creating the destination index first would make
    the next run refuse to move the real one ("already exists"). When a later run does move
    that index, the files an earlier run left unindexed are added to it then. Best effort; with
    *stop_on_error* (the run is stopping on a fatal error) the first failure ends it.
    """
    pending = {new for old, new in plan.items() if old not in moves and new.endswith("/index.md")}
    moved = set(moves.values())
    todo = [new for new in moves.values() if new.rpartition("/")[0] + "/index.md" not in pending]
    try:
        for index_path in [new for new in moves.values() if new.endswith("/index.md")]:
            folder = index_path.rpartition("/")[0]
            todo += [p for p in (f"{folder}/{name}" for name in client.list_folder(folder) if not name.endswith("/")) if p not in moved]
    except Exception as e:  # noqa: BLE001
        index_manager.warn_swallowed(e)
        if stop_on_error:
            return
    for path in dict.fromkeys(todo):
        if not index_manager.best_effort(index_manager.index_add, client, path) and stop_on_error:
            return


def _report_interrupted(client: ObsidianClient, plan: dict[str, str], moves: dict[str, str]) -> None:
    """After a fatal error part way through a move: say what moved, fix links for those files, then index them.

    The caller re-raises the error, so the exit code stays 3, 4 or 5. A second error while
    fixing links or indexing is dropped, since the first one is the one to report.
    """
    left = [old for old in plan if old not in moves]
    headline = f"{len(moves)} of {len(plan)} file(s) moved before the error. These did not move:"
    print("\n".join(_failure_lines(headline, left, "moves")), file=sys.stderr)
    linked = bool(moves)
    if moves:
        try:
            changed, failed_links = links.rewrite_links(client, moves)
            if changed:
                print(f"Updated links in {len(changed)} note(s).")
            for path in failed_links:
                print(f"  [warn] could not update links in: {path}", file=sys.stderr)
        except ObsidianError:
            print("  [warn] links to the moved files were not updated", file=sys.stderr)
            linked = False
    _index_moved(client, plan, moves, stop_on_error=True)
    if linked:
        rebuild_index(client)


def remove_empty_folder(client: ObsidianClient, folder: str) -> None:
    """Remove *folder* once nothing is left in it.

    Obsidian keeps the directory after its files go. Deleting a directory is recursive,
    so this checks that it holds no files first.
    """
    try:
        if not list_all_files(client, folder, strict=True):
            client.delete_file(folder.rstrip("/"))
    except Exception as e:  # noqa: BLE001
        if isinstance(e, ObsidianError) and e.fatal:
            raise
        # any other failure: a listing that failed is not an empty folder


def prune_empty_folders(client: ObsidianClient, folder: str) -> list[str]:
    """Remove *folder*, then each parent in turn, while only an untouched stub index is left.

    A folder is removed when it holds nothing, or only an ``index.md`` the skill made
    (see ``index_manager.is_stub_index``). An index with your own writing stops the walk.
    Returns the folders it removed, deepest first.
    """
    removed: list[str] = []
    folder = folder.strip("/")
    while folder and folder != ".":
        try:
            files = list_all_files(client, folder, strict=True)
        except ObsidianError as e:
            if e.fatal:
                raise
            break  # can't tell what is in there, so leave it
        if files not in ([], [f"{folder}/index.md"]):
            break
        if files:
            text = read_raw(client, files[0])
            if text is None or not index_manager.is_stub_index(text):
                break
            client.delete_file(files[0])
        remove_empty_folder(client, folder)
        removed.append(folder)
        folder = posixpath.dirname(folder)
    return removed


def leftover_hint(client: ObsidianClient, folder: str, *, pruned: bool = False) -> str | None:
    """Return a one-line note when *folder* is left with nothing but its index, else None.

    With *pruned* set, the caller already tried ``--prune`` and the folder survived.
    """
    folder = folder.strip("/")
    if not folder or folder == ".":
        return None
    try:
        files = list_all_files(client, folder, strict=True)
    except ObsidianError as e:
        if e.fatal:
            raise
        return None
    if files == []:
        return f"Note: {folder}/ is now empty. Re-run with --prune to remove it, or use folder-delete."
    if files == [f"{folder}/index.md"]:
        text = read_raw(client, files[0]) or ""
        if index_manager.is_stub_index(text):
            return f"Note: {folder}/ now holds only its index. Re-run with --prune to remove it, or use folder-delete."
        return (
            f"Note: {folder}/ now holds only its index.md, which has your own writing, so "
            + ("it was kept." if pruned else "--prune would keep it.")
        )
    return None


def fix_links_after_move(client: ObsidianClient, moves: dict[str, str]) -> list[str]:
    """Rewrite links to moved files, report the count, then refresh the vault index.

    Returns the notes whose links could not be updated, each also named on stderr.
    """
    changed, failed_links = links.rewrite_links(client, moves)
    if changed:
        print(f"Updated links in {len(changed)} note(s).")
    for path in failed_links:
        print(f"  [warn] could not update links in: {path}", file=sys.stderr)
    rebuild_index(client)
    return failed_links


def _print_moved(client: ObsidianClient, verb: str, old_folder: str, new_folder: str, moved: int, failed: list[str]) -> None:
    """Say what moved; when nothing failed, remove the emptied old folder."""
    if failed:
        print(f"Moved {moved} of {moved + len(failed)} file(s): {old_folder}/ → {new_folder}/")
    else:
        print(f"{verb}: {old_folder}/ → {new_folder}/ ({moved} file(s))")
        remove_empty_folder(client, old_folder)


def _finish_relocate(client: ObsidianClient, result: dict, verb: str, old_folder: str, new_folder: str) -> None:
    """Report a move, fix links to the files that moved, and refresh the vault index.

    A file that did not move, or a note whose links could not be updated, makes the run
    partial: the rest is kept, every failure is listed on stderr, and the exit code is 1.
    """
    failed = result["failed"]
    _print_moved(client, verb, old_folder, new_folder, result["files"], failed)
    if result["changed"]:
        print(f"Updated links in {len(result['changed'])} note(s).")
    failed_links = result["failed_links"]
    rebuild_index(client)

    problems: list[str] = []
    if failed:
        problems += _failure_lines(f"{len(failed)} file(s) did not move:", failed, "moves")
    if failed_links:
        problems += _failure_lines(f"Links were not updated in {len(failed_links)} note(s). Edit them by hand:", failed_links)
    if problems:
        raise SystemExit("\n".join(problems))


# ---------------------------------------------------------------------------
# cmd_folder_create
# ---------------------------------------------------------------------------


def cmd_folder_create(client: ObsidianClient, args) -> None:
    """Create a new folder by writing an ``index.md`` stub inside it.

    The stub contains:
      - frontmatter: ``type: reference``, ``created``, ``updated``
      - a ``# Name`` heading derived from the folder basename

    Errors if the folder already exists (i.e. ``{folder}/index.md`` already
    readable).

    args: path
    """
    folder = resolve_new_path(client, normalize_path(args.path, "folder"), "folder").rstrip("/")
    index_path = f"{folder}/index.md"

    # Check existence
    if note_exists(client, index_path):
        raise SystemExit(f"Folder already exists: {folder}/")

    today = date.today().isoformat()
    name = index_manager.folder_title(Path(folder).name)
    content = (
        f"---\n"
        f"type: reference\n"
        f"created: {today}\n"
        f"updated: {today}\n"
        f"---\n"
        f"\n"
        f"# {name}\n"
    )

    client.request(
        "PUT",
        f"/vault/{index_path}",
        body=content,
        content_type="text/markdown",
    )

    # No index_add here: an index.md is never listed in its own folder's index.
    rebuild_index(client)

    print(f"Created: {folder}/")


# ---------------------------------------------------------------------------
# cmd_folder_delete
# ---------------------------------------------------------------------------


def cmd_folder_delete(client: ObsidianClient, args) -> None:
    """Delete a folder and all its contents.

    Without ``--force``, refuses to delete non-empty folders.
    Reports (but does not fix) any backlinks pointing at deleted files.

    args: path, force (bool)
    """
    folder = normalize_path(args.path, "folder").rstrip("/")
    force = getattr(args, "force", False)

    all_files = list_all_files(client, folder, strict=True)
    if not all_files:
        raise SystemExit(f"No files found under {folder}/")

    if not force:
        raise SystemExit(
            f"Folder not empty. Use --force to delete {folder}/ "
            f"and its {len(all_files)} file(s)."
        )

    # Collect backlinks before deleting
    broken = links.find_linking_notes(client, all_files)

    # Delete each file individually
    deleted = 0
    failed: list[str] = []
    for f in all_files:
        if _attempt(client.delete_file, f):
            deleted += 1
        else:
            failed.append(f)

    if not failed:
        remove_empty_folder(client, folder)
    else:
        # Only the files that are gone break a link.
        gone = [f for f in all_files if f not in failed]
        broken = links.find_linking_notes(client, gone) if gone else []
    rebuild_index(client)

    print(f"Deleted: {folder}/ ({deleted} file(s))")
    if broken:
        print(f"Warning — {len(broken)} note(s) now have broken links:")
        for b in broken:
            print(f"  - {b}")
    if failed:
        raise SystemExit("\n".join(_failure_lines(f"{len(failed)} file(s) were not deleted:", failed, "deletes")))


# ---------------------------------------------------------------------------
# cmd_folder_rename
# ---------------------------------------------------------------------------


def cmd_folder_rename(client: ObsidianClient, args) -> None:
    """Rename a folder within its current parent, then fix links to its files.

    The new name is slugified. Computes ``new_path = {parent}/{to}`` and calls ``folder_relocate``.

    args: path (old folder), to (new bare name)
    """
    old_folder = normalize_path(args.path, "folder").rstrip("/")
    if "/" in args.to.strip("/") or "\\" in args.to:
        raise SystemExit(
            f"--to must be a folder name only (no path separators); got: {args.to!r}\n"
            "Use 'folder-move' to relocate a folder."
        )
    new_name = checked_segment(normalize_path(args.to, "folder").rstrip("/"))

    new_folder = join_path(posixpath.dirname(old_folder), new_name)
    notice(args.to, new_folder, "new name slugified")

    def retitle() -> None:
        index_manager.retitle_folder_index(client, new_folder, Path(old_folder).name, new_name)

    result = folder_relocate(client, old_folder, new_folder, "Renamed", retitle)
    retitle()
    _finish_relocate(client, result, "Renamed", old_folder, new_folder)


# ---------------------------------------------------------------------------
# cmd_folder_move
# ---------------------------------------------------------------------------


def cmd_folder_move(client: ObsidianClient, args) -> None:
    """Move a folder under a new parent directory, then fix links to its files.

    Parent folders that don't exist yet are slugified; '/' moves it to the vault root. Computes
    ``new_path = {to}/{folder_name}`` and calls ``folder_relocate``.

    args: path (old folder), to (destination parent)
    """
    old_folder = normalize_path(args.path, "folder").rstrip("/")
    dest_parent = resolve_destination_folder(client, args.to, normalize_path)
    new_folder = join_path(dest_parent, Path(old_folder).name)

    result = folder_relocate(client, old_folder, new_folder)
    _finish_relocate(client, result, "Moved", old_folder, new_folder)
