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


# ---- app icons: a glass tile lit from above, with a glow in its own colour underneath and one white glyph
TILE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>
<linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".5"/><stop offset=".55" stop-color="#fff" stop-opacity=".07"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<linearGradient id="e" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".8"/><stop offset=".45" stop-color="#fff" stop-opacity=".14"/><stop offset="1" stop-color="#000" stop-opacity=".2"/></linearGradient>
<radialGradient id="d" cx=".5" cy="1.08" r=".8"><stop offset="0" stop-color="#000" stop-opacity=".3"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>
<filter id="b" x="-40%" y="-40%" width="180%" height="190%"><feGaussianBlur stdDeviation="2.3"/></filter>
<filter id="k" x="-30%" y="-30%" width="160%" height="170%"><feDropShadow dx="0" dy="1.3" stdDeviation="1.1" flood-color="#000" flood-opacity=".26"/></filter>
<clipPath id="c"><rect x="5" y="3" width="54" height="54" rx="15.500"/></clipPath></defs>
<rect x="11" y="15" width="42" height="42" rx="13" fill="{b}" opacity=".6" filter="url(#b)"/>
<rect x="5" y="3" width="54" height="54" rx="15.500" fill="url(#g)"/>
<g clip-path="url(#c)"><rect x="5" y="3" width="54" height="54" fill="url(#d)"/><path d="M5 3h54v19c-16 9-38 9-54 0z" fill="url(#s)"/></g>
<rect x="5.600" y="3.600" width="52.800" height="52.800" rx="14.900" fill="none" stroke="url(#e)" stroke-width="1.200"/>
<g filter="url(#k)" transform="translate(0 -2)">{glyph}</g></svg>"""
W = '#ffffff'
S = f'fill="none" stroke="{W}" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"'
S3 = S.replace('3.4', '3')
F = f'fill="{W}"'
ICONS = {
    "Files": ("#62b8ff", "#2b63ee", f'<path {F} d="M16 22a4 4 0 0 1 4-4h7.5l4 4.5H44a4 4 0 0 1 4 4V42a4 4 0 0 1-4 4H20a4 4 0 0 1-4-4z"/><path d="M16 29h32" stroke="#2b63ee" stroke-width="2.4" stroke-opacity=".5"/>'),
    "Terminal": ("#56617a", "#151924", f'<path {S} d="M20 24l8 8-8 8M33 41h11"/>'),
    "Browser": ("#52e3d2", "#1a86e2", f'<g {S3}><circle cx="32" cy="32" r="14.5"/><path d="M17.5 32h29M32 17.5c-9 9-9 20 0 29M32 17.5c9 9 9 20 0 29"/></g>'),
    "Editor": ("#96a2ff", "#5040e6", f'<path {S} d="M18 21h28M18 29h18M18 37h12"/><path {F} d="M45 31.5l4.5 4.5L38 47.5l-6 1.5 1.5-6z"/>'),
    "Calculator": ("#ffb86e", "#f0553a", f'<rect {F} x="19" y="17" width="26" height="8" rx="2.5"/><g {F}>' + "".join(f'<circle cx="{x}" cy="{y}" r="2.9"/>' for x in (22, 32, 42) for y in (32, 40, 47)) + "</g>"),
    "Calendar": ("#ffffff", "#d5dcea", '<path d="M16 24a6 6 0 0 1 6-6h20a6 6 0 0 1 6 6v3H16z" fill="#ff554a"/><g fill="#39404f">' + "".join(f'<rect x="{x}" y="{y}" width="5" height="5" rx="1.4"/>' for x in (19, 29.5, 40) for y in (32, 41)) + "</g>"),
    "Notes": ("#ffe27d", "#f59f1f", '<path d="M19 18h26v20l-8 8H19z" fill="#fffdf6"/><path d="M45 38h-8v8z" fill="#f59f1f" fill-opacity=".8"/><path d="M24 26h16M24 32h16M24 38h8" stroke="#b07a1c" stroke-width="2.6" stroke-linecap="round"/>'),
    "Images": ("#c98fff", "#7436ee", f'<circle {F} cx="25" cy="25" r="4.2"/><path {F} d="M16 45l10-13 7 8 5.500-6.500L48 45a3 3 0 0 1-2 1H18a3 3 0 0 1-2-1z"/>'),
    "Media": ("#ff80ab", "#de1f5c", f'<path {F} d="M26 20.500a2 2 0 0 1 3-1.700l17 11.500a2 2 0 0 1 0 3.400L29 45.200a2 2 0 0 1-3-1.700z"/>'),
    "Monitor": ("#66e8a3", "#13a06e", f'<path {S} d="M15 34h7l4.500-12 7.500 22 5-13 2.500 3H49"/>'),
    "Settings": ("#b3bdcd", "#566176", f'<g {S}><path d="M17 23h13M41 23h6M17 32h3M31 32h16M17 41h15M43 41h4"/></g><g {F}><circle cx="35.500" cy="23" r="4.300"/><circle cx="25.500" cy="32" r="4.300"/><circle cx="37.500" cy="41" r="4.300"/></g>'),
    "Store": ("#61e2c3", "#0d998b", f'<path {F} d="M18 25h28l-2 19a3 3 0 0 1-3 2.700H23a3 3 0 0 1-3-2.700z"/><path {S3} d="M25.500 29v-5.500a6.500 6.500 0 0 1 13 0V29"/>'),
    "Archive": ("#dbb183", "#8f5e35", f'<rect {F} x="16" y="18" width="32" height="8" rx="2.500"/><path {F} d="M18.500 28.500h27V43a3 3 0 0 1-3 3h-21a3 3 0 0 1-3-3z"/><path d="M27.500 34h9" stroke="#8f5e35" stroke-width="3.200" stroke-linecap="round"/>'),
    "Backup": ("#80c7ff", "#316cd4", f'<path {S} d="M20 26a14 14 0 1 1-2 9M18 19v8h8M32 24v9l6 4"/>'),
    "Welcome": ("#3fd6c0", "#2b6ff0", mark(64, W, 21, 4, 3.6)),
    "Installer": ("#6aa5ff", "#8452f2", f'<path {S} d="M32 17v18M24 28l8 8 8-8M18 45h28"/>'),
    "Launcher": ("#4f93ff", "#9a52f5", mark(64, W, 21, 4.4, 3.8)),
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
    (sym / "nexus-spark-symbolic.svg").write_text(  # the assistant: a large and a small four-pointed spark
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><path fill="#2e3436" d="M6.500 2l1.300 3.700L11.500 7 7.800 8.300 6.500 12 5.200 8.300 1.500 7l3.700-1.300zM12.500 9l.700 1.800L15 11.500l-1.800.700L12.500 14l-.700-1.800L10 11.500l1.800-.700z"/></svg>')


# ---- wallpapers: a field of soft light with panes and beads of glass lying on it
def rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def lerp(a, b, t):
    return a + (b - a) * t


def prism(path, seed, ground, lights, light=False, w=3840, h=2160):
    """ground: colours of the base gradient, top-left to bottom-right; lights: colours of the soft lights laid on it."""
    from PIL import ImageChops, ImageEnhance, ImageFilter
    rnd = random.Random(seed)
    k = 8                                               # the light field is smooth, so it is drawn small and enlarged
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, w // k, h // k)
    c = cairo.Context(s)
    g = cairo.LinearGradient(0, 0, w // k, h // k)
    for i, col in enumerate(ground):
        g.add_color_stop_rgb(i / (len(ground) - 1), *rgb(col))
    c.set_source(g)
    c.paint()
    for i, col in enumerate(lights * 2):
        x, y, r = rnd.uniform(0.05, 0.95) * w / k, rnd.uniform(0.05, 0.95) * h / k, rnd.uniform(0.22, 0.42) * w / k
        g = cairo.RadialGradient(x, y, 0, x, y, r)
        g.add_color_stop_rgba(0, *rgb(col), 0.85 if i < len(lights) else 0.5)
        g.add_color_stop_rgba(1, *rgb(col), 0)
        c.set_source(g)
        c.paint()
    field = Image.frombuffer("RGB", (w // k, h // k), bytes(s.get_data()), "raw", "BGRX", s.get_stride(), 1)
    img = field.resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(50))

    def layer(draw, blur=0):
        m = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        draw(cairo.Context(m))
        out = Image.frombuffer("RGBA", (w, h), bytes(m.get_data()), "raw", "BGRa", m.get_stride(), 1)
        return out.filter(ImageFilter.GaussianBlur(blur)) if blur else out

    def shape(c, kind, x, y, r, turn):
        c.save()
        c.translate(x, y)
        c.rotate(turn)
        if kind == "bead":
            c.arc(0, 0, r, 0, math.tau)
        else:                                           # a pane: a long rounded bar
            long, rad = r * 2.6, r * 0.62
            c.new_sub_path()
            c.arc(long / 2 - rad, 0, rad, -math.pi / 2, math.pi / 2)
            c.arc(-long / 2 + rad, 0, rad, math.pi / 2, math.pi * 1.5)
            c.close_path()
        c.restore()
    pieces = [("pane", 0.60, 0.50, 0.150, -0.52), ("pane", 0.74, 0.30, 0.105, -0.52), ("pane", 0.43, 0.74, 0.120, -0.52),
              ("bead", 0.30, 0.34, 0.085, 0), ("bead", 0.86, 0.68, 0.060, 0), ("bead", 0.17, 0.72, 0.040, 0), ("bead", 0.52, 0.16, 0.030, 0)]
    for kind, fx, fy, fr, turn in pieces:
        x, y, r = fx * w + rnd.uniform(-0.02, 0.02) * w, fy * h + rnd.uniform(-0.02, 0.02) * h, fr * w
        mask = layer(lambda c: (shape(c, kind, x, y, r, turn), c.set_source_rgba(1, 1, 1, 1), c.fill())).getchannel("A")
        # the shadow the piece throws on the field
        shade = layer(lambda c: (shape(c, kind, x + r * 0.10, y + r * 0.16, r, turn), c.set_source_rgba(0, 0, 0.1, 0.16 if light else 0.5), c.fill()), blur=r * 0.16)
        img = Image.alpha_composite(img.convert("RGBA"), shade).convert("RGB")
        # what is seen through it: the field, enlarged around the piece as a lens does, blurred and lifted
        zoom = 1.28
        through = img.transform((w, h), Image.AFFINE, (1 / zoom, 0, x - x / zoom, 0, 1 / zoom, y - y / zoom), Image.BICUBIC).filter(ImageFilter.GaussianBlur(18))
        through = ImageEnhance.Color(ImageEnhance.Brightness(through).enhance(1.16 if not light else 1.09)).enhance(1.25)
        img.paste(through, (0, 0), mask)

        def lit(c):                                     # light caught by the rim: bright towards the upper left, dim below
            shape(c, kind, x, y, r, turn)
            g = cairo.LinearGradient(x - r, y - r, x + r, y + r)
            g.add_color_stop_rgba(0, 1, 1, 1, 0.95)
            g.add_color_stop_rgba(0.5, 1, 1, 1, 0.12)
            g.add_color_stop_rgba(1, 1, 1, 1, 0.45)
            c.set_source(g)
            c.set_line_width(max(3, r * 0.022))
            c.stroke()
        img = Image.alpha_composite(img.convert("RGBA"), layer(lit, blur=1.2))

        def sheen(c):                                   # a soft glow inside the upper edge, and a darker one inside the lower
            shape(c, kind, x, y, r, turn)
            c.clip()
            g = cairo.LinearGradient(x - r * 0.4, y - r, x + r * 0.4, y + r)
            g.add_color_stop_rgba(0, 1, 1, 1, 0.30)
            g.add_color_stop_rgba(0.42, 1, 1, 1, 0.0)
            g.add_color_stop_rgba(1, 0, 0, 0.1, 0.16 if not light else 0.06)
            c.set_source(g)
            c.paint()
            if kind == "bead":                          # a bead is a ball: a bright spot where the light lands, shade on the far side
                g = cairo.RadialGradient(x - r * 0.36, y - r * 0.42, 0, x - r * 0.36, y - r * 0.42, r * 0.62)
                g.add_color_stop_rgba(0, 1, 1, 1, 0.55)
                g.add_color_stop_rgba(1, 1, 1, 1, 0)
                c.set_source(g)
                c.paint()
                g = cairo.RadialGradient(x - r * 0.25, y - r * 0.3, r * 0.55, x, y, r * 1.02)
                g.add_color_stop_rgba(0, 0, 0, 0.1, 0)
                g.add_color_stop_rgba(1, 0, 0, 0.1, 0.34 if not light else 0.14)
                c.set_source(g)
                c.paint()
        img = Image.alpha_composite(img, layer(sheen)).convert("RGB")
    grain = Image.effect_noise((w, h), 7).convert("RGB")   # a little grain keeps the gradients from banding
    img = ImageChops.overlay(img, Image.blend(Image.new("RGB", (w, h), (128, 128, 128)), grain, 0.07))
    img.save(path, quality=90, optimize=True, progressive=True)


def wallpapers():
    out = ROOT / "wallpapers"
    for old in out.glob("*.jpg"):
        old.unlink()
    prism(out / "prism-dark.jpg", 4, ["#0a0f2c", "#1a1247", "#070a1c"], ["#2f6bff", "#8a3ffc", "#e0409a", "#12b5a2"])
    prism(out / "prism-light.jpg", 4, ["#dfe9ff", "#f2e8ff", "#e3f6f3"], ["#8fb6ff", "#c9a6ff", "#ffb3d2", "#9fe8d8"], light=True)
    prism(out / "tide.jpg", 11, ["#03141f", "#06303d", "#020d18"], ["#12b5a2", "#2f6bff", "#39d98a", "#0b6fa8"])
    prism(out / "ember.jpg", 23, ["#1c0a14", "#3a0f24", "#120812"], ["#f0447a", "#f0762f", "#8a3ffc", "#ffb347"])
    prism(out / "glacier.jpg", 31, ["#e8f1f8", "#d5e4f2", "#f4f8fb"], ["#9cc7f0", "#b9d8e8", "#cfd6f5", "#a8e0e0"], light=True)
    prism(out / "graphite.jpg", 47, ["#0c0e13", "#181b23", "#08090c"], ["#3a4358", "#252b3a", "#4b5672", "#1d2230"])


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
        c.set_source_rgba(*rgb("#f3f5f9"), alpha)
        for x1, y1, x2, y2 in ((a, a, a, b), (b, a, b, b), (a, a, b, b)):
            c.move_to(x1, y1)
            c.line_to(x2, y2)
            c.stroke()
        c.set_source_rgba(*rgb("#4f93ff"), alpha)
        c.arc(m, m, size * 0.125, 0, math.tau)
        c.fill()
    ply = ROOT / "plymouth"
    png(ply / "logo.png", 160, 160, lambda c: logo(c, 160))

    def dot(c):
        c.arc(8, 8, 6, 0, math.tau)
        c.set_source_rgb(*rgb("#4f93ff"))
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
        c.set_source_rgb(*rgb("#f3f5f9"))
        c.fill()
    png(ply / "bullet.png", 12, 12, bullet)
    img = Image.open(ROOT / "wallpapers/prism-dark.jpg").resize((1920, 1080), Image.LANCZOS)
    Image.blend(img, Image.new("RGB", img.size, (8, 10, 20)), 0.5).save(ROOT / "grub/background.png", optimize=True)
    for n, color, alpha in (("select_c", "#4f93ff", 1.0),):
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
        c.set_source_rgb(*rgb("#f3f5f9"))
        for x1, y1, x2, y2 in ((a, a, a, b), (b, a, b, b), (a, a, b, b)):
            c.move_to(x1, y1)
            c.line_to(x2, y2)
            c.stroke()
        c.set_source_rgb(*rgb("#4f93ff"))
        c.arc(m, m, size * 0.125, 0, math.tau)
        c.fill()
        return Image.frombuffer("RGBA", (size, size), bytes(s.get_data()), "raw", "BGRa", s.get_stride(), 1)

    mark_image(256).save(out / "logo.png", optimize=True)
    wall = Image.open(ROOT / "wallpapers/prism-dark.jpg").convert("RGB")

    def ground(w, h, dim):
        scale = max(w / wall.width, h / wall.height)
        img = wall.resize((round(wall.width * scale), round(wall.height * scale)), Image.LANCZOS)
        x, y = (img.width - w) // 2, (img.height - h) // 2
        img = img.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(6))
        return Image.blend(img, Image.new("RGB", (w, h), (14, 17, 28)), dim)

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
    d.text((x + 194, h / 2 - 100 + 12), "NEXUS OS", font=name, fill="#f3f5f9")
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
            d.text((140, y), line, font=head, fill="#f3f5f9")
            y += 92
        y += 26
        for line in wrap(d, text, body, w - 360):
            d.text((140, y), line, font=body, fill="#c2c7c3")
            y += 56
        for n in range(len(slides)):
            d.ellipse((140 + n * 34, h - 130, 154 + n * 34, h - 116), fill="#4f93ff" if n == i - 1 else "#5a6260")
        img.save(out / f"slide{i}.png", optimize=True)


if __name__ == "__main__":
    for d in ("wallpapers", "plymouth", "grub", "icons/hicolor/scalable/apps", "icons/hicolor/symbolic/apps"):
        (ROOT / d).mkdir(parents=True, exist_ok=True)
    which = sys.argv[1:] or ["icons", "wallpapers", "splash"]
    for w in which:
        {"icons": icons, "wallpapers": wallpapers, "splash": splash, "installer": installer}[w]()
