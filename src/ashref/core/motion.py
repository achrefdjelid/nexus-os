"""How the desktop moves. Every kind of movement is a setting of its own (motion.* in config.py), and one speed goes for all.

Movements are measured in time, never in frames: they take equally long on a 60 Hz and on a 240 Hz display.
"""
from __future__ import annotations

import time

PANEL, PANEL_OUT = 300, 200           # menus and the Control Center move as applications do: see "zoom" in wfconfig.py
SPEEDS = (("slow", 1.7), ("normal", 1.0), ("fast", 0.6))     # how long a movement takes compared with normal


def on(settings, kind: str) -> bool:
    """Whether a kind of movement is wanted: 'windows', 'minimize', 'panels'…"""
    return settings.get("motion.on") and settings.get(f"motion.{kind}") not in (False, "none")


def ms(settings, base: float) -> int:
    return max(1, round(base * settings.get("motion.speed")))


def ease_out(t: float) -> float:
    """Quick to answer, gentle to arrive."""
    return 1 - (1 - t) ** 4


def circle(t: float) -> float:
    """The compositor's curve for windows."""
    return (2 * t - t * t) ** 0.5


def leave(t: float) -> float:
    """For what goes away: it sets off gently. The compositor's curve begins with a leap, which looks well on something that appears; something
    large that is already there seems to break off with it."""
    return t * t * (3 - 2 * t)


def ease_in_out(t: float) -> float:
    return 4 * t ** 3 if t < 0.5 else 1 - (2 - 2 * t) ** 3 / 2


def css(settings) -> str:
    """The rules that go with the settings; loaded after the style sheets."""
    if not settings.get("motion.on"):
        return "* { transition: none; animation: none; }\n"
    t = lambda base: f"{ms(settings, base)}ms"  # noqa: E731
    arrive = "cubic-bezier(0.16, 1, 0.3, 1)"
    out = []
    if on(settings, "notifications"):
        out.append(f".popup {{ transition: opacity {t(200)} ease-out, transform {t(300)} {arrive}; }}")
        out.append(f".popup.leaving {{ transition: opacity {t(190)} ease-in, transform {t(210)} ease-in; }}")
    if on(settings, "panels"):
        out.append(f".nx-shaded {{ transition: background-color {t(240)} ease-out; }}")
    if on(settings, "bar_icons"):
        out.append(f".task.fresh {{ animation: nx-arrive {t(320)} cubic-bezier(0.2, 1.4, 0.4, 1); }}")
        out.append(f".task.leaving {{ opacity: 0; transform: scale(0.4); transition: opacity {t(160)} ease-in, transform {t(180)} ease-in; }}")
    if on(settings, "desktop"):
        out.append(f".nx-icon.fresh, .nx-widget.fresh {{ animation: nx-arrive {t(420)} {arrive}; }}")
    if not on(settings, "hover"):
        out.append("button, row, flowboxchild, gridview > child, .store-card, .task-face, .tile image, .chip { transition: none; }")
    out.append("@keyframes nx-arrive { from { opacity: 0; transform: scale(0.55); } }")
    return "\n".join(out) + "\n"


def pace(clock, last: float) -> float:
    """The time of this frame in seconds, for something that moves; `last` is that of the frame before. A frame that shows nothing new does not
    wait for the display, so GTK begins the next one at once and keeps a processor busy: such a one waits here until 3.5 milliseconds are over."""
    now = clock.get_frame_time() / 1e6
    if 0 < (left := last + 0.0035 - now) <= 0.0035:
        time.sleep(left)
    return now


class Glide:
    """Moves one number to a target and hands every step to `apply`. A new target takes over smoothly from where it is."""
    LONGEST = 0.034                  # seconds a single frame counts for: after one that came late the movement goes on where it was, and does not jump

    def __init__(self, widget, apply, at: float = 0.0):
        self.widget, self.apply, self.at, self.goal = widget, apply, at, at
        self.tick = 0
        self.begun = self.gone = self.last = 0.0
        self.length, self.ease = 1.0, ease_out

    def to(self, goal: float, length_ms: float, ease=ease_out) -> None:
        self.stop()
        self.goal, self.ease = goal, ease
        if length_ms <= 1 or not self.widget.get_mapped() or goal == self.at:
            self.at = goal
            self.apply(goal)
            return
        self.begun, self.gone, self.last, self.length = self.at, 0.0, 0.0, length_ms / 1000
        self.tick = self.widget.add_tick_callback(self._step)

    def stop(self) -> None:
        if self.tick:
            self.widget.remove_tick_callback(self.tick)
            self.tick = 0

    def _step(self, _w, clock) -> bool:
        now = pace(clock, self.last)
        self.gone += min(self.LONGEST, now - (self.last or now))
        self.last = now
        t = min(1.0, self.gone / self.length)
        self.at = self.goal if t >= 1 else self.begun + (self.goal - self.begun) * self.ease(t)
        if t >= 1:
            self.tick = 0
        self.apply(self.at)
        return t < 1
