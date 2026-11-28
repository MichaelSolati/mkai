"""search.py — Search and discovery commands for the Obsidian CLI skill.

Commands exported (registered in obsidian.py DISPATCH):
  search, context, relate, tags, dql, jsonlogic

Shared helper exported for use by other modules:
  find_related(client, path, *, exclude=None, top=10) -> list[tuple[str, str]]
"""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
from pathlib import Path

from .client import ObsidianClient, ObsidianError
from .dql import to_jsonlogic
from .paths import normalize_path
from .utils import frontmatter_end, append_related_link, print_note, report_failed_backlinks, strip_md


# ---------------------------------------------------------------------------
# simple_search — public helper (no command calls it; the tests do)
# ---------------------------------------------------------------------------

def simple_search(client, query: str, context_length: int = 100) -> list[dict]:
    """POST /search/simple/ — returns list of result dicts."""
    qs = urllib.parse.urlencode({"query": query, "contextLength": context_length})
    result = client.request_or("POST", f"/search/simple/?{qs}", default=[])
    return result if isinstance(result, list) else []


# ---------------------------------------------------------------------------
# JsonLogic helpers (lifted from obsidian.py)
# ---------------------------------------------------------------------------

def _run_jsonlogic(client: ObsidianClient, expr: dict) -> list | dict | str:
    """Execute a JsonLogic query and return raw results."""
    return client.request(
        "POST",
        "/search/",
        body=expr,
        content_type="application/vnd.olrapi.jsonlogic+json",
    )


def _print_query_results(result: list | dict | str) -> None:
    """Print query results (shared by dql and jsonlogic)."""
    if isinstance(result, list):
        for entry in result:
            print(f"  {entry.get('filename', '?')}")
            res = entry.get("result")
            if res and res is not True:
                print(f"    {json.dumps(res)}")
        print(f"\n{len(result)} result(s)")
    else:
        print(json.dumps(result, indent=2) if isinstance(result, dict) else result)


# ---------------------------------------------------------------------------
# find_related — two-pass ranking
# ---------------------------------------------------------------------------

MAX_TAG_QUERIES = 5  # one request per tag; more tags than this add requests, not signal

def find_related(
    client: ObsidianClient,
    path: str,
    *,
    exclude: list[str] | None = None,
    top: int = 10,
) -> list[tuple[str, str]]:
    """Return up to *top* notes related to *path* as (filename, snippet) pairs.

    Two-pass scoring:
      Pass 1 — search each tag on its own (score = max match score from /search/simple/).
      Pass 2 — search by title stem (score × 0.8).
    Merge by max score per filename; exclude *path* itself and *exclude* list.
    For each result, fetch first content line ≤ 80 chars as snippet.
    """
    exclude_set = {path} | set(exclude or [])

    # Read note metadata
    try:
        note = client.request(
            "GET",
            f"/vault/{path}",
            accept="application/vnd.olrapi.note+json",
        )
    except ObsidianError as e:
        if e.fatal:
            raise
        return []

    tags: list[str] = []
    if isinstance(note, dict):
        raw_tags = note.get("tags") or []
        tags = list(dict.fromkeys(t for t in (t.lstrip("#") for t in raw_tags if isinstance(t, str)) if t))

    scores: dict[str, float] = {}

    def _merge(query: str, weight: float) -> None:
        """Search *query* and keep the best weighted score per filename; a non-fatal error adds nothing."""
        qs = urllib.parse.urlencode({"query": query, "contextLength": 0})
        try:
            results = client.request("POST", f"/search/simple/?{qs}")
        except ObsidianError as e:
            if e.fatal:
                raise
            return
        if isinstance(results, list):
            for r in results:
                fn = r.get("filename", "")
                if fn and fn not in exclude_set:
                    scores[fn] = max(scores.get(fn, 0.0), float(r.get("score", 0)) * weight)

    # --- Pass 1: tag search, one query per tag (simple search has no OR) ---
    for tag in tags[:MAX_TAG_QUERIES]:
        _merge(tag, 1.0)

    # --- Pass 2: title-stem search (score × 0.8) ---
    stem = Path(path).stem
    # Strip leading YYYY-MM-DD- date prefix
    stem = re.sub(r"^\d{4}-\d{2}-\d{2}[-_]?", "", stem)
    stem = stem.replace("-", " ").replace("_", " ").strip()

    if len(stem) > 3:
        _merge(stem, 0.8)

    if not scores:
        return []

    # Sort descending by score, take top N
    ranked = sorted(scores.items(), key=lambda x: -x[1])[:top]

    # Fetch snippet for each result
    output: list[tuple[str, str]] = []
    for fn, _ in ranked:
        snippet = _fetch_snippet(client, fn)
        output.append((fn, snippet))

    return output


def _fetch_snippet(client: ObsidianClient, path: str, max_len: int = 80) -> str:
    """Return the first non-frontmatter, non-heading content line of at most max_len chars."""
    raw = client.request_or("GET", f"/vault/{path}", default="", accept="text/markdown")
    if not isinstance(raw, str):
        return ""

    lines = raw.splitlines()
    for line in lines[frontmatter_end(lines):]:
        stripped = line.strip()
        # Skip blank lines, headings and horizontal rules
        if stripped and stripped != "---" and not stripped.startswith("#"):
            return stripped[:max_len]

    return ""


# ---------------------------------------------------------------------------
# cmd_search
# ---------------------------------------------------------------------------

def cmd_search(
    client: ObsidianClient,
    args,
) -> None:
    """Fuzzy full-text search."""
    query = " ".join(args.query)
    context_length = getattr(args, "context_length", 100)
    in_folder = getattr(args, "in_folder", None)
    qs = urllib.parse.urlencode({"query": query, "contextLength": context_length})
    results = client.request("POST", f"/search/simple/?{qs}")
    if not isinstance(results, list):
        results = []
    if in_folder and in_folder.strip("/"):
        prefix = in_folder.strip("/") + "/"
        results = [r for r in results if r.get("filename", "").startswith(prefix)]
        where = f" in {prefix}"
    else:
        where = ""
    if not results:
        print(f"No results found{where}.")
        return
    for r in results:
        contexts = " ... ".join(
            m.get("context", "") for m in r.get("matches", []) if m.get("context")
        )
        print(f"  {r['filename']}  (score: {r['score']})")
        if contexts:
            print(f"    {contexts}")
    print(f"\n{len(results)} result(s)")


# ---------------------------------------------------------------------------
# cmd_context
# ---------------------------------------------------------------------------

def cmd_context(
    client: ObsidianClient,
    args,
) -> None:
    """Search + auto-read top results, with 'See also' section on the top hit."""
    query = " ".join(args.query)
    top_n = getattr(args, "top", 3)
    print(f'Searching for: "{query}"\n')

    qs = urllib.parse.urlencode({"query": query})
    results = client.request("POST", f"/search/simple/?{qs}")
    if not isinstance(results, list) or not results:
        print("No results found.")
        return

    top = results[:top_n]
    print(f"Found {len(results)} result(s), reading top {len(top)}:\n")

    top_hit_path: str | None = None

    for idx, r in enumerate(top):
        print("=" * 60)
        print(f"# {r['filename']}  (score: {r['score']})")
        print("=" * 60)
        try:
            note = client.request(
                "GET",
                f"/vault/{r['filename']}",
                accept="application/vnd.olrapi.note+json",
            )
            print_note(note)
        except ObsidianError as e:
            if e.fatal:
                raise
            print(f"  (Error reading: {e})")
        print()

        if idx == 0:
            top_hit_path = r["filename"]

    # "See also" section using find_related on the top hit
    if top_hit_path:
        related = find_related(
            client,
            top_hit_path,
            exclude=[r["filename"] for r in top],
            top=5,
        )

        if related:
            print("--- See also ---")
            for fn, snippet in related:
                suffix = f" — {snippet}" if snippet else ""
                print(f"  - [[{fn}]]{suffix}")
            print()


# ---------------------------------------------------------------------------
# cmd_relate
# ---------------------------------------------------------------------------

def cmd_relate(
    client: ObsidianClient,
    args,
) -> None:
    """Find related notes and optionally write them to the 'related' frontmatter field."""
    path = normalize_path(args.path, "note")
    top_n = getattr(args, "top", 10)
    dry_run = getattr(args, "dry_run", False)
    bidirectional = getattr(args, "bidirectional", False)

    print(f"Finding notes related to: {path}")
    related = find_related(client, path, top=top_n)

    if not related:
        print("No related notes found.")
        return

    print(f"Found {len(related)} related note(s):")
    for fn, snippet in related:
        suffix = f" — {snippet}" if snippet else ""
        print(f"  - [[{fn}]]{suffix}")

    if dry_run:
        print("\n(dry run — no changes written)")
        return

    # Build list of wikilinks for frontmatter — quoted so YAML stores as strings
    wikilinks = [f'"[[{strip_md(fn)}]]"' for fn, _ in related]
    try:
        client.patch_frontmatter(path, "related", wikilinks, operation="replace", create_if_missing=True)
    except ObsidianError as exc:
        if exc.fatal:
            raise
        raise SystemExit(f"Failed to update related: on {path}: {exc}") from exc
    print(f"Updated related: {len(wikilinks)} links")

    # Bidirectional: also add reverse links
    if bidirectional:
        failed = [fn for fn, _ in related if not append_related_link(client, fn, path)]
        report_failed_backlinks(failed, len(related))


# ---------------------------------------------------------------------------
# cmd_tags
# ---------------------------------------------------------------------------

def cmd_tags(
    client: ObsidianClient,
    args,
) -> None:
    """List all tags sorted by usage count: {count:4d}  #{tag}"""
    result = client.request("GET", "/tags/")
    tags = result.get("tags") if isinstance(result, dict) else None

    if not tags:
        print("No tags found in vault.")
        return

    if isinstance(tags, dict):
        sorted_tags = sorted(tags.items(), key=lambda t: t[1], reverse=True)
    else:
        # List-of-dicts form
        named = [t for t in tags if isinstance(t, dict) and "name" in t]
        sorted_tags = sorted(((t["name"], t.get("count", 0)) for t in named), key=lambda t: t[1], reverse=True)

    for tag, count in sorted_tags:
        print(f"  {count:4d}  #{tag}")


# ---------------------------------------------------------------------------
# cmd_dql
# ---------------------------------------------------------------------------

def cmd_dql(
    client: ObsidianClient,
    args,
) -> None:
    """Run a Dataview DQL query, with automatic fallback to JsonLogic."""
    query = " ".join(args.query)
    try:
        result = client.request(
            "POST",
            "/search/",
            body=query,
            content_type="application/vnd.olrapi.dataview.dql+txt",
        )
    except ObsidianError as e:
        # A 400 means the plugin can't run the query (Dataview missing or query unsupported)
        if e.status != 400:
            raise
        # Translate DQL → JsonLogic and retry
        expr, warnings = to_jsonlogic(query)
        print(
            "[warn] Dataview could not run this query (not installed, or the query is unsupported) — falling back to jsonlogic",
            file=sys.stderr,
        )
        print(
            f"       Translated: {json.dumps(expr)}",
            file=sys.stderr,
        )
        for w in warnings:
            print(f"       {w}", file=sys.stderr)
        print(
            "       Install Dataview for full DQL support: "
            "Settings → Community Plugins → 'Dataview'",
            file=sys.stderr,
        )
        print(file=sys.stderr)
        result = _run_jsonlogic(client, expr)

    _print_query_results(result)


# ---------------------------------------------------------------------------
# cmd_jsonlogic
# ---------------------------------------------------------------------------

def cmd_jsonlogic(
    client: ObsidianClient,
    args,
) -> None:
    """Run a JsonLogic filter expression across all vault notes."""
    try:
        expr = json.loads(args.expression)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON expression: {exc}") from None

    result = _run_jsonlogic(client, expr)
    _print_query_results(result)
