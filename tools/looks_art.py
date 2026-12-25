#!/usr/bin/env python3
"""The wallpapers of the templates (ashref.core.looks), one for the day and one for the night each. Everything is computed or drawn
here; no photograph and no other picture goes into them. Needs numpy, pycairo and Pillow.

    looks_art.py [clear aurora clay ember atelier denim haven monolith onyx liquid] [--quick]"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "data/wallpapers"
W, H = 2560, 1440
F = np.float32


def rgb(h):
    return F([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])


def grid():
    """Coordinates in units of the picture's height, from the middle."""
    y, x = np.mgrid[0:H, 0:W].astype(F)
    return (x + 0.5 - W / 2) / H, (y + 0.5 - H / 2) / H


def smooth(a, b, v):
    t = np.clip((v - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def bell(v, s):
    return np.exp(-(v / s) ** 2)


def mix(img, color, a):
    return img + (color - img) * a[..., None]


def ramp(stops, t):
    """A gradient through colours given as (position, colour)."""
    at = [p for p, _c in stops]
    cols = np.stack([rgb(c) for _p, c in stops])
    return np.stack([np.interp(t, at, cols[:, i]) for i in range(3)], -1).astype(F)


def pill(x, y, cx, cy, w, h, r):
    """Distance to a rounded box, negative inside, and how far up or down its edge faces."""
    qx, qy = np.abs(x - cx) - (w / 2 - r), np.abs(y - cy) - (h / 2 - r)
    d = np.minimum(np.maximum(qx, qy), 0) + np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) - r
    ny = np.where(qy > 0, qy / np.maximum(np.hypot(np.maximum(qx, 0), qy), 1e-4), 0) * np.sign(y - cy)
    return d, ny


def noise(seed, cells, octaves=4):
    """Soft clouds between 0 and 1."""
    rng, out, amp, total = np.random.default_rng(seed), np.zeros((H, W), F), 1.0, 0.0
    for o in range(octaves):
        n = cells * 2 ** o
        small = Image.fromarray(rng.random((max(2, n * H // W + 2), n + 2)).astype(F))
        out += np.asarray(small.resize((W, H), Image.BICUBIC)) * amp
        total += amp
        amp *= 0.5
    return out / total


def save(name, img, grain=0.004):
    img = img + np.random.default_rng(1).normal(0, grain, (H, W, 1)).astype(F)
    Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)).save(OUT / f"{name}.jpg", quality=91, subsampling=0, optimize=True)
    print("drawn:", name, flush=True)


# -- 1 and 2: pieces of glass lying on a pale table
def glass(ground, pieces, night, turn=-0.30):
    x, y = grid()
    img = ramp(ground, np.clip(0.5 + x * 0.32 + y * 0.55, 0, 1))
    u, v = x * math.cos(turn) + y * math.sin(turn), -x * math.sin(turn) + y * math.cos(turn)
    for cx, cy, w, h, r, color, body in pieces:
        d, ny = pill(u, v, cx, cy, w, h, r)
        fall, _ = pill(u, v, cx + 0.006, cy + 0.030, w, h, r)
        tint = rgb(color)
        shade = np.clip(np.exp(-np.maximum(fall, 0) / 0.034), 0, 1) * smooth(-0.002, 0.004, d)
        img = img * (1 - (0.42 if night else 0.17) * shade[..., None])                                              # its shadow
        img = mix(img, tint, bell(np.maximum(fall - 0.012, 0), 0.040) * smooth(-0.002, 0.004, d) * (0.20 + 0.55 * body) * (0.55 if night else 0.75))   # the light that came through it
        inside = 1 - smooth(-0.0012, 0.0012, d)
        deep = np.clip(-d / r, 0, 1)
        slope = (v - cy) / h + 0.5
        img = mix(img, tint, inside * np.clip(body * (0.72 + 0.28 * slope) + 0.30 * (1 - deep) ** 3, 0, 0.94))
        img = mix(img, F([1, 1, 1]), inside * (0.10 if night else 0.24) * (1 - smooth(0.0, 0.55, slope)))
        lit = 0.38 + 0.62 * np.abs(ny)
        img = mix(img, F([1, 1, 1]), bell(d + 0.0040, 0.0020) * lit * (0.62 if night else 0.95))                    # the bright rim
        img = mix(img, F([1, 1, 1]), bell(d + 0.0150, 0.0060) * np.clip(ny, 0, 1) * (0.26 if night else 0.62))       # and its echo inside
        img = img * (1 - (bell(d + 0.0088, 0.0024) * lit * (0.20 if night else 0.10))[..., None])
    return img


CLEAR = [(-0.78, -0.42, 0.98, 0.30, 0.15, 0, 0.10), (0.30, -0.56, 0.72, 0.26, 0.13, 1, 0.80), (0.98, -0.30, 0.44, 0.24, 0.12, 0, 0.12), (-0.98, 0.04, 0.42, 0.30, 0.15, 0, 0.14),
         (-0.34, -0.02, 0.62, 0.30, 0.15, 1, 0.34), (0.44, -0.02, 0.74, 0.30, 0.15, 0, 0.12), (1.12, 0.10, 0.36, 0.36, 0.18, 1, 0.62), (-0.66, 0.46, 0.92, 0.34, 0.17, 0, 0.10),
         (0.16, 0.42, 0.34, 0.34, 0.17, 0, 0.34), (0.78, 0.48, 0.66, 0.28, 0.14, 0, 0.12), (0.20, 0.86, 1.0, 0.30, 0.15, 1, 0.30), (-0.1, -0.92, 0.9, 0.30, 0.15, 0, 0.12)]


def clear():
    for night in (False, True):
        tones = ("#31363e", "#4f7db8") if night else ("#eef0f3", "#7fa9df")
        ground = [(0, "#2a2d33"), (0.5, "#1f2126"), (1, "#15171a")] if night else [(0, "#e4e5e7"), (0.5, "#d5d6d8"), (1, "#c3c4c7")]
        save(f"clear-{'night' if night else 'day'}", glass(ground, [(*p[:5], tones[p[5]], p[6]) for p in CLEAR], night))


AURORA = [(-0.86, -0.44, 0.86, 0.28, 0.14, 0, 0.66), (0.16, -0.50, 0.80, 0.28, 0.14, 1, 0.72), (0.86, -0.42, 0.28, 0.28, 0.14, 2, 0.46), (-1.06, 0.0, 0.28, 0.28, 0.14, 3, 0.20),
          (-0.46, -0.06, 0.70, 0.30, 0.15, 2, 0.44), (0.24, -0.06, 0.30, 0.30, 0.15, 0, 0.44), (0.88, 0.02, 0.76, 0.32, 0.16, 3, 0.22), (-0.74, 0.40, 0.90, 0.32, 0.16, 1, 0.42),
          (0.02, 0.38, 0.32, 0.32, 0.16, 3, 0.22), (0.62, 0.44, 0.68, 0.30, 0.15, 0, 0.60), (-0.28, 0.84, 0.72, 0.30, 0.15, 2, 0.50), (0.62, 0.90, 0.8, 0.32, 0.16, 1, 0.6), (-0.4, -0.90, 0.9, 0.3, 0.15, 3, 0.2)]


def aurora():
    for night in (False, True):
        tones = ("#3f8574", "#6a57c4", "#a0604c", "#48435e") if night else ("#b2e6d5", "#beb0f8", "#fbd3c4", "#f6f4fb")
        ground = [(0, "#2c283a"), (0.5, "#1f1c29"), (1, "#16141e")] if night else [(0, "#eae9ed"), (0.5, "#dddce1"), (1, "#cfcdd5")]
        save(f"aurora-{'night' if night else 'day'}", glass(ground, [(*p[:5], tones[p[5]], p[6]) for p in AURORA], night, 0.26))


# -- 3: moulded blocks on a wall
CLAY = [(-1.02, -0.50, 0.62, 0.40, 0.05, 4), (-0.32, -0.50, 0.62, 0.40, 0.05, 1), (0.38, -0.50, 0.62, 0.40, 0.05, 2), (1.08, -0.50, 0.62, 0.40, 0.05, 0), (-1.02, -0.02, 0.62, 0.40, 0.05, 2),
        (-0.42, -0.10, 0.42, 0.17, 0.085, 3), (-0.42, 0.10, 0.42, 0.17, 0.085, 4), (0.06, 0.0, 0.34, 0.34, 0.17, 0), (0.66, -0.10, 0.66, 0.17, 0.085, 4), (0.55, 0.10, 0.42, 0.17, 0.085, 1), (0.89, 0.10, 0.20, 0.17, 0.085, 3),
        (1.22, 0.0, 0.34, 0.38, 0.05, 1), (-1.12, 0.48, 0.42, 0.44, 0.05, 1), (-0.50, 0.48, 0.70, 0.44, 0.05, 4), (0.18, 0.48, 0.54, 0.44, 0.05, 0), (0.92, 0.48, 0.82, 0.44, 0.05, 2)]


def clay():
    for night in (False, True):
        tones = ("#4c6353", "#5f6f64", "#435a64", "#665b7c", "#3f4341") if night else ("#86a48e", "#abbcac", "#76929e", "#aa9cc4", "#dedbd5")
        x, y = grid()
        img = ramp([(0, "#343735"), (1, "#222423")] if night else [(0, "#c6c2bb"), (1, "#aca8a1")], np.clip(0.5 + x * 0.25 + y * 0.6, 0, 1))
        foot = 0.030
        whole, across, down = img, x, y
        for cx, cy, w, h, r, k in CLAY:
            rows = slice(max(0, int((cy - h / 2 - 0.16 + 0.5) * H)), max(0, int((cy + h / 2 + 0.24 + 0.5) * H)))      # only the part it changes
            cols = slice(max(0, int((cx - w / 2 - 0.20) * H + W / 2)), max(0, int((cx + w / 2 + 0.22) * H + W / 2)))
            img, x, y = whole[rows, cols], across[rows, cols], down[rows, cols]
            if not img.size:
                continue
            color = rgb(tones[k])
            fall, _ = pill(x, y, cx + 0.014, cy + foot + 0.030, w, h, r)
            img = img * (1 - (0.46 if night else 0.30) * np.exp(-np.maximum(fall, 0) / 0.030)[..., None])
            for step in np.linspace(foot, 0.002, 9):                                                               # the foot, darkest at the wall
                d, _ = pill(x, y, cx, cy + step, w, h, r)
                img = mix(img, color * F(0.56 + 0.16 * (1 - step / foot)), 1 - smooth(-0.0008, 0.0008, d))
            d, ny = pill(x, y, cx, cy, w, h, r)
            inside = 1 - smooth(-0.0008, 0.0008, d)
            face = color * (1.05 - 0.12 * ((y - cy) / h + 0.5))[..., None]
            img = img + (face - img) * inside[..., None]
            img = mix(img, F([1, 1, 1]), inside * bell(d + 0.0030, 0.0036) * np.clip(-ny, 0, 1) * (0.26 if night else 0.55))
            img = img * (1 - (inside * bell(d + 0.004, 0.006) * np.clip(ny, 0, 1) * 0.20)[..., None])
            whole[rows, cols] = img
        img, x, y = whole, across, down
        save(f"clay-{'night' if night else 'day'}", img)


# -- 4: a warm lamp in a dark room, out of focus
def tube(x, y):
    """Distance to the lamp: a line that comes down, turns and runs off to the left."""
    turn, r = (0.52, 0.20), 0.19
    down = np.where(y < turn[1], np.abs(x - (turn[0] + r)), np.hypot(x - (turn[0] + r), y - turn[1]))
    a = np.abs(np.hypot(x - turn[0], y - turn[1]) - r)
    corner = np.where((x > turn[0]) & (y > turn[1]), a, 9.0)
    along = np.where(x < turn[0], np.abs(y - (turn[1] + r)), 9.0)
    return np.minimum(np.minimum(down, corner), along)


def ember():
    x, y = grid()
    haze = noise(4, 5, 3)
    for night in (False, True):
        if night:
            img = ramp([(0, "#2a1a13"), (0.35, "#5a3c2d"), (0.7, "#4c2f22"), (1, "#23140d")], np.clip(0.42 + x * 0.12 + y * 0.72 + (haze - 0.5) * 0.35, 0, 1))
        else:
            img = ramp([(0, "#f3e4d8"), (0.45, "#ecd2c0"), (1, "#d9b49c")], np.clip(0.42 + x * 0.12 + y * 0.72 + (haze - 0.5) * 0.35, 0, 1))

        def spot(color, cx, cy, sx, sy, a):
            nonlocal img
            img = mix(img, rgb(color), np.exp(-(np.abs((x - cx) / sx) ** 2.6 + np.abs((y - cy) / sy) ** 2.6)) * a)
        k = 1.0 if night else 0.62
        spot("#3f7f84" if night else "#a9cfcb", -0.92, -0.16, 0.17, 0.24, 0.75 * k)
        spot("#1b120e" if night else "#c9a088", -0.80, 0.26, 0.34, 0.12, 0.85 * k)
        spot("#8a5b42" if night else "#f8e8dc", -0.28, -0.30, 0.42, 0.22, 0.55 * k)
        spot("#20130d" if night else "#d0a68c", 0.10, 0.44, 0.60, 0.14, 0.80 * k)
        spot("#b06a3e" if night else "#ffd9b8", 0.38, -0.10, 0.18, 0.50, 0.50 * k)
        spot("#d3a07c" if night else "#fff1e4", -0.10, 0.10, 0.10, 0.12, 0.28 * k)
        for at, s, a in ((0.0, 1.0, 1.0), (-0.30, 0.55, 0.34)):                                                      # the lamp and, further back, another
            d = tube((x - at * 0.62) / s, (y + (1 - s) * 0.18) / s) * s
            if night:
                img = img + rgb("#ff7a1f") * (np.exp(-d / 0.16) * 0.44 * a)[..., None] + rgb("#ff9a3c") * (np.exp(-d / 0.045) * 0.50 * a)[..., None]
                img = mix(img, rgb("#ffe2a8"), np.clip(bell(d, 0.0150 if s == 1 else 0.016) * a, 0, 1) * 0.96)
            else:
                img = mix(img, rgb("#ffb27a"), np.exp(-d / 0.13) * 0.62 * a)
                img = mix(img, rgb("#fff4e2"), bell(d, 0.0165 if s == 1 else 0.017) * a)
        img = np.asarray(Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(H / 360)), F) / 255
        save(f"ember-{'night' if night else 'day'}", img, 0.006)


# -- 8 to 12: shapes that stand out of a sheet or are pressed into it. The light comes from the upper left.
def boxed(cx, cy, w, h, r):
    return lambda x, y: pill(x, y, cx, cy, w, h, r)[0]


def disc(cx, cy, r):
    return lambda x, y: np.hypot(x - cx, y - cy) - r


def stand(img, x, y, shape, top, low, night, deep=0.020, dark="#000000"):
    """A body on the sheet: a shadow to the lower right, light on the other side, a lit edge."""
    d = shape(x, y)
    out = smooth(-0.001, 0.001, d)
    img = mix(img, rgb(dark), np.exp(-np.maximum(shape(x - deep, y - deep * 1.2), 0) / (deep * 1.1)) * out * (0.52 if night else 0.30))
    img = mix(img, F([1, 1, 1]), np.exp(-np.maximum(shape(x + deep * 0.8, y + deep * 0.8), 0) / (deep * 0.8)) * out * (0.055 if night else 0.72))
    size = max(0.05, float(np.ptp(x[0][d[H // 2] < 0])) if (d[H // 2] < 0).any() else 0.3)
    body = ramp([(0, top), (1, low)], np.clip(0.5 + (x + y - (shape.at if hasattr(shape, "at") else 0)) / size * 0.5, 0, 1))
    img = img + (body - img) * (1 - out)[..., None]
    return mix(img, F([1, 1, 1]), bell(d + 0.0016, 0.0012) * np.clip(shape(x + 0.004, y + 0.004) < shape(x - 0.004, y - 0.004), 0, 1) * (0.20 if night else 0.85))


def press(img, x, y, shape, color, night, deep=0.018, dark="#000000"):
    """A hollow: its upper left edge throws a shadow into it."""
    d = shape(x, y)
    inside = 1 - smooth(-0.001, 0.001, d)
    img = img + (rgb(color) - img) * inside[..., None]
    img = mix(img, rgb(dark), inside * smooth(-deep * 1.5, deep * 0.9, shape(x - deep, y - deep * 1.1)) * (0.55 if night else 0.36))
    return mix(img, F([1, 1, 1]), inside * smooth(-deep * 1.2, deep * 0.9, shape(x + deep * 0.8, y + deep * 0.8)) * (0.09 if night else 0.75))


# -- 8: a plaster wall in the light of a window
def atelier():
    x, y = grid()
    for night in (True, False):
        img = ramp([(0, "#333334"), (1, "#1d1d1e")] if night else [(0, "#c9c9c8"), (1, "#a9a9a8")], np.clip(0.5 + x * 0.24 + y * 0.42, 0, 1))
        for shape, hollow in ((disc(0.46, -0.10, 0.27), False), (disc(0.46, -0.10, 0.205), True), (boxed(-0.44, 0.60, 0.92, 0.30, 0.075), False), (boxed(0.05, -0.60, 0.50, 0.24, 0.070), False), (disc(-0.77, -0.42, 0.135), True), (boxed(0.86, 0.36, 0.17, 0.52, 0.060), True)):
            img = press(img, x, y, shape, "#262627" if night else "#b4b4b3", night) if hollow else stand(img, x, y, shape, "#3a3a3b" if night else "#d2d2d1", "#262627" if night else "#adadac", night)
        u, v = x + y * 0.62, y - x * 0.20                       # the window: panes of light, sheared by the sun
        soft = 0.045 + 0.05 * np.clip(x + 0.4, 0, 1)
        light = np.zeros_like(x)
        for a, b in ((-0.92, -0.62), (-0.52, -0.22), (0.10, 0.34), (0.43, 0.67)):
            for c, e in ((-0.66, -0.20), (-0.11, 0.35), (0.44, 0.90)):
                light += (smooth(-1, 1, (u - a) / soft) * (1 - smooth(-1, 1, (u - b) / soft)) * smooth(-1, 1, (v - c) / soft) * (1 - smooth(-1, 1, (v - e) / soft)))
        leaf = noise(31, 9, 1)
        light *= 0.72 + 0.28 * smooth(0.35, 0.62, leaf)          # something moves in front of it
        img = img * (1 + (0.75 if night else 0.30) * light[..., None]) + (0.018 if night else 0.040) * light[..., None]
        save(f"atelier-{'night' if night else 'day'}", img, 0.007)


# -- 9: one pale sheet with keys pressed out of it, and denim blue
def denim():
    x, y = grid()
    for night in (True, False):
        pale, low, blue, deep, ink = ("#2a364c", "#212b3e", "#5a78a8", "#43608f", "#050a16") if night else ("#e2e9f0", "#cfd8e3", "#7f9bc8", "#5f7fb2", "#2c4a80")
        img = ramp([(0, pale), (1, low)], np.clip(0.5 + x * 0.22 + y * 0.45, 0, 1))
        for kind, shape in (("up", boxed(0.50, -0.16, 0.86, 0.66, 0.17)), ("blue", boxed(0.29, -0.16, 0.34, 0.52, 0.12)), ("up", disc(0.66, -0.31, 0.105)), ("in", disc(0.66, -0.02, 0.105)),
                            ("up", boxed(-0.62, 0.30, 0.30, 0.84, 0.15)), ("up", boxed(-0.24, 0.52, 0.30, 0.84, 0.15)), ("in", boxed(0.44, 0.44, 0.86, 0.26, 0.13)), ("knob", disc(0.75, 0.44, 0.112)),
                            ("up", disc(-0.62, -0.38, 0.14)), ("in", disc(-0.24, -0.20, 0.115))):
            if kind in ("up", "knob"):
                img = stand(img, x, y, shape, blue if kind == "knob" else pale, deep if kind == "knob" else low, night, 0.022, ink)
            else:
                img = press(img, x, y, shape, deep if kind == "blue" else low, night, 0.020, ink)
        for cx, cy, full in ((-0.62, 0.30, 0.42), (-0.24, 0.52, 0.10)):      # the columns are filled from below
            d = boxed(cx, cy, 0.30, 0.84, 0.15)(x, y)
            fill = (1 - smooth(-0.001, 0.001, d)) * smooth(full - 0.001, full + 0.001, y)
            body = ramp([(0, blue), (1, deep)], np.clip((y - full) / 0.5, 0, 1))
            img = img + (body - img) * fill[..., None]
        save(f"denim-{'night' if night else 'day'}", img, 0.004)


# -- 10: white arches in a quiet house, and one warm lamp
def haven_scene(night: bool, cx: float = 0.40, lamp: bool = True, steps: bool = True):
    x, y = grid()
    if True:
        img = ramp([(0, "#33363d"), (1, "#1f2126")] if night else [(0, "#f5f5f7"), (1, "#dddfe5")], np.clip(0.45 + x * 0.20 + y * 0.5, 0, 1))
        dark = "#000000" if night else "#5b6178"
        for i in range(4):                                     # an arch in an arch
            w, top = 1.12 - i * 0.22, -0.40 + i * 0.105
            shape = boxed(cx, top + 0.9, w, 1.8, w / 2)
            a, b = (("#363941", "#25282d"), ("#30333a", "#212328"))[i % 2] if night else (("#f4f4f7", "#e0e2e8"), ("#ebecf0", "#d5d8df"))[i % 2]
            img = stand(img, x, y, shape, a, b, night, 0.024, dark) if i % 2 == 0 else press(img, x, y, shape, a, night, 0.026, dark)
        d = disc(cx, 0.10, 0.115)(x, y)
        img = mix(img, rgb("#ffab2e"), np.exp(-np.maximum(d, 0) / (0.17 if night else 0.11)) * (0.62 if night else 0.42))
        ball = ramp([(0, "#fff0cf"), (0.45, "#ffc55a"), (1, "#f09a18")], np.clip(np.hypot(x - cx + 0.035, y - 0.055) / 0.17, 0, 1))
        if lamp:
            img = img + (ball - img) * (1 - smooth(-0.001, 0.001, d))[..., None]
        for sx, sy, w, h in ((-0.62, 0.66, 0.62, 0.50), (-0.86, 0.50, 0.40, 0.50)) if steps else ():       # steps at the left
            img = stand(img, x, y, boxed(sx, sy, w, h, 0.045), "#373a42" if night else "#f8f8fa", "#26292e" if night else "#dfe1e8", night, 0.022, dark)
        img = mix(img, rgb("#ffb84a"), np.exp(-((x - cx) ** 2 / 0.9 + (y - 0.75) ** 2 / 0.05)) * (0.16 if night else 0.10))
    return img


def haven():
    for night in (True, False):
        save(f"haven-{'night' if night else 'day'}", haven_scene(night), 0.004)


def boot():
    """The scene of the boot screen and the boot menu: Haven at night. While the system starts, the arch stands in the middle and the logo
    takes the place of the lamp (data/plymouth/ashref.script); in the menu the lamp burns at the right and the entries are at the left."""
    global W, H
    keep, (W, H) = (W, H), (1920, 1080)
    for path, scene in (("plymouth/scene.png", haven_scene(True, 0.0, lamp=False, steps=False)), ("grub/background.png", haven_scene(True))):
        wave = (np.random.default_rng(5).random(scene.shape[:2]) - 0.5)[..., None] / 255                # just enough to keep the dark slopes from showing steps
        img = Image.fromarray((np.clip(scene + wave, 0, 1) * 255 + 0.5).astype(np.uint8))
        img.save(OUT.parent / path, optimize=True)
    W, H = keep


# -- 11: slabs that stand in the dark
def monolith():
    x, y = grid()
    for night in (True, False):
        img = ramp([(0, "#15153a"), (0.5, "#0b0b22"), (1, "#050512")] if night else [(0, "#20205a"), (0.5, "#101030"), (1, "#080819")], np.clip(np.hypot(x - 0.45, y + 0.05) / 1.15, 0, 1))
        glow = np.exp(-((x - 0.50) ** 2 + (y - 0.05) ** 2) / 0.22)
        img = mix(img, rgb("#2f35f0"), glow * (0.34 if night else 0.40))
        u, v = x - 0.44, y + (x - 0.44) * 0.20                      # seen from the side: lines rise to the right
        k = 1 + u * 0.30
        u, v = u / k, v / k
        white, black, blue = (("#2b2b56", "#1f1f42", "#0c0c1e") if night else ("#ffffff", "#e9e9f6", "#8f8fb4")), (("#ffffff", "#dcdcee", "#7d7da0") if night else ("#14142c", "#050510", "#4a4a68")), ("#4a50ff", "#2a30ea", "#14177c")
        rows = [(-0.60, white, 0.00, 0.62), (-0.44, black, -0.035, 0.66), (-0.28, white, 0.00, 0.62), (-0.12, white, 0.02, 0.62), (0.04, blue, -0.045, 0.68), (0.20, white, 0.01, 0.62), (0.36, white, 0.0, 0.62), (0.52, white, 0.0, 0.62)]
        for cy, (top, low, side), left, wide in rows:
            for i in range(5):                                    # the tab behind it
                d = pill(u, v, left + wide / 2 + 0.055 + i * 0.004, cy + i * 0.003, 0.14, 0.094, 0.030)[0]
                c = rgb(side if i else ("#1a1a38" if night else "#c9c9dd"))
                img = img + (c - img) * (1 - smooth(-0.001, 0.001, d))[..., None]
        for cy, (top, low, side), left, wide in rows:
            fall = pill(u, v, left + 0.040, cy + 0.060, wide, 0.125, 0.036)[0]
            img = mix(img, rgb("#010108"), np.exp(-np.maximum(fall, 0) / 0.030) * 0.62)
            for i in range(14, 0, -1):
                d = pill(u, v, left + i * 0.0022, cy + i * 0.0022, wide, 0.125, 0.036)[0]
                img = img + (rgb(side) - img) * (1 - smooth(-0.001, 0.001, d))[..., None]
            d = pill(u, v, left, cy, wide, 0.125, 0.036)[0]
            body = ramp([(0, top), (1, low)], np.clip((v - cy) / 0.125 + 0.5 - (u - left) * 0.2, 0, 1))
            img = img + (body - img) * (1 - smooth(-0.001, 0.001, d))[..., None]
            img = mix(img, F([1, 1, 1]), bell(d + 0.0018, 0.0012) * (0.25 if night else 0.6))
        save(f"monolith-{'night' if night else 'day'}", img, 0.005)


# -- 12: lenses of glass before a blue haze
def onyx():
    x, y = grid()
    haze = noise(23, 3, 1)
    for night in (True, False):
        stops = [(0, "#070a1c"), (0.42, "#18244f"), (0.72, "#2f479a"), (1, "#5f80d8")] if night else [(0, "#2a3778"), (0.32, "#5a76c8"), (0.66, "#8ea9e8"), (1, "#c0d2f8")]
        img = ramp(stops, np.clip(0.52 + (haze - 0.5) * 1.5 + x * 0.26 - y * 0.10 - 0.34 * np.exp(-((x + 0.80) ** 2 + (y + 0.42) ** 2) / 0.16), 0, 1))
        for kind, shape, r in (("clear", boxed(0.36, -0.12, 0.60, 0.60, 0.15), 0.15), ("white", disc(0.23, -0.25, 0.108), 0.108), ("black", disc(0.49, -0.25, 0.108), 0.108), ("black", disc(0.23, 0.01, 0.108), 0.108), ("white", disc(0.49, 0.01, 0.108), 0.108),
                               ("black", boxed(0.80, 0.06, 0.215, 0.66, 0.1075), 0.1075), ("clear", disc(0.20, 0.36, 0.125), 0.125), ("white", disc(0.50, 0.36, 0.125), 0.125), ("clear", disc(-0.52, 0.42, 0.20), 0.20), ("black", disc(-0.78, 0.12, 0.085), 0.085)):
            d = shape(x, y)
            inside, out = 1 - smooth(-0.0012, 0.0012, d), smooth(-0.0012, 0.0012, d)
            up, down = shape(x, y - 0.006) - shape(x, y + 0.006), shape(x, y + 0.006) - shape(x, y - 0.006)       # which way the edge faces
            up, down = np.clip(up / 0.012, 0, 1), np.clip(down / 0.012, 0, 1)
            img = mix(img, rgb("#050a26"), np.exp(-np.maximum(shape(x, y - 0.022), 0) / 0.024) * out * (0.50 if night else 0.34))
            img = mix(img, rgb("#a9c6ff"), np.exp(-np.maximum(shape(x, y - 0.010), 0) / 0.010) * out * down * 0.30)
            if kind == "black":
                img = img + (ramp([(0, "#1a2036"), (0.5, "#07090f"), (1, "#04050b")], np.clip(-d / r, 0, 1)) - img) * (inside * 0.985)[..., None]
                img = mix(img, rgb("#5f86ff"), inside * np.exp(d / (r * 0.34)) * down * 0.75)
            elif kind == "white":
                img = mix(img, rgb("#dbe6ff"), inside * (0.80 if night else 0.86))
                img = mix(img, rgb("#7f9cf0"), inside * np.exp(d / (r * 0.26)) * down * 0.40)
            else:
                img = mix(img, rgb("#c3d4ff"), inside * (0.10 if night else 0.17))
                img = mix(img, rgb("#ffffff"), inside * np.exp(d / 0.020) * 0.30)
            shine = np.exp(-((d + r * 0.16) / (r * 0.075)) ** 2) * up ** 3
            img = mix(img, F([1, 1, 1]), inside * shine * (0.80 if kind != "clear" else 0.62))
            img = mix(img, F([1, 1, 1]), bell(d + 0.0030, 0.0018) * (0.40 + 0.50 * (up + down * 0.6)))
        save(f"onyx-{'night' if night else 'day'}", img, 0.005)


# -- 13: sheets of clear glass that flow over each other; each bends what lies under it and splits the light at its edge
def at(img, x, y):
    """The picture at other places than its own, between the pixels."""
    px, py = np.clip(x * H + W / 2 - 0.5, 0, W - 1.001), np.clip(y * H + H / 2 - 0.5, 0, H - 1.001)
    i, j = px.astype(np.int32), py.astype(np.int32)
    u, v = (px - i)[..., None], (py - j)[..., None]
    return (img[j, i] * (1 - u) + img[j, i + 1] * u) * (1 - v) + (img[j + 1, i] * (1 - u) + img[j + 1, i + 1] * u) * v


def liquid():
    x, y = grid()
    # place of the crest, height of the wave, its length, where it starts, how thick the glass is, the colour of the light it lets through
    sheets = [(-0.40, 0.17, 1.9, 0.4, 0.26, "#ffb07a"), (-0.16, 0.20, 1.5, 2.3, 0.24, "#7db4ff"), (0.06, 0.15, 2.1, 4.1, 0.22, "#ff9fc0"), (0.26, 0.18, 1.6, 5.6, 0.25, "#79d6e6"), (0.46, 0.12, 2.3, 1.2, 0.24, "#a9a0ff")]
    for night in (True, False):
        img = ramp([(0, "#2b3b56"), (0.45, "#141d2e"), (1, "#080c15")] if night else [(0, "#f1f5fa"), (0.5, "#c9d5e4"), (1, "#9fb2ca")], np.clip(0.42 + x * 0.24 + y * 0.62, 0, 1))
        for cx, cy, size, color, much in ((-0.62, -0.30, 0.34, "#5b9dff", 0.55), (0.66, 0.30, 0.36, "#ff9a62", 0.50), (0.30, -0.42, 0.26, "#c79bff", 0.40), (-0.30, 0.44, 0.30, "#4cc8dc", 0.40)):
            img = mix(img, rgb(color), np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / size ** 2) * much * (0.62 if night else 0.80))
        for crest, high, long, start, thick, color in sheets:
            wave = crest + high * np.sin(x * long * 2.1 + start) + high * 0.30 * np.sin(x * long * 4.7 + start * 1.7)
            slope = high * long * 2.1 * np.cos(x * long * 2.1 + start) + high * 0.30 * long * 4.7 * np.cos(x * long * 4.7 + start * 1.7)
            k = 1 / np.sqrt(1 + slope ** 2)
            d = (y - wave) * k                                        # how deep in the sheet, its upper edge is at 0
            low = d - thick * (0.75 + 0.25 * np.sin(x * 2.2 + start))    # its lower edge
            nx, ny = slope * k, -k                                    # towards the upper edge
            inside = smooth(-0.0010, 0.0010, d) * (1 - smooth(-0.0010, 0.0010, low))
            up, down = np.exp(-np.maximum(d, 0) / 0.030), np.exp(np.minimum(low, 0) / 0.036)
            push = 0.085 * up - 0.110 * down                          # thick at both edges: what is behind is thrown inwards there
            seen = np.stack([at(img, x - nx * push * s, y - ny * push * s)[..., c] for c, s in enumerate((0.80, 1.0, 1.22))], -1)
            fall = np.exp(-np.maximum(low, 0) / 0.050) * smooth(-0.001, 0.001, low)
            img = img * (1 - fall * (0.40 if night else 0.17))[..., None]
            img = mix(img, rgb(color), np.exp(-((low - 0.030) / 0.026) ** 2) * (0.24 if night else 0.42))      # the light that came through
            glass_ = mix(seen, F([1, 1, 1]), (0.035 if night else 0.15) + (0.10 if night else 0.24) * up)
            glass_ = mix(glass_, rgb(color), (0.10 + 0.34 * down) * (0.55 if night else 0.62))
            lit = np.clip(0.55 - nx * 0.75, 0.15, 1)
            glass_ = mix(glass_, F([1, 1, 1]), bell(d - 0.0036, 0.0022) * lit * (0.80 if night else 0.98))
            glass_ = mix(glass_, F([1, 1, 1]), bell(d - 0.020, 0.0085) * lit * (0.18 if night else 0.44))
            glass_ = mix(glass_, F([1, 1, 1]), bell(low + 0.0034, 0.0020) * (0.42 if night else 0.80))
            for n, c in enumerate(("#ff8f5a", "#ffd37a", "#7fe0d0", "#6aa6ff")):                               # the rainbow along the lower edge
                glass_ = mix(glass_, rgb(c), bell(low + 0.012 + n * 0.0052, 0.0034) * np.clip(0.35 + nx * 0.9, 0, 1) * (0.42 if night else 0.55))
            img = img + (glass_ - img) * inside[..., None]
        save(f"liquid-{'night' if night else 'day'}", img, 0.003)


if __name__ == "__main__":
    if "--quick" in sys.argv:
        W, H = 1280, 720
    every = {f.__name__: f for f in (clear, aurora, clay, ember, atelier, denim, haven, monolith, onyx, liquid, boot)}
    for name in [a for a in sys.argv[1:] if a in every] or every:
        every[name]()
