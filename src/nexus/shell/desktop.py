"""The desktop surface of one monitor: wallpaper, icons from ~/Desktop, and widgets."""
from __future__ import annotations

import os
from pathlib import Path

from ..core import fileops, motion, theme, ui
from ..core.ui import Gdk, Gio, GLib, Gtk, Pango, box, button, label
from . import glass, widgets
from .layer import attach
from .taskbar import popup_menu

TRASH = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "Trash" / "files"


class Desktop(Gtk.Window):
    def __init__(self, shell, monitor, primary: bool):
        super().__init__(application=shell, css_classes=["nx-desktop"])
        self.shell, self.monitor, self.primary = shell, monitor, primary
        self.timers: list[int] = []
        attach(self, "background", "top bottom left right", "desktop", monitor, exclusive=-1, keyboard="demand")
        self.wall_due = 0
        self.picture = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hexpand=True, vexpand=True)
        self.layer = Gtk.Overlay(child=self.picture)
        self.icons = Gtk.FlowBox(orientation=Gtk.Orientation.VERTICAL, homogeneous=True, halign=Gtk.Align.START, selection_mode=Gtk.SelectionMode.MULTIPLE,
                                 activate_on_single_click=False, column_spacing=4, row_spacing=4, max_children_per_line=40)
        self.icons.connect("child-activated", lambda _f, c: self.open(c.path))
        self.widgets = box(vertical=True, spacing=12, halign=Gtk.Align.END, valign=Gtk.Align.START)
        self.inset()
        self.layer.add_overlay(self.icons)
        self.layer.add_overlay(self.widgets)
        self.set_child(self.layer)
        self.band_setup()
        click = Gtk.GestureClick(button=3)
        click.connect("released", self.menu)
        self.layer.add_controller(click)
        self.folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or Path.home() / "Desktop")
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self.dropped)
        self.layer.add_controller(drop)
        self.watches = []
        self.off = shell.settings.on_change(self.on_setting)
        self.load_wallpaper()
        if primary:
            self.folder.mkdir(parents=True, exist_ok=True)
            for folder, changed in ((self.folder, self.load_icons), (TRASH, self.trash_changed)):
                w = Gio.File.new_for_path(str(folder)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
                w.connect("changed", lambda *_, changed=changed: changed())
                self.watches.append(w)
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
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)

    def calm(self) -> bool:
        """Nothing selected and nothing focused, for as long as the person has not touched the desktop."""
        if self.pristine:
            self.icons.unselect_all()
            self.set_focus(None)
        return False

    def inset(self):
        """Keep icons and widgets clear of the taskbar."""
        room = self.shell.insets(self.monitor)
        for w in (self.icons, self.widgets):
            for side in ("top", "bottom", "start", "end"):
                getattr(w, f"set_margin_{side}")(room[side] + 16)

    def open(self, path: Path | None):
        """Open the trash (None); start a launcher the user trusts (see fileops.trusted_launcher); open anything else in its application."""
        if path is None:
            self.shell.spawn(["nexus-app", "files", "trash:///"])
            return
        if fileops.trusted_launcher(path) and hasattr(Gio, "DesktopAppInfo"):
            info = Gio.DesktopAppInfo.new_from_filename(str(path))
            if info:
                self.shell.launch(info)
                return
        self.shell.open_uri(path.as_uri())

    def dispose_desktop(self):
        self.off()
        self.stop_timers()
        for w in self.watches:
            w.cancel()
        self.destroy()

    def on_setting(self, key, _value):
        if key in ("appearance.wallpaper", "appearance.scheme", "appearance.template") and not self.wall_due:
            self.wall_due = GLib.idle_add(self.load_wallpaper)
        if self.primary and key in ("desktop.icons", "desktop.trash", "desktop.icon_size"):
            self.load_icons()
        if self.primary and key in ("desktop.widgets", "plugins.enabled", "panel.clock_24h"):
            GLib.idle_add(lambda: self.load_widgets() or False)

    def load_wallpaper(self):
        self.wall_due = 0
        s = self.shell.settings
        chosen = Path(s.get("appearance.wallpaper")) if s.get("appearance.wallpaper") else None
        fallback = theme.wallpaper(s.get("appearance.scheme"), s.get("appearance.template"))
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
                self.show_picture(glass.texture(found[0]))
                glass.set_backdrop(self.monitor.get_connector(), found[1], geo.width, geo.height)   # what glass shows under the mica material
                # Text that sits straight on the picture (icon names, the clock) is white on a dark picture and dark on a light one.
                (self.add_css_class if found[2] > 0.62 else self.remove_css_class)("on-bright")
        ui.run_async(decode, show)

    def show_picture(self, texture: Gdk.Texture):
        """The new wallpaper fades in over the old one."""
        s, old = self.shell.settings, self.picture.get_visible_child()
        new = Gtk.Picture(paintable=texture, content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        length = motion.ms(s, 700) if old is not None and motion.on(s, "wallpaper") else 0
        self.picture.add_child(new)
        self.picture.set_transition_duration(length)
        self.picture.set_visible_child(new)

        def tidy():
            while (first := self.picture.get_first_child()) is not None and first is not new:
                self.picture.remove(first)
            return False
        GLib.timeout_add(length + 100, tidy)

    # -- selecting with a frame: press on an empty spot and pull
    def band_setup(self):
        self.band = Gtk.Box(css_classes=["nx-band"], visible=False)
        self.sheet = Gtk.Fixed(can_target=False)
        self.sheet.put(self.band, 0, 0)
        self.layer.add_overlay(self.sheet)
        pull = Gtk.GestureDrag(button=1, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pull.connect("drag-begin", self.band_begin)
        pull.connect("drag-update", self.band_update)
        for sig in ("drag-end", "cancel"):
            pull.connect(sig, lambda *_: self.band.set_visible(False))
        self.layer.add_controller(pull)
        self.kept: list = []

    def empty_at(self, x: float, y: float) -> bool:
        w = self.layer.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not self.layer:
            if isinstance(w, Gtk.FlowBoxChild) or w is self.widgets:
                return False
            w = w.get_parent()
        return True

    def band_begin(self, g, x, y):
        if not self.empty_at(x, y):
            g.set_state(Gtk.EventSequenceState.DENIED)
            return
        more = bool(g.get_current_event_state() & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK))
        self.kept = self.icons.get_selected_children() if more else []
        if not more:
            self.icons.unselect_all()

    def band_update(self, g, dx, dy):
        ok, x, y = g.get_start_point()
        if not ok or (not self.band.get_visible() and abs(dx) + abs(dy) < 5):
            return
        g.set_state(Gtk.EventSequenceState.CLAIMED)
        x0, x1 = sorted((min(max(0, x), self.layer.get_width()), min(max(0, x + dx), self.layer.get_width())))
        y0, y1 = sorted((min(max(0, y), self.layer.get_height()), min(max(0, y + dy), self.layer.get_height())))
        self.sheet.move(self.band, x0, y0)
        self.band.set_size_request(max(1, round(x1 - x0)), max(1, round(y1 - y0)))
        self.band.set_visible(True)
        i = 0
        while child := self.icons.get_child_at_index(i):
            i += 1
            ok, b = child.compute_bounds(self.layer)
            hit = ok and b.get_x() < x1 and b.get_x() + b.get_width() > x0 and b.get_y() < y1 and b.get_y() + b.get_height() > y0
            (self.icons.select_child if hit or child in self.kept else self.icons.unselect_child)(child)

    def selected(self) -> list[Path]:
        """The selected files; the trash is not one."""
        return [c.path for c in self.icons.get_selected_children() if c.path is not None]

    def on_key(self, _c, key, _code, state) -> bool:
        self.pristine = False
        if key == Gdk.KEY_Delete and (chosen := self.selected()):
            self.to_trash(chosen)
        elif key == Gdk.KEY_Escape:
            self.icons.unselect_all()
        elif key == Gdk.KEY_a and state & Gdk.ModifierType.CONTROL_MASK:
            self.icons.select_all()
        else:
            return False
        return True

    # -- icons
    def load_icons(self):
        before = {c.path for c in self.each_icon()}
        self.icons.remove_all()
        self.arriving = [] if not motion.on(self.shell.settings, "desktop") else None if not before else before
        self.trash_image = None
        entries: list[Path] = []
        if self.shell.settings.get("desktop.icons"):
            try:
                entries = sorted((p for p in self.folder.iterdir() if not p.name.startswith(".")), key=lambda p: (not p.is_dir(), p.name.casefold()))
            except OSError as e:
                self.shell.log.warning("desktop folder: %s", e)
        if self.shell.settings.get("desktop.trash"):
            child = self.add_icon("Trash", Gio.ThemedIcon.new("user-trash"), None)
            self.trash_image = child.image
            drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
            drop.connect("drop", self.thrown_away)
            child.add_controller(drop)
            self.trash_changed()
        for p in entries[:200]:
            name, icon = p.name, None
            if p.suffix == ".desktop" and (info := Gio.DesktopAppInfo.new_from_filename(str(p)) if hasattr(Gio, "DesktopAppInfo") else None):
                name, icon = info.get_display_name(), info.get_icon()
            if icon is None:
                icon = Gio.content_type_get_icon("inode/directory" if p.is_dir() else Gio.content_type_guess(p.name, None)[0])
            child = self.add_icon(name, icon, p)
            if (Gio.content_type_guess(p.name, None)[0] or "").startswith("image/") and p.is_file():
                self.preview(p, child.image)

    def preview(self, path: Path, image: Gtk.Image):
        """A picture is shown as itself instead of as a sheet of paper."""
        size = self.shell.settings.get("desktop.icon_size") * 2

        def read():
            from gi.repository import GdkPixbuf
            if path.stat().st_size > 60_000_000:
                raise ValueError("too large for a preview")
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), size, size, True)
            return Gdk.Texture.new_for_pixbuf(pix.apply_embedded_orientation() or pix)
        ui.run_async(read, image.set_from_paintable, lambda e: self.shell.log.info("no preview of %s: %s", path.name, e))

    def add_icon(self, name: str, icon: Gio.Icon, path: Path | None) -> Gtk.FlowBoxChild:
        size = self.shell.settings.get("desktop.icon_size")
        image = Gtk.Image(gicon=icon, pixel_size=size)
        tile = box(image, label(name, "di", xalign=0.5, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=2, ellipsize=Pango.EllipsizeMode.END,
                   justify=Gtk.Justification.CENTER, max_width_chars=12, width_chars=12), vertical=True, spacing=6)
        child = Gtk.FlowBoxChild(child=tile, css_classes=["nx-icon"])
        child.path, child.image = path, image
        if self.arriving is None or (self.arriving and path not in self.arriving):
            child.add_css_class("fresh")
        if path is not None:
            drag = Gtk.DragSource(actions=Gdk.DragAction.COPY)
            drag.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_list([Gio.File.new_for_path(str(p)) for p in (self.selected() if child.is_selected() else [path])])))
            tile.add_controller(drag)
        self.icons.append(child)
        return child

    def each_icon(self):
        i = 0
        while child := self.icons.get_child_at_index(i):
            yield child
            i += 1

    def trash_changed(self):
        """An empty and a full bin look different."""
        if self.trash_image is not None:
            try:
                full = any(True for _ in os.scandir(TRASH))
            except OSError:
                full = False
            self.trash_image.set_from_icon_name("user-trash-full" if full else "user-trash")

    def thrown_away(self, _t, files, _x, _y):
        self.to_trash([Path(f.get_path()) for f in files.get_files() if f.get_path()])
        return True

    def to_trash(self, paths_: list[Path]):
        ui.run_async(lambda: fileops.trash(paths_), failed=lambda e: self.shell.notifications.post("Couldn't move to trash", str(e), "dialog-error-symbolic"))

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
        sh = self.shell
        if target is not None and hasattr(target, "path"):
            p = target.path
            many = self.selected()
            if p in many and len(many) > 1:
                parts = [[(f"Open {len(many)} items", lambda: [self.open(q) for q in many[:20]])], [(f"Move {len(many)} items to trash", lambda: self.to_trash(many))]]
                return self.show_menu(parts, x, y)
            self.icons.unselect_all()
            self.icons.select_child(target)
            parts = [[("Open the trash", lambda: self.open(None))], [("Hide this icon", lambda: sh.settings.set("desktop.trash", False))]] if p is None else \
                [[("Open", lambda: self.open(p)), ("Show in Files", lambda: sh.spawn(["nexus-app", "files", str(self.folder)]))], [("Move to trash", lambda: self.to_trash([p]))]]
        else:
            parts = [[("New folder", lambda: fileops.new_folder(self.folder)), ("New text file", lambda: fileops.new_file(self.folder))],
                     [("Open in Files", lambda: sh.spawn(["nexus-app", "files", str(self.folder)])), ("Open terminal here", lambda: sh.spawn(["nexus-app", "terminal", f"--cwd={self.folder}"]))],
                     [("Change wallpaper", lambda: sh.settings_page("appearance")), ("Display settings", lambda: sh.settings_page("display")),
                      ("Icons and widgets", lambda: sh.settings_page("desktop")), ("Taskbar settings", lambda: sh.settings_page("taskbar"))]]
        self.show_menu(parts, x, y)

    def show_menu(self, parts, x, y):
        pop = popup_menu(self.layer, parts)
        pop.set_has_arrow(False)
        pop.set_halign(Gtk.Align.START)
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
        pop.set_pointing_to(r)

    # -- widgets
    def stop_timers(self):
        for t in self.timers:
            GLib.source_remove(t)
        self.timers = []

    def load_widgets(self):
        self.stop_timers()
        ui.clear(self.widgets)
        for name in self.shell.settings.get("desktop.widgets"):
            if name in widgets.BUILD:
                self.widgets.append(self.framed(widgets.build(self, name)))
        for _p, w in self.shell.plugins.call("widget"):
            if isinstance(w, Gtk.Widget) and w.get_parent() is None:
                self.widgets.append(self.framed(box(w, css=("w-body",))))

    def framed(self, content: Gtk.Widget) -> Gtk.Widget:
        """A widget's content on a pane of glass that leans towards the pointer."""
        pane = glass.Pane("nx-widget", monitor=self.monitor, inlaid=True)
        pane.append(content)
        pane.set_hexpand(True)
        return glass.Tilt(pane, angle=0, radius=20)

    def every(self, seconds: int, fn):
        fn()
        self.timers.append(GLib.timeout_add_seconds(seconds, lambda: fn() or True))
