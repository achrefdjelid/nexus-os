"""Design tokens. One table drives the shell, the apps, the greeter and the lock screen."""
from __future__ import annotations

from .config import ACCENTS

INK, PAPER = "#15110e", "#ffffff"
DARK = {"window": "#1a1d1e", "view": "#141718", "header": "#1f2324", "raised": "#282d2e", "popover": "#232829",
        "fg": "#eceae4", "dim": "#a3aaa7", "line": "rgba(236,234,228,0.10)", "glass": "26,29,30", "shade": "rgba(0,0,0,0.45)"}
LIGHT = {"window": "#f4f1eb", "view": "#fcfaf6", "header": "#ebe7df", "raised": "#ffffff", "popover": "#fbf9f5",
         "fg": "#1d2122", "dim": "#59605e", "line": "rgba(29,33,34,0.13)", "glass": "246,243,237", "shade": "rgba(40,32,24,0.18)"}
GNOME_ACCENT = {"copper": "orange", "verdigris": "teal", "cobalt": "blue", "orchid": "purple", "moss": "green", "slate": "slate"}


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def luminance(color: str) -> float:
    c = [v / 255 for v in _rgb(color)]
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _mix(a: str, b: str, t: float) -> str:
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(_rgb(a), _rgb(b)))


def tokens(scheme: str = "dark", accent: str = "copper", high_contrast: bool = False) -> dict[str, str]:
    t = dict(DARK if scheme == "dark" else LIGHT)
    if high_contrast:
        t |= {"window": "#000000", "view": "#000000", "header": "#0c0c0c", "raised": "#1c1c1c", "popover": "#0c0c0c",
              "fg": "#ffffff", "dim": "#e0e0e0", "line": "rgba(255,255,255,0.55)"} if scheme == "dark" else \
             {"window": "#ffffff", "view": "#ffffff", "header": "#f2f2f2", "raised": "#ffffff", "popover": "#ffffff",
              "fg": "#000000", "dim": "#262626", "line": "rgba(0,0,0,0.6)"}
    base = ACCENTS[accent]
    fill = base
    ink = max((INK, PAPER), key=lambda c: contrast(fill, c))
    away = PAPER if ink == INK else "#000000"
    while contrast(fill, ink) < 4.6:
        fill = _mix(fill, away, 0.05)
    text, toward = base, "#ffffff" if scheme == "dark" else "#000000"
    worst = (t["window"], t["raised"], t["header"], t["popover"])
    while min(contrast(text, w) for w in worst) < 4.6:  # accent used as text must stay readable everywhere
        text = _mix(text, toward, 0.05)
    return t | {"accent": fill, "accent-ink": ink, "accent-text": text}


def css_variables(scheme="dark", accent="copper", high_contrast=False, glass=True, text_scale=1.0) -> str:
    t = tokens(scheme, accent, high_contrast)
    alpha = 1.0 if high_contrast or not glass else 0.74
    own = {f"--nx-{k}": v for k, v in t.items() if k != "glass"}
    own["--nx-glass"] = f"rgba({t['glass']},{alpha})"
    own["--nx-glass-strong"] = f"rgba({t['glass']},{max(alpha, 0.88)})"
    adw = {"accent-bg-color": t["accent"], "accent-fg-color": t["accent-ink"], "accent-color": t["accent-text"],
           "window-bg-color": t["window"], "window-fg-color": t["fg"], "view-bg-color": t["view"], "view-fg-color": t["fg"],
           "headerbar-bg-color": t["header"], "headerbar-fg-color": t["fg"], "headerbar-backdrop-color": t["header"],
           "card-bg-color": t["raised"], "card-fg-color": t["fg"], "dialog-bg-color": t["popover"], "dialog-fg-color": t["fg"],
           "popover-bg-color": t["popover"], "popover-fg-color": t["fg"], "sidebar-bg-color": t["header"],
           "sidebar-fg-color": t["fg"], "sidebar-backdrop-color": t["header"], "secondary-sidebar-bg-color": t["header"]}
    lines = [f"  {k}: {v};" for k, v in own.items()] + [f"  --{k}: {v};" for k, v in adw.items()]
    return ":root {\n" + "\n".join(lines) + "\n}\n"
