---
name: slopgate
description: Set up opinionated guardrails for any repo, whether a coding agent or a person writes the code. A pre-commit gate blocks lint and type errors, duplicated code, failing tests, and coverage below 90%. Covers TypeScript/JavaScript/Node (gts, ESLint, Prettier, vitest) and Python (ruff, pytest, uv) in single repos, mixed repos and monorepos. Use it when starting a project, inheriting a repo with little enforcement, adding a package or service to a monorepo, or fixing broken or outdated gts, eslint, prettier, ruff, husky or jscpd config. Agents should reach for it when bootstrapping a repo, before writing much code, even if nobody says "guardrails".
---

# slopgate

This skill sets up guardrails for any repo, whether a coding agent or a person writes the code. It has three layers:

1. **Checks.** Format, lint, type check, duplication, tests and coverage. Types count as linting, so the `lint` script (in Python-only repos, the `lint` and `lint-types` hooks) runs format, rules and types in order. Each check is also a script you can run alone.
2. **The gate.** A pre-commit hook runs the checks in order, cheapest first, and blocks the commit when one
   fails. It is the source of truth for quality.
3. **Agent context (when graphify is installed).** graphify builds a map of the codebase and `AGENTS.md` tells any agent to consult it, so
   agents find existing code before writing new code. This layer never blocks anything.

| Check | TypeScript / JavaScript / Node | Python |
|-------|--------------------------------|--------|
| Format | Prettier (inside `gts lint`) | `ruff format --check` |
| Lint | `gts` (ESLint 9 flat config) | `ruff check` |
| Import and export sorting (part of lint) | `eslint-plugin-simple-import-sort` | ruff `I` rule (isort) |
| Types (part of lint) | `tsc --noEmit` as `lint:types` (TypeScript only) | `ty check` (`lint:py-types` in mixed repos, `lint-types` hook in Python-only repos) |
| Duplication | `jscpd` | `jscpd` |
| Tests | vitest | pytest |
| Coverage, 90% by default, test files excluded | vitest + v8 | pytest-cov |
| Gate | Husky | pre-commit framework (Python-only repos) |
| Agent context (if graphify is installed) | graphify + `AGENTS.md` | graphify + `AGENTS.md` |

The gate runs `lint` (format, rules, types), `dupes`, then `coverage` (which runs the tests), then updates the graph when graphify is enabled.

## Workflow

1. **Detect.** Run `python3 scripts/detect.py <repo>` (`scripts/` is in this skill's directory). It reports single repo or monorepo, each
   JS/TS and Python project, the package manager, and which guardrail files already exist. Read
   [detection](references/detection.md) when the output has `notes` or the shape looks wrong.
2. **Load the reference sheets that match.** Read only what applies:
   - Setup, by what `detect.py` found (monorepos are a section in each):
     [node](references/setups/node.md) when only `javascript` is set,
     [python](references/setups/python.md) when only `python` is set,
     [mixed](references/setups/mixed.md) when both are
   - TypeScript project: [typescript](references/typescript.md)
   - Plain JS or Node project: [javascript](references/javascript.md)
   - Python project: [python](references/python.md)
   - Always: [gate](references/gate.md) and [agent-config](references/agent-config.md)
3. **Decide what to ignore.** `detect.py` lists `ignore_candidates`: folders with names that usually hold
   generated or vendored code. Look at them, and at the repo itself (codegen output, vendored libraries,
   migrations, bundled assets), and keep only what nobody edits by hand. Pass each as `--ignore <folder>`, a repo-relative folder
   with no quotes, globs or `..`; lint, duplication, coverage and ruff skip it. Never ignore code people write by hand; the checks exist to
   cover it. See [gate](references/gate.md). graphify turns on by itself when `graphify` is on the PATH. If it isn't, tell the user they can
   install it (`uv tool install graphifyy` or `pipx install graphifyy`) and ask you to run `apply.py` again. It is a
   third-party package installed machine-wide, so the user installs it, never you. Pass `--no-graphify` when the user declines it.
4. **Preview.** Run `python3 scripts/apply.py <repo> --dry-run`. It lists each file it would
   write and which `package.json` scripts it would add. Read its `notes`: they name files it left alone (an existing
   `.ruff.toml`, `eslint.config.js` or `.mjs`, `vitest.config.*`), a `vite.config.*` to merge by hand, and projects it skipped. Existing files are never overwritten
   without `--force`, so show the user a diff for any `skipped-exists` entry and let them choose.
5. **Apply.** Run `apply.py` without `--dry-run`. Then run each shell command in `next_steps` in order, one per call. The last entry is a reminder, not a command.
   They install the latest package versions at that moment, which is intended: the templates
   are tested against current releases, and the reference sheets say where a "latest" is known
   to break.
6. **Calibrate and verify.** On a repo with existing code, run the fix command first (the `fix` script, or for
   Python-only repos the auto-fix line in the `Commands` section of `AGENTS.md`): the sorting and format rules will
   flag files that were never sorted. Report how many files it changed. Then run the checks listed in the
   `Commands` section of `AGENTS.md`: lint, tests, coverage and dupes. Coverage targets 90%; if the project
   starts below that, set the threshold to its floor and say so (see [gate](references/gate.md)). Finally, make a
   test commit to confirm the hook blocks a deliberate lint error and passes a clean one.
7. **Agent context.** `apply.py` always writes a `Commands` section to `AGENTS.md` and makes `CLAUDE.md` import it. When graphify is on, it also adds the graphify rules
   to `AGENTS.md` and a graph update to the gate. See [agent-config](references/agent-config.md).

## Rules of thumb

- **Trust the tests over memory.** gts changed a lot between 6 and 7 (ESLint 8 to 9, flat
  config, typescript-eslint 5 to 8). Advice found online or in older repos often no longer
  applies. If a config error looks like a version-pinning problem, check
  [typescript](references/typescript.md) before pinning anything.
- **Respect what's there.** Keep the repo's package manager (the `packageManager` field wins, then `pnpm-workspace.yaml`, then the lockfile), its existing
  `tsconfig`, and its test files. Default to npm for JS and uv for Python only when nothing
  says otherwise. The script generates commands for npm, pnpm, uv and poetry. For yarn, bun, pipenv or pdm it
  writes nothing for that project and says so in `notes`; set those up by hand. The test suite covers npm and uv fully, plus poetry and pnpm apply output.
- **Additive changes.** Merge scripts, don't replace them. When an existing script has the same
  name but a different command, keep it and tell the user.
- **Report deviations.** Say which files were written, which were skipped, and any threshold or
  config you tuned away from the template, so the user can review one summary.
