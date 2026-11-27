# Vault Structure

## Principles

Folders are created as you use them, not from a fixed schema. You and the agent create new top-level folders and subfolders as content accumulates, so there's no empty scaffolding.

Existing names are never changed. New names follow the slug convention: lowercase letters and digits joined by hyphens. A new name with no ASCII letters or digits (such as `日本語`) is refused, so pick one that has some.

---

## Core spheres

The vault has top-level folders, called spheres, for different areas of your life and work.

### `projects/`: engineering and code

Per-repo and per-branch knowledge. `brain` creates individual notes in typed subfolders.
```
projects/
  <repo-slug>/
    index.md              <- Repo overview
    decisions/
      index.md            <- Wikilink index of the decision notes
      YYYY-MM-DD-<slug>.md  <- Individual decision note with frontmatter + related links
    patterns/
      index.md
      YYYY-MM-DD-<slug>.md
    branches/
      <branch-slug>/
        index.md          <- Wikilink index of the branch notes
        YYYY-MM-DD-<slug>.md <- Individual notes for significant branch decisions
```

### `identity/`: your persona

The core of your AI persona.
```
identity/
  me.md               <- Your role, preferences, and bio
```

### `personal/`: life management

Personal goals, habits, health, or hobbies.
```
personal/
  goals.md
  decisions/
    YYYY-MM-DD-<slug>.md
  travel/
    japan-trip.md
```

### `global/`: cross-sphere knowledge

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

### `_meta/`: infrastructure

`index-update` and session hooks maintain this folder.
```
_meta/
  index.md            <- Map of the vault (rebuilt by `index-update`)
  sessions/
    YYYY-MM-DD-HHMMSS[-<sid>].md  <- Per-session summaries (read by `recent-sessions`)
```

---

## Scoping

`brain` resolves `--scope` to a folder:

| Level | Scope | Example path | Use it when |
|-------|-------|--------------|-------------|
| Global | `--scope global` | `global/decisions/2026-07-01-<slug>.md` | The note applies across all work and life. |
| Repo | `--scope <repo>` | `projects/<repo>/decisions/2026-07-01-<slug>.md` | The note is specific to one codebase. |
| Branch | `--scope <repo>/<branch>` | `projects/<repo>/branches/<branch>/2026-07-01-<slug>.md` | The note covers short-lived feature work. |

The skill files any scope other than `global` under `projects/` and slugifies it, so `--scope "My Repo"` becomes `projects/my-repo/`. `brain` also lists each note in the `index.md` of the folder it lands in, such as `projects/<repo>/decisions/index.md`.

---

## Brain note frontmatter

Every note that `brain` creates includes this frontmatter:

```yaml
---
title: "Human-readable title"
type: decision          # decision | pattern | mistake | question | learning
scope: my-repo          # the normalized scope
created: 2026-07-01
updated: 2026-07-01
tags:
  - decision            # your --tags, or the note type when you pass none
related:
  - "[[path/to/auto-discovered-note]]"
---
```

Notes that `init` creates have `title`, `type`, `created`, `updated`, `status`, and `related: []`.

---

## Session context

`_meta/sessions/` holds one summary file per session, named by timestamp (`YYYY-MM-DD-HHMMSS.md`). A note the `session-stub` hook writes adds the session id when the agent gives one (`YYYY-MM-DD-HHMMSS-<sid>.md`), so the `-<sid>` suffix is optional. Without a session id, the hook uses a stable id built from the project folder and the date, so it writes one note per project per day. Each session writes its own file, so concurrent sessions never share state. `recent-sessions --top N` prints the latest N files (a file in that folder without a timestamp name, such as a README, is not a session and is skipped), which is how an agent restores recent context. The optional `session-stub` hook writes these files. The skill doesn't.

---

## Path rules

Two rules cover every command.

**Existing paths are used exactly as you type them.** `read`, `search`, `patch`, `meta`, `inject`, `delete`, and the other commands that work on notes already in the vault never change a name. This keeps them working in a vault that doesn't follow the slug convention, such as one with a `Projects/My Note.md`.

**New names are slugified.** `write`, `append`, `init`, `brain`, `folder-create`, `rename`, `move`, `folder-rename`, and `folder-move` slugify the parts of a path that don't exist yet. For `rename` and `folder-rename`, that's the new name. For `move` and `folder-move`, it's any destination folder that doesn't exist yet, and the item you move keeps its name. Folders and files that exist keep their exact names. For example, in a vault that has a `Projects/` folder:

| You write to | The skill creates |
|--------------|-------------------|
| `Projects/My New Idea` | `Projects/my-new-idea.md` |
| `Projects/Sub Folder/Deep Note.md` | `Projects/sub-folder/deep-note.md` |
| `Café Notes/Day One` | `cafe-notes/day-one.md` |
| `Projects/Old Note.md` (exists) | `Projects/Old Note.md`, updated in place |

Every path is cleaned before use, and each change prints a `[obsidian] normalized path: ...` notice on stderr. A backslash is read as `/`, a leading `/` is dropped, and `.` and empty segments are removed (`docs/./a.md` and `docs//a.md` both become `docs/a.md`). A path with `..`, `?`, or `#`, or one that is empty, is refused.

A slug has only lowercase ASCII letters and digits, joined by single hyphens. A leading underscore on a folder name stays (`_meta`), and so does a known file extension (`plain.txt` stays `plain.txt`, `Photo.PNG` becomes `photo.png`). A dot followed by anything else is part of the title, so `Node.js` becomes `node-js.md` and `Notes v2.0b` becomes `notes-v2-0b.md`. The known extensions are the `FILE_EXTENSIONS` set in `scripts/paths.py` (Obsidian's note, canvas, base, image, audio, video, and PDF types, plus `txt`, `json`, `csv`, `zip`, `docx`, `xlsx`, and `pptx`). A file with any other extension gets `.md` added, so an existing file such as `x.psd` can't be read, moved, or deleted until its extension is added to that set (the command looks for `x.psd.md` and reports it missing). `brain` also slugifies the scope and the title.

**New content never overwrites a note by accident.** If a new name would land on a note that already exists, the commands behave like this:

| Command | The exact path you typed exists | Your path is new, but its slug exists |
|---------|--------------------------------|---------------------------------------|
| `write` | Replaces that note. | Stops with an error. Pass `--force` to overwrite. |
| `append` | Adds to that note. | Stops with an error. Pass `--force` to append anyway. |
| `init` | Stops with an error. Pass `--force` to replace it. | Stops with an error. Pass `--force` to replace it. |
| `brain` | Not applicable. | Adds `-2`, `-3`, and so on. It never overwrites. |

For example, with `notes/my-note.md` in the vault, `write "notes/My Note"` stops with an error that names `notes/my-note.md`. To update that note, use its exact path.

`rename`, `move`, `folder-rename`, and `folder-move` also stop with an error when the target already exists. A rename that only changes letter case (`Foo.md` to `foo`) works on case-insensitive vaults (macOS, Windows), and stops only if the folder lists both spellings. `rename` gives an attachment the extension it already has when `--to` has none (`pic.png --to logo` gives `logo.png`). `move` and `folder-move` take `--to /` (or `.`) for the vault root. Folder commands read at most 50 folders down. A deeper tree stops `folder-delete` and `folder-move` with an error before anything changes, and listing commands such as `link-health` warn on stderr and skip what is below. A folder move changes nothing unless every target is free. `folder-move` and `folder-rename` compare destination names without regard to case, so a destination that holds `B.md` refuses a source `b.md`. If the destination tree is more than 50 folders deep, or any listing under the destination fails, the move stops with an error (exit 1) and says "Nothing moved."

Every command also applies these safety rules: remove a leading `/`, remove a trailing `/` from note paths, add `.md` when the name has no known file extension (see the list above; `Node.js` is a title), and reject paths that contain `?`, `#`, or a `..` segment. This applies to destinations too. The skill prints a notice when it changes a path.

---

## Links when a name changes

`rename`, `move`, `folder-rename`, and `folder-move` keep links to what moved working, in two layers:

1. **Obsidian.** The move goes through Obsidian, which rewrites links itself when **Settings > Files and links > Automatically update internal links** is on (the default). In testing, it rewrote wikilinks, aliases, headings, embeds, frontmatter links, and Markdown links, and it left code alone. It writes a bare `[[name]]` as a full-path link.
2. **The skill.** Afterward, the skill reads every note once and rewrites any link that still points at the old path or name. This covers a vault where that setting is off. When it changes something, it prints `Updated links in N note(s).` When Obsidian already did the work, it prints nothing.

The skill's pass fixes links that point at the moved note. It also rebases the moved note's own `./` and `../` Markdown links to other notes when the note changes folder. A link that resolves from the new folder is left as is, even if it now reaches a different note. This is also the result when **Automatically update internal links** is off. The skill also leaves links to attachments alone.

The table shows what the skill's own pass does:

| Link form | Example | Result |
|-----------|---------|--------|
| Wikilink with a path | `[[docs/old-note]]` | Points at the new path. |
| Wikilink with a name only | `[[old-note]]` | Points at the new name, but only when no other note had that name before the move. Otherwise it's left alone, because the skill can't tell which note it meant. If another note already has the new name, the link gets the full path instead (`[[z/new]]`), so it keeps its meaning. A move that keeps the name leaves it unchanged. For an attachment, the name is counted against every file, not only notes. |
| Alias, heading, or block | `[[old-note#Part\|text]]` | The alias, heading, or block part is kept. |
| Embed | `![[old-note]]` | Handled like a wikilink. |
| Frontmatter link | `related: - "[[docs/old-note]]"` | Handled like a wikilink. |
| Markdown link | `[text](docs/old-note.md)` | Points at the new path. |
| Relative Markdown link | `[text](./old-note.md)`, `[text](../docs/old-note.md)` | Read from the folder of the note that holds the link, and rewritten relative to that folder. A `./` prefix stays. |
| Relative link in the moved note | `[text](../docs/other.md)` | Rebased so it still reaches `other.md` from the note's new folder. A link that resolves from the new folder stays as it is, even if it now reaches a different note. |

Matching is on the whole path or name and ignores case, so `[[Notes/A]]` is found when `notes/a.md` moves, and a link to `notes/ab` doesn't change when `notes/a` moves. The new spelling follows the case you wrote: all lower case, all upper case, or first letter raised. Any other mix gets the note's real spelling. If two notes differ only in case, a path must match exactly and a bare name is left alone. `delete` and `folder-delete` find backlinks the same way. Links inside code blocks and inline code (including spans with a double backtick) aren't touched. Partial-path links, such as `[[sub/old-note]]` for `docs/sub/old-note.md`, aren't rewritten. A link target, heading, or alias longer than 1000 characters isn't recognized, so it isn't rewritten.

---

## Index upkeep

Some commands keep index files current for you:

- `write`, `append`, `init`, `brain`, `move`, and `delete` add or remove a wikilink entry in the `index.md` of the folder the note lives in. If that file doesn't exist, the command creates it with a heading, in one append request, so two commands that both find no index keep both entries. `rename` updates the entry. Root-level notes, `index.md` files, and paths that match `_meta/skill-ignore.md` are skipped. The first time a command needs the ignore list, it copies `skill-ignore-template.md` to `_meta/skill-ignore.md` in the vault.
- `write`, `append`, `init`, `folder-create`, `delete`, `rename`, `move`, `folder-rename`, `folder-move`, `folder-delete`, and `brain` rebuild `_meta/index.md`. `index-update` does the same on demand, and `index-update --dry-run` prints the result without writing anything, including the ignore file.
- If you delete `_meta/index.md` or `_meta/skill-ignore.md`, the next command that writes recreates it.

Matching is exact. Removing `notes/a` leaves the entry for `notes/ab` alone. Hand-written links in the forms `[[a]]` and `[[notes/a.md]]` count as the entry for `notes/a`. Removing a note drops only a list item that holds nothing but the link. A line with other text or other links is left alone.

If a command can't update an index because Obsidian is offline, the TLS pin fails, or the key is rejected, it prints `[obsidian] Index not updated: <reason>` on stderr and still exits 0, since the note write already succeeded. The same line appears, as `could not read <index path>`, when the index exists but can't be read for any other reason. The command then writes nothing to that index, rather than replace it with a new stub. A fatal error on any index step after the note is written, including in `brain`, prints the same line and the command still exits 0.

The API has no conditional writes, so removing, renaming or retitling an entry, and the check for an entry that is already there, read the index and then write it back. Two commands that change one index at the same moment can lose a removal or rename, or add an entry twice. Run the command again to fix it. Two writers that both saw a 404 keep both entries, but the index may end up with a duplicate `# Heading`.

A new index is `# Heading`, a blank line, then the entries. The heading is the folder name with each `-` or `_` turned into a space and each word capitalized (`3d-printing` becomes `3d Printing`). Only the first letter of a word stays upper case. An entry's title, when you give none, is the file name without its date prefix, written the same way (`2026-07-01-use-jwt.md` becomes `Use Jwt`). Each entry ends with a newline. An index that uses CRLF line endings keeps them. In a title, `|` becomes `-`, `[` and `]` are dropped, and any line break or run of spaces becomes one space.

Only the folder a note lives in gets an index. Its parent folders don't list their subfolders.

### Removing folders that are left empty

Deleting or moving the last note out of a folder leaves the folder and its index behind. Obsidian keeps empty folders, so the skill does too unless you ask:

- Without a flag, `delete` and `move` print a hint when a folder is left with only its index.
- With `--prune`, they remove that folder, and then each parent in turn, as long as what's left is an index the skill made: a heading and no entries. An `index.md` with your own writing in it stops the removal, and the command says why.
- If that check fails because Obsidian is offline, the key is rejected or the TLS pin fails, the command exits 3, 4 or 5. Obsidian has already moved or deleted the note by then. Any other listing error is ignored, and the command exits 0.
- `folder-rename`, `folder-move`, and `folder-delete` remove the folder they emptied, as long as every file moved or was deleted, because the whole folder was the target. If a file fails, the command still moves or deletes the rest, fixes links for what moved, lists each failure, and exits 1; run it again to finish the files that didn't move or delete (a partial move prints `Moved N of M file(s)`). Index entries for moved files are added after all moves, and a folder whose own `index.md` didn't move yet gets none until a later run moves it. A note whose links couldn't be updated is listed and also exits 1; edit those links by hand. An error that stops `folder-rename` or `folder-move` (Obsidian offline, a bad key) reports how many files moved and which didn't, fixes links for the ones that did, and exits 3, 4 or 5 as usual; run it again once the cause is fixed. `folder-delete` prints no progress for such an error: it exits 3, 4 or 5 and you list the folder to see what is left. `folder-rename` also changes the folder's `index.md` heading from the old name's title to the new one, but only when the heading is exactly the one the skill wrote for the old name (or the `3D Printing` form older versions wrote); a heading you edited stays. `folder-move` keeps the folder's name, so its heading stays. They handle every file in the folder, including images and other attachments, not only notes.

### Ignoring paths

To keep paths out of the indexes and the vault map, list patterns in `_meta/skill-ignore.md`, one per line. The skill ignores blank lines, lines that start with `#`, and lines that start with a space. Spaces and tabs at the end of a line are dropped.

| Pattern | Matches |
|---------|---------|
| `drafts/` | A folder named `drafts` at any depth, and everything inside it. |
| `/drafts/` | Only the top-level folder `drafts`, and everything inside it. |
| `projects/secret/` | That folder and everything inside it, at that path only. |
| `projects/*/private/` | A folder `private` at any depth under `projects/`, and everything inside it. |
| `secret` | A file or folder named `secret`, at any depth, and everything inside a folder of that name. |
| `*.tmp` | A file or folder whose name fits the glob, at any depth. |
| `scratch.md` | A file with that name, in any folder. |

A pattern with a `/` before its end, or a leading `/`, is anchored: it matches the path from the vault root. A pattern without one matches a single name at any depth. A trailing `/` limits the pattern to folders, so `secret/` doesn't match a file named `secret`. `*` and `?` are globs and are case-sensitive; in an anchored pattern `*` also crosses `/`, but in an unanchored pattern it doesn't, so `a*b` no longer matches `a/x/b`. Anything inside a matching folder is ignored too.

Change to note: `drafts/` used to match only the top-level folder. It now matches a `drafts` folder at any depth, so if you relied on the top-level form, nested `drafts` folders now stay out of the index auto-add as well. Write `/drafts/` to keep the top-level-only match.

The skill applies the patterns to index entries and to the vault map, which leaves off every sphere, sub-folder and type folder that matches.

### Older vaults

Earlier versions kept brain indexes beside the folders (`decisions.md`, `notes.md`). The skill no longer reads or updates those files, and the vault map doesn't link them. To move them over, see `legacy-index-migration.md`.

---

## Growing the vault

Everything outside the core spheres grows as you add content. When you add content, follow these rules:

- **List first.** Run `list` on the parent folder to see the existing naming patterns.
- **Prefer depth.** If the content fits in an existing sphere, don't create a new top-level folder.
- **Ask if unsure.** If you can't tell where a piece of knowledge belongs, ask the user.
