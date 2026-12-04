# Mixed setup: JavaScript or TypeScript with Python

Applies when `detect.py` reports both `javascript` and `python`, whether they are separate folders (a TypeScript
package next to `services/api`) or share the root. The root has a `package.json`, so it works like the
[node](node.md) setup with the Python projects added. Python tool details are in [python](../python.md).

## Scripts

The root scripts are the same as in [node](node.md), and each aggregator also runs the Python half:

| Script | Runs |
|--------|------|
| `lint` | `run-s -c "lint:*"`: `lint:js` (or `lint:gts` and `lint:types` at the root), `lint:py`, `lint:py-types` |
| `fix`, `test`, `coverage` | `fix:js` + `fix:py`, `test:js` + `test:py`, `coverage:js` + `coverage:py` |
| `dupes` | `jscpd .` over the whole repo |

Each Python script calls every project through its manager, for example `uv run --directory services/api pytest`.
`*` matches one script-name segment, so the Python type check is `lint:py-types`, not `lint:types:py`.

## The hook

Husky, as in [node](node.md), running the steps in [gate](../gate.md). A commit touching either language runs both gates. If
that is too slow, scope hooks with `lint-staged`; that is a later optimization, not part of the default setup. Run the
gate by hand with `npm run lint && npm run dupes && npm run coverage` (use `pnpm run` for pnpm).
