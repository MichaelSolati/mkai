const gts = require('gts');
const simpleImportSort = require('eslint-plugin-simple-import-sort');

module.exports = [
__IGNORES__
  ...gts,
  {
    plugins: {'simple-import-sort': simpleImportSort},
    rules: {
      'simple-import-sort/imports': 'error',
      'simple-import-sort/exports': 'error',
    },
  },
];
