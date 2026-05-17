'''SQLite-backed cache for text-to-vector responses.'''

from __future__ import annotations

import hashlib
import json
import sqlite3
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
    values = json.loads(raw)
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


def put_vector(connection: sqlite3.Connection, text: str, vector: Sequence[float]) -> CacheEntry:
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
