"""Settings pages about the person and their desktop: the overview, the account, the taskbar, the desktop and its widgets."""
from __future__ import annotations

import json
import os
import pwd
from pathlib import Path

from ..core import account, fileops, system, usage, validate
from ..core.looks import LOOKS
from ..core.search import PAGES as ALL
from ..core.ui import Adw, Gio, GLib, Gtk, Pango, box, button, find_app, icon_for, label, run_async
from .widgets import Page, Rows, action, info, note


class Home(Page):
    """What this computer is, how it is doing, and every section at a glance."""
    SHOW = ["display", "sound", "network", "bluetooth", "taskbar", "appearance", "keyboard", "mouse", "power", "storage", "security", "updates"]

    def build(self):
        s = system.summary()
        g = self.group()
        logo = Gtk.Image(icon_name="ashref-logo", pixel_size=84)
        self.version = label("", "title-1")
        text = box(self.version, label("Powered by Achref", ("dim", "small")), label(s["host"], "heading"), label(f"{s['cpu']}\n{fileops.human_size(s['memory'])} memory · {fileops.human_size(s['disk_free'])} free", ("dim", "small"), wrap=True),
                   vertical=True, spacing=3, valign=Gtk.Align.CENTER, hexpand=True)
        self.state = button(label="Updates", click=lambda: self.app.open_page("updates"), css=("pill",))
        self.state.set_valign(Gtk.Align.CENTER)
        hero = box(logo, text, self.state, spacing=20, css=("hero",))
        g.add(hero)
        self.version.set_label(s["os"])
        info_of = {i: (t, ic) for i, t, _w, ic in ALL}
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=2, max_children_per_line=3, homogeneous=True, column_spacing=10, row_spacing=10)
        self.lines: dict[str, Gtk.Label] = {}
        for ident in self.SHOW:
            title, icon = info_of[ident]
            line = self.lines[ident] = label("", ("dim", "small"), ellipsize=Pango.EllipsizeMode.END, max_width_chars=20)
            b = Gtk.Button(css_classes=["section-card"], child=box(Gtk.Image(icon_name=icon, pixel_size=22, css_classes=["accent-ink"]), box(label(title, "heading", ellipsize=Pango.EllipsizeMode.END), line, vertical=True, valign=Gtk.Align.CENTER), spacing=14))
            b.connect("clicked", lambda _b, ident=ident: self.app.open_page(ident))
            flow.append(b)
        g = self.group("Go to")
        g.add(flow)

    def shown(self):
        s = self.settings

        def read():
            from ..core import updates
            shell = {}
            try:
                shell = json.loads(system.call("org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell", "State", session=True, timeout=4000))
            except (system.SystemProblem, ValueError):
                pass
            try:
                outs = [o for o in system.outputs() if o.get("enabled")]
            except Exception:
                outs = []
            return shell, outs, updates.status(), system.audio(), system.battery()

        def show(found):
            shell, outs, up, audio, battery = found
            line = lambda k, t: self.lines[k].set_label(t)  # noqa: E731
            mode = next((m for o in outs for m in o.get("modes", []) if m.get("current")), None)
            line("display", f"{len(outs)} displays" if len(outs) > 1 else f"{mode['width']} × {mode['height']}, {mode['refresh']:.0f} Hz" if mode else "")
            line("sound", f"Volume {audio['volume']}%" + (" (muted)" if audio["muted"] else "") if audio else "No output device")
            line("network", {"wifi": "Wi-Fi connected", "wired": "Cable connected", "connecting": "Connecting"}.get(shell.get("network"), "Not connected"))
            line("bluetooth", "Devices nearby" if any(Path("/sys/class/bluetooth").glob("hci*")) else "No adapter")
            line("power", f"Battery {battery['percent']}%" if battery else "Screen, sleep and lock")
            new = up["available"]
            self.state.set_label(f"Update to {new}" if new else "Up to date" if up["checked"] else "Updates")
            self.state.set_css_classes(["pill", "suggested-action"] if new else ["pill"])
            line("updates", f"Version {new} is available" if new else f"Version {up['installed']}")
        run_async(read, show, lambda e: self.app.log.warning("overview: %s", e))
        self.lines["taskbar"].set_label("Dock and side panel" if s.get("bar.layout") == "studio" else f"At the {s.get('bar.position')}")
        self.lines["appearance"].set_label(("Dark" if s.get("appearance.scheme") == "dark" else "Light") + f", {LOOKS[s.get('appearance.template')].name}")
        self.lines["keyboard"].set_label("Layout " + s.get("input.kb_layout").replace(",", " and ").upper())
        self.lines["mouse"].set_label("Pointer and scrolling")
        self.lines["security"].set_label("Firewall and checks")
        d = os.statvfs(Path.home())
        self.lines["storage"].set_label(f"{fileops.human_size(d.f_bavail * d.f_frsize)} free")


class Account(Page):
    def build(self):
        g = self.group()
        self.face = box(halign=Gtk.Align.CENTER)
        self.title_ = label("", "title-1", xalign=0.5)
        self.under = label("", "dim", xalign=0.5)
        change = button(label="Choose a picture…", click=self.choose, css=("pill", "suggested-action"))
        self.drop = button(label="Remove picture", click=lambda: (account.set_picture(None), self.refresh()), css=("pill",))
        g.add(box(self.face, self.title_, self.under, box(change, self.drop, spacing=8, halign=Gtk.Align.CENTER, margin_top=8), vertical=True, spacing=6, halign=Gtk.Align.CENTER))
        g = self.group("Your details")
        self.name = Adw.EntryRow(title="Name", show_apply_button=True)
        self.name.connect("apply", self.rename)
        g.add(self.name)
        info(g, "User name", account.login())
        info(g, "Home folder", str(Path.home()))
        g = self.group("Signing in")
        action(g, "Password", "Used to sign in, to unlock the screen and to approve changes to the system", "Change…", self.password)
        action(g, "Other people on this computer", "Add accounts and choose who administers it", "Users", lambda: self.app.open_page("users"))
        g = self.group("Online account")
        note(g, "There is no Ashref OS online account yet", "Your account lives on this computer only. Nothing about you is sent anywhere.", "network-offline-symbolic")

    def shown(self):
        self.refresh()

    def refresh(self):
        from .system_pages import admins
        while c := self.face.get_first_child():
            self.face.remove(c)
        self.face.append(account.avatar(112))
        self.title_.set_label(account.name())
        self.under.set_label("Administrator" if account.login() in admins() else "Standard account")
        self.name.set_text(account.name())
        self.drop.set_visible(account.picture() is not None)
        self.app.load_account()

    def choose(self):
        def picked(files):
            try:
                account.set_picture(files[0])
            except (GLib.Error, OSError) as e:
                return self.app.error("That picture can't be used", e)
            self.refresh()
        self.app.pick_open(picked, "Choose your picture", patterns=("image/*",))

    def rename(self, row):
        try:
            name = validate.full_name(row.get_text())
        except ValueError as e:
            return self.app.error("That name can't be used", e)
        path = f"/org/freedesktop/Accounts/User{os.getuid()}"
        self.run(lambda: system.call("org.freedesktop.Accounts", path, "org.freedesktop.Accounts.User", "SetRealName", "s", name or row.get_text().strip(), timeout=60000),
                 lambda _r: self.app.toast("Your name was changed"), "The name wasn't changed", after=lambda: GLib.timeout_add(300, lambda: self.refresh() and False))

    def password(self):
        from .system_pages import Users
        Users.change_password(self, pwd.getpwuid(os.getuid()))

    def form(self, *args, **kw):
        from .system_pages import Users
        Users.form(self, *args, **kw)


class Taskbar(Page):
    EDGES = [("bottom", "Bottom"), ("top", "Top"), ("left", "Left"), ("right", "Right")]

    def build(self):
        s = self.settings
        g = self.group("Layout")
        self.choice(g, "bar.layout", "Desktop", [("studio", "Studio"), ("taskbar", "Taskbar")], "Studio has a bar at the top, a side panel and a dock; Taskbar has everything in one bar")
        self.side = [self.choice(g, "side.show", "Side panel", [("auto", "Automatic"), ("wide", "Wide"), ("rail", "Icons only"), ("never", "Hidden")], "Automatic is wide where the display has the room"),
                     self.choice(g, "side.side", "Side panel at the", [("left", "Left"), ("right", "Right")])]
        self.top = self.group("Top bar", "The bar with the name, the search and the clock. Right-click it for the same choices.")
        self.choice(self.top, "top.show", "Top bar", [("always", "Always"), ("auto", "Hide automatically"), ("never", "Hidden")])
        self.choice(self.top, "top.style", "Style", [("strip", "One bar"), ("pieces", "Separate boxes"), ("bare", "No background")])
        self.plain = []
        for name, title, text in (("brand", "Box behind the name", ""), ("spaces", "Box behind the workspaces", ""), ("search", "Box behind the search", ""), ("status", "Box behind the buttons", ""), ("clock", "Box behind the clock", "")):
            row = Adw.SwitchRow(title=title, active=name not in s.get("top.plain"))
            row.connect("notify::active", lambda r, _p, name=name: self.boxed(name, r.get_active()))
            self.top.add(row)
            self.plain.append(row)
        self.choice(self.top, "top.brand", "Ashref OS", [("both", "Logo and name"), ("logo", "Logo"), ("name", "Name"), ("none", "Nothing")])
        self.choice(self.top, "top.search", "Search", [("field", "Field"), ("icon", "Icon")])
        self.choice(self.top, "top.search_at", "Search at the", [("start", "Left"), ("center", "Middle"), ("end", "Right")])
        self.combo(self.top, "top.size", "Height", [(38, "Low"), (46, "Normal"), (54, "High"), (64, "Very high")])
        self.switch(self.top, "top.bell", "Notifications button")
        self.switch(self.top, "top.clock", "Clock")
        g = self.group("Place and shape")
        self.choice(g, "bar.position", "Position", self.EDGES, "The edge of the screen the dock or the taskbar lies along. The dock leaves the top to the bar there.")
        self.single = [self.choice(g, "bar.style", "Shape", [("full", "Full width"), ("floating", "Floating"), ("islands", "Islands")]),
                       self.choice(g, "bar.align", "Applications", [("center", "In the middle"), ("start", "At the start")])]
        s.on_change(lambda key, _v: key in ("bar.layout", "top.style", "top.show") and self.follow())
        self.follow()
        self.slider(g, "Size", 38, 80, 1, s.get("bar.size"), self.resize, marks={38: "Small", 52: "Normal", 80: "Large"})
        self.size_timer = 0
        self.switch(g, "bar.autohide", "Hide automatically", "Slides away while you work and returns when the pointer touches the edge")
        self.combo(g, "bar.displays", "Show on", [("all", "All displays"), ("main", "The main display only")])
        g = self.group("What it shows")
        self.combo(g, "bar.labels", "Window names", [("active", "Beside the active window"), ("always", "Beside every open window"), ("never", "Never")], "On the sides of the screen there is room for icons only")
        self.switch(g, "bar.tips", "Names under the pointer", "A bubble with the name of an icon while the pointer rests on it")
        self.switch(g, "bar.apps", "All applications", "Nine dots beside the A open a page with every application")
        self.switch(g, "bar.search", "Search")
        self.switch(g, "bar.spaces", "Workspaces")
        self.spin(g, "workspaces.count", "Number of workspaces", 1, 9, 1, "Switch with Super + 1 … 9 or Ctrl + Super + arrow keys")
        self.switch(g, "bar.assistant", "Assistant")
        self.switch(g, "bar.weather", "Weather", "Shown once you have chosen your town in Weather")
        self.switch(g, "bar.date", "Date under the clock")
        self.switch(g, "panel.clock_24h", "24-hour clock")
        self.pins = Rows(self.group("Kept in the dock", "Drag the icons there to change their order. To add one, right-click it in the applications menu."))

    def follow(self):
        """Offer what the chosen layout has."""
        studio = self.settings.get("bar.layout") == "studio"
        for rows, on in ((self.side, studio), (self.single, not studio)):
            for row in rows:
                row.set_visible(on)
        self.top.set_visible(studio)
        for row in self.plain:
            row.set_visible(self.settings.get("top.style") == "pieces")

    def boxed(self, name: str, on: bool):
        rest = [n for n in self.settings.get("top.plain") if n != name]
        if on != (name not in self.settings.get("top.plain")):
            self.settings.set("top.plain", rest if on else [*rest, name])

    def resize(self, value: float):
        """The taskbar is built anew for its size, so wait until the slider rests."""
        if self.size_timer:
            GLib.source_remove(self.size_timer)

        def apply():
            self.size_timer = 0
            self.settings.set("bar.size", int(value))
            return False
        self.size_timer = GLib.timeout_add(250, apply)

    def shown(self):
        pinned = self.settings.get("panel.pinned")
        rows = []
        for n, ident in enumerate(pinned):
            app = find_app(ident)
            row = Adw.ActionRow(title=GLib.markup_escape_text(app.get_display_name() if app else ident), subtitle="" if app else "Not installed")
            row.add_prefix(Gtk.Image(gicon=icon_for(ident), pixel_size=32))

            def move(n=n, by=-1):
                items = list(self.settings.get("panel.pinned"))
                if 0 <= n + by < len(items):
                    items[n], items[n + by] = items[n + by], items[n]
                    self.settings.set("panel.pinned", items)
                    self.shown()

            def remove(ident=ident):
                self.settings.set("panel.pinned", [i for i in self.settings.get("panel.pinned") if i != ident])
                self.shown()
            up, down = button("go-up-symbolic", tip="Earlier", css=("flat",), click=move), button("go-down-symbolic", tip="Later", css=("flat",), click=lambda n=n: self_move(n))
            self_move = lambda n, move=move: move(n, 1)  # noqa: E731
            up.set_sensitive(n > 0)
            down.set_sensitive(n < len(pinned) - 1)
            for b in (up, down, button("list-remove-symbolic", tip="Remove from the dock", css=("flat",), click=remove)):
                b.set_valign(Gtk.Align.CENTER)
                row.add_suffix(b)
            rows.append(row)
        self.pins.set(rows or [Adw.ActionRow(title="Nothing is kept in the dock")])


class Desktop(Page):
    WIDGETS = [("clock", "Clock", "Hands, time and date"), ("weather", "Weather", "Now and today, for the town you chose in Weather"), ("performance", "Performance", "Processor and memory over the last minutes"), ("storage", "Storage", "How full the drive is"),
               ("calendar", "Calendar", "This month and what comes next"), ("system", "System load", "Processor, memory and disk as bars"), ("agenda", "Agenda", "Events of the next seven days"),
               ("notes", "Pinned note", "The note you pinned in Notes")]

    def build(self):
        s = self.settings
        g = self.group("Icons")
        self.switch(g, "desktop.icons", "Files on the desktop", "What is in your Desktop folder")
        self.switch(g, "desktop.trash", "Trash", "Drop files on it to throw them away")
        self.switch(g, "desktop.new_apps", "New applications", "What you install from the Store gets its icon here")
        self.choice(g, "desktop.icon_size", "Icon size", [("small", "Small"), ("medium", "Medium"), ("large", "Large")])
        action(g, "Places of the icons", "Pull an icon to where you want it. This puts them back in a line.", "Line up", lambda: (s.set("desktop.places", {}), self.app.toast("The icons are in line again")))
        g = self.group("Widgets", "They sit at the right of the desktop, in this order. A click on one opens its application.")
        for key, title, sub in self.WIDGETS:
            row = Adw.SwitchRow(title=title, subtitle=sub, active=key in s.get("desktop.widgets"))
            row.connect("notify::active", lambda r, _p, key=key: self.toggle(key, r.get_active()))
            g.add(row)
        g = self.group("Time at the computer", "System Hub draws it as a chart. The minutes are counted on this computer only.")
        self.switch(g, "usage.count", "Count the time")
        action(g, "What was counted so far", "One number for each day", "Delete…", self.forget)
        g = self.group("Background")
        action(g, "Wallpaper", "", "Choose", lambda: self.app.open_page("wallpaper"))

    def forget(self):
        self.app.confirm("Delete the counted time?", "The chart in System Hub starts again from nothing.", "Delete", lambda: (usage.clear(), self.app.toast("The counted time was deleted")))

    def toggle(self, key: str, on: bool):
        have = [w for w in self.settings.get("desktop.widgets") if w != key]
        order = [k for k, _t, _s in self.WIDGETS]
        self.settings.set("desktop.widgets", sorted(have + [key], key=lambda k: order.index(k) if k in order else 99) if on else have)


PAGES = {"home": Home, "account": Account, "taskbar": Taskbar, "desktop": Desktop}
__all__ = ["PAGES", "Gio"]
