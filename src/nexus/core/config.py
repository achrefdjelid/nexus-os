"""User settings: a flat, typed, validated key/value store in ~/.config/nexus/settings.json.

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

from . import paths

log = logging.getLogger("nexus.config")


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
}
ACCENT_PAIRS = {"lagoon": "#4a7fb0", "violet": "#9d5cf8", "cobalt": "#8b5cf6", "orchid": "#ec4899", "rose": "#fb923c", "copper": "#f0447a",
                "verdigris": "#3b82f6", "moss": "#12b5a2", "slate": "#94a3b8"}

SCHEMA: dict[str, Opt] = {
    "appearance.scheme": Opt("light", ("dark", "light")),
    "appearance.accent": Opt("lagoon", tuple(ACCENTS)),
    "appearance.wallpaper": Opt(""),
    "appearance.effects": Opt("auto", ("auto", "full", "reduced", "off")),
    "appearance.text_scale": Opt(1.0, lo=0.75, hi=2.0),
    "appearance.font": Opt("ashref", ("ashref", "inter", "roboto", "manrope", "open-sans")),      # see nexus.core.fonts
    "appearance.font_size": Opt(11, lo=8, hi=18),
    "appearance.font_weight": Opt("medium", ("regular", "medium", "semibold")),
    "appearance.font_sharp": Opt("auto", ("auto", "sharp", "smooth")),
    "appearance.high_contrast": Opt(False),
    "appearance.cursor_size": Opt(24, lo=16, hi=96),
    "appearance.elastic": Opt(True),
    "appearance.cube": Opt(True),
    # movement; what each one does is explained on the Animations page of Settings
    "motion.on": Opt(True),
    "motion.speed": Opt(1.0, lo=0.3, hi=3.0),                         # how long a movement takes: 2.0 is twice as long
    "motion.windows": Opt("zoom", ("zoom", "fade", "fire", "none")),
    "motion.minimize": Opt(True),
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
    "panel.pinned": Opt(["org.nexusos.Hub.desktop", "org.nexusos.Files.desktop", "brave-browser.desktop", "org.nexusos.Store.desktop",
                         "org.nexusos.Terminal.desktop", "org.nexusos.Media.desktop", "org.nexusos.Settings.desktop"]),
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
    "bar.search": Opt(True),
    "bar.spaces": Opt(True),
    "bar.assistant": Opt(True),
    "bar.date": Opt(True),
    "panel.clock_24h": Opt(True),
    "desktop.icons": Opt(True),
    "desktop.icon_size": Opt(52, lo=32, hi=96),
    "desktop.trash": Opt(True),
    "desktop.widgets": Opt(["clock", "performance", "storage", "calendar"]),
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
    "display.outputs": Opt({}),
    "display.primary": Opt(""),              # connector of the main display; "" is the first one
    "display.dim": Opt({}),                  # software dimming per connector, for screens without a brightness control
    "display.hinted": Opt([]),               # displays whose higher refresh rate has been pointed out
    "display.night_light": Opt(False),
    "display.night_temperature": Opt(4000, lo=2500, hi=6000),
    "power.lock_after": Opt(600, lo=0, hi=7200),
    "power.screen_off_after": Opt(900, lo=0, hi=7200),
    "power.suspend_after": Opt(0, lo=0, hi=14400),
    "notifications.dnd": Opt(False),
    "clipboard.enabled": Opt(True),
    "clipboard.limit": Opt(50, lo=5, hi=500),
    "search.index": Opt(True),
    "search.index_content": Opt(True),
    "ai.provider": Opt("builtin", ("builtin", "local-commands", "anthropic", "ollama")),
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
    "updates.announced": Opt(""),            # the version of Ashref OS this user has been told about
}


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
        out = {}
        for key, value in raw.items():
            if key not in SCHEMA:
                continue
            try:
                out[key] = SCHEMA[key].check(value)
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
        opt = SCHEMA[key]
        return copy.deepcopy(self._values.get(key, opt.default))

    # -- writing
    def set(self, key: str, value: Any) -> None:
        self.update({key: value})

    def update(self, changes: dict[str, Any]) -> None:
        checked = {k: SCHEMA[k].check(v) for k, v in changes.items()}
        paths.ensure(self.path.parent)
        with open(self.path.parent / ".settings.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            merged = self._load() | copy.deepcopy(checked)
            if self.path.exists() and not self.recovered:
                paths.atomic_write(self.path.with_suffix(".json.bak"), self.path.read_bytes())
            paths.atomic_write(self.path, json.dumps(merged, indent=2, sort_keys=True))
            self.recovered = False
        self._apply(merged)

    def reset(self, key: str) -> None:
        self.set(key, copy.deepcopy(SCHEMA[key].default))

    def _apply(self, new: dict[str, Any]) -> None:
        old, self._values = self._values, new
        for key in sorted(set(old) | set(new)):
            before = old.get(key, SCHEMA[key].default)
            after = new.get(key, SCHEMA[key].default)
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
