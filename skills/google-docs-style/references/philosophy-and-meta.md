# Philosophy and meta-guidance

## Highlights

The highlights page is the guide's own cheat sheet — the points it considers most important, organized into four buckets.

Tone and content: be conversational and friendly without being frivolous, don't pre-announce anything, use descriptive link text, write accessibly, and write for a global audience.

Language and grammar: use second person ("you," not "we"), use active voice, use standard American spelling and punctuation, and put conditions before instructions, not after.

Formatting, punctuation, and organization: use sentence case for titles and headings, numbered lists for sequences and bulleted lists for everything else, description lists for paired data, serial commas, code font for code, bold for UI elements, and unambiguous date formats.

Images: always provide alt text, and use high-resolution or vector images when practical.

## Philosophy of the style guide

This guide documents Google's house style — it isn't claiming to be objectively correct, an industry standard, or a substitute for a style guide you already follow, and it isn't legal advice. Following it doesn't limit what Google can change in its own docs, and not reading it doesn't excuse you from behaving ethically and lawfully.

The guide mostly skips explaining *why* behind each rule. Three reasons: many decisions trace back to accessibility, localization, and clarity, and restating that every time would get repetitive; many rules are just one reasonable choice among several, picked for consistency's sake; and too much explanation clutters a page when readers usually want a quick answer. When reasoning is worth calling out, it shows up on the What's new page instead.

## What's new

A running changelog of guidance updates, going back to the guide's 2017 public release. Useful as a historical record, but not a page you'd summarize for content — it's a list of dated edits (new word-list entries, clarified rules, reorganized pages) rather than standalone guidance. Recent entries include softened wording around terminology and translation costs, new cross-references between optional steps and optional headings, and a push toward literal, precise language over figurative language that can read as ableist or unnecessarily graphic.

## Future features

Don't document features or products that don't exist yet, even in passing or "coming soon" language — get legal sign-off before pre-announcing anything. This connects directly to present tense and timeless documentation: write about the product as it is today, not as it will be.

## Write for a global audience

Your reader may not be a native English speaker, and your text may pass through translation. Distinguish three related ideas: localization (adapting content for a specific country, including currencies and units), translation (converting language to language), and internationalization (designing content so it's easy to localize later, like isolating UI strings).

Practical guidance for writing translatable, globally clear text:

- Prefer simple words and short sentences over fancy ones — say "use" instead of "utilize," and keep sentences short since English tends to expand when translated into other languages.
- Avoid phrasal verbs where a single verb works (exceptions exist, like "sign in" and "set up").
- Don't stack more than two nouns as modifiers, and place words like "only" right next to what they modify.
- Use active voice and present tense; avoid uncommon verb forms.
- Don't reuse the same word for different senses, and skip directional language like "above" or "below."
- Keep helper words and relative pronouns ("that," "which," "then") even when casual English would drop them — they resolve ambiguity for both readers and translators.
- Define abbreviations and clarify ambiguous pronouns so a translator working with an isolated string of text can still follow along.
- Be consistent: same term for the same concept everywhere, standard sentence order (subject-verb-object), conditional clause before the instruction, parallel list structure, and consistent formatting and capitalization.
- Write inclusively: avoid culturally specific references, idioms, humor, and seasonal references (August isn't summer everywhere), and use a diverse set of example names.
- Keep new information out of screenshots and images, since images don't get translated.

Recommended: "This document uses the following terms:" — not recommended: "This document makes use of the following terms."

## Prescriptive documentation

Write prescriptive (opinionated) documentation: tell the reader what to do, not a menu of options. This shapes a document's structure (state a clear purpose and organize around it), which example scenarios and procedures you choose (the most common real use case), and which sample commands you show (the ones that solve the typical case, not every possible flag).

Word choice carries the weight of prescriptiveness. Match the auxiliary verb to what you actually mean:

- Required action: "must," or rewrite as a direct imperative.
- Recommended action: "We recommend..." or "Google recommends..."; "should" is acceptable only for a broadly recognized recommendation.
- Optional action: "can."
- Expected outcome: state it as a fact ("The process returns 10 items").
- Possible outcome: "might" or "can."

Avoid "should" as a hedge — it leaves the reader unsure whether an action is truly required. "The value should be true" is ambiguous; say instead whether the reader must set it, the server sets it, or what to do if it isn't set.

## Third-party content

Don't copy text, images, code, logos, or speech from another source — paraphrase and link instead, since copying can violate copyright. This includes dictionaries, encyclopedias, Wikipedia, other companies' docs, and GitHub content, even open source content, since license terms vary and you often can't assume free reuse. When in doubt, don't use it.

Recommended: define a concept in your own words and cite where more detail lives. Not recommended: quoting a definition verbatim with a citation link.

## Timeless documentation

Write about the product as it exists right now — skip words that anchor your text to a moment in time or assume the reader knows earlier or later versions. Words like "now," "new," and "currently" age badly and quietly go wrong once the product moves on.

This matters because documentation often outlives the moment it was written: timeless writing cuts maintenance burden and doesn't lean on the reader having context from a past release. Time-based language is fine in genuinely time-stamped content — release notes, blog posts, press releases — just not in product or reference docs describing current capabilities.

Words to avoid in that context: "as of this writing," "currently," "does not yet," "eventually," "existing," "future"/"in the future," "latest," "new"/"newer," "now," "old"/"older," "presently"/"at present," "soon." If you must reference a change, anchor it to a specific date or version instead of a relative time word.

Recommended: "These subcommands let you interact with HTTP load balancing." Not recommended: "These *new* subcommands let you interact with HTTP load balancing."

## Write accessible documentation

Roughly 15% of the world's population has an accessibility need, and accessible writing improves the experience for everyone. Key practices:

- Avoid ableist language; make every part of a page reachable by keyboard alone; test with a screen reader.
- Use semantic HTML (don't use `<em>` just for italics), avoid unnecessary font styling, and don't force manual line breaks.
- Avoid camel case, all caps, and heavy punctuation (exclamation points, semicolons) — screen readers handle these inconsistently.
- Keep sentences short (aim under 26 words), break up long blocks of text with headings and lists, front-load the important point of a paragraph, and avoid double negatives.
- Use a proper heading hierarchy — don't skip levels, don't use headings with no content, and use a single H1 per page.
- Write link text that makes sense out of context; never use "click here." Warn readers when a link does something unexpected, like downloading a file.
- Give every image an alt attribute (empty alt text for purely decorative images), never put must-know information only in an image, and prefer SVG over PNG.
- Caption and transcribe audio and video; skip flickering or flashing elements entirely.
- Introduce tables in the preceding text, mark header cells properly, and don't merge cells.
- Don't rely on color, size, or position alone to convey meaning — pair it with a text cue.
- Skip directional language like "above," "below," or "right-hand side" — it breaks for screen readers and for right-to-left languages. Say "preceding" or "following" instead, and refer to elements by their visible label rather than a visual description like "the bell icon."

Recommended: "In the preceding diagram, clients run jobs on multi-team or single-team clusters." Not recommended: "In the diagram above, clients run jobs on multi-team or single-team clusters."

## Full guide

https://developers.google.com/style/highlights
https://developers.google.com/style/whats-new
https://developers.google.com/style/philosophy
https://developers.google.com/style/future
https://developers.google.com/style/translation
https://developers.google.com/style/prescriptive-documentation
https://developers.google.com/style/other-sources
https://developers.google.com/style/timeless-documentation
https://developers.google.com/style/accessibility
