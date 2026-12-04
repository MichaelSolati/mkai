# Google docs style

Google docs style makes your agent write like the
[Google Developer Documentation Style Guide](https://developers.google.com/style):
conversational but precise, second person, active voice, sentence case, and no fluff.

## Install

```bash
npx skills add MichaelSolati/skills --skill google-docs-style
```

## How it works

The skill summarizes the guide's rules so the agent can apply them quickly. It covers
voice and tone, grammar, structure, formatting, numbers and dates, UI element names,
word choice, punctuation, code samples, cross-references, images and tables, and the
guide's philosophy. The agent reads the detailed pages in `references/` only when it needs
an edge case.

Use it for:

- Chat replies, explanations, and summaries.
- Written artifacts such as docs, READMEs, PR descriptions, code comments, and commit
  messages.

The skill is a summary, not a copy of the guide. For full detail, see the
[canonical pages](https://developers.google.com/style).

## Customize

The guide's own advice applies: these are guidelines, not rigid rules. To change a rule
for your own use, add the exception to your agent's instructions instead of editing the
files in this skill.
