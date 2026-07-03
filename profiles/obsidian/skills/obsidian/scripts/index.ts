#!/usr/bin/env node
import {Command} from 'commander';
import {
  CLIError,
  ConnectionError,
  getApiKey,
  getApiUrl,
  getIdentityPath,
  loadConfig,
} from './client';
import {VaultClient} from './vault';
import {cmdRead, cmdWrite, cmdAppend, cmdPatch, cmdDelete, cmdRename, cmdMove, cmdList, cmdInit, cmdMeta} from './files';
import {cmdFolderCreate, cmdFolderDelete, cmdFolderRename, cmdFolderMove} from './folders';
import {cmdIndexUpdate} from './index-manager';
import {cmdBacklinks, cmdAddLink, cmdRefreshLinks} from './links';
import {cmdToc, cmdInject, cmdSectionDelete, cmdSectionRename, cmdSectionMove} from './sections';
import {cmdSearch, cmdContext, cmdRelate, cmdDql, cmdJsonlogic, cmdTags} from './search';
import {cmdBrain, cmdWhoami} from './brain';
import {cmdVaultStatus, cmdLinkHealth, cmdSetup} from './health';
import {cmdRecentSessions, cmdActive, cmdPeriodic, cmdCommands, cmdOpen} from './session';
import {findRelated} from './search';

const program = new Command();
program
  .name('obsidian')
  .description('Query and manage an Obsidian vault via the Local REST API plugin.')
  .option('--key <key>', 'Override the API key from config')
  .option('--url <url>', 'Override the base URL from config');

function makeClient(program: Command): VaultClient | null {
  const cfg = loadConfig();
  const opts = program.opts<{key?: string; url?: string}>();
  const key = opts.key ?? getApiKey(cfg);
  const url = opts.url ?? getApiUrl(cfg);
  return key ? new VaultClient(url, key, getIdentityPath(cfg)) : null;
}

// ─── Search ───────────────────────────────────────────────────────────────────

program
  .command('search <query...>')
  .description('Search all notes with a plain-text or multi-keyword query.')
  .option('--context-length <n>', 'Characters of surrounding context to include per result', '100')
  .option('--in <folder>', 'Restrict results to notes inside this folder')
  .action(async (query: string[], opts) => {
    await cmdSearch(makeClient(program)!, {query, context_length: Number(opts.contextLength), folder: opts.in});
  });

program
  .command('context <query...>')
  .description('Search and return the full content of the top matching notes, plus related notes.')
  .option('--top <n>', 'Number of notes to return', '3')
  .action(async (query: string[], opts) => {
    await cmdContext(makeClient(program)!, {query, top: Number(opts.top)});
  });

program
  .command('relate <path>')
  .description('Find notes related to the given note by tags and title similarity.')
  .option('--top <n>', 'Number of related notes to return', '10')
  .action(async (vaultPath: string, opts) => {
    await cmdRelate(makeClient(program)!, {path: vaultPath, top: Number(opts.top)});
  });

program
  .command('tags')
  .description('List all tags used across the vault.')
  .action(async () => {
    await cmdTags(makeClient(program)!);
  });

program
  .command('dql <query...>')
  .description('Run a Dataview DQL query (requires the Dataview plugin).')
  .action(async (query: string[]) => {
    await cmdDql(makeClient(program)!, {query});
  });

program
  .command('jsonlogic <expression>')
  .description('Run a JSONLogic search expression against the vault.')
  .action(async (expression: string) => {
    await cmdJsonlogic(makeClient(program)!, {expression});
  });

// ─── Notes ────────────────────────────────────────────────────────────────────

program
  .command('read <path>')
  .description('Read a note. Returns frontmatter, tags, and content as JSON by default.')
  .option('--heading <heading>', 'Return only the content under this heading')
  .option('--frontmatter <key>', 'Return only the value of this frontmatter field')
  .option('--map', 'Return the document structure map instead of content')
  .action(async (vaultPath: string, opts) => {
    await cmdRead(makeClient(program)!, {
      path: vaultPath,
      heading: opts.heading,
      frontmatter: opts.frontmatter,
      map: opts.map,
    });
  });

program
  .command('write <path>')
  .description('Write or overwrite a note. Creates the file if it does not exist and updates the vault index.')
  .option('--content <text>', 'Note content as a string')
  .option('--file <path>', 'Read note content from this file')
  .action(async (vaultPath: string, opts) => {
    await cmdWrite(makeClient(program)!, {path: vaultPath, content: opts.content, file: opts.file});
  });

program
  .command('append <path>')
  .description('Append content to the end of a note. Creates the file if it does not exist.')
  .option('--content <text>', 'Content to append')
  .option('--file <path>', 'Read content to append from this file')
  .action(async (vaultPath: string, opts) => {
    await cmdAppend(makeClient(program)!, {path: vaultPath, content: opts.content, file: opts.file});
  });

program
  .command('patch <path>')
  .description('Patch a specific target inside a note — a heading section or a frontmatter field.')
  .option('--content <text>', 'Content to patch in')
  .option('--file <path>', 'Read patch content from this file')
  .requiredOption('--target-type <type>', 'Target kind: heading | frontmatter | block')
  .requiredOption('--target <name>', 'Name of the heading, frontmatter key, or block ID to target')
  .option('--operation <op>', 'Operation to perform: append | prepend | replace', 'replace')
  .option('--create-if-missing', 'Create the target heading/field if it does not already exist')
  .action(async (vaultPath: string, opts) => {
    await cmdPatch(makeClient(program)!, {
      path: vaultPath,
      content: opts.content,
      file: opts.file,
      target_type: opts.targetType as 'heading' | 'block' | 'frontmatter',
      target: opts.target,
      operation: opts.operation,
      create_if_missing: opts.createIfMissing,
    });
  });

program
  .command('delete <path>')
  .description('Delete a note. Warns if other notes have wikilinks pointing to it.')
  .action(async (vaultPath: string) => {
    await cmdDelete(makeClient(program)!, {path: vaultPath});
  });

program
  .command('rename <path>')
  .description('Rename a note within its current folder. Updates backlinks across the vault.')
  .requiredOption('--to <name>', 'New filename (without folder path)')
  .action(async (vaultPath: string, opts) => {
    await cmdRename(makeClient(program)!, {path: vaultPath, to: opts.to});
  });

program
  .command('move <path>')
  .description('Move a note to a different folder. Updates backlinks across the vault.')
  .requiredOption('--to <folder>', 'Destination folder path')
  .action(async (vaultPath: string, opts) => {
    await cmdMove(makeClient(program)!, {path: vaultPath, to: opts.to});
  });

program
  .command('list [folder]')
  .description('List notes and subfolders. Defaults to the vault root if no folder is given.')
  .action(async (folder?: string) => {
    await cmdList(makeClient(program)!, {folder});
  });

program
  .command('init <path>')
  .description('Create a new note with standard frontmatter. Skips if the file already exists.')
  .option('--type <type>', 'Note type tag (note, meeting, decision, rfc…)', 'note')
  .option('--title <title>', 'Note title — defaults to the filename slug humanised')
  .option('--status <status>', 'Initial status: draft | active | review | archived', 'draft')
  .option('--content <text>', 'Initial body content')
  .option('--file <path>', 'Read initial body content from this file')
  .action(async (vaultPath: string, opts) => {
    await cmdInit(makeClient(program)!, {
      path: vaultPath,
      type: opts.type,
      title: opts.title,
      status: opts.status,
      content: opts.content,
      file: opts.file,
    });
  });

program
  .command('meta <path>')
  .description('Get or set frontmatter fields on a note.')
  .option('--set <kv...>', 'One or more key=value pairs to set (e.g. --set status=active updated=2026-07-02)')
  .option('--show', 'Print all frontmatter fields even when --set is also used')
  .action(async (vaultPath: string, opts) => {
    await cmdMeta(makeClient(program)!, {path: vaultPath, set: opts.set, show: opts.show});
  });

// ─── Sections ─────────────────────────────────────────────────────────────────

program
  .command('toc <path>')
  .description('Print the heading outline of a note with line numbers and nesting depth.')
  .action(async (vaultPath: string) => {
    await cmdToc(makeClient(program)!, {path: vaultPath});
  });

program
  .command('inject <path>')
  .description('Insert a block of content immediately before or after a named heading.')
  .option('--content <text>', 'Content to inject')
  .option('--file <path>', 'Read content to inject from this file')
  .requiredOption('--position <pos>', 'Where to insert: before | after')
  .requiredOption('--heading <heading>', 'The heading to insert relative to')
  .action(async (vaultPath: string, opts) => {
    await cmdInject(
      makeClient(program)!,
      {path: vaultPath, content: opts.content, file: opts.file, position: opts.position, heading: opts.heading},
    );
  });

program
  .command('section-delete <path>')
  .description('Delete a heading and all content under it from a note.')
  .requiredOption('--heading <heading>', 'Heading text to delete (without the # prefix)')
  .action(async (vaultPath: string, opts) => {
    await cmdSectionDelete(makeClient(program)!, {path: vaultPath, heading: opts.heading});
  });

program
  .command('section-rename <path>')
  .description('Rename a heading in a note without affecting its content.')
  .requiredOption('--from <heading>', 'Current heading text')
  .requiredOption('--to <heading>', 'New heading text')
  .action(async (vaultPath: string, opts) => {
    await cmdSectionRename(makeClient(program)!, {path: vaultPath, from_heading: opts.from, to_heading: opts.to});
  });

program
  .command('section-move <path>')
  .description('Reorder a heading section within a note by placing it after another heading.')
  .requiredOption('--heading <heading>', 'Heading to move')
  .requiredOption('--after <heading>', 'Place it after this heading')
  .action(async (vaultPath: string, opts) => {
    await cmdSectionMove(makeClient(program)!, {path: vaultPath, heading: opts.heading, after_heading: opts.after});
  });

// ─── Folders ──────────────────────────────────────────────────────────────────

program
  .command('folder-create <path>')
  .description('Create a folder with a stub index.md and register it in the vault index.')
  .action(async (vaultPath: string) => {
    await cmdFolderCreate(makeClient(program)!, {path: vaultPath});
  });

program
  .command('folder-delete <path>')
  .description('Delete a folder. Requires --force if the folder contains any files.')
  .option('--force', 'Delete recursively even if the folder is not empty')
  .action(async (vaultPath: string, opts) => {
    await cmdFolderDelete(makeClient(program)!, {path: vaultPath, force: opts.force});
  });

program
  .command('folder-rename <path>')
  .description('Rename a folder in place. Updates backlinks in all notes across the vault.')
  .requiredOption('--to <name>', 'New folder name (not a full path — renames in place)')
  .action(async (vaultPath: string, opts) => {
    await cmdFolderRename(makeClient(program)!, {path: vaultPath, to: opts.to});
  });

program
  .command('folder-move <path>')
  .description('Move a folder under a different parent. Updates backlinks across the vault.')
  .requiredOption('--to <parent>', 'Destination parent folder path')
  .action(async (vaultPath: string, opts) => {
    await cmdFolderMove(makeClient(program)!, {path: vaultPath, to: opts.to});
  });

// ─── Links ────────────────────────────────────────────────────────────────────

program
  .command('backlinks <path>')
  .description('List all notes that contain a wikilink pointing to this note.')
  .action(async (vaultPath: string) => {
    await cmdBacklinks(makeClient(program)!, {path: vaultPath});
  });

program
  .command('add-link <path>')
  .description('Add a wikilink to the related: frontmatter field of a note.')
  .requiredOption('--to <target>', 'Vault path of the note to link to')
  .option('--bidirectional', 'Also add the reverse link in the target note')
  .action(async (vaultPath: string, opts) => {
    await cmdAddLink(makeClient(program)!, {path: vaultPath, target: opts.to, bidirectional: opts.bidirectional});
  });

program
  .command('refresh-links <path>')
  .description('Rewrite the related: field with the top semantically related notes found by search.')
  .option('--top <n>', 'Number of related notes to link', '5')
  .option('--bidirectional', 'Also add backlinks in every linked note')
  .option('--dry-run', 'Print what would be written without making any changes')
  .action(async (vaultPath: string, opts) => {
    await cmdRefreshLinks(
      makeClient(program)!,
      {path: vaultPath, top: Number(opts.top), bidirectional: opts.bidirectional, dry_run: opts.dryRun},
      (client, p, o) => findRelated(client, p, o),
    );
  });

// ─── Brain ────────────────────────────────────────────────────────────────────

program
  .command('brain <type>')
  .description('Save a structured brain note (decision, meeting, note, rfc…) scoped to a repo, branch, or global.')
  .option('--content <text>', 'Body content of the brain note')
  .option('--file <path>', 'Read body content from this file')
  .requiredOption('--scope <scope>', 'Scope: global | <repo> | <repo>/<branch>')
  .option('--title <title>', 'Note title — used for search indexing and the file heading')
  .option('--tags <tags>', 'Comma-separated list of tags to add to the note frontmatter')
  .action(async (type: string, opts) => {
    await cmdBrain(makeClient(program)!, {
      type,
      content: opts.content,
      file: opts.file,
      scope: opts.scope,
      tags: opts.tags,
      title: opts.title,
    });
  });

program
  .command('whoami')
  .description('Read the identity note (identity/me.md by default) and print its frontmatter.')
  .action(async () => {
    const cfg = loadConfig();
    const key = getApiKey(cfg);
    const url = getApiUrl(cfg);
    const client = key ? new VaultClient(url, key, getIdentityPath(cfg)) : null;
    if (!client) { console.log('Run setup first.'); return; }
    await cmdWhoami(client, {}, cfg);
  });

// ─── Vault ────────────────────────────────────────────────────────────────────

program
  .command('vault-status')
  .description('Print a summary of vault size and note counts broken down by top-level folder.')
  .action(async () => {
    await cmdVaultStatus(makeClient(program)!, {});
  });

program
  .command('link-health')
  .description('Crawl the vault for orphaned notes (no backlinks) and unresolved wikilinks.')
  .option('--top <n>', 'Maximum number of results to show per category', '10')
  .action(async (opts) => {
    await cmdLinkHealth(makeClient(program)!, {top: Number(opts.top)});
  });

program
  .command('setup')
  .description('Check the config file, API connectivity, and identity note. Creates config if missing.')
  .action(async () => {
    const cfg = loadConfig();
    const key = getApiKey(cfg);
    const url = getApiUrl(cfg);
    const client = key ? new VaultClient(url, key, getIdentityPath(cfg)) : null;
    await cmdSetup(client, {}, cfg);
  });

program
  .command('index-update')
  .description('Rebuild the vault index at _meta/index.md from current vault contents.')
  .option('--dry-run', 'Print what the index would look like without writing it')
  .action(async (opts) => {
    await cmdIndexUpdate(makeClient(program)!, {dry_run: opts.dryRun});
  });

// ─── Session ──────────────────────────────────────────────────────────────────

program
  .command('active')
  .description('Print the note currently open and focused in Obsidian.')
  .action(async () => {
    await cmdActive(makeClient(program)!);
  });

program
  .command('recent-sessions')
  .description('Print the most recent session notes from _meta/sessions/.')
  .option('--top <n>', 'Number of session notes to show', '3')
  .action(async (opts) => {
    await cmdRecentSessions(makeClient(program)!, {top: Number(opts.top)});
  });

program
  .command('periodic <period>')
  .description('Read the current periodic note for the given period (daily, weekly, monthly, quarterly, yearly).')
  .option('--date <YYYY-MM-DD>', 'Read the periodic note for a specific date instead of today')
  .action(async (period: string, opts) => {
    let year: number | undefined, month: number | undefined, day: number | undefined;
    if (opts.date) {
      const parts = opts.date.split('-').map(Number);
      [year, month, day] = parts;
    }
    await cmdPeriodic(makeClient(program)!, {period, year, month, day});
  });

program
  .command('commands')
  .description('List all available Obsidian commands, or execute one by ID.')
  .option('--exec <id>', 'Execute the command with this ID instead of listing')
  .action(async (opts) => {
    await cmdCommands(makeClient(program)!, {exec_id: opts.exec});
  });

program
  .command('open <path>')
  .description('Open a note in the Obsidian app UI.')
  .option('--new-leaf', 'Open in a new pane instead of the current one')
  .action(async (vaultPath: string, opts) => {
    await cmdOpen(makeClient(program)!, {path: vaultPath, new_leaf: opts.newLeaf});
  });

// ─── Main ─────────────────────────────────────────────────────────────────────

async function main() {
  if (process.argv.length <= 2 && process.stdout.isTTY) {
    const {default: App} = await import('./tui/App.js');
    const {render} = await import('ink');
    const React = await import('react');
    render(React.default.createElement(App));
    return;
  }

  try {
    await program.parseAsync(process.argv);
  } catch (e) {
    if (e instanceof ConnectionError) process.exit(3);
    if (e instanceof CLIError) { console.error(e.message); process.exit(1); }
    console.error(`Error: ${e}`);
    process.exit(1);
  }
}

main();
