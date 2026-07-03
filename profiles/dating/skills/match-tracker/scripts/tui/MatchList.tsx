import React from 'react';
import {Box, Text} from 'ink';

const STATUS_COLORS: Record<string, string> = {
  'my-turn':        'yellow',
  'waiting-on-reply': 'blue',
  'scheduling':     'green',
  'active-dating':  'greenBright',
  'opener-sent':    'cyan',
  'pre-match':      'white',
  'ghosted':        'gray',
  'archived':       'gray',
  'paused':         'gray',
};

export interface Match {
  slug: string;
  platform: string;
  status: string;
  last_exchange_date?: string;
  next_event?: {date?: string; activity?: string} | null;
}

interface Props {
  matches: Match[];
  allCount: number;
  scrollOffset: number;
  selected: number;
  searching: boolean;
  query: string;
}

export default function MatchList({matches, allCount, scrollOffset, selected, searching, query}: Props) {
  const canScrollUp   = scrollOffset > 0;
  const canScrollDown = scrollOffset + matches.length < allCount;
  const header = allCount > matches.length
    ? `${scrollOffset + 1}–${scrollOffset + matches.length} of ${allCount}`
    : `${allCount} matches`;

  return (
    <Box flexDirection="column" width={32} borderStyle="single">
      <Box paddingX={1}>
        {searching
          ? <Text color="cyan">/<Text bold>{query}</Text><Text color="gray">▌</Text></Text>
          : <Text bold dimColor>{header}</Text>
        }
      </Box>
      {canScrollUp   && <Text dimColor paddingX={1}>↑ more</Text>}
      {matches.map((m, i) => {
        const color = STATUS_COLORS[m.status] ?? 'white';
        const isSelected = i === selected;
        return (
          <Box key={m.slug} paddingX={1}>
            <Text bold={isSelected} color={isSelected ? 'cyan' : undefined}>
              {isSelected ? '▶ ' : '  '}
              <Text color={color}>●</Text>{' '}
              {m.slug}
            </Text>
          </Box>
        );
      })}
      {canScrollDown && <Text dimColor paddingX={1}>↓ more</Text>}
    </Box>
  );
}
