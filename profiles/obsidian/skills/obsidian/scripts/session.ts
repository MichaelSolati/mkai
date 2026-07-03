import {VaultClient} from './vault';
import {printNote} from './utils';

export async function cmdRecentSessions(client: VaultClient, args: {top?: number}): Promise<void> {
  const notes = await client.session.recent(args.top ?? 3);
  if (!notes.length) { console.log('No session files found in _meta/sessions/.'); return; }
  for (const note of notes) {
    console.log(`\n${'='.repeat(60)}\n# ${note.path}\n${'='.repeat(60)}`);
    printNote(note);
  }
}

export async function cmdActive(client: VaultClient): Promise<void> {
  printNote(await client.session.active());
}

export async function cmdPeriodic(
  client: VaultClient,
  args: {period: string; year?: number; month?: number; day?: number},
): Promise<void> {
  printNote(await client.session.periodic(args.period, {year: args.year, month: args.month, day: args.day}));
}

export async function cmdCommands(client: VaultClient, args: {exec_id?: string}): Promise<void> {
  const result = await client.session.commands(args.exec_id);
  if (!args.exec_id) console.log(result);
}

export async function cmdOpen(client: VaultClient, args: {path: string; new_leaf?: boolean}): Promise<void> {
  await client.session.open(args.path, args.new_leaf);
}
