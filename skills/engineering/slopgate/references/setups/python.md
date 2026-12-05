# Python setup: no package.json

Applies when `detect.py` reports `python` and no `javascript`. A Python-only repo has no `package.json`, so nothing
here is an npm script. Tool details are in [python](../python.md).

## Commands

Every command runs through the project's manager (`uv run --directory <path> …`, or `poetry -C <path> run …`), so ruff,
ty and pytest only need to be dev dependencies. A bare `ruff` works only on machines that happen to have it installed globally. Projects that use pipenv or pdm are
skipped with a note.

| Check | Command, per project |
|-------|----------------------|
| Lint and format | `ruff check .` and `ruff format --check .` |
| Types | `ty check` |
| Tests | `pytest` |
| Coverage | `pytest --cov --cov-fail-under=90` |
| Fix | `ruff check --fix .` and `ruff format .` |
| Duplication | `npx --yes jscpd@5 .` (needs Node) |

`ruff format --check` is part of lint, so unformatted code fails the gate instead of waiting for someone to run the fixer.

## The hook

The pre-commit framework runs `.pre-commit-config.yaml`, with one local hook per check: `lint` (ruff), `lint-types` (ty),
`dupes` and `coverage`, plus `graphify` when graphify is installed or you pass `--graphify`. Unlike Husky, it stashes unstaged changes and tests exactly what is staged, and it runs every hook
and reports all failures.

`uv add --dev pre-commit` then `uv run pre-commit install` activates it, so nothing depends on a global install.
For poetry, use `poetry -C <path> add --group dev pre-commit` and `poetry -C <path> run pre-commit install`. A git
repo must exist first. A missing `uv` on `PATH` fails the commit instead of skipping the hook.

Run the gate by hand with `uv run pre-commit run --all-files`, or one hook with
`uv run pre-commit run <lint|lint-types|dupes|coverage> --all-files`. The same command works in CI.

## Several Python projects

The projects can live anywhere under the root (`services/api`, `services/worker`). Each gets its own `.coveragerc`, and
the hooks run each command once per project. `ruff.toml`, `.jscpd.json` and `.pre-commit-config.yaml` live at the root.
Run `uv run --project <first-project> pre-commit …` so the working directory stays at the repo root, where the config is.
