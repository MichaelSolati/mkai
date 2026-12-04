# docdocgoose (🦆🦆🪿)

docdocgoose reviews the comments, docstrings, and markdown in a change set. It deletes docs that restate the code, fixes docs that no longer match it, trims the rest, and flags anything that needs a human decision.

Named for the game: it walks the circle of your docs, tapping each one. Keep, keep, **delete**.

## Install

```bash
npx skills add MichaelSolati/skills --skill docdocgoose
```

## Use

Ask your agent to run `/docdocgoose`, or just ask for a doc pass. You can name a target:

- Nothing: uncommitted and untracked changes.
- A path: every doc in that file or directory.
- A branch name: the diff against the merge-base with the default branch.
- `<sha>..<sha>`: a commit range.

Ask for a preview, such as "dry run" or "just show me what you'd change", to see each verdict as `file:line VERDICT before → after` without editing. Ask it to add missing docs, such as "fill in the gaps", to let it write new docs. Otherwise, it writes the docs that your change made necessary, and it lists other gaps and asks before writing them.

## How it works

Each doc gets one verdict: KEEP, TRIM, DELETE, FIX, FLAG, or ADD. The skill checks that a doc is true before it asks whether the doc is useful. It writes new docs only for gaps your change introduced, or when you ask for them or say yes when it asks. It leaves tool directives, license headers, generated files, and docs that a doc generator or lint rule requires.
