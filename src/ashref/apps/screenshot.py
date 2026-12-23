"""Screenshot: photograph the screen, one display, a window or an area, then draw on it, copy it or save it."""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import cairo

from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, box, button, label, run_async
from ..core.wayfire import Wayfire

MODES = [("screen", "Everything", "video-display-symbolic"), ("display", "This display", "ashref-display-symbolic"), ("window", "A window", "ashref-window-symbolic"), ("area", "An area", "edit-select-all-symbolic")]
TOOLS = [("pen", "Pen", "document-edit-symbolic"), ("arrow", "Arrow", "ashref-arrow-symbolic"), ("box", "Box", "checkbox-symbolic"), ("mark", "Highlighter", "format-text-underline-symbolic"),
         ("hide", "Hide what is private", "view-conceal-symbolic")]
COLORS = ["#ff4d6d", "#a06bff", "#38d5ee", "#ffd23f", "#ffffff", "#0b0713"]


def folder() -> Path:
    return Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or Path.home() / "Pictures") / "Screenshots"


def draw_mark(cr: cairo.Context, m: dict, picture: cairo.ImageSurface) -> None:
    """One stroke, in the picture's own pixels, so that the preview and the saved file are the same."""
    pts, w = m["points"], m["width"]
    r, g, b = (int(m["color"][i:i + 2], 16) / 255 for i in (1, 3, 5))
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_source_rgb(r, g, b)
    cr.set_line_width(w)
    if m["tool"] == "pen":
        cr.move_to(x0, y0)
        for p in pts[1:]:
            cr.line_to(*p)
        if len(pts) == 1:
            cr.line_to(x0 + 0.1, y0)
        cr.stroke()
    elif m["tool"] == "mark":
        cr.set_source_rgba(r, g, b, 0.38)
        cr.set_line_width(w * 5)
        cr.set_line_cap(cairo.LINE_CAP_BUTT)
        cr.move_to(x0, y0)
        cr.line_to(x1, y1)
        cr.stroke()
    elif m["tool"] == "box":
        cr.rectangle(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
        cr.stroke()
    elif m["tool"] == "arrow":
        a, head = math.atan2(y1 - y0, x1 - x0), w * 4.5
        cr.move_to(x0, y0)
        cr.line_to(x1 - math.cos(a) * head * 0.7, y1 - math.sin(a) * head * 0.7)
        cr.stroke()
        cr.move_to(x1, y1)
        for turn in (0.45, -0.45):
            cr.line_to(x1 - math.cos(a + turn) * head, y1 - math.sin(a + turn) * head)
        cr.close_path()
        cr.fill()
    elif m["tool"] == "hide":
        # Large blocks of the average colour. Each block is one colour, so what was there cannot be computed back.
        x, y, bw, bh = int(min(x0, x1)), int(min(y0, y1)), int(abs(x1 - x0)), int(abs(y1 - y0))
        if bw > 2 and bh > 2:
            cols, rows = max(1, bw // 24), max(1, bh // 24)
            small = cairo.ImageSurface(cairo.FORMAT_RGB24, cols, rows)
            c = cairo.Context(small)
            c.scale(cols / bw, rows / bh)
            c.set_source_surface(picture, -x, -y)
            c.get_source().set_filter(cairo.FILTER_GOOD)
            c.paint()
            cr.save()
            cr.rectangle(x, y, bw, bh)
            cr.clip()
            cr.translate(x, y)
            cr.scale(bw / cols, bh / rows)
            cr.set_source_surface(small, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
            cr.paint()
            cr.restore()


class Screenshot(AshrefApp):
    name = "Screenshot"
    size = (980, 660)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.picture: cairo.ImageSurface | None = None
        self.marks: list[dict] = []
        self.undone: list[dict] = []
        self.saved: Path | None = None
        self.mode, self.tool, self.color = "area", "pen", COLORS[0]
        self.work = Path(tempfile.mkdtemp(prefix="ashref-shot-", dir=GLib.get_user_runtime_dir()))
        self.connect("shutdown", lambda *_: [f.unlink(missing_ok=True) for f in self.work.glob("*")] and self.work.rmdir())

    def build(self):
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        # -- choose what to take
        modes = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, homogeneous=True)
        first = None
        for ident, text, icon in MODES:
            b = Gtk.ToggleButton(child=box(Gtk.Image(icon_name=icon, pixel_size=32), label(text, "heading", xalign=0.5), vertical=True, spacing=10, margin_top=16, margin_bottom=14, margin_start=16, margin_end=16),
                                 css_classes=["shot-mode"], group=first, active=ident == self.mode, width_request=136)
            first = first or b
            b.connect("toggled", lambda b, ident=ident: b.get_active() and setattr(self, "mode", ident))
            modes.append(b)
        self.pointer = Adw.SwitchRow(title="Include the pointer")
        self.delay = Adw.SpinRow.new_with_range(0, 30, 1)
        self.delay.set_title("Wait before taking it")
        self.delay.set_subtitle("Seconds, for example to open a menu first")
        options = Adw.PreferencesGroup()
        options.add(self.delay)
        options.add(self.pointer)
        go = button("camera-photo-symbolic", label="Take screenshot", click=self.take, css=("pill", "suggested-action"))
        go.set_halign(Gtk.Align.CENTER)
        hint = label("Print takes the whole screen at once · Shift + Print an area · Super + Shift + S opens this window", ("dim", "small"), wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER)
        self.stack.add_named(Adw.Clamp(child=box(label("What should it show?", "title-2", xalign=0.5), modes, options, go, hint, vertical=True, spacing=22, valign=Gtk.Align.CENTER, margin_start=16, margin_end=16), maximum_size=620), "choose")
        # -- draw on it
        self.canvas = Gtk.DrawingArea(hexpand=True, vexpand=True, css_classes=["stage"])
        self.canvas.set_draw_func(self.draw)
        self.canvas.set_cursor(Gdk.Cursor.new_from_name("crosshair"))
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self.begin)
        drag.connect("drag-update", self.stroke)
        self.canvas.add_controller(drag)
        tools = box(spacing=4, css=("toolbar",), halign=Gtk.Align.CENTER)
        first = None
        for ident, text, icon in TOOLS:
            b = Gtk.ToggleButton(icon_name=icon, tooltip_text=text, group=first, active=ident == self.tool, css_classes=["flat"])
            first = first or b
            b.connect("toggled", lambda b, ident=ident: b.get_active() and setattr(self, "tool", ident))
            tools.append(b)
        tools.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, margin_start=6, margin_end=6))
        css = Gtk.CssProvider()
        css.load_from_string("".join(f".shotcolor-{n} {{ background: {c}; }}" for n, c in enumerate(COLORS)))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 3)
        first = None
        for n, c in enumerate(COLORS):
            b = Gtk.ToggleButton(css_classes=["swatch", "small-swatch", f"shotcolor-{n}"], group=first, active=n == 0, valign=Gtk.Align.CENTER, tooltip_text=("Red", "Violet", "Cyan", "Yellow", "White", "Black")[n])
            first = first or b
            b.connect("toggled", lambda b, c=c: b.get_active() and setattr(self, "color", c))
            tools.append(b)
        tools.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, margin_start=6, margin_end=6))
        tools.append(button("edit-undo-symbolic", tip="Undo (Ctrl+Z)", click=self.undo, css=("flat",)))
        tools.append(button("edit-redo-symbolic", tip="Redo (Ctrl+Shift+Z)", click=self.redo, css=("flat",)))
        self.stack.add_named(box(tools, self.canvas, vertical=True), "edit")
        header = Adw.HeaderBar()
        self.again = button("camera-photo-symbolic", label="New", click=self.new)
        header.pack_start(self.again)
        self.b_save = button(label="Save", click=self.save, css=("suggested-action",))
        self.b_copy = button("edit-copy-symbolic", tip="Copy (Ctrl+C)", click=self.copy)
        self.b_as = button("document-save-as-symbolic", tip="Save as… (Ctrl+Shift+S)", click=self.save_as)
        for b in (self.b_save, self.b_copy, self.b_as):
            header.pack_end(b)
        w = self.window(self.stack, header)
        for name, run, *keys in (("copy", self.copy, "<Control>c"), ("save", self.save, "<Control>s"), ("save-as", self.save_as, "<Control><Shift>s"), ("undo", self.undo, "<Control>z"),
                                 ("redo", self.redo, "<Control><Shift>z"), ("new", self.new, "<Control>n"), ("take", lambda: self.picture is None and self.take(), "Return")):
            self.action(name, run, *keys)
        self.show_page()
        return w

    def do_open(self, files, _n, _hint):
        self.activate()
        if files and files[0].get_path():
            self.load(Path(files[0].get_path()), saved=True)

    def show_page(self):
        edit = self.picture is not None
        self.stack.set_visible_child_name("edit" if edit else "choose")
        for b in (self.again, self.b_save, self.b_copy, self.b_as):
            b.set_visible(edit)

    # -- taking it ---------------------------------------------------------------------------------------------
    def take(self):
        """The app's own window steps aside, and comes back with the picture."""
        w = self.get_active_window() or self.get_windows()[0]
        wait, mode, pointer = int(self.delay.get_value()), self.mode, self.pointer.get_active()
        monitor = w.get_display().get_monitor_at_surface(w.get_surface())
        here = monitor.get_connector() if monitor else ""
        self.hold()
        w.set_visible(False)

        def work():
            time.sleep(0.35 + (wait if mode in ("screen", "display") else 0))
            where = []
            if mode == "display" and here:
                where = ["-o", here]
            elif mode in ("window", "area"):
                spots = ""
                if mode == "window":
                    wf = Wayfire()
                    try:
                        offset = {o["id"]: o["geometry"] for o in wf.outputs()}
                        spots = "\n".join(f"{v['geometry']['x'] + offset.get(v['output-id'], {}).get('x', 0)},{v['geometry']['y'] + offset.get(v['output-id'], {}).get('y', 0)} {v['geometry']['width']}x{v['geometry']['height']}"
                                          for v in wf.views() if not v.get("minimized") and v.get("role", "toplevel") == "toplevel" and v.get("mapped", True))
                    finally:
                        wf.close()
                    if not spots:
                        raise RuntimeError("There is no window to photograph.")
                p = subprocess.run(["slurp", *(["-r"] if mode == "window" else []), "-b", "0c182766", "-c", "6db5bbff", "-w", "2"], input=spots, capture_output=True, text=True)
                if p.returncode:
                    return None               # Escape: nothing was chosen
                where = ["-g", p.stdout.strip()]
                time.sleep(0.2 + wait)
            out = self.work / f"{time.time_ns()}.png"
            subprocess.run(["grim", *(["-c"] if pointer else []), *where, str(out)], check=True, capture_output=True)
            return out

        def back():
            w.set_visible(True)
            w.present()
            self.release()

        def done(out):
            back()
            if out:
                self.load(out)
        run_async(work, done, lambda e: (back(), self.error("The screenshot wasn't taken", (e.stderr or b"").decode() if isinstance(e, subprocess.CalledProcessError) else e)))

    def load(self, path: Path, saved: bool = False):
        try:
            if path.suffix.lower() == ".png":
                self.picture = cairo.ImageSurface.create_from_png(str(path))
            else:
                t = Gdk.Texture.new_from_filename(str(path))
                copy = self.work / "open.png"
                t.save_to_png(str(copy))
                self.picture = cairo.ImageSurface.create_from_png(str(copy))
        except (OSError, cairo.Error, GLib.Error, MemoryError) as e:
            return self.error("Couldn't open the picture", e)
        self.marks, self.undone, self.saved = [], [], path if saved else None
        self.show_page()
        self.canvas.queue_draw()

    def new(self):
        self.picture, self.marks = None, []
        self.show_page()

    # -- drawing -----------------------------------------------------------------------------------------------
    def frame(self) -> tuple[float, float, float]:
        w, h, iw, ih = self.canvas.get_width(), self.canvas.get_height(), self.picture.get_width(), self.picture.get_height()
        k = min(1.0, (w - 24) / iw, (h - 24) / ih)
        return max(k, 0.01), round((w - iw * k) / 2), round((h - ih * k) / 2)

    def draw(self, _area, cr, _w, _h):
        if self.picture:
            k, x, y = self.frame()
            cr.translate(x, y)
            cr.scale(k, k)
            cr.rectangle(0, 0, self.picture.get_width(), self.picture.get_height())
            cr.clip()
            cr.set_source_surface(self.picture, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_GOOD)
            cr.paint()
            for m in self.marks:
                draw_mark(cr, m, self.picture)

    def begin(self, _g, x, y):
        if self.picture:
            k, ox, oy = self.frame()
            self.marks.append({"tool": self.tool, "color": self.color, "width": 4 / k, "points": [((x - ox) / k, (y - oy) / k)]})
            self.undone = []
            self.canvas.queue_draw()

    def stroke(self, g, dx, dy):
        if self.picture and self.marks:
            k, ox, oy = self.frame()
            _ok, x, y = g.get_start_point()
            self.marks[-1]["points"].append(((x + dx - ox) / k, (y + dy - oy) / k))
            self.canvas.queue_draw()

    def undo(self):
        if self.marks:
            self.undone.append(self.marks.pop())
            self.canvas.queue_draw()

    def redo(self):
        if self.undone:
            self.marks.append(self.undone.pop())
            self.canvas.queue_draw()

    # -- keeping it --------------------------------------------------------------------------------------------
    def finished(self, path: Path):
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.picture.get_width(), self.picture.get_height())
        cr = cairo.Context(out)
        cr.set_source_surface(self.picture, 0, 0)
        cr.paint()
        for m in self.marks:
            draw_mark(cr, m, self.picture)
        out.write_to_png(str(path))

    def copy(self):
        if self.picture:
            path = self.work / "copy.png"
            self.finished(path)
            with open(path, "rb") as f:
                subprocess.run(["wl-copy", "--type", "image/png"], stdin=f, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            self.toast("Copied")

    def save(self):
        if self.picture:
            folder().mkdir(parents=True, exist_ok=True)
            self.write(folder() / time.strftime("Screenshot %Y-%m-%d %H.%M.%S.png"))

    def save_as(self):
        if self.picture:
            self.pick_save(lambda p: self.write(p if p.suffix else p.with_suffix(".png")), time.strftime("Screenshot %Y-%m-%d %H.%M.%S.png"))

    def write(self, path: Path):
        try:
            self.finished(path)
        except (OSError, cairo.Error) as e:
            return self.error("The picture wasn't saved", e)
        self.saved = path
        self.toast(f"Saved as {path.name}", "Show", lambda: subprocess.Popen(["ashref-app", "files", str(path.parent)], start_new_session=True))


def main() -> int:
    return Screenshot().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
