"""Example Ashref OS plugin: a desktop widget.

`widget()` is called by the shell each time the desktop widgets are (re)built and must return a new Gtk.Widget.
The plugin runs inside the shell process, so keep work in callbacks short and never block.
"""
import os
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402


def uptime_text() -> str:
    seconds = int(float(Path("/proc/uptime").read_text().split()[0]))
    days, rest = divmod(seconds, 86400)
    hours, minutes = rest // 3600, rest % 3600 // 60
    if days:
        return f"{days} d {hours} h"
    return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"


def load_text() -> str:
    one, five, _fifteen = os.getloadavg()
    cores = os.cpu_count() or 1
    return f"Load {one:.2f} ({min(999, round(100 * five / cores))} % over 5 min)"


def widget() -> Gtk.Widget:
    title = Gtk.Label(label="Running for", xalign=0, css_classes=["dim", "small"])
    value = Gtk.Label(xalign=0, css_classes=["title-3"])
    load = Gtk.Label(xalign=0, css_classes=["dim", "small"])
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    for w in (title, value, load):
        box.append(w)

    def tick() -> bool:
        if box.get_root() is None and tick.started:   # the desktop dropped this widget: stop the timer
            return False
        tick.started = True
        value.set_label(uptime_text())
        load.set_label(load_text())
        return True
    tick.started = False
    tick()
    GLib.timeout_add_seconds(30, tick)
    return box
