# Brain notes

A brain note is a standalone, linked vault file that captures one piece of knowledge. Use brain notes instead of inline notes or flat logs. They're searchable, cross-linked, and `context` queries find them automatically.

## Types

| Type | Use it when |
|------|-------------|
| `decision` | You made a deliberate choice. Record what, why, and the trade-offs. |
| `pattern` | An approach works and is worth repeating. |
| `mistake` | Something went wrong. Record why, so it doesn't happen again. |
| `question` | A question is unresolved but worth tracking. |
| `learning` | You gained a new understanding, made a discovery, or corrected an assumption. |

## Scoping

The `--scope` flag controls where the note is filed:

| Scope | Vault path | Use it when |
|-------|-----------|-------------|
| `global` | `global/<type>s/YYYY-MM-DD-<slug>.md` | The note applies across all areas of your life. |
| `<repo>` | `projects/<repo>/<type>s/YYYY-MM-DD-<slug>.md` | The note is specific to one codebase. |
| `<repo>/<branch>` | `projects/<repo>/branches/<branch>/YYYY-MM-DD-<slug>.md` | The note covers short-lived feature-branch work. |

The skill treats any scope other than `global` as a repo name and files it under `projects/`. For example, `--scope writing` writes to `projects/writing/<type>s/`. It slugifies the scope and the title (lowercase, hyphens, accents removed), so `--scope "My Repo"` becomes `my-repo`. To file notes in a different top-level folder, use `write` or `init` with the path you want.

## Command

The examples in this file shorten the command to `obsidian.py`. Use the full path from `SKILL.md`.

```bash
obsidian.py brain <type> \
  --scope <scope> \
  --title "Descriptive title" \
  --content "What you want to remember" \
  [--tags tag1,tag2]
```

For longer text, use `--file PATH` instead of `--content`. The file must be UTF-8, and its line endings (LF or CRLF) are stored as they are. If both flags are given, the first one on the command line wins. The command prints `Saved: <path>` and lists any related notes it linked. The skill keeps the title and each tag on one line and quotes anything YAML would misread, such as a colon.

`brain` never overwrites a note. If you capture the same title twice in one day, the second note is `YYYY-MM-DD-<slug>-2.md`, the third is `-3`, and so on.

### Examples

```bash
# Engineering decision
obsidian.py brain decision --scope my-repo \
  --title "Per-session files for concurrent-session safety" \
  --tags sessions,concurrency \
  --content "Use per-session files instead of a shared hot.md to avoid race conditions."

# Feature-branch note
obsidian.py brain pattern --scope my-repo/add-auth \
  --title "Token refresh in middleware" \
  --content "Refreshing in middleware keeps handlers free of auth logic."

# Global learning
obsidian.py brain learning --scope global \
  --title "Momentum over optimization" \
  --content "Shipping beats refining for early-stage work."
```

## Note format

Each brain note is a standalone file with full frontmatter:

```markdown
---
title: "Descriptive title"
type: decision          # or: pattern, mistake, question, learning
scope: my-repo
created: 2026-07-01
updated: 2026-07-01
tags:
  - decision            # your --tags, or the note type when you pass none
related:
  - "[[projects/my-repo/patterns/2026-07-01-related-note]]"
---

# Descriptive title

Your content here.

## Related
- [[projects/my-repo/patterns/2026-07-01-related-note]]
```

When it writes the note, `brain` searches the vault for similar titles and content and links up to three matches in `related:`. It skips index files. If it finds none, `related` is `[]` and the `## Related` section is omitted.

The links it writes use the full path (`[[projects/my-repo/patterns/2026-07-01-related-note]]`). The file name starts with the date, so a link to the bare title slug (`[[related-note]]`) doesn't resolve. Link to the dated name (`[[2026-07-01-related-note]]`) or the folder path. `Saved:` prints the path.

## Index files

`brain` lists each note in the `index.md` of the folder it lands in, the same way `write` and `init` do, so you can browse the notes in Obsidian:

- Global notes: `global/<type>s/index.md`
- Repo notes: `projects/<repo>/<type>s/index.md`
- Branch notes: `projects/<repo>/branches/<branch>/index.md`

Each entry looks like `- [[path/to/note|Title]]`. If the index doesn't exist yet, `brain` creates it with a heading. Earlier versions kept these lists in `<type>s.md` and `notes.md` files beside the folders. The skill no longer updates those. To move them over, see `legacy-index-migration.md`.

## When to capture a brain note

Capture a note when:

- You made a non-obvious decision, and future you would wonder why.
- A pattern emerged that worked and is worth repeating.
- You made a mistake that could recur.
- Your understanding shifted, through a corrected assumption or a new insight.
- A question is unresolved but worth tracking.

Don't capture routine task completion. Session summaries in `_meta/sessions/` cover that.
