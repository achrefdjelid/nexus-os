#!/usr/bin/env python3
"""Draws the icons of the templates. Every template has a set of its own, made of the material the template is made of:

    clear    a piece of clear glass with a bright rim             aurora   a glass bubble that mint, lilac or peach shines through
    clay     a matt key that stands on a foot                     ember    smoked glass with a glowing amber arc
    skyline  a small picture: sky, hills, sea                     orbit    dark glass with light running along its edge
    velvet   black, with a mauve light that fades away             atelier  a plaster frame around a grey, white or black tile
    denim    a key pressed out of a pale sheet, some in blue       haven    a white card with one warm line of light
    monolith a thick slab, white, black or electric blue          onyx     a lens of white, black or clear blue glass

The signs are the same drawings in lines everywhere, so that an application is found again after a change of template.

    tools/materials.py            writes data/icons/Ashref-NAME for all templates but the first (that one is drawn by tools/icons.py)
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import icons  # noqa: E402

DATA = icons.DATA
MARK = (DATA / "hicolor/symbolic/apps/nexus-mark-symbolic.svg").read_text()


def gear(r=8.6, inner=6.7, teeth=8):
    pts = []
    for i in range(teeth):
        for off, k in ((-0.27, inner), (-0.15, r), (0.15, r), (0.27, inner)):
            v = (i + off) * math.tau / teeth
            pts.append(f"{12 + k * math.sin(v):.2f} {12 - k * math.cos(v):.2f}")
    return "M" + "L".join(pts) + "z"


def ring(x, y, r):
    return f"M{x - r} {y}a{r} {r} 0 1 0 {2 * r} 0a{r} {r} 0 1 0 {-2 * r} 0z"


def rect(x, y, w, h, r):
    return f"M{x + r} {y}h{w - 2 * r}a{r} {r} 0 0 1 {r} {r}v{h - 2 * r}a{r} {r} 0 0 1 {-r} {r}h{2 * r - w}a{r} {r} 0 0 1 {-r} {-r}v{2 * r - h}a{r} {r} 0 0 1 {r} {-r}z"


# Signs in a field of 24 x 24: what is drawn as a line, and what is filled
FOLDER = "M3 8a2.300 2.300 0 0 1 2.300-2.300h3.800l2.300 2.500h7.300A2.300 2.300 0 0 1 21 10.500v6.300a2.300 2.300 0 0 1-2.300 2.300H5.300A2.300 2.300 0 0 1 3 16.800z"
SIGNS = {
    "Files": (FOLDER, ""), "Settings": (gear() + ring(12, 12, 2.9), ""), "Terminal": ("M5 6.800l5.200 5.200L5 17.200M12.800 17.600H19", ""),
    "Browser": (ring(12, 12, 8.8) + "M3.400 12h17.200M12 3.200c2.600 2.600 3.700 5.500 3.700 8.800S14.600 18.200 12 20.800c-2.600-2.600-3.700-5.500-3.700-8.800S9.400 5.800 12 3.200z", ""),
    "Store": ("M5.300 8h13.400l1 10.900a1.900 1.900 0 0 1-1.900 2.100H6.200a1.900 1.900 0 0 1-1.900-2.100zM8.600 11V6.900a3.400 3.400 0 0 1 6.800 0V11", ""),
    "Editor": ("M4 20l1-4.200L16.200 4.600a2 2 0 0 1 2.800 0l.4.4a2 2 0 0 1 0 2.800L8.200 19zM14 6.800l3.200 3.200", ""),
    "Media": (ring(12, 12, 8.8), "M10 8.300v7.400l6-3.700z"), "Notes": ("M6.200 3.500h11.600A2.200 2.200 0 0 1 20 5.700v8.800l-6 6H6.200A2.200 2.200 0 0 1 4 18.300V5.700a2.200 2.200 0 0 1 2.200-2.200zM20 14.500h-3.800a2.200 2.200 0 0 0-2.200 2.200v3.800M8 8.500h8M8 12.300h4.500", ""),
    "Calendar": (rect(3.5, 5, 17, 15.5, 2.6) + "M3.500 10h17M8 3v4M16 3v4", ring(12, 15, 1.7)),
    "Calculator": (rect(5, 3, 14, 18, 2.8) + "M8.600 7.400h6.800", "".join(ring(x, y, 1.05) for y in (12.2, 16.6) for x in (8.8, 12, 15.2))),
    "Images": (rect(3, 4.5, 18, 15, 2.8) + "M3.600 17l4.900-4.500 3.600 3 3.400-3.600 5 4.700", ring(8.6, 9.3, 1.5)),
    "Monitor": ("M2.800 12.600h3.800l2.600-7 4.300 12.800 2.700-8.200 1.300 2.400h3.700", ""),
    "Archive": (rect(3, 4, 18, 4.8, 1.5) + "M4.800 8.800v9a2.200 2.200 0 0 0 2.200 2.200h10a2.200 2.200 0 0 0 2.200-2.200v-9M10 12.700h4", ""),
    "Backup": ("M4.100 13a8 8 0 1 0 2.300-6.600L4 8.800M4 4.300v4.500h4.500M12 8.200v4.300l3 1.800", ""),
    "Screenshot": ("M4 8.500V6.200A2.200 2.200 0 0 1 6.200 4h2.300M15.500 4h2.300A2.200 2.200 0 0 1 20 6.200v2.300M20 15.500v2.300a2.200 2.200 0 0 1-2.200 2.200h-2.300M8.500 20H6.200A2.200 2.200 0 0 1 4 17.800v-2.300" + ring(12, 12, 3.3), ""),
    "Clock": (ring(12, 12, 8.8) + "M12 6.800V12l3.600 2.200", ""),
    "Reader": ("M12 6.700C10 5 7 4.400 3.300 4.600v13.100c3.700-.2 6.700.3 8.700 2 2-1.700 5-2.200 8.700-2V4.600C17 4.400 14 5 12 6.700zM12 6.700v13", ""),
    "Security": ("M12 3l7.500 2.600v5.600c0 4.600-3 8-7.500 9.800-4.500-1.800-7.500-5.200-7.500-9.800V5.600zM8.600 12l2.400 2.400 4.400-4.700", ""),
    "Installer": ("M12 3.500v10.300M8 9.900l4 4 4-4M4 15.500v2.300A2.200 2.200 0 0 0 6.200 20h11.600a2.200 2.200 0 0 0 2.200-2.200v-2.300", ""),
    "Launcher": ("".join(rect(x, y, 6.4, 6.4, 1.9) for x in (4, 13.6) for y in (4, 13.6)), ""),
    "Welcome": ("M12 3.400l2.300 6.300 6.300 2.300-6.300 2.300-2.300 6.300-2.300-6.300L3.400 12l6.300-2.300z", ""),
    "Hub": ("M3.800 11.200L12 4l8.200 7.200M6 9.500v8.700a1.800 1.800 0 0 0 1.800 1.800h8.400a1.800 1.800 0 0 0 1.800-1.800V9.500M10 20v-4.800h4V20", ""),
    # folders, drives, files
    "doc": ("M7 3.500h7l4.500 4.500v10.500a2 2 0 0 1-2 2h-9.500a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2zM8.500 12h7M8.500 16h5", ""),
    "down": ("M12 4v12M7 11.200l5 5 5-5M6 20h12", ""), "music": ("M9 17.500V6l10-2v11.500" + ring(6.6, 17.5, 2.4) + ring(16.6, 15.5, 2.4), ""),
    "film": (rect(3, 5, 18, 14, 2.6), "M10 8.800v6.400l5.300-3.200z"), "share": (ring(6, 12, 2.5) + ring(17.5, 6, 2.5) + ring(17.5, 18, 2.5) + "M8.300 10.800l6.900-3.600M8.300 13.200l6.900 3.600", ""),
    "stamp": (rect(4, 4, 16, 16, 2.6) + "M4 9.500h16M9.500 9.500V20", ""), "desk": (rect(3, 4.5, 18, 12, 2.4) + "M12 16.500v3.500M8 20h8", ""),
    "bin": ("M4.500 7h15M9.500 7V5.200A1.200 1.200 0 0 1 10.700 4h2.600a1.200 1.200 0 0 1 1.200 1.200V7M6.300 7l.9 11.600A1.900 1.900 0 0 0 9.100 20.400h5.800a1.900 1.900 0 0 0 1.900-1.800L17.700 7", ""),
    "binfull": ("M4.500 7h15M9.500 7V5.200A1.200 1.200 0 0 1 10.700 4h2.600a1.200 1.200 0 0 1 1.200 1.200V7M6.300 7l.9 11.600A1.900 1.900 0 0 0 9.100 20.400h5.800a1.900 1.900 0 0 0 1.900-1.800L17.700 7", "M8.300 11h7.400l-.6 7.600H8.900z"),
    "disk": (rect(3.5, 5, 17, 14, 3) + "M3.500 13.500h17M7.500 16.300h4", ring(16.6, 16.3, 1)), "stick": (rect(7.5, 9, 9, 12, 2.2) + "M9.500 9V3.500h5V9", ""),
    "disc": (ring(12, 12, 8.8) + ring(12, 12, 2.5), ""), "code": ("M8.500 7l-5 5 5 5M15.500 7l5 5-5 5", ""), "grid": (rect(4, 4, 16, 16, 2.4) + "M4 10h16M4 15h16M10 4v16", ""),
    "slides": (rect(3.5, 4, 17, 11.5, 2) + "M12 15.500v2.500M8.500 20.500l3.500-2.500 3.500 2.500", ""), "zip": ("M12 3.500v2M12 7.500v2M12 11.500v2" + rect(10, 15.5, 4, 5, 1.6), ""),
    "key": (ring(8, 14.5, 3.8) + "M10.800 11.700L19 3.500M15.500 7l2.700 2.700", ""), "person": (ring(12, 8.5, 3.7) + "M4.800 20c.7-4 3.500-6 7.200-6s6.500 2 7.200 6", ""), "letters": ("M4 18L9 6l5 12M5.800 14h6.400M20 18v-6" + ring(17.6, 15.4, 2.4), ""),
    "none": ("", ""),
}
PLACES = {"folder": "none", "folder-documents": "doc", "folder-download": "down", "folder-music": "music", "folder-pictures": "Images", "folder-videos": "film", "folder-publicshare": "share",
          "folder-templates": "stamp", "user-home": "Hub", "user-desktop": "desk"}
BINS = {"user-trash": "bin", "user-trash-full": "binfull"}
DEVICES = {"computer": "desk", "drive-harddisk": "disk", "drive-removable-media": "stick", "media-optical": "disc"}
# name -> (label, sign, the hue it takes: 0 to 4)
MIMES = {
    "text-x-generic": ("", "doc", 0), "text-plain": ("", "doc", 0), "application-octet-stream": ("", "none", 0), "unknown": ("", "none", 0), "empty": ("", "none", 0), "application-x-zerosize": ("", "none", 0),
    "application-pdf": ("PDF", "Reader", 3), "x-office-document": ("DOC", "doc", 1), "x-office-spreadsheet": ("XLS", "grid", 2), "x-office-presentation": ("PPT", "slides", 3), "application-epub+zip": ("EPUB", "Reader", 4),
    "application-rtf": ("RTF", "doc", 1), "text-csv": ("CSV", "grid", 2), "text-markdown": ("MD", "doc", 0), "text-html": ("HTML", "Browser", 3), "text-css": ("CSS", "code", 1), "text-x-script": ("SH", "Terminal", 0),
    "text-x-python": ("PY", "code", 1), "application-javascript": ("JS", "code", 3), "application-json": ("JSON", "code", 0), "application-xml": ("XML", "code", 0), "text-x-csrc": ("C", "code", 1), "text-x-c++src": ("C++", "code", 1),
    "text-x-java": ("JAVA", "code", 3), "application-x-php": ("PHP", "code", 4), "image-x-generic": ("", "Images", 2), "audio-x-generic": ("AUDIO", "music", 4), "video-x-generic": ("VIDEO", "film", 3),
    "package-x-generic": ("ZIP", "zip", 2), "application-vnd.debian.binary-package": ("DEB", "Store", 3), "font-x-generic": ("", "letters", 0), "application-x-executable": ("", "Settings", 0),
    "application-certificate": ("KEY", "key", 2), "application-x-cd-image": ("ISO", "disc", 0), "text-calendar": ("", "Calendar", 3), "text-vcard": ("VCF", "person", 1), "application-x-subrip": ("SRT", "doc", 0),
}
SHAPE = {"back": "M5 15a6 6 0 0 1 6-6h11.500a6 6 0 0 1 4.300 1.800l2.500 2.600a6 6 0 0 0 4.300 1.800H53a6 6 0 0 1 6 6V47a6 6 0 0 1-6 6H11a6 6 0 0 1-6-6z"}
HUES = {name: i % 5 for i, name in enumerate(icons.APPS)} | {"Files": 1, "Settings": 0, "Terminal": 0, "Browser": 1, "Store": 2, "Media": 3, "Calendar": 3, "Hub": 1, "Notes": 4, "Images": 2, "Calculator": 0, "Monitor": 2, "Clock": 4}


class Pen(icons.Art):
    def wash(self, *stops, x1=0, y1=0, x2=0, y2=1):
        """A gradient of any number of (place, colour, opacity)."""
        self.n += 1
        inner = "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, c, a in stops)
        self.defs.append(f'<linearGradient id="g{self.n}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{inner}</linearGradient>')
        return f"url(#g{self.n})"

    def glow(self, cx, cy, r, *stops):
        self.n += 1
        inner = "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, c, a in stops)
        self.defs.append(f'<radialGradient id="g{self.n}" cx="{cx}" cy="{cy}" r="{r}">{inner}</radialGradient>')
        return f"url(#g{self.n})"

    def sign(self, name, cx=32, cy=32, size=32, color="#111", width=2.0, fill=None):
        """A sign centred at (cx, cy); `width` is the width of its lines on the finished picture."""
        lines, solid = SIGNS[name]
        k = size / 24
        self.add(f'<g transform="translate({cx - size / 2:.2f} {cy - size / 2:.2f}) scale({k:.4f})">')
        if lines:
            self.path(lines, fill or "none", f'stroke="{color}" stroke-width="{width / k:.3f}" stroke-linecap="round" stroke-linejoin="round"')
        if solid:
            self.path(solid, color)
        return self.add("</g>")

    def mark(self, cx, cy, size, color):
        import re
        view = [float(v) for v in re.search(r'viewBox="([^"]+)"', MARK)[1].split()] if "viewBox" in MARK else [0, 0, 16, 16]
        k = size / view[2]
        body = re.sub(r"<\?xml.*?\?>|<!--.*?-->|</?svg[^>]*>", "", MARK, flags=re.S)
        body = re.sub(r'(fill|stroke)="(?!none)[^"]*"', lambda m: f'{m[1]}="{color}"', body)
        return self.add(f'<g fill="{color}" transform="translate({cx - size / 2:.2f} {cy - size / 2:.2f}) scale({k:.4f})">{body}</g>')


class Material:
    """What a template's things are made of. The drawings call plate(), folder() and sheet(); a material draws them in its way."""
    ink, line, at, size = "#111111", 2.4, (32, 32), 32
    label = "#ffffff"

    def app(self, name):
        a = Pen()
        self.plate(a, HUES.get(name, 0))
        return a.sign(name, *self.at, self.size, self.pen(HUES.get(name, 0)), self.line)

    def logo(self):
        a = Pen()
        self.plate(a, 1)
        return a.mark(*self.at, self.size + 6, self.pen(1))

    def pen(self, _hue):
        return self.ink

    def place(self, sign):
        a = Pen()
        self.folder(a)
        return a if sign == "none" else a.sign(sign, 32, 38.500, 19, self.fold_ink, 2.1)

    def file(self, text, sign, hue):
        a = Pen()
        self.sheet(a, hue)
        a.sign(sign, 32, 25 if text else 33, 21 if text else 26, self.sheet_ink, 2)
        if text:
            wide = min(40, 18 + 5.200 * len(text))
            a.rect(32 - wide / 2, 41, wide, 14, 7, self.tag(a, hue))
            icons.word(a, text, 32, 51.300, 9.600, self.label)
        return a


class Clear(Material):
    ink, fold_ink, sheet_ink, line = "#1a2740", "#1f3d66", "#33507a", 2.5
    TINT = ("#eef1f5", "#8db4e8", "#dfe7f1", "#eef1f5", "#b4cdef")

    def glass(self, a, d, tint, low=0.62, high=0.90, transform=""):
        a.path(d, "#1d2a3d", 'fill-opacity="0.16" transform="translate(0 3)"')
        a.path(d, a.wash((0, "#ffffff", high), (0.5, tint, low + 0.10), (1, tint, high)))
        a.path(d, a.wash((0, "#ffffff", 0), (0.62, "#ffffff", 0), (1, "#ffffff", 0.55)))
        return a.path(d, "none", f'stroke="{a.wash((0, "#ffffff", 1), (0.5, "#ffffff", 0.45), (0.82, "#9db0c8", 0.75), (1, "#ffffff", 1))}" stroke-width="1.7"')

    def plate(self, a, hue):
        a.ground(y=59, w=22)
        self.glass(a, rect(6, 5, 52, 51, 18), self.TINT[hue])
        a.path("M14 13.500a11 11 0 0 1 9-4.500h18a11 11 0 0 1 9 4.500", "none", 'stroke="#ffffff" stroke-opacity="0.95" stroke-width="1.6" stroke-linecap="round"')
    at = (32, 30.5)

    def folder(self, a):
        a.ground(y=57)
        self.glass(a, SHAPE["back"], "#7fa9e2", 0.74, 0.94)
        self.glass(a, rect(5, 23, 54, 31, 9), "#dbe7f6", 0.62, 0.88)

    def sheet(self, a, hue):
        a.ground(w=20)
        self.glass(a, "M13 12a7 7 0 0 1 7-7h16.500L51 19.500V52a7 7 0 0 1-7 7H20a7 7 0 0 1-7-7z", "#f0f4f9", 0.80, 0.95)
        self.glass(a, "M36.500 5L51 19.500h-8.500a6 6 0 0 1-6-6z", "#a9c6ee", 0.7, 0.9)

    def tag(self, a, hue):
        return a.wash((0, "#6d9ee0", 1), (1, "#4f82c8", 1))


class Aurora(Material):
    ink, fold_ink, sheet_ink, line, size = "#15101f", "#2b2145", "#2b2145", 2.3, 28
    TINT = (("#c3b4fa", "#8ee0c6"), ("#b3a1f8", "#b3a1f8"), ("#84dcc0", "#b7ecd9"), ("#ffb79c", "#c3b4fa"), ("#a7c8fb", "#ffc9b3"))

    def plate(self, a, hue):
        one, two = self.TINT[hue]
        a.add(f'<ellipse cx="32" cy="59" rx="22" ry="4" fill="{a.glow(0.5, 0.5, 0.5, (0, one, 0.75), (1, one, 0))}"/>')
        a.circle(32, 30.500, 26.500, a.wash((0, "#ffffff", 0.97), (0.55, "#f6f3fb", 0.90), (1, "#ffffff", 0.94)))
        a.circle(32, 30.500, 26.500, a.glow(0.18, 0.95, 0.72, (0, one, 0.95), (0.55, one, 0.28), (1, one, 0)))
        a.circle(32, 30.500, 26.500, a.glow(0.95, 0.75, 0.55, (0, two, 0.90), (0.6, two, 0.20), (1, two, 0)))
        a.circle(32, 30.500, 25.600, "none", f'stroke="{a.wash((0, "#ffffff", 1), (0.6, one, 0.9), (1, two, 1), x2=1)}" stroke-width="1.8"')
        a.add(f'<ellipse cx="27" cy="13" rx="12" ry="5" fill="{a.wash((0, "#ffffff", 1), (1, "#ffffff", 0.1))}" transform="rotate(-14 27 13)"/>')
    at = (32, 31)

    def folder(self, a):
        a.add(f'<ellipse cx="32" cy="58" rx="24" ry="4" fill="{a.glow(0.5, 0.5, 0.5, (0, "#a58ff5", 0.7), (1, "#a58ff5", 0))}"/>')
        a.path(SHAPE["back"], a.wash((0, "#cbbdfb", 1), (0.6, "#b0e9d6", 1), (1, "#ffd0bd", 1), x2=1, y2=0.4))
        a.path(rect(5, 22, 54, 32, 13), a.wash((0, "#ffffff", 0.97), (1, "#f0ebfd", 0.94)))
        a.path(rect(5, 22, 54, 32, 13), a.glow(0.9, 1, 0.8, (0, "#c5b5fb", 0.9), (0.6, "#c5b5fb", 0.2), (1, "#c5b5fb", 0)))
        a.path(rect(5, 22, 54, 32, 13), a.glow(0.05, 0.9, 0.6, (0, "#9be6cd", 0.9), (1, "#9be6cd", 0)))
        a.path(rect(5.800, 22.800, 52.400, 30.400, 12.200), "none", 'stroke="#ffffff" stroke-width="1.6"')

    def sheet(self, a, hue):
        one, two = self.TINT[hue]
        a.add(f'<ellipse cx="32" cy="60" rx="19" ry="3.500" fill="{a.glow(0.5, 0.5, 0.5, (0, one, 0.8), (1, one, 0))}"/>')
        d = rect(12, 5, 40, 53, 13)
        a.path(d, a.wash((0, "#ffffff", 0.98), (1, "#f4f0fd", 0.96))).path(d, a.glow(0.95, 0.02, 0.6, (0, one, 0.8), (1, one, 0)))
        a.path(d, a.glow(0.05, 1, 0.6, (0, two, 0.8), (1, two, 0))).path(rect(12.800, 5.800, 38.400, 51.400, 12.200), "none", 'stroke="#ffffff" stroke-width="1.6"')

    label = "#1b1430"

    def tag(self, a, hue):
        return "#ffffff"


class Clay(Material):
    line, size, sheet_ink, fold_ink = 2.6, 28, "#4d5c5a", "#f3f6f1"
    TINT = (("#f1eee9", "#bdb8b0"), ("#5f7f8c", "#3e5864"), ("#83a68d", "#597a63"), ("#b9acd2", "#8a7ca8"), ("#c5d1c4", "#93a593"))
    at = (32, 28.5)

    def pen(self, hue):
        return "#39464a" if hue in (0, 4) else "#fbfbf7"

    def solid(self, a, d, top, foot, deep=6):
        a.path(d, "#2a2620", f'fill-opacity="0.20" transform="translate(0 {deep + 2})"')
        for y in range(deep, 0, -1):
            a.path(d, foot, f'transform="translate(0 {y})"')
        a.path(d, top)
        return a.path(d, a.wash((0, "#ffffff", 0.24), (0.25, "#ffffff", 0.05), (1, "#000000", 0.05)))

    def plate(self, a, hue):
        top, foot = self.TINT[hue]
        self.solid(a, rect(6, 4, 52, 48, 13), top, foot, 7)

    def folder(self, a):
        self.solid(a, SHAPE["back"].replace("V47", "V43"), "#5f7f8c", "#3e5864", 5)
        self.solid(a, rect(5, 22, 54, 29, 8), "#83a68d", "#597a63", 5)

    def place(self, sign):
        a = Pen()
        self.folder(a)
        return a if sign == "none" else a.sign(sign, 32, 36.500, 19, self.fold_ink, 2.3)

    def sheet(self, a, hue):
        self.solid(a, rect(12, 4, 40, 51, 9), "#f3f0eb", "#bdb8b0", 4)

    def tag(self, a, hue):
        return ("#5f7f8c", "#5f7f8c", "#6f947a", "#9384b4", "#9384b4")[hue]


class Ember(Material):
    ink, fold_ink, sheet_ink, line, size = "#fff6ee", "#ffe9d8", "#ffeadb", 1.9, 26
    at = (32, 31)

    def smoke(self, a, d, warm=0.5):
        a.path(d, a.wash((0, "#6b4a3a", 0.97), (0.55, "#3d2820", 0.98), (1, "#241612", 1)))
        a.path(d, a.glow(0.85, 1.0, 0.85, (0, "#ff7a2f", warm), (0.6, "#c8501c", warm * 0.35), (1, "#c8501c", 0)))
        return a.path(d, "none", f'stroke="{a.wash((0, "#ffe6d2", 0.75), (0.5, "#ffd0ac", 0.18), (1, "#ff9a57", 0.75))}" stroke-width="1.2"')

    def plate(self, a, hue):
        a.ground(y=59.5, w=22)
        self.smoke(a, rect(6, 5, 52, 52, 20), (0.35, 0.75, 0.5, 0.95, 0.6)[hue])
        a.path("M12.500 41.500A21.500 21.500 0 0 1 12.500 21", "none", 'stroke="#ffffff" stroke-opacity="0.25" stroke-width="1.7" stroke-linecap="round"')
        a.path("M51.500 21a21.500 21.500 0 0 1 0 20.500", "none", 'stroke="#ff8a3d" stroke-opacity="0.35" stroke-width="4.200" stroke-linecap="round"')
        a.path("M51.500 21a21.500 21.500 0 0 1 0 20.500", "none", 'stroke="#ff8a3d" stroke-width="1.8" stroke-linecap="round"').circle(51.500, 21, 2.500, "#ffffff")

    def folder(self, a):
        a.ground(y=57)
        a.path(SHAPE["back"], a.wash((0, "#ffb27a", 1), (0.4, "#f07a34", 1), (1, "#a8421a", 1)))
        a.path(rect(8, 17.500, 48, 12, 5), "#fff3e6")
        self.smoke(a, rect(5, 22, 54, 32, 11), 0.8)

    def sheet(self, a, hue):
        a.ground(w=19)
        self.smoke(a, rect(12, 5, 40, 54, 13), 0.55)

    label = "#3a1c0c"

    def tag(self, a, hue):
        return ("#ffffff", "#ffffff", "#ffe2cb", "#ff9a5a", "#ffc28f")[hue]


class Skyline(Material):
    ink, fold_ink, sheet_ink, line, size = "#ffffff", "#ffffff", "#41506e", 2.6, 28
    at = (32, 31)
    # sky, light, far hills, near hills
    TINT = (("#5a7fb4", "#cfe0ee", "#5d7f9e", "#2f4a66"), ("#3f6fc0", "#ffc9a8", "#4b6ba6", "#22355f"), ("#2f8fa8", "#e6f3dc", "#3f8f92", "#1f5a66"),
            ("#8a5aa8", "#ffb08a", "#a65c86", "#4a2c5c"), ("#4a4f9a", "#f7a8b8", "#6a5aa0", "#2c2c5c"))

    def scene(self, a, d, hue, box):
        sky, light, far, near = self.TINT[hue]
        x, y, w, h = box
        a.n += 1
        clip = f"c{a.n}"
        a.defs.append(f'<clipPath id="{clip}"><path d="{d}"/></clipPath>')
        a.add(f'<g clip-path="url(#{clip})">')
        a.rect(x, y, w, h, 0, a.wash((0, sky, 1), (0.62, light, 1), (1, light, 1)))
        a.circle(x + w * 0.72, y + h * 0.42, w * 0.10, "#fff6e6", 'fill-opacity="0.60"').circle(x + w * 0.72, y + h * 0.42, w * 0.18, "#fff6e6", 'fill-opacity="0.16"')
        p = lambda fx, fy: f"{x + w * fx:.1f} {y + h * fy:.1f}"  # noqa: E731
        a.path(f"M{p(0, .66)}L{p(.2, .5)}L{p(.36, .62)}L{p(.55, .47)}L{p(.8, .64)}L{p(1, .54)}V{y + h}H{x}z", far)
        a.path(f"M{p(0, .82)}C{p(.25, .66)} {p(.4, .84)} {p(.6, .76)}S{p(.9, .7)} {p(1, .78)}V{y + h}H{x}z", near)
        a.rect(x, y, w, h, 0, a.wash((0, "#10182a", 0.05), (1, "#10182a", 0.38)))
        return a.add("</g>")

    def plate(self, a, hue):
        a.ground(y=59.5, w=22)
        self.scene(a, rect(6, 5, 52, 52, 14), hue, (6, 5, 52, 52))
        a.path(rect(6.700, 5.700, 50.600, 50.600, 13.300), "none", 'stroke="#ffffff" stroke-opacity="0.40" stroke-width="1.400"')

    def app(self, name):
        a = Pen()
        self.plate(a, HUES.get(name, 0))
        return self.lit(a, name)

    def lit(self, a, name):
        a.add('<g opacity="0.35">')
        a.sign(name, 32, 32.500, 28, "#0b1424", 4.4)
        a.add("</g>")
        return a.sign(name, 32, 31, 28, "#ffffff", 2.7)

    def folder(self, a):
        a.ground(y=57)
        a.path(SHAPE["back"], a.wash((0, "#b9c4d6", 1), (1, "#7f8ea8", 1)))
        a.rect(9, 18, 46, 14, 4, "#f4f7fb")
        self.scene(a, rect(5, 22, 54, 32, 9), 3, (5, 14, 54, 40))
        a.path(rect(5.600, 22.600, 52.800, 30.800, 8.400), "none", 'stroke="#ffffff" stroke-opacity="0.45" stroke-width="1.200"')

    def sheet(self, a, hue):
        a.ground(w=20)
        a.path(rect(12, 5, 40, 54, 7), a.wash((0, "#ffffff", 1), (1, "#e6ebf3", 1)))
        self.scene(a, "M12 12a7 7 0 0 1 7-7h26a7 7 0 0 1 7 7v3H12z", hue, (12, 0, 40, 20))

    def file(self, text, sign, hue):
        a = Pen()
        self.sheet(a, hue)
        a.sign(sign, 32, 29 if text else 37, 19 if text else 25, self.sheet_ink, 2)
        if text:
            wide = min(38, 15 + 5.200 * len(text))
            a.rect(32 - wide / 2, 42.500, wide, 12, 6, self.TINT[hue][2])
            icons.word(a, text, 32, 51.600, 9, "#ffffff")
        return a


class Orbit(Material):
    ink, fold_ink, sheet_ink, line, size = "#d6ecff", "#d6ecff", "#cfe8ff", 2.1, 27
    at = (32, 31)
    GLOW = ("#5aa8ff", "#2f8cff", "#35c6ff", "#6f8bff", "#58d8f0")

    def beam(self, a, d, hue):
        c = self.GLOW[hue]
        a.path(d, "none", f'stroke="{c}" stroke-opacity="0.22" stroke-width="6"').path(d, "none", f'stroke="{c}" stroke-opacity="0.30" stroke-width="3.400"')
        a.path(d, a.wash((0, "#143a6b", 1), (0.5, "#0a1f40", 1), (1, "#050f22", 1)))
        a.path(d, a.glow(0.78, 0.0, 0.8, (0, "#8fc8ff", 0.62), (0.45, c, 0.24), (1, c, 0)))
        return a.path(d, "none", f'stroke="{a.wash((0, "#e6f5ff", 1), (0.35, c, 0.55), (0.65, c, 0.45), (1, "#a9dcff", 1), x2=1)}" stroke-width="1.500"')

    def plate(self, a, hue):
        self.beam(a, rect(7, 6, 50, 50, 13), hue)

    def lit(self, a, name, cx, cy, size, width):
        a.add('<g opacity="0.35">')
        a.sign(name, cx, cy, size, "#4aa6ff", width * 2.6)
        a.add("</g>")
        return a.sign(name, cx, cy, size, "#e4f3ff", width)

    def app(self, name):
        a = Pen()
        self.plate(a, HUES.get(name, 0))
        return self.lit(a, name, 32, 31, 27, 2.1)

    def folder(self, a):
        self.beam(a, SHAPE["back"], 2)
        self.beam(a, rect(5, 23, 54, 31, 8), 1)

    def place(self, sign):
        a = Pen()
        self.folder(a)
        return a if sign == "none" else self.lit(a, sign, 32, 38.500, 18, 1.9)

    def sheet(self, a, hue):
        self.beam(a, "M13 11a6 6 0 0 1 6-6h18l14 14v34a6 6 0 0 1-6 6H19a6 6 0 0 1-6-6z", hue)
        a.path("M37 5v9a5 5 0 0 0 5 5h9", "none", 'stroke="#bfe2ff" stroke-width="1.400"')

    def tag(self, a, hue):
        return a.wash((0, "#4aa3ff", 1), (1, "#1f6fe0", 1))


class Velvet(Material):
    ink, fold_ink, sheet_ink, line, size = "#ffffff", "#f7eaf5", "#f4e6f2", 1.9, 26
    at = (32, 31)
    LIGHT = (0.35, 0.95, 0.65, 0.85, 0.75)

    def dark(self, a, d, light, low=False):
        a.path(d, a.wash((0, "#1b131a", 1), (1, "#070507", 1)))
        a.path(d, a.glow(1.0, 1.0 if low else 0.0, 1.0, (0, "#d68fcb", light), (0.5, "#7c4a76", light * 0.55), (1, "#7c4a76", 0)))
        return a.path(d, "none", f'stroke="{a.wash((0, "#ffffff", 0.62), (0.5, "#ffffff", 0.20), (1, "#e9b9e2", 0.55))}" stroke-width="1.200"')

    def plate(self, a, hue):
        a.ground(y=59.5, w=22)
        if hue in (0, 4):
            self.dark(a, ring(32, 31, 26), self.LIGHT[hue])
        else:
            self.dark(a, rect(6, 5, 52, 52, 17), self.LIGHT[hue], hue == 3)

    def folder(self, a):
        a.ground(y=57)
        a.path(SHAPE["back"], a.wash((0, "#d79bce", 1), (0.5, "#8d5a87", 1), (1, "#4a2d47", 1), x2=1, y2=0.6))
        self.dark(a, rect(5, 22, 54, 32, 10), 0.75, True)

    def sheet(self, a, hue):
        a.ground(w=19)
        self.dark(a, rect(12, 5, 40, 54, 10), self.LIGHT[hue])

    label = "#2a1228"

    def tag(self, a, hue):
        return a.wash((0, "#e6b4de", 1), (1, "#b777ad", 1), x2=1, y2=0)


class Atelier(Material):
    fold_ink, sheet_ink, line, size, at = "#2a2a2b", "#2a2a2b", 2.5, 25, (32, 30.5)
    TINT = (("#8f8f91", "#77777a"), ("#3b3b3d", "#1f1f20"), ("#fafaf9", "#dcdcda"), ("#29292a", "#0e0e0f"), ("#b9b9b8", "#9c9c9b"))

    def pen(self, hue):
        return "#141415" if hue in (2, 4) else "#ffffff"

    def raised(self, a, d, top="#fbfbfa", foot="#cbcbca"):
        for n, o in ((4.5, 0.08), (3, 0.12), (1.5, 0.14)):
            a.path(d, "#1c1c1e", f'fill-opacity="{o}" transform="translate({n * 0.7:.2f} {n})"')
        a.path(d, a.wash((0, top, 1), (1, foot, 1), x2=1))
        return a.path(d, "none", f'stroke="{a.wash((0, "#ffffff", 1), (0.5, "#ffffff", 0.2), (1, "#8d8d8d", 0.45), x2=1)}" stroke-width="1.1"')

    def plate(self, a, hue):
        self.raised(a, rect(6, 4.5, 52, 52, 12))
        one, two = self.TINT[hue]
        a.path(rect(12, 10.5, 40, 40, 9), a.wash((0, one, 1), (1, two, 1), x2=1))
        a.path("M12.700 40V19.500a8.300 8.300 0 0 1 8.300-8.300h20", "none", 'stroke="#000000" stroke-opacity="0.30" stroke-width="1.4" stroke-linecap="round"')
        a.path("M51.400 21v20.500a8.300 8.300 0 0 1-8.300 8.300H23", "none", 'stroke="#ffffff" stroke-opacity="0.75" stroke-width="1.2" stroke-linecap="round"')

    def folder(self, a):
        self.raised(a, SHAPE["back"], "#9b9b9d", "#5f5f62")
        self.raised(a, rect(5, 23, 54, 31, 8), "#f6f6f5", "#cfcfce")

    def sheet(self, a, hue):
        self.raised(a, rect(13, 4, 38, 53, 7), "#fcfcfb", "#d6d6d5")

    def tag(self, a, hue):
        return ("#5b5b5d", "#1c1c1d", "#77777a", "#1c1c1d", "#5b5b5d")[hue]


class Denim(Material):
    fold_ink, sheet_ink, line, size, at = "#ffffff", "#4c6896", 2.8, 28, (32, 30)

    def pen(self, hue):
        return "#ffffff" if hue in (1, 3) else "#54719f"

    def key(self, a, d, blue=False):
        a.path(d, "#ffffff", 'fill-opacity="0.9" transform="translate(-1.5 -1.5)"')
        for n, o in ((4.5, 0.10), (3, 0.15), (1.5, 0.18)):
            a.path(d, "#3d5a8c", f'fill-opacity="{o}" transform="translate({n * 0.7:.2f} {n})"')
        top, foot = ("#7c98c4", "#5a78a8") if blue else ("#edf2f7", "#d5dde7")
        return a.path(d, a.wash((0, top, 1), (1, foot, 1), x2=0.6))

    def plate(self, a, hue):
        d = ring(32, 30, 25.500) if hue in (0, 1) else rect(6.500, 4.500, 51, 51, 20)
        self.key(a, d, hue in (1, 3))

    def folder(self, a):
        self.key(a, SHAPE["back"])
        self.key(a, rect(5, 22.500, 54, 31, 12), True)

    def sheet(self, a, hue):
        self.key(a, rect(12, 4, 40, 52, 13))

    def tag(self, a, hue):
        return ("#5a78a8", "#3f5985", "#5a78a8", "#3f5985", "#6a87b6")[hue]


class Haven(Material):
    ink, fold_ink, sheet_ink, line, size, at = "#17191d", "#17191d", "#33363d", 2.3, 28, (32, 27.5)

    def card(self, a, d, top="#ffffff", foot="#e8eaee"):
        for n, o in ((5, 0.06), (3.4, 0.09), (1.7, 0.12)):
            a.path(d, "#3b4158", f'fill-opacity="{o}" transform="translate({n * 0.6:.2f} {n})"')
        a.path(d, a.wash((0, top, 1), (1, foot, 1), x2=0.5))
        return a.path(d, "none", 'stroke="#ffffff" stroke-width="1.2"')

    def lamp(self, a, x, y, wide):
        a.rect(x, y, wide, 4.200, 2.100, "#d5d8df")
        a.rect(x, y, wide * 0.58, 4.200, 2.100, a.wash((0, "#f6b43c", 1), (1, "#ee9a14", 1), x2=1, y2=0))
        return a.circle(x + wide * 0.58, y + 2.100, 3.400, "#ffffff", 'stroke="#c9ccd4" stroke-width="0.8"')

    def plate(self, a, hue):
        self.card(a, rect(6, 4, 52, 52, 14))
        self.lamp(a, 17, 47, 30)

    def folder(self, a):
        self.card(a, SHAPE["back"], "#f8bd52", "#ec9a16")
        self.card(a, rect(5, 23, 54, 31, 9))

    def sheet(self, a, hue):
        self.card(a, rect(12, 4, 40, 53, 10))

    label = "#17191d"

    def tag(self, a, hue):
        return ("#dfe2e8", "#f5b544", "#d3d8e2", "#f5b544", "#fbd798")[hue]


class Monolith(Material):
    fold_ink, sheet_ink, line, size, at = "#2f35f0", "#2f35f0", 2.6, 28, (29.5, 28.5)
    TINT = (("#ffffff", "#eeeef8", "#a9a9c6"), ("#4147ff", "#2a30ea", "#1a1d92"), ("#ffffff", "#eeeef8", "#a9a9c6"), ("#1b1b34", "#07071a", "#5d5d7c"), ("#ffffff", "#eeeef8", "#a9a9c6"))

    def pen(self, hue):
        return "#ffffff" if hue in (1, 3) else "#2f35f0"

    def slab(self, a, d, top, low, side, deep=6):
        a.path(d, "#02020f", f'fill-opacity="0.22" transform="translate({deep + 1} {deep + 2})"')
        for n in range(deep * 2, 0, -1):
            a.path(d, side, f'transform="translate({n / 2} {n / 2})"')
        a.path(d, a.wash((0, top, 1), (1, low, 1)))
        return a.path(d, "none", 'stroke="#ffffff" stroke-opacity="0.55" stroke-width="0.8"')

    def plate(self, a, hue):
        self.slab(a, rect(4.500, 3.500, 50, 50, 14), *self.TINT[hue], 5)

    def folder(self, a):
        self.slab(a, SHAPE["back"].replace("V47", "V44"), *self.TINT[1], 3)
        self.slab(a, rect(4, 22.500, 52, 29, 9), *self.TINT[0], 4)

    def place(self, sign):
        a = Pen()
        self.folder(a)
        return a if sign == "none" else a.sign(sign, 30, 37, 19, self.fold_ink, 2.3)

    def sheet(self, a, hue):
        self.slab(a, rect(11, 4, 39, 51, 9), *self.TINT[0], 4)

    def tag(self, a, hue):
        return ("#07071a", "#2f35f0", "#07071a", "#c0149a", "#2f35f0")[hue]


class Onyx(Material):
    fold_ink, sheet_ink, line, size, at = "#ffffff", "#0a0f22", 2.7, 28, (32, 31)

    def pen(self, hue):
        return "#05070f" if hue in (0, 2) else "#ffffff"

    def glass(self, a, d, kind):
        a.path(d, "#101c50", 'fill-opacity="0.24" transform="translate(0 3)"')
        if kind == "black":
            a.path(d, a.wash((0, "#23283a", 1), (0.45, "#07090f", 1), (1, "#03040a", 1)))
            a.path(d, a.glow(0.5, 1.05, 0.55, (0, "#6f93ff", 0.75), (1, "#6f93ff", 0)))
        elif kind == "white":
            a.path(d, a.wash((0, "#ffffff", 0.98), (0.6, "#d5e0fb", 0.96), (1, "#eef3ff", 0.98)))
        else:
            a.path(d, a.wash((0, "#7f9be6", 0.96), (0.5, "#5876cc", 0.96), (1, "#9bb8fa", 0.98)))
        return a.path(d, "none", f'stroke="{a.wash((0, "#ffffff", 1), (0.5, "#ffffff", 0.30), (1, "#cfdcff", 0.90))}" stroke-width="1.6"')

    KIND = ("white", "black", "white", "clear", "black")

    def plate(self, a, hue):
        self.glass(a, ring(32, 31, 26), self.KIND[hue])
        a.path("M14.500 19.500a21.500 21.500 0 0 1 35 0", "none", 'stroke="#ffffff" stroke-opacity="0.85" stroke-width="2.4" stroke-linecap="round"')

    def folder(self, a):
        self.glass(a, SHAPE["back"], "white")
        self.glass(a, rect(5, 22, 54, 32, 13), "black")
        a.path("M15 26.500h34", "none", 'stroke="#ffffff" stroke-opacity="0.70" stroke-width="2.200" stroke-linecap="round"')

    def sheet(self, a, hue):
        self.glass(a, rect(12, 4, 40, 54, 14), "white")
        a.path("M23 8.500h18", "none", 'stroke="#ffffff" stroke-width="2.200" stroke-linecap="round"')

    def tag(self, a, hue):
        return ("#0a0f22", "#2b4fb8", "#0a0f22", "#2b4fb8", "#41598f")[hue]


SETS = {"clear": Clear, "aurora": Aurora, "clay": Clay, "ember": Ember, "skyline": Skyline, "orbit": Orbit, "velvet": Velvet,
        "atelier": Atelier, "denim": Denim, "haven": Haven, "monolith": Monolith, "onyx": Onyx}
KINDS = {"apps": "Applications", "places": "Places", "devices": "Devices", "mimetypes": "MimeTypes"}


def draw(name: str) -> None:
    m, root = SETS[name](), DATA / f"Ashref-{name}"

    def put(kind, ident, art):
        (root / "scalable" / kind / f"{ident}.svg").write_text(art.svg())
    for kind in KINDS:
        out = root / "scalable" / kind
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("*.svg"):
            old.unlink()
    for app in icons.APPS:
        put("apps", f"org.nexusos.{app}", m.app(app))
    put("apps", "nexus-logo", m.logo())
    for ident, sign in PLACES.items():
        put("places", ident, m.place(sign))
    for ident, sign in BINS.items():
        a = Pen()
        m.plate(a, 0)
        put("places", ident, a.sign(sign, *m.at, m.size, m.pen(0), m.line))
    for ident, sign in DEVICES.items():
        a = Pen()
        m.plate(a, 0)
        put("devices", ident, a.sign(sign, *m.at, m.size, m.pen(0), m.line))
    for ident, (text, sign, hue) in MIMES.items():
        for other in (ident, *icons.ALIASES.get(ident, ())):
            put("mimetypes", other, m.file(text, sign, hue))
    (root / "index.theme").write_text(
        f"[Icon Theme]\nName=Ashref {name}\nComment=The icons of the template {name} of Ashref OS\nInherits=Ashref,Adwaita,hicolor\nDirectories={','.join('scalable/' + k for k in KINDS)}\n" +
        "".join(f"\n[scalable/{k}]\nContext={c}\nSize=64\nType=Scalable\nMinSize=8\nMaxSize=512\n" for k, c in KINDS.items()))


if __name__ == "__main__":
    for each in sys.argv[1:] or SETS:
        draw(each)
