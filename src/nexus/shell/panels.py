"""Smaller overlays: power menu, clipboard history, on-screen display, shortcuts."""
from __future__ import annotations

from ..core import system, ui
from ..core.clipboard import History
from ..core.ui import Gdk, GLib, Gtk, Pango, box, button, label
from . import glass
from .layer import EDGES, Layer, Overlay, attach

SHORTCUTS = [("Super", "Applications menu"), ("Super + A", "Control Center"), ("Super + N", "Notifications and calendar"),
             ("Super + V", "Clipboard history"), ("Super + Space", "Assistant"), ("Super + Return", "Terminal"),
             ("Super + E", "Files"), ("Super + L", "Lock the screen"), ("Super + Tab", "Show all windows"),
             ("Super + W", "Show all workspaces"), ("Super + D", "Show the desktop"), ("Alt + Tab", "Switch windows"),
             ("Super + 1 … 9", "Go to a workspace"), ("Super + Shift + 1 … 9", "Move the window to a workspace"),
             ("Super + O", "Go to the next display"), ("Super + Shift + O", "Move the window to the next display"),
             ("Ctrl + Super + ← →", "Turn to the next workspace"), ("Ctrl + Alt + drag", "Spin the workspaces"), ("Super + Arrow keys", "Snap, maximise or restore the window"), ("Super + H", "Minimise the window"),
             ("Super + Q", "Close the window"), ("Super + Scroll", "Magnify the screen"), ("Print", "Screenshot of everything"),
             ("Shift + Print", "Screenshot of an area"), ("Super + Shift + S", "Screenshot app"), ("Ctrl + Alt + Delete", "Power menu"), ("Super + /", "This list")]


class PowerMenu(Overlay):
    kind = "power"
    dim = True

    def __init__(self, shell):
        super().__init__(shell)
        self.row = box(spacing=10, css=("pad",))
        self.card.append(self.row)
        self.items = [("lock", "system-lock-screen-symbolic", "Lock", lambda: shell.do("lock"), None),
                      ("logout", "system-log-out-symbolic", "Log out", shell.logout, None),
                      ("suspend", "weather-clear-night-symbolic", "Suspend", lambda: self.power("Suspend"), "Suspend"),
                      ("restart", "system-reboot-symbolic", "Restart", lambda: self.power("Reboot"), "Reboot"),
                      ("off", "system-shutdown-symbolic", "Shut down", lambda: self.power("PowerOff"), "PowerOff")]
        self.first = None
        for _k, icon, text, run, check in self.items:
            if check and not system.can(check):
                continue
            b = Gtk.Button(child=box(Gtk.Image(icon_name=icon, pixel_size=28), label(text, xalign=0.5), vertical=True, spacing=10), css_classes=["nx-power-btn"])
            b.connect("clicked", lambda _b, run=run: (self.close_panel(), run()))
            self.row.append(b)
            self.first = self.first or b

    def power(self, method):
        ui.run_async(lambda: system.login1(method), failed=lambda e: self.shell.notifications.post("That didn't work", str(e), "dialog-error-symbolic", 2))

    def refresh(self):
        self.place("middle")
        self.first.grab_focus()


class Clipboard(Overlay):
    kind = "clipboard"

    def __init__(self, shell):
        super().__init__(shell)
        self.history = History(limit=shell.settings.get("clipboard.limit"))
        self.entry = Gtk.Entry(placeholder_text="Search copied text", css_classes=["nx-search"], primary_icon_name="edit-paste-symbolic", hexpand=True)
        self.entry.connect("changed", lambda *_: self.load())
        self.entry.connect("activate", lambda *_: (r := self.list.get_selected_row()) and self.pick(r))
        self.list = Gtk.ListBox(css_classes=["nx-results"], activate_on_single_click=True)
        self.list.connect("row-activated", lambda _l, r: self.pick(r))
        self.list.set_placeholder(label("Text you copy appears here until you log out.", "dim", xalign=0.5, margin_top=40, margin_bottom=40))
        self.card.append(box(self.entry, css=("nx-searchbar",)))
        self.card.append(Gtk.ScrolledWindow(child=self.list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.card.append(box(label("Kept in memory only", ("dim", "small"), hexpand=True),
                             button(label="Clear", tip="Remove everything that isn't pinned", click=lambda: (self.history.clear(), self.load()), css=("flat", "small")), css=("nx-foot",)))
        self.card.set_size_request(460, 480)

    def refresh(self):
        self.place("middle")
        self.entry.set_text("")
        self.load()
        self.entry.grab_focus()

    def load(self):
        self.list.remove_all()
        for item in self.history.search(self.entry.get_text())[:100]:
            text = " ".join(item["text"].split())
            pin = button("view-pin-symbolic", tip="Unpin" if item["pinned"] else "Pin", click=lambda t=item["text"]: (self.history.toggle_pin(t), self.load()),
                         css=("flat", "circular") + (("pinned",) if item["pinned"] else ()))
            drop = button("window-close-symbolic", tip="Remove", click=lambda t=item["text"]: (self.history.remove(t), self.load()), css=("flat", "circular"))
            row = Gtk.ListBoxRow(child=box(label(text[:300], lines=2, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, ellipsize=Pango.EllipsizeMode.END, hexpand=True), pin, drop, spacing=4))
            row.text = item["text"]
            self.list.append(row)
        if first := self.list.get_row_at_index(0):
            self.list.select_row(first)

    def pick(self, row):
        self.shell.copy(row.text)
        self.close_panel()

    def on_key(self, c, key, code, state):
        if key in (Gdk.KEY_Down, Gdk.KEY_Up) and (row := self.list.get_selected_row()):
            if nxt := self.list.get_row_at_index(row.get_index() + (1 if key == Gdk.KEY_Down else -1)):
                self.list.select_row(nxt)
            return True
        return super().on_key(c, key, code, state)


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
