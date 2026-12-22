#!/usr/bin/env python3
"""The wallpapers of the slate look: large soft slabs on a wall, a shelf and a few plants, by day, at dusk and by night.

The room is measured once (which part is where, and how the light falls); the variants are that measurement in other colours.

    terrace.py [--quick]        writes data/wallpapers/terrace-{day,night,dusk,mist}.jpg"""
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

import clay
from clay import F, Scene, ball, drum, leaf, pot, unit

OUT = Path(__file__).resolve().parents[1] / "data/wallpapers"
W, H = 2560, 1440
AWAY = 9.0
clay.SOFT = 3.4


def slab(p, x0, y0, x1, y1, r, z, soft=0.05):
    """A rounded slab between two corners that stands out of the wall by z."""
    q = np.abs(p[:, :2] - F(((x0 + x1) / 2, (y0 + y1) / 2))) - F(((x1 - x0) / 2 - r, (y1 - y0) / 2 - r))
    flat = np.minimum(np.maximum(q[:, 0], q[:, 1]), 0) + np.sqrt((np.maximum(q, 0) ** 2).sum(-1)) - r + soft
    deep = np.abs(p[:, 2]) - z + soft
    return np.minimum(np.maximum(flat, deep), 0) + np.sqrt(np.maximum(flat, 0) ** 2 + np.maximum(deep, 0) ** 2) - soft


NAMES: list[str] = []


def room():
    s, names = Scene(), []

    def add(name, shine, fn, within=None):
        names.append(name)
        s.add("#808080", shine, fn, within)
    add("wall", 0.05, lambda p: p[:, 2] + 0.02)
    for name, box_ in (("slab1", (-2.6, 0.30, -1.02, 1.6, 0.34, 0.20)), ("slab2", (-2.9, -0.36, -1.30, 0.62, 0.30, 0.34)), ("slab3", (-2.4, -1.9, -0.98, -0.44, 0.34, 0.52)),
                       ("slab4", (-2.9, -2.2, -1.42, -0.70, 0.26, 0.66)), ("slab5", (1.14, 0.46, 2.8, 1.9, 0.30, 0.40)), ("slab6", (1.22, -2.2, 2.9, -0.42, 0.34, 0.46)),
                       ("slab7", (-0.62, -2.5, 0.90, -0.90, 0.36, 0.16)), ("slab8", (0.46, 0.86, 1.02, 2.4, 0.24, 0.14)), ("shelf", (1.02, -0.165, 2.6, -0.120, 0.02, 0.62))):
        add(name, 0.06, lambda p, b=box_: slab(p, *b, **({"soft": 0.02} if name == "shelf" else {})))

    def plant(at, size, leaves, tall, seed, tone):
        x, y, z = at
        c = F(at)
        rng = np.random.default_rng(seed)
        inner = lambda fn: (lambda p: fn((p - c) / size) * size)          # noqa: E731
        add("pot", 0.45, inner(lambda p: pot(p, (0, 0.34, 0), 0.32, 0.34, 0.08)), ((x, y + 0.34 * size, z), 0.62 * size))
        add("soil", 0.0, inner(lambda p: drum(p, (0, 0.58, 0), 0.29, 0.03, 0.02, axis=1)), ((x, y + 0.58 * size, z), 0.34 * size))
        for i in range(leaves):
            a, t = i * 2.399 + seed, i / (leaves - 1)
            out = (0.20 + 0.52 * t)
            tip = (math.cos(a) * out, 0.62 + tall * (1 - 0.70 * t ** 1.2) + rng.uniform(-0.04, 0.04), math.sin(a) * out * 0.8)
            root = (math.cos(a) * 0.05, 0.56, math.sin(a) * 0.05)
            m = [(p + q) / 2 for p, q in zip(root, tip)]
            half = math.dist(root, tip) / 2 + 0.14
            add(tone[i % len(tone)], 0.28, inner(lambda p, root=root, tip=tip, a=a: leaf(p, root, tip, 0.155, 0.10, -a, 0.03)), ((x + m[0] * size, y + m[1] * size, z + m[2] * size), half * size))
    plant((-1.16, -0.44, 0.26), 0.36, 13, 1.02, 3, ("leaf1", "leaf2", "leaf3"))
    plant((1.44, -0.120, 0.36), 0.30, 15, 0.74, 5, ("leaf2", "leaf3", "leaf1"))
    plant((1.18, -0.120, 0.40), 0.185, 11, 0.52, 9, ("leaf3", "leaf2"))
    NAMES[:] = names
    return s


SCENE = None


def measure(xy):
    """Trace pixels given as (column, row) and tell how they are lit."""
    global SCENE
    SCENE = SCENE or room()
    x, y = (xy[:, 0] / W - 0.5) * 2 * W / H, (0.5 - xy[:, 1] / H) * 2
    d = unit(np.stack([x, y, np.full(len(x), -AWAY, F)], -1))
    o = np.broadcast_to(F((0, 0, AWAY)), d.shape) + d * F(AWAY - 1.6)
    t, _hit = clay.march(SCENE, o, d, 2.4, 70)
    p = o + d * t[:, None]
    p[:, 2] = np.maximum(p[:, 2], -0.02)
    return clay.lights(SCENE, p.astype(F), d)


def trace(xy, pool, chunk=40000):
    return np.concatenate(list(pool.map(measure, [xy[i:i + chunk] for i in range(0, len(xy), chunk)])))


# colours: (wall, slabs, shelf, pots, soil, leaves), the lamps and a wash of light over the whole
LOOKS = {
    "day": (dict(wall="#7d93a8", slab1="#8488a8", slab2="#7d92a8", slab3="#838fac", slab4="#8a89ab", slab5="#8ba2b6", slab6="#7690a6", slab7="#778da3", slab8="#758a9f", shelf="#7f97ac",
                 pot="#8399ae", soil="#414a55", leaf1="#5d8a83", leaf2="#719c90", leaf3="#4b7776"), ((1.16, 1.13, 1.08), (0.27, 0.30, 0.35), (0.38, 0.41, 0.46), (0.08, 0.09, 0.13))),
    "night": (dict(wall="#2c3e53", slab1="#3b4060", slab2="#31455b", slab3="#364360", slab4="#3f4263", slab5="#35506a", slab6="#2b4359", slab7="#2f4359", slab8="#2d4055", shelf="#36506a",
                   pot="#455c74", soil="#171d25", leaf1="#325c59", leaf2="#446f67", leaf3="#264a49"), ((1.06, 1.08, 1.16), (0.18, 0.22, 0.30), (0.24, 0.28, 0.37), (0.10, 0.13, 0.20))),
    "dusk": (dict(wall="#7a6250", slab1="#7f5f55", slab2="#836a55", slab3="#8c7058", slab4="#7a5953", slab5="#9a8062", slab6="#8d7055", slab7="#7d6450", slab8="#775d4b", shelf="#93785b",
                  pot="#b09d86", soil="#33261f", leaf1="#747f5b", leaf2="#89936a", leaf3="#5f6c4d"), ((1.30, 1.10, 0.86), (0.28, 0.22, 0.20), (0.32, 0.27, 0.26), (0.13, 0.09, 0.09))),
    "mist": (dict(wall="#bac6d2", slab1="#bdc1d4", slab2="#bac8d4", slab3="#c1cad7", slab4="#bebfd4", slab5="#c4d1dc", slab6="#b5c5d2", slab7="#b9c5d2", slab8="#b6c2cf", shelf="#bfccd8",
                  pot="#d6dfe7", soil="#5d6670", leaf1="#84aea5", leaf2="#9abfb2", leaf3="#739e99"), ((1.16, 1.13, 1.08), (0.26, 0.28, 0.33), (0.38, 0.41, 0.45), (0.06, 0.08, 0.11))),
}


def tone(c):
    """Only the display's curve, with a soft shoulder: these pictures should have the colours that were chosen."""
    c = np.maximum(c, 0)
    return np.where(c < 0.8, c, 0.8 + 0.2 * (1 - np.exp(-(c - 0.8) / 0.2))) ** (1 / 2.2)


def paint(g, look):
    tones, lamps = LOOKS[look]
    base = np.stack([F([int(tones[n][i:i + 2], 16) / 255 for i in (1, 3, 5)]) ** 2.2 for n in NAMES])
    shine = F([0.45 if n == "pot" else 0.28 if n.startswith("leaf") else 0.05 for n in NAMES])
    return clay.colours(g, base, shine, lamps)


def main():
    global W, H
    quick = "--quick" in sys.argv
    if quick:
        W, H = 960, 540
    room()
    ys, xs = np.mgrid[0:H, 0:W].astype(F)
    xy = np.stack([xs.ravel() + 0.5, ys.ravel() + 0.5], -1)
    with ProcessPoolExecutor(3) as pool:
        g = trace(xy, pool)
        flat = tone(paint(g, "day")).mean(-1).reshape(H, W)
        ident = g[:, 0].reshape(H, W)
        edge = np.zeros((H, W), bool)
        for axis in (0, 1):
            step = (np.abs(np.diff(flat, axis=axis)) > 0.030) | (np.diff(ident, axis=axis) != 0)
            a, b = [slice(None)] * 2, [slice(None)] * 2
            a[axis], b[axis] = slice(None, -1), slice(1, None)
            edge[tuple(a)] |= step
            edge[tuple(b)] |= step
        at = np.flatnonzero(edge)
        print(f"{len(at)} edge pixels", flush=True)
        spots = [(-0.375, -0.125), (-0.125, 0.375), (0.125, -0.375), (0.375, 0.125)]
        more = [trace(xy[at] + F(s), pool) for s in spots]
    for look in LOOKS:
        img = tone(paint(g, look))
        img[at] = sum(tone(paint(m, look)) for m in more) / len(more)
        img = img.reshape(H, W, 3)
        img += np.random.default_rng(1).normal(0, 0.0035, (H, W, 1)).astype(F)          # a trace of grain, so that soft shades show no bands
        Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)).save(OUT / f"terrace-{look}.jpg", quality=92, subsampling=0, optimize=True)
        print("painted:", look, flush=True)


# The processes that trace need the size chosen above.
if __name__ == "__main__":
    main()
elif "--quick" in sys.argv:
    W, H = 960, 540
