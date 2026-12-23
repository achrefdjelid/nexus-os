"""The templates: complete designs of the desktop that the person can choose between (Settings, Personal, Templates).

A template is a table of colours for day and for night, the roundness of its corners, the material of its keys and cards, a wallpaper
and icons, a style sheet of its own (data/css/looks/NAME.css), and the arrangement it goes best with. The arrangement and the colours
are only starting values: whatever the person changes afterwards is kept, for each template separately (config.Settings.choose).

"ashref" is the design of version 3.0; its colours are in nexus.core.theme, and the tables here say how the others differ from it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# What a template decides until the person does. Everything else, such as the size of the text, stays the same in all of them.
KEYS = ("appearance.scheme", "appearance.accent", "appearance.wallpaper", "bar.layout", "side.show", "side.side", "bar.position",
        "bar.style", "bar.size", "bar.align", "bar.labels",
        "top.show", "top.style", "top.plain", "top.size", "top.brand", "top.search", "top.search_at")
CORNERS = {"pane": 24, "bar": 22, "card": 20, "tile": 18, "item": 16, "row": 14, "key": 12}


@dataclass(frozen=True)
class Look:
    name: str
    about: str
    accent: str = "lagoon"
    start: dict = field(default_factory=dict)         # settings, see KEYS
    corners: dict = field(default_factory=lambda: CORNERS)
    night: dict = field(default_factory=dict)         # colours
    day: dict = field(default_factory=dict)
    night_css: dict = field(default_factory=dict)     # style variables that are more than a colour, without their "--nx-"
    day_css: dict = field(default_factory=dict)
    alpha: dict = field(default_factory=dict)         # material -> scheme -> (thin, thick), where it differs from theme.ALPHA
    series: tuple = ()                                # colours of slices and bars
    icons: str = "Ashref"
    walls: tuple = ("terrace-night.jpg", "terrace-day.jpg")
    title: tuple = ("#2b4159", "#4a617a")             # title bars that the compositor draws; it writes on them in white

    @property
    def defaults(self) -> dict:
        return {"appearance.accent": self.accent} | self.start


def _corners(*sizes: int) -> dict:
    return dict(zip(CORNERS, sizes))


def _night(**own) -> dict:
    """Neutral see-through tones for a dark table; the ashref ones are bluish."""
    w, k = "rgba(255,255,255,{})".format, "rgba(0,0,0,{})".format
    return {"line": w(0.12), "shade": k(0.52), "edge": w(0.30), "edge-soft": w(0.15), "edge-low": k(0.30), "sheen": w(0.08), "shadow": k(0.42),
            "fill": w(0.08), "fill-strong": w(0.16), "lit": w(0.18), "lift": k(0.30), "rail-line": w(0.12), "rail-fill-soft": w(0.08)} | own


def _day(**own) -> dict:
    w, k = "rgba(255,255,255,{})".format, "rgba(20,22,28,{})".format
    return {"line": k(0.12), "shade": k(0.32), "edge": w(0.90), "edge-soft": w(0.60), "edge-low": k(0.10), "sheen": w(0.40), "shadow": k(0.26),
            "fill": w(0.36), "fill-strong": w(0.62), "lit": w(0.80), "lift": k(0.15), "rail-line": k(0.10), "rail-fill-soft": w(0.40)} | own


STUDIO = {"bar.layout": "studio"}

LOOKS: dict[str, Look] = {
    "ashref": Look("Ashref", "Soft slate and teal, a deep blue side panel and a dock"),

    # 1. clear glass on pale grey: bright rims, a shadow under every key, one quiet blue
    "clear": Look("Clear Glass", "Transparent glass with bright rims on pale grey, and one quiet blue", "azure",
        {"appearance.scheme": "light", "bar.layout": "studio", "side.show": "never", "bar.size": 60, "bar.labels": "never", "top.style": "pieces", "top.search_at": "end"},
        _corners(30, 29, 26, 22, 20, 18, 99),
        _night(window="#1d1f23", view="#17191c", header="#22252a", raised="#2b2e34", popover="#272a30", fg="#f5f7f9", dim="#b4bac3", glass="40,43,49",
               pill="#e8ebef", pill_low="#cfd5dd", pill_ink="#14181e", rail="#2a2d33", rail_low="#22252a", rail_fg="#f5f7f9", rail_dim="#b4bac3",
               mint="#a9cbd0", ice="#dfe5ec", sky="#94b8e6", lilac="#bcc3dc"),
        _day(window="#d9dadc", view="#e4e5e7", header="#d2d3d5", raised="#e6e7e9", popover="#e5e6e8", fg="#0c0e12", dim="#474c55", glass="222,223,226",
             pill="#ffffff", pill_low="#eceef1", pill_ink="#0c0e12", rail="#dcdde0", rail_low="#d3d4d7", rail_fg="#0c0e12", rail_dim="#474c55",
             mint="#c5d9dc", ice="#f0f2f5", sky="#9dbde6", lilac="#ced3e6"),
        {"raise": "inset 0 1.5px 1px 0 rgba(255,255,255,0.34), inset 0 -1px 1px 0 rgba(255,255,255,0.16), inset 0 0 0 1px rgba(255,255,255,0.07), 0 5px 12px rgba(0,0,0,0.34)",
         "key": "inset 0 1.5px 1px 0 rgba(255,255,255,0.42), inset 0 -1.5px 1px 0 rgba(255,255,255,0.20), inset 0 0 0 1px rgba(255,255,255,0.08), 0 4px 9px rgba(0,0,0,0.32)",
         "press": "inset 0 1.5px 1px 0 rgba(255,255,255,0.66), inset 0 -4px 8px 0 rgba(255,255,255,0.20), 0 6px 12px rgba(58,108,176,0.34)",
         "pick-fill": "linear-gradient(to bottom, #a5c3ea, #86acdf)", "pick-ink": "#0c0e12", "pick-icon": "#23446f", "pick-dim": "#2a3950",
         "pick-shadow": "inset 0 1.5px 1px 0 rgba(255,255,255,0.66), 0 5px 11px rgba(40,84,146,0.34)", "toast": "#34383f", "toast-ink": "#f5f7f9"},
        {"raise": "inset 0 1.5px 1px 0 #ffffff, inset 0 -1.5px 1px 0 rgba(255,255,255,0.80), inset 0 0 0 1px rgba(255,255,255,0.45), 0 6px 14px rgba(38,42,52,0.15)",
         "key": "inset 0 2px 1px 0 #ffffff, inset 0 -2px 1px 0 rgba(255,255,255,0.90), inset 0 0 0 1px rgba(255,255,255,0.50), 0 5px 10px rgba(38,42,52,0.17)",
         "press": "inset 0 2px 1px 0 rgba(255,255,255,0.80), inset 0 -6px 9px 0 rgba(255,255,255,0.30), 0 7px 13px rgba(66,112,178,0.36)",
         "pick-fill": "linear-gradient(to bottom, #abc7ea, #90b3e2)", "pick-ink": "#0c0e12", "pick-icon": "#23446f", "pick-dim": "#2a3950",
         "pick-shadow": "inset 0 2px 1px 0 rgba(255,255,255,0.80), inset 0 -5px 8px 0 rgba(255,255,255,0.28), 0 6px 12px rgba(66,112,178,0.32)",
         "toast": "#2b2f36", "toast-ink": "#f5f7f9"},
        {"mica": {"dark": (0.46, 0.76), "light": (0.40, 0.76)}, "blur": {"dark": (0.42, 0.72), "light": (0.38, 0.72)}},
        ("#5b8ed2", "#7aa9a8", "#8c93b8", "#a8c3e6", "#8d949f"), "Ashref-clear", ("clear-night.jpg", "clear-day.jpg"), ("#30343b", "#565c66")),

    # 2. coloured glass: mint, lilac and peach glow through the rims
    "aurora": Look("Aurora", "Milky glass with mint, lilac and peach glowing through its edges", "lilac",
        {"appearance.scheme": "light", "bar.layout": "studio", "side.show": "rail", "side.side": "left", "bar.size": 60, "bar.labels": "never", "top.style": "bare"},
        _corners(28, 30, 24, 20, 18, 16, 99),
        _night(window="#211f2b", view="#1a1823", header="#272533", raised="#312e40", popover="#2c293a", fg="#f6f4fb", dim="#bdb8cd", glass="44,40,58",
               pill="#e4defa", pill_low="#c9bff1", pill_ink="#1c1630", rail="#2d2a3b", rail_low="#242130", rail_fg="#f6f4fb", rail_dim="#bdb8cd",
               mint="#a6dccb", ice="#f3cdbf", sky="#b3c8ef", lilac="#bfb1f3"),
        _day(window="#e2e1e5", view="#ebeaee", header="#dbdadf", raised="#f0eff3", popover="#efeef2", fg="#131018", dim="#4e4a58", glass="232,231,236",
             pill="#ffffff", pill_low="#efecfb", pill_ink="#131018", rail="#e9e7ee", rail_low="#dfdde6", rail_fg="#131018", rail_dim="#4e4a58",
             mint="#c4e8dc", ice="#f8dcd1", sky="#d2dff6", lilac="#d3c9f8"),
        {"raise": "inset 0 1.5px 1px 0 rgba(255,255,255,0.30), inset 0 0 0 1px rgba(196,182,250,0.22), 0 6px 14px rgba(8,4,24,0.36)",
         "key": "inset 0 1.5px 1px 0 rgba(255,255,255,0.38), inset 0 0 0 1px rgba(168,226,206,0.34), 0 5px 11px rgba(120,214,184,0.13)",
         "press": "inset 0 1.5px 1px 0 rgba(255,255,255,0.72), inset 0 -4px 8px 0 rgba(255,255,255,0.24), 0 6px 15px rgba(150,130,246,0.40)",
         "pick-fill": "linear-gradient(to bottom, #d3c9f8, #b7a8f0)", "pick-ink": "#17112a", "pick-icon": "#4b3a92", "pick-dim": "#3b3160",
         "pick-shadow": "inset 0 1.5px 1px 0 rgba(255,255,255,0.72), 0 5px 13px rgba(150,130,246,0.34)", "toast": "#353146", "toast-ink": "#f6f4fb"},
        {"raise": "inset 0 1.5px 1px 0 #ffffff, inset 0 0 0 1px rgba(255,255,255,0.72), 0 7px 16px rgba(74,64,116,0.14)",
         "key": "inset 0 2px 1px 0 #ffffff, inset 0 0 0 1.5px rgba(166,222,204,0.70), 0 5px 11px rgba(96,190,164,0.20)",
         "press": "inset 0 2px 1px 0 rgba(255,255,255,0.90), inset 0 -5px 9px 0 rgba(255,255,255,0.36), 0 7px 15px rgba(142,122,232,0.36)",
         "pick-fill": "linear-gradient(to bottom, #dcd4fb, #c6baf6)", "pick-ink": "#17112a", "pick-icon": "#4b3a92", "pick-dim": "#3b3160",
         "pick-shadow": "inset 0 2px 1px 0 rgba(255,255,255,0.90), 0 6px 13px rgba(142,122,232,0.30)", "toast": "#2d2939", "toast-ink": "#f6f4fb"},
        {"mica": {"dark": (0.52, 0.78), "light": (0.48, 0.80)}, "blur": {"dark": (0.48, 0.74), "light": (0.44, 0.76)}},
        ("#8f7fe0", "#5fb79c", "#e09a80", "#b9c9ef", "#99929f"), "Ashref-aurora", ("aurora-night.jpg", "aurora-day.jpg"), ("#3b3550", "#645c80")),

    # 3. matt moulded blocks: sage, slate and lilac on warm grey, every key stands on a foot
    "clay": Look("Clay", "Matt moulded blocks in sage, slate and lilac, with keys that stand up", "sage",
        {"appearance.scheme": "light", "bar.layout": "taskbar", "bar.style": "full", "bar.size": 62, "bar.align": "start", "bar.labels": "always", "side.show": "never"},
        _corners(18, 18, 14, 13, 12, 11, 12),
        _night(window="#2a2c2b", view="#232524", header="#303331", raised="#3a3e3b", popover="#343836", fg="#f3f3ee", dim="#bfc2ba", glass="44,47,45",
               pill="#dfe2dc", pill_low="#cbd0c8", pill_ink="#1f2623", rail="#3a5159", rail_low="#31464d", rail_fg="#f5f7f6", rail_dim="#d0dcde",
               mint="#9dbba5", ice="#c3cfc3", sky="#a0b7c1", lilac="#b7abcd"),
        _day(window="#cdcac5", view="#d9d6d1", header="#c6c3be", raised="#e7e4df", popover="#e5e2dd", fg="#1e2224", dim="#44494c", glass="212,209,204",
             pill="#f3f1ed", pill_low="#e3e0db", pill_ink="#1e2224", rail="#3d5760", rail_low="#364e57", rail_fg="#f5f7f6", rail_dim="#dce7e8", **{"rail-line": "rgba(255,255,255,0.12)", "rail-fill-soft": "rgba(255,255,255,0.10)"},
             mint="#9dbba5", ice="#c9d4c9", sky="#a2b9c3", lilac="#c0b5d4"),
        {"raise": "inset 0 1px 0 0 rgba(255,255,255,0.13), 0 3px 0 0 #1c1e1d, 0 8px 14px rgba(0,0,0,0.34)",
         "key": "inset 0 1px 0 0 rgba(255,255,255,0.16), 0 3px 0 0 #1d1f1e, 0 6px 9px rgba(0,0,0,0.30)",
         "press": "inset 0 1px 0 0 rgba(255,255,255,0.30), 0 3px 0 0 #35493d, 0 7px 11px rgba(0,0,0,0.32)", "key-fill": "none",
         "pick-fill": "linear-gradient(to bottom, #7f9f88, #7f9f88)", "pick-ink": "#0f1a14", "pick-icon": "#1f3527", "pick-dim": "#1d2c22",
         "pick-shadow": "inset 0 1px 0 0 rgba(255,255,255,0.32), 0 3px 0 0 #4d6655, 0 6px 10px rgba(0,0,0,0.26)", "toast": "#3d5760", "toast-ink": "#f5f7f6"},
        {"raise": "inset 0 1px 0 0 rgba(255,255,255,0.85), 0 3px 0 0 #b2aea8, 0 9px 15px rgba(58,52,44,0.24)",
         "key": "inset 0 1px 0 0 rgba(255,255,255,0.90), 0 3px 0 0 #b5b1ab, 0 7px 10px rgba(58,52,44,0.20)",
         "press": "inset 0 1px 0 0 rgba(255,255,255,0.34), 0 3px 0 0 #405846, 0 8px 12px rgba(58,52,44,0.28)", "key-fill": "none",
         "pick-fill": "linear-gradient(to bottom, #8fb098, #8fb098)", "pick-ink": "#0f1a14", "pick-icon": "#1f3527", "pick-dim": "#1d2c22",
         "pick-shadow": "inset 0 1px 0 0 rgba(255,255,255,0.40), 0 3px 0 0 #5f7c67, 0 6px 10px rgba(20,28,24,0.26)", "toast": "#3d5760", "toast-ink": "#f5f7f6"},
        {"mica": {"dark": (0.90, 0.95), "light": (0.88, 0.95)}, "blur": {"dark": (0.88, 0.94), "light": (0.86, 0.94)}},
        ("#5f8a6b", "#5b7f8c", "#9384b5", "#a9bba9", "#8f8a82"), "Ashref-clay", ("clay-night.jpg", "clay-day.jpg"), ("#3d5760", "#61757c")),

    # 4. smoked amber: brown glass in front of a warm lamp, white pills, an orange switch
    "ember": Look("Ember", "Smoked amber glass in front of a warm light, with white pills and orange switches", "flame",
        {"appearance.scheme": "dark", "bar.layout": "taskbar", "bar.style": "floating", "bar.size": 64, "bar.labels": "never", "side.show": "never"},
        _corners(32, 26, 26, 22, 20, 18, 99),
        _night(window="#3b2b23", view="#31231c", header="#423027", raised="#503b30", popover="#47352b", fg="#fff7f0", dim="#dfcabb", glass="66,46,36",
               pill="#ffffff", pill_low="#f7eee7", pill_ink="#2a1a11", rail="#4b372c", rail_low="#3c2b22", rail_fg="#fff7f0", rail_dim="#dfcabb",
               shade="rgba(24,12,6,0.52)", lift="rgba(22,10,4,0.30)", shadow="rgba(22,10,4,0.46)", mint="#9cc9bd", ice="#f8efe8", sky="#f3b797", lilac="#d0b09b"),
        _day(window="#ecddd1", view="#f4e9e0", header="#e6d5c7", raised="#f9f0e9", popover="#f7ede5", fg="#2a1a11", dim="#654a3b", glass="240,224,211",
             pill="#ffffff", pill_low="#fbf4ee", pill_ink="#2a1a11", rail="#4b372c", rail_low="#3c2b22", rail_fg="#fff7f0", rail_dim="#dfcabb", **{"rail-line": "rgba(255,255,255,0.12)"},
             shade="rgba(60,34,20,0.34)", lift="rgba(96,56,32,0.16)", shadow="rgba(96,56,32,0.28)", mint="#a9d2c7", ice="#fff8f2", sky="#f5c2a6", lilac="#dcc0ae"),
        {"raise": "0 6px 16px rgba(22,10,4,0.22)", "key": "none", "key-fill": "none", "key-ground": "rgba(26,14,8,0.30)", "key-deep": "rgba(26,14,8,0.44)", "press": "0 5px 14px rgba(244,110,64,0.34)",
         "tab-fill": "linear-gradient(to bottom, #ffffff, #fbf5f0)", "tab-ink": "#2a1a11", "tab-shadow": "0 4px 12px rgba(22,10,4,0.28)",
         "pick-fill": "linear-gradient(to bottom, #ffffff, #fbf5f0)", "pick-ink": "#2a1a11", "pick-icon": "#c4481f", "pick-dim": "#654a3b", "pick-shadow": "0 4px 12px rgba(22,10,4,0.28)",
         "window-fill": "linear-gradient(135deg, #46332a, #3b2b23 45%, #4a3226)", "rail-key": "rgba(26,14,8,0.26)", "rail-raise": "none", "toast": "#ffffff", "toast-ink": "#2a1a11"},
        {"raise": "0 6px 16px rgba(120,72,42,0.16)", "key": "none", "key-fill": "none", "key-ground": "rgba(116,70,44,0.13)", "key-deep": "rgba(116,70,44,0.26)", "press": "0 5px 14px rgba(244,110,64,0.30)",
         "tab-fill": "linear-gradient(to bottom, #4b372c, #3f2d24)", "tab-ink": "#fff7f0", "tab-shadow": "0 4px 12px rgba(96,56,32,0.28)",
         "pick-fill": "linear-gradient(to bottom, #ffffff, #fbf5f0)", "pick-ink": "#2a1a11", "pick-icon": "#c4481f", "pick-dim": "#654a3b", "pick-shadow": "0 4px 12px rgba(22,10,4,0.24)",
         "window-fill": "linear-gradient(135deg, #f1e4d9, #ecddd1 45%, #ecd6c6)", "rail-key": "rgba(26,14,8,0.26)", "rail-raise": "none", "toast": "#3c2b22", "toast-ink": "#fff7f0"},
        {"mica": {"dark": (0.66, 0.82), "light": (0.62, 0.84)}, "blur": {"dark": (0.58, 0.76), "light": (0.58, 0.80)}},
        ("#f07a4e", "#5fa899", "#c99a7c", "#f6c9b0", "#a08a7c"), "Ashref-ember", ("ember-night.jpg", "ember-day.jpg"), ("#4b372c", "#75594a")),

    # 5. grey frosted glass over an evening town: large picture cards, white keys, sky blue
    "skyline": Look("Skyline", "Frosted grey glass over an evening town, with white keys and sky blue", "sky",
        {"appearance.scheme": "dark", "bar.layout": "taskbar", "bar.style": "islands", "bar.position": "top", "bar.size": 54, "bar.labels": "active", "side.show": "never"},
        _corners(28, 24, 22, 20, 18, 16, 99),
        _night(window="#424650", view="#383c45", header="#494d58", raised="#50545f", popover="#474b56", fg="#ffffff", dim="#e6e9ef", glass="86,91,104",
               pill="#ffffff", pill_low="#eef0f4", pill_ink="#1a1f2b", rail="#4a4e59", rail_low="#434751", rail_fg="#ffffff", rail_dim="#e6e9ef",
               mint="#97cfca", ice="#f7cdd6", sky="#a6d9fb", lilac="#c8b1e2", fill="rgba(255,255,255,0.11)", **{"fill-strong": "rgba(255,255,255,0.22)"}),
        _day(window="#dde1e9", view="#e9ecf2", header="#d5dae4", raised="#f0f2f7", popover="#eef0f5", fg="#151a26", dim="#475062", glass="224,228,237",
             pill="#ffffff", pill_low="#f1f3f7", pill_ink="#151a26", rail="#e3e6ed", rail_low="#d9dde6", rail_fg="#151a26", rail_dim="#475062",
             mint="#abdcd7", ice="#fadbe1", sky="#b8e0fb", lilac="#d6c4ea"),
        {"raise": "inset 0 1px 0 0 rgba(255,255,255,0.12), 0 6px 16px rgba(10,14,24,0.18)", "key": "none", "key-fill": "none", "key-ground": "rgba(255,255,255,0.20)",
         "press": "0 5px 13px rgba(92,198,250,0.28)", "tab-fill": "linear-gradient(to bottom, rgba(255,255,255,0.96), rgba(255,255,255,0.90))", "tab-ink": "#1a1f2b", "tab-shadow": "0 4px 11px rgba(10,14,24,0.24)",
         "pick-fill": "linear-gradient(to bottom, #ffffff, #f0f2f6)", "pick-ink": "#1a1f2b", "pick-icon": "#1a6f9f", "pick-dim": "#475062", "pick-shadow": "0 4px 12px rgba(10,14,24,0.24)",
         "window-fill": "linear-gradient(160deg, #4b505c, #424650 50%, #4d4a4a)", "rail-raise": "none", "toast": "#ffffff", "toast-ink": "#1a1f2b"},
        {"raise": "inset 0 1px 0 0 #ffffff, 0 6px 16px rgba(40,52,82,0.13)", "key": "0 2px 7px rgba(40,52,82,0.12)", "key-fill": "none", "key-ground": "rgba(255,255,255,0.86)",
         "press": "0 5px 13px rgba(60,160,220,0.26)", "tab-fill": "linear-gradient(to bottom, #2b3140, #232836)", "tab-ink": "#ffffff", "tab-shadow": "0 4px 11px rgba(40,52,82,0.24)",
         "pick-fill": "linear-gradient(to bottom, #ffffff, #f4f6f9)", "pick-ink": "#151a26", "pick-icon": "#1a6f9f", "pick-dim": "#475062", "pick-shadow": "0 4px 12px rgba(40,52,82,0.18)",
         "window-fill": "linear-gradient(160deg, #e3e7ef, #dde1e9 50%, #e4dfe2)", "rail-raise": "none", "toast": "#232836", "toast-ink": "#ffffff"},
        {"mica": {"dark": (0.70, 0.84), "light": (0.66, 0.84)}, "blur": {"dark": (0.62, 0.78), "light": (0.60, 0.80)}},
        ("#5cc6fa", "#ff7d7d", "#c39be0", "#bfe3f9", "#a4a9b5"), "Ashref-skyline", ("skyline-night.jpg", "skyline-day.jpg"), ("#3c404a", "#5f6470")),

    # 6. deep navy with a line of light along the edge of every pane
    "orbit": Look("Orbit", "Deep navy glass with a line of blue light along its edges", "electric",
        {"appearance.scheme": "dark", "bar.layout": "studio", "side.show": "rail", "side.side": "left", "bar.size": 54, "bar.labels": "never", "top.style": "bare", "top.search_at": "start"},
        _corners(20, 20, 16, 15, 14, 12, 99),
        _night(window="#0e1b30", view="#0a1425", header="#101f37", raised="#152743", popover="#12223c", fg="#f0f6ff", dim="#a5b9d6", glass="15,30,54",
               pill="#dbe9fb", pill_low="#b5d0f2", pill_ink="#0b1b33", rail="#12233e", rail_low="#0c1a30", rail_fg="#f0f6ff", rail_dim="#a5b9d6",
               line="rgba(120,176,246,0.17)", fill="rgba(110,170,250,0.10)", lit="rgba(140,196,255,0.26)", lift="rgba(0,6,18,0.40)", shadow="rgba(0,6,18,0.60)", shade="rgba(2,8,20,0.60)",
               mint="#8bd0dc", ice="#c5e1f8", sky="#93bff5", lilac="#b1b2f0",
               **{"fill-strong": "rgba(110,170,250,0.20)", "edge-soft": "rgba(124,182,252,0.30)", "edge": "rgba(150,204,255,0.55)", "rail-line": "rgba(124,182,252,0.26)", "rail-fill-soft": "rgba(110,170,250,0.10)"}),
        _day(window="#d9e6f6", view="#e7f0fa", header="#cfdff2", raised="#eff6fd", popover="#ecf3fb", fg="#0a1b35", dim="#3b5373", glass="214,229,247",
             pill="#ffffff", pill_low="#e7f0fb", pill_ink="#0a1b35", rail="#12294b", rail_low="#0d1f3a", rail_fg="#f0f6ff", rail_dim="#adc3e2",
             line="rgba(16,52,104,0.14)", shadow="rgba(16,44,92,0.28)", lift="rgba(16,44,92,0.15)", mint="#a5dce6", ice="#d8ebfb", sky="#aed0f9", lilac="#c6c7f6",
             **{"rail-line": "rgba(124,182,252,0.26)", "rail-fill-soft": "rgba(110,170,250,0.12)"}),
        {"raise": "inset 0 0 0 1px rgba(124,182,252,0.18), inset 0 1px 0 0 rgba(150,204,255,0.20), 0 6px 16px rgba(0,6,18,0.34)",
         "key": "inset 0 0 0 1px rgba(124,182,252,0.28), 0 2px 8px rgba(0,6,18,0.28)", "key-ground": "rgba(80,144,232,0.17)",
         "press": "inset 0 0 0 1px rgba(150,206,255,0.55), 0 0 15px rgba(50,136,246,0.44)",
         "tab-fill": "linear-gradient(to bottom, #2a73cf, #1757aa)", "tab-ink": "#ffffff", "tab-shadow": "inset 0 0 0 1px rgba(150,206,255,0.62), 0 0 13px rgba(50,136,246,0.42)",
         "pick-fill": "linear-gradient(to bottom, #2a73cf, #1757aa)", "pick-ink": "#ffffff", "pick-icon": "#ffffff", "pick-dim": "#ffffff",
         "pick-shadow": "inset 0 0 0 1px rgba(150,206,255,0.62), 0 0 13px rgba(50,136,246,0.42)", "rail-raise": "inset 0 0 0 1px rgba(124,182,252,0.18)",
         "window-fill": "linear-gradient(155deg, #17345c, #0e1b30 38%, #0c182b 72%, #132b4e)", "toast": "#1a3a68", "toast-ink": "#f0f6ff"},
        {"raise": "inset 0 0 0 1px rgba(255,255,255,0.80), 0 6px 16px rgba(16,44,92,0.14)", "key": "inset 0 0 0 1px rgba(60,128,222,0.24), 0 2px 8px rgba(16,44,92,0.10)",
         "press": "inset 0 0 0 1px rgba(170,214,255,0.60), 0 0 14px rgba(50,136,246,0.34)",
         "tab-fill": "linear-gradient(to bottom, #2a73cf, #1757aa)", "tab-ink": "#ffffff", "tab-shadow": "inset 0 0 0 1px rgba(170,214,255,0.60), 0 0 13px rgba(50,136,246,0.34)",
         "pick-fill": "linear-gradient(to bottom, #2a73cf, #1757aa)", "pick-ink": "#ffffff", "pick-icon": "#ffffff", "pick-dim": "#ffffff",
         "pick-shadow": "inset 0 0 0 1px rgba(150,206,255,0.62), 0 0 13px rgba(50,136,246,0.42)", "rail-raise": "inset 0 0 0 1px rgba(124,182,252,0.18)",
         "window-fill": "linear-gradient(155deg, #e7f1fc, #d9e6f6 40%, #d3e2f5)", "toast": "#12294b", "toast-ink": "#f0f6ff"},
        {"mica": {"dark": (0.62, 0.82), "light": (0.58, 0.82)}, "blur": {"dark": (0.56, 0.78), "light": (0.54, 0.78)}},
        ("#3f93f2", "#46b6c6", "#8f8df0", "#9ccaf8", "#6f86a6"), "Ashref-orbit", ("orbit-night.jpg", "orbit-day.jpg"), ("#132847", "#33496b")),

    # 7. black cards on mauve smoke, outlined keys, a selection that fades out
    "velvet": Look("Velvet", "Black cards on mauve smoke, with outlined keys and a soft purple light", "mauve",
        {"appearance.scheme": "dark", "bar.layout": "studio", "side.show": "wide", "side.side": "left", "bar.size": 54, "bar.labels": "never", "top.style": "pieces", "top.brand": "none", "top.search_at": "start"},
        _corners(20, 24, 16, 15, 14, 13, 99),
        _night(window="#3a323d", view="#1a151c", header="#332b36", raised="#110d13", popover="#1c161e", fg="#faf5fb", dim="#cdc1d1", glass="18,13,20",
               pill="#f0dfee", pill_low="#d9b9d4", pill_ink="#21141f", rail="#100c12", rail_low="#130e16", rail_fg="#faf5fb", rail_dim="#cdc1d1",
               line="rgba(255,255,255,0.13)", mint="#b3d2c7", ice="#eadcea", sky="#c2bfe0", lilac="#d0aecb", **{"edge-soft": "rgba(255,255,255,0.17)"}),
        _day(window="#e8dee9", view="#f3edf4", header="#e0d5e2", raised="#fcf8fc", popover="#f8f2f8", fg="#1e1321", dim="#5b4a60", glass="241,232,242",
             pill="#ffffff", pill_low="#f7eff7", pill_ink="#1e1321", rail="#1d1520", rail_low="#17111a", rail_fg="#faf5fb", rail_dim="#cdc1d1", **{"rail-line": "rgba(255,255,255,0.13)", "rail-fill-soft": "rgba(255,255,255,0.08)"},
             mint="#c4e0d6", ice="#f1e5f1", sky="#d3d0ec", lilac="#dfc2db"),
        {"raise": "inset 0 0 0 1px rgba(255,255,255,0.08), 0 6px 16px rgba(6,2,8,0.30)", "key": "inset 0 0 0 1px rgba(255,255,255,0.62)", "key-fill": "none", "key-ground": "rgba(16,11,18,0.72)",
         "press": "0 0 16px rgba(206,132,196,0.34)", "tab-fill": "linear-gradient(to right, #935c8c, #5d4159)", "tab-ink": "#ffffff", "tab-shadow": "inset 0 0 0 1px rgba(255,255,255,0.14)",
         "pick-fill": "linear-gradient(to right, #7f5779, #57405a 55%, rgba(60,44,62,0.10))", "pick-ink": "#ffffff", "pick-icon": "#ffffff", "pick-dim": "#f0e4ef", "pick-shadow": "none",
         "rail-raise": "inset 0 0 0 1px rgba(255,255,255,0.08)", "window-fill": "linear-gradient(140deg, #453c48, #3a323d 45%, #332735)", "toast": "#1c161e", "toast-ink": "#faf5fb"},
        {"raise": "inset 0 0 0 1px rgba(255,255,255,0.70), 0 6px 16px rgba(72,40,76,0.13)", "key": "inset 0 0 0 1px rgba(60,36,64,0.44)", "key-fill": "none", "key-ground": "rgba(255,255,255,0.50)",
         "press": "0 4px 14px rgba(150,90,142,0.30)", "tab-fill": "linear-gradient(to right, #8d5f86, #57405a)", "tab-ink": "#ffffff", "tab-shadow": "0 3px 10px rgba(72,40,76,0.20)",
         "pick-fill": "linear-gradient(to right, #7f5779, #57405a 55%, rgba(60,44,62,0.10))", "pick-ink": "#ffffff", "pick-icon": "#ffffff", "pick-dim": "#f0e4ef", "pick-shadow": "none",
         "rail-raise": "inset 0 0 0 1px rgba(255,255,255,0.08)", "window-fill": "linear-gradient(140deg, #efe6f0, #e8dee9 45%, #e2d4e3)", "toast": "#1d1520", "toast-ink": "#faf5fb"},
        {"mica": {"dark": (0.74, 0.88), "light": (0.60, 0.84)}, "blur": {"dark": (0.68, 0.84), "light": (0.56, 0.80)}},
        ("#c98fc0", "#7fb8a4", "#8f8ac8", "#e6cfe3", "#8a7d8e"), "Ashref-velvet", ("velvet-night.jpg", "velvet-day.jpg"), ("#1d1520", "#4a3d4e")),
}


def of(name: str) -> Look:
    return LOOKS.get(name) or LOOKS["ashref"]


def table(name: str, scheme: str) -> dict:
    """The colours in which a template differs from the ashref ones."""
    own = of(name).night if scheme == "dark" else of(name).day
    return {k.replace("_", "-"): v for k, v in own.items()}
