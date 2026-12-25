"""The desktop surface of one monitor: wallpaper, icons from ~/Desktop, and widgets."""
from __future__ import annotations

import os
from pathlib import Path

from ..core import fileops, launchers, looks, motion, openers, places, theme, ui
from ..core.ui import Gdk, Gio, GLib, Graphene, Gsk, Gtk, box
from . import glass, pins, widgets
from .icons import Field, Icon
from .layer import Layer, attach
from .taskbar import popup_menu

TRASH = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "Trash" / "files"


class Band(Gtk.Widget):
    """The frame that is pulled up to select icons. It is only drawn: nothing on the desktop is laid out anew while it grows."""
    __gtype_name__ = "AshrefBand"

    def __init__(self):
        super().__init__(can_target=False, hexpand=True, vexpand=True, css_classes=["nx-band"])
        self.at = None                                   # x, y, width, height

    def show_at(self, at):
        if at != self.at:
            self.at = at
            self.queue_draw()

    def do_snapshot(self, snapshot):
        if self.at is None:
            return
        line = self.get_color()                          # the style sheet gives the colour of the template
        fill = line.copy()
        fill.alpha *= 0.22
        shape = Gsk.RoundedRect()
        shape.init_from_rect(Graphene.Rect().init(*self.at), min(8, self.at[2] / 2, self.at[3] / 2))
        snapshot.push_rounded_clip(shape)
        snapshot.append_color(fill, shape.bounds)
        snapshot.pop()
        snapshot.append_border(shape, [1] * 4, [line] * 4)


class Desktop(Gtk.Window):
    def __init__(self, shell, monitor, primary: bool):
        super().__init__(application=shell, css_classes=["nx-desktop"])
        self.shell, self.monitor, self.primary = shell, monitor, primary
        self.timers: list[int] = []
        attach(self, "background", "top bottom left right", "desktop", monitor, exclusive=-1, keyboard="demand")
        self.wall_due = self.room_due = 0
        self.picture = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hexpand=True, vexpand=True)
        self.layer = Gtk.Overlay(child=self.picture)
        self.icons = Field(shell.settings)
        self.stale = False
        self.icons.connect("named", self.named)
        self.icons.connect("opened", lambda _f, icon: self.open(icon.path))
        self.widgets = box(vertical=True, spacing=12, halign=Gtk.Align.END, valign=Gtk.Align.START)
        self.icons.others = self.beside_icons
        self.inset()
        self.layer.add_overlay(self.icons)
        self.layer.add_overlay(self.widgets)
        self.set_child(self.layer)
        self.band_setup()
        click = Gtk.GestureClick(button=3)
        click.connect("released", self.menu)
        self.layer.add_controller(click)
        self.folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or Path.home() / "Desktop")
        drop = Gtk.DropTarget(actions=Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
        drop.set_gtypes([Gdk.FileList, pins.Carried])
        drop.connect("drop", self.dropped)
        self.layer.add_controller(drop)
        self.watches = []
        self.naming: Path | None = None
        self.off = shell.settings.on_change(self.on_setting)
        self.resized = monitor.connect("notify::geometry", lambda *_: self.other_size())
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
            self.icons.only(None)
            self.set_focus(None)
        return False

    def inset(self):
        """Keep icons and widgets clear of the taskbar."""
        room = self.shell.insets(self.monitor)
        for w, gap in ((self.icons, 6), (self.widgets, 16)):
            for side in ("top", "bottom", "start", "end"):
                getattr(w, f"set_margin_{side}")(room[side] + gap)
        self.look_again()

    def open(self, path: Path | None):
        """Open the trash (None); start a launcher the user trusts (see fileops.trusted_launcher); open anything else in its application."""
        if path is None:
            self.shell.spawn(["ashref-app", "files", "trash:///"])
            return
        if fileops.trusted_launcher(path) and hasattr(Gio, "DesktopAppInfo"):
            info = Gio.DesktopAppInfo.new_from_filename(str(path))
            if info:
                self.shell.launch(info)
                return
        try:
            openers.launch(Gio.File.new_for_path(str(path)), self.get_display().get_app_launch_context())
        except GLib.Error as e:
            self.shell.notifications.post(f"Couldn't open {path.name}", e.message, "dialog-warning-symbolic")

    def dispose_desktop(self):
        self.off()
        self.monitor.disconnect(self.resized)
        if self.room_due:
            GLib.source_remove(self.room_due)
            self.room_due = 0
        if self.wall_due:
            GLib.source_remove(self.wall_due)
            self.wall_due = 0
        self.stop_timers()
        for w in self.watches:
            w.cancel()
        ui.scrap(self)
        self.destroy()

    def on_setting(self, key, _value):
        if key in ("appearance.wallpaper", "appearance.scheme", "appearance.template") and not self.wall_due:
            self.wall_due = GLib.idle_add(self.load_wallpaper)
        if self.primary and key in ("desktop.icons", "desktop.trash", "desktop.icon_size", "appearance.font_size", "appearance.text_scale"):
            self.load_icons()
        if key in ("appearance.font_size", "appearance.text_scale"):
            self.look_again()
        if self.primary and key == "desktop.places":
            self.icons.settle()
        if self.primary and key in ("desktop.widgets", "plugins.enabled", "panel.clock_24h", "appearance.template"):
            GLib.idle_add(lambda: self.load_widgets() or False)

    def other_size(self) -> None:
        """Another resolution or scale. The wallpaper was read for the size the display had, and so was the frosted copy that glass shows:
        left as it was, that would lie in the wrong place under the widgets and end in the middle of one."""
        self.look_again()
        if not self.wall_due:
            self.wall_due = GLib.timeout_add(250, self.load_wallpaper)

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
                        soft = glass.frosted(picture, geo.width, geo.height, 16 if looks.of(self.shell.settings.get("appearance.template")).liquid else 48)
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
        return False

    def show_picture(self, texture: Gdk.Texture):
        """The new wallpaper fades in over the old one."""
        s, old = self.shell.settings, self.picture.get_visible_child()
        new = Gtk.Picture(paintable=texture, content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        length = motion.ms(s, 340) if old is not None and motion.on(s, "wallpaper") else 0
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
        self.band = Band()
        self.layer.add_overlay(self.band)
        pull = Gtk.GestureDrag(button=1, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        pull.connect("drag-begin", self.band_begin)
        pull.connect("drag-update", self.band_update)
        for sig in ("drag-end", "cancel"):
            pull.connect(sig, lambda *_: self.band.show_at(None))
        self.layer.add_controller(pull)
        self.kept: list = []

    def empty_at(self, x: float, y: float) -> bool:
        w = self.layer.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not self.layer:
            if isinstance(w, Icon) or w is self.widgets:
                return False
            w = w.get_parent()
        return True

    def band_begin(self, g, x, y):
        if not self.empty_at(x, y):
            g.set_state(Gtk.EventSequenceState.DENIED)
            return
        more = bool(g.get_current_event_state() & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK))
        self.kept = self.icons.selected() if more else []
        self.lying = self.icon_places()                  # they do not move while the frame is drawn
        self.set_focus(None)                             # a name that is being typed is finished by a click elsewhere
        if not more:
            self.icons.only(None)

    def band_update(self, g, dx, dy):
        ok, x, y = g.get_start_point()
        if not ok or (self.band.at is None and abs(dx) + abs(dy) < 5):
            return
        g.set_state(Gtk.EventSequenceState.CLAIMED)
        x0, x1 = sorted((min(max(0, x), self.layer.get_width()), min(max(0, x + dx), self.layer.get_width())))
        y0, y1 = sorted((min(max(0, y), self.layer.get_height()), min(max(0, y + dy), self.layer.get_height())))
        self.band.show_at((round(x0), round(y0), max(1, round(x1 - x0)), max(1, round(y1 - y0))))
        for icon, (ix, iy, iw, ih) in self.lying:
            on = ix < x1 and ix + iw > x0 and iy < y1 and iy + ih > y0 or icon in self.kept
            if on != icon.is_selected():
                icon.select(on)

    def icon_places(self) -> list[tuple[Icon, list[int]]]:
        """Each icon with its place on this display: x, y, width, height."""
        out = []
        for i in self.icons.icons:
            ok, b = i.compute_bounds(self.layer)
            if ok:
                out.append((i, [round(b.get_x()), round(b.get_y()), round(b.get_width()), round(b.get_height())]))
        return out

    def selected(self) -> list[Path]:
        """The selected files; the trash is not one."""
        return [i.path for i in self.icons.selected() if i.path is not None]

    def on_key(self, _c, key, _code, state) -> bool:
        self.pristine = False
        if any(i.entry for i in self.icons.icons):       # a name is being typed
            return False
        chosen = self.selected()
        arrows = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}
        if key == Gdk.KEY_Delete and chosen:
            self.to_trash(chosen)
        elif key == Gdk.KEY_F2 and chosen:
            self.rename(chosen[0])
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self.icons.selected():
            for i in self.icons.selected()[:20]:
                self.open(i.path)
        elif key in arrows and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.ALT_MASK):
            self.icons.step(*arrows[key])
        elif key == Gdk.KEY_Escape:
            self.icons.only(None)
        elif key == Gdk.KEY_a and state & Gdk.ModifierType.CONTROL_MASK:
            self.icons.all()
        else:
            return False
        return True

    # -- icons
    def load_icons(self):
        if any(i.entry for i in self.icons.icons):       # not while a name is being typed; it is done afterwards
            self.stale = True
            return
        self.stale = False
        before, chosen = {i.path for i in self.icons.icons}, set(self.selected())
        self.icons.clear()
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
                icon = Gio.content_type_get_icon("inode/directory" if p.is_dir() else openers.type_of(Gio.File.new_for_path(str(p))) if p.is_file() and not p.stat().st_size else Gio.content_type_guess(p.name, None)[0])
            child = self.add_icon(name, icon, p)
            if (Gio.content_type_guess(p.name, None)[0] or "").startswith("image/") and p.is_file():
                self.preview(p, child.image)
            child.select(p in chosen)
        self.icons.settle()
        if self.naming is not None:                      # a file made a moment ago: its name is asked for at once
            path, self.naming = self.naming, None
            GLib.timeout_add(180, lambda: self.rename(path) or False)      # once the menu it was made from has gone

    def preview(self, path: Path, image: Gtk.Image):
        """A picture is shown as itself instead of as a sheet of paper."""
        size = places.SIZES[self.shell.settings.get("desktop.icon_size")][0] * 2

        def read():
            from gi.repository import GdkPixbuf
            if path.stat().st_size > 60_000_000:
                raise ValueError("too large for a preview")
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), size, size, True)
            return Gdk.Texture.new_for_pixbuf(pix.apply_embedded_orientation() or pix)
        ui.run_async(read, image.set_from_paintable, lambda e: self.shell.log.info("no preview of %s: %s", path.name, e))

    def add_icon(self, name: str, icon: Gio.Icon, path: Path | None) -> Icon:
        child = Icon(self.icons, name, icon, path)
        if self.arriving is None or (self.arriving and path not in self.arriving):
            child.add_css_class("fresh")
        drag = Gtk.DragSource(actions=Gdk.DragAction.COPY | Gdk.DragAction.MOVE)

        def prepare(_d, x, y):
            if child.entry:
                return None
            self.icons.grabbed, self.icons.hold = child, (x, y)
            if path is None:                             # the trash can be moved about, but it is no file
                return pins.provider(pins.Carried("", "trash"))
            return Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_list([Gio.File.new_for_path(str(p)) for p in (self.selected() if child.is_selected() else [path])]))
        drag.connect("prepare", prepare)
        drag.connect("drag-begin", lambda d, _drag: self.shell.carry(path is not None and path.suffix == ".desktop") or self.picture_of(d, child))
        drag.connect("drag-end", lambda *_: self.shell.carry(False) or setattr(self.icons, "grabbed", None))
        child.add_controller(drag)
        self.icons.add(child)
        return child

    def picture_of(self, drag, child):
        """What hangs on the pointer: the picture alone. Several icons that are carried together show the one that was taken hold of."""
        size = child.image.get_width(), child.image.get_height()
        drag.set_icon(Gtk.WidgetPaintable.new(child.image).get_current_image(), size[0] // 2, size[1] // 2)

    # -- names
    def rename(self, path: Path):
        """Type the new name of a file in place of the old one."""
        icon = next((i for i in self.icons.icons if i.path == path), None)
        if icon is None:
            return
        self.icons.only(icon)

        def done(text: str):
            try:
                if path.suffix == ".desktop":            # what the desktop shows of a launcher is written inside it
                    fileops.name_launcher(path, text)
                    self.load_icons()
                else:
                    self.icons.renamed(path.name, fileops.rename(path, text).name)
            except (OSError, ValueError, GLib.Error) as e:
                self.shell.notifications.post("That name can't be used", getattr(e, "message", "") or str(e), "dialog-error-symbolic")
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.EXCLUSIVE)     # a menu that closes leaves the keyboard with nobody
        icon.edit(done)

    def named(self, _field):
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.ON_DEMAND)
        if self.stale:
            GLib.idle_add(lambda: self.load_icons() or False)

    def make(self, new):
        """Make a file or folder and ask for its name."""
        try:
            self.naming = new(self.folder)
        except OSError as e:
            self.shell.notifications.post("Couldn't make it", str(e), "dialog-error-symbolic")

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

    def dropped(self, _t, files, x, y):
        if self.icons.grabbed is not None:               # one of our own icons: it is moved on the desktop
            into = self.layer.pick(x, y, Gtk.PickFlags.DEFAULT)
            while into and not isinstance(into, Icon):
                into = into.get_parent()
            if into and into is not self.icons.grabbed and not into.is_selected() and into.path and into.path.is_dir() and isinstance(files, Gdk.FileList):
                self.icons.grabbed = None                # let go over a folder: into it
                chosen = [Path(f.get_path()) for f in files.get_files()]
                ui.run_async(lambda: fileops.move(chosen, into.path), failed=lambda e: self.shell.notifications.post("Couldn't move it", str(e), "dialog-error-symbolic"))
                return True
            px, py = self.layer.translate_coordinates(self.icons, x, y) or (x, y)
            self.icons.shift(px, py)
            return True
        if isinstance(files, pins.Carried):              # an application: out of the menu it comes here, off a bar it is only taken away
            info = ui.find_app(files.ident) if files.source == "menu" else None
            if info is None:
                return False
            try:
                launchers.put(info, self.folder)
            except (OSError, TypeError) as e:
                self.shell.notifications.post("Couldn't add it to the desktop", str(e), "dialog-error-symbolic")
            px, py = self.layer.translate_coordinates(self.icons, x, y) or (x, y)
            self.icons.expect(Path(info.get_filename()).name, px, py)
            files.landed = "desktop"
            return True
        if not isinstance(files, Gdk.FileList):
            return False
        sources = [Path(f.get_path()) for f in files.get_files() if f.get_path()]
        ui.run_async(lambda: fileops.copy([s for s in sources if s.parent != self.folder], self.folder),
                     failed=lambda e: self.shell.notifications.post("Couldn't copy to the desktop", str(e), "dialog-error-symbolic"))
        return True

    # -- context menu
    def menu(self, _g, _n, x, y):
        target = self.layer.pick(x, y, Gtk.PickFlags.DEFAULT)
        while target and not isinstance(target, Icon):
            target = target.get_parent()
        sh = self.shell
        if target is not None:
            p = target.path
            many = self.selected()
            if p in many and len(many) > 1:
                parts = [[(f"Open {len(many)} items", lambda: [self.open(q) for q in many[:20]])], [(f"Move {len(many)} items to trash", lambda: self.to_trash(many))]]
                return self.show_menu(parts, x, y)
            self.icons.only(target)
            parts = [[("Open the trash", lambda: self.open(None))], [("Hide this icon", lambda: sh.settings.set("desktop.trash", False))]] if p is None else \
                [[("Open", lambda: self.open(p)), *([] if p.is_dir() else [("Open with…", lambda: sh.spawn(["ashref-app", "openwith", str(p)]))]), ("Show in Files", lambda: sh.spawn(["ashref-app", "files", str(self.folder)]))], [("Rename…", lambda: GLib.timeout_add(180, lambda: self.rename(p) or False)), ("Move to trash", lambda: self.to_trash([p]))]]
        else:
            parts = [[("New folder", lambda: self.make(fileops.new_folder)), ("New text file", lambda: self.make(fileops.new_file))],
                     [("Open in Files", lambda: sh.spawn(["ashref-app", "files", str(self.folder)])), ("Open terminal here", lambda: sh.spawn(["ashref-app", "terminal", f"--cwd={self.folder}"]))],
                     [(f"{'✓ ' if sh.settings.get('desktop.icon_size') == k else ''}{n} icons", lambda k=k: sh.settings.set("desktop.icon_size", k)) for k, n in (("large", "Large"), ("medium", "Medium"), ("small", "Small"))]
                     + [("Line up the icons", lambda: sh.settings.set("desktop.places", {}))],
                     [("Change wallpaper", lambda: sh.settings_page("wallpaper")), ("Display settings", lambda: sh.settings_page("display")),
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
        while w := self.widgets.get_first_child():
            ui.scrap(w)
            self.widgets.remove(w)
        for name in self.shell.settings.get("desktop.widgets"):
            if name in widgets.BUILD:
                self.widgets.append(self.framed(widgets.build(self, name)))
        for _p, w in self.shell.plugins.call("widget"):
            if isinstance(w, Gtk.Widget) and w.get_parent() is None:
                self.widgets.append(self.framed(box(w, css=("w-body",))))
        self.leave_out()
        self.icons.settle()

    def look_again(self):
        """The display, the bars or the letters have another size: see which widgets have room now. A moment later, once GTK has the new
        letters, and once for several changes."""
        if not self.primary:
            return
        if self.room_due:
            GLib.source_remove(self.room_due)
        self.room_due = GLib.timeout_add(300, self.make_room)

    def make_room(self) -> bool:
        self.room_due = 0
        self.leave_out()
        self.icons.settle()
        return False

    def over_dock(self) -> bool:
        """Whether the dock reaches under the column of widgets."""
        dock = next((b for b in self.shell.bars.get(self.monitor, ()) if b.role == "dock"), None)
        if dock is None or dock.upright:
            return False
        room, wide = self.shell.insets(self.monitor), self.monitor.get_geometry().width
        end = room["start"] + (wide - room["start"] - room["end"] + dock.long) / 2
        return end + 8 > wide - self.widgets.get_margin_end() - self.widgets.measure(Gtk.Orientation.HORIZONTAL, -1)[1] + self.widgets.get_margin_start() + self.widgets.get_margin_end()

    def leave_out(self):
        """On a low display the widgets that say least are left out, so that none is cut off at the edge."""
        names = [n for n in self.shell.settings.get("desktop.widgets") if n in widgets.BUILD]
        some, child = [], self.widgets.get_first_child()
        while child:
            some.append(child)
            child.set_visible(True)                      # one that was left out before measures nothing
            child = child.get_next_sibling()
        by_name = dict(zip(names, some))
        # A taskbar at the bottom spans the display; the dock of the studio stands in the middle, beside the widgets, or under them where the
        # display has few points. `tall` counts one gap too many.
        below = self.widgets.get_margin_bottom() - self.widgets.get_spacing() if self.shell.settings.get("bar.layout") == "taskbar" or self.over_dock() else 8
        room = self.monitor.get_geometry().height - self.widgets.get_margin_top() - below
        wide = self.widgets.measure(Gtk.Orientation.HORIZONTAL, -1)[1] - self.widgets.get_margin_start() - self.widgets.get_margin_end()
        tall = sum(w.measure(Gtk.Orientation.VERTICAL, wide)[1] + self.widgets.get_spacing() for w in some)
        for w in [*(by_name[n] for n in ("storage", "system", "performance") if n in by_name), *reversed(some)]:
            if tall <= room or len(some) == 1:
                break
            if w.get_visible():
                tall -= w.measure(Gtk.Orientation.VERTICAL, wide)[1] + self.widgets.get_spacing()
                w.set_visible(False)

    def beside_icons(self) -> list[tuple]:
        """Where the widgets lie, seen from the icons. Asked before GTK has placed them, so it is worked out from their size."""
        out, (w, i) = [], (self.widgets, self.icons)
        x, y = i.area[0] + i.get_margin_end() - w.get_margin_end(), w.get_margin_top() - i.get_margin_top()
        child = w.get_first_child()
        wide = w.measure(Gtk.Orientation.HORIZONTAL, -1)[1] - w.get_margin_start() - w.get_margin_end()
        while child:
            if not child.get_visible():
                child = child.get_next_sibling()
                continue
            tall = child.measure(Gtk.Orientation.VERTICAL, wide)[1]
            out.append((x - wide, y, wide, tall))
            y += tall + w.get_spacing()
            child = child.get_next_sibling()
        return out

    def framed(self, content: Gtk.Widget) -> Gtk.Widget:
        """A widget's content on a pane of glass that leans towards the pointer."""
        pane = glass.Pane("nx-widget", monitor=self.monitor, inlaid=True, radius=looks.of(self.shell.settings.get("appearance.template")).corners["bar"])
        pane.append(content)
        pane.set_hexpand(True)
        return glass.Tilt(pane, angle=0, radius=looks.of(self.shell.settings.get("appearance.template")).corners["bar"])

    def every(self, seconds: int, fn):
        fn()
        self.timers.append(GLib.timeout_add_seconds(seconds, lambda: fn() or True))
