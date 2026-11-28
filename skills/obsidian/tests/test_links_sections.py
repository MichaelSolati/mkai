#!/usr/bin/env python3
"""Links and sections: link matching, fence handling, fatal errors, and byte-exact section writes.

Failures the mock server can't produce come from a stub client.
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
from argparse import Namespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from helpers import FATAL_STATUSES, assert_eq, assert_in, assert_not_in
from test_folder_safety import StubClient
from scripts import files, links, sections
from scripts.client import ObsidianError
from scripts.utils import iter_headings

TESTS: list[tuple[str, ...]] = []


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def raises(fn):
    """Call *fn* and return the ObsidianError it raises."""
    try:
        fn()
    except ObsidianError as e:
        return e
    raise AssertionError("no ObsidianError was raised")


def rewrite(text: str, old: str = "a/x.md", new: str = "b/x.md") -> str:
    return links.rewrite_text(text, links._LinkMap({old: new}, [new, "n.md"]))


def capture(fn) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn()
    return buf.getvalue()


# -- C1: fatal statuses -----------------------------------------------------

@test("rewrite_links: offline, TLS-pin and rejected-key errors on a write propagate")
def _():
    for status in FATAL_STATUSES:
        client = StubClient({"b/x.md": "x", "n.md": "[[a/x]]"})
        client.fail[("PUT", "n.md")] = status
        e = raises(lambda: links.rewrite_links(client, {"a/x.md": "b/x.md"}))
        assert_eq(e.status, status)


@test("rewrite_links: an ordinary write failure is reported and the run continues")
def _():
    client = StubClient({"b/x.md": "x", "n.md": "[[a/x]]", "o.md": "[[a/x]]"})
    client.fail[("PUT", "n.md")] = 500
    changed, failed = links.rewrite_links(client, {"a/x.md": "b/x.md"})
    assert_eq(changed, ["o.md"])
    assert_eq(failed, ["n.md"])


# -- C2: CommonMark fences --------------------------------------------------

@test("fences: a shorter fence inside a longer one does not close it")
def _():
    out = rewrite("````\n```\n[[a/x]]\n````\n[[a/x]]")
    assert_eq(out, "````\n```\n[[a/x]]\n````\n[[b/x]]")


@test("fences: a four-space indented line is code, not a fence")
def _():
    assert_eq(rewrite("    ```\n[[a/x]]"), "    ```\n[[b/x]]")


@test("fences: a different fence character inside a block does not close it")
def _():
    assert_eq(rewrite("```\n~~~\n[[a/x]]\n```\n[[a/x]]"), "```\n~~~\n[[a/x]]\n```\n[[b/x]]")


@test("fences: a longer closing fence closes; one with trailing text does not")
def _():
    assert_eq(rewrite("```\n[[a/x]]\n`````\n[[a/x]]"), "```\n[[a/x]]\n`````\n[[b/x]]")
    assert_eq(rewrite("```\n``` js\n[[a/x]]\n```\n[[a/x]]"), "```\n``` js\n[[a/x]]\n```\n[[b/x]]")


@test("fences: up to three spaces of indent still open and close a fence")
def _():
    assert_eq(rewrite("   ```\n[[a/x]]\n  ```\n[[a/x]]"), "   ```\n[[a/x]]\n  ```\n[[b/x]]")


@test("iter_headings: honors fence length, character and indent")
def _():
    lines = ["````", "```", "# in", "````", "# out", "    ```", "# also out"]
    assert_eq([t for _i, _l, t in iter_headings(lines)], ["out", "also out"])
    assert_eq([t for _i, _l, t in iter_headings(["```", "~~~", "# in", "```", "# out"])], ["out"])


# -- C3 / C4: link shapes ---------------------------------------------------

@test("rewrite: an escaped pipe alias in a table cell is rewritten and kept")
def _():
    assert_eq(rewrite("| [[a/x\\|label]] | [[a/x#h\\|l2]] |"), "| [[b/x\\|label]] | [[b/x#h\\|l2]] |")


@test("rewrite: a Markdown link with a title is rewritten and the title kept")
def _():
    assert_eq(rewrite('[t](a/x.md "T") [u](a/x.md \'U\') [v](a/x.md#h "V")'),
              '[t](b/x.md "T") [u](b/x.md \'U\') [v](b/x.md#h "V")')


@test("rewrite: a percent-encoded Markdown target stays encoded")
def _():
    assert_eq(rewrite("[t](a/my%20x.md)", "a/my x.md", "b/my x.md"), "[t](b/my%20x.md)")


@test("rewrite: an angle-bracket Markdown target stays wrapped")
def _():
    assert_eq(rewrite("[t](<a/my x.md>)", "a/my x.md", "b/my x.md"), "[t](<b/my x.md>)")


@test("find_link_lines: finds escaped-pipe and titled Markdown links")
def _():
    client = StubClient({"a/x.md": "t", "c.md": "| [[a/x\\|al]] |", "d.md": '[t](a/x.md "T")'})
    assert_eq(links.find_link_lines(client, ["a/x.md"]),
              [("c.md", 1, "| [[a/x\\|al]] |"), ("d.md", 1, '[t](a/x.md "T")')])


# -- C5 / C6: finding links -------------------------------------------------

@test("find_linking_notes: links inside code fences and inline code do not count")
def _():
    client = StubClient({"a.md": "t", "b.md": "```\n[[a]]\n```\n`[[a]]`", "c.md": "real [[a]]"})
    assert_eq(links.find_linking_notes(client, ["a.md"]), ["c.md"])


@test("find_linking_notes: the target itself is skipped; Markdown links count")
def _():
    client = StubClient({"a.md": "[[a]] self", "m.md": "[x](a.md)", "n.md": "[[a]]", "o.md": "none"})
    assert_eq(links.find_linking_notes(client, ["a.md"]), ["m.md", "n.md"])


@test("find_linking_notes: a note with several links is listed once, in vault order")
def _():
    client = StubClient({"a.md": "t", "n.md": "[[a]]\n[[a]]", "o.md": "[[a]]"})
    assert_eq(links.find_linking_notes(client, ["a.md"]), ["n.md", "o.md"])


@test("find_link_lines: one entry per line, with text stripped and numbered from 1")
def _():
    client = StubClient({"a.md": "t", "n.md": "x\n  [[a]] and [[a|again]] and [y](a.md)  \nz\n[[a#h]]\r\n"})
    assert_eq(links.find_link_lines(client, ["a.md"]),
              [("n.md", 2, "[[a]] and [[a|again]] and [y](a.md)"), ("n.md", 4, "[[a#h]]")])


@test("find_link_lines: a bare stem shared with another note is not a link to this file")
def _():
    client = StubClient({"a/same.md": "t", "b/same.md": "t", "n.md": "[[same]]\n[[a/same]]"})
    assert_eq(links.find_link_lines(client, ["a/same.md"]), [("n.md", 2, "[[a/same]]")])


@test("find_link_lines: fatal statuses propagate from the listing and from reads")
def _():
    for status in FATAL_STATUSES:
        for key in (("GET", ""), ("GET", "n.md")):
            client = StubClient({"a.md": "t", "n.md": "[[a]]"})
            client.fail[key] = status
            e = raises(lambda: links.find_link_lines(client, ["a.md"]))
            assert_eq(e.status, status)


@test("find_link_lines: a note that can't be read for an ordinary reason is skipped")
def _():
    client = StubClient({"a.md": "t", "n.md": "[[a]]", "o.md": "[[a]]"})
    client.fail[("GET", "n.md")] = 500
    assert_eq(links.find_link_lines(client, ["a.md"]), [("o.md", 1, "[[a]]")])


@test("delete: lists each backlink as file:line  text, once, and skips code and other notes")
def _():
    client = StubClient({
        "a/t.md": "t",
        "n.md": "x\n[[t]] and [[a/t]]\n```\n[[t]]\n```\n",
        "b/t.md": "other",
        "m.md": "[[t|x]]",
    })
    out = capture(lambda: files.cmd_delete(client, Namespace(path="a/t.md", dry_run=True)))
    assert_eq(out, "Backlinks pointing at a/t.md (manual review needed):\n"
                   "  n.md:2  [[t]] and [[a/t]]\n"
                   "Would delete: a/t.md\n")


@test("delete: a Markdown link is reported")
def _():
    client = StubClient({"a/t.md": "t", "n.md": "see [t](a/t.md)"})
    out = capture(lambda: files.cmd_delete(client, Namespace(path="a/t.md", dry_run=True)))
    assert_in("  n.md:1  see [t](a/t.md)\n", out)


@test("delete: offline, TLS-pin and rejected-key errors stop it before anything is deleted")
def _():
    for status in FATAL_STATUSES:
        client = StubClient({"a/t.md": "t", "n.md": "[[a/t]]"})
        client.fail[("GET", "")] = status
        e = raises(lambda: files.cmd_delete(client, Namespace(path="a/t.md", dry_run=False)))
        assert_eq(e.status, status)
        assert_in("a/t.md", client.vault)


# -- C7: byte-exact section writes -----------------------------------------

DOC = "# T\n\n## B\n\nbody\n\n## C\n\nmore\n"


def ns(**kw):
    return Namespace(path="n.md", **kw)


@test("section-rename: B to B2 and back leaves the file byte-identical")
def _():
    client = StubClient({"n.md": DOC})
    sections.cmd_section_rename(client, ns(from_heading="B", to_heading="B2"))
    assert_eq(client.vault["n.md"], DOC.replace("## B", "## B2"))
    sections.cmd_section_rename(client, ns(from_heading="B2", to_heading="B"))
    assert_eq(client.vault["n.md"], DOC)


@test("section writes keep a missing final newline missing")
def _():
    client = StubClient({"n.md": "## B\n\nbody"})
    sections.cmd_section_rename(client, ns(from_heading="B", to_heading="Z"))
    assert_eq(client.vault["n.md"], "## Z\n\nbody")


@test("inject after the last section adds one blank line before the block and none after")
def _():
    client = StubClient({"n.md": DOC})
    sections.cmd_inject(client, ns(heading="C", position="after", content="NEW\n", file=None))
    assert_eq(client.vault["n.md"], DOC + "\nNEW\n")


@test("inject --position before puts the block above the heading")
def _():
    client = StubClient({"n.md": DOC})
    sections.cmd_inject(client, ns(heading="C", position="before", content="NEW", file=None))
    assert_eq(client.vault["n.md"], "# T\n\n## B\n\nbody\n\nNEW\n\n## C\n\nmore\n")


@test("inject between sections leaves exactly one blank line on each side")
def _():
    client = StubClient({"n.md": DOC})
    sections.cmd_inject(client, ns(heading="B", position="after", content="NEW", file=None))
    assert_eq(client.vault["n.md"], "# T\n\n## B\n\nbody\n\nNEW\n\n## C\n\nmore\n")


@test("section writes on a CRLF note keep every line ending CRLF")
def _():
    crlf = DOC.replace("\n", "\r\n")
    for name, run in (
        ("rename", lambda c: sections.cmd_section_rename(c, ns(from_heading="B", to_heading="Z"))),
        ("inject", lambda c: sections.cmd_inject(c, ns(heading="B", position="after", content="N1\nN2", file=None))),
        ("inject-before", lambda c: sections.cmd_inject(c, ns(heading="B", position="before", content="N", file=None))),
        ("delete", lambda c: sections.cmd_section_delete(c, ns(heading="B"))),
        ("move", lambda c: sections.cmd_section_move(c, ns(heading="B", after="C"))),
    ):
        client = StubClient({"n.md": crlf})
        run(client)
        out = client.vault["n.md"]
        assert_eq(out.count("\n"), out.count("\r\n"), f"{name}: bare LF in {out!r}")
        assert out != crlf, name


@test("section-rename on CRLF and back is byte-identical")
def _():
    crlf = DOC.replace("\n", "\r\n")
    client = StubClient({"n.md": crlf})
    sections.cmd_section_rename(client, ns(from_heading="B", to_heading="B2"))
    sections.cmd_section_rename(client, ns(from_heading="B2", to_heading="B"))
    assert_eq(client.vault["n.md"], crlf)


# -- mutants: section behavior ---------------------------------------------

@test("section-move: the moved block gets one blank line before it and none doubled")
def _():
    client = StubClient({"n.md": DOC})
    sections.cmd_section_move(client, ns(heading="B", after="C"))
    assert_eq(client.vault["n.md"], "# T\n\n## C\n\nmore\n\n## B\n\nbody\n")
    sections.cmd_section_move(client, ns(heading="C", after="B"))
    assert_eq(client.vault["n.md"], "# T\n\n## B\n\nbody\n\n## C\n\nmore\n")


@test("section commands match headings case-insensitively")
def _():
    client = StubClient({"n.md": DOC})
    sections.cmd_section_rename(client, ns(from_heading="b", to_heading="Z"))
    assert_in("## Z\n", client.vault["n.md"])
    sections.cmd_inject(client, ns(heading="c", position="after", content="NEW", file=None))
    assert_in("NEW", client.vault["n.md"])
    assert_eq(sections.find_section_bounds(["# Title", "x"], "tItLe"), (0, 2))


@test("section-delete reports how many lines it removed")
def _():
    client = StubClient({"n.md": DOC})
    out = capture(lambda: sections.cmd_section_delete(client, ns(heading="B")))
    assert_eq(out, "Deleted section [B] (4 lines) from n.md\n")
    assert_eq(client.vault["n.md"], "# T\n\n## C\n\nmore\n")


@test("section commands never leave a lone CR, in CRLF or LF notes, with or without a final newline")
def _():
    ops = {
        "delete last": lambda c: sections.cmd_section_delete(c, ns(heading="B")),
        "delete first": lambda c: sections.cmd_section_delete(c, ns(heading="A")),
        "move": lambda c: sections.cmd_section_move(c, ns(heading="B", after="A")),
        "rename": lambda c: sections.cmd_section_rename(c, ns(from_heading="B", to_heading="Z")),
        "inject": lambda c: sections.cmd_inject(c, ns(heading="B", position="after", content="NEW", file=None)),
    }
    for eol in ("\n", "\r\n"):
        for final in (True, False):
            seed = f"# T{eol}{eol}## A{eol}{eol}text{eol}{eol}## B{eol}{eol}b" + (eol if final else "")
            for name, op in ops.items():
                client = StubClient({"n.md": seed})
                op(client)
                out = client.vault["n.md"]
                label = f"{name} eol={eol!r} final={final}: {out!r}"
                assert_eq(re.search(r"\r(?!\n)", out), None, label)
                if eol == "\n":
                    assert_not_in("\r", out, label)
                if final:
                    assert_eq(out.endswith(eol), True, label)


@test("inject and section-move on a note with no final newline keep every line ending in the note's style")
def _():
    ops = {
        "inject after last": lambda c: sections.cmd_inject(c, ns(heading="B", position="after", content="NEW", file=None)),
        "inject before": lambda c: sections.cmd_inject(c, ns(heading="B", position="before", content="NEW", file=None)),
        "move last up": lambda c: sections.cmd_section_move(c, ns(heading="B", after="A")),
        "move first down": lambda c: sections.cmd_section_move(c, ns(heading="A", after="B")),
    }
    for eol in ("\n", "\r\n"):
        for final in (True, False):
            seed = f"# T{eol}{eol}## A{eol}{eol}text{eol}{eol}## B{eol}{eol}b" + (eol if final else "")
            for name, op in ops.items():
                client = StubClient({"n.md": seed})
                op(client)
                out = client.vault["n.md"]
                label = f"{name} eol={eol!r} final={final}: {out!r}"
                assert_eq(out.replace("\r\n", "").count("\n"), 0 if eol == "\r\n" else out.count("\n"), label)
                assert_eq(out.endswith(eol), final, label)


@test("section-delete of the last section in a CRLF note with no final newline ends on CRLF")
def _():
    client = StubClient({"n.md": "# A\r\n\r\ntext\r\n\r\n## B\r\n\r\nb"})
    sections.cmd_section_delete(client, ns(heading="B"))
    assert_eq(client.vault["n.md"], "# A\r\n\r\ntext\r\n")


# -- C12: add-link ----------------------------------------------------------

class NoteClient(StubClient):
    """Serves a note+json body for the add-link read; PATCH goes through the stub's failure table."""

    def request(self, method, path, *, accept="application/json", **kw):
        if method == "GET" and accept == "application/vnd.olrapi.note+json":
            self.log.append((method, path[len("/vault/"):]))
            return {"frontmatter": {}}
        return super().request(method, path, accept=accept, **kw)


@test("add-link: prints Linked only after the PATCH worked")
def _():
    client = NoteClient({"a.md": "x", "b.md": "y"})
    out = capture(lambda: links.cmd_add_link(client, Namespace(path="a.md", to="b.md", bidirectional=False)))
    assert_eq(out, "Linked: a.md → [[b]]\n")


@test("add-link: offline, TLS-pin and rejected-key errors propagate and nothing says Linked")
def _():
    for status in FATAL_STATUSES:
        client = NoteClient({"a.md": "x", "b.md": "y"})
        client.fail[("PATCH", "a.md")] = status
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            e = raises(lambda: links.cmd_add_link(client, Namespace(path="a.md", to="b.md", bidirectional=False)))
        assert_eq(e.status, status)
        assert_not_in("Linked", buf.getvalue())


@test("add-link: an ordinary PATCH failure exits with an error and does not say Linked")
def _():
    client = NoteClient({"a.md": "x", "b.md": "y"})
    client.fail[("PATCH", "a.md")] = 500
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            links.cmd_add_link(client, Namespace(path="a.md", to="b.md", bidirectional=False))
    except SystemExit as e:
        assert_in("a.md", str(e))
    else:
        raise AssertionError("a failed link did not exit")
    assert_not_in("Linked", buf.getvalue())


# -- mutants: round 2 ---------------------------------------------------------

@test("inject: CRLF content into a CRLF note leaves no doubled carriage return")
def _():
    crlf = DOC.replace("\n", "\r\n")
    client = StubClient({"n.md": crlf})
    sections.cmd_inject(client, ns(heading="B", position="after", content="A\r\nB", file=None))
    out = client.vault["n.md"]
    assert_not_in("\r\r", out)
    assert_in("A\r\nB\r\n", out)


@test("add-link --bidirectional: an ordinary PATCH failure on the target exits and prints only the first Linked")
def _():
    client = NoteClient({"a.md": "x", "b.md": "y"})
    client.fail[("PATCH", "b.md")] = 500
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            links.cmd_add_link(client, Namespace(path="a.md", to="b.md", bidirectional=True))
    except SystemExit as e:
        assert_in("b.md", str(e))
    else:
        raise AssertionError("a failed reverse link did not exit")
    assert_eq(buf.getvalue(), "Linked: a.md → [[b]]\n")


@test("add-link --bidirectional: a fatal status on the target PATCH propagates")
def _():
    for status in FATAL_STATUSES:
        client = NoteClient({"a.md": "x", "b.md": "y"})
        client.fail[("PATCH", "b.md")] = status
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            e = raises(lambda: links.cmd_add_link(client, Namespace(path="a.md", to="b.md", bidirectional=True)))
        assert_eq(e.status, status)
        assert_eq(buf.getvalue(), "Linked: a.md → [[b]]\n")


@test("inject --position before on a heading at line 0 adds no blank line at the top")
def _():
    client = StubClient({"n.md": "## B\n\nbody\n"})
    sections.cmd_inject(client, ns(heading="B", position="before", content="NEW", file=None))
    assert_eq(client.vault["n.md"], "NEW\n\n## B\n\nbody\n")


@test("fences: a backtick fence with a backtick in its info string is not a fence")
def _():
    assert_eq(rewrite("``` a`b\n[[a/x]]"), "``` a`b\n[[b/x]]")
    assert_eq(rewrite("~~~ a`b\n[[a/x]]\n~~~"), "~~~ a`b\n[[a/x]]\n~~~")


@test("fences: a link on the opening fence line is left alone")
def _():
    text = "```md [[a/x]]\n[[a/x]]\n```\n[[a/x]]"
    assert_eq(rewrite(text), "```md [[a/x]]\n[[a/x]]\n```\n[[b/x]]")


# -- Markdown links relative to the note, `./` prefixes --------------------

def rewrite_md(text: str, old: str, new: str, note: str = "") -> str:
    return links.rewrite_text(text, links._LinkMap({old: new}, [new, "n.md"]), note)


@test("md links: a './' link at the vault root is followed to the new path, keeping the './'")
def _():
    assert_eq(rewrite_md("[y](./m1.md)", "m1.md", "sub/m1.md", "m2.md"), "[y](./sub/m1.md)")
    assert_eq(rewrite_md('[x](m1.md "t") [y](./m1.md)', "m1.md", "sub/m1.md", "m2.md"),
              '[x](sub/m1.md "t") [y](./sub/m1.md)')


@test("md links: a link relative to the note's folder is rewritten relative to that folder")
def _():
    assert_eq(rewrite_md("[t](../m1.md)", "m1.md", "sub/m1.md", "a/n.md"), "[t](../sub/m1.md)")
    assert_eq(rewrite_md("[t](m1.md)", "a/m1.md", "b/m1.md", "a/n.md"), "[t](../b/m1.md)")
    assert_eq(rewrite_md("[t](./m1.md#h)", "a/m1.md", "a/sub/m1.md", "a/n.md"), "[t](./sub/m1.md#h)")


@test("md links: a vault-root path still matches from a note in a folder")
def _():
    assert_eq(rewrite_md("[t](a/m1.md)", "a/m1.md", "b/m1.md", "c/n.md"), "[t](b/m1.md)")


@test("md links: a '../' that leaves the vault is left alone")
def _():
    assert_eq(rewrite_md("[t](../m1.md)", "m1.md", "sub/m1.md", "n.md"), "[t](../m1.md)")


@test("find_link_lines: a './' link and a titled link both count as backlinks")
def _():
    client = StubClient({"m1.md": "one", "m2.md": '[x](m1.md "t")\n[y](./m1.md)\n', "d/n.md": "[z](../m1.md)"})
    found = links.find_link_lines(client, ["m1.md"])
    assert_eq(sorted((n, i) for n, i, _t in found), [("d/n.md", 1), ("m2.md", 1), ("m2.md", 2)])


# -- Batch B: link matching (B-1, B-2, B-13, B-14) ----------------------------

def lm(text, old, new, others=(), note=""):
    """Rewrite *text* after the move old -> new, with *others* also in the vault."""
    return links.rewrite_text(text, links._LinkMap({old: new}, [new, "n.md", *others]), note)


def capture2(fn):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        fn()
    return out.getvalue(), err.getvalue()


@test("links: a path written in another case is rewritten in the author's casing style")
def _():
    got = lm("[[Notes/Note]] [[NOTES/NOTE]] [[notes/note]] ![[Notes/Note#H|a]] [[Notes/note]]",
             "notes/note.md", "archive/note.md")
    assert_eq(got, "[[archive/note]] [[ARCHIVE/NOTE]] [[archive/note]] ![[archive/note#H|a]] [[Archive/note]]")


@test("links: a bare name written in another case is rewritten in the author's casing style")
def _():
    got = lm("[[oldname]] [[OldName]] [[OLDNAME]] [[oldname.md]]", "OldName.md", "NewName.md")
    assert_eq(got, "[[newname]] [[NewName]] [[NEWNAME]] [[newname.md]]")


@test("links: a Markdown link in another case is rewritten, in plain, <> and %20 forms")
def _():
    assert_eq(lm("[t](Notes/Note.md) [u](<NOTES/note.md>)", "notes/note.md", "archive/note.md"),
              "[t](archive/note.md) [u](<archive/note.md>)")
    assert_eq(lm("[t](My%20notes/note.md)", "my notes/note.md", "archive/note.md"), "[t](Archive/note.md)")


@test("links: a case-only rename rewrites the old spelling and is idempotent")
def _():
    got = lm("[[a/Foo]] [[a/foo]]", "a/Foo.md", "a/foo.md")
    assert_eq(got, "[[a/foo]] [[a/foo]]")


@test("links: two notes that differ only in case keep a path exact and a bare name alone")
def _():
    got = lm("[[a/X]] [[x]] [[a/x]]", "a/x.md", "a/y.md", others=["a/X.md"])
    assert_eq(got, "[[a/X]] [[x]] [[a/y]]")


@test("find_link_lines: a link in another case counts as a backlink")
def _():
    client = StubClient({"notes/note.md": "t", "n.md": "see [[NOTES/NOTE]]\n"})
    assert_eq([(n, i) for n, i, _t in links.find_link_lines(client, ["notes/note.md"])], [("n.md", 1)])


@test("links: a bare name that the new name would make ambiguous is rewritten to the full path")
def _():
    assert_eq(lm("[[old]] [[old.md]]", "z/old.md", "z/new.md", others=["k/new.md"]), "[[z/new]] [[z/new.md]]")
    assert_eq(lm("[[old]] [[old.md]]", "z/old.md", "z/new.md"), "[[new]] [[new.md]]")


@test("links: two moves that leave a shared new name fall back to the full path")
def _():
    moves = {"a/old.md": "a/new.md", "b/new.md": "c/new.md"}
    lk = links._LinkMap(moves, ["a/new.md", "c/new.md", "n.md"])
    assert_eq(links.rewrite_text("[[old]]", lk), "[[a/new]]")


@test("rewrite_links: a moved attachment's bare name is counted against every file, not only notes")
def _():
    client = StubClient({"docs/new.png": "p", "other/pic.png": "q", "n.md": "![[pic.png]]"})
    changed, _failed = links.rewrite_links(client, {"docs/pic.png": "docs/new.png"})
    assert_eq(changed, [])
    assert_eq(client.vault["n.md"], "![[pic.png]]")
    client = StubClient({"docs/new.png": "p", "n.md": "![[pic.png]]"})
    links.rewrite_links(client, {"docs/pic.png": "docs/new.png"})
    assert_eq(client.vault["n.md"], "![[new.png]]")


@test("find_link_lines: a non-note target's bare name is counted against every file")
def _():
    client = StubClient({"docs/pic.png": "p", "other/pic.png": "q", "n.md": "![[pic.png]]"})
    assert_eq(links.find_link_lines(client, ["docs/pic.png"]), [])
    client = StubClient({"docs/pic.png": "p", "n.md": "![[pic.png]]"})
    assert_eq([n for n, _i, _t in links.find_link_lines(client, ["docs/pic.png"])], ["n.md"])


@test("code spans: a double-backtick span with a backtick inside is skipped whole")
def _():
    assert_eq(rewrite("`[[a/x]]`"), "`[[a/x]]`")
    assert_eq(rewrite("``a`b [[a/x]]`` [[a/x]]"), "``a`b [[a/x]]`` [[b/x]]")
    assert_eq(rewrite("`unclosed [[a/x]]"), "`unclosed [[b/x]]")
    assert_eq(rewrite("`a` [[a/x]] `b`"), "`a` [[b/x]] `b`")
    assert_eq(links.outside_code_spans("a ``b`c`` d"), ["a ", "``b`c``", " d"])


# -- Batch B: heading parsing (B-3) --------------------------------------------

def heads(text: str):
    return [(lvl, t) for _i, lvl, t in iter_headings(text.split("\n"))]


@test("iter_headings: CommonMark ATX rules (closing hashes, indent, tab, empty, 7 hashes)")
def _():
    rows = [
        ("# A #", [(1, "A")]), ("## Old ##", [(2, "Old")]), ("# A#", [(1, "A#")]), ("# A \\#", [(1, "A \\#")]),
        ("   ## B", [(2, "B")]), ("    ## B", []), ("#\tTab", [(1, "Tab")]),
        ("#", []), ("##", []), ("####### x", []), ("#hash", []),
    ]
    for text, want in rows:
        assert_eq(heads(text), want, repr(text))


@test("iter_headings: setext headings count, as a one-line paragraph over === or ---")
def _():
    assert_eq(heads("Title\n==="), [(1, "Title")])
    assert_eq(heads("x\n\nSub\n---\ny"), [(2, "Sub")])
    assert_eq([i for i, _l, _t in iter_headings(["x", "", "Sub", "---"])], [2])
    rows = [("- item\n---", []), ("one\ntwo\n---", []), ("para\n\n---", []), ("```\nT\n===\n```", []),
            ("> q\n---", []), ("    code\n---", [])]
    for text, want in rows:
        assert_eq(heads(text), want, repr(text))


@test("iter_headings: a # line inside frontmatter is not a heading, and the closing --- is not an underline")
def _():
    assert_eq(heads("---\ntitle: x\n# not heading\n---\nbody"), [])
    assert_eq(heads("---\ntitle: x\n---\n# H"), [(1, "H")])


@test("toc: a setext heading shows up with its text line number")
def _():
    client = StubClient({"n.md": "Title\n===\n\n## Two ##\n"})
    out = capture(lambda: files.cmd_toc(client, Namespace(path="n.md")))
    assert_eq(out, "  L1 # Title\n  L4   ## Two\n")


@test("section commands: a setext section deletes whole and renames keeping its underline")
def _():
    client = StubClient({"n.md": "T\n===\nx\n\nSub\n---\ny\n\nOther\n===\nz\n"})
    sections.cmd_section_delete(client, ns(heading="Sub"))
    assert_eq(client.vault["n.md"], "T\n===\nx\n\nOther\n===\nz\n")
    client = StubClient({"n.md": "T\n===\nx\n"})
    sections.cmd_section_rename(client, ns(from_heading="T", to_heading="New"))
    assert_eq(client.vault["n.md"], "New\n===\nx\n")


@test("section-rename: an ATX heading with closing hashes is found, and a frontmatter # line is left alone")
def _():
    client = StubClient({"n.md": "---\n# Old\n---\n## Old ##\n"})
    sections.cmd_section_rename(client, ns(from_heading="Old", to_heading="New"))
    assert_eq(client.vault["n.md"], "---\n# Old\n---\n## New\n")


# -- Batch B: duplicate headings (B-4), moves (B-5), rename edge cases (B-15) -

DUP = "# T\n\n## B\n\nfirst\n\n## B\n\nsecond\n\n## C\n\nz\n"
DUP_MSG = "[obsidian] 2 headings match 'B' (lines 3, 7); using the first.\n"


@test("duplicate headings: every section command uses the first and says so on stderr")
def _():
    client = StubClient({"n.md": DUP})
    out, err = capture2(lambda: sections.cmd_section_delete(client, ns(heading="B")))
    assert_eq(client.vault["n.md"], "# T\n\n## B\n\nsecond\n\n## C\n\nz\n")
    assert_eq(err, DUP_MSG)
    client = StubClient({"n.md": DUP})
    _o, err = capture2(lambda: sections.cmd_section_rename(client, ns(from_heading="B", to_heading="Z")))
    assert_eq(client.vault["n.md"], DUP.replace("## B", "## Z", 1))
    assert_eq(err, DUP_MSG)
    client = StubClient({"n.md": DUP})
    _o, err = capture2(lambda: sections.cmd_inject(client, ns(heading="B", position="after", content="NEW", file=None)))
    assert_in("first\n\nNEW\n\n## B\n\nsecond", client.vault["n.md"])
    assert_eq(err, DUP_MSG)
    client = StubClient({"n.md": DUP})
    _o, err = capture2(lambda: sections.cmd_section_move(client, ns(heading="B", after="C")))
    assert_eq(client.vault["n.md"], "# T\n\n## B\n\nsecond\n\n## C\n\nz\n\n## B\n\nfirst\n")
    assert_eq(err, DUP_MSG)


@test("duplicate headings: a duplicate --after target uses the first; a unique heading is silent")
def _():
    client = StubClient({"n.md": DUP})
    _o, err = capture2(lambda: sections.cmd_section_move(client, ns(heading="C", after="B")))
    assert_in("## B\n\nfirst\n\n## C\n\nz\n\n## B\n\nsecond", client.vault["n.md"])
    assert_eq(err, DUP_MSG)
    client = StubClient({"n.md": DOC})
    _o, err = capture2(lambda: sections.cmd_section_delete(client, ns(heading="B")))
    assert_eq(err, "")


CHILD = "# T\n## B\nx\n### child\ny\n## C\nz\n"


@test("section-move: moving a section after its own child or itself says so and writes nothing")
def _():
    for after, name in (("child", "child"), ("B", "B")):
        client = StubClient({"n.md": CHILD})
        e = None
        try:
            sections.cmd_section_move(client, ns(heading="B", after=after))
        except SystemExit as exc:
            e = str(exc)
        assert_eq(e, f"Cannot move [B] after [{name}]: that heading is inside the section being moved.")
        assert_eq(client.vault["n.md"], CHILD)
        assert_not_in("PUT", [m for m, _p in client.log])


@test("section-move: a missing target still says it was not found")
def _():
    client = StubClient({"n.md": CHILD})
    try:
        sections.cmd_section_move(client, ns(heading="B", after="zz"))
    except SystemExit as exc:
        assert_eq(str(exc), "Target heading not found: 'zz'")
    else:
        raise AssertionError("no exit")


@test("section commands: a --from or --heading with the leading hashes gets a clear error")
def _():
    for run in (
        lambda c: sections.cmd_section_rename(c, ns(from_heading="## B", to_heading="Z")),
        lambda c: sections.cmd_inject(c, ns(heading="## B", position="after", content="N", file=None)),
        lambda c: sections.cmd_section_delete(c, ns(heading="## B")),
    ):
        client = StubClient({"n.md": DOC})
        try:
            run(client)
        except SystemExit as exc:
            assert_in("without the leading #", str(exc))
        else:
            raise AssertionError("no exit")
        assert_eq(client.vault["n.md"], DOC)


@test("section-rename: a new title with a newline is rejected and nothing is written")
def _():
    client = StubClient({"n.md": DOC})
    try:
        sections.cmd_section_rename(client, ns(from_heading="B", to_heading="Z\nbad"))
    except SystemExit as exc:
        assert_in("one line", str(exc))
    else:
        raise AssertionError("no exit")
    assert_eq(client.vault["n.md"], DOC)


@test("section-rename: an empty new title is rejected with exit 1 and nothing is written")
def _():
    for blank in ("", "   "):
        client = StubClient({"n.md": DOC, "r.md": "see [[n#B]]\n"})
        try:
            sections.cmd_section_rename(client, ns(from_heading="B", to_heading=blank))
        except SystemExit as exc:
            assert_eq(exc.code, "The new heading must not be empty.")
        else:
            raise AssertionError("no exit")
        assert_eq(client.vault["n.md"], DOC)
        assert_eq(client.vault["r.md"], "see [[n#B]]\n")
        assert_not_in("PUT", [m for m, _ in client.log])


@test("link regexes: a long line of unclosed openers is scanned in linear time, and a real link before it still follows")
def _():
    import time
    lm = links._LinkMap({"old.md": "new.md"}, ["new.md", "n.md"])
    for opener, real in (("[[a#", "[[old]]"), ("](a", "[x](old.md)")):
        junk = opener * 10000
        line = real + " " + junk
        start = time.monotonic()
        out = links.rewrite_text(line, lm)
        matches = sum(1 for _ in links.WIKILINK_RE.finditer(line)) + sum(1 for _ in links.MDLINK_RE.finditer(line))
        elapsed = time.monotonic() - start
        assert out == real.replace("old", "new") + " " + junk
        assert_eq(matches, 1)
        assert elapsed < 3, f"{opener!r}: {elapsed:.1f}s"


@test("link regexes: a link target of 1000 characters is recognized, one of 1001 is not")
def _():
    for want, n in ((True, 1000), (False, 1001)):
        assert_eq(bool(links.WIKILINK_RE.search("[[" + "a" * n + "]]")), want)
        assert_eq(bool(links.MDLINK_RE.search("](" + "a" * n + ")")), want)


@test("link regexes: a Markdown link heading of 1000 characters is recognized, one of 1001 is not")
def _():
    for want, n in ((True, 1000), (False, 1001)):
        assert_eq(bool(links.MDLINK_RE.search("](a#" + "h" * n + ")")), want)


# -- Batch B: heading links follow a section-rename (B-6) ---------------------

HL_N = "# T\n\n## Old\n\nsee [[#Old]] and [[#Old|z]]\n"
HL_M = ("[[n#Old]] [[n#old|al]] [[n.md#Old]] [[N#Old]] ![[n#T#Old]] [t](n.md#Old) [[#Old]] [[zz#Old]] "
        "[[n#Other]] `[[n#Old]]`\n")


@test("section-rename: heading links to the old title follow it across the vault")
def _():
    client = StubClient({"n.md": HL_N, "m.md": HL_M, "zz.md": "x"})
    out = capture(lambda: sections.cmd_section_rename(client, ns(from_heading="Old", to_heading="New Name")))
    assert_eq(client.vault["n.md"], "# T\n\n## New Name\n\nsee [[#New Name]] and [[#New Name|z]]\n")
    assert_eq(client.vault["m.md"],
              "[[n#New Name]] [[n#New Name|al]] [[n.md#New Name]] [[N#New Name]] ![[n#T#New Name]] "
              "[t](n.md#New%20Name) [[#Old]] [[zz#Old]] [[n#Other]] `[[n#Old]]`\n")
    assert_in("Updated heading links in 2 note(s).", out)


@test("section-rename: with no heading links it prints nothing extra and a CRLF note keeps CRLF")
def _():
    client = StubClient({"n.md": DOC, "m.md": "[[n#Other]]\n"})
    out = capture(lambda: sections.cmd_section_rename(client, ns(from_heading="B", to_heading="Z")))
    assert_eq(out, "Renamed [B] → [Z] in n.md\n")
    client = StubClient({"n.md": DOC, "m.md": "[[n#B]]\r\nx\r\n"})
    sections.cmd_section_rename(client, ns(from_heading="B", to_heading="Z"))
    assert_eq(client.vault["m.md"], "[[n#Z]]\r\nx\r\n")


@test("section-rename: a failing heading-link write is a warning; a fatal status propagates")
def _():
    client = StubClient({"n.md": DOC, "m.md": "[[n#B]]\n"})
    client.fail[("PUT", "m.md")] = 500
    out, err = capture2(lambda: sections.cmd_section_rename(client, ns(from_heading="B", to_heading="Z")))
    assert_in("Renamed [B]", out)
    assert_in("[warn] could not update heading links in: m.md", err)
    for status in FATAL_STATUSES:
        client = StubClient({"n.md": DOC, "m.md": "[[n#B]]\n"})
        client.fail[("PUT", "m.md")] = status
        e = raises(lambda: sections.cmd_section_rename(client, ns(from_heading="B", to_heading="Z")))
        assert_eq(e.status, status)


# -- Batch B: backlinks (B-7) -------------------------------------------------

def backlinks_out(client, path="notes/target.md"):
    return capture(lambda: links.cmd_backlinks(client, Namespace(path=path)))


@test("backlinks: lists every kind of link in path order, once per note, never code or itself")
def _():
    client = StubClient({
        "notes/target.md": "[[target]] self",
        "z.md": "[[target|alias]]",
        "a.md": "![[target]] and [[target]]",
        "m.md": "[t](notes/target.md)",
        "u.md": "[[NOTES/TARGET]]",
        "code.md": "`[[target]]`\n```\n[[target]]\n```\n",
        "ab.md": "[[targets]] [[notes/target2]]",
    })
    assert_eq(backlinks_out(client),
              "Backlinks for [[target]]:\n  - a.md\n  - m.md\n  - u.md\n  - z.md\n")


@test("backlinks: none found keeps its message; a folder index entry counts; offline propagates")
def _():
    client = StubClient({"notes/lone.md": "x", "o.md": "nothing"})
    assert_eq(backlinks_out(client, "notes/lone.md"), "No backlinks found for [[lone]]\n")
    client = StubClient({"notes/target.md": "x", "notes/index.md": "- [[target|Target]]\n"})
    assert_in("  - notes/index.md", backlinks_out(client))
    client = StubClient({"notes/target.md": "x"})
    client.fail[("GET", "")] = 3
    assert_eq(raises(lambda: backlinks_out(client)).status, 3)


# -- Batch B: a moved note's own relative Markdown links (B-8) -----------------

def rebase(text, moves, current, note):
    return links.rewrite_text(text, links._LinkMap(moves, current), note)


REL = '[a](../c/y.md) [b](./z.md) [c](../c/y.md#h "t") [d](<../c/y.md>) [e](../img/p.png) [f](w.md)'


@test("rebase: a moved note's ./ and ../ links to other notes follow it to the new folder")
def _():
    got = rebase(REL, {"d/x.md": "d/e/x.md"}, ["d/e/x.md", "c/y.md", "d/z.md", "w.md", "n.md"], "d/e/x.md")
    assert_eq(got, '[a](../../c/y.md) [b](../z.md) [c](../../c/y.md#h "t") [d](<../../c/y.md>) [e](../img/p.png) [f](w.md)')


@test("rebase: a CRLF note keeps CRLF, and a link whose target moves in the same batch gets the new path")
def _():
    got = rebase("[a](../c/y.md)\r\n[b](./z.md)\r\n", {"d/x.md": "d/e/x.md"}, ["d/e/x.md", "c/y.md", "d/z.md"], "d/e/x.md")
    assert_eq(got, "[a](../../c/y.md)\r\n[b](../z.md)\r\n")
    got = rebase("[a](../a/y.md)", {"d/x.md": "e/x.md", "a/y.md": "b/y.md"}, ["e/x.md", "b/y.md"], "e/x.md")
    assert_eq(got, "[a](../b/y.md)")


@test("rebase: same-depth moves, sibling folder moves and a plain rename change nothing")
def _():
    assert_eq(rebase("[a](../c/y.md)", {"d/x.md": "f/x.md"}, ["f/x.md", "c/y.md"], "f/x.md"), "[a](../c/y.md)")
    moves = {"d/x.md": "f/x.md", "d/y.md": "f/y.md"}
    assert_eq(rebase("[a](./y.md)", moves, ["f/x.md", "f/y.md"], "f/x.md"), "[a](./y.md)")
    assert_eq(rebase("[a](./z.md)", {"d/x.md": "d/w.md"}, ["d/w.md", "d/z.md"], "d/w.md"), "[a](./z.md)")


@test("rebase: a link that Obsidian already fixed stays byte-identical")
def _():
    cur = ["d/e/x.md", "d/z.md", "z.md", "n.md"]
    assert_eq(rebase("[b](../z.md)", {"d/x.md": "d/e/x.md"}, cur, "d/e/x.md"), "[b](../z.md)")


# -- Batch B: one shared helper, no private imports (B-9) ---------------------

@test("modules share strip_md and the link regexes; none imports a private name from links")
def _():
    scripts = Path(__file__).resolve().parent.parent / "scripts"
    for src in scripts.glob("*.py"):
        text = src.read_text()
        assert not re.search(r"from \.links import[^\n]*\b_\w", text), src.name
        assert "def _strip_md" not in text, src.name
    from scripts import utils as _utils
    assert_eq(_utils.strip_md("a/b.md"), "a/b")
    assert_eq(_utils.strip_md("a/b.png"), "a/b.png")
    for name in ("WIKILINK_RE", "MDLINK_RE", "outside_code_spans"):
        assert hasattr(links, name), name


# -- Batch B: related-link helper (B-10, B-11) ----------------------------------

class RelClient(StubClient):
    """Serves a note's frontmatter for the append read and records the related: writes."""

    def __init__(self, fm):
        super().__init__({"n.md": "x", "a.md": "y"})
        self.fm = fm
        self.patched: list = []

    def request(self, method, path, *, accept="application/json", **kw):
        if method == "GET" and accept == "application/vnd.olrapi.note+json":
            return {"frontmatter": self.fm}
        return super().request(method, path, accept=accept, **kw)

    def patch_frontmatter(self, path, key, value, **kw):
        self.patched.append((path, list(value)))
        self.fm = {"related": [v.strip('"') for v in value]}


@test("append_related_link: only an exact link counts as present, not a longer name or another folder")
def _():
    from scripts import utils as _u
    rows = [
        (['"[[ab]]"'], True), (['[[A]]'], False), (['"[[a|x]]"'], False), ("[[a]]", False),
        (['[[x/a]]'], True), ([], True), (['[[a.md]]'], False), (['[[a#H]]'], False),
    ]
    for related, writes in rows:
        c = RelClient({"related": related} if related != [] else {})
        assert_eq(_u.append_related_link(c, "n.md", "a.md"), True)
        assert_eq(bool(c.patched), writes, repr(related))


@test("add-link: twice leaves one entry; --bidirectional writes both notes once")
def _():
    c = RelClient({})
    for _i in range(2):
        capture(lambda: links.cmd_add_link(c, Namespace(path="n.md", to="a.md", bidirectional=False)))
    assert_eq(c.patched, [("n.md", ['"[[a]]"'])])
    c = RelClient({})
    capture(lambda: links.cmd_add_link(c, Namespace(path="n.md", to="a.md", bidirectional=True)))
    assert_eq([p for p, _v in c.patched], ["n.md", "a.md"])


# -- CRLF notes parse like LF notes --------------------------------------------

def crlf(text: str) -> str:
    return text.replace("\n", "\r\n")


@test("iter_headings: a CRLF note gives the same headings as the LF note (closing hashes, setext)")
def _():
    text = "# Old Title #\n\nbody\n\n## B ##\n\nSet Ext\n===\n\nSub\n---\n"
    want = list(iter_headings(text.split("\n")))
    assert_eq([t for _i, _l, t in want], ["Old Title", "B", "Set Ext", "Sub"])
    assert_eq(list(iter_headings(crlf(text).split("\n"))), want)


@test("section-rename: a CRLF closing-hash heading renames, and renaming back is byte-identical")
def _():
    note = crlf("# Old Title #\n\nbody\n")
    client = StubClient({"c.md": note})
    sections.cmd_section_rename(client, Namespace(path="c.md", from_heading="Old Title", to_heading="New"))
    assert_eq(client.vault["c.md"], crlf("# New\n\nbody\n"))
    sections.cmd_section_rename(client, Namespace(path="c.md", from_heading="New", to_heading="Old Title"))
    assert_eq(client.vault["c.md"], crlf("# Old Title\n\nbody\n"))
    plain = crlf("## B\n\nbody\n")
    client = StubClient({"c.md": plain})
    sections.cmd_section_rename(client, Namespace(path="c.md", from_heading="B", to_heading="B2"))
    sections.cmd_section_rename(client, Namespace(path="c.md", from_heading="B2", to_heading="B"))
    assert_eq(client.vault["c.md"], plain)


@test("section-rename: a CRLF setext heading renames, keeps its underline and CRLF, and renames back byte-identically")
def _():
    note = crlf("Old Title\n===\n\nbody\n\nOther\n---\n\nmore\n")
    client = StubClient({"c.md": note})
    sections.cmd_section_rename(client, Namespace(path="c.md", from_heading="Old Title", to_heading="New"))
    assert_eq(client.vault["c.md"], crlf("New\n===\n\nbody\n\nOther\n---\n\nmore\n"))
    sections.cmd_section_rename(client, Namespace(path="c.md", from_heading="New", to_heading="Old Title"))
    assert_eq(client.vault["c.md"], note)
    sections.cmd_section_rename(client, Namespace(path="c.md", from_heading="Other", to_heading="O2"))
    assert_eq(client.vault["c.md"], note.replace("Other", "O2"))


@test("section-delete and inject: a CRLF note with closing hashes and setext keeps CRLF endings")
def _():
    note = crlf("# T\n\n## B ##\n\nbody\n\nSet\n---\n\nmore\n")
    client = StubClient({"c.md": note})
    sections.cmd_section_delete(client, Namespace(path="c.md", heading="B"))
    assert_eq(client.vault["c.md"], crlf("# T\n\nSet\n---\n\nmore\n"))
    client = StubClient({"c.md": note})
    sections.cmd_section_delete(client, Namespace(path="c.md", heading="Set"))
    assert_eq(client.vault["c.md"], crlf("# T\n\n## B ##\n\nbody\n\n"))
    client = StubClient({"c.md": note})
    sections.cmd_inject(client, Namespace(path="c.md", heading="Set", position="before", content="NEW", file=None))
    assert_eq(client.vault["c.md"], crlf("# T\n\n## B ##\n\nbody\n\nNEW\n\nSet\n---\n\nmore\n"))
    assert_not_in("\r\r", client.vault["c.md"])


@test("toc and section-delete agree on a CRLF note")
def _():
    note = crlf("# T\n\n## B ##\n\nbody\n")
    toc = [t for _i, _l, t in iter_headings(note.splitlines())]
    assert_eq(toc, ["T", "B"])
    for title in toc:
        assert sections.find_section_bounds(note.split("\n"), title)[0] != -1, title


# -- Mutation gaps: bare-name case, extensionless rebase, '...' terminator, relative case ---

@test("wikilink: [[OldName]] and [[OLDNAME]] follow a nested note that is renamed (bare-name arm)")
def _():
    assert_eq(rewrite("[[OldName]] [[OLDNAME]] [[oldname]]", "a/OldName.md", "a/Newer.md"),
              "[[Newer]] [[NEWER]] [[newer]]")
    assert_eq(rewrite("[[OldName]] [[OLDNAME]]", "a/OldName.md", "b/OldName.md"), "[[OldName]] [[OLDNAME]]")


@test("rebase: an extensionless link in a moved note stays extensionless (known note, and a note moved in the same batch)")
def _():
    got = rebase("[a](../c/y)", {"d/x.md": "d/e/x.md"}, ["d/e/x.md", "c/y.md"], "d/e/x.md")
    assert_eq(got, "[a](../../c/y)")
    got = rebase("[a](../a/y)", {"d/x.md": "e/x.md", "a/y.md": "b/y.md"}, ["e/x.md", "b/y.md"], "e/x.md")
    assert_eq(got, "[a](../b/y)")


@test("iter_headings: a '...' line ends frontmatter, so a # line above it is not a heading")
def _():
    got = [t for _i, _l, t in iter_headings(["---", "# comment", "...", "## B"])]
    assert_eq(got, ["B"])


# -- CRLF fences and frontmatter parse like LF ---------------------------------

_CRLF_CASES = {
    "fence": "# A\n```\n# no\n```\n## B\n",
    "tilde fence": "# A\n~~~~\n# no\n~~~~\n## B\n",
    "frontmatter ---": "---\n# c\ntitle: x\n---\n# A\n\n## B\n",
    "frontmatter ...": "---\n# c\ntitle: x\n...\n# A\n\n## B\n",
}


@test("iter_headings: CRLF fenced code and frontmatter (--- and ...) give the LF headings")
def _():
    for name, text in _CRLF_CASES.items():
        want = [t for _i, _l, t in iter_headings(text.split("\n"))]
        assert_eq(want, ["A", "B"], name)
        assert_eq(list(iter_headings(crlf(text).split("\n"))), list(iter_headings(text.split("\n"))), name)


@test("toc and section-rename agree on CRLF fence and frontmatter notes, and keep CRLF")
def _():
    for name, text in _CRLF_CASES.items():
        note = crlf(text)
        client = StubClient({"n.md": note})
        out = capture(lambda: files.cmd_toc(client, Namespace(path="n.md")))
        want = capture(lambda: files.cmd_toc(StubClient({"n.md": text}), Namespace(path="n.md")))
        assert_eq(out, want, name)
        assert_not_in("no", out, name)
        assert_not_in("title", out, name)
        sections.cmd_section_rename(client, Namespace(path="n.md", from_heading="B", to_heading="B2"))
        assert_eq(client.vault["n.md"], crlf(text.replace("## B", "## B2")), name)
        assert_not_in("\r\r", client.vault["n.md"], name)
        for hidden in ("no", "c"):  # fenced or frontmatter text is not a heading to rename
            try:
                sections.cmd_section_rename(client, Namespace(path="n.md", from_heading=hidden, to_heading="X"))
            except SystemExit:
                continue
            raise AssertionError(f"{name}: renamed {hidden!r}, which is not a heading")


@test("iter_headings: a CRLF setext underline with trailing spaces still counts")
def _():
    text = "Set\n===  \n\nSub\n---\t\n"
    want = [(0, 1, "Set"), (3, 2, "Sub")]
    assert_eq(list(iter_headings(text.split("\n"))), want)
    assert_eq(list(iter_headings(crlf(text).split("\n"))), want)


@test("iter_headings: a first line that only starts with --- is not frontmatter")
def _():
    assert_eq([t for _i, _l, t in iter_headings(["---x", "# H", "---", "## B"])], ["H", "B"])


@test("md links: a relative link matches the note's folder path ignoring case")
def _():
    assert_eq(rewrite_md("[t](M1.md)", "a/m1.md", "b/m1.md", "a/n.md"), "[t](../b/m1.md)")


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in TESTS:
        try:
            fn()
            print(f"  PASS  {name}")
            passed += 1
        except Exception as e:  # noqa: BLE001
            print(f"  FAIL  {name}\n        {type(e).__name__}: {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
