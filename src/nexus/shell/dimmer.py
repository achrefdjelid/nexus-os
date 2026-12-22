"""Windows that lie over a whole display: one darkens it, for screens whose own brightness the computer cannot reach; one shows its number."""
from __future__ import annotations

import cairo

from ..core.ui import GLib, Gtk, box, label
from .layer import attach


class Dimmer(Gtk.Window):
    def __init__(self, shell, monitor):
        super().__init__(application=shell, css_classes=["nx-dimmer"], focusable=False, can_target=False)
        attach(self, "overlay", "top bottom left right", "dimmer", monitor, exclusive=-1)
        self.black = Gtk.Box(css_classes=["black"], hexpand=True, vexpand=True)
        self.set_child(self.black)
        self.connect("map", lambda *_: self.get_surface().set_input_region(cairo.Region()))   # the pointer goes straight through

    def show_level(self, percent: int):
        self.black.set_opacity(1 - percent / 100)
        self.set_visible(percent < 100)


class Number(Gtk.Window):
    """The number Settings gives a display, shown on that display for a moment."""

    def __init__(self, shell, monitor, number: int):
        super().__init__(application=shell, css_classes=["nx-dimmer"], focusable=False, can_target=False)
        attach(self, "overlay", "", "identify", monitor, exclusive=-1)
        self.set_child(box(label(str(number), "n", xalign=0.5), label(monitor.get_connector() or "", xalign=0.5), vertical=True, css=("identify",)))
        self.connect("map", lambda *_: self.get_surface().set_input_region(cairo.Region()))
        GLib.timeout_add(2600, lambda: self.destroy() and False)
