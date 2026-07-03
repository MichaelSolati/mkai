import path from 'path';
import {ObsidianClient} from './client';
import {
  loadSkillIgnore,
  matchesSkillIgnore,
  listAllNotes,
  readRaw,
  today,
} from './utils';

const BRAIN_TYPE_DIRS: Record<string, string> = {
  decision: 'decisions',
  pattern: 'patterns',
  mistake: 'mistakes',
  question: 'questions',
  learning: 'learnings',
};
export {BRAIN_TYPE_DIRS};

export async function shouldAutoIndex(
  vaultPath: string,
  client: ObsidianClient,
): Promise<boolean> {
  const patterns = await loadSkillIgnore(client);
  if (matchesSkillIgnore(vaultPath, patterns)) return false;
  const parts = vaultPath.split('/').filter(Boolean);
  return parts.length >= 2;
}

export function parentIndexPath(vaultPath: string): string {
  const parts = vaultPath.split('/').filter(Boolean);
  return parts.slice(0, -1).join('/') + '/index.md';
}

export async function indexAdd(
  client: ObsidianClient,
  vaultPath: string,
): Promise<void> {
  if (!(await shouldAutoIndex(vaultPath, client))) return;
  const indexPath = parentIndexPath(vaultPath);
  const stem = path.basename(vaultPath, '.md');
  const title =
    stem
      .replace(/^\d{4}-\d{2}-\d{2}-?/, '')
      .replace(/-/g, ' ')
      .replace(/\b\w/g, c => c.toUpperCase()) || stem;
  const linkEntry = `\n- [[${vaultPath.replace('.md', '')}|${title}]]`;

  try {
    const content = await readRaw(client, indexPath);
    if (content !== null && content.includes(vaultPath.replace('.md', ''))) return;
  } catch {
    // Create the index
    const folderName = path
      .dirname(indexPath)
      .split('/')
      .pop()!
      .replace(/-/g, ' ')
      .replace(/\b\w/g, c => c.toUpperCase());
    await client.request('PUT', `/vault/${indexPath}`, {
      body: `# ${folderName}\n`,
      contentType: 'text/markdown',
    });
  }
  if ((await readRaw(client, indexPath)) === null) {
    const folderName = path
      .dirname(indexPath)
      .split('/')
      .pop()!
      .replace(/-/g, ' ')
      .replace(/\b\w/g, c => c.toUpperCase());
    await client.request('PUT', `/vault/${indexPath}`, {
      body: `# ${folderName}\n`,
      contentType: 'text/markdown',
    });
  }
  await client.request('POST', `/vault/${indexPath}`, {
    body: linkEntry,
    contentType: 'text/markdown',
  });
}

export async function indexRemove(
  client: ObsidianClient,
  vaultPath: string,
): Promise<void> {
  if (!(await shouldAutoIndex(vaultPath, client))) return;
  const indexPath = parentIndexPath(vaultPath);
  const raw = await readRaw(client, indexPath);
  if (!raw) return;
  const stem = vaultPath.replace('.md', '');
  const newLines = raw.split('\n').filter(l => !l.includes(stem));
  if (newLines.length !== raw.split('\n').length) {
    await client.request('PUT', `/vault/${indexPath}`, {
      body: newLines.join('\n'),
      contentType: 'text/markdown',
    });
  }
}

export async function indexUpdateEntry(
  client: ObsidianClient,
  oldPath: string,
  newPath: string,
): Promise<void> {
  if (!(await shouldAutoIndex(oldPath, client))) return;
  const indexPath = parentIndexPath(oldPath);
  const content = await readRaw(client, indexPath);
  if (!content) return;
  const oldStem = oldPath.replace('.md', '');
  const newStem = newPath.replace('.md', '');
  const updated = content.replace(new RegExp(oldStem.replace(/[/\\]/g, c => `\\${c}`), 'g'), newStem);
  if (updated !== content) {
    await client.request('PUT', `/vault/${indexPath}`, {
      body: updated,
      contentType: 'text/markdown',
    });
  }
}

export async function buildVaultIndexContent(client: ObsidianClient): Promise<string> {
  const ignorePatterns = await loadSkillIgnore(client);
  const skipSpheres = new Set([
    'pocket',
    'pebble',
    '_meta',
    ...ignorePatterns
      .filter(p => !p.replace(/\/$/, '').includes('/'))
      .map(p => p.replace(/\/$/, '')),
  ]);
  const typeDirs = new Set(Object.values(BRAIN_TYPE_DIRS));

  const root = (await client.request('GET', '/vault/')) as {files?: string[]};
  const spheres = (root.files ?? [])
    .filter(item => item.endsWith('/') && !skipSpheres.has(item.replace(/\/$/, '')))
    .map(item => item.replace(/\/$/, ''))
    .sort();

  const lines: string[] = [`---\nupdated: ${today()}\n---\n`, '# Vault Map\n'];

  for (const sphere of spheres) {
    const sphereRes = (await client.request('GET', `/vault/${sphere}/`)) as {
      files?: string[];
    };
    const sphereItems = sphereRes.files ?? [];
    const sphereFiles = new Set(
      sphereItems.filter(f => !f.endsWith('/')).map(f => `${sphere}/${f}`),
    );
    const sphereSubdirs = sphereItems
      .filter(f => f.endsWith('/') && !f.startsWith('_'))
      .map(f => f.replace(/\/$/, ''));

    lines.push(`## ${sphere.charAt(0).toUpperCase() + sphere.slice(1)}`);
    if (sphereFiles.has(`${sphere}/index.md`)) {
      lines.push(`- [[${sphere}/index|Overview]]`);
    }
    for (const td of [...typeDirs].sort()) {
      if (sphereFiles.has(`${sphere}/${td}.md`)) {
        lines.push(`- [[${sphere}/${td}|${td.charAt(0).toUpperCase() + td.slice(1)}]]`);
      }
    }
    for (const sub of sphereSubdirs.sort()) {
      try {
        const subRes = (await client.request('GET', `/vault/${sphere}/${sub}/`)) as {
          files?: string[];
        };
        const subFiles = new Set(
          (subRes.files ?? [])
            .filter(f => !f.endsWith('/'))
            .map(f => `${sphere}/${sub}/${f}`),
        );
        const hasTyped = [...typeDirs].some(td => subFiles.has(`${sphere}/${sub}/${td}.md`));
        const hasIndex = subFiles.has(`${sphere}/${sub}/index.md`);
        if (hasTyped || hasIndex) {
          const label = sub.replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
          const entry = hasIndex ? `[[${sphere}/${sub}/index|${label}]]` : label;
          lines.push(`- ${entry}`);
          for (const td of [...typeDirs].sort()) {
            if (subFiles.has(`${sphere}/${sub}/${td}.md`)) {
              lines.push(
                `  - [[${sphere}/${sub}/${td}|${td.charAt(0).toUpperCase() + td.slice(1)}]]`,
              );
            }
          }
        }
      } catch {
        // ignore inaccessible subdirs
      }
    }
    lines.push('');
  }

  try {
    const sessRes = (await client.request('GET', '/vault/_meta/sessions/')) as {
      files?: string[];
    };
    const n = (sessRes.files ?? []).filter(f => f.endsWith('.md')).length;
    if (n) {
      lines.push('## Sessions');
      lines.push(`- ${n} session file(s) in \`_meta/sessions/\``);
      lines.push('');
    }
  } catch {
    // ignore
  }

  return lines.join('\n');
}

export async function rebuildVaultIndex(client: ObsidianClient): Promise<void> {
  try {
    const content = await buildVaultIndexContent(client);
    await client.request('PUT', '/vault/_meta/index.md', {
      body: content,
      contentType: 'text/markdown',
    });
  } catch {
    // never let index rebuild failure break the primary operation
  }
}

export async function cmdIndexUpdate(
  client: ObsidianClient,
  args: {dry_run?: boolean},
): Promise<void> {
  if (args.dry_run) {
    console.log(await buildVaultIndexContent(client));
    return;
  }
  await rebuildVaultIndex(client);
  console.log('Updated _meta/index.md');
}
