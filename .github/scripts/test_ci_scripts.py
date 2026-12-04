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


def make_skill(
    root: Path,
    domain: str,
    name: str,
    skill_md: str | None = None,
    run_sh: bool = False,
    ci: object = None,
) -> Path:
    skill = root / "skills" / domain / name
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


def write_marketplace(root: Path, data: object) -> Path:
    path = root / ".claude-plugin" / "marketplace.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def valid_marketplace(plugins: list[dict[str, object]]) -> dict[str, object]:
    return {
        "name": "michaelsolati-skills",
        "owner": {"name": "Michael Solati"},
        "plugins": plugins,
    }


class Discover(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_only_skills_with_a_run_script_are_tested(self) -> None:
        make_skill(self.root, "writing", "prose")
        make_skill(self.root, "engineering", "code", run_sh=True)
        skills = {e["skill"] for e in discover.build_matrix(self.root)["include"]}
        self.assertEqual(skills, {"code"})

    def test_defaults_to_ubuntu_only(self) -> None:
        make_skill(self.root, "engineering", "code", run_sh=True)
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual(include, [{"skill": "code", "path": "skills/engineering/code", "os": "ubuntu-latest"}])

    def test_ci_json_overrides_the_operating_systems(self) -> None:
        oses = ["ubuntu-latest", "macos-latest", "windows-latest"]
        make_skill(self.root, "engineering", "code", run_sh=True, ci={"os": oses})
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual(include, [{"skill": "code", "path": "skills/engineering/code", "os": o} for o in oses])

    def test_a_new_skill_joins_without_any_other_change(self) -> None:
        make_skill(self.root, "engineering", "one", run_sh=True)
        make_skill(self.root, "productivity", "two", run_sh=True, ci={"os": ["macos-latest"]})
        include = discover.build_matrix(self.root)["include"]
        self.assertEqual({e["skill"] for e in include}, {"one", "two"})
        self.assertEqual([e["os"] for e in include if e["skill"] == "two"], ["macos-latest"])

    def test_a_bad_ci_json_stops_the_run(self) -> None:
        # CI tests on one Python version, so a "python" key is as unknown as any other.
        for bad in ({"os": []}, {"os": "ubuntu-latest"}, {"python": ["3.12"]}, {"shell": ["bash"]}, ["os"]):
            with self.subTest(bad=bad):
                root = Path(tempfile.mkdtemp(dir=self.root))
                make_skill(root, "engineering", "code", run_sh=True, ci=bad)
                with self.assertRaises(SystemExit):
                    discover.build_matrix(root)

    def test_changed_files_select_only_touched_skills(self) -> None:
        make_skill(self.root, "engineering", "one", run_sh=True)
        make_skill(self.root, "engineering", "two", run_sh=True)
        make_skill(self.root, "writing", "prose")
        include = discover.build_matrix(self.root, changed_files=["skills/engineering/one/SKILL.md"])["include"]
        self.assertEqual(include, [{"skill": "one", "path": "skills/engineering/one", "os": "ubuntu-latest"}])

    def test_non_testable_changes_produce_an_empty_matrix(self) -> None:
        make_skill(self.root, "engineering", "code", run_sh=True)
        make_skill(self.root, "writing", "prose")
        for paths in (["README.md"], ["skills/writing/prose/SKILL.md"], ["skills/writing/deleted/SKILL.md"], []):
            with self.subTest(paths=paths):
                self.assertEqual(discover.build_matrix(self.root, changed_files=paths), {"include": []})

    def test_main_writes_skills_and_matrix_to_github_output(self) -> None:
        make_skill(self.root, "engineering", "code", run_sh=True)
        make_skill(self.root, "writing", "prose")
        out_file = self.root / "github_output"
        cases = (
            ([], "skills/engineering/code skills/writing/prose", "true", "true"),
            (["--changed-files", json.dumps(["skills/engineering/code/SKILL.md"])], "skills/engineering/code", "true", "true"),
            (["--changed-files", json.dumps(["skills/writing/prose/SKILL.md"])], "skills/writing/prose", "true", "false"),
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
        make_skill(self.root, "writing", "good")
        self.assertEqual(self.problems(), [])

    def test_a_named_reference_file_must_exist(self) -> None:
        make_skill(self.root, "writing", "refs", GOOD.format(name="refs", description="x") + "See `references/missing.md`.\n")
        self.assertTrue(any("references/missing.md" in p for p in self.problems()))

    def test_a_reference_that_nothing_links_to_is_reported(self) -> None:
        skill = make_skill(self.root, "writing", "refs", GOOD.format(name="refs", description="x") + "See `references/a.md`.\n")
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
        (self.root / "skills" / "writing" / "empty-dir").mkdir(parents=True)
        self.assertTrue(any("SKILL.md is missing" in p for p in self.problems()))

    def test_a_flat_skill_without_domain_folder_is_reported(self) -> None:
        flat = self.root / "skills" / "stray"
        flat.mkdir(parents=True)
        (flat / "SKILL.md").write_text(GOOD.format(name="stray", description="x"), encoding="utf-8")
        self.assertTrue(any("domain folder" in p for p in self.problems()))

    def test_duplicate_skill_names_across_domains_are_reported(self) -> None:
        make_skill(self.root, "engineering", "dupe")
        make_skill(self.root, "writing", "dupe")
        self.assertTrue(any("duplicate skill name" in p for p in self.problems()))

    def test_a_hidden_folder_is_not_a_skill(self) -> None:
        (self.root / "skills" / ".ruff_cache").mkdir(parents=True)
        (self.root / "skills" / "writing" / ".hidden").mkdir(parents=True)
        make_skill(self.root, "writing", "good")
        self.assertEqual(self.problems(), [])

    def test_explicit_skill_dirs_scope_checks(self) -> None:
        good = make_skill(self.root, "writing", "good")
        make_skill(self.root, "writing", "bad", GOOD.format(name="bad", description="x") + "See `references/missing.md`.\n")
        self.assertEqual(check_skills.check_all(self.root, skill_dirs=[good]), [])
        self.assertTrue(check_skills.check_all(self.root, skill_dirs=[self.root / "skills" / "writing" / "missing"]))

    def test_the_repo_itself_is_clean(self) -> None:
        self.assertEqual(check_skills.check_all(), [])
        self.assertEqual(check_skills.check_marketplace(), [])


class CheckMarketplace(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_matching_manifest_passes(self) -> None:
        make_skill(self.root, "writing", "alpha")
        make_skill(self.root, "engineering", "beta")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "michaelsolati-engineering",
                        "source": "./skills/engineering",
                        "strict": False,
                        "skills": ["./beta"],
                    },
                    {
                        "name": "michaelsolati-writing",
                        "source": "./skills/writing",
                        "strict": False,
                        "skills": ["./alpha"],
                    },
                ]
            ),
        )
        self.assertEqual(check_skills.check_marketplace(self.root), [])

    def test_missing_manifest_is_reported(self) -> None:
        make_skill(self.root, "writing", "alpha")
        self.assertTrue(any("marketplace.json" in p for p in check_skills.check_marketplace(self.root)))

    def test_unlisted_skill_is_reported(self) -> None:
        make_skill(self.root, "writing", "alpha")
        make_skill(self.root, "writing", "beta")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "michaelsolati-writing",
                        "source": "./skills/writing",
                        "strict": False,
                        "skills": ["./alpha"],
                    }
                ]
            ),
        )
        found = check_skills.check_marketplace(self.root)
        self.assertTrue(any("beta" in p for p in found), found)

    def test_stale_manifest_entry_is_reported(self) -> None:
        make_skill(self.root, "writing", "alpha")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "michaelsolati-writing",
                        "source": "./skills/writing",
                        "strict": False,
                        "skills": ["./alpha", "./ghost"],
                    }
                ]
            ),
        )
        found = check_skills.check_marketplace(self.root)
        self.assertTrue(any("ghost" in p for p in found), found)

    def test_missing_dot_slash_prefix_is_reported(self) -> None:
        make_skill(self.root, "writing", "alpha")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "michaelsolati-writing",
                        "source": "skills/writing",
                        "strict": False,
                        "skills": ["alpha"],
                    }
                ]
            ),
        )
        found = check_skills.check_marketplace(self.root)
        self.assertTrue(any("./" in p for p in found), found)

    def test_wrong_plugin_name_is_reported(self) -> None:
        make_skill(self.root, "writing", "alpha")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "writing",
                        "source": "./skills/writing",
                        "strict": False,
                        "skills": ["./alpha"],
                    }
                ]
            ),
        )
        found = check_skills.check_marketplace(self.root)
        self.assertTrue(any("michaelsolati-writing" in p for p in found), found)

    def test_missing_strict_false_is_reported(self) -> None:
        make_skill(self.root, "writing", "alpha")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "michaelsolati-writing",
                        "source": "./skills/writing",
                        "skills": ["./alpha"],
                    }
                ]
            ),
        )
        found = check_skills.check_marketplace(self.root)
        self.assertTrue(any("strict" in p for p in found), found)

    def test_unlisted_domain_is_reported(self) -> None:
        make_skill(self.root, "writing", "alpha")
        make_skill(self.root, "engineering", "beta")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "michaelsolati-writing",
                        "source": "./skills/writing",
                        "strict": False,
                        "skills": ["./alpha"],
                    }
                ]
            ),
        )
        found = check_skills.check_marketplace(self.root)
        self.assertTrue(any("engineering" in p for p in found), found)

    def test_scoped_main_reports_flat_skill(self) -> None:
        good = make_skill(self.root, "writing", "alpha")
        flat = self.root / "skills" / "stray"
        flat.mkdir(parents=True)
        (flat / "SKILL.md").write_text(GOOD.format(name="stray", description="x"), encoding="utf-8")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "michaelsolati-writing",
                        "source": "./skills/writing",
                        "strict": False,
                        "skills": ["./alpha"],
                    }
                ]
            ),
        )
        buf = io.StringIO()
        with mock.patch.object(check_skills, "ROOT", self.root), redirect_stdout(buf):
            code = check_skills.main([str(good)])
        self.assertEqual(code, 1)
        self.assertIn("domain folder", buf.getvalue())

    def test_scoped_main_reports_duplicate_skill_across_domains(self) -> None:
        one = make_skill(self.root, "writing", "dupe")
        make_skill(self.root, "engineering", "dupe")
        write_marketplace(
            self.root,
            valid_marketplace(
                [
                    {
                        "name": "michaelsolati-engineering",
                        "source": "./skills/engineering",
                        "strict": False,
                        "skills": ["./dupe"],
                    },
                    {
                        "name": "michaelsolati-writing",
                        "source": "./skills/writing",
                        "strict": False,
                        "skills": ["./dupe"],
                    },
                ]
            ),
        )
        buf = io.StringIO()
        with mock.patch.object(check_skills, "ROOT", self.root), redirect_stdout(buf):
            code = check_skills.main([str(one)])
        self.assertEqual(code, 1)
        self.assertIn("duplicate skill name", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
