import React from 'react';
import {Box, Text} from 'ink';

interface Props {
  view: 'conversation' | 'profile';
  searching: boolean;
  query: string;
}

export default function ActionBar({view, searching, query}: Props) {
  if (searching) {
    return (
      <Box borderStyle="single" paddingX={1}>
        <Text color="cyan" bold>[/] </Text>
        <Text bold>{query || ' '}</Text>
        <Text dimColor>   enter=confirm   esc=cancel</Text>
      </Box>
    );
  }

  const actions = [
    {key: '↑↓',  label: 'navigate'},
    {key: 'tab', label: view === 'conversation' ? 'profile' : 'convo'},
    {key: '/',   label: 'search'},
    {key: 'esc', label: 'clear search'},
    {key: 'q',   label: 'quit'},
  ];

  return (
    <Box borderStyle="single" paddingX={1}>
      {actions.map(({key, label}, i) => (
        <Box key={key} marginRight={i < actions.length - 1 ? 2 : 0}>
          <Text bold color="cyan">[{key}]</Text>
          <Text> {label}</Text>
        </Box>
      ))}
    </Box>
  );
}
