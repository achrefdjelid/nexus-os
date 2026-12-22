#!/usr/bin/env python3
"""Draws the icons of Ashref OS: applications, folders and files, as SVG, so that they are sharp at every size.

One rule for all of them: a plain picture of the thing itself, in flat solid colours, lit from above: a lighter top, one thin
bright line along the upper edge and a darker foot. Nothing glows. The picture fills a 64 x 64 field with a margin of 4.

    tools/icons.py            writes data/icons/hicolor/scalable/apps and data/icons/Ashref/scalable/{places,mimetypes,devices}
"""
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data/icons"
INK, PAPER, FOLD = "#2a2f3a", "#ffffff", "#cfd6e2"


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

    def block(self, x, y, w, h, r, top, foot, edge="#000000"):
        """A solid body: its darker foot shows two units below, a bright line runs along the top."""
        self.rect(x, y, w, h, r, edge, 'fill-opacity="0.001"')
        self.rect(x, y + 2, w, h - 2, r, foot)
        self.path(f"M{x} {y + 2}h{w}v{h - 4 - r}a{r} {r} 0 0 1-{r} {r}h-{w - 2 * r}a{r} {r} 0 0 1-{r}-{r}z", "#000000", 'fill-opacity="0.16"')
        self.rect(x, y, w, h - 2, r, self.tone(top, foot))
        return self.path(f"M{x + r} {y + 0.75}h{w - 2 * r}", "none", 'stroke="#ffffff" stroke-opacity="0.45" stroke-width="1.5" stroke-linecap="round"')

    def svg(self):
        defs = f"<defs>{''.join(self.defs)}</defs>" if self.defs else ""
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">{defs}{"".join(self.body)}</svg>\n'


# -- shapes used more than once
def folder(a: Art, back=("#2f86e0", "#2574c9"), front=("#6cbcff", "#3f97f2")):
    a.path("M5 15a4 4 0 0 1 4-4h14.5a4 4 0 0 1 2.9 1.2l3.2 3.3a4 4 0 0 0 2.9 1.2H55a4 4 0 0 1 4 4V48a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4z", a.tone(*back))
    a.rect(9, 20, 46, 20, 2.5, "#ffffff", 'fill-opacity="0.92"')
    a.path("M5 28a4 4 0 0 1 4-4h46a4 4 0 0 1 4 4v22a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4z", "#1f66b5")
    a.path("M5 28a4 4 0 0 1 4-4h46a4 4 0 0 1 4 4v20.500a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4z", a.tone(*front))
    a.line("M9 24.75h46", "#ffffff", 1.5, 'stroke-opacity="0.55"')
    return a


SIGN = "#1c64b8"


def sign(draw):
    """A folder with a sign pressed into its front."""
    def icon():
        a = folder(Art())
        a.add('<g transform="translate(32 38.500)">')
        draw(a)
        a.add("</g>")
        return a
    return icon


def sheet(a: Art, band=None):
    a.path("M12 8a4 4 0 0 1 4-4h23l13 13v41a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4z", "#8e99ab")
    a.path("M12 8a4 4 0 0 1 4-4h23l13 13v39.500a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4z", a.tone("#ffffff", "#eef1f6"))
    a.path("M39 4l13 13H42a3 3 0 0 1-3-3z", a.tone("#dfe4ec", "#bcc5d3"))
    a.path("M12.500 8a3.500 3.500 0 0 1 3.500-3.500h22.800l12.700 12.700V56.500a3.500 3.500 0 0 1-3.500 3.500H16a3.500 3.500 0 0 1-3.500-3.500z", "none", 'stroke="#aab4c4" stroke-width="1"')
    return a


GLYPHS = {}          # the letters for file labels, as outlines, so that no typeface is needed to show them


def word(a: Art, text, cx, y, size, color="#ffffff"):
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont
    font = GLYPHS.setdefault("font", TTFont(DATA.parents[1] / ".work/fonts/Inter-SemiBold.otf"))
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
        a.rect(7, 38, 36, 16, 3, foot)
        a.rect(7, 38, 36, 14.5, 3, a.tone(top, foot))
        return word(a, text, 25, 49.4, 11.5 if len(text) < 4 else 9.8)
    return icon


def rows(a, color="#b4bdcb", ys=(22, 27.500, 33), x=19, w=26):
    for i, y in enumerate(ys):
        a.line(f"M{x} {y}h{w if i % 3 != 2 else w * 0.62}", color, 2.4)


# -- applications
def files():
    return folder(Art())


def settings():
    import math
    a, c = Art(), 32
    teeth, pts = 8, []
    for i in range(teeth):
        for off, r in ((-0.30, 21.5), (-0.20, 28), (0.20, 28), (0.30, 21.5)):
            t = (i + off) * 2 * math.pi / teeth
            pts.append((c + r * math.sin(t), c - r * math.cos(t)))
    d = lambda dy: "M" + "L".join(f"{x:.2f} {y + dy:.2f}" for x, y in pts) + "z"  # noqa: E731
    a.path(d(1.5), "#4a5568", 'stroke="#4a5568" stroke-width="3" stroke-linejoin="round"')
    g = a.tone("#aab6c8", "#74829a")
    a.path(d(-0.5), g, f'stroke="{g}" stroke-width="3" stroke-linejoin="round"')
    a.circle(32, 31.5, 13.5, "#5a677d").circle(32, 32.2, 12.4, a.tone("#eef2f8", "#cdd5e2")).circle(32, 31.5, 5.6, "#5a677d")
    return a


def terminal():
    a = Art()
    a.block(4, 9, 56, 46, 6, "#39414f", "#1b2029")
    a.path("M4 15a6 6 0 0 1 6-6h44a6 6 0 0 1 6 6v3H4z", "#525c6d")
    for x in (11, 17, 23):
        a.circle(x, 13.5, 1.8, "#c3cbd8")
    a.line("M14 28l8 6.500-8 6.500", "#4ade80", 4)
    return a.line("M28 42h14", "#e8edf5", 4)


def browser():
    a = Art()
    a.circle(32, 33.5, 27, "#0f5fae").circle(32, 32, 27, a.tone("#4db5ff", "#1b7be0"))
    a.path("M32 5v54M5 32h54", "none", 'stroke="#ffffff" stroke-width="2.600" stroke-opacity="0.85"')
    a.path("M32 5c-9 8-13 17-13 27s4 19 13 27c9-8 13-17 13-27S41 13 32 5z", "none", 'stroke="#ffffff" stroke-width="2.600" stroke-opacity="0.85"')
    a.path("M9.500 18.500c6 4 14 6 22.500 6s16.500-2 22.500-6M9.500 45.500c6-4 14-6 22.500-6s16.500 2 22.500 6", "none", 'stroke="#ffffff" stroke-width="2.600" stroke-opacity="0.85"')
    return a


def store():
    a = Art()
    a.line("M22 24v-6a10 10 0 0 1 20 0v6", "#8a4b12", 4)
    a.path("M8.500 20h47l3 34a5 5 0 0 1-5 5.500h-43a5 5 0 0 1-5-5.500z", "#b45a0c")
    a.path("M8.500 20h47l2.800 32.500a5 5 0 0 1-5 5.500H10.700a5 5 0 0 1-5-5.500z", a.tone("#ffb03a", "#f28518"))
    a.line("M10 20.750h44", "#ffffff", 1.5, 'stroke-opacity="0.6"')
    a.circle(22, 27, 2.4, "#8a4b12").circle(42, 27, 2.4, "#8a4b12")
    return a.line("M32 33v14M25.500 41l6.500 6.500 6.500-6.500", "#ffffff", 4)


def editor():
    a = sheet(Art())
    rows(a, "#9aa6b8", (22, 28, 34, 40), 19, 25)
    a.path("M56.500 25.500l4.200 4.200a2.400 2.400 0 0 1 0 3.400L39 54.800l-9.200 2.400 2.400-9.200L53.100 25.500a2.400 2.400 0 0 1 3.400 0z", a.tone("#ffc845", "#f0a11a"))
    a.path("M32.200 48l6.800 6.800-9.200 2.400z", "#f6d9ae").path("M30.800 53.400l2.800 2.800-3.800 1z", INK)
    return a.path("M56.500 25.500l4.200 4.200a2.400 2.400 0 0 1 0 3.400l-3 3-7.600-7.600 3-3a2.400 2.400 0 0 1 3.400 0z", "#e5575f")


def media():
    a = Art()
    a.block(4, 9, 56, 46, 6, "#e5484d", "#b3262e")
    for y in (13, 45.500):
        for x in range(9, 56, 8):
            a.rect(x, y, 4.5, 4, 1, "#ffffff", 'fill-opacity="0.8"')
    a.rect(4, 20.500, 56, 22, 0, "#8f1c24")
    return a.path("M26.500 23.600a1.500 1.500 0 0 1 2.300-1.300l12.300 7.900a1.500 1.500 0 0 1 0 2.600l-12.300 7.900a1.500 1.500 0 0 1-2.300-1.300z", "#ffffff")


def notes():
    a = Art()
    a.block(8, 6, 48, 54, 5, "#ffe07a", "#fcc935")
    a.path("M8 11a5 5 0 0 1 5-5h38a5 5 0 0 1 5 5v7H8z", "#c98612")
    for x in (17, 27, 37, 47):
        a.rect(x - 1.5, 3, 3, 10, 1.5, "#5b6472")
    rows(a, "#a6771a", (27, 34, 41, 48), 16, 32)
    return a


def calendar():
    a = Art()
    a.block(6, 8, 52, 52, 6, "#ffffff", "#e6eaf1")
    a.path("M6 14a6 6 0 0 1 6-6h40a6 6 0 0 1 6 6v9H6z", a.tone("#f0565b", "#d8383f"))
    for x in (19, 45):
        a.rect(x - 2, 4, 4, 9, 2, "#5b6472")
    for j in range(3):
        for i in range(4):
            here = (i, j) == (2, 1)
            a.rect(12.5 + i * 10.500, 28.500 + j * 9.500, 7.5, 6.5, 1.5, "#d8383f" if here else "#b9c2d0")
    return a


def calculator():
    a = Art()
    a.block(9, 4, 46, 56, 6, "#5b6679", "#3a4252")
    a.rect(15, 10, 34, 13, 2.5, a.tone("#c9f0d2", "#a3dcb0"))
    word(a, "123", 39.5, 20.4, 10.5, "#22543a")
    for j in range(3):
        for i in range(4):
            c = "#ff9f2e" if i == 3 else "#e8ecf3"
            a.rect(15 + i * 9, 28 + j * 9.500, 7, 7, 1.8, c)
    return a


def images():
    a = Art()
    a.block(4, 9, 56, 46, 5, "#ffffff", "#e3e8f0")
    a.add('<clipPath id="c"><rect x="8.500" y="13.500" width="47" height="35" rx="2"/></clipPath><g clip-path="url(#c)">')
    a.rect(8, 13, 48, 36, 0, a.tone("#8fd3ff", "#dff3ff")).circle(44, 22.5, 4.6, "#ffc93c")
    a.path("M4 50l17-20a2 2 0 0 1 3 0l17 20z", "#2f9e63").path("M27 50l12-13.500a2 2 0 0 1 3 0L56 50z", "#4fc07f")
    return a.add("</g>")


def monitor():
    a = Art()
    a.rect(25, 48, 14, 7, 0, "#6b7689").rect(18, 54, 28, 5, 2.5, "#8a95a8")
    a.block(4, 7, 56, 42, 5, "#4a5467", "#2c3341")
    a.rect(8.500, 11.500, 47, 31, 2, "#10161f")
    return a.line("M12 30h9l4-10 6.500 18 5.500-13 3 5h12", "#4ade80", 3)


def archive():
    a = Art()
    a.block(6, 18, 52, 42, 4, "#d9a15f", "#b87b3b")
    a.path("M4 11a4 4 0 0 1 4-4h48a4 4 0 0 1 4 4v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z", a.tone("#edbb7e", "#d29a58"))
    a.line("M8 7.750h48", "#ffffff", 1.5, 'stroke-opacity="0.55"')
    a.rect(26, 7, 12, 27, 0, "#f6e3c4").rect(26, 21.500, 12, 1, 0, "#a56d33")
    return a.rect(22, 42, 20, 8, 4, "#8f5e2b")


def backup():
    a = Art()
    a.block(5, 32, 54, 27, 5, "#8794a9", "#5d6a80")
    a.line("M12 51h20", "#d9e0ea", 3).circle(50, 51, 2.6, "#4ade80")
    a.line("M32 6v25M21.500 21L32 31.500 42.500 21", "#0f6d43", 9).line("M32 6v25M21.500 21L32 31.500 42.500 21", "#35c47b", 6)
    return a


def screenshot():
    a = Art()
    a.path("M22 15l3.300-5.500a4 4 0 0 1 3.400-2h6.600a4 4 0 0 1 3.400 2L42 15z", "#454f61")
    a.block(4, 14, 56, 42, 7, "#5d6980", "#39424f")
    a.circle(32, 35, 15, "#e8edf4").circle(32, 35, 12, "#1c222c").circle(32, 35, 8, a.tone("#5aa9f7", "#2563c4")).circle(28.8, 31.6, 2.6, "#ffffff", 'fill-opacity="0.85"')
    return a.rect(48.500, 19.500, 6.5, 4.5, 1.5, "#ffd257")


def clock():
    a = Art()
    a.circle(32, 33.5, 27, "#39424f").circle(32, 32, 27, a.tone("#667389", "#434d5e")).circle(32, 32, 21.5, a.tone("#ffffff", "#e6ebf2"))
    for x1, y1, x2, y2 in ((32, 14, 32, 17.5), (32, 46.5, 32, 50), (14, 32, 17.5, 32), (46.5, 32, 50, 32)):
        a.line(f"M{x1} {y1}L{x2} {y2}", "#8794a9", 2.6)
    return a.line("M32 32V20", INK, 3.6).line("M32 32l8.500 5", INK, 3.6).circle(32, 32, 2.8, "#e5484d")


def reader():
    a = Art()
    a.path("M32 14C26 9 16 7.500 5 8.500V53c11-1 21 .5 27 5.500 6-5 16-6.500 27-5.500V8.500C48 7.500 38 9 32 14z", "#a8323a")
    a.path("M32 13C26.500 8.500 17.500 7 8 7.500V49c9.500-.5 18.500 1 24 5.500z", a.tone("#ffffff", "#e8ecf3"))
    a.path("M32 13c5.500-4.500 14.500-6 24-5.500V49c-9.500-.5-18.500 1-24 5.500z", a.tone("#f3f5f9", "#dce2eb"))
    for y in (19, 26, 33, 40):
        a.line(f"M13.500 {y - 2.5}c5 0 9.500.7 13.500 2.600", "#a9b4c5", 2.3).line(f"M50.500 {y - 2.5}c-5 0-9.500.7-13.500 2.600", "#a9b4c5", 2.3)
    return a.path("M43 7.900h7V25l-3.500-3.200L43 25z", "#e5484d")


def security():
    a = Art()
    d = "M32 {t}c7 5 15 7.500 23.500 8v17.500c0 14-9.500 23-23.500 28.500C18 {b} 8.500 {c} 8.500 29.500V12C17 11.500 25 9 32 {t}z"
    a.path("M32 5.500c7 5 15 7.500 23.500 8V31c0 14-9.500 23-23.500 28.500C18 54 8.500 45 8.500 31V13.500C17 13 25 10.500 32 5.500z", "#17693f")
    a.path("M32 4c7 5 15 7.500 23.500 8v17.500c0 14-9.500 23-23.500 28.500C18 52.500 8.500 43.500 8.500 29.500V12C17 11.500 25 9 32 4z", a.tone("#4ccf86", "#259a5b"))
    a.path("M32 4c7 5 15 7.500 23.500 8v17.500c0 14-9.500 23-23.500 28.500z", "#000000", 'fill-opacity="0.09"')
    return a.line("M21.500 31l7.500 7.500 14-15", "#ffffff", 5.5)


def installer():
    a = Art()
    a.block(5, 32, 54, 27, 5, "#8794a9", "#5d6a80")
    a.line("M12 51h20", "#d9e0ea", 3).circle(50, 51, 2.6, "#4ade80")
    return a.line("M32 6v25M21.500 21L32 31.500 42.500 21", "#1c4fa0", 9).line("M32 6v25M21.500 21L32 31.500 42.500 21", "#4b9bff", 6)


def launcher():
    a = Art()
    for j in range(3):
        for i in range(3):
            c = (("#4b9bff", "#2d78e0"), ("#4ccf86", "#259a5b"), ("#ffb03a", "#f28518"), ("#e5575f", "#c4353d"), ("#9b7bff", "#7247e6"))[(i + 2 * j) % 5]
            a.block(6 + i * 18.500, 6 + j * 18.500, 15, 15, 4, *c)
    return a


def welcome():
    a = Art()
    a.block(4, 7, 56, 50, 8, "#8b5cf6", "#6430d8")
    a.path("M32 16l4.900 9.900 10.900 1.600-7.900 7.700 1.900 10.900L32 41l-9.800 5.100 1.900-10.900-7.900-7.700 10.900-1.600z", "#ffffff")
    return a


# -- places
def s_doc(a): a.path("M-7-9h9l5 5V9h-14z", SIGN)                                                               # noqa: E704
def s_down(a): a.line("M0-8V6M-6 0.500L0 6.500 6 0.500M-7 10H7", SIGN, 3)                                       # noqa: E704
def s_music(a): a.line("M-3.500 6V-7.500L7-9.500V4", SIGN, 2.8).circle(-6, 6.500, 3.200, SIGN).circle(4.5, 4.5, 3.2, SIGN)     # noqa: E704
def s_pic(a): a.path("M-10-8h20V9h-20zM-7.500 6.500h15l-5-6.500-3.500 4-2.200-2.300z", SIGN, 'fill-rule="evenodd"').circle(-4.5, -3.5, 1.8, "#8fcaff")   # noqa: E704
def s_video(a): a.rect(-10, -7, 13.5, 14, 2, SIGN).path("M5-2l6-4V6L5 2z", SIGN)                                # noqa: E704
def s_share(a): a.circle(0, -5, 4, SIGN).path("M-8 9c0-6 3.500-8.500 8-8.500S8 3 8 9z", SIGN)                       # noqa: E704
def s_template(a): a.path("M-9 9V-9L9 9zM-5 5h4.500L-5 .5z", SIGN, 'fill-rule="evenodd"')                         # noqa: E704
def s_home(a): a.path("M0-10L10-1.500H7V9H2.500V2.500h-5V9H-7V-1.500h-3z", SIGN)                                  # noqa: E704
def s_desk(a): a.path("M-10-8h20V5H2v2.500h3V10H-5V7.500h3V5h-8zM-7.500-5.500v8h15v-8z", SIGN, 'fill-rule="evenodd"')   # noqa: E704


def trash(full):
    def icon():
        a = Art()
        if full:
            a.path("M17 18l4-11 9 3 4-6 9 5 5 9z", "#ffffff").path("M17 18l4-11 9 3-4 8z", "#dde3ec").path("M34 4l9 5-2 9h-9z", "#eef1f6")
        a.path("M13 20h38l-3.500 36a5 5 0 0 1-5 4.500h-21a5 5 0 0 1-5-4.500z", "#4d596c")
        a.path("M13 20h38l-3.400 34.500a5 5 0 0 1-5 4.500H21.400a5 5 0 0 1-5-4.500z", a.tone("#a9b5c7", "#77859b"))
        for x1, x2 in ((23.5, 24.8), (32, 32), (40.5, 39.2)):
            a.line(f"M{x1} 28L{x2} 51", "#55627a", 3)
        a.rect(9, 15, 46, 7, 3, a.tone("#c9d2df", "#98a5b8"))
        a.line("M12.500 15.750h39", "#ffffff", 1.5, 'stroke-opacity="0.6"')
        return a if full else a.line("M25 14.500v-2a3.500 3.500 0 0 1 3.500-3.500h7a3.500 3.500 0 0 1 3.500 3.500v2", "#77859b", 3.4)
    return icon


def computer():
    a = Art()
    a.rect(25, 46, 14, 8, 0, "#6b7689").rect(17, 53, 30, 5, 2.5, "#8a95a8")
    a.block(4, 7, 56, 40, 5, "#5d6980", "#39424f")
    return a.rect(8.500, 11.500, 47, 29, 2, a.tone("#6cbcff", "#2f7fdc")).path("M8.500 36.500L33 11.500h13L17 40.500H10.500a2 2 0 0 1-2-2z", "#ffffff", 'fill-opacity="0.14"')


def drive(light="#4ade80", usb=False):
    def icon():
        a = Art()
        if usb:
            a.rect(21, 4, 22, 16, 2, "#c3ccd9").rect(26, 9, 4, 5, 0.8, "#5b6472").rect(34, 9, 4, 5, 0.8, "#5b6472")
            a.block(14, 18, 36, 42, 6, "#4b9bff", "#2566c4")
            return a.circle(32, 48, 3, "#ffffff", 'fill-opacity="0.8"')
        a.block(5, 16, 54, 33, 5, "#a9b5c7", "#76849a")
        return a.rect(5, 35, 54, 1.2, 0, "#5d6a80").line("M12 42h22", "#e6ebf2", 3).circle(50, 42, 2.6, light)
    return icon


# -- files
def note_sign(a): a.line("M27 31V15l12-2.500V28", "#8a5cf0", 3).circle(23.5, 31, 3.6, "#8a5cf0").circle(35.5, 28.2, 3.6, "#8a5cf0")                       # noqa: E704
def film_sign(a): a.path("M25 15.500v17l14-8.500z", "#e5484d")                                                                                     # noqa: E704
def grid_sign(a):
    for y in (15, 21.5, 28):
        a.rect(18, y, 8, 5, 0.8, "#b7dec5").rect(27.500, y, 9, 5, 0.8, "#d6ecdd").rect(38, y + (3 if y == 15 else 0), 8, 5 - (3 if y == 15 else 0), 0.8, "#d6ecdd")
def slide_sign(a): a.path("M31 14a9.500 9.500 0 1 0 9.500 9.500H31z", "#ff9d62").path("M33.500 11.500V21H43a9.500 9.500 0 0 0-9.500-9.500z", "#e4572e")        # noqa: E704
def code_sign(a): a.line("M26 18l-6.500 6.500L26 31M37 18l6.500 6.500L37 31", "#5b6b84", 3.2)                                                         # noqa: E704
def zip_sign(a):
    for i in range(7):
        a.rect(28 if i % 2 else 32, 6 + i * 4, 4, 4, 0, "#8a6a3a")
def text_sign(a): rows(a, "#a9b4c5", (21, 26.500, 32))                                                                                              # noqa: E704
def web_sign(a): a.circle(31, 23.5, 9.5, "none", 'stroke="#2d78e0" stroke-width="2.4"').path("M21.500 23.500h19M31 14c-5 5.500-5 13.500 0 19 5-5.500 5-13.500 0-19z", "none", 'stroke="#2d78e0" stroke-width="2.2"')   # noqa: E704
def lock_sign(a): a.line("M26.500 21v-3a4.500 4.500 0 0 1 9 0v3", "#5b6b84", 2.8).rect(23, 21, 16, 12, 2, "#5b6b84")                          # noqa: E704


def picture():
    a = sheet(Art())
    a.add('<clipPath id="c"><rect x="17" y="24" width="30" height="26" rx="2"/></clipPath><g clip-path="url(#c)">')
    a.rect(17, 24, 30, 26, 0, a.tone("#8fd3ff", "#dff3ff")).circle(40, 30.5, 3, "#ffc93c").path("M13 51l11-13a1.500 1.500 0 0 1 2.300 0L37 51z", "#2f9e63").path("M28 51l8-9a1.500 1.500 0 0 1 2.300 0L47 51z", "#4fc07f")
    return a.add("</g>")


def plain():
    a = sheet(Art())
    rows(a, "#a9b4c5", (24, 31, 38, 45), 19, 26)
    return a


def blank():
    return sheet(Art())


def program():
    a = Art()
    a.block(6, 8, 52, 48, 6, "#e8edf4", "#c3ccd9")
    a.path("M6 14a6 6 0 0 1 6-6h40a6 6 0 0 1 6 6v4H6z", "#4b9bff")
    import math
    pts = [(32 + r * math.sin((i + o) * math.pi / 4), 37 - r * math.cos((i + o) * math.pi / 4)) for i in range(8) for o, r in ((-.28, 9), (-.18, 12.5), (.18, 12.5), (.28, 9))]
    return a.path("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "z", "#5d6a80").circle(32, 37, 4.2, "#e0e6ee")


def disc():
    a = Art()
    a.circle(32, 33.5, 27, "#76849a").circle(32, 32, 27, a.tone("#eef2f8", "#c3cddb")).circle(32, 32, 10, "#a3b0c3").circle(32, 32, 5, "#5d6a80")
    return a.path("M32 5a27 27 0 0 1 19 8L39 25a10 10 0 0 0-7-3z", "#ffffff", 'fill-opacity="0.7"')


def package():
    return archive()


APPS = {"Files": files, "Settings": settings, "Terminal": terminal, "Browser": browser, "Store": store, "Editor": editor, "Media": media, "Notes": notes,
        "Calendar": calendar, "Calculator": calculator, "Images": images, "Monitor": monitor, "Archive": archive, "Backup": backup, "Screenshot": screenshot,
        "Clock": clock, "Reader": reader, "Security": security, "Installer": installer, "Launcher": launcher, "Welcome": welcome}
PLACES = {"folder": files, "folder-documents": sign(s_doc), "folder-download": sign(s_down), "folder-music": sign(s_music), "folder-pictures": sign(s_pic),
          "folder-videos": sign(s_video), "folder-publicshare": sign(s_share), "folder-templates": sign(s_template), "user-home": sign(s_home),
          "user-desktop": sign(s_desk), "user-trash": trash(False), "user-trash-full": trash(True)}
DEVICES = {"computer": computer, "drive-harddisk": drive(), "drive-removable-media": drive(usb=True), "media-optical": disc}
DOC, SHEET, SLIDE, ZIP, CODE = ("#4b8df5", "#2a62c9"), ("#35b36e", "#1d8148"), ("#f28a3c", "#cf5b1c"), ("#c99a52", "#94682a"), ("#6b7b95", "#46536a")
MIMES = {
    "text-x-generic": plain, "text-plain": plain, "application-octet-stream": blank, "unknown": blank, "empty": blank, "application-x-zerosize": blank,
    "application-pdf": labelled("PDF", "#f0565b", "#c22d35", text_sign), "x-office-document": labelled("DOC", *DOC, text_sign),
    "x-office-spreadsheet": labelled("XLS", *SHEET, grid_sign), "x-office-presentation": labelled("PPT", *SLIDE, slide_sign),
    "application-epub+zip": labelled("EPUB", "#7b61f0", "#5434c4", text_sign), "application-rtf": labelled("RTF", *DOC, text_sign), "text-csv": labelled("CSV", *SHEET, grid_sign),
    "text-markdown": labelled("MD", *CODE, text_sign), "text-html": labelled("HTML", "#f28a3c", "#cf5b1c", web_sign), "text-css": labelled("CSS", *DOC, code_sign),
    "text-x-script": labelled("SH", *CODE, code_sign), "text-x-python": labelled("PY", "#3d7fc4", "#2a5b93", code_sign), "application-javascript": labelled("JS", "#e0b41f", "#a67f08", code_sign),
    "application-json": labelled("JSON", *CODE, code_sign), "application-xml": labelled("XML", *CODE, code_sign), "text-x-csrc": labelled("C", *DOC, code_sign),
    "text-x-c++src": labelled("C++", *DOC, code_sign), "text-x-java": labelled("JAVA", "#e5575f", "#b3323a", code_sign), "application-x-php": labelled("PHP", "#7b61f0", "#5434c4", code_sign),
    "image-x-generic": picture, "audio-x-generic": labelled("AUDIO", "#9b7bff", "#6a3fdc", note_sign), "video-x-generic": labelled("VIDEO", "#f0565b", "#c22d35", film_sign),
    "package-x-generic": labelled("ZIP", *ZIP, zip_sign), "application-vnd.debian.binary-package": package, "font-x-generic": lambda: word(sheet(Art()), "Aa", 32, 45, 24, "#46536a"),
    "application-x-executable": program, "application-certificate": labelled("KEY", *CODE, lock_sign), "application-x-cd-image": disc,
    "text-calendar": calendar, "text-vcard": labelled("VCF", *DOC, text_sign), "application-x-subrip": labelled("SRT", *CODE, text_sign),
}
ALIASES = {        # the same picture under the other names that file types go by
    "x-office-document": ["application-msword", "application-vnd.openxmlformats-officedocument.wordprocessingml.document", "application-vnd.oasis.opendocument.text"],
    "x-office-spreadsheet": ["application-vnd.ms-excel", "application-vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application-vnd.oasis.opendocument.spreadsheet"],
    "x-office-presentation": ["application-vnd.ms-powerpoint", "application-vnd.openxmlformats-officedocument.presentationml.presentation", "application-vnd.oasis.opendocument.presentation"],
    "package-x-generic": ["application-zip", "application-x-tar", "application-x-compressed-tar", "application-x-7z-compressed", "application-vnd.rar", "application-gzip", "application-x-xz-compressed-tar"],
    "application-vnd.debian.binary-package": ["application-x-deb", "deb"], "application-x-cd-image": ["application-vnd.efi.iso", "application-x-iso9660-image"],
    "text-x-script": ["application-x-shellscript", "text-x-shellscript"], "text-x-python": ["text-x-python3"], "application-xml": ["text-xml"], "text-x-csrc": ["text-x-chdr"],
    "application-javascript": ["text-javascript"], "application-x-executable": ["application-x-sharedlib", "application-x-desktop"],
}


def main():
    import shutil
    for folder_, icons in ((DATA / "hicolor/scalable/apps", {f"org.nexusos.{k}": v for k, v in APPS.items()}), (DATA / "Ashref/scalable/places", PLACES),
                           (DATA / "Ashref/scalable/devices", DEVICES), (DATA / "Ashref/scalable/mimetypes", MIMES)):
        shutil.rmtree(folder_, ignore_errors=True)
        folder_.mkdir(parents=True)
        for name, draw in icons.items():
            text = draw().svg()
            for n in (name, *(ALIASES.get(name, ()) if icons is MIMES else ())):
                (folder_ / f"{n}.svg").write_text(text)
    contexts = (("places", "Places"), ("devices", "Devices"), ("mimetypes", "MimeTypes"))
    (DATA / "Ashref/index.theme").write_text(
        "[Icon Theme]\nName=Ashref\nComment=The folders, files and places of Ashref OS\nInherits=Adwaita,hicolor\n"
        f"Directories={','.join(f'scalable/{d}' for d, _c in contexts)}\n" +
        "".join(f"\n[scalable/{d}]\nContext={c}\nSize=64\nType=Scalable\nMinSize=8\nMaxSize=512\n" for d, c in contexts))


if __name__ == "__main__":
    main()
