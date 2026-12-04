"""brain.py — Second-brain knowledge capture commands.

Commands exported (registered in DISPATCH):
  brain

Brain scope routing (see references/brain-notes.md):
  global          → global/{type_dir}/YYYY-MM-DD-{slug}.md
  <repo>          → projects/{repo}/{type_dir}/YYYY-MM-DD-{slug}.md
  <repo>/<branch> → projects/{repo}/branches/{branch}/YYYY-MM-DD-{slug}.md

Stdlib only.  Python 3.10+.
"""

from __future__ import annotations

import re
import urllib.parse
from datetime import date

from .client import BRAIN_TYPE_DIRS, ObsidianClient, ObsidianError
from .paths import checked_segment, slugify
from .utils import one_line, resolve_content, strip_md, yaml_quote
from . import index_manager

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


# A tag written bare in YAML; anything else is quoted. Kept out of the f-string below: Python 3.10 allows no backslash there.
_PLAIN_TAG = re.compile(r"[\w/-]+")


def normalize_brain_scope(scope: str) -> tuple[str, str, str]:
    """Validate and parse a brain ``--scope`` value.

    Returns ``(kind, repo, branch)`` where *kind* is one of
    ``"global"``, ``"repo"``, or ``"branch"``, and *branch* is ``""``
    for non-branch scopes.

    Raises
    ------
    SystemExit
        On empty, malformed, or reserved input.
    """
    scope = scope.strip()
    if not scope:
        raise SystemExit("--scope must not be empty")

    # New folders under projects/ follow the slug convention.
    parts = [slugify(part) for part in scope.split("/")]
    scope = "/".join(parts)
    if not all(parts):
        raise SystemExit(f"Invalid scope {scope!r}: a part of the scope is empty")

    if scope == "global":
        return ("global", "", "")

    if "/" in scope:
        repo, branch = scope.split("/", 1)
        if repo == "global":
            raise SystemExit(
                f"Invalid scope {scope!r}: 'global' is a reserved keyword, "
                "not a repo name. Use --scope global for cross-project entries."
            )
        return ("branch", repo, branch)

    return ("repo", scope, "")


def _brain_note_path(brain_type: str, title: str | None, scope: tuple[str, str, str]) -> str:
    """Return the vault path for a brain entry. *scope* is the parsed ``(kind, repo, branch)``."""
    kind, repo, branch = scope
    if title and title.strip():
        checked_segment(title)  # stops on a title like 日本語, which has nothing to slugify
        slug = slugify(title, max_len=50)
    else:
        slug = "untitled"
    today = date.today().isoformat()
    subdir = BRAIN_TYPE_DIRS[brain_type]

    if kind == "global":
        return f"global/{subdir}/{today}-{slug}.md"
    if kind == "branch":
        return f"projects/{repo}/branches/{branch}/{today}-{slug}.md"
    return f"projects/{repo}/{subdir}/{today}-{slug}.md"


def _unique_note_path(client, note_path: str) -> str:
    """Return *note_path*, or the first free ``-2``, ``-3``, ... variant. Never overwrites."""
    folder, _, name = note_path.rpartition("/")
    try:
        taken = {f.casefold() for f in client.list_folder(folder)}  # a vault may ignore case, so compare without it
    except ObsidianError as e:
        if e.status != 404:  # a folder that doesn't exist yet has nothing in it
            raise
        taken = set()
    candidate = name
    n = 2
    while candidate.casefold() in taken:
        candidate = f"{name[: -len('.md')]}-{n}.md"
        n += 1
    return f"{folder}/{candidate}"


def _is_index(path: str) -> bool:
    """Index files list notes, so they're noise as 'related' results."""
    return path.rsplit("/", 1)[-1] == "index.md" or path.startswith("_meta/")


def _find_related_for_brain(
    client: ObsidianClient,
    note_path: str,
    title: str | None,
    content: str,
) -> list[str]:
    """Find up to 3 related note filenames via simple search.

    Searches using:
    1. The title (if provided)
    2. The first 20 words of the content

    Returns a list of vault paths (excluding the note itself), capped at 3.
    """
    seen: set[str] = set()
    related_paths: list[str] = []

    queries: list[str] = []
    if title:
        queries.append(title)
    first_20 = " ".join(content.split()[:20])
    if first_20.strip():
        queries.append(first_20)

    for query in queries:
        query = query.strip()
        if not query:
            continue
        try:
            qs = urllib.parse.urlencode({"query": query, "contextLength": 0})
            results = client.request("POST", f"/search/simple/?{qs}")
            if not isinstance(results, list):
                continue
            for r in results:
                fname = r.get("filename", "") if isinstance(r, dict) else ""
                if fname and fname != note_path and fname not in seen and not _is_index(fname):
                    seen.add(fname)
                    related_paths.append(fname)
        except ObsidianError as e:
            if e.fatal:
                raise

    return related_paths[:3]


# ---------------------------------------------------------------------------
# cmd_brain
# ---------------------------------------------------------------------------


def cmd_brain(
    client: ObsidianClient,
    args,
) -> None:
    """Capture a scoped brain entry as a standalone linked vault note.

    Args consumed
    -------------
    args.type     : decision | pattern | mistake | question | learning
    args.scope    : required — "global", "<repo>", or "<repo>/<branch>"
    args.title    : optional display title
    args.tags     : optional comma-separated tags (overrides the type default)
    args.content  : optional content string (the --content flag)
    args.content_file : optional file to read content from
    """
    brain_type: str = args.type
    scope: str = args.scope
    title: str | None = args.title

    # Resolve content (optional for brain entries)
    content = resolve_content(args, required=False) or ""

    # Derive the note path
    kind, repo, branch = normalize_brain_scope(scope)
    note_path = _brain_note_path(brain_type, title, (kind, repo, branch))
    note_path = _unique_note_path(client, note_path)
    today_str = date.today().isoformat()

    # Find related notes
    related_filenames = _find_related_for_brain(client, note_path, title, content)

    # Resolve tags
    raw_tags = args.tags
    if raw_tags:
        tags = [one_line(t) for t in raw_tags.split(",") if t.strip()]
    else:
        tags = [brain_type]

    # Build frontmatter
    tags_yaml = "\n".join(f"  - {t if _PLAIN_TAG.fullmatch(t) else yaml_quote(t)}" for t in tags)

    related_stems = [strip_md(f) for f in related_filenames]
    if related_stems:
        related_yaml = "\n" + "\n".join(f'  - "[[{p}]]"' for p in related_stems)
    else:
        related_yaml = " []"

    display_title = one_line(title) if title and title.strip() else "Untitled"
    note_scope = "global" if kind == "global" else (f"{repo}/{branch}" if kind == "branch" else repo)

    frontmatter_lines = [
        "---",
        f"title: {yaml_quote(display_title)}",
        f"type: {brain_type}",
        f"scope: {note_scope}",
        f"created: {today_str}",
        f"updated: {today_str}",
        f"tags:\n{tags_yaml}",
        f"related:{related_yaml}",
        "---",
    ]
    frontmatter = "\n".join(frontmatter_lines)

    # Build body
    body_lines: list[str] = [
        frontmatter,
        "",
        f"# {display_title}",
        "",
        content,
        "",
    ]

    if related_stems:
        body_lines.append("")
        body_lines.append("## Related")
        for p in related_stems:
            body_lines.append(f"- [[{p}]]")
        body_lines.append("")

    full_content = "\n".join(body_lines)

    # Write the note
    client.write_file(note_path, full_content)

    # List the note in its folder's index.md, like every other note
    index_manager.best_effort(index_manager.index_add, client, note_path, display_title)

    # Rebuild vault index (best-effort)
    index_manager.rebuild_vault_index(client)

    # Output
    print(f"Saved: {note_path}")
    if related_stems:
        links_str = ", ".join(f"[[{p}]]" for p in related_stems)
        print(f"Related: {links_str}")
