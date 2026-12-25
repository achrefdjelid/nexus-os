#!/usr/bin/env python3
"""Draws the icons of Ashref OS: applications, folders and files, as SVG, so that they are sharp at every size.

One rule for all of them: a plain picture of the thing itself, as if moulded from soft matt material: slate blue, lilac, teal
and paper white, lit from above, with a rounded bright upper edge, a darker foot and a faint shadow on the ground. The picture
fills a 64 x 64 field with a margin of 4.

    tools/icons.py            writes data/icons/hicolor/scalable/apps and data/icons/Ashref/scalable/{places,mimetypes,devices}
"""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data/icons"
INK, PAPER, FOLD = "#24364a", "#ffffff", "#cbd8e4"
SLATE, DEEP, STEEL = ("#6d849c", "#3e5470"), ("#46607c", "#22364d"), ("#a9bccd", "#7189a1")          # light top, dark foot
LILAC, TEAL, SKY = ("#b3a5e4", "#7a68bd"), ("#7cc3bd", "#3d8a90"), ("#8fbbe6", "#4a7fb8")
MILK, CORAL, SAND = ("#fbfdff", "#cddae6"), ("#ec9a92", "#cf6a68"), ("#f0d49a", "#d3a862")


class Art:
    """Collects shapes and their gradients."""

    def __init__(self):
        self.defs, self.body, self.n = [], [], 0

    def tone(self, top, foot=None):
        if foot is None:
            return top
        self.n += 1
        self.defs.append(f'<linearGradient id="g{self.n}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{top}"/><stop offset="1" stop-color="{foot}"/></linearGradient>')
        return f"url(#g{self.n})"

    def add(self, s):
        self.body.append(s)
        return self

    def rect(self, x, y, w, h, r, fill, extra=""):
        return self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" {extra}/>')

    def circle(self, x, y, r, fill, extra=""):
        return self.add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" {extra}/>')

    def path(self, d, fill="none", extra=""):
        return self.add(f'<path d="{d}" fill="{fill}" {extra}/>')

    def line(self, d, color, width=3, extra=""):
        return self.path(d, "none", f'stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round" {extra}')

    def block(self, x, y, w, h, r, top, foot, edge=None):
        """A moulded body: its darker foot shows below, its upper edge catches the light."""
        self.rect(x, y + 2, w, h - 2, r, foot)
        self.rect(x, y + 2, w, h - 2, r, "#0b1b2c", 'fill-opacity="0.22"')
        self.rect(x, y, w, h - 2.5, r, self.tone(top, foot))
        self.n += 1
        self.defs.append(f'<linearGradient id="g{self.n}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#fff" stop-opacity="0.75"/><stop offset="0.45" stop-color="#fff" stop-opacity="0.08"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
        return self.add(f'<rect x="{x + 0.8}" y="{y + 0.8}" width="{w - 1.6}" height="{h - 4.1}" rx="{max(r - 0.8, 0)}" fill="none" stroke="url(#g{self.n})" stroke-width="1.6"/>')

    def ground(self, cx=32, w=25, y=60.5):
        """The faint shadow a thing leaves where it stands."""
        self.n += 1
        self.defs.append(f'<radialGradient id="g{self.n}"><stop stop-color="#0b1b2c" stop-opacity="0.34"/><stop offset="1" stop-color="#0b1b2c" stop-opacity="0"/></radialGradient>')
        return self.add(f'<ellipse cx="{cx}" cy="{y}" rx="{w}" ry="3.2" fill="url(#g{self.n})"/>')

    def ball(self, x, y, r, top, foot):
        """A round body, brightest towards the light at the upper left."""
        self.n += 1
        self.defs.append(f'<radialGradient id="g{self.n}" cx="0.36" cy="0.26" r="0.82"><stop stop-color="{top}"/><stop offset="1" stop-color="{foot}"/></radialGradient>')
        return self.circle(x, y, r, f"url(#g{self.n})")

    def svg(self):
        defs = f"<defs>{''.join(self.defs)}</defs>" if self.defs else ""
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">{defs}{"".join(self.body)}</svg>\n'


# -- shapes used more than once
def folder(a: Art, back=("#58708a", "#435a74"), front=("#93abc2", "#5f7a95")):
    a.ground(y=57)
    a.path("M5 15a5 5 0 0 1 5-5h13a5 5 0 0 1 3.600 1.500l2.800 2.900a5 5 0 0 0 3.600 1.500H54a5 5 0 0 1 5 5V47a5 5 0 0 1-5 5H10a5 5 0 0 1-5-5z", a.tone(*back))
    a.rect(9.500, 19.500, 45, 20, 3, a.tone(*MILK)).rect(40, 17.500, 11, 6, 2, a.tone(*LILAC))
    a.block(5, 23.500, 54, 33, 6, *front)
    return a


SIGN = "#e9f1f8"


def sign(draw):
    """A folder with a sign pressed into its front."""
    def icon():
        a = folder(Art())
        a.add('<g transform="translate(32 39)">')
        draw(a)
        a.add("</g>")
        return a
    return icon


def sheet(a: Art, band=None):
    a.ground(w=21)
    a.path("M12 9a5 5 0 0 1 5-5h22l13 13v38a5 5 0 0 1-5 5H17a5 5 0 0 1-5-5z", "#8fa3b7")
    a.path("M12 9a5 5 0 0 1 5-5h22l13 13v36.500a5 5 0 0 1-5 5H17a5 5 0 0 1-5-5z", a.tone("#ffffff", "#e3ebf3"))
    a.path("M39 4l13 13H43a4 4 0 0 1-4-4z", a.tone("#d6e1eb", "#a9bccd"))
    return a


GLYPHS = {}          # the letters for file labels, as outlines, so that no typeface is needed to show them


def word(a: Art, text, cx, y, size, color="#ffffff"):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont
    font = GLYPHS.setdefault("font", TTFont(DATA.parents[1] / ".work/fonts/Quicksand-Bold.ttf"))
    glyphs, names, k = font.getGlyphSet(), font.getBestCmap(), size / font["head"].unitsPerEm
    wide = sum(glyphs[names[ord(c)]].width for c in text) * k
    x = cx - wide / 2
    for c in text:
        g, pen = glyphs[names[ord(c)]], SVGPathPen(glyphs, lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
        g.draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
        a.path(pen.getCommands(), color)
        x += g.width * k
    return a


def labelled(text, top, foot, draw=None):
    """A sheet of paper with a coloured label that names its kind."""
    def icon():
        a = sheet(Art())
        if draw:
            draw(a)
        a.block(7, 37.500, 36, 17.500, 5, top, foot)
        return word(a, text, 25, 49.4, 11.5 if len(text) < 4 else 9.8)
    return icon


def rows(a, color="#b4bdcb", ys=(22, 27.500, 33), x=19, w=26):
    for i, y in enumerate(ys):
        a.line(f"M{x} {y}h{w if i % 3 != 2 else w * 0.62}", color, 2.4)


# -- applications
def files():
    return folder(Art())


def cog(a, cx, cy, r, teeth, top, foot, hole):
    """A gear with soft teeth."""
    import math
    pts = []
    for i in range(teeth):
        for off, k in ((-0.29, 0.78), (-0.19, 1.0), (0.19, 1.0), (0.29, 0.78)):
            v = (i + off) * 2 * math.pi / teeth
            pts.append((cx + r * k * math.sin(v), cy - r * k * math.cos(v)))
    d = lambda dy: "M" + "L".join(f"{x:.2f} {y + dy:.2f}" for x, y in pts) + "z"  # noqa: E731
    w = r * 0.16
    a.path(d(1.8), foot, f'stroke="{foot}" stroke-width="{w:.1f}" stroke-linejoin="round"').path(d(1.8), "#0b1b2c", f'fill-opacity="0.25" stroke="#0b1b2c" stroke-opacity="0.25" stroke-width="{w:.1f}" stroke-linejoin="round"')
    a.n += 1
    a.defs.append(f'<linearGradient id="g{a.n}" gradientUnits="userSpaceOnUse" x1="0" y1="{cy - r}" x2="0" y2="{cy + r}"><stop stop-color="{top}"/><stop offset="1" stop-color="{foot}"/></linearGradient>')
    a.path(d(0), f"url(#g{a.n})", f'stroke="url(#g{a.n})" stroke-width="{w:.1f}" stroke-linejoin="round"')
    return a.circle(cx, cy + 0.6, r * hole + 1.4, "#0b1b2c", 'fill-opacity="0.28"')


def settings():
    a = Art().ground()
    cog(a, 32, 31.5, 26.5, 9, *STEEL, 0.50)
    a.circle(32, 32, 13.4, a.tone(*DEEP)).ball(32, 31.6, 8.4, *SKY)
    return a.path("M26 28.500a7 7 0 0 1 9-3", "none", 'stroke="#ffffff" stroke-opacity="0.7" stroke-width="1.8" stroke-linecap="round"')


def terminal():
    a = Art().ground()
    a.block(5, 7, 54, 52, 13, *SLATE)
    a.rect(10.500, 12.500, 43, 38.500, 8, a.tone("#1a2a3d", "#24384f"))
    a.line("M18.500 24l7.500 7-7.500 7", "#8fd6cf", 4.2)
    return a.line("M31.500 39.500h12.500", "#eaf2f9", 4.2)


def browser():
    a = Art().ground(w=20)
    ring = 'stroke-width="4.600" stroke-linecap="round" transform="rotate(-28 32 31.500)"'
    a.path("M4.500 31.500a27.500 9.500 0 0 1 55 0", "none", f'stroke="#6a58ab" {ring}')
    a.ball(32, 31.5, 20.5, "#a9cdf0", "#3f6ea6")
    grid = 'stroke="#ffffff" stroke-opacity="0.50" stroke-width="2" transform="rotate(-28 32 31.500)"'
    a.path("M32 11v41M32 11c-7 6-10 13-10 20.500S25 46 32 52c7-6 10-13 10-20.500S39 17 32 11zM14.500 21.500c5 2.500 11 3.700 17.500 3.700s12.500-1.200 17.500-3.700", "none", grid)
    return a.path("M4.500 31.500a27.500 9.500 0 0 0 55 0", "none", f'stroke="{a.tone("#cbbff3", "#8b79cf")}" {ring}')


def store():
    a = Art().ground()
    a.line("M21.500 25v-7.500a10.500 10.500 0 0 1 21 0V25", "#37506b", 4.6)
    a.block(6, 18, 52, 41, 10, *TEAL)
    a.circle(21.500, 26.5, 2.6, "#24565d").circle(42.500, 26.5, 2.6, "#24565d")
    return a.line("M32 31.500V46M25 40l7 7 7-7", "#ffffff", 4.6)


def pencil(a, top, foot):
    a.path("M55.500 24.500l4 4a3 3 0 0 1 0 4.200L38.500 53.700l-9.500 2.800 2.800-9.500 21-22.500a3 3 0 0 1 2.700 0z", a.tone(top, foot))
    a.path("M31.800 47l6.700 6.700-9.500 2.800z", "#f3e2c4").path("M30 52.900l2.700 2.700-3.700 1.100z", INK)
    return a.path("M55.500 24.500l4 4a3 3 0 0 1 0 4.200l-2.500 2.500-8.200-8.200 2.500-2.500a3 3 0 0 1 4.200 0z", a.tone(*DEEP))


def editor():
    a = sheet(Art())
    rows(a, "#9db0c3", (21, 28, 35, 42), 19, 25)
    return pencil(a, *LILAC)


def media():
    a = Art().ground()
    for x, h, c in ((5, 14, SKY), (12.500, 26, LILAC), (20, 38, LILAC), (27.500, 20, SKY)):
        a.block(x, 32 - h / 2, 5, h + 2.5, 2.5, *c)
    a.path("M41 15.500a3 3 0 0 1 2.300-2.900l12-2.900A3 3 0 0 1 59 12.600V44h-5V21.500l-8 2V49h-5z", a.tone(*LILAC))
    return a.ball(39, 49.5, 7.5, "#b9acea", "#6a58ab").ball(52, 44.5, 7.5, "#b9acea", "#6a58ab")


def workspace():
    a = Art().ground()
    a.block(6, 7, 24, 24, 7, "#7fb3c4", "#3f7f96")
    a.block(34, 7, 24, 24, 7, *MILK)
    a.block(6, 35, 24, 24, 7, *MILK)
    a.block(34, 35, 24, 24, 7, "#a99ae0", "#6d5cb4")
    a.line("M12.500 19.500l4 4 7.500-8.500", "#ffffff", 3.4)
    a.line("M41 16h10M41 22.500h6", "#9db0c3", 3)
    a.line("M13 44h10M13 50.500h6", "#9db0c3", 3)
    return a.line("M46 41.500v6l4 2.500", "#ffffff", 3.2)


def notes():
    a = Art().ground()
    a.block(8, 7, 46, 53, 8, *MILK)
    for x in (18, 27, 36, 45):
        a.rect(x - 1.8, 3.5, 3.6, 9, 1.8, a.tone(*SLATE))
    for y, c in ((22, "#7a68bd"), (33, "#3d8a90"), (44, "#4a7fb8")):
        a.line(f"M15.500 {y}l2.500 2.500 4.500-5", c, 2.8).line(f"M28 {y}h{17 if y == 22 else 13}", "#9db0c3", 3)
    return pencil(a, *SLATE)


def calendar():
    a = Art().ground()
    a.block(6, 9, 52, 51, 10, *MILK)
    a.path("M6 19a10 10 0 0 1 10-10h32a10 10 0 0 1 10 10v5H6z", a.tone(*LILAC))
    a.line("M15 9.800h34", "#ffffff", 1.5, 'stroke-opacity="0.6"')
    for x in (20, 44):
        a.rect(x - 2.2, 4, 4.4, 11, 2.2, a.tone(*DEEP))
    for j in range(3):
        for i in range(4):
            here = (i, j) == (2, 1)
            a.rect(13 + i * 10.200, 29.500 + j * 8.800, 7.4, 6, 2, "#7a68bd" if here else "#b3c3d2")
    return a


def calculator():
    a = Art().ground()
    a.block(9, 4, 46, 56, 10, *SLATE)
    a.rect(15, 10.500, 34, 12.500, 4, a.tone("#d3eeea", "#a5d3cf"))
    word(a, "123", 40, 20.4, 10, "#24565d")
    for j in range(3):
        for i in range(4):
            a.rect(15 + i * 9, 28 + j * 9.200, 7, 7, 2.6, a.tone(*LILAC) if i == 3 else a.tone("#f4f8fc", "#c6d4e1"))
    return a


def images():
    """The blades of a lens, in the colours of the system."""
    import math
    a = Art().ground(w=22)
    colours = (SKY, ("#a9cdf0", "#6f9fd0"), LILAC, ("#8d7bcf", "#5f4ea3"), TEAL, ("#a5d9d3", "#5fa9a8"))
    p = lambda k, r: (32 + r * math.sin(k * math.pi / 3), 31.5 - r * math.cos(k * math.pi / 3))  # noqa: E731
    a.path("M" + "L".join("{:.2f} {:.2f}".format(*p(k, 26)) for k in range(6)) + "z", "#2f4560", 'stroke="#2f4560" stroke-width="5" stroke-linejoin="round" transform="translate(0 2)"')
    for k, c in enumerate(colours):
        pts = (p(k, 26.5), p(k + 1, 26.5), p(k + 1.55, 11.5), p(k + 0.55, 11.5))
        fill = a.tone(*c)
        a.path("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z", fill, f'stroke="{fill}" stroke-width="3.400" stroke-linejoin="round"')
    a.path("M" + "L".join("{:.2f} {:.2f}".format(*p(k + 0.55, 10.5)) for k in range(6)) + "z", a.tone("#f7fbfe", "#cddae6"), 'stroke="#eef4fa" stroke-width="2" stroke-linejoin="round"')
    return a.line("M{:.1f} {:.1f}L{:.1f} {:.1f}".format(*p(5.08, 27.6), *p(5.92, 27.6)), "#ffffff", 1.5, 'stroke-opacity="0.6"')


def monitor():
    a = Art().ground()
    a.rect(26, 46, 12, 9, 2, "#4a6079").rect(18, 53.500, 28, 5.500, 2.700, a.tone(*STEEL))
    a.block(4, 6, 56, 43, 10, *SLATE)
    a.rect(9.500, 11.500, 45, 29.500, 6, a.tone("#1a2a3d", "#24384f"))
    return a.line("M14.500 28h7.500l4-9 6.500 16.500L38 23.500l2.800 4.500h8.700", "#8fd6cf", 3.4)


def archive():
    a = Art().ground()
    a.block(7, 18, 50, 42, 8, *SAND)
    a.block(4, 7, 56, 17, 6, "#f8e6bf", "#dfb97a")
    a.rect(26.500, 7.500, 11, 27, 2, a.tone(*TEAL))
    return a.rect(22, 43, 20, 8, 4, "#a97c3c")


def tray(a):
    a.block(5, 34, 54, 26, 9, *SLATE)
    return a.line("M14 50h18", "#dfe9f2", 3.4).circle(48.5, 50, 3, "#8fd6cf")


def backup():
    """A drive with an arrow that comes back round."""
    a = tray(Art().ground())
    a.path("M44.500 21.500A13 13 0 1 1 39 10.800", "none", 'stroke="#2b6870" stroke-width="8" stroke-linecap="round" transform="translate(0 1.500)"')
    a.path("M44.500 21.500A13 13 0 1 1 39 10.800", "none", f'stroke="{TEAL[0]}" stroke-width="6" stroke-linecap="round"')
    return a.path("M36 3l12.500 5.500-9.500 9z", TEAL[0], f'stroke="{TEAL[0]}" stroke-width="2.500" stroke-linejoin="round"')


def screenshot():
    a = Art().ground()
    a.path("M20 17l3.600-6.300A5 5 0 0 1 28 8h8a5 5 0 0 1 4.400 2.700L44 17z", a.tone("#58708a", "#3e5470"))
    a.block(4, 14, 56, 44, 11, *SLATE)
    a.circle(32, 35.5, 15.4, "#0b1b2c", 'fill-opacity="0.28"').circle(32, 34.8, 14.6, a.tone(*MILK)).circle(32, 34.8, 11.2, a.tone(*DEEP)).ball(32, 34.8, 8, "#b9acea", "#5f4ea3")
    return a.circle(29, 31.6, 2.5, "#ffffff", 'fill-opacity="0.85"').rect(48, 20, 7, 4.8, 2.4, "#f0d49a")


def clock():
    a = Art().ground(w=22)
    a.circle(32, 33.5, 27, "#2b4058").circle(32, 31.5, 27, a.tone(*SLATE)).circle(32, 31.8, 21, a.tone(*MILK))
    for x1, y1, x2, y2 in ((32, 14.5, 32, 17.5), (32, 46, 32, 49), (14.5, 31.8, 17.5, 31.8), (46.5, 31.8, 49.5, 31.8)):
        a.line(f"M{x1} {y1}L{x2} {y2}", "#9db0c3", 2.8)
    return a.line("M32 31.800V20.500", INK, 4).line("M32 31.800l8.500 5.200", "#7a68bd", 4).circle(32, 31.8, 3.2, INK)


def reader():
    a = Art().ground()
    a.path("M32 15C26 10 16 8.500 8 9.200a3.500 3.500 0 0 0-3.200 3.500V51a3 3 0 0 0 3.300 3C17 53.200 26 54.700 32 59c6-4.300 15-5.800 23.900-5a3 3 0 0 0 3.300-3V12.700A3.500 3.500 0 0 0 56 9.200C48 8.500 38 10 32 15z", a.tone(*DEEP))
    a.path("M32 13.500C27 9 18 7 9.500 7.500V48.500c8.500-.5 17 1 22.500 5.300z", a.tone("#ffffff", "#dbe6ef"))
    a.path("M32 13.500C37 9 46 7 54.500 7.500V48.500c-8.500-.5-17 1-22.500 5.300z", a.tone("#eef4f9", "#c6d4e1"))
    for y in (19.5, 27, 34.5, 42):
        a.line(f"M14.500 {y - 2.5}c4.500 0 8.500.8 12.500 2.600", "#9db0c3", 2.6).line(f"M49.500 {y - 2.5}c-4.500 0-8.500.8-12.500 2.600", "#9db0c3", 2.6)
    return a.path("M42.500 7.700h7V26L46 22.500 42.500 26z", a.tone(*LILAC))


def security():
    a = Art().ground(w=18)
    d = "M32 4.500c6.500 4.700 14 7 21 7.400a3 3 0 0 1 2.800 3v14c0 14-9.300 23.300-23.800 28.600C17.500 52.200 8.200 42.900 8.200 28.900v-14a3 3 0 0 1 2.800-3c7-.4 14.500-2.700 21-7.400z"
    a.path(d, "#24565d", 'transform="translate(0 2)"').path(d, a.tone(*TEAL))
    a.path("M32 7.500c6 4 13 6.200 20.500 6.700v15c0 12.500-8 20.500-20.500 25.300z", "#0b1b2c", 'fill-opacity="0.10"')
    return a.line("M21.500 30.500l7.500 7.500 14-15", "#ffffff", 5.6)


def installer():
    a = tray(Art().ground())
    a.line("M32 8v22M21.500 20.500L32 31l10.500-10.500", "#2f4f78", 9.5)
    return a.line("M32 6.500v22M21.500 19L32 29.500 42.500 19", SKY[0], 7)


def launcher():
    a = Art()
    for j in range(3):
        for i in range(3):
            a.block(6 + i * 18.500, 6 + j * 18.500, 15.5, 15.5, 5, *(SKY, TEAL, LILAC, SLATE, STEEL)[(i + 2 * j) % 5])
    return a


def welcome():
    a = Art().ground()
    a.block(5, 6, 54, 53, 14, *LILAC)
    return a.path("M32 16.500l4.700 9.500 10.500 1.500-7.600 7.400 1.800 10.500L32 40.400l-9.400 5 1.800-10.500-7.600-7.400L27.300 26z", "#ffffff", 'stroke="#ffffff" stroke-width="2.500" stroke-linejoin="round"')


def hub():
    """The dashboard: a panel with columns and a ring."""
    a = Art().ground()
    a.block(5, 6, 54, 53, 13, *DEEP)
    for x, h, c in ((12, 11, SKY), (20, 19, TEAL), (28, 15, LILAC)):
        a.rect(x, 47 - h, 6, h, 2, a.tone(*c))
    a.path("M12 50.500h22", "none", 'stroke="#dfe9f2" stroke-opacity="0.45" stroke-width="1.600" stroke-linecap="round"')
    a.rect(12, 13.500, 40, 8, 4, "#dfe9f2", 'fill-opacity="0.22"').circle(16, 17.5, 2.4, "#8fd6cf")
    a.circle(45, 37, 7.5, "none", 'stroke="#dfe9f2" stroke-opacity="0.25" stroke-width="5"')
    return a.path("M45 29.500a7.500 7.500 0 1 1-6.500 11.200", "none", f'stroke="{SKY[0]}" stroke-width="5" stroke-linecap="round"')


def tile():
    """The mark of Ashref OS on a slate tile: the button that opens the applications."""
    import re
    mark = re.search(r' d="([^"]+)"', (DATA / "hicolor/symbolic/apps/ashref-mark-symbolic.svg").read_text()).group(1)
    a = Art().ground()
    a.block(5, 5, 54, 54, 14, "#6a88a8", "#2d4763")
    a.add('<g transform="translate(11.200 11) scale(2.600)">').path(mark, "#0b1b2c", 'fill-rule="evenodd" fill-opacity="0.35" transform="translate(0 0.450)"')
    a.n += 1
    a.defs.append(f'<linearGradient id="g{a.n}" gradientUnits="userSpaceOnUse" x1="0" y1="1" x2="0" y2="15"><stop stop-color="#ffffff"/><stop offset="1" stop-color="#b9cbdc"/></linearGradient>')
    return a.path(mark, f"url(#g{a.n})", 'fill-rule="evenodd"').add("</g>")


# -- places
def s_doc(a): a.path("M-7-9h9l5 5V9h-14z", SIGN)                                                               # noqa: E704
def s_down(a): a.line("M0-8V6M-6 0.500L0 6.500 6 0.500M-7 10H7", SIGN, 3)                                       # noqa: E704
def s_music(a): a.line("M-3.500 6V-7.500L7-9.500V4", SIGN, 2.8).circle(-6, 6.500, 3.200, SIGN).circle(4.5, 4.5, 3.2, SIGN)     # noqa: E704
def s_pic(a): a.path("M-10-8h20V9h-20zM-7.500 6.500h15l-5-6.500-3.500 4-2.200-2.300z", SIGN, 'fill-rule="evenodd"').circle(-4.5, -3.5, 1.8, SIGN)   # noqa: E704
def s_video(a): a.rect(-10, -7, 13.5, 14, 2, SIGN).path("M5-2l6-4V6L5 2z", SIGN)                                # noqa: E704
def s_share(a): a.circle(0, -5, 4, SIGN).path("M-8 9c0-6 3.500-8.500 8-8.500S8 3 8 9z", SIGN)                       # noqa: E704
def s_template(a): a.path("M-9 9V-9L9 9zM-5 5h4.500L-5 .5z", SIGN, 'fill-rule="evenodd"')                         # noqa: E704
def s_home(a): a.path("M0-10L10-1.500H7V9H2.500V2.500h-5V9H-7V-1.500h-3z", SIGN)                                  # noqa: E704
def s_desk(a): a.path("M-10-8h20V5H2v2.500h3V10H-5V7.500h3V5h-8zM-7.500-5.500v8h15v-8z", SIGN, 'fill-rule="evenodd"')   # noqa: E704


def trash(full):
    def icon():
        a = Art().ground(w=20)
        if full:
            a.path("M17 18l4-11 9 3 4-6 9 5 5 9z", "#ffffff").path("M17 18l4-11 9 3-4 8z", "#cddae6").path("M34 4l9 5-2 9h-9z", "#e3ebf3")
        a.path("M12.500 20h39l-3.300 34.500a6 6 0 0 1-6 5.500H21.800a6 6 0 0 1-6-5.500z", "#566d86")
        a.path("M12.500 20h39l-3.200 32.500a6 6 0 0 1-6 5.500H21.700a6 6 0 0 1-6-5.500z", a.tone(*STEEL))
        for x1, x2 in ((23.5, 24.8), (32, 32), (40.5, 39.2)):
            a.line(f"M{x1} 29L{x2} 50.500", "#4f667f", 3.4)
        a.block(8.500, 14, 47, 9.500, 4.500, "#cbd8e4", "#90a6bb")
        return a if full else a.line("M25 13.500v-1.500a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v1.500", "#7189a1", 3.8)
    return icon


def computer():
    a = Art().ground()
    a.rect(26, 45, 12, 9, 2, "#4a6079").rect(17, 53, 30, 5.500, 2.700, a.tone(*STEEL))
    a.block(4, 6, 56, 42, 9, *SLATE)
    return a.rect(9.500, 11.500, 45, 28.500, 5, a.tone(*SKY)).path("M9.500 35L33 11.500h12L16.500 40h-2a5 5 0 0 1-5-5z", "#ffffff", 'fill-opacity="0.18"')


def drive(light="#8fd6cf", usb=False):
    def icon():
        a = Art().ground(y=60.5 if usb else 52, w=18 if usb else 25)
        if usb:
            a.rect(21, 4, 22, 17, 3, a.tone(*MILK)).rect(26, 9, 4, 5, 1, "#4a6079").rect(34, 9, 4, 5, 1, "#4a6079")
            a.block(14, 18, 36, 42, 10, *LILAC)
            return a.circle(32, 47, 3.2, "#ffffff", 'fill-opacity="0.85"')
        a.block(5, 14, 54, 37, 10, *STEEL)
        return a.rect(5, 33, 54, 1.4, 0, "#4a6079", 'fill-opacity="0.6"').line("M14 41h20", "#eef4fa", 3.4).circle(48.5, 41, 3, light)
    return icon


# -- files
def note_sign(a): a.line("M27 31V15l12-2.500V28", "#7a68bd", 3).circle(23.5, 31, 3.6, "#7a68bd").circle(35.5, 28.2, 3.6, "#7a68bd")                       # noqa: E704
def film_sign(a): a.path("M25 15.500v17l14-8.500z", "#cf6a68")                                                                                     # noqa: E704
def grid_sign(a):
    for y in (15, 21.5, 28):
        a.rect(18, y, 8, 5, 0.8, "#b7dec5").rect(27.500, y, 9, 5, 0.8, "#d6ecdd").rect(38, y + (3 if y == 15 else 0), 8, 5 - (3 if y == 15 else 0), 0.8, "#d6ecdd")
def slide_sign(a): a.path("M31 14a9.500 9.500 0 1 0 9.500 9.500H31z", "#eab98d").path("M33.500 11.500V21H43a9.500 9.500 0 0 0-9.500-9.500z", "#cf8347")        # noqa: E704
def code_sign(a): a.line("M26 18l-6.500 6.500L26 31M37 18l6.500 6.500L37 31", "#4f667f", 3.2)                                                         # noqa: E704
def zip_sign(a):
    for i in range(7):
        a.rect(28 if i % 2 else 32, 6 + i * 4, 4, 4, 0, "#8a6a3a")
def text_sign(a): rows(a, "#a5b7c8", (21, 26.500, 32))                                                                                              # noqa: E704
def web_sign(a): a.circle(31, 23.5, 9.5, "none", 'stroke="#3f6ea6" stroke-width="2.4"').path("M21.500 23.500h19M31 14c-5 5.500-5 13.500 0 19 5-5.500 5-13.500 0-19z", "none", 'stroke="#3f6ea6" stroke-width="2.2"')   # noqa: E704
def lock_sign(a): a.line("M26.500 21v-3a4.500 4.500 0 0 1 9 0v3", "#4f667f", 2.8).rect(23, 21, 16, 12, 2, "#4f667f")                          # noqa: E704


def picture():
    a = sheet(Art())
    a.add('<clipPath id="c"><rect x="17" y="24" width="30" height="26" rx="4"/></clipPath><g clip-path="url(#c)">')
    a.rect(17, 24, 30, 26, 0, a.tone("#a9cdf0", "#e4eff9")).circle(40, 30.5, 3, "#f0d49a").path("M13 51l11-13a1.500 1.500 0 0 1 2.300 0L37 51z", TEAL[1]).path("M28 51l8-9a1.500 1.500 0 0 1 2.300 0L47 51z", TEAL[0])
    return a.add("</g>")


def plain():
    a = sheet(Art())
    rows(a, "#a5b7c8", (24, 31, 38, 45), 19, 26)
    return a


def blank():
    return sheet(Art())


def program():
    a = Art().ground()
    a.block(5, 7, 54, 51, 11, *MILK)
    a.path("M5 18a11 11 0 0 1 11-11h32a11 11 0 0 1 11 11v2H5z", a.tone(*SLATE))
    return cog(a, 32, 38, 12.5, 8, *STEEL, 0.36).circle(32, 38, 4.4, "#e3ebf3")


def disc():
    a = Art().ground(w=20)
    a.circle(32, 33.5, 27, "#7189a1").circle(32, 31.5, 27, a.tone(*MILK)).circle(32, 31.5, 10, "#a9bccd").circle(32, 31.5, 5, "#4a6079")
    return a.path("M32 4.500a27 27 0 0 1 19 8L39 24.500a10 10 0 0 0-7-3z", "#ffffff", 'fill-opacity="0.75"')


def package():
    return archive()


def vault():
    a = Art().ground()
    a.block(7, 7, 50, 50, 12, "#74869f", "#3c4a61").rect(15.5, 15.5, 33, 33, 16.5, a.tone(*MILK)).rect(25, 25, 14, 14, 7, a.tone("#f0c25e", "#c08a1f"))
    for x, y in ((32, 18.5), (32, 45.5), (18.5, 32), (45.5, 32)):
        a.rect(x - 1.6, y - 1.6, 3.2, 3.2, 1.6, "#7c8ea6")
    return a


def weather():
    a = Art().ground()
    a.block(6, 7, 52, 50, 13, "#74b4ee", "#2f6fc4").rect(31.5, 13.5, 19, 19, 9.5, a.tone("#ffe189", "#f3a62c"))
    return a.path("M21 49a9 9 0 0 1-1-17.900a12 12 0 0 1 22.800-1.600a9.800 9.800 0 0 1 .7 19.500z", a.tone(*MILK))


def share():
    a = Art().ground()
    a.block(6, 7, 52, 50, 13, "#62c4bd", "#1f7f88")
    return a.line("M32 41V19M22.500 28L32 18.500 41.500 28", "#ffffff", 5).line("M20 47.500h24", "#ffffff", 4.6)


def recorder():
    a = Art().ground()
    a.block(5, 10, 54, 38, 8, "#5f7089", "#2f3c50").block(22, 50, 20, 6, 3, *SLATE)
    return a.rect(20, 17, 24, 24, 12, a.tone(*MILK)).rect(24, 21, 16, 16, 8, a.tone("#ef6a67", "#c2313c"))


def memos():
    a = Art().ground()
    a.block(6, 7, 52, 50, 13, "#ee8587", "#bf3f56").rect(25.5, 14, 13, 24, 6.5, a.tone(*MILK))
    return a.line("M19.500 31a12.500 12.500 0 0 0 25 0M32 43.500V50M26 50.500h12", "#ffffff", 3.4)


APPS = {"Files": files, "Settings": settings, "Terminal": terminal, "Browser": browser, "Store": store, "Editor": editor, "Media": media, "Notes": notes,
        "Calendar": calendar, "Calculator": calculator, "Images": images, "Monitor": monitor, "Archive": archive, "Backup": backup, "Screenshot": screenshot,
        "Clock": clock, "Reader": reader, "Security": security, "Installer": installer, "Launcher": launcher, "Welcome": welcome, "Hub": hub, "Workspace": workspace,
        "Vault": vault, "Weather": weather, "Share": share, "Recorder": recorder, "Memos": memos}
PLACES = {"folder": files, "folder-documents": sign(s_doc), "folder-download": sign(s_down), "folder-music": sign(s_music), "folder-pictures": sign(s_pic),
          "folder-videos": sign(s_video), "folder-publicshare": sign(s_share), "folder-templates": sign(s_template), "user-home": sign(s_home),
          "user-desktop": sign(s_desk), "user-trash": trash(False), "user-trash-full": trash(True)}
DEVICES = {"computer": computer, "drive-harddisk": drive(), "drive-removable-media": drive(usb=True), "media-optical": disc}
DOC, SHEET, SLIDE, ZIP, CODE = ("#6fa0d6", "#3f6ea6"), ("#5fb09a", "#2f7f6e"), ("#e3a06a", "#bf7238"), ("#d8b06b", "#a97c3c"), ("#6d849c", "#3e5470")
MIMES = {
    "text-x-generic": plain, "text-plain": plain, "application-octet-stream": blank, "unknown": blank, "empty": blank, "application-x-zerosize": blank,
    "application-pdf": labelled("PDF", "#e5827c", "#bf5553", text_sign), "x-office-document": labelled("DOC", *DOC, text_sign),
    "x-office-spreadsheet": labelled("XLS", *SHEET, grid_sign), "x-office-presentation": labelled("PPT", *SLIDE, slide_sign),
    "application-epub+zip": labelled("EPUB", "#9d8cdb", "#6a58ab", text_sign), "application-rtf": labelled("RTF", *DOC, text_sign), "text-csv": labelled("CSV", *SHEET, grid_sign),
    "text-markdown": labelled("MD", *CODE, text_sign), 
    "image-x-generic": picture, "audio-x-generic": labelled("AUDIO", "#9d8cdb", "#6a58ab", note_sign), "video-x-generic": labelled("VIDEO", "#e5827c", "#bf5553", film_sign),
    "package-x-generic": labelled("ZIP", *ZIP, zip_sign), "application-vnd.debian.binary-package": package, "font-x-generic": lambda: word(sheet(Art()), "Aa", 32, 45, 24, "#3e5470"),
    "application-x-executable": program, "application-certificate": labelled("KEY", *CODE, lock_sign), "application-x-cd-image": disc,
    "text-calendar": calendar, "text-vcard": labelled("VCF", *DOC, text_sign), "application-x-subrip": labelled("SRT", *CODE, text_sign),
}
ALIASES = {        # the same picture under the other names that file types go by
    "x-office-document": ["application-msword", "application-vnd.openxmlformats-officedocument.wordprocessingml.document", "application-vnd.oasis.opendocument.text"],
    "x-office-spreadsheet": ["application-vnd.ms-excel", "application-vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application-vnd.oasis.opendocument.spreadsheet"],
    "x-office-presentation": ["application-vnd.ms-powerpoint", "application-vnd.openxmlformats-officedocument.presentationml.presentation", "application-vnd.oasis.opendocument.presentation"],
    "package-x-generic": ["application-zip", "application-x-tar", "application-x-compressed-tar", "application-x-7z-compressed", "application-vnd.rar", "application-gzip", "application-x-xz-compressed-tar"],
    "application-vnd.debian.binary-package": ["application-x-deb", "deb"], "application-x-cd-image": ["application-vnd.efi.iso", "application-x-iso9660-image"],
    
    "application-x-executable": ["application-x-sharedlib", "application-x-desktop"],
}


# Source files: name of the type -> (letters, light top, dark foot). Every language keeps its colour in all templates, so that it is found at a glance.
LANGS = {
    "text-x-csrc": ("C", "#6f9be0", "#3a66b0"), "text-x-chdr": ("H", "#a08be0", "#6a52b4"), "text-x-c++src": ("C++", "#4f86d6", "#24519c"), "text-x-c++hdr": ("H++", "#8f7bd8", "#5a43a6"),
    "text-x-csharp": ("C#", "#a272d0", "#6c3a9e"), "text-x-python": ("PY", "#4f8fc8", "#2a5f92"), "text-x-java": ("JAVA", "#e58a5c", "#b85226"), "text-javascript": ("JS", "#e6c34a", "#b08d14"),
    "text-x-typescript": ("TS", "#4a90d9", "#235f9f"), "text-x-jsx": ("JSX", "#4fb8cf", "#22809a"), "text-html": ("HTML", "#ec8455", "#c04f20"), "text-css": ("CSS", "#5a8ee8", "#2c5bb8"), "text-x-scss": ("SCSS", "#dc7fa8", "#ab4a78"),
    "text-x-go": ("GO", "#4fc0d8", "#1f8aa4"), "text-rust": ("RS", "#c98a6a", "#8d4f30"), "application-x-ruby": ("RB", "#e0675f", "#a92f2a"), "application-x-php": ("PHP", "#8f97d0", "#5a62a4"), "text-x-kotlin": ("KT", "#b07ae0", "#7a40b4"),
    "text-x-swift": ("SW", "#f08a5a", "#cc4f26"), "text-x-lua": ("LUA", "#5a6fc8", "#2f3f92"), "application-x-perl": ("PL", "#6f8fae", "#3f5f80"), "application-sql": ("SQL", "#5fb0a0", "#2f7f70"), "application-yaml": ("YML", "#c07a8a", "#8c4656"),
    "application-toml": ("TOML", "#a8826a", "#74503a"), "application-vnd.dart": ("DART", "#4fb0d8", "#1f7aa4"), "text-x-scala": ("SC", "#e06a6a", "#a83434"), "text-x-haskell": ("HS", "#8a78b8", "#574586"), "text-julia": ("JL", "#8fb86a", "#5a8436"),
    "text-x-r": ("R", "#6a94cc", "#36619c"), "text-x-objcsrc": ("M", "#7f9ad0", "#4c669c"), "text-x-asm": ("ASM", "#8a949e", "#565f69"), "text-x-vue": ("VUE", "#5fbf92", "#2c8a60"), "application-x-ipynb+json": ("NB", "#ee9a52", "#c2661e"),
    "text-x-cmake": ("CM", "#6aa872", "#37753f"), "text-x-makefile": ("MK", "#8a8f6a", "#585d3a"), "text-x-dockerfile": ("DOCK", "#58a4e0", "#2570ac"), "text-x-gradle": ("GR", "#5f9a94", "#2f6862"), "text-x-groovy": ("GVY", "#6fa8bc", "#3c7488"),
    "application-x-powershell": ("PS", "#5f82c8", "#305092"), "application-x-bat": ("BAT", "#7f8a96", "#4c5661"), "text-x-script": ("SH", "#6f7f8f", "#3d4b59"), "application-json": ("{ }", "#8a96a4", "#55616f"), "application-xml": ("XML", "#7fa07a", "#4c6e48"),
    "text-x-elixir": ("EX", "#9a78c0", "#65438c"), "text-x-erlang": ("ERL", "#cc6a80", "#96364c"), "text-x-vb": ("VB", "#6a8ad0", "#37569c"), "text-x-pascal": ("PAS", "#d0a85a", "#987228"), "text-x-fortran": ("F90", "#8a74c0", "#56428c"),
    "text-x-ocaml": ("ML", "#e09a50", "#ac661e"), "text-x-nim": ("NIM", "#d8bc50", "#a0861c"), "text-x-verilog": ("V", "#70a8a8", "#3e7474"), "text-x-vhdl": ("VHD", "#7898b8", "#446484"), "text-x-tex": ("TEX", "#6aa8a0", "#38746c"),
    "text-x-patch": ("DIFF", "#7cb07a", "#477c46"), "text-x-zig": ("ZIG", "#eeaa50", "#bc761c"), "text-x-ini": ("INI", "#949ca6", "#5f6771"),
}
ALIASES |= {
    "text-x-python": ["text-x-python3"], "text-javascript": ["application-javascript"], "text-x-script": ["application-x-shellscript", "text-x-shellscript"], "application-xml": ["text-xml"], "text-x-scss": ["text-x-sass", "text-x-less"],
    "application-yaml": ["application-x-yaml", "text-x-yaml"], "application-sql": ["text-x-sql"], "application-vnd.dart": ["text-x-dart"], "text-rust": ["text-x-rust"], "text-x-go": ["text-x-golang"], "text-x-objcsrc": ["text-x-objc++src"],
}


def badge(a, text, top, foot, y=21):
    """The square with the letters of a language: large enough to be read on the desktop."""
    size = {1: 25, 2: 19, 3: 14.5}.get(len(text), 11.2)
    a.block(14, y, 36, 31, 8, top, foot)
    return word(a, text, 32, y + 14.4 + size * 0.35, size)


def language(text, top, foot):
    return lambda: badge(sheet(Art()), text, top, foot)


def main():
    import shutil
    for folder_, icons in ((DATA / "hicolor/scalable/apps", {f"org.ashrefos.{k}": v for k, v in APPS.items()} | {"ashref-logo": tile}), (DATA / "Ashref/scalable/places", PLACES),
                           (DATA / "Ashref/scalable/devices", DEVICES), (DATA / "Ashref/scalable/mimetypes", MIMES | {k: language(*v) for k, v in LANGS.items()})):
        shutil.rmtree(folder_, ignore_errors=True)
        folder_.mkdir(parents=True)
        for name, draw in icons.items():
            text = draw().svg()
            for n in (name, *(ALIASES.get(name, ()) if folder_.name == "mimetypes" else ())):
                (folder_ / f"{n}.svg").write_text(text)
    contexts = (("places", "Places"), ("devices", "Devices"), ("mimetypes", "MimeTypes"))
    (DATA / "Ashref/index.theme").write_text(
        "[Icon Theme]\nName=Ashref\nComment=The folders, files and places of Ashref OS\nInherits=Adwaita,hicolor\n"
        f"Directories={','.join(f'scalable/{d}' for d, _c in contexts)}\n" +
        "".join(f"\n[scalable/{d}]\nContext={c}\nSize=64\nType=Scalable\nMinSize=8\nMaxSize=512\n" for d, c in contexts))


if __name__ == "__main__":
    main()
