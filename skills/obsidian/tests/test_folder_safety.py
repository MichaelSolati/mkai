#!/usr/bin/env python3
"""Folder and move safety against failures the mock server can't produce: a stub client injects them."""
from __future__ import annotations

import sys
from argparse import Namespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from helpers import FATAL_STATUSES, assert_eq, assert_in, assert_not_in
from scripts import files, folders, index_manager, links
from scripts.client import ObsidianClient, ObsidianError

TESTS: list[tuple[str, ...]] = []


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


class StubClient(ObsidianClient):
    """An in-memory vault. ``fail`` maps (METHOD, path) to a status; ``lost`` marks failures that
    still take effect, like a response that never arrived."""

    def __init__(self, vault: dict[str, str]) -> None:
        self.vault = dict(vault)
        self.fail: dict[tuple[str, str], int] = {}
        self.lost: set[tuple[str, str]] = set()
        self.log: list[tuple[str, str]] = []
        self.moves_seen = 0
        self.fail_move_n: int | None = None  # fail the Nth MOVE request (1-based) with a 500

    def _children(self, folder: str) -> list[str]:
        prefix = f"{folder}/" if folder else ""
        names: set[str] = set()
        for p in self.vault:
            if p.startswith(prefix):
                head, sep, _ = p[len(prefix):].partition("/")
                names.add(head + sep)
        return sorted(names)

    def request(self, method, path, *, body=None, headers=None, accept="application/json", **kw):
        rel = path[len("/vault/"):]
        key = (method, rel)
        self.log.append(key)
        status = self.fail.get(key)
        if method == "MOVE":
            self.moves_seen += 1
            if self.moves_seen == self.fail_move_n:
                raise ObsidianError(500, "stub failure 500")
        if status and key not in self.lost:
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
        elif method == "DELETE":
            if rel in self.vault:
                del self.vault[rel]
            else:
                for p in [p for p in self.vault if p.startswith(rel + "/")]:
                    del self.vault[p]
        elif method == "MOVE":
            self.vault[headers["Destination"]] = self.vault.pop(rel)
        if status:
            raise ObsidianError(status, f"stub failure {status} after the change")
        return {}


def indexed(vault_files: list[str]) -> StubClient:
    client = StubClient({p: "x" for p in vault_files})
    for p in vault_files:
        index_manager.index_add(client, p)
    return client


# -- B4: a failed listing never deletes a folder ----------------------------

@test("remove_empty_folder: a failed sub-listing keeps the folder and its notes")
def _():
    client = StubClient({"a/sub/keep.md": "k"})
    client.fail[("GET", "a/sub/")] = 500
    folders.remove_empty_folder(client, "a")
    assert_in("a/sub/keep.md", client.vault)
    assert_not_in(("DELETE", "a"), client.log)


@test("prune_empty_folders: a failed sub-listing removes nothing")
def _():
    client = StubClient({"a/sub/keep.md": "k"})
    client.fail[("GET", "a/sub/")] = 500
    assert_eq(folders.prune_empty_folders(client, "a"), [])
    assert_in("a/sub/keep.md", client.vault)
    assert_not_in(("DELETE", "a"), client.log)


@test("leftover_hint: a failed sub-listing says nothing instead of calling the folder empty")
def _():
    client = StubClient({"a/sub/keep.md": "k"})
    client.fail[("GET", "a/sub/")] = 500
    assert_eq(folders.leftover_hint(client, "a"), None)


# -- B10b: the depth limit is loud and never reads as empty ----------------

DEEP = "/".join(f"d{i}" for i in range(55)) + "/deep.md"


def _deep_client() -> StubClient:
    return StubClient({"d0/top.md": "t", DEEP: "keep me"})


@test("list_all_files: a tree past the depth limit raises when strict")
def _():
    from scripts.utils import list_all_files
    try:
        list_all_files(_deep_client(), "d0", strict=True)
    except ObsidianError as e:
        assert_in("more than 50 folders deep", e.message)
    else:
        raise AssertionError("a truncated strict listing did not raise")


@test("list_all_notes: a tree past the depth limit warns once on stderr and keeps the shallow notes")
def _():
    import io
    from contextlib import redirect_stderr
    from scripts.utils import list_all_notes
    err = io.StringIO()
    with redirect_stderr(err):
        got = list_all_notes(_deep_client(), "d0")
    assert_eq(got, ["d0/top.md"])
    assert_eq(err.getvalue().count("more than 50 folders deep"), 1, err.getvalue())


@test("folder-delete --force: a file below the depth limit stops the command, nothing is deleted")
def _():
    client = _deep_client()
    before = dict(client.vault)
    try:
        folders.cmd_folder_delete(client, Namespace(path="d0", force=True))
    except (SystemExit, ObsidianError) as e:
        assert_in("more than 50 folders deep", getattr(e, "message", str(e)))
    else:
        raise AssertionError("folder-delete ignored a truncated listing")
    assert_eq(client.vault, before)
    assert_not_in("DELETE", [m for m, _ in client.log])


@test("folder-move: a file below the depth limit stops the command, nothing moves")
def _():
    client = _deep_client()
    before = dict(client.vault)
    try:
        folders.cmd_folder_move(client, Namespace(path="d0", to="elsewhere"))
    except (SystemExit, ObsidianError) as e:
        assert_in("more than 50 folders deep", getattr(e, "message", str(e)))
    else:
        raise AssertionError("folder-move ignored a truncated listing")
    assert_eq(client.vault, before)


@test("remove_empty_folder and prune_empty_folders: a deep file is not an empty folder")
def _():
    client = StubClient({DEEP: "keep me"})
    folders.remove_empty_folder(client, "d0")
    assert_eq(folders.prune_empty_folders(client, "d0"), [])
    assert_in(DEEP, client.vault)
    assert_not_in("DELETE", [m for m, _ in client.log])


# -- B9: a case-only rename goes through a temporary name ------------------

class _RejectsMoveTo(StubClient):
    """A vault that answers 500 to a MOVE onto chosen destinations, without moving anything."""

    def __init__(self, vault: dict[str, str], *refused: str) -> None:
        super().__init__(vault)
        self.refused = set(refused)

    def request(self, method, path, **kw):
        dest = (kw.get("headers") or {}).get("Destination")
        if method == "MOVE" and dest in self.refused:
            self.log.append((method, path[len("/vault/"):]))
            raise ObsidianError(500, "stub refuses this destination")
        return super().request(method, path, **kw)


@test("rename: when the second hop of a case-only rename fails, the note goes back to its old name")
def _():
    client = _RejectsMoveTo({"docs/Foo.md": "body"}, "docs/foo.md")
    try:
        files.cmd_rename(client, Namespace(path="docs/Foo.md", to="foo"))
    except ObsidianError as e:
        assert_eq(e.status, 500)
    else:
        raise AssertionError("a failed second hop did not raise")
    assert_eq(client.vault, {"docs/Foo.md": "body"})
    assert_eq([m for m, _ in client.log].count("MOVE"), 3)  # out to a temporary name, the refused hop, back


@test("rename: when the move back also fails, the temporary name is printed")
def _():
    import io
    from contextlib import redirect_stderr
    client = _RejectsMoveTo({"docs/Foo.md": "body"}, "docs/foo.md", "docs/Foo.md")
    err = io.StringIO()
    with redirect_stderr(err):
        try:
            files.cmd_rename(client, Namespace(path="docs/Foo.md", to="foo"))
        except ObsidianError:
            pass
        else:
            raise AssertionError("a failed second hop did not raise")
    (tmp,) = client.vault
    assert_in("-rename-", tmp)
    assert_in(f"The note is now at {tmp}; move it back by hand.", err.getvalue())


@test("rename: a case-only rename is not refused when the folder lists only the old spelling")
def _():
    client = StubClient({"docs/Foo.md": "body"})
    files.cmd_rename(client, Namespace(path="docs/Foo.md", to="foo"))
    assert_eq({p: v for p, v in client.vault.items() if p.startswith("docs/")}, {"docs/foo.md": "body"})


# -- prune stops where it should --------------------------------------------

@test("prune_empty_folders: an index with your own writing stops the walk and survives")
def _():
    client = StubClient({"a/b/index.md": "# B\n\nMy own notes about this folder.\n"})
    assert_eq(folders.prune_empty_folders(client, "a/b"), [])
    assert_in("a/b/index.md", client.vault)


@test("prune_empty_folders: a stub index next to other files is not deleted")
def _():
    client = StubClient({"a/index.md": "# A\n", "a/keep.md": "k"})
    assert_eq(folders.prune_empty_folders(client, "a"), [])
    assert_in("a/index.md", client.vault)
    assert_in("a/keep.md", client.vault)


@test("prune_empty_folders: a stub-only folder and its stub-only parent are both removed")
def _():
    client = StubClient({"a/index.md": "# A\n", "a/b/index.md": "# B\n"})
    assert_eq(folders.prune_empty_folders(client, "a/b"), ["a/b", "a"])
    assert_eq(client.vault, {})


# -- B5: fatal statuses stop the folder loops --------------------------------

def _relocate_vault() -> StubClient:
    return StubClient({"a/1.md": "one", "a/2.md": "two"})


@test("folder-move: offline, bad key and TLS errors stop the loop instead of counting as failures")
def _():
    for status in FATAL_STATUSES:
        client = _relocate_vault()
        client.fail[("MOVE", "a/1.md")] = status
        _out, _err, exc = _quiet(folders.folder_relocate, client, "a", "b")
        assert isinstance(exc, ObsidianError), f"status {status} was counted as a per-file failure"
        assert_eq(exc.status, status)


@test("folder-move: an ordinary failure is reported and the rest still move")
def _():
    client = _relocate_vault()
    client.fail[("MOVE", "a/1.md")] = 500
    result = folders.folder_relocate(client, "a", "b")
    assert_eq(result["failed"], ["a/1.md"])
    assert_in("b/2.md", client.vault)


@test("folder-delete: offline, bad key and TLS errors stop the loop instead of counting as failures")
def _():
    for status in FATAL_STATUSES:
        client = _relocate_vault()
        client.fail[("DELETE", "a/1.md")] = status
        try:
            folders.cmd_folder_delete(client, Namespace(path="a", force=True))
        except ObsidianError as e:
            assert_eq(e.status, status)
        else:
            raise AssertionError(f"status {status} was counted as a per-file failure")


# -- a folder is never removed after a partial failure ------------------------

@test("folder-move: when a move fails, the old folder is not removed")
def _():
    client = _relocate_vault()
    client.fail[("MOVE", "a/2.md")] = 500
    client.lost.add(("MOVE", "a/2.md"))  # the file moved but the answer was lost, so the folder looks empty
    result = folders.folder_relocate(client, "a", "b")
    assert_eq(result["failed"], ["a/2.md"])
    del client.log[:]
    try:
        folders._finish_relocate(client, result, "Moved", "a", "b")
    except SystemExit:
        pass
    assert_not_in(("DELETE", "a"), client.log)


@test("folder-delete: when a delete fails, the folder is not removed")
def _():
    client = _relocate_vault()
    client.fail[("DELETE", "a/2.md")] = 500
    client.lost.add(("DELETE", "a/2.md"))
    try:
        folders.cmd_folder_delete(client, Namespace(path="a", force=True))
    except SystemExit:
        pass
    assert_not_in(("DELETE", "a"), client.log)


@test("folder-delete: with no failures the emptied folder is removed")
def _():
    client = _relocate_vault()
    folders.cmd_folder_delete(client, Namespace(path="a", force=True))
    assert_in(("DELETE", "a"), client.log)


# -- B3: a failed move puts the index entry back ------------------------------

@test("move: when the move fails, the old folder's index entry is restored")
def _():
    client = indexed(["docs/n.md"])
    assert_in("[[docs/n|", client.vault["docs/index.md"])
    client.fail[("MOVE", "docs/n.md")] = 500
    try:
        files.cmd_move(client, Namespace(path="docs/n.md", to="other", prune=False))
    except ObsidianError:
        pass
    else:
        raise AssertionError("the failed move did not raise")
    assert_in("[[docs/n|", client.vault["docs/index.md"])
    assert_in("docs/n.md", client.vault)


@test("move: a missing source fails before any index is touched")
def _():
    client = indexed(["docs/n.md"])
    before = dict(client.vault)
    try:
        files.cmd_move(client, Namespace(path="docs/ghost.md", to="other", prune=False))
    except SystemExit as e:
        assert_in("not found", str(e).lower())
    else:
        raise AssertionError("moving a missing note did not fail")
    assert_eq(client.vault, before)
    assert_not_in(("MOVE", "docs/ghost.md"), client.log)


@test("retitle_folder_index: a CRLF index keeps its line endings; a changed heading stays")
def _():
    client = StubClient({"o/index.md": "# My Docs\r\n\r\n- [[o/a|A]]\r\n", "p/index.md": "# Mine\n"})
    index_manager.retitle_folder_index(client, "o", "my-docs", "field-notes")
    assert_eq(client.vault["o/index.md"], "# Field Notes\r\n\r\n- [[o/a|A]]\r\n")
    index_manager.retitle_folder_index(client, "p", "my-docs", "field-notes")
    assert_eq(client.vault["p/index.md"], "# Mine\n")


@test("retitle_folder_index: a rename that keeps the title (case only) makes no request")
def _():
    client = StubClient({"docs/index.md": "# Docs\n"})
    index_manager.retitle_folder_index(client, "docs", "Docs", "docs")
    assert_eq(client.log, [])


@test("folder_title: the one formula for a generated folder heading")
def _():
    assert_eq(index_manager.folder_title("my-docs_v2"), "My Docs V2")


# -- C-1: a partial folder failure exits 1 and lists what failed -----------------

def _quiet(fn, *args):
    """Run fn; return (stdout, stderr, exception or None)."""
    import contextlib, io
    out, err = io.StringIO(), io.StringIO()
    exc = None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            fn(*args)
        except BaseException as e:  # noqa: BLE001
            exc = e
    return out.getvalue(), err.getvalue(), exc


def _exit_text(fn, *args) -> str:
    out, err, exc = _quiet(fn, *args)
    assert isinstance(exc, SystemExit), f"expected SystemExit, got {exc!r}"
    assert isinstance(exc.code, str) or exc.code == 1, f"exit code {exc.code!r}"
    return str(exc.code) + err


def _rename(client, path="a", to="b"):
    return _quiet(folders.cmd_folder_rename, client, Namespace(path=path, to=to))


@test("folder-rename: failed files exit 1, are all listed, and links still follow the files that moved")
def _():
    client = StubClient({"a/1.md": "one", "a/2.md": "two", "a/3.md": "three", "ref.md": "[[a/1]] [[a/2]]"})
    client.fail[("MOVE", "a/2.md")] = 500
    client.fail[("MOVE", "a/3.md")] = 500
    out, err, exc = _rename(client)
    assert isinstance(exc, SystemExit) and exc.code != 0
    text = str(exc.code)
    assert_in("2 file(s) did not move", text)
    assert_in("a/2.md", text)
    assert_in("a/3.md", text)
    assert_in("run the same command again", text)
    assert_in("Moved 1 of 3 file(s)", out)
    assert_not_in("Renamed:", out)
    assert_eq(client.vault["ref.md"], "[[b/1]] [[a/2]]")
    assert_in("a/2.md", client.vault)
    assert_not_in(("DELETE", "a"), client.log)


@test("folder-rename: running the same command again moves what is left and exits 0")
def _():
    client = StubClient({"a/1.md": "one", "a/2.md": "two", "ref.md": "[[a/1]] [[a/2]]"})
    client.fail[("MOVE", "a/2.md")] = 500
    _rename(client)
    del client.fail[("MOVE", "a/2.md")]
    _out, _err, exc = _rename(client)
    assert exc is None, exc
    assert_eq(sorted(k for k in client.vault if k.startswith(("a/", "b/")) and not k.endswith("index.md")), ["b/1.md", "b/2.md"])
    assert_eq(client.vault["ref.md"], "[[b/1]] [[b/2]]")


@test("folder-move and folder-rename: a full run still prints the one summary line and exits 0")
def _():
    client = StubClient({"a/1.md": "one", "d/keep.md": "k"})
    out, _err, exc = _rename(client)
    assert exc is None, exc
    assert_in("Renamed: a/ → b/ (1 file(s))", out)
    out, _err, exc = _quiet(folders.cmd_folder_move, client, Namespace(path="b", to="d"))
    assert exc is None, exc
    assert_in("Moved: b/ → d/b/ (", out)


@test("folder-rename: a note whose links could not be updated exits 1 and is listed")
def _():
    client = StubClient({"a/1.md": "one", "ref.md": "[[a/1]]"})
    client.fail[("PUT", "ref.md")] = 500
    _out, _err, exc = _rename(client)
    assert isinstance(exc, SystemExit) and exc.code != 0
    text = str(exc.code)
    assert_in("Links were not updated in 1 note(s)", text)
    assert_in("ref.md", text)
    assert_not_in("did not move", text)


@test("folder-rename: a failed vault-index rebuild or index entry still exits 0")
def _():
    client = StubClient({"a/1.md": "one"})
    client.fail[("PUT", "_meta/index.md")] = 500
    client.fail[("POST", "b/index.md")] = 500
    _out, _err, exc = _rename(client)
    assert exc is None, exc


@test("folder-delete: a failed delete exits 1 and lists it; links break only for the files that are gone")
def _():
    client = StubClient({"a/1.md": "one", "a/2.md": "two", "x.md": "[[a/1]]", "y.md": "[[a/2]]"})
    client.fail[("DELETE", "a/2.md")] = 500
    out, _err, exc = _quiet(folders.cmd_folder_delete, client, Namespace(path="a", force=True))
    assert isinstance(exc, SystemExit) and exc.code != 0
    text = str(exc.code)
    assert_in("x.md", out)
    assert_not_in("y.md", out)
    assert_in("1 file(s) were not deleted", text)
    assert_in("a/2.md", text)
    assert_in("run the same command again", text)
    assert_in("a/2.md", client.vault)
    assert_not_in("a/1.md", client.vault)


@test("folder-delete: run again after the failure clears deletes the rest and exits 0")
def _():
    client = StubClient({"a/1.md": "one", "a/2.md": "two"})
    client.fail[("DELETE", "a/2.md")] = 500
    _quiet(folders.cmd_folder_delete, client, Namespace(path="a", force=True))
    del client.fail[("DELETE", "a/2.md")]
    _out, _err, exc = _quiet(folders.cmd_folder_delete, client, Namespace(path="a", force=True))
    assert exc is None, exc
    assert not [k for k in client.vault if k.startswith("a/")]


# -- retry after a failed MOVE of a folder's own index.md ------------------------

SIX = {
    "src/a.md": "a", "src/b.md": "b", "src/c.md": "c", "src/sub/d.md": "d",
    "src/index.md": "# Src\n\n- [[a]]\n- [[b]]\n- [[c]]\n", "src/img.png": "png",
    "ref.md": "[[src/a]] [[src/sub/d]]", "area/keep.md": "k",
}


def _run(kind: str, client):
    if kind == "rename":
        return _quiet(folders.cmd_folder_rename, client, Namespace(path="src", to="dst"))
    return _quiet(folders.cmd_folder_move, client, Namespace(path="src", to="area"))


def _target(kind: str) -> str:
    return "dst" if kind == "rename" else "area/src"


def _baseline(kind: str) -> dict[str, str]:
    client = StubClient(SIX)
    _o, _e, exc = _run(kind, client)
    assert exc is None, exc
    return client.vault


for _kind in ("rename", "move"):
    @test(f"folder-{_kind}: a failed MOVE of the folder's own index.md is fixed by running the command again")
    def _(kind=_kind):
        client = StubClient(SIX)
        client.fail[("MOVE", "src/index.md")] = 500
        _out, err, exc = _run(kind, client)
        assert isinstance(exc, SystemExit) and exc.code != 0
        assert_in("src/index.md", str(exc.code))
        assert_not_in(f"{_target(kind)}/index.md", client.vault)
        del client.fail[("MOVE", "src/index.md")]
        _out, _err, exc = _run(kind, client)
        assert exc is None, exc
        assert_eq(client.vault, _baseline(kind))
        assert not [p for p in client.vault if p.startswith("src/")], "a copy is left in src/"


@test("folder-rename and folder-move: a 500 on any one MOVE is fixed by one more run, whichever file it hits")
def _():
    for kind in ("rename", "move"):
        base = _baseline(kind)
        for n in range(1, 7):  # six files, so six MOVE requests
            client = StubClient(SIX)
            client.fail_move_n = n
            _o, _e, exc = _run(kind, client)
            assert isinstance(exc, SystemExit) and exc.code != 0, (kind, n, exc)
            client.fail_move_n = None
            _o, _e, exc = _run(kind, client)
            assert exc is None, (kind, n, exc)
            assert_eq(client.vault, base)


@test("folder-rename: a note that cannot be read is named once on stderr, in the exact failure list")
def _():
    client = StubClient({"a/1.md": "one", "r.md": "[[a/1]]"})
    client.fail[("GET", "r.md")] = 500
    _out, err, exc = _rename(client)
    assert_eq(err, "")
    assert_eq(str(exc.code), "Links were not updated in 1 note(s). Edit them by hand:\n  r.md")


@test("folder-rename: a failed file lists exactly, with two-space indents and the retry sentence")
def _():
    client = StubClient({"a/1.md": "one", "a/2.md": "two", "a/3.md": "three"})
    client.fail[("MOVE", "a/2.md")] = 500
    client.fail[("MOVE", "a/3.md")] = 500
    _out, err, exc = _rename(client)
    assert_eq(err, "")
    assert_eq(
        str(exc.code),
        "2 file(s) did not move:\n  a/2.md\n  a/3.md\n"
        "Fix the cause and run the same command again. It moves what is left.",
    )


@test("folder-rename: a fatal error prints the exact progress list on stderr")
def _():
    client = StubClient({"a/1.md": "one", "a/2.md": "two", "a/3.md": "three"})
    client.fail[("MOVE", "a/2.md")] = 3
    _out, err, exc = _rename(client)
    assert isinstance(exc, ObsidianError)
    assert_eq(
        err,
        "1 of 3 file(s) moved before the error. These did not move:\n  a/2.md\n  a/3.md\n"
        "Fix the cause and run the same command again. It moves what is left.\n",
    )


# -- moved files end up in the folder's index --------------------------------

PLAIN = {
    "src/a.md": "a", "src/b.md": "b", "src/c.md": "c", "src/sub/d.md": "d",
    "src/index.md": "# Src\n",
}


def _abc(folder: str) -> str:
    """The entries a folder's index gets for a.md, b.md and c.md, after the one-line heading."""
    return "".join(f"- [[{folder}/{x}|{x.upper()}]]\n" for x in "abc")


for _kind in ("rename", "move"):
    @test(f"folder-{_kind}: a clean run leaves the moved files in the folder's index, in file order, once each")
    def _(kind=_kind):
        client = StubClient(PLAIN)
        _o, _e, exc = _run(kind, client)
        assert exc is None, exc
        t = _target(kind)
        assert_eq(client.vault[f"{t}/index.md"], ("# Src\n" if kind == "move" else "# Dst\n") + _abc(t))
        assert_not_in("sub/d", client.vault[f"{t}/index.md"])  # the sub-folder's file goes in its own index
        assert_in(f"[[{t}/sub/d|D]]", client.vault[f"{t}/sub/index.md"])

    @test(f"folder-{_kind}: after a failed MOVE of index.md, the retry puts the files in the index")
    def _(kind=_kind):
        client = StubClient(PLAIN)
        client.fail[("MOVE", "src/index.md")] = 500
        _o, _e, exc = _run(kind, client)
        assert isinstance(exc, SystemExit) and exc.code != 0
        t = _target(kind)
        assert_not_in(f"{t}/index.md", client.vault)  # no half-built index that would block the retry
        del client.fail[("MOVE", "src/index.md")]
        _o, _e, exc = _run(kind, client)
        assert exc is None, exc
        assert_eq(client.vault[f"{t}/index.md"], ("# Src\n" if kind == "move" else "# Dst\n") + _abc(t))



@test("_index_moved: each moved file is indexed once, and sub-folder files are left to their own index")
def _():
    client = StubClient({
        "dst/a.md": "a", "dst/b.md": "b", "dst/c.md": "c", "dst/index.md": "# Dst\n",
        "dst/sub/d.md": "d", "dst/sub/index.md": "# Sub\n",
    })
    plan = {f"src/{n}": f"dst/{n}" for n in ("a.md", "b.md", "c.md", "index.md")}
    folders._index_moved(client, plan, dict(plan))
    assert_eq(client.vault["dst/index.md"], "# Dst\n" + _abc("dst"))
    assert_eq(client.vault["dst/sub/index.md"], "# Sub\n")  # d.md moved in an earlier run, not this one
    assert_eq(client.log.count(("GET", "dst/index.md")), 3)  # one index_add per file, not one per list it appears in

# -- a hand-written index at the destination is a clash ----------------------

def _clash(kind: str, files: dict[str, str]):
    client = StubClient(files)
    before = dict(client.vault)
    _o, _e, exc = _run(kind, client)
    assert isinstance(exc, SystemExit), exc
    assert_eq(client.vault, before)  # nothing moved
    assert_not_in("MOVE", [m for m, _ in client.log])
    return str(exc.code)


for _kind in ("rename", "move"):
    _hit = "dst/index.md" if _kind == "rename" else "area/src/index.md"
    _dst = _hit.rpartition("/")[0]

    @test(f"folder-{_kind}: an existing {_hit} is a clash, found when index.md is not the first target")
    def _(kind=_kind, hit=_hit):
        text = _clash(kind, {"src/a.md": "a", "src/b.md": "b", "src/index.md": "# Src\n", hit: "# Mine\n", "area/keep.md": "k"})
        assert_in(f"Nothing moved. These already exist: {hit}", text)

    @test(f"folder-{_kind}: an existing {_hit} is a clash, found when index.md is the first target")
    def _(kind=_kind, hit=_hit):
        text = _clash(kind, {"src/index.md": "# Src\n", "src/z.md": "z", hit: "# Mine\n", "area/keep.md": "k"})
        assert_in(f"Nothing moved. These already exist: {hit}", text)

    @test(f"folder-{_kind}: a clash on a later target is found even when the first target is free")
    def _(kind=_kind, dst=_dst):
        text = _clash(kind, {"src/a.md": "a", "src/b.md": "b", "src/c.md": "c", f"{dst}/c.md": "mine", "area/keep.md": "k"})
        assert_in(f"Nothing moved. These already exist: {dst}/c.md", text)


@test("retitle_folder_index: a heading that only contains the old title stays")
def _():
    for heading in ("# My Old Name Notes", "# Old Name Notes"):
        client = StubClient({"b/index.md": f"{heading}\n\n- [[b/x|X]]\n"})
        index_manager.retitle_folder_index(client, "b", "old-name", "new-name")
        assert_eq(client.vault["b/index.md"], f"{heading}\n\n- [[b/x|X]]\n")
        assert_not_in(("PUT", "b/index.md"), client.log)


# -- a fatal error mid-move still indexes the files that moved ---------------

FOUR = {f"a/{n}.md": n for n in "wxyz"}


@test("folder-rename: a fatal error mid-move indexes the files that already moved, in order")
def _():
    for status in FATAL_STATUSES:
        client = StubClient(FOUR)
        client.fail[("MOVE", "a/y.md")] = status
        _o, _e, exc = _rename(client)
        assert isinstance(exc, ObsidianError) and exc.status == status, exc
        assert_eq(client.vault["b/index.md"], "# B\n\n- [[b/w|W]]\n- [[b/x|X]]\n")


@test("folder-rename: a fatal error while indexing stops at the first index error and leaves no index")
def _():
    for status in FATAL_STATUSES:
        client = StubClient(FOUR)
        client.fail[("MOVE", "a/y.md")] = status
        client.fail[("GET", "b/index.md")] = status
        _o, _e, exc = _rename(client)
        assert isinstance(exc, ObsidianError) and exc.status == status, exc
        assert_eq(client.log.count(("GET", "b/index.md")), 1)  # w failed; x was not tried
        assert_not_in("b/index.md", client.vault)


@test("retitle_folder_index: a first heading that is not the old title changes nothing, even if a later one matches")
def _():
    client = StubClient({"b/index.md": "# Intro\n\n# Old Name\n"})
    index_manager.retitle_folder_index(client, "b", "old-name", "new-name")
    assert_eq(client.vault["b/index.md"], "# Intro\n\n# Old Name\n")
    assert_not_in(("PUT", "b/index.md"), client.log)


# -- C-6: a note that cannot be read is reported, not skipped --------------------

@test("rewrite_links: a note that answers 500 on read is reported as failed")
def _():
    from scripts import links
    client = StubClient({"b/1.md": "one", "r.md": "[[a/1]]", "ok.md": "[[a/1]]"})
    client.fail[("GET", "r.md")] = 500
    changed, failed = links.rewrite_links(client, {"a/1.md": "b/1.md"})
    assert_eq(failed, ["r.md"])
    assert_eq(changed, ["ok.md"])


@test("rewrite_links: a fatal status on a read propagates")
def _():
    from scripts import links
    for status in FATAL_STATUSES:
        client = StubClient({"b/1.md": "one", "r.md": "[[a/1]]"})
        client.fail[("GET", "r.md")] = status
        try:
            links.rewrite_links(client, {"a/1.md": "b/1.md"})
        except ObsidianError as e:
            assert_eq(e.status, status)
        else:
            raise AssertionError(f"status {status} was swallowed")


@test("find_link_lines: an unreadable note is named on stderr, the rest are still searched")
def _():
    from scripts import links
    client = StubClient({"t.md": "t", "r.md": "[[t]]", "ok.md": "[[t]]"})
    client.fail[("GET", "r.md")] = 500
    found = []
    _out, err, _exc = _quiet(lambda: found.extend(links.find_link_lines(client, ["t.md"])))
    assert_eq([n for n, _l, _t in found], ["ok.md"])
    assert_in("r.md", err)


@test("find_link_lines: a fatal status on a read propagates")
def _():
    from scripts import links
    client = StubClient({"t.md": "t", "r.md": "[[t]]"})
    client.fail[("GET", "r.md")] = 3
    _o, _e, exc = _quiet(links.find_link_lines, client, ["t.md"])
    assert isinstance(exc, ObsidianError) and exc.status == 3, exc


@test("move: an unreadable note is a warning with exit 0 for a single note")
def _():
    client = StubClient({"a/1.md": "one", "r.md": "[[a/1]]"})
    client.fail[("GET", "r.md")] = 500
    _out, err, exc = _quiet(folders.fix_links_after_move, client, {"a/1.md": "b/1.md"})
    assert exc is None, exc
    assert_in("could not update links in: r.md", err)


@test("folder-rename: an unreadable note counts as links not updated, exit 1")
def _():
    client = StubClient({"a/1.md": "one", "r.md": "[[a/1]]"})
    client.fail[("GET", "r.md")] = 500
    _out, _err, exc = _rename(client)
    assert isinstance(exc, SystemExit) and exc.code != 0
    assert_in("Links were not updated in 1 note(s)", str(exc.code))
    assert_in("r.md", str(exc.code))


# -- C-7: a fatal error halfway through a folder move reports progress -----------

@test("folder-rename: a fatal error on the second file reports progress, fixes links, and keeps the status")
def _():
    client = StubClient({"a/1.md": "one", "a/2.md": "two", "a/3.md": "three", "ref.md": "[[a/1]] [[a/2]]"})
    client.fail[("MOVE", "a/2.md")] = 3
    out, err, exc = _rename(client)
    assert isinstance(exc, ObsidianError) and exc.status == 3, exc
    assert_in("1 of 3 file(s) moved", err)
    assert_in("a/2.md", err)
    assert_in("a/3.md", err)
    assert_not_in("a/1.md", err)
    assert_in("run the same command again", err)
    assert_eq(client.vault["ref.md"], "[[b/1]] [[a/2]]")


@test("folder-rename: a fatal error in the first file moves nothing and still keeps the status")
def _():
    client = StubClient({"a/1.md": "one", "a/2.md": "two"})
    client.fail[("MOVE", "a/1.md")] = 401
    _out, err, exc = _rename(client)
    assert isinstance(exc, ObsidianError) and exc.status == 401, exc
    assert_in("0 of 2 file(s) moved", err)


@test("remove_empty_folder: a fatal error listing or deleting propagates; a 500 is swallowed")
def _():
    for status in FATAL_STATUSES:
        client = StubClient({})
        client.fail[("DELETE", "a")] = status  # the folder is empty, so the delete is reached
        try:
            folders.remove_empty_folder(client, "a")
        except ObsidianError as e:
            assert_eq(e.status, status)
        else:
            raise AssertionError(f"fatal {status} on delete was swallowed")
    client = StubClient({})
    client.fail[("DELETE", "a")] = 500
    folders.remove_empty_folder(client, "a")


# -- R3: vault paths are slash paths even when pathlib is a Windows one -------

def _windows_paths():
    from pathlib import PureWindowsPath
    from unittest import mock
    return mock.patch.object(files, "Path", PureWindowsPath), mock.patch.object(folders, "Path", PureWindowsPath)


@test("rename: the new path stays in the note's folder when pathlib joins with backslashes")
def _():
    client = StubClient({"a/b/c.md": "body"})
    a, b = _windows_paths()
    with a, b:
        files.cmd_rename(client, Namespace(path="a/b/c.md", to="d"))
    assert_in("a/b/d.md", client.vault)
    assert_not_in("a/b/c.md", client.vault)
    assert_eq([k for k in client.vault if "\\" in k], [])


@test("prune_empty_folders: walks up by slash paths when pathlib joins with backslashes")
def _():
    client = StubClient({"a/b/c/x.md": "x"})
    del client.vault["a/b/c/x.md"]
    client.vault["a/keep.md"] = "k"
    a, b = _windows_paths()
    with a, b:
        folders.prune_empty_folders(client, "a/b/c")
    listed = [p for m, p in client.log if m == "GET"]
    assert_in("a/b/", listed)
    assert_eq([p for p in listed if "\\" in p], [])


@test("folder-rename: the new folder stays under the old parent when pathlib joins with backslashes")
def _():
    client = StubClient({"a/b/c/x.md": "x"})
    a, b = _windows_paths()
    with a, b:
        folders.cmd_folder_rename(client, Namespace(path="a/b/c", to="d"))
    assert_in("a/b/d/x.md", client.vault)


@test("a note that leaves its folder behind reports on the slash path when pathlib joins with backslashes")
def _():
    client = StubClient({"a/b/keep.md": "k"})
    a, b = _windows_paths()
    with a, b:
        files._report_leftover_folder(client, "a/b/c.md", prune=False)
        files._report_leftover_folder(client, "a/b/c.md", prune=True)
    queried = [p for _m, p in client.log]
    assert_in("a/b/", queried)
    assert_eq([p for p in queried if "\\" in p], [])


@test("rename: the normalized-path notice names the slash folder when pathlib joins with backslashes")
def _():
    import contextlib
    import io
    client = StubClient({"a/b/c.md": "body"})
    err = io.StringIO()
    a, b = _windows_paths()
    with a, b, contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        files.cmd_rename(client, Namespace(path="a/b/c.md", to="D e"))
    assert_in("'a/b/D e'", err.getvalue())
    assert_in("'a/b/d-e.md'", err.getvalue())
    assert_not_in("\\", err.getvalue())


# -- links are rewritten before the index is filled (Obsidian not rewriting them) ----------

LINKED = {f"src/f{i}.md": f"# f{i}\n" for i in range(3)}
LINKED["src/index.md"] = "# Src\n\n" + "".join(f"- [[src/f{i}|F{i}]]\n" for i in range(3))


for _kind in ("rename", "move"):
    @test(f"folder-{_kind}: index entries are not duplicated when Obsidian does not rewrite links")
    def _(kind=_kind):
        client = StubClient(LINKED)
        _o, _e, exc = _run(kind, client)
        assert exc is None, exc
        index = client.vault[f"{_target(kind)}/index.md"]
        for i in range(3):
            assert_eq(index.count(f"[[{_target(kind)}/f{i}"), 1, index)

    @test(f"folder-{_kind}: a fatal error mid-move rewrites links before it fills the index")
    def _(kind=_kind):
        client = StubClient({**LINKED, "src/z.md": "z"})
        client.fail[("MOVE", "src/z.md")] = 3
        _o, _e, exc = _run(kind, client)
        assert isinstance(exc, ObsidianError) and exc.status == 3, exc
        index = client.vault[f"{_target(kind)}/index.md"]
        for i in range(3):
            assert_eq(index.count(f"[[{_target(kind)}/f{i}"), 1, index)


@test("folder-rename: a ./ link in a note that stayed behind points at ../, never ./../")
def _():
    client = StubClient({"src/a.md": "A", "src/b.md": "B [a](a.md) [a2](./a.md)"})
    client.fail[("MOVE", "src/b.md")] = 500
    _o, _e, exc = _rename(client, path="src", to="dst")
    assert isinstance(exc, SystemExit) and exc.code != 0, exc
    assert_eq(client.vault["src/b.md"], "B [a](../dst/a.md) [a2](../dst/a.md)")


@test("folder-rename: a 20-level chain needs one listing per folder and no body reads before the first MOVE")
def _():
    vault, path = {}, "src"
    for i in range(20):
        vault[f"{path}/index.md"] = "# D\n"
        vault[f"{path}/n{i}.md"] = "x"
        path += f"/d{i}"
    client = StubClient(vault)
    _o, _e, exc = _rename(client, path="src", to="dst")
    assert exc is None, exc
    first_move = next(i for i, (m, _p) in enumerate(client.log) if m == "MOVE")
    assert_eq([p for m, p in client.log[:first_move] if m == "GET" and not p.endswith("/")], [])
    listings = {}
    for m, p in client.log:
        if m == "GET" and p.endswith("/"):
            listings[p] = listings.get(p, 0) + 1
    assert max(listings.values()) <= 5, max(listings.values())  # 21 when each index re-lists its subtree
    assert len(client.log) < 250, len(client.log)  # 423 before
    assert sorted(p for p in client.vault if p != "_meta/index.md") == sorted(p.replace("src/", "dst/", 1) for p in vault)


@test("folder-rename: a clash is found by one listing of the destination, whatever the case")
def _():
    client = StubClient({"src/a.md": "a", "src/B.md": "b", "dst/b.md": "mine"})
    _o, _e, exc = _rename(client, path="src", to="dst")
    assert isinstance(exc, SystemExit), exc
    assert_in("Nothing moved. These already exist: dst/B.md", str(exc.code))
    assert_not_in("MOVE", [m for m, _p in client.log])
    assert_eq([p for m, p in client.log if m == "GET" and not p.endswith("/")], [])


# -- a fatal error mid-move: link failures are named, the order holds, the rest still runs --------

HEADLINE = ("2 of 4 file(s) moved before the error. These did not move:\n  a/y.md\n  a/z.md\n"
            "Fix the cause and run the same command again. It moves what is left.\n")


@test("folder-rename: a fatal error mid-move names each note whose links could not be updated, after the headline and before the index")
def _():
    for status in FATAL_STATUSES:
        client = StubClient({**FOUR, "ref.md": "[[a/w]]"})
        client.fail[("MOVE", "a/y.md")] = status
        client.fail[("PUT", "ref.md")] = 500
        out, err, exc = _rename(client)
        assert isinstance(exc, ObsidianError) and exc.status == status, exc
        assert_eq(err, HEADLINE + "  [warn] could not update links in: ref.md\n")
        assert_eq(out, "")
        log = client.log
        assert log.index(("PUT", "ref.md")) < log.index(("GET", "b/index.md")), log


@test("folder-rename: a fatal error mid-move reports the links it updated, and refreshes the vault index")
def _():
    client = StubClient({**FOUR, "ref.md": "[[a/w]]"})
    client.fail[("MOVE", "a/y.md")] = 3
    out, err, exc = _rename(client)
    assert isinstance(exc, ObsidianError) and exc.status == 3, exc
    assert_eq(out, "Updated links in 1 note(s).\n")
    assert_eq(err, HEADLINE)
    assert_eq(client.vault["ref.md"], "[[b/w]]")
    assert_in(("PUT", "_meta/index.md"), client.log)


@test("folder-rename: a fatal error mid-move that also stops the link rewrite warns once and leaves the vault index alone")
def _():
    client = StubClient({**FOUR, "ref.md": "[[a/w]]"})
    client.fail[("MOVE", "a/y.md")] = 3
    client.fail[("GET", "ref.md")] = 3
    out, err, exc = _rename(client)
    assert isinstance(exc, ObsidianError) and exc.status == 3, exc
    assert_eq(out, "")
    assert_eq(err, HEADLINE + "  [warn] links to the moved files were not updated\n")
    assert_not_in(("PUT", "_meta/index.md"), client.log)
    assert_in("b/w", client.vault["b/index.md"])  # the files that moved are still indexed


@test("folder-rename: a clean run reports the links it updated and refreshes the vault index")
def _():
    client = StubClient({**FOUR, "ref.md": "[[a/w]]"})
    out, err, exc = _rename(client)
    assert exc is None, exc
    assert_eq(out, "Renamed: a/ → b/ (4 file(s))\nUpdated links in 1 note(s).\n")
    assert_in(("PUT", "_meta/index.md"), client.log)
    out, _err, _exc = _rename(StubClient(FOUR))
    assert_eq(out, "Renamed: a/ → b/ (4 file(s))\n")  # nothing linked, so no "Updated links" line


# -- a fatal error while rewriting links, after every file moved ------------------

for _kind in ("rename", "move"):
    @test(f"folder-{_kind}: a fatal error while rewriting links still reports the move and indexes the files, and a retry changes nothing")
    def _(kind=_kind):
        t = _target(kind)
        verb = "Renamed" if kind == "rename" else "Moved"
        for status in FATAL_STATUSES:
            client = StubClient({**PLAIN, "ref.md": "[[src/a]]"})
            client.fail[("GET", "ref.md")] = status
            out, _err, exc = _run(kind, client)
            assert isinstance(exc, ObsidianError) and exc.status == status, exc
            assert_eq(out, f"{verb}: src/ → {t}/ (5 file(s))\n")
            index = client.vault[f"{t}/index.md"]
            for name in ("a", "b", "c"):
                assert_eq(index.count(f"[[{t}/{name}|"), 1, index)
            assert_in(f"[[{t}/sub/d|", client.vault[f"{t}/sub/index.md"])
            assert not [p for p in client.vault if p.startswith("src/")], "a copy is left in src/"
            assert_in(("DELETE", "src"), client.log)  # the emptied old folder is removed, as on a clean run
            after = dict(client.vault)
            del client.fail[("GET", "ref.md")]
            _o, _e, exc = _run(kind, client)
            assert isinstance(exc, SystemExit) and "No files found under src/" in str(exc.code), exc
            assert_eq(client.vault, after)  # no stale or doubled index entries


@test("folder-rename: a fatal error while rewriting links still retitles the folder's index, and a retry changes nothing")
def _():
    for status in FATAL_STATUSES:
        client = StubClient({**PLAIN, "ref.md": "[[src/a]]"})
        client.fail[("GET", "ref.md")] = status
        out, _err, exc = _run("rename", client)
        assert isinstance(exc, ObsidianError) and exc.status == status, exc
        assert_eq(out, "Renamed: src/ → dst/ (5 file(s))\n")
        assert_eq(client.vault["dst/index.md"], "# Dst\n" + _abc("dst"))
        after = dict(client.vault)
        del client.fail[("GET", "ref.md")]
        _o, _e, exc = _run("rename", client)
        assert isinstance(exc, SystemExit) and "No files found under src/" in str(exc.code), exc
        assert_eq(client.vault, after)


@test("folder-rename: a fatal link error followed by a fatal index error stops at the first index error")
def _():
    for status in FATAL_STATUSES:
        client = StubClient({**PLAIN, "ref.md": "[[src/a]]"})
        client.fail[("GET", "dst/index.md")] = status  # the link rewrite reads it first, then the index step
        _o, _e, exc = _run("rename", client)
        assert isinstance(exc, ObsidianError) and exc.status == status, exc
        assert_eq(client.log.count(("GET", "dst/index.md")), 3)  # links, a.md, and the retitle; b and c were not tried


@test("folder-rename: a failed move and a fatal link error together still name the files that did not move")
def _():
    client = StubClient(SIX)
    client.fail[("MOVE", "src/b.md")] = 500
    client.fail[("GET", "ref.md")] = 3
    out, _err, exc = _run("rename", client)
    assert isinstance(exc, ObsidianError) and exc.status == 3, exc
    assert_in("Moved 5 of 6 file(s): src/ → dst/", out)


# -- leftover_hint: a fatal listing error is not swallowed ---------------------

@test("leftover_hint: a fatal status on the listing propagates; a 500 says nothing")
def _():
    for status in FATAL_STATUSES:
        client = StubClient({"a/index.md": "# A\n"})
        client.fail[("GET", "a/")] = status
        try:
            folders.leftover_hint(client, "a")
        except ObsidianError as e:
            assert_eq(e.status, status)
        else:
            raise AssertionError(f"fatal {status} was swallowed")
    client = StubClient({"a/index.md": "# A\n"})
    client.fail[("GET", "a/")] = 500
    assert_eq(folders.leftover_hint(client, "a"), None)


@test("move: a fatal status on the leftover-folder listing stops the command")
def _():
    for status in FATAL_STATUSES:
        client = StubClient({"a/n.md": "n", "a/index.md": "# A\n"})
        client.fail[("GET", "a/")] = status
        _o, _e, exc = _quiet(files._report_leftover_folder, client, "a/n.md", False)
        assert isinstance(exc, ObsidianError) and exc.status == status, (status, exc)


# -- retitle_folder_index: headings written by the old .title() formula ------------

@test("retitle_folder_index: a heading the old .title() formula wrote is still ours; new-form and edited headings behave")
def _():
    for old_name, heading, expect in (
        ("3d-printing", "# 3D Printing", "# Prints"),   # old formula
        ("3d-printing", "# 3d Printing", "# Prints"),   # new formula
        ("2nd-phase", "# 2Nd Phase", "# Prints"),       # old formula
        ("2nd-phase", "# 2nd Phase", "# Prints"),       # new formula
        ("3d-printing", "# My 3D notes", "# My 3D notes"),  # hand-edited stays
    ):
        client = StubClient({"b/index.md": heading + "\n\n- [[b/a|A]]\n"})
        index_manager.retitle_folder_index(client, "b", old_name, "prints")
        assert_eq(client.vault["b/index.md"], expect + "\n\n- [[b/a|A]]\n")


# -- the folder listings that guard a move ------------------------------------------

@test("_attempt: a failure that is neither an Obsidian nor an OS error propagates")
def _():
    def boom(*_a):
        raise ZeroDivisionError("bug")
    try:
        folders._attempt(boom)
    except ZeroDivisionError:
        pass
    else:
        raise AssertionError("a programming error was counted as a per-file failure")
    def disk(*_a):
        raise OSError("disk")
    assert_eq(folders._attempt(disk), False)


@test("folder-move: a destination tree past the depth limit refuses the move and says nothing moved")
def _():
    client = StubClient({"src/a.md": "a", DEEP.replace("d0/", "dest/src/", 1): "keep", "dest/src/top.md": "t"})
    before = dict(client.vault)
    _o, _e, exc = _quiet(folders.cmd_folder_move, client, Namespace(path="src", to="dest"))
    assert isinstance(exc, ObsidianError), exc
    assert_in("Nothing moved.", exc.message)
    assert_in("more than 50 folders deep", exc.message)
    assert_eq(client.vault, before)
    assert_not_in("MOVE", [m for m, _p in client.log])


@test("folder-move: a source tree past the depth limit says nothing moved")
def _():
    _o, _e, exc = _quiet(folders.cmd_folder_move, _deep_client(), Namespace(path="d0", to="elsewhere"))
    assert isinstance(exc, ObsidianError), exc
    assert_in("Nothing moved.", exc.message)
    assert_in("more than 50 folders deep", exc.message)


@test("folder-move: a destination listing that fails names the check, moves nothing, and keeps a fatal status")
def _():
    client = StubClient({"src/a.md": "a", "dest/x.md": "x"})
    client.fail[("GET", "dest/src/")] = 500
    before = dict(client.vault)
    _o, _e, exc = _quiet(folders.cmd_folder_move, client, Namespace(path="src", to="dest"))
    assert isinstance(exc, ObsidianError) and exc.status == 500, exc
    assert_in("Could not check whether dest/src/ exists", exc.message)
    assert_in("Nothing moved.", exc.message)
    assert_eq(client.vault, before)
    for status in FATAL_STATUSES:
        client = StubClient({"src/a.md": "a", "dest/x.md": "x"})
        client.fail[("GET", "dest/src/")] = status
        _o, _e, exc = _quiet(folders.cmd_folder_move, client, Namespace(path="src", to="dest"))
        assert isinstance(exc, ObsidianError) and exc.status == status, exc


@test("folder-move: a fatal listing error (source or destination) keeps its own status and message")
def _():
    for status in FATAL_STATUSES:
        for listing in ("src/", "dest/src/"):
            client = StubClient({"src/a.md": "a", "dest/x.md": "x"})
            client.fail[("GET", listing)] = status
            _o, _e, exc = _quiet(folders.cmd_folder_move, client, Namespace(path="src", to="dest"))
            assert isinstance(exc, ObsidianError) and exc.status == status, (listing, exc)
            assert_eq(exc.message, f"stub failure {status}", listing)


@test("folder-move: a retry after a first run that listed its links by hand fixes only the files the retry moves")
def _():
    # Current behavior, kept on purpose: the retry rewrites links for what it moves, so a link to a file the
    # first run already moved stays stale. The first run names the notes to fix by hand.
    client = StubClient({"src/a.md": "a", "src/b.md": "b", "src/c.md": "c", "ref.md": "[[src/a]] [[src/b]] [[src/c]]"})
    client.fail[("MOVE", "src/b.md")] = 500
    client.fail[("GET", "ref.md")] = 500
    _o, _e, exc = _quiet(folders.cmd_folder_move, client, Namespace(path="src", to="area"))
    assert isinstance(exc, SystemExit), exc
    assert_in("Links were not updated in 1 note(s). Edit them by hand:\n  ref.md", str(exc.code))
    client.fail.clear()
    _o, _e, exc = _quiet(folders.cmd_folder_move, client, Namespace(path="src", to="area"))
    assert exc is None, exc
    assert_eq(client.vault["ref.md"], "[[src/a]] [[area/src/b]] [[src/c]]")
    assert_in("area/src/b.md", client.vault)


# -- the vault map is refreshed after each command, and parsed options reach their branch --------------

def _write_args(**kw):
    return Namespace(path="notes/new.md", content="hi", content_file=None, first_content_flag=None,
                     force=False, title=None, note_type="note", status="draft", **kw)


for _cmd in ("cmd_write", "cmd_append", "cmd_init"):
    @test(f"{_cmd[4:]}: a new note refreshes the vault index")
    def _(_cmd=_cmd):
        client = StubClient({"notes/index.md": "# N\n"})
        _o, _e, exc = _quiet(getattr(files, _cmd), client, _write_args())
        assert exc is None, exc
        assert_in(("PUT", "_meta/index.md"), client.log)


@test("append --force: adds to the note at the slugified path, and without it the command stops")
def _():
    client = StubClient({"notes/my-note.md": "old\n"})
    args = _write_args()
    args.path = "notes/My Note.md"
    _o, _e, exc = _quiet(files.cmd_append, client, args)
    assert isinstance(exc, SystemExit), exc
    assert_eq(client.vault["notes/my-note.md"], "old\n")
    args.force = True
    _o, _e, exc = _quiet(files.cmd_append, client, args)
    assert exc is None, exc
    assert_eq(client.vault["notes/my-note.md"], "old\nhi")


@test("init: --type and --status reach the frontmatter")
def _():
    client = StubClient({})
    args = _write_args()
    args.note_type, args.status = "decision", "active"
    out, _e, exc = _quiet(files.cmd_init, client, args)
    assert exc is None, exc
    assert_in("(type: decision, status: active)", out)
    assert_in("type: decision\n", client.vault["notes/new.md"])
    assert_in("status: active\n", client.vault["notes/new.md"])


@test("meta --set --show: prints the frontmatter after setting, and --set alone does not")
def _():
    client = StubClient({"a.md": "x"})
    shown, _e, exc = _quiet(files.cmd_meta, client, Namespace(path="a.md", set=["k=v"], show=True))
    assert exc is None, exc
    assert_in("No frontmatter found in a.md", shown)
    plain, _e, exc = _quiet(files.cmd_meta, client, Namespace(path="a.md", set=["k=v"], show=False))
    assert exc is None, exc
    assert_not_in("No frontmatter found", plain)


@test("folder-create and folder-delete: refresh the vault index")
def _():
    client = StubClient({})
    _o, _e, exc = _quiet(folders.cmd_folder_create, client, Namespace(path="area"))
    assert exc is None, exc
    assert_in(("PUT", "_meta/index.md"), client.log)
    client = StubClient({"a/1.md": "one"})
    _o, _e, exc = _quiet(folders.cmd_folder_delete, client, Namespace(path="a", force=True))
    assert exc is None, exc
    assert_in(("PUT", "_meta/index.md"), client.log)


@test("fix_links_after_move: rewrites the links, then refreshes the vault index")
def _():
    client = StubClient({"b/1.md": "one", "r.md": "[[a/1]]"})
    out, _e, exc = _quiet(folders.fix_links_after_move, client, {"a/1.md": "b/1.md"})
    assert exc is None, exc
    assert_eq(out, "Updated links in 1 note(s).\n")
    assert_eq(client.vault["r.md"], "[[b/1]]")
    assert_in(("PUT", "_meta/index.md"), client.log)


@test("refresh-links: --top is passed to the search, and --dry-run writes nothing")
def _():
    seen = []
    orig = links.find_related
    links.find_related = lambda client, path, top: seen.append(top) or [("x.md", "")]
    try:
        client = StubClient({"a.md": "x"})
        out, _e, exc = _quiet(links.cmd_refresh_links, client, Namespace(path="a.md", top=2, dry_run=True, bidirectional=False))
        assert exc is None, exc
        assert_eq(seen, [2])
        assert_in("Would set related:", out)
        assert not any(method == "PATCH" for method, _ in client.log), client.log
        _o, _e, exc = _quiet(links.cmd_refresh_links, client, Namespace(path="a.md", top=2, dry_run=False, bidirectional=False))
        assert exc is None, exc
        assert any(method == "PATCH" for method, _ in client.log), client.log
    finally:
        links.find_related = orig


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
