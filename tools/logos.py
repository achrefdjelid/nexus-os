"""The logos of the programming languages, for the icons of source files. The whole icon is the logo: no paper, no letters on a label.

The shapes in logos.json come from the Papirus icon theme (GPL-3.0, github.com/PapirusDevelopmentTeam/papirus-icon-theme), taken off
their sheets of paper; the others are drawn here. The logos belong to their projects and stand for files of that language only.
Kinds of files that have no logo of their own (assembler, INI, patches) get a picture of what they are."""
import json
import math
from pathlib import Path

TAKEN = json.loads(Path(__file__).with_name("logos.json").read_text())
SWIFT = ("M13.543 3.41c4.114 2.47 6.545 7.162 5.549 11.131-.024.093-.05.181-.076.272l.002.001c2.062 2.538 1.5 5.258 1.236 4.745-1.072-2.086-3.066-1.568-4.088-1.043a6.803 6.803 0 0 1-.281.158"
         "l-.02.012-.002.002c-2.115 1.123-4.957 1.205-7.812-.022a12.568 12.568 0 0 1-5.64-4.838c.649.48 1.35.902 2.097 1.252 3.019 1.414 6.051 1.311 8.197-.002C9.651 12.73 7.101 9.67 5.146 7.191"
         "a10.628 10.628 0 0 1-1.005-1.384c2.34 2.142 6.038 4.83 7.365 5.576C8.69 8.408 6.208 4.743 6.324 4.86c4.436 4.466 8.527 6.996 8.527 6.996.154.085.27.154.36.213.085-.215.16-.437.224-.668.708-2.588-.09-5.548-1.893-7.992z")


def put(a, name, box=(4, 4, 56, 56), color=None):
    """A logo of logos.json, as large as fits into the box. `color` replaces its white."""
    x0, y0, x1, y1 = TAKEN[name]["box"]
    x, y, w, h = box
    k = min(w / (x1 - x0), h / (y1 - y0))
    body = TAKEN[name]["body"].replace("#ffffff", color) if color else TAKEN[name]["body"]
    return a.add(f'<g transform="translate({x + w / 2 - k * (x0 + x1) / 2:.3f} {y + h / 2 - k * (y0 + y1) / 2:.3f}) scale({k:.4f})">{body}</g>')


def make(Art, word):
    """name of the file type -> function that draws it"""
    def alone(name, color=None, box=(4, 4, 56, 56)):
        return lambda: put(Art().ground(y=61, w=22), name, box, color)

    def tile(top, foot, draw):
        def icon():
            a = Art().ground(y=61)
            a.block(4, 4, 56, 57, 12, top, foot)
            draw(a)
            return a
        return icon

    def said(text, size, y=None, color="#ffffff", x=32):
        return lambda a: word(a, text, x, y or 32 + size * 0.35, size, color)

    def hexagon(light, mid, dark, text, size):
        """The hexagon of C, C++ and C#: three tones, the letters in front."""
        def icon():
            a = Art().ground(y=61, w=20)
            a.path("M32 3.500Q33.500 3.500 34.800 4.300L55 16Q57.500 17.500 57.500 20.300V43.700Q57.500 46.500 55 48L34.800 59.700Q33.500 60.500 32 60.500T29.200 59.700L9 48Q6.500 46.500 6.500 43.700V20.300Q6.500 17.500 9 16L29.200 4.300Q30.500 3.500 32 3.500z", mid)
            a.path("M7.300 46.300Q6.500 45.200 6.500 43.700V20.300Q6.500 17.500 9 16L29.200 4.300Q30.500 3.500 32 3.500T34.800 4.300L55 16Q56 16.600 56.700 17.700z", light)
            a.path("M56.700 17.700Q57.500 18.800 57.500 20.300V43.700Q57.500 46.500 55 48L34.800 59.700Q33.500 60.500 32 60.500T29.200 59.700L9 48Q8 47.400 7.300 46.300L32 32z", dark)
            a.path("M56.700 17.700Q57.500 18.800 57.500 20.300V43.700Q57.500 45.200 56.700 46.300L32 32z", mid)
            a.path("M44.500 24.800A14.500 14.500 0 1 0 44.500 39.200", "none", 'stroke="#ffffff" stroke-width="7"') if text != "H" else word(a, "H", 32, 42.500, 30)
            if text == "C++":
                for x in (43.500, 51.500):
                    a.path(f"M{x - 3} 32h6M{x} 29v6", "none", 'stroke="#ffffff" stroke-width="2.200"')
            if text == "C#":
                a.path("M45.300 27l-1 10M50.300 27l-1 10M42.300 30.200h10M41.800 34h10", "none", 'stroke="#ffffff" stroke-width="1.900"')
            return a
        return icon

    def shield(left, right, digit):
        """The shields of HTML5 and CSS3."""
        def icon():
            a = Art().ground(y=61, w=18)
            a.path("M7 4h50l-4.600 50L32 60.500 11.600 54z", left).path("M32 8.300h20.400L48.500 50.600 32 55.800z", right)
            five, three = "M45.500 17H18.500l1.500 16.500h20l-1.200 10.500L32 46l-6.800-2-.4-4.500", "M18.500 17h27l-2.700 27L32 47l-7-2.200-.4-5M21 31h22"
            return a.path(five if digit == 5 else three, "none", 'stroke="#ffffff" stroke-width="5.400" stroke-linejoin="miter"')
        return icon

    def rust():
        a = Art().ground(y=61, w=20)
        for i in range(32):
            t = math.tau * i / 32
            a.path("M-2.300 -24.500L0 -28.600L2.300 -24.500z", "#c4561f", f'transform="translate(32 32) rotate({math.degrees(t):.2f})"')
        a.circle(32, 32, 22.800, "none", 'stroke="#c4561f" stroke-width="4.800"')
        return put(a, "rust", (12, 18, 40, 28), "#c4561f")

    def ruby():
        a = Art().ground(y=61)
        a.path("M16 7H48L60 24 32 58 4 24z", "#c81f16")
        for d, c in (("M16 7L22 24H4z", "#f0584a"), ("M16 7H32L22 24z", "#e23a2c"), ("M32 7L42 24H22z", "#ff8a7c"), ("M32 7H48L42 24z", "#e23a2c"), ("M48 7L60 24H42z", "#b3170f"),
                     ("M4 24H22L32 58z", "#d42a1e"), ("M22 24H42L32 58z", "#f0584a"), ("M42 24H60L32 58z", "#9b120b")):
            a.path(d, c)
        return a

    def php():
        a = Art().ground(y=52)
        a.add('<ellipse cx="32" cy="32" rx="29" ry="17.500" fill="#5f6aa8"/><ellipse cx="32" cy="31.200" rx="28" ry="16.300" fill="#7a86b8"/>')
        return word(a, "php", 32, 37.500, 22)

    def react():
        a = Art()
        for turn in (0, 60, 120):
            a.add(f'<ellipse cx="32" cy="32" rx="27.500" ry="10.500" fill="none" stroke="#1fb6d9" stroke-width="3.200" transform="rotate({turn} 32 32)"/>')
        return a.circle(32, 32, 5.200, "#1fb6d9")

    def go():
        a = Art().ground(y=50, w=22)
        a.line("M3 26h12M1.500 32h11M7 38h7", "#00a3cc", 2.600)
        a.path("M37 24.500A10.500 10.500 0 1 0 37.300 36.500V33.500H29", "none", 'stroke="#00a3cc" stroke-width="5.400"')
        return a.circle(51, 32, 9.500, "none", 'stroke="#00a3cc" stroke-width="5.400"')

    def docker():
        a = Art().ground(y=56)
        for x, y in ((9, 26), (16.500, 26), (24, 26), (31.500, 26), (16.500, 18.500), (24, 18.500), (31.500, 18.500), (31.500, 11)):
            a.rect(x, y, 6.500, 6.500, 1, "#1d8fe8")
        return a.path("M3 34.500H43.500C47 34.500 49 33 50 30.800C47.500 27.500 48 23.500 50 21C53 23 54.300 25.300 54.300 28C57 27.300 60 27.800 62 29.300C60.800 33 57.500 34.800 53.500 34.800C49 47 39.500 53 26 53C12 53 3.500 47.500 3 34.500z", "#1d8fe8").circle(18, 42.500, 1.900, "#ffffff")

    def vue():
        return Art().ground(y=59, w=16).path("M3 8H15L32 37 49 8H61L32 57.500z", "#41b883").path("M15 8H25.500L32 19.500 38.500 8H49L32 37z", "#35495e")

    def julia():
        return Art().circle(32, 18, 13, "#389826").circle(17, 44.500, 13, "#cb3c33").circle(47, 44.500, 13, "#9558b2")

    def lua():
        return put(Art().ground(y=61, w=20).ball(30, 34, 26, "#3f55c8", "#12207c").circle(39, 25, 7.600, "#ffffff").circle(55, 9, 7.600, "#2b3da8"), "lua", (0, 0, .1, .1))

    def powershell():
        a = Art().ground(y=56)
        a.path("M17.500 8H57a4 4 0 0 1 3.900 5L52.300 51a6 6 0 0 1-5.800 4.700H7a4 4 0 0 1-3.900-5L11.700 12.700A6 6 0 0 1 17.500 8z", a.tone("#4f8fe0", "#1f4f9c"))
        return a.line("M23 19L35 31.500 18.500 44M34 44H46", "#ffffff", 5)

    def terminal(top, foot, mark):
        return tile(top, foot, lambda a: a.line("M16 20L28 31.500 16 43M33 44H48", mark, 5.500))

    def window():
        a = Art().ground(y=57)
        a.block(4, 8, 56, 48, 7, "#e9eef4", "#b9c6d4").rect(8.500, 18.500, 47, 32, 2.500, "#22364d")
        for i in range(3):
            a.circle(11 + i * 5, 13.500, 1.600, "#6d849c")
        return put(a, "gear", (20, 22, 24, 25), None)

    def chip(top, foot, text, size):
        def icon():
            a = Art().ground(y=61, w=22)
            for i in range(4):
                p = 15.500 + i * 11
                a.line(f"M{p} 4.500V59.500M4.500 {p}H59.500", "#9aa7b5", 3.600)
            a.block(9.500, 9.500, 45, 45.500, 7, top, foot)
            return word(a, text, 32, 32 + size * 0.35, size)
        return icon

    def database():
        a = Art().ground(y=60, w=22)
        for i, (top, foot) in enumerate((("#2f8f86", "#1d6d66"), ("#3aa89d", "#26837a"), ("#55c4b8", "#339f94"))):
            y = 40 - i * 15.500
            a.path(f"M9 {y}V{y + 11.500}C9 {y + 20.500} 55 {y + 20.500} 55 {y + 11.500}V{y}z", a.tone(top, foot))
            a.add(f'<ellipse cx="32" cy="{y}" rx="23" ry="6.500" fill="{"#a5e6dd" if i == 2 else "#174f4a"}"/>')
        return a

    def brackets(draw, color):
        return lambda: Art().line(draw, color, 6)

    def tag():
        return Art().line("M18 16L4.500 32 18 48M46 16L59.500 32 46 48", "#8c4bd0", 6).line("M37.500 11L26.500 53", "#c06fe0", 5.500)

    def patch():
        a = Art().ground(y=61)
        a.block(5, 4, 54, 28, 9, "#5cc07a", "#2f8f4e").block(5, 34, 54, 27, 9, "#ec7a72", "#c2443e")
        return a.line("M32 9.500V25M24 17.200H40", "#ffffff", 4.600).line("M24 46.500H40", "#ffffff", 4.600)

    def sliders():
        a = Art().ground(y=61)
        a.block(4, 4, 56, 57, 12, "#8b9aab", "#56657a")
        for y, x in ((18, 40), (32, 23), (46, 35)):
            a.line(f"M15 {y}H49", "#cfd9e4", 4).circle(x, y, 6, "#ffffff")
        return a

    return {
        "text-x-csrc": hexagon("#a9b9cb", "#5b7fb5", "#2c4a78", "C", 0), "text-x-chdr": hexagon("#b7a9e0", "#7f6cc0", "#55439a", "H", 0),
        "text-x-c++src": hexagon("#659ad2", "#00599c", "#004482", "C++", 0), "text-x-c++hdr": hexagon("#8f9ce0", "#4f5fb8", "#313f92", "H", 0),
        "text-x-csharp": hexagon("#a179dc", "#7b3fbf", "#390091", "C#", 0), "text-x-objcsrc": tile("#5f9ae8", "#2b5fb4", said("Obj-C", 18.500)),
        "text-x-python": alone("python"), "text-x-java": alone("java"), "text-javascript": tile("#f9e24a", "#efc91c", said("JS", 31, 54, "#2b2b2b", 38)), "text-x-typescript": tile("#3d8ad6", "#2569b0", said("TS", 31, 54, x=38)),
        "text-x-jsx": react, "text-html": shield("#e44d26", "#f16529", 5), "text-css": shield("#1f5fd0", "#3d8bf0", 3),
        "text-x-scss": lambda: word(Art().ground(y=61).ball(32, 32, 28, "#dd86ac", "#bf4f80"), "Sass", 32, 39, 20.500), "text-x-go": go, "text-rust": rust, "application-x-ruby": ruby, "application-x-php": php,
        "text-x-kotlin": alone("kotlin"), "text-x-swift": tile("#fb8a45", "#ee4a2a", lambda a: a.path(SWIFT, "#ffffff", 'transform="translate(3 4) scale(2.350)"')), "text-x-lua": lua,
        "application-x-perl": alone("perl", "#0a6d9e"), "application-sql": database, "application-yaml": tile("#e5625e", "#b52f35", said("YAML", 18)), "application-toml": brackets("M18 7H7V57H18M46 7H57V57H46M20 20H44M32 20V46", "#a5533a"),
        "application-vnd.dart": alone("dart"), "text-x-scala": alone("scala", "#d92b1a"), "text-x-haskell": alone("haskell"), "text-julia": julia, "text-x-r": lambda: put(Art().add('<ellipse cx="29" cy="27" rx="23" ry="16" fill="none" stroke="#a3abb5" stroke-width="7"/>'), "r", (22, 16, 38, 42)),
        "text-x-asm": chip("#6d7c8c", "#3f4b59", "ASM", 17), "text-x-vue": vue, "application-x-ipynb+json": alone("jupyter"), "text-x-cmake": alone("cmake"), "text-x-makefile": alone("gear"), "text-x-dockerfile": docker,
        "text-x-gradle": alone("gradle", "#0d8f78"), "text-x-groovy": alone("groovy"), "application-x-powershell": powershell, "application-x-bat": window, "text-x-script": terminal("#4a5868", "#232d39", "#7fe0a0"),
        "application-json": brackets("M23 8C13 8 16 18 15 25 14.500 29.500 11 32 7.500 32 11 32 14.500 34.500 15 39 16 46 13 56 23 56M41 8C51 8 48 18 49 25 49.500 29.500 53 32 56.500 32 53 32 49.500 34.500 49 39 48 46 51 56 41 56", "#e0a21c"), "application-xml": tag,
        "text-x-elixir": alone("elixir"), "text-x-erlang": alone("erlang", "#b5063c"), "text-x-vb": tile("#5f8fe8", "#2c55b4", said("VB", 29)), "text-x-pascal": tile("#f0b04a", "#c97a1c", said("Pas", 25)), "text-x-fortran": tile("#8a5cbc", "#5d3590", lambda a: put(a, "fortran", (15, 13, 34, 38))),
        "text-x-ocaml": tile("#f7a02e", "#e07800", lambda a: put(a, "ocaml", (10, 11, 44, 42))), "text-x-nim": alone("nim"), "text-x-zig": alone("zig"), "text-x-verilog": chip("#4fa5a5", "#256c6c", "V", 27), "text-x-vhdl": chip("#6f92cc", "#3a5a94", "VHDL", 14.500),
        "text-x-tex": lambda: word(word(word(Art(), "T", 14, 41, 34, "#2f8f86"), "E", 32, 49, 34, "#2f8f86"), "X", 50, 41, 34, "#2f8f86"), "text-x-patch": patch, "text-x-ini": sliders,
    }
