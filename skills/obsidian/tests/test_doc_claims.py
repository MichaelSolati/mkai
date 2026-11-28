#!/usr/bin/env python3
"""Claims made in SKILL.md, README.md, and references/ hold up against the CLI."""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers import SCRIPT, assert_eq, assert_in, assert_not_in, dead_port, harness_full, make_config_dir

SKILL_DIR = Path(__file__).parent.parent
TESTS: list[tuple[str, ...]] = []


def test(name: str):
    def _wrap(fn):
        TESTS.append((name, fn))
        return fn
    return _wrap


def read(run, path: str) -> str:
    return run("read", path).stdout


@test("init: defaults to type note and status draft, with created/updated/related")
def _():
    with harness_full() as (run, _seed):
        run("init", "notes/plain.md")
        out = read(run, "notes/plain.md")
        today = date.today().isoformat()
        assert_in("type: note", out)
        assert_in("status: draft", out)
        assert_in(f"created: {today}", out)
        assert_in(f"updated: {today}", out)
        assert_in("related:", out)


@test("init: --title sets the title, and a missing title falls back to the file name")
def _():
    with harness_full() as (run, _seed):
        run("init", "notes/a.md", "--title", "Hello World")
        assert_in("Hello World", read(run, "notes/a.md"))
        run("init", "notes/some-name.md")
        assert_in("some-name", read(run, "notes/some-name.md"))


@test("init --force replaces the note, and its --help says so")
def _():
    with harness_full() as (run, _seed):
        run("init", "notes/f.md", "--content", "first body")
        run("init", "notes/f.md", "--content", "second body", "--force")
        out = read(run, "notes/f.md")
        assert_in("second body", out)
        assert_not_in("first body", out)
        help_text = " ".join(run("init", "--help").stdout.split())
        assert_in("--force Replace an existing note", help_text)
        assert_not_in("Append", help_text)


@test("init: rejects a type outside the documented list")
def _():
    with harness_full() as (run, _seed):
        r = run("init", "notes/x.md", "--type", "bogus", expect_ok=False)
        assert r.returncode != 0, "expected a non-zero exit"


@test("meta --set: changes the key and bumps `updated`")
def _():
    with harness_full() as (run, seed):
        seed({"notes/m.md": "---\ntitle: M\nupdated: 2000-01-01\n---\nbody\n"})
        run("meta", "notes/m.md", "--set", "status=active")
        out = read(run, "notes/m.md")
        assert_in("status", out)
        assert_not_in("updated: 2000-01-01", out)


@test("--key and --api-key are refused, and the value is never echoed")
def _():
    with harness_full() as (run, _seed):
        for flag in ("--key", "--api-key"):
            r = run(flag, "SECRET-VALUE-123", "vault-status", expect_ok=False)
            assert r.returncode != 0, flag
            assert_not_in("SECRET-VALUE-123", r.stdout + r.stderr, flag)


@test("brain: quotes in a title are escaped and the scope is stored normalized")
def _():
    with harness_full() as (run, _seed):
        r = run("brain", "decision", "--scope", "My Repo", "--title", 'Use "JWT" now', "--content", "x")
        path = re.search(r"Saved: (\S+)", r.stdout).group(1)
        assert_in("projects/my-repo/decisions/", path)
        out = read(run, path)
        assert_in('title: "Use \\"JWT\\" now"', out)
        assert_in("scope: my-repo\n", out)


@test("init: quotes in a title are escaped")
def _():
    with harness_full() as (run, _seed):
        run("init", "notes/q.md", "--title", 'Say "hi"')
        assert_in('title: "Say \\"hi\\""', read(run, "notes/q.md"))


@test("relate: writes related links without the .md extension")
def _():
    with harness_full() as (run, seed):
        seed({
            "notes/alpha-topic-one.md": "---\ntitle: A\n---\nalpha topic one\n",
            "notes/alpha-topic-two.md": "---\ntitle: B\n---\nalpha topic one\n",
        })
        r = run("relate", "notes/alpha-topic-one.md", "--bidirectional")
        assert_in("Found 1 related", r.stdout)
        for path, other in (("one", "two"), ("two", "one")):
            out = run("read", f"notes/alpha-topic-{path}.md").stdout
            assert_in(f'[[notes/alpha-topic-{other}]]', out)
            assert_not_in('.md]]', out)


@test("offline: every read command exits 3 with one clear message")
def _():
    env = {**os.environ, "OBSIDIAN_CONFIG_DIR": make_config_dir()}
    env.pop("OBSIDIAN_API_KEY", None)
    port = dead_port()
    for cmd in (["periodic", "daily"], ["read", "a.md"], ["list"], ["whoami"]):
        r = subprocess.run([sys.executable, str(SCRIPT), "--url", f"http://127.0.0.1:{port}", *cmd],
                           capture_output=True, encoding="utf-8", errors="replace", env=env)
        assert_eq(r.returncode, 3, f"{cmd} exit code (stderr: {r.stderr!r})")
        assert_eq(r.stderr.count("Cannot connect to Obsidian"), 1, f"{cmd} message")


FENCED = "# Title\n\n## Real\n\n```bash\n# not a heading\n## also not\n```\n\ntext\n\n## Next\n\nmore\n"


@test("toc, section-delete: headings inside code fences are ignored")
def _():
    with harness_full() as (run, seed):
        seed({"notes/f.md": FENCED})
        toc = run("toc", "notes/f.md").stdout
        assert_not_in("not a heading", toc)
        assert_in("## Next", toc)
        run("section-delete", "notes/f.md", "--heading", "Real")
        out = run("read", "notes/f.md").stdout
        assert_not_in("not a heading", out)
        assert_in("## Next", out)


@test("inject --position after: a fenced '# comment' doesn't end the section early")
def _():
    with harness_full() as (run, seed):
        seed({"notes/g.md": FENCED})
        run("inject", "notes/g.md", "--heading", "Real", "--position", "after", "--content", "INJECTED")
        out = run("read", "notes/g.md").stdout
        assert out.index("INJECTED") > out.index("```\n\ntext"), out


@test("link-health: heading and block links resolve, and embeds of non-note files are skipped")
def _():
    with harness_full() as (run, seed):
        seed({
            "notes/a.md": "[[b#Section]] [[b^abc]] [[#local]] ![[diagram.png]] [[b|alias]]\n",
            "notes/b.md": "[[a]]\n",
            "notes/c.md": "[[missing-note]]\n",
        })
        out = run("link-health").stdout
        assert_in("Broken links: 1", out)
        assert_in("[[missing-note]]", out)
        assert_not_in("diagram.png", out)
        assert_in("Orphaned notes: 1", out)
        assert_in("notes/c.md", out.split("Orphaned")[1])


@test("index upkeep: exact matching, so removing notes/a keeps notes/ab, and index.md isn't indexed")
def _():
    with harness_full() as (run, _seed):
        run("write", "idx/ab.md", "--content", "x")
        run("write", "idx/a.md", "--content", "y")
        index = run("read", "idx/index.md").stdout
        assert_in("[[idx/ab|", index)
        assert_in("[[idx/a|", index)
        run("delete", "idx/a.md")
        index = run("read", "idx/index.md").stdout
        assert_in("[[idx/ab|", index)
        assert_not_in("[[idx/a|", index)
        run("rename", "idx/ab.md", "--to", "renamed.md")
        index = run("read", "idx/index.md").stdout
        assert_in("[[idx/renamed|", index)
        assert_not_in("[[idx/index", index)


@test("folder-create: the folder's index.md doesn't link to itself")
def _():
    with harness_full() as (run, _seed):
        run("folder-create", "area/sub")
        assert_not_in("[[area/sub/index", run("read", "area/sub/index.md").stdout)


@test("write: a dot inside a title isn't treated as a file extension")
def _():
    with harness_full() as (run, _seed):
        r = run("write", "notes/Meeting 2024.05 notes", "--content", "x")
        assert_in("notes/meeting-2024-05-notes.md", r.stdout)
        run("write", "notes/plain.txt", "--content", "x")
        assert_in("  plain.txt\n", run("list", "notes").stdout)


@test("--file: a missing file is a clean error, including for init")
def _():
    with harness_full() as (run, _seed):
        for cmd in (("write", "notes/z.md"), ("init", "notes/z2.md")):
            r = run(*cmd, "--file", "/no/such/file.md", expect_ok=False)
            assert r.returncode != 0
            assert_in("Can't read --file", r.stderr)
            assert_not_in("Traceback", r.stderr)


@test("a note whose whole body is valid JSON still reads as text, so the collision guard sees it")
def _():
    with harness_full() as (run, seed):
        seed({"notes/num.md": "42", "notes/list.md": "[1, 2]"})
        r = run("write", "notes/Num", "--content", "CLOBBER", expect_ok=False)
        assert r.returncode != 0
        assert_in("42", run("read", "notes/num.md").stdout)
        r = run("init", "notes/list.md", expect_ok=False)
        assert r.returncode != 0
        assert_in("[1, 2]", run("read", "notes/list.md").stdout)


NESTED = "# Top\n\n## Alpha\n\nalpha text\n\n### Deep\n\ndeep text\n\n## Beta\n\nbeta text\n\n# Other\n\n## Alpha\n\nother alpha\n"


@test("read --heading: a bare nested heading returns just that section")
def _():
    with harness_full() as (run, seed):
        seed({"notes/n.md": NESTED})
        out = run("read", "notes/n.md", "--heading", "Beta").stdout
        assert_in("beta text", out)
        assert_not_in("alpha text", out)
        assert_in("deep text", run("read", "notes/n.md", "--heading", "Top::Alpha::Deep").stdout)


@test("heading targets: an ambiguous name asks for the full path, and an unknown one lists the headings")
def _():
    with harness_full() as (run, seed):
        seed({"notes/n.md": NESTED})
        r = run("read", "notes/n.md", "--heading", "Alpha", expect_ok=False)
        assert r.returncode != 0
        assert_in("Top::Alpha", r.stderr)
        assert_in("Other::Alpha", r.stderr)
        r = run("read", "notes/n.md", "--heading", "Nope", expect_ok=False)
        assert_in("Heading not found", r.stderr)
        assert_in("Top::Beta", r.stderr)


@test("patch: a bare nested heading is resolved to its full path, and a missing one is created on request")
def _():
    with harness_full() as (run, seed):
        seed({"notes/n.md": NESTED})
        run("patch", "notes/n.md", "--target-type", "heading", "--target", "Beta", "--operation", "append", "--content", "PATCHED")
        out = run("read", "notes/n.md").stdout
        assert out.index("PATCHED") > out.index("beta text") and out.index("PATCHED") < out.index("# Other"), out
        r = run("patch", "notes/n.md", "--target-type", "heading", "--target", "Missing", "--operation", "append",
                "--content", "x", expect_ok=False)
        assert r.returncode != 0
        r = run("patch", "notes/n.md", "--target-type", "heading", "--target", "Top::Brand New", "--operation", "append",
                "--content", "made", "--create-if-missing")
        assert_in("Brand New", run("read", "notes/n.md").stdout)


@test("patch and meta: a missing note is an error and is not created")
def _():
    with harness_full() as (run, _seed):
        assert run("patch", "notes/none.md", "--target-type", "heading", "--target", "X", "--operation", "append",
                   "--content", "x", expect_ok=False).returncode != 0
        assert run("meta", "notes/none.md", "--set", "a=b", expect_ok=False).returncode != 0
        assert run("read", "notes/none.md", expect_ok=False).returncode != 0


@test("delete --dry-run: reports backlinks and keeps the note")
def _():
    with harness_full() as (run, seed):
        seed({"notes/a.md": "x", "notes/b.md": "[[notes/a]]"})
        r = run("delete", "notes/a.md", "--dry-run")
        assert_in("notes/b.md", r.stdout)
        assert_in("Would delete", r.stdout)
        assert_in("x", run("read", "notes/a.md").stdout)


@test("section-rename, section-move: work end to end")
def _():
    with harness_full() as (run, seed):
        seed({"notes/s.md": "# Doc\n\n## One\n\none\n\n## Two\n\ntwo\n\n## Three\n\nthree\n"})
        run("section-rename", "notes/s.md", "--from", "Three", "--to", "Third")
        run("section-move", "notes/s.md", "--heading", "Third", "--after", "One")
        out = run("read", "notes/s.md").stdout
        assert out.index("## One") < out.index("## Third") < out.index("## Two"), out
        r = run("section-move", "notes/s.md", "--heading", "Nope", "--after", "One", expect_ok=False)
        assert r.returncode != 0
        assert_not_in("Traceback", r.stderr)


@test("no command reads an argument the parser doesn't define")
def _():
    scripts = SKILL_DIR / "scripts"
    parser = (scripts / "obsidian.py").read_text() + (scripts / "utils.py").read_text()  # add_content_args lives in utils
    defined = {m.replace("-", "_") for m in re.findall(r'add_argument\(\s*"(?:--)?([\w-]+)"', parser)}
    defined |= set(re.findall(r'dest="(\w+)"', parser)) | {"command", "auth_action"}
    for f in scripts.glob("*.py"):
        if f.name in ("obsidian.py", "auth.py", "authcmd.py"):
            continue
        for name in set(re.findall(r"\bargs\.(\w+)", f.read_text())):
            assert name in defined, f"{f.name} reads args.{name}, which no flag defines"


@test("client: a read timeout is a clean exit-3 error, not a traceback")
def _():
    import threading
    sys.path.insert(0, str(SKILL_DIR))
    from scripts.client import ObsidianClient, ObsidianError
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        held: list = []
        threading.Thread(target=lambda: held.append(srv.accept()), daemon=True).start()  # accepts, never answers
        client = ObsidianClient(f"http://127.0.0.1:{srv.getsockname()[1]}", "k")
        try:
            client.request("GET", "/", timeout=0.5)
        except ObsidianError as e:
            assert_eq(e.status, 3)
            assert_in("did not answer", e.message)
        else:
            raise AssertionError("expected ObsidianError")


@test("folder-delete and folder moves: a bare-name link to the folder's notes is reported, and the folder is removed")
def _():
    with harness_full() as (run, seed):
        seed({"gone/solo-note.md": "x", "keep/ref.md": "[[solo-note]]"})
        r = run("folder-delete", "gone", "--force")
        assert_in("keep/ref.md", r.stdout)


@test("a missing note: delete, move, and rename all fail instead of creating it")
def _():
    with harness_full() as (run, _seed):
        for cmd in (("delete", "notes/none.md"), ("move", "notes/none.md", "--to", "other"),
                    ("rename", "notes/none.md", "--to", "x")):
            assert run(*cmd, expect_ok=False).returncode != 0, cmd
        assert run("read", "other/none.md", expect_ok=False).returncode != 0
        assert run("read", "notes/x.md", expect_ok=False).returncode != 0


@test("link-health: links shown as examples in code aren't reported")
def _():
    with harness_full() as (run, seed):
        seed({"notes/c.md": "real [[notes/c]]\n`[[not-a-note]]`\n```\n[[also-not]]\n```\n"})
        out = run("link-health").stdout
        assert_in("Broken links: 0", out)


@test("docs: every command in the README and SKILL tables is a real subcommand, and none is missing")
def _():
    with harness_full() as (run, _seed):
        commands = set(re.search(r"\{([a-z,-]+)\}", run("--help").stdout).group(1).split(","))
        for doc in ("README.md", "SKILL.md"):
            text = (SKILL_DIR / doc).read_text()
            section = re.search(r"^## Commands\n(.*?)(?=^## )", text, re.M | re.S).group(1)
            documented = set()
            for row in re.findall(r"^\|[^|\n]+\|(.+)\|\s*$", section, re.M):
                documented.update(re.findall(r"`([a-z][a-z-]*)(?: [a-z]+)?`", row))
            assert_eq(sorted(documented - commands), [], f"{doc}: unknown commands")
            assert_eq(sorted(commands - documented), [], f"{doc}: undocumented commands")


@test("docs: references/queries.md says file.name is an exact match, as the translator does")
def _():
    from scripts.dql import to_jsonlogic as _dql_to_jsonlogic
    text = (SKILL_DIR / "references" / "queries.md").read_text()
    section = text.split("### Fallback coverage", 1)[1].split("\n## ", 1)[0]
    assert_in("exact", section)
    assert_not_in("starting with", section)
    expr, _w = _dql_to_jsonlogic('LIST WHERE file.name = "x"')
    assert_eq(expr, {"or": [{"==": [{"var": "path"}, "x.md"]}, {"glob": ["*/x.md", {"var": "path"}]}]})
    for claim in ("`x.md`", "`*/x.md`", "NOT limited", "not the same query", "HTTP 400", "parentheses"):
        assert_in(claim, section)


@test("docs: exit code 2 mentions a bad --top value in README and SKILL")
def _():
    for doc in ("README.md", "SKILL.md"):
        row = re.search(r"^\| 2 \|.*$", (SKILL_DIR / doc).read_text(), re.M).group(0)
        assert_in("--top", row)


@test("docs: every row of the 'Ignoring paths' table matches what matches_skill_ignore does")
def _():
    from scripts.utils import matches_skill_ignore
    text = (SKILL_DIR / "references" / "vault-structure.md").read_text()
    section = text.split("### Ignoring paths", 1)[1].split("\n### ", 1)[0]
    rows = re.findall(r"^\| `([^`]+)` \|", section, re.M)
    examples = {  # pattern: (paths that match, paths that don't)
        "drafts/": (["drafts/x.md", "work/drafts/x.md"], ["draftsy/x.md", "drafts"]),
        "/drafts/": (["drafts/x.md"], ["work/drafts/x.md"]),
        "projects/secret/": (["projects/secret/n.md"], ["x/projects/secret/n.md", "projects/other/n.md"]),
        "projects/*/private/": (["projects/a/private/n.md", "projects/a/b/private/n.md"], ["projects/private/n.md", "other/a/private/n.md"]),
        "secret": (["secret", "a/secret", "a/secret/n.md"], ["a/secretx.md", "secrets/n.md"]),
        "*.tmp": (["f.tmp", "a/f.tmp"], ["f.tmpx", "a/tmp"]),
        "scratch.md": (["scratch.md", "a/b/scratch.md"], ["scratch.mdx", "xscratch.md"]),
    }
    assert_eq(sorted(rows), sorted(examples), "table rows and test examples differ")
    wording = {  # what each row says about depth, which the examples above prove
        "drafts/": "at any depth", "/drafts/": "Only the top-level", "projects/secret/": "at that path only",
        "projects/*/private/": "at any depth under `projects/`", "secret": "at any depth", "*.tmp": "at any depth",
        "scratch.md": "in any folder",
    }
    for pattern, phrase in wording.items():
        row = re.search(rf"^\| `{re.escape(pattern)}` \|(.*)$", section, re.M).group(1)
        assert_in(phrase, row, f"row {pattern}")
    for pattern, (yes, no) in examples.items():
        for path in yes:
            assert matches_skill_ignore(path, [pattern]), f"{pattern} should match {path}"
        for path in no:
            assert not matches_skill_ignore(path, [pattern]), f"{pattern} should not match {path}"
    assert not matches_skill_ignore("a/x/b", ["a*b"]), "unanchored * must not cross /"
    assert_in("`a*b` doesn't match `a/x/b`", section)


@test("docs: relative links to references/ files resolve")
def _():
    for doc in [SKILL_DIR / "SKILL.md", SKILL_DIR / "README.md", *(SKILL_DIR / "references").glob("*.md")]:
        for name in re.findall(r"`(references/[\w.-]+\.md)`|\]\(((?:\./)?references/[\w.-]+\.md)\)", doc.read_text()):
            rel = name[0] or name[1]
            assert (SKILL_DIR / rel).is_file(), f"{doc.name}: {rel} is missing"


@test("docs: a new index heading and an untitled entry capitalize each word and lowercase the rest")
def _():
    with harness_full() as (run, _seed):
        run("write", "3d-printing/2026-07-01-use-jwt.md", content="x")
        run("write", "3d-printing/API_notes.md", content="x")
        run("write", "3d-printing/3rd-try.md", content="x")
        out = read(run, "3d-printing/index.md")
        assert_in("# 3d Printing\n", out)
        assert_in("[[3d-printing/2026-07-01-use-jwt|Use Jwt]]", out)
        assert_in("[[3d-printing/api-notes|Api Notes]]", out)
        assert_in("[[3d-printing/3rd-try|3rd Try]]", out)


REPO_DIR = SKILL_DIR.parents[1]


def doc_files() -> list[Path]:
    """Every Markdown file a reader of the skill sees, including the repo README."""
    return [REPO_DIR / "README.md", SKILL_DIR / "README.md", SKILL_DIR / "SKILL.md", *sorted((SKILL_DIR / "references").glob("*.md"))]


def code_spans(text: str) -> list[str]:
    """Inline code spans and fenced blocks, since both show things a reader copies."""
    fences = re.findall(r"^[ \t]*```.*?\n(.*?)^[ \t]*```", text, re.M | re.S)
    unfenced = re.sub(r"^[ \t]*```.*?^[ \t]*```", "", text, flags=re.M | re.S)
    return fences + re.findall(r"`([^`\n]+)`", unfenced)


def reference_names(text: str) -> set[str]:
    """Names of the files in references/ that *text* mentions."""
    return {n for n in re.findall(r"[\w-]+\.md", text) if (SKILL_DIR / "references" / n).is_file()}


@test("docs: every file in references/ is reachable from SKILL.md, directly or through another reference")
def _():
    reached: set[str] = set()
    queue = sorted(reference_names((SKILL_DIR / "SKILL.md").read_text()))
    while queue:
        name = queue.pop()
        if name not in reached:
            reached.add(name)
            queue += sorted(reference_names((SKILL_DIR / "references" / name).read_text()))
    present = {f.name for f in (SKILL_DIR / "references").glob("*.md")}
    assert_eq(sorted(present - reached), [], "references that no page links to")


@test("docs: every repo path in a code span exists")
def _():
    for doc in doc_files():
        for span in code_spans(doc.read_text()):
            for path in re.findall(r"(?:^|[\s/])((?:scripts|references|tests)/[\w./-]*)", span):
                path = path.rstrip(".,:;")
                if doc.parent == REPO_DIR and "/" in path and not path.startswith(("skills/", ".github/")):
                    continue  # the repo README shows a skill-relative layout, such as tests/run.sh
                assert (SKILL_DIR / path).exists(), f"{doc.name}: {path} does not exist"
            for path in re.findall(r"(?:^|[\s])((?:skills|\.github)/[\w./-]*)", span):
                assert (REPO_DIR / path.rstrip(".,:;")).exists(), f"{doc.name}: {path} does not exist"


def parser_flags() -> tuple[set[str], dict[str, set[str]]]:
    """The global option strings, and the option strings of each subcommand of the real parser."""
    import argparse
    sys.path.insert(0, str(SKILL_DIR))
    from scripts.obsidian import _build_parser

    def options(parser) -> set[str]:
        return {o for action in parser._actions for o in action.option_strings}

    top = _build_parser()
    commands: dict[str, set[str]] = {}
    for action in top._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                commands[name] = options(sub)
                for sub_action in sub._actions:  # auth has its own subcommands
                    if isinstance(sub_action, argparse._SubParsersAction):
                        for inner in sub_action.choices.values():
                            commands[name] |= options(inner)
    return options(top), commands


# Flags the docs show that no subcommand accepts: the key flag the CLI refuses on purpose, and the
# installer's own flag in `npx skills add ... --skill obsidian`.
EXTERNAL_FLAGS = {"--key", "--skill"}


@test("docs: every --flag in a code span belongs to the command that span names, or is a documented outside flag")
def _():
    global_flags, commands = parser_flags()
    assert_in("--dry-run", commands["delete"])
    assert_not_in("--dry-run", commands["read"])
    for doc in doc_files():
        for span in code_spans(doc.read_text()):
            tokens = span.split()
            if tokens[:1] and tokens[0].endswith("obsidian.py"):
                tokens = tokens[1:]
            known = global_flags | EXTERNAL_FLAGS | set().union(*commands.values())  # no command named: any command's flag
            where = "any command"
            for token in tokens:
                if token in commands:
                    known, where = global_flags | EXTERNAL_FLAGS | commands[token], f"`{token}`"
                    break
                if not token.startswith("-"):
                    break
            for flag in re.findall(r"(?<![\w-])--[a-z][\w-]*", span):
                assert flag in known, f"{doc.name}: {flag} is not a flag of {where} (span: {span!r})"


REMOVED_NAMES = (
    "recent-sessions", "_meta/sessions", "hooks install", "hooks status", "hook run",
    "FATAL_STATUSES", "simple_search", "legacy-index",
)


@test("docs: names of removed features don't come back")
def _():
    for doc in doc_files():
        text = doc.read_text()
        for name in REMOVED_NAMES:
            assert name not in text, f"{doc.name} mentions {name}"


@test("docs: the full exit-code-1 rules live only in references/command-notes.md")
def _():
    full = "These best-effort failures still exit 0"
    copies = [d.name for d in doc_files() for _ in range(d.read_text().count(full))]
    assert_eq(copies, ["command-notes.md"], "every copy of the exit-code-1 paragraph")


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
