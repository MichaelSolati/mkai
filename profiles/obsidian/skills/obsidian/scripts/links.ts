import path from 'path';
import {ObsidianClient} from './client';
import {normalizePath, readRaw} from './utils';

export async function frontmatterAppendLink(
  client: ObsidianClient,
  vaultPath: string,
  linkPath: string,
): Promise<void> {
  const note = (await client.request('GET', `/vault/${vaultPath}`, {
    accept: 'application/vnd.olrapi.note+json',
  })) as {frontmatter?: {related?: unknown}} | null;
  if (!note || typeof note !== 'object') return;

  let current: unknown[] = [];
  const rel = (note as Record<string, unknown>).frontmatter as Record<string, unknown> | undefined;
  if (rel?.related) {
    current = Array.isArray(rel.related) ? rel.related : [rel.related];
  }

  const stem = linkPath.replace('.md', '');
  const wikilink = `"[[${stem}]]"`;
  if (current.some(v => String(v).includes(stem))) return;

  current.push(wikilink);
  await client.request('PATCH', `/vault/${vaultPath}`, {
    body: current,
    contentType: 'application/json',
    headers: {
      'Target-Type': 'frontmatter',
      Target: 'related',
      Operation: 'replace',
      'Create-Target-If-Missing': 'true',
    },
  });
}

export async function rewriteBacklinks(
  client: ObsidianClient,
  oldStem: string,
  newStem: string,
): Promise<number> {
  const oldName = path.basename(oldStem);
  const newName = path.basename(newStem);
  const updated: string[] = [];
  const seen = new Set<string>();

  for (const query of [`[[${oldName}]]`, `[[${oldStem}]]`]) {
    try {
      const qs = new URLSearchParams({query}).toString();
      const results = (await client.request('POST', `/search/simple/?${qs}`)) as Array<{
        filename: string;
      }>;
      for (const item of results ?? []) {
        const fname = item.filename;
        if (seen.has(fname)) continue;
        seen.add(fname);
        try {
          const raw = await readRaw(client, fname);
          if (!raw) continue;
          let patched = raw
            .replace(new RegExp(`\\[\\[${escapeRegex(oldStem)}\\]\\]`, 'g'), `[[${newStem}]]`)
            .replace(new RegExp(`\\[\\[${escapeRegex(oldStem)}\\|`, 'g'), `[[${newStem}|`)
            .replace(new RegExp(`\\[\\[${escapeRegex(oldName)}\\]\\]`, 'g'), `[[${newName}]]`)
            .replace(new RegExp(`\\[\\[${escapeRegex(oldName)}\\|`, 'g'), `[[${newName}|`);
          if (patched !== raw) {
            await client.request('PUT', `/vault/${fname}`, {
              body: patched,
              contentType: 'text/markdown',
            });
            updated.push(fname);
          }
        } catch {
          // ignore
        }
      }
    } catch {
      // ignore
    }
  }
  return updated.length;
}

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export async function cmdBacklinks(
  client: ObsidianClient,
  args: {path: string},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const stem = path.basename(vaultPath, '.md');
  const results: Array<[string, number]> = [];
  const seen = new Set<string>();

  for (const query of [`[[${stem}]]`, `[[${vaultPath.replace('.md', '')}]]`]) {
    try {
      const qs = new URLSearchParams({query}).toString();
      const r = (await client.request('POST', `/search/simple/?${qs}`)) as Array<{
        filename: string;
        score?: number;
      }>;
      for (const item of r ?? []) {
        if (item.filename !== vaultPath && !seen.has(item.filename)) {
          seen.add(item.filename);
          results.push([item.filename, item.score ?? 0]);
        }
      }
    } catch {
      // ignore
    }
  }

  if (!results.length) {
    console.log(`No backlinks found for [[${stem}]]`);
    return;
  }
  console.log(`Backlinks for [[${stem}]]:`);
  for (const [fname] of results.sort((a, b) => b[1] - a[1])) {
    console.log(`  - ${fname}`);
  }
}

export async function cmdAddLink(
  client: ObsidianClient,
  args: {path: string; target: string; bidirectional?: boolean},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const target = normalizePath(args.target, 'note', false);
  await frontmatterAppendLink(client, vaultPath, target);
  console.log(`Added [[${target.replace('.md', '')}]] to related: in ${vaultPath}`);
  if (args.bidirectional) {
    await frontmatterAppendLink(client, target, vaultPath);
    console.log(`Added [[${vaultPath.replace('.md', '')}]] to related: in ${target}`);
  }
}

export async function cmdRefreshLinks(
  client: ObsidianClient,
  args: {path: string; top?: number; bidirectional?: boolean; dry_run?: boolean},
  findRelated: (
    client: ObsidianClient,
    vaultPath: string,
    opts?: {top?: number},
  ) => Promise<Array<[string, string]>>,
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const related = await findRelated(client, vaultPath, {top: args.top ?? 5});
  const newLinks = related.map(([fname]) => `"[[${fname.replace('.md', '')}]]"`);

  if (args.dry_run) {
    console.log(`Would set related: on ${vaultPath}:`);
    for (const link of newLinks) console.log(`  ${link}`);
    return;
  }

  await client.request('PATCH', `/vault/${vaultPath}`, {
    body: newLinks,
    contentType: 'application/json',
    headers: {
      'Target-Type': 'frontmatter',
      Target: 'related',
      Operation: 'replace',
      'Create-Target-If-Missing': 'true',
    },
  });
  console.log(`Updated related: on ${vaultPath} (${newLinks.length} links)`);

  if (args.bidirectional) {
    for (const [fname] of related) {
      await frontmatterAppendLink(client, fname, vaultPath);
      console.log(`  + backlink in ${fname}`);
    }
  }
}
