import {defineConfig} from 'tsup';

export default defineConfig({
  entry: {
    'scripts/index': 'scripts/index.ts',
    'scripts/api': 'scripts/api.ts',
  },
  format: ['esm'],
  target: 'node22',
  outDir: 'dist',
  clean: true,
  sourcemap: false,
  jsx: 'react-jsx',
});
