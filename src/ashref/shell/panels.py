"""Smaller overlays: power menu, on-screen display, shortcuts."""
from __future__ import annotations

from ..core import system, ui
from ..core.ui import GLib, Gtk, box, label
from . import glass
from .layer import EDGES, Layer, Overlay, attach

SHORTCUTS = [("Super", "Applications menu"), ("Super + Shift + A", "All applications on one page"), ("Super + A", "Control Center"), ("Super + N", "Notifications and calendar"),
             ("Super + V", "Everything you copied, to paste again"), ("Super + Space", "Assistant"), ("Super + Return", "Terminal"),
             ("Super + E", "Files"), ("Super + L", "Lock the screen"), ("Super + Tab", "Show all windows"),
             ("Super + W", "Show all workspaces"), ("Super + D", "Show the desktop"), ("Alt + Tab", "Switch windows"),
             ("Super + 1 … 9", "Go to a workspace"), ("Super + Shift + 1 … 9", "Move the window to a workspace"),
             ("Super + P", "Display settings"), ("Super + O", "Go to the next display"), ("Super + Shift + O", "Move the window to the next display"),
             ("Ctrl + Super + ← →", "Turn to the next workspace"), ("Ctrl + Alt + drag", "Spin the workspaces"), ("Super + Arrow keys", "Snap, maximise or restore the window"), ("Super + H", "Minimise the window"),
             ("Super + Q", "Close the window"), ("Super + Scroll", "Magnify the screen"), ("Super + Plus or Minus", "Everything larger or smaller"), ("Super + 0", "The size that suits the display"), ("Print", "Screenshot of everything"),
             ("Shift + Print", "Screenshot of an area"), ("Super + Shift + S", "Screenshot app"), ("Super + Shift + R", "Record the screen, and end it"), ("Ctrl + Alt + Delete", "Power menu"), ("Super + /", "This list")]


class PowerMenu(Overlay):
    """Lock, log out, suspend, restart, shut down. While a new version waits to be installed, Restart and Shut down first ask whether to install it on the way."""
    kind = "power"
    dim = True

    def __init__(self, shell):
        super().__init__(shell)
        self.title = label("", "power-title", xalign=0.5, visible=False)
        self.row = box(spacing=10, css=("pad",), halign=Gtk.Align.CENTER)
        self.card.append(self.title)
        self.card.append(self.row)
        self.can = {m: system.can(m) for m in ("Suspend", "Reboot", "PowerOff")}
        self.asking, self.first = "", None

    def ask(self, what: str = "restart"):
        """Open with the question at once: what the notification and the Settings lead to after an update."""
        self.asking = what
        self.shell.toggle("power-menu") if not self.is_open() else self.refresh()

    def choices(self) -> list[tuple]:
        new = self.shell.updates.offer if not self.shell.updates.now["live"] else ""
        restart, off = ("system-reboot-symbolic", "Restart", lambda: self.power("Reboot"), "Reboot"), ("system-shutdown-symbolic", "Shut down", lambda: self.power("PowerOff"), "PowerOff")
        if self.asking:
            more = [("software-update-available-symbolic", "Update and restart", lambda: self.shell.updates.install_then("Reboot"), "Reboot"),
                    ("software-update-available-symbolic", "Update and shut down", lambda: self.shell.updates.install_then("PowerOff"), "PowerOff")] if new else []
            return [restart, off, *more]
        if new:
            restart, off = (restart[0], "Restart…", None, "Reboot"), (off[0], "Shut down…", None, "PowerOff")
        return [("system-lock-screen-symbolic", "Lock", lambda: self.shell.do("lock"), ""), ("system-log-out-symbolic", "Log out", self.shell.logout, ""),
                ("weather-clear-night-symbolic", "Suspend", lambda: self.power("Suspend"), "Suspend"), restart, off]

    def power(self, method):
        ui.run_async(lambda: system.login1(method), failed=lambda e: self.shell.notifications.post("That didn't work", str(e), "dialog-error-symbolic", 2))

    def refresh(self):
        self.place("middle")
        ui.clear(self.row)
        updates, self.first = self.shell.updates, None
        self.title.set_visible(bool(self.asking))
        self.title.set_label(f"Ashref OS {updates.now['installed']} starts with the next restart" if updates.waiting else f"Ashref OS {updates.offer} is ready to be installed" if updates.offer else "Restart or shut down")
        for icon, text, run, check in self.choices():
            if check and not self.can[check]:
                continue
            b = Gtk.Button(child=box(Gtk.Image(icon_name=icon, pixel_size=28), label(text, xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=12), vertical=True, spacing=10), css_classes=["nx-power-btn"])
            b.connect("clicked", lambda _b, run=run: (self.close_panel(), run()) if run else self.ask())
            self.row.append(b)
            self.first = self.first or b
        self.first.grab_focus()

    def close_panel(self):
        super().close_panel()
        self.asking = ""


class Shortcuts(Overlay):
    kind = "shortcuts"
    dim = True

    def __init__(self, shell):
        super().__init__(shell)
        grid = Gtk.Grid(column_spacing=28, row_spacing=9)
        half = (len(SHORTCUTS) + 1) // 2
        for i, (keys, text) in enumerate(SHORTCUTS):
            col = i // half * 2
            grid.attach(label(keys, "key"), col, i % half, 1, 1)
            grid.attach(label(text), col + 1, i % half, 1, 1)
        self.card.append(box(label("Keyboard shortcuts", "h1"), grid, vertical=True, spacing=18, css=("pad", "roomy")))

    def refresh(self):
        self.place("middle")


class Osd(Gtk.Window):
    """Brief volume and brightness indicator."""
    def __init__(self, shell):
        super().__init__(application=shell, css_classes=["nx-popups"], focusable=False)
        self.shell = shell
        attach(self, "overlay", "bottom", "osd")
        self.icon, self.bar = Gtk.Image(pixel_size=20), Gtk.ProgressBar(valign=Gtk.Align.CENTER, hexpand=True)
        self.text = label(css="tnum", width_chars=5, xalign=1)
        self.bar.set_size_request(180, -1)
        card = self.card = glass.Pane("nx-card", "shown", "nx-osd", margin_start=30, margin_end=30, margin_top=20, margin_bottom=30, vertical=False, origin=self.origin)
        card.append(box(self.icon, self.bar, self.text, spacing=14, css=("osd-row",)))
        self.set_child(card)
        self.timer = self.above = 0

    def origin(self):
        m = self.card.monitor
        geo = m.get_geometry() if m else None
        return ((geo.width - self.get_width()) // 2, geo.height - self.above - self.get_height()) if geo else (0, 0)

    def flash(self, icon: str, value: int | None, text: str | None = None):
        self.icon.set_from_icon_name(icon)
        self.bar.set_visible(value is not None)
        self.bar.set_fraction(min(1, (value or 0) / 100))
        self.text.set_label(text or f"{value}%")
        if not self.get_visible():
            self.card.monitor = self.shell.focused_monitor()
            self.above = self.shell.insets(self.card.monitor)["bottom"] + 24
            if self.card.monitor is not None:
                Layer.set_monitor(self, self.card.monitor)
            Layer.set_margin(self, EDGES["bottom"], self.above)
        self.set_visible(True)
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(1400, self._hide)

    def _hide(self):
        self.timer = 0
        self.set_visible(False)
        return False
