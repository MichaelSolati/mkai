# Hooks

Hooks run a small command at set moments in an agent session. The skill ships four. None is installed by default, and you choose which to turn on.

`npx skills add` copies the skill's files only, so hooks are installed separately with `obsidian.py hooks`. The examples in this file shorten the command to `obsidian.py`. Use the full path from `SKILL.md`.

## Available hooks

| Hook | What it does | Claude Code | Universal |
|------|--------------|-------------|-----------|
| `session-context` | Loads your identity note and the last three session notes when a session starts. | `SessionStart` (startup, resume, clear) | `SessionStart` |
| `compact-context` | Loads the same context again after the conversation is compacted. | `SessionStart` (compact) | Not available |
| `session-stub` | Writes a short note to `_meta/sessions/` after the first reply of each session. One note per session, even though `Stop` fires after every reply. When the agent gives no session id, the skill writes one note per project per day. | `Stop` | `Stop` (only when the agent is idle) |
| `memory-guard` | Blocks writes to the agent's native memory folders and points to `brain`. | `PreToolUse` | `PreToolUse` |

"Universal" is the shared `.agents/` hook format. The skill can't confirm which agents besides the ones it's been tested with read that file, so check that a hook fires before you rely on it.

`session-stub` uses `Stop`, not Claude Code's `SessionEnd`. `SessionEnd` shares a 1.5-second budget by default, ignores hook output, and its documentation doesn't say whether it fires when a terminal is closed or the process is killed. A `Stop` hook runs every time, and the skill keeps it to one note per session.

## Where hooks are installed

| Agent | Global | Project |
|-------|--------|---------|
| Claude Code | `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR/settings.json`) | `.claude/settings.local.json` |
| Universal | `~/.agents/hooks.json` | `.agents/hooks.json` |

The project is the nearest parent folder of your working directory that contains `.git`. Use `--project-dir` to choose another.

## Commands

```bash
obsidian.py hooks status
obsidian.py hooks install <name...|--all> [--agent claude|universal|all] [--scope global|project] [--dry-run] [--force]
obsidian.py hooks uninstall <name...|--all> [--agent claude|universal|all] [--scope global|project|all] [--dry-run]
```

- `status` reads files only, so it works from a plain terminal and gives the same output inside an agent. It shows each hook in each of the four places (Claude Code and Universal, global and project), how many other hooks are in each file, and installs it knows about in other repos. `--json` prints the same data for scripts: an object with `project`, `files` (one entry per file read: `agent`, `scope`, `file`, `exists`, `valid`, `foreign`), `hooks` (per hook: `desc`, `event` and `states`, keyed `agent:scope`, such as `claude:global`), `other_repos`, and `legacy`.
- For `install` and `uninstall`, `--agent` defaults to `all`.
- `install` defaults to `--scope global`. With `--agent all`, it targets only agents whose config folder already exists, and stops with an error if none does. Name an agent to create its file.
- `uninstall` defaults to `--scope all`, which covers the global file and the current project.
- `--dry-run` prints the exact change and writes nothing.

Status values:

| Value | Meaning |
|-------|---------|
| `installed` | Installed and matches what `install` would write. |
| `stale path` | Installed, but the script path has moved or no longer exists, or the interpreter (the Python path in the command) is gone. Run `install` to repair it. `status` prints a warning for each one. See "If you move or remove the skill". |
| `modified` | Installed, but someone edited it. `install` leaves it alone unless you pass `--force`. |
| `-` | Not installed. |
| `n/a` | The agent has no equivalent event. |
| `invalid file` | The file isn't valid JSON, has a repeated key, or holds a number a rewrite would change (such as `1e5` or `1.50`). The skill never changes it: `install` and `uninstall` skip it, print the reason on stderr, and exit 1. This includes `uninstall --all` with the default `--agent all` when an unrelated hooks file such as `~/.agents/hooks.json` is broken: it cleans the other files first, then exits 1. Fix the file by hand and run the command again. The same skip applies when `<file>.obsidian-bak` is a link: the skill never writes through it. Remove the link and run the command again. |

## How the skill knows a hook is its own

Each hook command contains an id that names this repository: `MichaelSolati/mkai:obsidian/<name>`. The command looks like this. A path with spaces or other special characters is shell-quoted. On Windows, both paths are always in double quotes.

```
/usr/bin/python3 <skill-dir>/scripts/obsidian.py hook run MichaelSolati/mkai:obsidian/session-context --agent claude
```

In the universal file, the entry also sits under its own key, `mkai-obsidian-<name>`.

Install and uninstall act only on entries with that id:

- Installing twice leaves one entry. If copies already exist, the extras are removed.
- Hooks from other skills, hand-written hooks, and anything without the id are never changed, reordered, or removed.
- Uninstall removes only the skill's handler. If a group holds other handlers, they stay. The skill deletes a file only when it created the file and nothing else is in it.
- Before the first change, the skill saves an exact byte copy as `<file>.obsidian-bak` and keeps the first copy it made. If that name is a link, it skips the file. Foreign hooks keep every key and value, but the file is rewritten with 2-space indents and non-ASCII characters written as they are. It writes the new file in one step, reads it back, and restores the original if anything other than its own entries changed.
- The skill keeps a list of its installs in `hooks-installed.json` in the config folder. It's a hint for `status`. The entries in the agent's file are the source of truth.

Legacy `mkai dispatch` hooks aren't managed here. `status` points them out, and you remove them by hand.

## What the hooks do at run time

The global `--url` applies to hook runs too. Once the hook starts, it never blocks or breaks a session. If Obsidian is offline, the key is missing, or anything else fails, it exits quietly with no output. `session-context` and `compact-context` add a one-line note when Obsidian is offline.

`memory-guard` denies writes (and shell commands that write) to `.claude/memory`, `.claude/projects/*/memory`, and the same paths under `.gemini`. It allows reads and every other path. It checks the path of the Write, Edit, MultiEdit, and NotebookEdit tools. That check is the reliable one.

The shell check is best effort. It reads redirects (`>`, `>>`, `2>&1` after a target is fine), `tee`, `sed -i`, and the last argument of `cp` and `mv`, including targets in single or double quotes that hold spaces. It does not catch:

- `cp -t DIR`, `mv -t DIR`, `install`, `rsync`, `ln`, `dd of=`, `touch`, `truncate`, `curl -o`, `perl -pi`, and code run by `python -c` or similar
- the `>|` redirect
- a path built from a variable (`M=~/.claude; echo x > $M/memory/f`) or reached after `cd` into the folder
- a `//` or `/./` inside the memory folder name (`.claude//memory/f`), a glob (`.cl*/memory/f`), and a config folder that isn't named `.claude` or `.gemini`

## If you move or remove the skill

The hook command holds the full path to the interpreter and to `obsidian.py`. If you move or remove the skill while a hook is installed, a missing script makes Python exit with code 2, which Claude Code treats as a block. For `memory-guard` (`PreToolUse`), every Write, Edit, and Bash call then fails until you remove the hook. A missing interpreter makes the shell exit with code 127, a non-blocking error, so tool calls go through with no memory guard.

Run `hooks uninstall --all` before you move or remove the skill. If you already did, run `hooks uninstall --all` from the new location, or remove the entries by hand:

1. Open `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR/settings.json`), and `.claude/settings.local.json` in the project.
2. Under `hooks`, delete each handler whose `command` contains `MichaelSolati/mkai:obsidian/`. If that leaves a group with an empty `hooks` list, delete the group.
3. For `.agents/hooks.json`, delete the `mkai-obsidian-*` keys.
4. Restart the agent.

`hooks status` prints a warning for every `stale path` entry, and for every hook that sits in more than one file (global plus project, or both project files), since it then runs once per copy. `hooks status --json` lists those in `duplicates`, an array of `{"agent", "hook", "files"}` objects (empty when there are none). `install --scope project` updates the entry in the file that already holds it instead of adding a second copy, and notes on stderr when the hook also exists in another file. Run it first if tool calls start failing.

## Remove hooks by hand

Delete any entry whose command contains `MichaelSolati/mkai:obsidian/`, or delete the `mkai-obsidian-*` keys from `hooks.json`. Restore a file you want back from its `.obsidian-bak` copy.
