"""Focus: which notifications may interrupt, for how long, and which applications wait meanwhile.

`notifications.dnd` is on while a focus runs; `focus.mode` says which one. The rules are plain functions here, so that the
desktop, Settings and the tests ask the same question and get the same answer.
"""
from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field

MODES = {  # id -> name, icon, what it is for
    "dnd": ("Do not disturb", "notifications-disabled-symbolic", "Only urgent messages come through"),
    "work": ("Work", "x-office-document-symbolic", "For the job: choose who may still reach you"),
    "study": ("Study", "accessories-dictionary-symbolic", "For lessons and exams"),
    "play": ("Games and films", "applications-games-symbolic", "Nothing pops up over the picture"),
}
LENGTHS = [(25, "25 min"), (60, "1 hour"), (120, "2 hours"), (0, "Until I stop")]
RULES = {"all": "Show", "quiet": "Silent", "off": "Off"}
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
URGENT = 2


def app_key(app: str, desktop: str = "") -> str:
    """One name for an application, however it introduces itself."""
    return (desktop.removesuffix(".desktop") or app or "Application").strip().casefold()[:100]


@dataclass
class Mode:
    """What the person chose for one kind of focus."""
    id: str
    allow: list[str] = field(default_factory=list)        # app keys whose messages still appear
    pause: list[str] = field(default_factory=list)        # desktop ids of applications that wait until it is over

    @property
    def name(self) -> str:
        return MODES[self.id][0]

    @property
    def icon(self) -> str:
        return MODES[self.id][1]


def mode(settings, ident: str = "") -> Mode:
    ident = ident or settings.get("focus.mode")
    ident = ident if ident in MODES else "dnd"
    own = settings.get("focus.modes").get(ident)
    own = own if isinstance(own, dict) else {}

    def words(key):
        return [w for w in own.get(key, []) if isinstance(w, str)] if isinstance(own.get(key, []), list) else []
    return Mode(ident, words("allow"), words("pause"))


def change(settings, ident: str, allow: list[str] | None = None, pause: list[str] | None = None) -> None:
    now, every = mode(settings, ident), settings.get("focus.modes")
    every[ident] = {"allow": now.allow if allow is None else allow, "pause": now.pause if pause is None else pause}
    settings.set("focus.modes", every)


def rule(settings, key: str) -> str:
    found = settings.get("notifications.rules").get(key, "all")
    return found if found in RULES else "all"


def set_rule(settings, key: str, value: str) -> None:
    every = settings.get("notifications.rules")
    every.pop(key, None)
    if value != "all":
        every[key] = value
    settings.set("notifications.rules", every)


def verdict(settings, key: str, urgency: int, own: bool = False, fullscreen: bool = False) -> str:
    """What becomes of a message: "show" it, keep it "quiet"ly in the list, or "drop" it.
    `own`: from Ashref OS itself; its messages can be made silent, not switched off."""
    r = rule(settings, key)
    if r == "off" and not own:
        return "drop"
    if urgency >= URGENT:
        return "show"
    if r != "all":
        return "quiet"
    if settings.get("notifications.dnd"):
        return "show" if key in mode(settings).allow else "quiet"
    return "quiet" if fullscreen and settings.get("focus.fullscreen") else "show"


def paused(settings, desktop_id: str) -> bool:
    return bool(settings.get("notifications.dnd")) and desktop_id in mode(settings).pause


def begin(settings, ident: str, minutes: int = 0, until: float = 0.0) -> None:
    settings.update({"focus.mode": ident if ident in MODES else "dnd", "focus.until": time.time() + minutes * 60 if minutes else float(until), "notifications.dnd": True})


def end(settings) -> None:
    settings.update({"notifications.dnd": False, "focus.until": 0.0})


def left(settings, now: float | None = None) -> str:
    """How long it still takes, in words; "" when it has no end or none runs."""
    until = settings.get("focus.until")
    if not settings.get("notifications.dnd") or not until:
        return ""
    minutes = max(1, round((until - (time.time() if now is None else now)) / 60))
    return f"{minutes} min left" if minutes < 100 else f"until {time.strftime('%H:%M', time.localtime(until))}"


# -- the timetable
def minutes_of(text: str) -> int:
    try:
        h, m = text.split(":")
        h, m = int(h), int(m)
    except (ValueError, AttributeError):
        raise ValueError("a time looks like 08:30") from None
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError("a time looks like 08:30")
    return h * 60 + m


def due(schedule: list, now: dt.datetime) -> tuple[str, dt.datetime, str] | None:
    """The entry of the timetable that is in force: (mode, its end, a name for this very occasion). An entry may run past midnight."""
    for n, e in enumerate(schedule):
        try:
            if not e.get("on", True) or e["mode"] not in MODES:
                continue
            start, stop, days = minutes_of(e["from"]), minutes_of(e["to"]), e["days"]
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        length = (stop - start) % 1440 or 1440
        for back in (0, 1):                               # begun today, or yesterday and not over yet
            day = (now - dt.timedelta(days=back)).replace(hour=0, minute=0, second=0, microsecond=0)
            first = day + dt.timedelta(minutes=start)
            last = first + dt.timedelta(minutes=length)
            if day.weekday() in days and first <= now < last:
                return e["mode"], last, f"{n}:{first:%Y-%m-%dT%H:%M}:{e['to']}"
    return None


def words_of(days: list[int]) -> str:
    days = sorted(set(days))
    if len(days) == 7:
        return "Every day"
    if days == [0, 1, 2, 3, 4]:
        return "Monday to Friday"
    return ", ".join(DAYS[d] for d in days) or "Never"


# -- the list
def groups(notes: list) -> list[tuple[str, list]]:
    """The messages by application: the one with the newest message first, and in each the newest first."""
    out: dict[str, list] = {}
    for n in notes:
        out.setdefault(n.key, []).append(n)
    return sorted(out.items(), key=lambda g: (-max(n.urgency >= URGENT for n in g[1]), -g[1][0].created))


def summary(held: list) -> tuple[str, str]:
    """What was kept back, for the message at the end."""
    counts: dict[str, int] = {}
    for n in held:
        counts[n.app or "Application"] = counts.get(n.app or "Application", 0) + 1
    total = sum(counts.values())
    names = sorted(counts, key=lambda a: -counts[a])
    lines = ", ".join(f"{a} ({counts[a]})" if counts[a] > 1 else a for a in names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
    return f"{total} message{'' if total == 1 else 's'} while you were focused", lines
