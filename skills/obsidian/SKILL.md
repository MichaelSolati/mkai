---
name: obsidian
description: "Query and manage an Obsidian vault through the Local REST API plugin. Use when saving knowledge, loading project context, checking vault health, reading or writing notes, searching, capturing brain entries (decisions, patterns, mistakes, questions, learnings), or running vault maintenance. Don't use for general file operations, non-Obsidian markdown files, or when Obsidian isn't running."
allowed-tools:
  - Bash
  - Read
---

# Obsidian skill

Run the script with Python 3.10 or later. It uses only the standard library, so there's nothing to install or build.

```
python3 <skill-dir>/scripts/obsidian.py <command>
```

`<skill-dir>` is the folder that contains this `SKILL.md`. Use its absolute path. The examples below shorten the command to `obsidian.py`.

## Set up and the API key

Run `setup` first. It checks the key, the TLS certificate, and the connection, and it prints the fix for anything that fails.

The API key lives outside the skill folder, in `~/.config/obsidian-skill/`. You never pass it as an argument. A usage error exits 2 and does not repeat what was typed.

The global `--url <base-url>` flag (before the command) overrides the `url` setting for one run. Plain `http://` works only for a loopback host (`127.0.0.1`, `localhost`, `::1`); the skill refuses it for any other host so the key never crosses the network in clear text.

If a command exits with code 4 and `"error": "no_api_key"`, do the following:

1. Stop. Don't look for, guess, or write the key yourself.
2. Tell the user to copy the key from **Obsidian > Settings > Community plugins > Local REST API**.
3. Ask the user to run this command themselves, so the key stays out of the chat: `! python3 <skill-dir>/scripts/obsidian.py auth set`
4. Run `setup` again to confirm.

Never ask the user to paste the key into the conversation, and never put it in a command line or a file.

| Exit code | Meaning | What to do |
|---|---|---|
| 1 | Any other error, such as a bad path, a refused write, or a bad setting. | An error that comes from Obsidian, such as HTTP 404 or 500, prints JSON `{"error": "..."}` on stderr. Refused input (a collision, a bad path, an empty name, an ambiguous heading) prints a plain message, and so do `relate` and `refresh-links` when they can't update `related:` (`Failed to update related: ...`). `hooks` prints `Error: ...` and `setup` prints a plain-text `[OK]`/`[!!]` report. `folder-move`, `folder-rename`, and `folder-delete` exit 1 when only part of the work happened: they finish what they can, list each file that failed (and each note whose links they couldn't update) on stderr, and say to run the same command again. Read it and fix the cause. Running again finishes the files that did not move or delete. A note whose links could not be updated needs a hand edit, which stderr says; a rerun does not fix it. A 3xx answer from Obsidian (the skill never follows redirects and ignores proxy environment variables, so the key stays on that host), a `config.json` that is not valid JSON or not UTF-8 text (the skill will not overwrite it), and a config folder it cannot write to also exit 1 and print JSON `{"error": "..."}` on stderr. These best-effort failures still exit 0: a failed index add, a failed vault-index rebuild, a failed index retitle, and, for a single-note `move` or `rename`, a linking note that can't be read or updated (a warning only). `backlinks` and `delete --dry-run` print `[warn] could not read <note>, so its links were not checked` and exit 0. Any command that scans the vault for links (`backlinks`, `delete --dry-run`, `link-health`, and the link fix after a `move`, `rename`, or folder command) skips a folder Obsidian can't list and prints `[obsidian] could not list <folder>: <message>, so what is under it was not checked.` on stderr; the exit code does not change. |
| 2 | The command line is wrong: a missing or unknown argument, a refused `--key` flag, or a `--top` value below 1 or not a number. | Fix the command. A key is never passed as an argument; use `auth set`. |
| 3 | Obsidian isn't reachable, or it didn't answer in time. | Ask the user to open Obsidian and enable the Local REST API plugin. If it's already open, wait a moment and try again. |
| 4 | The key is missing or invalid, or its file is too permissive. `setup` exits 1 when the key is missing, after it prints its report. | Follow the `fix` list in the JSON error. |
| 5 | The TLS certificate changed. | Ask the user to confirm the change, then run `auth trust --reset`. |

The script looks for the key in the `.env` file in the config folder, then in the OS keychain, then in the `OBSIDIAN_API_KEY` environment variable. `auth status` shows which source it used and only the last 4 characters of the key.

## Quick examples

```bash
# Save a decision to the vault
obsidian.py brain decision --scope my-repo --title "Use JWT" --content "..."

# Search the vault and read the top results
obsidian.py context "error handling strategy" --top 3

# Read a note, or one heading in it
obsidian.py read "projects/my-project.md" --heading "Goals"

# Update a frontmatter key
obsidian.py meta "projects/my-project.md" --set status=active

# Create a note with standard frontmatter
obsidian.py init "projects/new-feature.md" --type project --title "New Feature"

# Check vault health
obsidian.py vault-status
obsidian.py link-health --top 20
```

## Commands

| Group | Commands |
|-------|----------|
| Search | `search`, `context`, `relate`, `tags`, `dql`, `jsonlogic` |
| Notes | `read`, `write`, `append`, `patch`, `delete`, `rename`, `move`, `list`, `init`, `meta`, `toc` |
| Sections | `inject`, `section-delete`, `section-rename`, `section-move` |
| Folders | `folder-create`, `folder-delete`, `folder-rename`, `folder-move` |
| Links | `backlinks`, `add-link`, `refresh-links` |
| Brain | `brain`, `whoami` |
| Session | `active`, `recent-sessions`, `periodic`, `commands`, `open` |
| Vault | `vault-status`, `link-health`, `index-update`, `setup` |
| Credentials | `auth set`, `auth status`, `auth clear`, `auth trust` |
| Hooks | `hooks status`, `hooks install`, `hooks uninstall` |

Run `--help` for the full usage block, or add it to any command to see its flags.

## Paths

Use existing note paths exactly as they appear in the vault. The skill doesn't change them, so `read`, `patch`, `meta`, and the other commands that work on existing notes work in any vault.

When you create or name something new with `write`, `append`, `init`, `brain`, `folder-create`, `rename`, `move`, `folder-rename`, or `folder-move`, the skill slugifies the parts of the path that don't exist yet (`Projects/My Idea` becomes `Projects/my-idea.md`) and keeps the folders that do. You can create new top-level folders when the content calls for one.

New content doesn't overwrite existing notes by accident. If your new name slugifies to a note that already exists, `write`, `append`, and `init` stop with an error. To update that note, use its exact path. To overwrite it, pass `--force`. `init` also refuses to replace a note at an exact path, and `brain` adds `-2`, `-3`, and so on.

`rename`, `move`, and the folder commands refuse to overwrite an existing target. They also keep links to whatever moved working: Obsidian updates the links, and the skill fixes any it leaves. You don't need to fix links yourself. For the full rules, see `references/vault-structure.md`.

## Choosing a command

- **`brain`:** Save durable knowledge (a decision, pattern, mistake, question, or learning). Use it instead of `write` when you want to remember something. See `references/brain-notes.md`.
- **`context`:** Prime yourself on a topic. It runs `search` and reads the top results in one call.
- **`search`:** Get raw results with scores instead of full content.
- **`read` and `meta`:** Use `read` to fetch a note's body. Use `meta` to inspect or update frontmatter without touching the body.
- **`init`:** Create a new note with standard frontmatter instead of a bare `write`. See `references/frontmatter.md`.
- **`write` and `append`:** Create the note if it's missing. `write` replaces an existing note at the exact path you give, and `append` adds to it.
- **`patch`, `meta`, `inject`, and `section-*`:** Change part of a note that already exists. They fail on a missing note and never create one.
- **`delete` and `move`:** Run `delete --dry-run` first to list the notes that link to the target (Wikilinks and Markdown links; the note's own entry in its folder index is left out, since `delete` removes it). `move` of a note that doesn't exist stops with `<path> not found.` and exit 1. Add `--prune` to also remove a folder that's left with only an untouched index. Without it, the command prints a hint.
- **`patch` and `inject`:** Edit one heading section instead of rewriting the file. `inject` and the `section-*` commands keep the note's line endings (CRLF stays CRLF) and whether it ends with a newline.
- **Headings:** Headings follow CommonMark: closing `#`s (`## Title ##`), up to 3 spaces of indent, and `===` or `---` underlines count. `#` lines in frontmatter and code don't. `inject` and the `section-*` commands use the first of several matching headings and print the count on stderr. Pass the heading text without the leading `#`s. `section-rename` refuses an empty or multi-line new heading and updates `[[note#Old]]` links to the heading across the vault (it reads every note). `section-move` refuses to move a section into its own child.
- **Heading names:** `read --heading` and `patch --target` accept a heading's text (`Goals`) or its path (`Project::Goals`). If two headings share the text, the command lists their full paths so you can pick one. `patch --create-if-missing` creates a heading that doesn't exist.
- **`relate` and `refresh-links`:** Keep wikilinks current. Both rewrite the `related:` field from search results. `relate` also prints the matches, and `--dry-run` previews either one. With `--bidirectional`, a back-link that fails is listed on one stderr line (`[obsidian] Could not add the back-link to ...`) and the command still exits 0. `add-link` exits 1 if it can't write the link.
- **`backlinks`:** Reads every note and lists the ones that link to the note, in path order. It counts wikilinks, embeds, and Markdown links, ignores case and code, and includes the folder `index.md` entry.
- **`vault-status` and `link-health`:** Check the vault after bulk changes or when the index might be stale. `link-health` ignores case, and counts Markdown links to notes (relative paths, `%20`, `<...>`) as backlinks. It never reports them as broken, and it skips external links. If it can't read a note, it names the note on stderr (`[obsidian] could not read N note(s), so orphans may be wrong: ...`) after the report, since that note's links are missing from the count, and still exits 0.
- **`periodic`:** Read today's daily note, or the weekly or monthly note, for current context.
- **`whoami`:** Read the identity note's frontmatter (`identity/me.md` by default) to learn who the user is.

For the folder layout, see `references/vault-structure.md`. For DQL and search patterns, see `references/queries.md`.

## Hooks

Hooks are optional. They let an agent load your vault context at session start, write a session note at the end, and block writes to its native memory folders. Nothing is installed unless the user asks.

If the user runs `/obsidian hooks` or asks about hooks:

1. Read `references/hooks.md`.
2. Run `obsidian.py hooks status` and show the output. It lists each hook for Claude Code and the universal `.agents/` format, globally and for the current project.
3. Ask which hooks they want, for which agent, and whether globally or for this project.
4. Run `obsidian.py hooks install <names> --agent <agent> --scope <scope> --dry-run`, show the change, and run it again without `--dry-run` only after they confirm.

Never install or uninstall a hook on your own. The commands only touch entries this skill wrote, and leave every other hook alone. To remove one, run `obsidian.py hooks uninstall <name>`.
