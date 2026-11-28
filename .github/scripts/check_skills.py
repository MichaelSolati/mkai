#!/usr/bin/env python3
"""Check every skill's shape: SKILL.md frontmatter, and that relative links in its Markdown resolve.

Exit 0 when clean; otherwise print one line per problem and exit 1. Stdlib only.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAX_DESCRIPTION = 1024  # the skills CLI's limit
LINK_RE = re.compile(r"(?<!\!)\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
REFERENCE_RE = re.compile(r"`(references/[\w./-]+\.md)`")
MD_NAME_RE = re.compile(r"[\w-]+\.md")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE_RE = re.compile(r"(`+)[^`].*?\1")  # a link shown as an example, not followed


def frontmatter(text: str) -> dict[str, str] | None:
    """Top-level `key: value` pairs of a leading `---` block, or None when there is none.

    Handles plain and quoted scalars and `|` / `>` blocks. Lists and nested values are
    read as empty strings, which is enough for the keys checked here.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None
    fields: dict[str, str] = {}
    i = 1
    while i < end:
        m = re.match(r"([A-Za-z_][\w-]*):\s*(.*)$", lines[i])
        i += 1
        if not m:
            continue
        key, value = m.group(1), m.group(2).strip()
        if value in ("|", ">", "|-", ">-"):
            block = []
            while i < end and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            value = " ".join(b for b in block if b)
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        fields[key] = value
    return fields


def _links(path: Path) -> list[str]:
    targets, in_fence = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            targets += LINK_RE.findall(INLINE_CODE_RE.sub('', line))
    return targets


def check_skill(skill_dir: Path) -> list[str]:
    problems = []
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return [f"{skill_dir.name}: SKILL.md is missing"]
    fields = frontmatter(skill_md.read_text(encoding="utf-8"))
    if fields is None:
        problems.append(f"{skill_md}: no frontmatter block")
    else:
        if fields.get("name") != skill_dir.name:
            problems.append(f"{skill_md}: name {fields.get('name')!r} must equal the folder name {skill_dir.name!r}")
        description = fields.get("description", "")
        if not description:
            problems.append(f"{skill_md}: description is missing or empty")
        elif len(description) > MAX_DESCRIPTION:
            problems.append(f"{skill_md}: description is {len(description)} characters, the limit is {MAX_DESCRIPTION}")
    for md in sorted(skill_dir.rglob("*.md")):
        for target in _links(md):
            if re.match(r"([a-z][a-z0-9+.-]*:|#)", target, re.I):
                continue  # a URL scheme or an in-page anchor
            if not (md.parent / target.split("#", 1)[0]).exists():
                problems.append(f"{md}: link to {target!r} does not resolve")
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


def check_all(root: Path = ROOT) -> list[str]:
    skills = sorted(p for p in (root / "skills").iterdir() if p.is_dir() and not p.name.startswith("."))
    if not skills:
        return ["skills/: no skills found"]
    return [problem for skill in skills for problem in check_skill(skill)]


def main() -> int:
    problems = check_all()
    for p in problems:
        print(p.replace(str(ROOT) + "/", ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
