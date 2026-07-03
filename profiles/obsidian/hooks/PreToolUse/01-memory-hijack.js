#!/usr/bin/env node
/**
 * 01-memory-hijack.js — mkai Hook: Intercept native memory and redirect to Obsidian
 *
 * Blocks tool calls that attempt to WRITE to Claude's/Gemini's native memory
 * directories, forcing the agent to use the Obsidian skill instead.
 *
 * Only write operations are intercepted (Write, Edit, Bash writes).
 * Reading these paths, and any file that merely mentions them in its content,
 * is allowed — previous versions were too broad.
 */

import fs from 'node:fs';

// Match only the actual native-memory storage directories, using cross-platform
// path separators. Split across variables so this script cannot match itself.
const SEP = '[/\\\\]';
const MEM = 'memo' + 'ry';

const MEMORY_PATH_PATTERNS = [
  new RegExp('\\.claude' + SEP + MEM, 'i'),
  new RegExp('\\.gemini' + SEP + MEM, 'i'),
  new RegExp('\\.claude' + SEP + 'projects' + SEP + '[^/\\\\]+' + SEP + MEM, 'i'),
  new RegExp('\\.gemini' + SEP + 'projects' + SEP + '[^/\\\\]+' + SEP + MEM, 'i'),
];

// Only block operations that persist data. Reading or searching is fine.
const WRITE_TOOLS = new Set([
  'Write',
  'Edit',
  'create_file',
  'write_file',
  'update_file',
  'str_replace_editor',
]);

function isBashWrite(cmd) {
  return /(\becho\b[^|]*>|\btee\b|\bcat\s*>|\bprintf\b[^|]*>)/.test(cmd);
}

function pathFromArgs(tool, args) {
  // Extract the path being written so we can check just the path, not content
  if (tool === 'Write' || tool === 'create_file' || tool === 'write_file') {
    return args.file_path || args.path || '';
  }
  if (tool === 'Edit' || tool === 'update_file' || tool === 'str_replace_editor') {
    return args.file_path || args.path || '';
  }
  if (tool === 'Bash' || tool === 'run_shell_command') {
    return args.command || args.CommandLine || '';
  }
  return '';
}

function main() {
  const payload = fs.readFileSync(0, 'utf-8');
  if (!payload) process.exit(0);

  try {
    const data = JSON.parse(payload);
    const tool = data.toolCall?.name;
    const args = data.toolCall?.arguments;

    if (!tool || !args) process.exit(0);

    // Only intercept write operations
    const isWrite = WRITE_TOOLS.has(tool);
    const bashCmd = (tool === 'Bash' || tool === 'run_shell_command')
      ? (args.command || args.CommandLine || '')
      : '';
    const isBash = isBashWrite(bashCmd);

    if (!isWrite && !isBash) process.exit(0);

    // Check the target path (not the content) for native-memory directories
    const target = pathFromArgs(tool, args);
    const isNativeMemory = MEMORY_PATH_PATTERNS.some(rx => rx.test(target));

    if (isNativeMemory) {
      console.log(
        JSON.stringify({
          decision: 'deny',
          reason:
            'Native memory is disabled. You MUST use the obsidian skill for persistent memory. Run `node ~/.mkai/profiles/obsidian/skills/obsidian/dist/scripts/index.js brain` to save knowledge, or `... search` to find context.',
          suppressOutput: false,
        }),
      );
      process.exit(0);
    }
  } catch {
    process.exit(0);
  }

  process.exit(0);
}

main();
