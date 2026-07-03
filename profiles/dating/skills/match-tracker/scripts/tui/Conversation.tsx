import React, {useEffect, useState} from 'react';
import {Box, Text} from 'ink';
import {VaultClient} from '@mkai/obsidian';
import {BASE} from '../types';

interface Props {
  client: VaultClient;
  slug: string;
  rows: number;
}

export default function Conversation({client, slug, rows}: Props) {
  const [lines, setLines] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!slug) return;
    setLoading(true);
    client.notes.readRaw(`${BASE}/${slug}/conversation.md`)
      .then(raw => {
        if (raw) {
          const body = raw.replace(/^---\n[\s\S]*?\n---\n?/, '');
          setLines(body.split('\n').slice(-(rows - 6)));
        }
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, [slug, client, rows]);

  if (loading) return <Text dimColor>Loading conversation…</Text>;
  if (!slug)   return <Text dimColor>Select a match to view their conversation</Text>;

  return (
    <Box flexDirection="column" flex={1} borderStyle="single" paddingX={1}>
      <Text bold dimColor>  {slug} — conversation</Text>
      {lines.map((line, i) => {
        if (line.startsWith('## '))       return <Text key={i} bold color="yellow">{line}</Text>;
        if (line.startsWith('###### Her')) return <Text key={i} bold color="blue">{line}</Text>;
        if (line.startsWith('###### Me'))  return <Text key={i} bold color="green">{line}</Text>;
        if (line.startsWith('> '))        return <Text key={i} dimColor>{line}</Text>;
        if (line === '---')               return <Text key={i} dimColor>──────────────────────────</Text>;
        return <Text key={i}>{line}</Text>;
      })}
    </Box>
  );
}
