#!/usr/bin/env python3
"""One index convention: <folder>/index.md. Brain notes use it, and --prune removes spent folders."""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
from helpers import assert_eq, assert_in, assert_not_in, harness_full, harness_with_port
from scripts import files, folders, index_manager, utils
from scripts.client import FATAL_STATUSES, ObsidianClient, ObsidianError
from scripts.index_manager import is_stub_index

TESTS: list[tuple[str, ...]] = []


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def saved(r) -> str:
    return re.search(r"Saved: (\S+)", r.stdout).group(1)


@test("brain: notes are listed in the folder's index.md, and no sibling index file is made")
def _():
    with harness_full() as (run, _seed):
        repo = saved(run("brain", "decision", "--scope", "my-repo", "--title", "Use JWT", "--content", "x"))
        glob = saved(run("brain", "learning", "--scope", "global", "--title", "A lesson", "--content", "y"))
        branch = saved(run("brain", "pattern", "--scope", "my-repo/feat-x", "--title", "Branch idea", "--content", "z"))
        for note, index, title in (
            (repo, "projects/my-repo/decisions/index.md", "Use JWT"),
            (glob, "global/learnings/index.md", "A lesson"),
            (branch, "projects/my-repo/branches/feat-x/index.md", "Branch idea"),
        ):
            assert_in(f"[[{note[:-3]}|{title}]]", run("read", index).stdout)
        for legacy in ("projects/my-repo/decisions.md", "global/learnings.md", "projects/my-repo/branches/feat-x/notes.md"):
            assert run("read", legacy, expect_ok=False).returncode != 0, legacy


@test("brain: two notes with one title get two entries, and an index is never 'related'")
def _():
    with harness_full() as (run, _seed):
        first = saved(run("brain", "decision", "--scope", "r", "--title", "Same", "--content", "alpha"))
        second_run = run("brain", "decision", "--scope", "r", "--title", "Same", "--content", "alpha")
        second = saved(second_run)
        index = run("read", "projects/r/decisions/index.md").stdout
        assert_in(f"[[{first[:-3]}|Same]]", index)
        assert_in(f"[[{second[:-3]}|Same]]", index)
        assert_not_in("index]]", second_run.stdout)


@test("vault map: links each type folder's index once")
def _():
    with harness_full() as (run, _seed):
        run("brain", "decision", "--scope", "r", "--title", "T", "--content", "x")
        run("brain", "learning", "--scope", "global", "--title", "G", "--content", "y")
        out = run("index-update", "--dry-run").stdout
        assert_eq(out.count("[[projects/r/decisions/index|Decisions]]"), 1, out)
        assert_in("[[global/learnings/index|Learnings]]", out)
        assert_not_in("decisions.md", out)


@test("is_stub_index: only a heading, or nothing, counts as a stub")
def _():
    assert is_stub_index("# Notes\n")
    assert is_stub_index("---\ntype: reference\n---\n\n# Area\n")
    assert is_stub_index("")
    assert not is_stub_index("# Notes\n- [[a|A]]\n")
    assert not is_stub_index("# Notes\n\nSome overview I wrote.\n")
    assert not is_stub_index("# One\n# Two\n")


@test("is_stub_index: reads frontmatter like the rest of the skill (a ... closer, CRLF, trailing spaces)")
def _():
    assert is_stub_index("---\ntype: reference\n...\n\n# Area\n")
    assert is_stub_index("---\r\ntype: reference\r\n---\r\n\r\n# Area\r\n")
    assert is_stub_index("--- \ntype: reference\n---\n# Area\n")
    assert not is_stub_index("---\ntags: [a]\n...\n# Area\n")
    assert not is_stub_index("---\ntype: reference\n# Area\n")


@test("delete: without --prune the folder stays and a hint says so")
def _():
    with harness_full() as (run, _seed):
        run("write", "area/only", "--content", "x")
        r = run("delete", "area/only.md")
        assert_in("--prune", r.stdout)
        assert run("read", "area/index.md").returncode == 0


@test("delete --prune: removes the folder, and an empty parent, when only a stub index is left")
def _():
    with harness_full() as (run, _seed):
        run("write", "top/mid/only", "--content", "x")
        r = run("delete", "top/mid/only.md", "--prune")
        assert_in("Removed empty folder: top/mid/", r.stdout)
        assert_in("Removed empty folder: top/", r.stdout)
        assert run("read", "top/mid/index.md", expect_ok=False).returncode != 0


@test("delete --prune: keeps a folder that has other notes, or an index with your own writing")
def _():
    with harness_full() as (run, seed):
        run("write", "busy/a", "--content", "x")
        run("write", "busy/b", "--content", "y")
        r = run("delete", "busy/a.md", "--prune")
        assert_not_in("Removed", r.stdout)
        assert_in("y", run("read", "busy/b.md").stdout)

        seed({"mine/index.md": "# Mine\n\nMy own overview.\n", "mine/n.md": "n"})
        r = run("delete", "mine/n.md", "--prune")
        assert_not_in("Removed", r.stdout)
        assert_in("your own writing", r.stdout)
        assert_in("My own overview", run("read", "mine/index.md").stdout)


@test("move --prune: cleans up the source folder, and the destination keeps the note")
def _():
    with harness_full() as (run, _seed):
        run("write", "src/only", "--content", "x")
        r = run("move", "src/only.md", "--to", "dst", "--prune")
        assert_in("Removed empty folder: src/", r.stdout)
        assert_in("x", run("read", "dst/only.md").stdout)
        assert_in("[[dst/only|", run("read", "dst/index.md").stdout)


@test("move: the old folder's index drops the note even though Obsidian rewrites links on a move")
def _():
    with harness_full() as (run, _seed):
        run("write", "box/stay", "--content", "x")
        run("write", "box/go", "--content", "y")
        run("move", "box/go.md", "--to", "elsewhere")
        old = run("read", "box/index.md").stdout
        assert_in("[[box/stay|", old)
        assert_not_in("go", old.split("---", 1)[-1])
        assert_in("[[elsewhere/go|", run("read", "elsewhere/index.md").stdout)


@test("move: a failed move puts the index entry back")
def _():
    with harness_full() as (run, seed):
        run("write", "box2/stay", "--content", "x")
        seed({"other/target.md": "taken"})
        run("write", "box2/go", "--content", "y")
        seed({"other/go.md": "taken"})
        r = run("move", "box2/go.md", "--to", "other", expect_ok=False)
        assert r.returncode != 0
        assert_in("[[box2/go|", run("read", "box2/index.md").stdout)


@test("skill-ignore: patterns keep paths out of the folder index, and a folder pattern leaves the vault map")
def _():
    with harness_full() as (run, seed):
        seed({"_meta/skill-ignore.md": "---\ntype: skill-config\n---\n# a comment\ndrafts/\n*.tmp\nscratch.md\n  indented-is-ignored\n"})
        run("write", "drafts/one", "--content", "x")
        run("write", "work/keep", "--content", "x")
        run("write", "work/file.tmp", "--content", "x")
        run("write", "work/scratch", "--content", "x")
        assert run("read", "drafts/index.md", expect_ok=False).returncode != 0
        index = run("read", "work/index.md").stdout
        assert_in("[[work/keep|", index)
        assert_not_in("file.tmp", index)
        assert_not_in("scratch", index)
        assert_not_in("indented-is-ignored", index)
        out = run("index-update", "--dry-run").stdout
        assert_in("## Work", out)
        assert_not_in("## Drafts", out)


@test("root-level notes and --prune: nothing to remove, no error")
def _():
    with harness_full() as (run, _seed):
        run("write", "rootnote", "--content", "x")
        r = run("delete", "rootnote.md", "--prune")
        assert r.returncode == 0
        assert_not_in("Removed", r.stdout)


# -- in-process vault ---------------------------------------------------------

class StubClient(ObsidianClient):
    """An in-memory vault. ``fail`` maps (METHOD, path) to a status; ``log`` records every call."""

    def __init__(self, vault: dict[str, str] | None = None) -> None:
        self.vault = dict(vault or {})
        self.fail: dict[tuple[str, str], int] = {}
        self.log: list[tuple[str, str]] = []

    def _children(self, folder: str) -> list[str]:
        prefix = f"{folder}/" if folder else ""
        names: set[str] = set()
        for p in self.vault:
            if p.startswith(prefix):
                head, sep, _ = p[len(prefix):].partition("/")
                names.add(head + sep)
        return sorted(names, reverse=True)  # unsorted on purpose: callers must sort

    def request(self, method, path, *, body=None, headers=None, accept="application/json", **kw):
        rel = path[len("/vault/"):]
        self.log.append((method, rel))
        status = self.fail.get((method, rel))
        if status:
            raise ObsidianError(status, f"stub failure {status}")
        if method == "GET" and (rel == "" or rel.endswith("/")):
            kids = self._children(rel.rstrip("/"))
            if not kids and rel:
                raise ObsidianError(404, "not found")
            return {"files": kids}
        if method == "GET":
            if rel not in self.vault:
                raise ObsidianError(404, "not found")
            return self.vault[rel]
        if method == "PUT":
            self.vault[rel] = body
        elif method == "POST":
            self.vault[rel] = self.vault.get(rel, "") + body
        return {}

    def writes(self) -> list[tuple[str, str]]:
        return [e for e in self.log if e[0] != "GET"]


def stub(vault: dict[str, str] | None = None, ignore: str = "") -> StubClient:
    utils._skill_ignore_cache = None
    return StubClient({"_meta/skill-ignore.md": ignore, **(vault or {})})


def _patterns(text: str) -> list[str]:
    """The active patterns the public loader reads from a vault's _meta/skill-ignore.md."""
    c = stub(ignore=text)
    try:
        return utils.load_skill_ignore(c)
    finally:
        utils._skill_ignore_cache = None


def quiet(fn):
    """Run fn, return its stderr."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        fn()
    return err.getvalue()


# -- E1: only a real 404 means "no index yet" ------------------------------

@test("index_add: a 404 on the index creates a stub with the entry")
def _():
    c = stub()
    index_manager.index_add(c, "notes/a.md")
    assert_eq(c.vault["notes/index.md"], "# Notes\n\n- [[notes/a|A]]\n")


@test("index_add: an unreadable index (500) is left alone, with a warning")
def _():
    hand = "# My Notes\n\nintro prose\n\n- [[notes/a|A]]\n"
    c = stub({"notes/index.md": hand})
    c.fail[("GET", "notes/index.md")] = 500
    err = quiet(lambda: index_manager.index_add(c, "notes/b.md"))
    assert_eq(c.vault["notes/index.md"], hand)
    assert_eq([w for w in c.writes() if w[1] == "notes/index.md"], [])
    assert_in("[obsidian] Index not updated", err)


@test("index_add: fatal read errors on the index are raised, not written over")
def _():
    for status in FATAL_STATUSES:
        c = stub({"notes/index.md": "# N\n"})
        c.fail[("GET", "notes/index.md")] = status
        try:
            index_manager.index_add(c, "notes/b.md")
        except ObsidianError as e:
            assert_eq(e.status, status)
        else:
            raise AssertionError(f"status {status} was swallowed")
        assert_eq([w for w in c.writes() if w[1] == "notes/index.md"], [])


# -- E2/E5: index_remove only drops index entries --------------------------

@test("index_remove: prose that mentions the note survives, and the entry goes")
def _():
    c = stub({"notes/index.md": "# N\n\nSee [[notes/a]] and [[notes/b]] together.\n- [[notes/a|A]]\n- [[notes/b|B]]\n"})
    index_manager.index_remove(c, "notes/a.md")
    assert_eq(c.vault["notes/index.md"], "# N\n\nSee [[notes/a]] and [[notes/b]] together.\n- [[notes/b|B]]\n")


@test("index_remove: matching is exact, so notes/a leaves notes/ab")
def _():
    c = stub({"notes/index.md": "# N\n- [[notes/ab|AB]]\n- [[notes/a|A]]\n- [[notes/a#h|A]]\n"})
    index_manager.index_remove(c, "notes/a.md")
    assert_eq(c.vault["notes/index.md"], "# N\n- [[notes/ab|AB]]\n")


@test("index_remove: a list item with other text beside the link is left alone")
def _():
    text = "# N\n- [[notes/a]] and also [[notes/b]]\n- [[notes/a]] - my favorite\n"
    c = stub({"notes/index.md": text})
    index_manager.index_remove(c, "notes/a.md")
    assert_eq(c.vault["notes/index.md"], text)


@test("index_remove: hand-written [[a]] and [[notes/a.md]] entries are removed too, other folders' [[a]] are not touched")
def _():
    c = stub({"notes/index.md": "# N\n* [[a]]\n+ [[notes/a.md|A]]\n- [[notes/ab]]\n"})
    index_manager.index_remove(c, "notes/a.md")
    assert_eq(c.vault["notes/index.md"], "# N\n- [[notes/ab]]\n")


@test("index_remove: a CRLF index keeps its line endings")
def _():
    c = stub({"notes/index.md": "# N\r\n- [[notes/a|A]]\r\n- [[notes/b|B]]\r\n"})
    index_manager.index_remove(c, "notes/a.md")
    assert_eq(c.vault["notes/index.md"], "# N\r\n- [[notes/b|B]]\r\n")


@test("index_add: [[a]] and [[notes/a.md]] in a hand-written index count as already listed")
def _():
    for form in ("[[a]]", "[[notes/a.md]]", "[[a|Alpha]]", "[[notes/a]]"):
        text = f"# N\n- {form}\n"
        c = stub({"notes/index.md": text})
        index_manager.index_add(c, "notes/a.md")
        assert_eq(c.vault["notes/index.md"], text, form)


@test("index_add: a link to a longer name does not count as listed")
def _():
    c = stub({"notes/index.md": "# N\n- [[ab]]\n- [[notes/ab|AB]]\n"})
    index_manager.index_add(c, "notes/a.md")
    assert_in("- [[notes/a|A]]", c.vault["notes/index.md"])


@test("index_add: adding the same note twice lists it once")
def _():
    c = stub()
    index_manager.index_add(c, "notes/a.md")
    index_manager.index_add(c, "notes/a.md")
    assert_eq(c.vault["notes/index.md"].count("[[notes/a|"), 1)
    assert_eq([w for w in c.writes() if w[0] == "POST"], [("POST", "notes/index.md")])


@test("index_update_entry: rewrites the entry and writes it back, and rewrites [[a]] forms")
def _():
    c = stub({"notes/index.md": "# N\n- [[notes/a|A]]\n- [[a]]\n- [[notes/a.md|A]]\n- [[notes/ab|AB]]\n"})
    index_manager.index_update_entry(c, "notes/a.md", "notes/z.md")
    assert_eq(c.vault["notes/index.md"], "# N\n- [[notes/z|A]]\n- [[notes/z]]\n- [[notes/z|A]]\n- [[notes/ab|AB]]\n")
    c2 = stub({"notes/index.md": "# N\n- [[notes/q|Q]]\n"})
    index_manager.index_update_entry(c2, "notes/a.md", "notes/z.md")
    assert_eq(c2.writes(), [])


# -- E4: titles stay valid wikilinks -----------------------------------------

@test("index_add: a title with |, [[ or ]] still makes one valid entry that delete removes")
def _():
    c = stub()
    index_manager.index_add(c, "notes/t.md", "Fix [[notes/x]] bug|alias]]")
    entry = [ln for ln in c.vault["notes/index.md"].splitlines() if ln.startswith("- ")]
    assert_eq(len(entry), 1)
    assert re.fullmatch(r"- \[\[notes/t\|[^\[\]|]+\]\]", entry[0]), entry[0]
    c.vault["notes/index.md"] += "- [[notes/x|X]]\n"
    index_manager.index_remove(c, "notes/x.md")
    assert_in("notes/t|", c.vault["notes/index.md"])
    index_manager.index_remove(c, "notes/t.md")
    assert_not_in("notes/t|", c.vault["notes/index.md"])


@test("index_add: a title that is all brackets falls back to the file name")
def _():
    c = stub()
    index_manager.index_add(c, "notes/my-note.md", "[[]]")
    assert_in("- [[notes/my-note|My Note]]", c.vault["notes/index.md"])


# -- E9: file shape --------------------------------------------------------------

@test("index_add: appended entries end with a newline, with no gap after a one-line stub")
def _():
    c = stub()
    index_manager.index_add(c, "notes/a.md")
    index_manager.index_add(c, "notes/b.md")
    assert_eq(c.vault["notes/index.md"], "# Notes\n\n- [[notes/a|A]]\n- [[notes/b|B]]\n")


@test("index_add: an index with no final newline gets one before the entry")
def _():
    c = stub({"notes/index.md": "# N\n- [[notes/a|A]]"})
    index_manager.index_add(c, "notes/b.md")
    assert_eq(c.vault["notes/index.md"], "# N\n- [[notes/a|A]]\n- [[notes/b|B]]\n")


@test("index_add: a CRLF index stays all CRLF")
def _():
    c = stub({"notes/index.md": "# N\r\n- [[notes/a|A]]\r\n"})
    index_manager.index_add(c, "notes/b.md")
    assert_eq(c.vault["notes/index.md"], "# N\r\n- [[notes/a|A]]\r\n- [[notes/b|B]]\r\n")
    c2 = stub({"notes/index.md": "# N\r\n- [[notes/a|A]]"})
    index_manager.index_add(c2, "notes/b.md")
    assert_eq(c2.vault["notes/index.md"], "# N\r\n- [[notes/a|A]]\r\n- [[notes/b|B]]\r\n")


@test("is_stub_index: the stub folder-create writes is a stub, in LF or CRLF")
def _():
    lf = "---\ntype: reference\ncreated: 2026-01-01\nupdated: 2026-01-01\n---\n\n# Name\n"
    assert is_stub_index(lf)
    assert is_stub_index(lf.replace("\n", "\r\n"))


@test("is_stub_index: frontmatter with your own keys makes the index yours, so --prune keeps it")
def _():
    assert not is_stub_index("---\naliases: [Home]\n---\n\n# Name\n")
    assert not is_stub_index("---\ntype: reference\ntags: [x]\n---\n# Name\n")
    with harness_full() as (run, seed):
        seed({"keep/index.md": "---\naliases: [K]\n---\n\n# Keep\n", "keep/n.md": "n"})
        r = run("delete", "keep/n.md", "--prune")
        assert_not_in("Removed", r.stdout)
        assert_in("aliases", run("read", "keep/index.md").stdout)


# -- E7: swallowed fatal errors leave one stderr line ------------------------

@test("write path: a rejected key on the index leaves one warning, and no exception")
def _():
    for status in FATAL_STATUSES:
        c = stub({"notes/index.md": "# N\n"})
        c.fail[("GET", "notes/index.md")] = status
        err = quiet(lambda: files._index_new_note(c, "notes/a.md"))
        lines = [ln for ln in err.splitlines() if "Index not updated" in ln]
        assert_eq(len(lines), 1, f"status {status}: {err!r}")
        assert lines[0].startswith("[obsidian] Index not updated: "), lines[0]


@test("write path: a failed vault-map rebuild warns on a fatal status, and stays quiet on a 500")
def _():
    c = stub()
    c.fail[("PUT", "_meta/index.md")] = 5
    err = quiet(lambda: folders.rebuild_index(c))
    assert_in("[obsidian] Index not updated", err)
    c2 = stub()
    c2.fail[("PUT", "_meta/index.md")] = 500
    assert_eq(quiet(lambda: index_manager.rebuild_vault_index(c2)), "")
    c3 = stub()
    c3.fail[("GET", "")] = 3
    assert_in("Index not updated", quiet(lambda: index_manager.rebuild_vault_index(c3)))


@test("index_add: a fatal error on the entry write warns instead of failing silently")
def _():
    c = stub({"notes/index.md": "# N\n"})
    c.fail[("POST", "notes/index.md")] = 401
    err = quiet(lambda: index_manager.index_add(c, "notes/a.md"))
    assert_in("[obsidian] Index not updated", err)


# -- vault map ------------------------------------------------------------------

@test("vault map: spheres and sub-folders are sorted, and _meta is skipped")
def _():
    c = stub({
        "zeta/index.md": "x", "alpha/index.md": "x", "_meta/index.md": "old",
        "alpha/sub-b/index.md": "x", "alpha/sub-a/index.md": "x",
    })
    out = _map(c)
    assert out.index("## Alpha") < out.index("## Zeta")
    assert out.index("sub-a/index") < out.index("sub-b/index")
    assert_not_in("## _meta", out)
    assert_not_in("_meta/index", out)


@test("vault map: a Sessions section counts the session notes")
def _():
    c = stub({"alpha/index.md": "x", "_meta/sessions/a.md": "x", "_meta/sessions/b.md": "x", "_meta/sessions/c.txt": "x"})
    out = _map(c)
    assert_in("## Sessions\n- 2 session file(s) in `_meta/sessions/`", out)
    assert_not_in("## Sessions", _map(stub({"alpha/index.md": "x"})))


# -- E3: dry runs write nothing --------------------------------------------------

def _requests(port: int, clear: bool = False) -> list[list[str]]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/__test__/requests", method="DELETE" if clear else "GET")
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())["requests"]


@test("index-update --dry-run: no PUT, POST, PATCH or DELETE reaches the vault, and nothing is seeded")
def _():
    with harness_with_port() as (run, seed, port):
        seed({"projects/x/index.md": "# X\n", "projects/x/n.md": "n"})
        _requests(port, clear=True)
        r = run("index-update", "--dry-run")
        assert_in("[dry-run]", r.stdout)
        assert_in("## Projects", r.stdout)
        sent = _requests(port)
        assert sent, "the dry run made no requests at all"
        assert_eq([m for m, _p in sent if m != "GET"], [])
        assert run("read", "_meta/skill-ignore.md", expect_ok=False).returncode != 0


@test("load_skill_ignore(seed=False): a missing note uses the template, writes nothing, and is not cached")
def _():
    utils._skill_ignore_cache = None
    c = StubClient({})
    patterns = utils.load_skill_ignore(c, seed=False)
    assert patterns, "template patterns expected"
    assert_eq(c.writes(), [])
    assert_eq(utils._skill_ignore_cache, None)
    utils.load_skill_ignore(c)
    assert_eq([m for m, _p in c.writes()], ["PUT"])  # the default call still seeds on 404
    utils._skill_ignore_cache = None


@test("index-update --dry-run: an existing skill-ignore still hides folders")
def _():
    with harness_with_port() as (run, seed, port):
        seed({"_meta/skill-ignore.md": "drafts/\n", "drafts/index.md": "# D\n", "work/index.md": "# W\n"})
        out = run("index-update", "--dry-run").stdout
        assert_in("## Work", out)
        assert_not_in("## Drafts", out)


@test("delete --dry-run: no writes reach the vault")
def _():
    with harness_with_port() as (run, seed, port):
        seed({"box/index.md": "# Box\n- [[box/a|A]]\n", "box/a.md": "a"})
        _requests(port, clear=True)
        run("delete", "box/a.md", "--dry-run")
        assert_eq([m for m, _p in _requests(port) if m != "GET"], [])
        assert_in("[[box/a|A]]", run("read", "box/index.md").stdout)


# -- Batch E: nested skill-ignore, one-request stub, silent steps, module-5 gaps --

def _map(c) -> str:
    """The vault map the public rebuild writes."""
    index_manager.rebuild_vault_index(c)
    return c.vault["_meta/index.md"]


_NESTED = {
    "projects/index.md": "", "projects/secret/index.md": "", "projects/open/index.md": "",
    "projects/secret/decisions/index.md": "", "projects/open/decisions/index.md": "",
    "projects/open/drafts/index.md": "", "notes/secret/index.md": "", "notes/index.md": "",
}


@test("vault map: a path-style pattern hides a nested folder, and only at that path")
def _():
    out = _map(stub(_NESTED, "projects/secret/\n"))
    assert_not_in("projects/secret", out)
    assert_in("[[projects/open/index|Open]]", out)
    assert_in("[[notes/secret/index|Secret]]", out)


@test("vault map: a bare name hides a folder at any depth")
def _():
    assert_not_in("secret", _map(stub(_NESTED, "secret\n")))


@test("vault map: a path glob hides type folders, and a non-matching pattern hides nothing")
def _():
    out = _map(stub(_NESTED, "projects/*/decisions/\n"))
    assert_not_in("open/decisions", out)
    assert_not_in("secret/decisions", out)
    assert_in("[[projects/open/index|Open]]", out)
    out = _map(stub(_NESTED, "projects/open/drafts\n"))
    assert_in("[[projects/open/index|Open]]", out)
    assert_in("[[projects/open/decisions/index|Decisions]]", out)


@test("vault map: a pattern hides a sphere-level type folder")
def _():
    tree = {"projects/index.md": "", "projects/decisions/index.md": ""}
    assert_in("[[projects/decisions/index|Decisions]]", _map(stub(tree)))
    assert_not_in("decisions", _map(stub(tree, "projects/decisions/\n")))


@test("matches_skill_ignore: anchoring, folder-only, ancestors")
def _():
    m = utils.matches_skill_ignore
    assert m("projects/secret/a.md", ["projects/secret/"])
    assert m("projects/secret/a.md", ["projects/secret"])
    assert m("projects/secret", ["projects/secret/"], is_dir=True)
    assert not m("projects/secret", ["projects/secret/"])  # a file named secret
    assert not m("x/projects/secret/a.md", ["projects/secret/"])
    assert m("a/secret/b/c.md", ["secret"])
    assert m("a/b.tmp", ["*.tmp"])
    assert m("a/x.tmp/b.md", ["*.tmp"])
    assert not m("projects/secretive/a.md", ["projects/secret/"])
    assert m("drafts/a.md", ["/drafts/"])
    assert not m("x/drafts/a.md", ["/drafts/"])
    assert not m("Drafts/a.md", ["drafts/"])  # case-sensitive


@test("skill-ignore: trailing spaces on a pattern line are stripped")
def _():
    assert_eq(_patterns("drafts/ \nscratch.md\t\n"), ["drafts/", "scratch.md"])


@test("skill-ignore: frontmatter closed by '...' is skipped, like one closed by '---'")
def _():
    assert_eq(_patterns("---\ntitle: x\n...\ndrafts/\n"), ["drafts/"])
    assert_eq(_patterns("---\ntitle: x\n---\ndrafts/\n"), ["drafts/"])
    assert_eq(_patterns("drafts/\n---\nnot-a-fence\n"), ["drafts/", "---", "not-a-fence"])


@test("index_add: a new index is created with ONE request, a POST")
def _():
    c = stub()
    index_manager.index_add(c, "notes/a.md")
    assert_eq(c.writes(), [("POST", "notes/index.md")])
    assert_eq(c.vault["notes/index.md"], "# Notes\n\n- [[notes/a|A]]\n")


@test("index_add: two writers that both saw no index keep both entries")
def _():
    c = stub()
    orig = c.request
    def racing(method, path, **kw):
        if method == "GET" and path.endswith("notes/index.md") and not getattr(racing, "done", False):
            racing.done = True
            try:
                return orig(method, path, **kw)
            finally:
                orig("POST", path, body="# Notes\n\n- [[notes/b|B]]\n", content_type="text/markdown")
        return orig(method, path, **kw)
    c.request = racing
    index_manager.index_add(c, "notes/a.md")
    assert_in("[[notes/a|A]]", c.vault["notes/index.md"])
    assert_in("[[notes/b|B]]", c.vault["notes/index.md"])


@test("mock server: appending to a deleted path creates it again")
def _():
    with harness_with_port() as (run, seed, _port):
        seed({"gone/a.md": "a"})
        run("delete", "gone/a.md")
        assert run("read", "gone/a.md", expect_ok=False).returncode != 0
        run("append", "gone/a.md", "--content", "back")
        assert_in("back", run("read", "gone/a.md").stdout)


@test("index_remove: an entry that is not there sends no write")
def _():
    c = stub({"notes/index.md": "# N\n\n- [[notes/b|B]]\n"})
    index_manager.index_remove(c, "notes/a.md")
    assert_eq(c.writes(), [])


@test("index_remove: an ignored path keeps its entry")
def _():
    c = stub({"notes/index.md": "# N\n- [[notes/a|A]]\n"}, "notes/a.md\n")
    index_manager.index_remove(c, "notes/a.md")
    assert_eq(c.writes(), [])
    assert_in("[[notes/a|A]]", c.vault["notes/index.md"])


@test("index_remove: a bare [[a]] line without a bullet stays; the bulleted entry goes")
def _():
    c = stub({"notes/index.md": "# N\n\n[[notes/a]]\n- [[notes/a]]\n"})
    index_manager.index_remove(c, "notes/a.md")
    assert_eq(c.vault["notes/index.md"], "# N\n\n[[notes/a]]\n")


@test("index_add: newlines, pipes and brackets in a title are cleaned out")
def _():
    c = stub()
    index_manager.index_add(c, "notes/a.md", "Line1\nLine2 | [x]")
    assert_eq(c.vault["notes/index.md"], "# Notes\n\n- [[notes/a|Line1 Line2 - x]]\n")


def _fatal_after(c, method: str, after_path: str | None = None, spare_listings: bool = False):
    """Make every request fail with 401 once *method* has been seen (folder listings too, unless *spare_listings*)."""
    orig = c.request
    state = {"hit": False}
    def flaky(m, path, **kw):
        if m == method:
            state["hit"] = True
        elif state["hit"] and not (spare_listings and path.endswith("/")):
            raise ObsidianError(401, "key rejected")
        return orig(m, path, **kw)
    c.request = flaky


def _run_cmd(fn, *a):
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        fn(*a)
    return err.getvalue()


@test("delete: a key rejected after the delete warns on the index step and the map rebuild")
def _():
    import types
    c = stub({"box/index.md": "# Box\n- [[box/a|A]]\n", "box/a.md": "a"})
    _fatal_after(c, "DELETE", spare_listings=True)  # a rejected key on the leftover-folder listing stops the command
    err = _run_cmd(files.cmd_delete, c, types.SimpleNamespace(path="box/a.md", dry_run=False, prune=False))
    assert_eq(err.count("[obsidian] Index not updated"), 2, err)


@test("folder move: a key rejected while re-indexing moved notes warns")
def _():
    c = stub()
    orig_add = index_manager.index_add
    def boom(*a, **k):
        raise ObsidianError(401, "key rejected")
    index_manager.index_add = boom
    try:
        err = _run_cmd(folders._index_moved, c, {"a/n.md": "b/n.md"}, {"a/n.md": "b/n.md"})
    finally:
        index_manager.index_add = orig_add
    assert_in("[obsidian] Index not updated", err)


@test("folder move: a key rejected while listing the moved folder warns")
def _():
    c = stub({"b/index.md": "# B\n"})
    c.fail[("GET", "b/")] = 401
    err = _run_cmd(folders._index_moved, c, {"a/index.md": "b/index.md"}, {"a/index.md": "b/index.md"})
    assert_in("[obsidian] Index not updated", err)


@test("brain: a fatal error on the index step after the note is written warns and still saves")
def _():
    import types
    c = stub()
    orig_req = c.request
    c.request = lambda m, p, **kw: [] if p.startswith("/search") else orig_req(m, p, **kw)
    orig_add = index_manager.index_add
    def boom(*a, **k):
        raise ObsidianError(401, "key rejected")
    index_manager.index_add = boom
    try:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            from scripts import brain
            brain.cmd_brain(c, types.SimpleNamespace(
                type="learning", scope="global", title="T", content="x", dry_run=False, tags=None, file=None,
            ))
    finally:
        index_manager.index_add = orig_add
    assert_in("Saved:", out.getvalue())
    assert_in("[obsidian] Index not updated", err.getvalue())


@test("best_effort: KeyboardInterrupt and SystemExit pass through, an ordinary error does not")
def _():
    for exc in (KeyboardInterrupt, SystemExit):
        def boom(exc=exc):
            raise exc()
        try:
            index_manager.best_effort(boom)
        except exc:
            continue
        raise AssertionError(f"{exc.__name__} was swallowed")
    assert_eq(index_manager.best_effort(lambda: 1 / 0), False)
    assert_eq(index_manager.best_effort(lambda: None), True)


@test("index_remove: a key rejected on the index write warns and does not raise")
def _():
    c = stub({"notes/index.md": "# N\n\n- [[notes/a|A]]\n"})
    c.fail[("PUT", "notes/index.md")] = 401
    err = quiet(lambda: index_manager.index_remove(c, "notes/a.md"))
    assert_in("[obsidian] Index not updated", err)


@test("index_update_entry: a key rejected on the index write warns and does not raise")
def _():
    c = stub({"notes/index.md": "# N\n\n- [[notes/a|A]]\n"})
    c.fail[("PUT", "notes/index.md")] = 401
    err = quiet(lambda: index_manager.index_update_entry(c, "notes/a.md", "notes/b.md"))
    assert_in("[obsidian] Index not updated", err)


@test("vault map: a key rejected on the sessions listing warns, and other listing errors drop the section")
def _():
    c = stub()
    c.fail[("GET", "_meta/sessions/")] = 401
    err = quiet(lambda: index_manager.rebuild_vault_index(c))
    assert_eq(err.count("[obsidian] Index not updated"), 1, err)
    assert_not_in("_meta/index.md", [p for m, p in c.log if m == "PUT"])
    for status in (404, 500):
        c = stub({"_meta/sessions/s.md": "x"})
        c.fail[("GET", "_meta/sessions/")] = status
        assert_not_in("## Sessions", _map(c))
    c = stub({"_meta/sessions/s.md": "x"})
    assert_in("1 session file(s)", _map(c))


@test("vault map: type folders are listed in sorted order")
def _():
    from scripts.client import BRAIN_TYPE_DIRS
    types = sorted(set(BRAIN_TYPE_DIRS.values()))
    c = stub({f"global/g/{t}/index.md": "# T\n" for t in types} | {"global/g/index.md": "# G\n"})
    out = _map(c)
    found = re.findall(r"global/g/(\w+)/index\|", out)
    assert_eq(found, types)


@test("load_skill_ignore: a fatal error on the seed PUT propagates; a 500 is swallowed")
def _():
    for status in FATAL_STATUSES:
        utils._skill_ignore_cache = None
        c = StubClient({})
        c.fail[("PUT", "_meta/skill-ignore.md")] = status
        try:
            utils.load_skill_ignore(c)
        except ObsidianError as e:
            assert_eq(e.status, status)
        else:
            raise AssertionError(f"fatal {status} on the seed PUT was swallowed")
    utils._skill_ignore_cache = None
    c = StubClient({})
    c.fail[("PUT", "_meta/skill-ignore.md")] = 500
    assert utils.load_skill_ignore(c), "template patterns expected"
    utils._skill_ignore_cache = None


# -- titles made from a file name -------------------------------------------

@test("index_title_apostrophe: an apostrophe or a digit does not capitalize the next letter")
def _():
    for path, want in (("notes/it's-done.md", "It's Done"), ("notes/3rd-try.md", "3rd Try"),
                       ("notes/node.js.md", "Node.js"), ("notes/2026-05-01-my-note.md", "My Note")):
        assert_eq(index_manager.title_from_path(path), want)
    c = stub()
    index_manager.index_add(c, "notes/it's-done.md")
    assert_in("[[notes/it's-done|It's Done]]", c.vault["notes/index.md"])
    assert_eq(index_manager.folder_title("it's-3rd_try"), "It's 3rd Try")


@test("init_title_date_only: init titles a date-only or digit-led name the way the index does")
def _():
    with harness_full() as (run, _seed):
        run("init", "notes/2026-05-01.md")
        run("init", "notes/3rd-try.md")
        run("init", "notes/blank.md", "--title", "  ")
        assert_in('title: "2026-05-01"\n', run("read", "notes/2026-05-01.md").stdout)
        assert_in('title: "3rd Try"\n', run("read", "notes/3rd-try.md").stdout)
        assert_in('title: "Blank"\n', run("read", "notes/blank.md").stdout)


@test("delete --prune: a fatal error while pruning the emptied folder propagates; a 500 does not")
def _():
    for status in FATAL_STATUSES:
        c = stub()
        c.vault["a/k.md"] = "x"
        c.fail[("GET", "a/")] = status  # the listing that prune_empty_folders starts with
        try:
            files._report_leftover_folder(c, "a/k.md", True)
        except ObsidianError as e:
            assert_eq(e.status, status)
        else:
            raise AssertionError(f"fatal {status} was swallowed")
    c = stub()
    c.vault["a/k.md"] = "x"
    c.fail[("GET", "a/")] = 500
    files._report_leftover_folder(c, "a/k.md", True)


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in TESTS:
        try:
            fn()
            print(f"  PASS  {name}")
            passed += 1
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL  {name}\n        {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
