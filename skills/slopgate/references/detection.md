# Reading detect.py output

`detect.py` prints JSON; its keys are self-describing. `notes` holds what the script could not decide, and
`ignore_candidates` is a hint for the ignore step, not a decision.

## Cases that need a human decision

- **A `package.json` in a subfolder and no workspaces**, with or without a root one (a Python repo
  with a `frontend/` folder, for example). The script reports the subfolder in `notes` and configures only the root project, if it has
  a `package.json`, because no root script could reach the subfolder. Ask whether to add workspaces; installing tooling once at the root only works
  with them.
- **A `package.json` plus a `pyproject.toml` in the same folder.** Treated as two projects in a
  monorepo with the JS project at `.`. Root scripts then carry both `lint:gts`/`lint:types`
  and `lint:py`.
- **Python project with only `requirements.txt`.** `apply.py` still writes `ruff.toml` and the
  gate, but dev dependencies need a `pyproject.toml` first. Offer `uv init --bare` and move the
  requirements over, or install into the existing venv by hand.
- **Existing `.eslintrc*`.** Delete it after the flat config is in place; two configs confuse
  editors.
- **Detection is capped at three directory levels** and skips `node_modules`, virtualenvs, `build`,
  `dist`, `coverage` and hidden folders. Deeper projects need to be configured by hand.
