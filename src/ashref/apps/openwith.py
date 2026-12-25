"""Open with: the applications that suit a file, all the others one step further, and a switch that makes the choice last."""
from __future__ import annotations

import sys

from ..core import openers
from ..core.ui import Adw, AshrefApp, Gio, GLib, Gtk, box

ALWAYS = "Always open this type with it"


class Chooser(Gtk.Box):
    """The list itself. `done` is called after a program was started, `failed` with the error when it was not."""

    def __init__(self, file: Gio.File, mime: str, done, failed):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=6, margin_bottom=12, margin_start=12, margin_end=12)
        self.file, self.mime, self.done, self.failed = file, mime, done, failed
        self.offered = openers.suitable(mime)
        self.now = Gio.AppInfo.get_default_for_type(mime, False)
        self.search = Gtk.SearchEntry(placeholder_text="Search all applications", visible=False)
        self.search.connect("search-changed", lambda *_: self.sift())
        self.search.connect("activate", lambda *_: self.first())
        self.search.connect("stop-search", lambda *_: self.leave())
        self.rows: list[tuple[str, Adw.ActionRow, Gtk.ListBox]] = []
        self.lists = []
        self.inner = box(vertical=True, spacing=12)
        self.more = Adw.PreferencesGroup()
        row = Adw.ActionRow(title="Choose another app…", activatable=True)
        row.add_prefix(Gtk.Image(icon_name="view-app-grid-symbolic", pixel_size=20, margin_start=6, margin_end=6))
        row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        row.connect("activated", lambda *_: self.show_all())
        self.more.add(row)
        self.add_list("Suggested", self.offered)
        self.inner.append(self.more)
        self.always = Adw.SwitchRow(title=ALWAYS, subtitle=GLib.markup_escape_text(Gio.content_type_get_description(mime) or mime))
        keep = Adw.PreferencesGroup()
        keep.add(self.always)
        self.append(self.search)
        self.append(Gtk.ScrolledWindow(child=self.inner, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=420, vexpand=True))
        self.append(keep)
        if not self.offered:                          # nothing suits it, so there is nothing to choose from but all of them
            self.show_all()

    def add_list(self, title: str, apps: list):
        group = Adw.PreferencesGroup(title=title, visible=bool(apps))
        for a in apps:
            row = Adw.ActionRow(title=GLib.markup_escape_text(a.get_display_name()), subtitle="Opens it now" if self.now and a.get_id() == self.now.get_id() else "", activatable=True)
            row.add_prefix(Gtk.Image(gicon=a.get_icon() or Gio.ThemedIcon.new("application-x-executable"), pixel_size=32))
            row.app = a
            row.connect("activated", lambda _r, a=a: self.launch(a))
            group.add(row)
            self.rows.append((f"{a.get_display_name()} {a.get_id()}".casefold(), row, group))
        self.lists.append(group)
        self.inner.append(group)

    def show_all(self):
        """The whole list is put together only when somebody asks for it."""
        self.more.set_visible(False)
        self.add_list("All applications", [a for a in openers.everything() if a.get_id() not in {b.get_id() for b in self.offered}])
        self.search.set_visible(True)
        self.search.grab_focus()

    def leave(self):
        """Escape: the search field keeps it for itself, so it is passed on."""
        if self.search.get_text():
            self.search.set_text("")
        else:
            (self.get_ancestor(Adw.Dialog) or self.get_root()).close()

    def sift(self):
        words = self.search.get_text().casefold().split()
        for text, row, _g in self.rows:
            row.set_visible(all(w in text for w in words))
        for g in self.lists:
            g.set_visible(any(row.get_visible() for _t, row, group in self.rows if group is g))

    def first(self):
        row = next((r for _t, r, _g in self.rows if r.get_visible()), None)
        if row is not None and self.search.get_text().strip():
            self.launch(row.app)

    def launch(self, app):
        try:
            if self.always.get_active():
                openers.always(app, self.mime)
            app.launch([self.file], self.get_display().get_app_launch_context())
        except GLib.Error as e:
            self.failed(e)
            return
        self.done()


class OpenWith(AshrefApp):
    """The same list as a small window, for files on the desktop: ashref-app openwith FILE"""
    name = "OpenWith"
    size = (430, 640)

    def __init__(self):
        super().__init__(Gio.ApplicationFlags.HANDLES_OPEN | Gio.ApplicationFlags.NON_UNIQUE)

    def title(self) -> str:
        return "Open with"

    def do_open(self, files, _n, _hint):
        f = files[0]
        w = None
        chooser = Chooser(f, openers.type_of(f), lambda: GLib.timeout_add(150, lambda: w.close() or False), lambda e: self.error("Couldn't start the application", e))
        w = self.window(chooser, Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Open with", subtitle=f.get_basename())))
        w.present()

    def do_activate(self):
        print("usage: ashref-app openwith FILE", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(OpenWith().run(sys.argv))
