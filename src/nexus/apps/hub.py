"""System Hub: how the computer is doing, on one page. Every number is read from this computer while the window is open;
the hours of use come from the count that core/usage.py keeps."""
from __future__ import annotations

import datetime as dt
import math
import sys
import time
from pathlib import Path

import psutil

from ..core import account, fileops, paths, system, theme, updates, usage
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
            t = theme.tokens(s.get("appearance.scheme"), s.get("appearance.accent"), s.get("appearance.high_contrast"))

            def color(value, alpha=1.0):
                c = Gdk.RGBA()
                c.parse(value)
                cr.set_source_rgba(c.red, c.green, c.blue, alpha)
            draw(cr, w, h, t, color)
        self.set_draw_func(paint)


def rounded(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


class Hub(NexusApp):
    name = "Hub"
    size = (1060, 800)

    def title(self):
        return "System Hub"

    def build(self):
        self.net, self.net_at, self.timer = psutil.net_io_counters(), time.monotonic(), 0
        self.back, self.days, self.parts = 0, usage.week(), memory_parts()
        page = box(self.banner(), self.stats(), self.charts(), self.lower(), vertical=True, spacing=16, css=("hub",))
        clamp = Adw.Clamp(child=page, maximum_size=1240, tightening_threshold=1000)
        w = self.window(Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER), Adw.HeaderBar(css_classes=["flat"]))
        w.set_size_request(720, 420)
        w.connect("map", lambda *_: self.start())
        w.connect("unmap", lambda *_: self.stop())
        self.settings.on_change(lambda key, _v: (self.set_wallpaper() if key in ("appearance.wallpaper", "appearance.scheme") else None, self.bars.queue_draw(), self.ring.queue_draw()))
        return w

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
    @staticmethod
    def picture(name: str, height: int) -> Gtk.Picture:
        p = Gtk.Picture.new_for_filename(str(paths.SHARE / f"pictures/{name}.png"))
        p.set_content_fit(Gtk.ContentFit.CONTAIN)
        p.set_can_shrink(True)
        p.set_size_request(-1, height)
        p.set_valign(Gtk.Align.END)
        p.set_can_target(False)
        return p

    def banner(self) -> Gtk.Widget:
        first = (account.name().split() or [account.login()])[0]
        self.hello = label(f"{greeting(time.localtime().tm_hour)}, {first}!", "hub-hello")
        self.news = label("", "hub-sub", wrap=True)
        self.act = button(label="Check for updates", css=("suggested-action", "hub-act"))
        self.act.set_valign(Gtk.Align.CENTER)
        self.act.connect("clicked", lambda *_: self.do_update())
        scene = box(self.picture("succulent", 62), self.picture("avatar", 122), self.picture("plant", 92), spacing=2, css=("hub-scene",), valign=Gtk.Align.END)
        return box(box(self.hello, self.news, vertical=True, spacing=4, hexpand=True, valign=Gtk.Align.CENTER), scene, self.act, spacing=24, css=("raised", "hub-banner"))

    def stats(self) -> Gtk.Widget:
        self.values: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        grid = Gtk.Grid(column_spacing=16, column_homogeneous=True)
        for i, (key, text, icon, hue, go) in enumerate((
                ("disk", "Storage used", "drive-harddisk-symbolic", "mint", ["settings", "--page=storage"]), ("mem", "Memory load", "nexus-chip-symbolic", "sky", ["monitor"]),
                ("up", "System uptime", "nexus-clock-symbolic", "ice", ["settings", "--page=about"]), ("net", "Network rate", "network-transmit-receive-symbolic", "lilac", ["settings", "--page=network"]))):
            value, under = label("", "hub-value"), label("", "hub-under", ellipsize=Pango.EllipsizeMode.END)
            self.values[key] = value, under
            head = box(box(Gtk.Image(icon_name=icon, pixel_size=20), css=("hub-sign",)), label(text, "hub-name", ellipsize=Pango.EllipsizeMode.END), spacing=10)
            b = Gtk.Button(child=box(head, value, under, vertical=True, spacing=5), css_classes=["raised", "hub-stat", f"hue-{hue}"], hexpand=True)
            b.connect("clicked", lambda _b, go=go: self.open_app(go))
            grid.attach(b, i, 0, 1, 1)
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
        grid = Gtk.Grid(column_spacing=16, column_homogeneous=True)
        grid.attach(left, 0, 0, 1, 1)
        grid.attach(right, 1, 0, 1, 1)
        return grid

    def lower(self) -> Gtk.Widget:
        self.files = box(spacing=10, homogeneous=True)
        see = button(label="See all", css=("hub-small",), click=lambda: self.open_app(["files"]))
        left = box(box(label("Recent files", "hub-title", hexpand=True), see), self.files, vertical=True, spacing=10, css=("raised", "hub-card"), hexpand=True)
        self.wall = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, css_classes=["hub-wall"])
        self.wall.set_size_request(270, 112)
        change = button(label="Change wallpaper", css=("hub-small", "hub-over"), click=lambda: self.open_app(["settings", "--page=appearance"]))
        change.set_halign(Gtk.Align.START)
        change.set_valign(Gtk.Align.END)
        over = Gtk.Overlay(child=self.wall, css_classes=["raised", "hub-look"], overflow=Gtk.Overflow.HIDDEN)
        over.add_overlay(change)
        self.set_wallpaper()
        return box(left, over, spacing=16)

    # -- drawing
    @staticmethod
    def hue(i: int) -> str:
        return theme.SERIES[i]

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
        wide = min(34, slot * 0.56)
        for i, (day, minutes) in enumerate(self.days):
            x = left + slot * (i + 0.5)
            tall = room * minutes / 60 / top
            if minutes:
                tall = max(tall, 5)
                rounded(cr, x - wide / 2, head + room - tall, wide, tall, 7)
                color(t["accent"] if day == today else theme.SERIES[3])
                cr.fill()
                rounded(cr, x - wide / 2 + 1, head + room - tall + 1, wide - 2, min(tall - 2, 10) if tall > 4 else 1, 6)
                color("#ffffff", 0.22)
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
        r, thick, at = min(w, h) / 2 - 3, 27, -math.pi / 2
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
        chosen = Path(s.get("appearance.wallpaper")) if s.get("appearance.wallpaper") else None
        path = chosen if chosen and chosen.is_file() else theme.wallpaper(s.get("appearance.scheme"))

        def read():
            from gi.repository import GdkPixbuf
            return Gdk.Texture.new_for_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 640, 400, True))
        run_async(read, self.wall.set_paintable, lambda e: self.log.info("wallpaper: %s", e))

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
