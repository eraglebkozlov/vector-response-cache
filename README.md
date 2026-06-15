# vector-response-cache

A small SQLite cache for text-to-vector responses. The cache hashes the input text with SHA-256, stores the vector as JSON, and returns the same record later.

The code is intentionally compact: one dataclass for entries, one table, and a command line wrapper that is easy to trace while learning.

## Quick start

Clone the project and store one vector:

```bash
git clone https://github.com/eraglebkozlov/vector-response-cache.git
cd vector-response-cache
python veccache.py put 'hello world' --vector '[0.12, -0.4, 0.88]' --db cache.db
```

The command prints the content hash:

```text
b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9
```

Fetch the cached response:

```bash
python veccache.py get 'hello world' --db cache.db
```

Example output, wrapped for readability:

```json
{
  "text_hash": "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9",
  "text": "hello world",
  "vector": [0.12, -0.4, 0.88],
  "dimensions": 3,
  "created_at": "2025-01-01T00:00:00.000Z"
}
```

## Commands

| Command | Purpose |
| --- | --- |
| put TEXT --vector JSON | Store or replace a vector |
| get TEXT | Print the cached vector or report a miss |
| stats | Show entry count and payload bytes |
| list | Print every cached entry as JSON |

All commands accept `--db PATH`; the default is `cache.db`.

## How it works

1. `content_hash()` hashes the exact text with SHA-256.
2. `put_vector()` writes the text, vector JSON, and dimension count into SQLite.
3. `get_vector()` looks up the hash and rebuilds a `CacheEntry` dataclass.
4. Repeating `put` for the same text updates the existing row instead of adding a duplicate.

## Output format

Successful `get` output is one JSON object per line. `list` prints one object per entry. A cache miss prints `cache miss` to stderr and exits with code `1`.

## Development

Run the test suite from the repository root:

```bash
python -m unittest discover -s tests -v
```

The tests use temporary SQLite files, so they do not touch `cache.db`.

## Limitations

- There is no model call in this project; another tool must compute vectors and pass them to `put`.
- The cache stores raw text, which makes inspection easier but is not suitable for secrets.
- There is no eviction policy yet; delete the database file to start fresh.

The project is released under the MIT license.
