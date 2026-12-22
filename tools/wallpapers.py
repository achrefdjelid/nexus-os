#!/usr/bin/env python3
"""Paints the landscape wallpapers: mountain ranges fading into haze under a plain sky, and two quiet plain ones.

    tools/wallpapers.py [NAME…]     writes data/wallpapers/NAME.jpg
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "data/wallpapers"
W, H, OVER = 2560, 1440, 1


def rgb(c):
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], float) / 255


def ramp(stops, t):
    """Colour along a list of (place, colour)."""
    at = [p for p, _c in stops]
    cols = np.array([rgb(c) for _p, c in stops])
    return np.stack([np.interp(t, at, cols[:, k]) for k in range(3)], -1)


def ridge(rng, n, rough, start):
    """One skyline between 0 and 1: midpoint displacement, which gives slopes and peaks like eroded rock."""
    size = 2 ** int(np.ceil(np.log2(n)))
    y = np.zeros(size + 1)
    step, amp = size // start, 1.0
    y[::step] = rng.uniform(-1, 1, start + 1)
    while step > 1:
        half = step // 2
        y[half::step] = (y[:-1:step] + y[step::step]) / 2 + rng.uniform(-amp, amp, len(y[half::step])) * 0.62
        amp *= rough
        step = half
    y = y[:n]
    return (y - y.min()) / (y.max() - y.min())


def mountains(seed, sky, near, far, sun=None, stars=0, layers=7, horizon=0.46):
    rng = np.random.default_rng(seed)
    w, h = W * OVER, H * OVER
    v = np.linspace(0, 1, h)[:, None]
    img = np.repeat(ramp(sky, v[:, 0])[:, None, :], w, 1).astype(np.float32)
    if stars:
        for x, y, b in zip(rng.integers(0, w, stars), (rng.power(0.8, stars) * h * 0.42).astype(int), rng.uniform(0.15, 0.75, stars)):
            img[y, x] += b
    if sun:
        sx, sy, r, colour, glow = sun
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = np.hypot(xx - sx * w, yy - sy * h) / h
        img += (glow * np.exp(-(d / 0.30) ** 1.2))[..., None] * rgb(colour).astype(np.float32)
        if r:
            m = np.clip((r - d) * h / 1.5, 0, 1)[..., None]
            img = img * (1 - m) + rgb(colour).astype(np.float32) * m
    a, b = rgb(far), rgb(near)
    for i in range(layers):
        t = i / (layers - 1)
        base = horizon + (1.0 - horizon) * t ** 1.15 * 0.92
        height = 0.13 + 0.10 * t
        line = (base - (ridge(rng, w, 0.50 + 0.03 * (1 - t), 4 if i < 4 else 8) - 0.35) * height) * h
        depth = np.arange(h)[:, None] - line[None, :]
        cover = np.clip(depth + 0.5, 0, 1)[..., None].astype(np.float32)
        colour = a + (b - a) * t ** 0.85
        haze = np.exp(-np.clip(depth, 0, None) / (h * (0.16 - 0.05 * t)))[..., None]        # clear at the crest, misty at the foot
        body = colour * haze + (colour * 0.55 + a * 0.45 * (1 - 0.75 * t) + colour * 0.45 * 0.75 * t) * (1 - haze)
        img = img * (1 - cover) + body.astype(np.float32) * cover
    return img


def plain(top, foot, light, at=(0.7, 0.2)):
    yy, xx = np.mgrid[0:H * OVER, 0:W * OVER].astype(np.float32)
    u, v = xx / (W * OVER), yy / (H * OVER)
    img = ramp([(0, top), (1, foot)], np.clip(v * 0.8 + u * 0.2, 0, 1)).astype(np.float32)
    d = np.hypot((u - at[0]) * 1.6, v - at[1])
    return img + (0.16 * np.exp(-(d / 0.6) ** 2))[..., None] * rgb(light).astype(np.float32)


WALLS = {
    "ridge-night": lambda: mountains(21, [(0, "#0b1020"), (0.3, "#1c2547"), (0.52, "#4a4a80")], "#090c17", "#4d5087", sun=(0.70, 0.17, 0.028, "#f3efe2", 0.13), stars=520),
    "ridge-dusk": lambda: mountains(8, [(0, "#23284f"), (0.25, "#6c4a77"), (0.42, "#d9785f"), (0.55, "#f6b77a")], "#150f20", "#b3677a", sun=(0.32, 0.44, 0.0, "#ffcf8a", 0.42)),
    "ridge-dawn": lambda: mountains(34, [(0, "#8fbbe0"), (0.3, "#c6dcee"), (0.55, "#f7e9d8")], "#35506b", "#b4c8da", sun=(0.66, 0.36, 0.0, "#fff1cf", 0.32)),
    "ridge-forest": lambda: mountains(55, [(0, "#a9c5c6"), (0.35, "#d3e0da"), (0.55, "#eef1e4")], "#122a26", "#9dbab2", sun=(0.4, 0.3, 0.0, "#fff8e0", 0.20), layers=8),
    "plain-graphite": lambda: plain("#2b303a", "#14171d", "#8fa3c4"),
    "plain-mist": lambda: plain("#e9edf3", "#c5cedb", "#ffffff"),
}


def main():
    for name in sys.argv[1:] or WALLS:
        img = np.clip(WALLS[name](), 0, 1)
        img += np.random.default_rng(1).normal(0, 0.006, img.shape[:2])[..., None]                 # a trace of grain, so that skies show no bands
        pic = Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype("uint8")).resize((W, H), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.2, 40, 2))
        pic.save(OUT / f"{name}.jpg", quality=88, optimize=True, progressive=True)


if __name__ == "__main__":
    main()
