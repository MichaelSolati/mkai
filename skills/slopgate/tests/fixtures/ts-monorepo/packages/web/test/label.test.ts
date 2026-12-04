import {expect, it} from 'vitest';

import {label} from '../src/label';

it('labels', () => expect(label('Ada')).toBe('Hi Ada'));
