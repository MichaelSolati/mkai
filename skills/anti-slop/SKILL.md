---
name: anti-slop
description: Strip generic AI writing patterns from prose — banned vocabulary, throat-clearing openers, binary-contrast structures, false agency, passive voice, and other AI-isms. Use when de-slopping a draft, removing AI-isms, or checking writing for genericness, with or without a personal voice profile layered on top.
---

# Anti-Slop — Universal AI-Writing Baseline

A standalone baseline for stripping generic AI writing patterns out of prose. This
skill has no opinion about *your* voice — it only flags patterns that make writing
sound like generic AI output. A caller with a personal voice can layer its own
overrides on top of this baseline. Without a caller, apply the baseline as-is.

## Loading references

**Before scanning anything, load these files:**

1. `references/phrases.md` — Banned phrases and AI-isms (throat-clearing
   openers, emphasis crutches, business jargon, adverbs, meta-commentary, vague
   declaratives).
2. `references/structures.md` — Structural anti-patterns (binary
   contrasts, negative listing, dramatic fragmentation, rhetorical setups, false agency,
   passive voice, sentence-starter and rhythm patterns).
3. `references/examples.md` — Before/after rewrite examples. Use these
   as models when suggesting fixes.

## Always-Banned AI Vocabulary

These words are banned outright. No override, no exceptions — not even for a caller with
a personal voice profile:

- delve
- leverage
- utilize
- foster
- landscape
- tapestry
- nuanced
- crucial
- multifaceted
- moreover
- furthermore
- it's worth noting
- in conclusion
- in today's fast-paced world
- in today's rapidly evolving
- game-changer
- paradigm shift
- synergy
- holistic
- robust (unless describing an actual system property)
- seamless (unless quoting a product claim)
- cutting-edge
- best-in-class

### Always-Banned Phrases

- "I hope this email finds you well."
- "I just wanted to reach out to..."
- "Per my last email..."
- "Please do not hesitate to..."
- "Great question!"
- "Excellent point!"
- "That's a really interesting thought."
- Any sentence starting with "It's important to understand that..."
- Any sentence starting with "As we all know..."

## How to apply

1. **Scan.** Read the prose against the always-banned list above, then against
   `references/phrases.md` and `references/structures.md`.
2. **Check for an override.** If the caller supplies its own override list (for
   example, a personal voice profile), skip any pattern it explicitly whitelists —
   *except* the always-banned vocabulary and phrases above, which no override touches.
3. **Flag or fix.** For each remaining violation, cite the offending line and propose a
   replacement, modeled on `references/examples.md`.
4. **Don't invent new rules.** This skill enforces the baseline it ships with. If a
   caller wants a pattern banned that isn't here, that's an edit to this skill's
   references, not an ad hoc rule applied only once.

## Standalone use

When no personal voice is layered on top, apply every rule in this skill as a hard
baseline. Nothing overrides it.
