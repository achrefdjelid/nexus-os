"""File index for global search: SQLite with FTS5, updated incrementally by modification time.

Runs as the low-priority user service ashref-indexer. Hidden files, caches and other filesystems are skipped. The
database is readable only by its owner.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

from . import paths

log = logging.getLogger("ashref.index")
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "target", "snap", "lost+found"}
TEXT_EXT = {".txt", ".md", ".rst", ".csv", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".log", ".html", ".css",
            ".js", ".ts", ".py", ".c", ".h", ".cpp", ".hpp", ".java", ".rs", ".go", ".sh", ".sql", ".xml", ".tex"}
MAX_TEXT = 256 * 1024


class Index:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else paths.CACHE / "index.db"
        paths.ensure(self.path.parent)
        try:
            self._open()
        except sqlite3.DatabaseError:  # damaged: it is only a cache, so rebuild it
            log.warning("index is damaged; rebuilding")
            self.path.unlink(missing_ok=True)
            self._open()

    def _open(self):
        self.db = sqlite3.connect(self.path, timeout=10)
        os.chmod(self.path, 0o600)
        self.db.executescript("""
            PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;
            CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, mtime REAL, size INTEGER,
                                             is_dir INTEGER, seen INTEGER);
            CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(name, body, tokenize="unicode61 remove_diacritics 2",
                                                              prefix='2 3');
        """)
        self.db.execute("SELECT count(*) FROM files").fetchone()

    def close(self):
        self.db.close()

    @staticmethod
    def _body(path: str, size: int) -> str:
        if size > MAX_TEXT or os.path.splitext(path)[1].lower() not in TEXT_EXT:
            return ""
        try:
            with open(path, "rb") as f:
                data = f.read(MAX_TEXT)
        except OSError:
            return ""
        return "" if b"\0" in data else data.decode("utf-8", "replace")

    def scan(self, root: Path, content: bool = True, pause: float = 0.0) -> dict[str, int]:
        root = Path(root)
        device = os.lstat(root).st_dev
        generation = int(self.db.execute("SELECT coalesce(max(seen),0)+1 FROM files").fetchone()[0])
        known = {p: (i, m) for i, p, m in self.db.execute("SELECT id, path, mtime FROM files")}
        stats = {"added": 0, "updated": 0, "removed": 0, "total": 0}
        stack, batch = [os.fspath(root)], 0
        while stack:
            folder = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for e in entries:
                if e.name.startswith(".") or e.name in SKIP_DIRS or e.is_symlink():
                    continue
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if st.st_dev != device:
                    continue
                is_dir = e.is_dir(follow_symlinks=False)
                if is_dir:
                    stack.append(e.path)
                elif not e.is_file(follow_symlinks=False):
                    continue
                stats["total"] += 1
                old = known.get(e.path)
                if old and old[1] == st.st_mtime:
                    self.db.execute("UPDATE files SET seen=? WHERE id=?", (generation, old[0]))
                    continue
                body = self._body(e.path, st.st_size) if content and not is_dir else ""
                name = re.sub(r"[._\-]+", " ", e.name) + " " + e.name
                if old:
                    self.db.execute("UPDATE files SET mtime=?, size=?, seen=? WHERE id=?",
                                    (st.st_mtime, st.st_size, generation, old[0]))
                    self.db.execute("UPDATE fts SET name=?, body=? WHERE rowid=?", (name, body, old[0]))
                    stats["updated"] += 1
                else:
                    cur = self.db.execute("INSERT INTO files(path, mtime, size, is_dir, seen) VALUES(?,?,?,?,?)",
                                          (e.path, st.st_mtime, st.st_size, is_dir, generation))
                    self.db.execute("INSERT INTO fts(rowid, name, body) VALUES(?,?,?)", (cur.lastrowid, name, body))
                    stats["added"] += 1
                batch += 1
                if batch % 500 == 0:
                    self.db.commit()
                    time.sleep(pause)
        gone = [r[0] for r in self.db.execute("SELECT id FROM files WHERE seen<>?", (generation,))]
        self.db.executemany("DELETE FROM fts WHERE rowid=?", ((i,) for i in gone))
        self.db.executemany("DELETE FROM files WHERE id=?", ((i,) for i in gone))
        stats["removed"] = len(gone)
        self.db.commit()
        return stats

    def search(self, text: str, limit: int = 20) -> list[str]:
        words = re.findall(r"\w+", text)
        if not words:
            return []
        query = " ".join(f'"{w}"*' for w in words)
        rows = self.db.execute("""SELECT f.path FROM fts JOIN files f ON f.id = fts.rowid WHERE fts MATCH ?
                                  ORDER BY bm25(fts, 10.0, 1.0), f.mtime DESC LIMIT ?""", (query, limit * 2))
        return [p for (p,) in rows if os.path.exists(p)][:limit]


def main() -> int:
    from .config import Settings
    from .log import setup
    from .system import on_battery
    setup("ashref-indexer")
    os.nice(15)
    interval = 600
    while True:
        cfg = Settings()
        if "--once" not in sys.argv and (paths.CACHE / "index.db").exists() and on_battery():
            time.sleep(interval)                 # it can wait for the charger; what is indexed already is found all the same
            continue
        if cfg.get("search.index"):
            index = Index()
            started = time.monotonic()
            stats = index.scan(paths.HOME, cfg.get("search.index_content"), pause=0.02)
            index.close()
            log.info("scan took %.1fs: %s", time.monotonic() - started, stats)
        elif (paths.CACHE / "index.db").exists():
            for suffix in ("", "-wal", "-shm"):
                Path(f"{paths.CACHE / 'index.db'}{suffix}").unlink(missing_ok=True)
            log.info("indexing is off; removed the index")
        if "--once" in sys.argv:
            return 0
        time.sleep(interval)


if __name__ == "__main__":
    sys.exit(main())
