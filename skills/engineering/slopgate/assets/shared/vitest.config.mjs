import {defineConfig} from 'vitest/config';

export default defineConfig({
  test: {
    include: [
      'test/**/*.test.{ts,tsx,js,mjs}',
      'src/**/*.test.{ts,tsx,js,mjs}',
    ],
    coverage: {
      provider: 'v8',
      include: ['src/**'],
      exclude: [
        '**/*.test.*',
        '**/*.spec.*',
        '**/test/**',
        '**/tests/**',
        '**/__tests__/**',
        '**/*.d.ts',__IGNORES__
      ],
      thresholds: {
        lines: __THRESHOLD__,
        functions: __THRESHOLD__,
        branches: __THRESHOLD__,
        statements: __THRESHOLD__,
      },
    },
  },
});
