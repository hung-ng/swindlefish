"""Persistent cache for expensive engine results."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from types import TracebackType

DEFAULT_CACHE_PATH = Path("data/eval_cache.sqlite")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS eval_cache (
    fen         TEXT NOT NULL,
    engine      TEXT NOT NULL,
    params      TEXT NOT NULL,
    result      BLOB NOT NULL,
    created_at  INTEGER NOT NULL,
    PRIMARY KEY (fen, engine, params)
);
"""


def canonical_params(**kwargs: object) -> str:
    """Encode search parameters as a stable, type-preserving cache key."""
    return json.dumps(kwargs, sort_keys=True, separators=(",", ":"))


class EvalCache:
    """SQLite cache keyed by FEN, engine identity, and search parameters."""

    def __init__(self, path: Path | str = DEFAULT_CACHE_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path)
        self._connection.execute(_SCHEMA)
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.commit()
        self.hits = 0
        self.misses = 0

    def get(self, fen: str, engine: str, params: str) -> bytes | None:
        row = self._connection.execute(
            "SELECT result FROM eval_cache WHERE fen=? AND engine=? AND params=?",
            (fen, engine, params),
        ).fetchone()
        if row is None:
            self.misses += 1
            return None
        self.hits += 1
        return bytes(row[0])

    def put(self, fen: str, engine: str, params: str, payload: bytes) -> None:
        self._connection.execute(
            "INSERT OR REPLACE INTO eval_cache (fen, engine, params, result, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (fen, engine, params, payload, int(time.time())),
        )
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> EvalCache:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
