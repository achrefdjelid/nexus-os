"""The drop of glass that flows from key to key.

In a template that is liquid (looks.Look.liquid) no key is lit up for itself. One drop of glass lies on the chosen key, or on the one under
the pointer, and runs over to the next one: its front edge goes ahead, its back edge follows, so it stretches while it is on its way and
comes together again. On its way it is lifted, and what it passes over is seen through it enlarged, as through a lens. In every other
template a row is drawn as if there were no drop.

A row takes part by having a Drop and by drawing itself with it:

    self.drop = liquid.Drop(self, lambda: keys)
    def do_snapshot(self, snapshot): self.drop.draw(snapshot)
"""
from __future__ import annotations

import math

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Graphene, Gsk, Gtk  # noqa: E402

from . import motion  # noqa: E402


STIFF, AHEAD, BEHIND = 900.0, 1250.0, 640.0        # springs of the drop: it arrives within a sixth of a second


class State:
    on = False          # the template in use is liquid
    motion = True       # False when the person turned movement off
    dark = False
    accent = (0.18, 0.49, 0.96)


state = State()


def prepare(settings) -> None:
    """To be called whenever the look has changed."""
    from . import looks, theme
    look = looks.of(settings.get("appearance.template"))
    state.on, state.motion = look.liquid, motion.on(settings, "hover")
    state.dark = settings.get("appearance.scheme") == "dark"
    if state.on:
        accent = theme.tokens(settings.get("appearance.scheme"), settings.get("appearance.accent"), look=settings.get("appearance.template"))["accent"]
        state.accent = tuple(int(accent[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _color(r, g, b, a) -> Gdk.RGBA:
    c = Gdk.RGBA()                                 # field by field: the constructor takes no values here and says nothing
    c.red, c.green, c.blue, c.alpha = r, g, b, a
    return c


def _stops(*stops) -> list:
    out = []
    for offset, color in stops:
        s = Gsk.ColorStop()
        s.offset, s.color = offset, _color(*color)
        out.append(s)
    return out


def _round(x, y, w, h, r) -> Gsk.RoundedRect:
    shape = Gsk.RoundedRect()
    shape.init_from_rect(Graphene.Rect().init(x, y, w, h), max(0, min(r, w / 2, h / 2)))
    return shape


class Drop:
    """`keys()` gives the widgets the drop can lie on. Chosen is a key that is checked or has the style class "active"; with `hover` the
    drop goes to the key under the pointer first. `radius` rounds it, None makes a pill of it; `grow` lets it reach over the key's edge;
    `face(key)` is the part of a key it lies round, when that is not all of it. A `rigid` drop keeps its size on the way: in a grid, where
    it also goes up and down, one that stretches would cover its neighbours."""

    def __init__(self, row: Gtk.Widget, keys, hover: bool = False, radius: float | None = None, grow: float = 0.0, chosen=None, face=None, rigid: bool = False):
        self.row, self.keys, self.hover, self.radius, self.grow, self.face, self.rigid = row, keys, hover, radius, grow, face or (lambda k: k), rigid
        self.chosen = chosen or (lambda k: k.has_css_class("active") or bool(k.get_state_flags() & Gtk.StateFlags.CHECKED))
        self.edge = None                          # left, right, top, bottom
        self.speed = [0.0] * 4
        self.goal, self.key = None, None          # where it belongs, and the key that is there
        self.seen, self.lift = 0.0, 0.0           # how visible it is, and how far it is lifted off the row
        self.tick, self.last, self.at = 0, 0.0, None
        self.under_pointer = None
        if hover:
            m = Gtk.EventControllerMotion()
            m.connect("motion", lambda _c, x, y: self.point(x, y))
            m.connect("enter", lambda _c, x, y: self.point(x, y))
            m.connect("leave", lambda _c: self.point(None, None))
            row.add_controller(m)

    def point(self, x, y):
        """The pointer moved. Between two keys the drop stays where it was: it would run home and back again for every gap."""
        self.at = None if x is None else (x, y)
        if not state.on:
            return
        key = self.find(x, y) if x is not None else None
        if x is not None and key is None:
            key = self.under_pointer
        if key is not self.under_pointer:
            self.under_pointer = key
            self.row.queue_draw()

    def find(self, x, y):
        w = self.row.pick(x, y, Gtk.PickFlags.INSENSITIVE)
        if w is None or w is self.row:
            return None
        keys = list(self.keys())
        while w is not None and w is not self.row:
            if w in keys:
                return w
            w = w.get_parent()
        return None

    def place(self, key, g=0.0):
        if not key.get_mapped():
            return None
        ok, b = key.compute_bounds(self.row)
        if not ok or b.get_width() < 2:
            return None
        return [b.get_x() - g, b.get_x() + b.get_width() + g, b.get_y() - g, b.get_y() + b.get_height() + g]

    def look(self):
        """The key the drop belongs on now and where that is, or (None, None)."""
        if self.under_pointer is not None:
            if self.under_pointer.is_ancestor(self.row) and (p := self.place(self.face(self.under_pointer), self.grow)):
                return self.under_pointer, p
            self.under_pointer = None
        for k in self.keys():
            if self.chosen(k) and k.get_visible() and (p := self.place(self.face(k), self.grow)):
                return k, p
        return None, None

    def aim(self):
        key, goal = self.look()
        if goal is None:
            self.goal = self.key = None
        else:
            if self.edge is None or self.seen < 0.03 or not state.motion:          # it comes up where it is needed
                cx, cy = (goal[0] + goal[1]) / 2, (goal[2] + goal[3]) / 2
                k = 1.0 if self.edge is None or not state.motion or self.rigid else 0.86
                self.edge = [cx + (goal[0] - cx) * k, cx + (goal[1] - cx) * k, cy + (goal[2] - cy) * k, cy + (goal[3] - cy) * k]
                self.speed = [0.0] * 4
                if not state.motion:
                    self.seen = 1.0
            elif key is self.key and self.goal and goal != self.goal:              # its key was moved or resized, with the window: it goes along at once
                self.edge = [e + g - was for e, g, was in zip(self.edge, goal, self.goal)]
            self.goal, self.key = goal, key
        if not state.motion:
            self.seen, self.lift = float(goal is not None), 0.0
        elif not self.tick and not self.calm():
            self.last, self.tick = 0.0, self.row.add_tick_callback(self.step)

    def calm(self) -> bool:
        if abs(self.seen - (self.goal is not None)) > 0.004 or self.lift > 0.004:
            return False
        return self.goal is None or all(abs(a - b) < 0.15 and abs(v) < 2 for a, b, v in zip(self.edge, self.goal, self.speed))

    def step(self, _w, clock) -> bool:
        now = motion.pace(clock, self.last)
        dt = min(0.034, now - self.last) if self.last else 0.008
        self.last = now
        far = 0.0
        if self.goal is not None:
            mid = [(self.goal[0] + self.goal[1] - self.edge[0] - self.edge[1]) / 2, (self.goal[2] + self.goal[3] - self.edge[2] - self.edge[3]) / 2]
            parts = max(1, round(dt / 0.004))
            h = dt / parts
            for n in range(parts):
                for i in range(4):
                    way = mid[i // 2]
                    ahead = (way > 0) == (i % 2 == 1) if abs(way) > 1 and not self.rigid else None
                    stiff = STIFF if ahead is None else AHEAD if ahead else BEHIND
                    damp = 2 * math.sqrt(stiff) * (0.86 if ahead else 0.94)
                    self.speed[i] += ((self.goal[i] - self.edge[i]) * stiff - self.speed[i] * damp) * h
                    self.edge[i] += self.speed[i] * h
            far = min(1.0, math.hypot(*mid) / 26)
        self.seen += ((self.goal is not None) - self.seen) * (1 - math.exp(-dt * (24 if self.goal is not None else 14)))
        self.lift += (far - self.lift) * (1 - math.exp(-dt * (30 if far > self.lift else 14)))
        self.row.queue_draw()
        if self.calm():
            self.tick, self.lift, self.seen = 0, 0.0, float(self.goal is not None)
            if self.goal is not None:
                self.edge, self.speed = list(self.goal), [0.0] * 4
            return False
        return True

    # -- drawing
    def children(self, snapshot):
        c = self.row.get_first_child()
        while c is not None:
            self.row.snapshot_child(c, snapshot)
            c = c.get_next_sibling()

    def draw(self, snapshot):
        if not state.on:
            if self.edge is not None:
                self.edge, self.goal, self.key, self.under_pointer, self.seen, self.lift = None, None, None, None, 0.0, 0.0
            return self.children(snapshot)
        self.aim()
        if self.edge is None or self.seen < 0.01:
            return self.children(snapshot)
        up = self.lift
        l, r, t, b = self.edge
        puff = 3.0 * up
        x, y, w, h = l - puff, t - puff, max(4.0, r - l + 2 * puff), max(4.0, b - t + 2 * puff)
        radius = min(w, h) / 2 if self.radius is None else self.radius + puff
        shape = _round(x, y, w, h, radius)
        self.under(snapshot, shape, x, y, w, h, up)
        if up < 0.02:
            return self.children(snapshot)
        # On its way: the row outside the drop as it is, and inside it larger. The row is put together once and cut with plain
        # rectangles round the drop. Masks would need a picture of their own for every frame, and that is what made it halt.
        part = Gtk.Snapshot()
        self.children(part)
        row = part.to_node()
        if row is not None:
            b_ = row.get_bounds()
            x0, y0 = min(b_.get_x(), x) - 2, min(b_.get_y(), y) - 2
            x1, y1 = max(b_.get_x() + b_.get_width(), x + w) + 2, max(b_.get_y() + b_.get_height(), y + h) + 2
            for cx, cy, cw, ch in ((x0, y0, x1 - x0, y - y0), (x0, y + h, x1 - x0, y1 - y - h), (x0, y, x - x0, h), (x + w, y, x1 - x - w, h)):
                if cw > 0 and ch > 0:
                    snapshot.push_clip(Graphene.Rect().init(cx, cy, cw, ch))
                    snapshot.append_node(row)
                    snapshot.pop()
            k, cx, cy = 1 + 0.10 * up, x + w / 2, y + h / 2
            snapshot.push_rounded_clip(shape)
            snapshot.save()
            snapshot.translate(Graphene.Point().init(cx, cy))
            snapshot.scale(k, k)
            snapshot.translate(Graphene.Point().init(-cx, -cy))
            snapshot.append_node(row)
            snapshot.restore()
            snapshot.pop()
        self.over(snapshot, shape, x, y, w, h, up)

    def under(self, snapshot, shape, x, y, w, h, up):
        """The body of the drop: a little brighter than the row, coloured light at its foot, a bright rim, and its shadow."""
        see, dark, bounds = self.seen, state.dark, shape.bounds
        r, g, b = state.accent
        P = Graphene.Point
        snapshot.append_outset_shadow(shape, _color(0.03, 0.07, 0.14, (0.10 + 0.10 * up) * see), 0, 2 + 5 * up, 0, 5 + 10 * up)
        snapshot.push_rounded_clip(shape)
        top, mid, low = (0.26, 0.10, 0.20) if dark else (0.66, 0.34, 0.60)
        snapshot.append_linear_gradient(bounds, P().init(x, y), P().init(x, y + h), _stops((0, (1, 1, 1, top * see)), (0.5, (1, 1, 1, mid * see)), (1, (1, 1, 1, low * see))))
        snapshot.append_radial_gradient(bounds, P().init(x + w * 0.5, y + h * 1.05), w * 0.62, h * 0.72, 0, 1, _stops((0, (r, g, b, 0.42 * see)), (1, (r, g, b, 0))))
        snapshot.append_radial_gradient(bounds, P().init(x + w * 0.94, y + h * 0.98), h * 0.62, h * 0.46, 0, 1, _stops((0, (1.0, 0.62, 0.42, 0.40 * see)), (1, (1.0, 0.62, 0.42, 0))))
        snapshot.pop()
        wide = 1.2
        snapshot.append_border(shape, [wide] * 4, [_color(1, 1, 1, a * see * (0.72 if dark else 1.0)) for a in (0.95, 0.46, 0.74, 0.60)])

    def over(self, snapshot, shape, x, y, w, h, up):
        """Light on a drop that is lifted."""
        see = self.seen * up
        P = Graphene.Point
        snapshot.push_rounded_clip(shape)
        snapshot.append_linear_gradient(shape.bounds, P().init(x, y), P().init(x + h * 0.4, y + h), _stops((0, (1, 1, 1, 0.34 * see)), (0.30, (1, 1, 1, 0.03 * see)), (0.75, (1, 1, 1, 0)), (1, (1, 1, 1, 0.20 * see))))
        snapshot.pop()


def _children(w):
    c = w.get_first_child()
    while c is not None:
        yield c
        c = c.get_next_sibling()


class Row(Gtk.Box):
    """A row or column of keys the drop flows along; made like ui.box."""

    def __init__(self, keys=None, *, hover=False, radius=None, grow=0.0, chosen=None, face=None, vertical=False, spacing=0, css=(), **props):
        super().__init__(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing, css_classes=list(css), **props)
        self.drop = Drop(self, keys or (lambda: _children(self)), hover, radius, grow, chosen, face)

    def do_snapshot(self, snapshot):
        self.drop.draw(snapshot)


class Grid(Gtk.FlowBox):
    """The same for applications in a grid."""

    def __init__(self, **props):
        super().__init__(**props)
        self.drop = Drop(self, lambda: _children(self), True, 24, chosen=lambda k: bool(k.get_state_flags() & Gtk.StateFlags.SELECTED), rigid=True)

    def do_snapshot(self, snapshot):
        self.drop.draw(snapshot)
