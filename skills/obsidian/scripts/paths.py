"""paths.py — Slugs and new-path resolution, shared by every command that creates a name.

One model for the whole skill:

* **Existing paths are never changed.** Commands that read, search, or update a note
  (``read``, ``patch``, ``meta``, ``inject``, ``delete`` and so on) use the path exactly
  as given, so they work with vaults that don't follow the slug convention. ``rename``
  and ``move`` take the source as given and slugify only the new name or folder.
* **New names are slugified.** ``write``, ``append``, ``init``, and ``brain`` turn the
  parts of a path that don't exist yet into slugs. Folders and files that already
  exist keep their exact names, so writing to ``Projects/new idea`` in a vault with an
  existing ``Projects/`` folder creates ``Projects/new-idea.md``, not ``projects/``.

A slug is lowercase ASCII letters and digits joined by single hyphens. A leading
underscore on a folder name (``_meta``) is kept, because the vault uses it to mark
infrastructure folders.

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import re
import sys
import unicodedata

from .client import ObsidianError


def slugify(text: str, max_len: int | None = None) -> str:
    """Return *text* as a slug: ASCII, lowercase, runs of other characters become ``-``."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    if max_len is not None:
        slug = slug[:max_len].strip("-")
    return slug


# Extensions that mean "this is a file, not a title": Obsidian's own note, canvas, base, image,
# audio, video and PDF types, plus the plain attachments people drop in a vault. Names that
# are also titles (``Node.js``, ``ASP.NET``, ``Notion.so``, ``a.py``) and versions (``v2.0b``)
# stay off it. A file with any other extension gets ``.md`` appended; add its extension here.
FILE_EXTENSIONS = frozenset({
    "md", "canvas", "base",
    "png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "avif", "heic", "tif", "tiff",
    "mp3", "wav", "m4a", "ogg", "flac", "3gp",
    "mp4", "mov", "webm", "mkv", "ogv",
    "pdf", "txt", "json", "csv", "zip", "docx", "xlsx", "pptx",
})


def split_extension(name: str) -> tuple[str, str]:
    """Split *name* into ``(stem, extension)``; the extension is ``""`` when it has none.

    A dot and a name on ``FILE_EXTENSIONS`` (any case) is an extension. Anything else is
    part of the title: ``Node.js`` has no extension, so it becomes ``node-js.md``.
    """
    m = re.search(r"\.([A-Za-z0-9]+)$", name)
    if m and not name.startswith(".") and m.group(1).lower() in FILE_EXTENSIONS:
        return name[: m.start()], m.group(0)
    return name, ""


def slugify_segment(segment: str, *, keep_ext: bool = False) -> str:
    """Slugify one path segment, keeping a leading ``_`` and, if asked, its file extension."""
    prefix = "_" if segment.startswith("_") else ""
    ext = ""
    if keep_ext:
        segment, ext = split_extension(segment)
        ext = ext.lower()
    slug = slugify(segment)
    return f"{prefix}{slug}{ext}" if slug else f"{prefix}{ext}"


def checked_segment(segment: str, *, keep_ext: bool = False) -> str:
    """Slugify one new path segment, or stop when nothing is left of its name.

    Names with no ASCII letters or digits (``日本語``) slugify to nothing, which would
    write a hidden ``.md`` or a file at the wrong level.
    """
    stem = split_extension(segment)[0] if keep_ext else segment
    if not slugify(stem):
        raise SystemExit(
            f"No usable characters in {segment!r}: names need ASCII letters or digits. "
            "Pick a name that has some."
        )
    return slugify_segment(segment, keep_ext=keep_ext)


def notice(original: str, normalized: str, reason: str) -> None:
    """Tell the user (on stderr) when a path was changed."""
    if original.strip() != normalized:
        print(
            f"[obsidian] normalized path: {original!r} → {normalized!r} ({reason})",
            file=sys.stderr,
        )


def _existing_names(client, folder: str) -> set[str] | None:
    """Names inside *folder* (folders end with ``/``), or None if it doesn't exist (404).

    Any other error raises: a 500 must not read as "new folder", or a name would be
    slugified past a note that exists.
    """
    url = f"/vault/{folder}/" if folder else "/vault/"
    try:
        result = client.request("GET", url)
    except ObsidianError as e:
        if e.status == 404:
            return None
        raise
    if isinstance(result, dict):
        return set(result.get("files", []))
    return None


def resolve_new_path(client, path: str, kind: str = "note", *, original: str | None = None) -> str:
    """Slugify the parts of *path* that don't exist yet.

    *path* must already be normalized (see ``utils.normalize_path``). Segments that
    exist in the vault keep their exact names, and everything below the first missing
    segment is slugified. *original* is what the user typed, for the stderr notice
    (default: *path*).
    """
    original = path if original is None else original
    segments = path.rstrip("/").split("/")
    out: list[str] = []
    folder = ""
    exists = True

    for i, seg in enumerate(segments):
        last = i == len(segments) - 1
        if exists:
            names = _existing_names(client, folder)
            if names is not None and (seg in names or f"{seg}/" in names):
                out.append(seg)
                folder = f"{folder}/{seg}" if folder else seg
                continue
            exists = False
        out.append(checked_segment(seg, keep_ext=last and kind == "note"))

    result = "/".join(out) + ("/" if kind == "folder" else "")
    notice(original, result, "new name slugified" if result != path else "path normalized")
    return result


def join_path(parent: str, name: str) -> str:
    """``parent/name``, or just *name* when *parent* is the vault root (``""``)."""
    return f"{parent}/{name}" if parent else name


def resolve_destination_folder(client, raw: str, normalize) -> str:
    """The folder a move targets, without a trailing slash; ``""`` for the vault root.

    ``/``, ``.`` and ``./`` mean the root. Anything else is normalized with *normalize*
    (``utils.normalize_path``) and slugified where it doesn't exist yet. *normalize* is passed
    in because ``utils`` imports this module, so this module can't import it back.
    """
    if raw.strip().replace("\\", "/") in ("/", ".", "./"):
        return ""
    return resolve_new_path(client, normalize(raw, "folder"), "folder").rstrip("/")
