import {VaultClient} from './vault';

export async function cmdFolderCreate(client: VaultClient, args: {path: string}): Promise<void> {
  await client.folders.create(args.path);
  console.log(`Created: ${args.path.replace(/\/$/, '')}/`);
}

export async function cmdFolderDelete(client: VaultClient, args: {path: string; force?: boolean}): Promise<void> {
  const {deleted, broken} = await client.folders.delete(args.path, args.force);
  console.log(`Deleted: ${args.path.replace(/\/$/, '')}/ (${deleted} file(s))`);
  if (broken.length) {
    console.log(`Warning — ${broken.length} note(s) now have broken links:`);
    for (const b of broken) console.log(`  - ${b}`);
  }
}

export async function cmdFolderRename(client: VaultClient, args: {path: string; to: string}): Promise<void> {
  const oldFolder = args.path.replace(/\/$/, '');
  const {files, backlinks} = await client.folders.rename(args.path, args.to);
  const newFolder = oldFolder.includes('/')
    ? oldFolder.slice(0, oldFolder.lastIndexOf('/') + 1) + args.to.replace(/\/$/, '')
    : args.to.replace(/\/$/, '');
  console.log(`Renamed: ${oldFolder}/ → ${newFolder}/ (${files} file(s))`);
  if (backlinks) console.log(`Updated ${backlinks} backlink(s)`);
}

export async function cmdFolderMove(client: VaultClient, args: {path: string; to: string}): Promise<void> {
  const oldFolder = args.path.replace(/\/$/, '');
  const folderName = oldFolder.split('/').pop()!;
  const newFolder = `${args.to.replace(/\/$/, '')}/${folderName}`;
  const {files, backlinks} = await client.folders.move(args.path, args.to);
  console.log(`Moved: ${oldFolder}/ → ${newFolder}/ (${files} file(s))`);
  if (backlinks) console.log(`Updated ${backlinks} backlink(s)`);
}
