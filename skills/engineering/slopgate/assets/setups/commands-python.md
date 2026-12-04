<!-- slopgate:commands -->
## Commands

Run these before committing. The pre-commit hook runs the same checks and blocks the commit if one fails.

- `__PRECOMMIT__ run --all-files`: the whole gate (lint, types, duplication, tests with coverage).
- `__PRECOMMIT__ run <hook> --all-files`: one check, where `<hook>` is `lint`, `lint-types`, `dupes` or `coverage`.
- `__FIX__`: auto-fix lint errors and formatting.
- `__TEST__`: tests only.
