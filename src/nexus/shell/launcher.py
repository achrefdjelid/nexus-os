"""The applications menu: search, pinned applications, categories, recent files and the account."""
from __future__ import annotations

from pathlib import Path

from ..core import account, forms, search, theme, ui
from ..core.frame import Reel, Strip
from ..core.index import Index
from ..core.recent import recent_files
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


class Launcher(Overlay):
    kind = "launcher"
    columns = 5

    def __init__(self, shell):
        super().__init__(shell)
        self.form = forms.of(shell.settings, "menu")
        self.columns = {"panel": 5, "sheet": 7, "bubbles": 6, "blocks": 3, "column": 4, "poster": 6, "theatre": 6, "list": 2,
                        "desk": 4, "pads": 5, "rooms": 3, "stack": 1, "lens": 4}[self.form]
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
        # The pages
        self.pinned, self.grid = self.flow(), self.flow()
        two = 1 if self.form in ("column", "blocks", "stack") else 3 if self.form in ("sheet", "poster", "theatre") else 2
        self.files = Gtk.FlowBox(max_children_per_line=two, min_children_per_line=two, homogeneous=True, selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True,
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
        self.hello, self.today, self.picture = label("", "menu-hello"), label("", ("menu-today", "dim")), None
        self.card.add_css_class(f"menu-{self.form}")
        self.card.append(self.arrange(power))
        apps = Gio.AppInfoMonitor.get()
        self.hook = apps, apps.connect("changed", lambda *_: (ui.refresh_apps(), self.fill()))
        self.off = shell.settings.on_change(lambda key, _v: key == "panel.pinned" and self.fill_pinned())
        self.fill()

    def dispose_panel(self):
        self.hook[0].disconnect(self.hook[1])
        self.off()
        self.destroy()

    def groups(self, show: str, vertical: bool = False, css=(), spacing: int = 4, across: int = 0) -> Strip:
        """The groups as keys instead of a list."""
        self.rail = Strip(self.choose, show, vertical=vertical, css=css, spacing=spacing, across=across)
        return self.rail

    def arrange(self, power: Gtk.Widget) -> Gtk.Widget:
        """Put the parts where the template wants them."""
        C, E, S, form = Gtk.Align.CENTER, Gtk.Align.END, Gtk.Align.START, self.form
        greeting = lambda: box(self.hello, self.today, vertical=True, spacing=2, hexpand=True, valign=C)  # noqa: E731
        if form == "panel":
            rail = box(self.who, self.rail, power, vertical=True, spacing=8, css=("hub-side",))
            rail.set_size_request(196, -1)
            size, body = (780, 580), box(rail, box(self.entry, self.stack, vertical=True, spacing=10, css=("hub-page",), hexpand=True), vexpand=True)
        elif form == "sheet":                     # clear glass: one long field, one capsule of words, a wide field of pictures
            strip = Reel(self.groups("text", css=("capsule",)))
            strip.set_halign(C)
            foot = box(self.who, box(hexpand=True), power, css=("menu-foot",))
            size, body = (900, 620), box(self.entry, strip, self.stack, foot, vertical=True, spacing=14, css=("menu-body",))
        elif form == "bubbles":                   # aurora: round keys on top, the field at the foot
            strip = Reel(self.groups("icon", css=("orbs",), spacing=12))
            strip.set_halign(C)
            size, body = (800, 640), box(strip, self.stack, box(self.who, self.entry, power, spacing=12, css=("menu-foot",)), vertical=True, spacing=12, css=("menu-body",))
        elif form == "blocks":                    # clay: a tray of standing keys beside large blocks
            keys = box(self.groups("icon", vertical=True, css=("blocks",), spacing=10), box(vexpand=True), css=("menu-tray",), vertical=True)
            size, body = (760, 640), box(keys, box(box(self.entry, power, spacing=10), self.stack, vertical=True, spacing=12, css=("menu-body",), hexpand=True))
        elif form == "column":                    # ember: a narrow column like a hand-held remote
            strip = Reel(self.groups("text", css=("pills",), spacing=6))
            face = account.avatar(38)
            who = Gtk.Button(child=face, css_classes=["round-who"], has_frame=False, valign=C)
            who.connect("clicked", lambda *_: self.settings_page("account"))
            size, body = (440, 720), box(box(greeting(), who), self.entry, strip, self.stack, power, vertical=True, spacing=14, css=("menu-body",))
        elif form in ("poster", "theatre"):       # skyline and orbit: a picture leads
            self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, css_classes=["menu-picture"])
            ground = box()                         # the picture itself would ask for its full height
            ground.set_size_request(-1, 170 if form == "poster" else 210)
            words = box(label("Today" if form == "poster" else "Featured", "menu-chip", halign=S), self.hello, self.today, vertical=True, spacing=6, css=("menu-words",), valign=E)
            hero = Gtk.Overlay(child=ground, css_classes=["menu-hero"], overflow=Gtk.Overflow.HIDDEN)
            hero.add_overlay(self.picture)
            hero.add_overlay(words)
            if form == "poster":
                strip = Reel(self.groups("text", css=("tabs",)))
                top = box(self.entry, box(strip, halign=C, hexpand=True), self.who, spacing=12)
                self.entry.set_hexpand(False)
                self.entry.set_size_request(230, -1)
                size, body = (1040, 700), box(top, hero, box(self.stack, vexpand=True), power, vertical=True, spacing=14, css=("menu-body",))
                self.stack.set_hexpand(True)
            else:
                rail = box(Gtk.Image(icon_name=account.LOGO, pixel_size=44, margin_bottom=8), self.groups("stack", vertical=True, css=("rail",), spacing=4), box(vexpand=True), power, vertical=True, css=("nav-spine",))
                power.set_orientation(Gtk.Orientation.VERTICAL)
                self.entry.add_css_class("over")
                self.entry.set_halign(E)
                self.entry.set_valign(S)
                self.entry.set_size_request(290, -1)
                hero.add_overlay(self.entry)
                size, body = (1060, 740), box(rail, box(hero, self.stack, vertical=True, spacing=12, css=("menu-body",), hexpand=True))
        elif form == "desk":                      # atelier: a clock on the wall, the groups on a card, the applications in a tray
            from .widgets import Drawing, roman
            dial = self.dial = Drawing(self.shell, 128, 128, roman)
            dial.set_halign(C)
            self.hello.set_xalign(0.5)
            self.today.set_xalign(0.5)
            left = box(dial, box(self.hello, self.today, vertical=True), self.groups("both", vertical=True, css=("discs",), spacing=5), box(vexpand=True), power, vertical=True, spacing=10, css=("menu-wall",))
            left.set_size_request(224, -1)
            tray = box(self.stack, css=("menu-sunk",), vexpand=True, vertical=True)
            size, body = (840, 660), box(left, box(box(self.entry, self.who, spacing=12), tray, vertical=True, spacing=14, css=("menu-body",), hexpand=True))
        elif form == "pads":                      # denim: large round keys in a row, wide pills at the foot
            strip = Reel(self.groups("stack", css=("pads",), spacing=4))
            strip.set_halign(C)
            size, body = (800, 680), box(self.entry, strip, box(self.stack, css=("menu-plate",), vexpand=True, vertical=True), box(self.who, box(hexpand=True), power, css=("menu-foot",)), vertical=True, spacing=12, css=("menu-body",))
        elif form == "rooms":                     # haven: the panel of a house, rooms on top, a bar with the ways out at the foot
            sky = self.sky = Gtk.Image(pixel_size=18, css_classes=["home-sky"])
            strip = Reel(self.groups("text", css=("chips",), spacing=8))
            words = box(self.hello, box(sky, self.today, spacing=8), vertical=True, spacing=2)
            size, body = (520, 740), box(box(words, self.entry, vertical=True, spacing=14), strip, self.stack, box(self.who, box(hexpand=True), power, css=("menu-bar",)), vertical=True, spacing=14, css=("menu-body",))
        elif form == "stack":                     # monolith: slabs above each other, and the groups as tabs that stick out at the side
            face = account.avatar(46)
            who = Gtk.Button(child=box(face, self.hello, spacing=14), css_classes=["stack-who"], has_frame=False, hexpand=True, halign=S)
            who.connect("clicked", lambda *_: self.settings_page("account"))
            tabs = box(self.groups("icon", vertical=True, css=("tabs-out",), spacing=10), box(vexpand=True), vertical=True, css=("menu-behind",))
            size, body = (540, 740), box(box(box(who, power), self.entry, self.stack, vertical=True, spacing=14, css=("menu-body",), hexpand=True), tabs)
        elif form == "lens":                      # onyx: a plate of clear glass with lenses, and heavy words under it
            plate = box(self.groups("icon", css=("lenses",), spacing=14, across=2), css=("lens-plate",))
            left = box(plate, box(self.hello, self.today, vertical=True, css=("lens-words",)), box(vexpand=True), power, vertical=True, spacing=16, css=("menu-body", "lens-side"))
            left.set_size_request(226, -1)
            size, body = (860, 660), box(left, box(box(self.entry, self.who, spacing=12), self.stack, vertical=True, spacing=14, css=("menu-body",), hexpand=True))
        else:                                     # velvet: words in a list that fades, names beside small pictures
            rail = box(box(Gtk.Image(icon_name="nexus-mark-symbolic", pixel_size=20), label("Ashref OS", "brand"), spacing=9, css=("menu-brand",)),
                       self.groups("both", vertical=True, css=("fades",), spacing=2), box(vexpand=True), self.who, vertical=True, spacing=8, css=("menu-black",))
            rail.set_size_request(208, -1)
            self.entry.set_hexpand(True)
            size, body = (820, 620), box(rail, box(box(greeting(), power, spacing=8), self.entry, self.stack, vertical=True, spacing=12, css=("menu-body",), hexpand=True))
        body.set_vexpand(True)
        self.size = size
        self.card.set_size_request(*size)
        return body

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
        shown = [(ident, title, icon) for ident, title, icon, wants in GROUPS if wants is None or ident in used]            # no empty groups
        if isinstance(self.rail, Strip):
            self.rail.fill(shown)
            self.rail.choose(self.group)
        else:
            self.rail.remove_all()
            for ident, title, icon in shown:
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
            if len(chosen) >= (10 if self.columns == 1 else self.columns * 3):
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
        icon = a.get_icon() or Gio.ThemedIcon.new("application-x-executable")
        if self.form in ("blocks", "list"):               # the name stands beside the picture
            words = box(label(a.get_display_name(), "rt", ellipsize=Pango.EllipsizeMode.END, max_width_chars=14),
                        label(a.get_description() or "", ("dim", "small"), ellipsize=Pango.EllipsizeMode.END, max_width_chars=14 if self.form == "blocks" else 26), vertical=True, valign=Gtk.Align.CENTER)
            face = box(Gtk.Image(gicon=icon, pixel_size=42 if self.form == "blocks" else 36), words, spacing=10, css=("tile", "tile-row"))
        elif self.form == "stack":                        # a slab: picture, name, and a pill at the end
            name = label(a.get_display_name(), "slab-name", ellipsize=Pango.EllipsizeMode.END, hexpand=True)
            face = box(Gtk.Image(gicon=icon, pixel_size=34), name, label("Open", "slab-pill", valign=Gtk.Align.CENTER), spacing=14, css=("tile", "slab"))
        elif self.form == "rooms":                        # a card like those of the devices
            face = box(Gtk.Image(gicon=icon, pixel_size=44, halign=Gtk.Align.START), label(a.get_display_name(), "rt", ellipsize=Pango.EllipsizeMode.END, max_width_chars=12),
                       label(a.get_description() or "", ("dim", "small"), ellipsize=Pango.EllipsizeMode.END, max_width_chars=12), vertical=True, spacing=3, css=("tile", "tile-device"))
        else:
            face = box(Gtk.Image(gicon=icon, pixel_size={"bubbles": 62, "sheet": 60, "column": 52}.get(self.form, 56)),
                       label(a.get_display_name(), xalign=0.5, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END,
                             justify=Gtk.Justification.CENTER, max_width_chars=11), vertical=True, spacing=6, css=("tile",))
        child = Gtk.FlowBoxChild(child=face, tooltip_text=a.get_description() if self.shell.settings.get("bar.tips") else None)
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
        s = self.shell.settings
        self.place("middle" if self.form in ("bubbles", "poster", "theatre", "desk", "lens") else "dock" if s.get("bar.layout") == "studio" else "center" if self.form in ("sheet", "column", "rooms") or s.get("bar.position") not in ("bottom", "top") else "start")
        try:                                              # on a small screen the menu is as high as there is room for
            free = self.monitor.get_geometry().height - self.card.get_margin_top() - self.card.get_margin_bottom()
            self.card.set_size_request(self.size[0], min(self.size[1], max(420, free)))
        except AttributeError:
            pass
        self.greet()
        self.who.set_child(box(account.avatar(38), box(label(account.name(), "rt", ellipsize=Pango.EllipsizeMode.END, max_width_chars=13),
                                                       label("Local account", ("dim", "small")), vertical=True, valign=Gtk.Align.CENTER), spacing=10))
        self.entry.set_text("")
        self.group = "home"
        self.rail.choose("home") if isinstance(self.rail, Strip) else self.rail.select_row(self.rail.get_row_at_index(0))
        self.load_files()
        self.update()
        self.entry.grab_focus()

    def greet(self):
        import time
        first = (account.name().split() or [account.login()])[0]
        if self.form == "list":
            self.hello.set_markup(f"Welcome, <span foreground='{theme.of(self.shell.settings)['accent-text']}'>{GLib.markup_escape_text(first)}</span>")
        else:
            self.hello.set_label(time.strftime("%A") if self.form == "poster" else "Welcome home" if self.form == "rooms" else first if self.form == "stack"
                                 else time.strftime("%A").upper() if self.form == "lens" else f"Hi {first}")
        if self.form == "desk":
            self.dial.queue_draw()
        if self.form == "rooms":
            self.sky.set_from_icon_name("weather-clear-symbolic" if 6 <= time.localtime().tm_hour < 19 else "weather-clear-night-symbolic")
        self.today.set_label(time.strftime("%-d %B %Y"))
        if self.picture is not None:
            path = theme.picture(self.shell.settings)

            def read():
                from gi.repository import GdkPixbuf
                return Gdk.Texture.new_for_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 1100, 700, True))
            ui.run_async(read, self.picture.set_paintable, lambda e: self.shell.log.info("menu picture: %s", e))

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
