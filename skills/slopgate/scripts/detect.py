#!/usr/bin/env python3
"""Describe a repo's shape as JSON so the guardrails can be applied to the right places.

Usage: python3 detect.py [ROOT]

Reports whether ROOT is a single repo or a monorepo, which JS/TS and Python projects it holds,
which package managers it uses, and which guardrail files already exist. Stdlib only.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", "coverage",
             "graphify-out", ".mypy_cache", ".ruff_cache", ".tox", ".next"}
PY_MARKERS = ("pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "Pipfile")
MAX_DEPTH = 3
# Folders that usually hold generated, vendored or bundled code. Only a hint: the agent decides what to ignore.
IGNORE_HINTS = {"generated", "__generated__", "migrations", "vendor", "third_party", "storybook-static", "public",
                "out", ".angular", ".nuxt", ".output", ".svelte-kit", ".turbo", ".nx"}


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _walk(root: Path):
    """Yield project directories up to MAX_DEPTH, skipping vendored and generated folders."""
    stack = [(root, 0)]
    while stack:
        directory, depth = stack.pop()
        yield directory
        if depth >= MAX_DEPTH:
            continue
        try:
            children = sorted(p for p in directory.iterdir() if p.is_dir())
        except OSError:
            continue
        for child in children:
            if child.name not in SKIP_DIRS and not child.name.startswith("."):
                stack.append((child, depth + 1))


def _workspace_globs(root: Path) -> list[str]:
    ws = _load_json(root / "package.json").get("workspaces")
    if isinstance(ws, dict):
        ws = ws.get("packages")
    globs = [g for g in ws if isinstance(g, str)] if isinstance(ws, list) else []
    pnpm = root / "pnpm-workspace.yaml"
    if pnpm.exists():
        inside = False  # only the `packages:` list; other keys (onlyBuiltDependencies, catalog) also hold `- item` lines
        for line in pnpm.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            if line[0] not in " \t-":  # a top-level key; an unindented `- item` still belongs to the open list
                inside = line.startswith("packages:")
            elif inside and (m := re.match(r"\s*-\s*['\"]?([^'\"\s#]+)", line)):
                globs.append(m[1])
    return globs


def _js_project(root: Path, path: Path) -> dict:
    pkg = _load_json(path / "package.json")
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    ts = (path / "tsconfig.json").exists() or "typescript" in deps or any(
        p.suffix in (".ts", ".tsx") for p in (path / "src").glob("**/*") if "node_modules" not in p.parts
    )
    return {
        "path": path.relative_to(root).as_posix() or ".",
        "name": pkg.get("name", path.name),
        "typescript": bool(ts),
        "react": "react" in deps,
        "module_type": pkg.get("type", "commonjs"),
        "tsconfigs": sorted(p.name for p in path.glob("tsconfig*.json")),
    }


def _ignore_candidates(root: Path, dirs: list[Path]) -> list[str]:
    found = []
    for directory in dirs:
        try:
            found += [c.relative_to(root).as_posix() for c in sorted(directory.iterdir())
                      if c.is_dir() and c.name in IGNORE_HINTS]
        except OSError:
            continue
    return sorted(found)


def _package_manager(root: Path) -> str:
    declared = _load_json(root / "package.json").get("packageManager", "")
    for name in ("pnpm", "yarn", "bun", "npm"):
        if isinstance(declared, str) and declared.startswith(name):
            return name
    if (root / "pnpm-workspace.yaml").exists():  # npm ignores this file, so a pnpm workspace without a lockfile is still pnpm
        return "pnpm"
    for lock, name in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lock", "bun"),
                       ("bun.lockb", "bun"), ("package-lock.json", "npm")):
        if (root / lock).exists():
            return name
    return "npm"


def _python_manager(root: Path, project: Path) -> str:
    for base in (project, root):
        for lock, name in (("uv.lock", "uv"), ("poetry.lock", "poetry"), ("Pipfile.lock", "pipenv"),
                           ("pdm.lock", "pdm")):
            if (base / lock).exists():
                return name
    pyproject = project / "pyproject.toml"
    return "poetry" if pyproject.exists() and "[tool.poetry]" in pyproject.read_text(encoding="utf-8", errors="replace") else "uv"


def detect(root: Path) -> dict:
    root = root.resolve()
    globs = _workspace_globs(root)
    js_dirs: list[Path] = []
    if globs:
        skipped = {p for g in globs if g.startswith("!") for p in root.glob(g[1:])}
        for pattern in (g for g in globs if not g.startswith("!")):
            js_dirs += [p for p in sorted(root.glob(pattern)) if (p / "package.json").exists() and p not in skipped
                        and not set(p.relative_to(root).parts) & SKIP_DIRS]
        js_dirs = list(dict.fromkeys(js_dirs))  # overlapping globs, or both workspaces and pnpm-workspace.yaml
    elif (root / "package.json").exists():
        js_dirs = [root]
    dirs = list(_walk(root))
    py_dirs = [d for d in dirs if any((d / m).exists() for m in PY_MARKERS)]
    # Without workspaces, a nested package.json is a separate project that no root script can reach.
    unmanaged = sorted(d for d in dirs if d != root and (d / "package.json").exists()) if not globs else []

    js = [_js_project(root, d) for d in js_dirs]
    py = [{"path": d.relative_to(root).as_posix() or ".", "manager": _python_manager(root, d)} for d in py_dirs]
    roots = len(js) + len(py)
    monorepo = bool(globs) or roots > 1 or bool(unmanaged)
    notes = []
    if unmanaged:
        notes.append("A package.json sits in a subfolder but no workspaces are configured; "
                     "ask the user whether to add workspaces: " + ", ".join(
                         d.relative_to(root).as_posix() for d in unmanaged))
    exists = lambda name: (root / name).exists()  # noqa: E731
    return {
        "root": str(root),
        "shape": "monorepo" if monorepo else "single",
        "workspace_globs": globs,
        "javascript": {"package_manager": _package_manager(root), "projects": js} if js else None,
        "python": {"projects": py} if py else None,
        "existing": {
            "git": exists(".git"),
            "husky": exists(".husky"),
            "jscpd": exists(".jscpd.json"),
            "ruff": exists("ruff.toml") or exists(".ruff.toml"),
            "agents_md": exists("AGENTS.md"),
            "claude_md": exists("CLAUDE.md"),
            "legacy_eslintrc": any(exists(n) for n in (".eslintrc", ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.json")),
            "graphify": exists("graphify-out"),
        },
        "ignore_candidates": _ignore_candidates(root, dirs),
        "notes": notes,
    }


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    print(json.dumps(detect(target), indent=2))
