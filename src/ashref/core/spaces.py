"""Workspaces of one's own: what belongs to a job, a course or a hobby, kept together (ashref.apps.workspace).

A space has applications, files and web pages that open with one press on a desktop of its own, a list of tasks, notes, and a focus
timer. Three files: what a space is (written by the application), how long was spent in each (written by the shell, once a minute),
and what is open at the moment (written by the shell; it lasts until the person signs out)."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import paths

KEEP = 70          # days of time that are remembered
ICONS = {"work": "ashref-work-symbolic", "study": "ashref-study-symbolic", "create": "ashref-create-symbolic", "home": "ashref-home-symbolic", "code": "ashref-code-symbolic", "star": "ashref-star-symbolic"}
# name, what it is for, icon, colour, applications (the first one of each group that is installed), minutes of focus and of rest, quiet
KINDS = {
    "work": ("Work", "Mail, papers and meetings", "work", 0, ("BROWSER", "org.ashrefos.Calendar", "org.ashrefos.Files"), 50, 10, False),
    "study": ("Study", "Courses, reading and exercises", "study", 1, ("BROWSER", "org.ashrefos.Notes", "org.ashrefos.Files"), 25, 5, True),
    "create": ("Projects", "Things you make, step by step", "create", 2, ("BROWSER", "org.ashrefos.Files", "org.ashrefos.Images"), 45, 10, True),
    "home": ("Personal", "Everything that is only yours", "home", 3, ("BROWSER", "org.ashrefos.Media"), 25, 5, False),
}


@dataclass
class Space:
    id: str
    name: str
    kind: str = "work"
    icon: str = "work"
    hue: int = 0
    desk: int = 2                    # the desktop it opens on, counted from 1
    apps: list = field(default_factory=list)      # desktop file names
    files: list = field(default_factory=list)
    sites: list = field(default_factory=list)
    tasks: list = field(default_factory=list)     # {"text": …, "done": …}
    note: str = ""
    quiet: bool = False              # do not disturb while one is there
    focus: int = 25
    rest: int = 5

    @property
    def sign(self) -> str:
        return ICONS.get(self.icon, ICONS["work"])

    @property
    def left(self) -> int:
        return sum(not t["done"] for t in self.tasks)


def site(text: str) -> str:
    """An address of the web as it was typed, or "" when it is none."""
    text = text.strip()
    if re.match(r"[a-z][a-z0-9+.-]*:", text, re.I) and not re.match(r"[\w.-]+:\d+(/|$)", text):
        return text if re.match(r"https?://[^\s/]+", text, re.I) and " " not in text else ""
    host = text.split("/", 1)[0].split(":", 1)[0]
    return "https://" + text if " " not in text and re.fullmatch(r"[\w-]+(\.[\w-]+)+", host) else ""


def _clean(raw) -> Space | None:
    """A space from the file; whatever is missing or damaged in it gets its usual value."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not re.fullmatch(r"[a-z0-9]{4,40}", raw["id"]):
        return None
    s, plain = Space(raw["id"], "Space"), Space("", "")
    for key, usual in asdict(plain).items():
        value = raw.get(key)
        if key != "id" and type(value) is type(usual):
            setattr(s, key, value)
    s.name = " ".join(s.name.split())[:40] or "Space"
    s.desk, s.focus, s.rest, s.hue = min(9, max(1, s.desk)), min(180, max(1, s.focus)), min(60, max(1, s.rest)), s.hue % 4
    s.apps, s.files, s.sites = ([x for x in v if isinstance(x, str) and x] for v in (s.apps, s.files, s.sites))
    s.sites = [x for x in s.sites if site(x) == x]
    s.tasks = [{"text": t["text"][:300], "done": bool(t.get("done"))} for t in s.tasks if isinstance(t, dict) and isinstance(t.get("text"), str) and t["text"].strip()]
    return s


class Spaces:
    """The spaces of this account, in the order they were made."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else paths.DATA / "spaces.json"

    def load(self) -> list[Space]:
        try:
            raw = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return []
        return [s for s in map(_clean, raw) if s] if isinstance(raw, list) else []

    def get(self, ident: str) -> Space | None:
        return next((s for s in self.load() if s.id == ident), None)

    def find(self, name: str) -> Space | None:
        """By its name, or by the kind of thing it is for."""
        want, all_ = name.strip().casefold(), self.load()
        return next((s for s in all_ if s.name.casefold() == want), None) or next((s for s in all_ if s.kind == want), None) \
            or next((s for s in all_ if want and want in s.name.casefold()), None)

    def write(self, items: list[Space]) -> None:
        paths.ensure(self.path.parent)
        paths.atomic_write(self.path, json.dumps([asdict(s) for s in items], indent=1, ensure_ascii=False))

    def save(self, space: Space) -> None:
        items = self.load()
        self.write([space if s.id == space.id else s for s in items] if any(s.id == space.id for s in items) else [*items, space])

    def remove(self, ident: str) -> None:
        self.write([s for s in self.load() if s.id != ident])

    def new(self, kind: str, name: str = "", desks: int = 4, installed=lambda app: app, browser: str = "", folder: Path | None = None) -> Space:
        """`installed` gives the desktop file name of an application, or nothing. It gets the first desktop that no other space
        uses; the first of all stays free for everything else."""
        title, _about, icon, hue, apps, focus, rest, quiet = KINDS[kind]
        used = {s.desk for s in self.load()}
        desk = next((n for n in range(2, max(2, desks) + 1) if n not in used), min(2, max(1, desks)))
        wanted = [installed(browser if a == "BROWSER" else a) for a in apps]
        space = Space(uuid.uuid4().hex[:12], " ".join(name.split())[:40] or title, kind, icon, hue, desk, [a for a in dict.fromkeys(wanted) if a], quiet=quiet, focus=focus, rest=rest)
        if folder is not None:
            space.files.append(str(folder))
        self.save(space)
        return space


# -- time, per space and day
def _times() -> Path:
    return paths.DATA / "spaces-time.json"


def read_time(path: Path | None = None) -> dict[str, dict[str, int]]:
    try:
        raw = json.loads((path or _times()).read_text("utf-8"))
        return {str(i): {str(dt.date.fromisoformat(d)): min(1440, max(0, int(m))) for d, m in days.items()} for i, days in raw.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def add_time(ident: str, minutes: int = 1, today: dt.date | None = None, path: Path | None = None) -> None:
    today, all_ = today or dt.date.today(), read_time(path)
    days = all_.setdefault(ident, {})
    days[str(today)] = min(1440, days.get(str(today), 0) + minutes)
    oldest = str(today - dt.timedelta(days=KEEP))
    target = path or _times()
    paths.ensure(target.parent)
    paths.atomic_write(target, json.dumps({i: {d: m for d, m in sorted(v.items()) if d > oldest} for i, v in all_.items()}))


def week(ident: str, today: dt.date | None = None, path: Path | None = None) -> list[tuple[dt.date, int]]:
    """Monday to Sunday of this week with the minutes of each day."""
    today, days = today or dt.date.today(), read_time(path).get(ident, {})
    first = today - dt.timedelta(days=today.weekday())
    return [(d, days.get(str(d), 0)) for d in (first + dt.timedelta(days=i) for i in range(7))]


def spoken(minutes: int) -> str:
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 and minutes % 60 else f"{minutes // 60} h" if minutes >= 60 else f"{minutes} min"


# -- what is open now
def now_file() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or paths.CACHE) / "ashref-spaces.json"


def read_now(path: Path | None = None) -> dict:
    """{"open": [ids], "current": id or "", "timer": {"space", "kind", "until", "minutes"} or None, "before": quiet before}"""
    empty = {"open": [], "current": "", "timer": None, "before": None}
    try:
        raw = json.loads((path or now_file()).read_text("utf-8"))
        t = raw.get("timer")
        good = isinstance(t, dict) and isinstance(t.get("space"), str) and t.get("kind") in ("focus", "rest") and isinstance(t.get("until"), (int, float)) and isinstance(t.get("minutes"), int)
        return {"open": [str(i) for i in raw["open"]], "current": str(raw.get("current") or ""), "timer": t if good else None,
                "before": raw.get("before") if isinstance(raw.get("before"), bool) else None}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return empty


def desk_of(geometry: dict, current: int, width: int) -> int:
    """The desktop, counted from 1, on which most of a window lies. The compositor measures from the desktop in front."""
    return current + 1 + (geometry["x"] + geometry["width"] // 2) // max(1, width)
