#!/usr/bin/env python3
"""The icons of the applications, drawn after the design sheet of Ashref OS (20 core applications).

Every icon is drawn on a sheet of 400 by 400 and written as SVG, so it is sharp at every size. They go into data/icons/Ashref-apps, and
every template gets a second icon theme, Ashref-apps-NAME: these icons for the applications, the template's for everything else.
Usage: tools/appicons.py [--sheet FILE.png]
"""
from __future__ import annotations

import math
import re
import shutil
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data/icons"
BOX = "8 8 384 384"


class Icon:
    def __init__(self):
        self.defs, self.body, self.n = [], [], 0

    def fill(self, *stops, way=(0, 0, 0, 1)) -> str:
        """A gradient. stops: colour, or (offset, colour[, opacity]); way: from and to, in parts of the shape."""
        self.n += 1
        if not isinstance(stops[0], tuple):
            stops = [(i / (len(stops) - 1), c) for i, c in enumerate(stops)]
        s = "".join(f'<stop offset="{o[0]:g}" stop-color="{o[1]}"' + (f' stop-opacity="{o[2]:g}"' if len(o) > 2 else "") + "/>" for o in stops)
        self.defs.append(f'<linearGradient id="g{self.n}" x1="{way[0]}" y1="{way[1]}" x2="{way[2]}" y2="{way[3]}">{s}</linearGradient>')
        return f"url(#g{self.n})"

    def across(self, x1, y1, x2, y2, *stops) -> str:
        """The same between two points of the sheet: for strokes, which can be flat."""
        self.n += 1
        s = "".join(f'<stop offset="{i / (len(stops) - 1):g}" stop-color="{c}"/>' for i, c in enumerate(stops))
        self.defs.append(f'<linearGradient id="g{self.n}" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{s}</linearGradient>')
        return f"url(#g{self.n})"

    def round(self, *stops, cx=0.5, cy=0.5, r=0.5) -> str:
        self.n += 1
        s = "".join(f'<stop offset="{o[0]:g}" stop-color="{o[1]}"' + (f' stop-opacity="{o[2]:g}"' if len(o) > 2 else "") + "/>" for o in stops)
        self.defs.append(f'<radialGradient id="g{self.n}" cx="{cx}" cy="{cy}" r="{r}">{s}</radialGradient>')
        return f"url(#g{self.n})"

    def cut(self, shape: str) -> str:
        self.n += 1
        self.defs.append(f'<clipPath id="c{self.n}">{shape}</clipPath>')
        return f'clip-path="url(#c{self.n})"'

    def soft(self, by: float) -> str:
        self.n += 1
        self.defs.append(f'<filter id="f{self.n}" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="{by:g}"/></filter>')
        return f'filter="url(#f{self.n})"'

    def add(self, *parts: str) -> "Icon":
        self.body += parts
        return self

    def path(self, d, fill="none", more="") -> "Icon":
        return self.add(f'<path d="{d}" fill="{fill}" {more}/>')

    def line(self, d, color, w, more="") -> "Icon":
        return self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w:g}" stroke-linecap="round" stroke-linejoin="round" {more}/>')

    def rect(self, x, y, w, h, r, fill, more="") -> "Icon":
        return self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{r:g}" fill="{fill}" {more}/>')

    def disc(self, x, y, r, fill, more="") -> "Icon":
        return self.add(f'<circle cx="{x:g}" cy="{y:g}" r="{r:g}" fill="{fill}" {more}/>')

    def shade(self, shape: str, down=8, by=8, dark=0.34) -> "Icon":
        """The shadow a shape throws. shape: an element without a fill."""
        return self.add(f'<g transform="translate(0 {down})" opacity="{dark}" {self.soft(by)}>{shape}</g>')

    def svg(self) -> str:
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="{BOX}"><defs>{"".join(self.defs)}</defs>{"".join(self.body)}</svg>\n'


def r_(x, y, w, h, r):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"/>'


def p_(d):
    return f'<path d="{d}"/>'


def outline(text: str, size: float, x: float, y: float, bold=True) -> str:
    """Digits as a shape, so that no typeface is needed to show them."""
    import cairo
    c = cairo.Context(cairo.RecordingSurface(cairo.Content.ALPHA, None))
    c.select_font_face("Liberation Sans", cairo.FontSlant.NORMAL, cairo.FontWeight.BOLD if bold else cairo.FontWeight.NORMAL)
    c.set_font_size(size)
    c.move_to(x - c.text_extents(text).x_advance / 2, y)
    c.text_path(text)
    return "".join("MLCZ"[kind] + " ".join(f"{v:.1f}" for v in at) for kind, at in c.copy_path())


def tile(i: Icon, x, y, w, h, r, top, foot, rim="#ffffff", rim_top=0.45, more=()) -> Icon:
    """The body most icons share: a rounded square with light on its upper edge."""
    i.shade(r_(x, y, w, h, r))
    i.rect(x, y, w, h, r, i.fill(top, *more, foot))
    return i.rect(x + 1.5, y + 1.5, w - 3, h - 3, r - 1.5, "none", f'stroke="{i.fill((0, rim, rim_top), (0.35, rim, 0.10), (1, rim, 0.06))}" stroke-width="3"')


A_LEFT = "M-3.5-100H8L-3-38 -26 8C-18 13-7 19-22 22L-46 45C-73 55-97 69-118 103Z"
def letter(i: Icon, cx, cy, k) -> Icon:
    """The A of Ashref OS, folded from one ribbon."""
    a = i.fill("#ffffff", "#f3e9ff", "#c9a4f6", way=(0.7, 0, 0.3, 1))
    b = i.fill((0, "#ffffff"), (0.35, "#fbf6ff"), (0.72, "#b98df0"), (1, "#e9d9ff"), way=(0.1, 0, 0.9, 1))
    c = i.fill("#efe2ff", "#cfaef8", way=(1, 0, 0, 1))
    return i.add(f'<g transform="translate({cx} {cy}) scale({k})">'
                 f'<path d="M-10-102C-13-102-15-100-16-97L-118 102C-92 82-72 73-44 67L-38 45 0-41 6-102Z" fill="{a}"/>'
                 f'<path d="M-38 45L-44 67C-18 62 10 63 31 67 22 55 12 45-4 44-16 43-27 44-38 45Z" fill="{c}"/>'
                 f'<path d="M-3-102H9C13-102 15-100 16-97L117 101C103 92 86 85 66 81 58 79 54 74 51 67L1-43C-3-52-6-88-3-102Z" fill="{b}"/></g>')


# ------------------------------------------------------------------------------------------------------------ the twenty
def archive() -> Icon:
    i = Icon()
    body = "M28 90C28 58 42 38 70 38H330C358 38 374 58 374 90V330C374 354 360 370 336 370H66C42 370 28 354 28 330Z"
    i.shade(p_(body)).path(body, i.fill("#b8620d", "#a8540a"))
    face = body.replace("330", "314").replace("354", "340").replace("370", "354").replace("336", "336")
    i.path(face, i.fill((0, "#f5a62c"), (0.5, "#f39a22"), (1, "#ea8416")))
    flap = "M28 90C28 58 42 38 70 38H330C358 38 374 58 374 90V146C374 162 368 170 354 176L222 232C208 238 194 238 180 232L48 176C34 170 28 162 28 146Z"
    i.add(f'<g opacity="0.38" transform="translate(0 7)" {i.soft(5)}>{p_(flap)}</g>'.replace("<path", '<path fill="#8a4300"'))
    i.path(flap, i.fill((0, "#ffc24d"), (0.24, "#fbb23c"), (1, "#f49b20")))
    i.path("M28 88C30 58 44 38 70 38H330C356 38 372 58 374 88Z", i.fill((0, "#ffd68a", 0.35), (1, "#ffe0a0", 0.75)))
    i.line("M30 146C30 160 36 168 50 174L180 229C194 235 208 235 222 229L352 174C366 168 372 160 372 146", "#ffd482", 2.5, 'opacity="0.8"')
    i.rect(176, 36, 52, 150, 4, i.fill("#6b4c30", "#4a3220", way=(0, 0, 1, 0)))
    for n in range(12):
        y = 42 + n * 11
        i.line(f"M{188 if n % 2 else 199} {y}h{16 if n % 2 else 17}", i.across(186, 0, 218, 0, "#c99a53", "#f2d59a"), 5.2)
    i.add(f'<g transform="translate(3 7)" opacity="0.42" {i.soft(5)}><path d="M172 186c0-20 14-30 30-30s30 10 30 30c0 12-6 18-6 26l4 58c1 16-10 25-28 25s-29-9-28-25l4-58c0-8-6-14-6-26z" fill="#6b3400"/></g>')
    i.path("M172 186c0-20 14-30 30-30s30 10 30 30c0 12-7 18-8 26-1 5-6 8-22 8s-21-3-22-8c-1-8-8-14-8-26z", i.fill("#f0d2a0", "#c4965c", way=(0, 0, 1, 1)))
    i.path("M190 176h24l6 36h-36z", i.fill("#d9b27a", "#a87a44"))
    i.path("M184 208h36l9 60c2 16-10 26-27 26s-29-10-27-26zM202 254a14 14 0 1 0 .1 0z", i.fill("#eccb95", "#b98a50", way=(0, 0, 1, 1)), 'fill-rule="evenodd"')
    return i.disc(202, 268, 14, "#8a4a12").line("M189 263a14 14 0 0 1 26 0", "#5f2f08", 3)


def backup() -> Icon:
    i = Icon()
    ring = "M65 176A146 146 0 1 1 91 292"
    i.disc(209, 200, 132, i.fill("#0d3f47", "#0a2a32"))
    i.add(f'<g opacity="0.4" transform="translate(0 7)" {i.soft(7)}><path d="{ring}" fill="none" stroke="#000" stroke-width="36"/></g>')
    i.add(f'<path d="{ring}" fill="none" stroke="{i.across(200, 30, 200, 370, "#48e0d2", "#3cc4c2", "#2f9fae")}" stroke-width="37"/>')
    i.path("M20 178H108C116 178 120 185 115 192L71 249C67 254 61 254 57 249L13 192C8 185 12 178 20 178Z", i.fill("#46d2c8", "#35aeb4"))
    i.add(f'<g opacity="0.5" transform="translate(0 6)" {i.soft(6)}>{p_("M162 122H254C264 122 270 128 272 138L290 236V262C290 272 284 278 274 278H142C132 278 126 272 126 262V236L144 138C146 128 152 122 162 122Z")}</g>')
    i.path("M162 121H254C264 121 270 127 272 137L290 236H126L144 137C146 127 152 121 162 121Z", i.fill("#c3ccd3", "#9ba8b2"))
    i.path("M162 121H254C264 121 270 127 272 137H144C146 127 152 121 162 121Z", "#ffffff", 'opacity="0.28"')
    i.rect(126, 226, 164, 52, 13, i.fill("#aab6bf", "#8d9ba6")).rect(136, 234, 144, 34, 9, i.fill("#22343c", "#31454e"))
    return i.disc(257, 250, 7, "#4fe3d6").disc(257, 250, 11, "#4fe3d6", 'opacity="0.25"')


def calculator() -> Icon:
    i = Icon()
    i.shade(r_(43, 27, 314, 346, 34)).rect(43, 27, 314, 346, 34, i.fill("#26296f", "#1f2060"))
    i.rect(43, 27, 314, 338, 34, i.fill("#3e4b9f", "#2d3383", "#2a2c74")).rect(45, 29, 310, 334, 32, "none", 'stroke="#7f8ce0" stroke-opacity="0.45" stroke-width="3"')
    i.rect(56, 40, 288, 312, 24, "none", 'stroke="#1c2060" stroke-opacity="0.45" stroke-width="4"')
    i.rect(74, 60, 254, 78, 13, "#151a4a").rect(77, 64, 247, 72, 10, i.fill("#aebfcd", "#cddae3", "#d8e3ea"))
    i.path(outline("128", 62, 257, 121, False), "#22303f")
    key, y3 = i.fill("#d9c9f8", "#b49ce6"), (166, 230, 293)
    for y in y3:
        for x in (78, 143, 208):
            i.rect(x, y + 4, 48, 46, 12, "#171a52", 'opacity="0.55"').rect(x, y, 48, 46, 12, key).line(f"M{x + 11} {y + 2.5}h26", "#ffffff", 2.4, 'opacity="0.55"')
    i.rect(272, 170, 49, 46, 12, "#171a52", 'opacity="0.55"').rect(272, 166, 49, 46, 12, i.fill("#ff8f86", "#f0625f")).line("M283 168.500h27", "#ffffff", 2.4, 'opacity="0.5"')
    i.rect(272, 234, 49, 109, 12, "#171a52", 'opacity="0.55"').rect(272, 230, 49, 109, 12, i.fill("#ff9a5e", "#f2703c")).line("M283 232.500h27", "#ffffff", 2.4, 'opacity="0.5"')
    return i.line("M285 278h24M285 292h24", "#ffffff", 5.4)


def calendar() -> Icon:
    i = Icon()
    i.shade(r_(28, 42, 346, 330, 38)).rect(28, 60, 346, 311, 38, i.fill("#c9cfdc", "#aab2c6"))
    i.rect(28, 42, 346, 314, 38, i.fill("#ffffff", "#ffffff", "#f1f3f8"))
    i.path("M28 126V80C28 56 42 42 66 42H336C360 42 374 56 374 80V126Z", i.fill("#ff6f73", "#f9444f"))
    i.line("M34 72C38 54 48 45 66 44H336C354 45 364 54 368 72", "#ffffff", 2.6, 'opacity="0.35"')
    for x in (113, 292):
        i.disc(x, 78, 17, "#8f1f2c").disc(x, 80, 13, "#3a1a22")
        i.rect(x - 11, 10, 22, 76, 11, i.fill("#dfe4ea", "#8f99a6", "#c3cad2", way=(0, 0, 1, 0))).rect(x - 11, 10, 22, 76, 11, i.fill((0, "#ffffff", 0.3), (0.6, "#ffffff", 0), (1, "#20262e", 0.5)))
    return i.path(outline("23", 196, 202, 308), i.fill("#ff5a63", "#f5404c"))


def clock() -> Icon:
    i = Icon()
    i.shade('<circle cx="200" cy="200" r="178"/>').disc(200, 200, 180, i.fill("#c3cddb", "#8796ac", "#64748d", way=(0.2, 0, 0.8, 1)))
    i.disc(200, 200, 177, "none", 'stroke="#ffffff" stroke-opacity="0.35" stroke-width="3"').disc(200, 200, 158, "#4b5a70")
    i.disc(200, 200, 154, "#141b26").disc(200, 203, 151, i.fill("#1c2633", "#263342"))
    for n in range(12):
        a, long = math.radians(n * 30), n % 3 == 0
        r1, r2 = 139, 112 if long else 115
        i.add(f'<path d="M{200 + r1 * math.sin(a):.1f} {200 - r1 * math.cos(a):.1f}L{200 + r2 * math.sin(a):.1f} {200 - r2 * math.cos(a):.1f}" stroke="{"#aeb9c6" if long else "#8593a3"}" stroke-width="{10 if long else 8.5}"/>')
    i.add(f'<g opacity="0.5" transform="translate(3 7)" {i.soft(4)}><path d="M200 200L129 153M200 200L294 118M200 200L114 292" fill="none" stroke="#000" stroke-width="11" stroke-linecap="round"/></g>')
    i.line("M200 200L115 291", "#ef4b52", 7).line("M200 200L129 153", "#ffffff", 13).line("M200 200L294 118", "#ffffff", 12)
    return i.disc(200, 200, 19, "#ffffff").disc(200, 200, 11.5, i.fill("#e0414b", "#b5202f"))


def files() -> Icon:
    i = Icon()
    back = "M33 74C33 54 44 43 62 43H146C158 43 165 47 172 56L186 72H340C358 72 369 84 369 102V300H33Z"
    i.shade(p_("M34 60H368L384 190 372 354H28L16 190Z")).path(back, i.fill("#2a8ae0", "#1560bd"))
    i.line("M35 78C35 56 46 45 62 45H146C157 45 163 49 170 57L185 74H340C356 74 366 85 367 100", "#7fc0ff", 2.6, 'opacity="0.6"')
    i.rect(72, 96, 260, 90, 9, i.fill("#c3d8f6", "#9dbfee")).rect(54, 115, 294, 110, 10, i.fill("#ffffff", "#dfe9f8"))
    front = "M18 184C16 170 24 163 38 163H190C202 163 208 159 215 151L220 146C227 138 233 136 244 136H362C378 136 387 146 385 160L369 326C367 344 356 354 340 354H62C46 354 35 344 33 326Z"
    i.add(f'<g opacity="0.30" transform="translate(0 -5)" {i.soft(6)}><path d="{front}" fill="#0a2d66"/></g>')
    i.path(front, i.fill("#47aef6", "#2f8fe9", "#1c6fd3"))
    return i.line("M20 180C19 170 26 165 38 165H190C203 165 210 161 217 153L222 147C229 140 234 138 244 138H362C375 138 383 145 383 157", "#a9dcff", 2.8, 'opacity="0.75"')


def images() -> Icon:
    i = Icon()
    i.add('<g transform="rotate(-14.500 175 190)">').shade(r_(34, 58, 292, 262, 26), 6, 7, 0.3).rect(34, 58, 292, 262, 26, i.fill("#ffffff", "#e7ebf7"))
    i.rect(54, 80, 252, 218, 10, i.fill((0, "#33c4f0"), (0.45, "#3a8be8"), (0.75, "#7a55e6"), (1, "#9a48e2"), way=(0.4, 0, 0.3, 1))).add("</g>")
    i.shade(r_(89, 98, 299, 234, 26), 7, 8, 0.4).rect(89, 98, 299, 234, 26, i.fill("#ffffff", "#ffffff", "#e6eaf6"))
    clip = i.cut(r_(109, 118, 259, 194, 11))
    i.add(f"<g {clip}>").rect(109, 118, 259, 194, 0, i.fill("#f79a3a", "#fb8d4c", "#f7a24a", way=(0.8, 0, 0.2, 1))).rect(109, 118, 259, 194, 0, i.fill((0, "#ff6a4a", 0.55), (0.6, "#ff8a4a", 0), way=(0, 0.8, 1, 0.2)))
    i.disc(290, 170, 26, i.fill("#ffe0a8", "#ffd08a"))
    i.path("M95 290L172 200C182 188 198 188 208 200L320 330H95Z", i.fill("#4a5a92", "#2b3768"))
    i.path("M230 285L282 232C292 221 304 221 314 230L385 290V330H270Z", i.fill("#3f4f88", "#293562"))
    i.path("M208 200L320 330H270Z", "#1c2650", 'opacity="0.25"').add("</g>")
    return i.rect(109, 118, 259, 194, 11, "none", 'stroke="#1b2140" stroke-opacity="0.12" stroke-width="2"')


def media() -> Icon:
    i = Icon()
    i.line("M62 111C22 166 22 238 62 298", i.across(0, 110, 0, 300, "#d07bf5", "#7a35c8"), 9.5, 'opacity="0.9"').line("M297 79C364 148 364 254 297 321", i.across(0, 80, 0, 320, "#5f33b8", "#7b3fd0", "#6a2fc0"), 9)
    body = "M70 72C70 40 94 22 124 34 132 37 340 158 352 168 378 186 378 212 352 230 340 240 136 360 126 364 96 376 70 360 70 328Z"
    i.shade(p_(body)).path(body, i.fill("#ee57f3", "#b935de", "#7627bd", way=(0.4, 0, 0.5, 1)))
    i.path(body, "none", f'stroke="{i.fill((0, "#ffc4ff", 0.8), (0.5, "#f0a0ff", 0.35), (1, "#c98bff", 0.5))}" stroke-width="3.500"')
    clip = i.cut(p_(body))
    i.add(f"<g {clip}>").line("M97 131C62 176 62 226 97 273M118 157C96 184 96 214 118 243M273 153C297 184 297 214 273 246M297 119C340 172 340 228 297 283", "#efc0ff", 9, 'opacity="0.62"').add("</g>")
    play = "M150 156C150 143 160 139 171 145L246 189C254 194 254 206 246 211L171 255C160 261 150 257 150 244Z"
    i.add(f'<g opacity="0.35" transform="translate(2 7)" {i.soft(6)}><path d="{play}" fill="#3b0a66"/></g>')
    return i.path(play, i.fill("#ffffff", "#ecdcfb"))


def notes() -> Icon:
    i = Icon()
    i.shade(r_(28, 27, 346, 344, 40)).rect(28, 50, 346, 321, 40, i.fill("#e2c98a", "#c8a963")).rect(28, 27, 346, 330, 40, i.fill("#fff8d6", "#fdf2c0"))
    i.path("M28 106V67C28 42 43 27 68 27H334C359 27 374 42 374 67V106Z", i.fill("#ffdc3c", "#fcc516")).line("M34 58C38 40 50 30 68 29H334C352 30 364 40 368 58", "#fff6b8", 2.8, 'opacity="0.8"')
    i.add('<path d="M28 107H374" stroke="#e79a35" stroke-width="5"/>').add('<path d="M28 158H374M28 207H374M28 256H374M28 306H374" stroke="#d8c496" stroke-width="3.200"/>')
    i.add('<path d="M86 110V355" stroke="#ec6e66" stroke-width="3.600"/>')
    i.add('<g transform="translate(240 331) rotate(-49.500)">').add(f'<g opacity="0.34" transform="translate(-3 9)" {i.soft(5)}><path d="M0 0L38-17H205C216-17 222-10 222 0S216 17 205 17H38Z" fill="#6b4a00"/></g>')
    i.path("M0 0L38-17V17Z", i.fill("#f6dcae", "#dfb27a")).path("M0 0L15-7V7Z", "#23252b")
    i.path("M36-17H172V17H36L42 11 36 5.500 42 0 36-5.500 42-11Z", i.fill((0, "#fbc55c"), (0.34, "#f4ad3c"), (0.36, "#ec9a2a"), (0.68, "#e88f22"), (0.70, "#c9741a"), (1, "#bd6912")))
    i.rect(170, -17.5, 25, 35, 2, i.fill("#e6edf2", "#a9bac6", "#7f929f")).add('<path d="M178-17V17M187-17V17" stroke="#6d808d" stroke-opacity="0.55" stroke-width="2"/>')
    return i.path("M195-17H207C217-17 223-10 223 0S217 17 207 17H195Z", i.fill("#ff9a90", "#e8564f")).add("</g>")


def reader() -> Icon:
    i = Icon()
    cover = "M10 104C10 90 18 82 32 82H368C382 82 390 90 390 104V318C390 332 382 340 368 340H236C230 340 232 354 222 354H178C168 354 170 340 164 340H32C18 340 10 332 10 318Z"
    i.shade(p_(cover)).path(cover, i.fill("#3f9a63", "#2b7a4b", "#1d5e38")).line("M12 102C13 90 20 84 32 84H368C380 84 387 90 388 102", "#9be0b0", 2.6, 'opacity="0.5"')
    under = "M37 72C36 66 40 62 46 62H354C360 62 364 66 363 72V306C363 311 360 314 355 314 300 308 240 310 202 328 164 310 100 308 45 314 40 314 37 311 37 306Z"
    i.path(under, i.fill("#e9dcbd", "#d2bf95")).line("M46 300C100 295 160 298 202 318 244 298 304 295 354 300", "#b39d70", 2, 'opacity="0.55"')
    left = "M202 72C164 46 104 36 62 45 58 46 57 48 57 52V280C57 285 60 287 64 286 112 280 168 294 202 328Z"
    i.add(f'<g opacity="0.25" transform="translate(0 5)" {i.soft(4)}><path d="{left}" fill="#5c4a22"/></g>')
    i.path(left, i.fill((0, "#fff9e8"), (0.7, "#fbf0d4"), (0.93, "#ead9b2"), (1, "#c9b283"), way=(0, 0, 1, 0)))
    i.path("M202 72C240 46 300 36 338 45 342 46 343 48 343 52V280C343 285 340 287 336 286 288 280 236 294 202 328Z", i.fill((0, "#d9c79d"), (0.08, "#f0e3c2"), (0.3, "#fdf6e2"), (1, "#fff9e8"), way=(0, 0, 1, 0)))
    for n in range(7):
        y = 86 + n * 25.5
        i.line(f"M88 {y}C116 {y - 1} 144 {y + 4} 172 {y + 17}", "#e0c493", 7)
        if n > 2:
            i.line(f"M228 {y + 17}C256 {y + 4} {284 if n < 6 else 272} {y} {318 if n < 6 else 285} {y - 1 if n < 6 else y + 1}", "#e0c493", 7)
    i.line("M282 86C296 84 306 84 318 85M282 112C296 110 306 109 318 110M282 138C296 135 306 134 318 135", "#e0c493", 7)
    i.add(f'<g opacity="0.3" transform="translate(3 5)" {i.soft(4)}><path d="M226 62L270 48V160L248 148 226 170Z" fill="#5c1a22"/></g>')
    return i.path("M225 61C240 55 254 51 270 47V160L249 147 225 169Z", i.fill("#e0566a", "#c5304a", "#ae2440"))


def screenshot() -> Icon:
    i = tile(Icon(), 28, 28, 346, 344, 46, "#1fc0fb", "#0a86ee")
    white = i.across(0, 70, 0, 332, "#ffffff", "#e3f2ff")
    i.line("M75 129V90C75 80 80 75 90 75H132M269 75H312C322 75 327 80 327 90V129M327 272V311C327 321 322 326 312 326H269M132 326H90C80 326 75 321 75 311V272", white, 12)
    cam = "M122 146H150L160 129C163 123 168 120 175 120H227C234 120 239 123 242 129L252 146H280C293 146 301 154 301 167V251C301 264 293 272 280 272H122C109 272 101 264 101 251V167C101 154 109 146 122 146Z"
    i.add(f'<g opacity="0.45" transform="translate(0 9)" {i.soft(8)}><path d="{cam}" fill="#04396f"/></g>').path(cam, i.fill("#f4f8fb", "#cfdbe6", "#a9bccd"))
    i.path("M122 146H150L160 129C163 123 168 120 175 120H227C234 120 239 123 242 129L252 146H280C293 146 301 154 301 167H101C101 154 109 146 122 146Z", "#ffffff", 'opacity="0.35"')
    i.disc(272, 169, 9, "#7f97ad").disc(272, 169, 5.5, "#4d6379")
    i.disc(201, 206, 56, i.fill("#ffffff", "#a8b9c9")).disc(201, 206, 49, i.fill("#90a4b7", "#dde7ef")).disc(201, 206, 45, i.round((0, "#24516f"), (0.55, "#17324c"), (1, "#0c1b2d"), cx=0.4, cy=0.35, r=0.75))
    i.disc(201, 206, 28, "#0b1a2c", 'opacity="0.55"').path("M204 246C222 246 240 232 241 212 230 210 216 218 208 230Z", i.fill("#5a35c8", "#a35cf0"), 'opacity="0.9"')
    return i.disc(185, 190, 10, "#9fd4ea", 'opacity="0.85"').disc(214, 222, 4, "#c9b3ff", 'opacity="0.5"')


def settings() -> Icon:
    i, pts = Icon(), []
    for n in range(8):
        for off, r in ((-23.5, 133), (-9.4, 178), (9.4, 178), (23.5, 133)):
            pts.append((math.radians(n * 45 + off), r))
    ring = "M" + "L".join(f"{203 + r * math.sin(a):.1f} {200 - r * math.cos(a):.1f}" for a, r in pts) + "Z"
    hole = "M203 155a45 45 0 1 0 .1 0z"
    i.add(f'<g opacity="0.38" transform="translate(0 9)" {i.soft(8)}><path d="{ring}{hole}" fill-rule="evenodd" stroke="#000" stroke-width="10" stroke-linejoin="round"/></g>')
    steel = i.fill("#d3d8e0", "#a3abb8", "#7e8797", way=(0.2, 0, 0.8, 1))
    i.path(ring + hole, steel, f'fill-rule="evenodd" stroke="{steel}" stroke-width="10" stroke-linejoin="round"')
    i.path(ring, "none", f'stroke="{i.fill((0, "#ffffff", 0.75), (0.4, "#ffffff", 0.15), (1, "#ffffff", 0.05))}" stroke-width="3" stroke-linejoin="round"')
    trough = "M203 97a103 103 0 1 0 .1 0zM203 130a70 70 0 1 1-.1 0z"
    i.path(trough, i.fill("#3a4463", "#515c7f"), 'fill-rule="evenodd"').disc(203, 200, 102, "none", 'stroke="#2b3450" stroke-opacity="0.7" stroke-width="3"')
    i.path("M203 128a72 72 0 1 0 .1 0zM203 155a45 45 0 1 1-.1 0z", i.fill("#d9dee5", "#a4acb9", "#8c95a4", way=(0.2, 0, 0.8, 1)), 'fill-rule="evenodd"')
    return i.disc(203, 200, 70.5, "none", 'stroke="#ffffff" stroke-opacity="0.4" stroke-width="2.500"').disc(203, 200, 46, "none", 'stroke="#59627a" stroke-width="3"')


def store() -> Icon:
    i = Icon()
    i.shade(p_("M58 120H342L361 350C361 364 352 372 340 372H60C46 372 37 362 38 350Z"))
    i.path("M68 90H331L326 105 342 124H58L76 106Z", i.fill("#0f7d57", "#075c40")).path("M68 90H331L328 98H72Z", "#4ddfa3", 'opacity="0.55"')
    i.line("M131 100V92C131 54 160 27 200 27S269 54 269 92V100", i.across(0, 20, 0, 110, "#5fe6ae", "#35c88d"), 15)
    body = "M58 121H342L361 348C362 362 353 372 340 372H60C46 372 37 362 38 348Z"
    i.path(body, i.fill("#22c283", "#12a56d", "#0a8d5b")).add('<path d="M59 123H341" stroke="#8ff5cb" stroke-opacity="0.7" stroke-width="3"/>')
    i.path("M300 121H342L361 348C362 362 353 372 340 372H322Z", "#04573a", 'opacity="0.14"')
    for x in (131, 269):
        i.disc(x, 156, 13, "#075c40").disc(x, 158, 9, "#05402d")
    return i.line("M131 96V150M269 96V150", i.across(0, 90, 0, 155, "#52dda4", "#6ceab8"), 15)


def hub() -> Icon:
    i = tile(Icon(), 29, 29, 343, 343, 46, "#9548ff", "#6422d8")
    spots = [(201 + 126 * math.sin(math.radians(a)), 202 - 126 * math.cos(math.radians(a))) for a in range(0, 360, 60)]
    net = f"M201 202" + "".join(f"M201 202L{x:.1f} {y:.1f}" for x, y in spots)
    i.add(f'<g opacity="0.45" transform="translate(0 6)" {i.soft(5)}><circle cx="201" cy="202" r="124" fill="none" stroke="#2f0a86" stroke-width="10"/><path d="{net}" stroke="#2f0a86" stroke-width="12"/><circle cx="201" cy="202" r="83" fill="#2f0a86"/></g>')
    lilac = i.across(0, 70, 0, 330, "#cf8dff", "#a868ff", "#8d57ff")
    i.disc(201, 202, 124, "none", f'stroke="{lilac}" stroke-width="9"').add(f'<path d="{net}" stroke="{lilac}" stroke-width="11"/>')
    for n, (x, y) in enumerate(spots):
        i.disc(x, y, 23, i.fill("#dfa2ff", "#a566ff") if y < 202 else i.fill("#a878ff", "#7d4dff"))
    i.disc(201, 202, 83, i.fill("#b166ff", "#7b3cf0")).disc(201, 202, 81.5, "none", f'stroke="{i.fill((0, "#ffffff", 0.45), (0.6, "#ffffff", 0.05))}" stroke-width="3"')
    return letter(i, 202, 199, 0.445)


def monitor() -> Icon:
    i = Icon()
    i.shade(r_(28, 28, 344, 344, 46)).rect(28, 28, 344, 344, 46, i.fill("#92a5c2", "#66789a", "#4d5d7d")).rect(30, 30, 340, 340, 44, "none", 'stroke="#ffffff" stroke-opacity="0.32" stroke-width="3"')
    i.rect(49, 50, 302, 301, 25, "#0b1322").rect(52, 54, 297, 296, 23, i.fill("#16233a", "#101b2f"))
    i.add('<path d="M102 54V350M152 54V350M202 54V350M252 54V350M302 54V350M52 98H349M52 148H349M52 198H349M52 248H349M52 298H349" stroke="#3b5f86" stroke-opacity="0.34" stroke-width="2"/>')
    pulse, hue = "M64 198H98L117 169 137 214 162 101 188 271 209 198H238L256 159 273 198H336", i.across(62, 0, 338, 0, "#1ba4ff", "#2ce0e6", "#3ce6a4", "#7be04a")
    i.add(f'<g opacity="0.7" {i.soft(7)}><path d="{pulse}" fill="none" stroke="{hue}" stroke-width="12" stroke-linejoin="round"/></g>').line(pulse, hue, 8.5)
    pins = "".join(f"M{x} 228V388" for x in (272, 295, 319, 343)) + "".join(f"M228 {y}H386" for y in (271, 294, 316, 339))
    i.add(f'<g opacity="0.55" transform="translate(0 6)" {i.soft(6)}>{r_(244, 246, 126, 122, 18)}</g>').line(pins, i.across(0, 228, 0, 388, "#a9c3dc", "#6e8bab"), 9)
    i.rect(245, 246, 125, 121, 19, i.fill("#7390b0", "#486482")).rect(247, 248, 121, 117, 17, "none", 'stroke="#c5dcf2" stroke-opacity="0.5" stroke-width="3"').rect(256, 257, 103, 99, 12, i.fill("#1d3049", "#263d5a"))
    return i.rect(271, 272, 72, 68, 6, i.fill("#9ad8f7", "#5fa9de", way=(0, 0, 1, 1)), 'stroke="#c9eeff" stroke-opacity="0.8" stroke-width="3"').path("M280 330V298C284 284 296 278 316 282L308 300 318 308V332H288Z", "#d8f3ff", 'opacity="0.5"')


def terminal() -> Icon:
    i = tile(Icon(), 29, 28, 345, 344, 42, "#64517c", "#42304f", more=("#54426a",))
    for x, c, d in ((70, "#ffa08e", "#f27f70"), (112, "#ffc04e", "#f2a52c"), (154, "#5edd78", "#38c25a")):
        i.disc(x, 63, 13, i.fill(c, d))
    i.rect(49, 92, 306, 260, 24, "#120a1a").rect(52, 96, 301, 255, 22, i.fill("#1a1024", "#251732"))
    i.add(f'<g opacity="0.55" {i.soft(6)}><path d="M93 538L128 571 93 604" transform="translate(0 -400)" fill="none" stroke="#2fe0f0" stroke-width="13"/></g>')
    i.add(f'<path d="M93 137L129 171 93 205" fill="none" stroke="{i.across(0, 135, 0, 205, "#6ff3fb", "#2fd3ea")}" stroke-width="12"/>')
    i.rect(148, 199, 52, 13, 5, i.fill("#5ff0fa", "#35d6ea"))
    gray, green = i.fill("#8f7fa8", "#75658d"), i.fill("#8fe070", "#66c94c")
    i.rect(88, 245, 80, 13, 6, gray).rect(184, 245, 54, 13, 6, green).rect(122, 274, 75, 13, 6, gray).rect(212, 274, 68, 13, 6, green).rect(284, 277.5, 17, 6, 3, green)
    return i.rect(88, 300, 59, 13, 6, gray)


def editor() -> Icon:
    i = Icon()
    i.shade(r_(53, 28, 280, 344, 36)).rect(53, 28, 280, 344, 36, i.fill("#4c628a", "#33476c", "#263a5e")).rect(55, 30, 276, 340, 34, "none", 'stroke="#a9c0e8" stroke-opacity="0.4" stroke-width="3"')
    page = "M96 57H248L305 115V327C305 338 299 344 288 344H96C85 344 80 338 80 327V73C80 62 85 57 96 57Z"
    i.add(f'<g opacity="0.45" transform="translate(0 6)" {i.soft(6)}><path d="{page}" fill="#0b1730"/></g>').path(page, i.fill("#ffffff", "#eef1f6"))
    i.add(f'<g opacity="0.3" transform="translate(-2 5)" {i.soft(4)}><path d="M248 57C250 86 250 104 262 112 274 118 290 115 305 115Z" fill="#33415c"/></g>')
    i.path("M248 57C251 82 248 98 257 106 266 115 284 112 305 115Z", i.fill("#f4f6f9", "#b8c1ce", way=(0.2, 0.8, 0.8, 0.2)))
    for x, y, w, c in ((107, 105, 48, "#8a4ff0"), (129, 130, 20, "#f0c93e"), (158, 130, 55, "#7fb6d8"), (222, 130, 21, "#aab6c4"), (129, 155, 48, "#f27a78"), (187, 155, 82, "#aab6c4"), (129, 181, 76, "#5a9fdc"),
                       (215, 181, 30, "#f0ae3c"), (107, 206, 48, "#8a4ff0"), (129, 232, 58, "#e8ac42"), (197, 232, 41, "#a9b8c6"), (129, 258, 76, "#a9b8c6"), (107, 284, 46, "#4aa8d2")):
        i.rect(x, y, w, 10, 5, c)
    i.add('<g transform="translate(210 323) rotate(-52.500)">').add(f'<g opacity="0.36" transform="translate(-4 9)" {i.soft(5)}><path d="M0 0L44-19H236C250-19 256-10 256 0S250 19 236 19H44Z" fill="#141c3a"/></g>')
    i.path("M0 0L46-17V17Z", i.fill("#e9edf3", "#9aa5b6")).path("M0 0L16-6V6Z", "#2b2f86")
    i.path("M44-18.500H228C246-18.500 256-10 256 0S246 18.500 228 18.500H44Z", i.fill((0, "#a56cf5"), (0.3, "#7f45dd"), (0.62, "#5c2cb8"), (1, "#431c93")))
    i.rect(138, -20, 13, 40, 3, i.fill("#f1f3f7", "#98a2b3")).rect(226, -20, 10, 40, 3, i.fill("#f1f3f7", "#98a2b3"))
    i.line("M231 17C240 30 226 35 212 35L156 33", i.across(150, 0, 240, 0, "#8d98aa", "#eef1f6"), 8)
    return i.path("M52-11H134M156-11H222", "none", 'stroke="#d3b3ff" stroke-opacity="0.7" stroke-width="4" stroke-linecap="round"').add("</g>")


def browser() -> Icon:
    i = Icon()
    one, two = i.across(-200, 0, 200, 0, "#37e2f2", "#4fa3f7", "#a05cf0", "#cf63ea"), i.across(-200, 0, 200, 0, "#3fe6f0", "#4f9cf5", "#8a5cf0", "#d968ea")

    def orbit(turn, half, color, by=10):               # half 0 goes round the front of the globe, 1 round its back
        return f'<path d="M-209 0A209 96 0 0 {half} 209 0" transform="translate(200 200) rotate({turn})" fill="none" stroke="{color}" stroke-width="{by}" stroke-linecap="round"/>'
    i.disc(200, 200, 168, "#4a62f0", f'opacity="0.50" {i.soft(11)}')
    clip = i.cut('<circle cx="200" cy="200" r="165"/>')
    i.add(orbit(-38, 1, one), orbit(38, 1, two))
    i.disc(200, 200, 165, i.fill("#4fb0f4", "#4470e2", "#5a3fd2", way=(0.3, 0, 0.6, 1))).disc(200, 200, 165, i.round((0, "#7fd0ff", 0.55), (1, "#7fd0ff", 0), cx=0.34, cy=0.2, r=0.6))
    i.add(f'<g {clip} fill="none" stroke="#86c4ff" stroke-opacity="0.6" stroke-width="7"><ellipse cx="200" cy="200" rx="82" ry="165"/><path d="M200 35V365M35 200H365M62 100C130 134 270 134 338 100M62 300C130 266 270 266 338 300"/></g>')
    i.disc(200, 200, 162, "none", 'stroke="#9ad2ff" stroke-opacity="0.75" stroke-width="6"')
    i.add(f'<g opacity="0.35" transform="translate(0 6)" {i.soft(5)}>{orbit(38, 0, "#0c1a66")}{orbit(-38, 0, "#0c1a66")}</g>', orbit(38, 0, two), orbit(-38, 0, one, 11))
    i.add(f'<g opacity="0.42" transform="translate(4 9)" {i.soft(6)}><path d="M272 126L222 226 125 281 174 180Z" fill="#0c1a66"/></g>')
    i.path("M270 126L222 226 174 180Z", i.fill("#d18bff", "#7f3fe0", way=(0.8, 0, 0.3, 1))).path("M270 126L222 226 198 203Z", "#5a1fb8", 'opacity="0.55"')
    return i.path("M125 281L174 180 222 226Z", i.fill("#ffffff", "#cfd9ea", way=(0.3, 0.2, 0.8, 0.9))).path("M125 281L222 226 198 203Z", "#9fb0cc", 'opacity="0.55"')


def workspace() -> Icon:
    i = Icon()
    i.shade(r_(29, 28, 344, 344, 46)).rect(29, 28, 344, 344, 46, i.fill("#5d6474", "#474e5d", "#3b4250")).rect(31, 30, 340, 340, 44, "none", 'stroke="#c3cad8" stroke-opacity="0.45" stroke-width="3.500"')
    for x, y, a, b in ((62, 60, "#6a62f0", "#5148d0"), (215, 60, "#a45cfa", "#7a3fe0"), (62, 213, "#43bff5", "#2a96e2"), (215, 213, "#b391ff", "#9168ee")):
        i.add(f'<g opacity="0.4" transform="translate(0 6)" {i.soft(5)}>{r_(x, y, 126, 127, 20)}</g>').rect(x, y, 126, 127, 20, i.fill(a, b)).rect(x + 1.5, y + 1.5, 123, 124, 18.5, "none", f'stroke="{i.fill((0, "#ffffff", 0.4), (0.4, "#ffffff", 0.05))}" stroke-width="3"')
    i.add(f'<g opacity="0.35" transform="translate(0 6)" {i.soft(6)}>{r_(138, 144, 126, 111, 18)}</g>')
    return i.rect(138, 144, 126, 111, 18, i.fill((0, "#c9ced8", 0.62), (1, "#9fa6b4", 0.55))).rect(140, 146, 122, 107, 16, "none", 'stroke="#ffffff" stroke-opacity="0.72" stroke-width="4.500"')


def welcome() -> Icon:
    i = tile(Icon(), 29, 29, 344, 343, 46, "#8f45f5", "#4a2fd0", more=("#6d34e4",))
    i.add(f'<g opacity="0.4" transform="translate(0 8)" {i.soft(8)}><path d="M186 100H214L318 302C290 284 266 284 252 270L200 158 163 246C200 243 214 250 231 267 190 262 140 270 82 302Z" fill="#1f0a70"/></g>')
    return letter(i, 200, 200, 1.0)


# ---------------------------------------------------------------------------------- the same hand, for what the sheet doesn't show
def installer() -> Icon:
    i = tile(Icon(), 28, 28, 346, 344, 46, "#2fc6f2", "#1a72e0")
    i.add(f'<g opacity="0.4" transform="translate(0 8)" {i.soft(7)}><path d="M175 80H227V190H284L201 280 118 190H175Z" fill="#05346b"/></g>')
    i.path("M181 78H221C226 78 229 81 229 86V186H272C284 186 288 194 280 203L210 278C205 283 197 283 192 278L122 203C114 194 118 186 130 186H173V86C173 81 176 78 181 78Z", i.fill("#ffffff", "#d3e6f7"))
    return i.line("M92 262V300C92 316 100 324 116 324H286C302 324 310 316 310 300V262", i.across(0, 260, 0, 325, "#ffffff", "#d3e6f7"), 19)


def security() -> Icon:
    i = Icon()
    body = "M201 24C240 58 290 70 340 72 350 72 356 78 356 88V190C356 280 290 340 201 376 112 340 46 280 46 190V88C46 78 52 72 62 72 112 70 162 58 201 24Z"
    i.shade(p_(body)).path(body, i.fill("#c3cddb", "#8796ac", "#64748d", way=(0.2, 0, 0.8, 1)))
    i.path("M201 56C240 84 286 94 330 97V190C330 264 276 314 201 346 126 314 72 264 72 190V97C116 94 162 84 201 56Z", i.fill("#33cfa0", "#149b78", "#0c7a62"))
    i.path("M201 56C240 84 286 94 330 97V190C330 264 276 314 201 346Z", "#04513f", 'opacity="0.22"')
    return i.line("M138 204L183 248 268 158", i.across(0, 150, 0, 250, "#ffffff", "#d8f6ec"), 24)


def vault() -> Icon:
    i = tile(Icon(), 28, 28, 344, 344, 74, "#5d6c86", "#2c3547", more=("#445069",))
    i.shade(r_(62, 62, 276, 276, 44), 4, 6, 0.4).rect(62, 62, 276, 276, 44, i.fill("#dfe6f0", "#a9b5c7", "#8995aa", way=(0, 0, 1, 1)))
    i.rect(65, 65, 270, 270, 42, "none", f'stroke="{i.fill((0, "#ffffff", 0.9), (1, "#ffffff", 0.1))}" stroke-width="4"')
    for y in (122, 246):
        i.rect(40, y, 34, 40, 10, i.fill("#c5cfdd", "#6f7c92"))
    i.shade('<circle cx="206" cy="200" r="92"/>', 7, 8, 0.4).disc(206, 200, 92, i.fill("#4d5b74", "#222a39")).disc(206, 200, 88, "none", 'stroke="#ffffff" stroke-opacity="0.22" stroke-width="3"')
    for n in range(24):
        a = math.radians(n * 15)
        r1, r2 = 80, 66 if n % 3 == 0 else 72
        i.line(f"M{206 + r1 * math.sin(a):.1f} {200 - r1 * math.cos(a):.1f}L{206 + r2 * math.sin(a):.1f} {200 - r2 * math.cos(a):.1f}", "#c9d4e4" if n % 3 == 0 else "#7f8ca3", 4 if n % 3 == 0 else 3)
    i.shade('<circle cx="206" cy="200" r="46"/>', 5, 6, 0.5).disc(206, 200, 46, i.fill("#ffd884", "#eda52f", "#c67a12", way=(0.2, 0, 0.8, 1))).disc(206, 200, 43, "none", 'stroke="#fff3cf" stroke-opacity="0.7" stroke-width="3"')
    return i.disc(206, 190, 12, "#5b3503").path("M199 194h14l5 30h-24z", "#5b3503")


def cloud(x, y, k) -> str:
    return f'<path transform="translate({x} {y}) scale({k})" d="M58 118C26 118 0 95 0 65S24 13 55 13C67-14 96-31 129-31 171-31 206-1 212 39 239 42 260 62 260 80 260 103 241 118 214 118Z"/>'


def weather() -> Icon:
    i = tile(Icon(), 28, 28, 344, 344, 74, "#57b3fb", "#1c5fd6", more=("#338bee",))
    i.disc(250, 142, 104, i.round((0, "#fff2b8", 0.75), (1, "#fff2b8", 0)))
    i.disc(250, 142, 66, i.fill("#fff0a0", "#ffc935", "#ff9d1c", way=(0.2, 0, 0.8, 1))).disc(250, 142, 63, "none", 'stroke="#fff8d8" stroke-opacity="0.7" stroke-width="3"')
    i.add(f'<g opacity="0.35" transform="translate(0 10)" {i.soft(9)} fill="#0a2f78">{cloud(74, 196, 0.98)}</g>')
    i.add(f'<g fill="{i.fill("#ffffff", "#eaf3ff", "#b9d4f8")}">{cloud(74, 196, 0.98)}</g>')
    return i.line("M137 206C148 184 172 172 200 172", "#ffffff", 6, 'opacity="0.9"')


def share() -> Icon:
    i = tile(Icon(), 28, 28, 344, 344, 74, "#6fe0d2", "#0d8f9d", more=("#2fbcb8",))
    for r, o in ((132, 0.22), (98, 0.36)):
        i.add(f'<circle cx="200" cy="222" r="{r}" fill="none" stroke="#ffffff" stroke-opacity="{o}" stroke-width="15"/>')
    d = "M200 78L272 158C280 167 274 180 262 180H230V262C230 272 222 280 212 280H188C178 280 170 272 170 262V180H138C126 180 120 167 128 158Z"
    i.shade(p_(d), 9, 9, 0.4).path(d, i.fill("#ffffff", "#e6fbf8", "#b4ece6")).path(d, "none", 'stroke="#ffffff" stroke-width="3" stroke-linejoin="round"')
    return i.rect(132, 306, 136, 20, 10, i.fill("#ffffff", "#c8f2ee"))


def recorder() -> Icon:
    i = tile(Icon(), 28, 28, 344, 344, 74, "#4a5365", "#191e29", more=("#2f3746",))
    i.shade(r_(64, 88, 272, 190, 30), 5, 7, 0.5).rect(64, 88, 272, 190, 30, i.fill("#7fb6ff", "#4a7bf0", "#5b4bd6", way=(0, 0, 1, 1))).path("M64 200C130 150 190 250 336 170V248A30 30 0 0 1 306 278H94A30 30 0 0 1 64 248Z", "#ffffff", 'opacity="0.16"')
    i.rect(66, 90, 268, 186, 28, "none", 'stroke="#ffffff" stroke-opacity="0.45" stroke-width="3.5"').rect(140, 304, 120, 18, 9, i.fill("#aab5c8", "#6b778d")).rect(184, 278, 32, 30, 2, i.fill("#8793a8", "#5d687c"))
    i.shade('<circle cx="200" cy="183" r="62"/>', 6, 8, 0.45).disc(200, 183, 62, i.fill("#ffffff", "#dbe2ee"))
    return i.disc(200, 183, 44, i.fill("#ff8078", "#ee3440", "#c2172c", way=(0.2, 0, 0.8, 1))).add('<ellipse cx="187" cy="162" rx="18" ry="10" fill="#ffffff" fill-opacity="0.45" transform="rotate(-28 187 162)"/>')


def memos() -> Icon:
    i = tile(Icon(), 28, 28, 344, 344, 74, "#ff8f8a", "#d92b57", more=("#f4566b",))
    for x, h in ((74, 34), (104, 74), (134, 44), (266, 48), (296, 84), (326, 36)):
        i.line(f"M{x} {184 - h}V{184 + h}", "#ffffff", 14, 'opacity="0.62"')
    i.shade(r_(160, 74, 80, 158, 40), 8, 8, 0.4).rect(160, 74, 80, 158, 40, i.fill("#ffffff", "#ffeef0", "#ffc4cd", way=(0, 0, 1, 1)))
    for y in (112, 138, 164):
        i.line(f"M182 {y}h36", "#e0637a", 7)
    return i.line("M132 186C132 232 162 262 200 262S268 232 268 186M200 262V308M160 312H240", i.across(0, 180, 0, 312, "#ffffff", "#ffd5db"), 16)


APPS = {"Archive": archive, "Backup": backup, "Calculator": calculator, "Calendar": calendar, "Clock": clock, "Files": files, "Images": images, "Media": media, "Notes": notes, "Reader": reader,
        "Screenshot": screenshot, "Settings": settings, "Store": store, "Hub": hub, "Monitor": monitor, "Terminal": terminal, "Editor": editor, "Browser": browser, "Workspace": workspace, "Welcome": welcome,
        "Installer": installer, "Security": security, "Vault": vault, "Weather": weather, "Share": share, "Recorder": recorder, "Memos": memos}


def folder(sign) -> Icon:
    """The folder of Files with a sign on its front: the shapes are those of icons.py."""
    import icons
    i, a = files(), icons.Art()
    sign(a)
    i.add(f'<g transform="translate(200 256) scale(6.2)" opacity="0.92"><g transform="translate(0 0.9)" opacity="0.35">{"".join(a.body).replace(icons.SIGN, "#0b3f86")}</g>{"".join(a.body).replace(icons.SIGN, "#eef6ff")}</g>')
    return i


def trash(full: bool):
    """The bin of the design sheet: slate, with the sign of recycling, and crumpled coloured paper when there is something in it."""
    def draw() -> Icon:
        i = Icon()
        body = "M56 96H344L318 338C314 366 268 380 200 380S86 366 82 338Z"
        i.shade(p_(body), 6, 8, 0.4)
        i.add(f'<ellipse cx="200" cy="82" rx="156" ry="46" fill="{i.fill("#8391a5", "#5b687c")}"/><ellipse cx="200" cy="82" rx="137" ry="34" fill="{i.fill("#1d242f", "#333d4c")}"/>')
        if full:
            for d, x, y, c in (("M84 92L98 58 128 40 160 34 178 62 172 112H96Z", "#c9f0c4", "#7fcf8e", ""), ("M98 58L128 40 138 70 112 92 84 92Z", "#e8fbe2", "#b6e6b4", ""), ("M138 70L178 62 172 112 128 110Z", "#8fd9a2", "#58b37b", ""),
                               ("M196 78L206 40 222 18 252 26 292 34 316 62 308 104H206Z", "#e6e0fa", "#a99bdc", ""), ("M222 18L252 26 246 62 206 66 206 40Z", "#f6f2ff", "#cfc5f0", ""), ("M252 26L292 34 280 68 246 62Z", "#cabff0", "#a497dc", ""), ("M280 68L316 62 308 104H262Z", "#bdb1e8", "#8d80c9", ""),
                               ("M150 112L166 82 192 70 224 78 246 96 240 118H156Z", "#ffc08a", "#f07f6a", ""), ("M166 82L192 70 200 98 176 116H152Z", "#8fe6da", "#42b8b0", ""), ("M200 98L224 78 246 96 232 118H188Z", "#ffb08a", "#ee7a78", "")):
                i.path(d, i.fill(x, y, way=(0.2, 0, 0.8, 1)), 'stroke="#ffffff" stroke-opacity="0.35" stroke-width="2" stroke-linejoin="round"')
        front = "M50 90C62 114 124 130 200 130S338 114 350 90L320 338C316 366 268 380 200 380S84 366 80 338Z"
        i.path(front, i.fill("#7b899d", "#4b586b", "#6c7a8f", "#3d4859", way=(0, 0, 1, 0))).path(front, i.fill((0, "#ffffff", 0.10), (0.5, "#ffffff", 0), (1, "#10161f", 0.42)))
        for x, d in ((88, 14), (131, 7), (176, 1.5), (224, -1.5), (269, -7), (312, -14)):
            top = 166 - abs(x - 200) * 0.12
            i.line(f"M{x} {top:.0f}L{x + d} {342 - abs(x - 200) * 0.16:.0f}", "#2f3947", 13).line(f"M{x + 6.5} {top + 4:.0f}L{x + d + 6.5} {338 - abs(x - 200) * 0.16:.0f}", "#a4b1c3", 2, 'opacity="0.45"')
        i.add(f'<g opacity="0.45" transform="translate(0 7)" {i.soft(5)}><path d="M44 82C44 112 114 132 200 132S356 112 356 82V104C356 134 286 154 200 154S44 134 44 104Z" fill="#0c1118"/></g>')
        i.path("M44 82C44 110 114 130 200 130S356 110 356 82V104C356 134 286 152 200 152S44 134 44 104Z", i.fill("#93a1b5", "#5f6d82", "#8896ab", "#4f5c70", way=(0, 0, 1, 0)))
        i.line("M46 86C50 112 118 131 200 131S350 112 354 86", "#dbe5f2", 3, 'opacity="0.55"')
        teal = i.across(120, 180, 280, 340, "#7ff0dd", "#35c0b6")
        one = "M-37-21L-16-57C-8-70 10-70 18-57L31-35 44-43 38 1-3-15 10-23 1-39-15-10Z"
        arrows = "".join(f'<path d="{one}" transform="rotate({t}) translate(0 -9)"/>' for t in (0, 120, 240))
        i.add(f'<g opacity="0.45" transform="translate(200 269)" fill="#0f1822" {i.soft(4)}>{arrows}</g>', f'<g transform="translate(200 262)" fill="#49d3c5" stroke="#8ff5e6" stroke-opacity="0.6" stroke-width="2" stroke-linejoin="round">{arrows}</g>')
        return i
    return draw


def places() -> dict:
    import icons as n
    signs = {"documents": n.s_doc, "download": n.s_down, "music": n.s_music, "pictures": n.s_pic, "videos": n.s_video, "publicshare": n.s_share, "templates": n.s_template}
    return {"folder": files} | {f"folder-{k}": (lambda d=d: folder(d)) for k, d in signs.items()} | {"user-home": lambda: folder(n.s_home), "user-desktop": lambda: folder(n.s_desk),
        "user-trash": trash(False), "user-trash-full": trash(True)}


def main() -> int:
    if "--sheet" in sys.argv:
        return sheet(sys.argv[sys.argv.index("--sheet") + 1])
    prefix = next(p.name.rsplit(".", 1)[0] for p in (DATA.parent / "applications").glob("org.*.Files.desktop")).rsplit(".", 1)[0]
    folder_ = DATA / "Ashref-apps/scalable/apps"
    shutil.rmtree(DATA / "Ashref-apps", ignore_errors=True)
    folder_.mkdir(parents=True)
    for name, draw in APPS.items():
        (folder_ / f"{prefix}.{name}.svg").write_text(draw().svg())
    # The logo is not here on purpose: it belongs to the template, and every template keeps its own.
    at = DATA / "Ashref-apps/scalable/places"
    at.mkdir()
    for name, draw in places().items():
        (at / f"{name}.svg").write_text(draw().svg())
    looks = sorted(p.name for p in DATA.glob("Ashref*") if p.is_dir() and not p.name.startswith("Ashref-apps"))
    for look in looks:
        at = DATA / f"Ashref-apps{look.removeprefix('Ashref')}"
        shutil.rmtree(at, ignore_errors=True) if look != "Ashref" else None
        at.mkdir(exist_ok=True)
        (at / "index.theme").write_text(f"[Icon Theme]\nName={look} with the icons of Ashref OS\nComment=The applications as Ashref OS draws them, the rest as in {look}\nInherits={look},Ashref,Adwaita,hicolor\n"
                                        "Directories=scalable/apps,scalable/places\n" + "".join(f"\n[scalable/{d}]\nContext={c}\nSize=64\nType=Scalable\nMinSize=8\nMaxSize=512\n" for d, c in (("apps", "Applications"), ("places", "Places"))))
        if look == "Ashref-liquid":
            on_glass(at)
        elif look != "Ashref":
            (at / "scalable").symlink_to("../Ashref-apps/scalable")
    print(f"{len(APPS)} icons, {len(looks)} themes")
    return 0


def on_glass(at: Path) -> None:
    """The same applications for Liquid Glass: every picture lies in a thick tile of clear glass, which colours of the picture shine out of."""
    for kind, all_ in (("apps", APPS), ("places", places())):
        out = at / "scalable" / kind
        out.mkdir(parents=True, exist_ok=True)
        for name, draw in all_.items():
            inner = draw()
            text = inner.svg() if kind == "apps" else draw().svg()
            if kind == "places":
                (out / f"{name}.svg").write_text(text)
                continue
            defs = re.search(r"<defs>(.*?)</defs>", text, re.S)
            body = re.sub(r"<\?xml.*?\?>|<defs>.*?</defs>|</?svg[^>]*>", "", text, flags=re.S)
            seen = [c for c in re.findall(r'stop-color="(#[0-9a-fA-F]{6})"', text)]
            glow = max(seen, key=lambda c: max(v := [int(c[i:i + 2], 16) for i in (1, 3, 5)]) - min(v)) if seen else "#7db4ff"
            t = Icon()
            tile = "M112 14H288A98 98 0 0 1 386 112V288A98 98 0 0 1 288 386H112A98 98 0 0 1 14 288V112A98 98 0 0 1 112 14Z"
            edge = "M116 26H284A90 90 0 0 1 374 116V284A90 90 0 0 1 284 374H116A90 90 0 0 1 26 284V116A90 90 0 0 1 116 26Z"
            t.body.append(f'<path d="{tile}" fill="{t.fill((0, "#ffffff", 0.62), (0.40, "#e6eef8", 0.34), (0.74, "#dbe6f4", 0.32), (1, "#ffffff", 0.60))}"/>')
            for cx, cy, r, c, o in ((0.5, 0.56, 0.58, glow, 0.46), (0.90, 0.98, 0.46, "#ffab78", 0.62), (0.08, 0.98, 0.42, "#6fb1ff", 0.56), (0.98, 0.52, 0.30, "#ff9cc6", 0.30)):
                t.n += 1
                t.defs.append(f'<radialGradient id="g{t.n}" cx="{cx}" cy="{cy}" r="{r}"><stop offset="0" stop-color="{c}" stop-opacity="{o}"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>')
                t.body.append(f'<path d="{tile}" fill="url(#g{t.n})"/>')
            own = re.sub(r'id="g(\d+)"', r'id="p\1"', defs[1]) if defs else ""
            t.defs.append(own)
            t.body.append(f'<g transform="translate(200 200) scale(0.70) translate(-200 -200)">{re.sub(r"#g(?=[0-9]+[)])", "#p", body)}</g>')
            t.body.append(f'<path d="{edge}" fill="none" stroke="{t.fill((0, "#ffffff", 0.60), (0.5, "#ffffff", 0.10), (1, "#ffffff", 0.46))}" stroke-width="19"/>')
            t.body.append(f'<path d="{tile}" fill="none" stroke="{t.fill((0, "#ffffff", 1), (0.34, "#ffffff", 0.42), (0.66, "#ffffff", 0.34), (1, "#ffffff", 0.98), way=(0.1, 0, 0.5, 1))}" stroke-width="7"/>')
            (out / f"{name}.svg").write_text(t.svg())


def sheet(to: str) -> int:
    """All of them on one picture, on a dark and a light ground and in small."""
    import gi
    from PIL import Image
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    def drawn(draw, size):
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.set_size(size, size)
        loader.write(draw().svg().encode())
        loader.close()
        p = loader.get_pixbuf()
        return Image.frombytes("RGBA", (p.get_width(), p.get_height()), p.get_pixels(), "raw", "RGBA", p.get_rowstride())
    s = Image.new("RGB", (2000, 2000 if "--big" in sys.argv else 1130), "#1b1b1f")
    s.paste("#e8e8ea", (0, 930, 2000, 1130)) if "--big" not in sys.argv else None
    for n, draw in enumerate(APPS.values()):
        for size, x, y in ((390, n % 5 * 400 + 5, n // 5 * 400 + 5),) if "--big" in sys.argv else ((180, n % 10 * 200 + 10, n // 10 * 200 + 10), (64, n * 86 + 12, 960), (32, n * 86 + 28, 1060)):
            i = drawn(draw, size)
            s.paste(i, (x, y), i) if n < 20 or size < 100 else None
    for n, name in enumerate(("Archive", "Welcome", "Browser", "Editor", "Installer", "Security")) if "--big" not in sys.argv else ():
        i = drawn(APPS[name], 330)
        s.paste(i, (n * 333 + 5, 500), i)
    for n, draw in enumerate(places().values()) if "--big" not in sys.argv else ():
        i = drawn(draw, 120)
        s.paste(i, (n * 128 + 5, 402), i)
    s.save(to)
    return 0


if __name__ == "__main__":
    sys.exit(main())
