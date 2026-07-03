import React, {useState, useEffect} from 'react';
import {Box, Text, useInput, useApp, useStdout} from 'ink';
import {ObsidianClient, loadConfig, getApiKey, getApiUrl} from '../client';

interface Item {
  name: string;
  isFolder: boolean;
  count: number;
}

interface SearchResult {
  filename: string;
  score: number;
}

type Mode = 'browse' | 'search' | 'file';

async function loadItems(client: ObsidianClient, folderPath: string): Promise<Item[]> {
  const apiPath = folderPath ? `/vault/${folderPath}/` : '/vault/';
  const res = (await client.request('GET', apiPath)) as {files?: string[]};
  const entries = res.files ?? [];
  const items: Item[] = [];

  await Promise.all(
    entries
      .filter(e => !e.startsWith('_') && !e.startsWith('.'))
      .map(async entry => {
        if (entry.endsWith('/')) {
          const name = entry.replace(/\/$/, '');
          try {
            const sub = (await client.request('GET', `${apiPath}${name}/`)) as {files?: string[]};
            const subFiles = sub.files ?? [];
            const count =
              subFiles.filter(f => f.endsWith('.md')).length +
              subFiles.filter(f => f.endsWith('/') && !f.startsWith('_')).length;
            items.push({name, isFolder: true, count});
          } catch {
            items.push({name, isFolder: true, count: 0});
          }
        } else if (entry.endsWith('.md')) {
          items.push({name: entry, isFolder: false, count: 0});
        }
      }),
  );

  return items.sort((a, b) => {
    if (a.isFolder !== b.isFolder) return a.isFolder ? -1 : 1;
    return a.name.localeCompare(b.name);
  });
}

export default function App() {
  const {exit} = useApp();
  const {stdout} = useStdout();
  const termHeight = stdout?.rows ?? 24;

  const [status, setStatus] = useState<'connecting' | 'ready' | 'error'>('connecting');
  const [client, setClient] = useState<ObsidianClient | null>(null);

  // Browse
  const [pathStack, setPathStack] = useState<string[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [browseSelected, setBrowseSelected] = useState(0);
  const [loading, setLoading] = useState(false);

  // Search
  const [mode, setMode] = useState<Mode>('browse');
  const [prevMode, setPrevMode] = useState<Mode>('browse');
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<SearchResult[]>([]);
  const [searchSelected, setSearchSelected] = useState(0);

  // File view
  const [fileLines, setFileLines] = useState<string[]>([]);
  const [filePath, setFilePath] = useState('');
  const [fileLoading, setFileLoading] = useState(false);
  const [scrollOffset, setScrollOffset] = useState(0);
  const viewHeight = termHeight - 4; // header + footer

  useEffect(() => {
    const cfg = loadConfig();
    const key = getApiKey(cfg);
    const url = getApiUrl(cfg);
    if (!key) {setStatus('error'); return;}
    const c = new ObsidianClient(url, key);
    setClient(c);
    setLoading(true);
    loadItems(c, '')
      .then(i => {setItems(i); setStatus('ready'); setLoading(false);})
      .catch(() => {setStatus('error'); setLoading(false);});
  }, []);

  useEffect(() => {
    if (!client || status !== 'ready') return;
    setLoading(true);
    setBrowseSelected(0);
    loadItems(client, pathStack.join('/'))
      .then(i => {setItems(i); setLoading(false);})
      .catch(() => setLoading(false));
  }, [pathStack]);

  useEffect(() => {
    if (!client || !query.trim()) {setResults([]); return;}
    const qs = new URLSearchParams({query, contextLength: '0'}).toString();
    client.request('POST', `/search/simple/?${qs}`)
      .then(r => {
        const res = (r as Array<{filename: string; score: number}>) ?? [];
        setResults(res.slice(0, 20));
        setSearchSelected(0);
      })
      .catch(() => setResults([]));
  }, [query, client]);

  function openFile(vaultPath: string) {
    if (!client) return;
    setFilePath(vaultPath);
    setFileLoading(true);
    setScrollOffset(0);
    setPrevMode(mode);
    setMode('file');
    client.request('GET', `/vault/${vaultPath}`, {accept: 'text/markdown'})
      .then(raw => {
        const text = typeof raw === 'string' ? raw : JSON.stringify(raw, null, 2);
        setFileLines(text.split('\n'));
        setFileLoading(false);
      })
      .catch(() => {setFileLines(['(error reading file)']); setFileLoading(false);});
  }

  useInput((input, key) => {
    if (key.ctrl && input === 'c') {exit(); return;}

    if (mode === 'file') {
      if (input === 'q' || key.escape) {
        setMode(prevMode);
        return;
      }
      const maxScroll = Math.max(0, fileLines.length - viewHeight);
      if (key.upArrow) {setScrollOffset(s => Math.max(0, s - 1)); return;}
      if (key.downArrow) {setScrollOffset(s => Math.min(maxScroll, s + 1)); return;}
      if (input === 'u') {setScrollOffset(s => Math.max(0, s - Math.floor(viewHeight / 2))); return;}
      if (input === 'd') {setScrollOffset(s => Math.min(maxScroll, s + Math.floor(viewHeight / 2))); return;}
      return;
    }

    if (mode === 'search') {
      if (key.escape) {setMode('browse'); setQuery(''); setResults([]); return;}
      if (key.upArrow) {setSearchSelected(s => Math.max(0, s - 1)); return;}
      if (key.downArrow) {setSearchSelected(s => Math.min(results.length - 1, s + 1)); return;}
      if (key.return && results[searchSelected]) {
        openFile(results[searchSelected].filename);
        return;
      }
      if (key.backspace || key.delete) {setQuery(q => q.slice(0, -1)); return;}
      if (!key.ctrl && !key.meta && input) {setQuery(q => q + input);}
      return;
    }

    // Browse mode
    if (input === 'q' || key.escape) {
      if (pathStack.length > 0) {setPathStack(p => p.slice(0, -1));}
      else {exit();}
      return;
    }
    if (input === '/') {setMode('search'); setQuery(''); setResults([]); return;}
    if (key.upArrow) {setBrowseSelected(s => Math.max(0, s - 1)); return;}
    if (key.downArrow) {setBrowseSelected(s => Math.min(items.length - 1, s + 1)); return;}
    if (key.return) {
      const item = items[browseSelected];
      if (!item) return;
      if (item.isFolder) {
        setPathStack(p => [...p, item.name]);
      } else {
        const fullPath = [...pathStack, item.name].join('/');
        openFile(fullPath);
      }
      return;
    }
  });

  const currentPath = pathStack.join('/') || '/';

  if (status === 'connecting') return <Text color="yellow">Connecting to Obsidian…</Text>;
  if (status === 'error') return <Text color="red">Cannot connect. Is Obsidian running with Local REST API enabled?</Text>;

  // ── File view ──────────────────────────────────────────────────────────────
  if (mode === 'file') {
    const visible = fileLines.slice(scrollOffset, scrollOffset + viewHeight);
    const maxScroll = Math.max(0, fileLines.length - viewHeight);
    const pct = maxScroll > 0 ? Math.round((scrollOffset / maxScroll) * 100) : 100;
    return (
      <Box flexDirection="column">
        <Box borderStyle="single" paddingX={1}>
          <Text bold color="cyan" wrap="truncate">{filePath}</Text>
          <Text dimColor>  ↑↓ scroll · u/d half-page · q back</Text>
        </Box>
        {fileLoading
          ? <Box paddingX={2}><Text dimColor>Loading…</Text></Box>
          : visible.map((line, i) => (
              <Text key={scrollOffset + i} wrap="truncate">{line || ' '}</Text>
            ))}
        <Box paddingX={1}>
          <Text dimColor>
            {scrollOffset + 1}–{Math.min(scrollOffset + viewHeight, fileLines.length)} / {fileLines.length} lines  {pct}%
          </Text>
        </Box>
      </Box>
    );
  }

  // ── Search view ────────────────────────────────────────────────────────────
  if (mode === 'search') {
    return (
      <Box flexDirection="column">
        <Box borderStyle="single" paddingX={1} marginBottom={1}>
          <Text bold color="cyan">Search  </Text>
          <Text color="yellow">/ </Text>
          <Text>{query}</Text>
          <Text color="gray">█</Text>
          <Text dimColor>   ↑↓ navigate · enter open · esc back</Text>
        </Box>
        {!query.trim() && <Box paddingX={2}><Text dimColor>Type to search all notes…</Text></Box>}
        {results.map((r, i) => {
          const isSelected = i === searchSelected;
          return (
            <Box key={r.filename} paddingX={2}>
              <Text bold={isSelected} color={isSelected ? 'cyan' : undefined}>
                {isSelected ? '▶ ' : '  '}{r.filename}
                <Text dimColor>  {r.score.toFixed(2)}</Text>
              </Text>
            </Box>
          );
        })}
        {query.trim() && results.length === 0 && <Box paddingX={2}><Text dimColor>No results.</Text></Box>}
      </Box>
    );
  }

  // ── Browse view ────────────────────────────────────────────────────────────
  return (
    <Box flexDirection="column">
      <Box borderStyle="single" paddingX={1} marginBottom={1}>
        <Text bold color="cyan">{currentPath}</Text>
        <Text dimColor>  ↑↓ · enter open · esc/q back · / search</Text>
      </Box>
      {loading && <Box paddingX={2}><Text dimColor>Loading…</Text></Box>}
      {!loading && items.map((item, i) => {
        const isSelected = i === browseSelected;
        return (
          <Box key={item.name} paddingX={2}>
            <Text bold={isSelected} color={isSelected ? 'cyan' : undefined}>
              {isSelected ? '▶ ' : '  '}
              {item.isFolder
                ? <><Text color="blue">{item.name}/</Text><Text dimColor>  {item.count} item{item.count !== 1 ? 's' : ''}</Text></>
                : <Text>{item.name}</Text>}
            </Text>
          </Box>
        );
      })}
    </Box>
  );
}
