// Public API — what other packages get when they import @mkai/obsidian
export {
  ObsidianClient,
  loadConfig,
  getApiUrl,
  getApiKey,
  getIdentityPath,
  CLIError,
  ConnectionError,
  DEFAULT_HOST,
  DEFAULT_PORT,
  DEFAULT_IDENTITY_PATH,
  VALID_TYPES,
  VALID_STATUSES,
  VALID_OUTCOMES,
  VALID_PRIORITIES,
  type Config,
  type RequestOptions,
} from './client';

export {
  normalizePath,
  slugify,
  today,
  parseFrontmatter,
  stripFrontmatter,
  printNote,
  resolveContent,
  fileExists,
  readRaw,
  listAllNotes,
  loadSkillIgnore,
  matchesSkillIgnore,
  type PathKind,
} from './utils';

export {
  shouldAutoIndex,
  parentIndexPath,
  indexAdd,
  indexRemove,
  indexUpdateEntry,
  rebuildVaultIndex,
  buildVaultIndexContent,
  BRAIN_TYPE_DIRS,
} from './index-manager';

export {frontmatterAppendLink, rewriteBacklinks} from './links';

export {findRelated} from './search';

export {
  VaultClient,
  type Note,
  type SearchResult,
  type VaultStatus,
  type LinkHealthReport,
  type SetupStatus,
} from './vault';

export {
  readNote,
  writeNote,
  appendNote,
  patchFrontmatter,
  patchSection,
  deleteNote,
  listFolder,
  type Note,
} from './files';
