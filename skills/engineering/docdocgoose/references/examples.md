# Verdict examples

Each example shows the doc, the verdict, and the reason. Use them to calibrate, not to pattern-match: the same sentence can earn a KEEP in one place and a DELETE in another. Syntax varies by language; see [doc syntax by language](languages.md).

## KEEP

```ts
// The API returns timestamps in seconds, not milliseconds.
const createdAt = new Date(row.created * 1000);
```

The unit isn't visible in the code, and getting it wrong fails silently.

```python
# Order matters: release the lock before the callback runs,
# or a callback that re-enters this function deadlocks.
```

It names a hazard a future editor would walk into.

```go
// Copy so deleting the key doesn't mutate the caller's map.
out := maps.Clone(in)
delete(out, "token")
```

The clone alone doesn't say why it exists. The comment gives the intent in one line. Cut it if it only said "Create a clone of the map".

```rust
/// Parses a duration like `1h30m`.
///
/// # Errors
///
/// Returns [`ParseError::Unit`] if a number has no unit suffix.
```

The `# Errors` section is a Clippy convention (`missing_errors_doc`), and it states which variant. Keep it even though the signature returns `Result`.

## TRIM

Before:

```ts
/**
 * This function is responsible for simply retrying the request up to three times, which we
 * do because the upstream service is somewhat flaky and it's worth noting
 * that this is safe since the request is idempotent.
 */
```

After:

```ts
/** Retries the request up to three times. The upstream drops connections under load. */
```

The idempotency claim was a defense. If a caller could be harmed by a retry, say that instead.

## DELETE

```go
// Loop over the users
for _, u := range users {
```

```python
# Now uses the new cache (added for the checkout flow)
cache = NewCache()
```

The first label repeats the code. The second narrates a change, which belongs in the commit message.

## FIX

```python
def load(path, strict=False):
    """Load the config.

    Raises:
        ValueError: If the file is missing.
    """
    ...  # the body raises FileNotFoundError
```

Change the doc to name `FileNotFoundError`. When the code and the doc disagree and the code looks wrong, use FLAG instead.

```go
// Fetch gets the record by id.
func Fetch(ctx context.Context, key string) (*Record, error)
```

The parameter was renamed from `id` to `key`. Fix the prose, and keep the opening `Fetch` that Go tools expect.

## DELETE: refers to something gone

```go
// Kept for the v1 handler; see legacyRoute().
func parseID(raw string) (int, error) {
```

`legacyRoute` was removed in an earlier change, so the comment describes nothing. Delete it. If a comment described something that still existed but wrongly, that would be a FIX.

## FLAG: an excuse

```ts
// Temporary: skip validation until the schema lands. It's fine for now.
return data as Order;
```

Remove the excuse and report the behavior: the function returns unvalidated input cast to `Order`. Fixing it is a code change, so the pass reports it and doesn't touch the code.

## ADD: a gap the change introduced

```python
def load(path, strict=False):
    """Load the config."""
    if not os.path.exists(path):
        raise FileNotFoundError(path)  # added in this diff
```

The diff added the `raise`, so the docstring is now incomplete. Add a `Raises:` entry without asking. A gap in code the diff didn't touch gets listed and asked about instead.

## Move to the right layer

```go
func Fetch(ctx context.Context, key string) (*Record, error) {
	// Returns ErrNotFound when the key is missing, and a wrapped
	// context error when ctx is done.
```

The contract is in an inline comment. Move it above the function as the doc comment, and don't delete it.

## FLAG

```go
// TODO: handle the empty case
```

No ticket and no owner. Report it. Don't delete it, and don't guess what the empty case should do.

## Not a verdict: leave it

```ts
// eslint-disable-next-line @typescript-eslint/no-explicit-any -- the SDK types this as any
```

```rust
// SAFETY: the pointer came from `Box::into_raw` above and isn't used again.
unsafe { drop(Box::from_raw(ptr)) };
```

A tool directive with its reason, and a safety argument. Skip the first, and keep the second unless it's wrong.
