import {readFileSync} from 'fs';
import nodePath from 'node:path';
import {fileURLToPath} from 'node:url';
import {VaultClient, CLIError, parseFrontmatter, slugify} from '@mkai/obsidian';
import {BASE, CALENDAR_DIR, VALID_STATUSES} from './types';
import {
  today, resolveSlug, nextSlug, readConversationMeta,
  listMatchSlugs, listCalendarFiles, readEventFrontmatter,
  patchFmStatus, ensureDatingIndex,
  buildProfileFm, buildConversationFm, resolveFileContent,
} from './helpers';

const __dirname = nodePath.dirname(fileURLToPath(import.meta.url));
const TEMPLATES_DIR = nodePath.join(__dirname, '..', 'references');

function readTemplate(name: string, fallback: string): string {
  try { return readFileSync(nodePath.join(TEMPLATES_DIR, name), 'utf-8'); }
  catch { return fallback; }
}

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface EventRef {
  event_id: string;
  date: unknown;
  where: unknown;
  activity: unknown;
  status: unknown;
}

export interface MatchInfo {
  slug: string;
  platform: string;
  matched_date: string;
  status: string;
  last_exchange_n: number | undefined;
  last_exchange_date: string;
  next_event: EventRef | null;
}

export interface MatchSummary {
  slug: string;
  meta: Record<string, string | number | undefined>;
  profile: string | null;
  conversation: string | null;
  next_event: Record<string, unknown> | null;
  upcoming_events: Record<string, unknown>[];
  past_events: Record<string, unknown>[];
}

export interface NewMatchResult {
  slug: string;
  name: string;
  platform: string;
  matched: string;
  profile_path: string;
  conversation_path: string;
}

export interface StaleMatch {
  slug: string;
  status: unknown;
  platform: unknown;
  last_interaction: string | null;
  days_since: number | null;
  reason: string;
  signals: Record<string, unknown>;
}

export interface DisambiguateResult {
  from: string;
  to: string;
  files_moved: {from: string; to: string}[];
  events_updated: string[];
}

export interface MatchCandidate {
  slug: string;
  name: string;
  platform: string;
  status: string;
  matched_date: string;
  last_exchange_date: string;
  bio_snippet: string | null;
}

export interface FindResult {
  query: string;
  unambiguous: boolean;
  candidates: MatchCandidate[];
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function extractBioSnippet(profileRaw: string | null): string | null {
  if (!profileRaw) return null;
  // Strip frontmatter
  const body = profileRaw.replace(/^---\n[\s\S]*?\n---\n?/, '').trim();
  // Find first section with actual content
  const sections = body.split(/\n## /);
  for (const section of sections) {
    const lines = section.split('\n').filter(l => l.trim() && !l.startsWith('#'));
    if (lines.length) return lines.slice(0, 3).join(' ').replace(/\s+/g, ' ').trim().slice(0, 200);
  }
  // Fallback: first non-empty line of body
  const firstLine = body.split('\n').find(l => l.trim() && !l.startsWith('#'));
  return firstLine?.trim().slice(0, 200) ?? null;
}

// ---------------------------------------------------------------------------
// MatchesNamespace
// ---------------------------------------------------------------------------

export class MatchesNamespace {
  constructor(private client: VaultClient) {}

  async list(opts: {status?: string} = {}): Promise<{matches: MatchInfo[]}> {
    const slugs = await listMatchSlugs(this.client);
    const todayStr = today();
    const matches: MatchInfo[] = [];

    for (const slug of slugs) {
      const meta = await readConversationMeta(this.client, slug);
      const status = String(meta.status ?? 'Active');
      if (opts.status && opts.status !== 'all' && status.toLowerCase() !== opts.status.toLowerCase()) continue;

      let nextEvent: EventRef | null = null;
      for (const eventId of (await listCalendarFiles(this.client)).sort()) {
        const fm = await readEventFrontmatter(this.client, eventId);
        if (fm?.match === slug && String(fm.date ?? '') >= todayStr && !['cancelled', 'completed', 'no-show'].includes(String(fm.status ?? ''))) {
          nextEvent = {event_id: eventId, date: fm.date, where: fm.where, activity: fm.activity, status: fm.status};
          break;
        }
      }

      matches.push({
        slug,
        platform: String(meta.platform ?? ''),
        matched_date: String(meta.matched ?? ''),
        status,
        last_exchange_n: meta.last_exchange_n as number | undefined,
        last_exchange_date: String(meta.last_exchange_date ?? ''),
        next_event: nextEvent,
      });
    }

    return {matches};
  }

  async summary(slug: string, opts: {includeConversation?: boolean} = {}): Promise<MatchSummary> {
    slug = slugify(slug);
    const profile = await this.client.notes.readRaw(`${BASE}/${slug}/profile.md`);
    if (!profile) throw new CLIError(`No match found with slug '${slug}'. Run list-matches to see available matches.`);

    const conversation = opts.includeConversation
      ? await this.client.notes.readRaw(`${BASE}/${slug}/conversation.md`)
      : null;

    const meta = await readConversationMeta(this.client, slug);
    const todayStr = today();
    const upcoming: Record<string, unknown>[] = [];
    const past: Record<string, unknown>[] = [];

    for (const eventId of (await listCalendarFiles(this.client)).sort()) {
      const fm = await readEventFrontmatter(this.client, eventId);
      if (fm?.match === slug) {
        const info = {event_id: eventId, ...fm};
        if (String(fm.date ?? '') >= todayStr && !['cancelled', 'completed', 'no-show'].includes(String(fm.status ?? ''))) {
          upcoming.push(info);
        } else {
          past.push(info);
        }
      }
    }

    return {slug, meta, profile, conversation, next_event: upcoming[0] ?? null, upcoming_events: upcoming, past_events: past.slice(-5)};
  }

  async create(opts: {
    name: string; platform?: string; matched?: string;
    whatCaughtEye?: string; profileFile?: string; force?: boolean;
  }): Promise<{result: NewMatchResult; warnings: string[]}> {
    const name = opts.name.trim();
    const slugBase = slugify(name);
    const platform = (opts.platform ?? '').trim();
    const warnings: string[] = [];

    let externalProfile: string | null = null;
    if (opts.profileFile) externalProfile = readFileSync(opts.profileFile, 'utf-8');

    const existing = await listMatchSlugs(this.client);
    const collisions = resolveSlug(name, existing);
    let slug = slugBase;

    if (collisions.length && !opts.force) {
      const dupes = [];
      for (const cSlug of collisions) {
        const meta = await readConversationMeta(this.client, cSlug);
        if (platform && String(meta.platform ?? '').toLowerCase() === platform.toLowerCase()) {
          dupes.push({slug: cSlug, platform: meta.platform, matched: meta.matched});
        }
      }
      if (dupes.length) {
        const e = new CLIError(`An existing match '${dupes[0].slug}' is already on ${platform || 'this platform'} (matched ${dupes[0].matched ?? 'unknown'}). Use --force if this is definitely someone new.`) as CLIError & {extra: unknown};
        (e as unknown as {extra: unknown}).extra = {existing: dupes, next_slug: nextSlug(slugBase, existing)};
        throw e;
      }
      slug = nextSlug(slugBase, existing);
      warnings.push(`Name collision — auto-assigned slug '${slug}'`);
    } else if (collisions.length && opts.force) {
      slug = nextSlug(slugBase, existing);
    }

    const matched = opts.matched ?? today();
    const profilePath = `${BASE}/${slug}/profile.md`;
    const convPath = `${BASE}/${slug}/conversation.md`;

    const profileFm = buildProfileFm(name, slug, platform, matched);
    let profileBody: string;
    if (externalProfile) {
      profileBody = externalProfile.replace(/^---\n[\s\S]*?\n---\n/, '').trimStart();
    } else {
      const template = readTemplate('profile-template.md',
        `# ${name}\n\n## Quick Facts\n\n## Notes & Observations\n\n## Compatibility Signals\n\n## Potential Friction\n`);
      profileBody = template.replace(/^---\n[\s\S]*?\n---\n/, '').trimStart().replace(/\{\{Name\}\}/g, name);
    }
    if (!profileBody.includes('## Date History')) {
      profileBody = profileBody.trimEnd() + '\n\n## Date History\n\n<!-- Auto-maintained by match-tracker. -->\n';
    }
    await this.client.notes.write(profilePath, profileFm + profileBody);

    const convFm = buildConversationFm(name, slug, platform, matched);
    let convBody = readTemplate('conversation-template.md', `# ${name} — Conversation Log\n\n## Pre-Match Strategy\n`);
    convBody = convBody
      .replace(/^---\n[\s\S]*?\n---\n/, '').trimStart()
      .replace(/\{\{Name\}\}/g, name)
      .replace(/\{\{Hinge.*?\}\}/g, platform)
      .replace(/\{\{YYYY-MM-DD\}\}/g, matched)
      .replace(/\[What about her.*?\]/g, opts.whatCaughtEye ?? '')
      .replace(/\*\*(Platform|Matched|Status):\*\*.*\n?/g, '');
    await this.client.notes.write(convPath, convFm + convBody);

    warnings.push(...(await ensureDatingIndex(this.client, slug, name, platform, matched)));
    return {result: {slug, name, platform, matched, profile_path: profilePath, conversation_path: convPath}, warnings};
  }

  async update(slug: string, section: string, content: string, operation = 'append'): Promise<{slug: string; section: string; operation: string; warnings: string[]}> {
    slug = slugify(slug);
    const profilePath = `${BASE}/${slug}/profile.md`;
    if (!(await this.client.notes.exists(profilePath))) throw new CLIError(`No profile found for '${slug}'`);

    if (section.toLowerCase() === 'status') {
      if (!VALID_STATUSES.has(content.trim())) throw new CLIError(`'${content.trim()}' is not a valid status. Valid: ${[...VALID_STATUSES].sort().join(', ')}`);
      const warnings = await patchFmStatus(this.client, slug, content.trim());
      return {slug, section: 'status', operation: 'replace', warnings};
    }

    await this.client.notes.patchSection(profilePath, section, content, operation as 'append' | 'replace' | 'prepend');
    return {slug, section, operation, warnings: []};
  }

  async stale(opts: {days: number; includeArchived?: boolean}): Promise<{cutoff_days: number; cutoff_date: string; stale_count: number; stale: StaleMatch[]; skipped_count: number}> {
    const cutoff = new Date();
    cutoff.setDate(cutoff.getDate() - opts.days);
    const cutoffStr = cutoff.toISOString().slice(0, 10);
    const slugs = (await listMatchSlugs(this.client)).filter(s => !s.startsWith('delete-'));

    const lastEventBySlug: Record<string, string> = {};
    for (const eventId of await listCalendarFiles(this.client)) {
      const fm = await readEventFrontmatter(this.client, eventId);
      if (!fm?.match || !fm.date) continue;
      const s = String(fm.match), d = String(fm.date);
      if (!lastEventBySlug[s] || d > lastEventBySlug[s]) lastEventBySlug[s] = d;
    }

    const stale: StaleMatch[] = [];
    let skippedCount = 0;

    for (const slug of slugs) {
      const meta = await readConversationMeta(this.client, slug);
      const status = String(meta.status ?? 'Active').toLowerCase();
      if (['archived', 'ghosted', 'ended'].includes(status) && !opts.includeArchived) { skippedCount++; continue; }

      const candidates = [String(meta.last_exchange_date ?? ''), lastEventBySlug[slug] ?? '', String(meta.matched ?? '')].filter(Boolean);
      const lastRaw = candidates.sort().reverse()[0] ?? '';
      if (!lastRaw) {
        stale.push({slug, status: meta.status, platform: meta.platform, last_interaction: null, days_since: null, reason: 'no date signals found', signals: {matched: '', last_exchange: '', last_event: ''}});
        continue;
      }

      const isoDate = lastRaw.match(/(\d{4}-\d{2}-\d{2})/)?.[1] ?? lastRaw;
      try {
        const lastDt = new Date(isoDate);
        const daysSince = Math.floor((Date.now() - lastDt.getTime()) / 86400000);
        const lastClean = lastDt.toISOString().slice(0, 10);
        if (lastClean <= cutoffStr) {
          stale.push({slug, status: meta.status, platform: meta.platform, last_interaction: lastClean, days_since: daysSince, reason: `no interaction in ${daysSince} days`, signals: {matched: meta.matched, last_exchange: meta.last_exchange_date, last_event: lastEventBySlug[slug]}});
        }
      } catch {
        stale.push({slug, status: meta.status, platform: meta.platform, last_interaction: lastRaw, days_since: null, reason: `unparseable date: ${lastRaw}`, signals: {matched: meta.matched, last_exchange: meta.last_exchange_date, last_event: lastEventBySlug[slug]}});
      }
    }

    stale.sort((a, b) => {
      if (a.days_since === null && b.days_since === null) return 0;
      if (a.days_since === null) return -1;
      if (b.days_since === null) return 1;
      return b.days_since - a.days_since;
    });

    return {cutoff_days: opts.days, cutoff_date: cutoffStr, stale_count: stale.length, stale, skipped_count: skippedCount};
  }

  async disambiguate(oldSlug: string, newSlug: string): Promise<{result: DisambiguateResult; warnings: string[]}> {
    oldSlug = slugify(oldSlug);
    newSlug = slugify(newSlug);
    const warnings: string[] = [];
    const filesMoved: {from: string; to: string}[] = [];

    for (const filename of ['profile.md', 'conversation.md']) {
      const oldPath = `${BASE}/${oldSlug}/${filename}`;
      const newPath = `${BASE}/${newSlug}/${filename}`;
      const content = await this.client.notes.readRaw(oldPath);
      if (!content) { warnings.push(`Could not read ${oldPath}`); continue; }
      await this.client.notes.write(newPath, content);
      try { await this.client.notes.delete(oldPath); }
      catch (e) { warnings.push(`Could not delete ${oldPath}: ${e}`); }
      filesMoved.push({from: oldPath, to: newPath});
    }

    const eventsUpdated: string[] = [];
    for (const eventId of await listCalendarFiles(this.client)) {
      const fm = await readEventFrontmatter(this.client, eventId);
      if (fm?.match !== oldSlug) continue;
      const eventPath = `${CALENDAR_DIR}/${eventId}.md`;
      const content = await this.client.notes.readRaw(eventPath);
      if (!content) { warnings.push(`Could not read event ${eventId}`); continue; }
      const updated = content
        .replace(`match: ${oldSlug}`, `match: ${newSlug}`)
        .replace(new RegExp(`"\\[\\[${BASE}/${oldSlug}/profile\\]\\]"`, 'g'), `"[[${BASE}/${newSlug}/profile]]"`)
        .replace(/updated: \S+/, `updated: ${today()}`);
      try { await this.client.notes.write(eventPath, updated); eventsUpdated.push(eventId); }
      catch (e) { warnings.push(`Could not update event ${eventId}: ${e}`); }
    }

    return {result: {from: oldSlug, to: newSlug, files_moved: filesMoved, events_updated: eventsUpdated}, warnings};
  }

  async find(name: string): Promise<FindResult> {
    const query = name.trim();
    const allSlugs = await listMatchSlugs(this.client);
    const needle = slugify(query);
    const candidates = allSlugs.filter(s => s.includes(needle));

    const results: MatchCandidate[] = await Promise.all(candidates.map(async slug => {
      const profileRaw = await this.client.notes.readRaw(`${BASE}/${slug}/profile.md`);
      const fm = parseFrontmatter(profileRaw ?? '');
      const meta = await readConversationMeta(this.client, slug);
      const bioSnippet = extractBioSnippet(profileRaw);
      return {
        slug,
        name: String(fm.name ?? slug.replace(/-\d+$/, '').replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase())),
        platform: String(fm.platform ?? meta.platform ?? ''),
        status: String(meta.status ?? fm.status ?? ''),
        matched_date: String(fm.matched ?? meta.matched ?? ''),
        last_exchange_date: String(meta.last_exchange_date ?? ''),
        bio_snippet: bioSnippet,
      };
    }));

    return {query, unambiguous: results.length === 1, candidates: results};
  }
}
