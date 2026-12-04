# Word choice

## Abbreviations

Abbreviations cover acronyms (pronounced as a word, like NATO), initialisms (spelled out letter by letter, like CIA), and shortened words (like "Dr." or "etc."). The technical distinction between acronyms and initialisms rarely matters — it's fine to call both "acronyms." Words with a genuinely short form, like "app" or "sync," aren't abbreviations at all, so don't punctuate them like one; if you're unsure whether a word counts as a short form or an abbreviation, try saying it — if you'd say it as a word in conversation, treat it as a word.

Abbreviations exist to save the reader time, so use standard ones your audience will recognize, and don't abbreviate terms that are tangential to your document's main topic just because you can. Spell out an abbreviation on first use with the abbreviation in parentheses, then use the short form for every mention after that — unless the term is common enough that spelling it out adds nothing (AI, API, HTML, URL, USB, and file formats like PDF or XML rarely need spelling out). Italicize both the spelled-out term and the abbreviation together, and only capitalize the spelled-out form if it's already a proper noun — capital letters in the abbreviation don't justify capitalizing the long form.

Recommended: data manipulation language (DML)
Not recommended: Data Manipulation Language (DML)

Skip i.e., e.g., and internet slang like "tl;dr" or "ymmv" — write out what you mean instead. Don't use acronyms or shortened words as verbs ("use SSH," not "ssh into"), and don't add periods to acronyms or initialisms (periods on shortened words are fine, except for date/time abbreviations or country and state abbreviations). For "a" versus "an" before an abbreviation, base it on how your audience would pronounce the term out loud, not on its spelling.

## Product names

Follow the official capitalization of any brand, product, service, or open-source term — most Google product names are title case (every word capitalized except articles and prepositions), matched to how the owner writes it. If an official name legitimately starts lowercase, keep it lowercase even at the start of a sentence, though it's better to rework the sentence so you're not opening with a lowercase word.

Recommended: You can use macOS to run the app.
Not recommended: macOS can run the app.

Feature names are usually lowercase unless officially capitalized otherwise — match precedent from other docs about that feature if you're not sure. Use a product's full trademarked name rather than inventing a shorthand, except when you're intentionally matching a UI label; if you do abbreviate, make clear you still mean the same product. Skip "the" before a product name unless it's modifying something else, but do use "the" before tool and API names ("the Transcoder API," "the gcloud CLI"). Never turn a product or feature name into a verb.

## Trademarks

Follow whatever usage guidelines the trademark owner publishes. The core rule: a trademark is always a modifier in front of a noun, never a noun by itself, and never a verb. Don't pluralize a trademark or make it possessive — that changes it.

Recommended: Another option is to use a Chromebook notebook computer.
Not recommended: Another option is to use a Chromebook.

## Spelling

There's no dedicated "spelling" page in the style guide — that URL redirects straight to the word list (see below), which is where Google's spelling and usage rulings actually live. For anything not covered there, the guide's fallback dictionary is Merriam-Webster; when an entry lists multiple spellings, use the first one listed, since that's the more common form (for example, "canceled" over "cancelled").

## Filenames

Keep file and directory names lowercase (most Unix-like systems are case-sensitive, so mismatched case breaks searches), and use hyphens rather than underscores to separate words — search engines treat hyphens as spaces but often ignore underscores entirely, which can hurt discoverability. Stick to standard ASCII alphanumeric characters, and avoid generic names like "document1.html." If you're adding a file to a directory that already uses underscores throughout, match that existing convention instead of introducing hyphens partway through.

Recommended: avoiding-cliches.jd
Sometimes OK (matching existing convention): avoiding_cliches.jd
Not recommended: avoidingcliches.jd

When you reference a specific filename in text, put it in code font and follow it with the word "file." When discussing a file type generally, use the type's formal name rather than its extension — say "a PNG file," not "a .png file." Don't use file types as verbs either ("extract a zip file," not "unzip a zip file").

## Word list

The word list is a large, continuously maintained glossary of individual term rulings — preferred spelling, hyphenation, capitalization, "use with caution" flags, and "don't use" calls with suggested replacements. It's too large and too granular to summarize point-by-point here, and doing so would just be recreating someone else's reference work. Treat it as a lookup tool: consult it live whenever you hit a specific word or term question rather than trying to memorize its contents.

https://developers.google.com/style/word-list

## Full guide

https://developers.google.com/style/abbreviations
https://developers.google.com/style/product-names
https://developers.google.com/style/trademarks
https://developers.google.com/style/spelling
https://developers.google.com/style/filenames
https://developers.google.com/style/word-list
