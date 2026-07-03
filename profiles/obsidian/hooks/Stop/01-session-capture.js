#!/usr/bin/env node
/**
 * 01-session-capture.js — mkai Hook: Write a per-session stub to the vault at session end.
 *
 * Runs silently — no stdout output, no Claude continuation. Writes a minimal
 * timestamped stub to _meta/sessions/ via the obsidian CLI. If Obsidian is
 * offline (exit 3) or the write fails for any reason, exits cleanly with no noise.
 *
 * The stub captures date, repo, and cwd. Session context is loaded by SessionStart
 * and PostCompact hooks; prior stubs are surfaced as recent-sessions context.
 */

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {spawnSync} from 'node:child_process';

function pad(n) {
  return String(n).padStart(2, '0');
}

function main() {
  // Drain stdin so the parent process doesn't get EPIPE
  let rawPayload = '';
  try { rawPayload = fs.readFileSync(0, 'utf-8'); } catch { /* empty */ }

  // Extract cwd from the hook payload if available
  let cwd = process.cwd();
  try {
    const data = JSON.parse(rawPayload);
    if (data.cwd) cwd = data.cwd;
  } catch { /* ignore */ }

  const scriptPath = path.join(
    os.homedir(),
    '.mkai/profiles/obsidian/skills/obsidian/dist/scripts/index.js',
  );

  const now = new Date();
  const timestamp = [
    now.getFullYear(),
    pad(now.getMonth() + 1),
    pad(now.getDate()),
    '-',
    pad(now.getHours()),
    pad(now.getMinutes()),
    pad(now.getSeconds()),
  ].join('');
  const dateStr = now.toISOString().split('T')[0];
  const repo = path.basename(cwd);

  const sessionPath = `_meta/sessions/${timestamp}.md`;
  const content = [
    '---',
    'type: session',
    `date: ${dateStr}`,
    'spheres: []',
    '---',
    `# Session ${timestamp}`,
    '',
    '## Focus',
    `repo: ${repo}`,
    `cwd: ${cwd}`,
    '',
    '## Changes',
    '',
    '## Open',
    '',
  ].join('\n');

  // Write to a temp file to avoid shell-escaping multi-line content
  const tmpFile = path.join(os.tmpdir(), `mkai-session-${timestamp}.md`);
  try {
    fs.writeFileSync(tmpFile, content, 'utf-8');
    spawnSync('node', [scriptPath, 'write', sessionPath, '--file', tmpFile], {
      encoding: 'utf-8',
      timeout: 10000,
    });
  } finally {
    try { fs.unlinkSync(tmpFile); } catch { /* ignore */ }
  }

  // Exit silently — no stdout means no hook output shown in Claude Code
  process.exit(0);
}

main();
