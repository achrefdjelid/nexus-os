"""Clipboard history. Text only, kept in memory-backed storage (XDG_RUNTIME_DIR) so it never survives a logout."""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import paths

MAX_ITEM = 200_000


class History:
    def __init__(self, path: Path | None = None, limit: int = 50):
        base = Path(os.environ.get("XDG_RUNTIME_DIR") or paths.CACHE)
        self.path = Path(path) if path else base / "nexus-clipboard.json"
        self.limit = limit
        self.items: list[dict] = []
        try:
            raw = json.loads(self.path.read_text("utf-8"))
            self.items = [{"text": i["text"], "pinned": bool(i.get("pinned"))} for i in raw if isinstance(i["text"], str)]
        except (OSError, ValueError, TypeError, KeyError):
            pass

    def _save(self) -> None:
        paths.atomic_write(self.path, json.dumps(self.items))

    def add(self, text: str) -> bool:
        if not text.strip() or len(text) > MAX_ITEM:
            return False
        old = next((i for i in self.items if i["text"] == text), None)
        if old:
            self.items.remove(old)
        self.items.insert(0, old or {"text": text, "pinned": False})
        loose = [i for i in self.items if not i["pinned"]]
        for extra in loose[self.limit:]:
            self.items.remove(extra)
        self._save()
        return True

    def toggle_pin(self, text: str) -> None:
        for i in self.items:
            if i["text"] == text:
                i["pinned"] = not i["pinned"]
        self._save()

    def remove(self, text: str) -> None:
        self.items = [i for i in self.items if i["text"] != text]
        self._save()

    def clear(self) -> None:
        self.items = [i for i in self.items if i["pinned"]]
        self._save()

    def search(self, query: str) -> list[dict]:
        q = query.casefold()
        found = [i for i in self.items if q in i["text"].casefold()]
        return sorted(found, key=lambda i: not i["pinned"])
