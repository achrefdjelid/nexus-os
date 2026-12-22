#!/usr/bin/env python3
"""Renders the Ashref OS identity: the glass "A", the 3D application icons and the silk-wave wallpapers.

Every object is a stack of flat outlines drawn with cairo. Each outline is inflated: the distance to its edge becomes a
height, the height gives a surface normal, and the normal is lit like polished glass. Needs numpy, scipy, pycairo, Pillow.

brand3d.py [logo] [wallpapers]      (all when nothing is named)"""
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
    which = sys.argv[1:] or ["logo", "wallpapers"]
    if "logo" in which:
        logo()
    with ProcessPoolExecutor(3) as pool:                    # three at a time: each needs a few hundred megabytes
        jobs = []
        if "wallpapers" in which:
            jobs += [pool.submit(wall, n) for n in WALLS]
        for j in jobs:
            print("drawn:", j.result(), flush=True)


if __name__ == "__main__":
    main()
