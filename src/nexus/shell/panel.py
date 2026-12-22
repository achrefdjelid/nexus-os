"""The panel: three floating pods. Left: launcher and workspaces. Centre: apps. Right: tray, status, clock."""
from __future__ import annotations

import time

from ..core import ui
from ..core.ui import Gdk, Gio, GLib, Gtk, box, button, label
from .layer import Layer, attach
from .tray import Menu


class AppButton(Gtk.Button):
    def __init__(self, panel, app_id: str, info, views: list[dict]):
        super().__init__(css_classes=["nx-task"], has_frame=False)
        self.panel, self.app_id, self.info, self.views = panel, app_id, info, views
        image = Gtk.Image(gicon=ui.icon_for(app_id), pixel_size=28)
        self.marks = box(halign=Gtk.Align.CENTER, valign=Gtk.Align.END, spacing=3)
        over = Gtk.Overlay(child=image)
        over.add_overlay(self.marks)
        self.set_child(over)
        self.update(views)
        self.connect("clicked", self.on_click)
        for n, fn in ((2, self.new_window), (3, self.menu)):
            g = Gtk.GestureClick(button=n)
            g.connect("released", lambda _g, _n, _x, _y, fn=fn: fn())
            self.add_controller(g)

    def label_text(self) -> str:
        return self.info.get_display_name() if self.info else (self.views[0]["title"] if self.views else self.app_id)

    def update(self, views):
        self.views = views
        ui.clear(self.marks)
        active = any(v["activated"] for v in views)
        for v in views[:4]:
            self.marks.append(Gtk.Box(css_classes=["mark"] + (["on"] if v["activated"] else [])))
        (self.add_css_class if active else self.remove_css_class)("active")
        name = self.label_text()
        tip = "\n".join([name] + [v["title"] for v in views if v["title"] and v["title"] != name])
        self.set_tooltip_text(tip)
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"{name}, {len(views)} windows" if len(views) > 1 else name])

    def on_click(self, *_):
        self.panel.shell.windows.click(self.views) if self.views else self.new_window()

    def new_window(self):
        if self.info:
            self.panel.shell.launch(self.info)

    def menu(self):
        shell, m, group = self.panel.shell, Gio.Menu(), Gio.SimpleActionGroup()

        def add(section, name, text, run):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_: run())
            group.add_action(a)
            section.append(text, f"task.{name}")
        if self.views:
            s = Gio.Menu()
            for i, v in enumerate(self.views[:10]):
                add(s, f"w{i}", v["title"][:60] or self.label_text(), lambda v=v: shell.windows.activate(v["id"]))
            m.append_section(None, s)
        s = Gio.Menu()
        if self.info:
            add(s, "new", "New window" if self.views else "Open", self.new_window)
            ident = self.info.get_id()
            pinned = shell.settings.get("panel.pinned")
            if ident in pinned:
                add(s, "unpin", "Unpin from panel", lambda: shell.settings.set("panel.pinned", [p for p in pinned if p != ident]))
            else:
                add(s, "pin", "Pin to panel", lambda: shell.settings.set("panel.pinned", [*pinned, ident]))
        if self.views:
            add(s, "close", "Close" if len(self.views) == 1 else f"Close {len(self.views)} windows",
                lambda: [shell.windows.close(v["id"]) for v in self.views])
        m.append_section(None, s)
        pop = Gtk.PopoverMenu.new_from_model(m)
        pop.insert_action_group("task", group)
        pop.set_parent(self)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()


class Panel(Gtk.Window):
    def __init__(self, shell, monitor):
        super().__init__(application=shell, css_classes=["nx-panel"])
        self.shell, self.monitor = shell, monitor
        self.buttons: dict[str, AppButton] = {}
        pos = shell.settings.get("panel.position")
        attach(self, "top", f"{pos} left right", "panel", monitor, exclusive=shell.panel_height, keyboard="demand")
        self.start = button("nexus-mark-symbolic", tip="Applications", click=lambda: shell.toggle("launcher", monitor), css=("nx-start", "flat"))
        self.start.get_child().set_pixel_size(22)
        self.spaces = box(spacing=2, css=("spaces",), valign=Gtk.Align.CENTER)
        self.tasks = box(spacing=2)
        self.tray = box(spacing=0)
        self.status = box(spacing=9)
        self.clock, self.date = label(css="clock", xalign=1), label(css="date", xalign=1)
        self.badge = label(css="badge", valign=Gtk.Align.CENTER, visible=False)
        quick = Gtk.Button(child=self.status, css_classes=["flat", "nx-status"], tooltip_text="Quick settings")
        quick.connect("clicked", lambda *_: shell.toggle("quick", monitor))
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL | Gtk.EventControllerScrollFlags.DISCRETE)
        scroll.connect("scroll", lambda _c, _x, y: shell.do("volume-down" if y > 0 else "volume-up") or True)
        quick.add_controller(scroll)
        clock = Gtk.Button(child=box(self.badge, box(self.clock, self.date, vertical=True, valign=Gtk.Align.CENTER), spacing=8),
                           css_classes=["flat", "nx-clock"], tooltip_text="Notifications and calendar")
        clock.connect("clicked", lambda *_: shell.toggle("center", monitor))
        bar = Gtk.CenterBox(css_classes=["bar"])
        bar.set_start_widget(box(self.start, self.spaces, spacing=4, css=("pod",)))
        bar.set_center_widget(box(self.tasks, css=("pod",)))
        bar.set_end_widget(box(self.tray, quick, clock, spacing=2, css=("pod",)))
        self.set_child(bar)
        self.hooks = [(shell.windows, shell.windows.connect("changed", lambda *_: self.load_tasks())),
                      (shell.windows, shell.windows.connect("workspace", lambda *_: self.load_spaces())),
                      (shell.status, shell.status.connect("changed", lambda *_: self.load_status())),
                      (shell.tray, shell.tray.connect("changed", lambda *_: self.load_tray())),
                      (shell.notifications, shell.notifications.connect("changed", lambda *_: self.load_badge()))]
        self.off = shell.settings.on_change(self.on_setting)
        self.timer = 0
        for f in (self.load_tasks, self.load_spaces, self.load_status, self.load_tray, self.load_badge, self.tick):
            f()

    def dispose_panel(self):
        for obj, h in self.hooks:
            obj.disconnect(h)
        self.off()
        if self.timer:
            GLib.source_remove(self.timer)
        self.destroy()

    def on_setting(self, key, value):
        if key == "panel.position":
            for e in (Layer.Edge.TOP, Layer.Edge.BOTTOM):
                Layer.set_anchor(self, e, (e == Layer.Edge.BOTTOM) == (value == "bottom"))
        elif key == "panel.pinned":
            self.load_tasks()
        elif key == "panel.clock_24h":
            self.tick()
        elif key == "workspaces.count":
            GLib.timeout_add(400, lambda: self.shell.windows.reload() or self.load_spaces() or False)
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

    def load_tasks(self):
        groups = self.shell.windows.by_app()
        order: list[tuple[str, object, list]] = []
        for ident in self.shell.settings.get("panel.pinned"):
            if info := ui.find_app(ident):
                key = next((g for g in groups if (i := ui.find_app(g)) and i.get_id() == info.get_id()), None)
                order.append((key or ident.removesuffix(".desktop"), info, groups.pop(key, []) if key else []))
        order += [(g, ui.find_app(g), v) for g, v in groups.items()]
        wanted = [o[0] for o in order]
        for key in [k for k in self.buttons if k not in wanted]:
            self.tasks.remove(self.buttons.pop(key))
        previous = None
        for key, info, views in order:
            if key in self.buttons:
                self.buttons[key].update(views)
            else:
                self.buttons[key] = AppButton(self, key, info, views)
                self.tasks.append(self.buttons[key])
            self.tasks.reorder_child_after(self.buttons[key], previous)
            previous = self.buttons[key]

    def load_spaces(self):
        ui.clear(self.spaces)
        here = self.shell.windows.workspace(self.monitor.get_connector())
        if not here or here[2] < 2:
            return
        output, current, count = here
        for i in range(count):
            b = Gtk.Button(css_classes=["space"] + (["on"] if i == current else []), tooltip_text=f"Workspace {i + 1}",
                           valign=Gtk.Align.CENTER)
            b.update_property([Gtk.AccessibleProperty.LABEL], [f"Workspace {i + 1}"])
            b.connect("clicked", lambda _b, i=i: self.shell.windows.switch(i, output))
            self.spaces.append(b)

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
