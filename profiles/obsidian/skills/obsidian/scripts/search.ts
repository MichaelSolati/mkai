import path from 'path';
import {ObsidianClient} from './client';
import {normalizePath, printNote, readRaw} from './utils';

export async function findRelated(
  client: ObsidianClient,
  vaultPath: string,
  opts: {exclude?: Set<string>; top?: number} = {},
): Promise<Array<[string, string]>> {
  const exclude = new Set([...(opts.exclude ?? []), vaultPath]);
  const top = opts.top ?? 5;
  const scores = new Map<string, number>();

  // Strategy 1: search by tags
  try {
    const note = (await client.request('GET', `/vault/${vaultPath}`, {
      accept: 'application/vnd.olrapi.note+json',
    })) as {tags?: string[]};
    if (Array.isArray(note.tags) && note.tags.length) {
      const qs = new URLSearchParams({query: note.tags.join(' OR ')}).toString();
      const results = (await client.request('POST', `/search/simple/?${qs}`)) as Array<{
        filename: string;
        score?: number;
      }>;
      for (const r of results ?? []) {
        if (!exclude.has(r.filename)) {
          scores.set(r.filename, Math.max(scores.get(r.filename) ?? 0, r.score ?? 0));
        }
      }
    }
  } catch {
    // ignore
  }

  // Strategy 2: search by title stem
  try {
    let stem = path.basename(vaultPath, '.md').replace(/[-_]/g, ' ');
    stem = stem.replace(/\d{4}-\d{2}-\d{2}/, '').trim();
    if (stem.length > 3) {
      const qs = new URLSearchParams({query: stem}).toString();
      const results = (await client.request('POST', `/search/simple/?${qs}`)) as Array<{
        filename: string;
        score?: number;
      }>;
      for (const r of results ?? []) {
        if (!exclude.has(r.filename)) {
          scores.set(
            r.filename,
            Math.max(scores.get(r.filename) ?? 0, (r.score ?? 0) * 0.8),
          );
        }
      }
    }
  } catch {
    // ignore
  }

  const ranked = [...scores.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, top);

  const results: Array<[string, string]> = [];
  for (const [fname] of ranked) {
    let snippet = '';
    try {
      const raw = await readRaw(client, fname);
      if (raw) {
        const lines = raw
          .split('\n')
          .map(l => l.trim())
          .filter(l => l && !l.startsWith('---') && !l.startsWith('#'));
        snippet = lines[0] ? lines[0].slice(0, 80) + (lines[0].length > 80 ? '…' : '') : '';
      }
    } catch {
      // ignore
    }
    results.push([fname, snippet]);
  }
  return results;
}

export async function cmdSearch(
  client: ObsidianClient,
  args: {query: string[]; context_length?: number; folder?: string},
): Promise<void> {
  const query = args.query.join(' ');
  const qs = new URLSearchParams({
    query,
    contextLength: String(args.context_length ?? 100),
  }).toString();
  const results = (await client.request('POST', `/search/simple/?${qs}`)) as Array<{
    filename: string;
    score: number;
  }>;
  for (const r of results ?? []) {
    if (args.folder && !r.filename.startsWith(args.folder.replace(/\/$/, '') + '/')) {
      continue;
    }
    console.log(`  ${r.filename} (score: ${r.score})`);
  }
}

export async function cmdContext(
  client: ObsidianClient,
  args: {query: string[]; top?: number},
): Promise<void> {
  const query = args.query.join(' ');
  const qs = new URLSearchParams({query}).toString();
  const results = (await client.request('POST', `/search/simple/?${qs}`)) as Array<{
    filename: string;
  }>;
  const topResults = (results ?? []).slice(0, args.top ?? 3);

  for (const r of topResults) {
    console.log('='.repeat(60) + `\n# ${r.filename}\n` + '='.repeat(60));
    printNote(
      await client.request('GET', `/vault/${r.filename}`, {
        accept: 'application/vnd.olrapi.note+json',
      }),
    );
  }

  if (topResults.length) {
    try {
      const related = await findRelated(client, topResults[0].filename, {
        exclude: new Set(topResults.map(r => r.filename)),
        top: 5,
      });
      if (related.length) {
        console.log('\n--- See also ---');
        for (const [fname, snippet] of related) {
          console.log(`  [[${fname}]]  ${snippet}`);
        }
      }
    } catch {
      // ignore
    }
  }
}

export async function cmdRelate(
  client: ObsidianClient,
  args: {path: string; top?: number},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const results = await findRelated(client, vaultPath, {top: args.top ?? 10});
  if (!results.length) {
    console.log('No related notes found.');
    return;
  }
  console.log(`Related to [[${args.path}]]:`);
  for (const [fname, snippet] of results) {
    console.log(`  - [[${fname}]]  ${snippet}`);
  }
}

export async function cmdDql(
  client: ObsidianClient,
  args: {query: string[]},
): Promise<void> {
  console.log(
    await client.request('POST', '/search/', {
      body: args.query.join(' '),
      contentType: 'application/vnd.olrapi.dataview.dql+txt',
    }),
  );
}

export async function cmdJsonlogic(
  client: ObsidianClient,
  args: {expression: string},
): Promise<void> {
  console.log(
    await client.request('POST', '/search/', {
      body: JSON.parse(args.expression) as Record<string, unknown>,
      contentType: 'application/vnd.olrapi.jsonlogic+json',
    }),
  );
}

export async function cmdTags(client: ObsidianClient): Promise<void> {
  console.log(await client.request('GET', '/tags/'));
}
