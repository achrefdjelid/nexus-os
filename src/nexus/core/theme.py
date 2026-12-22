"""Design tokens. One table drives the shell, the apps, the greeter and the lock screen.

The look is glass: translucent surfaces with a bright upper edge, a soft shadow and a glow in the accent colour.
What is behind a surface depends on the material:

  blur   the compositor blurs whatever is behind the surface (needs a 3D-accelerated driver)
  mica   the shell paints a blurred copy of the wallpaper behind its own surfaces (no per-frame cost)
  solid  opaque, for high contrast
"""
from __future__ import annotations

from .config import ACCENT_PAIRS, ACCENTS

INK, PAPER = "#0b0713", "#ffffff"
DARK = {"window": "#161221", "view": "#0f0b19", "header": "#1b1629", "raised": "#262035", "popover": "#1e1930",
        "fg": "#f5f3ff", "dim": "#b4acc9", "line": "rgba(196,181,253,0.13)", "glass": "20,14,34", "shade": "rgba(7,3,14,0.50)",
        "edge": "rgba(255,255,255,0.30)", "edge-soft": "rgba(255,255,255,0.13)", "edge-low": "rgba(0,0,0,0.32)",
        "sheen": "rgba(255,255,255,0.11)", "shadow": "rgba(0,0,0,0.46)", "fill": "rgba(255,255,255,0.08)",
        "fill-strong": "rgba(255,255,255,0.15)"}
LIGHT = {"window": "#f5f3fb", "view": "#fdfcff", "header": "#ebe7f6", "raised": "#ffffff", "popover": "#faf8ff",
         "fg": "#1a1426", "dim": "#5b5370", "line": "rgba(40,20,80,0.13)", "glass": "248,245,255", "shade": "rgba(50,35,85,0.20)",
         "edge": "rgba(255,255,255,0.90)", "edge-soft": "rgba(255,255,255,0.60)", "edge-low": "rgba(20,30,50,0.12)",
         "sheen": "rgba(255,255,255,0.50)", "shadow": "rgba(30,40,70,0.24)", "fill": "rgba(20,24,32,0.06)",
         "fill-strong": "rgba(20,24,32,0.12)"}
GNOME_ACCENT = {"violet": "purple", "copper": "orange", "verdigris": "teal", "cobalt": "blue", "orchid": "purple", "moss": "green", "slate": "slate", "rose": "pink"}
THREAD = "rgba(139,82,246,0.95), rgba(0,240,255,0.85), rgba(255,106,213,0.9)"   # the logo's violet, cyan and pink
MATERIALS = ("blur", "mica", "solid")
# (thin surfaces such as the taskbar, surfaces that carry text) for each material
ALPHA = {"blur": {"dark": (0.50, 0.66), "light": (0.54, 0.72)}, "mica": {"dark": (0.60, 0.76), "light": (0.62, 0.78)},
         "solid": {"dark": (1.0, 1.0), "light": (1.0, 1.0)}}
WINDOW_ALPHA = 0.80   # application windows under the blur material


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


def rgba(color: str, alpha: float) -> str:
    return "rgba({},{},{},{:.3g})".format(*_rgb(color), alpha)


def material(effects: str, high_contrast: bool = False) -> str:
    """The material that goes with an effects level ('full', 'reduced' or 'off', see wfconfig.effects)."""
    return "solid" if high_contrast else "blur" if effects == "full" else "mica"


def tokens(scheme: str = "dark", accent: str = "violet", high_contrast: bool = False) -> dict[str, str]:
    t = dict(DARK if scheme == "dark" else LIGHT)
    if high_contrast:
        t |= {"window": "#000000", "view": "#000000", "header": "#0c0c0c", "raised": "#1c1c1c", "popover": "#0c0c0c",
              "fg": "#ffffff", "dim": "#e0e0e0", "line": "rgba(255,255,255,0.55)", "glass": "0,0,0", "edge": "rgba(255,255,255,0.7)",
              "edge-soft": "rgba(255,255,255,0.55)", "sheen": "rgba(255,255,255,0)", "fill": "rgba(255,255,255,0.12)",
              "fill-strong": "rgba(255,255,255,0.24)"} if scheme == "dark" else \
             {"window": "#ffffff", "view": "#ffffff", "header": "#f2f2f2", "raised": "#ffffff", "popover": "#ffffff",
              "fg": "#000000", "dim": "#262626", "line": "rgba(0,0,0,0.6)", "glass": "255,255,255", "edge": "rgba(0,0,0,0.7)",
              "edge-soft": "rgba(0,0,0,0.6)", "sheen": "rgba(255,255,255,0)", "fill": "rgba(0,0,0,0.08)", "fill-strong": "rgba(0,0,0,0.18)"}
    base = ACCENTS[accent]
    fill = base
    ink = max((INK, PAPER), key=lambda c: contrast(fill, c))
    away = PAPER if ink == INK else "#000000"
    while contrast(fill, ink) < 4.6:
        fill = _mix(fill, away, 0.05)
    partner = ACCENT_PAIRS[accent]
    while contrast(partner, ink) < 4.6:  # text sits on the whole blend, so its far end must carry it too
        partner = _mix(partner, away, 0.05)
    text, toward = base, "#ffffff" if scheme == "dark" else "#000000"
    worst = (t["window"], t["raised"], t["header"], t["popover"])
    while min(contrast(text, w) for w in worst) < 4.6:  # accent used as text must stay readable everywhere
        text = _mix(text, toward, 0.05)
    return t | {"accent": fill, "accent2": partner, "accent-ink": ink, "accent-text": text, "glow": rgba(base, 0.45 if scheme == "dark" else 0.34)}


def css_variables(scheme="dark", accent="violet", high_contrast=False, material="mica", app=False) -> str:
    """The colour variables. `app` selects the table for application windows, which are glass only under 'blur'."""
    t = tokens(scheme, accent, high_contrast)
    if high_contrast or material not in MATERIALS:
        material = "solid"
    thin, thick = ALPHA[material][scheme if scheme in ("dark", "light") else "dark"]
    own = {f"--nx-{k}": v for k, v in t.items() if k != "glass"}
    own |= {"--nx-glass": f"rgba({t['glass']},{thin})", "--nx-glass-strong": f"rgba({t['glass']},{thick})",
            "--nx-well": "rgba(0,0,0,0.26)" if scheme == "dark" else "rgba(60,30,110,0.07)",      # a sunken part of a surface
            "--nx-thread": f"linear-gradient(to right, rgba(139,82,246,0), {THREAD}, rgba(255,106,213,0))",
            "--nx-thread-down": f"linear-gradient(to bottom, rgba(139,82,246,0), {THREAD}, rgba(255,106,213,0))",
            "--nx-accent-fill": f"linear-gradient(to bottom, color-mix(in srgb, {t['accent']} 90%, white), {t['accent']})",
            "--nx-accent-blend": f"linear-gradient(135deg, {t['accent']}, {t['accent2']})"}
    see = app and material == "blur"
    win = rgba(t["window"], WINDOW_ALPHA) if see else t["window"]
    side = rgba(t["header"], 0.0) if see else t["header"]
    head = rgba(t["header"], 0.35) if see else t["header"]
    card = rgba(t["raised"], 0.62) if see else t["raised"]
    view = rgba(t["view"], 0.78) if see else t["view"]
    adw = {"accent-bg-color": t["accent"], "accent-fg-color": t["accent-ink"], "accent-color": t["accent-text"],
           "window-bg-color": win, "window-fg-color": t["fg"], "view-bg-color": view, "view-fg-color": t["fg"],
           "headerbar-bg-color": head, "headerbar-fg-color": t["fg"], "headerbar-backdrop-color": head,
           "card-bg-color": card, "card-fg-color": t["fg"], "dialog-bg-color": t["popover"], "dialog-fg-color": t["fg"],
           "popover-bg-color": t["popover"], "popover-fg-color": t["fg"], "sidebar-bg-color": side,
           "sidebar-fg-color": t["fg"], "sidebar-backdrop-color": side, "secondary-sidebar-bg-color": side,
           "secondary-sidebar-backdrop-color": side, "window-radius": "12px"}
    lines = [f"  {k}: {v};" for k, v in own.items()] + [f"  --{k}: {v};" for k, v in adw.items()]
    return ":root {\n" + "\n".join(lines) + "\n}\n"
