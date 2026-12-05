# slopgate

Opinionated guardrails for any repo, whether a coding agent or a person writes the code: a pre-commit gate that blocks lint errors, duplicated code, failing tests and low coverage.
It handles single repos and monorepos in TypeScript, JavaScript/Node and Python.

## Install

```bash
npx skills add MichaelSolati/skills --skill slopgate
```

## What it sets up

Three layers: checks (format, lint, import sorting, types, duplication, tests, coverage), a pre-commit gate that
runs them on every commit, and an optional graphify map (set up when graphify is installed) plus `AGENTS.md` for agents. The tools per language, the gate order
and the workflow are in [SKILL.md](SKILL.md). `scripts/detect.py` reads the repo, `scripts/apply.py` writes the
config from `assets/`, and `references/` documents the environment quirks the tools need worked around. Package managers: npm and pnpm for JavaScript, uv and poetry for Python.

## Test

```bash
bash tests/run.sh                  # offline: detect and apply on the sample repos
SLOPGATE_E2E=1 bash tests/run.sh   # also installs the latest tooling and runs the gate
```

The end-to-end run needs network, Node, npm, git and uv. Pass `SLOPGATE_EXTRA="eslint@latest"`
to install an extra package after the default set, to try a newer release before changing the
templates.
