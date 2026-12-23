"""Calendar storage. Events live in a standard iCalendar file, so other programs can read them."""
from __future__ import annotations

import datetime as dt
import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

import icalendar
from dateutil.rrule import rrulestr

from . import paths

log = logging.getLogger("ashref.calendar")
REPEATS = {"": "Never", "DAILY": "Every day", "WEEKLY": "Every week", "MONTHLY": "Every month", "YEARLY": "Every year"}


@dataclass
class Event:
    uid: str
    title: str
    start: dt.datetime
    end: dt.datetime
    all_day: bool = False
    notes: str = ""
    repeat: str = ""


def _local(value) -> dt.datetime:
    if isinstance(value, dt.datetime):
        return value.astimezone().replace(tzinfo=None) if value.tzinfo else value
    return dt.datetime.combine(value, dt.time())


class Calendar:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else paths.DATA / "calendar.ics"
        self.events: dict[str, Event] = {}
        self.error = ""
        if self.path.exists():
            try:
                self.events = {e.uid: e for e in self.parse(self.path.read_bytes())}
            except (ValueError, OSError) as e:
                keep = self.path.with_suffix(f".damaged-{dt.datetime.now():%Y%m%d%H%M%S}.ics")
                self.path.rename(keep)
                self.error = f"The calendar file was damaged. It was kept as {keep.name}."
                log.error("%s (%s)", self.error, e)

    @staticmethod
    def parse(data: bytes) -> list[Event]:
        out = []
        for c in icalendar.Calendar.from_ical(data).walk("VEVENT"):
            if "DTSTART" not in c:
                continue
            raw = c["DTSTART"].dt
            all_day = not isinstance(raw, dt.datetime)
            start = _local(raw)
            if "DTEND" in c:
                end = _local(c["DTEND"].dt)
            elif "DURATION" in c:
                end = start + c["DURATION"].dt
            else:
                end = start + (dt.timedelta(days=1) if all_day else dt.timedelta(hours=1))
            repeat = c["RRULE"].to_ical().decode() if "RRULE" in c else ""
            out.append(Event(str(c.get("UID") or uuid.uuid4()), str(c.get("SUMMARY", "Untitled")), start, end, all_day,
                             str(c.get("DESCRIPTION", "")), repeat.removeprefix("FREQ=") if repeat.count("=") == 1 else repeat))
        return out

    def dump(self) -> bytes:
        cal = icalendar.Calendar()
        cal.add("prodid", "-//Ashref OS//Calendar//EN")
        cal.add("version", "2.0")
        for e in self.events.values():
            c = icalendar.Event()
            c.add("uid", e.uid)
            c.add("dtstamp", dt.datetime.now(dt.timezone.utc))
            c.add("summary", e.title)
            c.add("dtstart", e.start.date() if e.all_day else e.start)
            c.add("dtend", e.end.date() if e.all_day else e.end)
            if e.notes:
                c.add("description", e.notes)
            if e.repeat:
                rule = e.repeat if "=" in e.repeat else f"FREQ={e.repeat}"
                c.add("rrule", icalendar.vRecur.from_ical(rule))
            cal.add_component(c)
        return cal.to_ical()

    def save(self) -> None:
        paths.atomic_write(self.path, self.dump())

    def put(self, title, start, end, all_day=False, notes="", repeat="", uid=None) -> Event:
        if not title.strip():
            raise ValueError("Give the event a title.")
        if all_day:
            start = dt.datetime.combine(start.date(), dt.time())
            end = max(dt.datetime.combine(end.date(), dt.time()), start + dt.timedelta(days=1))
        elif end <= start:
            raise ValueError("The event must end after it starts.")
        e = Event(uid or f"{uuid.uuid4()}@ashref", title.strip(), start, end, all_day, notes, repeat)
        self.events[e.uid] = e
        self.save()
        return e

    def remove(self, uid: str) -> None:
        self.events.pop(uid, None)
        self.save()

    def merge(self, data: bytes) -> int:
        try:
            new = self.parse(data)
        except ValueError as e:
            raise ValueError("This isn't a valid iCalendar file.") from e
        self.events |= {e.uid: e for e in new}
        self.save()
        return len(new)

    def between(self, first: dt.datetime, last: dt.datetime) -> list[tuple[dt.datetime, Event]]:
        """Occurrences that overlap [first, last), repeats expanded, in order."""
        out = []
        for e in self.events.values():
            length = e.end - e.start
            if not e.repeat:
                if e.start < last and e.end > first:
                    out.append((e.start, e))
                continue
            rule = e.repeat if "=" in e.repeat else f"FREQ={e.repeat}"
            try:
                naive = ";".join(p.rstrip("Z") if p.startswith("UNTIL=") else p for p in rule.split(";"))
                out += [(s, e) for s in rrulestr(naive, dtstart=e.start).between(first - length, last, inc=True)
                        if s < last and s + length > first]
            except (ValueError, TypeError):
                log.warning("cannot expand repeat rule %r", rule)
                if e.start < last and e.end > first:
                    out.append((e.start, e))
        return sorted(out, key=lambda x: (x[0], x[1].title))
