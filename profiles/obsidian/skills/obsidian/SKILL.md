---
name: obsidian
description: >
  Autonomous second brain and Digital Twin identity management.
  Captures decisions, patterns, mistakes, and learnings as individual linked notes with scoped routing (global/repo/branch/category).
  Provides user identity context for agents. Works across all life spheres: projects, dating, writing, personal, work.
allowed-tools:
  - Bash
  - Read
---

# Obsidian — Digital Twin & Second Brain

Script: `node ~/.mkai/profiles/obsidian/skills/obsidian/dist/scripts/index.js`

> **Notation:** In this document, `$OBS` is a readability shorthand for the full script path above. It is **not** a shell variable to set — do not add it to `.bashrc`, `.zshrc`, or export it. When running Bash commands, substitute the full path directly every time.

## Discovering Commands

Every command has built-in help. When unsure of flags or behaviour, run:

```bash
$OBS --help                   # list all commands with one-line descriptions
$OBS <command> --help         # full flag reference for a specific command
```

Examples:
```bash
$OBS write --help
$OBS patch --help
$OBS brain --help
```

## Quick Examples

```bash
# Capture a decision for the current repo
$OBS brain decision --scope my-repo --title "Chose Postgres over SQLite" --content "Better concurrent write support for our workload."

# Capture something global (applies across all projects)
$OBS brain learning --scope global --title "TIL: node --watch" --content "Pass --watch to re-run on file changes without nodemon."

# Read a note, then update a frontmatter field
$OBS read "projects/my-project/overview.md"
$OBS patch "projects/my-project/overview.md" --target-type frontmatter --target status --content "active"

# Search the vault and get the full content of the top matches
$OBS context "database migration strategy"

# Append an entry under a heading, creating the heading if missing
$OBS patch "notes/journal.md" --target-type heading --target "Log" --content "- Shipped feature X" --operation append --create-if-missing

# Write note content from a file
$OBS write "notes/meeting-summary.md" --file /tmp/meeting.md
```

## Commands

Run `$OBS --help` for the full list with descriptions, or `$OBS <command> --help` for a specific command.

| Group | Commands |
|---|---|
| **Identity** | `whoami` `setup` `index-update` |
| **Session** | `active` `recent-sessions` `periodic` `commands` `open` |
| **Vault** | `vault-status` `link-health` |
| **Brain** | `brain` |
| **Search** | `search` `context` `relate` `tags` `dql` `jsonlogic` |
| **Notes** | `read` `write` `append` `patch` `delete` `rename` `move` `list` `init` `meta` `toc` |
| **Sections** | `inject` `section-delete` `section-rename` `section-move` |
| **Folders** | `folder-create` `folder-delete` `folder-rename` `folder-move` |
| **Links** | `backlinks` `add-link` `refresh-links` |

> All write commands (`write`, `append`, `patch`, `inject`, `brain`, `init`) accept `--content "text"` or `--file <path>`. If both are given, whichever appears first in the command wins.

## Workflow

1. **Prime the Agent** — At session start, the `SessionStart` hook automatically loads identity + last 3 session summaries into context.
2. **Setup** — Run `$OBS setup` to verify config and connectivity. Run `$OBS index-update` to rebuild the vault index.
3. **Save Knowledge** — Use `$OBS brain <type> --scope <scope>` to capture decisions, patterns, mistakes, questions, and learnings as individual linked notes. Scope to `global` for cross-project knowledge or `<repo>/<branch>` for project-specific notes.
4. **Explore** — `$OBS context "query"` returns matching notes plus a "See also" section of related notes for deeper exploration.
5. **Session End** — The `Stop` hook prompts you to write a session summary to `_meta/sessions/`. This becomes context for the next session.
6. **Vault Health** — Run `$OBS vault-status` for a size overview and `$OBS link-health` to find orphaned notes or broken wikilinks.

## Brain Note Format

See `references/brain-notes.md` for the full format, scoping model, examples, and guidance on when to capture.

## Session Context Pattern

Every session writes its own summary file to `_meta/sessions/YYYY-MM-DD-HHMMSS.md`. The next session reads the last 3. Per-session files are safe for concurrent sessions — no shared mutable file means no race conditions.

```markdown
---
type: session
date: YYYY-MM-DD
---
# Session: <brief topic>

## Focus
What you worked on.

## Changes
- [[link-to-note]] — what changed

## Open
- unresolved questions or next steps
```

## Automated Hooks

This profile includes active lifecycle hooks to ensure vault integration:
- **SessionStart**: Injects identity (`identity/me.md`) + last 3 session summaries at session start.
- **Stop**: Prompts you to write a per-session summary to `_meta/sessions/` before the session ends.
- **PostCompact**: Re-injects identity + recent sessions after context compaction (hook context doesn't survive compaction).
- **PreToolUse**: Blocks writes to native memory directories and redirects to the Obsidian skill. Only write operations to native memory paths are blocked — reading and working with regular files is unaffected.
- **TaskCompleted**: Reminds you to document significant decisions or patterns before finishing a task.
