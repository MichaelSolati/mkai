#!/usr/bin/env python3
"""The slug model: existing paths are never changed, new names are slugified."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from helpers import assert_eq, assert_in, assert_not_in, get_last_request, harness_full, harness_with_port
from scripts.paths import slugify, slugify_segment

TESTS: list[tuple[str, ...]] = []


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def files(run, folder: str = "") -> str:
    return run("list", folder, expect_ok=False).stdout if folder else run("list", expect_ok=False).stdout


# -- pure functions ---------------------------------------------------------

@test("slugify: lowercase, hyphens, ASCII only, trimmed")
def _():
    assert_eq(slugify("My New_Idea!  v2"), "my-new-idea-v2")
    assert_eq(slugify("Café Déjà Vu"), "cafe-deja-vu")
    assert_eq(slugify("  --Hello--  "), "hello")
    assert_eq(slugify("a" * 80, max_len=50), "a" * 50)


@test("slugify_segment: keeps a leading underscore and the .md extension")
def _():
    assert_eq(slugify_segment("_Meta"), "_meta")
    assert_eq(slugify_segment("My Note.md", keep_ext=True), "my-note.md")
    assert_eq(slugify_segment("My Note.md"), "my-note-md")


# -- write / append / init: new names are slugified -------------------------

@test("write: a brand-new path is fully slugified")
def _():
    with harness_full() as (run, _seed):
        r = run("write", "Brand New/Some Note.md", "--content", "hi")
        assert_in("Written: brand-new/some-note.md", r.stdout)


@test("write: existing folders keep their name, only new parts are slugified")
def _():
    with harness_full() as (run, seed):
        seed({"Projects/Alpha.md": "# Alpha"})
        r = run("write", "Projects/My New Idea.md", "--content", "hi")
        assert_in("Written: Projects/my-new-idea.md", r.stdout)
        r = run("write", "Projects/Sub Folder/Deep Note.md", "--content", "hi")
        assert_in("Written: Projects/sub-folder/deep-note.md", r.stdout)


@test("write: an existing non-slug note is overwritten in place, not duplicated")
def _():
    with harness_full() as (run, seed):
        seed({"Projects/Old Note.md": "# Old"})
        r = run("write", "Projects/Old Note.md", "--content", "# New")
        assert_in("Written: Projects/Old Note.md", r.stdout)
        assert_not_in("old-note", files(run, "Projects"))


@test("append: an existing non-slug note is appended to in place")
def _():
    with harness_full() as (run, seed):
        seed({"Journal/Mixed Case.md": "# Day"})
        r = run("append", "Journal/Mixed Case.md", "--content", "more")
        assert_in("Appended to: Journal/Mixed Case.md", r.stdout)
        assert_not_in("mixed-case", files(run, "Journal"))


@test("init: a new note is slugified, and a leading underscore folder is kept")
def _():
    with harness_full() as (run, _seed):
        r = run("init", "_Meta/Session Notes.md", "--type", "note")
        assert_in("_meta/session-notes.md", r.stdout)


# -- names with nothing to slugify, and dotted titles -----------------------

@test("write: a name with no ASCII letters or digits is refused, never written as a hidden .md")
def _():
    with harness_full() as (run, _seed):
        r = run("write", "notes/日本語", "--content", "x", expect_ok=False)
        assert r.returncode != 0
        assert_in("No usable characters", r.stderr + r.stdout)
        assert_eq(run("list", expect_ok=False).stdout.count(".md"), 0)


@test("write and folder-create: a new folder name with no usable characters is refused")
def _():
    with harness_full() as (run, _seed):
        r = run("write", "日本語/idea", "--content", "x", expect_ok=False)
        assert r.returncode != 0
        assert_in("No usable characters", r.stderr + r.stdout)
        r = run("folder-create", "日本語", expect_ok=False)
        assert r.returncode != 0
        assert_in("No usable characters", r.stderr + r.stdout)
        assert_not_in("index.md", run("list").stdout)


@test("folder-rename: a new name with no usable characters gets the shared message and the folder stays")
def _():
    with harness_full() as (run, seed):
        seed({"docs/a.md": "x"})
        for bad in ("日本語", "_"):
            r = run("folder-rename", "docs", "--to", bad, expect_ok=False)
            assert r.returncode != 0, bad
            assert_in("No usable characters", r.stderr + r.stdout)
            assert_not_in("has no usable", r.stderr + r.stdout)
        assert_in("a.md", run("list", "docs").stdout)


@test("rename: an attachment renamed to a bare name keeps its own extension")
def _():
    with harness_full() as (run, seed):
        seed({"att/pic.png": "P", "att/n.md": "N"})
        assert_in("att/logo.png", run("rename", "att/pic.png", "--to", "Logo").stdout)
        assert_in("logo.png", files(run, "att"))
        assert_not_in("logo.md", files(run, "att"))
        run("rename", "att/n.md", "--to", "other")
        assert_in("other.md", files(run, "att"))


@test("rename: a new name with no usable characters is refused and the note stays")
def _():
    with harness_full() as (run, seed):
        seed({"docs/a.md": "x"})
        r = run("rename", "docs/a.md", "--to", "日本語", expect_ok=False)
        assert r.returncode != 0
        assert_in("No usable characters", r.stderr + r.stdout)
        assert_in("a.md", files(run, "docs"))


@test("write: accents are kept as their ASCII letters, and only fully empty names are refused")
def _():
    with harness_full() as (run, _seed):
        assert_in("Written: notes/cafe-menu.md", run("write", "Notes/Café Menu", "--content", "x").stdout)
        assert_in("Written: notes/strae.md", run("write", "Notes/Straße", "--content", "x").stdout)


@test("write: a dotted title still gets .md, and a real extension is kept")
def _():
    with harness_full() as (run, _seed):
        assert_in("Written: notes/python-3-12.md", run("write", "Notes/Python 3.12", "--content", "x").stdout)
        assert_in("Written: notes/release-2-0.md", run("write", "Notes/Release 2.0", "--content", "x").stdout)
        assert_in("Written: notes/plan.md", run("write", "Notes/Plan.md", "--content", "x").stdout)
        assert_in("Written: notes/diagram.png", run("write", "Notes/Diagram.PNG", "--content", "x").stdout)


@test("rename: a dotted title still gets .md")
def _():
    with harness_full() as (run, seed):
        seed({"docs/a.md": "x"})
        assert_in("docs/release-2-0.md", run("rename", "docs/a.md", "--to", "Release 2.0").stdout)


@test("slugify_segment: digits-only suffixes are not extensions")
def _():
    assert_eq(slugify_segment("Python 3.12", keep_ext=True), "python-3-12")
    assert_eq(slugify_segment("a.mp4", keep_ext=True), "a.mp4")


@test("split_extension: only listed file extensions count, in any case")
def _():
    from scripts.paths import FILE_EXTENSIONS, split_extension
    for ext in sorted(FILE_EXTENSIONS):
        assert_eq(split_extension(f"a.{ext}"), ("a", f".{ext}"), ext)
        assert_eq(split_extension(f"a.{ext.upper()}"), ("a", f".{ext.upper()}"), ext)
    assert_eq(split_extension("A.PNG"), ("A", ".PNG"))
    for title in ("Node.js", "ASP.NET", "Notion.so", "v2.0b", "Python 3.12", "a.py", "a.html", "a.ai", "a.io"):
        assert_eq(split_extension(title), (title, ""), title)
    assert_eq(split_extension(".md"), (".md", ""))
    assert_eq(split_extension("a.b.png"), ("a.b", ".png"))


@test("write: product names and versions with dots get .md, listed attachments keep their extension")
def _():
    with harness_full() as (run, _seed):
        for title, want in [("Node.js", "node-js.md"), ("ASP.NET", "asp-net.md"),
                            ("Notes v2.0b", "notes-v2-0b.md"), ("a.b.c", "a-b-c.md"),
                            ("Photo.PNG", "photo.png"), ("foo.docx", "foo.docx"), ("clip.heic", "clip.heic")]:
            assert_in(f"Written: notes/{want}", run("write", f"Notes/{title}", "--content", "x").stdout)


@test("write: Node.js updates an existing Node.js.md in place instead of making node.js")
def _():
    with harness_full() as (run, seed):
        seed({"Notes/Node.js.md": "OLD"})
        assert_in("Written: Notes/Node.js.md", run("write", "Notes/Node.js", "--content", "NEW").stdout)
        assert_in("NEW", run("read", "Notes/Node.js.md").stdout)
        assert_not_in("Notes/node.js", run("list", "Notes").stdout)


@test("read and delete: an existing listed attachment keeps working")
def _():
    with harness_full() as (run, seed):
        seed({"att/photo.png": "P", "att/clip.heic": "H"})
        assert_in("P", run("read", "att/photo.png").stdout)
        run("delete", "att/clip.heic")
        assert_in("clip.heic", run("read", "att/clip.heic", expect_ok=False).stderr)


@test("write: a dotted title prints one normalization notice, not two")
def _():
    with harness_full() as (run, _seed):
        r = run("write", "Notes/Node.js", "--content", "x")
        assert_eq(r.stderr.count("normalized path"), 1, r.stderr)


# -- updating and searching leave paths alone -------------------------------

@test("read, meta, and patch send the path exactly as given")
def _():
    with harness_with_port() as (run, seed, port):
        seed({"Projects/My Note.md": "---\ntitle: X\n---\n# X\n\n## Goals\nship\n"})
        run("read", "Projects/My Note.md")
        assert_in("Projects/My%20Note.md", get_last_request(port))
        run("meta", "Projects/My Note.md", "--set", "status=active")
        assert_in("Projects/My%20Note.md", get_last_request(port))
        run("patch", "Projects/My Note.md", "--target-type", "heading", "--target", "Goals",
            "--content", "x", "--operation", "append")
        assert_in("Projects/My%20Note.md", get_last_request(port))


# -- brain ------------------------------------------------------------------

@test("brain: scope and title are slugified, accents included")
def _():
    with harness_full() as (run, _seed):
        r = run("brain", "decision", "--scope", "Café App", "--title", "Use JWT, Not Cookies!",
                "--content", "x")
        assert_in("projects/cafe-app/decisions/", r.stdout)
        assert_in("-use-jwt-not-cookies.md", r.stdout)


@test("brain: a new top-level scope isn't special-cased")
def _():
    with harness_full() as (run, _seed):
        r = run("brain", "learning", "--scope", "writing", "--title", "Openers", "--content", "x")
        assert_in("projects/writing/learnings/", r.stdout)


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
