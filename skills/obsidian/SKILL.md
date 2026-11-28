---
name: obsidian
description: "Read, search, and write the user's Obsidian vault (their notes, second brain, or knowledge base) through the Local REST API plugin. Use whenever the user mentions their vault, Obsidian notes, daily or weekly notes, wikilinks, backlinks, or orphan and broken links, or asks you to remember, save, recall, or look up a decision, pattern, mistake, or learning, even if they don't say 'Obsidian'. Also use it to load their identity and related notes when you start work on a project. Don't use it for ordinary files in a repo, markdown that isn't part of the vault, or general note-taking questions."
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

## When to use it

- **Starting work on a project:** Run `whoami` to learn who the user is, `periodic daily` for what they wrote today, and `context "<the project or topic>" --top 3` for related notes. Nothing loads this for you, so skipping it means working without the user's own history.
- **Remembering something:** When the user states or asks you to remember a decision, pattern, mistake, question, or learning, save it with `brain`. If you notice one they haven't mentioned, offer first ("Want me to save that as a decision?"). The vault is theirs, and a note they didn't ask for is a surprise they have to find and clean up.
- **Looking something up:** Use `context` or `search` and read only the top results. Don't read the vault note by note.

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
| 1 | Any other error, such as a bad path, a refused write, or a bad setting. | An error from Obsidian, such as HTTP 404 or 500, prints JSON `{"error": "..."}` on stderr. Refused input (a collision, a bad path, an empty name, an ambiguous heading) prints a plain message. `folder-move`, `folder-rename`, and `folder-delete` exit 1 when only part of the work happened: they finish what they can and list each failure on stderr. Read it, fix the cause, and run the same command again. `references/command-notes.md` has the full list. |
| 2 | The command line is wrong: a missing or unknown argument, a refused `--key` flag, or a `--top` value below 1 or not a number. | Fix the command. A key is never passed as an argument; use `auth set`. |
| 3 | Obsidian isn't reachable, or it didn't answer in time. | Ask the user to open Obsidian and enable the Local REST API plugin. If it's already open, wait a moment and try again. |
| 4 | The key is missing or invalid, or its file is too permissive. `setup` exits 1 when the key is missing, after it prints its report. | Follow the `fix` list in the JSON error. |
| 5 | The TLS certificate changed. | Ask the user to confirm the change, then run `auth trust --reset`. |
| 130 | The command was stopped with Ctrl-C. | Run it again if you still need the result. |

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
| Context | `active`, `periodic`, `commands`, `open` |
| Vault | `vault-status`, `link-health`, `index-update`, `setup` |
| Credentials | `auth set`, `auth status`, `auth clear`, `auth trust` |

Run `--help` for the full usage block, or add it to any command to see its flags. Some flags are required, and a missing one exits 2: `--to` for `rename`, `move`, `folder-rename`, `folder-move`, and `add-link`; `--scope` for `brain`; `--target-type` and `--target` for `patch`; `--position` and `--heading` for `inject`.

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
- **`patch`, `meta`, `inject`, and `section-*`:** Change part of a note that already exists. They fail on a missing note and never create one. `patch` and `inject` edit part of a note instead of rewriting the file.
- **Headings:** Pass the heading's text without the leading `#`s (`Goals`), or its path (`Project::Goals`) when two headings share the text. The command lists the full paths if it can't tell.
- **`delete` and `move`:** Run `delete --dry-run` first to list the notes that link to the target. Moves keep links working.
- **`relate` and `refresh-links`:** Keep a note's `related:` wikilinks current from search results. `--dry-run` previews.
- **`backlinks`:** List the notes that link to a note.
- **`vault-status` and `link-health`:** Check the vault after bulk changes. `link-health` reports orphans and broken links.
- **`periodic`:** Read today's daily note, or the weekly, monthly, quarterly, or yearly note, for current context. If there is no such note (or Periodic Notes isn't set up), it exits 1 with "Periodic note not found". That's normal, so carry on without it.
- **`whoami`:** Read the identity note's frontmatter (`identity/me.md` by default) to learn who the user is. With no identity note it prints a hint and exits 0. That's normal on a first run, so offer to create the note with `init`.

The exact rules for headings, links, moves, and partial failures are in `references/command-notes.md`. Read it when a command behaves in a way this page doesn't explain.

For the folder layout, see `references/vault-structure.md`. For DQL and search patterns, see `references/queries.md`.
