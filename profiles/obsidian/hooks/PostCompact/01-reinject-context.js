#!/usr/bin/env node
/**
 * 01-reinject-context.js — mkai Hook: Restore vault context after compaction
 *
 * Hook-injected context does not survive context compaction — only project
 * configuration files do. This hook re-reads identity + last 3 session files
 * so the agent stays oriented after a compaction event.
 *
 * Exit code 3 = Obsidian is offline; emits a single brief note.
 */

import fs from 'node:fs';
import {spawnSync} from 'node:child_process';
import os from 'node:os';
import path from 'node:path';

const OFFLINE_NOTE = '[Obsidian offline — start Obsidian to enable vault context]';

function obsidian(scriptPath, args) {
  const r = spawnSync('node', [scriptPath, ...args], {encoding: 'utf-8'});
  return {offline: r.status === 3, ok: r.status === 0, output: r.stdout.trim()};
}

function main() {
  try { fs.readFileSync(0, 'utf-8'); } catch { /* stdin may be empty */ }

  try {
    const scriptPath = path.join(
      os.homedir(),
      '.mkai/profiles/obsidian/skills/obsidian/dist/scripts/index.js',
    );

    const identity = obsidian(scriptPath, ['whoami']);
    if (identity.offline) {
      process.stdout.write(
        JSON.stringify({additionalContext: OFFLINE_NOTE, suppressOutput: true}) + '\n',
      );
      return;
    }

    const sessions = obsidian(scriptPath, ['recent-sessions', '--top', '3']);
    if (sessions.offline) {
      process.stdout.write(
        JSON.stringify({additionalContext: OFFLINE_NOTE, suppressOutput: true}) + '\n',
      );
      return;
    }

    const parts = ['=== CONTEXT RESTORED AFTER COMPACTION ==='];
    if (identity.ok && identity.output) parts.push(identity.output);
    if (sessions.ok && sessions.output && !sessions.output.includes('No session files found')) {
      parts.push('', '=== RECENT SESSIONS ===', sessions.output);
    }

    if (parts.length > 1) {
      process.stdout.write(
        JSON.stringify({additionalContext: parts.join('\n'), suppressOutput: true}) + '\n',
      );
    }
  } catch {
    process.exit(0);
  }
}

main();
