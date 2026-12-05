#!/usr/bin/env python3
"""Write the slopgate config files into a repo and print what is left to install and run.

Usage: python3 apply.py [ROOT] [--dry-run] [--force] [--coverage-threshold N] [--graphify | --no-graphify] [--ignore PATH]...

Files that already exist are never overwritten without --force; they are reported instead so the
caller can show a diff. Nothing is installed: the printed `next_steps` hold the commands, which
pull the latest package versions at the moment they run. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import posixpath
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from detect import detect  # noqa: E402

ASSETS = Path(__file__).resolve().parents[1] / "assets"

# jscpd stays on major 5 so a new major can't change results, and a missing Node says so instead of a bare "npx: not found".
JSCPD_STEP = ('command -v npx >/dev/null 2>&1 || { echo "slopgate - the duplication check needs Node.js (npx)" >&2; exit 1; }; '
              "npx --yes jscpd@5 .")
# Skips quietly when graphify is not installed, so a missing tool never blocks a commit.
GRAPHIFY_STEP = "command -v graphify >/dev/null 2>&1 && graphify update . && git add graphify-out || true"
# `gts lint` and `gts fix` only look at ts, tsx, js and jsx by default, so .mjs, .cjs, .mts and .cts sources would go unlinted.
LINT_GLOB = '"**/*.{ts,tsx,js,jsx,mjs,cjs,mts,cts}"'
# ESLint loads these before eslint.config.cjs, so ours would be silently ignored next to one of them.
OTHER_FLAT_CONFIGS = ("eslint.config.js", "eslint.config.mjs")
VITEST_CONFIGS = ("vitest.config.ts", "vitest.config.mts", "vitest.config.cts", "vitest.config.js", "vitest.config.cjs")
TS_SPEC = '"typescript@>=5 <6.1"'
INSTALL = {"npm": "npm install -D", "pnpm": "pnpm add -D -w"}  # the JavaScript managers slopgate generates commands for


def read_text(path: Path) -> tuple[str, str]:
    """The file's text with `\\n` endings, and the ending it used, so a CRLF file can be written back as CRLF."""
    raw = path.read_bytes().decode("utf-8") if path.exists() else ""
    return raw.replace("\r\n", "\n"), "\r\n" if "\r\n" in raw else "\n"


def write_text(path: Path, text: str, eol: str) -> None:
    path.write_bytes(text.replace("\n", eol).encode("utf-8"))


def normalize_ignore(path: str) -> str:
    """`./src/gen/`, `src\\gen` and `src/gen/**` all mean `src/gen`. Quotes would break the JSON, JS and TOML it is written into."""
    path = path.strip()
    if re.search(r"""['"]""", path):
        raise ValueError(f"--ignore {path!r}: quotes are not supported in paths")
    folder = re.sub(r"(/\*+)+$", "", posixpath.normpath(path.replace("\\", "/")))
    if re.search(r"[*?\[{]", folder):
        raise ValueError(f"--ignore {path!r}: give a folder, not a glob")
    if posixpath.isabs(folder) or ".." in folder.split("/"):
        raise ValueError(f"--ignore {path!r}: use a path inside the repo, relative to its root")
    return folder.strip("/")


def project_list(names: list[str]) -> str:
    """The `parserOptions.project` array, wrapped the way Prettier will keep it (the config is linted too)."""
    one = "[" + ", ".join(f"'{n}'" for n in names) + "]"
    if len(f"        project: {one},") <= 80:
        return one
    return "[\n" + "".join(f"          '{n}',\n" for n in names) + "        ]"


def project_ignores(ignores: list[str], project: str) -> list[str]:
    """Repo-relative ignore paths that sit inside `project`, made relative to it."""
    return [i if project == "." else i[len(project) + 1:] for i in ignores
            if project == "." or i.startswith(project + "/")]


def eslint_ignores(rel: list[str]) -> str:
    """The `__IGNORES__` entry: the default folders plus `rel`, laid out the way Prettier will keep it, since lint also checks the config."""
    items = ["'build/'", "'dist/'", "'coverage/'", "'**/node_modules/'"] + [f"'{r}/'" for r in rel]
    one = f"  {{ignores: [{', '.join(items)}]}},"
    if len(one) + 1 <= 81:
        return one
    return "  {\n    ignores: [\n" + "".join(f"      {i},\n" for i in items) + "    ],\n  },"


def run_all(kind: str) -> str:
    """Run every `<kind>:*` script in order. -c keeps going after a failure, reports them all, and still exits 1."""
    return f'run-s -c "{kind}:*"'


def workspace_all(pm: str, script: str) -> str:
    return {
        "npm": f"npm run {script} --workspaces --if-present",
        "pnpm": f"pnpm -r --if-present run {script}",
    }[pm]


class Applier:
    def __init__(self, root: Path, dry_run: bool, force: bool):
        self.root, self.dry_run, self.force = root, dry_run, force
        self.actions: list[dict] = []
        self.pending: dict[str, str] = {}  # blocks added this run, so a dry run sees what an earlier block would have written

    def write(self, rel: str, content: str, executable: bool = False) -> None:
        path = self.root / rel
        if path.exists():
            same = path.read_text(encoding="utf-8") == content
            if same or not self.force:
                self.actions.append({"file": rel, "action": "unchanged" if same else "skipped-exists"})
                return
        self.actions.append({"file": rel, "action": "wrote"})
        if self.dry_run:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        if executable:
            path.chmod(0o755)

    def ensure_gitignore(self, lines: list[str]) -> None:
        path = self.root / ".gitignore"
        text, eol = read_text(path)
        current = text.splitlines()
        have = {line.strip().rstrip("/") for line in current}
        missing = [line for line in lines if line.rstrip("/") not in have]
        self.actions.append({"file": ".gitignore", "action": "added-lines" if missing else "unchanged", "added": missing})
        if missing and not self.dry_run:
            write_text(path, "\n".join(current + missing) + "\n", eol)

    def ensure_block(self, rel: str, marker: str, block: str, line_only: bool = False) -> None:
        """Create `rel`, or append `block` when the `marker` pattern is not in it yet. Never rewrites existing text."""
        path = self.root / rel
        text, eol = read_text(path)
        current = self.pending.get(rel, text if path.exists() else None)
        if current is not None and re.search(marker, current, re.I | re.M):
            self.actions.append({"file": rel, "action": "unchanged"})
            return
        self.actions.append({"file": rel, "action": "wrote" if current is None else "appended"})
        self.pending[rel] = block if current is None else current.rstrip("\n") + ("\n" if line_only else "\n\n") + block
        if not self.dry_run:
            write_text(path, self.pending[rel], eol)

    def merge_scripts(self, rel_dir: str, scripts: dict[str, str]) -> None:
        rel = f"{rel_dir}/package.json" if rel_dir != "." else "package.json"
        path = self.root / rel
        text, eol = read_text(path)
        pkg = json.loads(text) if text else {"name": self.root.name, "private": True}
        indent = (re.match(r"\{\n([ \t]+)", text) or [None, 2])[1]  # keep the file's own indentation
        existing = pkg.setdefault("scripts", {})
        added, kept = [], []
        for name, cmd in scripts.items():
            if name not in existing or (self.force and existing[name] != cmd):
                existing[name] = cmd
                added.append(name)
            elif existing[name] != cmd:
                kept.append(name)
        self.actions.append({"file": rel, "action": "merged-scripts", "added": added, "kept_existing_differs": kept})
        if added and not self.dry_run:  # an untouched package.json keeps its own formatting
            write_text(path, json.dumps(pkg, indent=indent, ensure_ascii=False) + "\n", eol)


def asset(name: str, **fill: str) -> str:
    text = (ASSETS / name).read_text(encoding="utf-8")
    for key, value in fill.items():
        text = text.replace(f"__{key}__", value)
    return text


def project_scripts(ts: bool, tsconfigs: list[str]) -> dict[str, str]:
    scripts = {"lint:gts": f"gts lint {LINT_GLOB}"}  # cheapest first: `lint` runs the lint:* scripts in this order
    if ts and "tsconfig.app.json" in tsconfigs:  # Vite-style solution tsconfig: `tsc` alone would check nothing
        scripts["lint:types"] = " && ".join(f"tsc --noEmit -p {t}" for t in tsconfigs if t != "tsconfig.json")
    elif ts:
        scripts["lint:types"] = "tsc --noEmit"
    scripts.update({
        "lint": run_all("lint"),
        "fix": f"gts fix {LINT_GLOB}",
        "test": "vitest run --passWithNoTests",
        "coverage": "vitest run --coverage",
    })
    return scripts


def py_cmd(project: dict, tail: str) -> str:
    path, manager = project["path"], project["manager"]
    if manager == "uv":
        return f"uv run --directory {path} {tail}" if path != "." else f"uv run {tail}"
    return f"poetry -C {path} run {tail}"  # the only other Python manager slopgate supports


def py_all(py: dict, tail: str) -> str:
    """Run `tail` once per Python project. ruff goes through the project's manager so it need not be on PATH."""
    return " && ".join(py_cmd(q, tail) for q in py["projects"])


def py_lint(py: dict) -> str:
    return py_all(py, "ruff check .") + " && " + py_all(py, "ruff format --check .")


def py_fix(py: dict) -> str:
    return py_all(py, "ruff check --fix .") + " && " + py_all(py, "ruff format .")


def py_coverage(py: dict, threshold: int) -> str:
    return py_all(py, f"pytest --cov --cov-fail-under={threshold}")


def precommit(project: dict) -> str:
    """Run pre-commit through the project's manager. uv uses --project so the cwd stays at the repo root, where the config is."""
    if project["manager"] == "uv":
        return "uv run" + (f" --project {project['path']}" if project["path"] != "." else "") + " pre-commit"
    return f"poetry -C {project['path']} run pre-commit"


def commands_block(projects: list, py: dict | None, pm: str) -> str:
    """The AGENTS.md section that tells an agent how to run the checks for this kind of repo."""
    if projects:
        return asset("setups/commands-mixed.md" if py else "setups/commands-node.md", PM=pm)
    pre = precommit(py["projects"][0])
    return asset("setups/commands-python.md", PRECOMMIT=pre, FIX=py_fix(py), TEST=py_all(py, "pytest"))


@dataclass
class Plan:
    """What one `apply` run works from: the detected repo, the options and the lists it appends to."""
    root: Path
    info: dict
    ap: Applier
    projects: list  # JavaScript and TypeScript projects slopgate configures
    py: dict | None  # Python projects slopgate configures
    pm: str
    ignores: list[str]
    threshold: int
    graphify: bool
    notes: list[str]

    @property
    def direct(self) -> bool:
        """One JavaScript project at the repo root, so its scripts sit in the root package.json."""
        return bool(self.projects) and not self.info["workspace_globs"] and self.projects[0]["path"] == "."

    def skip_existing(self, rel: str, note: str) -> None:
        self.ap.actions.append({"file": rel, "action": "skipped-exists"})
        self.notes.append(note)


def supported(info: dict, notes: list[str]) -> tuple[dict | None, dict | None]:
    """The JavaScript and Python parts slopgate can generate commands for; the rest is left to the user, with a note."""
    js, py = info["javascript"], info["python"]
    if js and js["package_manager"] not in INSTALL:
        notes.append(f"Uses {js['package_manager']}. slopgate generates commands for npm and pnpm, so no JavaScript project was "
                     "configured; add the same scripts and hook by hand (see references/setups/node.md).")
        js = None
    if py:
        for q in py["projects"]:
            if q["manager"] not in ("uv", "poetry"):
                notes.append(f"{q['path']}: uses {q['manager']}. slopgate generates commands for uv and poetry, so this project was "
                             "skipped; add ruff, pytest and ty with it by hand (see references/setups/python.md).")
        kept = [q for q in py["projects"] if q["manager"] in ("uv", "poetry")]
        py = {"projects": kept} if kept else None
    return js, py


def write_shared(plan: Plan) -> None:
    """Files that sit at the repo root or beside each Python project, whatever the language mix."""
    ap, py, ignores = plan.ap, plan.py, plan.ignores
    ap.write(".jscpd.json", asset("shared/jscpd.json", IGNORES="".join(f',\n    "{i}/**"' for i in ignores)))
    if py:
        exclude = "\nextend-exclude = [" + ", ".join(f'"{i}"' for i in ignores) + "]" if ignores else ""
        if (plan.root / ".ruff.toml").exists():  # ruff reads .ruff.toml before ruff.toml, so ours would be ignored
            plan.skip_existing(".ruff.toml", ".ruff.toml exists and ruff loads it before ruff.toml, so no ruff.toml was written. "
                               "Merge the rule sets from assets/python/ruff.toml into it by hand.")
        else:
            ap.write("ruff.toml", asset("python/ruff.toml", IGNORES=exclude))
        for q in py["projects"]:  # coverage reads this from the directory pytest runs in
            base = "" if q["path"] == "." else q["path"] + "/"
            ap.write(f"{base}.coveragerc", asset("python/coveragerc", IGNORES="".join(f"\n    */{i}/*" for i in project_ignores(ignores, q["path"]))))

    # tsc writes build/tsconfig.tsbuildinfo even with --noEmit, and the tools leave caches behind
    gitignore = ["node_modules/", "coverage/"] if plan.projects else []
    if any(p["typescript"] for p in plan.projects):
        gitignore += ["build/", "dist/"]
    if py:
        gitignore += [".venv/", "__pycache__/", ".pytest_cache/", ".ruff_cache/", ".coverage"]
    ap.ensure_gitignore(gitignore)


def eslint_config(p: dict, mine: list[str]) -> str:
    if p["typescript"] and p["react"]:
        tsconfigs = p["tsconfigs"]
        names = [t for t in tsconfigs if t != "tsconfig.json"] if "tsconfig.app.json" in tsconfigs else ["tsconfig.json"]
        text = asset("typescript/eslint.config.react.cjs", PROJECT=project_list([f"./{n}" for n in names]))
    elif p["typescript"]:
        text = asset("typescript/eslint.config.cjs")
    else:
        text = asset("javascript/eslint.config.cjs")
    return text.replace("__IGNORES__", eslint_ignores(mine), 1)


def write_js_project(plan: Plan, p: dict) -> None:
    ap, root = plan.ap, plan.root
    base = "" if p["path"] == "." else p["path"] + "/"
    mine = project_ignores(plan.ignores, p["path"])
    other = next((n for n in OTHER_FLAT_CONFIGS if (root / base / n).exists()), None)
    if other:  # never write a config that ESLint will not load
        plan.skip_existing(f"{base}{other}", f"{base}{other} exists and ESLint loads it before eslint.config.cjs, so no eslint.config.cjs was written. "
                           "Merge gts, simple-import-sort and (for React) the react plugins into it by hand; see references/typescript.md.")
    else:
        ap.write(f"{base}eslint.config.cjs", eslint_config(p, mine))
    ap.write(f"{base}.prettierrc.cjs", asset("shared/prettierrc.cjs"))

    vitest = asset("shared/vitest.config.mjs", THRESHOLD=str(plan.threshold), IGNORES="".join(f"\n        '{m}/**'," for m in mine))
    other_vitest = next((n for n in VITEST_CONFIGS if (root / base / n).exists()), None)
    if other_vitest:  # vitest loads one config, so ours would shadow the repo's, or be shadowed by it
        plan.skip_existing(f"{base}{other_vitest}", f"{base}{other_vitest} exists, so no vitest.config.mjs was written. Add the coverage thresholds and "
                           "test-file excludes from assets/shared/vitest.config.mjs to it by hand.")
    else:
        ap.write(f"{base}vitest.config.mjs", vitest)
        if any((root / base / f"vite.config.{e}").exists() for e in ("ts", "mts", "cts", "js", "mjs", "cjs")):
            plan.notes.append(f"{base}vite.config.* exists, but vitest stops reading it once vitest.config.mjs exists. "
                              "Move its plugins, aliases and test environment into vitest.config.mjs.")

    if p["typescript"] and not p["tsconfigs"]:
        tsconfig = json.loads(asset("typescript/tsconfig.json"))
        if p["react"]:  # gts sets neither `jsx` nor the DOM lib, so .tsx and `document` would not compile
            tsconfig["compilerOptions"].update(jsx="react-jsx", lib=["ES2023", "DOM", "DOM.Iterable"])
            tsconfig["include"].append("test/**/*.tsx")
        if mine:
            tsconfig["exclude"] = mine
        ap.write(f"{base}tsconfig.json", json.dumps(tsconfig, indent=2) + "\n")
    elif p["typescript"] and mine:  # tsc does not read our ignore lists, and the existing tsconfig is the repo's
        plan.notes.append(f"{base}tsconfig*.json is not edited: add {', '.join(mine)} to its `exclude` so tsc skips the ignored paths.")
    if not plan.direct:
        ap.merge_scripts(p["path"], project_scripts(p["typescript"], p["tsconfigs"]))


def root_scripts(plan: Plan) -> dict[str, str]:
    projects, py, pm, direct = plan.projects, plan.py, plan.pm, plan.direct
    scripts: dict[str, str] = {"dupes": "jscpd ."}
    if direct:
        scripts.update(project_scripts(projects[0]["typescript"], projects[0]["tsconfigs"]))
    elif projects:
        for kind in ("lint", "fix", "test", "coverage"):
            scripts[f"{kind}:js"] = workspace_all(pm, kind)
    if py:
        scripts["lint:py"] = py_lint(py)
        scripts["fix:py"] = py_fix(py)
        scripts["lint:py-types"] = py_all(py, "ty check")  # `lint:*` matches one segment, so not lint:types:py
        scripts["test:py"] = py_all(py, "pytest")
        scripts["coverage:py"] = py_coverage(py, plan.threshold)
    if not direct:
        for kind in ("lint", "fix", "test", "coverage"):
            if any(k.startswith(f"{kind}:") for k in scripts):
                scripts[kind] = run_all(kind)
    elif py:
        for kind in ("fix", "test", "coverage"):  # direct JS scripts are unprefixed; rename them so the py half can sit beside
            scripts[f"{kind}:js"] = scripts.pop(kind)
            scripts[kind] = run_all(kind)
        # `lint` stays `run-s -c "lint:*"`, which already picks up lint:py and lint:py-types beside the gts scripts.
    return scripts


def hook(hook_id: str, entry: str, name: str | None = None) -> str:
    return (f"      - id: {hook_id}\n        name: {name or hook_id}\n        entry: sh -c '{entry}'\n"
            "        language: system\n        pass_filenames: false\n        always_run: true")


def write_gate(plan: Plan, scripts: dict[str, str]) -> None:
    """Husky when there is JavaScript to run it, otherwise the pre-commit framework."""
    ap, py = plan.ap, plan.py
    if plan.projects:
        scripts["prepare"] = "husky"
        gate = ["lint", "dupes", "coverage"]  # lint includes types; coverage runs the tests, so they are not a separate step
        lines = [f"{plan.pm} run {step}" for step in gate]
        if plan.graphify:
            lines.append(GRAPHIFY_STEP)
        ap.write(".husky/pre-commit", "\n".join(lines) + "\n", executable=True)
        ap.merge_scripts(".", scripts)
        return
    hooks = [hook("lint", py_lint(py)), hook("lint-types", py_all(py, "ty check")),
             hook("dupes", JSCPD_STEP), hook("coverage", py_coverage(py, plan.threshold))]
    if plan.graphify:
        hooks.append(hook("graphify", GRAPHIFY_STEP, name="graphify update"))
    ap.write(".pre-commit-config.yaml", asset("python/pre-commit-config.yaml", HOOKS="\n".join(hooks)))
    plan.notes.append("No JavaScript project is configured, so the gate uses the pre-commit framework, installed as a dev dependency and activated with `pre-commit install`. jscpd runs through npx and needs Node.")


def write_agent_files(plan: Plan) -> None:
    """AGENTS.md carries the rules for any agent; CLAUDE.md just imports it for Claude Code."""
    ap, root, py = plan.ap, plan.root, plan.py
    py_ignores = [i for i in plan.ignores if any(q["path"] == "." or i.startswith(q["path"] + "/") for q in py["projects"])] if py else []
    if py_ignores:
        plan.notes.append(f"ty does not read --ignore: add {', '.join(py_ignores)} to `[tool.ty]` exclude if generated code fails the type check.")
    ap.ensure_block("AGENTS.md", "<!-- slopgate:commands -->", commands_block(plan.projects, py, plan.pm))
    if plan.graphify:
        ap.ensure_block("AGENTS.md", "## graphify", asset("shared/agents-md-graphify.md"))
    if (root / "CLAUDE.md").resolve() == (root / "AGENTS.md").resolve():  # CLAUDE.md is a symlink to AGENTS.md: importing itself would loop
        ap.actions.append({"file": "CLAUDE.md", "action": "unchanged"})
    else:
        ap.ensure_block("CLAUDE.md", r"^@(\./)?agents\.md\s*$", "@AGENTS.md\n", line_only=True)  # any spelling counts


def next_steps(plan: Plan) -> list[str]:
    projects, py, pm = plan.projects, plan.py, plan.pm
    steps: list[str] = []
    if not plan.info["existing"]["git"]:
        steps.append("git init  # husky and pre-commit both need a git repo")
    if projects:
        pkgs = ["gts", "eslint-plugin-simple-import-sort", "vitest", "@vitest/coverage-v8", "npm-run-all2", "jscpd@5", "husky"]
        if any(p["typescript"] for p in projects):
            pkgs += [TS_SPEC, "@types/node"]
        if any(not p["typescript"] for p in projects):
            pkgs.append("globals")
        if any(p["react"] and p["typescript"] for p in projects):  # the plain JS template has no react rules
            pkgs += ["eslint-plugin-react", "eslint-plugin-react-hooks"]
        steps.append(f"{INSTALL[pm]} {' '.join(pkgs)}")
        steps.append(f"{pm} run prepare  # installing a package by name does not run `prepare`, so husky is not hooked up yet")
    if py:
        for q in py["projects"]:
            tools = "pytest pytest-cov ruff ty" + ("" if projects else " pre-commit")
            steps.append(f"uv add --directory {q['path']} --dev {tools}" if q["manager"] == "uv"
                         else f"poetry -C {q['path']} add --group dev {tools}")
        if not projects:
            steps.append(precommit(py["projects"][0]) + " install")
    if plan.graphify:
        steps.append("graphify update .  # builds the first graph")
    steps.append("Run lint, test, coverage and dupes, then compare coverage with the target (see references/gate.md).")
    return steps


def apply(root: Path, dry_run: bool, force: bool, threshold: int, graphify: bool | None = None, ignore: list[str] | None = None) -> dict:
    """`graphify=None` turns graphify on only when it is already installed; True and False force it."""
    info = detect(root)
    root = Path(info["root"])
    notes = list(info["notes"])
    installed = shutil.which("graphify") is not None
    if graphify is None:
        graphify = installed
        if not installed:
            notes.append("graphify is not installed, so it was left out. To add it, install it yourself "
                         "(`uv tool install graphifyy` or `pipx install graphifyy`), then run apply.py again.")
    elif not installed:
        notes.append("graphify is not installed. The hook skips it until you install it yourself "
                     "(`uv tool install graphifyy` or `pipx install graphifyy`). Do not install it on the user's behalf.")
    js, py = supported(info, notes)
    if not js and not py:
        return {"shape": info["shape"], "actions": [], "next_steps": [],
                "notes": notes + ["No JavaScript or Python project found, so nothing was written."]}
    plan = Plan(root, info, Applier(root, dry_run, force), js["projects"] if js else [], py, js["package_manager"] if js else "npm",
                sorted({n for n in map(normalize_ignore, ignore or []) if n not in ("", ".")}), threshold, graphify, notes)
    if info["existing"]["legacy_eslintrc"]:
        notes.append("Legacy .eslintrc* found. gts 7 uses flat config (eslint.config.cjs); delete the old file after migrating.")
    write_shared(plan)
    for p in plan.projects:
        write_js_project(plan, p)
    write_gate(plan, root_scripts(plan))
    write_agent_files(plan)
    return {"shape": info["shape"], "actions": plan.ap.actions, "next_steps": next_steps(plan), "notes": notes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--coverage-threshold", type=int, default=90, choices=range(101), metavar="0-100")
    parser.add_argument("--ignore", action="append", default=[], metavar="PATH",
                        help="repo-relative folder of generated or vendored code to skip in every tool; repeatable")
    parser.add_argument("--graphify", action=argparse.BooleanOptionalAction, default=None,
                        help="force graphify on or off; by default it is on only when graphify is installed (apply.py never installs it)")
    args = parser.parse_args()
    try:
        print(json.dumps(apply(Path(args.root), args.dry_run, args.force, args.coverage_threshold, args.graphify, args.ignore), indent=2))
    except ValueError as e:  # a bad --ignore
        parser.error(str(e))
