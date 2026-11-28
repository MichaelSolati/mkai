# Structured queries

## DQL (Dataview Query Language)

Use `dql` for structured queries. The script handles availability for you:

- If Dataview is installed, it runs the query natively, with full `TABLE`, `LIST`, and `TASK` support.
- If Dataview is missing or doesn't support the query type, it translates the query to JsonLogic and runs that.

### Examples

```sql
-- All notes in a folder
TABLE title, status FROM "Projects" WHERE status = "active" SORT created DESC

-- Notes with a specific tag
LIST WHERE contains(tags, "meeting")

-- Combined filters
TABLE title, type FROM "Notes" WHERE contains(tags, "engineering") AND status = "active"

-- From a tag
LIST FROM #runbook
```

### Fallback coverage

The fallback starts only when Dataview answers HTTP 400. It translates these constructs:

- `FROM "folder"` becomes a path glob, and `FROM #tag` becomes a tag match. `AND`, `OR`, `-` or `!` (not), and parentheses combine sources. Mixing `AND` and `OR` without parentheses isn't translated.
- `WHERE contains(tags, "x")` and `WHERE contains(file.tags, "x")` become a tag match.
- `WHERE file.name = "x"` is an exact match: the path is `x.md` or ends in `*/x.md`. It doesn't match `xy.md`.
- `AND` combines `WHERE` filters, including a parenthesized group.

The fallback never fails silently. Each of these prints a warning:

- A `FROM` source it can't translate (a link, a function, mixed `AND`/`OR`) is dropped, and the results are NOT limited to it.
- `WHERE field = "x"` on a field other than `tags` is replaced by a tag match on `x`. This is not the same query.
- A `WHERE` with `OR`, or a condition it can't parse, is dropped, and the results are NOT limited by it.
- `SORT`, `GROUP BY`, `LIMIT`, and `FLATTEN` are ignored.
- A `FROM "folder"` or `WHERE file.name = "x"` value that contains a glob character (`*`, `?`, `[`, `]`, `{`, or `}`) is matched as a pattern, not as literal text.

## JsonLogic

Use `jsonlogic` only when you need precise control over the filter expression. It matches against file metadata.

### Variables

| Variable | Description |
|----------|-------------|
| `{"var": "path"}` | Full file path, such as `Projects/Alpha.md`. |
| `{"var": "tags"}` | Tag array. |

### Operators

| Operator | Example | What it does |
|----------|---------|--------------|
| `in` | `{"in": ["meeting", {"var": "tags"}]}` | Matches a tag. |
| `glob` | `{"glob": ["Projects/*", {"var": "path"}]}` | Matches a path pattern. |
| `and` | `{"and": [expr1, expr2]}` | Combines filters. |
| `or` | `{"or": [expr1, expr2]}` | Matches either filter. |
| `!` | `{"!": expr}` | Negates a filter. |
| `==` | `{"==": [{"var": "path"}, "exact/path.md"]}` | Matches an exact path. |
| `!=` | `{"!=": [{"var": "path"}, ""]}` | Matches every note (path isn't empty). |
