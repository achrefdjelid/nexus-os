"""System Hub: how the computer is doing, on one page. Every number is read from this computer while the window is open;
the hours of use come from the count that core/usage.py keeps."""
from __future__ import annotations

import datetime as dt
import math
import sys
import time
from pathlib import Path

import psutil

from ..core import account, fileops, forms, gauges, paths, system, theme, updates, usage
from ..core.recent import recent_files
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, NexusApp, Pango, box, button, label, run_async

CGROUP = Path("/sys/fs/cgroup")


def greeting(hour: int) -> str:
    return "Good night" if hour < 5 else "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"


def span(seconds: float) -> str:
    minutes = int(seconds // 60)
    days, hours, minutes = minutes // 1440, minutes % 1440 // 60, minutes % 60
    return f"{days}d {hours}h" if days else f"{hours}h {minutes}m" if hours else f"{minutes}m"


def own_memory(group: Path) -> int:
    """What a control group holds for itself, without the files the system keeps ready in memory."""
    try:
        stat = dict(line.split() for line in (group / "memory.stat").read_text().splitlines())
        return sum(int(stat.get(k, 0)) for k in ("anon", "shmem", "kernel"))
    except (OSError, ValueError):
        return 0


def memory_parts(root: Path = CGROUP) -> list[tuple[str, int]]:
    """Who uses the memory: applications, the desktop, services, the rest of the system, and what is free or can be freed."""
    import os
    m = psutil.virtual_memory()
    mine = root / f"user.slice/user-{os.getuid()}.slice"
    apps = own_memory(mine / f"user@{os.getuid()}.service/app.slice")
    desktop = max(0, own_memory(mine) - apps)
    services = own_memory(root / "system.slice")
    used = m.total - m.available
    known = apps + desktop + services
    return [("Apps", apps), ("Desktop", desktop), ("Services", services), ("System", max(0, used - known)), ("Free", max(0, m.total - max(used, known)))]


class Chart(Gtk.DrawingArea):
    """A drawing that knows the colours in use."""

    def __init__(self, app, width: int, height: int, draw):
        super().__init__(content_width=width, content_height=height)
        self.app = app

        def paint(_area, cr, w, h):
            s = app.settings
            t = theme.of(s)

            def color(value, alpha=1.0):
                c = Gdk.RGBA()
                c.parse(value)
                cr.set_source_rgba(c.red, c.green, c.blue, alpha)
            draw(cr, w, h, t, color)
        self.set_draw_func(paint)


rounded = gauges.rounded


def rgb(value: str) -> tuple[float, float, float]:
    c = Gdk.RGBA()
    c.parse(value)
    return c.red, c.green, c.blue


def logo_left(logo: Gtk.Widget) -> Gtk.Widget:
    logo.set_halign(Gtk.Align.START)
    return logo


class Hub(NexusApp):
    name = "Hub"
    size = (1060, 800)

    def title(self):
        return "System Hub"

    def build(self):
        self.net, self.net_at, self.timer = psutil.net_io_counters(), time.monotonic(), 0
        self.back, self.days, self.parts = 0, usage.week(), memory_parts()
        clamp = Adw.Clamp(child=self.page(), maximum_size=1240, tightening_threshold=1000)
        w = self.window(Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), Adw.HeaderBar(css_classes=["flat"]))
        w.set_size_request(720, 420)
        w.connect("map", lambda *_: self.start())
        w.connect("unmap", lambda *_: self.stop())

        def changed(key, _v):
            if key == "appearance.template":             # another template, another arrangement
                clamp.set_child(self.page())
                self.tick()
                self.slow()
            elif key in ("appearance.wallpaper", "appearance.scheme"):
                self.set_wallpaper()
            self.bars.queue_draw()
            self.ring.queue_draw()
        self.settings.on_change(changed)
        return w

    def page(self) -> Gtk.Widget:
        """The parts in the order and shape of the template (nexus.core.forms, "hub")."""
        self.form = form = forms.of(self.settings, "hub")
        self.meters: dict[str, Chart] = {}
        self.levels: dict[str, float] = {}
        self.pictures: list[Gtk.Picture] = []
        words, charts, files, look = self.banner(), self.charts(), *self.lower()
        lower = box(files, look, spacing=16)
        if form == "orbs":                       # everything in the middle, the figures in bubbles
            parts = [words, self.stats(4), charts, lower]
        elif form == "blocks":                   # a tray of blocks of different sizes
            grid = Gtk.Grid(column_spacing=16, row_spacing=16, column_homogeneous=True)
            grid.attach(words, 0, 0, 1, 1)
            grid.attach(self.stats(2), 1, 0, 1, 1)
            parts = [grid, charts, lower]
        elif form == "hero":                     # a wide picture with the greeting on it, the figures below
            parts = [self.poster(words, 250), self.stats(4), charts, files]
        elif form == "featured":                 # a picture beside a column of figures
            stats = self.stats(1)
            stats.set_hexpand(False)
            stats.set_size_request(250, -1)
            poster = self.poster(words, 330)
            poster.set_hexpand(True)
            parts = [box(poster, stats, spacing=16), charts, files]
        elif form == "rooms":                    # the picture first, then square cards with dials
            parts = [words, box(self.poster(None, 220), self.stats(2), spacing=16, homogeneous=True), charts, files]
        elif form == "welcome":                  # a large title; the figures are lines in one card
            stats = self.stats(1)
            stats.set_size_request(330, -1)
            stats.set_hexpand(False)
            left, right = self.pair
            self.bars.set_vexpand(True)
            for w in (left, right):
                charts.remove(w)
            parts = [words, box(stats, left, spacing=16), box(right, look, spacing=16), files]
        elif form == "gallery":                  # a card with a sunken tray of discs, a picture beside it
            stats = box(self.stats(1), css=("hub-tray",))
            card = box(words, stats, vertical=True, spacing=14, css=("raised", "hub-card"), hexpand=True)
            parts = [box(card, self.poster(None, 300), spacing=16, homogeneous=True), charts, files]
        elif form == "mosaic":                   # pieces of three sizes, the picture in a thick frame
            stats = self.stats(2)
            frame = box(self.poster(None, 250), css=("hub-frame",), hexpand=True, homogeneous=True)
            parts = [box(frame, words, spacing=18, homogeneous=True), box(stats, files, spacing=18, homogeneous=True), charts]
        elif form == "devices":                  # a large title and a card for every device
            parts = [words, self.stats(4), charts, lower]
        elif form == "stack":                    # slabs above each other
            stats = self.stats(1)
            parts = [words, box(stats, self.poster(None, 250), spacing=18, homogeneous=True), charts, files]
        elif form == "lenses":                   # clear plates of the same size side by side
            stats = self.stats(2)
            words.set_hexpand(False)
            words.set_size_request(290, -1)
            parts = [box(words, stats, spacing=16), charts, box(self.poster(None, 150), files, spacing=16, homogeneous=True)]
        elif form == "capsule":
            parts = [words, charts, self.stats(4), lower]
        else:
            parts = [words, self.stats(4), charts, lower]
        self.set_wallpaper()
        return box(*parts, vertical=True, spacing=16, css=("hub", f"hub-{form}"))

    def poster(self, words: Gtk.Widget | None, height: int) -> Gtk.Widget:
        """The wallpaper as a picture, with words on its lower edge."""
        pic, ground = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, css_classes=["hub-wall"]), box()
        ground.set_size_request(-1, height)             # the picture itself would ask for its full height
        self.pictures.append(pic)
        over = Gtk.Overlay(child=ground, css_classes=["raised", "hub-look", "hub-poster"], overflow=Gtk.Overflow.HIDDEN)
        over.add_overlay(pic)
        change = button("folder-pictures-symbolic", tip="Change wallpaper", css=("circular", "osd", "hub-change"), click=lambda: self.open_app(["settings", "--page=appearance"]))
        change.set_halign(Gtk.Align.END)
        change.set_valign(Gtk.Align.START)
        over.add_overlay(change)
        if words is not None:
            words.set_valign(Gtk.Align.END)
            over.add_overlay(words)
        return over

    def start(self):
        self.stop()
        self.tick()
        self.slow()
        self.timer = GLib.timeout_add(2000, lambda: self.tick() or True)
        self.slow_timer = GLib.timeout_add_seconds(30, lambda: self.slow() or True)

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            GLib.source_remove(self.slow_timer)
            self.timer = 0

    # -- the parts of the page
    def banner(self) -> Gtk.Widget:
        first = (account.name().split() or [account.login()])[0]
        self.hello = label(f"{greeting(time.localtime().tm_hour)}, {first}!", "hub-hello")
        self.news = label("", "hub-sub", wrap=True)
        self.act = button(label="Check for updates", css=("suggested-action", "hub-act"))
        self.act.set_valign(Gtk.Align.CENTER)
        self.act.connect("clicked", lambda *_: self.do_update())
        logo = Gtk.Image(icon_name=account.LOGO, pixel_size={"orbs": 104, "blocks": 72, "classic": 92, "mosaic": 72, "lenses": 84}.get(self.form, 60), css_classes=["hub-logo"], valign=Gtk.Align.CENTER)
        words = box(self.hello, self.news, vertical=True, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        if self.form == "orbs":
            for w in (self.hello, self.news):
                w.set_xalign(0.5)
            self.act.set_halign(Gtk.Align.CENTER)
            return box(logo, words, self.act, vertical=True, spacing=10, css=("hub-middle",))
        if self.form in ("blocks", "mosaic", "lenses"):
            self.act.set_halign(Gtk.Align.START)
            self.hello.set_wrap(True)
            words.set_vexpand(True)
            return box(logo_left(logo), words, self.act, vertical=True, spacing=12, css=("raised", "hub-banner", "hub-block"))
        if self.form == "welcome":
            self.hello.set_markup(f"Welcome, <span foreground='{theme.of(self.settings)['accent-text']}'>{GLib.markup_escape_text(first)}</span>")
        if self.form in ("welcome", "rooms", "devices"):
            return box(words, self.act, spacing=24, css=("hub-plain",))
        if self.form == "gallery":
            self.hello.set_wrap(True)
            self.act.set_halign(Gtk.Align.START)
            return box(words, self.act, vertical=True, spacing=12)
        if self.form in ("hero", "featured"):
            return box(words, self.act, spacing=24, css=("hub-caption",))
        return box(words, logo, self.act, spacing=24, css=("raised", "hub-banner"))

    def stats(self, columns: int) -> Gtk.Widget:
        """Four figures. Storage and memory have an end, so they get the gauge of the template; the other two have none."""
        self.values: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        kind, C = forms.of(self.settings, "gauge"), Gtk.Align.CENTER
        grid = Gtk.Grid(column_spacing=16, row_spacing=16, column_homogeneous=True, hexpand=True, css_classes=["hub-stats"])
        for i, (key, text, icon, hue, go) in enumerate((
                ("disk", "Storage", "drive-harddisk-symbolic", "mint", ["settings", "--page=storage"]), ("mem", "Memory", "nexus-chip-symbolic", "sky", ["monitor"]),
                ("up", "Uptime", "nexus-clock-symbolic", "ice", ["settings", "--page=about"]), ("net", "Network", "network-transmit-receive-symbolic", "lilac", ["settings", "--page=network"]))):
            value, under = label("", "hub-value"), label("", "hub-under", ellipsize=Pango.EllipsizeMode.END)
            self.values[key] = value, under
            sign, name = box(Gtk.Image(icon_name=icon, pixel_size=20), css=("hub-sign",), valign=C), label(text, "hub-name", ellipsize=Pango.EllipsizeMode.END)
            meter = None
            if self.form != "classic" and key in ("disk", "mem"):
                size = (150, 26) if kind in gauges.WIDE else (132, 132) if self.form == "orbs" else (72, 72)
                meter = self.meters[key] = Chart(self, *size, lambda cr, w, h, t, _c, key=key: gauges.gauge(kind, cr, w, h, self.levels.get(key, 0), rgb(t["fg"]), rgb(t["accent"]), rgb(t["accent2"])))
            if self.form == "orbs":
                if meter is None:
                    meter = Chart(self, 132, 132, lambda cr, w, h, t, _c: gauges.orb(cr, w, h, 0, rgb(t["fg"]), rgb(t["accent-text"]), rgb(t["accent2"])))
                for w in (value, name, under):
                    w.set_xalign(0.5)
                ball = Gtk.Overlay(child=meter, halign=C)
                value.set_halign(C)
                value.set_valign(C)
                ball.add_overlay(value)
                face = box(ball, name, under, vertical=True, spacing=4)
            elif self.form == "devices":              # what it does in bold, what it is under it
                face = box(sign, value, name, under, *([meter] if meter is not None else [box(vexpand=True)]), vertical=True, spacing=4)
                sign.set_halign(Gtk.Align.START)
            elif self.form in ("welcome", "featured", "gallery", "stack"):
                body = box(box(sign, box(name, under, vertical=True, hexpand=True, valign=C), value, spacing=12), vertical=True, spacing=6, valign=C)
                if meter is not None and kind in gauges.WIDE:
                    body.append(meter)
                face = body
            elif meter is not None and kind not in gauges.WIDE:
                meter.set_valign(C)
                face = box(box(box(sign, name, spacing=10), value, under, vertical=True, spacing=5, hexpand=True), meter, spacing=8)
            else:
                face = box(box(sign, name, spacing=10), value, under, vertical=True, spacing=5)
                if meter is not None:
                    face.append(meter)
            b = Gtk.Button(child=face, css_classes=["flat", "hub-orb"] if self.form == "orbs" else ["raised", "hub-stat", f"hue-{hue}"], hexpand=True)
            b.connect("clicked", lambda _b, go=go: self.open_app(go))
            grid.attach(b, i % columns, i // columns, 1, 1)
        return grid

    def charts(self) -> Gtk.Widget:
        self.when = Gtk.DropDown(model=Gtk.StringList.new(["This week", "Last week"]), css_classes=["hub-pick"], valign=Gtk.Align.CENTER)
        self.when.connect("notify::selected", lambda *_: self.load_days())
        self.sum = label("", "hub-under")
        self.bars = Chart(self, 420, 176, self.draw_bars)
        self.bars.set_hexpand(True)
        left = box(box(label("Time at the computer", "hub-title", hexpand=True), self.when), self.bars, self.sum, vertical=True, spacing=8, css=("raised", "hub-card"), hexpand=True)
        self.ring = Chart(self, 150, 150, self.draw_ring)
        self.ring.set_valign(Gtk.Align.CENTER)
        self.legend = Gtk.Grid(row_spacing=8, column_spacing=10, valign=Gtk.Align.CENTER, hexpand=True)
        self.legend_values = []
        for i, (name, _v) in enumerate(self.parts):
            dot, value = Chart(self, 12, 12, lambda cr, w, h, t, color, i=i: self.dot(cr, w, h, t, color, i)), label("", ("tnum", "hub-part"), xalign=1)
            dot.set_valign(Gtk.Align.CENTER)
            for x, w in enumerate((dot, label(name, hexpand=True), value)):
                self.legend.attach(w, x, i, 1, 1)
            self.legend_values.append(value)
        right = box(label("Memory", "hub-title"), box(self.ring, self.legend, spacing=22, vexpand=True), vertical=True, spacing=8, css=("raised", "hub-card"), hexpand=True)
        self.pair = left, right
        return box(left, right, spacing=16, homogeneous=True)

    def lower(self) -> tuple[Gtk.Widget, Gtk.Widget]:
        self.files = box(spacing=10, homogeneous=True)
        see = button(label="See all", css=("hub-small",), click=lambda: self.open_app(["files"]))
        left = box(box(label("Recent files", "hub-title", hexpand=True), see), self.files, vertical=True, spacing=10, css=("raised", "hub-card"), hexpand=True)
        wall, ground = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, css_classes=["hub-wall"]), box()
        ground.set_size_request(270, 112)
        self.pictures.append(wall)
        change = button(label="Change wallpaper", css=("hub-small", "hub-over"), click=lambda: self.open_app(["settings", "--page=appearance"]))
        change.set_halign(Gtk.Align.START)
        change.set_valign(Gtk.Align.END)
        over = Gtk.Overlay(child=ground, css_classes=["raised", "hub-look"], overflow=Gtk.Overflow.HIDDEN)
        over.add_overlay(wall)
        over.add_overlay(change)
        return left, over

    # -- drawing
    def hue(self, i: int) -> str:
        return theme.series(self.settings)[i]

    def dot(self, cr, w, h, t, color, i):
        color(self.hue(i) if i < 4 else t["fg"], 1.0 if i < 4 else 0.22)
        cr.arc(w / 2, h / 2, 5, 0, math.tau)
        cr.fill()

    def draw_bars(self, cr, w, h, t, color):
        top = max(4, math.ceil(max(m for _d, m in self.days) / 60 / 2) * 2)          # hours; at least four, so that a short day looks short
        left, foot, head = 32, 24, 8
        room = h - foot - head
        cr.select_font_face(self.styler_family())
        cr.set_font_size(12)
        step = max(1, top // 4) if top % 4 == 0 else 2
        for hours in range(0, top + 1, step):
            y = round(head + room * (1 - hours / top)) + 0.5
            color(t["fg"], 0.13 if hours else 0.30)
            cr.set_line_width(1)
            cr.move_to(left, y)
            cr.line_to(w, y)
            cr.stroke()
            color(t["dim"])
            text = f"{hours}h" if hours else "0"
            cr.move_to(left - 10 - cr.text_extents(text).x_advance, y + 4)
            cr.show_text(text)
        slot, today = (w - left) / 7, dt.date.today()
        graph = forms.of(self.settings, "graph")
        wide = {"pills": 16, "line": 6, "marker": 3, "bars": min(48, slot * 0.72)}.get(graph, min(34, slot * 0.56))
        curve = {"pills": 8, "line": 3, "marker": 1, "bars": 8}.get(graph, 7)
        for i, (day, minutes) in enumerate(self.days):
            x = left + slot * (i + 0.5)
            tall = room * minutes / 60 / top
            if minutes:
                tall = max(tall, 5)
                rounded(cr, x - wide / 2, head + room - tall, wide, tall, curve)
                color(t["accent"] if day == today else self.hue(3))
                cr.fill()
                if wide > 10:
                    rounded(cr, x - wide / 2 + 1, head + room - tall + 1, wide - 2, min(tall - 2, 10) if tall > 4 else 1, curve - 1)
                    color("#ffffff", 0.22)
                    cr.fill()
                else:
                    cr.arc(x, head + room - tall, 5, 0, math.tau)
                    color(t["accent"] if day == today else self.hue(3))
                    cr.fill()
            color(t["fg"] if day == today else t["dim"])
            text = f"{day:%a}"
            cr.move_to(x - cr.text_extents(text).x_advance / 2, h - 6)
            cr.show_text(text)

    def styler_family(self) -> str:
        from ..core import fonts
        return fonts.family(self.settings)

    def draw_ring(self, cr, w, h, t, color):
        total = sum(v for _n, v in self.parts) or 1
        r, thick, at = min(w, h) / 2 - 3, {"halo": 9, "line": 5, "knob": 12, "tube": 20, "bar": 14}.get(forms.of(self.settings, "gauge"), 27), -math.pi / 2
        cr.set_line_width(thick)
        for i, (_name, v) in enumerate(self.parts):
            turn = math.tau * v / total
            gap = min(0.022, turn / 3)
            color(self.hue(i) if i < 4 else t["fg"], 1.0 if i < 4 else 0.13)
            cr.arc(w / 2, h / 2, r - thick / 2, at + gap, max(at + gap, at + turn - gap))
            cr.stroke()
            at += turn
        text = f"{100 * (1 - self.parts[-1][1] / total):.0f}%"
        import cairo
        cr.select_font_face(self.styler_family(), cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(24)
        color(t["fg"])
        e = cr.text_extents(text)
        cr.move_to(w / 2 - e.width / 2 - e.x_bearing, h / 2 - e.height / 2 - e.y_bearing)
        cr.show_text(text)

    # -- what it shows
    def tick(self):
        d, m, now, net = psutil.disk_usage(str(Path.home())), psutil.virtual_memory(), time.monotonic(), psutil.net_io_counters()
        size = fileops.human_size
        self.levels = {"disk": d.percent / 100, "mem": m.percent / 100}
        for meter in self.meters.values():
            meter.queue_draw()
        self.show_value("disk", size(d.used), f"{size(d.free)} free of {size(d.total)}")
        self.show_value("mem", f"{m.percent:.0f}%", f"{size(m.total - m.available)} of {size(m.total)}")
        booted = psutil.boot_time()
        since = dt.datetime.fromtimestamp(booted)
        self.show_value("up", span(time.time() - booted), f"Since {since:%H:%M}" if since.date() == dt.date.today() else f"Since {since:%a %-d %b, %H:%M}")
        gone = max(0.2, now - self.net_at)
        down, up = max(0, net.bytes_recv - self.net.bytes_recv) / gone, max(0, net.bytes_sent - self.net.bytes_sent) / gone
        self.net, self.net_at = net, now
        self.show_value("net", f"{size(down)}/s", f"{size(up)}/s sent" if self.online() else "Not connected")
        self.parts = memory_parts()
        for (_n, v), l in zip(self.parts, self.legend_values):
            l.set_label(size(v))
        self.ring.queue_draw()

    @staticmethod
    def online() -> bool:
        return Gio.NetworkMonitor.get_default().get_network_available()

    def show_value(self, key: str, value: str, under: str):
        self.values[key][0].set_label(value)
        self.values[key][1].set_label(under)

    def slow(self):
        self.load_days()
        run_async(lambda: (updates.status(), recent_files(3)), lambda found: (self.show_updates(found[0]), self.show_files(found[1])), lambda e: self.log.warning("hub: %s", e))

    def load_days(self):
        self.back = self.when.get_selected()
        self.days = usage.week(back=self.back)
        minutes = sum(m for _d, m in self.days)
        self.sum.set_label("The count is switched off in Settings" if not self.settings.get("usage.count") else f"{span(minutes * 60)} in all. Counted on this computer only." if minutes else "Nothing was counted in this week yet")
        self.bars.queue_draw()
        self.bars.update_property([Gtk.AccessibleProperty.LABEL], ["Time at the computer: " + ", ".join(f"{d:%A} {span(m * 60)}" for d, m in self.days)])

    def show_updates(self, u: dict):
        self.offer = u["available"]
        self.news.set_label("An update is being installed" if u["installing"] else f"Version {self.offer} of Ashref OS is available" if self.offer
                            else f"Ashref OS {u['installed']} is up to date" if u["checked"] else f"Ashref OS {u['installed']}")
        self.act.set_label("Update now" if self.offer else "Check for updates")
        self.act.set_sensitive(not u["installing"])

    def do_update(self):
        try:
            if getattr(self, "offer", ""):
                system.call("org.nexusos.Shell", "/org/nexusos/Shell", "org.nexusos.Shell", "Do", "s", "update", session=True, timeout=5000)
            else:
                self.open_app(["settings", "--page=updates"])
        except system.SystemProblem as e:
            self.error("The update page didn't open", e)

    def show_files(self, files: list[Path]):
        while c := self.files.get_first_child():
            self.files.remove(c)
        for p in files:
            kind = Gio.content_type_guess(p.name, None)[0]
            text = box(label(p.name, "hub-file", ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=16), label(p.parent.name, "hub-under", ellipsize=Pango.EllipsizeMode.END), vertical=True, valign=Gtk.Align.CENTER)
            b = Gtk.Button(child=box(Gtk.Image(gicon=Gio.content_type_get_icon(kind), pixel_size=36), text, spacing=10), css_classes=["flat", "hub-open"], tooltip_text=str(p))
            b.connect("clicked", lambda _b, p=p: self.open_file(p))
            self.files.append(b)
        if not files:
            self.files.append(label("Files you save or download appear here.", "dim"))

    def set_wallpaper(self):
        s = self.settings
        path = theme.picture(s)

        def read():
            from gi.repository import GdkPixbuf
            return Gdk.Texture.new_for_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 1280, 800, True))
        run_async(read, lambda texture: [p.set_paintable(texture) for p in self.pictures], lambda e: self.log.info("wallpaper: %s", e))

    # -- going somewhere
    def open_app(self, argv: list[str]):
        import subprocess
        subprocess.Popen(["nexus-app", *argv], start_new_session=True)

    def open_file(self, path: Path):
        try:
            Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
        except GLib.Error as e:
            self.error("Couldn't open the file", e)


def main() -> int:
    return Hub().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
