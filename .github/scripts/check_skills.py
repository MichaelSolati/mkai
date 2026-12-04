#!/usr/bin/env python3
"""Check skill reference integrity and plugin marketplace sync.

Frontmatter and spec compliance are checked by `skills-ref`; relative Markdown links are
checked by `lychee`. Pass skill folders as arguments to check only those skills, or pass no
arguments to check every skill under `skills/<domain>/<skill>/`. `.claude-plugin/marketplace.json`
is always checked against the skills on disk. Exit 0 when clean; otherwise print one line
per problem and exit 1. Stdlib only.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_RE = re.compile(r"`(references/[\w./-]+\.md)`")
MD_NAME_RE = re.compile(r"[\w-]+\.md")
MARKETPLACE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
PLUGIN_PREFIX = "michaelsolati-"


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


def _domain_dirs(root: Path) -> list[Path]:
    skills_root = root / "skills"
    if not skills_root.is_dir():
        return []
    return sorted(p for p in skills_root.iterdir() if p.is_dir() and not p.name.startswith("."))


def _skill_subdirs(domain_dir: Path) -> list[Path]:
    return sorted(p for p in domain_dir.iterdir() if p.is_dir() and not p.name.startswith("."))


def check_layout(root: Path = ROOT) -> tuple[list[Path], list[str]]:
    domains = _domain_dirs(root)
    if not domains:
        return [], ["skills/: no skills found"]

    skill_dirs: list[Path] = []
    problems: list[str] = []
    seen_names: dict[str, str] = {}
    for domain in domains:
        if (domain / "SKILL.md").is_file():
            problems.append(f"skills/{domain.name}: skill must live under a domain folder (skills/<domain>/<skill>)")
            continue
        skills = _skill_subdirs(domain)
        if not skills:
            problems.append(f"skills/{domain.name}: no skills found")
            continue
        for skill in skills:
            rel = f"skills/{domain.name}/{skill.name}"
            if skill.name in seen_names:
                problems.append(f"{rel}: duplicate skill name (already defined at {seen_names[skill.name]})")
            else:
                seen_names[skill.name] = rel
            skill_dirs.append(skill)
    return skill_dirs, problems


def check_all(root: Path = ROOT, skill_dirs: list[Path] | None = None) -> list[str]:
    if skill_dirs is not None:
        return [problem for skill in skill_dirs for problem in check_skill(skill)]

    discovered, problems = check_layout(root)
    for skill in discovered:
        problems += check_skill(skill)
    return problems


def check_marketplace(root: Path = ROOT) -> list[str]:
    manifest_path = root / ".claude-plugin" / "marketplace.json"
    label = ".claude-plugin/marketplace.json"
    if not manifest_path.is_file():
        return [f"{label}: file is missing"]
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as e:
        return [f"{label}: not valid JSON ({e})"]
    if not isinstance(data, dict):
        return [f"{label}: expected a JSON object"]

    problems: list[str] = []
    name = data.get("name")
    if not isinstance(name, str) or not MARKETPLACE_NAME_RE.match(name) or ".." in name:
        problems.append(f"{label}: 'name' must be a valid marketplace identifier")
    owner = data.get("owner")
    if not isinstance(owner, dict) or not isinstance(owner.get("name"), str) or not owner["name"].strip():
        problems.append(f"{label}: 'owner.name' must be a non-empty string")
    plugins = data.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        return problems + [f"{label}: 'plugins' must be a non-empty list"]

    disk: dict[str, set[str]] = {}
    for domain in _domain_dirs(root):
        if (domain / "SKILL.md").is_file():
            continue
        disk[domain.name] = {s.name for s in _skill_subdirs(domain)}

    seen_domains: set[str] = set()
    for i, plugin in enumerate(plugins):
        prefix = f"{label} plugins[{i}]"
        if not isinstance(plugin, dict):
            problems.append(f"{prefix}: expected an object")
            continue
        source = plugin.get("source")
        if not isinstance(source, str) or not source.startswith("./skills/"):
            problems.append(f"{prefix}: 'source' must start with './skills/'")
            continue
        domain = source[len("./skills/"):]
        if not domain or "/" in domain or domain.startswith("."):
            problems.append(f"{prefix}: 'source' must point to './skills/<domain>' (got {source!r})")
            continue
        if domain in seen_domains:
            problems.append(f"{prefix}: duplicate plugin entry for domain '{domain}'")
            continue
        seen_domains.add(domain)

        expected_name = f"{PLUGIN_PREFIX}{domain}"
        if plugin.get("name") != expected_name:
            problems.append(f"{prefix}: 'name' must be '{expected_name}' (got {plugin.get('name')!r})")
        if plugin.get("strict") is not False:
            problems.append(f"{prefix}: 'strict' must be false")

        raw_skills = plugin.get("skills")
        if not isinstance(raw_skills, list) or not raw_skills:
            problems.append(f"{prefix}: 'skills' must be a non-empty list")
            continue

        listed: set[str] = set()
        for entry in raw_skills:
            if not isinstance(entry, str) or not entry.startswith("./"):
                problems.append(f"{prefix}: skill path {entry!r} must start with './'")
                continue
            skill_name = entry[len("./"):]
            if not skill_name or "/" in skill_name or skill_name.startswith("."):
                problems.append(f"{prefix}: skill path {entry!r} must be './<skill>'")
                continue
            if skill_name in listed:
                problems.append(f"{prefix}: duplicate skill entry '{entry}'")
            listed.add(skill_name)

        if domain not in disk:
            problems.append(f"{prefix}: source '{source}' does not exist on disk")
            continue
        for missing in sorted(disk[domain] - listed):
            problems.append(f"{label}: skills/{domain}/{missing} is not listed under '{expected_name}'")
        for stale in sorted(listed - disk[domain]):
            problems.append(f"{label}: '{expected_name}' lists './{stale}' but skills/{domain}/{stale} does not exist")

    for domain in sorted(set(disk) - seen_domains):
        problems.append(f"{label}: domain 'skills/{domain}' has no plugin entry")

    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    skill_dirs = [Path(arg).resolve() for arg in args] if args else None
    problems = check_all(ROOT, skill_dirs=skill_dirs)
    if skill_dirs is not None:
        _, layout_problems = check_layout(ROOT)
        problems = layout_problems + problems
    problems += check_marketplace(ROOT)
    for p in problems:
        print(p.replace(str(ROOT) + "/", ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
