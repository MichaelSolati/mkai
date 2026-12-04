import {describe, expect, it} from 'vitest';

import {add, readText} from '../src/index.js';

describe('index', () => {
  it('adds', () => expect(add(1, 2)).toBe(3));
  it('reads', () => {
    const text = readText(new URL(import.meta.url).pathname);
    expect(text).toContain('describe');
  });
});
