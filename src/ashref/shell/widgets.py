"""The desktop's widgets. Each one is a function that returns the widget and, through `every`, keeps it up to date."""
from __future__ import annotations

import calendar as months
import datetime as dt
import math
import time
from collections import deque
from pathlib import Path

import psutil

from ..core import calendar, fileops, forms, gauges, looks, notes, theme, ui, weather
from ..core.sky import Sky
from ..core.ui import Gdk, Gtk, Pango, box, label

WIDGETS = {"clock": ("Clock", "Hands, time and date"), "weather": ("Weather", "Now and today, for the town you chose in Weather"), "performance": ("Performance", "Processor and memory over the last minutes"),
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
            t = theme.of(s)
            fg = area.get_color()
            draw(cr, w, h, (fg.red, fg.green, fg.blue), rgb(t["accent-text"]), rgb(t["accent2"]))
        self.set_draw_func(paint)


def hands(cr, w, h, fg, accent, _other):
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


def roman(cr, w, h, fg, _accent, _other):
    """A clock with Roman figures in a raised round frame."""
    import cairo
    now, r = dt.datetime.now(), min(w, h) / 2 - 6
    cr.translate(w / 2, h / 2)
    for i in range(6):
        cr.set_source_rgba(0, 0, 0, 0.05)
        cr.arc(2, 3, r + 3 - i, 0, math.tau)
        cr.fill()
    g = cairo.LinearGradient(-r, -r, r, r)
    g.add_color_stop_rgb(0, 1, 1, 1)
    g.add_color_stop_rgb(1, 0.72, 0.72, 0.72)
    cr.set_source(g)
    cr.arc(0, 0, r, 0, math.tau)
    cr.fill()
    face, ink = r * 0.84, (0.08, 0.08, 0.09)
    cr.set_source_rgb(0.95, 0.95, 0.945)
    cr.arc(0, 0, face, 0, math.tau)
    cr.fill_preserve()
    cr.set_source_rgb(*ink)
    cr.set_line_width(1.8)
    cr.stroke()
    cr.select_font_face("serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(face * 0.23)
    for i, text in enumerate(("XII", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI")):
        cr.save()
        cr.rotate(math.tau * i / 12)
        e = cr.text_extents(text)
        cr.move_to(-e.width / 2 - e.x_bearing, -face * 0.70)
        cr.show_text(text)
        cr.restore()
    cr.set_line_cap(1)
    for turn, length, width in ((now.hour % 12 / 12 + now.minute / 720, 0.44, 3.6), (now.minute / 60, 0.70, 2.2)):
        a = math.tau * turn
        cr.set_line_width(width)
        cr.move_to(-math.sin(a) * face * 0.12, math.cos(a) * face * 0.12)
        cr.line_to(math.sin(a) * face * length, -math.cos(a) * face * length)
        cr.stroke()
    cr.arc(0, 0, 3.2, 0, math.tau)
    cr.fill()


def lens(cr, w, h, _fg, _accent, _other):
    """A lens of black glass with white hands."""
    import cairo
    now, r = dt.datetime.now(), min(w, h) / 2 - 5
    cr.translate(w / 2, h / 2)
    for i in range(5):
        cr.set_source_rgba(0.04, 0.07, 0.24, 0.07)
        cr.arc(0, 3.5, r + 2.5 - i, 0, math.tau)
        cr.fill()
    cr.set_source_rgb(0.025, 0.03, 0.06)
    cr.arc(0, 0, r, 0, math.tau)
    cr.fill()
    g = cairo.RadialGradient(0, r * 1.1, r * 0.1, 0, r * 0.7, r * 1.1)      # the blue light from below, and the sky above
    g.add_color_stop_rgba(0, 0.36, 0.52, 1, 0.75)
    g.add_color_stop_rgba(1, 0.36, 0.52, 1, 0)
    cr.arc(0, 0, r, 0, math.tau)
    cr.set_source(g)
    cr.fill()
    cr.save()
    cr.scale(1, 0.62)
    g = cairo.LinearGradient(0, -r * 1.5, 0, -r * 0.1)
    g.add_color_stop_rgba(0, 1, 1, 1, 0.70)
    g.add_color_stop_rgba(1, 1, 1, 1, 0.02)
    cr.arc(0, -r * 0.62, r * 0.80, 0, math.tau)
    cr.set_source(g)
    cr.fill()
    cr.restore()
    cr.set_source_rgba(1, 1, 1, 0.80)
    cr.set_line_width(1.4)
    cr.arc(0, 0, r - 0.8, 0, math.tau)
    cr.stroke()
    cr.set_line_cap(1)
    for i in range(12):
        a = math.tau * i / 12
        cr.set_source_rgba(1, 1, 1, 0.95 if i % 3 == 0 else 0.50)
        cr.set_line_width(2.2 if i % 3 == 0 else 1.4)
        cr.move_to(math.sin(a) * r * 0.76, -math.cos(a) * r * 0.76)
        cr.line_to(math.sin(a) * r * 0.84, -math.cos(a) * r * 0.84)
        cr.stroke()
    cr.set_source_rgb(1, 1, 1)
    for turn, length, width in ((now.hour % 12 / 12 + now.minute / 720, 0.42, 5), (now.minute / 60, 0.64, 3.4)):
        a = math.tau * turn
        cr.set_line_width(width)
        cr.move_to(0, 0)
        cr.line_to(math.sin(a) * r * length, -math.cos(a) * r * length)
        cr.stroke()


def filled(cr, w, h, fg, accent, text):
    """The time in figures of glass; the colour in them stands as high as the minute is."""
    import cairo
    from gi.repository import PangoCairo
    words = PangoCairo.create_layout(cr)
    font = Pango.FontDescription("Quicksand Bold")
    font.set_absolute_size(h * 0.98 * Pango.SCALE)
    words.set_font_description(font)
    words.set_text(text, -1)
    ink, _all = words.get_pixel_extents()
    k = min(1.0, (w - 6) / max(1, ink.width), (h - 7) / max(1, ink.height))
    cr.translate(3 - ink.x * k, (h - ink.height * k) / 2 - ink.y * k)
    cr.scale(k, k)
    top, tall = ink.y, ink.height
    PangoCairo.layout_path(cr, words)
    path = cr.copy_path()
    cr.set_source_rgba(*fg, 0.82)
    cr.fill()
    level = top + tall * (1 - max(0.10, dt.datetime.now().minute / 60))
    cr.save()
    cr.append_path(path)
    cr.clip()
    cr.move_to(ink.x - 2, top + tall + 2)                 # the surface is not quite still
    cr.line_to(ink.x - 2, level)
    for i in range(41):
        cr.line_to(ink.x + ink.width * i / 40, level + math.sin(i / 40 * math.tau * 2.2) * 1.6)
    cr.line_to(ink.x + ink.width + 2, top + tall + 2)
    cr.close_path()
    g = cairo.LinearGradient(0, level, 0, top + tall)
    g.add_color_stop_rgba(0, *(c + (1 - c) * 0.28 for c in accent), 1)
    g.add_color_stop_rgba(1, *accent, 1)
    cr.set_source(g)
    cr.fill()
    g = cairo.LinearGradient(0, top, 0, top + tall)
    g.add_color_stop_rgba(0, 1, 1, 1, 0.30)
    g.add_color_stop_rgba(0.45, 1, 1, 1, 0.0)
    cr.append_path(path)
    cr.set_source(g)
    cr.fill()
    cr.append_path(path)
    cr.set_line_width(2.2)
    cr.set_source_rgba(1, 1, 1, 0.55)
    cr.stroke()
    cr.restore()


def the_time(desk) -> str:
    return time.strftime("%H:%M" if desk.shell.settings.get("panel.clock_24h") else "%-I:%M")


def clock(desk) -> Gtk.Widget:
    """The clock of the template (ashref.core.forms, "clock")."""
    form, C = forms.of(desk.shell.settings, "clock"), Gtk.Align.CENTER
    now, day, date = label(css=("w-clock", f"clock-{form}")), label(css="w-day"), label(css=("small", "dim"))
    redraw = []

    def tick():
        now.set_label(the_time(desk))
        day.set_label(time.strftime("%A"))
        date.set_label(time.strftime("%-d %B %Y"))
        for more in redraw:
            more()
    if form == "orb":                                    # the time inside a ball
        def round_face(cr, w, h, fg, accent, other):
            gauges.orb(cr, w, h, 0.42, fg, accent, other)
        area = Drawing(desk.shell, 168, 168, round_face)
        redraw.append(area.queue_draw)
        for w in (now, day, date):
            w.set_xalign(0.5)
        over = Gtk.Overlay(child=area, halign=C)
        over.add_overlay(box(day, now, date, vertical=True, valign=C, halign=C))
        out = over
    elif form == "flip":                                 # two blocks with the hour and the minute
        hour, minute = label(css=("flip", "tnum"), xalign=0.5), label(css=("flip", "tnum"), xalign=0.5)

        def turn():
            h, m = the_time(desk).split(":")
            hour.set_label(h.zfill(2))
            minute.set_label(m)
        redraw.append(turn)
        for w in (hour, minute):
            w.set_hexpand(True)
        out = box(box(hour, minute, spacing=10, homogeneous=True), box(day, box(hexpand=True), date), vertical=True, spacing=12)
    elif form == "roman":                                # a clock on the wall, and five days as discs of which today stands out
        dial = Drawing(desk.shell, 96, 96, roman)
        discs = box(spacing=5, homogeneous=True, css=("w-discs",))
        five = [label(css=("disc", "tnum"), xalign=0.5) for _ in range(5)]
        for d in five:
            discs.append(d)
        five[2].add_css_class("today")
        redraw.append(lambda: (dial.queue_draw(), *(d.set_label(str((dt.date.today() + dt.timedelta(days=i - 2)).day)) for i, d in enumerate(five))))
        out = box(box(dial, box(now, day, date, vertical=True, valign=C), spacing=12), discs, vertical=True, spacing=12)
    elif form == "sunken":                               # a blue tray in a thick pale frame
        short = label(css="sunken-date")
        redraw.append(lambda: short.set_label(time.strftime("%a\n%b %-d").upper()))
        date.set_visible(False)
        out = box(short, box(hexpand=True), box(now, day, vertical=True, valign=C), css=("w-sunken",))
        for w in (now, day):
            w.set_xalign(1)
    elif form == "home":                                 # the greeting of the house, with the sun or the moon beside the date
        sky, line = ui.Gtk.Image(pixel_size=18, css_classes=["home-sky"]), label(css="home-date")
        hello = label(css="w-hello")

        def look_out():
            hour = dt.datetime.now().hour
            sky.set_from_icon_name("weather-clear-symbolic" if 6 <= hour < 19 else "weather-clear-night-symbolic")
            hello.set_label("Good night" if hour < 5 else "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening")
            line.set_label(time.strftime("%a %-d %b").upper())
        redraw.append(look_out)
        out = box(hello, box(sky, line, spacing=8), now, vertical=True, spacing=4)
    elif form == "slab":                                 # a black slab with the time on a white one with the date
        day.set_hexpand(True)
        out = box(box(now, box(hexpand=True), ui.Gtk.Image(icon_name="go-next-symbolic", pixel_size=14), css=("w-slab-black",)),
                  box(day, box(date, css=("slab-pill",), valign=C), css=("w-slab",), spacing=8), vertical=True, spacing=10)
        redraw.append(lambda: date.set_label(time.strftime("%-d %b")))
    elif form == "lens":                                 # a lens of black glass beside heavy words
        glass = Drawing(desk.shell, 92, 92, lens)
        redraw.append(lambda: (glass.queue_draw(), day.set_label(time.strftime("%A").upper()), date.set_label(time.strftime("%-d %B"))))
        out = box(glass, box(now, day, date, vertical=True, valign=C), spacing=14)
    elif form == "filled":                               # figures of glass that fill up while the hour goes by
        glass = Drawing(desk.shell, 190, 62, lambda cr, w, h, fg, _a, other: filled(cr, w, h, fg, rgb(theme.of(desk.shell.settings)["accent"]), the_time(desk)))
        glass.set_halign(ui.Gtk.Align.START)
        glass.update_property([ui.Gtk.AccessibleProperty.LABEL], ["Clock"])
        redraw.append(glass.queue_draw)
        now.set_visible(False)
        out = box(day, glass, now, date, vertical=True, spacing=1)
    elif form in ("digits", "thin"):                     # nothing but large figures
        out = box(day, now, date, vertical=True) if form == "digits" else box(now, box(day, date, spacing=8), vertical=True)
    else:
        dial = Drawing(desk.shell, 92, 92, hands)
        redraw.append(dial.queue_draw)
        out = box(dial, box(now, day, date, vertical=True, valign=C), spacing=16)
    desk.every(5, tick)
    return out


def performance(desk) -> Gtk.Widget:
    cpu, mem = deque([0.0] * 60, 60), deque([0.0] * 60, 60)

    form = forms.of(desk.shell.settings, "graph")

    def graph(cr, w, h, fg, accent, other):
        gauges.graph(form, cr, w, h, ((cpu, accent), (mem, other)), fg)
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
    form, state = forms.of(desk.shell.settings, "gauge"), [0.0]
    wide = form in gauges.WIDE
    size = (200, 26) if wide else (84, 84)
    area = Drawing(desk.shell, *size, lambda cr, w, h, fg, _a, other: gauges.gauge(form, cr, w, h, state[0], fg, rgb(theme.of(desk.shell.settings)["accent"]), other))
    pct, text = label(css=("w-pct", "tnum", f"pct-{form}")), label(css=("small", "dim"))

    def tick():
        d = psutil.disk_usage(str(Path.home()))
        state[0] = d.percent / 100
        pct.set_label(f"{d.percent:.0f}%")
        text.set_label(f"{fileops.human_size(d.free)} free{' ' if wide else chr(10)}of {fileops.human_size(d.total)}")
        area.queue_draw()
    desk.every(30, tick)
    if wide:
        return box(box(label("Storage", "w-day", hexpand=True), pct), area, text, vertical=True, spacing=7)
    pct.set_xalign(0.5)
    pct.set_halign(Gtk.Align.CENTER)
    pct.set_valign(Gtk.Align.CENTER)
    dial = Gtk.Overlay(child=area)
    dial.add_overlay(pct)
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


def outlook(desk) -> Gtk.Widget:
    """The weather on a picture of its sky."""
    sky = Sky()                                        # as large as the widget, whose own corners cut it
    where, big, what = label("", ("small", "heading"), ellipsize=Pango.EllipsizeMode.END), label("", css=("wx-mid",)), label("", "small", ellipsize=Pango.EllipsizeMode.END)
    icon = Gtk.Image(pixel_size=30, hexpand=True, halign=Gtk.Align.END, valign=Gtk.Align.START)
    over = Gtk.Overlay(child=sky, css_classes=["wx-widget"])
    words = box(box(box(where, big, vertical=True), icon), what, vertical=True, spacing=2, css=("wx-hero",), margin_top=16, margin_bottom=16, margin_start=18, margin_end=18)
    over.add_overlay(words)
    over.set_measure_overlay(words, True)
    shown = [None]

    def tick():
        now, chosen = desk.shell.weather.now, desk.shell.weather.place
        if (now, chosen) == shown[0]:
            return
        shown[0] = now, chosen
        n, d = (now["now"], now["days"][0]) if now else ({"code": 1, "day": 7 <= dt.datetime.now().hour < 19}, None)
        sky.show(weather.scene(n["code"]), n["day"])
        icon.set_from_icon_name(weather.icon(n["code"], n["day"]))
        icon.set_visible(weather.scene(n["code"]) not in ("clear", "few"))           # there the sky has a sun or a moon in the same corner
        where.set_label(chosen["name"] if chosen else "Weather")
        big.set_label(weather.degrees(n["temp"]) if now else "–")
        what.set_label(f"{weather.words(n['code'])}   {weather.degrees(d['high'])} / {weather.degrees(d['low'])}" if now else "No answer yet" if chosen else "Click to choose your town")
    desk.every(3, tick)
    return over


BUILD = {"clock": clock, "weather": outlook, "performance": performance, "storage": storage, "calendar": month, "system": system, "agenda": agenda, "notes": note}
# A click on a widget opens the application behind it.
OPENS = {"clock": ["clock"], "weather": ["weather"], "performance": ["monitor"], "storage": ["settings", "--page=storage"], "calendar": ["calendar"], "system": ["monitor"], "agenda": ["calendar"], "notes": ["notes"]}


def build(desk, name: str) -> Gtk.Widget:
    body = box(BUILD[name](desk), css=("w-body", *(["w-full"] if name == "weather" else [])), vertical=True)
    body.set_size_request(WIDTH, -1)
    body.set_cursor(Gdk.Cursor.new_from_name("pointer"))
    g = Gtk.GestureClick(button=1)
    g.connect("released", lambda *_: desk.shell.spawn(["ashref-app", *OPENS[name]]))
    body.add_controller(g)
    return body
