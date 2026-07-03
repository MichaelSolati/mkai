import path from 'path';
import {readFileSync, existsSync} from 'fs';
import {fileURLToPath} from 'url';
import {parse} from 'yaml';
import {CLIError, ObsidianClient, SKILL_DIR} from './client';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

export type PathKind = 'note' | 'folder' | 'auto';

export function normalizePath(
  vaultPath: string,
  kind: PathKind = 'auto',
  enforceSlug = true,
): string {
  vaultPath = vaultPath.trim();
  if (!vaultPath) throw new CLIError('Path must not be empty');
  if (vaultPath.includes('?') || vaultPath.includes('#')) {
    throw new CLIError(`Path contains URL-breaking characters (?, #): ${vaultPath}`);
  }
  for (const seg of vaultPath.split('/')) {
    if (seg === '..') throw new CLIError(`Path traversal not allowed: ${vaultPath}`);
  }

  if (enforceSlug) {
    const segments = vaultPath
      .split('/')
      .filter(Boolean)
      .map(s => s.toLowerCase().replace(/ /g, '-'));
    vaultPath = segments.join('/');
  } else {
    vaultPath = vaultPath
      .split('/')
      .filter(Boolean)
      .join('/');
  }

  if (kind === 'note') {
    vaultPath = vaultPath.replace(/\/$/, '');
    if (!path.basename(vaultPath).includes('.')) vaultPath += '.md';
  } else if (kind === 'folder') {
    if (!vaultPath.endsWith('/')) vaultPath += '/';
  }
  return vaultPath;
}

export function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');
}

export function today(): string {
  return new Date().toISOString().slice(0, 10);
}

export function parseFrontmatter(raw: string): Record<string, unknown> {
  const m = raw.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  if (!m) return {};
  try {
    return (parse(m[1]) as Record<string, unknown>) ?? {};
  } catch {
    return {};
  }
}

export function stripFrontmatter(raw: string): string {
  const m = raw.match(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/);
  return m ? raw.slice(m[0].length) : raw;
}

export function printNote(note: unknown): void {
  if (
    typeof note === 'object' &&
    note !== null &&
    'content' in note
  ) {
    const n = note as Record<string, unknown>;
    if (n.path) console.log(`# ${n.path}`);
    if (Array.isArray(n.tags) && n.tags.length) {
      console.log(`Tags: ${n.tags.join(', ')}`);
    }
    if (n.frontmatter && typeof n.frontmatter === 'object') {
      console.log('Frontmatter:');
      for (const [k, v] of Object.entries(n.frontmatter as Record<string, unknown>)) {
        console.log(`  ${k}: ${v}`);
      }
    }
    console.log(`\n${n.content}`);
  } else {
    console.log(note);
  }
}

export function resolveContent(
  args: {content?: string; file?: string},
  argv = process.argv,
): string {
  if (args.file && args.content) {
    // whichever flag appears first in the command line wins
    const fileIdx = argv.indexOf('--file');
    const contentIdx = argv.indexOf('--content');
    const fileFirst = fileIdx !== -1 && (contentIdx === -1 || fileIdx < contentIdx);
    return fileFirst ? readFileSync(args.file, 'utf-8') : args.content;
  }
  if (args.file) return readFileSync(args.file, 'utf-8');
  if (args.content) return args.content;
  throw new CLIError('Provide --content or --file');
}

// ---------------------------------------------------------------------------
// Skill-ignore system
// ---------------------------------------------------------------------------

const SKILL_IGNORE_PATH = '_meta/skill-ignore.md';
let _cachedPatterns: string[] | null = null;

export async function loadSkillIgnore(client: ObsidianClient): Promise<string[]> {
  if (_cachedPatterns !== null) return _cachedPatterns;

  try {
    const raw = await readRaw(client, SKILL_IGNORE_PATH);
    if (raw === null) {
      const templatePath = path.join(
        SKILL_DIR,
        'references',
        'skill-ignore-template.md',
      );
      let seed = '_meta/sessions/\n';
      if (existsSync(templatePath)) seed = readFileSync(templatePath, 'utf-8');
      try {
        await client.request('PUT', `/vault/${SKILL_IGNORE_PATH}`, {
          body: seed,
          contentType: 'text/markdown',
        });
      } catch {
        // ignore
      }
      _cachedPatterns = parseIgnoreBody(seed);
      return _cachedPatterns;
    }
    _cachedPatterns = parseIgnoreBody(raw);
  } catch {
    _cachedPatterns = [];
  }
  return _cachedPatterns;
}

function parseIgnoreBody(raw: string): string[] {
  let body = raw;
  if (body.trimStart().startsWith('---')) {
    const end = body.indexOf('\n---', 3);
    body = end !== -1 ? body.slice(end + 4) : body;
  }
  const patterns: string[] = [];
  for (const line of body.split('\n')) {
    const s = line.trim();
    if (!s || s.startsWith('#') || s === '---') continue;
    if (!s.includes(' ') && !s.startsWith('-')) patterns.push(s);
  }
  return patterns;
}

export function matchesSkillIgnore(vaultPath: string, patterns: string[]): boolean {
  const p = vaultPath.replace(/^\/|\/$/g, '');
  for (const raw of patterns) {
    const isDirPattern = raw.trimEnd().endsWith('/');
    const pattern = raw.trim().replace(/\/$/, '');
    if (!pattern) continue;

    if (isDirPattern) {
      if (p === pattern || p.startsWith(pattern + '/')) return true;
      continue;
    }

    if (pattern.includes('**')) {
      const regex = pattern
        .split('**')
        .map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\\\*/g, '[^/]*'))
        .join('.*');
      if (new RegExp(`^${regex}$`).test(p)) return true;
      continue;
    }

    const globRegex = pattern
      .replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
      .replace(/\\\*/g, '[^/]*');
    if (new RegExp(`^${globRegex}$`).test(p)) return true;

    if (!pattern.includes('/')) {
      const basename = p.split('/').pop() ?? '';
      if (new RegExp(`^${globRegex}$`).test(basename)) return true;
    }
  }
  return false;
}

// ---------------------------------------------------------------------------
// Vault file helpers
// ---------------------------------------------------------------------------

export async function readRaw(
  client: ObsidianClient,
  vaultPath: string,
): Promise<string | null> {
  try {
    const content = await client.request('GET', `/vault/${vaultPath}`, {
      accept: 'text/markdown',
    });
    return typeof content === 'string' ? content : null;
  } catch {
    return null;
  }
}

export async function fileExists(
  client: ObsidianClient,
  vaultPath: string,
): Promise<boolean> {
  return (await readRaw(client, vaultPath)) !== null;
}

export async function listAllNotes(
  client: ObsidianClient,
  folder = '',
): Promise<string[]> {
  const apiPath = folder ? `/vault/${folder}/` : '/vault/';
  const files: string[] = [];
  try {
    const res = (await client.request('GET', apiPath)) as {files?: string[]};
    for (const item of res.files ?? []) {
      if (item.endsWith('/')) {
        const sub = folder ? `${folder}/${item.replace(/\/$/, '')}` : item.replace(/\/$/, '');
        files.push(...(await listAllNotes(client, sub)));
      } else if (item.endsWith('.md')) {
        files.push(folder ? `${folder}/${item}` : item);
      }
    }
  } catch {
    // ignore
  }
  return files;
}
