# TypeScript and TSX with gts

Everything here was checked against **gts 7.0.0** (ESLint 9, typescript-eslint 8, Prettier 3) on
Node 24. Re-run `tests/run.sh` with `SLOPGATE_E2E=1` when gts ships a new major.

## Files

`apply.py` writes `eslint.config.cjs`, `.prettierrc.cjs`, `vitest.config.mjs` and, when the project has no `tsconfig*.json`, a `tsconfig.json`
that extends `gts/tsconfig-google.json` with `skipLibCheck: true`. For React it also sets `jsx: react-jsx`, adds the DOM
libs (`lib`: `ES2023`, `DOM`, `DOM.Iterable`) and includes `test/**/*.tsx`. Extend it through the
package name, not a relative `node_modules/gts/...` path: in a monorepo gts is hoisted to the root and the relative path breaks. It skips `vitest.config.mjs`, with a note, when a
`vitest.config.ts`, `.js` or similar already exists, because vitest loads only one. When a `vite.config.*` exists, it
writes `vitest.config.mjs` and notes that vitest stops reading the Vite config, so merge its plugins, aliases and test
environment into `vitest.config.mjs`. The scripts are listed in
[node setup](setups/node.md).

`lint:gts` and `fix` pass an explicit glob (`"**/*.{ts,tsx,js,jsx,mjs,cjs,mts,cts}"`). `gts lint` alone
only looks at `ts`, `tsx`, `js` and `jsx`, so `.mjs`, `.cjs`, `.mts` and `.cts` sources, such as a Vite config,
would never be linted or sorted. Keep the quotes: the shell must not expand the braces.

## Import and export sorting

`eslint-plugin-simple-import-sort` runs as two errors in every template: `simple-import-sort/imports` and
`simple-import-sort/exports`. It groups imports (side effects, Node builtins and packages, then relative
paths) with a blank line between groups, sorts the names inside the braces, and sorts `export … from`
statements. Side-effect imports keep their relative order, so `import 'zone.js'` stays first. It only
touches imports and exports, so it can't change runtime behavior. `npm run fix` repairs everything it flags.
Prettier handles the spacing the plugin leaves alone.

## An existing `eslint.config.*`

ESLint 9 loads `eslint.config.js`, then `.mjs`, then `.cjs`, and the TypeScript variants after that (checked on 9.39.5). When a repo
already has a `.js` or `.mjs` config, `apply.py` does not write `eslint.config.cjs`, because ESLint would ignore it. It
reports the file as `skipped-exists` and adds a note. Merge `...require('gts')` (or the equivalent import), the
sorting rules and, for React, the react plugins into the existing file by hand.

## Why `.cjs`

gts is CommonJS. `gts init` writes `eslint.config.js` and `.prettierrc.js` with `require()`, and
those crash with `module is not defined in ES module scope` whenever the workspace has
`"type": "module"`. gts also lints its own `.js` config files as CommonJS, so switching them to
ESM `import` just moves the failure into the lint run. Naming the files `.cjs` works for both
module types.

Avoid `gts init` on an existing repo. It pins `typescript` to `^5.6.3`, adds `pretest`/`posttest`
scripts that conflict with the gate, and writes the `.js` configs above. `apply.py` writes the
files directly.

## Pin TypeScript below 6.1

`typescript@latest` is 7.x, and typescript-eslint 8.74 (what gts 7 ships) declares support for
`>=4.8.4 <6.1.0`. With TypeScript 7 installed, `gts lint` crashes while loading. `apply.py`
installs `"typescript@>=5 <6.1"`, which resolves to 6.0.x today and passes the sample repos. Lift the cap only after a typescript-eslint release widens
that range and the sample-repo run passes.

## Gotchas from the old setup, rechecked

| Old advice | Status on gts 7 |
|------------|-----------------|
| Pin `@typescript-eslint/*` to 5.62.0 | **Obsolete.** gts bundles typescript-eslint 8. Pinning 5.x now causes the conflicts it used to prevent. Remove old pins. |
| Use `.eslintrc.cjs` | **Replaced.** Flat config: `eslint.config.cjs`. Delete any `.eslintrc*`. |
| `.prettierrc.js` with `import … with {type: 'json'}` | **Replaced.** Use `.prettierrc.cjs` with `require`. |
| Turn off `n/no-extraneous-import` and friends | **Obsolete.** gts registers `eslint-plugin-n` but enables none of those rules. |
| `parserOptions.project` differs by workspace | **Still true.** gts hardcodes `./tsconfig.json`. See below. |
| React needs extra plugins | **Still true.** See below. |
| `skipLibCheck: true` | Kept in the template as cheap insurance against bad `.d.ts` files. |

## Several tsconfigs (Vite-style)

gts reads only `./tsconfig.json`. A Vite project's `tsconfig.json` is a solution file
(`"files": []` plus references), so typed linting finds no files and reports `parserServices`
errors that look like type errors but are config errors. List every tsconfig that includes source
in `parserOptions.project`:

```js
languageOptions: {parserOptions: {project: ['./tsconfig.app.json', './tsconfig.node.json']}},
```

`apply.py` does this for React projects with `tsconfig.app.json`. `tsc --noEmit` alone checks
nothing on a solution tsconfig, so it generates `tsc --noEmit -p <each>` for those projects.

## React

gts has no React awareness. For a project that depends on `react`, `apply.py` uses
`eslint.config.react.cjs` and installs `eslint-plugin-react` and `eslint-plugin-react-hooks`. It
turns off `react/react-in-jsx-scope` (not needed since React 17) and `react/prop-types`
(TypeScript covers it).

## ESLint versions

gts 7 depends on ESLint `^9`. Adding a top-level `eslint@latest` (10.x) beside it did not break
`gts lint` in the sample repos, but `eslint-plugin-react` does not list ESLint 10 as a supported
peer yet. Don't add ESLint to the project's own dependencies unless something needs it; let gts
own it.
