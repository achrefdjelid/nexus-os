"""A picture of the weather: sky, sun or moon, clouds, rain and snow, drawn by the graphics card. Used behind the weather application
and its widget. It moves only when asked to, and then only what is seen moving: clouds, drops and flakes."""
from __future__ import annotations

import math
import random

import gi
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, Graphene, Gsk, Gtk  # noqa: E402

SKIES = {("clear", True): ("#2f7fe0", "#8cc6f7"), ("clear", False): ("#0b1330", "#2b3a6b"), ("few", True): ("#3d86d8", "#a7cdef"), ("few", False): ("#0e1734", "#33406c"),
         ("cloudy", True): ("#5c7590", "#a9bccd"), ("cloudy", False): ("#161d2f", "#3a455c"), ("fog", True): ("#7f8f9d", "#c3ccd3"), ("fog", False): ("#1d2431", "#4a5464"),
         ("rain", True): ("#3f5873", "#7f97ad"), ("rain", False): ("#111828", "#303d54"), ("snow", True): ("#6f8daa", "#c7d6e4"), ("snow", False): ("#1a2338", "#4a5875"),
         ("storm", True): ("#2f3a55", "#68728c"), ("storm", False): ("#0d111e", "#2b3047")}
CLOUDS = {"clear": 0, "few": 3, "cloudy": 7, "fog": 6, "rain": 7, "snow": 6, "storm": 8}
PUFFS = ((-0.62, 0.10, 0.36), (-0.24, -0.16, 0.50), (0.22, -0.08, 0.46), (0.60, 0.12, 0.34), (0.0, 0.16, 0.48))


def ink(text: str, alpha: float = 1.0) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(text)
    c.alpha = alpha
    return c


def rect(x, y, w, h) -> Graphene.Rect:
    return Graphene.Rect().init(x, y, w, h)


def stop(at: float, color: Gdk.RGBA) -> Gsk.ColorStop:
    s = Gsk.ColorStop()
    s.offset, s.color = at, color
    return s


class Sky(Gtk.Widget):
    def __init__(self, scene: str = "clear", day: bool = True, radius: float = 0, moves: bool = False):
        super().__init__(overflow=Gtk.Overflow.HIDDEN, can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.scene, self.day, self.radius, self.time, self.ticker, self.wanted = scene, day, radius, 0.0, 0, moves
        self.connect("map", lambda *_: self.play(self.wanted))
        self.connect("unmap", lambda *_: self.play(False, keep=True))
        dice = random.Random(7)
        self.stars = [(dice.random(), dice.random() * 0.75, 0.5 + dice.random() * 0.9, 0.35 + dice.random() * 0.6) for _ in range(60)]
        self.drops = [(dice.random(), dice.random(), 0.75 + dice.random() * 0.5) for _ in range(70)]
        self.spots = [(dice.random(), 0.04 + dice.random() * 0.34, 0.75 + dice.random() * 0.6, 0.5 + dice.random()) for _ in range(9)]

    def show(self, scene: str, day: bool):
        if (scene, day) != (self.scene, self.day):
            self.scene, self.day = scene, day
            self.play(self.wanted)
            self.queue_draw()

    def play(self, on: bool, keep: bool = False):
        if not keep:
            self.wanted = on
        on = on and self.get_mapped() and self.scene != "clear"
        if on and not self.ticker:
            self.ticker, self.begun = self.add_tick_callback(self.tick), None
        elif not on and self.ticker:
            self.remove_tick_callback(self.ticker)
            self.ticker = 0

    def tick(self, _w, clock):
        now = clock.get_frame_time() / 1e6
        self.time += min(now - self.begun, 0.1) if self.begun else 0
        self.begun = now
        self.queue_draw()
        return True

    def glow(self, snap, x, y, r, *stops):
        c = Graphene.Point().init(x, y)
        snap.append_radial_gradient(rect(x - r, y - r, 2 * r, 2 * r), c, r, r, 0, 1, [stop(o, k) for o, k in stops])

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        if w < 2 or h < 2:
            return
        whole = Gsk.RoundedRect()
        whole.init_from_rect(rect(0, 0, w, h), self.radius)
        snap.push_rounded_clip(whole)
        top, low = SKIES.get((self.scene, self.day), SKIES[("cloudy", True)])
        snap.append_linear_gradient(rect(0, 0, w, h), Graphene.Point().init(0, 0), Graphene.Point().init(0, h), [stop(0, ink(top)), stop(1, ink(low))])
        size, white = min(w * 0.5, h), "#ffffff"
        if self.scene in ("clear", "few"):
            x, y = w * 0.80, h * 0.30
            if self.day:
                self.glow(snap, x, y, size * 0.75, (0, ink("#fff3c4", 0.75)), (0.25, ink("#ffe9a6", 0.35)), (1, ink("#ffe9a6", 0)))
                self.glow(snap, x, y, size * 0.17, (0, ink("#fffbe8")), (0.90, ink("#ffe48a")), (1, ink("#ffe48a", 0)))
            else:
                for sx, sy, r, a in self.stars:
                    self.glow(snap, sx * w, sy * h, r * 1.6, (0, ink(white, a)), (1, ink(white, 0)))
                self.glow(snap, x, y, size * 0.55, (0, ink("#c9d6ff", 0.30)), (1, ink("#c9d6ff", 0)))
                self.glow(snap, x, y, size * 0.13, (0, ink("#ffffff")), (0.92, ink("#dfe6fb")), (1, ink("#dfe6fb", 0)))
        shade, veil = ("#ffffff", 0.62) if self.day and self.scene in ("few", "snow", "cloudy") else ("#d5dde6", 0.42) if self.day else ("#8c9ac0", 0.22)
        for i in range(CLOUDS.get(self.scene, 0)):
            x0, y0, big, pace = self.spots[i]
            s = size * 0.42 * big
            x = (x0 * (w + 3 * s) + self.time * pace * 7) % (w + 3 * s) - 1.5 * s
            for px, py, r in PUFFS:
                self.glow(snap, x + px * s, y0 * h + py * s, r * s, (0, ink(shade, veil)), (0.55, ink(shade, veil * 0.55)), (1, ink(shade, 0)))
        if self.scene == "fog":
            for i in range(4):
                y, a = h * (0.35 + 0.17 * i), 0.20 if self.day else 0.10
                snap.append_linear_gradient(rect(0, y, w, h * 0.16), Graphene.Point().init(0, y), Graphene.Point().init(0, y + h * 0.16), [stop(0, ink(white, 0)), stop(0.5, ink(white, a)), stop(1, ink(white, 0))])
        if self.scene in ("rain", "storm"):
            for dx, dy, pace in self.drops:
                y = (dy + self.time * pace * 1.5) % 1.0 * (h + 30) - 30
                snap.save()
                snap.translate(Graphene.Point().init(dx * (w + h * 0.2) - y * 0.16, y))
                snap.rotate(9)
                snap.append_color(ink("#dcebfa", 0.20 + 0.22 * (pace - 0.7)), rect(0, 0, 1.3, 13 * pace))
                snap.restore()
        if self.scene == "snow":
            for dx, dy, pace in self.drops:
                y = (dy + self.time * pace * 0.10) % 1.0 * (h + 10) - 5
                self.glow(snap, (dx + 0.012 * math.sin(self.time * pace + dx * 40)) * w, y, 2.1 * pace, (0, ink(white, 0.95)), (0.5, ink(white, 0.7)), (1, ink(white, 0)))
        snap.pop()
