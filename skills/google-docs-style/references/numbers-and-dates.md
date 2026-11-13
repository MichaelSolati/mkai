# Numbers and dates

## Numbers

Spell out ordinal numbers instead of using numerals with suffixes. Write "third," not "3rd."

For cardinal numbers, spell out zero through nine, and use numerals for 10 and up. Spell out a number that starts a sentence, or rewrite the sentence so the number lands later instead. Spell out indefinite quantities like "thousands of users," but use numerals when you need precision.

Always use numerals — even below 10 — for version numbers, technical quantities (memory, disk space, query counts, limits), page and chapter numbers, prices, numbers without units, decimals, negative numbers, percentages, dimensions, and measurements. Also switch to numerals when a small number shares a sentence with a number 10 or greater, so the two stay consistent.

Treat decimals as plural regardless of value, and always put a leading zero before a decimal point less than one: "0.3 inches," not ".3 inches."

Avoid Roman numerals; Arabic numerals scan faster. Roman numerals are acceptable for sub-steps in numbered procedures.

Express fractions as decimals when you can. If you write one out in words, hyphenate the numerator and denominator unless one of them already has a hyphen: "two-fifths."

Write percentages as a numeral plus the `%` sign with no space, except when the percentage opens a sentence — then spell out both the number and the word "percent."

Use a plain hyphen (not an en dash) for number ranges, with no surrounding spaces: "2012-2016." When several hyphenated number-based compounds modify the same word, use suspended hyphens: "one-, two-, or three-hour intervals."

For currency, make the country of the currency unambiguous. For US dollars, use commas for the thousands and a period for the decimal, with the `$` up front and no space or extra punctuation after the decimal: "$10,000," not "$10 000."

Follow standard American formatting for large numbers and decimals: commas every three digits left of the decimal point, and no digit-group separators to the right of it. This holds even for four-digit numbers, where some scientific writing skips the comma — Google style always includes it.

For dimensions, use numerals joined by a lowercase "x" with no spaces: "192x192." For exponents, follow standard math notation with no space between base and exponent.

When a numerical concept has real-world stakes — like extra fees — link to something concrete, such as a pricing calculator, so the number means something to the reader.

## Dates and times

Write dates and times so they're unambiguous for a global audience.

Use the 12-hour clock unless the product or sample you're documenting uses 24-hour time — then stay consistent with that format for the whole page. Prefer exact times, though "noon" and "midnight" are fine. Use hyphens with no surrounding spaces for time ranges ("5-10 minutes ago"). Capitalize AM/PM with a space before it ("3:45 PM"), and drop ":00" for a round hour ("3 PM").

Avoid naming time zones unless you truly need one, such as for a real scheduled event. When you do, tell the reader whether the time is local to them, match whatever timestamp format the UI shows, and spell out the region with the UTC/GMT offset in parentheses rather than abbreviating the zone name.

Spell out the month and day of the week, and always use the full four-digit year: "January 19, 2017." Put the day of the week before the month when you include it: "Tuesday, April 27, 2021." Skip the comma when you give only month and year ("hired in January 2017"). If you abbreviate a date for space (say, in a table), abbreviate every part of it consistently, and don't mix abbreviated and full forms in the same document. A comma follows the year when a full date lands mid-sentence, but not when only month and year appear mid-sentence.

Prefer dates spelled out in words over all-numeral formats, because the order of day/month/year varies by region and numeral-only dates like "04/05/09" are genuinely ambiguous. If you must use an all-numeral date, follow ISO 8601: "YYYY-MM-DD" with hyphens, and in made-up examples pick a day above 12 so readers can't misread it as a month.

When date and time appear together, put the date first: "2017-04-15 at 3 PM."

Skip season names — "summer" and "winter" mean opposite things depending on hemisphere. Use the month, quarter, or temperature instead.

## Phone numbers

Documentation phone numbers should almost always be examples, not real numbers. For US examples, use the reserved range 800-555-0100 through 800-555-0199 — never a real phone number.

Use a nonbreaking hyphen so a phone number doesn't break across lines. For North American (NANP) numbers, separate area code, exchange, and number with nonbreaking hyphens: "415‑555‑0132." For international numbers, prepend a `+` and the country code with no space: "+1‑415‑555‑0132." To show an extension, append the word "extension" and the number: "415‑555‑0132, extension 987."

## Units of measurement

Put a nonbreaking space between a number and its unit — "64 GB," never "64GB" or "64 GB" with a breaking space. The exceptions are money, percent, and angle degrees, which get no space at all: "$10," "65%," "180°." Temperature degrees do get a nonbreaking space before the degree symbol, but no space between the symbol and the scale letter (F or C); Kelvin drops the degree symbol entirely but still takes the nonbreaking space before "K."

Don't hyphenate a number-plus-unit modifier unless the hyphen is needed for clarity ("200 GB disk," but "a 128-bit system").

In a range, repeat the unit for each number and join them with the word "to," not a hyphen — a hyphen there could be misread as a minus sign: "-40 °C to 85 °C." When units multiply together, hyphenate them: "5 vCPU-hours."

You can use a lowercase "k" for thousands, with no space before it, but pair it with a noun so it isn't mistaken for kilobytes: "55k download operations."

Flag the currency when a `$` or similar symbol could mean more than one country's money, e.g. "US$10."

Prefer the word "per" over a slash for rates ("requests per day," not "requests/day"), reserving the slash for tight spaces like table cells. Only abbreviate "per" to "p" in well-established combos like "Gbps" or "MBps."

Match decimal and binary unit prefixes to what the underlying technology actually uses — don't write "MB" when you mean "MiB" (1024-based) or vice versa.

## Mathematical notation

Use HTML entities for math symbols instead of typing keyboard characters, since entities render more reliably and stay accessible. The plus sign, equals sign, and division sign are fine to type directly; everything else — minus, multiplication, not-equal, less/greater-than-or-equal, approximately-equal, square root, summation, and so on — should use its named entity (e.g., `&minus;`, `&times;`, `&ne;`).

Surround operators with a nonbreaking space on each side, and don't italicize the operators themselves. Do italicize variables: "x ≠ y."

Keep short expressions inline, with nonbreaking spaces holding the pieces together so they don't wrap awkwardly; move longer or more complex equations onto their own line.

Express fractions as decimals when possible; if written as words, hyphenate numerator and denominator unless one already has a hyphen.

For exponents, use the `<sup>` tag rather than a caret (`^`); for subscripts, use `<sub>`. Don't add a space between a base and its exponent.

You can often swap a mathematical statement for its equivalent in words, or vice versa, whichever reads more clearly — but don't force notation into a sentence if it becomes grammatically awkward or ambiguous.

For complex, multiline equations that don't render cleanly as inline HTML, use a diagram, image, or dedicated math-rendering tool instead.

## Full guide

https://developers.google.com/style/numbers
https://developers.google.com/style/dates-times
https://developers.google.com/style/phone-numbers
https://developers.google.com/style/units-of-measure
https://developers.google.com/style/mathematical-notation
