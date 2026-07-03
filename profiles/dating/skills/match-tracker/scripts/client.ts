import {VaultClient} from '@mkai/obsidian';
import {MatchesNamespace} from './matches';
import {ConversationsNamespace} from './conversations';
import {CalendarNamespace} from './calendar';
import {AnecdotesNamespace} from './anecdotes';

export class MatchTrackerClient extends VaultClient {
  readonly matches: MatchesNamespace;
  readonly conversations: ConversationsNamespace;
  readonly calendar: CalendarNamespace;
  readonly anecdotes: AnecdotesNamespace;

  constructor(apiUrl: string, apiKey: string) {
    super(apiUrl, apiKey);
    this.matches       = new MatchesNamespace(this);
    this.conversations = new ConversationsNamespace(this);
    this.calendar      = new CalendarNamespace(this);
    this.anecdotes     = new AnecdotesNamespace(this);
  }
}
