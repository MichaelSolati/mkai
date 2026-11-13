# Punctuation

## Colons

Use a colon to introduce closely related information, like a list or an
explanation. The text before the colon must stand alone as a complete
sentence — don't write "The fields are:" when you mean "The fields are as
follows:". Lowercase the first word after the colon unless it starts a proper
noun or a multi-sentence explanation. When you're choosing between a colon and
a dash to introduce something, reach for the colon; it's the more standard
choice in technical docs.

## Commas

Always use the serial (Oxford) comma before the final "and" or "or" in a list
of three or more — it prevents real ambiguity. Put a comma after an
introductory word or phrase ("Finally, ..."). When "and," "but," "or," or
another coordinating conjunction joins two independent clauses, add a comma
before the conjunction unless both clauses are short ("Type your ID and click
OK" needs no comma). Between an independent and a dependent clause, add a
comma only if the sentence would be misread without one. Set off nonrestrictive
"which" clauses with a comma, and generally skip the comma before "because"
unless it's introducing a nonrestrictive clause.

## Dashes

Use the em dash (—, no surrounding spaces) to mark a break or interruption in
a sentence. Don't substitute a hyphen or an en dash for it. Skip the en dash
entirely in your writing — use a hyphen or the word "to" for ranges instead.
And don't use any dash to separate a term from its description in a list; use
a colon, a period, or an HTML description list instead.

Recommended: Appendix A: My first appendix
Not recommended: Appendix A—My first appendix

## Ellipses

Avoid ellipses in your own writing — just trim the unneeded material instead
of marking the gap. They're acceptable inside a quotation to show omitted
text, but never at the very start or end of the quoted material. If the
omitted span crosses a sentence boundary, use four dots (three ellipsis
points plus the closing period). Keep the three dots together, with a space
before and after unless punctuation immediately follows. In UI documentation,
drop any ellipsis that appears on a button or menu label ("Save …") unless
omitting it would cause confusion.

## Hyphens

Hyphenate for clarity, not by rigid rule — check your documentation's own
convention, then this guide's word list, then Merriam-Webster, in that order.

- Skip the hyphen between a prefix and its root ("metadata," "preprocessing"),
  except before a capitalized word or number ("non-Google," "post-2000"), for
  the prefixes "self-" and "cross-," or where it's needed to avoid misreading.
- Prefer closed compound nouns ("webpage," "workaround") over hyphenated or
  open forms once a term is well established.
- Hyphenate a compound modifier before a noun when it aids clarity
  ("well-designed app," "Android-specific techniques"), but drop the hyphen
  once the same compound follows a verb ("The app is well designed").
- Hyphenate a number with a spelled-out unit before a noun ("a 64-bit system"),
  but don't hyphenate an abbreviated unit — use a nonbreaking space instead
  ("200 GB disk").
- Don't hyphenate "-ly" adverbs ("publicly available," not
  "publicly-available").
- For number ranges, use a hyphen, not an en dash, and never mix hyphens with
  words like "from" and "to" in the same range.

## Parentheses

Don't bury important information inside parentheses — some readers skip over
them entirely. Before reaching for parentheses, ask whether commas, a dash, a
semicolon, or a separate sentence would work just as well. If you do use them
mid-sentence, keep the parenthetical short. A period that ends a full,
standalone sentence inside parentheses goes inside the closing parenthesis;
otherwise it goes outside.

Recommended: Enter a six-digit hex number (for example, 228B22), and then click OK.

## Periods

End every complete sentence with a period unless it's a question. Skip the
period after headings. When a sentence ends with quoted material, put the
period inside the closing quotation mark — unless the quoted text is a literal
string like a keyword, in which case punctuation stays outside. When a
sentence ends inside parentheses, put the period after the closing parenthesis
unless the whole sentence is contained within them. Don't let a period run
directly against a URL or file path at the end of a sentence — rewrite the
sentence, or put the URL on its own line, so the period is clearly not part of
the address. Use exclamation points sparingly: never in concept or reference
docs, rarely in procedures, and only occasionally in blog posts or tutorials
to mark real milestones.

## Quotation marks

Use straight quotation marks and straight apostrophes, not curly ones — code
requires straight marks, so staying consistent everywhere makes writing and
reviewing easier. Reserve quotation marks in prose for direct quotes,
metaphorical uses that aren't already established terms, article-length
titles, and references to a section you can't link to directly; use italics
for full-length work titles instead. Commas and periods go inside the closing
quotation mark, except when the quoted text is a literal string like a
keyword — then punctuation stays outside so the string stays exact. Use single
quotation marks only for a quote nested inside another quote, or in code
examples that call for them.

## Semicolons

Avoid semicolons where you can. They're acceptable to join two closely related
independent clauses, to precede a conjunctive adverb like "therefore" that
connects two independent clauses, or to separate list items that already
contain their own commas.

Recommended: This setup places the head-tracked node below the Main Camera; therefore, only the stereo cameras are affected by the user's head motion.

## Slashes

Avoid slashes outside of code. Don't use them to join alternatives — spell out
"or" instead of "and/or," and prefer "five or six times" over "5/6 times."
Skip slash-based date formats and slash abbreviations like "w/" or "c/o";
write the words out. Use forward slashes in file paths and URLs (backslashes
only for Windows paths), and if a long URL must break across a line, break
right after a slash — never insert a hyphen to do it. Write fractions as
decimals or the % sign rather than with a slash, since "3/4" can read as
either three-quarters or "3 or 4."

## Full guide

https://developers.google.com/style/colons
https://developers.google.com/style/commas
https://developers.google.com/style/dashes
https://developers.google.com/style/ellipses
https://developers.google.com/style/hyphens
https://developers.google.com/style/parentheses
https://developers.google.com/style/periods
https://developers.google.com/style/quotation-marks
https://developers.google.com/style/semicolons
https://developers.google.com/style/slashes
