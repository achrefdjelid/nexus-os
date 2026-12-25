"""Generates the compositor configuration from the user's settings.

wayfire.ini is an output, not a place for manual edits: it is rewritten whenever a related setting changes, and
Wayfire reloads it live. Personal additions go to ~/.config/ashref/wayfire-extra.ini, which is appended.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import fonts, looks, motion, paths, recording, theme

DO = "busctl --user call org.ashrefos.Shell /org/ashrefos/Shell org.ashrefos.Shell Do s "
KEYS = [  # name, binding, shell action or command
    ("launcher", "<super>", DO + "launcher"), ("apps", "<super> <shift> KEY_A", DO + "apps"), ("quick", "<super> KEY_A", DO + "quick"), ("center", "<super> KEY_N", DO + "center"),
    ("clipboard", "<super> KEY_V", DO + "clipboard"), ("assistant", "<super> KEY_SPACE", DO + "assistant"),
    ("shortcuts", "<super> KEY_SLASH", DO + "shortcuts"), ("lock", "<super> KEY_L", DO + "lock"),
    ("power", "<ctrl> <alt> KEY_DELETE | KEY_POWER", DO + "power-menu"), ("terminal", "<super> KEY_ENTER", "ashref-app terminal"),
    ("files", "<super> KEY_E", "ashref-app files"), ("settings", "<super> KEY_I", "ashref-app settings"),
    ("displays", "<super> KEY_P | KEY_SWITCHVIDEOMODE", "ashref-app settings --page display"), ("monitor", "<ctrl> <shift> KEY_ESC", "ashref-app monitor"), ("shot", "KEY_SYSRQ", DO + "screenshot"), ("shotapp", "<super> <shift> KEY_S", "ashref-app screenshot"), ("record", "<super> <shift> KEY_R", DO + "record"),
    ("shotarea", "<shift> KEY_SYSRQ", DO + "screenshot-area"), ("mute", "KEY_MUTE", DO + "volume-mute"),
    ("sizeauto", "<super> KEY_0", DO + "size-auto"), ("micmute", "KEY_MICMUTE", DO + "mic-mute"),
]
REPEAT = [("volup", "KEY_VOLUMEUP", DO + "volume-up"), ("voldown", "KEY_VOLUMEDOWN", DO + "volume-down"),
          ("lightup", "KEY_BRIGHTNESSUP", DO + "brightness-up"), ("lightdown", "KEY_BRIGHTNESSDOWN", DO + "brightness-down"),
          ("sizeup", "<super> KEY_EQUAL | <super> KEY_KPPLUS", DO + "size-up"), ("sizedown", "<super> KEY_MINUS | <super> KEY_KPMINUS", DO + "size-down")]
SAFE = re.compile(r"[A-Za-z0-9_:,.()+ -]*")  # keeps user values from adding lines or sections
MODE = re.compile(r"\d{3,5}x\d{3,5}(@\d{4,6})?")
TRANSFORMS = ("normal", "90", "180", "270", "flipped", "90_flipped", "180_flipped", "270_flipped")


def _safe(value: str) -> str:
    return value if SAFE.fullmatch(value) else ""


GLASS = Path("/usr/share/wayfire/metadata/ashref-glass.xml")


def glass_mark() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "ashref-glass"


def bends() -> bool:
    """Whether the compositor that runs knows the glass plugin. It learns the names of options once, when it starts; right after an update
    an older one may still be running. ashref.session.prepare leaves the mark before it starts the compositor."""
    return glass_mark().exists()


def effects(setting: str, software: bool) -> str:
    """Blur, bending windows and the cube: 'auto' has them with a real GPU, and leaves them out without one, where they would
    make the desktop slow. Movement is a matter of its own: see ashref.core.motion."""
    return ("reduced" if software else "full") if setting == "auto" else setting


def _color(value: str, alpha: float = 1.0) -> str:
    return " ".join(f"{int(value[i:i + 2], 16) / 255:.3f}" for i in (1, 3, 5)) + f" {alpha}"


def render(settings, software: bool = False, extra: str = "", testing: bool = False, through: tuple = ()) -> str:
    g = settings.get

    def yes(key: str) -> str:
        return str(g(key)).lower()
    fx = effects(g("appearance.effects"), software)
    t = theme.of(settings)

    def span(kind: str, base: int, still: int = 1) -> str:
        return f"{motion.ms(settings, base) if motion.on(settings, kind) else still}ms circle"
    bent = fx == "full" and bends()
    elastic = fx == "full" and g("motion.on") and g("appearance.elastic")
    cube = fx == "full" and motion.on(settings, "workspaces") and g("appearance.cube") and g("workspaces.count") >= 3  # a cube needs at least three faces
    plugins = ("ashref-steady ashref-sharp autostart command decoration expo foreign-toplevel grid gtk-shell idle input-method-v1 ipc ipc-rules move place resize scale "
               "oswitch ashref-overview session-lock shortcuts-inhibit switcher vswitch wayfire-shell window-rules wm-actions xdg-activation zoom").split()
    plugins += (["animate"] if g("motion.on") else []) + (["ashref-glass"] if bent else ["blur"] if fx == "full" else []) + (["wobbly"] if elastic else [])
    plugins += (["cube"] if cube else []) + (["stipc"] if testing else [])
    bg, bars = _color(t["view"]), looks.of(g("appearance.template")).title
    # Ashref OS apps draw their own title bars and say so. Programs that leave the choice open (Qt, some X11 ones) get
    # the compositor's title bar, styled in the [decoration] section, so every window can be moved and closed.
    s: dict[str, dict[str, object]] = {
        "core": {"plugins": " ".join(plugins), "vwidth": g("workspaces.count"), "vheight": 1, "close_top_view": "<super> KEY_Q | <alt> KEY_F4",
                 "preferred_decoration_mode": "server", "background_color": bg, "xwayland": "true"},
        "input": {"xkb_layout": _safe(g("input.kb_layout")) or "us", "xkb_variant": _safe(g("input.kb_variant")), "xkb_options": _safe(g("input.kb_options")),
                  "kb_repeat_rate": g("input.repeat_rate"), "kb_repeat_delay": g("input.repeat_delay"), "kb_numlock_default_state": yes("input.numlock"),
                  "mouse_cursor_speed": g("input.pointer_speed"), "mouse_accel_profile": g("input.pointer_accel"), "mouse_scroll_speed": g("input.scroll_speed"),
                  "mouse_natural_scroll": yes("input.mouse_natural_scroll"), "middle_emulation": yes("input.middle_emulation"), "left_handed_mode": yes("input.left_handed"),
                  "touchpad_cursor_speed": g("input.touchpad_speed"), "touchpad_scroll_speed": g("input.touchpad_scroll_speed"), "natural_scroll": yes("input.natural_scroll"),
                  "tap_to_click": yes("input.tap_to_click"), "disable_touchpad_while_typing": str(not g("input.touchpad_while_typing")).lower(),
                  "cursor_theme": "Adwaita", "cursor_size": g("appearance.cursor_size"), "modifier_binding_timeout": 800},
        "autostart": {"autostart_wf_shell": "false", "session": "ashref-session-start"},
        "idle": {"screensaver_timeout": -1, "dpms_timeout": -1 if recording.state() else g("power.screen_off_after") or -1},
        # Wayfire writes the titles in white whatever the colour, so these bars are dark by day as well.
        "decoration": {"active_color": _color(bars[0]), "inactive_color": _color(bars[1]), "font": fonts.family(settings), "title_height": 26, "border_size": 1,
                       "button_order": "minimize maximize close"},
        "grid": {"duration": span("snap", 280, 0), "type": "crossfade" if motion.on(settings, "snap") else "none", "slot_l": "<super> KEY_LEFT", "slot_r": "<super> KEY_RIGHT", "slot_c": "<super> KEY_UP",
                 "restore": "none"},
        "ashref-steady": {"restore": "<super> KEY_DOWN"},      # Wayfire's own "restore" falls over when no window has the keyboard
        "move": {"activate": "<super> BTN_LEFT", "enable_snap": "true", "preview_base_color": _color(t["accent"], 0.25), "preview_base_border": _color(t["accent"], 0.9)},
        "resize": {"activate": "<super> BTN_RIGHT"},
        "place": {"mode": "center"},
        "wm-actions": {"minimize": "<super> KEY_H", "toggle_showdesktop": "<super> KEY_D", "toggle_fullscreen": "<super> KEY_F11", "toggle_maximize": "<super> KEY_M"},
        # Gently off and gently in, the same both ways: "circle" is fastest at its first picture, and windows on their way back seemed to jump.
        "scale": {"toggle": "none", "duration": span("overview", 400).replace("circle", "sigmoid"), "spacing": 44, "outer_margin": 34, "title_overlay": "never", "include_minimized": "true"},
        "ashref-overview": {"toggle": "<super> KEY_TAB", "back": _color(t["header"], 0.95), "text": _color(t["fg"]), "font": fonts.family(settings),
                            "fade": f"{motion.ms(settings, 180) if motion.on(settings, 'overview') else 1}ms linear"},
        "expo": {"toggle": "<super> KEY_W", "duration": span("overview", 420), "background": bg, "offset": 14},
        "vswitch": {"duration": span("workspaces", 340), "background": bg, "with_win_left": "<ctrl> <super> <shift> KEY_LEFT",
                    "with_win_right": "<ctrl> <super> <shift> KEY_RIGHT"},
        "oswitch": {"next_output": "<super> KEY_O", "next_output_with_win": "<super> <shift> KEY_O"},
        "switcher": {"next_view": "<alt> KEY_TAB", "prev_view": "<alt> <shift> KEY_TAB", "speed": span("switcher", 400),
                     "view_thumbnail_rotation": 34 if fx == "full" else 0},
        "zoom": {"modifier": "<super>", "speed": "0.01"},
        "command": {},
    }
    for i in range(1, g("workspaces.count") + 1):
        s["vswitch"] |= {f"binding_{i}": f"<super> KEY_{i}", f"send_win_{i}": f"<super> <shift> KEY_{i}"}
        s["expo"][f"select_workspace_{i}"] = f"KEY_{i}"
    for name, binding, command in KEYS:
        s["command"] |= {f"binding_{name}": binding, f"command_{name}": command}
    for name, binding, command in REPEAT:
        s["command"] |= {f"repeatable_binding_{name}": binding, f"command_{name}": command}
    if g("input.gestures"):     # on a touchpad three fingers sideways are for vswipe, three and four up and down for our own plugin; the "swipe" bindings are for touchscreens
        s["core"]["plugins"] += " vswipe ashref-swipe"
        s["vswipe"] = {"enable_horizontal": "true", "enable_vertical": "false", "fingers": 3, "background": bg, "duration": span("workspaces", 180), "threshold": 0.25, "speed_factor": 256}
        s["command"]["binding_apps"] += " | swipe up 3"
        # On a touchscreen, too, three fingers down put the page with all applications away. They used to open the workspaces, also while that page was
        # closing: it went, the workspaces came, and everything came back.
        s["command"] |= {"binding_apps_down": "swipe down 3", "command_apps_down": s["command"]["command_apps"].replace("Do s apps", "Do s apps-close")}
        s["ashref-overview"]["toggle"] += " | swipe up 4"
    turn = {"rotate_left": "<ctrl> <super> KEY_LEFT", "rotate_right": "<ctrl> <super> KEY_RIGHT"}
    if cube:  # workspaces are the faces of a cube: the same keys turn it, and Ctrl+Alt with a drag spins it freely
        s["cube"] = turn | {"activate": "<ctrl> <alt> BTN_LEFT", "background_mode": "simple", "background": _color(theme._mix(t["view"], "#000000", 0.55)),
                            "light": "true", "zoom": 0.22, "deform": 0, "initial_animation": f"{motion.ms(settings, 350)}ms", "speed_zoom": 0.07,
                            "speed_spin_horiz": 0.02, "speed_spin_vert": 0.02}
    else:
        s["vswitch"] |= {"binding_left": turn["rotate_left"], "binding_right": turn["rotate_right"]}
    if g("motion.on"):
        # "duration" is what minimising takes. Opening and closing go through the option of their own kind, which has its own length.
        kind, windows = g("motion.windows"), '(type equals "toplevel" | (type equals "x-or" & focusable equals true))'
        s["animate"] = {"open_animation": "none", "close_animation": "none", "enabled_for": "none", "duration": f"{motion.ms(settings, g('motion.minimize_length')) if motion.on(settings, 'minimize') else 0}ms sigmoid", "startup_duration": "450ms"}
        for name, base, curve in (("fade", 240, "circle"), ("zoom", 300, "circle"), ("fire", 650, "linear")):
            s["animate"] |= {f"{name}_enabled_for": windows if name == kind else "none", f"{name}_duration": f"{motion.ms(settings, base)}ms {curve}"}
    if fx == "full":  # the glass material: everything translucent shows a blurred, slightly more vivid copy of what is behind it
        # The sheet that darkens a display and the one of slurp, to choose a part of the screen, are to be seen through.
        panes = 'type is "panel" | (type is "overlay" & !(app_id is "ashref-dimmer") & !(app_id is "selection"))'
        own = f'(type is "toplevel" & app_id contains "ashrefos") | {panes}'
        foreign = 'type is "toplevel" & !(app_id is "brave-browser")'
        s["blur"] = {"blur_by_default": f'({foreign}) | {panes}', "method": "kawase", "kawase_offset": 4.2,
                     "kawase_degrade": 3, "kawase_iterations": 2, "saturation": 1.35}
    if bent:          # all of it goes through the desktop's own glass (src/wayfire/glass.cpp), which knows where a pane ends and is sharp at every scale
        s["ashref-glass"] = {"views": own, "plain": f'{foreign} & !(app_id contains "ashrefos")', "bend": 0, "split": 0, "light": 0, "rim": 1.0, "edge": looks.of(g("appearance.template")).glass_edge, "degrade": 3, "offset": 4.2, "iterations": 2, "saturation": 1.35} | looks.of(g("appearance.template")).optics
    if elastic:
        s["wobbly"] = {"friction": 3.6, "spring_k": 9.5, "grid_resolution": 8}
    outputs, fast = g("display.outputs"), (g("display.fast") if g("display.fastest") else {}) | (g("display.calm") if g("display.calm_on_battery") else {})
    suits = g("display.size")
    for name in dict.fromkeys((*outputs, *fast, *suits)):
        o = outputs.get(name, {})
        if isinstance(o, dict) and not o.get("mode") and name in fast:
            o = {**o, "mode": fast[name]}
        if not re.fullmatch(r"[A-Za-z0-9-]{1,40}", name) or not isinstance(o, dict):
            continue
        section = {}
        if o.get("enabled") is False:
            section["mode"] = "off"
        elif MODE.fullmatch(str(o.get("mode", ""))):
            section["mode"] = o["mode"]
        if isinstance(o, dict) and "scale" not in o and suits.get(name, 1.0) != 1.0:
            o = {**o, "scale": suits[name]}
        if isinstance(o.get("scale"), (int, float)) and 0.5 <= o["scale"] <= 4:
            section["scale"] = o["scale"]
        if name in through:                       # on the way back to 100 %, see write()
            section["scale"] = 0.99
        if o.get("transform") in TRANSFORMS:
            section["transform"] = o["transform"]
        if re.fullmatch(r"-?\d{1,5},\s?-?\d{1,5}", str(o.get("position", ""))):
            section["position"] = o["position"]
        if section:
            s[f"output:{name}"] = section
    body = "\n".join(f"[{k}]\n" + "".join(f"{a} = {b}\n" for a, b in v.items()) for k, v in s.items())
    return "# Generated by Ashref OS from your settings. Put manual additions in wayfire-extra.ini.\n" + body + (f"\n{extra}\n" if extra else "")


def write(settings, software: bool = False, testing: bool = False, through: tuple = ()) -> Path:
    """`through`: displays that come back to 100 % from something larger. GTK 4.18 divides the size of such a display by the scale it had before,
    so every running program would take a 1280 x 800 display for 640 x 400. When it passes through 0.99 for a moment, GTK counts right."""
    target, extra = paths.CONFIG / "wayfire.ini", paths.CONFIG / "wayfire-extra.ini"
    text = render(settings, software, extra.read_text() if extra.exists() else "", testing, through)
    if not target.exists() or target.read_text() != text:
        paths.ensure(target.parent)
        target.write_text(text)  # written in place, because Wayfire watches this file rather than its folder
    return target
