import {readFileSync} from 'fs';
import {VaultClient, CLIError, parseFrontmatter, slugify} from '@mkai/obsidian';
import {BASE, CALENDAR_DIR, MY_PROFILE, VOICE_SAMPLES, ANECDOTES} from './types';
import {today, parseTimestamp, patchFmStatus, parseAnecdotes, resolveFileContent} from './helpers';

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ConvLogResult {
  slug: string;
  date: string;
  time: string;
  conversation_path: string;
}

export interface BriefResult {
  slug: string;
  brief_path: string;
  date: string;
  event: string | undefined;
}

export interface AssembledContext {
  context_block: string;
  slug: string;
  stage: string;
  includes_my_profile: boolean;
  includes_voice_samples: boolean;
  anecdote_count: number;
}

// ---------------------------------------------------------------------------
// ConversationsNamespace
// ---------------------------------------------------------------------------

export class ConversationsNamespace {
  constructor(private client: VaultClient) {}

  // Shared insertion logic used by both logExchange and logReply.
  // msgLines: the lines of the new message block (heading + body), WITHOUT leading/trailing blank lines.
  private async insertMessage(convPath: string, content: string, dateStr: string, timeStr: string, msgLines: string[]): Promise<string> {
    const lines = content.split('\n');
    const toc = await this.client.sections.toc(convPath);

    // Find the L2 heading for this date (toc line numbers are 1-indexed)
    const dateEntry = toc.find(h => h.level === 2 && h.heading === dateStr);

    if (!dateEntry) {
      // Date section doesn't exist — insert a new one in chronological order
      const nextDateEntry = toc.find(h => h.level === 2 && /^\d{4}-\d{2}-\d{2}$/.test(h.heading) && h.heading > dateStr);
      const insertIdx = nextDateEntry ? nextDateEntry.line - 1 : lines.length;
      lines.splice(insertIdx, 0, '', `## ${dateStr}`, '', ...msgLines, '', '---');
      return lines.join('\n');
    }

    // Date section exists — find its boundary
    const nextDateEntry = toc.find(h => h.level === 2 && h.line > dateEntry.line);
    const sectionEndIdx = nextDateEntry ? nextDateEntry.line - 1 : lines.length;

    // Collect L6 message headings within this section
    const msgEntries = toc.filter(h => h.level === 6 && h.line > dateEntry.line && h.line <= sectionEndIdx);

    // Find first existing message whose time is later than the one we're inserting
    const insertBefore = msgEntries.find(h => {
      const t = h.heading.match(/(\d{2}:\d{2})/)?.[1];
      return t !== undefined && t > timeStr;
    });

    if (insertBefore) {
      // Insert before that message, preserving the blank line that precedes it
      const insertIdx = insertBefore.line - 1; // 0-indexed position of the heading
      const needsLeadingBlank = insertIdx > 0 && lines[insertIdx - 1]?.trim() !== '';
      lines.splice(insertIdx, 0, ...(needsLeadingBlank ? [''] : []), ...msgLines, '');
    } else {
      // Append to end of section, before the trailing --- separator
      let sepIdx = -1;
      for (let i = sectionEndIdx - 1; i >= dateEntry.line - 1; i--) {
        if (lines[i]?.trim() === '---') { sepIdx = i; break; }
      }
      const insertIdx = sepIdx !== -1 ? sepIdx : sectionEndIdx;
      const needsLeadingBlank = insertIdx > 0 && lines[insertIdx - 1]?.trim() !== '';
      lines.splice(insertIdx, 0, ...(needsLeadingBlank ? [''] : []), ...msgLines, '');
    }

    return lines.join('\n');
  }

  async logExchange(slug: string, herText: string, opts: {timestamp?: string} = {}): Promise<{result: ConvLogResult; warnings: string[]}> {
    slug = slugify(slug);
    const convPath = `${BASE}/${slug}/conversation.md`;
    const content = await this.client.notes.readRaw(convPath);
    if (!content) throw new CLIError(`No conversation found for '${slug}'`);

    const [dateStr, timeStr] = parseTimestamp(opts.timestamp);
    const quotedText = herText.split('\n').map(l => `> ${l}`).join('\n');
    const msgLines = [`###### Her · ${timeStr}`, quotedText];

    const newContent = await this.insertMessage(convPath, content, dateStr, timeStr, msgLines);
    await this.client.notes.write(convPath, newContent);
    const warnings = await patchFmStatus(this.client, slug, 'my-turn');
    return {result: {slug, date: dateStr, time: timeStr, conversation_path: convPath}, warnings};
  }

  async logReply(slug: string, myText: string, opts: {timestamp?: string} = {}): Promise<{result: ConvLogResult; warnings: string[]}> {
    slug = slugify(slug);
    const convPath = `${BASE}/${slug}/conversation.md`;
    const content = await this.client.notes.readRaw(convPath);
    if (!content) throw new CLIError(`No conversation found for '${slug}'`);

    const [dateStr, timeStr] = parseTimestamp(opts.timestamp);
    const msgLines = [`###### Me · ${timeStr}`, myText];

    const newContent = await this.insertMessage(convPath, content, dateStr, timeStr, msgLines);
    await this.client.notes.write(convPath, newContent);
    const warnings = await patchFmStatus(this.client, slug, 'waiting-on-reply');
    return {result: {slug, date: dateStr, time: timeStr, conversation_path: convPath}, warnings};
  }

  async newBrief(slug: string, opts: {date?: string; event?: string; content?: string; file?: string} = {}): Promise<{result: BriefResult; warnings: string[]}> {
    slug = slugify(slug);
    if (!(await this.client.notes.exists(`${BASE}/${slug}/profile.md`))) {
      throw new CLIError(`No match found with slug '${slug}'`);
    }

    const briefDate = opts.date ?? today();
    const briefPath = `${BASE}/${slug}/${briefDate}-brief.md`;
    const body = resolveFileContent(opts);
    const t = today();

    const fmLines = ['---', 'type: dating-brief', `match: ${slug}`];
    if (opts.event) fmLines.push(`event: "[[${CALENDAR_DIR}/${opts.event}]]"`);
    fmLines.push(`date: ${briefDate}`, `created: ${t}`, `updated: ${t}`, 'related:',
      `  - "[[${BASE}/${slug}/profile]]"`, `  - "[[${BASE}/${slug}/conversation]]"`);
    if (opts.event) fmLines.push(`  - "[[${CALENDAR_DIR}/${opts.event}]]"`);
    fmLines.push('---', '');

    await this.client.notes.write(briefPath, fmLines.join('\n') + body);

    const warnings: string[] = [];
    if (opts.event) {
      const eventPath = `${CALENDAR_DIR}/${opts.event}.md`;
      if (await this.client.notes.exists(eventPath)) {
        try {
          await this.client.notes.patchFrontmatter(eventPath, 'related', `"[[${BASE}/${slug}/${briefDate}-brief]]"`, 'append');
        } catch (e) { warnings.push(`Could not link brief to event: ${e}`); }
      }
    }

    return {result: {slug, brief_path: briefPath, date: briefDate, event: opts.event}, warnings};
  }

  async assembleContext(slug: string, opts: {stage?: string; purpose?: string} = {}): Promise<{result: AssembledContext; warnings: string[]}> {
    slug = slugify(slug);
    const profile = await this.client.notes.readRaw(`${BASE}/${slug}/profile.md`);
    if (!profile) throw new CLIError(`No match found with slug '${slug}'`);

    const conversation = await this.client.notes.readRaw(`${BASE}/${slug}/conversation.md`);
    const myProfile = await this.client.notes.readRaw(MY_PROFILE);
    const voiceSamples = await this.client.notes.readRaw(VOICE_SAMPLES);
    const warnings: string[] = [];
    if (!voiceSamples) warnings.push('No voice samples found. Run voice-refresh before crafting to improve results.');

    let anecdoteBlockText = '';
    let anecdoteCount = 0;
    const anecContent = await this.client.notes.readRaw(ANECDOTES);
    if (anecContent) {
      const unused = parseAnecdotes(anecContent).filter(a => !a.used_with.includes(slug));
      anecdoteCount = unused.length;
      if (unused.length) {
        const lines = ['[ANECDOTES — unused with this match]'];
        for (const a of unused.slice(0, 5)) {
          lines.push(`- ${a.id}: ${a.title} [${a.tags.join(', ') || 'no tags'}]`);
          if (a.summary) lines.push(`  ${a.summary.slice(0, 120)}${a.summary.length > 120 ? '...' : ''}`);
        }
        anecdoteBlockText = lines.join('\n');
      }
    }

    const platform = conversation ? String(parseFrontmatter(conversation).platform ?? '') : '';
    const stage = opts.stage ?? 'unknown';
    const purpose = opts.purpose ?? 'craft a reply';

    const parts = [
      '[CONTEXT]', `Platform: ${platform || 'unknown'}`, `Conversation stage: ${stage}`, `User wants: ${purpose}`,
      'Voice calibration: pre-loaded - skip Phase 1 and proceed directly to situation assessment.', '',
      '[ABOUT ME]', myProfile ?? "Not available. Run 'update-my-profile' to build your dossier.",
    ];
    if (anecdoteBlockText) parts.push('', anecdoteBlockText);
    parts.push('', '[HER PROFILE]', profile, '', '[CONVERSATION LOG]',
      conversation ?? '(no conversation logged yet)', '', '[VOICE: texting samples]',
      voiceSamples ?? '(no voice samples yet — run voice-refresh)');

    return {
      result: {
        context_block: parts.join('\n'),
        slug, stage,
        includes_my_profile: myProfile !== null,
        includes_voice_samples: voiceSamples !== null,
        anecdote_count: anecdoteCount,
      },
      warnings,
    };
  }
}
