"""Layer-shell helpers. Importing this module first makes sure libgtk4-layer-shell loads before libwayland-client."""
import ctypes

ctypes.CDLL("libgtk4-layer-shell.so.0")

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as Layer  # noqa: E402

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
    Layer.set_keyboard_mode(window, {"none": Layer.KeyboardMode.NONE, "exclusive": Layer.KeyboardMode.EXCLUSIVE,
                                     "demand": Layer.KeyboardMode.ON_DEMAND}[keyboard])


class Overlay(Gtk.Window):
    """A full-screen transparent surface holding one card. Clicking outside the card or pressing Escape closes it."""
    kind = "overlay"
    dim = False

    def __init__(self, shell):
        super().__init__(application=shell, css_classes=["nx-overlay"] + (["nx-shaded"] if self.dim else []))
        self.shell = shell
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

    def place(self, halign: str, valign: str, margin: int = 10) -> None:
        a = {"start": Gtk.Align.START, "end": Gtk.Align.END, "center": Gtk.Align.CENTER, "fill": Gtk.Align.FILL}
        self.card.set_halign(a[halign])
        self.card.set_valign(a[valign])
        self.card.set_margin_top(self.shell.bar_height + margin)
        self.card.set_margin_bottom(self.shell.dock_rest + margin)
        self.card.set_margin_start(margin)
        self.card.set_margin_end(margin)
        for name in ("from-top", "from-bottom", "from-side"):   # the direction a card arrives from
            self.card.remove_css_class(name)
        self.card.add_css_class("from-side" if valign == "fill" else "from-top" if valign == "start" else "from-bottom")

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
            self.card.monitor = monitor
        self.refresh()
        self.card.remove_css_class("shown")
        self.present()
        self.card.add_tick_callback(lambda w, _c: w.add_css_class("shown") or False)

    def close_panel(self) -> None:
        self.set_visible(False)
