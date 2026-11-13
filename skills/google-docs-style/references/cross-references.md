# Cross-references and linking

## When and how to link

Cross-references point readers to nonessential information that adds to their understanding. Use them carefully — every link is a decision point that adds cognitive load and a chance for the reader to lose their place.

**Choose links selectively.** Only add a link when it's the most relevant destination for the reader's need. When a definition, a brief explanation, or a couple of steps would do, put that content on the page instead of sending readers elsewhere. Reserve links to third-party docs for cases where you'd otherwise have to duplicate someone else's standards or software documentation.

**Avoid duplicate links.** Link to the same destination once, in the most useful spot. Repeat a link only when you're pointing at a different section of the target page, the page is long enough that the links are far apart, or there are genuinely separate entry points (for example, a procedure section and a troubleshooting section).

**Write descriptive link text.** Use either the exact target page title or a short, descriptive phrase — put the important words first, and don't reuse the same link text for different destinations in one document. Avoid vague text like "this document," "this article," or "click here," and avoid using a raw URL as the link text (an exception applies to legal documents like a Terms of Service page).

- Recommended: `For more information, see Load balancing and scaling.`
- Not recommended: `For more information, see this document.`

If the link text includes an abbreviation, spell out both the long form and the abbreviation. If it includes a command or code element, keep that element in code font within the link.

**Introduce links consistently.** When a cross-reference gets its own sentence, use "For more information, see..." or "For more information about..., see...". Add the "about..." clause whenever the link text alone doesn't make clear why you're sending the reader there. Use "see," not "on," to introduce a reference.

**Clarify unexpected link behavior.** Tell readers up front if a link downloads a file, opens an email client, jumps to another section on the same page, or jumps to a section on a different page. Don't force links to open in a new tab — let the reader decide. If you must open a new tab, say so in the link text.

**Skip external-link icons.** Don't rely on an icon to signal that a link leaves the site; if it matters, say so in the surrounding text.

**Handle punctuation and formatting around links.** Keep punctuation like periods outside the link tags. Don't wrap link text in quotation marks. For an unlinked reference, use quotation marks for a short work or section title, and italics for a full-length work's title.

**Avoid external links in navigation.** Keep a documentation set's table of contents pointing within the set; if you must link out from navigation, make it obvious to the reader that they're leaving.

**Style link text visually.** Make link text a distinct color from body text, underline links only, and change the color of visited links so readers can tell what they've already read.

## Make headings into link targets

You can turn a heading into a link target by giving it a custom `id` (or an `a name` anchor). Many content-management systems generate anchors automatically, but a custom anchor is worth adding when you want a shorter anchor string, when the heading covers content that's likely to be linked often, or when you plan to revise the heading text later — automatically generated anchors change when heading text changes, which breaks existing links.

To add a custom anchor in HTML, wrap the heading in a `section` with an `id`, using lowercase words separated by hyphens (for example, `introduction-to-everything`).

If you revise a heading after publishing, keep the anchor in the old form rather than letting the system regenerate it, unless the anchor itself contains a term you need to remove. If you do have to change an anchor, update any known inbound links — old links will still reach the page but land at the top instead of the specific section.

## Full guide

https://developers.google.com/style/cross-references
https://developers.google.com/style/headings-targets
