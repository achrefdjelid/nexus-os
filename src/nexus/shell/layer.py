"""Layer-shell helpers. Importing this module first makes sure libgtk4-layer-shell loads before libwayland-client."""
import ctypes

import cairo

ctypes.CDLL("libgtk4-layer-shell.so.0")

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as Layer  # noqa: E402

from ..core import motion  # noqa: E402

EDGES = {"top": Layer.Edge.TOP, "bottom": Layer.Edge.BOTTOM, "left": Layer.Edge.LEFT, "right": Layer.Edge.RIGHT}
LAYERS = {"background": Layer.Layer.BACKGROUND, "bottom": Layer.Layer.BOTTOM, "top": Layer.Layer.TOP, "overlay": Layer.Layer.OVERLAY}


def attach(window: Gtk.Window, layer: str, edges: str, name: str, monitor=None, exclusive: int | None = None,
           keyboard: str = "none", margins: dict | None = None) -> None:
    Layer.init_for_window(window)
    Layer.set_namespace(window, f"nexus-{name}")
    Layer.set_layer(window, LAYERS[layer])
    if monitor is not None:
        Layer.set_monitor(window, monitor)
    for e in edges.split():
        Layer.set_anchor(window, EDGES[e], True)
    for e, m in (margins or {}).items():
        Layer.set_margin(window, EDGES[e], m)
    if exclusive is not None:
        Layer.set_exclusive_zone(window, exclusive)
    Layer.set_keyboard_mode(window, Layer.KeyboardMode.EXCLUSIVE if keyboard == "exclusive" else Layer.KeyboardMode.NONE)
    if keyboard == "demand":
        # The compositor gives the keyboard to a surface as soon as that can take it. A bar that is built anew, after a change of template,
        # would take it from the window in use: it can only be reached once it is there, and the window gets the keyboard back.
        def ready():
            if window.get_mapped() and Layer.get_keyboard_mode(window) == Layer.KeyboardMode.NONE:
                Layer.set_keyboard_mode(window, Layer.KeyboardMode.ON_DEMAND)
                for wait in (120, 500):                  # the second time for a computer that is busy
                    GLib.timeout_add(wait, lambda: give_back() and False)
            return False
        window.connect("map", lambda *_: GLib.timeout_add(400, ready))


def give_back():
    """The keyboard goes to the window in use. The shell puts its own function here."""


class Strut(Gtk.Window):
    """Nothing to see: it keeps windows a little away from an edge where no panel lies, so that a maximised one has the same margin all round."""

    def __init__(self, shell, monitor, edge: str, width: int):
        super().__init__(application=shell, css_classes=["nx-strut"])
        attach(self, "bottom", f"{edge} top bottom" if edge in ("left", "right") else f"{edge} left right", "strut", monitor, exclusive=width)
        self.set_size_request(1, 1)
        self.set_child(Gtk.Box())
        self.connect("realize", lambda *_: self.get_surface().set_input_region(cairo.Region()))


class Overlay(Gtk.Window):
    """A full-screen transparent surface holding one card. Clicking outside the card or pressing Escape closes it."""
    kind = "overlay"
    dim = False

    def __init__(self, shell):
        super().__init__(application=shell, css_classes=["nx-overlay"] + (["nx-shaded"] if self.dim else []))
        self.shell, self.monitor = shell, None
        self.leaving = 0                 # timer of a panel on its way out: still drawn, but closed for all other purposes
        attach(self, "overlay" if self.dim else "top", "top bottom left right", self.kind, exclusive=-1, keyboard="exclusive")
        self.root = Gtk.Overlay()
        backdrop = Gtk.Box(hexpand=True, vexpand=True)
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", lambda *_: self.close_panel())
        backdrop.add_controller(click)
        self.root.set_child(backdrop)
        from . import glass
        self.card = glass.Pane("nx-card", f"nx-{self.kind}")
        self.root.add_overlay(self.card)
        self.set_child(self.root)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)

    def place(self, where: str, margin: int = 10) -> None:
        """Put the card where it belongs: at the 'start', 'center' or 'end' of the taskbar, in the 'middle' of the screen,
        as a 'side' panel as high as the screen, or beside the 'dock'. It arrives from the edge it sits at."""
        a = {"start": Gtk.Align.START, "end": Gtk.Align.END, "center": Gtk.Align.CENTER}
        studio = self.shell.settings.get("bar.layout") == "studio"
        edge, room = "top" if studio else self.shell.settings.get("bar.position"), self.shell.insets(self.monitor)
        if where == "dock":                     # beside the dock of the studio arrangement
            from .taskbar import dock_edge
            h, v, way = {"bottom": ("center", "end", "from-bottom"), "left": ("start", "center", "from-left"), "right": ("end", "center", "from-right")}[dock_edge(self.shell.settings)]
        elif where == "middle":
            h, v, way = "center", "center", "from-bottom"
        elif where == "side":
            h, v, way = "end", None, "from-right"
        else:
            h, v, way = {"bottom": (where, "end", "from-bottom"), "top": (where, "start", "from-top"),
                         "left": ("start", where, "from-left"), "right": ("end", where, "from-right")}[edge]
        self.card.set_halign(a[h])
        self.card.set_valign(a[v] if v else Gtk.Align.FILL)
        for side in ("top", "bottom", "start", "end"):
            getattr(self.card, f"set_margin_{side}")(room[side] + margin)
        for name in ("from-top", "from-bottom", "from-left", "from-right"):
            (self.card.add_css_class if name == way else self.card.remove_css_class)(name)

    def on_key(self, _c, key, _code, _state) -> bool:
        if key == Gdk.KEY_Escape:
            self.close_panel()
            return True
        return False

    def refresh(self) -> None:
        """Override to update content each time the panel opens."""

    def open_panel(self, monitor=None) -> None:
        if monitor is not None:
            Layer.set_monitor(self, monitor)
            self.card.monitor = self.monitor = monitor
        if self.leaving:
            GLib.source_remove(self.leaving)
            self.gone()
        self.refresh()
        self.present()
        self.shell.panel_shown(self, True)
        self.card.add_tick_callback(lambda *_: self.lit(True) or False)

    def lit(self, on: bool) -> None:
        for w in (self.card, self):
            (w.add_css_class if on else w.remove_css_class)("shown")

    def is_open(self) -> bool:
        return self.get_visible() and not self.leaving

    def close_panel(self) -> None:
        if not self.is_open():
            return
        self.shell.panel_shown(self, False)
        if not motion.on(self.shell.settings, "panels"):
            self.gone()
            return
        self.leaving = GLib.timeout_add(motion.ms(self.shell.settings, 210), self.gone)
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.NONE)        # typing and clicks go to the windows again at once
        if surface := self.get_surface():
            surface.set_input_region(cairo.Region())
        self.card.add_css_class("leaving")
        self.lit(False)

    def gone(self) -> bool:
        self.leaving = 0
        self.set_visible(False)
        self.lit(False)
        self.card.remove_css_class("leaving")
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.EXCLUSIVE)
        if surface := self.get_surface():
            surface.set_input_region(cairo.Region(cairo.RectangleInt(0, 0, 32767, 32767)))
        return False
