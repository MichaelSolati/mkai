# Migrating older brain indexes

Earlier versions of the skill listed brain notes in files that sat beside their folders. The skill now lists them in the folder's own `index.md`. It doesn't convert old files for you, because some of them hold your own notes. This page covers how to do it by hand, one file at a time.

## What changed

| Old file | New file |
|----------|----------|
| `global/<type>s.md` | `global/<type>s/index.md` |
| `projects/<repo>/<type>s.md` | `projects/<repo>/<type>s/index.md` |
| `projects/<repo>/branches/<branch>/notes.md` | `projects/<repo>/branches/<branch>/index.md` |

`<type>s` is `decisions`, `patterns`, `mistakes`, `questions`, or `learnings`.

Entry format also changed:

| Old entry | New entry |
|-----------|-----------|
| `- [[projects/r/decisions/2026-01-01-use-jwt]] — Use JWT` | `- [[projects/r/decisions/2026-01-01-use-jwt\|Use JWT]]` |

After the change, the skill stops updating the old files, and `_meta/index.md` stops linking them. Nothing is deleted or rewritten until you do it.

## Before you start

1. Run `link-health` and note the broken links, so you can tell old problems from new ones.
2. Find the old files: `list projects/<repo>`, `list global`, and `list projects/<repo>/branches/<branch>`. A match is a `<type>s.md` file next to a `<type>s/` folder, or a `notes.md` in a branch folder.
3. For each one, run `backlinks <old file>` to see which notes link to it. Those links need updating after the move.

## Convert one file

Do these steps for each old file. Work on a single file first and check the result before you do the rest.

1. Read the old file: `read projects/<repo>/decisions.md`.
2. Check what's in it. If it holds only lines like `- [[...]] — Title`, it's safe to convert. If it also holds your own writing, such as a flat log for a branch, keep that text and move it into the new index by hand.
3. Rewrite each entry into the new format, with the title after a `|` and no `—`.
4. Add the entries to the new index. Use `write` if `decisions/index.md` doesn't exist yet, or `append` if it does. The exact path is used as you type it, so there's no slugifying.
5. Check that every note in the folder is listed: `list projects/<repo>/decisions` and compare it with the index. Notes that were missing from the old file can be added the same way.
6. Point the links you found in step 3 at `decisions/index`. Use `read` and `write` on each linking note, or `patch` for a single edit.
7. Run `delete projects/<repo>/decisions.md --dry-run` and check the backlinks it lists. When the list is empty, run it again without `--dry-run`. Depending on your Obsidian **Deleted files** setting, the file goes to a trash you can recover it from.
8. Run `index-update` so the vault map picks up the new index.

## After you finish

Run `link-health` again and compare it with your list from before. Any new broken link points at an old file you haven't converted or a link you haven't updated.

## Don't use `move` for this

`move projects/<repo>/decisions.md --to projects/<repo>/decisions` creates `decisions/decisions.md`, not `decisions/index.md`. `rename` can't change folders. Convert the content as above instead.
