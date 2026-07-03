import {readFileSync} from 'fs';
import {VaultClient, CLIError, parseFrontmatter, slugify} from '@mkai/obsidian';
import {BASE, CALENDAR_DIR} from './types';
import {
  today, listCalendarFiles, readEventFrontmatter, detectConflicts,
  buildEventFileContent, updateProfileDateHistory, patchFmStatus,
} from './helpers';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface EventInfo {
  event_id: string;
  path: string;
  date: string;
  start: unknown;
  end: unknown;
  where: unknown;
  activity: unknown;
  match: unknown;
  status: string;
}

export interface ScheduleResult {
  event_id: string | null;
  path: string | null;
  date: string;
  start: string | undefined;
  where: string | undefined;
  activity: string | undefined;
  match: string;
  match_link: string;
  conflicts: Record<string, unknown>[];
  message?: string;
}

export interface EventSummary {
  event_id: string;
  frontmatter: Record<string, unknown>;
  body_sections: Record<string, string>;
}

export interface UpdateEventResult {
  event_id: string;
  changes: Record<string, string>;
  conflicts: unknown[];
}

// ---------------------------------------------------------------------------
// CalendarNamespace
// ---------------------------------------------------------------------------

export class CalendarNamespace {
  constructor(private client: VaultClient) {}

  async schedule(slug: string, date: string, opts: {
    start?: string; end?: string; where?: string; activity?: string;
    notes?: string; notesFile?: string; tz?: string;
    bufferMinutes?: number; force?: boolean;
  } = {}): Promise<{result: ScheduleResult; warnings: string[]}> {
    slug = slugify(slug);
    if (!(await this.client.notes.exists(`${BASE}/${slug}/profile.md`))) {
      throw new CLIError(`No match found with slug '${slug}'. Create them first with new-match.`);
    }

    const profileContent = await this.client.notes.readRaw(`${BASE}/${slug}/profile.md`);
    const fm = parseFrontmatter(profileContent ?? '');
    const displayName = String(fm.name ?? slug.replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase()));

    const conflicts = await detectConflicts(this.client, date, opts.start, opts.end, opts.bufferMinutes ?? 0);

    let notes = opts.notes ?? '';
    if (opts.notesFile) notes = readFileSync(opts.notesFile, 'utf-8');

    if (conflicts.length && !opts.force) {
      return {
        result: {
          event_id: null, path: null, date, start: opts.start,
          where: opts.where, activity: opts.activity,
          match: slug, match_link: `[[${BASE}/${slug}/profile]]`, conflicts,
          message: `Found ${conflicts.length} conflict(s) on ${date}. Re-run with --force to schedule anyway, or pick a different time.`,
        },
        warnings: [],
      };
    }

    const calFiles = await listCalendarFiles(this.client);
    const slugActivity = opts.activity ? `-${slugify(opts.activity)}` : '';
    let eventId = `${date}-${slug}${slugActivity}`;
    let n = 2;
    while (calFiles.includes(eventId)) { eventId = `${date}-${slug}${slugActivity}-${n}`; n++; }

    const eventPath = `${CALENDAR_DIR}/${eventId}.md`;
    await this.client.notes.write(eventPath, buildEventFileContent(slug, displayName, date, opts.start, opts.end, opts.where, opts.activity, notes, opts.tz));

    const warnings = await updateProfileDateHistory(this.client, slug, eventId, opts.activity, 'scheduled');
    try {
      await this.client.notes.patchFrontmatter(`${BASE}/${slug}/conversation.md`, 'related', `"[[${CALENDAR_DIR}/${eventId}]]"`, 'append');
    } catch { /* non-fatal */ }
    warnings.push(...(await patchFmStatus(this.client, slug, 'scheduling')));

    return {result: {event_id: eventId, path: eventPath, date, start: opts.start, where: opts.where, activity: opts.activity, match: slug, match_link: `[[${BASE}/${slug}/profile]]`, conflicts}, warnings};
  }

  async listEvents(opts: {fromDate?: string; toDate?: string; withMatch?: string; status?: string; upcoming?: boolean} = {}): Promise<{events: EventInfo[]; warnings: string[]}> {
    const todayStr = today();
    const fromDate = opts.fromDate ?? (opts.upcoming ? todayStr : undefined);
    const events: EventInfo[] = [];
    const warnings: string[] = [];

    for (const eventId of (await listCalendarFiles(this.client)).sort()) {
      const fm = await readEventFrontmatter(this.client, eventId);
      if (!fm) { warnings.push(`Could not parse frontmatter for ${eventId}`); continue; }
      const eventDate = String(fm.date ?? '');
      const status = String(fm.status ?? '');
      if (fromDate && eventDate < fromDate) continue;
      if (opts.toDate && eventDate > opts.toDate) continue;
      if (opts.upcoming && ['cancelled', 'completed', 'no-show'].includes(status)) continue;
      if (opts.withMatch && fm.match !== slugify(opts.withMatch)) continue;
      if (opts.status && status !== opts.status) continue;
      events.push({event_id: eventId, path: `${CALENDAR_DIR}/${eventId}.md`, date: eventDate, start: fm.start, end: fm.end, where: fm.where, activity: fm.activity, match: fm.match, status});
    }

    return {events, warnings};
  }

  async checkConflict(date: string, opts: {start?: string; end?: string; bufferMinutes?: number; exclude?: string} = {}): Promise<{has_conflict: boolean; conflict_count: number; same_day: Record<string, unknown>[]; time_overlaps: Record<string, unknown>[]; date: string}> {
    const conflicts = await detectConflicts(this.client, date, opts.start, opts.end, opts.bufferMinutes ?? 0, opts.exclude);
    return {has_conflict: conflicts.length > 0, conflict_count: conflicts.length, same_day: conflicts, time_overlaps: conflicts.filter(c => c.start), date};
  }

  async eventSummary(eventId: string): Promise<EventSummary> {
    const content = await this.client.notes.readRaw(`${CALENDAR_DIR}/${eventId}.md`);
    if (!content) throw new CLIError(`Event '${eventId}' not found`);

    const fm = parseFrontmatter(content);
    const sections: Record<string, string> = {};
    let currentHeading: string | null = null;
    const currentLines: string[] = [];

    for (const line of content.split('\n')) {
      if (line.startsWith('## ')) {
        if (currentHeading) sections[currentHeading] = currentLines.join('\n').trim();
        currentHeading = line.slice(3).trim();
        currentLines.length = 0;
      } else if (currentHeading) {
        currentLines.push(line);
      }
    }
    if (currentHeading) sections[currentHeading] = currentLines.join('\n').trim();

    return {event_id: eventId, frontmatter: fm, body_sections: sections};
  }

  async updateEvent(eventId: string, changes: {date?: string; start?: string; where?: string; status?: string}, opts: {outcomeFile?: string} = {}): Promise<{result: UpdateEventResult; warnings: string[]}> {
    const eventPath = `${CALENDAR_DIR}/${eventId}.md`;
    const rawContent = await this.client.notes.readRaw(eventPath);
    if (!rawContent) throw new CLIError(`Event '${eventId}' not found`);

    let content = rawContent;
    const applied: Record<string, string> = {};
    if (changes.date) { content = content.replace(/^date: .+$/m, `date: ${changes.date}`); applied.date = changes.date; }
    if (changes.start) {
      content = /^start:/m.test(content)
        ? content.replace(/^start: ".+"$/m, `start: "${changes.start}"`)
        : content.replace('match:', `start: "${changes.start}"\nmatch:`);
      applied.start = changes.start;
    }
    if (changes.where) {
      content = /^where:/m.test(content)
        ? content.replace(/^where: .+$/m, `where: ${JSON.stringify(changes.where)}`)
        : content.replace('activity:', `where: ${JSON.stringify(changes.where)}\nactivity:`);
      applied.where = changes.where;
    }
    if (changes.status) { content = content.replace(/^status: .+$/m, `status: ${changes.status}`); applied.status = changes.status; }
    content = content.replace(/^updated: .+$/m, `updated: ${today()}`);

    await this.client.notes.write(eventPath, content);

    const warnings: string[] = [];
    if (opts.outcomeFile) {
      try { await this.client.notes.patchSection(eventPath, 'Outcome', readFileSync(opts.outcomeFile, 'utf-8'), 'replace'); }
      catch (e) { warnings.push(`Could not update Outcome section: ${e}`); }
    }

    const conflictsOut: unknown[] = [];
    if (changes.date || changes.start) {
      const fm = parseFrontmatter(content);
      conflictsOut.push(...(await detectConflicts(this.client, String(fm.date ?? ''), String(fm.start ?? ''), String(fm.end ?? ''), 0, eventId)));
    }

    return {result: {event_id: eventId, changes: applied, conflicts: conflictsOut}, warnings};
  }

  async cancelEvent(eventId: string, opts: {reason?: string} = {}): Promise<void> {
    const eventPath = `${CALENDAR_DIR}/${eventId}.md`;
    const rawContent = await this.client.notes.readRaw(eventPath);
    if (!rawContent) throw new CLIError(`Event '${eventId}' not found`);

    let content = rawContent
      .replace(/^status: .+$/m, 'status: cancelled')
      .replace(/^updated: .+$/m, `updated: ${today()}`);
    if (opts.reason) content = content.trimEnd() + `\n\n**Cancelled:** ${today()}\n**Reason:** ${opts.reason}\n`;
    await this.client.notes.write(eventPath, content);
  }

  async completeEvent(eventId: string, opts: {outcomeFile?: string; reflectionFile?: string} = {}): Promise<{warnings: string[]}> {
    const eventPath = `${CALENDAR_DIR}/${eventId}.md`;
    const rawContent = await this.client.notes.readRaw(eventPath);
    if (!rawContent) throw new CLIError(`Event '${eventId}' not found`);

    const content = rawContent
      .replace(/^status: .+$/m, 'status: completed')
      .replace(/^updated: .+$/m, `updated: ${today()}`);
    await this.client.notes.write(eventPath, content);

    const warnings: string[] = [];
    for (const [section, file] of [['Outcome', opts.outcomeFile], ['Reflection', opts.reflectionFile]] as [string, string | undefined][]) {
      if (file) {
        try { await this.client.notes.patchSection(eventPath, section, readFileSync(file, 'utf-8'), 'replace'); }
        catch (e) { warnings.push(`Could not update ${section} section: ${e}`); }
      }
    }

    const matchSlug = String(parseFrontmatter(content).match ?? '');
    if (matchSlug) {
      warnings.push(...(await updateProfileDateHistory(this.client, matchSlug, eventId, String(parseFrontmatter(content).activity ?? ''), 'completed')));
    }

    return {warnings};
  }
}
