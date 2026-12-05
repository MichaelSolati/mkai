# The pre-commit gate

## Scripts and hooks

The commands, the hook and how to run the gate by hand depend on the repo's layout. Read the file that matches:
[node](setups/node.md), [python](setups/python.md) or [mixed](setups/mixed.md). They all run the same steps, cheapest
first, and the first three block the commit:

1. `lint`: format, lint rules, import sorting and types (Python-only repos run types as the separate `lint-types` hook)
2. `dupes`
3. `coverage`: runs the tests, so a separate `test` step would run them twice
4. `command -v graphify >/dev/null 2>&1 && graphify update . && git add graphify-out || true`: refreshes the map and
   stages it. It is skipped silently when graphify is not installed, so it can never block a commit. Added only when graphify is
   installed or you pass `apply.py --graphify`.

Every setup also gets a `Commands` section in `AGENTS.md`, written from `assets/setups/commands-*.md`, so an agent finds
the exact commands without reading these files.

## jscpd (`.jscpd.json`)

- `minTokens: 100` and `minLines: 15` filter structural boilerplate.
- `threshold: 5` fails the commit when more than 5% of all analyzed lines are duplicated. The percentage is overall, not per language, so a small duplicated area in a large repo can pass.
- Lockfiles, `.git`, `node_modules`, build output and `.venv` must stay ignored or they flood the
  report. The template already lists them.

## Coverage threshold

The broad goal is **90%** on lines, functions, branches and statements (vitest) and on the total
(pytest-cov). `apply.py` writes 90 by default; pass `--coverage-threshold N` (0 to 100) to change it.

1. Install everything and run `coverage`.
2. If the baseline is at or above 90, leave the threshold at 90. A little headroom keeps one
   small change from blocking a commit, and a threshold set to the exact baseline (say 100)
   turns every new untested line into a failed commit.
3. If the baseline is below 90, set each threshold to the floor of the baseline so the gate
   passes today, and tell the user how far the project is from the goal. Ratcheting up is theirs
   to schedule.

Thresholds live in `vitest.config.mjs` for JS/TS and in `--cov-fail-under=N` for Python.

## Tests are never measured

Coverage of test files is noise: it inflates the number and hides untested source. Each
language excludes them explicitly, so a test file that lives somewhere unexpected is still skipped:

- **vitest:** `include: ['src/**']` plus an `exclude` for `*.test.*`, `*.spec.*`, `test/`, `tests/`,
  `__tests__/` and `.d.ts` files, in `vitest.config.mjs`.
- **Python:** a `.coveragerc` in each Python project omits `tests/`, `test/`, `test_*.py`, `*_test.py`,
  `conftest.py` and `.venv/`. coverage reads it from the directory pytest runs in, and the root
  scripts run through the project's manager (`uv run --directory <project>` or `poetry -C <project> run`), so that is the project folder.
- **jscpd:** already ignores `tests/` and `test/`.

The end-to-end run fails if a test file shows up in either coverage report.

## Ignored folders

The templates already skip `node_modules`, build output, caches, lockfiles and `.venv`. Generated or vendored code
that lives in the repo is repo-specific, so the agent decides. `detect.py` reports `ignore_candidates` as a hint only
(`generated`, `migrations`, `vendor`, `public`, `.angular` and similar). Ignore a folder when nobody edits it by hand;
a folder that merely has a suggestive name stays checked.

`apply.py --ignore <repo-relative path>` (repeatable) adds the path to every tool. Use a folder inside a project, such as
`packages/web/src/generated`. A trailing `/` or `/**` is dropped. `apply.py` rejects absolute paths, `..`, quote
characters and other globs. A whole workspace only reaches jscpd, ruff and `.coveragerc`, not ESLint, vitest or tsconfig.
To skip a whole project, leave it out of `workspaces`.

- **ESLint:** the path is added to the existing `ignores` list in each project's `eslint.config.cjs` that contains it.
- **vitest:** `coverage.exclude` in that project's `vitest.config.mjs`.
- **jscpd:** `ignore` in `.jscpd.json`.
- **ruff:** `extend-exclude` in `ruff.toml`.
- **pytest-cov:** `omit` in the `.coveragerc` of each Python project that contains the path.

`tsc` and `ty` don't read these. `apply.py` writes `exclude` into a `tsconfig.json` it creates, and prints a note
for an existing tsconfig or `[tool.ty]`; add the paths by hand if generated code fails the type check. Re-running `apply.py` with more `--ignore` paths leaves existing
config files alone, so the new paths are not added unless you pass `--force`. `--force` rewrites them and also replaces any `package.json` script of the same name, so edit the
lists by hand if you have customized them.

## Housekeeping `apply.py` handles

- `.gitignore` gets `node_modules/` and `coverage/` (JavaScript), `build/` and `dist/` (TypeScript), and `.venv/`,
  `__pycache__/`, `.pytest_cache/`, `.ruff_cache/` and `.coverage` (Python). Without `build/`, `tsc --noEmit` leaves `build/tsconfig.tsbuildinfo` behind and it shows up as a
  modified tracked file after the first commit.
- A git repo must exist before installing, or husky skips setup silently.
