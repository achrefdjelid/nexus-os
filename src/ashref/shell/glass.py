"""Glass for the shell's own surfaces: the mica backdrop, the pane that shows it and the tilt that follows the pointer.

The stylesheet gives every pane its tint, bright edge and shadow. What is seen through the tint depends on the
material (see ashref.core.theme): under 'blur' the compositor supplies it; under 'mica' Pane paints a blurred copy of
the wallpaper, placed so that it lines up with the real one.
"""
from __future__ import annotations

import math
import weakref

import gi

gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Gdk, GdkPixbuf, Graphene, Gsk, Gtk  # noqa: E402

from ..core import liquid  # noqa: E402


class State:
    material = "mica"   # blur | mica | solid
    depth = False       # 3D transforms: only GTK's GPU renderers draw them, so this is off on software rendering
    motion = True       # False when the user turned effects off


state = State()
RIM, STEPS = 34.0, 12     # how far the round edge of liquid glass throws the light, and in how many steps it is drawn
backdrops: dict[str, tuple[Gdk.Texture, int, int]] = {}   # monitor connector -> blurred wallpaper, screen width and height
panes: "weakref.WeakSet[Pane]" = weakref.WeakSet()


def frosted(pixbuf: GdkPixbuf.Pixbuf, width: int, height: int, soft: int = 48) -> GdkPixbuf.Pixbuf:
    """A blurred, slightly more vivid copy of a picture as a width x height screen shows it with 'cover' fitting.

    `soft`: how many pixels become one on the way. The blur is a shrink to a few dozen pixels followed by repeated doubling, which costs a few milliseconds once."""
    iw, ih = pixbuf.get_width(), pixbuf.get_height()
    k = max(width / iw, height / ih)
    cw, ch = max(1, min(iw, round(width / k))), max(1, min(ih, round(height / k)))
    crop = pixbuf.new_subpixbuf((iw - cw) // 2, (ih - ch) // 2, cw, ch)
    w, h = max(8, width // soft), max(8, height // soft)
    small = crop.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR)
    for _ in range(3):
        w, h = w * 2, h * 2
        small = small.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR)
    out = small.copy()
    small.saturate_and_pixelate(out, 1.3, False)
    return out


def brightness(pixbuf: GdkPixbuf.Pixbuf) -> float:
    """How light a picture is on the whole, from 0 (black) to 1 (white)."""
    tiny = pixbuf.scale_simple(8, 8, GdkPixbuf.InterpType.BILINEAR)
    data, n, stride = tiny.get_pixels(), tiny.get_n_channels(), tiny.get_rowstride()
    total = sum(0.2126 * data[y * stride + x * n] + 0.7152 * data[y * stride + x * n + 1] + 0.0722 * data[y * stride + x * n + 2]
                for y in range(8) for x in range(8))
    return total / (64 * 255)


def texture(pixbuf: GdkPixbuf.Pixbuf) -> Gdk.Texture:
    fmt = Gdk.MemoryFormat.R8G8B8A8 if pixbuf.get_has_alpha() else Gdk.MemoryFormat.R8G8B8
    return Gdk.MemoryTexture.new(pixbuf.get_width(), pixbuf.get_height(), fmt, pixbuf.read_pixel_bytes(), pixbuf.get_rowstride())


def set_backdrop(connector: str, picture: GdkPixbuf.Pixbuf | None, width: int, height: int) -> None:
    if picture is None:
        backdrops.pop(connector, None)
    else:
        backdrops[connector] = (texture(picture), width, height)
    redraw()


def redraw() -> None:
    for p in list(panes):
        p.queue_draw()


class Pane(Gtk.Box):
    """A glass surface. Children go into `body`, which carries the tint; the pane itself clips to its rounded shape and,
    under the mica material, paints the backdrop behind the body."""
    __gtype_name__ = "AshrefPane"

    def __init__(self, *kinds: str, monitor=None, origin=None, vertical: bool = True, inlaid: bool = False, plain: bool = False, radius: float = 0, **props):
        """`inlaid` is for a pane that lies on the wallpaper's own surface, where the compositor has nothing to blur:
        such a pane shows the backdrop under the blur material too."""
        super().__init__(overflow=Gtk.Overflow.HIDDEN, css_classes=["pane", *(["clear"] if plain else []), *kinds], **props)
        self.radius = radius
        self.monitor, self.origin, self.inlaid, self.plain = monitor, origin, inlaid, plain       # plain: no glass at all, only what is in it
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, css_classes=["no-glass" if plain else "glass"], hexpand=True, vexpand=True)
        Gtk.Box.append(self, self.body)
        panes.add(self)

    def append(self, child: Gtk.Widget) -> None:
        self.body.append(child)

    def prepend(self, child: Gtk.Widget) -> None:
        self.body.prepend(child)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        if backdrops and not self.plain and (state.material == "mica" or (self.inlaid and state.material == "blur")):
            name = self.monitor.get_connector() if self.monitor is not None else None
            tex, width, height = backdrops.get(name) or next(iter(backdrops.values()))
            root = self.get_root()
            ok, at = self.compute_point(root, Graphene.Point()) if root is not None else (False, None)
            if ok:
                ox, oy = self.origin() if self.origin else (0, 0)
                lies = Graphene.Rect().init(-(at.x + ox), -(at.y + oy), width, height)
                if liquid.state.on and self.radius:
                    self.bent(snapshot, tex, lies)
                else:
                    snapshot.append_texture(tex, lies)
        self.snapshot_child(self.body, snapshot)


    def bent(self, snapshot, tex, lies) -> None:
        """The backdrop as a thick pane with a round edge shows it: the nearer to the edge, the further in lies what is seen there."""
        w, h, r = self.get_width(), self.get_height(), self.radius
        wide = min(RIM * 0.62, min(w, h) / 3)
        for i in range(STEPS + 1):
            inset, throw = wide * i / STEPS, min(RIM, min(w, h) / 3) * (1 - i / STEPS) ** 2
            shape = Gsk.RoundedRect()
            shape.init_from_rect(Graphene.Rect().init(inset, inset, w - 2 * inset, h - 2 * inset), max(2, r - inset))
            snapshot.push_rounded_clip(shape)
            snapshot.save()
            snapshot.translate(Graphene.Point().init(w / 2, h / 2))
            snapshot.scale(w / (w - 2 * throw), h / (h - 2 * throw))
            snapshot.translate(Graphene.Point().init(-w / 2, -h / 2))
            snapshot.append_texture(tex, lies)
            snapshot.restore()
            snapshot.pop()


def _stop(offset: float, alpha: float) -> Gsk.ColorStop:
    stop = Gsk.ColorStop()
    stop.offset = offset
    white = Gdk.RGBA()                             # its constructor takes no values here
    white.red = white.green = white.blue = 1.0
    white.alpha = alpha
    stop.color = white
    return stop


class Tilt(Gtk.Box):
    """Leans its child towards the pointer and moves a highlight under it, as light does on a real pane of glass.

    The lean is a real perspective transform and needs a GPU renderer; the highlight works everywhere. A leaning child is
    drawn as a picture that is bent, which roughens its text: give anything with words in it an angle of 0."""
    __gtype_name__ = "AshrefTilt"

    def __init__(self, child: Gtk.Widget, angle: float = 6.0, radius: float = 20.0, **props):
        super().__init__(**props)
        Gtk.Box.append(self, child)
        self.child, self.angle, self.radius = child, angle, radius
        self.at: tuple[float, float] | None = None
        self.lean, self.goal, self.glow, self.inside, self.tick, self.last = [0.0, 0.0], [0.0, 0.0], 0.0, False, 0, 0.0
        m = Gtk.EventControllerMotion()
        m.connect("enter", lambda _c, x, y: self.point(x, y))
        m.connect("motion", lambda _c, x, y: self.point(x, y))
        m.connect("leave", lambda _c: self.point(None, None))
        self.add_controller(m)

    def point(self, x, y) -> None:
        if not state.motion:
            return
        if x is None:
            self.goal, self.inside = [0.0, 0.0], False
        else:
            w, h = self.get_width() or 1, self.get_height() or 1
            self.at, self.goal, self.inside = (x, y), [2 * x / w - 1, 2 * y / h - 1], True
        if not self.tick:
            self.last = 0.0
            self.tick = self.add_tick_callback(self.step)

    def step(self, _w, clock) -> bool:
        now = clock.get_frame_time() / 1e6
        k = 1 - math.exp(-(min(0.05, now - self.last) if self.last else 0.016) * 12)
        self.last = now
        self.lean = [a + (b - a) * k for a, b in zip(self.lean, self.goal)]
        aim = 1.0 if self.inside else 0.0
        self.glow += (aim - self.glow) * k
        self.queue_draw()
        if max(abs(a - b) for a, b in zip(self.lean, self.goal)) < 0.004 and abs(aim - self.glow) < 0.01:      # arrived; point() starts it again
            self.lean, self.glow, self.tick = list(self.goal), aim, 0
            return False
        return True

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        w, h = self.get_width(), self.get_height()
        lean = state.depth and self.angle and (self.lean[0] != 0 or self.lean[1] != 0)
        if lean:
            snapshot.save()
            snapshot.translate(Graphene.Point().init(w / 2, h / 2))
            snapshot.perspective(max(w, h) * 2.6)
            snapshot.rotate_3d(-self.lean[1] * self.angle, Graphene.Vec3.x_axis())
            snapshot.rotate_3d(self.lean[0] * self.angle, Graphene.Vec3.y_axis())
            snapshot.translate(Graphene.Point().init(-w / 2, -h / 2))
        self.snapshot_child(self.child, snapshot)
        if self.glow > 0.01 and self.at:
            bounds = Graphene.Rect().init(0, 0, w, h)
            clip = Gsk.RoundedRect()
            clip.init_from_rect(bounds, self.radius)
            snapshot.push_rounded_clip(clip)
            r = max(w, h) * 0.8
            snapshot.append_radial_gradient(bounds, Graphene.Point().init(*self.at), r, r, 0, 1, [_stop(0, 0.17 * self.glow), _stop(0.5, 0.05 * self.glow), _stop(1, 0)])
            snapshot.pop()
        if lean:
            snapshot.restore()
