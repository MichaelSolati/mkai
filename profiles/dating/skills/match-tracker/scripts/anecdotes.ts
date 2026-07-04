import {readFileSync} from 'fs';
import nodePath from 'node:path';
import {fileURLToPath} from 'node:url';
import {VaultClient, CLIError, slugify} from '@mkai/obsidian';
import {MY_PROFILE, ANECDOTES, VOICE_SAMPLES} from './types';
import {today, parseAnecdotes, nextAnecdoteId, anecdoteBlock, resolveFileContent, Anecdote} from './helpers';

const __dirname = nodePath.dirname(fileURLToPath(import.meta.url));
const TEMPLATES_DIR = nodePath.join(__dirname, '..', 'references');

// Capture type → [target file, target section, operation]
const CAPTURE_ROUTES: Record<string, [string, string | null, string]> = {
  'like':         [MY_PROFILE, 'Likes',                   'append'],
  'dislike':      [MY_PROFILE, 'Dislikes',                'append'],
  'preference':   [MY_PROFILE, 'Preferences',             'append'],
  'dealbreaker':  [MY_PROFILE, 'Dealbreakers & Friction', 'append'],
  'date-idea':    [MY_PROFILE, 'Date Repertoire',         'append'],
  'voice-anchor': [MY_PROFILE, 'Voice Anchors',           'append'],
  'fact':         [MY_PROFILE, 'Quick Facts',             'replace'],
  'note':         [MY_PROFILE, 'Notes',                   'append'],
  'anecdote':     [ANECDOTES,  null,                      'block-append'],
};

export const CAPTURE_TYPES = Object.keys(CAPTURE_ROUTES);

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface CaptureResult {
  type: string;
  target_path: string;
  target_section: string | null;
  operation: string;
  anecdote_id?: string;
}

export interface ProfileResult {
  section?: string;
  content?: string;
  profile?: string | null;
  voice_samples?: string | null;
}

// ---------------------------------------------------------------------------
// AnecdotesNamespace
// ---------------------------------------------------------------------------

export class AnecdotesNamespace {
  constructor(private client: VaultClient) {}

  private async ensureAnecdotesFile(): Promise<string[]> {
    const warnings: string[] = [];
    if (!(await this.client.notes.exists(ANECDOTES))) {
      const t = today();
      const header = ['---', 'type: anecdote-collection', `updated: ${t}`, '---', '', '# Anecdotes & Stories', ''].join('\n');
      try { await this.client.notes.write(ANECDOTES, header); }
      catch (e) { warnings.push(`Could not create anecdotes file: ${e}`); }
    }
    return warnings;
  }

  private async ensureMyProfile(): Promise<string[]> {
    const warnings: string[] = [];
    if (!(await this.client.notes.exists(MY_PROFILE))) {
      let template = '# My Profile\n\n## Quick Facts\n\n## Notes\n';
      try { template = readFileSync(nodePath.join(TEMPLATES_DIR, 'my-profile-template.md'), 'utf-8'); } catch { /* use default */ }
      try { await this.client.notes.write(MY_PROFILE, template); warnings.push('Created new profile from template.'); }
      catch (e) { warnings.push(`Could not create profile: ${e}`); }
    }
    return warnings;
  }

  async capture(type: string, content: string, opts: {tags?: string; title?: string; length?: string; hook?: string} = {}): Promise<{result: CaptureResult; warnings: string[]}> {
    const route = CAPTURE_ROUTES[type];
    if (!route) throw new CLIError(`Unknown capture type '${type}'. Valid types: ${CAPTURE_TYPES.join(', ')}`);

    const [targetFile, targetSection, operation] = route;
    const warnings: string[] = [];

    if (type === 'anecdote') {
      warnings.push(...(await this.ensureAnecdotesFile()));
      const existing = await this.client.notes.readRaw(ANECDOTES);
      const anecdoteId = nextAnecdoteId(parseAnecdotes(existing ?? ''));
      const tags = (opts.tags ?? '').split(',').map(t => t.trim()).filter(Boolean);
      const block = anecdoteBlock(anecdoteId, opts.title ?? content.slice(0, 80), tags, opts.length ?? 'short', opts.hook ?? '', content);
      await this.client.notes.append(ANECDOTES, '\n' + block);

      const anecContent = await this.client.notes.readRaw(ANECDOTES);
      if (anecContent) {
        await this.client.notes.write(ANECDOTES, anecContent.replace(/^updated: .+$/m, `updated: ${today()}`)).catch(() => {});
      }
      return {result: {type: 'anecdote', target_path: ANECDOTES, target_section: null, operation: 'block-append', anecdote_id: anecdoteId}, warnings};
    }

    warnings.push(...(await this.ensureMyProfile()));
    let captureContent = content;
    if (captureContent && !captureContent.trim().startsWith('-') && ['like', 'dislike', 'preference'].includes(type)) {
      captureContent = `- ${captureContent.trim()}`;
    }
    await this.client.notes.patchSection(targetFile, targetSection!, captureContent, operation as 'append' | 'replace' | 'prepend');
    return {result: {type, target_path: targetFile, target_section: targetSection, operation}, warnings};
  }

  async list(opts: {tags?: string; unusedWith?: string; limit?: number} = {}): Promise<{anecdotes: Anecdote[]; count: number}> {
    if (!(await this.client.notes.exists(ANECDOTES))) return {anecdotes: [], count: 0};
    const content = await this.client.notes.readRaw(ANECDOTES);
    let anecdotes = parseAnecdotes(content ?? '');

    if (opts.tags) {
      const filterTags = opts.tags.split(',').map(t => t.trim().toLowerCase()).filter(Boolean);
      anecdotes = anecdotes.filter(a => a.tags.some(t => filterTags.includes(t.toLowerCase())));
    }
    if (opts.unusedWith) {
      const s = slugify(opts.unusedWith);
      anecdotes = anecdotes.filter(a => !a.used_with.includes(s));
    }
    if (opts.limit) anecdotes = anecdotes.slice(0, opts.limit);
    return {anecdotes, count: anecdotes.length};
  }

  async markUsed(anecdoteId: string, opts: {withMatch?: string; date?: string} = {}): Promise<{anecdote_id: string; last_used: string; with_match: string | null}> {
    const content = await this.client.notes.readRaw(ANECDOTES);
    if (!content) throw new CLIError('anecdotes.md not found');
    if (!content.includes(`### ${anecdoteId}`)) throw new CLIError(`Anecdote '${anecdoteId}' not found`);

    const t = opts.date ?? today();
    let updated = content.replace(
      new RegExp(`(### ${anecdoteId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[\\s\\S]*?\\*\\*Last used:\\*\\*)[^\\n]*`),
      `$1 ${t}`,
    );

    if (opts.withMatch) {
      const s = slugify(opts.withMatch);
      const blockStart = updated.indexOf(`### ${anecdoteId}`);
      const nextBlock = updated.indexOf('\n### ', blockStart + 1);
      const blockEnd = nextBlock !== -1 ? nextBlock : updated.length;
      let block = updated.slice(blockStart, blockEnd);
      block = block.replace(/\*\*Used with:\*\*([^\n]*)/, (_m, existing: string) => {
        const slugs = existing.trim().split(',').map(x => x.trim()).filter(Boolean);
        if (!slugs.includes(s)) slugs.push(s);
        return `**Used with:** ${slugs.join(', ')}`;
      });
      updated = updated.slice(0, blockStart) + block + updated.slice(blockEnd);
    }

    await this.client.notes.write(ANECDOTES, updated);
    return {anecdote_id: anecdoteId, last_used: t, with_match: opts.withMatch ?? null};
  }

  async voiceRefresh(samplesFile: string): Promise<{path: string; sample_count: number}> {
    const content = readFileSync(samplesFile, 'utf-8');
    await this.client.notes.write(VOICE_SAMPLES, content);
    return {path: VOICE_SAMPLES, sample_count: content.split('\n').filter(l => l.trim()).length};
  }

  async viewProfile(section?: string, opts: {includeVoice?: boolean} = {}): Promise<ProfileResult> {
    if (!(await this.client.notes.exists(MY_PROFILE))) return {profile: null};
    const raw = await this.client.notes.readRaw(MY_PROFILE);
    const voice_samples = opts.includeVoice ? (await this.client.notes.readRaw(VOICE_SAMPLES)) : undefined;

    if (!section) return {profile: raw, ...(opts.includeVoice ? {voice_samples} : {})};

    const lines = (raw ?? '').split('\n');
    const headingIdx = lines.findIndex(l => l === `## ${section}` || l === `# ${section}`);
    if (headingIdx === -1) throw new CLIError(`Section '${section}' not found in profile`);
    const nextHeading = lines.findIndex((l, i) => i > headingIdx && /^#{1,6} /.test(l));
    const content = (nextHeading === -1 ? lines.slice(headingIdx + 1) : lines.slice(headingIdx + 1, nextHeading)).join('\n').trim();
    return {section, content, ...(opts.includeVoice ? {voice_samples} : {})};
  }

  async updateProfile(section: string, content: string, opts: {operation?: string} = {}): Promise<{section: string; operation: string; warnings: string[]}> {
    const warnings = await this.ensureMyProfile();
    const operation = opts.operation ?? 'append';
    await this.client.notes.patchSection(MY_PROFILE, section, content, operation as 'append' | 'replace' | 'prepend');
    return {section, operation, warnings};
  }
}
