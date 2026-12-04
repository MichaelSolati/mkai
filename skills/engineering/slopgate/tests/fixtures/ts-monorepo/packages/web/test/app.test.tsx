import {renderToString} from 'react-dom/server';
import {expect, it} from 'vitest';

import {App} from '../src/App';

it('renders', () =>
  expect(renderToString(<App name="Ada" />)).toContain('Hi Ada'));
