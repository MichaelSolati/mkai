import {Config} from './client';
import {VaultClient} from './vault';

export async function cmdVaultStatus(client: VaultClient, args: {stale_days?: number}): Promise<void> {
  const {noteCount, folderCounts} = await client.vault.status();
  console.log(`Notes: ${noteCount}`);
  for (const [folder, count] of Object.entries(folderCounts).sort((a, b) => b[1] - a[1])) {
    console.log(`  ${folder}/: ${count}`);
  }
}

export async function cmdLinkHealth(client: VaultClient, args: {top?: number}): Promise<void> {
  const {totalNotes, orphans, unresolved} = await client.vault.linkHealth();
  const top = args.top ?? 10;
  console.log(`Crawling ${totalNotes} notes for link health...`);
  console.log(`\nOrphans (${orphans.length}):`);
  for (const o of orphans.slice(0, top)) console.log(`  - ${o}`);
  console.log(`\nUnresolved Links (${unresolved.length}):`);
  for (const {file, link} of unresolved.slice(0, top)) console.log(`  - ${file} -> [[${link}]]`);
}

export async function cmdSetup(
  client: VaultClient | null,
  _args: Record<string, unknown>,
  cfg: Config,
): Promise<void> {
  if (!client) {
    console.log('[!!] No client available — check config.');
    return;
  }
  const {configExists, apiKeySet, reachable, identityPath, identityExists} = await client.vault.setup(cfg);
  console.log(configExists ? '[OK] Config found' : '[!!] Config missing — created template');
  console.log(apiKeySet ? '[OK] API key set' : '[!!] api_key missing in config');
  console.log(reachable ? `[OK] Reachable` : `[!!] Obsidian unreachable`);
  console.log(identityExists ? `[OK] Identity at ${identityPath}` : `[!!] Identity missing at ${identityPath}. Run: obsidian init "${identityPath}"`);
}
