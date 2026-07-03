---
name: match-tracker
description: "Manage dating-app matches end-to-end: create per-match dossiers and conversation logs in your Obsidian vault, log incoming exchanges, craft replies via message-crafter, schedule dates with conflict awareness, capture personal likes/dislikes/anecdotes, and keep profiles up to date — all through natural conversation. Use when someone says 'new match', 'log her reply', 'what should I say to', 'matched with', 'she said', 'update profile', 'active matches', 'schedule a date', 'am I free Saturday', 'I love X', 'I always tell this story', or wants help with an ongoing dating conversation."
argument-hint: "Who is the match and what do you need? (new match, log exchange, craft reply, update profile, schedule date, check calendar, capture like/dislike/story, list active)"
---

# Match Tracker

Script: `node ~/.mkai/profiles/dating/skills/match-tracker/dist/scripts/index.js`

Aliases for brevity:
```bash
MT="node ~/.mkai/profiles/dating/skills/match-tracker/dist/scripts/index.js"
OBS="node ~/.mkai/profiles/obsidian/skills/obsidian/dist/scripts/index.js"
```

All output is JSON: `{"ok": true|false, "command": "...", "data": {...}, "warnings": [...], "errors": [...]}`. Parse `data` directly.

## Startup

**Run these two commands silently before responding to anything.** Do not announce that you're loading context — just do it and proceed.

```bash
# Who the user is, what they like/dislike, their quick facts and dealbreakers
$MT view-my-profile

# How they text — their voice, style, and anchors
$OBS read "dating/_meta/voice-samples.md"
```

This primes you to act as them, write in their voice, and know their preferences without asking.

## Discovering Commands

Every command has built-in help. When unsure of flags or behaviour, run:

```bash
$MT --help                  # list all commands with one-line descriptions
$MT <command> --help        # full flag reference for a specific command
```

## Quick Examples

```bash
# Find a match by name (handles ambiguous names)
$MT find-match "Courtney"

# Create a new match
$MT new-match --name "Sarah" --platform Hinge --what-caught-eye "Her answer about travel"

# Log what she sent, then log your reply
$MT log-exchange sarah --her "hey! how was your weekend?" --read "2026-07-03 14:30"
$MT log-reply sarah --my "pretty great, went hiking. you?" --sent "2026-07-03 15:00"

# Assemble full context for reply crafting
$MT assemble-context sarah --stage "early texting" --purpose "craft a reply"

# Schedule a date and check conflicts first
$MT check-conflict --date 2026-07-10 --start 19:00
$MT schedule sarah --date 2026-07-10 --start 19:00 --where "Bar Pisellino" --activity drinks

# Capture something about yourself
$MT capture like --content "Japanese jazz"
$MT capture anecdote --title "The Chicago story" --content "..." --tags "travel,funny"
```

## Commands

Run `$MT --help` for the full list, or `$MT <command> --help` for a specific command.

| Group | Commands |
|---|---|
| **Matches** | `find-match` `list-matches` `match-summary` `new-match` `update-match` `stale-matches` `disambiguate` |
| **Conversations** | `log-exchange` `log-reply` `assemble-context` `new-brief` |
| **Calendar** | `schedule` `list-events` `check-conflict` `event-summary` `update-event` `cancel-event` `complete-event` |
| **Dossier** | `capture` `list-anecdotes` `mark-anecdote-used` `voice-refresh` `view-my-profile` `update-my-profile` |

> All write commands accept `--content "text"` or `--file <path>`. If both are given, whichever appears first in the command wins.

## Trigger Recognition

Route to the correct operation based on what the user says:

| Signal | Operation |
|--------|-----------|
| "new match", "matched with [Name] on [App]" | `new-match` |
| "she replied", "she said", "log this exchange", "log her reply" | `log-exchange` |
| "what should I say", "help me reply", "draft a message", "craft an opener" | `assemble-context` → `message-crafter` |
| "update [Name]'s profile", "[Name] told me she", "[Name] mentioned" | `update-match` |
| "active matches", "who am I talking to", "list my matches" | `list-matches` |
| "load up [Name]", "tell me about [Name]", "pull up [Name]" | `find-match` → `match-summary` |
| "update my voice samples", "re-calibrate my voice" | `voice-refresh` |
| "update my profile", "save this about me", "remember that I" | `update-my-profile` |
| "show my profile", "what do you know about me" | `view-my-profile` |
| "schedule a date", "I'm seeing [Name] on [date]", "set up drinks/coffee/dinner" | `check-conflict` → `schedule` |
| "upcoming dates", "what's on my calendar", "who am I seeing" | `list-events --upcoming` |
| "am I free [date]", "do I have anything that day" | `check-conflict` |
| "we rescheduled", "she cancelled", "move the date" | `update-event` / `cancel-event` |
| "the date went well/badly", "log how it went" | `complete-event` |
| "I love X", "I really like X", "I'm into X" | `capture like` (after confirmation) |
| "X drives me up the wall", "I can't stand X" | `capture dislike` (after confirmation) |
| "I always prefer X", "I'd rather X" | `capture preference` (after confirmation) |
| "I always tell the story about", "save this anecdote" | `capture anecdote` (after confirmation) |
| "what stories haven't I told [Name]", "what are my anecdotes" | `list-anecdotes --unused-with <slug>` |

When the person's name is ambiguous, use `find-match` before any other operation. When the operation is ambiguous, ask. Keep clarifying questions to one at a time.

## Name Resolution

Always resolve a name to a slug before acting. The right tool is `find-match <name>`:

- **One result, `unambiguous: true`** → use `candidates[0].slug` directly.
- **Multiple results** → surface each candidate's `name`, `platform`, `matched_date`, and `bio_snippet`. Ask the user which one. Never guess.
- **Zero results** → offer to start the new-match flow.

At new-match time, `new-match` detects collisions automatically. If a match with the same name already exists on the same platform, it returns an error with `extra.existing` and `extra.next_slug`. Present the conflict to the user and confirm before proceeding with `--force` or the suggested slug.

If two matches share a first name and need permanent disambiguation, use `disambiguate <old-slug> --to <new-slug>`. This rewrites the slug across profile, conversation, and all calendar events. Always confirm with the user before running it.

## Message Crafting

Any time the user wants to send something — a reply, an opener, an ask-out, anything — **invoke `message-crafter` via the Skill tool**. The message-crafter skill is voice-calibrated and purpose-built for this.

**The flow, every time:**

```bash
# 1. Check the calendar so you never suggest a time that's already booked
$MT list-events --upcoming

# 2. Assemble the full context block for this match
$MT assemble-context <slug> --stage "<stage>" --purpose "<what user wants>"
```

Then immediately invoke the `message-crafter` skill with `args` set to `data.context_block`.

**Stage labels to use:**
- `"early texting"` — first few exchanges, still feeling each other out
- `"building rapport"` — past opener, conversation is flowing
- `"pre-ask"` — ready to move toward meeting up
- `"post-date"` — continuing after meeting in person

**After message-crafter presents options:**
- Present the options to the user verbatim. Do not editorialize.
- **Stop. Wait.** Do not log anything, do not suggest next steps, do not ask follow-up questions yet.
- Only after the user says "I sent it" / "I went with B" / confirms: log the reply.

```bash
# 3. Only after user confirms they sent it
$MT log-reply <slug> --my-file $TMPDIR/reply.md --sent "YYYY-MM-DD HH:MM"

# 4. If an anecdote was used
$MT mark-anecdote-used <anecdote_id> --with <slug>
```

**Proactive triggers** — don't wait for the user to ask. Offer message-crafter whenever:
- They log an exchange (`log-exchange`) — follow with "Want me to draft a reply?"
- They describe what she said without asking for help — still offer.
- They're planning a date — offer to craft the ask-out message.
- The conversation has been stale for days — offer to draft a re-engagement.

## Workflow

1. **Load a match** — `find-match <name>` to resolve the slug, then `match-summary <slug>` for full context.
2. **Log exchange** — write her message to `$TMPDIR/her.md`, then `log-exchange <slug> --her-file $TMPDIR/her.md --read "YYYY-MM-DD HH:MM"`. Scan for profile signals — if found, prompt to save. Then offer to draft a reply.
3. **Craft reply** — see Message Crafting above.
4. **Log reply** — only after user confirms they sent it: `log-reply <slug> --my-file $TMPDIR/reply.md --sent "YYYY-MM-DD HH:MM"`.
5. **Schedule** — always `check-conflict --date YYYY-MM-DD` first. If clear, `schedule <slug> --date ... --start ... --where ... --activity ...`.
6. **Complete date** — `complete-event <event_id> --outcome-file $TMPDIR/outcome.md`. Offer to update her profile with anything learned.

## Auto-Capture Suggestions

During any conversation, stay alert for signals the user reveals about themselves:

| Signal | Type | Routes to |
|--------|------|-----------|
| "I love X", "I'm really into X" | `like` | `## Likes` in my-profile |
| "X drives me up the wall", "I hate X" | `dislike` | `## Dislikes` in my-profile |
| "I always prefer X", "I'd rather X" | `preference` | `## Preferences` in my-profile |
| Hard no, non-negotiable | `dealbreaker` | `## Dealbreakers & Friction` |
| Go-to spot, date idea | `date-idea` | `## Date Repertoire` |
| Recurring phrase, humor pattern | `voice-anchor` | `## Voice Anchors` |
| Concrete fact (job, neighborhood) | `fact` | `## Quick Facts` |
| Story worth retelling | `anecdote` | `dating/_meta/anecdotes.md` |
| Everything else | `note` | `## Notes` |

Preview before saving: "Want me to save that to your dossier? It would go under `## Likes`." Save on confirmation only. Never auto-write.

## Rules

**Never fabricate context.** If files don't exist for a name, say so and offer new-match flow.

**No auto-logging.** Only append sent messages after explicit user confirmation ("I sent it", "I went with B").

**Check calendar before suggesting times.** Run `list-events --upcoming` before proposing a date in any craft-reply or scheduling flow.

**TMPDIR for multi-line content.** Write to `$TMPDIR/<name>.md` and pass via `--file`. Never inline multi-line content as a positional argument.

**Obsidian must be running.** If offline, the CLI returns `{"ok": false, "errors": [{"code": "OBSIDIAN_UNREACHABLE", ...}]}`. Tell the user to open Obsidian with Local REST API enabled and do not proceed with vault operations.

## Related Skills

- `message-crafter` — invoked by the craft-reply flow.
- `obsidian` — vault primitives used internally by this CLI. Don't call directly.
- `my-voice` — loaded via the `writing` profile. Provides prose voice baseline as ambient context.
