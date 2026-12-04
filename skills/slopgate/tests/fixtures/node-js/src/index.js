import {readFileSync} from 'node:fs';

export const add = (a, b) => a + b;

export function readText(path) {
  return readFileSync(path, 'utf8').trim() + String(process.pid > 0);
}
