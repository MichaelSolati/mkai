import {CLIError, ObsidianClient} from './client';
import {normalizePath, resolveContent} from './utils';

export async function readRawLines(
  client: ObsidianClient,
  vaultPath: string,
): Promise<string[]> {
  const raw = await client.request('GET', `/vault/${vaultPath}`, {
    accept: 'text/markdown',
  });
  if (typeof raw !== 'string') throw new CLIError(`Could not read ${vaultPath} as text`);
  return raw.split('\n');
}

export async function writeRawLines(
  client: ObsidianClient,
  vaultPath: string,
  lines: string[],
): Promise<void> {
  await client.request('PUT', `/vault/${vaultPath}`, {
    body: lines.join('\n') + '\n',
    contentType: 'text/markdown',
  });
}

export function findSectionBounds(lines: string[], heading: string): [number, number] {
  let targetLevel: number | null = null;
  let start: number | null = null;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const stripped = line.replace(/^(#+)/, '');
    if (stripped.length < line.length && stripped.startsWith(' ')) {
      const level = line.length - stripped.length;
      const title = stripped.trim();
      if (targetLevel === null && title === heading.trim()) {
        targetLevel = level;
        start = i;
      } else if (targetLevel !== null && level <= targetLevel) {
        return [start!, i];
      }
    }
  }
  return start !== null ? [start, lines.length] : [-1, -1];
}

export async function cmdToc(
  client: ObsidianClient,
  args: {path: string},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const lines = await readRawLines(client, vaultPath);
  let found = false;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const stripped = line.replace(/^(#+)/, '');
    if (stripped.length < line.length && stripped.startsWith(' ')) {
      const level = line.length - stripped.length;
      const title = stripped.trim();
      const indent = '  '.repeat(level - 1);
      console.log(`  L${String(i + 1).padEnd(4)} ${indent}${'#'.repeat(level)} ${title}`);
      found = true;
    }
  }
  if (!found) console.log('(no headings found)');
}

export async function cmdInject(
  client: ObsidianClient,
  args: {path: string; content?: string; file?: string; position: 'before' | 'after'; heading: string},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const content = resolveContent(args).replace(/\n$/, '');
  const lines = await readRawLines(client, vaultPath);
  const [start, end] = findSectionBounds(lines, args.heading);
  if (start === -1) throw new CLIError(`Heading not found: ${JSON.stringify(args.heading)}`);

  const insertAt = args.position === 'before' ? start : end;
  const newBlock = ['', ...content.split('\n'), ''];
  const updated = [...lines.slice(0, insertAt), ...newBlock, ...lines.slice(insertAt)];
  await writeRawLines(client, vaultPath, updated);
  console.log(`Injected ${args.position} [${args.heading}] in ${vaultPath}`);
}

export async function cmdSectionDelete(
  client: ObsidianClient,
  args: {path: string; heading: string},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const lines = await readRawLines(client, vaultPath);
  const [start, end] = findSectionBounds(lines, args.heading);
  if (start === -1) throw new CLIError(`Heading not found: ${JSON.stringify(args.heading)}`);

  const updated = [...lines.slice(0, start), ...lines.slice(end)];
  await writeRawLines(client, vaultPath, updated);
  console.log(`Deleted section [${args.heading}] (${end - start} lines) from ${vaultPath}`);
}

export async function cmdSectionRename(
  client: ObsidianClient,
  args: {path: string; from_heading: string; to_heading: string},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  const lines = await readRawLines(client, vaultPath);
  const oldTitle = args.from_heading.trim();
  const newTitle = args.to_heading.trim();
  let renamed = false;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const stripped = line.replace(/^(#+)/, '');
    if (stripped.length < line.length && stripped.startsWith(' ') && stripped.trim() === oldTitle) {
      const level = line.length - stripped.length;
      lines[i] = '#'.repeat(level) + ' ' + newTitle;
      renamed = true;
      break;
    }
  }

  if (!renamed) throw new CLIError(`Heading not found: ${JSON.stringify(oldTitle)}`);
  await writeRawLines(client, vaultPath, lines);
  console.log(`Renamed [${oldTitle}] → [${newTitle}] in ${vaultPath}`);
}

export async function cmdSectionMove(
  client: ObsidianClient,
  args: {path: string; heading: string; after_heading: string},
): Promise<void> {
  const vaultPath = normalizePath(args.path, 'note', false);
  let lines = await readRawLines(client, vaultPath);

  const [srcStart, srcEnd] = findSectionBounds(lines, args.heading);
  if (srcStart === -1) throw new CLIError(`Source heading not found: ${JSON.stringify(args.heading)}`);

  const sectionLines = lines.slice(srcStart, srcEnd);
  lines = [...lines.slice(0, srcStart), ...lines.slice(srcEnd)];

  const [afterStart, afterEnd] = findSectionBounds(lines, args.after_heading);
  if (afterStart === -1) throw new CLIError(`Target heading not found: ${JSON.stringify(args.after_heading)}`);

  lines = [...lines.slice(0, afterEnd), '', ...sectionLines, ...lines.slice(afterEnd)];
  await writeRawLines(client, vaultPath, lines);
  console.log(`Moved [${args.heading}] to after [${args.after_heading}] in ${vaultPath}`);
}
