# Agent context

The third layer never blocks a commit. It helps agents find existing code before writing new code, which supports the
duplication check. `apply.py` turns it on when `graphify` is installed and leaves it out otherwise. `--graphify` and
`--no-graphify` override the check.

## graphify

A knowledge graph at `graphify-out/` lets an agent answer codebase questions without browsing raw source.

- `apply.py` adds a graph update to the pre-commit gate. It reads the AST only, takes about a second
  and costs no API calls. The step stages `graphify-out/` so the map is committed with the code, and it
  is skipped when graphify is not installed.
- graphify is a third-party package that installs machine-wide. The user installs it once per machine
  (`uv tool install graphifyy` or `pipx install graphifyy`). When it is missing,
  `notes` say how to install it, and the user can ask for another `apply.py` run afterward.
- `graphify-out/` is already in the jscpd ignore list.

## AGENTS.md

Every setup gets a `Commands` section from `assets/setups/commands-{node,python,mixed}.md`, with the exact commands for that
repo's layout.

`AGENTS.md` at the repo root holds the rules from `assets/shared/agents-md-graphify.md`, so any agent
that reads `AGENTS.md` (Codex, Cursor, Copilot and others) gets them. They tell the agent to run
`graphify query` before browsing source and `graphify update .` after changes.

Claude Code reads `CLAUDE.md`, not `AGENTS.md`, so `apply.py` creates a `CLAUDE.md` containing only
`@AGENTS.md`. If either file already exists, `apply.py` appends its block only when that block is missing and never
rewrites existing text. It leaves `CLAUDE.md` alone when it is a symlink to `AGENTS.md` or already imports it.
