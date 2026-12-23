"""Image Viewer: step through the pictures of a folder, zoom, rotate, set as wallpaper."""
from __future__ import annotations

import sys
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

from ..core import fileops  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, box, button, label, run_async  # noqa: E402

SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".tif", ".tiff", ".ico", ".avif"}


class Images(AshrefApp):
    name = "Images"
    size = (1000, 720)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.files: list[Path] = []
        self.index, self.zoom, self.fit, self.pixbuf, self.pending = 0, 1.0, True, None, None

    def title(self):
        return "Image Viewer"

    def build(self):
        self.picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.scroll = Gtk.ScrolledWindow(child=self.picture, css_classes=["stage"], vexpand=True)
        self.empty = Adw.StatusPage(icon_name="org.ashrefos.Images", title="Open a picture", description="Drop an image here, or choose one.")
        self.empty.set_child(button(label="Open…", click=self.open_dialog, css=("pill", "suggested-action")))
        self.empty.get_child().set_halign(Gtk.Align.CENTER)
        self.stack = Gtk.Stack()
        self.stack.add_named(self.empty, "empty"); self.stack.add_named(self.scroll, "image")
        self.info = label("", hexpand=True)
        self.zoom_label = label("")
        self.header = Adw.HeaderBar()
        self.header.pack_start(button("document-open-symbolic", tip="Open (Ctrl+O)", click=self.open_dialog))
        self.b_prev = button("go-previous-symbolic", tip="Previous (Left)", click=lambda: self.step(-1))
        self.b_next = button("go-next-symbolic", tip="Next (Right)", click=lambda: self.step(1))
        self.header.pack_start(self.b_prev); self.header.pack_start(self.b_next)
        menu = Gio.Menu()
        for text, action in (("Set as wallpaper", "app.wallpaper"), ("Copy", "app.copy"), ("Save a rotated copy…", "app.save-copy"), ("Show in Files", "app.reveal"),
                             ("Move to trash", "app.trash"), ("Full screen", "app.fullscreen")):
            menu.append(text, action)
        self.header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True, tooltip_text="Menu"))
        for icon, tip, run in (("object-rotate-right-symbolic", "Rotate right (R)", lambda: self.rotate(-90)), ("object-rotate-left-symbolic", "Rotate left (L)", lambda: self.rotate(90)),
                               ("zoom-in-symbolic", "Zoom in (+)", lambda: self.set_zoom(self.zoom * 1.25)), ("zoom-out-symbolic", "Zoom out (−)", lambda: self.set_zoom(self.zoom / 1.25)),
                               ("zoom-fit-best-symbolic", "Fit the window (F)", lambda: self.set_fit(True))):
            self.header.pack_end(button(icon, tip=tip, click=run))
        self.bar = box(self.info, self.zoom_label, spacing=12, css=("statusbar",))
        w = self.window(box(self.stack, self.bar, vertical=True), self.header)
        for name, run, keys in (("open", self.open_dialog, ["<Control>o"]), ("next", lambda: self.step(1), ["Right", "space", "Page_Down"]),
                                ("prev", lambda: self.step(-1), ["Left", "BackSpace", "Page_Up"]), ("zoom-in", lambda: self.set_zoom(self.zoom * 1.25), ["plus", "equal", "KP_Add"]),
                                ("zoom-out", lambda: self.set_zoom(self.zoom / 1.25), ["minus", "KP_Subtract"]), ("fit", lambda: self.set_fit(True), ["f"]),
                                ("actual", lambda: self.set_zoom(1.0), ["1", "<Control>0"]), ("rot-r", lambda: self.rotate(-90), ["r"]), ("rot-l", lambda: self.rotate(90), ["l"]),
                                ("fullscreen", self.toggle_fullscreen, ["F11"]), ("leave", lambda: w.is_fullscreen() and self.toggle_fullscreen(), ["Escape"]),
                                ("trash", self.trash, ["Delete"]), ("wallpaper", self.wallpaper, []), ("copy", self.copy, ["<Control>c"]),
                                ("save-copy", self.save_copy, []), ("reveal", self.reveal, [])):
            self.action(name, run, *keys)
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self.on_scroll)
        self.scroll.add_controller(scroll)
        self.scroll.add_css_class("own-wheel")
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda *_: setattr(self, "origin", (self.scroll.get_hadjustment().get_value(), self.scroll.get_vadjustment().get_value())))
        drag.connect("drag-update", lambda _g, dx, dy: (self.scroll.get_hadjustment().set_value(self.origin[0] - dx), self.scroll.get_vadjustment().set_value(self.origin[1] - dy)))
        self.scroll.add_controller(drag)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _t, value, *_: self.open_path(Path(value.get_files()[0].get_path())) or True)
        w.add_controller(drop)
        self.update_ui()
        if self.pending:
            self.open_path(self.pending)
        return w

    def do_open(self, files, _n, _hint):
        path = next((Path(f.get_path()) for f in files if f.get_path()), None)
        if self.get_active_window() is None:
            self.pending = path
            self.activate()
        elif path:
            self.open_path(path)
            self.get_active_window().present()

    def open_dialog(self):
        self.pick_open(lambda p: self.open_path(p[0]), "Open a picture", patterns=("image/*",))

    def open_path(self, path: Path):
        path = path.absolute()
        try:
            siblings = sorted((p for p in path.parent.iterdir() if p.suffix.lower() in SUFFIXES and p.is_file()), key=lambda p: p.name.casefold())
        except OSError:
            siblings = []
        self.files = siblings if path in siblings else [path]
        self.index = self.files.index(path)
        self.load()

    def current(self) -> Path | None:
        return self.files[self.index] if self.files else None

    def step(self, by: int):
        if len(self.files) > 1:
            self.index = (self.index + by) % len(self.files)
            self.load()

    def load(self):
        path = self.current()
        def done(pix):
            if path != self.current():
                return
            self.pixbuf = pix
            self.fit = True
            self.show_pixbuf()
        def failed(e):
            self.pixbuf = None
            self.update_ui()
            self.error(f"Couldn't open {path.name}", e)
        run_async(lambda: GdkPixbuf.Pixbuf.new_from_file(str(path)).apply_embedded_orientation(), done, failed)

    def show_pixbuf(self):
        self.picture.set_paintable(Gdk.Texture.new_for_pixbuf(self.pixbuf))
        self.set_fit(self.fit) if self.fit else self.set_zoom(self.zoom)
        self.update_ui()

    def update_ui(self):
        path, has = self.current(), self.pixbuf is not None
        self.stack.set_visible_child_name("image" if has else "empty")
        self.bar.set_visible(has)
        for b in (self.b_prev, self.b_next):
            b.set_sensitive(len(self.files) > 1)
        w = self.get_active_window()
        if has and path:
            if w:
                w.set_title(path.name)
            try:
                size = fileops.human_size(path.stat().st_size)
            except OSError:
                size = ""
            self.info.set_label(f"{self.index + 1} of {len(self.files)} · {self.pixbuf.get_width()} × {self.pixbuf.get_height()} · {size}")

    # -- zoom
    def fit_scale(self) -> float:
        if not self.pixbuf:
            return 1.0
        w, h = self.scroll.get_width() or 800, self.scroll.get_height() or 600
        return min(w / self.pixbuf.get_width(), h / self.pixbuf.get_height(), 1.0)

    def set_fit(self, fit: bool):
        self.fit = fit
        if fit:
            self.picture.set_size_request(-1, -1)
            self.picture.set_can_shrink(True)
            self.picture.set_halign(Gtk.Align.FILL); self.picture.set_valign(Gtk.Align.FILL)
            self.zoom = self.fit_scale()
            self.zoom_label.set_label("Fit")

    def set_zoom(self, zoom: float):
        if not self.pixbuf:
            return
        self.fit = False
        self.zoom = max(0.05, min(16.0, zoom))
        self.picture.set_can_shrink(True)
        self.picture.set_halign(Gtk.Align.CENTER); self.picture.set_valign(Gtk.Align.CENTER)
        self.picture.set_size_request(int(self.pixbuf.get_width() * self.zoom), int(self.pixbuf.get_height() * self.zoom))
        self.zoom_label.set_label(f"{self.zoom * 100:.0f}%")

    def on_scroll(self, controller, _dx, dy):
        if controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK or self.fit:
            self.set_zoom((self.fit_scale() if self.fit else self.zoom) * (1.15 if dy < 0 else 1 / 1.15))
            return True
        return False

    def rotate(self, degrees: int):
        if self.pixbuf:
            self.pixbuf = self.pixbuf.rotate_simple(GdkPixbuf.PixbufRotation.COUNTERCLOCKWISE if degrees > 0 else GdkPixbuf.PixbufRotation.CLOCKWISE)
            self.show_pixbuf()

    def toggle_fullscreen(self):
        w = self.get_active_window()
        full = not w.is_fullscreen()
        w.fullscreen() if full else w.unfullscreen()
        self.header.set_visible(not full); self.bar.set_visible(not full and self.pixbuf is not None)

    # -- actions on the file
    def wallpaper(self):
        if self.current():
            self.settings.set("appearance.wallpaper", str(self.current()))
            self.toast("Wallpaper changed")

    def copy(self):
        if self.pixbuf:
            self.get_active_window().get_clipboard().set_texture(Gdk.Texture.new_for_pixbuf(self.pixbuf))
            self.toast("Image copied")

    def save_copy(self):
        path = self.current()
        if not self.pixbuf or not path:
            return
        def save(target: Path):
            kind = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp", ".bmp": "bmp", ".tif": "tiff", ".tiff": "tiff"}.get(target.suffix.lower())
            if kind is None:
                target, kind = target.with_suffix(".png"), "png"
            try:
                self.pixbuf.savev(str(target), kind, [], [])
            except GLib.Error as e:
                return self.error("Couldn't save the picture", e)
            self.toast(f"Saved {target.name}")
        self.pick_save(save, f"{path.stem} (rotated){path.suffix if path.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp') else '.png'}")

    def reveal(self):
        if self.current():
            Gio.AppInfo.launch_default_for_uri(self.current().parent.as_uri(), None)

    def trash(self):
        path = self.current()
        if not path:
            return
        try:
            fileops.trash([path])
        except (OSError, GLib.Error) as e:
            return self.error("Couldn't move the picture to the trash", e)
        self.files.pop(self.index)
        self.toast(f"{path.name} moved to the trash")
        if self.files:
            self.index %= len(self.files)
            self.load()
        else:
            self.pixbuf = None
            self.update_ui()


def main() -> int:
    return Images().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
