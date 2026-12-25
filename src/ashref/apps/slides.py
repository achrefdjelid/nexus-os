"""The pages of a document on the whole screen, one at a time, as in a talk. The next page is drawn before it is asked for."""
from __future__ import annotations

import time

import cairo

from ..core.ui import Adw, Gdk, Gtk, GLib, box, button, label

FADE = 220                   # milliseconds from one page to the next
REST = 2200                  # milliseconds after which the pointer and the buttons go away


class Slides:
    def __init__(self, app, doc, page: int, turn: int, left):
        self.app, self.doc, self.at, self.turn, self.left = app, doc, page, turn, left
        self.count, self.kept, self.old, self.part, self.cover, self.typed = doc.get_n_pages(), {}, None, 1.0, None, ""
        self.begun, self.rest, self.ahead, self.over = time.monotonic(), 0, 0, False
        behind = app.get_active_window()
        self.w = Gtk.ApplicationWindow(application=app, title=f"{app.title()}: presentation", decorated=False, css_classes=["slides"])
        self.area = Gtk.DrawingArea(hexpand=True, vexpand=True)
        self.area.set_draw_func(self.draw)
        self.area.connect("resize", lambda *_: self.kept.clear())
        self.where = label("", ("tnum",))
        self.clock = label("", ("tnum", "dim"))
        self.bar = box(button("go-previous-symbolic", tip="Previous (←)", css=("flat", "circular"), click=lambda: self.step(-1)), self.where,
                       button("go-next-symbolic", tip="Next (→ or Space)", css=("flat", "circular"), click=lambda: self.step(1)), self.clock,
                       button("window-close-symbolic", tip="End (Esc)", css=("flat", "circular"), click=self.end), spacing=10, halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=26)
        self.bar.add_css_class("slides-bar")
        stage = Gtk.Overlay(child=self.area)
        stage.add_overlay(self.bar)
        self.w.set_child(stage)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.key)
        self.w.add_controller(keys)
        for n, by in ((1, 1), (3, -1)):
            click = Gtk.GestureClick(button=n)
            click.connect("released", lambda _g, _n, _x, _y, by=by: self.step(by))
            self.area.add_controller(click)
        wheel = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL | Gtk.EventControllerScrollFlags.DISCRETE)
        wheel.connect("scroll", lambda _c, _dx, dy: self.step(1 if dy > 0 else -1) or True)
        self.area.add_controller(wheel)
        self.spot = None
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self.moved)
        self.w.add_controller(motion)
        self.ticker = GLib.timeout_add(1000, self.tick)
        self.cookie = app.inhibit(self.w, Gtk.ApplicationInhibitFlags.IDLE, "Presentation")
        self.w.connect("close-request", lambda *_: self.end() or True)
        surface = behind.get_surface() if behind else None
        monitor = surface and behind.get_display().get_monitor_at_surface(surface)
        self.w.fullscreen_on_monitor(monitor) if monitor else self.w.fullscreen()
        self.w.present()
        self.tell()
        self.hide()

    # -- drawing -----------------------------------------------------------------------------------------------
    def picture(self, n: int) -> cairo.ImageSurface:
        """The page as large as the screen allows, sharp on dense displays too."""
        k = self.area.get_scale_factor()
        w, h = self.area.get_width() * k, self.area.get_height() * k
        if n not in self.kept:
            from .reader import turned
            page = self.doc.get_page(n)
            pw, ph = page.get_size()
            sw, sh = (ph, pw) if self.turn % 2 else (pw, ph)
            z = min(w / sw, h / sh)
            s = cairo.ImageSurface(cairo.FORMAT_RGB24, max(1, round(sw * z)), max(1, round(sh * z)))
            cr = cairo.Context(s)
            cr.set_source_rgb(1, 1, 1)
            cr.paint()
            cr.scale(z, z)
            turned(cr, self.turn, pw, ph)
            page.render(cr)
            self.kept[n] = s
            for far in [i for i in self.kept if abs(i - self.at) > 1 and i != self.old]:
                del self.kept[far]
        return self.kept[n]

    def draw(self, _a, cr, w, h):
        cr.set_source_rgb(*(self.cover or (0, 0, 0)))
        cr.paint()
        if self.cover:
            return
        k = self.area.get_scale_factor()
        if self.over:
            cr.set_source_rgb(0.75, 0.75, 0.75)
            cr.set_font_size(20)
            text = "End of the presentation. Press Esc to leave."
            e = cr.text_extents(text)
            cr.move_to((w - e.width) / 2, h / 2)
            cr.show_text(text)
            return
        for n, part in ((self.old, 1.0), (self.at, self.part)) if self.old is not None and self.part < 1 else ((self.at, 1.0),):
            s = self.picture(n)
            cr.save()
            if n != self.old:                       # a page of another shape must not leave the old one at its sides
                cr.set_source_rgba(0, 0, 0, part)
                cr.paint()
            cr.scale(1 / k, 1 / k)
            cr.set_source_surface(s, round((w * k - s.get_width()) / 2), round((h * k - s.get_height()) / 2))
            cr.paint_with_alpha(part)
            cr.restore()
        if not self.ahead and self.at + 1 < self.count and self.at + 1 not in self.kept:
            self.ahead = GLib.idle_add(self.prepare)

    def prepare(self) -> bool:
        self.ahead = 0
        if self.w is not None and self.at + 1 < self.count:
            self.picture(self.at + 1)
        return False

    # -- moving ------------------------------------------------------------------------------------------------
    def show(self, n: int):
        n = max(0, min(self.count - 1, n))
        self.cover = None
        if n != self.at or self.over:
            self.old, self.at, self.over = (None if self.over else self.at), n, False
            if self.old is not None and self.w.get_settings().get_property("gtk-enable-animations"):
                self.part = 0.0
                self.fade = Adw.TimedAnimation.new(self.area, 0, 1, FADE, Adw.CallbackAnimationTarget.new(self.faded))
                self.fade.play()
            else:
                self.part = 1.0
        self.tell()
        self.area.queue_draw()

    def faded(self, v: float):
        self.part = v
        if v >= 1:
            self.old = None
        self.area.queue_draw()

    def step(self, by: int):
        if self.cover:
            self.cover = None
            self.area.queue_draw()
        elif by > 0 and self.at == self.count - 1:
            if self.over:
                self.end()
            else:
                self.over = True
                self.area.queue_draw()
        elif self.over:
            self.show(self.at)
        else:
            self.show(self.at + by)

    def key(self, _c, val, _code, state) -> bool:
        name = Gdk.keyval_name(val) or ""
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK):
            return False
        if name.removeprefix("KP_").isdigit():                 # a number and Enter go to that page
            self.typed = (self.typed + name[-1])[-5:]
            self.tell()
            return True
        if name in ("Return", "KP_Enter") and self.typed:
            self.show(int(self.typed) - 1 if int(self.typed) else 0)
        elif name in ("Right", "Down", "Page_Down", "KP_Page_Down", "space", "Return", "KP_Enter", "n", "N"):
            self.step(1)
        elif name in ("Left", "Up", "Page_Up", "KP_Page_Up", "BackSpace", "p", "P"):
            self.step(-1)
        elif name in ("Home", "End"):
            self.show(0 if name == "Home" else self.count - 1)
        elif name in ("b", "B", "period", "w", "W"):           # an empty screen, while something else is spoken of
            want = (1, 1, 1) if name in "wW" else (0, 0, 0.001)
            self.cover = None if self.cover == want else want
            self.area.queue_draw()
        elif name in ("Escape", "F5", "F11", "q", "Q"):
            self.end()
        else:
            return False
        self.typed = ""
        self.tell()
        return True

    # -- the buttons -------------------------------------------------------------------------------------------
    def tell(self):
        self.where.set_label(f"Go to {self.typed}" if self.typed else f"{self.at + 1} of {self.count}")
        s = int(time.monotonic() - self.begun)
        self.clock.set_label(f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}")

    def tick(self) -> bool:
        self.tell()
        return True

    def moved(self, _c, x, y):
        if self.spot is not None and abs(x - self.spot[0]) + abs(y - self.spot[1]) > 3:         # the window coming up under a still pointer is no movement
            self.bar.set_visible(True)
            self.w.set_cursor(None)
            if self.rest:
                GLib.source_remove(self.rest)
            self.rest = GLib.timeout_add(REST, self.hide)
        self.spot = x, y

    def hide(self) -> bool:
        self.rest = 0
        self.bar.set_visible(False)
        self.w.set_cursor(Gdk.Cursor.new_from_name("none"))
        return False

    def end(self):
        if self.w is None:
            return
        w, self.w = self.w, None
        for source in (self.ticker, self.rest, self.ahead):
            if source:
                GLib.source_remove(source)
        self.app.uninhibit(self.cookie)
        w.destroy()
        self.left(self.at)
