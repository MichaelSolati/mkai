# Vault Structure

## Philosophy: Dynamic & Slug-First

Folders are created by usage, not by schema. Claude and the user create paths as content accumulates — no empty scaffolding.

**Convention:** All paths and filenames must be **lowercase** and use **hyphens** for spaces/underscores (slug-style).

---

## Core Spheres (Life Spheres)

The vault is organized into top-level "spheres" that represent different areas of your life and work.

### `projects/` — Engineering & Code
Per-repo and per-branch knowledge. Brain entries create individual notes in typed subdirectories.
```
projects/
  <repo-slug>/
    index.md              <- Repo overview
    decisions.md          <- Wikilink index of decision notes (human nav)
    patterns.md           <- Wikilink index of pattern notes
    mistakes.md           <- Wikilink index of mistake notes
    decisions/
      YYYY-MM-DD-<slug>.md  <- Individual decision note with frontmatter + related links
    patterns/
      YYYY-MM-DD-<slug>.md
    branches/
      <branch-slug>/
        notes.md          <- Flat log for ephemeral branch work
        YYYY-MM-DD-<slug>.md <- Individual notes for significant branch decisions
```

### `identity/` — Digital Twin Foundation
The core of your AI persona.
```
identity/
  me.md               <- Your role, preferences, bio, and "Digital Twin" context
```

### `personal/` — Life Management
Personal goals, habits, health, or hobbies.
```
personal/
  goals.md
  decisions/
    YYYY-MM-DD-<slug>.md
  travel/
    japan-trip.md
```

### `dating/` — Relationship Context
Preferences, logs, or profiles.
```
dating/
  preferences.md
  decisions/
    YYYY-MM-DD-<slug>.md
  profiles/
    tinder-bio.md
```

### `global/` — Cross-Sphere Knowledge
Learnings, patterns, and decisions that apply across all areas of life.
```
global/
  decisions/
    YYYY-MM-DD-<slug>.md
  patterns/
    YYYY-MM-DD-<slug>.md
  learnings/
    YYYY-MM-DD-<slug>.md
```

### `_meta/` — Infrastructure
Maintained by maintenance commands and hooks.
```
_meta/
  index.md            <- "Map of the Brain" (auto-rebuilt by /brain-map)
  sessions/
    YYYY-MM-DD-HHMMSS.md  <- Per-session summaries (written by Stop hook, read by SessionStart)
```

---

## Scoping Model

The `brain` command resolves scopes to the correct sphere and type directory:

| Level | Scope | Example Path | When to use |
|-------|-------|--------------|-------------|
| Global | `--scope global` | `global/decisions/2026-07-01-<slug>.md` | Applies across all work/life |
| Repo | `--scope <repo>` | `projects/<repo>/decisions/2026-07-01-<slug>.md` | Specific to a codebase |
| Branch | `--scope <repo>/<branch>` | `projects/<repo>/branches/<branch>/2026-07-01-<slug>.md` | Ephemeral feature work |
| Category | `--scope <category>` | `<category>/decisions/2026-07-01-<slug>.md` | Any sphere (dating, personal, writing, work, etc.) |

Index files (e.g. `projects/<repo>/decisions.md`) are maintained automatically as wikilink lists for human navigation alongside the individual notes.

---

## Brain Note Frontmatter

Every note created by `brain` includes:

```yaml
---
title: "Human-Readable Title"
type: decision          # decision | pattern | mistake | question | learning
scope: cpx              # as passed to --scope
created: 2026-07-01
updated: 2026-07-01
tags:
  - decision
  - cpx
related:
  - "[[path/to/auto-discovered-note]]"
---
```

Notes created by `init` also include `related: []` and `updated:`.

---

## Session Context

`_meta/sessions/` holds per-session summary files named by timestamp (`YYYY-MM-DD-HHMMSS.md`). This pattern is concurrent-session safe — each session writes its own file with no shared state. `SessionStart` and `PostCompact` hooks read the last 3 files to restore recent context.

---

## Path Normalization Rules

1. **Lowercase**: `Projects` → `projects`
2. **Hyphenate**: `My Repo` → `my-repo`
3. **Strip Underscores**: `user_settings` → `user-settings`
4. **No Trailing Slashes**: (for note paths)

---

## Organic Growth

Everything outside the core schema is organic. Claude should follow these rules when adding content:

- **List First**: Always `list` the parent folder to see existing naming patterns.
- **Prefer Depth**: Don't create top-level folders if the content fits in an existing sphere.
- **Ask if Unsure**: If a piece of knowledge doesn't clearly fit into a known sphere, ask the user where to place it.
