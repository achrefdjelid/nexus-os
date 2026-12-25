"""Settings: the areas on the left; the pages of the chosen area are tabs above the page.

Pages are built the first time they are opened, so the window appears quickly and a page that needs
hardware this computer doesn't have costs nothing unless it is looked at.
"""
from __future__ import annotations

import sys

from ..core import account, liquid, motion
from ..core.frame import Frame
from ..core.search import PAGES
from ..core.ui import Adw, Gio, GLib, Gtk, AshrefApp, Pango, box, label

GROUPS = [("Overview", "This computer at a glance", "go-home-symbolic", ["home"]),
          ("Appearance", "Template, wallpaper, text", "preferences-desktop-appearance-symbolic", ["templates", "appearance", "wallpaper", "fonts", "icons", "animations"]),
          ("Desktop", "Dock, widgets, messages", "user-desktop-symbolic", ["taskbar", "desktop", "notifications", "search"]),
          ("Display and sound", "Screens, graphics, volume", "video-display-symbolic", ["display", "driver", "sound"]),
          ("Keyboard and mouse", "Typing, pointer, easier use", "input-keyboard-symbolic", ["keyboard", "mouse", "accessibility"]),
          ("Connections", "Network, Bluetooth, phone", "network-wireless-symbolic", ["network", "bluetooth", "phone"]),
          ("Power and lock", "Battery, sleep, password", "battery-symbolic", ["power", "sleep", "lock"]),
          ("Accounts", "You and other people", "system-users-symbolic", ["account", "users"]),
          ("Apps", "Applications, assistant", "preferences-desktop-apps-symbolic", ["apps", "assistant", "developer", "plugins"]),
          ("Privacy and security", "Permissions, protection", "ashref-privacy-symbolic", ["privacy", "security"]),
          ("System", "Updates, backup, storage", "preferences-system-symbolic", ["updates", "snapshots", "backup", "storage", "services", "about"])]
ALIASES = {"themes": "templates", "input": "keyboard", "bar": "taskbar", "focus": "notifications", "permissions": "privacy", "motion": "animations", "text": "fonts", "password": "lock", "background": "wallpaper"}      # names that older shortcuts may still use
TABS = {"fonts": "Text", "sleep": "Screen and sleep", "lock": "Password and lock", "driver": "Graphics", "developer": "Packs", "phone": "Phone", "desktop": "Desktop", "mouse": "Mouse", "power": "Power", "apps": "Applications", "search": "Search", "notifications": "Notifications", "updates": "Updates", "services": "Services", "about": "About"}   # short names


def area_of(ident: str) -> int:
    return next(n for n, g in enumerate(GROUPS) if ident in g[3])


def page_class(ident: str):
    from . import desk, devices, displays, extras, personal, privacy_pages, system_pages
    for module in (desk, displays, extras, personal, devices, privacy_pages, system_pages):
        if ident in module.PAGES:
            return module.PAGES[ident]
    raise KeyError(ident)


class SettingsApp(AshrefApp):
    name = "Settings"
    size = (1100, 740)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option("page", ord("p"), GLib.OptionFlags.NONE, GLib.OptionArg.STRING, "Open this page", "ID")
        self.pages, self.current, self.want, self.next = {}, None, None, 0

    def do_command_line(self, cl):
        opts = cl.get_options_dict()
        page = opts.lookup_value("page", GLib.VariantType("s"))
        self.want = page.get_string() if page else None
        self.activate()
        if self.want:
            self.open_page(self.want)
        return 0

    def build(self):
        self.info = {ident: (title, words, icon) for ident, title, words, icon in PAGES}
        self.last = [g[3][0] for g in GROUPS]            # the page each area was left on
        self.search = Gtk.SearchEntry(placeholder_text="Find a setting")
        self.search.connect("search-changed", self.on_search)
        self.search.connect("activate", lambda *_: self.first_match())
        self.search.connect("stop-search", lambda *_: self.clear_search())
        self.who = Gtk.Button(css_classes=["who", "flat"], tooltip_text="Your account")
        self.who.connect("clicked", lambda *_: self.open_page("account"))
        self.load_account()

        self.heading = label("", "set-title")
        self.tabs = liquid.Row(css=("set-tabs",), spacing=4)
        self.tab_buttons: dict[str, Gtk.ToggleButton] = {}
        self.tab_scroll = Gtk.ScrolledWindow(child=self.tabs, vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.EXTERNAL, propagate_natural_height=True, css_classes=["set-tabs-view"], overflow=Gtk.Overflow.HIDDEN if liquid.state.on else Gtk.Overflow.VISIBLE)
        self.stack = Gtk.Stack(vexpand=True)
        self.results = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START)
        self.results.connect("row-activated", lambda _l, row: (self.clear_search(), self.open_page(row.ident)))
        self.stack.add_named(Gtk.ScrolledWindow(child=box(self.results, margin_top=18, margin_bottom=24, margin_start=12, margin_end=12, vertical=True)), "search")
        top = box(self.heading, self.tab_scroll, vertical=True, spacing=8, margin_start=12, margin_end=12)
        self.frame = Frame(self, "Settings", box(top, Gtk.Separator(css_classes=["set-line"]), self.stack, vertical=True), Adw.HeaderBar(show_title=False), self.go_area, self.search, self.who)
        self.frame.set_items([(str(n), g[0], g[2]) for n, g in enumerate(GROUPS)], {str(n): g[1] for n, g in enumerate(GROUPS)})
        w = self.window(self.frame, None)
        self.action("search", self.search.grab_focus, "<Control>f", "<Control>k")
        self.action("page", self.open_page, param="s")
        w.connect("close-request", lambda *_: (self.current and self.pages[self.current].hidden()) and False)
        self.area = None
        self.settings.on_change(lambda key, _v: key == "appearance.template" and self.forget("home", "appearance", "wallpaper", "fonts", "taskbar", "desktop"))
        self.open_page(self.want or "home")
        return w

    def show_tabs(self, ident: str):
        """The pages of the area that `ident` belongs to, with this one marked."""
        area = area_of(ident)
        self.last[area] = ident
        if area != self.area:
            self.area = area
            while c := self.tabs.get_first_child():
                self.tabs.remove(c)
            self.tab_buttons, first = {}, None
            for other in GROUPS[area][3]:
                b = Gtk.ToggleButton(label=TABS.get(other, self.info[other][0]), css_classes=["flat", "set-tab"], hexpand=True, group=first, active=other == ident)
                first = first or b
                b.connect("toggled", lambda b, other=other: b.get_active() and other != self.current and self.open_page(other))
                self.tabs.append(b)
                self.tab_buttons[other] = b
        self.tab_buttons[ident].set_active(True)
        self.tab_scroll.set_visible(len(self.tab_buttons) > 1)
        self.frame.choose(str(area))

    def load_account(self):
        self.who.set_child(box(account.avatar(36), box(label(account.name(), "set-area", ellipsize=Pango.EllipsizeMode.END, max_width_chars=18),
                                                       label("Local account", ("dim", "small")), vertical=True, valign=Gtk.Align.CENTER), spacing=12))

    def go_area(self, area: str):
        self.clear_search()
        self.open_page(self.last[int(area)])

    def matches(self, text: str) -> list[str]:
        """Pages whose name or keywords have every word, those that match by name first."""
        words = text.split()
        found = [i for _n, _a, _i, idents in GROUPS for i in idents if all(w in f"{self.info[i][0]} {self.info[i][1]}".casefold() for w in words)]
        return sorted(found, key=lambda i: not self.info[i][0].casefold().startswith(words[0]))

    def on_search(self, entry):
        text = entry.get_text().strip().casefold()
        if not text:
            if self.current:
                self.stack.set_visible_child_name(self.current)
                self.head_of(self.current)
            return
        self.results.remove_all()
        for ident in self.matches(text):
            row = Adw.ActionRow(title=self.info[ident][0], subtitle=GROUPS[area_of(ident)][0], activatable=True)
            row.add_prefix(Gtk.Image(icon_name=self.info[ident][2], pixel_size=20))
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.ident = ident
            self.results.append(row)
        if not self.results.get_first_child():
            self.results.append(Adw.ActionRow(title="Nothing matches these words", activatable=False))
        self.heading.set_label("Results")
        self.tab_scroll.set_visible(False)
        self.stack.set_visible_child_name("search")

    def clear_search(self):
        self.search.set_text("")

    def first_match(self):
        if found := self.matches(self.search.get_text().strip().casefold() or "overview"):
            self.clear_search()
            self.open_page(found[0])

    def head_of(self, ident: str):
        self.heading.set_label(self.info[ident][0])
        self.show_tabs(ident)

    def forget(self, *idents: str):
        """Build these pages again the next time they are opened: a template has changed what they show."""
        for ident in idents:
            if ident != self.current and (page := self.pages.pop(ident, None)):
                self.stack.remove(page)

    def make(self, ident: str):
        if ident in self.pages:
            return
        try:
            page = page_class(ident)(self)
        except Exception as e:  # a page must never take the whole app down
            self.log.exception("page %s failed to build", ident)
            page = Adw.StatusPage(icon_name="dialog-error-symbolic", title="This page couldn't be opened", description=str(e))
            page.shown = page.hidden = lambda: None
        page.set_visible(False)                          # a page out of sight costs nothing: not when the colours change either
        self.pages[ident] = page
        self.stack.add_named(page, ident)

    def put_away(self) -> bool:
        """The pages that have been left, once they have faded out."""
        for ident, page in self.pages.items():
            if ident != self.current and page.get_visible():
                page.set_visible(False)
        return False

    def ahead(self) -> bool:
        """The other pages of this area, one at a time and only while nothing moves: a press on their tab then finds them ready."""
        self.next = 0
        for ident in GROUPS[self.area][3]:
            if ident not in self.pages:
                self.make(ident)
                self.next = GLib.timeout_add(120, self.ahead, priority=GLib.PRIORITY_LOW)
                break
        return False

    def open_page(self, ident: str):
        ident = ALIASES.get(ident, ident)
        if ident not in self.info:                        # a name that is not there leads to the first page, not to an empty window
            ident = self.current or "home"
        if not self.get_active_window():
            return
        before = self.current
        if before and before != ident:
            self.pages[before].hidden()
        self.make(ident)
        self.current = ident
        self.pages[ident].set_visible(True)
        GLib.timeout_add(400, self.put_away)
        if before and before != ident and motion.on(self.settings, "pages"):
            self.stack.set_transition_duration(motion.ms(self.settings, 160))
            self.stack.set_visible_child_full(ident, Gtk.StackTransitionType.CROSSFADE)
        else:
            self.stack.set_visible_child_full(ident, Gtk.StackTransitionType.NONE)
        self.head_of(ident)
        self.frame.show_page()
        try:
            self.pages[ident].shown()
        except Exception as e:
            self.log.exception("page %s failed to refresh", ident)
            self.toast(f"Couldn't refresh this page: {e}")
        if self.next:
            GLib.source_remove(self.next)
        self.next = GLib.timeout_add(450, self.ahead, priority=GLib.PRIORITY_LOW)


def main() -> int:
    return SettingsApp().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
