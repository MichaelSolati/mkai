export interface MTResult {
  ok: boolean;
  command: string;
  data: unknown;
  warnings: string[];
  errors: MTError[];
}

export interface MTError {
  code: string;
  message: string;
  [key: string]: unknown;
}

export function ok(command: string, data: unknown, warnings: string[] = []): MTResult {
  return {ok: true, command, data, warnings, errors: []};
}

export function err(command: string, code: string, message: string, extra?: Record<string, unknown>): MTResult {
  return {ok: false, command, data: null, warnings: [], errors: [{code, message, ...extra}]};
}

export function emit(result: MTResult): void {
  console.log(JSON.stringify(result, null, 2));
}

export const VALID_STATUSES = new Set([
  'pre-match', 'opener-sent', 'waiting-on-reply', 'my-turn',
  'scheduling', 'active-dating', 'paused', 'archived', 'ghosted',
]);

export const BASE = process.env.MATCH_TRACKER_BASE ?? 'dating';
export const CALENDAR_DIR = `${BASE}/_calendar`;
export const META_DIR = `${BASE}/_meta`;
export const MY_PROFILE = `${META_DIR}/my-profile.md`;
export const VOICE_SAMPLES = `${META_DIR}/voice-samples.md`;
export const ANECDOTES = `${META_DIR}/anecdotes.md`;
