import {normalizePath, printNote, resolveContent} from './utils';
import {VaultClient} from './vault';

export async function cmdRead(
  client: VaultClient,
  args: {path: string; heading?: string; frontmatter?: string; map?: boolean},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  if (args.map) {
    const res = await client.request('GET', `/vault/${vaultPath}`, {accept: 'application/vnd.olrapi.document-map+json'});
    console.log(JSON.stringify(res, null, 2));
  } else if (args.heading || args.frontmatter) {
    const headers: Record<string, string> = args.heading
      ? {'Target-Type': 'heading', Target: args.heading}
      : {'Target-Type': 'frontmatter', Target: args.frontmatter!};
    printNote(await client.request('GET', `/vault/${vaultPath}`, {accept: 'application/vnd.olrapi.note+json', headers}));
  } else {
    printNote(await client.notes.read(vaultPath));
  }
}

export async function cmdWrite(
  client: VaultClient,
  args: {path: string; content?: string; file?: string},
): Promise<void> {
  await client.notes.write(normalizePath(args.path, 'note'), resolveContent(args));
}

export async function cmdAppend(
  client: VaultClient,
  args: {path: string; content?: string; file?: string},
): Promise<void> {
  await client.notes.append(normalizePath(args.path, 'note'), resolveContent(args));
}

export async function cmdPatch(
  client: VaultClient,
  args: {
    path: string; content?: string; file?: string;
    target_type: 'heading' | 'block' | 'frontmatter';
    target: string; operation?: string; create_if_missing?: boolean;
  },
): Promise<void> {
  await client.notes.patch(
    normalizePath(args.path, 'note', false),
    resolveContent(args),
    args.target_type,
    args.target,
    args.operation,
    args.create_if_missing,
  );
}

export async function cmdDelete(client: VaultClient, args: {path: string}): Promise<void> {
  const vaultPath = normalizePath(args.path.trim().replace(/\/$/, ''), 'note', false);
  const {broken} = await client.notes.delete(vaultPath);
  console.log(`Deleted: ${vaultPath}`);
  if (broken.length) {
    console.log(`Warning — ${broken.length} note(s) now have broken links:`);
    for (const b of broken) console.log(`  - ${b}`);
  }
}

export async function cmdRename(client: VaultClient, args: {path: string; to: string}): Promise<void> {
  const {oldPath, newPath, backlinks} = await client.notes.rename(args.path, args.to);
  console.log(`Renamed: ${oldPath} → ${newPath}`);
  if (backlinks) console.log(`Updated ${backlinks} backlink(s)`);
}

export async function cmdMove(client: VaultClient, args: {path: string; to: string}): Promise<void> {
  const {oldPath, newPath, backlinks} = await client.notes.move(args.path, args.to);
  console.log(`Moved: ${oldPath} → ${newPath}`);
  if (backlinks) console.log(`Updated ${backlinks} backlink(s)`);
}

export async function cmdList(client: VaultClient, args: {folder?: string}): Promise<void> {
  console.log(JSON.stringify({files: await client.notes.list(args.folder)}));
}

export async function cmdInit(
  client: VaultClient,
  args: {path: string; type?: string; title?: string; status?: string; content?: string; file?: string},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note');
  let body: string | undefined;
  try { body = (args.content || args.file) ? resolveContent(args) : undefined; } catch { body = undefined; }
  await client.notes.init(vaultPath, {type: args.type, title: args.title, status: args.status, body});
  console.log(`Initialized ${vaultPath}`);
}

export async function cmdMeta(
  client: VaultClient,
  args: {path: string; set?: string[]; show?: boolean},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const kvPairs = args.set
    ? Object.fromEntries(args.set.map(kv => { const eq = kv.indexOf('='); return [kv.slice(0, eq), kv.slice(eq + 1)]; }))
    : undefined;
  const fm = await client.notes.meta(vaultPath, kvPairs);
  if (kvPairs) {
    for (const k of Object.keys(kvPairs)) console.log(`Set ${k}=${kvPairs[k]}`);
  }
  if (args.show || !args.set) {
    for (const [k, v] of Object.entries(fm)) console.log(`  ${k}: ${v}`);
  }
}
