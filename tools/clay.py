#!/usr/bin/env python3
"""Small soft three-dimensional pictures for Ashref OS: the figure with the headphones, plants, pots.

Everything is described by distance functions and drawn by walking along each ray until it touches something. Nothing is traced
from a photograph or taken from another picture. Needs numpy and Pillow.

    clay.py [avatar] [plants] [--quick]"""
from __future__ import annotations

import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parents[1] / "data/pictures"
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


# -- the figure
SKIN, BLUSH, HAIR, INK = "#efb08f", "#e58f7c", "#33272a", "#2b2022"
HOOD, HOOD2, CORD, CUP, CUP2, BAND = "#35506b", "#2a4159", "#dfe8f1", "#7f9cba", "#c7d6e6", "#5f7d9d"


def on(shape, x, y, lift=0.0):
    """The point of a shape's front at (x, y), raised by `lift`: features of the face are laid on it, not guessed."""
    z = 2.0
    for _ in range(60):
        z -= float(shape(np.array([[x, y, z]], F))[0]) * 0.8
    return x, y, z + lift


def figure():
    s = Scene()

    def head(p):
        d = ball(p, (0, 0.10, 0), (0.50, 0.56, 0.49))
        d = blend(d, ball(p, (0, -0.20, 0.06), (0.36, 0.28, 0.36)), 0.16)
        d = blend(d, rod(p, (0, -0.35, -0.04), (0, -0.75, -0.06), 0.17, 0.19), 0.08)
        return blend(d, ball(p, (0, -0.035, 0.505), (0.066, 0.058, 0.066)), 0.045)
    s.add(SKIN, 0.16, head)
    for x in (-1, 1):
        s.add(SKIN, 0.16, lambda p, x=x: ball(p, (0.50 * x, 0.02, -0.02), (0.07, 0.12, 0.09)))
    # brows, closed eyes, a little red on the cheeks, a small smile
    for x in (-1, 1):
        brow = [on(head, a * x, b, 0.004) for a, b in ((0.10, 0.200), (0.15, 0.226), (0.21, 0.236), (0.27, 0.224), (0.32, 0.196))]
        lid = [on(head, a * x, b, 0.001) for a, b in ((0.100, 0.072), (0.130, 0.049), (0.165, 0.036), (0.205, 0.032), (0.245, 0.040), (0.280, 0.058), (0.304, 0.084))]
        cheek = on(head, 0.275 * x, -0.085, -0.012)
        s.add(HAIR, 0.10, lambda p, brow=brow: path(p, brow, [0.013, 0.021, 0.024, 0.020, 0.009]))
        s.add(INK, 0.25, lambda p, lid=lid: path(p, lid, [0.006, 0.009, 0.011, 0.012, 0.011, 0.009, 0.005]))
        s.add(BLUSH, 0.05, lambda p, cheek=cheek: ball(p, cheek, (0.082, 0.050, 0.016)))
    smile = [on(head, a, b, 0.001) for a, b in ((-0.110, -0.176), (-0.075, -0.200), (-0.038, -0.213), (0, -0.217), (0.038, -0.213), (0.075, -0.200), (0.110, -0.176))]
    s.add("#8f4438", 0.25, lambda p: path(p, smile, [0.006, 0.009, 0.011, 0.012, 0.011, 0.009, 0.006]))

    def hair(p):
        d = ball(p, (0, 0.24, -0.10), (0.545, 0.50, 0.50))
        d = cut(d, ball(p, (0, -0.06, 0.40), (0.47, 0.44, 0.52)), 0.05)
        # locks combed to one side
        for a, b, c, r in (((-0.34, 0.40, 0.30), (-0.10, 0.66, 0.36), (0.24, 0.62, 0.32), 0.150), ((-0.38, 0.52, 0.12), (-0.08, 0.80, 0.18), (0.32, 0.72, 0.12), 0.165),
                           ((-0.30, 0.56, -0.14), (0.02, 0.84, -0.06), (0.36, 0.66, -0.12), 0.170), ((0.04, 0.55, 0.38), (0.26, 0.54, 0.38), (0.43, 0.38, 0.28), 0.105),
                           ((-0.28, 0.38, 0.38), (-0.40, 0.32, 0.30), (-0.46, 0.18, 0.18), 0.082), ((-0.16, 0.74, 0.22), (0.02, 0.92, 0.22), (0.20, 0.93, 0.14), 0.075),
                           ((-0.02, 0.50, 0.43), (-0.17, 0.46, 0.43), (-0.29, 0.35, 0.40), 0.074)):
            d = blend(d, path(p, [a, b, c], [r, r * 1.02, r * 0.42]), 0.045)
        for x in (-1, 1):
            d = blend(d, rod(p, (0.465 * x, 0.18, 0.10), (0.475 * x, -0.06, 0.12), 0.06, 0.022), 0.05)
        return d * 0.9
    s.add(HAIR, 0.42, hair)

    # headphones
    def band(p):
        q = p - F((0, 0.12, -0.03))
        d = np.sqrt((np.sqrt((q[:, 0] / 0.98) ** 2 + (q[:, 1] / 1.30) ** 2) - 0.665) ** 2 + (np.maximum(np.abs(q[:, 2]) - 0.045, 0)) ** 2) - 0.042
        return np.maximum(d, -q[:, 1] - 0.02) * 0.75
    s.add(BAND, 0.6, band)
    for x in (-1, 1):
        s.add(INK, 0.10, lambda p, x=x: drum(p, (0.545 * x, 0.02, 0.00), 0.205, 0.062, 0.05))
        s.add(CUP, 0.65, lambda p, x=x: drum(p, (0.655 * x, 0.02, 0.00), 0.215, 0.075, 0.055))
        s.add(CUP2, 0.8, lambda p, x=x: drum(p, (0.735 * x, 0.02, 0.00), 0.130, 0.028, 0.022))

    # hoodie
    def body(p):
        d = ball(p, (0, -1.32, -0.06), (0.80, 0.62, 0.46))
        for x in (-1, 1):
            d = blend(d, rod(p, (0.52 * x, -1.02, -0.04), (0.82 * x, -1.62, 0.02), 0.25, 0.27), 0.12)
        return d
    s.add(HOOD, 0.10, body)

    def hood(p):
        q = p - F((0, -0.77, -0.10))
        c, k = math.cos(0.42), math.sin(0.42)
        q = np.stack([q[:, 0], q[:, 1] * c - q[:, 2] * k, q[:, 1] * k + q[:, 2] * c], -1)
        return (np.sqrt((np.sqrt((q[:, 0] / 1.12) ** 2 + (q[:, 2]) ** 2) - 0.330) ** 2 + (q[:, 1] / 1.15) ** 2) - 0.105) * 0.85
    s.add(HOOD2, 0.10, hood)
    for x in (-1, 1):
        s.add(CORD, 0.35, lambda p, x=x: path(p, [(0.115 * x, -0.86, 0.395), (0.135 * x, -1.02, 0.425), (0.125 * x, -1.22, 0.435)], [0.018, 0.018, 0.020]))
    return s


def plant():
    s = Scene()
    s.add("#8aa0bb", 0.45, lambda p: pot(p, (0, -0.55, 0), 0.34, 0.34, 0.07))
    s.add("#4b4a52", 0.0, lambda p: drum(p, (0, -0.33, 0), 0.30, 0.03, 0.02, axis=1))
    rng = np.random.default_rng(4)
    for i in range(15):
        a = i * 2.399 + 0.3
        out = 0.24 + 0.46 * (i / 14)
        tip = (math.cos(a) * out * 1.15, 0.72 - 0.62 * (i / 14) ** 1.3 + rng.uniform(-0.04, 0.04), math.sin(a) * out * 0.9)
        root = (math.cos(a) * 0.05, -0.34, math.sin(a) * 0.05)
        s.add(("#5b8f86", "#6aa093", "#4d7f7b")[i % 3], 0.30, lambda p, root=root, tip=tip, a=a: leaf(p, root, tip, 0.150, 0.08, -a, 0.03))
    return s


def succulent():
    s = Scene()
    s.add("#a9b9cc", 0.45, lambda p: pot(p, (0, -0.42, 0), 0.32, 0.27, 0.10))
    s.add("#4b4a52", 0.0, lambda p: drum(p, (0, -0.24, 0), 0.29, 0.03, 0.02, axis=1))
    for ringno, (n, out, up, size) in enumerate(((8, 0.46, 0.06, 0.24), (7, 0.32, 0.24, 0.24), (5, 0.17, 0.36, 0.23))):
        for i in range(n):
            a = math.tau * i / n + ringno * 0.4
            tip = (math.cos(a) * out, up, math.sin(a) * out)
            s.add(("#6f9f95", "#84b3a5", "#9cc5b4")[ringno], 0.35, lambda p, tip=tip, a=a, size=size: leaf(p, (0, -0.26, 0), tip, size, 0.05, -a, 0.05))
    return s


PICTURES = {"avatar": (figure, 640, 640, (0, -0.12, 2.36, 6.0)), "plant": (plant, 640, 760, (0, -0.07, 1.92, 6.0)), "succulent": (succulent, 520, 440, (0, -0.12, 1.24, 6.0))}


def main():
    quick = "--quick" in sys.argv
    which = [a for a in sys.argv[1:] if not a.startswith("--")] or list(PICTURES)
    OUT.mkdir(parents=True, exist_ok=True)
    for name in which:
        make, w, h, view = PICTURES[name]
        img = render(make, w // 2 if quick else w, h // 2 if quick else h, view, 1 if quick else 2)
        img.save(OUT / f"{name}.png", optimize=True)
        print("drawn:", name, img.size, flush=True)


if __name__ == "__main__":
    main()
