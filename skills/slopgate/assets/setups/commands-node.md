<!-- slopgate:commands -->
## Commands

Run these before committing. The pre-commit hook runs `lint`, `dupes` and `coverage` and blocks the commit if one fails.

- `__PM__ run lint`: format, lint rules, import sorting and types. It reports every failure.
- `__PM__ run fix`: auto-fix formatting, import order and fixable lint errors.
- `__PM__ run test`: tests only.
- `__PM__ run coverage`: tests with the coverage threshold.
- `__PM__ run dupes`: duplicate-code scan.
