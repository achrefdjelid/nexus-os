"""Clock: the time in other places, alarms and timers that ring even when this window is closed, and a stopwatch.

Alarms and timers are the desktop's reminders (nexus.core.reminders): the shell shows them when they are due, also after
signing out and in again. The computer must be on: nothing here wakes it from sleep.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import subprocess
import sys
import time
import zoneinfo
from pathlib import Path

from ..core import paths, theme
from ..core.reminders import Reminders, spoken
from ..core.ui import Adw, GLib, Gtk, NexusApp, box, button, label

CITIES = paths.CONFIG / "cities.json"
START = ["Africa/Algiers", "Europe/Paris", "Asia/Riyadh", "America/New_York"]


def city(zone: str) -> str:
    return zone.rsplit("/", 1)[-1].replace("_", " ")


def difference(zone: str, now: dt.datetime | None = None) -> str:
    """How far another place's clock is from this one: 'Same time', '2 hours ahead, tomorrow'."""
    here = (now or dt.datetime.now()).astimezone()
    there = here.astimezone(zoneinfo.ZoneInfo(zone))
    minutes = round((there.utcoffset() - here.utcoffset()).total_seconds() / 60)
    if not minutes:
        return "Same time"
    h, m = divmod(abs(minutes), 60)
    text = " ".join(p for p in (f"{h} hour{'' if h == 1 else 's'}" if h else "", f"{m} minutes" if m else "") if p) + (" ahead" if minutes > 0 else " behind")
    days = (there.date() - here.date()).days
    return text + (", tomorrow" if days > 0 else ", yesterday" if days < 0 else "")


def seconds_until(hour: int, minute: int, now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now()
    at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if at <= now:
        at += dt.timedelta(days=1)
    return max(1, round((at - now).total_seconds()))


def tell_shell():
    subprocess.Popen(["busctl", "--user", "call", "org.nexusos.Shell", "/org/nexusos/Shell", "org.nexusos.Shell", "Do", "s", "reminders"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Dial(Gtk.DrawingArea):
    """A clock face with hands, or a ring that empties."""

    def __init__(self, app, size: int, value=None):
        super().__init__(content_width=size, content_height=size, halign=Gtk.Align.CENTER)
        self.app, self.value = app, value
        self.set_draw_func(self.draw)

    def draw(self, _a, cr, w, h):
        s = self.app.settings
        t = theme.tokens(s.get("appearance.scheme"), s.get("appearance.accent"), s.get("appearance.high_contrast"))
        rgb = lambda k: tuple(int(t[k][i:i + 2], 16) / 255 for i in (1, 3, 5))  # noqa: E731
        r = min(w, h) / 2 - 6
        cr.translate(w / 2, h / 2)
        cr.set_line_cap(1)
        if self.value is not None:
            cr.set_line_width(10)
            cr.set_source_rgba(*rgb("dim"), 0.22)
            cr.arc(0, 0, r - 6, 0, 2 * math.pi)
            cr.stroke()
            cr.set_source_rgb(*rgb("accent"))
            part = max(0.0, min(1.0, self.value()))
            if part > 0:
                cr.arc(0, 0, r - 6, -math.pi / 2, -math.pi / 2 + 2 * math.pi * part)
                cr.stroke()
            return
        now = dt.datetime.now()
        for i in range(60):
            a, big = i * math.pi / 30, i % 5 == 0
            cr.set_source_rgba(*rgb("accent-text" if i % 15 == 0 else "dim"), 1 if big else 0.45)
            cr.set_line_width(3 if big else 1.2)
            cr.move_to(math.sin(a) * r, -math.cos(a) * r)
            cr.line_to(math.sin(a) * (r - (10 if big else 5)), -math.cos(a) * (r - (10 if big else 5)))
            cr.stroke()
        second = now.second + now.microsecond / 1e6
        for a, length, width, color in (((now.hour % 12 + now.minute / 60) * math.pi / 6, 0.52, 6, "fg"), ((now.minute + second / 60) * math.pi / 30, 0.76, 4, "fg"), (now.second * math.pi / 30, 0.84, 1.8, "accent-text")):
            cr.set_source_rgb(*rgb(color))
            cr.set_line_width(width)
            cr.move_to(0, 0)
            cr.line_to(math.sin(a) * r * length, -math.cos(a) * r * length)
            cr.stroke()
        cr.arc(0, 0, 5, 0, 2 * math.pi)
        cr.fill()


class Clock(NexusApp):
    name = "Clock"
    size = (760, 660)

    def build(self):
        self.reminders = Reminders()
        self.lap_start = self.lap_kept = 0.0
        self.laps: list[float] = []
        self.watched: dict[int, tuple[float, int]] = {}
        self.stack = Adw.ViewStack(vexpand=True)
        for ident, title, icon, make in (("world", "Clock", "preferences-system-time-symbolic", self.world), ("alarm", "Alarms", "alarm-symbolic", self.alarms),
                                         ("timer", "Timer", "document-open-recent-symbolic", self.timer), ("watch", "Stopwatch", "media-playback-start-symbolic", self.stopwatch)):
            self.stack.add_titled_with_icon(Gtk.ScrolledWindow(child=Adw.Clamp(child=make(), maximum_size=560, margin_top=20, margin_bottom=24, margin_start=16, margin_end=16),
                                                               hscrollbar_policy=Gtk.PolicyType.NEVER), ident, title, icon)
        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        w = self.window(self.stack, header)
        self.fill_reminders()
        GLib.timeout_add(1000, self.tick)
        self.tick()
        return w

    # -- places
    def world(self):
        self.dial = Dial(self, 210)
        self.now, self.date = label("", "clock-now", xalign=0.5), label("", "dim", xalign=0.5)
        self.places = Adw.PreferencesGroup(title="Other places")
        add = button("list-add-symbolic", label="Add", css=("flat",), click=self.add_city)
        self.places.set_header_suffix(add)
        self.place_rows: list = []
        try:
            self.zones = [z for z in json.loads(CITIES.read_text()) if z in zoneinfo.available_timezones()]
        except (OSError, ValueError, TypeError):
            self.zones = [z for z in START if difference(z) != "Same time"]
        self.show_places()
        return box(self.dial, self.now, self.date, self.places, vertical=True, spacing=10)

    def show_places(self):
        for r, _z, _l in self.place_rows:
            self.places.remove(r)
        self.place_rows = []
        for z in self.zones:
            row, when = Adw.ActionRow(title=GLib.markup_escape_text(city(z))), label("", "clock-place")
            row.add_suffix(when)
            b = button("list-remove-symbolic", tip="Remove", css=("flat",), click=lambda z=z: self.keep_cities([x for x in self.zones if x != z]))
            b.set_valign(Gtk.Align.CENTER)
            row.add_suffix(b)
            self.places.add(row)
            self.place_rows.append((row, z, when))
        if not self.zones:
            row = Adw.ActionRow(title="Add a city to see its time")
            self.places.add(row)
            self.place_rows.append((row, "", None))
        self.tick_places()

    def keep_cities(self, zones):
        self.zones = zones
        paths.ensure(CITIES.parent)
        paths.atomic_write(CITIES, json.dumps(zones))
        self.show_places()

    def add_city(self):
        zones = sorted((z for z in zoneinfo.available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/", "US/", "posix", "right", "Canada/", "Mexico/", "Brazil/", "Chile/")) and z not in self.zones), key=city)
        entry = Gtk.SearchEntry(placeholder_text="Search for a city")
        rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        d = Adw.Dialog(title="Add a city", content_width=420, content_height=520)
        for z in zones:
            r = Adw.ActionRow(title=GLib.markup_escape_text(city(z)), subtitle=z.split("/")[0], activatable=True)
            r.zone = z
            r.connect("activated", lambda r: (self.keep_cities([*self.zones, r.zone]), d.close()))
            rows.append(r)
        rows.set_filter_func(lambda r: entry.get_text().casefold() in r.zone.casefold().replace("_", " "))
        entry.connect("search-changed", lambda *_: rows.invalidate_filter())
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box(rows, vertical=True, margin_start=14, margin_end=14, margin_bottom=14), hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        view.add_top_bar(Adw.HeaderBar())
        view.add_top_bar(box(entry, margin_start=14, margin_end=14, margin_bottom=10))
        entry.set_hexpand(True)
        d.set_child(view)
        d.present(self.get_active_window())
        entry.grab_focus()

    def tick_places(self):
        fmt = "%H:%M" if self.settings.get("panel.clock_24h") else "%-I:%M %p"
        for row, z, when in self.place_rows:
            if z:
                when.set_label(dt.datetime.now(zoneinfo.ZoneInfo(z)).strftime(fmt))
                row.set_subtitle(difference(z))

    # -- alarms and timers
    def alarms(self):
        self.hour, self.minute = (Gtk.SpinButton.new_with_range(0, n, 1) for n in (23, 59))
        soon = dt.datetime.now() + dt.timedelta(hours=1)
        for spin, value in ((self.hour, soon.hour), (self.minute, 0)):
            spin.set_orientation(Gtk.Orientation.VERTICAL)
            spin.set_value(value)
            spin.set_wrap(True)
            spin.add_css_class("clock-spin")
            spin.connect("output", lambda s: (s.set_text(f"{int(s.get_value()):02d}"), True)[1])
        self.what = Gtk.Entry(placeholder_text="What for? (optional)", max_length=120)
        go = button(label="Set alarm", css=("suggested-action", "pill"), click=lambda: self.add(seconds_until(int(self.hour.get_value()), int(self.minute.get_value())), self.what.get_text() or f"Alarm {int(self.hour.get_value()):02d}:{int(self.minute.get_value()):02d}"))
        go.set_halign(Gtk.Align.CENTER)
        self.set_group = Adw.PreferencesGroup(title="Waiting", description="They also ring while this window is closed. The computer has to be on.")
        self.set_rows: list = []
        return box(box(self.hour, label(":", "clock-now"), self.minute, spacing=10, halign=Gtk.Align.CENTER), self.what, go, self.set_group, vertical=True, spacing=16)

    def timer(self):
        self.minutes = Gtk.SpinButton.new_with_range(1, 600, 1)
        self.minutes.set_value(10)
        self.minutes.set_valign(Gtk.Align.CENTER)
        quick = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6, min_children_per_line=3, column_spacing=8, row_spacing=8, homogeneous=True)
        for m in (1, 3, 5, 10, 25, 60):
            quick.append(button(label=f"{m} min", click=lambda m=m: self.start_timer(m)))
        start = button(label="Start", css=("suggested-action",), click=lambda: self.start_timer(int(self.minutes.get_value())))
        start.set_valign(Gtk.Align.CENTER)
        own = Adw.ActionRow(title="Minutes")
        own.add_suffix(self.minutes)
        own.add_suffix(start)
        group = Adw.PreferencesGroup()
        group.add(own)
        self.ring = Dial(self, 230, self.part_left)
        self.left = label("", "clock-now", xalign=0.5, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        over = Gtk.Overlay(child=self.ring, halign=Gtk.Align.CENTER)
        over.add_overlay(self.left)
        self.b_stop = button(label="Stop", css=("pill",), click=self.stop_timer)
        self.b_stop.set_halign(Gtk.Align.CENTER)
        return box(over, self.b_stop, quick, group, vertical=True, spacing=18)

    def newest(self) -> tuple[dict, int] | None:
        """The timer that ends next, with its whole length."""
        items = [r for r in self.reminders.load() if r["id"] in self.watched]
        return (items[0], self.watched[items[0]["id"]][1]) if items else None

    def part_left(self) -> float:
        n = self.newest()
        return (n[0]["due"] - time.time()) / n[1] if n else 0

    def start_timer(self, minutes: int):
        item = self.add(minutes * 60, f"Timer: {spoken(minutes * 60)}", quiet=True)
        if item:
            self.watched[item["id"]] = (time.time(), minutes * 60)
        self.tick()

    def stop_timer(self):
        if n := self.newest():
            self.reminders.remove(n[0]["id"])
            tell_shell()
        self.fill_reminders()
        self.tick()

    def add(self, seconds: int, text: str, quiet: bool = False):
        try:
            item = self.reminders.add(seconds, text)
        except (ValueError, OSError) as e:
            self.error("It wasn't set", e)
            return None
        tell_shell()
        self.what.set_text("")
        self.fill_reminders()
        if not quiet:
            self.toast(f"Rings in {spoken(max(60, round(seconds / 60) * 60))}")
        return item

    def fill_reminders(self):
        for r in self.set_rows:
            self.set_group.remove(r)
        self.set_rows = []
        self.known = self.reminders.load()
        for item in self.known:
            at = dt.datetime.fromtimestamp(item["due"])
            day = "" if at.date() == dt.date.today() else "Tomorrow, " if at.date() == dt.date.today() + dt.timedelta(days=1) else at.strftime("%-d %B, ")
            row = Adw.ActionRow(title=GLib.markup_escape_text(item["text"]), subtitle=day + at.strftime("%H:%M"))
            b = button("user-trash-symbolic", tip="Cancel", css=("flat",), click=lambda i=item["id"]: (self.reminders.remove(i), tell_shell(), self.fill_reminders()))
            b.set_valign(Gtk.Align.CENTER)
            row.add_suffix(b)
            self.set_rows.append(row)
        for r in self.set_rows or [Adw.ActionRow(title="Nothing is set")]:
            if r not in self.set_rows:
                self.set_rows.append(r)
            self.set_group.add(r)

    # -- stopwatch
    def stopwatch(self):
        self.count = label("00:00.0", "clock-count", xalign=0.5)
        self.b_run = button(label="Start", css=("suggested-action", "pill"), click=self.run_watch)
        self.b_lap = button(label="Lap", css=("pill",), click=self.lap)
        self.b_lap.set_sensitive(False)
        self.lap_group = Adw.PreferencesGroup()
        self.lap_rows: list = []
        return box(self.count, box(self.b_run, self.b_lap, spacing=10, halign=Gtk.Align.CENTER), self.lap_group, vertical=True, spacing=18)

    def elapsed(self) -> float:
        return self.lap_kept + (time.monotonic() - self.lap_start if self.lap_start else 0)

    @staticmethod
    def shown(seconds: float) -> str:
        m, s = divmod(seconds, 60)
        h, m = divmod(int(m), 60)
        return (f"{h}:" if h else "") + f"{m:02d}:{int(s):02d}.{int(s * 10) % 10}"

    def run_watch(self):
        if self.lap_start:
            self.lap_kept, self.lap_start = self.elapsed(), 0.0
        else:
            self.lap_start = time.monotonic()
            GLib.timeout_add(100, self.tick_watch)
        self.b_run.set_label("Pause" if self.lap_start else "Continue")
        self.b_lap.set_label("Lap" if self.lap_start else "Reset")
        self.b_lap.set_sensitive(True)

    def lap(self):
        if self.lap_start:
            total = self.elapsed()
            row = Adw.ActionRow(title=f"Lap {len(self.laps) + 1}", subtitle=f"Total {self.shown(total)}")
            row.add_suffix(label(self.shown(total - (self.laps[-1] if self.laps else 0)), "clock-place"))
            self.laps.append(total)
            self.lap_rows.append(row)
            self.lap_group.add(row)
            return
        for r in self.lap_rows:
            self.lap_group.remove(r)
        self.lap_kept, self.laps, self.lap_rows = 0.0, [], []
        self.b_run.set_label("Start")
        self.b_lap.set_sensitive(False)
        self.count.set_label(self.shown(0))

    def tick_watch(self) -> bool:
        self.count.set_label(self.shown(self.elapsed()))
        return bool(self.lap_start)

    # -- every second
    def tick(self) -> bool:
        now = dt.datetime.now()
        self.now.set_label(now.strftime("%H:%M:%S" if self.settings.get("panel.clock_24h") else "%-I:%M:%S %p"))
        self.date.set_label(now.strftime("%A, %-d %B %Y"))
        self.dial.queue_draw()
        self.ring.queue_draw()
        n = self.newest()
        left = math.ceil(n[0]["due"] - time.time()) if n else 0
        h, rest = divmod(max(0, left), 3600)
        self.left.set_label((f"{h}:" if h else "") + f"{rest // 60:02d}:{rest % 60:02d}" if n else "00:00")
        self.b_stop.set_sensitive(n is not None)
        if now.second % 10 == 0:
            self.tick_places()
        if self.reminders.load() != self.known:         # the desktop has shown one, or the assistant added one
            self.fill_reminders()
        return True


def main() -> int:
    return Clock().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
