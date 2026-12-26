"""Layer-shell helpers. Importing this module first makes sure libgtk4-layer-shell loads before libwayland-client."""
import ctypes

import cairo

from ..core import shaders

shaders.use()               # before GTK is loaded
ctypes.CDLL("libgtk4-layer-shell.so.0")

import gi  # noqa: E402

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as Layer  # noqa: E402

from ..core import motion  # noqa: E402

EDGES = {"top": Layer.Edge.TOP, "bottom": Layer.Edge.BOTTOM, "left": Layer.Edge.LEFT, "right": Layer.Edge.RIGHT}
LAYERS = {"background": Layer.Layer.BACKGROUND, "bottom": Layer.Layer.BOTTOM, "top": Layer.Layer.TOP, "overlay": Layer.Layer.OVERLAY}


def attach(window: Gtk.Window, layer: str, edges: str, name: str, monitor=None, exclusive: int | None = None,
           keyboard: str = "none", margins: dict | None = None) -> None:
    Layer.init_for_window(window)
    Layer.set_namespace(window, f"ashref-{name}")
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


def afresh(window: Gtk.Window) -> None:
    """Draw all of a surface again, in each of the pictures it takes turns with. GTK draws only what has changed since a picture was shown last;
    after a change of scale or template one of them could keep a corner from before, which then came and went behind a bar or a widget."""
    left = [6]

    def step(*_):
        left[0] -= 1
        window.set_opacity(1.0 if left[0] <= 0 or left[0] % 2 == 0 else 254 / 255)        # not to be seen, but nothing of the old picture is taken over
        return left[0] > 0
    if window.get_mapped():
        window.add_tick_callback(step)


def give_back():
    """The keyboard goes to the window in use. The shell puts its own function here."""


class Strut(Gtk.Window):
    """Nothing to see: it keeps windows a little away from an edge where no panel lies, so that a maximised one has the same margin all round.

    It has to draw something all the same (the faintest colour there is, see .nx-strut in shell.css). A surface without a picture counts as
    not open: Wayfire then answers each of its commits by arranging every panel anew, each panel answers with a commit, and so on, some
    fifty times a second for as long as the desktop runs."""

    def __init__(self, shell, monitor, edge: str, width: int):
        super().__init__(application=shell, css_classes=["nx-strut"])
        attach(self, "bottom", f"{edge} top bottom" if edge in ("left", "right") else f"{edge} left right", "strut", monitor, exclusive=width)
        self.set_size_request(1, 1)
        self.set_child(Gtk.Box())
        self.connect("realize", lambda *_: self.get_surface().set_input_region(cairo.Region()))


class Stage(Gtk.Overlay):
    """Holds the card of a panel and opens it the way the compositor opens an application: it grows out of its middle and fades in.

    The card is drawn once, as a picture, and the picture is what grows. A card has hundreds of letters, shadows and buttons; drawn
    anew at a slightly other size for every frame, they made the movement halt."""
    __gtype_name__ = "AshrefStage"
    SMALL = 1 / 3                    # the size the compositor begins with

    def __init__(self):
        super().__init__()
        self.card, self.grow, self.still = None, True, None
        self.ended = lambda: None        # called when the card has gone for good
        self.rise = False                # a page that fills the screen comes up from below instead
        self.glide = motion.Glide(self, self.step)

    def step(self, at: float) -> None:
        if at in (0.0, 1.0) and at == self.glide.goal:
            self.still = None
            if at == 0.0:
                self.ended()
        self.queue_draw()

    def play(self, goal: float, length: float, grow: bool) -> None:
        self.grow, self.still = grow, None
        self.glide.to(goal, length, motion.circle if goal else motion.leave)

    def picture(self):
        """The card as it looks now, with its shadow, and where it belongs."""
        ok, at = self.card.compute_bounds(self)
        renderer = self.get_native().get_renderer()
        if not ok or renderer is None or at.get_width() < 1:
            return None
        room, sharp = 48, self.get_native().get_surface().get_scale()
        area = Graphene.Rect().init(at.get_x() - room, at.get_y() - room, at.get_width() + 2 * room, at.get_height() + 2 * room)
        part = Gtk.Snapshot()
        part.scale(sharp, sharp)
        self.snapshot_child(self.card, part)
        node = part.to_node()
        if node is None:
            return None
        whole = Graphene.Rect().init(*(round(v * sharp) for v in (area.get_x(), area.get_y(), area.get_width(), area.get_height())))
        place = Graphene.Rect().init(*(v / sharp for v in (whole.get_x(), whole.get_y(), whole.get_width(), whole.get_height())))
        return renderer.render_texture(node, whole), place

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        at = self.glide.at
        if at >= 1:
            Gtk.Overlay.do_snapshot(self, snapshot)
            return
        if at <= 0 or self.card is None:
            return
        self.still = self.still or self.picture()
        if not self.still:
            return
        texture, place = self.still
        if self.rise:
            snapshot.push_opacity(min(1.0, at * 1.5))
            snapshot.translate(Graphene.Point().init(0, (1 - at) * place.get_height() * 0.34 if self.grow else 0))
            snapshot.append_texture(texture, place)
            snapshot.pop()
            return
        size = self.SMALL + (1 - self.SMALL) * at if self.grow else 1.0
        x, y = place.get_x() + place.get_width() / 2, place.get_y() + place.get_height() / 2
        snapshot.push_opacity(at)
        snapshot.translate(Graphene.Point().init(x, y))
        snapshot.scale(size, size)
        snapshot.translate(Graphene.Point().init(-x, -y))
        snapshot.append_texture(texture, place)
        snapshot.pop()


class Overlay(Gtk.Window):
    """A full-screen transparent surface holding one card. Clicking outside the card or pressing Escape closes it."""
    kind = "overlay"
    layer = "top"
    dim = False

    def __init__(self, shell):
        super().__init__(application=shell, css_classes=["nx-overlay"] + (["nx-shaded"] if self.dim else []))
        self.shell, self.monitor = shell, None
        self.aside = False
        self.leaving = 0                 # timer of a panel on its way out: still drawn, but closed for all other purposes
        attach(self, "overlay" if self.dim else self.layer, "top bottom left right", self.kind, exclusive=-1, keyboard="exclusive")
        self.root = Stage()
        self.root.ended = lambda: self.leaving and GLib.idle_add(self.left)
        backdrop = Gtk.Box(hexpand=True, vexpand=True)
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", lambda *_: self.close_panel())
        backdrop.add_controller(click)
        self.root.set_child(backdrop)
        from . import glass
        self.card = glass.Pane("nx-card", f"nx-{self.kind}")
        self.root.add_overlay(self.card)
        self.root.card = self.card
        self.set_child(self.root)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)

    def place(self, where: str, margin: int = 10) -> None:
        """Put the card where it belongs: at the 'start', 'center' or 'end' of the taskbar, in the 'middle' of the screen,
        as a 'side' panel as high as the screen, or beside the 'dock'."""
        a = {"start": Gtk.Align.START, "end": Gtk.Align.END, "center": Gtk.Align.CENTER}
        studio = self.shell.settings.get("bar.layout") == "studio"
        edge, room = "top" if studio else self.shell.settings.get("bar.position"), self.shell.insets(self.monitor)
        if where == "dock":                     # beside the dock of the studio arrangement
            from .taskbar import dock_edge
            h, v = {"bottom": ("center", "end"), "left": ("start", "center"), "right": ("end", "center")}[dock_edge(self.shell.settings)]
        elif where == "middle":
            h, v = "center", "center"
        elif where == "side":
            h, v = "end", None
        else:
            h, v = {"bottom": (where, "end"), "top": (where, "start"), "left": ("start", where), "right": ("end", where)}[edge]
        self.card.set_halign(a[h])
        self.card.set_valign(a[v] if v else Gtk.Align.FILL)
        for side in ("top", "bottom", "start", "end"):
            getattr(self.card, f"set_margin_{side}")(room[side] + margin)

    def on_key(self, _c, key, _code, _state) -> bool:
        if key == Gdk.KEY_Escape:
            self.close_panel()
            return True
        return False

    def refresh(self) -> None:
        """Override to update content each time the panel opens."""

    def warm(self, monitor) -> bool:
        """Draw the card once, out of sight, before anybody asks for it. The first drawing takes many times as long as any later one: the
        letters are drawn, the pictures read and the programs of the graphics card made. Done at the first press of the key, that was a halt."""
        if monitor is None or self.get_visible() or self.leaving:
            return False
        self.aside = True                                 # not open for any purpose; opening it meanwhile puts an end to this
        Layer.set_monitor(self, monitor)
        self.card.monitor = self.monitor = monitor
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.NONE)
        self.root.glide.stop()
        self.root.glide.at = 0.0                          # at nought the stage shows nothing
        self.refresh()
        self.realize()
        self.get_surface().set_input_region(cairo.Region())
        self.present()
        frames = [0]

        def drawn(*_):
            if not self.aside:
                return False
            frames[0] += 1
            if frames[0] < 3:                             # by then everything has its place
                return True
            self.root.picture()
            GLib.idle_add(lambda: self.aside and self.gone())
            return False
        self.card.add_tick_callback(drawn)
        return True

    def open_panel(self, monitor=None) -> None:
        if monitor is not None:
            Layer.set_monitor(self, monitor)
            self.card.monitor = self.monitor = monitor
        if self.leaving:
            GLib.source_remove(self.leaving)
        if self.leaving or self.aside:
            self.gone()
        self.refresh()
        self.present()
        self.shell.panel_shown(self, True)
        self.root.glide.stop()
        self.root.glide.at = 0.0
        self.card.add_tick_callback(lambda *_: self.lit(True) or False)

    def lit(self, on: bool) -> None:
        """In or out, with the movement and the length that applications have."""
        s = self.shell.settings
        (self.add_css_class if on else self.remove_css_class)("shown")
        self.root.play(1.0 if on else 0.0, motion.ms(s, motion.PANEL if on else motion.PANEL_OUT) if motion.on(s, "panels") else 0, s.get("motion.windows") != "fade")

    def is_open(self) -> bool:
        return self.get_visible() and not self.leaving and not self.aside

    def step_aside(self) -> None:
        """Out of sight and out of the way while something is pulled out of the card. The surface has to stay, and to keep the keyboard:
        the compositor ends the pull when either of them goes."""
        self.aside = True
        self.shell.panel_shown(self, False)
        if surface := self.get_surface():
            surface.set_input_region(cairo.Region())
        self.lit(False)

    def step_out(self) -> None:
        if self.aside:
            self.gone()

    def close_panel(self) -> None:
        if not self.is_open():
            return
        self.shell.panel_shown(self, False)
        if not motion.on(self.shell.settings, "panels"):
            self.gone()
            return
        # It is taken off the screen when it has arrived below, not when the clock says so: on a busy computer that was before the end, and it broke off.
        self.leaving = GLib.timeout_add(motion.ms(self.shell.settings, motion.PANEL_OUT) + 1500, self.gone)      # should no frame come at all
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.NONE)        # typing and clicks go to the windows again at once
        if surface := self.get_surface():
            surface.set_input_region(cairo.Region())
        self.lit(False)

    def left(self) -> bool:
        if self.leaving and self.root.glide.at == 0.0:
            GLib.source_remove(self.leaving)
            self.gone()
        return False

    def gone(self) -> bool:
        self.leaving, self.aside = 0, False
        self.set_visible(False)
        self.remove_css_class("shown")
        self.root.glide.stop()
        self.root.glide.at, self.root.still = 0.0, None
        Layer.set_keyboard_mode(self, Layer.KeyboardMode.EXCLUSIVE)
        if surface := self.get_surface():
            surface.set_input_region(cairo.Region(cairo.RectangleInt(0, 0, 32767, 32767)))
        return False
