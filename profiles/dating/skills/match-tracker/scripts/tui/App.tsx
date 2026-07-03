import React, {useState, useEffect} from 'react';
import {Box, Text, useInput, useApp, useStdout} from 'ink';
import {loadConfig, getApiKey, getApiUrl} from '@mkai/obsidian';
import MatchList, {Match} from './MatchList';
import Conversation from './Conversation';
import Profile from './Profile';
import ActionBar from './ActionBar';
import {MatchTrackerClient} from '../client';

export default function App() {
  const {exit} = useApp();
  const {stdout} = useStdout();
  const rows = stdout?.rows ?? 24;
  const listHeight = rows - 6; // borders + header + action bar

  const [client, setClient] = useState<MatchTrackerClient | null>(null);
  const [status, setStatus] = useState<'connecting' | 'ready' | 'error'>('connecting');
  const [matches, setMatches] = useState<Match[]>([]);
  const [selected, setSelected] = useState(0);
  const [scrollOffset, setScrollOffset] = useState(0);
  const [view, setView] = useState<'conversation' | 'profile'>('conversation');
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState('');

  const filtered = query
    ? matches.filter(m => m.slug.includes(query.toLowerCase()))
    : matches;

  useEffect(() => {
    const cfg = loadConfig();
    const key = getApiKey(cfg);
    const url = getApiUrl(cfg);
    if (!key) { setStatus('error'); return; }
    const c = new MatchTrackerClient(url, key);
    setClient(c);
    c.matches.list()
      .then(({matches: raw}) => {
        setMatches(raw.map(m => ({
          slug: m.slug,
          platform: m.platform,
          status: m.status,
          last_exchange_date: m.last_exchange_date || undefined,
        })));
        setStatus('ready');
      })
      .catch(() => setStatus('error'));
  }, []);

  // Keep selected item inside the visible window
  useEffect(() => {
    if (selected < scrollOffset) setScrollOffset(selected);
    else if (selected >= scrollOffset + listHeight) setScrollOffset(selected - listHeight + 1);
  }, [selected, listHeight]);

  // Reset cursor when query changes
  useEffect(() => {
    setSelected(0);
    setScrollOffset(0);
  }, [query]);

  useInput((input, key) => {
    if (searching) {
      if (key.escape)  { setSearching(false); setQuery(''); return; }
      if (key.return)  { setSearching(false); return; }
      if (key.backspace || key.delete) { setQuery(q => q.slice(0, -1)); return; }
      if (input && !key.ctrl && !key.meta) { setQuery(q => q + input); return; }
      return;
    }
    if (key.ctrl && input === 'c') { exit(); return; }
    if (input === 'q')  { exit(); return; }
    if (input === '/')  { setSearching(true); return; }
    if (key.tab)        { setView(v => v === 'conversation' ? 'profile' : 'conversation'); return; }
    if (key.escape)     { setQuery(''); return; }
    if (key.downArrow)  setSelected(s => Math.min(s + 1, filtered.length - 1));
    if (key.upArrow)    setSelected(s => Math.max(s - 1, 0));
  });

  if (status === 'connecting') return <Text color="yellow">Connecting to Obsidian…</Text>;
  if (status === 'error') return <Text color="red">Cannot connect to Obsidian. Is Obsidian running with Local REST API enabled?</Text>;

  const selectedSlug = filtered[selected]?.slug ?? '';
  const windowed = filtered.slice(scrollOffset, scrollOffset + listHeight);

  return (
    <Box flexDirection="column" height="100%">
      <Box flexDirection="row" flex={1}>
        <MatchList
          matches={windowed}
          allCount={filtered.length}
          scrollOffset={scrollOffset}
          selected={selected - scrollOffset}
          searching={searching}
          query={query}
        />
        {client && view === 'conversation' && <Conversation client={client} slug={selectedSlug} rows={rows} />}
        {client && view === 'profile'       && <Profile      client={client} slug={selectedSlug} rows={rows} />}
      </Box>
      <ActionBar view={view} searching={searching} query={query} />
    </Box>
  );
}
