"""Design tokens. One table drives the shell, the apps, the greeter and the lock screen.

The look is soft slate: frosted panes and raised cards with a lit upper edge and a soft shadow, a deep blue side panel, and a
few quiet colours (mint, ice, sky, lilac) for things that are to be told apart. It comes in Day ("light") and Night ("dark").
What is behind a pane depends on the material:

  blur   the compositor blurs whatever is behind the surface (needs a 3D-accelerated driver)
  mica   the shell paints a blurred copy of the wallpaper behind its own surfaces (no per-frame cost)
  solid  opaque, for high contrast
"""
from __future__ import annotations

import re
from pathlib import Path

from . import looks, paths
from .config import ACCENT_PAIRS, ACCENTS

INK, PAPER = "#10202f", "#ffffff"
DARK = {"window": "#1d2d40", "view": "#18273a", "header": "#213349", "raised": "#2b3f56", "popover": "#26394f",
        "fg": "#eff5fb", "dim": "#adbed0", "line": "rgba(190,214,238,0.13)", "glass": "33,50,71", "shade": "rgba(8,16,27,0.52)",
        "edge": "rgba(255,255,255,0.30)", "edge-soft": "rgba(214,232,250,0.15)", "edge-low": "rgba(4,10,18,0.34)",
        "sheen": "rgba(214,232,250,0.09)", "shadow": "rgba(5,12,21,0.42)", "fill": "rgba(206,226,246,0.09)",
        "fill-strong": "rgba(206,226,246,0.17)", "lit": "rgba(214,232,250,0.20)", "lift": "rgba(5,12,21,0.30)",
        "pill": "#d5e2ee", "pill-low": "#b4c7d9", "pill-ink": "#16283b"}
LIGHT = {"window": "#ccd6e0", "view": "#e3eaf1", "header": "#c5d0dc", "raised": "#e0e8ef", "popover": "#dfe7ee",
         "fg": "#15273a", "dim": "#41546a", "line": "rgba(21,39,58,0.12)", "glass": "205,217,229", "shade": "rgba(26,44,66,0.34)",
         "edge": "rgba(255,255,255,0.90)", "edge-soft": "rgba(255,255,255,0.55)", "edge-low": "rgba(21,39,58,0.12)",
         "sheen": "rgba(255,255,255,0.38)", "shadow": "rgba(24,42,64,0.28)", "fill": "rgba(255,255,255,0.34)",
         "fill-strong": "rgba(255,255,255,0.62)", "lit": "rgba(255,255,255,0.72)", "lift": "rgba(24,42,64,0.17)",
         "pill": "#ffffff", "pill-low": "#e6edf4", "pill-ink": "#15273a"}
# The side panel is deep blue by day and by night. The four quiet colours carry dark text in both.
PANEL = {"rail": "#2d435c", "rail-low": "#1b2e45", "rail-fg": "#eef4fa", "rail-dim": "#b3c5d7", "rail-line": "rgba(214,232,250,0.13)", "rail-fill-soft": "rgba(214,232,250,0.09)"}
HUES = {"mint": "#8fc6c1", "ice": "#d3e7f1", "sky": "#9dbbdb", "lilac": "#b0aed6"}
# Slices and bars, told apart by lightness as well as by hue.
SERIES = ("#4a8cc4", "#4aa3a2", "#8a7fc4", "#9ec4d8", "#7f93a6")
GNOME_ACCENT = {"lagoon": "teal", "violet": "purple", "copper": "orange", "verdigris": "teal", "cobalt": "blue", "orchid": "purple", "moss": "green", "slate": "slate", "rose": "pink",
                "azure": "blue", "lilac": "purple", "sage": "green", "flame": "orange", "sky": "blue", "electric": "blue", "mauve": "purple",
                "graphite": "slate", "denim": "blue", "amber": "orange", "ultramarine": "blue", "periwinkle": "blue", "crystal": "blue"}
MATERIALS = ("blur", "mica", "solid")
# (thin surfaces such as the taskbar, surfaces that carry text) for each material
ALPHA = {"blur": {"dark": (0.56, 0.74), "light": (0.56, 0.78)}, "mica": {"dark": (0.60, 0.78), "light": (0.60, 0.82)},
         "solid": {"dark": (1.0, 1.0), "light": (1.0, 1.0)}}


def wallpaper(scheme: str, look: str = "ashref"):
    """The picture that goes with a template and a scheme when the person has chosen none."""
    return paths.SHARE / "wallpapers" / looks.of(look).walls[scheme != "dark"]


def picture(settings):
    """The wallpaper in use: the person's own, or the one that goes with the template."""
    chosen = settings.get("appearance.wallpaper")
    if chosen and Path(chosen).is_file():
        return Path(chosen)
    return wallpaper(settings.get("appearance.scheme"), settings.get("appearance.template"))


def series(settings) -> tuple:
    look, scheme = looks.of(settings.get("appearance.template")), settings.get("appearance.scheme")
    ground = of(settings)["window"]
    return tuple(seen(c, ground, 1.6 if scheme == "light" else 2.0) for c in (scheme == "dark" and look.series_night) or look.series or SERIES)


def seen(color: str, ground: str, least: float) -> str:
    """The colour, made darker or lighter in small steps until it stands out from the ground."""
    end = 0 if luminance(ground) > 0.18 else 255
    for _ in range(24):
        if contrast(color, ground) >= least:
            break
        color = "#" + "".join(f"{round(c + (end - c) * 0.06):02x}" for c in _rgb(color))
    return color


def of(settings) -> dict[str, str]:
    """The colours in use."""
    return tokens(settings.get("appearance.scheme"), settings.get("appearance.accent"), settings.get("appearance.high_contrast"), settings.get("appearance.template"))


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


def tokens(scheme: str = "dark", accent: str = "lagoon", high_contrast: bool = False, look: str = "ashref") -> dict[str, str]:
    t = dict(DARK if scheme == "dark" else LIGHT) | PANEL | HUES | looks.table(look, scheme)
    if high_contrast:
        t |= {"window": "#000000", "view": "#000000", "header": "#0c0c0c", "raised": "#1c1c1c", "popover": "#0c0c0c",
              "fg": "#ffffff", "dim": "#e0e0e0", "line": "rgba(255,255,255,0.55)", "glass": "0,0,0", "edge": "rgba(255,255,255,0.7)",
              "edge-soft": "rgba(255,255,255,0.55)", "sheen": "rgba(255,255,255,0)", "fill": "rgba(255,255,255,0.12)",
              "fill-strong": "rgba(255,255,255,0.24)"} if scheme == "dark" else \
             {"window": "#ffffff", "view": "#ffffff", "header": "#f2f2f2", "raised": "#ffffff", "popover": "#ffffff",
              "fg": "#000000", "dim": "#262626", "line": "rgba(0,0,0,0.6)", "glass": "255,255,255", "edge": "rgba(0,0,0,0.7)",
              "edge-soft": "rgba(0,0,0,0.6)", "sheen": "rgba(255,255,255,0)", "fill": "rgba(0,0,0,0.08)", "fill-strong": "rgba(0,0,0,0.18)"}
    if high_contrast:
        t |= {"lit": t["edge-soft"], "lift": "rgba(0,0,0,0)", "pill": t["fg"], "pill-low": t["fg"], "pill-ink": t["window"]}
    if high_contrast:
        t |= {"rail": "#000000", "rail-low": "#000000", "rail-fg": "#ffffff", "rail-dim": "#e0e0e0", "rail-line": "rgba(255,255,255,0.55)"}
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


def css_variables(scheme="dark", accent="lagoon", high_contrast=False, material="mica", app=False, look="ashref") -> str:
    """The colour variables. `app` selects the table for application windows, which are glass only under 'blur'."""
    t = tokens(scheme, accent, high_contrast, look)
    if high_contrast or material not in MATERIALS:
        material = "solid"
    scheme, design = "light" if scheme == "light" else "dark", looks.of(look)
    thin, thick = (design.alpha.get(material) or ALPHA[material])[scheme]
    own = {f"--nx-{k}": v for k, v in t.items() if k != "glass"}
    own |= {"--nx-glass": f"rgba({t['glass']},{thin})", "--nx-glass-strong": f"rgba({t['glass']},{thick})",
            "--nx-well": "rgba(6,14,24,0.24)" if scheme == "dark" else "rgba(24,46,72,0.08)",      # a sunken part of a surface
            "--nx-rail-fill": f"linear-gradient(to bottom, {t['rail']}, {t['rail-low']})",
            "--nx-pill-fill": f"linear-gradient(to bottom, {t['pill']}, {t['pill-low']})",
            "--nx-raise": f"inset 0 1px 0 0 {t['lit']}, 0 3px 9px {t['lift']}",      # what makes a card or a key stand out
            "--nx-accent-fill": f"linear-gradient(to bottom, color-mix(in srgb, {t['accent']} 86%, white), {t['accent']})",
            "--nx-accent-blend": f"linear-gradient(135deg, {t['accent']}, {t['accent2']})"}
    # what a template may put in the place of a plain colour: the material of cards, keys and of what is chosen
    parts = {"key": "var(--nx-raise)", "key-fill": f"linear-gradient(to bottom, {t['sheen']}, rgba(255,255,255,0) 90%)", "key-ground": t["fill-strong"], "key-deep": t["fill-strong"], "key-ink": t["fg"],
             "press": f"inset 0 1px 0 0 rgba(255,255,255,0.36), 0 3px 9px {t['lift']}", "window-fill": "none",
             "sunk": f"inset 0 2px 5px {t['lift']}",                # the edge of a tray that is pressed into a surface
             "tab-fill": "var(--nx-accent-fill)", "tab-ink": t["accent-ink"], "tab-shadow": "var(--nx-press)",
             "pick-fill": "linear-gradient(to bottom, #d5e2ee, #b1c5d7)", "pick-ink": "#15273a", "pick-icon": "#35607c", "pick-dim": "#3a5066",
             "pick-shadow": "inset 0 1px 0 0 rgba(255,255,255,0.75), 0 3px 9px rgba(5,12,21,0.34)",
             "rail-key": t["rail-fill-soft"], "rail-hover": "color-mix(in srgb, currentColor 12%, transparent)", "rail-lit": "inset 0 1px 0 0 rgba(255,255,255,0.20)",
             "rail-raise": "inset 0 1px 0 0 rgba(255,255,255,0.17)", "hue-ink": "#15273a", "hue-dim": "#2b4156", "toast": "#263b52", "toast-ink": "#eef4fa"}
    if not high_contrast:
        parts |= design.night_css if scheme == "dark" else design.day_css
    own |= {f"--nx-{k}": v for k, v in parts.items()} | {f"--nx-r-{k}": f"{v}px" for k, v in design.corners.items()}
    see = app and material == "blur"
    clear = design.window_alpha
    win = rgba(t["window"], clear) if see else t["window"]
    if see and parts["window-fill"] != "none":       # the gradient lies over the colour: together they are as opaque as the colour alone
        win = rgba(t["window"], 0.30)
        own["--nx-window-fill"] = re.sub(r"#[0-9a-f]{6}", lambda m: rgba(m[0], max(0.0, 1 - (1 - clear) / 0.70)), parts["window-fill"])
    through = parts["window-fill"] != "none"          # the window has a gradient of its own, so its bars let it show
    side = rgba(t["header"], 0.0) if see or through else t["header"]
    head = rgba(t["header"], 0.35 if see else 0.0) if see or through else t["header"]
    card = rgba(t["raised"], 0.62 if not design.liquid else 0.34) if see else t["raised"]
    view = rgba(t["view"], 0.78 if not design.liquid else 0.50) if see else t["view"]
    adw = {"accent-bg-color": t["accent"], "accent-fg-color": t["accent-ink"], "accent-color": t["accent-text"],
           "window-bg-color": win, "window-fg-color": t["fg"], "view-bg-color": view, "view-fg-color": t["fg"],
           "headerbar-bg-color": head, "headerbar-fg-color": t["fg"], "headerbar-backdrop-color": head,
           "card-bg-color": card, "card-fg-color": t["fg"], "dialog-bg-color": t["popover"], "dialog-fg-color": t["fg"],
           "popover-bg-color": t["popover"], "popover-fg-color": t["fg"], "sidebar-bg-color": side,
           "sidebar-fg-color": t["fg"], "sidebar-backdrop-color": side, "secondary-sidebar-bg-color": side,
           "secondary-sidebar-backdrop-color": side, "window-radius": f"{min(design.corners['pane'], 26) - (4 if look == 'ashref' else 0)}px"}
    lines = [f"  {k}: {v};" for k, v in own.items()] + [f"  --{k}: {v};" for k, v in adw.items()]
    return ":root {\n" + "\n".join(lines) + "\n}\n"


def cover(sheet: str, look: str = "ashref", accent: str = "") -> str:
    """The style sheet of the login or the lock screen with its colours filled in. Both are dark by day as well: they stand
    alone before the night picture of the template."""
    accent = accent if accent in ACCENTS else looks.of(look).accent
    t = tokens("dark", accent, look=look)
    colors = {"pane": rgba(_mix(t["raised"], "#ffffff", 0.10), 0.80), "pane-low": rgba(t["window"], 0.86), "pane-lit": rgba(_mix(t["raised"], "#ffffff", 0.24), 0.92),
              "well": rgba(_mix(t["view"], "#000000", 0.30), 0.54), "note": rgba(_mix(t["view"], "#000000", 0.30), 0.80), "edge": t["edge-soft"], "ink": t["fg"],
              "accent-text": t["accent-text"], "glow": rgba(t["accent-text"], 0.34), "key": _mix(t["accent"], "#ffffff", 0.10), "key-low": t["accent"], "key-ink": t["accent-ink"],
              "pill": t["pill"], "pill-low": t["pill-low"], "pill-ink": t["pill-ink"]}
    return re.sub(r"@([a-z-]+)@", lambda m: colors[m[1]], sheet)
