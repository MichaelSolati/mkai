# Node setup: JavaScript and TypeScript only

Applies when `detect.py` reports `javascript` and no `python`. Tool details are in
[typescript](../typescript.md) and [javascript](../javascript.md).

## Scripts

Every command is a `package.json` script, so a person or an agent never has to guess:

| Script | What it does |
|--------|--------------|
| `lint` | Format, lint rules, import sorting and types, in order (`lint:*` sub-scripts: `lint:gts`, then `lint:types` for TypeScript) |
| `fix` | `gts fix`, the auto-fixers |
| `test` | `vitest run --passWithNoTests`, for quick feedback while developing |
| `coverage` | `vitest run --coverage`, enforcing the threshold. This is the tests step of the gate |
| `dupes` | `jscpd .` duplicate scan |

`lint` is `run-s -c "lint:*"` from `npm-run-all2`. Scripts run one at a time in `package.json` order, so output never
interleaves and the cheap `lint:gts` runs before `lint:types`. `-c` (`--continue-on-error`) keeps going after a
failure, so one run shows every problem, and the command still exits 1. Quote the glob so the shell never expands it;
`apply.py` already escapes the quotes in `package.json`.

## The hook

`.husky/pre-commit` runs the steps in [gate](../gate.md) through `<package manager> run`, and stops at the first failure. It tests the
working tree, not only the staged files.

Husky 9 hooks need no `husky.sh` header. The `prepare` script (`husky`) points git's `core.hooksPath` at `.husky/_`.
**`npm install -D <package>` does not run `prepare`**, so after the first install run `npm run prepare` once; a fresh
clone gets it from `npm install`. A git repo must exist first, or husky skips setup silently.

Run the gate by hand with `npm run lint && npm run dupes && npm run coverage` (use `pnpm run` for pnpm).

## Monorepo (npm or pnpm workspaces)

- Tooling installs **once at the root** (`gts`, `typescript`, `vitest`, `npm-run-all2`, `jscpd`, `husky`). Workspaces
  inherit it through hoisting, so no workspace needs its own devDependencies.
- Each workspace gets its own `eslint.config.cjs`, `.prettierrc.cjs` and `vitest.config.mjs`, plus a `tsconfig.json` when it has none, because
  gts resolves `./tsconfig.json` relative to where it runs and workspaces differ (React, Vite, `"type": "module"`).
- One `.jscpd.json` and one `.husky/pre-commit` at the root.
- Each workspace defines `lint` (which includes its `lint:types`), `fix`, `test` and `coverage`. The root fans out:

  ```json
  "lint:js": "npm run lint --workspaces --if-present",
  "lint": "run-s -c \"lint:*\""
  ```

  Same for `fix`, `test` and `coverage`. `--if-present` lets workspaces without the script (a docs package) be skipped.
  A `lint:*` glob only works if every suffix is a real target, so don't add unrelated `lint:foo` scripts at the root.
- pnpm fans out with `pnpm -r --if-present run X` and installs with `pnpm add -D -w`. `apply.py` writes both, and the test
  suite covers both. yarn and bun repos aren't configured: the script says so in `notes`.
- A workspace that needs a different major version of a tool (say an old gts) should not be forced onto the root
  version. Give it its own devDependency and call out the exception in the summary.
