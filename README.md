# skills

Skills for coding agents, installable with the [Vercel skills CLI](https://github.com/vercel-labs/skills).

```bash
npx skills add MichaelSolati/skills
```

Skills are being migrated here one at a time. The previous profile-loader version lives on the `legacy` branch.

## Adding a skill

Skills live under domain folders (`skills/<domain>/<skill>/`), where each domain maps to a `michaelsolati-<domain>` plugin in `.claude-plugin/marketplace.json`:

- `SKILL.md` is required. Its frontmatter `name` must match the folder name, and `description` must be present and at most 1024 characters.
- Register the skill (`./<skill>`) under its domain's plugin entry in `.claude-plugin/marketplace.json`. CI checks that the manifest matches the skills on disk.
- `tests/run.sh` is optional. If it exists, CI runs it and a non-zero exit fails the build. It reads the Python to use from the `PYTHON` environment variable.
- `tests/ci.json` is optional. Without it, CI runs on Ubuntu only. Set `os` to opt into additional or different operating systems, for example `{"os": ["ubuntu-latest", "macos-latest", "windows-latest"]}`. CI tests on Python 3.10 only, the oldest version the skills support.

Every file in a skill's `references/` folder must be reachable from `SKILL.md`, directly or through another reference file.

Relative links and heading anchors in a skill's Markdown files must resolve. Links inside code spans and code blocks are ignored.

## Testing

CI is `.github/workflows/test.yml`. It finds skills by convention under `skills/<domain>/<skill>/`, so a new skill needs no workflow change. On pull requests and pushes to `main`, `dorny/paths-filter` and `.github/scripts/discover.py` limit both checks and tests to skills with changed files (changes under `.github/` or `.claude-plugin/`, or manual runs, check and test every skill). Skill frontmatter is validated with `skills-ref`, relative Markdown links and heading anchors are checked offline with `lychee`, and reference reachability plus `.claude-plugin/marketplace.json` sync are checked by `.github/scripts/check_skills.py`. Require the `ci-ok` check (`re-actors/alls-green`) in branch protection: it passes only when `discover` and every scheduled `check` and `test` job pass.

Run checks locally for a skill:

```bash
python3 .github/scripts/check_skills.py
python3 .github/scripts/test_ci_scripts.py
uvx --from "git+https://github.com/agentskills/agentskills#subdirectory=skills-ref" skills-ref validate skills/<domain>/<skill>
bash skills/<domain>/<skill>/tests/run.sh
```

To check relative Markdown links locally, install `lychee` and run `lychee --offline --include-fragments --extensions md skills/<domain>/<skill>`.
