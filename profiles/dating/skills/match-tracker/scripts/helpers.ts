import {readFileSync} from 'fs';
import {VaultClient, parseFrontmatter, slugify} from '@mkai/obsidian';
import {BASE, CALENDAR_DIR} from './types';

// Re-export for convenience
export {slugify};

// ---------------------------------------------------------------------------
// Pure date/string utilities
// ---------------------------------------------------------------------------

export function today(): string {
  return new Date().toISOString().slice(0, 10);
}

export function resolveSlug(name: string, knownSlugs: string[]): string[] {
  const first = slugify(name.split(' ')[0]);
  return knownSlugs.filter(slug => {
    const parts = slug.split('-');
    return parts[0] === first && (parts.length === 1 || (parts.length === 2 && /^\d+$/.test(parts[1])));
  });
}

export function nextSlug(base: string, existing: string[]): string {
  if (!existing.includes(base)) return base;
  let n = 2;
  while (existing.includes(`${base}-${n}`)) n++;
  return `${base}-${n}`;
}

export function parseTimestamp(ts?: string): [string, string] {
  const now = new Date();
  const todayStr = now.toISOString().slice(0, 10);
  const nowTime = now.toTimeString().slice(0, 5);
  if (!ts) return [todayStr, nowTime];
  const s = ts.trim();
  let m: RegExpMatchArray | null;
  if ((m = s.match(/^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})$/))) return [m[1], m[2]];
  if ((m = s.match(/^(\d{2}:\d{2})$/))) return [todayStr, m[1]];
  if ((m = s.match(/^(\d{4}-\d{2}-\d{2})$/))) return [m[1], nowTime];
  return [todayStr, nowTime];
}

export function resolveFileContent(args: {content?: string; file?: string}): string {
  if (args.file) return readFileSync(args.file, 'utf-8');
  return args.content ?? '';
}

export function timeToMinutes(t: string): number | null {
  const m = t.trim().match(/^(\d{1,2}):(\d{2})$/);
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}

export function timesOverlap(aStart?: string, aEnd?: string, bStart?: string, bEnd?: string, defaultDuration = 120): boolean {
  if (!aStart || !bStart) return false;
  const as = timeToMinutes(aStart), bs = timeToMinutes(bStart);
  if (as === null || bs === null) return false;
  const ae = aEnd ? (timeToMinutes(aEnd) ?? as + defaultDuration) : as + defaultDuration;
  const be = bEnd ? (timeToMinutes(bEnd) ?? bs + defaultDuration) : bs + defaultDuration;
  return as < be && bs < ae;
}

// ---------------------------------------------------------------------------
// Profile frontmatter builders
// ---------------------------------------------------------------------------

export function buildProfileFm(name: string, slug: string, platform: string, matched: string, status = 'pre-match'): string {
  const t = today();
  return [
    '---', 'type: dating-match', `name: ${name}`, `slug: ${slug}`,
    `platform: ${platform || 'unknown'}`, `status: ${status}`,
    `matched: ${matched || t}`, `created: ${t}`, `updated: ${t}`,
    `tags: [dating, ${slugify(platform || 'unknown')}]`,
    'related:', `  - "[[${BASE}/${slug}/conversation]]"`, '---', '',
  ].join('\n');
}

export function buildConversationFm(name: string, slug: string, platform: string, matched: string, status = 'pre-match'): string {
  const t = today();
  return [
    '---', 'type: dating-conversation', `match: ${slug}`,
    `platform: ${platform || 'unknown'}`, `status: ${status}`,
    `matched: ${matched || t}`, `created: ${t}`, `updated: ${t}`,
    'related:', `  - "[[${BASE}/${slug}/profile]]"`, '---', '',
  ].join('\n');
}

// ---------------------------------------------------------------------------
// Timezone & Google Calendar helpers
// ---------------------------------------------------------------------------

const TZ_HINTS: Array<[string[], string]> = [
  [['ny', 'new york', 'brooklyn', 'manhattan', 'queens', 'bronx', 'hoboken', 'jersey city'], 'America/New_York'],
  [['chicago', ' il ', 'illinois'], 'America/Chicago'],
  [['denver', 'boulder', 'colorado', ' co '], 'America/Denver'],
  [['austin', 'dallas', 'houston', 'san antonio', 'texas', ' tx '], 'America/Chicago'],
  [['seattle', 'portland', 'washington', ' wa ', 'oregon', ' or '], 'America/Los_Angeles'],
  [['la', 'los angeles', 'sf', 'san francisco', 'oakland', 'berkeley', 'san jose', 'san diego', 'sacramento', 'california', ' ca '], 'America/Los_Angeles'],
];
const DEFAULT_TZ = 'America/Los_Angeles';

export function inferTz(location?: string): string {
  if (!location) return DEFAULT_TZ;
  const loc = ` ${location.toLowerCase()} `;
  for (const [hints, tz] of TZ_HINTS) {
    if (hints.some(h => loc.includes(h))) return tz;
  }
  return DEFAULT_TZ;
}

export function gcalLink(title: string, dateStr: string, start?: string, end?: string, location?: string, details?: string, tz?: string): string {
  const tzVal = tz ?? inferTz(location);
  const dateCompact = dateStr.replace(/-/g, '');
  let dates: string;
  if (start) {
    const startDt = `${dateCompact}T${start.replace(':', '')}00`;
    let endDt: string;
    if (end) {
      endDt = `${dateCompact}T${end.replace(':', '')}00`;
    } else {
      const [sh, sm] = start.split(':').map(Number);
      const total = sh * 60 + sm + 90;
      endDt = `${dateCompact}T${String(Math.floor(total / 60)).padStart(2, '0')}${String(total % 60).padStart(2, '0')}00`;
    }
    dates = `${startDt}/${endDt}`;
  } else {
    dates = `${dateCompact}/${dateCompact}`;
  }
  const params = new URLSearchParams({action: 'TEMPLATE', text: title, dates, ctz: tzVal});
  if (location) params.set('location', location);
  if (details) params.set('details', details);
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

export function buildEventFileContent(slug: string, displayName: string, eventDate: string, start?: string, end?: string, where?: string, activity?: string, notes?: string, tzName?: string): string {
  const tzVal = tzName ?? inferTz(where);
  const lines: string[] = ['---', 'type: dating-event', `date: ${eventDate}`];
  if (start) lines.push(`start: "${start}"`);
  if (end) lines.push(`end: "${end}"`);
  lines.push(`tz: ${tzVal}`, `match: ${slug}`, `with: "[[${BASE}/${slug}/profile]]"`);
  if (where) lines.push(`where: ${JSON.stringify(where)}`);
  if (activity) lines.push(`activity: ${slugify(activity)}`);
  lines.push('status: scheduled', `created: ${today()}`, `updated: ${today()}`);
  lines.push('related:', `  - "[[${BASE}/${slug}/profile]]"`, `  - "[[${BASE}/${slug}/conversation]]"`, '---', '');
  const activityLabel = activity ? activity.charAt(0).toUpperCase() + activity.slice(1) : 'Date';
  const whereLabel = where ? ` at ${where}` : '';
  lines.push(`# ${displayName} — ${activityLabel}${whereLabel}`, '', '## Plan', '');
  const gcalTitle = `${activityLabel} with ${displayName}`;
  const gcalDetails = `${BASE}/${slug} | ${activity ?? 'date'}`;
  lines.push(`📅 [Add to Google Calendar](${gcalLink(gcalTitle, eventDate, start, end, where, gcalDetails, tzVal)})`, '');
  if (notes) lines.push(notes, '');
  lines.push('## Outcome', '', '## Reflection', '');
  return lines.join('\n');
}

// ---------------------------------------------------------------------------
// Anecdote helpers
// ---------------------------------------------------------------------------

export interface Anecdote {
  id: string;
  title: string;
  tags: string[];
  length: string;
  hook_works_for: string;
  last_used: string;
  used_with: string[];
  summary: string;
}

export function parseAnecdotes(content: string): Anecdote[] {
  const anecdotes: Anecdote[] = [];
  const blocks = content.split(/\n(?=### a-\d{4}-\d+)/);
  for (const block of blocks) {
    const m = block.match(/^### (a-\d{4}-\d+)\s*\n/);
    if (!m) continue;
    const id = m[1];
    const getField = (name: string) => block.match(new RegExp(`\\*\\*${name}:\\*\\*\\s*(.+)`))?.[1].trim() ?? '';
    const tags = getField('Tags').split(',').map(t => t.trim()).filter(Boolean);
    const usedWith = getField('Used with').split(',').map(t => t.trim()).filter(Boolean);
    const summaryMatch = block.match(/\*\*Used with:\*\*.*?\n\n([\s\S]*?)(?:\n---|\Z)/);
    anecdotes.push({
      id, title: getField('Title'), tags,
      length: getField('Length'), hook_works_for: getField('Hook works for'),
      last_used: getField('Last used'), used_with: usedWith,
      summary: summaryMatch ? summaryMatch[1].trim() : '',
    });
  }
  return anecdotes;
}

export function nextAnecdoteId(existing: Anecdote[]): string {
  const year = new Date().getFullYear();
  let maxN = 0;
  for (const a of existing) {
    const m = a.id.match(new RegExp(`^a-${year}-(\\d+)$`));
    if (m) maxN = Math.max(maxN, Number(m[1]));
  }
  return `a-${year}-${String(maxN + 1).padStart(3, '0')}`;
}

export function anecdoteBlock(anecdoteId: string, title: string, tags: string[], length: string, hook: string, summary: string): string {
  return [
    `### ${anecdoteId}`, `**Title:** ${title}`, `**Tags:** ${tags.join(', ')}`,
    `**Length:** ${length || 'short'}`, `**Hook works for:** ${hook}`,
    '**Last used:**', '**Used with:**', '', summary, '', '---', '',
  ].join('\n');
}

// ---------------------------------------------------------------------------
// Shared client helpers (used by multiple namespace classes)
// ---------------------------------------------------------------------------

export async function listMatchSlugs(client: VaultClient): Promise<string[]> {
  try {
    const files = await client.notes.list(BASE);
    return files
      .filter(f => f.endsWith('/'))
      .map(f => f.replace(/\/$/, ''))
      .filter(f => !f.startsWith('_') && !f.startsWith('delete-') && !f.includes('.'));
  } catch {
    return [];
  }
}

export async function listCalendarFiles(client: VaultClient): Promise<string[]> {
  try {
    const files = await client.notes.list(CALENDAR_DIR);
    return files.filter(f => f.endsWith('.md')).map(f => f.replace(/\.md$/, ''));
  } catch {
    return [];
  }
}

export async function readConversationMeta(client: VaultClient, slug: string): Promise<Record<string, string | number | undefined>> {
  const content = await client.notes.readRaw(`${BASE}/${slug}/conversation.md`);
  if (!content) return {};

  const meta: Record<string, string | number | undefined> = {};
  const fm = parseFrontmatter(content);
  if (fm.platform) meta.platform = String(fm.platform);
  if (fm.matched) meta.matched = String(fm.matched);
  if (fm.status) meta.status = String(fm.status);

  for (const line of content.split('\n')) {
    for (const field of ['Platform', 'Matched', 'Status']) {
      const key = field.toLowerCase();
      if (!meta[key]) {
        const m = line.match(new RegExp(`\\*\\*${field}:\\*\\*\\s*(.+)`));
        if (m) meta[key] = m[1].trim();
      }
    }
  }

  const dateHeadings = [...content.matchAll(/^## (\d{4}-\d{2}-\d{2})/gm)].map(m => m[1]);
  if (dateHeadings.length) {
    meta.last_exchange_date = dateHeadings.sort().reverse()[0];
    meta.last_exchange_n = dateHeadings.length;
  } else {
    const exchanges = [...content.matchAll(/^## Exchange (\d+)/gm)].map(m => Number(m[1]));
    if (exchanges.length) meta.last_exchange_n = Math.max(...exchanges);
  }

  return meta;
}

export async function readEventFrontmatter(client: VaultClient, eventId: string): Promise<Record<string, unknown> | null> {
  const content = await client.notes.readRaw(`${CALENDAR_DIR}/${eventId}.md`);
  if (!content) return null;
  return parseFrontmatter(content);
}

export async function patchFmStatus(client: VaultClient, slug: string, status: string): Promise<string[]> {
  const warnings: string[] = [];
  const t = today();
  for (const fname of ['profile.md', 'conversation.md']) {
    const vaultPath = `${BASE}/${slug}/${fname}`;
    for (const [key, val] of [['status', status], ['updated', t]] as [string, string][]) {
      try {
        await client.notes.patchFrontmatter(vaultPath, key, val);
      } catch (e) {
        warnings.push(`Could not set ${key} on ${fname}: ${e}`);
      }
    }
  }
  return warnings;
}

export async function ensureDatingIndex(client: VaultClient, slug: string, name: string, platform: string, matched: string): Promise<string[]> {
  const warnings: string[] = [];
  const indexPath = `${BASE}/index.md`;
  if (!(await client.notes.exists(indexPath))) {
    const t = today();
    const header = ['---', 'type: reference', 'title: Dating', `created: ${t}`, `updated: ${t}`, '---', '', '# Dating', '', '## Active Matches', ''].join('\n');
    try {
      await client.notes.write(indexPath, header);
    } catch (e) {
      warnings.push(`Could not create dating index: ${e}`);
      return warnings;
    }
  }
  try {
    await client.notes.patchSection(indexPath, 'Active Matches', `- [[${BASE}/${slug}/profile|${name}]] — ${platform}, matched ${matched}`);
  } catch (e) {
    warnings.push(`Could not update dating index: ${e}`);
  }
  return warnings;
}

export async function updateProfileDateHistory(client: VaultClient, slug: string, eventId: string, activity: string | undefined, status: string): Promise<string[]> {
  const warnings: string[] = [];
  try {
    await client.notes.patchSection(
      `${BASE}/${slug}/profile.md`,
      'Date History',
      `- [[${CALENDAR_DIR}/${eventId}]] — ${activity ?? 'date'}, ${status}`,
    );
  } catch (e) {
    warnings.push(`Could not update Date History in profile: ${e}`);
  }
  return warnings;
}

export async function detectConflicts(client: VaultClient, targetDate: string, start?: string, end?: string, bufferMinutes = 0, excludeId?: string): Promise<Record<string, unknown>[]> {
  const conflicts: Record<string, unknown>[] = [];
  for (const eventId of await listCalendarFiles(client)) {
    if (eventId === excludeId) continue;
    const fm = await readEventFrontmatter(client, eventId);
    if (!fm || fm.date !== targetDate) continue;
    if (['cancelled', 'completed', 'no-show'].includes(String(fm.status ?? ''))) continue;

    if (start) {
      const evStart = fm.start as string | undefined;
      if (evStart) {
        let bStart = start, bEnd = end;
        if (bufferMinutes) {
          const s = timeToMinutes(start);
          if (s !== null) {
            const sBuf = s - bufferMinutes;
            bStart = `${Math.floor(sBuf / 60).toString().padStart(2, '0')}:${(sBuf % 60).toString().padStart(2, '0')}`;
            if (end) {
              const e = timeToMinutes(end);
              if (e !== null) {
                const eBuf = e + bufferMinutes;
                bEnd = `${Math.floor(eBuf / 60).toString().padStart(2, '0')}:${(eBuf % 60).toString().padStart(2, '0')}`;
              }
            }
          }
        }
        if (timesOverlap(bStart, bEnd, evStart, fm.end as string | undefined)) conflicts.push({event_id: eventId, ...fm});
      } else {
        conflicts.push({event_id: eventId, ...fm});
      }
    } else {
      conflicts.push({event_id: eventId, ...fm});
    }
  }
  return conflicts;
}
