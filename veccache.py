'''SQLite-backed cache for text-to-vector responses.'''

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

DEFAULT_DB = Path('cache.db')


@dataclass(frozen=True)
class CacheEntry:
    text_hash: str
    text: str
    vector: tuple[float, ...]
    created_at: str

    @property
    def dimensions(self) -> int:
        return len(self.vector)


@dataclass(frozen=True)
class CacheStats:
    entries: int
    bytes_used: int


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def parse_vector(raw: str) -> tuple[float, ...]:
    try:
        values = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError('vector must be valid JSON') from exc
    if not isinstance(values, list) or not values:
        raise ValueError('vector must be a non-empty JSON array')
    parsed: list[float] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError('vector values must be numbers')
        parsed.append(float(value))
    return tuple(parsed)


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(connection: sqlite3.Connection) -> None:
    connection.execute(
        '''
        CREATE TABLE IF NOT EXISTS vector_cache (
            text_hash TEXT PRIMARY KEY,
            text TEXT NOT NULL,
            vector_json TEXT NOT NULL,
            dimensions INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )
        '''
    )
    connection.commit()


def put_vector(
    connection: sqlite3.Connection,
    text: str,
    vector: Sequence[float],
) -> CacheEntry:
    if not text.strip():
        raise ValueError('text must not be blank')
    if not vector:
        raise ValueError('vector must contain at least one number')
    values = tuple(float(value) for value in vector)
    key = content_hash(text)
    payload = json.dumps(list(values), separators=(',', ':'))
    connection.execute(
        '''
        INSERT INTO vector_cache (text_hash, text, vector_json, dimensions)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(text_hash) DO UPDATE SET
            text = excluded.text,
            vector_json = excluded.vector_json,
            dimensions = excluded.dimensions
        ''',
        (key, text, payload, len(values)),
    )
    connection.commit()
    row = connection.execute(
        'SELECT text_hash, text, vector_json, created_at FROM vector_cache WHERE text_hash = ?',
        (key,),
    ).fetchone()
    return row_to_entry(row)


def get_vector(connection: sqlite3.Connection, text: str) -> CacheEntry | None:
    row = connection.execute(
        'SELECT text_hash, text, vector_json, created_at FROM vector_cache WHERE text_hash = ?',
        (content_hash(text),),
    ).fetchone()
    if row is None:
        return None
    return row_to_entry(row)


def row_to_entry(row: sqlite3.Row) -> CacheEntry:
    return CacheEntry(
        text_hash=row['text_hash'],
        text=row['text'],
        vector=tuple(json.loads(row['vector_json'])),
        created_at=row['created_at'],
    )


def get_stats(connection: sqlite3.Connection) -> CacheStats:
    row = connection.execute(
        'SELECT COUNT(*) AS entries, COALESCE(SUM(length(vector_json)), 0) AS bytes_used FROM vector_cache'
    ).fetchone()
    return CacheStats(entries=int(row['entries']), bytes_used=int(row['bytes_used']))


def iter_entries(connection: sqlite3.Connection) -> Iterable[CacheEntry]:
    rows = connection.execute(
        'SELECT text_hash, text, vector_json, created_at FROM vector_cache ORDER BY created_at, text_hash'
    )
    for row in rows:
        yield row_to_entry(row)


def entry_to_json(entry: CacheEntry) -> str:
    payload = {
        'text_hash': entry.text_hash,
        'text': entry.text,
        'vector': list(entry.vector),
        'dimensions': entry.dimensions,
        'created_at': entry.created_at,
    }
    return json.dumps(payload, ensure_ascii=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='veccache', description='Cache text-to-vector responses in SQLite.')
    subparsers = parser.add_subparsers(dest='command', required=True)

    get_parser = subparsers.add_parser('get', help='fetch a cached vector')
    get_parser.add_argument('text')
    get_parser.add_argument('--db', default=str(DEFAULT_DB))

    put_parser = subparsers.add_parser('put', help='store a vector for text')
    put_parser.add_argument('text')
    put_parser.add_argument('--vector', required=True)
    put_parser.add_argument('--db', default=str(DEFAULT_DB))

    stats_parser = subparsers.add_parser('stats', help='show cache size')
    stats_parser.add_argument('--db', default=str(DEFAULT_DB))

    list_parser = subparsers.add_parser('list', help='list cached entries')
    list_parser.add_argument('--db', default=str(DEFAULT_DB))

    return parser


def run(args: argparse.Namespace) -> int:
    connection = connect(args.db)
    try:
        init_db(connection)
        if args.command == 'put':
            entry = put_vector(connection, args.text, parse_vector(args.vector))
            print(entry.text_hash)
            return 0
        if args.command == 'get':
            entry = get_vector(connection, args.text)
            if entry is None:
                print('cache miss', file=sys.stderr)
                return 1
            print(entry_to_json(entry))
            return 0
        if args.command == 'stats':
            stats = get_stats(connection)
            print(json.dumps({'entries': stats.entries, 'bytes_used': stats.bytes_used}))
            return 0
        if args.command == 'list':
            for entry in iter_entries(connection):
                print(entry_to_json(entry))
            return 0
    finally:
        connection.close()
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except ValueError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    except sqlite3.Error as exc:
        print(f'database error: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
