#!/usr/bin/env python3
"""Tests for discover.py and check_skills.py. Run: python .github/scripts/test_ci_scripts.py"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_skills
import discover

GOOD = "---\nname: {name}\ndescription: {description}\n---\n\n# Skill\n"


def make_skill(root: Path, name: str, skill_md: str | None = None, run_sh: bool = False, ci: object = None) -> Path:
    skill = root / "skills" / name
    skill.mkdir(parents=True)
    if skill_md is None:
        skill_md = GOOD.format(name=name, description="Does a thing.")
    (skill / "SKILL.md").write_text(skill_md, encoding="utf-8")
    if run_sh or ci is not None:
        (skill / "tests").mkdir()
    if run_sh:
        (skill / "tests" / "run.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    if ci is not None:
        (skill / "tests" / "ci.json").write_text(json.dumps(ci), encoding="utf-8")
    return skill


class Discover(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_only_skills_with_a_run_script_are_tested(self) -> None:
        make_skill(self.root, "prose")
        make_skill(self.root, "code", run_sh=True)
        skills = {e["skill"] for e in discover.build_matrix(self.root)["include"]}
        self.assertEqual(skills, {"code"})

    def test_defaults_to_ubuntu_only(self) -> None:
        make_skill(self.root, "code", run_sh=True)
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual(include, [{"skill": "code", "os": "ubuntu-latest"}])

    def test_ci_json_overrides_the_operating_systems(self) -> None:
        oses = ["ubuntu-latest", "macos-latest", "windows-latest"]
        make_skill(self.root, "code", run_sh=True, ci={"os": oses})
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual(include, [{"skill": "code", "os": o} for o in oses])

    def test_a_new_skill_joins_without_any_other_change(self) -> None:
        make_skill(self.root, "one", run_sh=True)
        make_skill(self.root, "two", run_sh=True, ci={"os": ["macos-latest"]})
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual({e["skill"] for e in include}, {"one", "two"})
        self.assertEqual([e["os"] for e in include if e["skill"] == "two"], ["macos-latest"])

    def test_a_bad_ci_json_stops_the_run(self) -> None:
        # CI tests on one Python version, so a "python" key is as unknown as any other.
        for bad in ({"os": []}, {"os": "ubuntu-latest"}, {"python": ["3.12"]}, {"shell": ["bash"]}, ["os"]):
            with self.subTest(bad=bad):
                root = Path(tempfile.mkdtemp(dir=self.root))
                make_skill(root, "code", run_sh=True, ci=bad)
                with self.assertRaises(SystemExit):
                    discover.build_matrix(root)

    def test_changed_files_select_only_touched_skills(self) -> None:
        make_skill(self.root, "one", run_sh=True)
        make_skill(self.root, "two", run_sh=True)
        make_skill(self.root, "prose")
        include = discover.build_matrix(self.root, changed_files=["skills/one/SKILL.md"])["include"]
        self.assertEqual(include, [{"skill": "one", "os": "ubuntu-latest"}])

    def test_non_testable_changes_produce_an_empty_matrix(self) -> None:
        make_skill(self.root, "code", run_sh=True)
        make_skill(self.root, "prose")
        for paths in (["README.md"], ["skills/prose/SKILL.md"], ["skills/deleted/SKILL.md"], []):
            with self.subTest(paths=paths):
                self.assertEqual(discover.build_matrix(self.root, changed_files=paths), {"include": []})

    def test_main_writes_skills_and_matrix_to_github_output(self) -> None:
        make_skill(self.root, "code", run_sh=True)
        make_skill(self.root, "prose")
        out_file = self.root / "github_output"
        cases = (
            ([], "skills/code skills/prose", "true", "true"),
            (["--changed-files", json.dumps(["skills/code/SKILL.md"])], "skills/code", "true", "true"),
            (["--changed-files", json.dumps(["skills/prose/SKILL.md"])], "skills/prose", "true", "false"),
            (["--changed-files", "[]"], "", "false", "false"),
            (["--changed-files", ""], "", "false", "false"),
        )
        for argv, expected_skills, expected_has_skills, expected_has_tests in cases:
            with self.subTest(argv=argv):
                out_file.write_text("", encoding="utf-8")
                with (
                    mock.patch.object(discover, "ROOT", self.root),
                    mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(out_file)}),
                    redirect_stdout(io.StringIO()),
                ):
                    discover.main(argv)
                lines = dict(line.split("=", 1) for line in out_file.read_text(encoding="utf-8").splitlines())
                self.assertEqual(lines["skills"], expected_skills)
                self.assertEqual(lines["has-skills"], expected_has_skills)
                self.assertEqual(lines["has-tests"], expected_has_tests)
                self.assertEqual(bool(json.loads(lines["matrix"])["include"]), expected_has_tests == "true")

    def test_main_rejects_bad_changed_files_json(self) -> None:
        for bad in ("{not json", '{"a": 1}', "[123]"):
            with self.subTest(bad=bad):
                with self.assertRaises(SystemExit):
                    discover.main(["--changed-files", bad])


class CheckSkills(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def problems(self) -> list[str]:
        return check_skills.check_all(self.root)

    def test_a_well_formed_skill_passes(self) -> None:
        make_skill(self.root, "good")
        self.assertEqual(self.problems(), [])

    def test_a_named_reference_file_must_exist(self) -> None:
        make_skill(self.root, "refs", GOOD.format(name="refs", description="x") + "See `references/missing.md`.\n")
        self.assertTrue(any("references/missing.md" in p for p in self.problems()))

    def test_a_reference_that_nothing_links_to_is_reported(self) -> None:
        skill = make_skill(self.root, "refs", GOOD.format(name="refs", description="x") + "See `references/a.md`.\n")
        (skill / "references").mkdir()
        (skill / "references" / "a.md").write_text("Next: `b.md`.\n", encoding="utf-8")
        (skill / "references" / "b.md").write_text("End.\n", encoding="utf-8")
        self.assertEqual(self.problems(), [])
        (skill / "references" / "orphan.md").write_text("Nobody links here.\n", encoding="utf-8")
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        self.assertIn("references/orphan.md", found[0])
        self.assertIn("not reachable from SKILL.md", found[0])

    def test_a_folder_without_skill_md_is_reported(self) -> None:
        (self.root / "skills" / "empty-dir").mkdir(parents=True)
        self.assertTrue(any("SKILL.md is missing" in p for p in self.problems()))

    def test_a_hidden_folder_is_not_a_skill(self) -> None:
        (self.root / "skills" / ".ruff_cache").mkdir(parents=True)
        make_skill(self.root, "good")
        self.assertEqual(self.problems(), [])

    def test_explicit_skill_dirs_scope_checks(self) -> None:
        good = make_skill(self.root, "good")
        make_skill(self.root, "bad", GOOD.format(name="bad", description="x") + "See `references/missing.md`.\n")
        self.assertEqual(check_skills.check_all(skill_dirs=[good]), [])
        self.assertTrue(check_skills.check_all(skill_dirs=[self.root / "skills" / "missing"]))

    def test_the_repo_itself_is_clean(self) -> None:
        self.assertEqual(check_skills.check_all(), [])


if __name__ == "__main__":
    unittest.main()
