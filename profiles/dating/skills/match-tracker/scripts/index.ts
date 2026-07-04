#!/usr/bin/env node
import {readFileSync} from 'fs';
import {Command} from 'commander';
import {CLIError, ConnectionError, loadConfig, getApiKey, getApiUrl} from '@mkai/obsidian';
import {ok, err, emit} from './types';
import {MatchTrackerClient} from './client';
import {CAPTURE_TYPES} from './anecdotes';

const program = new Command();
program
  .name('match-tracker')
  .description('Dating match tracker — all output is JSON for agent consumption. Run any command with --help for full flag details.');

function makeClient(): MatchTrackerClient {
  const cfg = loadConfig();
  return new MatchTrackerClient(getApiUrl(cfg), getApiKey(cfg) ?? '');
}

// Wraps a namespace call: catches errors and emits the correct MTResult.
async function run<T extends object>(cmd: string, fn: () => Promise<{result?: T; data?: T; warnings?: string[]} | T>): Promise<void> {
  try {
    const raw = await fn();
    // Unwrap {result, warnings} or {data, warnings} patterns
    if (raw && typeof raw === 'object' && ('result' in raw || 'data' in raw)) {
      const {result, data, warnings = []} = raw as {result?: T; data?: T; warnings?: string[]};
      emit(ok(cmd, result ?? data ?? raw, warnings));
    } else {
      emit(ok(cmd, raw));
    }
  } catch (e) {
    if (e instanceof ConnectionError) { emit(err(cmd, 'OBSIDIAN_UNREACHABLE', 'Obsidian REST API is not responding. Is Obsidian running with the Local REST API plugin enabled?')); return; }
    if (e instanceof CLIError) { emit(err(cmd, 'ERROR', e.message, (e as unknown as {extra?: Record<string, unknown>}).extra)); return; }
    emit(err(cmd, 'INTERNAL_ERROR', String(e)));
  }
}

// ─── Matches ─────────────────────────────────────────────────────────────────

program
  .command('list-matches')
  .description('List all tracked matches with their status, platform, last exchange date, and next scheduled event.')
  .option('--status <status>', 'Filter by status (e.g. my-turn, waiting-on-reply, scheduling). Use "all" to include every status.')
  .action(async opts => run('list-matches', () => makeClient().matches.list({status: opts.status})));

program
  .command('match-summary <slug>')
  .description('Get a full summary of a match: profile, conversation meta, and all upcoming and past events.')
  .option('--include-conversation', 'Also include the raw conversation log in the response')
  .action(async (slug, opts) => run('match-summary', () => makeClient().matches.summary(slug, {includeConversation: opts.includeConversation})));

program
  .command('new-match')
  .description('Create a new match — writes profile.md and conversation.md in the vault and adds them to the dating index.')
  .requiredOption('--name <name>', 'First name of the person (used as the slug base)')
  .option('--platform <platform>', 'App or context you matched on (e.g. Hinge, Bumble, IRL)')
  .option('--matched <YYYY-MM-DD>', 'Date you matched — defaults to today')
  .option('--what-caught-eye <text>', 'What made you interested — added to the Pre-Match Strategy section')
  .option('--profile-file <path>', 'Import an existing profile markdown file to use as the profile body')
  .option('--force', 'Create even if a match with the same name already exists on the same platform')
  .action(async opts => run('new-match', () => makeClient().matches.create({
    name: opts.name, platform: opts.platform, matched: opts.matched,
    whatCaughtEye: opts.whatCaughtEye, profileFile: opts.profileFile, force: opts.force,
  })));

program
  .command('update-match <slug>')
  .description('Update a section of a match profile, or change their status.')
  .requiredOption('--section <section>', 'Profile section heading to update, or "status" to change match status')
  .option('--content <text>', 'Content to write to the section')
  .option('--file <path>', 'Read content from this file instead')
  .option('--operation <op>', 'How to apply the content: append | prepend | replace', 'append')
  .action(async (slug, opts) => run('update-match', async () => {
    const content = opts.file ? readFileSync(opts.file, 'utf-8') : (opts.content ?? '');
    return makeClient().matches.update(slug, opts.section, content, opts.operation);
  }));

program
  .command('stale-matches')
  .description('Find matches with no recent interaction (message, event, or match date) within the threshold.')
  .option('--days <n>', 'Days of inactivity threshold', '5')
  .option('--include-archived', 'Include matches with archived, ghosted, or ended status')
  .action(async opts => run('stale-matches', () => makeClient().matches.stale({days: Number(opts.days), includeArchived: opts.includeArchived})));

program
  .command('find-match <name>')
  .description('Find a match by name when you don\'t know the exact slug. Returns one result if unambiguous, or multiple candidates with a bio snippet so you can ask the user which one they mean.')
  .action(async name => run('find-match', () => makeClient().matches.find(name)));

program
  .command('disambiguate <old_slug>')
  .description('Rename a match slug — copies profile and conversation to a new slug and updates all related event files.')
  .requiredOption('--to <new_slug>', 'The new slug to assign (will be slugified automatically)')
  .action(async (old_slug, opts) => run('disambiguate', () => makeClient().matches.disambiguate(old_slug, opts.to)));

// ─── Conversations ────────────────────────────────────────────────────────────

program
  .command('log-exchange <slug>')
  .description("Log a message she sent. Inserts it into the correct date section of the conversation log and sets status to 'my-turn'.")
  .option('--her <text>', 'Her message text')
  .option('--her-file <path>', 'Read her message from this file')
  .option('--read <timestamp>', 'When she sent it: HH:MM, YYYY-MM-DD, or "YYYY-MM-DD HH:MM" — defaults to now')
  .action(async (slug, opts) => run('log-exchange', async () => {
    const herText = opts.herFile ? readFileSync(opts.herFile, 'utf-8') : (opts.her ?? '');
    return makeClient().conversations.logExchange(slug, herText, {timestamp: opts.read});
  }));

program
  .command('log-reply <slug>')
  .description("Log a message you sent. Inserts it before the current section separator and sets status to 'waiting-on-reply'.")
  .option('--my <text>', 'Your message text')
  .option('--my-file <path>', 'Read your message from this file')
  .option('--sent <timestamp>', 'When you sent it: HH:MM, YYYY-MM-DD, or "YYYY-MM-DD HH:MM" — defaults to now')
  .action(async (slug, opts) => run('log-reply', async () => {
    const myText = opts.myFile ? readFileSync(opts.myFile, 'utf-8') : (opts.my ?? '');
    return makeClient().conversations.logReply(slug, myText, {timestamp: opts.sent});
  }));

program
  .command('new-brief <slug>')
  .description('Write a pre-date or post-date brief note for a match, optionally linking it to a calendar event.')
  .option('--date <YYYY-MM-DD>', 'Date for the brief — defaults to today')
  .option('--event <event_id>', 'Calendar event ID to link this brief to')
  .option('--content <text>', 'Brief content')
  .option('--file <path>', 'Read brief content from this file')
  .action(async (slug, opts) => run('new-brief', () => makeClient().conversations.newBrief(slug, {date: opts.date, event: opts.event, content: opts.content, file: opts.file})));

program
  .command('assemble-context <match_slug>')
  .description('Build a full context block for this match — profile, conversation log, your dossier, voice samples, and unused anecdotes. Feed to an agent for reply crafting.')
  .option('--stage <stage>', 'Conversation stage label for the context header (e.g. "early texting", "post-first-date")')
  .option('--purpose <purpose>', 'What you want to do (e.g. "craft a reply", "plan date ideas") — added to the context header')
  .action(async (slug, opts) => run('assemble-context', () => makeClient().conversations.assembleContext(slug, {stage: opts.stage, purpose: opts.purpose})));

// ─── Calendar ─────────────────────────────────────────────────────────────────

program
  .command('schedule <match_slug>')
  .description('Create a calendar event for a match. Checks for conflicts first unless --force is passed.')
  .requiredOption('--date <YYYY-MM-DD>', 'Date of the event')
  .option('--start <HH:MM>', 'Start time')
  .option('--end <HH:MM>', 'End time')
  .option('--where <location>', 'Location or venue name')
  .option('--activity <activity>', 'Type of date (coffee, dinner, walk, etc.) — used in the event title')
  .option('--notes <text>', 'Planning notes to include in the event file')
  .option('--notes-file <path>', 'Read planning notes from this file')
  .option('--tz <timezone>', 'IANA timezone (e.g. America/New_York) — auto-inferred from location if omitted')
  .option('--buffer-minutes <n>', 'Extra buffer time (minutes) to check around the event when detecting conflicts', '0')
  .option('--force', 'Schedule even if conflicts are detected')
  .action(async (match_slug, opts) => run('schedule', () => makeClient().calendar.schedule(match_slug, opts.date, {
    start: opts.start, end: opts.end, where: opts.where, activity: opts.activity,
    notes: opts.notes, notesFile: opts.notesFile, tz: opts.tz,
    bufferMinutes: Number(opts.bufferMinutes), force: opts.force,
  })));

program
  .command('list-events')
  .description('List calendar events, optionally filtered by date range, match, or status.')
  .option('--from <YYYY-MM-DD>', 'Show events on or after this date')
  .option('--to <YYYY-MM-DD>', 'Show events on or before this date')
  .option('--with <match>', 'Filter to events for a specific match slug or name')
  .option('--status <status>', 'Filter by event status (scheduled, completed, cancelled, no-show)')
  .option('--upcoming', 'Show only future non-cancelled events (shortcut for --from today)')
  .action(async opts => run('list-events', () => makeClient().calendar.listEvents({fromDate: opts.from, toDate: opts.to, withMatch: opts.with, status: opts.status, upcoming: opts.upcoming})));

program
  .command('check-conflict')
  .description('Check whether a proposed time slot conflicts with any existing scheduled events.')
  .requiredOption('--date <YYYY-MM-DD>', 'Date to check')
  .option('--start <HH:MM>', 'Proposed start time')
  .option('--end <HH:MM>', 'Proposed end time')
  .option('--buffer-minutes <n>', 'Buffer time (minutes) to pad around the proposed slot', '0')
  .option('--exclude <event_id>', 'Event ID to exclude from the check (useful when rescheduling)')
  .action(async opts => run('check-conflict', () => makeClient().calendar.checkConflict(opts.date, {start: opts.start, end: opts.end, bufferMinutes: Number(opts.bufferMinutes), exclude: opts.exclude})));

program
  .command('event-summary <event_id>')
  .description('Get the full details of a calendar event — frontmatter fields and all body sections parsed separately.')
  .action(async event_id => run('event-summary', () => makeClient().calendar.eventSummary(event_id)));

program
  .command('update-event <event_id>')
  .description('Update fields of an existing calendar event. Re-checks conflicts if the date or time changes.')
  .option('--date <YYYY-MM-DD>', 'New date for the event')
  .option('--start <HH:MM>', 'New start time')
  .option('--where <location>', 'New location')
  .option('--status <status>', 'New status (scheduled, completed, cancelled, no-show)')
  .option('--outcome-file <path>', 'Replace the Outcome section with content from this file')
  .action(async (event_id, opts) => run('update-event', () => makeClient().calendar.updateEvent(event_id, {date: opts.date, start: opts.start, where: opts.where, status: opts.status}, {outcomeFile: opts.outcomeFile})));

program
  .command('cancel-event <event_id>')
  .description('Mark a calendar event as cancelled and optionally record a reason.')
  .option('--reason <reason>', 'Why the event was cancelled — appended to the event note')
  .action(async (event_id, opts) => run('cancel-event', () => makeClient().calendar.cancelEvent(event_id, {reason: opts.reason})));

program
  .command('complete-event <event_id>')
  .description('Mark a calendar event as completed and optionally write Outcome and Reflection sections.')
  .option('--outcome-file <path>', 'Replace the Outcome section with content from this file')
  .option('--reflection-file <path>', 'Replace the Reflection section with content from this file')
  .action(async (event_id, opts) => run('complete-event', () => makeClient().calendar.completeEvent(event_id, {outcomeFile: opts.outcomeFile, reflectionFile: opts.reflectionFile})));

// ─── Anecdotes & Profile ──────────────────────────────────────────────────────

program
  .command('capture <type>')
  .description(`Save something to your personal dossier or anecdote collection. Valid types: ${CAPTURE_TYPES.join(', ')}`)
  .option('--content <text>', 'The content to capture')
  .option('--file <path>', 'Read content from this file')
  .option('--tags <tags>', 'Comma-separated tags (for anecdotes)')
  .option('--title <title>', 'Short title (for anecdotes)')
  .option('--length <length>', 'Story length: short | medium | long (for anecdotes)')
  .option('--hook <hook>', 'What situation this story works for (for anecdotes)')
  .action(async (type, opts) => run('capture', () => {
    const content = opts.file ? readFileSync(opts.file, 'utf-8') : (opts.content ?? '');
    return makeClient().anecdotes.capture(type, content, {tags: opts.tags, title: opts.title, length: opts.length, hook: opts.hook});
  }));

program
  .command('list-anecdotes')
  .description('List stored anecdotes, optionally filtered by tags or by match they have not been used with.')
  .option('--tags <tags>', 'Comma-separated tag filter — only return anecdotes matching at least one tag')
  .option('--unused-with <match>', 'Only return anecdotes not yet used with this match (name or slug)')
  .option('--limit <n>', 'Maximum number of anecdotes to return')
  .action(async opts => run('list-anecdotes', () => makeClient().anecdotes.list({tags: opts.tags, unusedWith: opts.unusedWith, limit: opts.limit ? Number(opts.limit) : undefined})));

program
  .command('mark-anecdote-used <anecdote_id>')
  .description('Record that you used an anecdote, updating the last-used date and optionally the with-match list.')
  .option('--with <match>', 'Name or slug of the match you used it with')
  .option('--date <YYYY-MM-DD>', 'Date you used it — defaults to today')
  .action(async (anecdote_id, opts) => run('mark-anecdote-used', () => makeClient().anecdotes.markUsed(anecdote_id, {withMatch: opts.with, date: opts.date})));

program
  .command('voice-refresh')
  .description('Replace the voice samples file in the vault with a new set of texting samples. Used to calibrate the context for reply crafting.')
  .requiredOption('--samples-file <path>', 'Path to a markdown file containing your texting voice samples')
  .action(async opts => run('voice-refresh', () => makeClient().anecdotes.voiceRefresh(opts.samplesFile)));

program
  .command('view-my-profile')
  .description('Read your personal dossier (quick facts, notes, preferences, dealbreakers, etc.).')
  .option('--section <section>', 'Read only a specific section heading from the profile')
  .option('--include-voice', 'Also include voice samples in the response')
  .action(async opts => run('view-my-profile', () => makeClient().anecdotes.viewProfile(opts.section, {includeVoice: opts.includeVoice})));

program
  .command('update-my-profile')
  .description('Write to a section of your personal dossier.')
  .requiredOption('--section <section>', 'The heading of the section to update')
  .option('--content <text>', 'Content to write')
  .option('--file <path>', 'Read content from this file')
  .option('--operation <op>', 'How to apply the content: append | prepend | replace', 'append')
  .action(async opts => run('update-my-profile', () => {
    const content = opts.file ? readFileSync(opts.file, 'utf-8') : (opts.content ?? '');
    return makeClient().anecdotes.updateProfile(opts.section, content, {operation: opts.operation});
  }));

// ─── Main ─────────────────────────────────────────────────────────────────────

async function main() {
  if (process.argv.length <= 2 && process.stdout.isTTY) {
    const {default: App} = await import('./tui/App.js');
    const {render} = await import('ink');
    const React = await import('react');
    render(React.default.createElement(App));
    return;
  }

  await program.parseAsync(process.argv);
}

main();
