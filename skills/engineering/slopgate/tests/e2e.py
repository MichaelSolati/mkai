#!/usr/bin/env python3
"""Apply the skill to each sample repo, install the latest tooling, and run the whole gate.

Usage: python3 e2e.py [--only NAME ...] [--extra-install "PKG ..."] [--keep]

Needs network, Node, npm, git and uv. For each fixture it copies the source to a temp dir, runs
detect.py and apply.py, runs the printed install commands, then checks lint (format, rules, types), fix, test,
coverage, dupes and the pre-commit gate (a bad commit must be blocked, a good one must pass).
Exit 0 only when every check passes. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
FIXTURES = HERE / "fixtures"

# fixture -> (expected shape, file to break for the gate test, text that breaks lint, language)
CASES = {
    "ts-single": ("single", "src/index.ts", "const unused = 1;\n", "js"),
    "node-js": ("single", "src/index.js", "const unused = 1;\n", "js"),
    "python-single": ("single", "app/core.py", "import os\n", "py"),
    "ts-monorepo": ("monorepo", "packages/lib/src/index.ts", "const unused = 1;\n", "js"),
    "mixed-monorepo": ("monorepo", "packages/lib/src/index.ts", "const unused = 1;\n", "js"),
}
# a type error that lint rules and format accept, so only the type check can catch it
TYPE_ERROR = {"js": "\nexport const typed: number = 'x';\n", "py": "\n\ndef _typed(x: int) -> str:\n    return x\n"}
RESULTS: list[tuple[str, str, bool, str]] = []


def _bare_path() -> str:
    """A PATH with node, npm, git and uv but no globally installed ruff, as on a fresh CI machine.

    A script that calls a bare `ruff` passes on a developer laptop and fails everywhere else.
    """
    shim = Path(tempfile.gettempdir()) / "slopgate-shim"
    shim.mkdir(exist_ok=True)
    for tool in ("uv", "graphify"):  # graphify is optional: the hook must cope without it
        link = shim / tool
        if shutil.which(tool) and not link.exists():
            link.symlink_to(shutil.which(tool))
    keep = [str(shim), str(Path(shutil.which("node")).parent), "/usr/bin", "/bin"]
    return os.pathsep.join(dict.fromkeys(keep))


def run(cmd: str, cwd: Path, env: dict | None = None, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, shell=True, cwd=cwd, text=True, capture_output=True, timeout=timeout,
                          env={**os.environ, "PATH": _bare_path(), **(env or {}), "CI": "1"})


def check(case: str, name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((case, name, ok, detail.strip()[-1500:]))
    print(f"  {'PASS' if ok else 'FAIL'}  {case}: {name}", flush=True)
    if not ok and detail:
        print("        " + detail.strip()[-600:].replace("\n", "\n        "), flush=True)
    return ok


def attempt(case: str, name: str, cmd: str, cwd: Path, expect_ok: bool = True) -> bool:
    proc = run(cmd, cwd)
    output = proc.stdout + proc.stderr
    ok = check(case, name, (proc.returncode == 0) == expect_ok, output)
    if name.startswith(("npm run coverage", "pytest coverage")):  # tests must never appear in a coverage report
        listed = re.findall(r"^\s*(\S*(?:\.test\.|\.spec\.|test_|/tests?/|conftest)\S*)\s*\|", output, re.M)
        check(case, f"{name}: no test files in coverage report", ok and not listed, ", ".join(listed))
    return ok


def exercise(case: str, work: Path, extra: str) -> None:
    shape, victim, bad, lang = CASES[case]
    run("git init -q && git config user.email t@t.t && git config user.name t && git config commit.gpgsign false", work)
    detected = json.loads(run(f"python3 {SKILL}/scripts/detect.py .", work).stdout)
    check(case, f"detect reports {shape}", detected["shape"] == shape, json.dumps(detected)[:300])

    ignored = (work / victim).parent.relative_to(work) / "ignored_probe"  # folder of "generated" code for the ignore check below
    applied = run(f"python3 {SKILL}/scripts/apply.py . --graphify --ignore {ignored}", work)
    if not check(case, "apply.py succeeds", applied.returncode == 0, applied.stderr):
        return
    plan = json.loads(applied.stdout)
    for step in plan["next_steps"]:
        if step.startswith("Run ") or "graphify" in step:  # graphify is a global tool; never install it from a test
            continue
        if not attempt(case, f"install: {step[:60]}", step.split("  #")[0], work):
            return
    if extra and lang == "js":
        attempt(case, f"extra install: {extra}", f"npm install -D {extra}", work)

    for script in ("lint", "lint:types", "test", "coverage", "dupes"):
        if script == "dupes" and not (work / "package.json").exists():
            attempt(case, "dupes", "npx --yes jscpd@5 .", work)
            continue
        if (work / "package.json").exists():
            if script in json.loads((work / "package.json").read_text())["scripts"]:  # plain JS has no lint:types
                attempt(case, f"npm run {script}", f"npm run {script}", work)
        elif script == "lint:types":
            attempt(case, "ty check", "uv run ty check", work)
        elif script == "lint":
            attempt(case, "ruff check", "uv run ruff check . && uv run ruff format --check .", work)
        elif script == "test":
            attempt(case, "pytest", "uv run pytest", work)
        elif script == "coverage":
            attempt(case, "pytest coverage gate", "uv run pytest --cov --cov-fail-under=90", work)

    # a module no test imports must count as uncovered, so the coverage gate fails
    victim_path = work / victim
    orphan = victim_path.parent / ("orphan_probe.py" if lang == "py" else "orphan_probe" + victim_path.suffix)
    body = "".join(f"def f{i}(x):\n    return x + {i}\n\n\n" for i in range(30)) if lang == "py" else \
        "".join(f"export function f{i}(x) {{\n  return x + {i};\n}}\n\n" for i in range(30))
    if victim_path.suffix == ".ts":
        body = body.replace("(x)", "(x: number)")
    orphan.write_text(body, encoding="utf-8")
    cov_cmd = "npm run coverage" if (work / "package.json").exists() else "uv run pytest --cov --cov-fail-under=90"
    check(case, "coverage gate fails on an untested module", run(cov_cmd, work).returncode != 0)
    orphan.unlink()

    # code in an ignored folder is skipped by lint and coverage, even with a lint error and no tests
    (work / ignored).mkdir()
    (work / ignored / orphan.name).write_text(("import os\n\n\n" if lang == "py" else "const unused = 1;\n\n") + body, encoding="utf-8")
    lint_cmd = "npm run lint" if (work / "package.json").exists() else "uv run ruff check . && uv run ruff format --check ."
    check(case, "lint skips an ignored folder", run(lint_cmd, work).returncode == 0)
    check(case, "coverage skips an ignored folder", run(cov_cmd, work).returncode == 0)
    shutil.rmtree(work / ignored)

    # fix repairs formatting damage and the gate blocks a real lint error
    original = victim_path.read_text(encoding="utf-8")
    messy = "x=1\n" if lang == "py" else "export const  messy   = {a:1,\n b:2}\n"
    victim_path.write_text(original + messy, encoding="utf-8")
    fix_cmd = "npm run fix" if (work / "package.json").exists() else "uv run ruff check --fix && uv run ruff format"
    run(fix_cmd, work)
    after_fix = run("npm run lint" if (work / "package.json").exists() else "uv run ruff check && uv run ruff format --check", work)
    check(case, "fix repairs formatting", after_fix.returncode == 0, after_fix.stdout + after_fix.stderr)
    victim_path.write_text(original, encoding="utf-8")

    run("git add -A", work)
    good = run("git commit -q -m 'chore: apply slopgate guardrails'", work)
    check(case, "gate lets a clean commit through", good.returncode == 0, good.stdout + good.stderr)
    victim_path.write_text(original + bad, encoding="utf-8")
    run("git add -A", work)
    blocked = run("git commit -q -m 'chore: should be blocked'", work)
    check(case, "gate blocks a lint error", blocked.returncode != 0, blocked.stdout + blocked.stderr)
    if lang == "py":  # the command AGENTS.md documents for running the whole gate by hand
        manual = "uv run pre-commit run --all-files"
        run("git add -A", work)
        bad_run = run(manual, work)
        check(case, f"`{manual}` fails on a lint error", bad_run.returncode != 0, bad_run.stdout + bad_run.stderr)
        victim_path.write_text(original, encoding="utf-8")
        run("git add -A", work)
        good_run = run(manual, work)
        check(case, f"`{manual}` passes on clean code", good_run.returncode == 0, good_run.stdout + good_run.stderr)
    victim_path.write_text(original, encoding="utf-8")

    if lang == "js":  # imports and exports must be sorted: lint fails on a mis-sorted file and fix repairs it
        suffix = ".js" if victim_path.suffix == ".js" else ""
        for letter in "ab":
            (victim_path.parent / f"sortprobe_{letter}{victim_path.suffix}").write_text(f"export const {letter} = '{letter}';\n", encoding="utf-8")
        victim_path.write_text(f"import {{b}} from './sortprobe_b{suffix}';\nimport {{a}} from './sortprobe_a{suffix}';\n"
                               + original + "\nexport const sortProbe = [a, b];\n", encoding="utf-8")
        unsorted = run("npm run lint", work)
        check(case, "lint fails on mis-sorted imports", unsorted.returncode != 0 and "simple-import-sort" in unsorted.stdout + unsorted.stderr,
              unsorted.stdout + unsorted.stderr)
        run("npm run fix", work)
        text = victim_path.read_text(encoding="utf-8")
        repaired = run("npm run lint", work)
        check(case, "fix sorts imports and lint then passes",
              repaired.returncode == 0 and text.index("sortprobe_a") < text.index("sortprobe_b"), repaired.stdout + repaired.stderr + text[:200])
        victim_path.write_text(original, encoding="utf-8")
        for letter in "ab":
            (victim_path.parent / f"sortprobe_{letter}{victim_path.suffix}").unlink()

    if lang == "js":  # gts only globs ts, tsx, js and jsx; .mjs sources must still be linted and sorted
        for letter in "ab":
            (victim_path.parent / f"sortprobe_{letter}.mjs").write_text(f"export const {letter} = '{letter}';\n", encoding="utf-8")
        mjs = victim_path.parent / "probe.mjs"
        mjs.write_text("import {b} from './sortprobe_b.mjs';\nimport {a} from './sortprobe_a.mjs';\n\nexport const probe = [a, b];\n", encoding="utf-8")
        bad_mjs = run("npm run lint", work)
        check(case, "lint covers .mjs sources", bad_mjs.returncode != 0 and "probe.mjs" in bad_mjs.stdout + bad_mjs.stderr, bad_mjs.stdout + bad_mjs.stderr)
        run("npm run fix", work)
        good_mjs = run("npm run lint", work)
        check(case, "fix repairs .mjs imports", good_mjs.returncode == 0 and mjs.read_text().index("sortprobe_a") < mjs.read_text().index("sortprobe_b"),
              good_mjs.stdout + good_mjs.stderr)
        for path in (mjs, *(victim_path.parent / f"sortprobe_{letter}.mjs" for letter in "ab")):
            path.unlink()

    if lang == "py":  # ruff's I rule is the isort equivalent: lint fails on unsorted imports and fix repairs them
        victim_path.write_text("import sys\nimport os\n\n" + original + "\n\nPROBE = (os, sys)\n", encoding="utf-8")
        unsorted = run("uv run ruff check .", work)
        check(case, "ruff fails on unsorted imports", unsorted.returncode != 0 and "I001" in unsorted.stdout + unsorted.stderr, unsorted.stdout + unsorted.stderr)
        run("uv run ruff check --fix . && uv run ruff format .", work)
        text = victim_path.read_text(encoding="utf-8")
        repaired = run("uv run ruff check . && uv run ruff format --check .", work)
        check(case, "ruff fix sorts imports and lint passes", repaired.returncode == 0 and text.index("import os") < text.index("import sys"),
              repaired.stdout + repaired.stderr + text[:120])
        victim_path.write_text(original, encoding="utf-8")

    if case != "node-js":  # a type error that lint rules accept must still fail lint, and block the commit
        victim_path.write_text(original + TYPE_ERROR[lang], encoding="utf-8")
        root_scripts = json.loads((work / "package.json").read_text()).get("scripts", {}) if (work / "package.json").exists() else {}
        types_cmd = "npm run lint:types" if "lint:types" in root_scripts else "npm run lint:types --workspaces --if-present"  # monorepo roots only fan out
        lone = run("uv run ty check" if lang == "py" else types_cmd, work)
        check(case, "type check catches a type error", lone.returncode != 0, lone.stdout + lone.stderr)
        if lang == "js":
            whole = run("npm run lint", work)
            check(case, "npm run lint fails on a type error", whole.returncode != 0, whole.stdout + whole.stderr)
        run("git add -A", work)
        blocked = run("git commit -q -m 'chore: type error'", work)
        check(case, "gate blocks a type error", blocked.returncode != 0, blocked.stdout + blocked.stderr)
        if lang == "js":  # run-s -c must keep going after the first failure, show both, and still exit 1
            victim_path.write_text(original + bad + TYPE_ERROR[lang], encoding="utf-8")
            both = run("npm run lint", work)
            out = both.stdout + both.stderr
            check(case, "lint with two failures exits 1 and reports both",
                  both.returncode != 0 and "no-unused-vars" in out and "TS2322" in out, out)  # one error from gts, one from tsc
        victim_path.write_text(original, encoding="utf-8")
        run("git reset -q", work)

    if shutil.which("graphify"):
        tracked = run("git ls-files graphify-out", work).stdout.split()
        check(case, "graphify map is committed with the gate", bool(tracked), "no graphify-out files tracked")
    check(case, "AGENTS.md carries the graphify rules", "## graphify" in (work / "AGENTS.md").read_text(encoding="utf-8"))
    check(case, "CLAUDE.md imports AGENTS.md", "@AGENTS.md" in (work / "CLAUDE.md").read_text(encoding="utf-8"))

    again = json.loads(run(f"python3 {SKILL}/scripts/apply.py . --graphify", work).stdout)
    changed = [a["file"] for a in again["actions"] if a["action"] == "wrote"]
    check(case, "second apply writes nothing", not changed, ", ".join(changed))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=list(CASES))
    parser.add_argument("--extra-install", default="", help="extra npm dev packages, e.g. 'eslint@latest'")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--report", help="write results JSON here")
    args = parser.parse_args()
    for tool in ("node", "npm", "git", "uv"):
        if not shutil.which(tool):
            print(f"missing required tool: {tool}")
            return 2
    for case in args.only:
        print(f"\n== {case}", flush=True)
        work = Path(tempfile.mkdtemp(prefix=f"slopgate-{case}-"))
        shutil.copytree(FIXTURES / case, work, dirs_exist_ok=True)
        try:
            exercise(case, work, args.extra_install)
        finally:
            if args.keep:
                print(f"  kept {work}")
            else:
                shutil.rmtree(work, ignore_errors=True)
    failed = [r for r in RESULTS if not r[2]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    if args.report:
        Path(args.report).write_text(json.dumps([dict(zip(("case", "check", "ok", "detail"), r)) for r in RESULTS], indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
