"""Launcher and global search."""
from __future__ import annotations

import os
import pwd
from pathlib import Path

from ..core import search, ui
from ..core.index import Index
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, Pango, box, button, label
from .layer import Overlay


class Launcher(Overlay):
    kind = "launcher"

    def __init__(self, shell):
        super().__init__(shell)
        self.index: Index | None = None
        self.results: list[search.Result] = []
        self.entry = Gtk.Entry(placeholder_text="Search apps, files, settings, or type a calculation", css_classes=["nx-search"],
                               primary_icon_name="system-search-symbolic", hexpand=True)
        self.entry.connect("changed", lambda *_: self.update())
        self.entry.connect("activate", lambda *_: self.run_selected())
        self.grid = Gtk.FlowBox(max_children_per_line=5, min_children_per_line=5, homogeneous=True, valign=Gtk.Align.START,
                                selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True, row_spacing=2, column_spacing=2)
        self.grid.connect("child-activated", lambda _g, c: self.launch(c.info))
        self.list = Gtk.ListBox(css_classes=["nx-results"], activate_on_single_click=True)
        self.list.connect("row-activated", lambda _l, r: self.run(r.result))
        self.empty = Adw.StatusPage(icon_name="system-search-symbolic", title="No results", css_classes=["compact"])
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=90, vexpand=True)
        self.stack.add_named(Gtk.ScrolledWindow(child=self.grid, hscrollbar_policy=Gtk.PolicyType.NEVER), "apps")
        self.stack.add_named(Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER), "results")
        self.stack.add_named(self.empty, "empty")
        user = pwd.getpwuid(os.getuid())
        name = user.pw_gecos.split(",")[0] or user.pw_name
        account = Gtk.Button(child=box(Adw.Avatar(size=28, text=name, show_initials=True), label(name), spacing=10), css_classes=["flat"],
                             tooltip_text="Your account")
        account.connect("clicked", lambda *_: self.settings_page("users"))
        foot = box(account, Gtk.Box(hexpand=True),
                   button("folder-symbolic", tip="Home folder", click=lambda: self.open_path(Path.home()), css=("flat",)),
                   button("user-available-symbolic", tip="Assistant", click=lambda: self.go("assistant"), css=("flat",)),
                   button("emblem-system-symbolic", tip="Settings", click=lambda: self.settings_page(""), css=("flat",)),
                   button("system-shutdown-symbolic", tip="Power", click=lambda: self.go("power-menu"), css=("flat",)),
                   spacing=4, css=("nx-foot",))
        self.card.append(box(self.entry, css=("nx-searchbar",)))
        self.card.append(self.stack)
        self.card.append(foot)
        self.card.set_size_request(640, 580)
        Gio.AppInfoMonitor.get().connect("changed", lambda *_: (ui.refresh_apps(), self.fill()))
        self.fill()

    def apps(self) -> list:
        return sorted((a for a in Gio.AppInfo.get_all() if a.should_show()), key=lambda a: a.get_display_name().casefold())

    def fill(self):
        self.grid.remove_all()
        for a in self.apps():
            tile = box(Gtk.Image(gicon=a.get_icon() or Gio.ThemedIcon.new("application-x-executable"), pixel_size=44),
                       label(a.get_display_name(), xalign=0.5, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END,
                             justify=Gtk.Justification.CENTER, max_width_chars=11), vertical=True, spacing=7, css=("tile",))
            child = Gtk.FlowBoxChild(child=tile, tooltip_text=a.get_description())
            child.info = a
            g = Gtk.GestureClick(button=3)
            g.connect("released", lambda _g, _n, _x, _y, a=a, c=child: self.tile_menu(a, c))
            child.add_controller(g)
            self.grid.append(child)

    def tile_menu(self, app, parent):
        pinned, ident = self.shell.settings.get("panel.pinned"), app.get_id()
        on = ident in pinned
        b = button(label="Unpin from panel" if on else "Pin to panel", css=("flat",))
        pop = Gtk.Popover(child=b)
        b.connect("clicked", lambda *_: (self.shell.settings.set(
            "panel.pinned", [p for p in pinned if p != ident] if on else [*pinned, ident]), pop.popdown()))
        pop.set_parent(parent)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()

    def refresh(self):
        self.place("start", "end" if self.shell.settings.get("panel.position") == "bottom" else "start")
        self.entry.set_text("")
        self.update()
        self.entry.grab_focus()

    def find_files(self, text: str) -> list[str]:
        if not self.shell.settings.get("search.index"):
            return []
        try:
            self.index = self.index or Index()
            return self.index.search(text, 6)
        except Exception as e:
            self.shell.log.warning("file search: %s", e)
            self.index = None
            return []

    def plugin_results(self, text: str) -> list[dict]:
        return [r for _p, rs in self.shell.plugins.call("search", text) if isinstance(rs, list) for r in rs[:4]]

    def update(self):
        text = self.entry.get_text()
        if not text.strip():
            self.results = []
            self.stack.set_visible_child_name("apps")
            return
        self.results = search.find(text, self.apps(), self.find_files, self.plugin_results)
        self.list.remove_all()
        for r in self.results:
            icon = r.icon
            if r.kind == "file":
                kind = "inode/directory" if r.target.is_dir() else Gio.content_type_guess(r.target.name, None)[0]
                icon = Gio.content_type_get_icon(kind)
            image = Gtk.Image(icon_name=icon, pixel_size=22) if isinstance(icon, str) else Gtk.Image(gicon=icon, pixel_size=28)
            image.set_size_request(32, 32)
            text_box = box(label(r.title, "rt", ellipsize=Pango.EllipsizeMode.END),
                           label(r.subtitle, ("dim", "small"), ellipsize=Pango.EllipsizeMode.MIDDLE), vertical=True, valign=Gtk.Align.CENTER, hexpand=True)
            tag = {"app": "App", "file": "File", "calc": "Copy", "setting": "Setting", "action": "Action", "plugin": "Plugin"}[r.kind]
            row = Gtk.ListBoxRow(child=box(image, text_box, label(tag, ("dim", "small")), spacing=12))
            row.result = r
            self.list.append(row)
        if self.results:
            self.list.select_row(self.list.get_row_at_index(0))
        else:
            self.empty.set_description(f"Nothing matches “{GLib.markup_escape_text(text.strip())}”.")
        self.stack.set_visible_child_name("results" if self.results else "empty")

    def on_key(self, c, key, code, state):
        if key == Gdk.KEY_Escape and self.entry.get_text():
            self.entry.set_text("")
            return True
        if self.results and key in (Gdk.KEY_Down, Gdk.KEY_Up):
            row = self.list.get_selected_row()
            i = (row.get_index() if row else -1) + (1 if key == Gdk.KEY_Down else -1)
            row = self.list.get_row_at_index(max(0, min(i, len(self.results) - 1)))
            self.list.select_row(row)
            row.grab_focus()
            self.entry.grab_focus_without_selecting()
            return True
        return super().on_key(c, key, code, state)

    def run_selected(self):
        row = self.list.get_selected_row()
        if self.results and row:
            self.run(row.result)

    def run(self, r: search.Result):
        if r.kind == "app":
            self.launch(r.target)
        elif r.kind == "file":
            self.open_path(r.target)
        elif r.kind == "calc":
            self.shell.copy(r.target)
            self.close_panel()
        elif r.kind == "setting":
            self.settings_page(r.target)
        elif r.kind == "action":
            self.go(r.target)
        elif r.kind == "plugin":
            self.close_panel()
            self.shell.spawn(r.target)

    def launch(self, info):
        self.close_panel()
        self.shell.launch(info)

    def open_path(self, path: Path):
        self.close_panel()
        self.shell.open_uri(path.as_uri())

    def settings_page(self, page: str):
        self.close_panel()
        self.shell.spawn(["nexus-app", "settings", *([f"--page={page}"] if page else [])])

    def go(self, action: str):
        self.close_panel()
        self.shell.do(action)
