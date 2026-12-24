"""Voice memos: sound files in a folder of their own, and the shape of their sound for the list."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import paths
from .share import claim, safe_name

BARS = 56                              # steps of the drawn shape
SHAPES = paths.DATA / "memos.json"     # file name -> {"bars", "seconds"}; can be lost without harm


class Memos:
    def __init__(self, folder: Path, shapes: Path = SHAPES):
        self.folder, self.path = Path(folder), Path(shapes)
        try:
            self.known = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self.known = {}
        if not isinstance(self.known, dict):
            self.known = {}

    def list(self) -> list[dict]:
        """The newest first: {"path", "name", "time", "seconds", "bars"}"""
        out = []
        for p in self.folder.glob("*.ogg") if self.folder.is_dir() else ():
            try:
                stamp = p.stat().st_mtime
            except OSError:
                continue
            k = self.known.get(p.name) or {}
            out.append({"path": p, "name": p.stem, "time": stamp, "seconds": k.get("seconds", 0), "bars": k.get("bars") or []})
        return sorted(out, key=lambda m: -m["time"])

    def fresh(self) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        return claim(self.folder, time.strftime("Memo %Y-%m-%d %H.%M.ogg"))

    def keep(self, path: Path, levels: list[float], seconds: float) -> None:
        self.known[path.name] = {"bars": shape(levels), "seconds": round(seconds, 1)}
        self._save()

    def rename(self, path: Path, name: str) -> Path:
        name = safe_name(re.sub(r"\.ogg$", "", name.strip(), flags=re.I))
        if name == path.stem:
            return path
        target = claim(self.folder, name + ".ogg")
        try:
            path.replace(target)
        except OSError:
            target.unlink(missing_ok=True)             # the reserved name would be listed as a memo
            raise
        self.known[target.name] = self.known.pop(path.name, {})
        self._save()
        return target

    def _save(self) -> None:
        there = {p.name for p in self.folder.glob("*.ogg")}
        self.known = {k: v for k, v in self.known.items() if k in there}
        paths.atomic_write(self.path, json.dumps(self.known))


def loudness(decibel: float) -> float:
    """-60 dB and less is 0, full scale is 1."""
    return max(0.0, min(1.0, (decibel + 60) / 60)) ** 1.6


def shape(levels: list[float], n: int = BARS) -> list[float]:
    """The loudest of every stretch, as n numbers from 0 to 1."""
    if not levels:
        return []
    out = [max(levels[i * len(levels) // n: max(i * len(levels) // n + 1, (i + 1) * len(levels) // n)]) for i in range(n)]
    top = max(out)
    return [round(x / top, 2) if top > 0.02 else 0.0 for x in out]
