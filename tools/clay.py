#!/usr/bin/env python3
"""Soft three-dimensional shapes for the pictures of Ashref OS (tools/terrace.py draws the wallpaper with them).

Everything is described by distance functions and drawn by walking along each ray until it touches something. Nothing is traced
from a photograph or taken from another picture. Needs numpy and Pillow."""
from __future__ import annotations

import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image

F = np.float32


# -- shapes: each takes points (n, 3) and gives distances (n)
def length(v):
    return np.sqrt((v * v).sum(-1))


def ball(p, c, r):
    """A sphere, or an ellipsoid when r has three values."""
    q = p - F(c)
    if np.ndim(r) == 0:
        return length(q) - F(r)
    r = F(r)
    a, b = length(q / r), length(q / (r * r))
    return a * (a - 1) / np.maximum(b, 1e-6)


def rod(p, a, b, ra, rb=None):
    """A rounded rod from a to b whose thickness goes from ra to rb."""
    a, b = F(a), F(b)
    rb = ra if rb is None else rb
    ab = b - a
    t = np.clip(((p - a) @ ab) / (ab @ ab), 0, 1)
    return length(p - a - t[:, None] * ab) - (ra + (rb - ra) * t)


def path(p, pts, r, k=0.0):
    """A rod through several points; r is one thickness or one per point."""
    rs = r if np.ndim(r) else [r] * len(pts)
    d = rod(p, pts[0], pts[1], rs[0], rs[1])
    for i in range(1, len(pts) - 1):
        d = np.minimum(d, rod(p, pts[i], pts[i + 1], rs[i], rs[i + 1]))
    return d


def ring(p, c, big, small, axis=2, flat=1.0):
    q = p - F(c)
    o = [i for i in range(3) if i != axis]
    x = np.sqrt(q[:, o[0]] ** 2 + q[:, o[1]] ** 2) - big
    return np.sqrt(x * x + (q[:, axis] / flat) ** 2) - small


def drum(p, c, r, h, soft, axis=0):
    """A disc with rounded edges."""
    q = p - F(c)
    o = [i for i in range(3) if i != axis]
    x = np.sqrt(q[:, o[0]] ** 2 + q[:, o[1]] ** 2) - r + soft
    y = np.abs(q[:, axis]) - h + soft
    return np.minimum(np.maximum(x, y), 0) + np.sqrt(np.maximum(x, 0) ** 2 + np.maximum(y, 0) ** 2) - soft


def pot(p, c, r, h, k=0.0):
    """A round vessel, wider in the middle by k, open at the top."""
    q = p - F(c)
    y = np.clip(q[:, 1] / h, -1, 1)
    x = np.sqrt(q[:, 0] ** 2 + q[:, 2] ** 2) - (r + k * (1 - y * y)) + 0.05
    z = np.abs(q[:, 1]) - h + 0.05
    body = np.minimum(np.maximum(x, z), 0) + np.sqrt(np.maximum(x, 0) ** 2 + np.maximum(z, 0) ** 2) - 0.05
    hole = np.maximum(np.sqrt(q[:, 0] ** 2 + q[:, 2] ** 2) - r + 0.07, -(q[:, 1] - h + 0.10))
    return np.maximum(body, -hole) * 0.8


def leaf(p, root, tip, wide, bend, twist=0.0, thick=0.02):
    """A pointed leaf from root to tip that bends outwards in the middle."""
    root, tip = F(root), F(tip)
    along = tip - root
    n = float(np.sqrt(along @ along))
    y = along / n
    side = np.cross(y, F((math.sin(twist), 0, math.cos(twist))))
    side /= np.sqrt(side @ side)
    face = np.cross(side, y)
    q = p - root
    v = np.clip((q @ y) / n, 0, 1)
    s, z = q @ side, q @ face - bend * np.sin(v * math.pi) * n
    w = wide * np.sin(np.clip(v, 0.02, 0.985) ** 0.75 * math.pi) ** 0.9 * n
    fold = np.abs(s) * 0.22
    a = np.maximum(np.abs(s) - w, 0)
    end = np.maximum(np.abs((q @ y) / n - 0.5) - 0.5, 0) * n
    return (np.sqrt(a * a + end * end + np.maximum(np.abs(z - fold) - thick * 0.4, 0) ** 2) - thick * 0.6) * 0.62


def blend(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def cut(a, b, k):
    return -blend(-a, b, k)


# -- drawing
class Scene:
    """Parts are (colour, shine, function). Where two parts meet, the nearer one gives the colour."""

    def __init__(self):
        self.parts = []

    def add(self, colour, shine, fn, within=None):
        """`within` is a ball (centre, radius) that holds the part: from further away only the ball is measured."""
        if within is not None:
            fn = self.held(fn, F(within[0]), within[1])
        self.parts.append((np.array([int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)], F) ** 2.2, shine, fn))

    @staticmethod
    def held(fn, centre, radius):
        def far(p):
            d = length(p - centre) - radius + 0.05
            close = d < 0.36            # a shadow's soft edge must come from the part, not from its ball
            if close.any():
                d[close] = fn(p[close])
            return d
        return far

    def at(self, p):
        d = self.parts[0][2](p)
        for _c, _s, fn in self.parts[1:]:
            d = np.minimum(d, fn(p))
        return d

    def which(self, p):
        return np.argmin(np.stack([fn(p) for _c, _s, fn in self.parts]), 0)


def unit(v):
    return v / np.maximum(np.sqrt((v * v).sum(-1, keepdims=True)), 1e-6)


SOFT = 7.0          # how hard the edge of a shadow is
KEY, FILL, RIM = unit(F((-0.55, 0.75, 0.75))), unit(F((0.9, 0.15, 0.55))), unit(F((0.35, 0.55, -0.85)))


def march(scene, o, d, far, steps=90):
    t, alive = np.zeros(len(o), F), np.arange(len(o))
    hit = np.zeros(len(o), bool)
    for _ in range(steps):
        r = scene.at(o[alive] + d[alive] * t[alive, None])
        t[alive] += np.maximum(r, 0.0006) * 0.92
        near = r < 0.0014
        hit[alive[near]] = True
        alive = alive[~near & (t[alive] < far)]
        if not len(alive):
            break
    return t, hit


def lights(scene, p, eye):
    """How each of the lights falls on the points: (which part, main, side, sky, back, openness, highlight, edge)."""
    e = F(0.0016)
    k = F(((1, -1, -1), (-1, -1, 1), (-1, 1, -1), (1, 1, 1)))
    n = unit(sum(v * scene.at(p + v * e)[:, None] for v in k))
    # soft shadow of the main light
    lit, t = np.ones(len(p), F), np.full(len(p), 0.03, F)
    for _ in range(26):
        r = scene.at(p + n * 0.012 + KEY * t[:, None])
        lit = np.minimum(lit, np.clip(r / t * SOFT + 0.12, 0, 1))
        t += np.clip(r, 0.02, 0.16)
    lit = lit * lit * (3 - 2 * lit)
    # corners get less light
    dark = np.zeros(len(p), F)
    for i, step in enumerate((0.03, 0.08, 0.16, 0.30)):
        dark += np.maximum(step - scene.at(p + n * step), 0) * (0.62 ** i)
    open_ = np.clip(1 - 1.9 * dark, 0.18, 1)
    spec = np.clip((n * unit(KEY - eye)).sum(-1), 0, 1)
    return np.stack([scene.which(p).astype(F), np.clip((n @ KEY + 0.28) / 1.28, 0, 1) ** 1.25 * lit, np.clip(n @ FILL * 0.5 + 0.5, 0, 1), np.clip(n[:, 1] * 0.5 + 0.5, 0, 1),
                     np.clip(n @ RIM, 0, 1) ** 2, open_, spec ** 46 * 0.9 * lit + spec ** 9 * 0.10 * lit, (1 - np.clip(-(n * eye).sum(-1), 0, 1)) ** 4], -1)


STUDIO = ((2.05, 1.94, 1.80), (0.34, 0.40, 0.52), (0.36, 0.42, 0.50), (0.55, 0.65, 0.95))       # main, side, sky, back


def colours(g, base, shine, lamps=STUDIO):
    """The light that comes back from parts of these colours."""
    ident, key, fill, sky, rim, open_, spec, edge = g.T
    ident = ident.astype(int)
    base, shine = base[ident], shine[ident]
    light = key[:, None] * F(lamps[0]) + (fill * open_)[:, None] * F(lamps[1]) + (sky * open_)[:, None] * F(lamps[2]) + (rim * open_)[:, None] * F(lamps[3])
    out = base * light + (shine * spec + edge * open_ * (0.10 + 0.25 * shine))[:, None]
    # skin and leaves let a little light through where they turn away
    return out + base * base * (np.clip(0.35 - key, 0, 1) * 0.30 * open_)[:, None]


def shade(scene, p, eye):
    return colours(lights(scene, p, eye), np.stack([c for c, _s, _f in scene.parts]), F([s for _c, s, _f in scene.parts]))


def tone(c):
    c = np.maximum(c, 0) * 0.86
    c = c * (2.51 * c + 0.03) / (c * (2.43 * c + 0.59) + 0.14)
    return np.clip(c, 0, 1) ** (1 / 2.2)


def rows(args):
    make, w, h, y0, y1, view = args
    scene = make()
    cx, cy, high, dist = view
    ys, xs = np.mgrid[y0:y1, 0:w].astype(F)
    x = ((xs + 0.5) / w - 0.5) * high * w / h
    y = (0.5 - (ys + 0.5) / h) * high
    eye = F((cx, cy, dist))
    d = unit(np.stack([x.ravel(), y.ravel(), np.full(x.size, -dist, F)], -1))
    o = np.broadcast_to(eye, d.shape)
    start = (dist - 2.2)
    t, hit = march(scene, o + d * start, d, 5.0)
    out = np.zeros((x.size, 4), F)
    if hit.any():
        p = (o + d * start)[hit] + d[hit] * t[hit, None]
        for a in range(0, len(p), 60000):
            idx = np.flatnonzero(hit)[a:a + 60000]
            out[idx, :3] = tone(shade(scene, p[a:a + 60000], d[idx]))
            out[idx, 3] = 1
    return y0, out.reshape(y1 - y0, w, 4)


def render(make, w, h, view, over=2, workers=4) -> Image.Image:
    """`view` is (centre x, centre y, height shown, distance of the eye)."""
    W, H = w * over, h * over
    img = np.zeros((H, W, 4), F)
    step = max(8, H // 40)
    with ProcessPoolExecutor(workers) as pool:
        for y0, part in pool.map(rows, [(make, W, H, y, min(H, y + step), view) for y in range(0, H, step)]):
            img[y0:y0 + part.shape[0]] = part
    img[..., :3] *= img[..., 3:]
    img = img.reshape(h, over, w, over, 4).mean((1, 3))
    img[..., :3] /= np.maximum(img[..., 3:], 1e-4)
    return Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")
