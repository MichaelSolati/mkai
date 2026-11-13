# Text formatting and markup

## Text-formatting summary

Reserve bold for UI elements and run-in headings — don't use it for emphasis. Use italics sparingly: reach for them when you introduce or define a term, when you're talking about a word as a word, for titles of full-length works (books, movies, web series), for mathematical variables, and for version variables. Skip italics when your wording can already carry the emphasis on its own. In Markdown, prefer `**` for bold and `_` for italics — they're easier to tell apart in a plain-text editor than `__` or `*`.

Save underlining for link text only. Use code font (`<code>` in HTML, backticks in Markdown) for inline code and user input, and code blocks (`<pre>` or triple backticks) for multi-line samples — never fake code styling by manually setting a monospace font.

A few housekeeping rules round out the page: use American English capitalization and sentence case everywhere (headings, titles, navigation), write placeholders in all caps, and don't substitute `&` for "and" except when naming a UI element that itself uses an ampersand. Keep quotation marks and end punctuation outside link text.

## Capitalization

Follow standard American English capitalization, then add a few extra constraints. Don't capitalize a word just to seem more important, and don't lean on a capital letter to distinguish meanings (readers who don't know the convention will miss it). Avoid all-caps except for official names, standard abbreviations, or when you're quoting code that's genuinely all-caps — and avoid camel case for the same reasons.

Use sentence case consistently: titles, headings, references to other headings, image captions and labels, glossary and index entries, list items, and table contents. When a title you're citing comes from a source that doesn't follow this guide, keep that source's original capitalization instead of converting it.

For a hyphenated word that opens a sentence or heading, capitalize only the first part, unless a later part is a proper noun. Skip the text following a colon in lowercase unless it's a proper noun, a heading, a quotation, or follows a label like "Note." Never name a casing convention (like "camelCase") to explain a requirement — describe the actual rule and give an example instead.

Recommended: "Enter the value in the format where there are no spaces between words and the first letter of each word is capitalized — for example, `AssertionAccount`."

## Use italics to discuss terms

Two specific cases call for italics: introducing a new term you're about to define, and referring to a word, phrase, or letter as itself ("words as words"). In both cases, use italics only — not bold, not quotation marks.

Recommended: "A Clos network is a kind of multistage circuit switching network."
Recommended: "Don't use & (ampersand) as a conjunction. Use the word and instead."

## Code in text

Use code font in ordinary sentences for anything that represents an actual piece of code or a literal value someone would type or see. That covers attribute names and values, class and method names, command output, CLI tool names (`kubectl`, `gcloud`), data types, database elements, constants, DNS record types, HTML/XML element names, enum names, environment variables, filenames and paths, HTTP content types/status codes/verbs, IAM role names, IP addresses, language keywords, placeholders, package names, port numbers, query parameters, and UI-rendered text that came from user input. If a UI element is also code-worthy, apply bold on top of the code font.

Keep code font out of domain names, product/service/organization names, and URLs meant to be clicked — those stay in regular text.

For method names in prose, drop the class name unless leaving it out would be ambiguous — write "call its `get` method," not "call its `animal.get` method." For HTTP status codes, call them "status codes" (not "response" or "error" codes) and put the number and name in code font: "an HTTP `400 Bad Request` status code." Never turn a code element into an English verb or noun form — write "send a `POST` request," not "`POST` the data," and don't pluralize or inflect a code name directly.

## HTML and semantic tagging

Pick HTML elements for what they mean, not how they render. Mark a book or movie title with `cite`, not styling alone. When there's no semantically fitting element, fall back to CSS or a purely visual element.

Don't misuse elements for layout or looks: skip frames and tables for page layout (use CSS), and don't repurpose heading elements (`h1`, `h2`) as a way to make text bigger — they're for real document hierarchy. `em` means emphasis, not "make this italic," so use `i` for italics that aren't emphatic. Likewise `strong` means strong importance, not "make this bold" — use `b` for plain bold. And `br` exists only for line breaks that are genuinely part of the content, like a poem or an address, not for adjusting visual spacing.

## HTML formatting

Follow Google's HTML/CSS Style Guide, with one exception: don't omit optional elements. The underlying conventions — indent with two spaces (never tabs), lowercase element and attribute names, no trailing whitespace — apply broadly to other doc source formats too, including YAML and Markdown.

Wrap lines at 80 characters, with two exceptions: a `meta` element needs to stay on one line no matter its length, and a URL inside a link shouldn't be broken (line breaks inside URLs break the link) — put a long URL on its own line so the surrounding text stays reviewable. Match an existing file's line-length convention if you're just making a small edit rather than reformatting everything, and never let a line break change the actual meaning of a code sample.

## Markdown versus HTML

Pick one format for a given page and stick with it — Markdown for easier writing and reading, HTML for more expressive control (especially semantic tagging and special cases like nonbreaking spaces that Markdown can't handle). There's no universal right answer; if your team or template already has a convention, follow it.

## Full guide

https://developers.google.com/style/text-formatting
https://developers.google.com/style/capitalization
https://developers.google.com/style/italics-terms
https://developers.google.com/style/code-in-text
https://developers.google.com/style/semantic-tagging
https://developers.google.com/style/html-formatting
https://developers.google.com/style/markdown
