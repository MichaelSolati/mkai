import {Config, getIdentityPath} from './client';
import {resolveContent} from './utils';
import {VaultClient} from './vault';

export async function cmdBrain(
  client: VaultClient,
  args: {
    type: string; content?: string; file?: string;
    scope: string; tags?: string; title?: string;
  },
): Promise<void> {
  const tags = args.tags ? args.tags.split(',').map(s => s.trim()) : undefined;
  const {notePath, related} = await client.brain.read({
    type: args.type,
    content: resolveContent(args),
    scope: args.scope,
    tags,
    title: args.title,
  });
  console.log(`Saved: ${notePath}`);
  if (related.length) console.log('Related: ' + related.map(p => `[[${p}]]`).join(', '));
}

export async function cmdWhoami(
  client: VaultClient,
  _args: Record<string, unknown>,
  cfg: Config,
): Promise<void> {
  const idPath = getIdentityPath(cfg);
  try {
    const note = await client.brain.whoami();
    const fm = note.frontmatter ?? {};
    console.log(`Identity: ${idPath}`);
    for (const [k, v] of Object.entries(fm)) console.log(`  ${k}: ${v}`);
  } catch {
    console.log(`Identity note not found at ${idPath}. Run: obsidian init "${idPath}"`);
  }
}
