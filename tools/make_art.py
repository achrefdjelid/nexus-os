#!/usr/bin/env python3
"""Draws all NEXUS artwork: icons (SVG), wallpapers, boot splash, boot menu and installer images. Needs pycairo and Pillow.

make_art.py [icons] [wallpapers] [splash] [installer]   (the first three when nothing is named)"""
import math
import random
import sys
from pathlib import Path
from xml.etree import ElementTree

import cairo
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / "data"

# ---- the mark: three strokes meeting in one node
MARK = ('<g fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round"><path d="M{a} {d}V{b}"/><path d="M{e} {d}V{b}"/>'
        '<path d="M{a} {d}L{e} {b}"/></g><circle cx="{m}" cy="{m}" r="{r}" fill="{c}"/>')


def mark(size, color, inset, width, dot):
    return MARK.format(c=color, w=width, a=inset, e=size - inset, d=inset, b=size - inset, m=size / 2, r=dot)


# ---- app icons: 64 px rounded tile, two-tone ground, one glyph in warm white
TILE = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient></defs>
<rect x="4" y="4" width="56" height="56" rx="15" fill="url(#g)"/><rect x="4.5" y="4.5" width="55" height="55" rx="14.5" fill="none" stroke="#fff" stroke-opacity=".16"/>
{glyph}</svg>'''
W = '#fbf6ee'
S = f'fill="none" stroke="{W}" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"'
S3 = S.replace('3.4', '3')
F = f'fill="{W}"'
ICONS = {
    "Files": ("#e39a4f", "#c46a2c", f'<path {F} d="M16 22a4 4 0 0 1 4-4h7.5l4 4.5H44a4 4 0 0 1 4 4V42a4 4 0 0 1-4 4H20a4 4 0 0 1-4-4z"/><path d="M16 29h32" stroke="#c46a2c" stroke-width="2.4" stroke-opacity=".55"/>'),
    "Terminal": ("#3a4244", "#1f2526", f'<path {S} d="M20 24l8 8-8 8M33 41h11"/>'),
    "Browser": ("#3aa6b4", "#1d6f86", f'<g {S3}><circle cx="32" cy="32" r="14.5"/><path d="M17.5 32h29M32 17.5c-9 9-9 20 0 29M32 17.5c9 9 9 20 0 29"/></g>'),
    "Editor": ("#5f7fd8", "#3b55a6", f'<path {S} d="M18 21h28M18 29h18M18 37h12"/><path {F} d="M45 31.5l4.5 4.5L38 47.5l-6 1.5 1.5-6z"/>'),
    "Calculator": ("#e07a56", "#b04c33", f'<rect {F} x="19" y="17" width="26" height="8" rx="2.5"/><g {F}>' + "".join(f'<circle cx="{x}" cy="{y}" r="2.9"/>' for x in (22, 32, 42) for y in (32, 40, 47)) + "</g>"),
    "Calendar": ("#f3efe6", "#d9d2c4", '<path d="M16 24a6 6 0 0 1 6-6h20a6 6 0 0 1 6 6v3H16z" fill="#c8502f"/><g fill="#3b3f3f">' + "".join(f'<rect x="{x}" y="{y}" width="5" height="5" rx="1.4"/>' for x in (19, 29.5, 40) for y in (32, 41)) + "</g>"),
    "Notes": ("#e9c257", "#c2912c", '<path d="M19 18h26v20l-8 8H19z" fill="#fffaf0"/><path d="M45 38h-8v8z" fill="#c2912c" fill-opacity=".75"/><path d="M24 26h16M24 32h16M24 38h8" stroke="#9a7424" stroke-width="2.6" stroke-linecap="round"/>'),
    "Images": ("#8c6fc6", "#5b4394", f'<circle {F} cx="25" cy="25" r="4.2"/><path {F} d="M16 45l10-13 7 8 5.500-6.500L48 45a3 3 0 0 1-2 1H18a3 3 0 0 1-2-1z"/>'),
    "Media": ("#cc5a7a", "#8f3353", f'<path {F} d="M26 20.500a2 2 0 0 1 3-1.700l17 11.500a2 2 0 0 1 0 3.400L29 45.200a2 2 0 0 1-3-1.700z"/>'),
    "Monitor": ("#4f9a6b", "#2c6646", f'<path {S} d="M15 34h7l4.500-12 7.500 22 5-13 2.500 3H49"/>'),
    "Settings": ("#7d878a", "#4f585b", f'<g {S}><path d="M17 23h13M41 23h6M17 32h3M31 32h16M17 41h15M43 41h4"/></g><g {F}><circle cx="35.500" cy="23" r="4.300"/><circle cx="25.500" cy="32" r="4.300"/><circle cx="37.500" cy="41" r="4.300"/></g>'),
    "Store": ("#2fa38f", "#176c60", f'<path {F} d="M18 25h28l-2 19a3 3 0 0 1-3 2.700H23a3 3 0 0 1-3-2.700z"/><path {S3} d="M25.500 29v-5.500a6.500 6.500 0 0 1 13 0V29"/>'),
    "Archive": ("#a98360", "#735338", f'<rect {F} x="16" y="18" width="32" height="8" rx="2.500"/><path {F} d="M18.500 28.500h27V43a3 3 0 0 1-3 3h-21a3 3 0 0 1-3-3z"/><path d="M27.500 34h9" stroke="#735338" stroke-width="3.200" stroke-linecap="round"/>'),
    "Backup": ("#5a8fb8", "#34607f", f'<path {S} d="M20 26a14 14 0 1 1-2 9M18 19v8h8M32 24v9l6 4"/>'),
    "Welcome": ("#d9703a", "#9c4520", mark(64, W, 21, 4, 3.6)),
    "Installer": ("#d9703a", "#9c4520", f'<path {S} d="M32 17v18M24 28l8 8 8-8M18 45h28"/>'),
}


def icons():
    apps, sym = ROOT / "icons/hicolor/scalable/apps", ROOT / "icons/hicolor/symbolic/apps"
    for name, (a, b, glyph) in ICONS.items():
        svg = TILE.format(a=a, b=b, glyph=glyph)
        ElementTree.fromstring(svg)  # refuse to write malformed XML
        (apps / f"org.nexusos.{name}.svg").write_text(svg)
    (sym / "nexus-mark-symbolic.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">{mark(16, "#2e3436", 3, 2, 1.9)}</svg>')
    (sym / "night-light-symbolic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><path fill="#2e3436" d="M8 1a5 5 0 0 0-3 9v2h6v-2a5 5 0 0 0-3-9zM5.500 13h5v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1z"/></svg>')


# ---- wallpapers: layered ridges built from sums of sines
def rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def lerp(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def ridges(path, seed, sky, glow, near, far, layers=11, sun=(0.72, 0.40, 0.36), lines=True, w=3840, h=2160):
    rnd = random.Random(seed)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    c = cairo.Context(surface)
    g = cairo.LinearGradient(0, 0, 0, h)
    for stop, color in sky:
        g.add_color_stop_rgb(stop, *rgb(color))
    c.set_source(g)
    c.paint()
    x, y, r = sun[0] * w, sun[1] * h, sun[2] * w
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    for k in range(41):  # exponential falloff that reaches exactly zero, so the halo has no visible rim
        u = k / 40
        g.add_color_stop_rgba(u, *rgb(glow), (0.55 * math.exp(-34 * u) + 0.42 * math.exp(-3.6 * u)) * (1 - u) ** 1.6)
    c.set_source(g)
    c.paint()
    for i in range(layers):
        t = i / (layers - 1)
        base, amp = h * (0.46 + 0.52 * t ** 1.15), h * (0.035 + 0.075 * t)
        waves = [(rnd.uniform(0.6, 1.5) * (k + 1), rnd.uniform(0, math.tau), rnd.uniform(0.5, 1) / (k + 1) ** 1.25) for k in range(5)]

        def line(px, off=0):
            u = px / w
            return base + off + amp * sum(a * math.sin(math.tau * f * u + p) for f, p, a in waves)
        color = lerp(rgb(far), rgb(near), t ** 0.8)
        c.move_to(0, h)
        for px in range(0, w + 12, 12):
            c.line_to(px, line(px))
        c.line_to(w, h)
        c.close_path()
        g = cairo.LinearGradient(0, base - amp * 2, 0, base + h * 0.22)
        g.add_color_stop_rgb(0, *lerp(color, rgb(glow), 0.20 * (1 - t)))
        g.add_color_stop_rgb(1, *color)
        c.set_source(g)
        c.fill()
        if lines:
            for k in range(1, 5):
                for px in range(0, w + 12, 12):
                    (c.move_to if px == 0 else c.line_to)(px, line(px, k * h * 0.013 * (1 + t)))
                c.set_source_rgba(*rgb(glow), 0.10 * (1 - k / 6) * (1.1 - t * 0.6))
                c.set_line_width(2)
                c.stroke()
    img = Image.frombuffer("RGB", (w, h), bytes(surface.get_data()), "raw", "BGRX", surface.get_stride(), 1)
    noise = Image.effect_noise((w // 2, h // 2), 7).resize((w, h))  # fine grain hides banding in the gradients
    img = Image.blend(img, Image.merge("RGB", (noise,) * 3), 0.022)
    img.save(path, quality=90, optimize=True)


def network(path, seed, ground, dot, line, w=3840, h=2160):
    """Sparse constellation: points joined to near neighbours."""
    rnd = random.Random(seed)
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    c = cairo.Context(surface)
    g = cairo.LinearGradient(0, 0, w, h)
    for i, color in enumerate(ground):
        g.add_color_stop_rgb(i / (len(ground) - 1), *rgb(color))
    c.set_source(g)
    c.paint()
    points = []
    while len(points) < 150:
        p = (rnd.uniform(-80, w + 80), rnd.uniform(-80, h + 80))
        if all(math.dist(p, q) > 170 for q in points):
            points.append(p)
    for i, p in enumerate(points):
        for q in sorted(points[i + 1:], key=lambda q: math.dist(p, q))[:3]:
            d = math.dist(p, q)
            if d < 430:
                c.move_to(*p)
                c.line_to(*q)
                c.set_source_rgba(*rgb(line), 0.34 * (1 - d / 430) + 0.04)
                c.set_line_width(2.4)
                c.stroke()
    for p in points:
        c.arc(*p, rnd.choice((3, 4, 5, 9)), 0, math.tau)
        c.set_source_rgba(*rgb(dot), rnd.uniform(0.35, 0.95))
        c.fill()
    Image.frombuffer("RGB", (w, h), bytes(surface.get_data()), "raw", "BGRX", surface.get_stride(), 1).save(path, quality=90, optimize=True)


def wallpapers():
    out = ROOT / "wallpapers"
    ridges(out / "strata-dark.jpg", 7, [(0, "#0b1315"), (0.32, "#17292c"), (0.55, "#6a4030")], "#ef9a5c", "#080c0d", "#2f4a4f", sun=(0.70, 0.43, 0.62))
    ridges(out / "strata-light.jpg", 7, [(0, "#a9c3c4"), (0.30, "#dcd9c9"), (0.55, "#f3cfa8")], "#fff0d6", "#5d7f7e", "#d8c7ae", sun=(0.70, 0.43, 0.7))
    ridges(out / "verdant.jpg", 21, [(0, "#0c1f1e"), (0.4, "#1f5a52"), (0.6, "#a9b77a")], "#e3e2a0", "#07100f", "#2f6a5b", sun=(0.3, 0.42, 0.7))
    ridges(out / "dusk.jpg", 33, [(0, "#17142b"), (0.35, "#4a2f5e"), (0.6, "#c86f6d")], "#ffb48a", "#0d0b17", "#5a3a63", sun=(0.5, 0.48, 0.7), lines=False)
    network(out / "nodes-dark.jpg", 5, ["#11191a", "#1a2627", "#2a1f19"], "#f0b184", "#d9703a")
    network(out / "nodes-light.jpg", 5, ["#f6f2ea", "#ebe5d8", "#dfe6e2"], "#b2562a", "#1f7d70")


# ---- boot splash and boot menu
def splash():
    def png(path, w, h, draw):
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        draw(cairo.Context(s))
        s.write_to_png(str(path))

    def logo(c, size, alpha=1.0):
        a, b, m = size * 0.2, size * 0.8, size / 2
        c.set_line_width(size * 0.105)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_source_rgba(*rgb("#eceae4"), alpha)
        for x1, y1, x2, y2 in ((a, a, a, b), (b, a, b, b), (a, a, b, b)):
            c.move_to(x1, y1)
            c.line_to(x2, y2)
            c.stroke()
        c.set_source_rgba(*rgb("#d9703a"), alpha)
        c.arc(m, m, size * 0.125, 0, math.tau)
        c.fill()
    ply = ROOT / "plymouth"
    png(ply / "logo.png", 160, 160, lambda c: logo(c, 160))

    def dot(c):
        c.arc(8, 8, 6, 0, math.tau)
        c.set_source_rgb(*rgb("#d9703a"))
        c.fill()
    png(ply / "dot.png", 16, 16, dot)

    def field(c):
        c.set_source_rgba(1, 1, 1, 0.10)
        c.new_sub_path()
        for x, y, s in ((308, 12, -90), (308, 32, 0), (12, 32, 90), (12, 12, 180)):
            c.arc(x, y, 12, math.radians(s), math.radians(s + 90))
        c.close_path()
        c.fill()
    png(ply / "field.png", 320, 44, field)

    def bullet(c):
        c.arc(6, 6, 4.5, 0, math.tau)
        c.set_source_rgb(*rgb("#eceae4"))
        c.fill()
    png(ply / "bullet.png", 12, 12, bullet)
    img = Image.open(ROOT / "wallpapers/strata-dark.jpg").resize((1920, 1080), Image.LANCZOS)
    Image.blend(img, Image.new("RGB", img.size, (11, 15, 16)), 0.45).save(ROOT / "grub/background.png", optimize=True)
    for n, color, alpha in (("select_c", "#d9703a", 1.0),):
        def tile(c, color=color, alpha=alpha):
            c.set_source_rgba(*rgb(color), alpha)
            c.paint()
        png(ROOT / f"grub/{n}.png", 8, 8, tile)


# ---- installer: logo, welcome picture and the slides shown while files are copied
def installer():
    from PIL import ImageDraw, ImageFilter, ImageFont
    out = ROOT.parent / "packaging/installer/root/etc/calamares/branding/nexus"
    out.mkdir(parents=True, exist_ok=True)
    fonts = [ROOT.parent / ".work/fonts", Path("/usr/share/fonts/opentype/inter")]

    def font(weight, size):
        for d in fonts:
            if (d / f"Inter-{weight}.otf").is_file():
                return ImageFont.truetype(str(d / f"Inter-{weight}.otf"), size)
        sys.exit("make_art: the Inter font is needed for the installer pictures (looked in " + ", ".join(map(str, fonts)) + ")")

    def mark_image(size):
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        c = cairo.Context(s)
        a, b, m = size * 0.2, size * 0.8, size / 2
        c.set_line_width(size * 0.105)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_source_rgb(*rgb("#eceae4"))
        for x1, y1, x2, y2 in ((a, a, a, b), (b, a, b, b), (a, a, b, b)):
            c.move_to(x1, y1)
            c.line_to(x2, y2)
            c.stroke()
        c.set_source_rgb(*rgb("#d9703a"))
        c.arc(m, m, size * 0.125, 0, math.tau)
        c.fill()
        return Image.frombuffer("RGBA", (size, size), bytes(s.get_data()), "raw", "BGRa", s.get_stride(), 1)

    mark_image(256).save(out / "logo.png", optimize=True)
    wall = Image.open(ROOT / "wallpapers/strata-dark.jpg").convert("RGB")

    def ground(w, h, dim):
        scale = max(w / wall.width, h / wall.height)
        img = wall.resize((round(wall.width * scale), round(wall.height * scale)), Image.LANCZOS)
        x, y = (img.width - w) // 2, (img.height - h) // 2
        img = img.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(6))
        return Image.blend(img, Image.new("RGB", (w, h), (20, 23, 24)), dim)

    def wrap(draw, text, face, width):
        lines, line = [], ""
        for word in text.split():
            trial = (line + " " + word).strip()
            if draw.textlength(trial, font=face) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        return lines + [line]

    # Welcome page: mark and name
    w, h = 1400, 560
    img = ground(w, h, 0.35)
    d = ImageDraw.Draw(img)
    m = mark_image(150)
    name, tag = font("SemiBold", 84), font("Regular", 34)
    total = 150 + 44 + d.textlength("NEXUS OS", font=name)
    x = (w - total) / 2
    img.paste(m, (round(x), h // 2 - 100), m)
    d.text((x + 194, h / 2 - 100 + 12), "NEXUS OS", font=name, fill="#eceae4")
    d.text((x + 198, h / 2 + 12), "A calm, capable desktop", font=tag, fill="#c9cdc8")
    img.save(out / "welcome.png", optimize=True)

    slides = [
        ("Welcome to NEXUS OS", "The system is being copied to your drive. This takes a few minutes; you can keep using the computer meanwhile."),
        ("Protected from the first start", "The firewall refuses incoming connections, security updates install on their own, and changes to the system always ask for your password."),
        ("Everything you need is already here", "Files, a web browser, a terminal, a text editor, notes, a calendar, a media player, and a software store with thousands of Debian packages."),
        ("If something goes wrong", "Choose “NEXUS OS recovery” in the start-up menu to repair the system, and use Backup to keep copies of your files on another drive."),
    ]
    w, h = 1600, 900
    head, body = font("SemiBold", 76), font("Regular", 38)
    for i, (title, text) in enumerate(slides, 1):
        img = ground(w, h, 0.62)
        d = ImageDraw.Draw(img)
        m = mark_image(96)
        img.paste(m, (140, 150), m)
        y = 300
        for line in wrap(d, title, head, w - 280):
            d.text((140, y), line, font=head, fill="#eceae4")
            y += 92
        y += 26
        for line in wrap(d, text, body, w - 360):
            d.text((140, y), line, font=body, fill="#c2c7c3")
            y += 56
        for n in range(len(slides)):
            d.ellipse((140 + n * 34, h - 130, 154 + n * 34, h - 116), fill="#d9703a" if n == i - 1 else "#5a6260")
        img.save(out / f"slide{i}.png", optimize=True)


if __name__ == "__main__":
    for d in ("wallpapers", "plymouth", "grub", "icons/hicolor/scalable/apps", "icons/hicolor/symbolic/apps"):
        (ROOT / d).mkdir(parents=True, exist_ok=True)
    which = sys.argv[1:] or ["icons", "wallpapers", "splash"]
    for w in which:
        {"icons": icons, "wallpapers": wallpapers, "splash": splash, "installer": installer}[w]()
