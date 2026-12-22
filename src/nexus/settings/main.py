"""Settings: one window, the account and a searchable list of pages on the left, the chosen page on the right.

Pages are built the first time they are opened, so the window appears quickly and a page that needs
hardware this computer doesn't have costs nothing unless it is looked at.
"""
from __future__ import annotations

import sys

from ..core import account
from ..core.search import PAGES
from ..core.ui import Adw, Gio, GLib, Gtk, NexusApp, Pango, box, label

GROUPS = [("", ["home"]),
          ("Yours", ["account", "appearance", "taskbar", "desktop"]),
          ("Devices", ["display", "sound", "keyboard", "mouse", "power", "storage"]),
          ("Connections", ["network", "bluetooth"]),
          ("Apps", ["apps", "assistant", "search", "plugins", "accessibility"]),
          ("System", ["security", "users", "updates", "backup", "services", "about"])]
ALIASES = {"input": "keyboard", "bar": "taskbar", "notifications": "home"}      # names that older shortcuts may still use
COLORS = {  # each section has its own colour; the pages of a section share it
    "home": "violet", "account": "violet", "appearance": "pink", "taskbar": "pink", "desktop": "pink", "display": "cyan", "sound": "cyan", "keyboard": "cyan", "mouse": "cyan",
    "power": "cyan", "storage": "cyan", "network": "blue", "bluetooth": "blue", "apps": "amber", "assistant": "amber", "search": "amber", "plugins": "amber", "accessibility": "amber",
    "security": "green", "users": "green", "updates": "green", "backup": "green", "services": "green", "about": "green"}


def chip(ident: str, icon: str, size: int = 16) -> Gtk.Widget:
    """A page's symbol on its section's colour."""
    return Gtk.Image(icon_name=icon, pixel_size=size, css_classes=["chip-icon", COLORS[ident], *(["large"] if size > 20 else [])], valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)


def page_class(ident: str):
    from . import desk, devices, displays, personal, system_pages
    for module in (desk, displays, personal, devices, system_pages):
        if ident in module.PAGES:
            return module.PAGES[ident]
    raise KeyError(ident)


class SettingsApp(NexusApp):
    name = "Settings"
    size = (1080, 720)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option("page", ord("p"), GLib.OptionFlags.NONE, GLib.OptionArg.STRING, "Open this page", "ID")
        self.pages, self.current, self.want = {}, None, None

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
        self.list = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.list.set_header_func(self.header)
        self.list.connect("row-selected", lambda _l, row: row and self.open_page(row.ident, from_list=True))
        self.rows = {}
        for group, idents in GROUPS:
            for ident in idents:
                title, _words, icon = self.info[ident]
                row = Gtk.ListBoxRow(child=box(chip(ident, icon), label(title), spacing=12, margin_top=4, margin_bottom=4, margin_start=2))
                row.ident, row.group = ident, group
                self.rows[ident] = row
                self.list.append(row)
        self.query = ""
        self.list.set_filter_func(lambda row: not self.query or self.query in self.info[row.ident][0].casefold() or self.query in self.info[row.ident][1])
        search = Gtk.SearchEntry(placeholder_text="Search settings", margin_start=10, margin_end=10, margin_bottom=6)
        search.connect("search-changed", self.on_search)
        search.connect("activate", lambda *_: self.first_match())
        self.search = search
        side_view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER))
        side_view.add_top_bar(Adw.HeaderBar(title_widget=label("Settings", "heading", xalign=0.5)))
        self.who = Gtk.Button(css_classes=["who"], margin_start=10, margin_end=10, margin_bottom=8, tooltip_text="Your account")
        self.who.connect("clicked", lambda *_: self.open_page("account"))
        self.load_account()
        side_view.add_top_bar(self.who)
        side_view.add_top_bar(search)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        self.heading = Adw.WindowTitle(title="Settings")
        content_view = Adw.ToolbarView(content=self.stack)
        content_view.add_top_bar(Adw.HeaderBar(title_widget=self.heading))
        self.split = Adw.NavigationSplitView(sidebar=Adw.NavigationPage(child=side_view, title="Settings"), content=Adw.NavigationPage(child=content_view, title="Page"),
                                             min_sidebar_width=250, max_sidebar_width=290)
        w = self.window(self.split, None)
        w.add_breakpoint(self.narrow())
        self.action("search", self.search.grab_focus, "<Control>f", "<Control>k")
        self.action("page", self.open_page, param="s")
        w.connect("close-request", lambda *_: (self.current and self.pages[self.current].hidden()) and False)
        self.open_page(self.want or "home")
        return w

    def load_account(self):
        self.who.set_child(box(account.avatar(40), box(label(account.name(), "heading", ellipsize=Pango.EllipsizeMode.END, max_width_chars=18),
                                                       label("Local account", ("dim", "small")), vertical=True, valign=Gtk.Align.CENTER), spacing=12))

    def narrow(self):
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 720sp"))
        bp.add_setter(self.split, "collapsed", True)
        return bp

    def header(self, row, before):
        if row.group and (before is None or before.group != row.group):
            row.set_header(label(row.group, ("section", "dim", "small"), margin_start=16, margin_top=10, margin_bottom=2))
        else:
            row.set_header(None)

    def on_search(self, entry):
        self.query = entry.get_text().strip().casefold()
        self.list.invalidate_filter()
        self.list.invalidate_headers()

    def first_match(self):
        for ident, row in self.rows.items():
            if row.get_child_visible() and (not self.query or self.query in self.info[ident][0].casefold() or self.query in self.info[ident][1]):
                return self.open_page(ident)

    def open_page(self, ident: str, from_list: bool = False):
        ident = ALIASES.get(ident, ident)
        if ident not in self.info or not self.get_active_window():
            return
        if self.current and self.current != ident:
            self.pages[self.current].hidden()
        if ident not in self.pages:
            try:
                page = page_class(ident)(self)
            except Exception as e:  # a page must never take the whole app down
                self.log.exception("page %s failed to build", ident)
                page = Adw.StatusPage(icon_name="dialog-error-symbolic", title="This page couldn't be opened", description=str(e))
                page.shown = page.hidden = lambda: None
            self.pages[ident] = page
            self.stack.add_named(page, ident)
        self.current = ident
        self.stack.set_visible_child_name(ident)
        self.heading.set_title(self.info[ident][0])
        if not from_list:
            self.list.select_row(self.rows[ident])
        self.split.set_show_content(True)
        try:
            self.pages[ident].shown()
        except Exception as e:
            self.log.exception("page %s failed to refresh", ident)
            self.toast(f"Couldn't refresh this page: {e}")


def main() -> int:
    return SettingsApp().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
