# Python with ruff and pytest

Checked against ruff 0.16 and uv on Python 3.12; the templates stay compatible with 3.10.

## Config

`ruff.toml` at the repo root covers the whole repo; the template is `assets/python/ruff.toml`. It selects pycodestyle
(E, W), pyflakes (F), isort (I), pep8-naming (N), pyupgrade (UP), bugbear (B), simplify (SIM) and Ruff's own (RUF).
`target-version` is left out so ruff reads `requires-python` from `pyproject.toml`. If `.ruff.toml` already exists, `apply.py`
does not write `ruff.toml`, because ruff loads `.ruff.toml` first. It adds a note; merge the rule sets from
`assets/python/ruff.toml` into it by hand. The commands, the hook and how to
run the gate by hand are in [python setup](setups/python.md).

## Import sorting

Ruff's `I` rule is the isort equivalent and is already in `ruff.toml`. `ruff check` fails on unsorted imports
(`I001`), and `ruff check --fix` repairs them. `RUF022` does the same for `__all__`, which is Python's
export list.

## Typechecking with ty

`ty` (from the makers of ruff and uv) runs in its default mode, which reports real type errors without
demanding annotations everywhere. That suits repos that start with little tooling. It respects
`.gitignore`, so `.venv` and caches are skipped. To tighten it later, add rules under `[tool.ty]` in
`pyproject.toml`. `pyright` and `mypy` also work and catch the same errors in the sample repos, so a
repo that already uses one should keep it and point the `ty check` command at it.

## Things that bite

- **Import errors under pytest.** If `tests/` can't import the package, add
  `[tool.pytest.ini_options] pythonpath = ["."]` (or `["src"]` for a src layout) to
  `pyproject.toml`.
- **Coverage scope.** `--cov` with no argument measures everything under the project folder, which
  would include the tests. The `.coveragerc` that `apply.py` writes omits them; add more `omit`
  patterns for scripts or generated code that should not count.
- **Other managers.** Poetry gets `poetry -C <path> run`. pipenv and pdm projects are skipped with a note, and need
  ruff, pytest and ty added by hand.
