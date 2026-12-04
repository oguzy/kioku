"""Tiny SQLite store that remembers which reminders were already sent."""

from __future__ import annotations

import sqlite3
import time


class SentStore:
    def __init__(self, path: str):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS sent (key TEXT PRIMARY KEY, sent_at REAL NOT NULL)")
        self._db.commit()

    def was_sent(self, key: str) -> bool:
        row = self._db.execute("SELECT 1 FROM sent WHERE key = ?", (key,)).fetchone()
        return row is not None

    def mark_sent(self, key: str) -> None:
        self._db.execute("INSERT OR IGNORE INTO sent (key, sent_at) VALUES (?, ?)", (key, time.time()))
        self._db.commit()

    def cleanup(self, older_than_days: int = 14) -> None:
        cutoff = time.time() - older_than_days * 86400
        self._db.execute("DELETE FROM sent WHERE sent_at < ?", (cutoff,))
        self._db.commit()
