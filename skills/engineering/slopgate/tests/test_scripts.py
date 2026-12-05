"""Offline checks for detect.py and apply.py. No network or installs."""
import json
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
from apply import apply  # noqa: E402
from detect import detect  # noqa: E402

FIXTURES = HERE / "fixtures"


def fixture(name: str) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix=f"rs-{name}-"))
    shutil.copytree(FIXTURES / name, tmp, dirs_exist_ok=True)
    return tmp


class DetectTests(unittest.TestCase):
    def test_shapes(self):
        expected = {"ts-single": "single", "node-js": "single", "python-single": "single",
                    "ts-monorepo": "monorepo", "mixed-monorepo": "monorepo"}
        for name, shape in expected.items():
            with self.subTest(name):
                self.assertEqual(detect(FIXTURES / name)["shape"], shape)

    def test_projects_and_flags(self):
        mono = detect(FIXTURES / "ts-monorepo")["javascript"]["projects"]
        web = next(p for p in mono if p["path"] == "packages/web")
        self.assertTrue(web["react"] and web["typescript"])
        self.assertIn("tsconfig.app.json", web["tsconfigs"])
        self.assertFalse(detect(FIXTURES / "node-js")["javascript"]["projects"][0]["typescript"])

    def test_defaults_to_npm_and_uv(self):
        self.assertEqual(detect(FIXTURES / "ts-single")["javascript"]["package_manager"], "npm")
        self.assertEqual(detect(FIXTURES / "python-single")["python"]["projects"][0]["manager"], "uv")

    def test_lockfile_wins(self):
        tmp = fixture("ts-single")
        (tmp / "pnpm-lock.yaml").write_text("")
        self.assertEqual(detect(tmp)["javascript"]["package_manager"], "pnpm")

    def test_unmanaged_package_jsons_are_reported(self):
        tmp = Path(tempfile.mkdtemp())
        for sub in ("a", "b"):
            (tmp / sub).mkdir()
            (tmp / sub / "package.json").write_text("{}")
        found = detect(tmp)
        self.assertEqual(found["shape"], "monorepo")
        self.assertIsNone(found["javascript"])  # no root script can reach them, so none is configured
        self.assertIn("a, b", found["notes"][0])


class ApplyTests(unittest.TestCase):
    def test_dry_run_writes_nothing(self):
        def snapshot(root):
            return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}

        for name in ("ts-single", "python-single", "mixed-monorepo"):
            for force, ignore in ((False, None), (True, ["src/generated"])):
                with self.subTest(name=name, force=force):
                    tmp = fixture(name)
                    before = snapshot(tmp)
                    apply(tmp, True, force, 80, True, ignore)
                    self.assertEqual(before, snapshot(tmp))

    def test_ts_single_files_and_scripts(self):
        tmp = fixture("ts-single")
        plan = apply(tmp, False, False, 70, False)
        for name in ("eslint.config.cjs", ".prettierrc.cjs", "tsconfig.json", "vitest.config.mjs",
                     ".jscpd.json", ".husky/pre-commit", ".gitignore"):
            self.assertTrue((tmp / name).exists(), name)
        scripts = json.loads((tmp / "package.json").read_text())["scripts"]
        self.assertIn("gts lint ", scripts["lint:gts"])
        for ext in ("mjs", "cjs", "mts", "cts"):  # gts alone skips these, so the glob must name them
            self.assertIn(ext, scripts["lint:gts"])
            self.assertIn(ext, scripts["fix"])
        self.assertEqual(scripts["lint"], 'run-s -c "lint:*"')
        self.assertEqual(scripts["lint:types"], "tsc --noEmit")
        self.assertNotIn("typecheck", scripts)
        self.assertEqual([k for k in scripts if k.startswith("lint:")], ["lint:gts", "lint:types"])  # cheap check first
        self.assertIn("thresholds", (tmp / "vitest.config.mjs").read_text())
        self.assertIn("lines: 70", (tmp / "vitest.config.mjs").read_text())
        self.assertTrue(any("typescript@>=5 <6.1" in s for s in plan["next_steps"]))
        self.assertTrue(any("eslint-plugin-simple-import-sort" in s for s in plan["next_steps"]))
        for name in ("ts-single", "node-js", "ts-monorepo"):  # every JS/TS variant sorts imports and exports
            variant = fixture(name)
            apply(variant, False, False, 80)
            configs = [p for p in variant.rglob("eslint.config.cjs") if "node_modules" not in p.parts]
            self.assertTrue(configs, name)
            for config in configs:
                self.assertIn("simple-import-sort/imports", config.read_text(), f"{name}: {config}")
                self.assertIn("simple-import-sort/exports", config.read_text(), f"{name}: {config}")

    def test_default_threshold_is_90_and_tests_are_excluded_from_coverage(self):
        tmp = fixture("ts-single")
        apply(tmp, False, False, 90, False)
        config = (tmp / "vitest.config.mjs").read_text()
        self.assertIn("lines: 90", config)
        for pattern in ("**/*.test.*", "**/test/**", "**/__tests__/**"):
            self.assertIn(pattern, config)
        rc = fixture("python-single")
        apply(rc, False, False, 90, False)
        omit = (rc / ".coveragerc").read_text()
        for pattern in ("*/tests/*", "*/test_*.py", "*/conftest.py"):
            self.assertIn(pattern, omit)

    def test_existing_files_are_kept(self):
        tmp = fixture("ts-single")
        (tmp / "eslint.config.cjs").write_text("// mine\n")
        plan = apply(tmp, False, False, 80, False)
        self.assertEqual((tmp / "eslint.config.cjs").read_text(), "// mine\n")
        self.assertIn({"file": "eslint.config.cjs", "action": "skipped-exists"}, plan["actions"])

    def test_existing_script_is_not_replaced(self):
        tmp = fixture("ts-single")
        pkg = json.loads((tmp / "package.json").read_text())
        pkg["scripts"] = {"test": "mocha"}
        (tmp / "package.json").write_text(json.dumps(pkg))
        plan = apply(tmp, False, False, 80, False)
        self.assertEqual(json.loads((tmp / "package.json").read_text())["scripts"]["test"], "mocha")
        merged = next(a for a in plan["actions"] if a["action"] == "merged-scripts")
        self.assertIn("test", merged["kept_existing_differs"])

    def test_existing_flat_config_in_another_extension_is_not_shadowed(self):
        tmp = fixture("ts-single")
        (tmp / "eslint.config.mjs").write_text("export default [];\n")
        plan = apply(tmp, False, False, 80)
        self.assertFalse((tmp / "eslint.config.cjs").exists())  # ESLint would load the .mjs first and ignore ours
        self.assertIn({"file": "eslint.config.mjs", "action": "skipped-exists"}, plan["actions"])
        self.assertTrue(any("eslint.config.mjs" in n for n in plan["notes"]))

    def test_typescript_flat_configs_do_not_shadow_ours(self):
        tmp = fixture("ts-single")  # checked on ESLint 9.39.5: eslint.config.cjs loads before the .ts variants
        (tmp / "eslint.config.ts").write_text("export default [];\n")
        apply(tmp, False, False, 80)
        self.assertTrue((tmp / "eslint.config.cjs").exists())

    def test_unsupported_managers_are_reported_not_configured(self):
        js = fixture("ts-single")
        (js / "yarn.lock").write_text("")
        plan = apply(js, False, False, 80)
        self.assertTrue(any("yarn" in n for n in plan["notes"]))
        self.assertEqual(plan["actions"], [])
        py = fixture("python-single")
        (py / "pdm.lock").write_text("")
        plan = apply(py, False, False, 80)
        self.assertTrue(any("pdm" in n for n in plan["notes"]))
        self.assertFalse((py / ".pre-commit-config.yaml").exists())

    def test_poetry_python_repo_installs_and_activates_pre_commit(self):
        tmp = fixture("python-single")
        (tmp / "poetry.lock").write_text("")
        steps = apply(tmp, False, False, 80)["next_steps"]
        self.assertTrue(any(s.startswith("poetry -C . add --group dev") and "pre-commit" in s for s in steps))
        self.assertIn("poetry -C . run pre-commit install", steps)

    def test_react_split_tsconfig(self):
        tmp = fixture("ts-monorepo")
        apply(tmp, False, False, 80, False)
        eslint = (tmp / "packages/web/eslint.config.cjs").read_text()
        self.assertIn("'./tsconfig.app.json', './tsconfig.node.json'", eslint)
        scripts = json.loads((tmp / "packages/web/package.json").read_text())["scripts"]
        self.assertIn("-p tsconfig.node.json", scripts["lint:types"])
        self.assertIn("eslint-plugin-react", " ".join(apply(tmp, True, False, 80, False)["next_steps"]))

    def test_js_gets_node_globals_not_tsc(self):
        tmp = fixture("node-js")
        apply(tmp, False, False, 80, False)
        self.assertIn("globals.node", (tmp / "eslint.config.cjs").read_text())
        self.assertNotIn("lint:types", json.loads((tmp / "package.json").read_text())["scripts"])
        self.assertFalse((tmp / "tsconfig.json").exists())

    def test_python_only_uses_precommit_framework(self):
        tmp = fixture("python-single")
        apply(tmp, False, False, 90, True)
        self.assertTrue((tmp / "ruff.toml").exists())
        self.assertFalse((tmp / "package.json").exists())
        config = (tmp / ".pre-commit-config.yaml").read_text()
        self.assertIn("ruff check", config)
        self.assertIn("graphify update", config)
        self.assertIn("ty check", config)
        self.assertIn("lint-types", config)
        self.assertIn("--cov-fail-under=90", config)
        self.assertIn("entry: sh -c ", config)
        self.assertTrue((tmp / ".coveragerc").exists())

    def test_mixed_monorepo_root_scripts(self):
        tmp = fixture("mixed-monorepo")
        apply(tmp, False, False, 90, False)
        scripts = json.loads((tmp / "package.json").read_text())["scripts"]
        self.assertEqual(scripts["lint:js"], "npm run lint --workspaces --if-present")
        self.assertIn("uv run --directory services/api ruff check .", scripts["lint:py"])
        self.assertIn("ruff format --check .", scripts["lint:py"])
        self.assertNotRegex(scripts["lint:py"], r"(^|&& )ruff")  # never a bare ruff
        self.assertIn("uv run --directory services/api pytest", scripts["test:py"])
        self.assertIn("--cov-fail-under=90", scripts["coverage:py"])
        self.assertTrue((tmp / "services/api/.coveragerc").exists())
        self.assertEqual(scripts["coverage"], 'run-s -c "coverage:*"')
        self.assertIn("uv run --directory services/api ty check", scripts["lint:py-types"])
        self.assertEqual(scripts["lint"], 'run-s -c "lint:*"')
        self.assertNotIn("typecheck", " ".join(scripts))  # types are a lint check, not a separate script

    def test_gate_runs_every_check_in_order(self):
        tmp = fixture("ts-single")
        apply(tmp, False, False, 90, True)
        steps = (tmp / ".husky/pre-commit").read_text().splitlines()
        self.assertEqual(steps[:3], ["npm run lint", "npm run dupes", "npm run coverage"])
        self.assertIn("graphify update .", steps[3])
        self.assertIn("command -v graphify", steps[3])  # a missing graphify must never block a commit
        js = fixture("node-js")
        apply(js, False, False, 90, False)
        self.assertNotIn("graphify", (js / ".husky/pre-commit").read_text())

    def test_graphify_follows_what_is_installed(self):
        for installed in (True, False):
            with self.subTest(installed=installed), mock.patch("apply.shutil.which", return_value="/bin/graphify" if installed else None):
                tmp = fixture("ts-single")
                plan = apply(tmp, False, False, 90)
                self.assertEqual("## graphify" in (tmp / "AGENTS.md").read_text(), installed)
                self.assertEqual((tmp / "CLAUDE.md").read_text(), "@AGENTS.md\n")
                self.assertEqual(any("graphify update" in s for s in plan["next_steps"]), installed)
                self.assertEqual(any("graphifyy" in n for n in plan["notes"]), not installed)
                self.assertFalse(any("graphifyy" in s for s in plan["next_steps"]))  # the agent never gets an install command
        with mock.patch("apply.shutil.which", return_value=None):
            forced = fixture("ts-single")
            apply(forced, False, False, 90, True)
            self.assertIn("## graphify", (forced / "AGENTS.md").read_text())
        with mock.patch("apply.shutil.which", return_value="/bin/graphify"):
            off = fixture("ts-single")
            apply(off, False, False, 90, False)
        self.assertNotIn("## graphify", (off / "AGENTS.md").read_text())
        self.assertIn("<!-- slopgate:commands -->", (off / "AGENTS.md").read_text())  # commands are written without graphify
        self.assertEqual((off / "CLAUDE.md").read_text(), "@AGENTS.md\n")

    def test_existing_agents_import_in_claude_md_is_not_repeated(self):
        for spelling in ("@AGENTS.md", "@agents.md", "@./AGENTS.md"):
            with self.subTest(spelling):
                tmp = fixture("ts-single")
                (tmp / "CLAUDE.md").write_text(f"# Mine\n{spelling}\n")
                apply(tmp, False, False, 90)
                self.assertEqual((tmp / "CLAUDE.md").read_text(), f"# Mine\n{spelling}\n")

    def test_nested_package_json_without_workspaces_is_not_configured(self):
        for name, files in (("only-web", {"web/package.json": "{}"}),
                            ("py-and-frontend", {"frontend/package.json": "{}", "pyproject.toml": "[project]\nname='x'\n"})):
            with self.subTest(name):
                tmp = Path(tempfile.mkdtemp(prefix=f"rs-{name}-"))
                for rel, text in files.items():
                    (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
                    (tmp / rel).write_text(text)
                self.assertIsNone(detect(tmp)["javascript"])
                plan = apply(tmp, False, False, 90)
                self.assertTrue(any("workspaces" in n for n in plan["notes"]))
                self.assertFalse((tmp / "package.json").exists())  # no root script that calls `--workspaces` with none set up

    def test_nothing_to_configure_writes_nothing(self):
        tmp = Path(tempfile.mkdtemp(prefix="rs-empty-"))
        plan = apply(tmp, False, False, 90)
        self.assertEqual((plan["actions"], list(tmp.iterdir())), ([], []))

    def test_existing_vitest_config_is_not_shadowed(self):
        tmp = fixture("ts-single")
        (tmp / "vitest.config.ts").write_text("export default {};\n")
        plan = apply(tmp, False, False, 90)
        self.assertFalse((tmp / "vitest.config.mjs").exists())
        self.assertTrue(any("vitest.config.ts" in n for n in plan["notes"]))

    def test_pnpm_workspace_reads_only_packages_and_honors_exclusions(self):
        tmp = Path(tempfile.mkdtemp(prefix="rs-pnpm-"))
        for rel in ("packages/a", "packages/b"):
            (tmp / rel).mkdir(parents=True)
            (tmp / rel / "package.json").write_text("{}")
        (tmp / "package.json").write_text("{}")
        (tmp / "pnpm-workspace.yaml").write_text("packages:\n  - 'packages/*'\n  - '!packages/b'\nonlyBuiltDependencies:\n  - esbuild\n")
        found = detect(tmp)
        self.assertEqual([p["path"] for p in found["javascript"]["projects"]], ["packages/a"])
        self.assertNotIn("esbuild", found["workspace_globs"])

    def test_merge_scripts_keeps_the_files_indentation(self):
        tmp = fixture("ts-single")
        (tmp / "package.json").write_text('{\n\t"name": "t",\n\t"scripts": {"a": "b"}\n}\n')
        apply(tmp, False, False, 90)
        self.assertTrue((tmp / "package.json").read_text().startswith('{\n\t"name"'))

    def test_ignore_reaches_every_tool(self):
        tmp = fixture("mixed-monorepo")
        apply(tmp, False, False, 90, True, ["packages/lib/src/generated/", "services/api/migrations"])
        eslint = (tmp / "packages/lib/eslint.config.cjs").read_text()
        self.assertIn("'src/generated/'", eslint)
        self.assertEqual(eslint.count("ignores"), 1)  # merged into the one list, not a second entry
        self.assertIn("'src/generated/**'", (tmp / "packages/lib/vitest.config.mjs").read_text())
        self.assertIn("services/api/migrations/**", json.loads((tmp / ".jscpd.json").read_text())["ignore"])
        self.assertIn('"services/api/migrations"', (tmp / "ruff.toml").read_text())
        self.assertIn("*/migrations/*", (tmp / "services/api/.coveragerc").read_text())

    def test_ignore_reaches_tsc_and_ty(self):
        tmp = fixture("ts-single")  # no tsconfig, so apply writes one
        out = apply(tmp, False, False, 90, True, ["src/generated"])
        self.assertEqual(json.loads((tmp / "tsconfig.json").read_text())["exclude"], ["src/generated"])
        self.assertFalse(any("tsconfig" in n for n in out["notes"]))
        tmp = fixture("mixed-monorepo")  # a repo-owned tsconfig plus a Python project
        (tmp / "packages/lib/tsconfig.json").write_text("{}")
        out = apply(tmp, False, False, 90, True, ["packages/lib/src/gen", "services/api/migrations"])
        self.assertTrue(any("tsconfig" in n and "src/gen" in n for n in out["notes"]))
        self.assertTrue(any("[tool.ty]" in n for n in out["notes"]))

    def test_existing_ruff_toml_and_vite_config_are_noted(self):
        tmp = fixture("python-single")
        (tmp / ".ruff.toml").write_text("line-length = 100\n")
        out = apply(tmp, False, False, 90, False)
        self.assertFalse((tmp / "ruff.toml").exists())
        self.assertTrue(any(".ruff.toml" in n for n in out["notes"]))
        tmp = fixture("ts-single")
        (tmp / "vite.config.ts").write_text("export default {};\n")
        self.assertTrue(any("vite.config" in n for n in apply(tmp, False, False, 90, False)["notes"]))

    def test_rerun_leaves_package_json_untouched(self):
        tmp = fixture("ts-single")
        apply(tmp, False, False, 90, False)
        text = json.dumps(json.loads((tmp / "package.json").read_text()), indent="\t") + "\n\n"  # a rewrite would end it with one newline
        (tmp / "package.json").write_text(text)
        out = apply(tmp, False, True, 90, False)  # --force with nothing different
        self.assertEqual((tmp / "package.json").read_text(), text)
        self.assertEqual(next(a for a in out["actions"] if a["file"] == "package.json")["added"], [])

    def test_pnpm_workspace_without_lockfile(self):
        tmp = Path(tempfile.mkdtemp(prefix="rs-pnpm2-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "package.json").write_text('{"name": "r", "private": true, "workspaces": ["packages/*"]}')
        (tmp / "pnpm-workspace.yaml").write_text("packages:\n  - 'packages/*'\n")
        (tmp / "packages/a/src").mkdir(parents=True)
        (tmp / "packages/a/package.json").write_text('{"name": "a"}')
        (tmp / "packages/a/src/i.ts").write_text("export const a = 1;\n")
        found = detect(tmp)["javascript"]
        self.assertEqual(found["package_manager"], "pnpm")
        self.assertEqual(len(found["projects"]), 1)  # both workspace lists match it, so it is not doubled
        out = apply(tmp, False, False, 90, False)
        scripts = json.loads((tmp / "package.json").read_text())["scripts"]
        self.assertEqual(scripts["lint:js"], "pnpm -r --if-present run lint")
        self.assertIn("pnpm run lint", (tmp / ".husky/pre-commit").read_text())
        self.assertTrue(any(s.startswith("pnpm add -D -w") and "jscpd@5" in s for s in out["next_steps"]))

    def test_symlinked_claude_md_is_left_alone(self):
        tmp = fixture("ts-single")
        (tmp / "AGENTS.md").write_text("# Rules\n")
        (tmp / "CLAUDE.md").symlink_to("AGENTS.md")
        apply(tmp, False, False, 90, False)
        self.assertNotIn("@AGENTS.md", (tmp / "AGENTS.md").read_text())

    def test_crlf_gitignore_keeps_its_line_endings(self):
        tmp = fixture("ts-single")
        for name, before in ((".gitignore", b"dist\r\n"), ("AGENTS.md", b"# A\r\nline\r\n"), ("CLAUDE.md", b"# C\r\n")):
            (tmp / name).write_bytes(before)
        (tmp / "package.json").write_bytes((tmp / "package.json").read_bytes().replace(b"\n", b"\r\n"))
        apply(tmp, False, False, 90, False)
        for name in (".gitignore", "AGENTS.md", "CLAUDE.md", "package.json"):
            data = (tmp / name).read_bytes()
            self.assertGreater(len(data), 6, name)
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""), name)
        self.assertIn(b"node_modules/", (tmp / ".gitignore").read_bytes())  # lines were added, not skipped
        self.assertIn(b"@AGENTS.md", (tmp / "CLAUDE.md").read_bytes())

    def test_long_react_project_list_wraps_like_prettier(self):
        from apply import project_list
        self.assertEqual(project_list(["./a.json"]), "['./a.json']")
        def line_for(width):  # a one-name list whose single-line form is exactly `width` columns
            name = "./" + "x" * (width - len("        project: ['./'],"))
            return f"        project: {project_list([name])},"
        self.assertEqual(len(line_for(80)), 80)  # fits, so it stays on one line
        self.assertIn("\n", line_for(81))  # one column over, so it wraps
        self.assertEqual(project_list(["./tsconfig.app.json", "./tsconfig.node.json", "./tsconfig.vitest.json"]).count("\n"), 4)

    def test_cli_reports_a_bad_ignore_without_a_traceback(self):
        import subprocess
        res = subprocess.run([sys.executable, str(HERE.parent / "scripts/apply.py"), str(fixture("ts-single")), "--dry-run", "--ignore", "*.js"],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 2)
        self.assertNotIn("Traceback", res.stderr)

    def test_coveragerc_omits_only_the_projects_own_ignores(self):
        tmp = fixture("mixed-monorepo")
        apply(tmp, False, False, 90, False, ["packages/lib/src/gen", "services/api/migrations"])
        rc = (tmp / "services/api/.coveragerc").read_text()
        self.assertIn("*/migrations/*", rc)
        self.assertNotIn("gen", rc)

    def test_ignore_paths_are_normalized(self):
        from apply import normalize_ignore
        for raw in ("./src/gen", "src/gen/", "src/gen/**", "src\\gen", " src/gen "):
            self.assertEqual(normalize_ignore(raw), "src/gen", raw)

        for bad in ("a'b", "/abs/p", " ../x", "a/../../x", "*.min.js", "src/**/gen"):
            with self.assertRaises(ValueError, msg=bad):
                normalize_ignore(bad)

    def test_react_tsconfig_compiles_jsx(self):
        tmp = Path(tempfile.mkdtemp(prefix="rs-react-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "package.json").write_text('{"name": "x", "dependencies": {"react": "1", "typescript": "5"}}')
        (tmp / "src").mkdir()
        (tmp / "src/a.tsx").write_text("export const A = () => null;\n")
        apply(tmp, False, False, 90, False)
        cfg = json.loads((tmp / "tsconfig.json").read_text())
        self.assertEqual(cfg["compilerOptions"]["jsx"], "react-jsx")
        self.assertIn("DOM", cfg["compilerOptions"]["lib"])
        self.assertIn("test/**/*.tsx", cfg["include"])

    def test_no_placeholder_survives(self):
        for name in ("ts-single", "node-js", "python-single", "ts-monorepo", "mixed-monorepo"):
            for ign in (None, ["src/generated", "services/api/migrations"]):
                with self.subTest(name=name, ignore=bool(ign)):
                    tmp = fixture(name)
                    apply(tmp, False, False, 90, True, ign)
                    left = [str(f) for f in tmp.rglob("*") if f.is_file() and "node_modules" not in f.parts
                            and re.search(r"__[A-Z]+__", f.read_text(errors="replace"))]
                    self.assertEqual(left, [])
                    json.loads((tmp / ".jscpd.json").read_text())

    def test_long_ignore_list_is_laid_out_like_prettier(self):
        from apply import eslint_ignores
        self.assertEqual(eslint_ignores([]), "  {ignores: ['build/', 'dist/', 'coverage/', '**/node_modules/']},")
        self.assertEqual(eslint_ignores(["a"]), "  {ignores: ['build/', 'dist/', 'coverage/', '**/node_modules/', 'a/']},")
        self.assertEqual(eslint_ignores(["a" * 30, "b" * 30, "c" * 30]).count("\n"), 10)

    def test_detect_suggests_ignore_candidates(self):
        tmp = fixture("ts-single")
        (tmp / "src" / "generated").mkdir()
        self.assertEqual(detect(tmp)["ignore_candidates"], ["src/generated"])

    def test_commands_block_names_real_scripts_and_hooks(self):
        for name in ("ts-single", "node-js", "ts-monorepo", "mixed-monorepo", "python-single"):
            with self.subTest(name):
                tmp = fixture(name)
                apply(tmp, False, False, 90)
                block = (tmp / "AGENTS.md").read_text()
                self.assertEqual(block.count("<!-- slopgate:commands -->"), 1)
                if (tmp / "package.json").exists():
                    scripts = json.loads((tmp / "package.json").read_text())["scripts"]
                    named = re.findall(r"`npm run (\S+)`", block)
                    self.assertTrue(named)
                    self.assertEqual([n for n in named if n not in scripts], [])
                else:
                    hooks = (tmp / ".pre-commit-config.yaml").read_text()
                    self.assertIn("`uv run pre-commit run --all-files`", block)
                    for hook in ("lint", "lint-types", "dupes", "coverage"):
                        self.assertIn(f"id: {hook}", hooks)
                        self.assertIn(f"`{hook}`", block)

    def test_existing_agent_files_are_extended_not_replaced(self):
        tmp = fixture("ts-single")
        (tmp / "AGENTS.md").write_text("# Mine\n\nKeep this.\n")
        (tmp / "CLAUDE.md").write_text("# Claude rules\nBe brief.\n")
        apply(tmp, False, False, 90, True)
        agents, claude = (tmp / "AGENTS.md").read_text(), (tmp / "CLAUDE.md").read_text()
        self.assertTrue(agents.startswith("# Mine\n\nKeep this.\n"))
        self.assertIn("## graphify", agents)
        self.assertTrue(claude.startswith("# Claude rules\nBe brief.\n"))
        self.assertTrue(claude.rstrip().endswith("@AGENTS.md"))
        self.assertEqual([a for a in apply(tmp, False, False, 90, True)["actions"] if a["action"] in ("wrote", "appended")], [])

    def test_second_apply_is_idempotent(self):
        for name in ("ts-single", "mixed-monorepo", "python-single"):
            with self.subTest(name):
                tmp = fixture(name)
                apply(tmp, False, False, 80)
                again = apply(tmp, False, False, 80)
                self.assertEqual([a for a in again["actions"] if a["action"] in ("wrote", "appended")], [])


if __name__ == "__main__":
    unittest.main()
