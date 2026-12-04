# Structuring content: lists, procedures, headings, paragraphs, and notices

## Lists

Decide between a list and a table when you're presenting a set of similarly structured items — don't use a list for just one item.

Pick the right list type for the job:

- **Numbered list** — steps or items where sequence matters. Nested sequential items get lowercase letters, then lowercase Roman numerals.
- **Bulleted list** — items that aren't sequential. Make it clear whether every item is required.
- **Description list** — a set of terms each paired with an explanation, like a glossary.
- **Description list with run-in headings** — bulleted terms followed inline by their explanation, useful when you want to save space.

A list item can hold more than one paragraph — use separate paragraph elements, not line breaks.

Introduce most lists with a complete introductory sentence, ending in a colon if the list follows immediately, or a period if other material comes between. Don't write a partial sentence that the list items complete.

- Recommended: "Use the Submit button for any of the following purposes: To submit the form. To indicate that you're done."
- Not recommended: "Use the Submit button to: Submit the form. Indicate that you're done."

Keep list items in parallel syntax. For capitalization and punctuation: start each item with a capital letter (unless case carries meaning, like glossary terms), and end each item with terminal punctuation unless the item is a single word, has no verb, is entirely code font, or is link text/a title — in those cases, skip the punctuation. If a list ends up with inconsistent punctuation, either rewrite for parallelism or punctuate every item consistently.

For description lists, capitalize each term, skip the period after the term, but put one after the description. For run-in headings, whether you follow the heading with a period or colon changes how you capitalize and punctuate what follows — stay consistent within the list, and don't use a dash to set off the description.

When you write a list inline in a paragraph, use serial commas, and don't tack on "etc." or "and so on" — write the intro so it's clear the list isn't exhaustive.

## Procedures

A procedure is a numbered sequence of steps for completing a task (as opposed to a general list — see the lists guidance for that).

Introduce a procedure with a sentence that adds context beyond the heading; skip it if the heading already says everything needed. End the intro with a colon if the procedure follows directly, or a period otherwise. Never write a partial sentence that the first step completes.

A single-step procedure should be one sentence formatted as a bullet, not a numbered list of one.

For sub-steps, use lowercase letters, and lowercase Roman numerals for sub-sub-steps. When a step introduces sub-steps, punctuate it like an introductory sentence.

Structure a complex step in this order: the action, then any command, then an explanation of placeholders, then more detail on the command, then its output, then the result of the action.

You can combine small sequential actions in one step using angle brackets, like "Click Next > Finish" — but don't let a combined step get too long.

If a task has more than one valid method, document the single most accessible approach and link out to alternatives rather than duplicating steps. Don't repeat a procedure you've already documented — reference and link to it instead.

Mark optional steps by starting with "Optional:" rather than "(Optional)". State where an action happens before the action itself: "In the Google Cloud console, go to the Monitoring page," not "Go to the Monitoring page in the Google Cloud console." When a step has a goal, state the goal before the action ("To start a new document, click File > New"), unless that phrasing makes a required step sound optional — then use a colon instead ("Start a new document: click File > New").

When a step produces a visible result, state the action first and the result in the same paragraph. When a step needs justification, state the action, then why it matters.

Other conventions: use an imperative verb to open each step, avoid directional language like "above" or "the right-hand side" (it breaks for accessibility and localization — use a screenshot instead), skip "please," don't lean on "run the following command" as filler (describe what the command does instead), call out when the reader needs to press Enter, and don't use keyboard shortcuts as the only instruction. If there's more than one way to do something, give just the best way.

## Headings and titles

Use sentence case everywhere, and make headings and titles descriptive and unique so readers can navigate by them.

Choose the heading style based on content type:

- Task-based heading (quickstarts, how-tos, tutorials) — open with a bare infinitive/imperative verb: "Create an instance," not "Creating an instance."
- Conceptual heading — use a noun phrase, not an -ing verb: "Migration to Google Cloud," not "Migrating to Google Cloud."

It's fine to mix both styles across sections of the same document. Avoid opening any heading with an -ing verb form, except when there's no good alternative (like "Billing" or "Pricing") — those are fine, and -ing forms are also fine later in a heading.

Use exactly one h1 per page, and don't restate the page title verbatim in a section heading on that page. Prefix optional sections with "Optional:" in the heading.

Other rules: keep punctuation simple, limit and define abbreviations, don't number headings to show sequence (let hierarchy do that), avoid code elements in headings (pair them with a descriptive noun if unavoidable), never put a link in a heading, don't skip heading levels, and don't leave a heading with no content under it. Use CSS, not a mismatched heading level, if you need different visual styling. When introducing a group of subsections, call them "the following sections," not "this section" or "these sections."

## Paragraph structure

Break content into short paragraphs so it scans well on any device. Each paragraph should cover one idea in as few sentences as possible — don't lengthen sentences just to shrink the sentence count.

A paragraph running past 5-6 sentences is usually a sign it's carrying too much; split it up or trim it. But a single-idea paragraph can validly run long, and a one-sentence paragraph is fine too.

Lead with the most important information — don't bury the point at the end, since readers don't read every word.

Left-align text; don't center, right-align, or justify it. Don't force manual line breaks inside a sentence or paragraph — they break on resized windows, different devices, and enlarged text.

## Notices

Use a notice (note, caution, warning, success) to set off information that's useful but not part of the main flow. Readers tend to skip notices, so if you're unsure whether something needs one, draft it as regular text first and decide after.

Don't overuse notices — stacking several in a row makes them lose visual weight. Avoid nesting or chaining notices; if you find yourself doing that, reorganize the content instead.

The four notice types:

- **Note** — a useful but non-critical aside.
- **Caution** — proceed carefully; something risky but recoverable.
- **Warning** — stronger than caution: don't do this, or the action may be irreversible (data loss, cost, security exposure).
- **Success** — confirms a completed action; only for interactive/dynamic content, never static pages.

Use a note only when all of these hold: the information is relevant but skippable without the reader failing, it doesn't redirect the reader down a different path, and it isn't just a continuation or result of the surrounding text. Don't use a note for a cross-reference, a prerequisite that belongs before the step, a full procedural step, or information the reader actually needs to succeed.

## Full guide

https://developers.google.com/style/lists
https://developers.google.com/style/procedures
https://developers.google.com/style/headings
https://developers.google.com/style/paragraph-structure
https://developers.google.com/style/notices
