#!/usr/bin/env python3
"""Discover which skills to check and test, and build the CI test matrix.

Skills live under `skills/<domain>/<skill>/`. Every non-hidden skill folder is
checked; any skill with `tests/run.sh` is also added to the test matrix. By
default a skill tests on Ubuntu; an optional `tests/ci.json` overrides the
operating systems, e.g. {"os": ["ubuntu-latest", "macos-latest", "windows-latest"]}.
Stdlib only.

When `--changed-files` is passed (a JSON array of paths, e.g. from `dorny/paths-filter`),
only skills touched by those paths are included. Omit it to include every skill.

With $GITHUB_OUTPUT set, `skills`, `has-skills`, `matrix`, and `has-tests` are appended
there; the matrix JSON is always printed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OS = ["ubuntu-latest"]


def skill_oses(skill_dir: Path) -> list[str]:
    config = skill_dir / "tests" / "ci.json"
    if not config.is_file():
        return DEFAULT_OS
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except ValueError as e:
        raise SystemExit(f"{config}: not valid JSON ({e})")
    if not isinstance(data, dict) or set(data) - {"os"}:
        raise SystemExit(f"{config}: expected an object with only 'os'")
    oses = data.get("os", DEFAULT_OS)
    if not isinstance(oses, list) or not oses or not all(isinstance(o, str) and o for o in oses):
        raise SystemExit(f"{config}: 'os' must be a non-empty list of strings")
    return oses


def affected_skills(changed_files: list[str] | None) -> set[tuple[str, str]] | None:
    """Return (domain, skill) pairs touched by `changed_files`, or None for all skills."""
    if changed_files is None:
        return None
    skills: set[tuple[str, str]] = set()
    for raw in changed_files:
        parts = PurePosixPath(raw.replace("\\", "/")).parts
        if len(parts) >= 3 and parts[0] == "skills":
            skills.add((parts[1], parts[2]))
    return skills


def selected_skill_dirs(root: Path | None = None, changed_files: list[str] | None = None) -> list[Path]:
    """Return existing non-hidden skill folders selected by `changed_files` (or all if None)."""
    root = ROOT if root is None else root
    skills_root = root / "skills"
    if not skills_root.is_dir():
        return []
    selected = affected_skills(changed_files)
    dirs = []
    for domain_dir in sorted(skills_root.iterdir()):
        if not domain_dir.is_dir() or domain_dir.name.startswith("."):
            continue
        for skill_dir in sorted(domain_dir.iterdir()):
            if not skill_dir.is_dir() or skill_dir.name.startswith("."):
                continue
            if selected is not None and (domain_dir.name, skill_dir.name) not in selected:
                continue
            dirs.append(skill_dir)
    return dirs


def build_matrix(root: Path | None = None, changed_files: list[str] | None = None) -> dict[str, list[dict[str, str]]]:
    root = ROOT if root is None else root
    include = []
    for skill_dir in selected_skill_dirs(root, changed_files):
        if not (skill_dir / "tests" / "run.sh").is_file():
            continue
        rel_path = skill_dir.relative_to(root).as_posix()
        include += [{"skill": skill_dir.name, "path": rel_path, "os": o} for o in skill_oses(skill_dir)]
    return {"include": include}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Discover affected skills and build the CI test matrix.")
    parser.add_argument(
        "--changed-files",
        help="JSON array of changed file paths; omit to include every skill.",
    )
    args = parser.parse_args(argv)

    changed: list[str] | None = None
    if args.changed_files is not None:
        try:
            parsed = json.loads(args.changed_files or "[]")
        except ValueError as e:
            raise SystemExit(f"--changed-files: not valid JSON ({e})")
        if not isinstance(parsed, list) or not all(isinstance(p, str) for p in parsed):
            raise SystemExit("--changed-files: expected a JSON array of strings")
        changed = parsed

    skill_dirs = selected_skill_dirs(changed_files=changed)
    skill_paths = " ".join(d.relative_to(ROOT).as_posix() for d in skill_dirs)
    result = build_matrix(changed_files=changed)
    matrix = json.dumps(result, separators=(",", ":"))
    has_skills = "true" if skill_dirs else "false"
    has_tests = "true" if result["include"] else "false"
    print(matrix)
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"skills={skill_paths}\n")
            f.write(f"has-skills={has_skills}\n")
            f.write(f"matrix={matrix}\n")
            f.write(f"has-tests={has_tests}\n")


if __name__ == "__main__":
    sys.exit(main())
