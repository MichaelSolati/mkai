# Michael Solati's skills

Agent skills I build and use across Claude Code, Cursor, Codex, and other coding agents.

## Install

Install with the [Vercel skills CLI](https://github.com/vercel-labs/skills):

```bash
# Browse and pick skills interactively
npx skills add MichaelSolati/skills

# Install one skill globally
npx skills add MichaelSolati/skills --skill slopgate -g
```

Skills are grouped into per-domain plugins in `.claude-plugin/marketplace.json`, so `npx skills ls -g` organizes them by domain and Claude Code can add this repo as a plugin marketplace.

## Skills

### Engineering (`michaelsolati-engineering`)

- [docdocgoose](skills/engineering/docdocgoose/README.md) — Reviews comments, docstrings, and Markdown in a change set, cutting what restates the code and fixing what has drifted.
- [slopgate](skills/engineering/slopgate/README.md) — Sets up pre-commit guardrails (format, lint, types, duplication, and 90% test coverage) for TypeScript, JavaScript, and Python repos.

### Productivity (`michaelsolati-productivity`)

- [obsidian](skills/productivity/obsidian/README.md) — Reads, searches, and updates an Obsidian vault through the Local REST API plugin.

### Writing (`michaelsolati-writing`)

- [antislop](skills/writing/antislop/README.md) — Strips generic AI writing patterns, banned vocabulary, and filler from prose.
- [google-docs-style](skills/writing/google-docs-style/README.md) — Applies the Google Developer Documentation Style Guide to chat replies, docs, and commit messages.

More skills are being migrated over from the `legacy` branch.

## Development

### Adding a skill

Skills live under `skills/<domain>/<skill>/`, where each domain maps to a `michaelsolati-<domain>` plugin in `.claude-plugin/marketplace.json`:

- `SKILL.md` is required. Frontmatter `name` must match the folder name, and `description` must be at most 1024 characters.
- Add `./<skill>` under its domain in `.claude-plugin/marketplace.json`. CI verifies the manifest matches `skills/`.
- Add the skill to the catalog in this `README.md` under its domain section.
- Every file in `references/` must be reachable from `SKILL.md`, and relative Markdown links and anchors must resolve.
- `tests/run.sh` is optional. When present, CI runs it using the `PYTHON` environment variable (Python 3.10).
- `tests/ci.json` is optional. Without it, CI runs on Ubuntu only; set `{"os": [...]}` to add other runners.

### Running checks locally

CI lives in `.github/workflows/test.yml` and scopes checks and tests to changed skills (changes under `.github/` or `.claude-plugin/` run everything). Branch protection requires the `ci-ok` check.

```bash
python3 .github/scripts/check_skills.py
python3 .github/scripts/test_ci_scripts.py
uvx --from "git+https://github.com/agentskills/agentskills#subdirectory=skills-ref" skills-ref validate skills/<domain>/<skill>
bash skills/<domain>/<skill>/tests/run.sh
lychee --offline --include-fragments --extensions md skills/<domain>/<skill>
```
