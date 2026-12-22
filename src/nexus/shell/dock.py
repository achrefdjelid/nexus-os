"""The dock: a floating glass shelf with the launcher, pinned and running applications and the workspaces.

Icons grow under the pointer. Each icon is rasterised once at its largest size and scaled while drawing, so the
motion costs no icon rendering."""
from __future__ import annotations

import math

import cairo

from ..core import ui
from ..core.ui import Gdk, Gio, GLib, Gtk, box
from . import glass
from .layer import attach


def hint(owner: Gtk.Widget, text: str) -> Gtk.Popover:
    """The name of a dock entry, shown above it while the pointer is on it. (A tooltip would cover the grown icons.)"""
    tip = Gtk.Popover(position=Gtk.PositionType.TOP, autohide=False, has_arrow=False, can_focus=False, css_classes=["dock-tip"],
                      child=Gtk.Label(label=text))
    tip.set_offset(0, -4)
    tip.set_parent(owner)
    hover = Gtk.EventControllerMotion()
    hover.connect("enter", lambda *_: tip.popup())
    hover.connect("leave", lambda *_: tip.popdown())
    owner.add_controller(hover)
    owner.connect("clicked", lambda *_: tip.popdown())
    return tip


class DockItem(Gtk.Button):
    def __init__(self, dock, app_id: str, info, views: list[dict]):
        super().__init__(css_classes=["dock-item"], has_frame=False, valign=Gtk.Align.END)
        self.dock, self.app_id, self.info, self.views, self.size = dock, app_id, info, views, float(dock.base)
        self.image = Gtk.Image(pixel_size=dock.base, valign=Gtk.Align.END)
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        self.image.set_from_paintable(theme.lookup_by_gicon(ui.icon_for(app_id), dock.peak, max(1, dock.monitor.get_scale_factor()), Gtk.TextDirection.NONE, 0))
        self.marks = box(halign=Gtk.Align.CENTER, spacing=3, css=("marks",))
        self.set_child(box(self.image, self.marks, vertical=True, spacing=3))
        self.tip = hint(self, "")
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
        if not views:
            self.marks.append(Gtk.Box(css_classes=["mark", "none"]))
        (self.add_css_class if active else self.remove_css_class)("active")
        name = self.label_text()
        self.tip.get_child().set_label(name)
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"{name}, {len(views)} windows" if len(views) > 1 else name])

    def on_click(self, *_):
        self.dock.shell.windows.click(self.views) if self.views else self.new_window()

    def new_window(self):
        if self.info:
            self.add_css_class("bounce")
            GLib.timeout_add(900, lambda: self.remove_css_class("bounce") or False)
            self.dock.shell.launch(self.info)

    def menu(self):
        shell, m, group = self.dock.shell, Gio.Menu(), Gio.SimpleActionGroup()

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
                add(s, "unpin", "Remove from the dock", lambda: shell.settings.set("panel.pinned", [p for p in pinned if p != ident]))
            else:
                add(s, "pin", "Keep in the dock", lambda: shell.settings.set("panel.pinned", [*pinned, ident]))
        if self.views:
            add(s, "close", "Close" if len(self.views) == 1 else f"Close {len(self.views)} windows",
                lambda: [shell.windows.close(v["id"]) for v in self.views])
        m.append_section(None, s)
        pop = Gtk.PopoverMenu.new_from_model(m)
        pop.insert_action_group("task", group)
        pop.set_parent(self)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()


class Dock(Gtk.Window):
    base, peak, reach = 44, 70, 2.4   # icon size at rest and under the pointer; how many icons the swell spans to each side
    rest = 78                         # room kept free for the dock at the bottom of the screen
    height = 118                      # the surface is taller than the shelf: icons rise above it

    def __init__(self, shell, monitor):
        super().__init__(application=shell, css_classes=["nx-panel", "nx-dock"])
        self.shell, self.monitor = shell, monitor
        self.items: dict[str, DockItem] = {}
        attach(self, "top", "bottom left right", "dock", monitor, exclusive=self.rest, keyboard="demand")
        self.set_size_request(-1, self.height)
        self.start = Gtk.Button(css_classes=["dock-item", "dock-start"], has_frame=False, valign=Gtk.Align.END)
        self.start.update_property([Gtk.AccessibleProperty.LABEL], ["Applications"])
        hint(self.start, "Applications")
        self.start.image = Gtk.Image(pixel_size=self.base, valign=Gtk.Align.END)
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        self.start.image.set_from_paintable(theme.lookup_icon("org.nexusos.Launcher", None, self.peak, max(1, monitor.get_scale_factor()), Gtk.TextDirection.NONE, 0))
        self.start.size = float(self.base)
        self.start.set_child(box(self.start.image, box(Gtk.Box(css_classes=["mark", "none"]), halign=Gtk.Align.CENTER, css=("marks",)), vertical=True, spacing=3))
        self.start.connect("clicked", lambda *_: shell.toggle("launcher", monitor))
        self.tasks = box(spacing=6, valign=Gtk.Align.END)
        self.spaces = box(spacing=2, css=("spaces",), valign=Gtk.Align.END)
        self.split = Gtk.Box(css_classes=["dock-split"], valign=Gtk.Align.END)
        self.row = box(self.start, Gtk.Box(css_classes=["dock-split"], valign=Gtk.Align.END), self.tasks, self.split, self.spaces,
                       spacing=6, css=("dock-row",), valign=Gtk.Align.END, halign=Gtk.Align.CENTER)
        self.shelf = glass.Pane("shelf", monitor=monitor, origin=self.origin, valign=Gtk.Align.END)
        self.shelf.set_size_request(-1, self.base + 22)
        self.stack = Gtk.Overlay(child=self.shelf, halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=8)
        self.stack.add_overlay(self.row)
        self.stack.set_measure_overlay(self.row, True)
        self.stack.set_clip_overlay(self.row, False)
        self.set_child(self.stack)
        self.pointer: float | None = None
        self.tick, self.last, self.region = 0, 0.0, None
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda _c, x, _y: self.aim(x))
        motion.connect("motion", lambda _c, x, _y: self.aim(x))
        motion.connect("leave", lambda _c: self.aim(None))
        self.stack.add_controller(motion)
        self.hooks = [(shell.windows, shell.windows.connect("changed", lambda *_: self.load_tasks())),
                      (shell.windows, shell.windows.connect("workspace", lambda *_: self.load_spaces()))]
        self.off = shell.settings.on_change(self.on_setting)
        self.connect("realize", lambda *_: GLib.idle_add(self.shape))
        self.load_tasks()
        self.load_spaces()
        self.shaper = GLib.timeout_add(400, lambda: self.shape() or True)   # cheap, and keeps the click area right after any layout change

    def origin(self) -> tuple[int, int]:
        """Where this surface's corner is on the screen: it is anchored to the bottom edge."""
        return 0, self.monitor.get_geometry().height - self.get_height()

    def dispose_dock(self):
        for obj, h in self.hooks:
            obj.disconnect(h)
        self.off()
        GLib.source_remove(self.shaper)
        self.destroy()

    def on_setting(self, key, _value):
        if key == "panel.pinned":
            self.load_tasks()
        elif key == "workspaces.count":
            GLib.timeout_add(400, lambda: self.shell.windows.reload() or self.load_spaces() or False)

    # -- the surface spans the screen's width, but only the dock itself takes clicks
    def shape(self) -> bool:
        surface = self.get_surface()
        ok, b = self.stack.compute_bounds(self)
        if surface is None or not ok or b.get_width() < 2:
            return False
        rect = (math.floor(b.get_x()), math.floor(b.get_y()), math.ceil(b.get_width()), math.ceil(b.get_height()) + 8)
        if rect != self.region:
            self.region = rect
            surface.set_input_region(cairo.Region(cairo.RectangleInt(*rect)))
        return False

    # -- magnification
    def swelling(self) -> list:
        return [self.start, *[self.items[k] for k in self.order]]

    def aim(self, x: float | None):
        self.pointer = x
        if glass.state.depth and glass.state.motion and self.shell.settings.get("dock.magnify") and not self.tick:
            self.last = 0.0
            self.tick = self.add_tick_callback(self.step)

    def step(self, _w, clock) -> bool:
        now = clock.get_frame_time() / 1e6
        k = 1 - math.exp(-(min(0.05, now - self.last) if self.last else 0.016) * 16)
        self.last = now
        items, pitch, moving = self.swelling(), self.base + 14, False
        ok, bounds = self.row.compute_bounds(self.stack)
        middle = bounds.get_x() + bounds.get_width() / 2 if ok else 0
        # Distances are taken from where each icon rests, not from where it is now, or the swell would chase itself.
        rests = [(i - (len(items) - 1) / 2) * pitch for i in range(len(items))]
        for item, rest in zip(items, rests):
            goal = float(self.base)
            if self.pointer is not None:
                d = abs(self.pointer - middle - rest) / (self.reach * pitch)
                goal += (self.peak - self.base) * (math.cos(min(d, 1.0) * math.pi / 2) ** 2)
            item.size += (goal - item.size) * k
            if abs(goal - item.size) > 0.2:
                moving = True
            else:
                item.size = goal
            if item.image.get_pixel_size() != round(item.size):
                item.image.set_pixel_size(round(item.size))
        self.shape()
        if not moving and self.pointer is None:
            self.tick = 0
            return False
        return True

    # -- content
    def load_tasks(self):
        groups = self.shell.windows.by_app()
        order: list[tuple[str, object, list]] = []
        for ident in self.shell.settings.get("panel.pinned"):
            if info := ui.find_app(ident):
                key = next((g for g in groups if (i := ui.find_app(g)) and i.get_id() == info.get_id()), None)
                order.append((key or ident.removesuffix(".desktop"), info, groups.pop(key, []) if key else []))
        order += [(g, ui.find_app(g), v) for g, v in groups.items()]
        wanted = [o[0] for o in order]
        for key in [k for k in self.items if k not in wanted]:
            self.tasks.remove(self.items.pop(key))
        previous = None
        for key, info, views in order:
            if key in self.items:
                self.items[key].update(views)
            else:
                self.items[key] = DockItem(self, key, info, views)
                self.tasks.append(self.items[key])
            self.tasks.reorder_child_after(self.items[key], previous)
            previous = self.items[key]
        self.order = wanted
        GLib.idle_add(self.shape)

    def load_spaces(self):
        ui.clear(self.spaces)
        here = self.shell.windows.workspace(self.monitor.get_connector())
        self.split.set_visible(bool(here and here[2] >= 2))
        if not here or here[2] < 2:
            return
        output, current, count = here
        for i in range(count):
            b = Gtk.Button(css_classes=["space"] + (["on"] if i == current else []), tooltip_text=f"Workspace {i + 1}",
                           valign=Gtk.Align.CENTER)
            b.update_property([Gtk.AccessibleProperty.LABEL], [f"Workspace {i + 1}"])
            b.connect("clicked", lambda _b, i=i: self.shell.windows.switch(i, output))
            self.spaces.append(b)
        GLib.idle_add(self.shape)
