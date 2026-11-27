#!/usr/bin/env python3
"""Print the CI test matrix: one entry per skill, operating system, and Python version.

A skill is tested when it has `tests/run.sh`. An optional `tests/ci.json` overrides the
defaults: {"os": ["ubuntu-latest"], "python": ["3.13"]}. Stdlib only.

With $GITHUB_OUTPUT set, the matrix is appended there as `matrix=<json>`; it is always printed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OS = ["ubuntu-latest", "macos-latest", "windows-latest"]
DEFAULT_PYTHON = ["3.10", "3.14"]  # the floor the skills promise, and the newest


def _string_list(value: object, key: str, where: Path) -> list[str]:
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise SystemExit(f"{where}: '{key}' must be a non-empty list of strings")
    return value


def skill_settings(skill_dir: Path) -> tuple[list[str], list[str]]:
    config = skill_dir / "tests" / "ci.json"
    if not config.is_file():
        return DEFAULT_OS, DEFAULT_PYTHON
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except ValueError as e:
        raise SystemExit(f"{config}: not valid JSON ({e})")
    if not isinstance(data, dict) or set(data) - {"os", "python"}:
        raise SystemExit(f"{config}: expected an object with only 'os' and 'python'")
    return (
        _string_list(data["os"], "os", config) if "os" in data else DEFAULT_OS,
        _string_list(data["python"], "python", config) if "python" in data else DEFAULT_PYTHON,
    )


def build_matrix(root: Path = ROOT) -> dict[str, list[dict[str, str]]]:
    include = []
    for skill_dir in sorted((root / "skills").iterdir()):
        if not (skill_dir / "tests" / "run.sh").is_file():
            continue
        oses, pythons = skill_settings(skill_dir)
        include += [{"skill": skill_dir.name, "os": o, "python": p} for o in oses for p in pythons]
    return {"include": include}


def main() -> None:
    matrix = json.dumps(build_matrix(), separators=(",", ":"))
    print(matrix)
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"matrix={matrix}\n")


if __name__ == "__main__":
    sys.exit(main())
