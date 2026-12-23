"""Notes storage: SQLite, one row per note, full-text searchable, with a bin for deleted notes."""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

from . import paths


class Notes:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else paths.DATA / "notes.db"
        paths.ensure(self.path.parent)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        os.chmod(self.path, 0o600)
        self.db.executescript("""PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, body TEXT NOT NULL DEFAULT '', created REAL,
                                             updated REAL, pinned INTEGER DEFAULT 0, deleted REAL);""")

    @staticmethod
    def title(body: str) -> str:
        first = next((l.strip() for l in body.splitlines() if l.strip()), "")
        return first.lstrip("# ").strip()[:80] or "Empty note"

    def add(self, body: str = "") -> int:
        now = time.time()
        with self.db:
            return self.db.execute("INSERT INTO notes(body, created, updated) VALUES(?,?,?)", (body, now, now)).lastrowid

    def save(self, note: int, body: str) -> None:
        with self.db:
            self.db.execute("UPDATE notes SET body=?, updated=? WHERE id=? AND body<>?", (body, time.time(), note, body))

    def get(self, note: int) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM notes WHERE id=?", (note,)).fetchone()

    def pin(self, note: int, state: bool) -> None:
        with self.db:
            self.db.execute("UPDATE notes SET pinned=? WHERE id=?", (state, note))

    def delete(self, note: int) -> None:
        with self.db:
            self.db.execute("UPDATE notes SET deleted=? WHERE id=?", (time.time(), note))

    def restore(self, note: int) -> None:
        with self.db:
            self.db.execute("UPDATE notes SET deleted=NULL WHERE id=?", (note,))

    def purge(self, days: int = 30) -> None:
        with self.db:
            self.db.execute("DELETE FROM notes WHERE deleted < ?", (time.time() - days * 86400,))

    def list(self, query: str = "", deleted: bool = False) -> list[sqlite3.Row]:
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return self.db.execute(f"""SELECT * FROM notes WHERE deleted IS {'NOT' if deleted else ''} NULL
            AND body LIKE ? ESCAPE '\\' ORDER BY pinned DESC, updated DESC""", (like,)).fetchall()
