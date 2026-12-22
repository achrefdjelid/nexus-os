"""The desktop surface of one monitor: wallpaper, icons from ~/Desktop, and widgets."""
from __future__ import annotations

import datetime as dt
import os
import time
from pathlib import Path

import psutil

from ..core import calendar, fileops, notes, paths, ui
from ..core.ui import Gdk, Gio, GLib, Gtk, Pango, box, button, label
from . import glass
from .layer import attach

WIDGETS = {"clock": "Clock", "system": "System load", "agenda": "Agenda", "notes": "Pinned note"}


def default_wallpaper(scheme: str) -> Path:
    return paths.SHARE / "wallpapers" / ("prism-dark.jpg" if scheme == "dark" else "prism-light.jpg")


class Desktop(Gtk.Window):
    def __init__(self, shell, monitor, primary: bool):
        super().__init__(application=shell, css_classes=["nx-desktop"])
        self.shell, self.monitor, self.primary = shell, monitor, primary
        self.timers: list[int] = []
        attach(self, "background", "top bottom left right", "desktop", monitor, exclusive=-1, keyboard="demand")
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        self.layer = Gtk.Overlay(child=self.picture)
        inset = {"margin_top": shell.bar_height + 14, "margin_bottom": shell.dock_rest + 10, "margin_start": 18, "margin_end": 18}
        self.icons = Gtk.FlowBox(orientation=Gtk.Orientation.VERTICAL, homogeneous=True, halign=Gtk.Align.START, selection_mode=Gtk.SelectionMode.MULTIPLE,
                                 activate_on_single_click=False, column_spacing=4, row_spacing=4, max_children_per_line=40, **inset)
        self.icons.connect("child-activated", lambda _f, c: self.open(c.path))
        self.widgets = box(vertical=True, spacing=12, halign=Gtk.Align.END, valign=Gtk.Align.START, **inset)
        self.layer.add_overlay(self.icons)
        self.layer.add_overlay(self.widgets)
        self.set_child(self.layer)
        click = Gtk.GestureClick(button=3)
        click.connect("released", self.menu)
        self.layer.add_controller(click)
        self.folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or Path.home() / "Desktop")
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self.dropped)
        self.layer.add_controller(drop)
        self.watch = None
        self.off = shell.settings.on_change(self.on_setting)
        self.load_wallpaper()
        if primary:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.watch = Gio.File.new_for_path(str(self.folder)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.watch.connect("changed", lambda *_: self.load_icons())
            self.load_icons()
            self.load_widgets()
        # A window that is shown gives the keyboard to its first focusable child, and a FlowBox selects the child it
        # focuses: without this the first icon is drawn selected after every login.
        self.connect("map", lambda *_: GLib.idle_add(self.calm))
        self.connect("notify::is-active", lambda *_: self.pristine and GLib.idle_add(self.calm))
        self.pristine = True
        touch = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        touch.connect("pressed", lambda *_: setattr(self, "pristine", False))
        self.add_controller(touch)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda *_: setattr(self, "pristine", False) or False)
        self.add_controller(keys)

    def calm(self) -> bool:
        """Nothing selected and nothing focused, for as long as the person has not touched the desktop."""
        if self.pristine:
            self.icons.unselect_all()
            self.set_focus(None)
        return False

    def open(self, path: Path):
        """Start a launcher the user trusts (see fileops.trusted_launcher); open anything else in its application."""
        if fileops.trusted_launcher(path) and hasattr(Gio, "DesktopAppInfo"):
            info = Gio.DesktopAppInfo.new_from_filename(str(path))
            if info:
                self.shell.launch(info)
                return
        self.shell.open_uri(path.as_uri())

    def dispose_desktop(self):
        self.off()
        self.stop_timers()
        if self.watch:
            self.watch.cancel()
        self.destroy()

    def on_setting(self, key, _value):
        if key in ("appearance.wallpaper", "appearance.scheme"):
            self.load_wallpaper()
        if self.primary and key == "desktop.icons":
            self.load_icons()
        if self.primary and key in ("desktop.widgets", "plugins.enabled", "panel.clock_24h"):
            GLib.idle_add(lambda: self.load_widgets() or False)

    def load_wallpaper(self):
        s = self.shell.settings
        chosen = Path(s.get("appearance.wallpaper")) if s.get("appearance.wallpaper") else None
        fallback = default_wallpaper(s.get("appearance.scheme"))
        geo, scale = self.monitor.get_geometry(), max(1, self.monitor.get_scale_factor())
        want = (max(640, geo.width * scale), max(480, geo.height * scale))

        def decode():
            from gi.repository import GdkPixbuf
            for p in (chosen, fallback):
                if p and p.is_file():
                    try:  # decode at screen size: a 4K picture on a small screen would waste tens of megabytes
                        _f, w, h = GdkPixbuf.Pixbuf.get_file_info(str(p))
                        k = max(want[0] / w, want[1] / h)
                        picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p), round(w * min(k, 1)), round(h * min(k, 1)), True)
                        soft = glass.frosted(picture, geo.width, geo.height)
                        return picture, soft, glass.brightness(soft)
                    except (GLib.Error, ZeroDivisionError) as e:
                        self.shell.log.warning("wallpaper %s: %s", p, e)
            return None

        def show(found):
            if found:
                self.picture.set_paintable(glass.texture(found[0]))
                glass.set_backdrop(self.monitor.get_connector(), found[1], geo.width, geo.height)   # what glass shows under the mica material
                # Text that sits straight on the picture (icon names, the clock) is white on a dark picture and dark on a light one.
                (self.add_css_class if found[2] > 0.62 else self.remove_css_class)("on-bright")
        ui.run_async(decode, show)

    # -- icons
    def load_icons(self):
        self.icons.remove_all()
        if not self.shell.settings.get("desktop.icons"):
            return
        try:
            entries = sorted((p for p in self.folder.iterdir() if not p.name.startswith(".")), key=lambda p: (not p.is_dir(), p.name.casefold()))
        except OSError as e:
            self.shell.log.warning("desktop folder: %s", e)
            return
        for p in entries[:200]:
            name, icon = p.name, None
            if p.suffix == ".desktop" and (info := Gio.DesktopAppInfo.new_from_filename(str(p)) if hasattr(Gio, "DesktopAppInfo") else None):
                name, icon = info.get_display_name(), info.get_icon()
            if icon is None:
                icon = Gio.content_type_get_icon("inode/directory" if p.is_dir() else Gio.content_type_guess(p.name, None)[0])
            tile = box(Gtk.Image(gicon=icon, pixel_size=44), label(name, "di", xalign=0.5, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=2, ellipsize=Pango.EllipsizeMode.END,
                       justify=Gtk.Justification.CENTER, max_width_chars=12, width_chars=12), vertical=True, spacing=6)
            child = Gtk.FlowBoxChild(child=tile, css_classes=["nx-icon"])
            child.path = p
            drag = Gtk.DragSource(actions=Gdk.DragAction.COPY)
            drag.connect("prepare", lambda _d, _x, _y, p=p: Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_list([Gio.File.new_for_path(str(p))])))
            tile.add_controller(drag)
            self.icons.append(child)

    def dropped(self, _t, files, _x, _y):
        sources = [Path(f.get_path()) for f in files.get_files() if f.get_path()]
        ui.run_async(lambda: fileops.copy([s for s in sources if s.parent != self.folder], self.folder),
                     failed=lambda e: self.shell.notifications.post("Couldn't copy to the desktop", str(e), "dialog-error-symbolic"))
        return True

    # -- context menu
    def menu(self, _g, _n, x, y):
        target = self.layer.pick(x, y, Gtk.PickFlags.DEFAULT)
        while target and not isinstance(target, Gtk.FlowBoxChild):
            target = target.get_parent()
        group, m = Gio.SimpleActionGroup(), Gio.Menu()

        def add(section, name, text, run):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_: run())
            group.add_action(a)
            section.append(text, f"desk.{name}")
        sh = self.shell
        if target is not None and hasattr(target, "path"):
            p, s = target.path, Gio.Menu()
            add(s, "open", "Open", lambda: self.open(p))
            add(s, "show", "Show in Files", lambda: sh.spawn(["nexus-app", "files", str(self.folder)]))
            m.append_section(None, s)
            s = Gio.Menu()
            add(s, "trash", "Move to trash", lambda: ui.run_async(lambda: fileops.trash([p]), failed=lambda e: sh.notifications.post("Couldn't move to trash", str(e))))
            m.append_section(None, s)
        else:
            s = Gio.Menu()
            add(s, "folder", "New folder", lambda: fileops.new_folder(self.folder))
            add(s, "file", "New text file", lambda: fileops.new_file(self.folder))
            m.append_section(None, s)
            s = Gio.Menu()
            add(s, "files", "Open in Files", lambda: sh.spawn(["nexus-app", "files", str(self.folder)]))
            add(s, "term", "Open terminal here", lambda: sh.spawn(["nexus-app", "terminal", f"--cwd={self.folder}"]))
            m.append_section(None, s)
            s = Gio.Menu()
            add(s, "wall", "Change wallpaper…", lambda: sh.settings_page("appearance"))
            add(s, "disp", "Display settings…", lambda: sh.settings_page("display"))
            add(s, "deskset", "Desktop settings…", lambda: sh.settings_page("desktop"))
            m.append_section(None, s)
        pop = Gtk.PopoverMenu.new_from_model(m)
        pop.insert_action_group("desk", group)
        pop.set_parent(self.layer)
        pop.set_has_arrow(False)
        pop.set_halign(Gtk.Align.START)
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
        pop.set_pointing_to(r)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()

    # -- widgets
    def stop_timers(self):
        for t in self.timers:
            GLib.source_remove(t)
        self.timers = []

    def load_widgets(self):
        self.stop_timers()
        ui.clear(self.widgets)
        for name in self.shell.settings.get("desktop.widgets"):
            if name in WIDGETS:
                w = getattr(self, f"widget_{name}")()
                self.widgets.append(w if w.has_css_class("w-plain") else self.framed(w))
        for _p, w in self.shell.plugins.call("widget"):
            if isinstance(w, Gtk.Widget) and w.get_parent() is None:
                self.widgets.append(self.framed(box(w, css=("w-body",))))

    def framed(self, content: Gtk.Widget) -> Gtk.Widget:
        """A widget's content on a pane of glass that leans towards the pointer."""
        pane = glass.Pane("nx-widget", monitor=self.monitor, inlaid=True)
        pane.append(content)
        return glass.Tilt(pane, angle=5.0, radius=20, halign=Gtk.Align.END)

    def every(self, seconds: int, fn):
        fn()
        self.timers.append(GLib.timeout_add_seconds(seconds, lambda: fn() or True))

    def widget_clock(self):
        now, day = label(css="w-clock", xalign=1), label(css="w-date", xalign=1)

        def tick():
            now.set_label(time.strftime("%H:%M" if self.shell.settings.get("panel.clock_24h") else "%-I:%M"))
            day.set_label(time.strftime("%A, %-d %B"))
        self.every(5, tick)
        return box(now, day, vertical=True, css=("w-plain",), halign=Gtk.Align.END)

    def widget_system(self):
        rows = {}
        col = box(vertical=True, spacing=9, css=("w-body",))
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
        self.every(4, tick)
        return col

    def widget_agenda(self):
        col = box(vertical=True, spacing=5, css=("w-body",))

        def tick():
            ui.clear(col)
            col.append(label("Next 7 days", ("small", "dim")))
            now = dt.datetime.now()
            events = calendar.Calendar().between(now, now + dt.timedelta(days=7))[:4]
            for start, e in events:
                col.append(box(label(f"{start:%a}" if e.all_day else f"{start:%a %H:%M}", ("small", "dim", "tnum"), width_chars=9), label(e.title, ellipsize=Pango.EllipsizeMode.END, max_width_chars=22), spacing=6))
            if not events:
                col.append(label("Nothing planned"))
        self.every(60, tick)
        return col

    def widget_notes(self):
        text = label(css="nb", wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=8, ellipsize=Pango.EllipsizeMode.END, max_width_chars=30)

        def tick():
            store = notes.Notes()
            pinned = next((r for r in store.list() if r["pinned"]), None)
            store.db.close()
            text.set_label(pinned["body"].strip() if pinned else "Pin a note in Notes to see it here.")
        self.every(15, tick)
        return box(text, css=("w-body",))
