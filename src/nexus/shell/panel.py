"""The bar along the top of the screen: system menu and the active application on the left, the clock in the middle,
tray, status and the assistant on the right. Applications live in the dock (see dock.py)."""
from __future__ import annotations

import time

from ..core import ui
from ..core.ui import Gio, GLib, Gtk, box, button, label
from . import glass
from .layer import attach
from .tray import Menu

SYSTEM_MENU = [[("about", "About this computer"), ("settings", "Settings"), ("store", "Software"), ("monitor", "System monitor")],
               [("shortcuts", "Keyboard shortcuts"), ("theme", "Switch between light and dark")],
               [("lock", "Lock"), ("power-menu", "Log out or shut down…")]]


class Panel(Gtk.Window):
    def __init__(self, shell, monitor):
        super().__init__(application=shell, css_classes=["nx-panel", "nx-bar"])
        self.shell, self.monitor = shell, monitor
        attach(self, "top", "top left right", "panel", monitor, exclusive=shell.bar_height, keyboard="demand")
        self.set_size_request(-1, shell.bar_height)
        self.start = Gtk.MenuButton(icon_name="nexus-mark-symbolic", tooltip_text="System", css_classes=["flat", "nx-start"], menu_model=self.system_menu())
        self.app = label(css="app-name", xalign=0)
        self.tray = box(spacing=0)
        self.update_text = label()
        self.update = Gtk.Button(child=box(Gtk.Image(icon_name="software-update-available-symbolic"), self.update_text, spacing=6),
                                 css_classes=["flat", "nx-update"], visible=False, valign=Gtk.Align.CENTER)
        self.update.connect("clicked", lambda *_: shell.do("update"))
        self.status = box(spacing=9)
        self.clock, self.date = label(css="clock"), label(css="date")
        self.badge = label(css="badge", valign=Gtk.Align.CENTER, visible=False)
        quick = Gtk.Button(child=self.status, css_classes=["flat", "nx-status"], tooltip_text="Quick settings")
        quick.connect("clicked", lambda *_: shell.toggle("quick", monitor))
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL | Gtk.EventControllerScrollFlags.DISCRETE)
        scroll.connect("scroll", lambda _c, _x, y: shell.do("volume-down" if y > 0 else "volume-up") or True)
        quick.add_controller(scroll)
        clock = Gtk.Button(child=box(self.date, self.clock, self.badge, spacing=8), css_classes=["flat", "nx-clock"], tooltip_text="Notifications and calendar")
        clock.connect("clicked", lambda *_: shell.toggle("center", monitor))
        search = button("system-search-symbolic", tip="Search (Super)", click=lambda: shell.toggle("launcher", monitor), css=("flat",))
        helper = button("nexus-spark-symbolic", tip="Assistant (Super + Space)", click=lambda: shell.toggle("assistant", monitor), css=("flat", "nx-spark"))
        bar = Gtk.CenterBox(css_classes=["bar"])
        bar.set_start_widget(box(self.start, self.app, spacing=6))
        bar.set_center_widget(clock)
        bar.set_end_widget(box(self.update, self.tray, search, helper, quick, spacing=2))
        pane = glass.Pane("strip", monitor=monitor, vexpand=True)
        pane.append(bar)
        self.set_child(pane)
        self.hooks = [(shell.windows, shell.windows.connect("changed", lambda *_: self.load_app())),
                      (shell.status, shell.status.connect("changed", lambda *_: self.load_status())),
                      (shell.tray, shell.tray.connect("changed", lambda *_: self.load_tray())),
                      (shell.notifications, shell.notifications.connect("changed", lambda *_: self.load_badge())),
                      (shell.updates, shell.updates.connect("changed", lambda *_: self.load_update()))]
        self.off = shell.settings.on_change(self.on_setting)
        self.timer = 0
        for f in (self.load_app, self.load_status, self.load_tray, self.load_badge, self.load_update, self.tick):
            f()

    def system_menu(self) -> Gio.Menu:
        menu, group, shell = Gio.Menu(), Gio.SimpleActionGroup(), self.shell
        run = {"about": lambda: shell.settings_page("about"), "settings": lambda: shell.settings_page(""),
               "store": lambda: shell.spawn(["nexus-app", "store"]), "monitor": lambda: shell.spawn(["nexus-app", "monitor"])}
        news = self.update_label()
        for part in ([[("update", news + "…")]] if news else []) + SYSTEM_MENU:
            section = Gio.Menu()
            for name, text in part:
                a = Gio.SimpleAction.new(name, None)
                a.connect("activate", lambda _a, _p, name=name: run[name]() if name in run else shell.do(name))
                group.add_action(a)
                section.append(text, f"system.{name}")
            menu.append_section(None, section)
        self.insert_action_group("system", group)
        return menu

    def update_label(self) -> str:
        """What the bar and the system menu say about a new version of NEXUS OS; "" when there is nothing to say."""
        u = self.shell.updates
        if u.now["installing"]:
            return "Installing the update"
        return "Finish the update" if u.waiting else f"Update to NEXUS OS {u.offer}" if u.offer else ""

    def load_update(self):
        text, u = self.update_label(), self.shell.updates
        if text != getattr(self, "update_shown", ""):
            self.update_shown = text
            self.start.set_menu_model(self.system_menu())
        self.update.set_visible(bool(text))
        self.update_text.set_label("Installing…" if u.now["installing"] else "Restart to finish" if u.waiting else f"Update {u.offer}")
        self.update.set_tooltip_text(text)

    def dispose_panel(self):
        for obj, h in self.hooks:
            obj.disconnect(h)
        self.off()
        if self.timer:
            GLib.source_remove(self.timer)
        self.destroy()

    def on_setting(self, key, _value):
        if key == "panel.clock_24h":
            self.tick()
        elif key.startswith(("notifications.", "display.night_light")):
            self.load_status()

    def tick(self):
        """Update once a minute, exactly when the minute changes."""
        now = time.localtime()
        fmt = "%H:%M" if self.shell.settings.get("panel.clock_24h") else "%-I:%M %p"
        self.clock.set_label(time.strftime(fmt, now))
        self.date.set_label(time.strftime("%a %-d %b", now))
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(int((60 - time.time() % 60) * 1000) + 50, self._ticked)
        return False

    def _ticked(self):
        self.timer = 0
        return self.tick()

    def load_app(self):
        """The name of the application whose window has the keyboard, as the bar's title."""
        w = self.shell.windows
        view = w.views.get(w.focused)
        info = ui.find_app(view["app-id"]) if view else None
        self.app.set_label(info.get_display_name() if info else (view["app-id"] or view["title"])[:40] if view else "Desktop")

    def load_status(self):
        ui.clear(self.status)
        s = self.shell.status
        icons = []
        if self.shell.settings.get("notifications.dnd"):
            icons.append(("notifications-disabled-symbolic", "Do not disturb"))
        if s.bluetooth_on():
            icons.append(("bluetooth-active-symbolic", "Bluetooth on"))
        net = s.network()
        icons.append((net["icon"], f"Network: {net['label']}"))
        icons.append((s.volume_icon(), f"Volume {s.audio['volume']}%" if s.audio else "No sound device"))
        for name, tip in icons:
            self.status.append(Gtk.Image(icon_name=name, tooltip_text=tip))
        if s.battery:
            self.status.append(box(Gtk.Image(icon_name=s.battery["icon"]), label(f"{s.battery['percent']}%", "small"), spacing=4))

    def load_tray(self):
        ui.clear(self.tray)
        for item in self.shell.tray.items.values():
            if item.props.get("Status") == "Passive":
                continue
            b = Gtk.Button(child=item.image(), css_classes=["flat", "nx-tray"], tooltip_text=item.title)
            b.connect("clicked", lambda b, item=item: Menu(item, b) if item.props.get("ItemIsMenu") else item.send("Activate"))
            g = Gtk.GestureClick(button=3)
            g.connect("released", lambda _g, _n, _x, _y, item=item, b=b: Menu(item, b) if item.props.get("Menu") else item.send("ContextMenu"))
            b.add_controller(g)
            self.tray.append(b)

    def load_badge(self):
        n = len(self.shell.notifications.history)
        self.badge.set_visible(n > 0)
        self.badge.set_label(str(min(n, 99)))
