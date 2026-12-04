# Voice and tone

## Tone

Aim for a voice that's conversational, friendly, and respectful, without slipping into slang or being overly colloquial. Write like a knowledgeable friend who understands what the reader is trying to do — casual and approachable, not pedantic or pushy.

Don't write exactly the way you talk; speech is usually more verbose and looser than good documentation should be. Aim for a tone that's conversational but not sloppy, human but not distractingly entertaining. Readers are often in a hurry and just want the information.

Keep a global audience in mind. Avoid culturally specific references, and keep sentences simple and consistent so they translate well.

Avoid:
- Buzzwords, jargon, and figurative language (including ableist language)
- Cutesy, wacky, or zany phrasing
- Placeholder filler like "please note" or "at this time"
- Starting every sentence the same way ("You can..." / "To do...")
- Exclamation points and current pop-culture references
- Words like "simply," "easily," or "quickly" in procedures
- "Please" in instructions — it overdoes the politeness

Recommended: To view the document, click View.
Not recommended: To view the document, please click View.

If your tone feels off, read the sentence aloud. If it sounds stilted when spoken, revise it — but remember these are written documents, not transcripts of speech. Above all, prioritize communicating information clearly over hitting a particular tone.

## Avoid excessive claims

Don't make claims in documentation that you can't back up or that could become false later. An excessive claim is any statement about performance, cost, or security that isn't easily verifiable, or a statement that could read as subjective or disparaging about another product.

Guidelines:
- Skip superlatives like "best," "fastest," "simplest," "never," and "always." Only use "ensure" or "guarantee" when something truly can be ensured or guaranteed.
- Back specific performance or cost claims with a cited source.
- Don't claim a product "is secure" — a single incident would make that false. Say it "helps with security" or "is designed for security" instead, since those statements stay true even after an incident.
- Be careful with claims about competitors' products — you might misunderstand how they work, or the comparison might go stale after their next release.

Write factually and objectively, and limit claims to what will stay verifiably true over the life of the document.

Recommended: Our product distributes datasets and computation in memory across a cluster, and therefore it can be faster for this scenario than ExampleCorp's product. See Performance comparison.
Not recommended: Our product is faster than ExampleCorp's product.

## Jargon

Jargon is specialized or figurative shorthand understood mainly by one group — terms like "camel case," "swim lane," or overloaded words like "solution" or "workload." Because jargon isn't universally understood, it can hurt clarity, translation, and inclusivity.

Some jargon is common enough, or important enough for search, that it's worth keeping. Before using a term, ask:

- Can you write around it? Instead of "hold a post-mortem," write "review what worked and didn't once the project finishes."
- Can you swap in a clearer, more specific term? Check the style guide's word list for approved replacements (for example, "affected area" instead of "blast radius").
- Is the term used only once? Explain it in plain language, in parentheses, or link to a definition.
- Is it used throughout the document? Define it briefly in parentheses the first time, then use it freely.
- Is it a literal command or code keyword? Keep it in code font and use it only in direct reference to that code item.

Recommended: Add a user to the allowlist (whitelist) by entering the following: `whitelist adduser EMAIL_ADDRESS`.
Not recommended: Add a user to the whitelist by entering the following: `whitelist adduser EMAIL_ADDRESS`.

## Anthropomorphism

Don't give software or hardware human qualities. Anthropomorphism is figurative language, and figurative language is imprecise and harder to translate than direct language.

Recommended: A Delimiter object specifies where to split a string.
Not recommended: A Delimiter object tells the splitter where a string should be broken.

Recommended: The PC detects a new device.
Not recommended: The PC sees a new device.

## Write inclusive documentation

Write with inclusivity and diversity in mind so your content stays precise and clear for every reader. Avoid idiomatic or figurative language that can be misread, distracting, or hard to translate.

Key practices:
- **Avoid gendered language.** Use "person-hours," not "man-hours"; "humanity," not "mankind." Watch pronoun choices in examples.
- **Avoid figurative language generally.** Skip metaphors (for example, the "pets vs. cattle" comparison for servers) and use words in their primary sense.
- **Avoid ableist language.** Replace words like "crazy," "sanity-check," "cripple," or "dummy variable" with neutral alternatives ("baffling," "final check," "slows down," "placeholder").
- **Avoid unnecessarily graphic or metaphorical terms.** Prefer precise language over dramatic shorthand (for example, describe "fencing failed nodes" rather than leaning on the acronym STONITH).
- **Write diverse, global examples.** Vary names, ages, genders, and locations; avoid US-centric references to holidays or sports; for older adults, use "older adults" rather than "the elderly" or "senior citizens."
- **Avoid divisive framing of people or features.** Don't split people into categories like "native" vs. "non-native" speakers, and avoid socially charged tech terms such as "blacklist" or "first-class citizen."
- **Replace or write around non-inclusive terms.** If a term is entrenched in the industry (like "whitelist"), name the non-inclusive term once in parentheses, then use the inclusive replacement ("allowlist") throughout. Where a term is baked into existing code or keywords (a config field named `master`, a SQL `SLAVE` keyword), format it in code font, mention it once, then switch to the preferred term for the rest of the document.
- **Discuss disability and accessibility carefully.** Don't call people without disabilities "normal" or "healthy." Research and use the terms a community prefers — some prefer identity-first language (for example, "autistic," "blind," "Deaf" communities), others prefer person-first language ("person with disabilities"). Avoid terms that project judgment ("victim of," "wheelchair-bound") and avoid euphemisms ("differently abled," "special").

Recommended: To make sure administrators get the notification, add them to an allowlist (sometimes called a whitelist).
Not recommended: You can allowlist a range of IP addresses by entering a CIDR block.

## Full guide

https://developers.google.com/style/tone
https://developers.google.com/style/excessive-claims
https://developers.google.com/style/jargon
https://developers.google.com/style/anthropomorphism
https://developers.google.com/style/inclusive-documentation
