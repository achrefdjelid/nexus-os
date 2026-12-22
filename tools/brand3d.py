#!/usr/bin/env python3
"""Renders the Ashref OS identity: the glass "A", the 3D application icons and the silk-wave wallpapers.

Every object is a stack of flat outlines drawn with cairo. Each outline is inflated: the distance to its edge becomes a
height, the height gives a surface normal, and the normal is lit like polished glass. Needs numpy, scipy, pycairo, Pillow.

brand3d.py [logo] [icons] [wallpapers]      (all when nothing is named)"""
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cairo
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter

DATA = Path(__file__).resolve().parents[1] / "data"
MIDNIGHT, PURPLE, VIOLET, LAVENDER, LILAC, CYAN, WHITE = "#0b0713", "#6d22d6", "#8b52f6", "#a78bfa", "#c4b5fd", "#00f0ff", "#ffffff"
PINK, BLUE, ROSE, ORANGE, GREEN = "#e879f9", "#4f7cff", "#ff6b8a", "#ff9d5c", "#2ee6a6"


def rgb(c):
    return np.array([int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)])


class Canvas:
    """Coordinates run from 0 to 100 in both directions, y down."""

    def __init__(self, size=1024):
        self.size, self.k = size, size / 100
        self.image = np.zeros((size, size, 4))          # premultiplied
        y, x = np.mgrid[0:size, 0:size]
        self.x, self.y = x / self.k, y / self.k

    def outline(self, draw):
        s = cairo.ImageSurface(cairo.FORMAT_A8, self.size, self.size)
        c = cairo.Context(s)
        c.scale(self.k, self.k)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        draw(c)
        s.flush()
        return np.frombuffer(s.get_data(), np.uint8).reshape(self.size, s.get_stride())[:, :self.size] / 255

    def over(self, color, alpha):
        a = alpha[..., None]
        self.image[..., :3] = color * a + self.image[..., :3] * (1 - a)
        self.image[..., 3:] = a + self.image[..., 3:] * (1 - a)

    def shadow(self, mask, blur=2.2, dy=1.6, dx=0.0, strength=0.55, color=(0.02, 0.0, 0.07)):
        m = gaussian_filter(np.roll(mask, (int(dy * self.k), int(dx * self.k)), (0, 1)), blur * self.k)
        self.over(np.array(color), m * strength)

    def blend(self, colors, angle=60.0, mask=None):
        """A gradient through the given colours, across the outline's own extent."""
        a = math.radians(angle)
        t = self.x * math.cos(a) + self.y * math.sin(a)
        if mask is not None and mask.any():
            inside = t[mask > 0.5]
            t = (t - inside.min()) / max(1e-6, np.ptp(inside))
        else:
            t = (t - t.min()) / np.ptp(t)
        t = np.clip(t, 0, 1) * (len(colors) - 1)
        i = np.clip(t.astype(int), 0, len(colors) - 2)
        table = np.array([rgb(c) for c in colors])
        f = (t - i)[..., None]
        return table[i] * (1 - f) + table[i + 1] * f

    def solid(self, draw, colors, round_=4.0, angle=60.0, gloss=0.85, film=0.0, rim=0.5, alpha=1.0, shadow=0.5, flat=0.0, height=1.0):
        """Draw one inflated outline. round_: width of the rounded edge; film: strength of the oil-on-water colours."""
        mask = self.outline(draw) if callable(draw) else draw
        if shadow:
            self.shadow(mask, strength=shadow)
        d = distance_transform_edt(mask > 0.5) / self.k
        u = np.clip(d / round_, 0, 1)
        h = np.sqrt(np.clip(1 - (1 - u) ** 2, 0, 1)) * round_ * height
        h = gaussian_filter(h, 0.28 * self.k)
        gy, gx = np.gradient(h, 1 / self.k)
        n = np.dstack([-gx, -gy, np.full_like(h, 0.62)])
        n /= np.linalg.norm(n, axis=2, keepdims=True)
        base = self.blend(colors, angle, mask)
        light = np.array([-0.45, -0.72, 0.62]); light /= np.linalg.norm(light)
        diffuse = np.clip(n @ light, 0, 1)
        fres = (1 - n[..., 2]) ** 1.7
        color = base * (0.50 + 0.62 * diffuse + flat)[..., None]
        color += base * (np.clip(n[..., 1], 0, 1) ** 1.6 * 0.42)[..., None]           # light coming through from below
        if film:                                                                      # thin-film colours follow the tilt
            phase = (n[..., 0] * 0.62 - n[..., 1] * 0.50 + fres * 0.55 + (self.x + self.y) * 0.006)[..., None]
            wave = 0.5 + 0.5 * np.cos(2 * np.pi * (phase * np.array([1.0, 1.05, 0.8]) + np.array([0.02, 0.52, 0.14])))
            tint = wave * np.array([0.86, 0.72, 1.0]) + np.array([0.10, 0.05, 0.18])
            color = color * (1 - film * (0.35 + 0.65 * fres))[..., None] + tint * (film * (0.35 + 0.65 * fres))[..., None]
        half = light + np.array([0, 0, 1]); half /= np.linalg.norm(half)
        spec = np.clip(n @ half, 0, 1)
        color += (spec ** 60 * 0.75 * gloss + spec ** 14 * 0.16 * gloss)[..., None]
        strip = np.exp(-((n[..., 0] * 0.8 + n[..., 1] * 0.55 + 0.63) / 0.10) ** 2) * np.clip(n[..., 2] * 1.3, 0, 1)   # a softbox
        color += (strip * 0.42 * gloss)[..., None]
        edge = np.clip(1 - d / 0.9, 0, 1) * (mask > 0.02)
        color += (edge * rim * (0.35 + 0.65 * np.clip(-n[..., 1] * 0.9 - n[..., 0] * 0.4 + 0.35, 0, 1)))[..., None] * np.array([0.93, 0.88, 1.0])
        self.over(np.clip(color, 0, 1), mask * alpha)

    def flatly(self, draw, color, alpha=1.0, blur=0.0):
        m = self.outline(draw)
        if blur:
            m = gaussian_filter(m, blur * self.k)
        self.over(rgb(color) if isinstance(color, str) else color, m * alpha)

    def glow(self, draw, color, blur=5.0, alpha=0.7):
        self.flatly(draw, color, alpha, blur)

    def picture(self, size=None):
        a = self.image[..., 3:]
        out = np.dstack([np.where(a > 1e-4, self.image[..., :3] / np.maximum(a, 1e-4), 0), a])
        im = Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")
        return im.resize((size, size), Image.LANCZOS) if size else im


# ------------------------------------------------------------------------------------------------------- outlines
def rrect(x, y, w, h, r):
    def draw(c):
        c.new_path()
        for cx, cy, a in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
            c.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
        c.close_path()
        c.fill()
    return draw


def circle(x, y, r):
    return lambda c: (c.arc(x, y, r, 0, math.tau), c.fill())


def line(points, width):
    def draw(c):
        c.set_line_width(width)
        c.move_to(*points[0])
        for p in points[1:]:
            c.line_to(*p)
        c.stroke()
    return draw


def poly(points, grow=0.0):
    def draw(c):
        c.move_to(*points[0])
        for p in points[1:]:
            c.line_to(*p)
        c.close_path()
        if grow:
            c.set_line_width(grow * 2)
            c.stroke_preserve()
        c.fill()
    return draw


def path(steps, fill=True, width=3.0):
    """steps: ("M",x,y) ("L",x,y) ("C",x1,y1,x2,y2,x,y) ("Z",)"""
    def draw(c):
        for s in steps:
            {"M": c.move_to, "L": c.line_to, "C": c.curve_to, "Z": c.close_path}[s[0]](*s[1:])
        if fill:
            c.fill()
        else:
            c.set_line_width(width)
            c.stroke()
    return draw


def minus(canvas, a, b):
    return np.clip(canvas.outline(a) - canvas.outline(b), 0, 1)


def ribbon(points, radii, steps=60):
    """A stroke whose width changes along a smooth curve through the points."""
    p = np.array(points, float)
    ext = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(len(p) - 1):
        a, b, c, d = ext[i:i + 4]
        for t in np.linspace(0, 1, steps, endpoint=False):
            q = 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)
            out.append((*q, radii[i] + (radii[i + 1] - radii[i]) * t))
    out.append((*p[-1], radii[-1]))

    def draw(c):
        for (x1, y1, r1), (x2, y2, r2) in zip(out, out[1:]):
            c.set_line_width(r1 + r2)
            c.move_to(x1, y1)
            c.line_to(x2, y2)
            c.stroke()
    return draw


# ----------------------------------------------------------------------------------------------------------- logo
def logo_parts(scale=1.0, dx=0.0, dy=0.0):
    f = lambda q: (50 + ((q[0] - 440) / 7.6) * scale + dx, 50 + ((q[1] - 385) / 7.6) * scale + dy)      # noqa: E731
    r = lambda v: v / 7.6 * scale                                                                       # noqa: E731
    leg = ribbon([f(q) for q in ((668, 612), (606, 480), (545, 345), (490, 222), (425, 160), (362, 222), (298, 362), (240, 490), (192, 606))],
                 [r(v) for v in (68, 67, 66, 66, 70, 67, 67, 69, 72)])
    sweep = ribbon([f(q) for q in ((192, 606), (300, 574), (400, 508), (500, 437), (600, 384), (700, 358), (762, 362))],
                   [r(v) for v in (72, 63, 53, 42, 28, 13, 2.5)])
    return leg, sweep


def draw_logo(cv, scale=1.0, dx=0.0, dy=0.0, glow=0.55):
    leg, sweep = logo_parts(scale, dx, dy)
    both = lambda c: (leg(c), sweep(c))                                                                 # noqa: E731
    if glow:
        cv.glow(both, VIOLET, 6 * scale, glow)
    w = 8.6 * scale
    cv.solid(leg, ["#4a6fd8", "#6a3fd0", "#8a45e0", "#5a50d8"], round_=w, film=0.62, rim=0.75, angle=70, shadow=0, gloss=1.0)
    cv.solid(sweep, ["#5c3fd0", "#8a48e6", "#b05cf0", "#8f7bff"], round_=w, film=0.60, rim=0.85, angle=-20, shadow=0.5, gloss=1.0)


def flat_logo(size=1024):
    """The same mark as a flat shape, for symbolic icons: the sweep passes in front of the right leg, with a gap."""
    cv = Canvas(size)
    leg, sweep = logo_parts(1.12)
    front = cv.outline(sweep) > 0.5
    away = distance_transform_edt(~front) / cv.k
    legs = (cv.outline(leg) > 0.5) & ~((away < 4.2) & ~front & (cv.x > 44))
    return legs | front


# ---------------------------------------------------------------------------------------------------------- icons
def tile(cv, top="#2b2838", bottom="#17141f"):
    r = rrect(6, 5, 88, 88, 24)
    cv.shadow(cv.outline(r), blur=2.4, dy=2.4, strength=0.6)
    cv.solid(r, [top, bottom], round_=2.4, angle=90, gloss=0.25, rim=0.34, shadow=0, flat=0.28)


def i_files(cv):
    back = path([("M", 22, 34), ("C", 22, 29, 24, 27, 28, 27), ("L", 41, 27), ("C", 45, 27, 46, 33, 50, 33), ("L", 74, 33), ("C", 78, 33, 80, 35, 80, 39), ("L", 80, 60), ("L", 22, 60), ("Z",)])
    cv.solid(back, ["#ffb35c", "#f07a3c"], round_=3, shadow=0.5)
    cv.solid(rrect(27, 37, 48, 30, 4), ["#ffffff", "#e6d9ff"], round_=2, shadow=0.3)
    cv.solid(rrect(20, 42, 60, 33, 7), ["#ffa860", "#d46bd0", "#7a3cf0"], round_=5, angle=35, shadow=0.45, film=0.10)


def gear(cx, cy, r1, r2, teeth=8):
    def draw(c):
        c.arc(cx, cy, r1, 0, math.tau)
        c.fill()
        for i in range(teeth):
            a = i * math.tau / teeth + math.pi / teeth
            c.set_line_width(r2 * 0.36)
            c.move_to(cx + r1 * 0.7 * math.cos(a), cy + r1 * 0.7 * math.sin(a))
            c.line_to(cx + (r2 - r2 * 0.12) * math.cos(a), cy + (r2 - r2 * 0.12) * math.sin(a))
            c.stroke()
    return draw


def i_settings(cv):
    cv.solid(minus(cv, gear(50, 49, 23, 33), circle(50, 49, 10.5)), ["#5cc8ff", "#6f7cff", "#a05cf6"], round_=5, film=0.12)
    cv.solid(minus(cv, circle(50, 49, 15.5), circle(50, 49, 10.5)), ["#e6e0ff", "#a78bfa"], round_=2.4, shadow=0.4)


def i_browser(cv):
    ring = lambda c: (c.save(), c.translate(50, 49), c.rotate(-0.52), c.scale(1, 0.30), c.arc(0, 0, 36, 0, math.tau), c.restore(), c.set_line_width(4.2), c.stroke())  # noqa: E731
    r = cv.outline(ring)
    front = r * ((cv.x - 50) * 0.497 + (cv.y - 49) * 0.868 > 0)
    cv.solid(r, [PINK, "#ff9ad5"], round_=2.1, shadow=0.2)
    cv.solid(circle(50, 49, 25), ["#63d8ff", "#2d6bff", "#7a2ff0"], round_=25, angle=65, height=0.85, shadow=0.45, film=0.10)
    cv.solid(front, [PINK, "#ffa9d8"], round_=2.1, shadow=0.35)


def i_terminal(cv):
    cv.solid(rrect(19, 24, 62, 51, 8), ["#b49bff", "#7b3df0"], round_=3)
    cv.solid(rrect(23, 28, 54, 43, 5), ["#231a38", "#120c20"], round_=1.6, shadow=0, gloss=0.3, rim=0.1, flat=0.35)
    cv.solid(line([(32, 40), (41, 47.5), (32, 55)], 4.6), ["#ffffff", LILAC], round_=2.3, shadow=0.4)
    cv.solid(line([(47, 57), (62, 57)], 4.6), [CYAN, "#6fd8ff"], round_=2.3, shadow=0.4)


def i_store(cv):
    cv.solid(line([(35, 44), (44, 24)], 4.4), [LILAC, VIOLET], round_=2.2)
    cv.solid(line([(65, 44), (56, 24)], 4.4), [LILAC, VIOLET], round_=2.2)
    body = path([("M", 24, 46), ("L", 76, 46), ("L", 71, 72), ("C", 70.3, 76, 68, 77, 65, 77), ("L", 35, 77), ("C", 32, 77, 29.7, 76, 29, 72), ("Z",)])
    cv.solid(body, ["#f08bf5", "#a14df0", "#6d2fe0"], round_=5, film=0.12)
    for x in (39, 50, 61):
        cv.solid(line([(x, 57), (50 + (x - 50) * 0.92, 68)], 5), ["#4a1b9a", "#38107a"], round_=2, shadow=0, gloss=0.2, rim=0.1)
    cv.solid(rrect(19, 39, 62, 10, 5), ["#ffb0e0", "#c77dff"], round_=4, shadow=0.45)


def i_editor(cv):
    cv.solid(line([(35, 34), (21, 49), (35, 64)], 7), ["#5af0e8", "#3f9dff"], round_=3.5)
    cv.solid(line([(65, 34), (79, 49), (65, 64)], 7), ["#6fd8ff", "#7a7bff"], round_=3.5)
    cv.solid(line([(56, 26), (44, 72)], 7), [LILAC, "#7b34f0"], round_=3.5)


def i_media(cv):
    cv.solid(circle(50, 49, 29), ["#ffa06a", "#ff5f7e", "#d83a9e"], round_=14, height=0.5)
    cv.solid(poly([(43, 38), (62, 49), (43, 60)], 2.6), ["#ffffff", "#ffd7e6"], round_=3, shadow=0.45)


def i_notes(cv):
    cv.solid(rrect(27, 21, 47, 56, 7), ["#ffe08a", "#ffb04c", "#f07ab0"], round_=4)
    for y, w in ((36, 29), (46, 29), (56, 18)):
        cv.solid(line([(36, y), (36 + w, y)], 3.6), ["#8a4b1e", "#7a3a50"], round_=1.8, shadow=0, gloss=0.3, rim=0.05)
    cv.solid(line([(60, 73), (80, 50)], 7), ["#c9a8ff", "#7b34f0"], round_=3.5, shadow=0.5)


def i_calendar(cv):
    cv.solid(rrect(22, 25, 56, 52, 9), ["#ffffff", "#d9d0ff"], round_=4)
    cv.solid(rrect(22, 25, 56, 16, 8), ["#a45cf8", "#6d2fe0"], round_=4, shadow=0.3)
    for x in (36, 64):
        cv.solid(line([(x, 20), (x, 31)], 4.6), ["#ffffff", LILAC], round_=2.3)
    for i, (x, y) in enumerate((x, y) for y in (52, 65) for x in (34, 50, 66)):
        cv.solid(rrect(x - 4.4, y - 4.4, 8.8, 8.8, 2.6), [CYAN, "#4f7cff"] if i == 4 else ["#b9a6f5", "#9a84ea"], round_=2, shadow=0.12)


def i_calculator(cv):
    cv.solid(rrect(25, 19, 50, 60, 9), ["#8a70ff", "#5a2fd8"], round_=4.5)
    cv.solid(rrect(31, 26, 38, 13, 3.6), ["#bff6ff", "#5cd6ff"], round_=1.8, shadow=0.1)
    for j, y in enumerate((47, 58, 69)):
        for i, x in enumerate((36, 50, 64)):
            cv.solid(circle(x, y, 4.2), ["#ffb070", "#ff6b8a"] if i == 2 else ["#ffffff", "#d6caff"], round_=3, shadow=0.25)


def i_images(cv):
    cv.solid(rrect(20, 25, 60, 50, 9), ["#ffffff", "#d8ccff"], round_=3.6)
    inner = cv.outline(rrect(25, 30, 50, 40, 5))
    cv.solid(inner, ["#3a62ff", "#a04df5", "#ff8fb0"], round_=1.5, angle=80, shadow=0, gloss=0.2, rim=0.05, flat=0.3)
    cv.solid(circle(62, 41, 5), ["#fff0b0", "#ffc05c"], round_=5, shadow=0)
    hills = np.minimum(cv.outline(poly([(20, 74), (41, 47), (54, 61), (62, 53), (82, 74)], 1.5)), inner)
    cv.solid(hills, ["#6f3cf0", "#35127a"], round_=4, shadow=0, rim=0.35)


def i_monitor(cv):
    cv.solid(rrect(18, 24, 64, 48, 9), ["#6e55e8", "#3a1f96"], round_=4)
    cv.solid(rrect(23, 29, 54, 38, 5), ["#1d1538", "#120c24"], round_=1.5, shadow=0, gloss=0.3, rim=0.08, flat=0.35)
    pulse = line([(28, 50), (37, 50), (42, 38), (50, 60), (57, 44), (61, 50), (72, 50)], 4.4)
    cv.glow(pulse, CYAN, 2.4, 0.7)
    cv.solid(pulse, [CYAN, "#62ffd0"], round_=2.2, shadow=0)


def i_archive(cv):
    cv.solid(rrect(22, 38, 56, 39, 7), ["#ffb46a", "#e0568c", "#8a3df0"], round_=4.5)
    cv.solid(rrect(19, 25, 62, 16, 6), ["#ffd08a", "#ff8f70"], round_=4)
    cv.solid(rrect(43, 25, 14, 30, 3.5), ["#ffffff", LILAC], round_=2.4, shadow=0.4)
    cv.solid(line([(50, 47), (50, 49)], 5), ["#7b34f0", "#5a20c0"], round_=2, shadow=0)


def i_backup(cv):
    ring = lambda c: (c.set_line_width(8), c.arc(50, 49, 25, math.radians(-50), math.radians(235)), c.stroke())   # noqa: E731
    cv.solid(ring, ["#46f0c8", "#4f9cff", "#9a4df5"], round_=4)
    cv.solid(poly([(63, 19), (77, 31), (59, 38)], 2), ["#5af0d8", "#46c8ff"], round_=3)
    cv.solid(line([(50, 37), (50, 50), (60, 56)], 6), ["#ffffff", LILAC], round_=3)


def i_welcome(cv):
    draw_logo(cv, 0.80, 0, -1.5, glow=0.8)


def i_launcher(cv):
    draw_logo(cv, 0.84, 0, -1.5, glow=0.9)


def i_installer(cv):
    cv.solid(rrect(20, 56, 60, 21, 8), ["#a08bff", "#5a2fd8"], round_=5)
    cv.solid(circle(69, 66.5, 3), [CYAN, "#5cffd0"], round_=3, shadow=0)
    cv.solid(line([(50, 21), (50, 42)], 9), [CYAN, "#5a8cff"], round_=4.5)
    cv.solid(poly([(38, 39), (62, 39), (50, 52)], 3), ["#5fd0ff", "#7a6bff"], round_=4)


def i_screenshot(cv):
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        q = lambda x, y, sx=sx, sy=sy: (50 + sx * x, 49 + sy * y)                                    # noqa: E731
        cv.solid(line([q(-29, -14), q(-29, -23), q(-26, -26), q(-15, -26)], 5.4), [CYAN, "#8b6bff"], round_=2.7)
    cv.solid(circle(50, 49, 17), ["#c9a8ff", "#7b34f0"], round_=6)
    cv.solid(circle(50, 49, 10.5), ["#2a2350", "#0e0a22"], round_=8, shadow=0.1, height=0.6)
    cv.solid(circle(46, 45, 2.6), ["#ffffff", "#ffffff"], round_=2, shadow=0)


def i_clock(cv):
    cv.solid(circle(50, 49, 30), ["#b69aff", "#6d2fe0"], round_=6)
    cv.solid(circle(50, 49, 23.5), ["#241b3c", "#120c22"], round_=2, shadow=0, gloss=0.3, rim=0.1, flat=0.35)
    for i in range(12):
        a = i * math.tau / 12
        cv.solid(circle(50 + 19 * math.cos(a), 49 + 19 * math.sin(a), 1.7 if i % 3 == 0 else 1.0), ["#ffffff", LILAC], round_=1, shadow=0)
    cv.solid(line([(50, 49), (41, 42)], 4.2), ["#ffffff", LILAC], round_=2.1)
    cv.solid(line([(50, 49), (62, 36)], 3.4), [CYAN, "#6fa8ff"], round_=1.7)
    cv.solid(circle(50, 49, 3.2), [PINK, "#ff8fb0"], round_=2.4)


def i_reader(cv):
    page = path([("M", 27, 21), ("L", 58, 21), ("L", 74, 37), ("L", 74, 74), ("C", 74, 77, 72, 79, 69, 79), ("L", 32, 79), ("C", 29, 79, 27, 77, 27, 74), ("Z",)])
    cv.solid(page, ["#ffffff", "#d8ccff"], round_=3.6)
    cv.solid(poly([(59, 23), (72, 36), (60, 36)], 1), ["#c4b0ff", "#9a7cf0"], round_=2, shadow=0.35)
    cv.solid(rrect(21, 47, 44, 19, 5), ["#ff7a8c", "#d83a7e"], round_=3.4)
    for x in (31, 43, 55):
        cv.solid(line([(x - 3.4, 56.5), (x + 3.4, 56.5)], 4), ["#ffffff", "#ffe3ee"], round_=2, shadow=0)


def i_security(cv):
    s = path([("M", 50, 18), ("C", 58, 24, 68, 27, 76, 27), ("C", 77, 50, 70, 69, 50, 80), ("C", 30, 69, 23, 50, 24, 27), ("C", 32, 27, 42, 24, 50, 18), ("Z",)])
    cv.solid(s, ["#e8e0ff", "#9a7cf6"], round_=4)
    m = cv.outline(s)
    inner = distance_transform_edt(m > 0.5) / cv.k > 5
    cv.solid(inner * (cv.x < 50) * 1.0, ["#5cffc0", "#1fae9a"], round_=3, shadow=0, angle=90)
    cv.solid(inner * (cv.x >= 50) * 1.0, ["#26a08e", "#7a2ff0"], round_=3, shadow=0, angle=90)


def folder(emblem=None, tint=("#8f7bff", "#6a3df0", "#5a2ad8")):
    def draw(cv):
        back = path([("M", 8, 28), ("C", 8, 21, 11, 18, 18, 18), ("L", 36, 18), ("C", 42, 18, 43, 26, 49, 26), ("L", 82, 26), ("C", 89, 26, 92, 29, 92, 36), ("L", 92, 66), ("L", 8, 66), ("Z",)])
        cv.solid(back, ["#5a3fd0", "#4420a8"], round_=4)
        cv.solid(rrect(15, 32, 70, 34, 5), ["#ffffff", "#e6dcff"], round_=2, shadow=0.25)
        cv.solid(rrect(6, 39, 88, 45, 10), list(tint), round_=7, angle=40, shadow=0.45, film=0.08)
        if emblem:
            emblem(cv)
    return draw


def em(draw_, **k):
    return lambda cv: cv.solid(draw_, ["#ffffff", "#ddd0ff"], round_=2, shadow=0.35, **k)


def trash(full):
    def draw(cv):
        if full:
            for x, y, r, c in ((40, 26, 11, "#ffffff"), (56, 23, 12, "#d8ccff"), (64, 31, 8, "#a8ecff")):
                cv.solid(circle(x, y, r), [c, "#b7a4f0"], round_=5, shadow=0.25)
        body = path([("M", 22, 33), ("L", 78, 33), ("L", 72, 84), ("C", 71.4, 89, 69, 91, 65, 91), ("L", 35, 91), ("C", 31, 91, 28.6, 89, 28, 84), ("Z",)])
        cv.solid(body, ["#cfc6ff", "#8a7ae8", "#5a48b8"], round_=8, alpha=0.93, film=0.14)
        for x in (39, 50, 61):
            cv.solid(line([(x, 47), (50 + (x - 50) * 0.86, 78)], 4.6), ["#5a48b8", "#40308e"], round_=2, shadow=0, gloss=0.25, rim=0.05)
        cv.solid(rrect(16, 27, 68, 11, 5.5), ["#ffffff", "#b9a8ff"], round_=4.4, shadow=0.4)
    return draw


def computer(cv):
    cv.solid(rrect(10, 16, 80, 54, 9), ["#c9b8ff", "#6a3df0"], round_=4)
    cv.solid(rrect(15, 21, 70, 44, 5), ["#3a1f8e", "#160d30"], round_=1.6, shadow=0, gloss=0.3, rim=0.08, flat=0.3)
    draw_logo(cv, 0.40, 0, -7, glow=0.7)
    cv.solid(line([(50, 72), (50, 82)], 9), ["#a78bfa", "#6a3df0"], round_=4)
    cv.solid(line([(35, 85), (65, 85)], 6.5), ["#d6c8ff", "#8a6cf6"], round_=3.2)


APPS = {"Files": i_files, "Settings": i_settings, "Browser": i_browser, "Terminal": i_terminal, "Store": i_store, "Editor": i_editor, "Media": i_media,
        "Notes": i_notes, "Calendar": i_calendar, "Calculator": i_calculator, "Images": i_images, "Monitor": i_monitor, "Archive": i_archive,
        "Backup": i_backup, "Welcome": i_welcome, "Launcher": i_launcher, "Installer": i_installer, "Screenshot": i_screenshot, "Clock": i_clock,
        "Reader": i_reader, "Security": i_security}
PLACES = {
    "folder": folder(),
    "folder-documents": folder(em(lambda c: [line([(38, y), (38 + w, y)], 4)(c) for y, w in ((53, 24), (61, 24), (69, 15))])),
    "folder-download": folder(em(lambda c: (line([(50, 48), (50, 66)], 5)(c), line([(41, 60), (50, 69), (59, 60)], 5)(c)))),
    "folder-music": folder(em(lambda c: (circle(43, 69, 5)(c), circle(59, 65, 5)(c), line([(46.6, 69), (46.6, 52), (62.6, 48), (62.6, 65)], 3.2)(c)))),
    "folder-pictures": folder(em(lambda c: (circle(40, 54, 4)(c), poly([(34, 73), (46, 59), (53, 66), (58, 61), (67, 73)], 1)(c)))),
    "folder-videos": folder(em(poly([(43, 51), (61, 61), (43, 71)], 2.4))),
    "folder-templates": folder(em(lambda c: (rrect(38, 49, 18, 18, 4)(c), circle(60, 68, 6)(c)))),
    "folder-publicshare": folder(em(lambda c: (circle(40, 61, 5)(c), circle(59, 53, 5)(c), circle(59, 69, 5)(c), line([(59, 53), (40, 61), (59, 69)], 3)(c)))),
    "user-desktop": folder(em(lambda c: (rrect(34, 48, 32, 20, 4)(c), line([(44, 73), (56, 73)], 3.4)(c)))),
    "user-home": folder(em(lambda c: (poly([(50, 47), (66, 60), (34, 60)], 1.6)(c), rrect(39, 58, 22, 16, 3)(c)))),
    "user-trash": trash(False), "user-trash-full": trash(True), "computer": computer,
}
SIZES = (32, 48, 64, 96, 128, 256)


def render_app(name):
    cv = Canvas(1024)
    tile(cv)
    APPS[name](cv)
    big = cv.picture()
    for s in SIZES:
        d = DATA / f"icons/hicolor/{s}x{s}/apps"
        d.mkdir(parents=True, exist_ok=True)
        big.resize((s, s), Image.LANCZOS).save(d / f"org.nexusos.{name}.png", optimize=True)
    return name


def render_place(name):
    cv = Canvas(1024)
    PLACES[name](cv)
    big = cv.picture()
    for s in SIZES:
        d = DATA / f"icons/Ashref/{s}x{s}/places"
        d.mkdir(parents=True, exist_ok=True)
        big.resize((s, s), Image.LANCZOS).save(d / f"{name}.png", optimize=True)
    return name


def logo():
    out = DATA / "brand"
    out.mkdir(exist_ok=True)
    cv = Canvas(1600)
    draw_logo(cv, 1.0, 0, 0, glow=0.0)
    cv.picture(800).save(out / "logo.png", optimize=True)
    cv = Canvas(1600)
    draw_logo(cv, 0.86, 0, 0, glow=0.75)
    cv.picture(800).save(out / "logo-glow.png", optimize=True)


# ------------------------------------------------------------------------------------------------------ wallpapers
def silk(name, seed, ground, low, high, sheets, w=2560, h=1440, light=False):
    """Folded sheets of silk: hundreds of curves per sheet, added up. Where a sheet folds, curves crowd and glow."""
    rng = np.random.default_rng(seed)
    x = np.linspace(0, 1, w)
    img = np.zeros((h, w, 3))
    yy, xx = np.mgrid[0:h, 0:w]
    g0, g1 = rgb(ground[0]), rgb(ground[1])
    r = np.sqrt(((xx / w - 0.62) * 1.25) ** 2 + (yy / h - 0.55) ** 2)[..., None]
    base = g1 * np.clip(1 - r * 1.35, 0, 1) + g0 * np.clip(r * 1.35, 0, 1)
    cols = np.arange(w)
    for center, spread, amp, strength in sheets:
        n = 900
        t = np.linspace(-1, 1, n)
        f = rng.uniform(0.6, 1.5, 3)
        p = rng.uniform(0, math.tau, 6)
        ti = t[:, None]
        twist = np.sin(math.tau * f[0] * x + p[0] + ti * 1.1)
        pos = h * (center + amp * np.sin(math.tau * f[1] * 0.75 * x + p[1] + 0.55 * ti) + spread * ti * twist
                   + 0.05 * np.sin(math.tau * f[2] * 1.7 * x + p[2] + 2.2 * ti))
        k = np.floor(pos).astype(np.int64)
        frac = pos - k
        tone = np.broadcast_to(0.5 + 0.5 * np.sin(2.6 * ti + p[3]), pos.shape)
        sheet, hue = np.zeros(h * w), np.zeros(h * w)
        for dk, weight in ((0, 1 - frac), (1, frac)):
            ok = (k + dk >= 0) & (k + dk < h)
            where = ((k + dk) * w + cols)[ok]
            sheet += np.bincount(where, weight[ok], h * w)
            hue += np.bincount(where, (weight * tone)[ok], h * w)
        sheet, hue = sheet.reshape(h, w), hue.reshape(h, w)
        sheet, hue = gaussian_filter(sheet, 0.8), gaussian_filter(hue, 0.8)
        mix = np.where(sheet > 1e-6, hue / np.maximum(sheet, 1e-6), 0)[..., None]
        body = np.clip(gaussian_filter(sheet, 5) / (n / h * 3.2), 0, 1) ** 0.9
        fold = 1 - np.exp(-(sheet / (n / h * 6.5)) ** 1.5)
        color = rgb(low[0]) * (1 - mix) + rgb(low[1]) * mix
        shine = rgb(high[0]) * (1 - mix) + rgb(high[1]) * mix
        a = (body * 0.62 * strength)[..., None]
        base = base * (1 - a) + color * a
        s = (fold * strength)[..., None]
        base = base * (1 - s * 0.85) + shine * s * 0.85 if light else 1 - (1 - base) * (1 - shine * s * 0.8)
        haze = gaussian_filter(fold, 26)[..., None] * strength
        base = base + (rgb(high[1]) * haze * (0.10 if light else 0.34))
    noise = rng.normal(0, 0.006, (h, w, 1))                 # keeps dark gradients from showing bands
    out = (np.clip(base + noise, 0, 1) * 255 + 0.5).astype(np.uint8)
    Image.fromarray(out).save(DATA / "wallpapers" / f"{name}.jpg", quality=91, optimize=True, progressive=True)
    return name


WALLS = {
    "ashref-dark": (7, ("#07040f", "#1a0c36"), ("#25104f", "#4a1d9a"), ("#7c4df0", "#e0a8ff"), [(0.62, 0.16, 0.17, 0.95), (0.50, 0.12, 0.20, 0.8), (0.78, 0.13, 0.10, 0.7)]),
    "ashref-light": (7, ("#efeaff", "#ffffff"), ("#d9ccff", "#c2b0ff"), ("#a78bfa", "#f3c6ff"), [(0.62, 0.16, 0.17, 0.75), (0.50, 0.12, 0.20, 0.6), (0.78, 0.13, 0.10, 0.5)]),
    "ashref-cyan": (21, ("#030a12", "#062338"), ("#07304f", "#2a1f8a"), ("#18c8e8", "#9ab0ff"), [(0.58, 0.18, 0.15, 0.9), (0.72, 0.12, 0.16, 0.75)]),
    "ashref-rose": (33, ("#10050e", "#34102c"), ("#5a1444", "#7a2a9a"), ("#ff7ab0", "#ffc08a"), [(0.55, 0.17, 0.17, 0.9), (0.70, 0.13, 0.14, 0.75)]),
    "ashref-midnight": (48, ("#040308", "#0e0a1c"), ("#15102a", "#241a48"), ("#4b3a90", "#8a78d8"), [(0.66, 0.15, 0.12, 0.8), (0.52, 0.10, 0.15, 0.55)]),
}


def wall(name):
    seed, ground, low, high, sheets = WALLS[name]
    return silk(name, seed, ground, low, high, sheets, light=name.endswith("light"))


def main():
    which = sys.argv[1:] or ["logo", "icons", "wallpapers"]
    if "logo" in which:
        logo()
    with ProcessPoolExecutor(3) as pool:                    # three at a time: each needs a few hundred megabytes
        jobs = []
        if "icons" in which:
            jobs += [pool.submit(render_app, n) for n in APPS] + [pool.submit(render_place, n) for n in PLACES]
        if "wallpapers" in which:
            jobs += [pool.submit(wall, n) for n in WALLS]
        for j in jobs:
            print("drawn:", j.result(), flush=True)


if __name__ == "__main__":
    main()
