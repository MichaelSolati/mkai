# Grammar

## Second person and first person

Address the reader as *you*, not *we*. Assume the reader is the one doing the tasks or making the decisions, and reserve *user* for the person using the software your reader builds.

- Recommended: "This document shows you how to develop an app for your organization."
- Not recommended: "This document shows the user how to develop an app for their organization."

When you're telling the reader to do something, the imperative works fine since *you* is implied ("Click Submit"). First-person plural (*we*, *our*, *us*) is okay when it clearly refers to your organization — just make sure the antecedent is obvious. Pick one audience (developer, sysadmin, and so on) and address them consistently throughout a document.

## Active voice

Default to active voice, where the subject performs the action, so readers can tell who or what is doing something.

- Recommended: "Send a query to the service. The server sends an acknowledgment."
- Not recommended: "The service is queried, and an acknowledgment is sent."

Passive voice is fine when you want to emphasize the object over the actor ("The file is saved"), de-emphasize the actor, or when the actor doesn't matter to the reader ("The database was purged in January").

## Sentence structure

Put circumstances, conditions, or goals before the instruction, not after. That way readers can skip the instruction right away if it doesn't apply to them.

- Recommended: "To delete the entire document, click Delete."
- Not recommended: "Click Delete if you want to delete the entire document."

## Contractions

Write in an informal tone and use common two-word contractions (*you're*, *don't*, *there's*), including negation contractions like *isn't* and *can't* — readers are more likely to miss a lone "not" when skimming than to misread "don't." Don't invent nonstandard contractions (*guides're*) and don't use three-word ones (*mightn't've*).

## Present tense

Use present tense for general behavior that isn't tied to a specific time.

- Recommended: "Send a query to the service. The server sends an acknowledgment."
- Not recommended: "Send a query to the service. The server will send an acknowledgment."

Future tense is fine for something that genuinely happens later (an async process, a step that runs on a schedule), but don't use it to describe how a feature will behave after some future release, and avoid the hypothetical *would*.

## Pronouns

Make sure every pronoun's antecedent is unambiguous — don't force the reader to guess what *it* or *this* refers to.

- Recommended: "If you type text in the field, the text doesn't change."
- Not recommended: "If you type text in the field, it doesn't change."

Follow demonstrative pronouns (*this*, *these*) with a noun ("Set this value to true," not "Set this to true"). Skip gendered pronouns (*he*, *she*, *he/she*) in favor of singular *they*. Keep optional relative pronouns like *that* and *which* in place rather than dropping them for brevity. Avoid first-person pronouns except in FAQs, first-person-authored docs, or *we* referring to your organization by name. Distinguish *that* (restrictive clause, no comma) from *which* (nonrestrictive clause, comma before it); use *who* for people and *whose* as the possessive of both *who* and *which*.

## Articles (a, an, the)

Keep articles in your writing, including in headings and titles — dropping them for brevity hurts readability and makes translation harder.

- Recommended: "Create a VM instance"
- Not recommended: "Create VM instance"

## Prepositions

There's no rule against ending a sentence with a preposition — place it wherever the sentence reads best. Include prepositions that add clarity, cut the ones that don't, and avoid stacking too many in one sentence.

- Recommended: "See the client library documentation for the language you're interacting with."
- Not recommended: "See the client library documentation for the language with which you're interacting."

## Possessives

Add *'s* to singular nouns (including ones ending in *s*) and just an apostrophe to plural nouns ending in *s*.

- Recommended: "Modify each vector's record." / "Extend the models' capabilities."

If a possessive feels awkward, rewrite the sentence instead of forcing it. Don't form possessives from product, feature, or trademark names — use the name as a modifier or rephrase with *of* instead ("monitor Google Search performance," not "Google Search's performance"). Company names can take a possessive ("Google's new office") when not used as a trademark. Don't make code items possessive; possessive the noun that follows them instead ("the wordCount method's return value," not "wordCount's return value").

## Pluralization

Use standard US English plurals and avoid *'s* for plurals, since that can be confused with a possessive or contraction.

- Recommended: "APIs, SKEs, and IDEs"
- Not recommended: "API's, SKE's, and IDE's"

Match subject and verb number carefully in long or compound subjects, and use a plural after *one or more* but a singular after *more than one*. Add *es* to abbreviations ending in *s*, *sh*, *ch*, or *x* (OSes, BMXes). Keep spelled-out terms and their abbreviations matched in number ("virtual machines (VMs)," not "(VM)"). Use singular units with the number 1 and plural for everything else, including 0 and decimals — but never pluralize a unit abbreviation used with a number ("64 GB," not "64 GBs"). Don't pluralize or possessive product/feature trademarks, and don't manually pluralize class names — add a plural noun after them instead ("Intent objects," not "Intents"). Skip parenthetical optional plurals like "key(s)" — commit to one form, or use "one or more" if you need to cover both.

## Verb forms in reference documentation

In reference docs, describe what a method does, not what the developer uses it to do — so the verb typically takes an *-s*.

- Recommended: "tasks.insert: Creates a new task on the specified task list."
- Not recommended: "tasks.insert: Create a new task on the specified task list."

## Full guide

https://developers.google.com/style/person
https://developers.google.com/style/voice
https://developers.google.com/style/sentence-structure
https://developers.google.com/style/contractions
https://developers.google.com/style/tense
https://developers.google.com/style/pronouns
https://developers.google.com/style/articles
https://developers.google.com/style/prepositions
https://developers.google.com/style/possessives
https://developers.google.com/style/pluralization
https://developers.google.com/style/reference-verbs
