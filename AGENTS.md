# AGENTS.md

Instructions for coding agents working in `MichaelSolati/skills`.

## Repository layout

- `skills/<domain>/<skill>/` — Every skill lives under a domain folder (for example, `engineering`, `productivity`, `writing`). Never place a skill directly under `skills/<skill>/`.
- `.claude-plugin/marketplace.json` — Maps each domain folder to a `michaelsolati-<domain>` plugin. CI requires a 1-to-1 match with `skills/`.
- `.github/scripts/` — Discovery (`discover.py`), validation (`check_skills.py`), and their tests (`test_ci_scripts.py`).
- `.github/workflows/test.yml` — Scoped CI workflow. No workflow edit is needed when adding a skill.

## Adding or renaming a skill

1. **Create the folder at `skills/<domain>/<skill>/`.**
   - Pick an existing domain when one fits, or create a new lowercase kebab-case domain folder.
   - Skill folder names must be unique across all domains because `npx skills` installs skills globally by name.
2. **Add `SKILL.md`.**
   - Frontmatter `name` must match the folder name.
   - Frontmatter `description` is required and must be at most 1024 characters.
   - Every file in `references/` must be reachable from `SKILL.md` (directly or through another reference file).
   - Relative Markdown links and heading anchors must resolve.
3. **Add `README.md` inside the skill folder.**
   - Include a short summary and install command: `npx skills add MichaelSolati/skills --skill <skill>`.
4. **Register the skill in `.claude-plugin/marketplace.json`.**
   - For an existing domain, add `"./<skill>"` (sorted alphabetically) to that domain's `skills` array.
   - For a new domain, add a plugin entry with `"name": "michaelsolati-<domain>"`, `"description"`, `"source": "./skills/<domain>"`, `"strict": false`, and `"skills": ["./<skill>"]`.
   - Every `source` and `skills` entry must start with `./` so `npx skills` populates `pluginName`.
5. **Update the root `README.md`.**
   - Add (or rename) the skill's bullet under its domain heading under `## Skills`, linking to `skills/<domain>/<skill>/README.md` with a one-line description.
   - If you added a new domain, add a ``### <Domain> (`michaelsolati-<domain>`)`` subsection in alphabetical order.
6. **Add tests if the skill has scripts or behavioral checks.**
   - Put the entry point at `skills/<domain>/<skill>/tests/run.sh`. Read the interpreter from `${PYTHON:-python3}` and stay compatible with Python 3.10.
   - Add `tests/ci.json` with `{"os": [...]}` only when the skill needs runners beyond `ubuntu-latest`.

## Writing style

Follow the repo's own `google-docs-style` and `antislop` conventions for docs, READMEs, comments, and PR descriptions: active voice, sentence case headings, second person for instructions, and no filler.

## Verification before committing

Run the checks that apply to your change:

```bash
python3 .github/scripts/check_skills.py
python3 .github/scripts/test_ci_scripts.py
uvx --from "git+https://github.com/agentskills/agentskills#subdirectory=skills-ref" skills-ref validate skills/<domain>/<skill>
bash skills/<domain>/<skill>/tests/run.sh
lychee --offline --include-fragments --extensions md skills/<domain>/<skill>
```
