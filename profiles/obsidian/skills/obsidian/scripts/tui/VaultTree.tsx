import React, {useEffect, useState} from 'react';
import {Box, Text} from 'ink';
import {ObsidianClient} from '../client';

interface Props {
  client: ObsidianClient;
}

export default function VaultTree({client}: Props) {
  const [folders, setFolders] = useState<string[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});

  useEffect(() => {
    client.request('GET', '/vault/')
      .then(res => {
        const r = res as {files?: string[]};
        const dirs = (r.files ?? [])
          .filter(f => f.endsWith('/') && !f.startsWith('_') && !f.startsWith('.'))
          .map(f => f.replace(/\/$/, ''))
          .sort();
        setFolders(dirs);

        // Count notes per folder
        const c: Record<string, number> = {};
        Promise.all(
          dirs.map(d =>
            client.request('GET', `/vault/${d}/`)
              .then(sub => {
                const s = sub as {files?: string[]};
                c[d] = (s.files ?? []).filter(f => f.endsWith('.md')).length;
              })
              .catch(() => { c[d] = 0; }),
          ),
        ).then(() => setCounts({...c}));
      })
      .catch(() => {});
  }, [client]);

  return (
    <Box flexDirection="column" paddingX={1} marginTop={1}>
      <Text bold dimColor>Vault</Text>
      {folders.map(folder => (
        <Box key={folder}>
          <Text color="blue">  {folder}/</Text>
          {counts[folder] !== undefined && (
            <Text dimColor>  {counts[folder]} notes</Text>
          )}
        </Box>
      ))}
    </Box>
  );
}
