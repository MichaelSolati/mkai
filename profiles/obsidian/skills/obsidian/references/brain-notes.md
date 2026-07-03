# Brain Notes

Brain notes are individual, linked vault files for capturing knowledge across all life spheres. Use them instead of inline notes or flat logs — they're searchable, cross-linked, and surfaced automatically in `context` queries.

## Types

| Type | When to use |
|------|-------------|
| `decision` | A deliberate choice was made — what, why, and trade-offs |
| `pattern` | A recurring approach that works and should be repeated |
| `mistake` | Something that went wrong and why — prevents repeating it |
| `question` | An unresolved question worth tracking |
| `learning` | A new understanding — insight, discovery, or corrected assumption |

## Scoping

The `--scope` flag controls where in the vault the note is filed:

| Scope | Vault path | When to use |
|-------|-----------|-------------|
| `global` | `global/<type>s/YYYY-MM-DD-<slug>.md` | Applies across all areas of life |
| `<repo>` | `projects/<repo>/<type>s/YYYY-MM-DD-<slug>.md` | Specific to a codebase |
| `<repo>/<branch>` | `projects/<repo>/branches/<branch>/YYYY-MM-DD-<slug>.md` | Ephemeral feature-branch work |
| `writing` | `writing/<type>s/YYYY-MM-DD-<slug>.md` | Writing voice, style, structure |
| `dating` | `dating/<type>s/YYYY-MM-DD-<slug>.md` | Dating strategy, patterns, learnings |
| `personal` | `personal/<type>s/YYYY-MM-DD-<slug>.md` | Goals, habits, personal decisions |
| `work` | `work/<type>s/YYYY-MM-DD-<slug>.md` | Workplace decisions, non-code patterns |

Any sphere name works — `dating`, `writing`, `personal`, `work`, or a custom category.

## Command

```bash
OBS="python3 ~/.mkai/profiles/obsidian/skills/obsidian/scripts/obsidian.py"

$OBS brain <type> "<content>" \
  --scope <scope> \
  --title "Descriptive Title" \
  [--tags tag1,tag2]
```

### Examples

```bash
# Engineering decision
$OBS brain decision "Using per-session files instead of shared hot.md to avoid race conditions across concurrent sessions." \
  --scope cpx --title "Per-session files for concurrent-session safety" --tags sessions,concurrency

# Writing pattern
$OBS brain pattern "Opening with a specific anecdote before the thesis outperforms stating the thesis first." \
  --scope writing --title "Anecdote-first opening pattern"

# Dating learning
$OBS brain learning "Asking about a photo detail in the opener gets 2x more replies than generic openers." \
  --scope dating --title "Photo-detail opener response rate" --tags hinge,opener

# Global cross-sphere learning
$OBS brain learning "Momentum matters more than optimization — shipping beats refining for early-stage work." \
  --scope global --title "Momentum > optimization in early-stage work"
```

## Note Format

Each brain note is a standalone file with full frontmatter:

```markdown
---
title: "Descriptive Title"
type: decision          # or: pattern, mistake, question, learning
scope: cpx
created: 2026-07-01
updated: 2026-07-01
tags:
  - decision
  - cpx
related:
  - "[[projects/cpx/patterns/2026-07-01-related-note]]"
---

# Descriptive Title

Your content here.

## Related
- [[projects/cpx/patterns/2026-07-01-related-note]]
```

`related:` links are auto-discovered at write time via tag overlap and title-stem matching.

## Index Files

Alongside individual notes, each sphere maintains an index file (`<sphere>/<type>s.md`) — a wikilink list for human navigation in Obsidian. The `brain` command maintains both automatically.

## When to Capture

Capture a brain note when:
- A non-obvious decision was made (and future-you would wonder why)
- A pattern emerged that worked — and should be repeated
- A mistake was made — especially if it could recur
- An understanding shifted — a corrected assumption or new insight
- A question is unresolved but worth tracking

Don't capture routine task completion — that's what session summaries (`_meta/sessions/`) are for.
