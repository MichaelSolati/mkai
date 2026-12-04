# mkai

Skills for coding agents, installable with the [Vercel skills CLI](https://github.com/vercel-labs/skills).

```bash
npx skills add MichaelSolati/mkai
```

Skills are being migrated here one at a time. The previous profile-loader version lives on the `legacy` branch.

## Adding a skill

Each skill is a folder under `skills/`:

- `SKILL.md` is required. Its frontmatter `name` must match the folder name, and `description` must be present and at most 1024 characters.
- `tests/run.sh` is optional. If it exists, CI runs it and a non-zero exit fails the build. It reads the Python to use from the `PYTHON` environment variable.
- `tests/ci.json` is optional. Without it, CI runs on Ubuntu only. Set `os` to opt into additional or different operating systems, for example `{"os": ["ubuntu-latest", "macos-latest", "windows-latest"]}`. CI tests on Python 3.10 only, the oldest version the skills support.

Every file in a skill's `references/` folder must be reachable from `SKILL.md`, directly or through another reference file.

Relative links in a skill's Markdown files must resolve. Links inside code spans and code blocks are ignored.

## Testing

CI is `.github/workflows/test.yml`. It finds skills by convention, so a new skill needs no workflow change. Require the `ci-ok` check in branch protection: it passes only when every skill and every matrix entry passes.

Run the same checks locally:

```bash
python3 .github/scripts/check_skills.py
python3 .github/scripts/test_ci_scripts.py
bash skills/obsidian/tests/run.sh
```
