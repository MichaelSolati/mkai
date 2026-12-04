#!/usr/bin/env python3
"""rename, move, and the folder commands: new names are slugified and links are fixed."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import helpers
from helpers import assert_eq, assert_in, assert_not_in


def _requests(port: int, clear: bool = False) -> list[list[str]]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/__test__/requests", method="DELETE" if clear else "GET")
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())["requests"]


TESTS: list[tuple[str, ...]] = []


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


from contextlib import contextmanager


@contextmanager
def harness_full():
    """A mock vault that does NOT update links on a move, so these tests exercise the skill's own rewriter."""
    with helpers.harness_full() as (run, seed):
        seed({"__config__": {"auto_update_links": False}})
        yield run, seed


def body(run, path: str) -> str:
    r = run("read", path)
    return r.stdout.split("\n---\n", 1)[-1] if "\n---\n" in r.stdout else r.stdout


LINKY = (
    "---\ntitle: Linky\nrelated:\n  - \"[[docs/old-note]]\"\n---\n"
    "full [[docs/old-note]] bare [[old-note]] alias [[old-note|the alias]] "
    "heading [[old-note#Part]] embed ![[old-note]] md [text](docs/old-note.md)\n"
    "keep [[docs/old-note-two]] and [[other/old-note-two]]\n"
    "`[[old-note]]` stays\n```\n[[old-note]] stays\n```\n"
)


# -- rename -----------------------------------------------------------------


@test("rename: the new name is slugified, keeps its extension, and every kind of link follows")
def _():
    with harness_full() as (run, seed):
        seed({"docs/old-note.md": "x", "docs/old-note-two.md": "y", "notes/linky.md": LINKY})
        r = run("rename", "docs/old-note.md", "--to", "Fresh Name")
        assert_in("docs/fresh-name.md", r.stdout)
        assert_in("Updated links in 1 note(s)", r.stdout)
        out = run("read", "notes/linky.md").stdout
        for want in ("[[docs/fresh-name]]", "[[fresh-name]]", "[[fresh-name|the alias]]",
                     "[[fresh-name#Part]]", "![[fresh-name]]", "](docs/fresh-name.md)"):
            assert_in(want, out)
        assert_in("[[docs/old-note-two]]", out)   # a longer name is not a match
        assert_in("[[other/old-note-two]]", out)
        assert_in("`[[old-note]]` stays", out)    # inline code is untouched
        assert_in("```\n[[old-note]] stays\n```", out)  # so is a code block


@test("rename: refuses an existing target and a no-op rename, and rejects unsafe names")
def _():
    with harness_full() as (run, seed):
        seed({"docs/a.md": "x", "docs/b.md": "y"})
        r = run("rename", "docs/a.md", "--to", "b", expect_ok=False)
        assert r.returncode != 0
        assert_in("already exists", r.stderr)
        assert_in("y", run("read", "docs/b.md").stdout)
        r = run("rename", "docs/a.md", "--to", "A", expect_ok=False)
        assert_in("already at that path", r.stderr)
        for bad in ("x#y", "x?y", "..", "a/b"):
            r = run("rename", "docs/a.md", "--to", bad, expect_ok=False)
            assert r.returncode != 0, bad


@test("rename: a missing source note is an error")
def _():
    with harness_full() as (run, _seed):
        r = run("rename", "docs/none.md", "--to", "x", expect_ok=False)
        assert r.returncode != 0


# -- move -------------------------------------------------------------------


@test("move: new destination folders are slugified, existing ones keep their names, links follow")
def _():
    with harness_full() as (run, seed):
        seed({"inbox/idea.md": "x", "Projects/keep.md": "k", "notes/linky.md": "[[inbox/idea]] [[idea]]"})
        r = run("move", "inbox/idea.md", "--to", "Projects/New Area")
        assert_in("Projects/new-area/idea.md", r.stdout)
        out = run("read", "notes/linky.md").stdout
        assert_in("[[Projects/new-area/idea]]", out)
        assert_in("[[idea]]", out)  # the name didn't change, so a bare link still resolves


@test("move: a bare link is left alone when two notes share the name")
def _():
    with harness_full() as (run, seed):
        seed({"a/same.md": "1", "b/same.md": "2", "notes/linky.md": "[[same]] [[a/same]]"})
        run("rename", "a/same.md", "--to", "other")
        out = run("read", "notes/linky.md").stdout
        assert_in("[[same]]", out)
        assert_in("[[a/other]]", out)


@test("move: refuses an existing target and rejects unsafe destinations")
def _():
    with harness_full() as (run, seed):
        seed({"a/n.md": "1", "b/n.md": "2"})
        r = run("move", "a/n.md", "--to", "b", expect_ok=False)
        assert_in("already exists", r.stderr)
        for bad in ("../x", "b?c", "b#c"):
            r = run("move", "a/n.md", "--to", bad, expect_ok=False)
            assert r.returncode != 0, bad
        assert_in("1", run("read", "a/n.md").stdout)


# -- folders ----------------------------------------------------------------


@test("folder-rename: slugifies the new name, moves attachments, and fixes links to every file")
def _():
    with harness_full() as (run, seed):
        seed({
            "old-area/one.md": "1", "old-area/sub/two.md": "2", "old-area/pic.png": "img",
            "notes/linky.md": "[[old-area/one]] [[old-area/sub/two]] ![[old-area/pic.png]] [[one]]",
        })
        r = run("folder-rename", "old-area", "--to", "Brand New")
        assert_in("brand-new/", r.stdout)
        out = run("read", "notes/linky.md").stdout
        assert_in("[[brand-new/one]] [[brand-new/sub/two]] ![[brand-new/pic.png]] [[one]]", out)
        listing = run("list", "brand-new").stdout
        assert_in("pic.png", listing)
        assert_in("one.md", listing)
        assert_not_in("old-area", run("list").stdout)


@test("folder-move: slugifies new parents, refuses a clash, and refuses moving into itself")
def _():
    with harness_full() as (run, seed):
        seed({"src/a.md": "1", "dst/src/a.md": "2", "x/b.md": "3"})
        r = run("folder-move", "src", "--to", "dst", expect_ok=False)
        assert_in("Nothing moved", r.stderr)
        assert_in("1", run("read", "src/a.md").stdout)
        r = run("folder-move", "x", "--to", "x/inner", expect_ok=False)
        assert_in("into itself", r.stderr)
        r = run("folder-move", "x", "--to", "New Parent")
        assert_in("new-parent/x/", r.stdout)
        for bad in ("../y", "z?"):
            assert run("folder-move", "new-parent/x", "--to", bad, expect_ok=False).returncode != 0


@test("folder-rename: rejects a name with separators or unsafe characters")
def _():
    with harness_full() as (run, seed):
        seed({"f/a.md": "1"})
        for bad in ("a/b", "..", "x#y", "!!!"):
            assert run("folder-rename", "f", "--to", bad, expect_ok=False).returncode != 0, bad


@test("folder-create: a new folder name is slugified")
def _():
    with harness_full() as (run, _seed):
        r = run("folder-create", "My New Area")
        assert_in("Created: my-new-area/", r.stdout)
        assert_in("My New Area", run("read", "my-new-area/index.md").stdout)


@test("folder-delete: removes attachments too, and reports the notes that linked to it")
def _():
    with harness_full() as (run, seed):
        seed({"gone/a.md": "1", "gone/pic.png": "img", "keep/ref.md": "[[gone/a]] [[a-different]]"})
        r = run("folder-delete", "gone", "--force")
        assert_in("(2 file(s))", r.stdout)
        assert_in("keep/ref.md", r.stdout)
        assert_not_in("gone", run("list").stdout)


# -- other validation -------------------------------------------------------


@test("commands --exec: only plain command ids are accepted")
def _():
    with helpers.harness_with_port() as (run, _seed, port):
        _requests(port, clear=True)
        run("commands", "--exec", "editor:toggle-bold", expect_ok=False)  # the mock has no such route and answers 404
        # Requests are logged before routing, so the 404 is there; the last one is the command POST.
        assert_eq(_requests(port)[-1], ["POST", "/commands/editor%3Atoggle-bold/"])
        for bad in ("../vault/x", "a/b", "a b", "x?y"):
            assert_in("Invalid command id", run("commands", "--exec", bad, expect_ok=False).stderr, bad)


@test("brain and init: newlines in titles and tags can't break the frontmatter")
def _():
    with harness_full() as (run, _seed):
        r = run("brain", "decision", "--scope", "r", "--title", "Line one\nline: two\n---", "--tags", "a b,c: d,ok",
                "--content", "x")
        path = r.stdout.split("Saved: ")[1].split()[0]
        out = run("read", path).stdout
        assert_in('title: "Line one line: two ---"', out)
        assert_in('  - "c: d"', out)
        assert_in("  - ok", out)
        run("init", "notes/t.md", "--title", "A\nB")
        assert_in('title: "A B"', run("read", "notes/t.md").stdout)


@test("move: a missing source fails and leaves every index alone")
def _():
    with harness_full() as (run, seed):
        seed({"docs/index.md": "# Docs\n\n- [[docs/real|Real]]\n", "docs/real.md": "x"})
        r = run("move", "docs/ghost.md", "--to", "other", expect_ok=False)
        assert r.returncode != 0
        assert_in("not found", r.stderr + r.stdout)
        assert_eq(run("read", "docs/index.md").stdout.count("ghost"), 0)
        assert_not_in("other", run("list").stdout)


@test("folder-delete --force: a note nested past the depth limit exits 1 and nothing is deleted")
def _():
    deep = "/".join(f"d{i}" for i in range(55)) + "/deep.md"
    with harness_full() as (run, seed):
        seed({"d0/top.md": "t", deep: "keep me"})
        r = run("folder-delete", "d0", "--force", expect_ok=False)
        assert_eq(r.returncode, 1, r.stdout + r.stderr)
        assert_in("more than 50 folders deep", r.stderr)
        assert_in("keep me", run("read", deep).stdout)
        assert_in("t", run("read", "d0/top.md").stdout)


@test("move and folder-move: --to /, . and ./ target the vault root")
def _():
    with harness_full() as (run, seed):
        seed({"d/a.md": "A", "d/b.md": "B", "e/f/x.md": "X", "e/f/y.md": "Y"})
        assert_in("Moved: d/a.md → a.md", run("move", "d/a.md", "--to", "/").stdout)
        assert_in("Moved: d/b.md → b.md", run("move", "d/b.md", "--to", "./").stdout)
        assert_in("A", run("read", "a.md").stdout)
        r = run("folder-move", "e/f", "--to", ".")
        assert_in("Moved: e/f/ → f/", r.stdout)
        assert_in("X", run("read", "f/x.md").stdout)
        assert_in("f/", run("list").stdout)


@test("move and folder-move to the root: a clash there is refused, and a folder already at the root says so")
def _():
    with harness_full() as (run, seed):
        seed({"d/a.md": "A", "a.md": "ROOT", "f/x.md": "X", "e/f/x.md": "other"})
        r = run("move", "d/a.md", "--to", "/", expect_ok=False)
        assert r.returncode != 0
        assert_in("already exists", r.stderr + r.stdout)
        assert_in("ROOT", run("read", "a.md").stdout)
        r = run("folder-move", "e/f", "--to", "/", expect_ok=False)
        assert r.returncode != 0
        assert_in("already exist", r.stderr + r.stdout)
        r = run("folder-move", "f", "--to", "/", expect_ok=False)
        assert_in("already at that path", r.stderr + r.stdout)


# -- case-only renames ------------------------------------------------------


def names(run, folder: str) -> list[str]:
    """File names in *folder*, one per line of ``list`` output."""
    return [l.strip() for l in run("list", folder).stdout.splitlines() if l.startswith("  ")]


@test("rename: a case-only rename works on a case-insensitive vault, with links and index following")
def _():
    with harness_full() as (run, seed):
        seed({"__config__": {"case_insensitive": True},
              "docs/Foo.md": "body", "docs/other.md": "see [[docs/Foo]] and [[Foo|f]]",
              "docs/index.md": "# Docs\n\n- [[docs/Foo|Foo]]\n"})
        r = run("rename", "docs/Foo.md", "--to", "foo")
        assert_in("Renamed: docs/Foo.md → docs/foo.md", r.stdout)
        assert_eq(sorted(names(run, "docs")), ["foo.md", "index.md", "other.md"])
        assert_in("[[docs/foo]]", run("read", "docs/other.md").stdout)
        assert_in("[[docs/foo|", run("read", "docs/index.md").stdout)
        assert_not_in("[[docs/Foo", run("read", "docs/index.md").stdout)


@test("rename: a case-only rename is refused when the folder lists both spellings")
def _():
    with harness_full() as (run, seed):
        seed({"docs/Foo.md": "upper", "docs/foo.md": "lower"})
        r = run("rename", "docs/Foo.md", "--to", "foo", expect_ok=False)
        assert r.returncode != 0
        assert_in("already exists", r.stderr)
        assert_in("upper", run("read", "docs/Foo.md").stdout)
        assert_in("lower", run("read", "docs/foo.md").stdout)


@test("folder-rename: a case-only folder rename works on a case-insensitive vault")
def _():
    with harness_full() as (run, seed):
        seed({"__config__": {"case_insensitive": True},
              "Docs/a.md": "A", "Docs/sub/b.md": "B", "ref.md": "[[Docs/a]]"})
        r = run("folder-rename", "Docs", "--to", "docs")
        assert_in("Renamed: Docs/ → docs/ (2 file(s))", r.stdout)
        top = names(run, "")
        assert_in("docs/", top)
        assert_not_in("Docs/", top)
        assert_in("B", run("read", "docs/sub/b.md").stdout)
        assert_in("[[docs/a]]", run("read", "ref.md").stdout)


@test("folder-rename: a case-only rename is refused when both folders exist and share a file name")
def _():
    with harness_full() as (run, seed):
        seed({"Docs/a.md": "upper", "docs/a.md": "lower"})
        r = run("folder-rename", "Docs", "--to", "docs", expect_ok=False)
        assert r.returncode != 0
        assert_in("Nothing moved", r.stderr)
        assert_in("upper", run("read", "Docs/a.md").stdout)


# -- folder-rename keeps the index heading the skill wrote in step -------------


@test("folder-rename: the heading the skill wrote follows the new name, in LF and CRLF")
def _():
    with harness_full() as (run, seed):
        seed({"my-docs/a.md": "x", "my-docs/index.md": "# My Docs\n\n- [[my-docs/a|A]]\n",
              "crlf/a.md": "x", "crlf/index.md": "# Crlf\r\n\r\n- [[crlf/a|A]]\r\n"})
        run("folder-rename", "my-docs", "--to", "Field Notes")
        assert_in("# Field Notes\n", run("read", "field-notes/index.md").stdout)
        run("folder-rename", "crlf", "--to", "other")
        assert_in("# Other", run("read", "other/index.md").stdout)


@test("folder-rename: a heading you wrote or edited is never changed, and neither is a folder-move")
def _():
    with harness_full() as (run, seed):
        seed({"a/x.md": "x", "a/index.md": "# My Own Title\n\n- [[a/x|X]]\n",
              "b/x.md": "x", "b/index.md": "# B\n\n- [[b/x|X]]\n", "dest/index.md": "# Dest\n"})
        run("folder-rename", "a", "--to", "renamed")
        assert_in("# My Own Title", run("read", "renamed/index.md").stdout)
        run("folder-move", "b", "--to", "dest")
        assert_in("# B\n", run("read", "dest/b/index.md").stdout)


@test("folder-rename: a case-only rename leaves the heading alone")
def _():
    with harness_full() as (run, seed):
        seed({"Docs/a.md": "x", "Docs/index.md": "# Docs\n\n- [[Docs/a|A]]\n"})
        run("folder-rename", "Docs", "--to", "docs")
        assert_in("# Docs\n", run("read", "docs/index.md").stdout)


# -- names outside Latin-1 ----------------------------------------------------


def text(run, path: str) -> str:
    """A note's body, without the heading and stat lines `read` prints."""
    return run("read", path).stdout.split("\n\n", 1)[1].strip()


@test("rename and move: a note in a CJK or Cyrillic folder, or moved into one, works")
def _():
    with harness_full() as (run, seed):
        seed({"日本語/a.md": "one", "Привет/b.md": "two", "x.md": "three", "y.md": "four"})
        run("rename", "日本語/a.md", "--to", "c")
        assert_eq(text(run, "日本語/c.md"), "one")
        run("rename", "Привет/b.md", "--to", "d")
        assert_eq(text(run, "Привет/d.md"), "two")
        run("move", "x.md", "--to", "日本語")
        assert_eq(text(run, "日本語/x.md"), "three")
        run("move", "y.md", "--to", "Привет")
        assert_eq(text(run, "Привет/y.md"), "four")
        assert_not_in("x.md", run("list").stdout)


@test("folder-rename and folder-move: files end up under a CJK or Cyrillic destination")
def _():
    with harness_full() as (run, seed):
        seed({"src/one.md": "1", "src/sub/two.md": "2", "old/three.md": "3", "日本語/keep.md": "k", "Привет/keep.md": "k"})
        run("folder-move", "src", "--to", "日本語")
        assert_eq(text(run, "日本語/src/sub/two.md"), "2")
        run("folder-move", "old", "--to", "Привет")
        assert_eq(text(run, "Привет/old/three.md"), "3")
        run("folder-rename", "日本語/src", "--to", "new")
        assert_eq(text(run, "日本語/new/one.md"), "1")
        assert_not_in("src", run("list", "日本語").stdout)


@test("move_file: the Destination header is always percent-encoded ASCII that decodes back to the name")
def _():
    import http.server
    import threading
    import urllib.parse
    from scripts.client import ObsidianClient
    seen: list[bytes] = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_MOVE(self):
            seen.append(self.headers.get("Destination").encode("latin-1"))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    names = ("plain/a.md", "plain/a b.md", "café/x.md", "日本語/a.md", "Привет/100%.md", "Q%41/b.md",
             "d/\u00e9\u65e5.md", "n/b\nc.md", "a+b/c.md")
    try:
        c = ObsidianClient(f"http://127.0.0.1:{srv.server_address[1]}", "k")
        for dest in names:
            c.move_file("old.md", dest)
    finally:
        srv.shutdown()
    for dest, raw in zip(names, seen):
        raw.decode("ascii")
        assert_eq(urllib.parse.unquote(raw.decode("ascii")), dest, "the header must decode back to the name")
    assert_eq(seen[0], b"plain/a.md")
    assert_eq(seen[3], b"%E6%97%A5%E6%9C%AC%E8%AA%9E/a.md")
    assert_eq(seen[5], b"Q%2541/b.md")  # a literal '%41' must not turn into 'A' when the plugin decodes it
    assert_eq(seen[7], b"n/b%0Ac.md")  # a control character would otherwise stop http.client with a ValueError


@test("rename in a folder whose name contains percent-hex stays in that folder")
def _():
    with harness_full() as (run, seed):
        seed({"Q%41/a.md": "# a\n"})
        run("rename", "Q%41/a.md", "--to", "b.md")
        assert_eq(run("read", "Q%41/b.md").returncode, 0)
        assert_eq(run("read", "QA/b.md", expect_ok=False).returncode != 0, True)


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
