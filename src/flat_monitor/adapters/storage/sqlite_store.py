import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from flat_monitor.domain.models import FilterDecision, Listing

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS listings (
    url TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    rooms REAL,
    sqm REAL,
    kalt_eur REAL,
    eur_per_sqm REAL,
    plz TEXT,
    has_wbs INTEGER NOT NULL,
    is_match INTEGER NOT NULL,
    decision_reason TEXT NOT NULL,
    notified INTEGER NOT NULL,
    first_seen_at TEXT NOT NULL
);
"""


class SqliteStateStore:
    """SQLite-backed state store with ACID deduplication and audit history."""

    def __init__(self, db_path: Path | str) -> None:
        is_memory = str(db_path) == ":memory:"
        if not is_memory:
            path = Path(db_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(path))
            os.chmod(path, 0o600)
            self._conn.execute("PRAGMA journal_mode=WAL;")
        else:
            self._conn = sqlite3.connect(":memory:")

        self._conn.execute(_SCHEMA_SQL)
        self._conn.commit()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._conn.close()

    def has_seen(self, url: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM listings WHERE url = ?",
            (url,),
        ).fetchone()
        return row is not None

    def save_listing(
        self,
        listing: Listing,
        decision: FilterDecision,
        *,
        notified: bool = False,
    ) -> bool:
        now_iso = datetime.now(UTC).isoformat()
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT OR IGNORE INTO listings (
                    url, source, title, rooms, sqm, kalt_eur, eur_per_sqm,
                    plz, has_wbs, is_match, decision_reason, notified, first_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    listing.url,
                    listing.source,
                    listing.title,
                    listing.rooms,
                    listing.sqm,
                    listing.kalt_eur,
                    listing.eur_per_sqm,
                    listing.plz,
                    int(listing.has_wbs),
                    int(decision.is_match),
                    decision.reason,
                    int(notified),
                    now_iso,
                ),
            )
        return cursor.rowcount == 1

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM listings").fetchone()
        return int(row[0]) if row is not None else 0
