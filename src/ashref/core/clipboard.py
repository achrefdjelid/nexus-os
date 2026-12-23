"""Clipboard history: text, links, pictures and files that were copied.

What was copied lives in memory-backed storage (XDG_RUNTIME_DIR) and is gone after signing out. Pinned entries are also kept
in ~/.local/share/ashref/clipboard, readable only by their owner, until they are unpinned.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from . import paths

MAX_ITEM = 200_000                # characters of one text
MAX_PICTURE = 20_000_000          # bytes of one picture
MAX_PICTURES = 80_000_000         # bytes of all pictures that are not pinned
KINDS = [("", "All"), ("text", "Text"), ("link", "Links"), ("image", "Pictures"), ("files", "Files")]
PICTURES = ("image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp", "image/tiff")
LINK = re.compile(r"(?:https?://|www\.)[^\s<>\"]+", re.I)
TERMINALS = {"org.ashrefos.terminal", "foot", "kitty", "alacritty", "org.gnome.terminal", "org.gnome.console", "org.gnome.ptyxis", "org.kde.konsole", "xterm", "xfce4-terminal", "tilix",
             "org.wezfurlong.wezterm", "com.mitchellh.ghostty", "terminator"}


def kind_of(text: str) -> str:
    return "link" if LINK.fullmatch(text.strip()) else "text"


def identity(kind: str, data: bytes) -> str:
    return hashlib.sha256(b"image" + data if kind == "image" else data).hexdigest()[:24]


def picture_size(data: bytes) -> tuple[int, int]:
    """Width and height of a PNG; (0, 0) for other formats."""
    return (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")) if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24 else (0, 0)


def files_of(uris: str) -> list[str]:
    """The paths in a text/uri-list, or in the list file managers use ("copy" or "cut" in its first line)."""
    out = []
    for line in uris.splitlines():
        u = urlparse(line.strip())
        if u.scheme == "file" and u.netloc in ("", "localhost") and u.path:
            out.append(unquote(u.path))
    return out


def uris_of(files: list[str]) -> str:
    return "".join(f"file://{quote(f)}\r\n" for f in files)


def choose(types: list[str]) -> str:
    """Which of the offered formats is kept. Text wins over a picture of the same thing (a spreadsheet offers both)."""
    if "text/uri-list" in types or "x-special/gnome-copied-files" in types:
        return "text/uri-list" if "text/uri-list" in types else "x-special/gnome-copied-files"
    for t in ("text/plain;charset=utf-8", "UTF8_STRING", "text/plain"):
        if t in types:
            return t
    return next((p for p in PICTURES if p in types), "")


def paste_keys(app_id: str) -> list[str]:
    """What wtype presses to paste: terminals take Ctrl+Shift+V, everything else Ctrl+V."""
    shift = app_id.casefold() in TERMINALS
    return ["wtype", "-M", "ctrl", *(["-M", "shift"] if shift else []), "-k", "v", *(["-m", "shift"] if shift else []), "-m", "ctrl"]


def ago(then: float, now: float | None = None) -> str:
    s = max(0, (time.time() if now is None else now) - then)
    return "Now" if s < 60 else f"{int(s // 60)} min" if s < 3600 else f"{int(s // 3600)} h" if s < 86400 else time.strftime("%-d %b", time.localtime(then))


class History:
    def __init__(self, path: Path | None = None, limit: int = 50, keep: Path | None = None):
        base = Path(os.environ.get("XDG_RUNTIME_DIR") or paths.CACHE)
        self.path = Path(path) if path else base / "ashref-clipboard" / "items.json"
        self.folder = self.path.parent
        self.keep = Path(keep) if keep else (self.folder / "kept" if path else paths.DATA / "clipboard")
        self.limit = limit
        self.items: list[dict] = self._read(self.path)
        have = {i["id"] for i in self.items}
        self.items += [i for i in self._read(self.keep / "pinned.json") if i["id"] not in have]

    def _read(self, path: Path) -> list[dict]:
        out = []
        try:
            for i in json.loads(path.read_text("utf-8")):
                kind, text = i.get("kind", "text"), i.get("text", "")
                if not isinstance(text, str) or kind not in ("text", "link", "image", "files") or kind == "files" and not isinstance(i.get("files"), list):
                    continue
                item = {"id": str(i.get("id") or identity("text", text.encode())), "kind": kind, "text": text, "pinned": bool(i.get("pinned")), "time": float(i.get("time", 0)),
                        "type": str(i.get("type", "")), "size": [int(n) for n in i.get("size", [0, 0])][:2]}
                if kind == "files":
                    item["files"] = [f for f in i["files"] if isinstance(f, str)]
                if re.fullmatch(r"[0-9a-f]{24}", item["id"]) and (kind != "image" or self.picture(item)):
                    out.append(item)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            pass
        return out

    def _save(self) -> None:
        paths.atomic_write(self.path, json.dumps(self.items))
        pinned = [i for i in self.items if i["pinned"]]
        kept = self.keep / "pinned.json"
        if pinned or kept.exists():
            paths.atomic_write(kept, json.dumps(pinned))
        for folder, names in ((self.folder, {i["id"] for i in self.items if i["kind"] == "image"}), (self.keep, {i["id"] for i in pinned if i["kind"] == "image"})):
            for f in folder.glob("*.picture"):
                if f.stem not in names:
                    f.unlink(missing_ok=True)

    def picture(self, item: dict) -> Path | None:
        """The file that holds a copied picture."""
        return next((f for f in (self.folder / f"{item['id']}.picture", self.keep / f"{item['id']}.picture") if f.is_file()), None)

    def find(self, ident: str) -> dict | None:
        return next((i for i in self.items if i["id"] == ident), None)

    def _put(self, item: dict) -> None:
        old = self.find(item["id"])
        if old:
            self.items.remove(old)
            item["pinned"] = old["pinned"]
        self.items.insert(0, item)
        for extra in [i for i in self.items if not i["pinned"]][self.limit:]:
            self.items.remove(extra)
        room = MAX_PICTURES
        for i in [i for i in self.items if i["kind"] == "image" and not i["pinned"]]:
            f = self.picture(i)
            room -= f.stat().st_size if f else 0
            if room < 0:
                self.items.remove(i)
        self._save()

    def add(self, text: str) -> bool:
        if not text.strip() or len(text) > MAX_ITEM:
            return False
        self._put({"id": identity("text", text.encode()), "kind": kind_of(text), "text": text, "pinned": False, "time": time.time(), "type": "", "size": [0, 0]})
        return True

    def add_picture(self, data: bytes, mime: str) -> bool:
        if not data or len(data) > MAX_PICTURE or mime not in PICTURES:
            return False
        ident = identity("image", data)
        paths.atomic_write(self.folder / f"{ident}.picture", data)
        self._put({"id": ident, "kind": "image", "text": "", "pinned": False, "time": time.time(), "type": mime, "size": list(picture_size(data))})
        return True

    def add_files(self, files: list[str]) -> bool:
        files = files[:200]
        if not files:
            return False
        self._put({"id": identity("files", "\n".join(files).encode()), "kind": "files", "text": "\n".join(Path(f).name for f in files), "files": files, "pinned": False, "time": time.time(),
                   "type": "", "size": [0, 0]})
        return True

    def take(self, mime: str, data: bytes) -> bool:
        """Something was copied: `data` in the format that `choose` picked."""
        if mime.startswith("image/"):
            return self.add_picture(data, mime)
        text = data.decode("utf-8", "replace")
        if mime in ("text/uri-list", "x-special/gnome-copied-files"):
            files = files_of(text)
            if files:
                return self.add_files(files)
            text = "\n".join(line for line in text.splitlines() if line and not line.startswith("#"))
        return self.add(text)

    def content(self, item: dict) -> tuple[str, bytes]:
        """An entry as (format, data), to be put back on the clipboard."""
        if item["kind"] == "image":
            f = self.picture(item)
            if f is None:
                raise OSError("the picture is no longer there")
            return item["type"] or "image/png", f.read_bytes()
        if item["kind"] == "files":
            return "text/uri-list", uris_of(item["files"]).encode()
        return "text/plain;charset=utf-8", item["text"].encode()

    def toggle_pin(self, ident: str) -> None:
        i = self.find(ident)
        if i is None:
            return
        i["pinned"] = not i["pinned"]
        f = self.picture(i) if i["kind"] == "image" else None
        if f and i["pinned"] and f.parent != self.keep:
            paths.atomic_write(self.keep / f.name, f.read_bytes())
        elif f and not i["pinned"] and f.parent != self.folder:
            paths.atomic_write(self.folder / f.name, f.read_bytes())
        self._save()

    def remove(self, ident: str) -> None:
        self.items = [i for i in self.items if i["id"] != ident]
        self._save()

    def clear(self) -> None:
        self.items = [i for i in self.items if i["pinned"]]
        self._save()

    def search(self, query: str, kind: str = "") -> list[dict]:
        q = query.casefold()
        found = [i for i in self.items if (not kind or i["kind"] == kind) and (q in i["text"].casefold() or i["kind"] == "image" and q and q in "picture image")]
        return sorted(found, key=lambda i: not i["pinned"])
