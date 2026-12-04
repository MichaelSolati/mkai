# JavaScript and Node (no TypeScript)

Use gts here too, so a repo with both kinds of code needs one set of rules. It applies the same
ESLint recommended rules and Prettier settings as it does to TypeScript. The sample repo is an ESM
package (`"type": "module"`); CommonJS sources are not covered by the test suite.

## What differs from TypeScript

- **Sorting and `.mjs`.** Imports and exports are sorted as in TypeScript, and `.mjs` and `.cjs` sources are linted too (see [typescript](typescript.md)).
- **No `tsc` step.** There is no `lint:types` script, so `lint` is a single check.
- **Node globals.** gts declares Node globals only for its own config files, so `process`,
  `console` and friends trip `no-undef` in application code. The JS template adds
  `globals.node` and `apply.py` installs the `globals` package.
- **No typed rules.** gts applies typescript-eslint and `parserOptions.project` to `.ts`/`.tsx`
  only, so no tsconfig is needed.
- **No React rules.** A JavaScript project that depends on `react` still gets this template, without the react
  plugins. Add them by hand (see React in [typescript](typescript.md)).
- **Config files are `.cjs`** for the same reason as in [typescript](typescript.md): `gts` is
  CommonJS and breaks under `"type": "module"`.

## Tests

vitest handles ESM and CommonJS sources. It finds tests in `test/**/*.test.*` and `src/**/*.test.*` (`ts`, `tsx`,
`js`, `mjs`). Edit the `include` globs in `vitest.config.mjs` if the repo names or places tests differently.

A project with both `.ts` and `.js` files is detected as TypeScript and gets the TypeScript
template, which has no Node globals for the `.js` files. Add the `globals.node` block from
`assets/javascript/eslint.config.cjs` if `no-undef` fires on them.
