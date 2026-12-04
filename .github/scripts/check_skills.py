#!/usr/bin/env python3
"""Check skill reference integrity: named references exist and none are orphaned from SKILL.md.

Frontmatter and spec compliance are checked by `skills-ref`; relative Markdown links are
checked by `lychee`. Pass skill folders as arguments to check only those skills, or pass no
arguments to check every skill under `skills/`. Exit 0 when clean; otherwise print one line
per problem and exit 1. Stdlib only.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_RE = re.compile(r"`(references/[\w./-]+\.md)`")
MD_NAME_RE = re.compile(r"[\w-]+\.md")


def check_skill(skill_dir: Path) -> list[str]:
    if not skill_dir.is_dir():
        return [f"{skill_dir}: skill directory does not exist"]
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"{skill_dir.name}: SKILL.md is missing"]
    problems = []
    for name in sorted(set(REFERENCE_RE.findall(skill_md.read_text(encoding="utf-8")))):
        if not (skill_dir / name).is_file():
            problems.append(f"{skill_md}: names {name} but the file does not exist")
    problems += _orphans(skill_dir, skill_md)
    return problems


def _orphans(skill_dir: Path, skill_md: Path) -> list[str]:
    """Reference files that SKILL.md doesn't reach, directly or through another reference."""
    refs = skill_dir / "references"
    names = {f.name for f in refs.glob("*.md")} if refs.is_dir() else set()
    reached: set[str] = set()
    queue = [skill_md]
    while queue:
        for name in names & set(MD_NAME_RE.findall(queue.pop().read_text(encoding="utf-8"))) - reached:
            reached.add(name)
            queue.append(refs / name)
    return [f"{skill_dir.name}/references/{name}: not reachable from SKILL.md" for name in sorted(names - reached)]


def check_all(root: Path = ROOT, skill_dirs: list[Path] | None = None) -> list[str]:
    if skill_dirs is None:
        skills = sorted(p for p in (root / "skills").iterdir() if p.is_dir() and not p.name.startswith("."))
        if not skills:
            return ["skills/: no skills found"]
    else:
        skills = skill_dirs
    return [problem for skill in skills for problem in check_skill(skill)]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    skill_dirs = [Path(arg).resolve() for arg in args] if args else None
    problems = check_all(skill_dirs=skill_dirs)
    for p in problems:
        print(p.replace(str(ROOT) + "/", ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
