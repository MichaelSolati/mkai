import {describe, expect, it} from 'vitest';

import {add, greet} from '../src/index';

describe('index', () => {
  it('adds', () => expect(add(1, 2)).toBe(3));
  it('greets', () => expect(greet('Ada')).toBe('Hello, Ada!'));
});
