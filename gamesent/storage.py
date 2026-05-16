"""SQLite-backed storage for records and resolved identities.

Schema is intentionally simple: one wide records table, one identities table
caching prior resolutions so we don't re-prompt on every collect.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from .models import Record


SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    source            TEXT NOT NULL,
    source_id         TEXT NOT NULL,
    game_canonical    TEXT NOT NULL,
    game_source_id    TEXT NOT NULL,
    created_utc       REAL NOT NULL,
    text              TEXT NOT NULL,
    author_hash       TEXT,
    parent_id         TEXT,
    score             INTEGER,
    player_confidence REAL NOT NULL,
    source_metadata   TEXT,  -- JSON
    collected_utc     REAL NOT NULL DEFAULT (strftime('%s','now')),
    PRIMARY KEY (source, source_id)
);

CREATE INDEX IF NOT EXISTS idx_records_game        ON records(game_canonical);
CREATE INDEX IF NOT EXISTS idx_records_source_game ON records(source, game_canonical);
CREATE INDEX IF NOT EXISTS idx_records_created     ON records(created_utc);
CREATE INDEX IF NOT EXISTS idx_records_confidence  ON records(player_confidence);

CREATE TABLE IF NOT EXISTS identities (
    canonical_name TEXT PRIMARY KEY,
    sources        TEXT NOT NULL,  -- JSON: {adapter_source_name: source_id}
    resolved_utc   REAL NOT NULL
);
"""


class Store:
    def __init__(self, path: str | Path = "gamesent.db"):
        self.path = Path(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # --- Identities ---

    def save_identity(self, canonical_name: str, sources: dict[str, str], resolved_utc: float) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO identities(canonical_name, sources, resolved_utc) VALUES (?, ?, ?)",
            (canonical_name, json.dumps(sources), resolved_utc),
        )
        self.conn.commit()

    def get_identity(self, canonical_name: str) -> dict | None:
        row = self.conn.execute(
            "SELECT sources, resolved_utc FROM identities WHERE canonical_name = ?",
            (canonical_name,),
        ).fetchone()
        if row is None:
            return None
        return {"sources": json.loads(row[0]), "resolved_utc": row[1]}

    # --- Records ---

    def write_records(self, records: Iterable[Record]) -> int:
        rows = [
            (
                r.source, r.source_id, r.game_canonical, r.game_source_id,
                r.created_utc, r.text, r.author_hash, r.parent_id, r.score,
                r.player_confidence, json.dumps(r.source_metadata),
            )
            for r in records
        ]
        if not rows:
            return 0
        self.conn.executemany(
            """INSERT OR REPLACE INTO records
                 (source, source_id, game_canonical, game_source_id, created_utc,
                  text, author_hash, parent_id, score, player_confidence, source_metadata)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            rows,
        )
        self.conn.commit()
        return len(rows)

    def count_records(self, game_canonical: str) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT source, COUNT(*) FROM records WHERE game_canonical = ? GROUP BY source",
            (game_canonical,),
        ).fetchall()
        return {src: n for src, n in rows}

    def close(self) -> None:
        self.conn.close()
