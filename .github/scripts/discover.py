#!/usr/bin/env python3
"""Print the CI test matrix: one entry per skill and operating system.

A skill is tested when it has `tests/run.sh`. By default it runs on Ubuntu; an optional
`tests/ci.json` overrides the operating systems, e.g.
{"os": ["ubuntu-latest", "macos-latest", "windows-latest"]}. The Python version is not part
of the matrix: the workflow sets it once. Stdlib only.

With $GITHUB_OUTPUT set, the matrix is appended there as `matrix=<json>`; it is always printed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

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


def build_matrix(root: Path = ROOT) -> dict[str, list[dict[str, str]]]:
    include = []
    for skill_dir in sorted((root / "skills").iterdir()):
        if not (skill_dir / "tests" / "run.sh").is_file():
            continue
        include += [{"skill": skill_dir.name, "os": o} for o in skill_oses(skill_dir)]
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
