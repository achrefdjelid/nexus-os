"""The desktop's widgets. Each one is a function that returns the widget and, through `every`, keeps it up to date."""
from __future__ import annotations

import calendar as months
import datetime as dt
import math
import time
from collections import deque
from pathlib import Path

import psutil

from ..core import calendar, fileops, notes, theme, ui
from ..core.ui import Gdk, Gtk, Pango, box, label

WIDGETS = {"clock": ("Clock", "Hands, time and date"), "performance": ("Performance", "Processor and memory over the last minutes"),
           "storage": ("Storage", "How full the drive is"), "calendar": ("Calendar", "This month and what comes next"),
           "system": ("System load", "Processor, memory and disk as bars"), "agenda": ("Agenda", "Events of the next seven days"), "notes": ("Pinned note", "The note you pinned in Notes")}
WIDTH = 226


def rgb(color: str) -> tuple[float, float, float]:
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


class Drawing(Gtk.DrawingArea):
    """A drawing area whose function also gets the colours in use."""
    def __init__(self, shell, width: int, height: int, draw):
        super().__init__(content_width=width, content_height=height)
        self.shell = shell

        def paint(area, cr, w, h):
            s = shell.settings
            t = theme.tokens(s.get("appearance.scheme"), s.get("appearance.accent"), s.get("appearance.high_contrast"))
            fg = area.get_color()
            draw(cr, w, h, (fg.red, fg.green, fg.blue), rgb(t["accent-text"]), rgb(t["accent2"]))
        self.set_draw_func(paint)


def clock(desk) -> Gtk.Widget:
    def face(cr, w, h, fg, accent, _other):
        now = dt.datetime.now()
        r = min(w, h) / 2 - 2
        cr.translate(w / 2, h / 2)
        for i in range(60):
            a, big = math.tau * i / 60, i % 5 == 0
            cr.set_source_rgba(*(accent if i % 15 == 0 else fg), 0.95 if i % 15 == 0 else 0.55 if big else 0.18)
            cr.set_line_width(2.4 if big else 1.1)
            cr.move_to(math.sin(a) * (r - (8 if big else 4)), -math.cos(a) * (r - (8 if big else 4)))
            cr.line_to(math.sin(a) * r, -math.cos(a) * r)
            cr.stroke()
        cr.set_line_cap(1)
        for turn, length, width, color in ((now.hour % 12 / 12 + now.minute / 720, 0.5, 5, fg), (now.minute / 60 + now.second / 3600, 0.76, 3.4, fg)):
            a = math.tau * turn
            cr.set_source_rgba(*color, 0.96)
            cr.set_line_width(width)
            cr.move_to(-math.sin(a) * r * 0.10, math.cos(a) * r * 0.10)
            cr.line_to(math.sin(a) * r * length, -math.cos(a) * r * length)
            cr.stroke()
        cr.set_source_rgb(*accent)
        cr.arc(0, 0, 4.4, 0, math.tau)
        cr.fill()
    dial = Drawing(desk.shell, 92, 92, face)
    now, day, date = label(css="w-clock"), label(css="w-day"), label(css=("small", "dim"))

    def tick():
        now.set_label(time.strftime("%H:%M" if desk.shell.settings.get("panel.clock_24h") else "%-I:%M"))
        day.set_label(time.strftime("%A"))
        date.set_label(time.strftime("%-d %B %Y"))
        dial.queue_draw()
    desk.every(5, tick)
    return box(dial, box(now, day, date, vertical=True, valign=Gtk.Align.CENTER), spacing=16)


def performance(desk) -> Gtk.Widget:
    cpu, mem = deque([0.0] * 60, 60), deque([0.0] * 60, 60)

    def graph(cr, w, h, fg, accent, other):
        cr.set_line_width(1)
        cr.set_source_rgba(*fg, 0.10)
        for k in (0.25, 0.5, 0.75):
            cr.move_to(0, round(h * k) + 0.5)
            cr.line_to(w, round(h * k) + 0.5)
            cr.stroke()
        for values, color, fill in ((mem, (0.0, 0.80, 0.92), 0.0), (cpu, accent, 0.26)):
            pts = [(i * w / 59, h - 2 - (h - 4) * min(v, 100) / 100) for i, v in enumerate(values)]
            cr.move_to(*pts[0])
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                mid = (x0 + x1) / 2
                cr.curve_to(mid, y0, mid, y1, x1, y1)
            cr.set_source_rgba(*color, 0.95)
            cr.set_line_width(2)
            if fill:
                path = cr.copy_path()
                cr.stroke()
                cr.append_path(path)
                cr.line_to(w, h)
                cr.line_to(0, h)
                cr.close_path()
                cr.set_source_rgba(*color, fill)
                cr.fill()
            else:
                cr.stroke()
    area = Drawing(desk.shell, 200, 58, graph)
    a, b = label(css=("small", "tnum")), label(css=("small", "tnum", "dim"))
    psutil.cpu_percent()

    def tick():
        c, m = psutil.cpu_percent(), psutil.virtual_memory().percent
        cpu.append(c)
        mem.append(m)
        a.set_label(f"Processor {c:.0f}%")
        b.set_label(f"Memory {m:.0f}%")
        area.queue_draw()
    desk.every(3, tick)
    b.set_hexpand(True)
    b.set_xalign(1)
    return box(box(a, b), area, vertical=True, spacing=8)


def storage(desk) -> Gtk.Widget:
    state = [0.0]

    def ring(cr, w, h, fg, accent, other):
        r = min(w, h) / 2 - 6
        cr.translate(w / 2, h / 2)
        cr.set_line_cap(1)
        cr.set_line_width(8)
        start, sweep = math.pi * 0.75, math.pi * 1.5
        cr.set_source_rgba(*fg, 0.12)
        cr.arc(0, 0, r, start, start + sweep)
        cr.stroke()
        cr.set_source_rgb(*((1.0, 0.36, 0.28) if state[0] > 0.92 else accent))
        cr.arc(0, 0, r, start, start + max(0.02, sweep * state[0]))
        cr.stroke()
    area = Drawing(desk.shell, 68, 68, ring)
    pct = label(css=("w-pct", "tnum"), xalign=0.5, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
    dial = Gtk.Overlay(child=area)
    dial.add_overlay(pct)
    text = label(css=("small", "dim"))

    def tick():
        d = psutil.disk_usage(str(Path.home()))
        state[0] = d.percent / 100
        pct.set_label(f"{d.percent:.0f}%")
        text.set_label(f"{fileops.human_size(d.free)} free\nof {fileops.human_size(d.total)}")
        area.queue_draw()
    desk.every(30, tick)
    return box(dial, box(label("Storage", "w-day"), text, vertical=True, spacing=2, valign=Gtk.Align.CENTER), spacing=16)


def upcoming(days: int, limit: int) -> list:
    now = dt.datetime.now()
    try:
        return calendar.Calendar().between(now, now + dt.timedelta(days=days))[:limit]
    except Exception:          # a damaged calendar file must not take the desktop with it
        return []


def event_rows(col: Gtk.Box, events: list) -> None:
    for start, e in events:
        col.append(box(label(f"{start:%a}" if e.all_day else f"{start:%a %H:%M}", ("small", "dim", "tnum"), width_chars=9),
                       label(e.title, "small", ellipsize=Pango.EllipsizeMode.END, max_width_chars=20), spacing=6))


def month(desk) -> Gtk.Widget:
    col = box(vertical=True, spacing=6)
    shown = [None]

    def tick():
        today, events = dt.date.today(), upcoming(14, 2)
        key = today, tuple((s, e.title) for s, e in events)
        if key == shown[0]:
            return
        shown[0] = key
        ui.clear(col)
        col.append(label(f"{today:%B %Y}", "w-day"))
        grid = Gtk.Grid(column_homogeneous=True, row_spacing=1, css_classes=["w-month"])
        for i, name in enumerate(("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")):
            grid.attach(label(name, ("dim", "tiny"), xalign=0.5), i, 0, 1, 1)
        for y, week in enumerate(months.monthcalendar(today.year, today.month)):
            for x, d in enumerate(week):
                if d:
                    grid.attach(label(str(d), ("tnum", "tiny", "today") if d == today.day else ("tnum", "tiny"), xalign=0.5), x, y + 1, 1, 1)
        col.append(grid)
        event_rows(col, events)
    desk.every(60, tick)
    return col


def system(desk) -> Gtk.Widget:
    rows, col = {}, box(vertical=True, spacing=9)
    for key, text in (("cpu", "Processor"), ("mem", "Memory"), ("disk", "Disk")):
        value, bar = label(css=("small", "tnum"), xalign=1), Gtk.ProgressBar()
        rows[key] = value, bar
        col.append(box(box(label(text, "small", hexpand=True), value), bar, vertical=True, spacing=4))
    psutil.cpu_percent()

    def tick():
        m, d = psutil.virtual_memory(), psutil.disk_usage(str(Path.home()))
        for key, pct, text in (("cpu", c := psutil.cpu_percent(), f"{c:.0f}%"), ("mem", m.percent, f"{fileops.human_size(m.total - m.available)} of {fileops.human_size(m.total)}"),
                               ("disk", d.percent, f"{fileops.human_size(d.free)} free")):
            rows[key][0].set_label(text)
            rows[key][1].set_fraction(pct / 100)
    desk.every(4, tick)
    return col


def agenda(desk) -> Gtk.Widget:
    col = box(vertical=True, spacing=5)

    def tick():
        ui.clear(col)
        col.append(label("Next 7 days", "w-day"))
        events = upcoming(7, 5)
        event_rows(col, events)
        if not events:
            col.append(label("Nothing planned", ("small", "dim")))
    desk.every(60, tick)
    return col


def note(desk) -> Gtk.Widget:
    text = label(css="nb", wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=8, ellipsize=Pango.EllipsizeMode.END, max_width_chars=28)

    def tick():
        store = notes.Notes()
        pinned = next((r for r in store.list() if r["pinned"]), None)
        store.db.close()
        text.set_label(pinned["body"].strip() if pinned else "Pin a note in Notes to see it here.")
    desk.every(15, tick)
    return text


BUILD = {"clock": clock, "performance": performance, "storage": storage, "calendar": month, "system": system, "agenda": agenda, "notes": note}
# A click on a widget opens the application behind it.
OPENS = {"clock": ["clock"], "performance": ["monitor"], "storage": ["settings", "--page=storage"], "calendar": ["calendar"], "system": ["monitor"], "agenda": ["calendar"], "notes": ["notes"]}


def build(desk, name: str) -> Gtk.Widget:
    body = box(BUILD[name](desk), css=("w-body",), vertical=True)
    body.set_size_request(WIDTH, -1)
    body.set_cursor(Gdk.Cursor.new_from_name("pointer"))
    g = Gtk.GestureClick(button=1)
    g.connect("released", lambda *_: desk.shell.spawn(["nexus-app", *OPENS[name]]))
    body.add_controller(g)
    return body
