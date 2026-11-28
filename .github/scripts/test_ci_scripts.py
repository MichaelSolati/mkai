#!/usr/bin/env python3
"""Tests for discover.py and check_skills.py. Run: python .github/scripts/test_ci_scripts.py"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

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

    def test_defaults_cross_every_os_with_every_python(self) -> None:
        make_skill(self.root, "code", run_sh=True)
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual(len(include), len(discover.DEFAULT_OS) * len(discover.DEFAULT_PYTHON))
        self.assertIn({"skill": "code", "os": "windows-latest", "python": "3.10"}, include)

    def test_ci_json_overrides_one_axis_and_keeps_the_other_default(self) -> None:
        make_skill(self.root, "code", run_sh=True, ci={"os": ["ubuntu-latest"]})
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual({e["os"] for e in include}, {"ubuntu-latest"})
        self.assertEqual({e["python"] for e in include}, set(discover.DEFAULT_PYTHON))

    def test_a_new_skill_joins_without_any_other_change(self) -> None:
        make_skill(self.root, "one", run_sh=True)
        make_skill(self.root, "two", run_sh=True, ci={"python": ["3.12"]})
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual({e["skill"] for e in include}, {"one", "two"})
        self.assertEqual({e["python"] for e in include if e["skill"] == "two"}, {"3.12"})

    def test_a_bad_ci_json_stops_the_run(self) -> None:
        for bad in ({"os": []}, {"os": "ubuntu-latest"}, {"shell": ["bash"]}, ["os"]):
            with self.subTest(bad=bad):
                root = Path(tempfile.mkdtemp(dir=self.root))
                make_skill(root, "code", run_sh=True, ci=bad)
                with self.assertRaises(SystemExit):
                    discover.build_matrix(root)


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

    def test_name_must_match_the_folder(self) -> None:
        make_skill(self.root, "good", GOOD.format(name="other", description="x"))
        self.assertTrue(any("must equal the folder name" in p for p in self.problems()))

    def test_description_must_be_present_and_short(self) -> None:
        make_skill(self.root, "empty", "---\nname: empty\ndescription:\n---\n")
        make_skill(self.root, "long", GOOD.format(name="long", description="x" * 1025))
        found = "\n".join(self.problems())
        self.assertIn("empty/SKILL.md: description is missing or empty", found)
        self.assertIn("long/SKILL.md: description is 1025 characters", found)

    def test_frontmatter_is_required(self) -> None:
        make_skill(self.root, "bare", "# no frontmatter\n")
        self.assertTrue(any("no frontmatter" in p for p in self.problems()))

    def test_block_and_quoted_descriptions_are_read(self) -> None:
        make_skill(self.root, "block", "---\nname: block\ndescription: |\n  First line\n  second line.\n---\n")
        make_skill(self.root, "quoted", '---\nname: quoted\ndescription: "Quoted: yes"\nallowed-tools:\n  - Bash\n---\n')
        self.assertEqual(self.problems(), [])
        self.assertEqual(check_skills.frontmatter("---\nname: a\ndescription: |\n  One\n  two\n---\n")["description"], "One two")

    def test_a_dead_relative_link_is_reported_but_a_live_one_is_not(self) -> None:
        skill = make_skill(self.root, "linked", GOOD.format(name="linked", description="x") + "[ok](ok.md#top) [bad](gone.md)\n")
        (skill / "ok.md").write_text("ok\n", encoding="utf-8")
        found = self.problems()
        self.assertEqual(len(found), 1, found)
        self.assertIn("'gone.md'", found[0])

    def test_urls_anchors_images_code_spans_and_fences_are_not_followed(self) -> None:
        body = ("[a](https://example.com) [b](#section) [c](mailto:x@y.z) ![img](missing.png)\n"
                "`[d](missing.md)`\n```\n[e](missing.md)\n```\n")
        make_skill(self.root, "quiet", GOOD.format(name="quiet", description="x") + body)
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

    def test_the_repo_itself_is_clean(self) -> None:
        self.assertEqual(check_skills.check_all(), [])


if __name__ == "__main__":
    unittest.main()
