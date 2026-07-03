import nodePath from 'path';
import {existsSync, writeFileSync} from 'fs';
import https from 'https';
import http from 'http';
import {
  ObsidianClient, CLIError, Config,
  CONFIG_PATH, DEFAULT_IDENTITY_PATH, SKILL_DIR,
  getApiKey, getApiUrl, getIdentityPath,
} from './client';
import {
  normalizePath, today, parseFrontmatter,
  fileExists, readRaw, listAllNotes,
  loadSkillIgnore, matchesSkillIgnore,
} from './utils';
import {
  indexAdd, indexRemove, indexUpdateEntry,
  rebuildVaultIndex, buildVaultIndexContent, BRAIN_TYPE_DIRS,
} from './index-manager';
import {rewriteBacklinks, frontmatterAppendLink} from './links';
import {findRelated} from './search';
import {findSectionBounds, readRawLines, writeRawLines} from './sections';

// ---------------------------------------------------------------------------
// Public types
// ---------------------------------------------------------------------------

export interface Note {
  path: string;
  content: string;
  frontmatter: Record<string, unknown>;
  tags: string[];
  stat: {ctime: number; mtime: number; size: number};
}

export interface SearchResult {
  filename: string;
  score: number;
}

export interface VaultStatus {
  noteCount: number;
  folderCounts: Record<string, number>;
}

export interface LinkHealthReport {
  totalNotes: number;
  orphans: string[];
  unresolved: Array<{file: string; link: string}>;
}

export interface SetupStatus {
  configExists: boolean;
  apiKeySet: boolean;
  reachable: boolean;
  identityPath: string;
  identityExists: boolean;
}

// ---------------------------------------------------------------------------
// Private helpers
// ---------------------------------------------------------------------------

type BrainScopeKind = 'global' | 'repo' | 'branch';

function parseBrainScope(scope: string): {kind: BrainScopeKind; repo: string; branch: string} {
  scope = scope.trim().toLowerCase().replace(/[ _]/g, '-');
  if (!scope || scope === 'global') return {kind: 'global', repo: '', branch: ''};
  if (scope.includes('/')) {
    const [repo, ...rest] = scope.split('/');
    return {kind: 'branch', repo: repo.trim(), branch: rest.join('/').replace(/\/$/, '')};
  }
  return {kind: 'repo', repo: scope, branch: ''};
}

function brainNotePaths(
  type: string,
  title: string,
  scope: string,
): {notePath: string; indexPath: string} {
  const {kind, repo, branch} = parseBrainScope(scope);
  const slug = (title || 'untitled').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 50);
  const t = today();
  const subdir = BRAIN_TYPE_DIRS[type] ?? type;

  if (kind === 'global') {
    return {notePath: `global/${subdir}/${t}-${slug}.md`, indexPath: `global/${subdir}.md`};
  }
  if (kind === 'branch') {
    const base = `projects/${repo}/branches/${branch}`;
    return {notePath: `${base}/${t}-${slug}.md`, indexPath: `${base}/notes.md`};
  }
  return {notePath: `projects/${repo}/${subdir}/${t}-${slug}.md`, indexPath: `projects/${repo}/${subdir}.md`};
}

async function folderRelocate(
  client: ObsidianClient,
  oldFolder: string,
  newFolder: string,
): Promise<{files: number; backlinks: number}> {
  const oldPrefix = oldFolder.replace(/\/$/, '');
  const newPrefix = newFolder.replace(/\/$/, '');
  const files = await listAllNotes(client, oldPrefix);
  if (!files.length) throw new CLIError(`No files found under ${oldPrefix}/`);

  let backlinks = 0;
  for (const oldPath of files) {
    const relative = oldPath.slice(oldPrefix.length);
    const newPath = newPrefix + relative;
    const content = await readRaw(client, oldPath);
    if (content === null) continue;
    await client.request('PUT', `/vault/${newPath}`, {body: content, contentType: 'text/markdown'});
    await client.request('DELETE', `/vault/${oldPath}`);
    await indexAdd(client, newPath);
    backlinks += await rewriteBacklinks(client, oldPath.replace('.md', ''), newPath.replace('.md', ''));
  }
  return {files: files.length, backlinks};
}

// ---------------------------------------------------------------------------
// VaultClient — SDK entry point
// ---------------------------------------------------------------------------

export class VaultClient extends ObsidianClient {
  private readonly _identityPath: string;

  readonly notes: {
    read(vaultPath: string): Promise<Note>;
    readRaw(vaultPath: string): Promise<string | null>;
    write(vaultPath: string, content: string): Promise<void>;
    append(vaultPath: string, content: string): Promise<void>;
    patch(vaultPath: string, content: string, targetType: 'heading' | 'frontmatter' | 'block', target: string, operation?: string, createIfMissing?: boolean): Promise<void>;
    patchFrontmatter(vaultPath: string, key: string, value: unknown, operation?: 'replace' | 'append' | 'remove'): Promise<void>;
    patchSection(vaultPath: string, heading: string, content: string, operation?: 'append' | 'replace' | 'prepend', createIfMissing?: boolean): Promise<void>;
    delete(vaultPath: string): Promise<{broken: string[]}>;
    rename(vaultPath: string, newName: string): Promise<{oldPath: string; newPath: string; backlinks: number}>;
    move(vaultPath: string, destFolder: string): Promise<{oldPath: string; newPath: string; backlinks: number}>;
    list(folder?: string): Promise<string[]>;
    exists(vaultPath: string): Promise<boolean>;
    init(vaultPath: string, opts?: {type?: string; title?: string; status?: string; body?: string}): Promise<void>;
    meta(vaultPath: string, set?: Record<string, string>): Promise<Record<string, unknown>>;
  };

  readonly sections: {
    toc(vaultPath: string): Promise<Array<{heading: string; level: number; line: number}>>;
    inject(vaultPath: string, content: string, position: 'before' | 'after', heading: string): Promise<void>;
    delete(vaultPath: string, heading: string): Promise<void>;
    rename(vaultPath: string, fromHeading: string, toHeading: string): Promise<void>;
    move(vaultPath: string, heading: string, afterHeading: string): Promise<void>;
  };

  readonly folders: {
    create(folderPath: string): Promise<void>;
    delete(folderPath: string, force?: boolean): Promise<{deleted: number; broken: string[]}>;
    rename(folderPath: string, newName: string): Promise<{files: number; backlinks: number}>;
    move(folderPath: string, destParent: string): Promise<{files: number; backlinks: number}>;
  };

  readonly search: {
    simple(query: string, opts?: {contextLength?: number; folder?: string}): Promise<SearchResult[]>;
    context(query: string, opts?: {top?: number}): Promise<Array<{filename: string; note: Note; related: Array<[string, string]>}>>;
    relate(vaultPath: string, opts?: {top?: number}): Promise<Array<{path: string; snippet: string}>>;
    dql(query: string): Promise<unknown>;
    jsonlogic(expression: string): Promise<unknown>;
    tags(): Promise<unknown>;
  };

  readonly links: {
    backlinks(vaultPath: string): Promise<Array<{filename: string; score: number}>>;
    add(vaultPath: string, targetPath: string, bidirectional?: boolean): Promise<void>;
    refresh(vaultPath: string, opts?: {top?: number; bidirectional?: boolean; dryRun?: boolean}): Promise<string[]>;
  };

  readonly brain: {
    read(opts: {type: string; content: string; scope: string; tags?: string[]; title?: string}): Promise<{notePath: string; indexPath: string; related: string[]}>;
    whoami(): Promise<Note>;
  };

  readonly vault: {
    status(): Promise<VaultStatus>;
    linkHealth(opts?: {top?: number}): Promise<LinkHealthReport>;
    setup(cfg: Config): Promise<SetupStatus>;
    indexUpdate(): Promise<void>;
    skillIgnore(): Promise<string[]>;
    matchesSkillIgnore(vaultPath: string, patterns: string[]): boolean;
  };

  readonly session: {
    recent(top?: number): Promise<Note[]>;
    active(): Promise<Note>;
    periodic(period: string, opts?: {year?: number; month?: number; day?: number}): Promise<Note>;
    commands(execId?: string): Promise<unknown>;
    open(vaultPath: string, newLeaf?: boolean): Promise<void>;
  };

  constructor(apiUrl: string, apiKey: string, identityPath: string = DEFAULT_IDENTITY_PATH) {
    super(apiUrl, apiKey);
    this._identityPath = identityPath;
    // eslint-disable-next-line @typescript-eslint/no-this-alias
    const self = this;

    // ── notes ───────────────────────────────────────────────────────────────
    this.notes = {
      async read(vaultPath) {
        return self.request('GET', `/vault/${vaultPath}`, {
          accept: 'application/vnd.olrapi.note+json',
        }) as Promise<Note>;
      },

      async readRaw(vaultPath) {
        return readRaw(self, vaultPath);
      },

      async write(vaultPath, content) {
        const p = normalizePath(vaultPath, 'note', false);
        const isNew = !(await fileExists(self, p));
        await self.request('PUT', `/vault/${p}`, {body: content, contentType: 'text/markdown'});
        if (isNew) {
          await indexAdd(self, p);
          await rebuildVaultIndex(self);
        }
      },

      async append(vaultPath, content) {
        const p = normalizePath(vaultPath, 'note', false);
        const isNew = !(await fileExists(self, p));
        await self.request('POST', `/vault/${p}`, {body: content, contentType: 'text/markdown'});
        if (isNew) {
          await indexAdd(self, p);
          await rebuildVaultIndex(self);
        }
      },

      async patch(vaultPath, content, targetType, target, operation = 'replace', createIfMissing = false) {
        const p = normalizePath(vaultPath, 'note', false);
        const contentType = targetType === 'frontmatter' ? 'application/json' : 'text/markdown';
        await self.request('PATCH', `/vault/${p}`, {
          body: content,
          contentType,
          headers: {
            'Target-Type': targetType,
            Target: target,
            Operation: operation,
            'Create-Target-If-Missing': createIfMissing ? 'true' : 'false',
          },
        });
      },

      async patchFrontmatter(vaultPath, key, value, operation = 'replace') {
        const p = normalizePath(vaultPath, 'note', false);
        await self.request('PATCH', `/vault/${p}`, {
          body: JSON.stringify(value),
          contentType: 'application/json',
          headers: {
            'Target-Type': 'frontmatter',
            Target: key,
            Operation: operation,
            'Create-Target-If-Missing': 'true',
          },
        });
      },

      async patchSection(vaultPath, heading, content, operation = 'append', createIfMissing = true) {
        const p = normalizePath(vaultPath, 'note', false);
        await self.request('PATCH', `/vault/${p}`, {
          body: content,
          contentType: 'text/markdown',
          headers: {
            'Target-Type': 'heading',
            Target: heading,
            Operation: operation,
            'Create-Target-If-Missing': createIfMissing ? 'true' : 'false',
          },
        });
      },

      async delete(vaultPath) {
        const p = normalizePath(vaultPath, 'note', false);
        const stem = p.replace('.md', '');
        const name = nodePath.basename(p, '.md');
        const broken: string[] = [];

        for (const query of [`[[${name}]]`, `[[${stem}]]`]) {
          try {
            const qs = new URLSearchParams({query}).toString();
            const results = (await self.request('POST', `/search/simple/?${qs}`)) as Array<{filename: string}>;
            for (const item of results ?? []) {
              if (item.filename !== p && !broken.includes(item.filename)) broken.push(item.filename);
            }
          } catch { /* ignore */ }
        }

        await self.request('DELETE', `/vault/${p}`);
        await indexRemove(self, p);
        await rebuildVaultIndex(self);
        return {broken};
      },

      async rename(vaultPath, newName) {
        const oldPath = normalizePath(vaultPath, 'note', false);
        const newFilename = normalizePath(nodePath.basename(newName), 'note', false);
        const parent = nodePath.dirname(oldPath);
        const newPath = parent !== '.' ? `${parent}/${newFilename}` : newFilename;

        const content = await readRaw(self, oldPath);
        if (content === null) throw new CLIError(`Could not read ${oldPath}`);

        await self.request('PUT', `/vault/${newPath}`, {body: content, contentType: 'text/markdown'});
        await self.request('DELETE', `/vault/${oldPath}`);
        await indexUpdateEntry(self, oldPath, newPath);
        const backlinks = await rewriteBacklinks(self, oldPath.replace('.md', ''), newPath.replace('.md', ''));
        await rebuildVaultIndex(self);
        return {oldPath, newPath, backlinks};
      },

      async move(vaultPath, destFolder) {
        const oldPath = normalizePath(vaultPath, 'note', false);
        const dest = normalizePath(destFolder, 'folder', false);
        const newPath = dest + nodePath.basename(oldPath);

        const content = await readRaw(self, oldPath);
        if (content === null) throw new CLIError(`Could not read ${oldPath}`);

        await self.request('PUT', `/vault/${newPath}`, {body: content, contentType: 'text/markdown'});
        await self.request('DELETE', `/vault/${oldPath}`);
        await indexRemove(self, oldPath);
        await indexAdd(self, newPath);
        const backlinks = await rewriteBacklinks(self, oldPath.replace('.md', ''), newPath.replace('.md', ''));
        await rebuildVaultIndex(self);
        return {oldPath, newPath, backlinks};
      },

      async list(folder = '') {
        const apiPath = folder ? `/vault/${folder.replace(/\/$/, '')}/` : '/vault/';
        const res = (await self.request('GET', apiPath)) as {files?: string[]};
        return res.files ?? [];
      },

      async exists(vaultPath) {
        return fileExists(self, vaultPath);
      },

      async init(vaultPath, opts = {}) {
        const p = normalizePath(vaultPath, 'note', false);
        const isNew = !(await fileExists(self, p));
        const title = opts.title ?? nodePath.basename(p, '.md').replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
        const t = today();
        const content = [
          '---', `title: "${title}"`, `type: ${opts.type ?? 'note'}`,
          `created: ${t}`, `updated: ${t}`, `status: ${opts.status ?? 'draft'}`, 'related: []',
          '---', '', `# ${title}`, '', opts.body ?? '',
        ].join('\n');

        await self.request('PUT', `/vault/${p}`, {body: content, contentType: 'text/markdown'});
        if (isNew) {
          await indexAdd(self, p);
          await rebuildVaultIndex(self);
        }
      },

      async meta(vaultPath, set) {
        const p = normalizePath(vaultPath, 'note', false);
        if (set) {
          for (const [k, v] of Object.entries(set)) {
            await self.notes.patchFrontmatter(p, k, v);
          }
        }
        const note = await self.notes.read(p);
        return note.frontmatter ?? {};
      },
    };

    // ── sections ────────────────────────────────────────────────────────────
    this.sections = {
      async toc(vaultPath) {
        const p = normalizePath(vaultPath, 'note', false);
        const lines = await readRawLines(self, p);
        const headings: Array<{heading: string; level: number; line: number}> = [];
        for (let i = 0; i < lines.length; i++) {
          const stripped = lines[i].replace(/^(#+)/, '');
          if (stripped.length < lines[i].length && stripped.startsWith(' ')) {
            headings.push({heading: stripped.trim(), level: lines[i].length - stripped.length, line: i + 1});
          }
        }
        return headings;
      },

      async inject(vaultPath, content, position, heading) {
        const p = normalizePath(vaultPath, 'note', false);
        const lines = await readRawLines(self, p);
        const [start, end] = findSectionBounds(lines, heading);
        if (start === -1) throw new CLIError(`Heading not found: ${JSON.stringify(heading)}`);
        const insertAt = position === 'before' ? start : end;
        const newBlock = ['', ...content.replace(/\n$/, '').split('\n'), ''];
        await writeRawLines(self, p, [...lines.slice(0, insertAt), ...newBlock, ...lines.slice(insertAt)]);
      },

      async delete(vaultPath, heading) {
        const p = normalizePath(vaultPath, 'note', false);
        const lines = await readRawLines(self, p);
        const [start, end] = findSectionBounds(lines, heading);
        if (start === -1) throw new CLIError(`Heading not found: ${JSON.stringify(heading)}`);
        await writeRawLines(self, p, [...lines.slice(0, start), ...lines.slice(end)]);
      },

      async rename(vaultPath, fromHeading, toHeading) {
        const p = normalizePath(vaultPath, 'note', false);
        const lines = await readRawLines(self, p);
        const oldTitle = fromHeading.trim();
        let renamed = false;
        for (let i = 0; i < lines.length; i++) {
          const stripped = lines[i].replace(/^(#+)/, '');
          if (stripped.length < lines[i].length && stripped.startsWith(' ') && stripped.trim() === oldTitle) {
            lines[i] = '#'.repeat(lines[i].length - stripped.length) + ' ' + toHeading.trim();
            renamed = true;
            break;
          }
        }
        if (!renamed) throw new CLIError(`Heading not found: ${JSON.stringify(oldTitle)}`);
        await writeRawLines(self, p, lines);
      },

      async move(vaultPath, heading, afterHeading) {
        const p = normalizePath(vaultPath, 'note', false);
        let lines = await readRawLines(self, p);
        const [srcStart, srcEnd] = findSectionBounds(lines, heading);
        if (srcStart === -1) throw new CLIError(`Source heading not found: ${JSON.stringify(heading)}`);
        const sectionLines = lines.slice(srcStart, srcEnd);
        lines = [...lines.slice(0, srcStart), ...lines.slice(srcEnd)];
        const [, afterEnd] = findSectionBounds(lines, afterHeading);
        if (afterEnd === -1) throw new CLIError(`Target heading not found: ${JSON.stringify(afterHeading)}`);
        await writeRawLines(self, p, [...lines.slice(0, afterEnd), '', ...sectionLines, ...lines.slice(afterEnd)]);
      },
    };

    // ── folders ─────────────────────────────────────────────────────────────
    this.folders = {
      async create(folderPath) {
        const folder = folderPath.replace(/\/$/, '');
        const indexPath = `${folder}/index.md`;
        if (await fileExists(self, indexPath)) throw new CLIError(`Folder already exists: ${folder}/`);
        const name = nodePath.basename(folder).replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
        const t = today();
        const content = `---\ntype: reference\ncreated: ${t}\nupdated: ${t}\n---\n\n# ${name}\n`;
        await self.request('PUT', `/vault/${indexPath}`, {body: content, contentType: 'text/markdown'});
        await indexAdd(self, indexPath);
        await rebuildVaultIndex(self);
      },

      async delete(folderPath, force = false) {
        const folder = folderPath.replace(/\/$/, '');
        const files = await listAllNotes(self, folder);
        if (files.length && !force) throw new CLIError(`${folder}/ is not empty (${files.length} file(s)). Pass force=true to delete recursively.`);

        const broken: string[] = [];
        for (const f of files) {
          const stem = f.replace('.md', '');
          const name = nodePath.basename(f, '.md');
          for (const query of [`[[${name}]]`, `[[${stem}]]`]) {
            try {
              const qs = new URLSearchParams({query}).toString();
              const results = (await self.request('POST', `/search/simple/?${qs}`)) as Array<{filename: string}>;
              for (const item of results ?? []) {
                if (item.filename !== f && !broken.includes(item.filename)) broken.push(item.filename);
              }
            } catch { /* ignore */ }
          }
          await self.request('DELETE', `/vault/${f}`);
        }
        await rebuildVaultIndex(self);
        return {deleted: files.length, broken};
      },

      async rename(folderPath, newName) {
        const oldFolder = folderPath.replace(/\/$/, '');
        const parent = nodePath.dirname(oldFolder);
        const newFolder = parent !== '.' ? `${parent}/${newName.replace(/\/$/, '')}` : newName.replace(/\/$/, '');
        const result = await folderRelocate(self, oldFolder, newFolder);
        await rebuildVaultIndex(self);
        return result;
      },

      async move(folderPath, destParent) {
        const oldFolder = folderPath.replace(/\/$/, '');
        const dest = destParent.replace(/\/$/, '');
        const newFolder = `${dest}/${nodePath.basename(oldFolder)}`;
        const result = await folderRelocate(self, oldFolder, newFolder);
        await rebuildVaultIndex(self);
        return result;
      },
    };

    // ── search ───────────────────────────────────────────────────────────────
    this.search = {
      async simple(query, opts = {}) {
        const qs = new URLSearchParams({
          query,
          contextLength: String(opts.contextLength ?? 100),
        }).toString();
        const results = (await self.request('POST', `/search/simple/?${qs}`)) as SearchResult[];
        if (opts.folder) {
          const prefix = opts.folder.replace(/\/$/, '') + '/';
          return (results ?? []).filter(r => r.filename.startsWith(prefix));
        }
        return results ?? [];
      },

      async context(query, opts = {}) {
        const qs = new URLSearchParams({query}).toString();
        const results = (await self.request('POST', `/search/simple/?${qs}`)) as Array<{filename: string}>;
        const top = (results ?? []).slice(0, opts.top ?? 3);
        const output = [];
        for (const r of top) {
          const note = (await self.request('GET', `/vault/${r.filename}`, {accept: 'application/vnd.olrapi.note+json'})) as Note;
          const related = top.length
            ? await findRelated(self, top[0].filename, {exclude: new Set(top.map(x => x.filename)), top: 5})
            : [];
          output.push({filename: r.filename, note, related});
        }
        return output;
      },

      async relate(vaultPath, opts = {}) {
        const p = normalizePath(vaultPath, 'note', false);
        const results = await findRelated(self, p, {top: opts.top ?? 10});
        return results.map(([path, snippet]) => ({path, snippet}));
      },

      async dql(query) {
        return self.request('POST', '/search/', {
          body: query,
          contentType: 'application/vnd.olrapi.dataview.dql+txt',
        });
      },

      async jsonlogic(expression) {
        return self.request('POST', '/search/', {
          body: JSON.parse(expression) as Record<string, unknown>,
          contentType: 'application/vnd.olrapi.jsonlogic+json',
        });
      },

      async tags() {
        return self.request('GET', '/tags/');
      },
    };

    // ── links ────────────────────────────────────────────────────────────────
    this.links = {
      async backlinks(vaultPath) {
        const p = normalizePath(vaultPath, 'note', false);
        const stem = nodePath.basename(p, '.md');
        const seen = new Set<string>();
        const results: Array<{filename: string; score: number}> = [];

        for (const query of [`[[${stem}]]`, `[[${p.replace('.md', '')}]]`]) {
          try {
            const qs = new URLSearchParams({query}).toString();
            const r = (await self.request('POST', `/search/simple/?${qs}`)) as Array<{filename: string; score?: number}>;
            for (const item of r ?? []) {
              if (item.filename !== p && !seen.has(item.filename)) {
                seen.add(item.filename);
                results.push({filename: item.filename, score: item.score ?? 0});
              }
            }
          } catch { /* ignore */ }
        }
        return results.sort((a, b) => b.score - a.score);
      },

      async add(vaultPath, targetPath, bidirectional = false) {
        const p = normalizePath(vaultPath, 'note', false);
        const t = normalizePath(targetPath, 'note', false);
        await frontmatterAppendLink(self, p, t);
        if (bidirectional) await frontmatterAppendLink(self, t, p);
      },

      async refresh(vaultPath, opts = {}) {
        const p = normalizePath(vaultPath, 'note', false);
        const related = await findRelated(self, p, {top: opts.top ?? 5});
        const newLinks = related.map(([fname]) => `"[[${fname.replace('.md', '')}]]"`);

        if (!opts.dryRun) {
          await self.request('PATCH', `/vault/${p}`, {
            body: newLinks,
            contentType: 'application/json',
            headers: {'Target-Type': 'frontmatter', Target: 'related', Operation: 'replace', 'Create-Target-If-Missing': 'true'},
          });
          if (opts.bidirectional) {
            for (const [fname] of related) await frontmatterAppendLink(self, fname, p);
          }
        }
        return newLinks;
      },
    };

    // ── brain ────────────────────────────────────────────────────────────────
    this.brain = {
      async read(opts) {
        const {notePath, indexPath} = brainNotePaths(opts.type, opts.title ?? 'Untitled', opts.scope);
        const normalizedNote = normalizePath(notePath, 'note', false);
        const normalizedIndex = normalizePath(indexPath, 'note', false);
        const t = today();

        // Find related notes
        const seen = new Set<string>();
        const relatedPaths: string[] = [];
        for (const query of [opts.title ?? '', opts.content.split(/\s+/).slice(0, 20).join(' ')]) {
          if (!query.trim()) continue;
          try {
            const qs = new URLSearchParams({query}).toString();
            const results = (await self.request('POST', `/search/simple/?${qs}`)) as Array<{filename: string}>;
            for (const r of results ?? []) {
              if (r.filename && r.filename !== normalizedNote && !seen.has(r.filename)) {
                seen.add(r.filename);
                relatedPaths.push(r.filename.replace('.md', ''));
              }
            }
          } catch { /* ignore */ }
        }
        const topRelated = relatedPaths.slice(0, 3);

        const tags = opts.tags ?? [opts.type];
        const tagsYaml = tags.map(tag => `  - ${tag}`).join('\n');
        const relatedYaml = topRelated.length
          ? '\n' + topRelated.map(p => `  - "[[${p}]]"`).join('\n')
          : ' []';

        let content = [
          '---',
          `title: "${opts.title ?? 'Untitled'}"`,
          `type: ${opts.type}`,
          `scope: ${opts.scope}`,
          `created: ${t}`, `updated: ${t}`,
          `tags:\n${tagsYaml}`,
          `related:${relatedYaml}`,
          '---', '',
          `# ${opts.title ?? 'Untitled'}`, '',
          opts.content, '',
        ].join('\n');

        if (topRelated.length) {
          content += '\n## Related\n' + topRelated.map(p => `- [[${p}]]`).join('\n') + '\n';
        }

        await self.request('PUT', `/vault/${normalizedNote}`, {body: content, contentType: 'text/markdown'});

        const indexExists = (await readRaw(self, normalizedIndex)) !== null;
        if (!indexExists) {
          const stem = nodePath.basename(normalizedIndex, '.md').replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
          await self.request('PUT', `/vault/${normalizedIndex}`, {body: `# ${stem}\n`, contentType: 'text/markdown'});
        }
        await self.request('POST', `/vault/${normalizedIndex}`, {
          body: `\n- [[${normalizedNote.replace('.md', '')}]] — ${opts.title ?? 'Untitled'}`,
          contentType: 'text/markdown',
        });

        await rebuildVaultIndex(self);
        return {notePath: normalizedNote, indexPath: normalizedIndex, related: topRelated};
      },

      async whoami() {
        return self.request('GET', `/vault/${normalizePath(self._identityPath, 'note', false)}`, {
          accept: 'application/vnd.olrapi.note+json',
        }) as Promise<Note>;
      },
    };

    // ── vault ────────────────────────────────────────────────────────────────
    this.vault = {
      async status() {
        const res = (await self.request('GET', '/vault/')) as {files?: string[]};
        const files = (res.files ?? []).filter(f => f.endsWith('.md'));
        const folderCounts: Record<string, number> = {};
        for (const f of files) {
          const root = f.includes('/') ? f.split('/')[0] : '(root)';
          folderCounts[root] = (folderCounts[root] ?? 0) + 1;
        }
        return {noteCount: files.length, folderCounts};
      },

      async linkHealth(opts = {}) {
        const files = await listAllNotes(self);
        const backward: Record<string, string[]> = {};
        for (const f of files) backward[f] = [];

        const unresolved: Array<{file: string; link: string}> = [];
        const fileSet = new Set(files);

        for (const f of files) {
          const content = await readRaw(self, f);
          if (!content) continue;
          const links = [...content.matchAll(/\[\[([^|\]]+)/g)].map(m => m[1]);
          for (const l of links) {
            const target = normalizePath(l, 'note', false);
            if (fileSet.has(target)) {
              if (!backward[target].includes(f)) backward[target].push(f);
            } else {
              unresolved.push({file: f, link: l});
            }
          }
        }

        const orphans = files.filter(f => !backward[f].length && !f.startsWith('_meta') && !f.startsWith('templates'));
        return {totalNotes: files.length, orphans, unresolved};
      },

      async setup(cfg) {
        const configExists = existsSync(CONFIG_PATH);
        if (!configExists) {
          writeFileSync(CONFIG_PATH, 'api_key: ""\n# host: 127.0.0.1\n# port: 27123\n# identity_path: "identity/me.md"\n');
        }

        const apiKeySet = Boolean(getApiKey(cfg));
        const url = getApiUrl(cfg);

        const reachable = await new Promise<boolean>(resolve => {
          const transport = url.startsWith('https') ? https : http;
          const req = transport.request(url + '/', {headers: {Accept: 'application/json'}, rejectUnauthorized: false} as https.RequestOptions, () => resolve(true));
          req.on('error', () => resolve(false));
          req.setTimeout(3000, () => { req.destroy(); resolve(false); });
          req.end();
        });

        const identityPath = getIdentityPath(cfg);
        let identityExists = false;
        if (reachable) {
          try {
            await self.request('GET', `/vault/${normalizePath(identityPath, 'note', false)}`, {accept: 'text/markdown'});
            identityExists = true;
          } catch { /* not found */ }
        }

        return {configExists, apiKeySet, reachable, identityPath, identityExists};
      },

      async indexUpdate() {
        await rebuildVaultIndex(self);
      },

      async skillIgnore() {
        return loadSkillIgnore(self);
      },

      matchesSkillIgnore(vaultPath, patterns) {
        return matchesSkillIgnore(vaultPath, patterns);
      },
    };

    // ── session ──────────────────────────────────────────────────────────────
    this.session = {
      async recent(top = 3) {
        const res = (await self.request('GET', '/vault/_meta/sessions/')) as {files?: string[]};
        const sessionFiles = (res.files ?? [])
          .filter(f => f.endsWith('.md'))
          .map(f => `_meta/sessions/${f}`)
          .sort()
          .reverse()
          .slice(0, top);

        const notes: Note[] = [];
        for (const f of sessionFiles) {
          try {
            const note = (await self.request('GET', `/vault/${f}`, {accept: 'application/vnd.olrapi.note+json'})) as Note;
            notes.push(note);
          } catch { /* ignore */ }
        }
        return notes;
      },

      async active() {
        return self.request('GET', '/active/', {accept: 'application/vnd.olrapi.note+json'}) as Promise<Note>;
      },

      async periodic(period, opts = {}) {
        const urlPath = opts.year
          ? `/periodic/${period}/${opts.year}/${opts.month}/${opts.day}/`
          : `/periodic/${period}/`;
        return self.request('GET', urlPath, {accept: 'application/vnd.olrapi.note+json'}) as Promise<Note>;
      },

      async commands(execId) {
        if (execId) {
          return self.request('POST', `/commands/${execId}/`);
        }
        return self.request('GET', '/commands/');
      },

      async open(vaultPath, newLeaf = false) {
        const p = normalizePath(vaultPath, 'note', false);
        const qs = newLeaf ? '?newLeaf=true' : '';
        await self.request('POST', `/open/${p}${qs}`);
      },
    };
  }
}
