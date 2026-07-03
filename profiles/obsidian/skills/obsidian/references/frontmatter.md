# Frontmatter Schema

Notes created with the `init` command get standardized frontmatter. Identity fields are plain text, allowing you to use names, handles, or emails.

## Core fields (all types)

| Field | Values | Notes |
|-------|--------|-------|
| `title` | string | Note title |
| `type` | `note`, `meeting`, `decision`, `postmortem`, `rfc`, `project`, `runbook`, `daily`, `reference`, `session` | Determines type-specific fields below |
| `tags` | list | Tag list |
| `created` | ISO date | Auto-set on `init` and `brain` |
| `updated` | ISO date | Auto-set on `init` and `brain`; update with `meta --set updated=YYYY-MM-DD` |
| `author` | string | Your name or handle |
| `status` | `draft`, `active`, `review`, `archived` | Lifecycle stage |
| `related` | list of quoted wikilinks | Links to related notes — auto-populated by `brain`, initialized to `[]` by `init`. Must be quoted in YAML: `"[[path/to/note]]"` |

## Type-specific fields

### meeting

| Field | Values | Notes |
|-------|--------|-------|
| `participants` | list | Commma-separated list of attendees |
| `date` | ISO date | Auto-set to today |
| `action-items` | list | Starts empty |

### decision

| Field | Values | Notes |
|-------|--------|-------|
| `deciders` | list | Commma-separated list of deciders |
| `decision-date` | ISO date | Auto-set to today |
| `outcome` | `proposed`, `approved`, `rejected`, `superseded` | `--outcome` flag, defaults to `proposed` |

### project

| Field | Values | Notes |
|-------|--------|-------|
| `owner` | string | Main contact for the project |
| `priority` | `low`, `medium`, `high`, `critical` | `--priority` flag |
| `due` | ISO date | `--due YYYY-MM-DD` |

### runbook

| Field | Values | Notes |
|-------|--------|-------|
| `service` | string | Name of the service/app |
| `last-verified` | ISO date | Auto-set to today |

### session

Written by the `Stop` hook at session end. One file per session in `_meta/sessions/`.

| Field | Values | Notes |
|-------|--------|-------|
| `date` | ISO date | Session date |
| `spheres` | list | Life spheres touched: `projects`, `dating`, `personal`, `writing`, `work`, etc. |

## Templates

Some types pre-seed the note body with a structured template on `init`:

- **postmortem**: Timeline / Impact / Root Cause / Action Items
- **rfc**: Summary / Motivation / Design / Alternatives
- **decision**: Context / Options / Decision / Consequences

## Identity Integration

The `author` and `owner` fields are intended to be consistent with the persona defined in your `identity/me.md` file. Agents will use that context to auto-fill these fields when capturing knowledge on your behalf.
