"""Reminders: a text and the moment it is due, kept in a small file so they survive signing out and restarting."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import paths

LONGEST = 366 * 86400


class Reminders:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else paths.STATE / "reminders.json"

    def load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return []
        good = [r for r in data if isinstance(r, dict) and isinstance(r.get("id"), int) and isinstance(r.get("due"), (int, float))
                and isinstance(r.get("text"), str)] if isinstance(data, list) else []
        return sorted(good, key=lambda r: r["due"])

    def _save(self, items: list[dict]) -> None:
        paths.ensure(self.path.parent)
        paths.atomic_write(self.path, json.dumps(items))

    def add(self, seconds: int, text: str, now: float | None = None) -> dict:
        if not 1 <= seconds <= LONGEST:
            raise ValueError("a reminder can be set from one second to one year ahead")
        items = self.load()
        item = {"id": max((r["id"] for r in items), default=0) + 1, "due": (time.time() if now is None else now) + seconds,
                "text": " ".join(text.split())[:300] or "Reminder"}
        self._save([*items, item])
        return item

    def remove(self, ident: int) -> bool:
        items = self.load()
        left = [r for r in items if r["id"] != ident]
        if len(left) != len(items):
            self._save(left)
        return len(left) != len(items)

    def take_due(self, now: float | None = None) -> list[dict]:
        """Remove and return the reminders whose time has come."""
        now = time.time() if now is None else now
        items = self.load()
        due = [r for r in items if r["due"] <= now]
        if due:
            self._save([r for r in items if r["due"] > now])
        return due

    def next_due(self) -> float | None:
        items = self.load()
        return items[0]["due"] if items else None


def spoken(seconds: int) -> str:
    """'90' -> '1 minute 30 seconds'."""
    parts = []
    for size, name in ((86400, "day"), (3600, "hour"), (60, "minute"), (1, "second")):
        n, seconds = divmod(seconds, size)
        if n:
            parts.append(f"{n} {name}{'' if n == 1 else 's'}")
    return " ".join(parts[:2]) or "0 seconds"
