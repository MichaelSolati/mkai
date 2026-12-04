# Obsidian

A Python CLI that lets your agent query and manage an Obsidian vault through the
[Local REST API](https://github.com/coddingtonbear/obsidian-local-rest-api) plugin. It
uses only the Python standard library, so there's nothing to install or build. It covers
full-text search, note read and write, section edits, folder management, link graph
operations, brain-entry capture, and vault maintenance, all with structured output.

## Install

```bash
npx skills add MichaelSolati/skills --skill obsidian
```

## Set up

1. In Obsidian, install and enable the Local REST API plugin.
2. Copy the API key from **Settings > Community plugins > Local REST API**.
3. Store the key. The command prompts for it and doesn't echo it:

   ```bash
   python3 <skill-dir>/scripts/obsidian.py auth set
   ```

4. Verify the connection:

   ```bash
   python3 <skill-dir>/scripts/obsidian.py setup
   ```

`setup` checks the key, pins Obsidian's TLS certificate, and tests the connection. It
prints the fix for anything that fails.

## Where things are stored

The skill keeps everything in one config folder outside the skill folder, so reinstalling
or updating the skill never touches it.

| OS | Config folder |
|----|---------------|
| macOS and Linux | `~/.config/obsidian-skill/` (or `$XDG_CONFIG_HOME/obsidian-skill/`) |
| Windows | `%APPDATA%\obsidian-skill\` |

To use a different folder, set `OBSIDIAN_CONFIG_DIR`.

The skill looks for the API key in this order:

| Source | Details |
|--------|---------|
| `.env` in the config folder | Holds `OBSIDIAN_API_KEY=...`. The file must not be readable by other users (use mode `0600`). Windows has no file modes, so the skill doesn't check or set them there; keep the config folder under `%APPDATA%`, which only your account can read by default. Other lines are left alone. |
| OS keychain | Used if you ran `auth set --keychain`. |
| `OBSIDIAN_API_KEY` environment variable | Used last. |

`config.json` in the same folder holds your settings and the pinned certificate
fingerprint. See [Settings](#settings).

The skill writes `.env` and `config.json` by writing a temporary file and swapping it in, so an interrupted write leaves the old file whole. If either is a symlink, the link stays and the write lands on its target.

The key is never a command-line argument. To see which source the skill used, run
`auth status`. It shows only the last 4 characters of the key. A usage error (an unknown
command, an extra argument) exits 2 and never repeats what you typed, so a key put in the
wrong place does not show up in the error.

## Commands

| Category | Commands |
|----------|----------|
| Search | `search` `context` `relate` `tags` `dql` `jsonlogic` |
| Notes | `read` `write` `append` `patch` `delete` `rename` `move` `list` `init` `meta` `toc` |
| Sections | `inject` `section-delete` `section-rename` `section-move` |
| Folders | `folder-create` `folder-delete` `folder-rename` `folder-move` |
| Links | `backlinks` `add-link` `refresh-links` |
| Brain | `brain` `whoami` |
| Context | `active` `periodic` `commands` `open` |
| Vault | `vault-status` `link-health` `index-update` `setup` |
| Credentials | `auth set` `auth status` `auth clear` `auth trust` |

For the vault layout, frontmatter schema, brain-note routing, and query patterns, see the
files in `references/`.

## Exit codes

| Code | Meaning |
|------|---------|
| 1 | Any other error, such as a bad path, a refused write, or a bad setting. An error from Obsidian, such as HTTP 404 or 500, prints JSON `{"error": "..."}` on stderr. Refused input (a collision, a bad path, an empty name, an ambiguous heading) prints a plain message. `folder-move`, `folder-rename`, and `folder-delete` exit 1 when only part of the work happened: they finish what they can and list each failure on stderr. Read it, fix the cause, and run the same command again. `references/command-notes.md` has the full list. |
| 2 | The command line is wrong: a missing or unknown argument, a refused `--key` flag, or a `--top` value below 1 or not a number. |
| 3 | Obsidian isn't reachable, or it didn't answer in time. |
| 4 | The API key is missing or invalid, or its file is too permissive. (`setup` exits 1 when the key is missing, after it prints its report.) |
| 5 | The TLS certificate doesn't match the pinned fingerprint. |
| 130 | You stopped the command with Ctrl-C. |

## Settings

Settings are optional. Put them in `config.json` in the config folder.

The skill reaches Obsidian over HTTPS on port 27124 unless you set a different `url`. It
pins Obsidian's certificate the first time it connects.

The global `--url <base-url>` flag overrides `url` for one run (for example,
`obsidian.py --url https://127.0.0.1:27124 setup`). Put it before the command. The skill uses
plain `http://` only for a loopback host (`127.0.0.1`, `localhost`, or `::1`). It refuses plain
HTTP to any other host, with `url` or `--url`, because the key would cross the network in clear
text. Any other scheme is an error too.

| Key | Default | Description |
|-----|---------|-------------|
| `url` | `https://127.0.0.1:27124` | Base URL. Overrides `host` and `port`. |
| `host` | `127.0.0.1` | Host where the Local REST API listens. |
| `port` | `27124` | Port for the encrypted server. |
| `identity_path` | `identity/me.md` | Identity note that `whoami` reads. |
| `cert_sha256` | Set on first use | Pinned certificate fingerprint. |

## Tests

From the repository root:

```bash
bash skills/productivity/obsidian/tests/run.sh
```

Set the `PYTHON` environment variable to choose the interpreter. The tests use a mock Local REST API server. The TLS tests need the `openssl` command to
create a throwaway certificate.

## Requirements

- Python 3.10 or later, standard library only
- Obsidian running with the Local REST API plugin enabled
