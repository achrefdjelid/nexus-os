"""How the terminal looks: colour themes, and what the person has chosen of their own on top of one.

A theme is a text colour, a background, a cursor and the sixteen colours programs ask for by number. "system" follows the template
and Day or Night. Everything that is read from the settings file is checked here: a damaged value gives the theme's own colour.
"""
from __future__ import annotations

import re

HEX = re.compile(r"#[0-9a-fA-F]{6}")
SYSTEM = {  # the sixteen colours tuned for each background; text and background come from the template
    "dark": ["#22272a", "#f0715f", "#8fc47a", "#e8b65a", "#6aa8e8", "#c08be0", "#5cc4c0", "#d5d2ca",
             "#586063", "#ff8f7d", "#a8dc92", "#f6cd7b", "#8dc0f5", "#d6a8f0", "#7edcd8", "#f6f4ee"],
    "light": ["#2c3133", "#c23a2a", "#3c7d2a", "#946200", "#1f62b0", "#8540ad", "#1b7f7b", "#b9b5aa",
              "#5d6466", "#d94f3d", "#4f9a38", "#b07a00", "#2f7bd0", "#9d57c6", "#22999a", "#1c1f20"],
}


def _t(name: str, text: str, back: str, cursor: str, colours: str) -> tuple[str, str, str, str, list[str]]:
    return name, "#" + text, "#" + back, "#" + cursor, ["#" + c for c in colours.split()]


THEMES = {  # id: name, text, background, cursor, sixteen colours
    "midnight": _t("Midnight", "dfe6f3", "0e1420", "6ea8ff", "1a2233 ff6b7a 7ddc9a f2c66d 6ea8ff c792ea 5fd3e0 c8d1e0 4a5670 ff8f9b a1ecb8 ffdb94 9cc4ff dcb3f5 8ce6ef f3f7ff"),
    "slate": _t("Slate", "e3e9ea", "1f2a30", "5fc4bd", "2a373e e57373 8fcf9c e3bd72 72aee6 b79ae0 5fc4bd cfd8da 5a6b73 f09191 abdfb5 f0d08f 96c6f2 cdb6ee 86d9d3 f4f8f8"),
    "amber": _t("Amber screen", "ffb733", "1a1204", "ffd27a", "2b1e08 e0752d d99a1c ffb733 c98a2b e09a3a f0b04a ffcf73 6e5018 ff8c42 f2b233 ffd060 e0a848 f5b85c ffc766 ffe6b0"),
    "phosphor": _t("Green screen", "5cf07a", "06140a", "9bffb0", "0d2413 7fc241 3fd65f a8e05a 35b36b 5fd69a 52e0a0 8ff5a5 24623a a3e05e 6bff8a c8f57c 57d98f 86f0b8 7dffc4 d8ffe0"),
    "dracula": _t("Dracula", "f8f8f2", "282a36", "f8f8f2", "21222c ff5555 50fa7b f1fa8c bd93f9 ff79c6 8be9fd f8f8f2 6272a4 ff6e6e 69ff94 ffffa5 d6acff ff92df a4ffff ffffff"),
    "nord": _t("Nord", "d8dee9", "2e3440", "d8dee9", "3b4252 bf616a a3be8c ebcb8b 81a1c1 b48ead 88c0d0 e5e9f0 4c566a bf616a a3be8c ebcb8b 81a1c1 b48ead 8fbcbb eceff4"),
    "tokyo": _t("Tokyo Night", "c0caf5", "1a1b26", "c0caf5", "15161e f7768e 9ece6a e0af68 7aa2f7 bb9af7 7dcfff a9b1d6 414868 f7768e 9ece6a e0af68 7aa2f7 bb9af7 7dcfff c0caf5"),
    "one": _t("One Dark", "abb2bf", "282c34", "528bff", "3f4451 e06c75 98c379 e5c07b 61afef c678dd 56b6c2 d7dae0 4f5666 be5046 a5e075 d19a66 4dc4ff de73ff 4cd1e0 e6e6e6"),
    "gruvbox": _t("Gruvbox", "ebdbb2", "282828", "ebdbb2", "3c3836 cc241d 98971a d79921 458588 b16286 689d6a a89984 928374 fb4934 b8bb26 fabd2f 83a598 d3869b 8ec07c ebdbb2"),
    "monokai": _t("Monokai", "f8f8f2", "272822", "f8f8f0", "3b3c35 f92672 a6e22e f4bf75 66d9ef ae81ff a1efe4 f8f8f2 75715e f92672 a6e22e f4bf75 66d9ef ae81ff a1efe4 f9f8f5"),
    "solarized-dark": _t("Solarized Dark", "93a1a1", "002b36", "93a1a1", "073642 dc322f 859900 b58900 268bd2 d33682 2aa198 eee8d5 586e75 cb4b16 93a800 c79a00 4aa3df 6c71c4 45b8ae fdf6e3"),
    "solarized-light": _t("Solarized Light", "586e75", "fdf6e3", "586e75", "073642 dc322f 6b7c00 9a7400 268bd2 d33682 1f857d c9c2ae 657b83 cb4b16 859900 b58900 1f78b8 6c71c4 2aa198 002b36"),
    "paper": _t("Paper", "2b2f36", "fbfaf7", "3465c0", "2b2f36 b8322a 33752c 8a6100 2a5db0 7d3fa3 1b7672 b5b2a8 646a73 cf4a40 43903a a87700 3a74cf 9455bb 238f8a 15181c"),
    "rose": _t("Rose", "4a3b47", "fff5f7", "c2477a", "4a3b47 b8324f 3f7a4f 9a6410 4a62b3 a83f86 2b7d86 d5c3ca 7d6a77 d0476a 4f9462 b47a20 5f79cc c2559c 38959f 2c2029"),
    "black": _t("Pure black", "f2f2f2", "000000", "ffffff", "1c1c1c ff5f5f 5fd75f ffd75f 5fafff d787ff 5fd7d7 d0d0d0 6c6c6c ff8787 87ff87 ffff87 87d7ff ffafff 87ffff ffffff"),
}
FONT = "JetBrains Mono"
LINES = (1000, 10000, 50000, 100000, 0)      # how much output is kept; 0 is all of it


def own(value, otherwise: str) -> str:
    return value if isinstance(value, str) and HEX.fullmatch(value) else otherwise


def of(get, template: dict, ident: str | None = None) -> dict:
    """The colours to use. `get` reads a setting, `template` holds the colours of the desktop; `ident` asks for a theme as it is, without own colours."""
    name = ident or get("terminal.theme")
    if name in THEMES:
        _n, text, back, cursor, sixteen = THEMES[name]
    else:
        text, back, cursor, sixteen = template["fg"], template["view"], template["accent"], SYSTEM[get("appearance.scheme")]
    sixteen = list(sixteen)
    if ident is None:
        text, back, cursor = own(get("terminal.text"), text), own(get("terminal.background"), back), own(get("terminal.cursor_colour"), cursor)
        for n, value in get("terminal.palette").items():
            if n.isdigit() and int(n) < 16:
                sixteen[int(n)] = own(value, sixteen[int(n)])
    return {"text": text, "back": back, "cursor": cursor, "sixteen": sixteen}
