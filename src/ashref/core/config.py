"""User settings: a flat, typed, validated key/value store in ~/.config/ashref/settings.json.

* Every key is declared in SCHEMA. Unknown keys and invalid values are rejected on write and ignored on read.
* Writes are atomic. The previous good file is kept as settings.json.bak and used if the main file is damaged.
* Processes share the file. `watch()` delivers changes made by other processes on the GLib main loop.
"""
from __future__ import annotations

import copy
import fcntl
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import looks, paths, termstyle

log = logging.getLogger("ashref.config")


@dataclass(frozen=True)
class Opt:
    default: Any
    choices: tuple | None = None
    lo: float | None = None
    hi: float | None = None

    def check(self, value: Any) -> Any:
        kind = type(self.default)
        if kind is float and type(value) is int:
            value = float(value)
        if type(value) is not kind:
            raise ValueError(f"expected {kind.__name__}, got {type(value).__name__}")
        if self.choices is not None and value not in self.choices:
            raise ValueError(f"{value!r} is not one of {self.choices}")
        if self.lo is not None and value < self.lo or self.hi is not None and value > self.hi:
            raise ValueError(f"{value!r} is outside {self.lo}..{self.hi}")
        return value


ACCENTS = {  # every accent is a pair: surfaces that glow blend from the first colour into the second
    "lagoon": "#3b858c", "violet": "#7c3aed", "cobalt": "#3b82f6", "orchid": "#a855f7", "rose": "#f0447a", "copper": "#f0762f",
    "verdigris": "#12b5a2", "moss": "#5fae3a", "slate": "#64748b",
    # the colours that belong to the templates
    "azure": "#7ba5dc", "lilac": "#b3a4f0", "sage": "#547459", "flame": "#f4764a", "sky": "#5cc6fa", "electric": "#1d6ad0", "mauve": "#935c8c",
    "graphite": "#3f4042", "denim": "#5a78a8", "amber": "#f0a024", "ultramarine": "#2f35f0", "periwinkle": "#2b4fb8", "crystal": "#2b7cf2",
}
ACCENT_PAIRS = {"lagoon": "#4a7fb0", "violet": "#9d5cf8", "cobalt": "#8b5cf6", "orchid": "#ec4899", "rose": "#fb923c", "copper": "#f0447a",
                "verdigris": "#3b82f6", "moss": "#12b5a2", "slate": "#94a3b8",
                "azure": "#9cc3ee", "lilac": "#a6dccb", "sage": "#4c6d7a", "flame": "#f6a35c", "sky": "#8fb4f8", "electric": "#5a5fd8", "mauve": "#6f5f9c",
                "graphite": "#5c5e61", "denim": "#6c88b6", "amber": "#f6bd5a", "ultramarine": "#5a3cf0", "periwinkle": "#4a6fd6", "crystal": "#5a78ee"}

SCHEMA: dict[str, Opt] = {
    "appearance.template": Opt(looks.DEFAULT, tuple(looks.LOOKS)),        # a whole design; it decides the start values of looks.KEYS
    "appearance.kept": Opt({}),                                      # what the person had changed in the templates that are not in use
    "appearance.scheme": Opt("light", ("dark", "light")),
    "appearance.accent": Opt("lagoon", tuple(ACCENTS)),
    "appearance.icons": Opt("ashref", ("ashref", "theme")),          # the applications: as Ashref OS draws them, or as the template does
    "appearance.icons_own": Opt({}),                                 # icon name -> what the person chose for it, see ashref.core.iconset
    "appearance.wallpaper": Opt(""),
    "appearance.effects": Opt("auto", ("auto", "full", "reduced", "off")),
    "appearance.text_scale": Opt(1.0, lo=0.75, hi=2.0),
    "appearance.typeface": Opt("ashref", ("ashref", "inter", "roboto", "manrope", "open-sans")),      # see ashref.core.fonts
    "appearance.font_size": Opt(11, lo=8, hi=18),
    "appearance.font_weight": Opt("medium", ("regular", "medium", "semibold")),
    "appearance.font_sharp": Opt("auto", ("auto", "sharp", "smooth")),
    "appearance.high_contrast": Opt(False),
    "appearance.cursor_size": Opt(24, lo=16, hi=96),
    "appearance.elastic": Opt(False),
    "appearance.cube": Opt(True),
    # movement; what each one does is explained on the Animations page of Settings
    "motion.on": Opt(True),
    "motion.speed": Opt(1.0, lo=0.3, hi=3.0),                         # how long a movement takes: 2.0 is twice as long
    "motion.windows": Opt("zoom", ("zoom", "fade", "fire", "none")),
    "motion.minimize": Opt("icon", ("icon", "place", "none")),       # into its icon on the taskbar, or on the spot
    "motion.minimize_length": Opt(650, lo=200, hi=2000),              # milliseconds at normal speed
    "motion.snap": Opt(True),
    "motion.workspaces": Opt(True),
    "motion.overview": Opt(True),
    "motion.switcher": Opt(True),
    "motion.bar_hide": Opt(True),
    "motion.bar_icons": Opt(True),
    "motion.panels": Opt(True),
    "motion.notifications": Opt(True),
    "motion.desktop": Opt(True),
    "motion.wallpaper": Opt(True),
    "motion.hover": Opt(True),
    "motion.pages": Opt(True),
    "motion.scroll": Opt(True),
    "panel.pinned": Opt(["org.ashrefos.Hub.desktop", "org.ashrefos.Files.desktop", "brave-browser.desktop", "org.ashrefos.Workspace.desktop", "org.ashrefos.Store.desktop",
                         "org.ashrefos.Terminal.desktop", "org.ashrefos.Media.desktop", "org.ashrefos.Settings.desktop"]),
    # the arrangement of the desktop: "studio" is a bar along the top, a dock and the side panel; "taskbar" is one bar with everything
    "bar.layout": Opt("studio", ("studio", "taskbar")),
    "side.show": Opt("auto", ("auto", "wide", "rail", "never")),     # auto: wide where the display has the room, else a rail of icons
    "side.side": Opt("left", ("left", "right")),
    # the taskbar, and in the studio arrangement the dock
    "bar.position": Opt("bottom", ("bottom", "top", "left", "right")),
    "bar.style": Opt("full", ("full", "floating", "islands")),
    "bar.size": Opt(52, lo=38, hi=80),
    "bar.align": Opt("center", ("center", "start")),
    "bar.labels": Opt("active", ("active", "always", "never")),
    "bar.autohide": Opt(False),
    "bar.displays": Opt("all", ("all", "main")),
    "bar.tips": Opt(False),                  # the name of an entry in a bubble while the pointer rests on it
    # the upper bar of the studio arrangement
    "top.show": Opt("always", ("always", "auto", "never")),
    "top.style": Opt("strip", ("strip", "pieces", "bare")),          # one pane, a pane for every part, or no pane at all
    "top.plain": Opt([]),                    # parts without a background in the "pieces" style: brand spaces search status clock
    "top.size": Opt(46, lo=38, hi=64),
    "top.brand": Opt("both", ("both", "logo", "name", "none")),
    "top.search": Opt("field", ("field", "icon")),
    "top.search_at": Opt("center", ("start", "center", "end")),
    "top.bell": Opt(True),
    "top.clock": Opt(True),
    "bar.search": Opt(True),
    "bar.apps": Opt(True),                   # the nine dots beside the A: a page with all applications
    "bar.spaces": Opt(True),
    "bar.assistant": Opt(True),
    "bar.weather": Opt(True),                # shown once a town was chosen
    "weather.place": Opt({}),                # {"name", "region", "lat", "lon"}: the town that is shown
    "weather.places": Opt([]),
    "weather.unit": Opt("celsius", ("celsius", "fahrenheit")),
    "record.sound": Opt("computer", ("none", "computer", "microphone", "both")),
    "record.rate": Opt(60, (30, 60, 120)),
    "record.quality": Opt("good", ("small", "good", "best")),
    "record.wait": Opt(True),
    "vault.stay": Opt(True),                 # the vault asks once after signing in; else every time
    "bar.date": Opt(True),
    "panel.clock_24h": Opt(True),
    "desktop.icons": Opt(True),
    "desktop.icon_size": Opt("medium", ("small", "medium", "large")),
    "desktop.places": Opt({}),               # icon -> [column, row], once the person has moved one (core/places.py)
    "desktop.trash": Opt(True),
    "desktop.new_apps": Opt(True),           # what the Store installs gets its icon on the desktop
    "side.places": Opt([]),                  # the entries of the side panel, once the person has changed them (shell/side.py)
    "top.apps": Opt([]),                     # applications that were dropped on the bar along the top
    "desktop.widgets": Opt(["clock", "weather", "performance", "storage", "calendar"]),
    "workspaces.count": Opt(4, lo=1, hi=9),
    "input.kb_layout": Opt("us"),
    "input.kb_variant": Opt(""),
    "input.kb_options": Opt("grp:alt_shift_toggle"),
    "input.repeat_rate": Opt(30, lo=1, hi=100),
    "input.repeat_delay": Opt(400, lo=100, hi=2000),
    "input.numlock": Opt(True),
    "input.pointer_speed": Opt(0.0, lo=-1.0, hi=1.0),
    "input.pointer_accel": Opt("adaptive", ("adaptive", "flat")),
    "input.scroll_speed": Opt(1.0, lo=0.2, hi=4.0),
    "input.mouse_natural_scroll": Opt(False),
    "input.middle_emulation": Opt(False),
    "input.touchpad_speed": Opt(0.0, lo=-1.0, hi=1.0),
    "input.touchpad_scroll_speed": Opt(1.0, lo=0.2, hi=4.0),
    "input.natural_scroll": Opt(False),
    "input.touchpad_while_typing": Opt(False),
    "input.tap_to_click": Opt(True),
    "input.left_handed": Opt(False),
    "input.gestures": Opt(True),             # three fingers on a touchpad: workspaces; on a touchscreen also all windows
    "display.outputs": Opt({}),
    "display.size": Opt({}),                 # the scale that suits each display (core/sizes.py), used where none was chosen; written by the shell
    "display.primary": Opt(""),              # connector of the main display; "" is the first one
    "display.dim": Opt({}),                  # software dimming per connector, for screens without a brightness control
    "display.fastest": Opt(True),            # every display at the highest rate it offers, unless a mode was chosen for it
    "display.fast": Opt({}),                 # the modes found for that, per connector; written by the shell
    "display.calm_on_battery": Opt(True),    # a laptop's own screen at about 60 Hz while nothing charges it
    "display.calm": Opt({}),                 # the modes for that; written by the shell, empty with the charger
    "display.refused": Opt([]),              # "connector mode" that did not work, or that the user went back from
    "display.offered": Opt([]),              # displays with a chosen mode whose higher rate has been pointed out
    "display.night_light": Opt(False),
    "display.night_temperature": Opt(4000, lo=2500, hi=6000),
    "terminal.theme": Opt("system", ("system", *termstyle.THEMES)),    # see ashref.core.termstyle; the own colours go over it, "" is the theme's
    "terminal.text": Opt(""),
    "terminal.background": Opt(""),
    "terminal.cursor_colour": Opt(""),
    "terminal.palette": Opt({}),                                     # number of the colour, 0 to 15 -> #rrggbb
    "terminal.opacity": Opt(100, lo=30, hi=100),
    "terminal.font": Opt(termstyle.FONT),
    "terminal.font_size": Opt(11, lo=6, hi=36),
    "terminal.line_height": Opt(1.0, lo=1.0, hi=2.0),
    "terminal.letter_space": Opt(1.0, lo=1.0, hi=2.0),
    "terminal.bold_bright": Opt(False),
    "terminal.cursor": Opt("block", ("block", "line", "under")),
    "terminal.blink": Opt(False),
    "terminal.padding": Opt(8, lo=0, hi=40),
    "terminal.columns": Opt(100, lo=40, hi=240),
    "terminal.rows": Opt(28, lo=10, hi=80),
    "terminal.tabs": Opt(False),
    "terminal.scrollbar": Opt(True),
    "terminal.lines": Opt(10000, termstyle.LINES),                     # 0 keeps everything
    "terminal.scroll_output": Opt(False),
    "terminal.scroll_key": Opt(True),
    "terminal.copy_select": Opt(False),
    "terminal.bell": Opt(False),
    "terminal.ask_close": Opt(True),
    "power.lock_after": Opt(0, lo=0, hi=18000),
    "power.lock_on_sleep": Opt(False),       # ask for the password when the computer wakes up
    "power.screen_off_after": Opt(900, lo=0, hi=18000),
    "power.suspend_after": Opt(0, lo=0, hi=18000),
    "power.off_after": Opt(0, lo=0, hi=43200),            # shut down after that long without a key press; 0 is never
    "power.saver_at": Opt(20, lo=0, hi=50),  # percent of the battery at which the power saver takes over; 0 is never
    "phone.on": Opt(True),                   # counts once the phone link is installed
    "drives.plugged": Opt("open", ("open", "tell", "nothing")),       # a USB drive was plugged in
    "notifications.dnd": Opt(False),
    "notifications.known": Opt({}),          # applications that have sent something: key -> name
    "notifications.rules": Opt({}),          # key -> "quiet" or "off" (core/focus.py)
    "focus.mode": Opt("dnd", ("dnd", "work", "study", "play")),
    "focus.modes": Opt({}),                  # mode -> {"allow": [keys], "pause": [desktop ids]}
    "focus.until": Opt(0.0),                 # when it ends; 0 is when somebody ends it
    "focus.length": Opt(60, lo=0, hi=1440),  # minutes, as last chosen
    "focus.schedule": Opt([]),               # [{"mode", "from", "to", "days", "on"}]
    "focus.fullscreen": Opt(True),           # nothing pops up over a window that fills the screen
    "focus.summary": Opt(True),
    "clipboard.enabled": Opt(True),
    "clipboard.pictures": Opt(True),
    "clipboard.paste": Opt(True),            # paste what was chosen at once, not only copy it
    "clipboard.told": Opt(False),
    "clipboard.limit": Opt(50, lo=5, hi=500),
    "privacy.apps": Opt({}),                 # desktop id -> what is switched off for it (core/guard.py)
    "share.encrypt": Opt(True),              # Quick Share encrypts in the page itself, with the key in its address
    "privacy.sign": Opt(True),               # a sign in the bar while the camera or a microphone is in use
    "privacy.muted": Opt([]),                # microphones that were muted because they are switched off for everybody
    "privacy.diary": Opt(True),              # who used them, for two weeks
    "snapshots.told": Opt(0.0),              # the last way back that was reported
    "search.index": Opt(True),
    "search.index_content": Opt(True),
    "ai.provider": Opt("local-commands", ("builtin", "local-commands", "anthropic", "ollama")),
    "ai.local_model": Opt("small", ("small", "large")),
    "ai.lookup": Opt(False),               # asked for when the model is fetched
    "ai.model": Opt("claude-opus-5-6"),
    "ai.ollama_url": Opt("http://127.0.0.1:11434"),
    "ai.ollama_model": Opt(""),
    "ai.remember": Opt(True),
    "ai.web_search": Opt(False),
    "a11y.screen_reader": Opt(False),
    "a11y.on_screen_keyboard": Opt(False),
    "plugins.enabled": Opt([]),
    "backup.target": Opt(""),
    "backup.keep": Opt(10, lo=1, hi=365),
    "usage.count": Opt(True),                # hours of use per day, for the System Hub (core/usage.py)
    "session.welcomed": Opt(False),
    "session.driver_offered": Opt(False),
    "updates.announced": Opt(""),            # the version of Ashref OS this user has been told about
}


def _icon_size(value: Any) -> Any:
    """Until 3.1 the size was a number of pixels."""
    return ("small" if value < 44 else "medium" if value <= 62 else "large") if type(value) is int else value


def _minimize(value: Any) -> Any:
    """Until 4.3 this was a switch."""
    return {True: "icon", False: "none"}.get(value, value) if isinstance(value, bool) else value


FORMER = {"desktop.icon_size": _icon_size, "motion.minimize": _minimize}   # settings whose values were written differently in earlier versions


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else paths.CONFIG / "settings.json"
        self._values: dict[str, Any] = {}
        self._listeners: list[Callable[[str, Any], None]] = []
        self._monitor = None
        self.recovered = False
        self._values = self._load()

    # -- reading
    def _parse(self, path: Path) -> dict[str, Any]:
        raw = json.loads(path.read_text("utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("top level is not an object")
        if raw.get("appearance.template", looks.DEFAULT) not in looks.LOOKS:      # a template that no longer exists: start afresh with the usual one
            raw = {k: v for k, v in raw.items() if k != "appearance.template" and k not in looks.KEYS}
        out = {}
        for key, value in raw.items():
            if key not in SCHEMA:
                continue
            try:
                out[key] = SCHEMA[key].check(FORMER[key](value) if key in FORMER else value)
            except ValueError as e:
                log.warning("ignoring setting %s: %s", key, e)
        return out

    def _load(self) -> dict[str, Any]:
        backup = self.path.with_suffix(".json.bak")
        for candidate in (self.path, backup):
            try:
                values = self._parse(candidate)
                self.recovered = candidate is backup
                if self.recovered:
                    log.warning("settings file was damaged; restored the backup")
                return values
            except FileNotFoundError:
                if candidate is self.path and not backup.exists():
                    return {}
            except (ValueError, OSError) as e:
                log.error("cannot read %s: %s", candidate, e)
        return {}

    def get(self, key: str) -> Any:
        return copy.deepcopy(self._values[key] if key in self._values else self.default(key))

    def default(self, key: str) -> Any:
        """What a setting is while nobody has chosen: the template has a say in how things look and where they are."""
        return self._default(self._values, key)

    @staticmethod
    def _default(values: dict[str, Any], key: str) -> Any:
        return looks.of(values.get("appearance.template", "")).defaults.get(key, SCHEMA[key].default)

    # -- writing
    def set(self, key: str, value: Any) -> None:
        self.update({key: value})

    def update(self, changes: dict[str, Any]) -> None:
        checked = {k: SCHEMA[k].check(v) for k, v in changes.items()}
        self._write(lambda values: values.update(copy.deepcopy(checked)))

    def reset(self, *keys: str) -> None:
        """Back to what they are while nobody has chosen."""
        self._write(lambda values: [values.pop(k, None) for k in keys])

    def choose(self, template: str) -> None:
        """Change the whole design. What the person changed in the one before is put away and comes back with it."""
        SCHEMA["appearance.template"].check(template)

        def change(values):
            old = values.get("appearance.template", SCHEMA["appearance.template"].default)
            if old == template:
                return
            kept = values.get("appearance.kept", {})
            kept[old] = {k: values.pop(k) for k in looks.KEYS if k in values}
            mine = kept.pop(template, {})
            for key, value in mine.items() if isinstance(mine, dict) else ():
                try:
                    if key in looks.KEYS:
                        values[key] = SCHEMA[key].check(value)
                except ValueError as e:
                    log.warning("ignoring what was kept of %s for %s: %s", key, template, e)
            values["appearance.template"] = template
            values["appearance.kept"] = {k: v for k, v in kept.items() if v}
        self._write(change)

    def _write(self, change: Callable[[dict[str, Any]], Any]) -> None:
        paths.ensure(self.path.parent)
        with open(self.path.parent / ".settings.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            merged = self._load()
            change(merged)
            if self.path.exists() and not self.recovered:
                paths.atomic_write(self.path.with_suffix(".json.bak"), self.path.read_bytes())
            paths.atomic_write(self.path, json.dumps(merged, indent=2, sort_keys=True))
            self.recovered = False
        self._apply(merged)

    def _apply(self, new: dict[str, Any]) -> None:
        old, self._values = self._values, new
        keys = set(old) | set(new)
        if old.get("appearance.template") != new.get("appearance.template"):
            keys |= set(looks.KEYS)
        for key in sorted(keys):
            before = old[key] if key in old else self._default(old, key)
            after = new[key] if key in new else self._default(new, key)
            if before != after:
                for listener in list(self._listeners):
                    try:
                        listener(key, copy.deepcopy(after))
                    except Exception:
                        log.exception("settings listener failed for %s", key)

    # -- notifications
    def on_change(self, callback: Callable[[str, Any], None]) -> Callable[[], None]:
        self._listeners.append(callback)
        self.watch()
        return lambda: callback in self._listeners and self._listeners.remove(callback)

    def watch(self) -> None:
        if self._monitor is not None:
            return
        try:
            from gi.repository import Gio
        except ImportError:
            return
        paths.ensure(self.path.parent)
        self._monitor = Gio.File.new_for_path(os.fspath(self.path)).monitor_file(
            Gio.FileMonitorFlags.WATCH_MOVES, None)
        self._monitor.connect("changed", lambda *_: self.reload())

    def reload(self) -> None:
        if self.path.exists():
            self._apply(self._load())
