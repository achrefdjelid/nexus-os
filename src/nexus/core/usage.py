"""How long the computer was in use, per day: a count of minutes in one small file. It never leaves this computer.

The shell adds a minute for every minute the desktop is unlocked. Settings > Desktop turns the count off and empties it."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import paths

KEEP = 70          # days


def file() -> Path:
    return paths.DATA / "usage.json"


def read(path: Path | None = None) -> dict[str, int]:
    """Minutes by date. A damaged file counts as an empty one."""
    try:
        raw = json.loads((path or file()).read_text("utf-8"))
        return {str(dt.date.fromisoformat(k)): min(1440, max(0, int(v))) for k, v in raw.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def add(minutes: int = 1, today: dt.date | None = None, path: Path | None = None) -> int:
    """Count some minutes for today; returns today's sum."""
    today, days = today or dt.date.today(), read(path)
    days[str(today)] = min(1440, days.get(str(today), 0) + minutes)
    oldest = str(today - dt.timedelta(days=KEEP))
    target = path or file()
    paths.ensure(target.parent)
    paths.atomic_write(target, json.dumps({k: v for k, v in sorted(days.items()) if k > oldest}))
    return days[str(today)]


def clear(path: Path | None = None) -> None:
    (path or file()).unlink(missing_ok=True)


def week(today: dt.date | None = None, back: int = 0, path: Path | None = None) -> list[tuple[dt.date, int]]:
    """Monday to Sunday of this week, or of a week further back, with the minutes of each day."""
    today, days = today or dt.date.today(), read(path)
    first = today - dt.timedelta(days=today.weekday() + 7 * back)
    return [(d, days.get(str(d), 0)) for d in (first + dt.timedelta(days=i) for i in range(7))]
