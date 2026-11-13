# Images, tables, and examples

Source: https://developers.google.com/style/images, https://developers.google.com/style/footnotes,
https://developers.google.com/style/tables, https://developers.google.com/style/format-examples,
https://developers.google.com/style/examples

## Images

Use an image only when it explains something visually that words can't. For screenshots,
capture just the relevant UI — don't include the whole window if you only need to show
one button or menu item.

- Introduce every image with a complete sentence beforehand (end it with a colon if the
  image follows immediately, otherwise a period). You don't need an intro sentence for a
  screenshot that immediately follows procedural steps describing that UI.
- Prefer SVG for diagrams; fall back to PNG. Never use a transparent background, and use
  a modern video format instead of animated GIF.
- Don't put text, code, or terminal output into an image — use real, selectable text
  instead.
- Never include personally identifying information in a screenshot. If a source image
  has PII, cover it with a solid opaque overlay, not a blur or mosaic (those can be
  reversed).
- Skip image maps; list the text references below the image instead.

Alt text, figure captions, and figure descriptions each do a different job:

- **Alt text** stands in for the image when it can't be seen. Write a concise sentence
  or noun phrase, under 155 characters, with real punctuation and no "Image of" prefix.
  If the image is purely decorative or repeats text already on the page, use `alt=""`.
- **Figure captions** summarize the figure, in a complete sentence with end punctuation.
  If you number figures, use the form "**Figure 1.** Description." and refer back to
  figures by number ("as shown in figure 1"), never by position ("the image above").
- **Figure descriptions** spell out, in text, any information the figure conveys that
  the caption doesn't cover. Any new information belongs in text, never introduced for
  the first time inside an image.

Avoid embedding explanatory text inside a screenshot — it breaks accessibility, search,
and localization. If you must, keep it brief and still provide the same information as
text nearby.

For crisp images on high-resolution displays, add a `srcset` with a 2x asset alongside
the standard `src`; don't scale up a low-resolution original to fake a 2x version. Let
your site's CSS position images — don't hand-place them with inline styles, don't make
them narrower than the column, and don't center them.

Recommended: `alt="Architecture of an app that's built with Apps Script."`

## Footnotes

Avoid footnotes — they're not accessible and complicate localization. Use a
cross-reference, a note, or a parenthetical instead. If nothing else will work, use a
superscript number and place the footnote at the bottom of the page.

## Tables

Reach for a table when you're presenting two-dimensional data — each item made up of
three or more related pieces of information laid out in rows and columns. For simpler
data, use something else:

- A list of single, unrelated items → a bulleted, numbered, or lettered list.
- A list of term/definition pairs → a description list.
- Only one column → that's a list, not a table.

Don't use tables to lay out a page, to arrange code snippets, or to split a long
one-dimensional list into columns just to save space. Avoid tables inside a numbered
procedure.

- Introduce a table with a complete sentence describing its purpose — screen readers
  don't always announce tables ahead of time.
- Give a table a caption only if the document has more than one table; use the form
  "**Table 1.** Description" in sentence case with no trailing period, and refer to it
  by number in text.
- A table cell can hold multiple paragraphs — use `<p>` elements, not `<br>`.
- Use `<th>` for header rows and columns instead of faking a header look with styling.
- Don't merge cells (no `colspan`/`rowspan`), and don't style the `<table>` element
  itself — let your site's CSS handle appearance and responsiveness.
- Sort rows logically, or alphabetically if there's no other order.
- Keep column headings short, in sentence case, with no trailing punctuation.
- Where you can, avoid linking directly to a table — refer to it by number instead.

## Format examples

Introduce examples with "such as," "for example," or "like," and match the phrasing to
where the example falls in the sentence.

- **Short example at the end of a sentence**: set it off with a comma, parentheses, or
  an em dash. Don't use a semicolon for this.
  Recommended: "Choose a strong encryption algorithm, such as AES-256."
  Not recommended: "Enter a name for the instance; for example, my-instance-99."
- **Short example mid-sentence**: keep it brief and set off with commas, dashes, or
  parentheses.
  Recommended: "Enter a six-digit hex number (for example, 228B22), and then click OK."
- **Longer example**: give it its own sentence, using "for example" as an adverb.
  Recommended: "You can assign tags to your virtual machine instances to categorize
  them. For example, you could tag instances by environment with `env:prod` or
  `env:dev`."

## Example domains and names

Never use real domains, email addresses, phone numbers, people's names, project names,
or other PII in an example — use placeholders or these Google-reserved fictional
substitutes instead:

- **Domains**: `example.com`, `example.org`, `example.net`, or a Google-owned
  documentation domain like `altostrat.com` or `examplepetstore.com`.
- **Email addresses**: combine an example name with an example domain, such as
  `dana@example.com`, or use a generic address like `support@example.net`.
- **Person names**: draw from Google's approved list (Alex, Amal, Ariel, Bola, Charlie,
  Dana, Kai, Quinn, Sasha, Taylor, and similar) and pair a given name with just an
  initial for a surname, such as "Dana A." Use "they/their/theirs" by default and avoid
  gendering examples unless gender is actually relevant to the content. Watch for
  stereotypes that tie certain job roles to a particular gender or ethnicity. Only use
  "Alice and Bob" when documenting a spec that already uses those names.
- **Company names**: use "Example Organization" — add a modifier like "Startup Example
  Organization" if you need to distinguish two fictional companies.
- **Phone numbers**: use a US number between 800-555-0100 and 800-555-0199 — never a
  real number.
- **IP addresses**: use the RFC 5737 IPv4 ranges (`192.0.2.0/24`, `198.51.100.0/24`,
  `203.0.113.0/24`) or the RFC 3849 IPv6 range (`2001:db8::/32`).
- **Street addresses**: use one of Google's fictional addresses rather than inventing or
  reusing a real one.
- **Project names**: make them meaningful and descriptive for the reader's context —
  never placeholders like `foo`, `bar`, or `baz`.
- **Service account IDs**: use the numeric ID `123456789012345678901`.

## Full guide

https://developers.google.com/style/images
https://developers.google.com/style/footnotes
https://developers.google.com/style/tables
https://developers.google.com/style/format-examples
https://developers.google.com/style/examples
