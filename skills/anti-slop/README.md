# Anti-slop

Anti-slop strips generic AI writing patterns from prose: banned vocabulary,
throat-clearing openers, binary contrasts, false agency, and passive voice.

## Install

```bash
npx skills add MichaelSolati/mkai --skill anti-slop
```

## How it works

The skill flags patterns that make writing sound like generic AI output. It has no
opinion about your voice.

You can use it in two ways:

- **Standalone.** The skill applies the full baseline as-is.
- **With a personal voice on top.** A calling skill can whitelist specific patterns, for
  example to allow em dashes if you write with them. The always-banned vocabulary and
  phrases in `SKILL.md` stay banned, even with a voice layered on top.

## Customize

Don't edit the files in this skill to fit your voice. Add the exception to the skill
that calls anti-slop instead. Edit anti-slop only when the baseline needs to change for
everyone.
