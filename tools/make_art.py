#!/usr/bin/env python3
"""Draws the flat Ashref OS artwork: symbols (SVG), the older wallpapers, boot splash, boot menu and installer images. Needs pycairo, numpy, contourpy and Pillow,
and the logo that brand3d.py renders.

make_art.py [icons] [brand] [wallpapers] [splash] [installer]   (all but the last when nothing is named)"""
import math
import random
import sys
from pathlib import Path

import cairo
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / "data"

def icons():
    """The flat symbols. The coloured icons come from icons.py."""
    import contourpy
    import numpy as np
    from brand3d import flat_logo
    mask = flat_logo()
    k = 16 / mask.shape[0]
    lines = contourpy.contour_generator(z=np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).resize((256, 256), Image.LANCZOS), float)).lines(127.5)
    k = 16 / 256
    d = "".join("M" + "L".join(f"{x * k:.2f} {y * k:.2f}" for x, y in line[::2]) + "z" for line in lines if len(line) > 8)
    sym = ROOT / "icons/hicolor/symbolic/apps"
    (sym / "ashref-mark-symbolic.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16"><path fill="#2e3436" fill-rule="evenodd" d="{d}"/></svg>')
    (sym / "night-light-symbolic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><path fill="#2e3436" d="M8 1a5 5 0 0 0-3 9v2h6v-2a5 5 0 0 0-3-9zM5.500 13h5v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1z"/></svg>')
    (sym / "ashref-spark-symbolic.svg").write_text(  # the assistant: a large and a small four-pointed spark
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><path fill="#2e3436" d="M6.500 2l1.300 3.700L11.500 7 7.800 8.300 6.500 12 5.200 8.300 1.500 7l3.700-1.300zM12.500 9l.700 1.800L15 11.500l-1.800.700L12.500 14l-.700-1.800L10 11.500l1.800-.700z"/></svg>')


def brand():
    """The logo as a picture, for the places that cannot show SVG: from the tile that icons.py draws."""
    import subprocess
    svg = ROOT / "icons/hicolor/scalable/apps/ashref-logo.svg"
    code = ("import gi, sys; gi.require_version('GdkPixbuf', '2.0'); from gi.repository import GdkPixbuf as G; "
            "G.Pixbuf.new_from_file_at_size(sys.argv[1], 800, 800).savev(sys.argv[2], 'png', [], [])")
    subprocess.run(["/usr/bin/python3", "-c", code, str(svg), str(ROOT / "brand/logo.png")], check=True)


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

    ply = ROOT / "plymouth"
    Image.open(ROOT / "brand/logo.png").resize((190, 190), Image.LANCZOS).save(ply / "logo.png", optimize=True)
    Image.open(ROOT / "brand/logo.png").resize((120, 120), Image.LANCZOS).save(ROOT / "grub/logo.png", optimize=True)
    # The name is a picture: with Secure Boot, GRUB refuses font files and would draw it in its small built-in lettering.
    from PIL import ImageDraw, ImageFont
    word = Image.new("RGBA", (300, 48), (238, 244, 250, 0))
    ImageDraw.Draw(word).text((150, 24), "Ashref OS", (238, 244, 250, 255), ImageFont.truetype(str(ROOT.parent / ".work/fonts/Quicksand-Bold.ttf"), 34), "mm")
    word.save(ROOT / "grub/name.png", optimize=True)

    def dot(c):
        c.arc(8, 8, 6, 0, math.tau)
        c.set_source_rgb(*rgb("#44898f"))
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
    img = Image.open(ROOT / "wallpapers/terrace-night.jpg").resize((1920, 1080), Image.LANCZOS)
    Image.blend(img, Image.new("RGB", img.size, (12, 24, 39)), 0.45).save(ROOT / "grub/background.png", optimize=True)
    for n, color, alpha in (("select_c", "#44898f", 1.0),):
        def tile(c, color=color, alpha=alpha):
            c.set_source_rgba(*rgb(color), alpha)
            c.paint()
        png(ROOT / f"grub/{n}.png", 8, 8, tile)


# ---- installer: logo, welcome picture and the slides shown while files are copied
def installer():
    from PIL import ImageDraw, ImageFilter, ImageFont
    out = ROOT.parent / "packaging/installer/root/etc/calamares/branding/ashref"
    out.mkdir(parents=True, exist_ok=True)
    fonts = [ROOT.parent / ".work/fonts", Path("/usr/share/fonts/truetype/quicksand")]

    FACES = {"Regular": "Medium", "Medium": "Medium", "SemiBold": "Bold", "Bold": "Bold"}

    def font(weight, size):
        for d in fonts:
            if (d / f"Quicksand-{FACES[weight]}.ttf").is_file():
                return ImageFont.truetype(str(d / f"Quicksand-{FACES[weight]}.ttf"), size)
        sys.exit("make_art: the Quicksand font is needed for the installer pictures (looked in " + ", ".join(map(str, fonts)) + ")")

    def mark_image(size):
        return Image.open(ROOT / "brand/logo.png").resize((size, size), Image.LANCZOS)

    mark_image(256).save(out / "logo.png", optimize=True)
    wall = Image.open(ROOT / "wallpapers/terrace-night.jpg").convert("RGB")

    def ground(w, h, dim, soft=2):
        scale = max(w / wall.width, h / wall.height)
        img = wall.resize((round(wall.width * scale), round(wall.height * scale)), Image.LANCZOS)
        x, y = (img.width - w) // 2, (img.height - h) // 2
        img = img.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(soft))
        return Image.blend(img, Image.new("RGB", (w, h), (16, 30, 48)), dim)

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
    total = 150 + 44 + d.textlength("Ashref OS", font=name)
    x = (w - total) / 2
    img.paste(m, (round(x), h // 2 - 100), m)
    d.text((x + 194, h / 2 - 100 + 12), "Ashref OS", font=name, fill="#f3f5f9")
    d.text((x + 198, h / 2 + 12), "Made to be your own", font=tag, fill="#c9cdc8")
    img.save(out / "welcome.png", optimize=True)

    slides = [
        ("Welcome to Ashref OS", "The system is being copied to your drive. This takes a few minutes; you can keep using the computer meanwhile."),
        ("Protected from the first start", "The firewall refuses incoming connections, security updates install on their own, and changes to accounts always ask for your password."),
        ("Everything you need is already here", "Files, the Brave browser, a terminal, a text editor, notes, a calendar, a media player, and a software store with thousands of Debian packages."),
        ("If something goes wrong", "Choose “Ashref OS recovery” in the start-up menu to repair the system, and use Backup to keep copies of your files on another drive."),
    ]
    w, h = 1640, 1032                                      # drawn at twice the size of the installer's frame, which shows pictures as they are
    head, body = font("SemiBold", 76), font("Regular", 40)
    for i, (title, text) in enumerate(slides, 1):
        img = ground(w, h, 0.55, 26)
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
            d.ellipse((140 + n * 34, h - 130, 154 + n * 34, h - 116), fill="#44898f" if n == i - 1 else "#5a6260")
        img.resize((w // 2, h // 2), Image.LANCZOS).save(out / f"slide{i}.png", optimize=True)


if __name__ == "__main__":
    for d in ("wallpapers", "plymouth", "grub", "icons/hicolor/symbolic/apps"):
        (ROOT / d).mkdir(parents=True, exist_ok=True)
    which = sys.argv[1:] or ["icons", "brand", "wallpapers", "splash"]
    for w in which:
        {"icons": icons, "brand": brand, "wallpapers": wallpapers, "splash": splash, "installer": installer}[w]()
