"""The applications menu: search, pinned applications, categories, recent files and the account."""
from __future__ import annotations

import os
from pathlib import Path

from ..core import account, search, ui
from ..core.index import Index
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, Pango, box, button, label
from .layer import Overlay

GROUPS = [  # id, title, icon, the freedesktop categories it takes
    ("home", "Home", "user-home-symbolic", None),
    ("all", "All apps", "view-app-grid-symbolic", None),
    ("internet", "Internet", "network-workgroup-symbolic", {"Network", "WebBrowser", "Email", "InstantMessaging", "Chat"}),
    ("work", "Work", "x-office-document-symbolic", {"Office", "Calendar", "TextEditor", "WordProcessor", "Education", "Science"}),
    ("create", "Create", "applications-graphics-symbolic", {"Graphics", "Photography", "Development", "IDE", "3DGraphics"}),
    ("media", "Media", "applications-multimedia-symbolic", {"AudioVideo", "Audio", "Video", "Player", "Recorder"}),
    ("games", "Games", "applications-games-symbolic", {"Game"}),
    ("system", "System", "emblem-system-symbolic", {"System", "Settings", "Utility", "Security", "PackageManager"}),
]


def recent_files(limit: int = 6) -> list[Path]:
    """The files changed most recently in the usual folders."""
    kinds = (GLib.UserDirectory.DIRECTORY_DOCUMENTS, GLib.UserDirectory.DIRECTORY_DOWNLOAD, GLib.UserDirectory.DIRECTORY_PICTURES, GLib.UserDirectory.DIRECTORY_DESKTOP,
             GLib.UserDirectory.DIRECTORY_VIDEOS, GLib.UserDirectory.DIRECTORY_MUSIC)
    found = []
    for kind in kinds:
        top = GLib.get_user_special_dir(kind)
        if not top or Path(top) == Path.home():
            continue
        folders = [top]
        try:
            folders += [e.path for e in os.scandir(top) if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")][:40]
        except OSError:
            continue
        for folder in folders:
            try:
                found += [(e.stat().st_mtime, e.path) for e in os.scandir(folder) if e.is_file(follow_symlinks=False) and not e.name.startswith(".") and not e.name.endswith(".desktop")]
            except OSError:
                continue
    return [Path(p) for _t, p in sorted(found, reverse=True)[:limit]]


class Launcher(Overlay):
    kind = "launcher"
    columns = 5

    def __init__(self, shell):
        super().__init__(shell)
        self.index: Index | None = None
        self.results: list[search.Result] = []
        self.group = "home"
        self.entry = Gtk.Entry(placeholder_text="Search apps, files, settings, or type a calculation", css_classes=["nx-search"],
                               primary_icon_name="system-search-symbolic", hexpand=True)
        self.entry.connect("changed", lambda *_: self.update())
        self.entry.connect("activate", lambda *_: self.run_selected())
        # The rail: who is signed in, the groups, and leaving
        self.who = Gtk.Button(css_classes=["hub-account"], has_frame=False, tooltip_text="Your account")
        self.who.connect("clicked", lambda *_: self.settings_page("account"))
        self.rail = Gtk.ListBox(css_classes=["hub-rail"], selection_mode=Gtk.SelectionMode.BROWSE, vexpand=True)
        self.rail.connect("row-selected", lambda _l, r: r and self.choose(r.group))
        power = box(*[button(icon, tip=tip, click=lambda a=a: self.go(a), css=("flat", "circular")) for icon, tip, a in (
            ("emblem-system-symbolic", "Settings", "settings"), ("system-lock-screen-symbolic", "Lock", "lock"), ("system-shutdown-symbolic", "Power", "power-menu"))],
            spacing=4, halign=Gtk.Align.CENTER, css=("hub-power",))
        rail = box(self.who, self.rail, power, vertical=True, spacing=8, css=("hub-side",))
        rail.set_size_request(196, -1)
        # The pages
        self.pinned, self.grid = self.flow(), self.flow()
        self.files = Gtk.FlowBox(max_children_per_line=2, min_children_per_line=2, homogeneous=True, selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True,
                                 row_spacing=4, column_spacing=6, css_classes=["hub-files"])
        self.files.connect("child-activated", lambda _g, c: self.open_path(c.path))
        self.files_title = label("Recent files", "hub-title")
        home = box(label("Pinned", "hub-title"), self.pinned, self.files_title, self.files, vertical=True, spacing=6)
        self.title = label("", "hub-title")
        self.list = Gtk.ListBox(css_classes=["nx-results"], activate_on_single_click=True)
        self.list.connect("row-activated", lambda _l, r: self.run(r.result))
        self.empty = Adw.StatusPage(icon_name="system-search-symbolic", title="No results", css_classes=["compact"])
        self.empty.set_child(button(label="Look in the Store", css=("suggested-action",), click=self.to_store))
        self.empty.get_child().set_halign(Gtk.Align.CENTER)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=130, vexpand=True)
        for name, child in (("home", home), ("apps", box(self.title, self.grid, vertical=True, spacing=6)), ("results", self.list)):
            self.stack.add_named(Gtk.ScrolledWindow(child=child, hscrollbar_policy=Gtk.PolicyType.NEVER), name)
        self.stack.add_named(self.empty, "empty")
        page = box(self.entry, self.stack, vertical=True, spacing=10, css=("hub-page",), hexpand=True)
        self.card.append(box(rail, page, vexpand=True))
        self.card.set_size_request(780, 580)
        Gio.AppInfoMonitor.get().connect("changed", lambda *_: (ui.refresh_apps(), self.fill()))
        shell.settings.on_change(lambda key, _v: key == "panel.pinned" and self.fill_pinned())
        self.fill()

    def flow(self) -> Gtk.FlowBox:
        f = Gtk.FlowBox(max_children_per_line=self.columns, min_children_per_line=self.columns, homogeneous=True, valign=Gtk.Align.START,
                        selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True, row_spacing=2, column_spacing=2)
        f.connect("child-activated", lambda _g, c: self.launch(c.info))
        return f

    # -- content
    def apps(self) -> list:
        return sorted((a for a in Gio.AppInfo.get_all() if a.should_show()), key=lambda a: a.get_display_name().casefold())

    @staticmethod
    def group_of(info) -> str:
        have = set((info.get_categories() or "").split(";")) if hasattr(info, "get_categories") else set()
        return next((ident for ident, _t, _i, wants in GROUPS if wants and wants & have), "system")

    def fill(self):
        self.known = self.apps()
        used = {self.group_of(a) for a in self.known}
        self.rail.remove_all()
        for ident, title, icon, wants in GROUPS:
            if wants is None or ident in used:            # no empty groups
                row = Gtk.ListBoxRow(child=box(Gtk.Image(icon_name=icon), label(title), spacing=12))
                row.group = ident
                self.rail.append(row)
        self.fill_pinned()
        self.show_group("all")

    def fill_pinned(self):
        self.pinned.remove_all()
        for ident in self.shell.settings.get("panel.pinned"):
            if info := ui.find_app(ident):
                self.pinned.append(self.tile(info))
        chosen = {c.info.get_id() for c in self.children(self.pinned)}
        for info in self.known:                           # the system's own applications fill the page up to three rows
            if len(chosen) >= self.columns * 3:
                break
            if info.get_id() not in chosen and (info.get_id() or "").startswith("org.nexusos."):
                chosen.add(info.get_id())
                self.pinned.append(self.tile(info))

    @staticmethod
    def children(flow):
        c = flow.get_first_child()
        while c:
            yield c
            c = c.get_next_sibling()

    def tile(self, a) -> Gtk.FlowBoxChild:
        face = box(Gtk.Image(gicon=a.get_icon() or Gio.ThemedIcon.new("application-x-executable"), pixel_size=56),
                   label(a.get_display_name(), xalign=0.5, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END,
                         justify=Gtk.Justification.CENTER, max_width_chars=11), vertical=True, spacing=6, css=("tile",))
        child = Gtk.FlowBoxChild(child=face, tooltip_text=a.get_description())
        child.info = a
        g = Gtk.GestureClick(button=3)
        g.connect("released", lambda _g, _n, _x, _y: self.tile_menu(a, child))
        child.add_controller(g)
        return child

    def tile_menu(self, app, parent):
        from .taskbar import popup_menu
        s, ident = self.shell.settings, app.get_id()
        pinned = s.get("panel.pinned")
        parts = [[("Open", lambda: self.launch(app))],
                 [("Remove from the taskbar", lambda: s.set("panel.pinned", [p for p in pinned if p != ident])) if ident in pinned
                  else ("Keep in the taskbar", lambda: s.set("panel.pinned", [*pinned, ident])),
                  ("Add to the desktop", lambda: self.to_desktop(app))]]
        popup_menu(parent, parts, Gtk.PositionType.BOTTOM)

    def to_desktop(self, app):
        import shutil
        folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or Path.home() / "Desktop")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / Path(app.get_filename()).name
            shutil.copyfile(app.get_filename(), target)
            target.chmod(0o755)                           # a launcher is started from the desktop only when it is marked so
        except (OSError, TypeError) as e:
            self.shell.notifications.post("Couldn't add it to the desktop", str(e), "dialog-error-symbolic")

    def choose(self, group: str):
        self.group = group
        if self.entry.get_text():
            self.entry.set_text("")
        else:
            self.update()

    def show_group(self, group: str):
        self.title.set_label(next(t for i, t, _ic, _w in GROUPS if i == group))
        self.grid.remove_all()
        for a in self.known:
            if group in ("all", self.group_of(a)):
                self.grid.append(self.tile(a))

    def load_files(self):
        def show(files):
            self.files.remove_all()
            self.files_title.set_visible(bool(files))
            for p in files:
                icon = Gio.content_type_get_icon(Gio.content_type_guess(p.name, None)[0])
                text = box(label(p.name, "rt", ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=26),
                           label(str(p.parent).replace(str(Path.home()) + "/", ""), ("dim", "small"), ellipsize=Pango.EllipsizeMode.END, max_width_chars=26), vertical=True, valign=Gtk.Align.CENTER)
                child = Gtk.FlowBoxChild(child=box(Gtk.Image(gicon=icon, pixel_size=30), text, spacing=10))
                child.path = p
                self.files.append(child)
        ui.run_async(recent_files, show)

    def refresh(self):
        self.place("start" if self.shell.settings.get("bar.position") in ("bottom", "top") else "center")
        self.who.set_child(box(account.avatar(38), box(label(account.name(), "rt", ellipsize=Pango.EllipsizeMode.END, max_width_chars=13),
                                                       label("Local account", ("dim", "small")), vertical=True, valign=Gtk.Align.CENTER), spacing=10))
        self.entry.set_text("")
        self.rail.select_row(self.rail.get_row_at_index(0))
        self.load_files()
        self.update()
        self.entry.grab_focus()

    # -- search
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
            if self.group != "home":
                self.show_group(self.group)
            self.stack.set_visible_child_name("home" if self.group == "home" else "apps")
            return
        self.results = search.find(text, self.known, self.find_files, self.plugin_results)
        self.list.remove_all()
        for r in self.results:
            icon = r.icon
            if r.kind == "file":
                kind = "inode/directory" if r.target.is_dir() else Gio.content_type_guess(r.target.name, None)[0]
                icon = Gio.content_type_get_icon(kind)
            image = Gtk.Image(icon_name=icon, pixel_size=22) if isinstance(icon, str) else Gtk.Image(gicon=icon, pixel_size=32)
            image.set_size_request(36, 36)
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

    def to_store(self):
        words = self.entry.get_text().strip()
        self.close_panel()
        self.shell.spawn(["nexus-app", "store", f"--search={words[:80]}"])

    def open_path(self, path: Path):
        self.close_panel()
        self.shell.open_uri(path.as_uri())

    def settings_page(self, page: str):
        self.close_panel()
        self.shell.settings_page(page)

    def go(self, action: str):
        self.close_panel()
        self.shell.settings_page("") if action == "settings" else self.shell.do(action)
