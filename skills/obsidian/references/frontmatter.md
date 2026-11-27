# Frontmatter schema

Notes that you create with `init` get standard frontmatter. `brain` writes its own variant. Identity fields are plain text, so you can use names, handles, or emails.

## Fields written by `init`

| Field | Values | Notes |
|-------|--------|-------|
| `title` | string | From `--title`, or the file name. |
| `type` | `note`, `meeting`, `decision`, `postmortem`, `rfc`, `runbook`, `project`, `daily`, `reference` | From `--type`. The default is `note`. |
| `created` | ISO date | Set on creation. |
| `updated` | ISO date | Set on creation. `meta --set` bumps it. |
| `status` | `draft`, `active`, `review`, `archived` | From `--status`. The default is `draft`. |
| `related` | list of quoted wikilinks | Starts as `[]`. Quote each link in YAML: `"[[path/to/note]]"`. |

`init` doesn't add type-specific fields or body templates. To add a field such as `owner` or `priority`, use `meta --set`:

```bash
obsidian.py meta "projects/my-project.md" --set owner=alex priority=high
```

## Fields written by `brain`

`brain` writes `title`, `type` (`decision`, `pattern`, `mistake`, `question`, or `learning`), `scope`, `created`, `updated`, `tags`, and `related`. For details, see `brain-notes.md`.

## Session notes

Session summary files in `_meta/sessions/` use `date` and `spheres` (a list such as `projects` or `personal`). The skill reads them with `recent-sessions`. The skill doesn't create them; you or your tools do.

## Identity

Keep your persona in `identity/me.md`. `whoami` prints its frontmatter, so an agent can fill in fields such as `author` or `owner` when it captures knowledge for you.
