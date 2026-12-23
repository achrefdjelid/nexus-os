"""Reader: PDF documents. Scroll, zoom, find, jump to a chapter, read at night, select and copy text."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cairo
import gi

gi.require_version("Poppler", "0.18")
from gi.repository import Poppler  # noqa: E402

from ..core import paths  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label  # noqa: E402

PLACES = paths.STATE / "reader.json"


class Sheet(Gtk.DrawingArea):
    """One page. It is drawn when it comes into view and forgotten when it has gone far away."""

    def __init__(self, app, index: int):
        super().__init__(halign=Gtk.Align.CENTER, css_classes=["sheet"])
        self.app, self.index = app, index
        self.page = app.doc.get_page(index)
        self.width, self.height = self.page.get_size()
        self.picture: tuple | None = None
        self.hits: list[Poppler.Rectangle] = []
        self.chosen: Poppler.Rectangle | None = None
        self.set_draw_func(self.draw)
        self.set_cursor(Gdk.Cursor.new_from_name("text"))
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda *_: app.unselect())
        drag.connect("drag-update", self.select)
        self.add_controller(drag)
        click = Gtk.GestureClick()
        click.connect("released", self.follow)
        self.add_controller(click)

    def resize(self):
        z = self.app.zoom
        self.set_content_width(round(self.width * z))
        self.set_content_height(round(self.height * z))
        self.picture = None
        self.queue_draw()

    def render(self, scale: float) -> cairo.ImageSurface:
        w, h = max(1, round(self.width * scale)), max(1, round(self.height * scale))
        s = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
        cr = cairo.Context(s)
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        cr.scale(scale, scale)
        self.page.render(cr)
        if self.app.night:                       # white paper with black ink becomes dark paper with light ink
            cr.identity_matrix()
            cr.set_operator(cairo.OPERATOR_DIFFERENCE)
            cr.set_source_rgb(0.92, 0.93, 0.90)
            cr.paint()
        return s

    def draw(self, _a, cr, w, _h):
        z, device = self.app.zoom, self.get_scale_factor()
        want = (round(z * device, 4), self.app.night)
        if self.picture is None or self.picture[0] != want:
            self.picture = (want, self.render(z * device))
        cr.save()
        cr.scale(1 / device, 1 / device)
        cr.set_source_surface(self.picture[1], 0, 0)
        cr.paint()
        cr.restore()
        cr.scale(z, z)
        for r in self.hits:
            on = self.app.hit == (self.index, self.hits.index(r))
            cr.set_source_rgba(*((1, 0.55, 0.1, 0.5) if on else (1, 0.85, 0.2, 0.38)))
            cr.rectangle(r.x1, self.height - r.y2, r.x2 - r.x1, r.y2 - r.y1)      # the document counts from the bottom
            cr.fill()
        if self.chosen is not None:
            region = self.page.get_selected_region(1.0, Poppler.SelectionStyle.GLYPH, self.chosen)
            cr.set_source_rgba(0.55, 0.32, 0.96, 0.35)
            for i in range(region.num_rectangles()):
                r = region.get_rectangle(i)
                cr.rectangle(r.x, r.y, r.width, r.height)
            cr.fill()

    def select(self, g, dx, dy):
        _ok, x, y = g.get_start_point()
        z = self.app.zoom
        r = Poppler.Rectangle()
        r.x1, r.y1, r.x2, r.y2 = x / z, y / z, (x + dx) / z, (y + dy) / z
        self.chosen = r
        self.app.selected = self
        self.queue_draw()

    def text(self) -> str:
        return self.page.get_selected_text(Poppler.SelectionStyle.GLYPH, self.chosen) if self.chosen is not None else ""

    def follow(self, g, n, x, y):
        """A click on a link inside the document jumps there; links to web pages open in the browser."""
        if n != 1 or self.chosen is not None and self.text():
            return
        z = self.app.zoom
        px, py = x / z, self.height - y / z
        for m in self.page.get_link_mapping():
            a = m.area
            if a.x1 <= px <= a.x2 and a.y1 <= py <= a.y2:
                if m.action.type == Poppler.ActionType.GOTO_DEST:
                    self.app.go_dest(m.action.goto_dest.dest)
                elif m.action.type == Poppler.ActionType.URI and m.action.uri.uri.startswith(("http://", "https://")):
                    Gio.AppInfo.launch_default_for_uri(m.action.uri.uri, None)
                return


class Reader(AshrefApp):
    name = "Reader"
    size = (980, 760)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.doc, self.path, self.sheets, self.selected = None, None, [], None
        self.zoom, self.night, self.hit, self.found = 1.0, False, None, []
        self.fit = True
        self.tops: list[float] = []
        self.aim: tuple[int, float] | None = None       # the page, and how far into it, to show once the pages have their size

    def build(self):
        empty = Adw.StatusPage(icon_name="org.ashrefos.Reader", title="Open a document", description="PDF files. Drop one here, or choose it.")
        empty.set_child(button(label="Open…", click=self.open_dialog, css=("pill", "suggested-action")))
        empty.get_child().set_halign(Gtk.Align.CENTER)
        self.column = box(vertical=True, spacing=self.GAP, margin_top=self.GAP, margin_bottom=self.GAP, margin_start=14, margin_end=14)
        self.scroll = Gtk.ScrolledWindow(child=self.column, css_classes=["desk"], vexpand=True, hexpand=True)
        self.scroll.get_vadjustment().connect("value-changed", lambda *_: self.moved())
        self.scroll.get_hadjustment().connect("notify::page-size", lambda *_: self.fit and GLib.idle_add(self.fit_width))
        wheel = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self.wheel)
        self.scroll.add_controller(wheel)
        self.stack = Gtk.Stack()
        self.stack.add_named(empty, "empty")
        self.stack.add_named(self.scroll, "doc")
        self.chapters = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.chapters.connect("row-activated", lambda _l, r: r.dest is not None and self.go_dest(r.dest))
        self.split = Adw.OverlaySplitView(sidebar=Gtk.ScrolledWindow(child=self.chapters, hscrollbar_policy=Gtk.PolicyType.NEVER), content=self.stack, show_sidebar=False, max_sidebar_width=300)
        self.search = Gtk.SearchEntry(placeholder_text="Find in the document", hexpand=True, search_delay=300)
        self.search.connect("search-changed", lambda *_: self.find())
        self.search.connect("activate", lambda *_: self.step(1))
        self.search.connect("next-match", lambda *_: self.step(1))
        self.search.connect("previous-match", lambda *_: self.step(-1))
        self.count = label("", ("dim", "small"))
        self.findbar = Gtk.SearchBar(child=box(self.search, self.count, button("go-up-symbolic", tip="Previous", click=lambda: self.step(-1), css=("flat",)),
                                               button("go-down-symbolic", tip="Next", click=lambda: self.step(1), css=("flat",)), spacing=6, width_request=420))
        self.findbar.connect_entry(self.search)
        self.findbar.connect("notify::search-mode-enabled", lambda *_: self.findbar.get_search_mode() or self.clear_find())
        header = Adw.HeaderBar()
        header.pack_start(button("document-open-symbolic", tip="Open (Ctrl+O)", click=self.open_dialog))
        self.b_side = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", tooltip_text="Chapters (F9)", visible=False)
        self.b_side.bind_property("active", self.split, "show-sidebar", 3)
        header.pack_start(self.b_side)
        self.at = Gtk.Entry(width_chars=4, max_width_chars=4, xalign=1, tooltip_text="Go to page", valign=Gtk.Align.CENTER)
        self.at.connect("activate", lambda e: e.get_text().strip().isdigit() and self.go(int(e.get_text()) - 1))
        self.of = label("", "dim")
        self.pager = box(self.at, self.of, spacing=6, visible=False)
        header.pack_start(self.pager)
        self.tools = []
        for icon, tip, run in (("edit-find-symbolic", "Find (Ctrl+F)", lambda: self.findbar.set_search_mode(True)), ("night-light-symbolic", "Night reading (N)", self.toggle_night),
                               ("zoom-in-symbolic", "Zoom in (Ctrl++)", lambda: self.set_zoom(self.zoom * 1.15)), ("zoom-out-symbolic", "Zoom out (Ctrl+−)", lambda: self.set_zoom(self.zoom / 1.15)),
                               ("zoom-fit-best-symbolic", "Fit the width (Ctrl+0)", lambda: self.fit_width(True))):
            b = button(icon, tip=tip, click=run)
            b.set_visible(False)
            self.tools.append(b)
            header.pack_end(b)
        w = self.window(box(self.findbar, self.split, vertical=True), header)
        self.split.set_vexpand(True)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _d, files, *_: (self.load(Path(files.get_files()[0].get_path())), True)[1])
        w.add_controller(drop)
        for name, run, *keys in (("open", self.open_dialog, "<Control>o"), ("find", lambda: self.doc and self.findbar.set_search_mode(True), "<Control>f"), ("copy", self.copy, "<Control>c"),
                                 ("zoom-in", lambda: self.set_zoom(self.zoom * 1.15), "<Control>plus", "<Control>equal", "<Control>KP_Add"), ("zoom-out", lambda: self.set_zoom(self.zoom / 1.15), "<Control>minus", "<Control>KP_Subtract"),
                                 ("fit", lambda: self.fit_width(True), "<Control>0"), ("side", lambda: self.b_side.set_active(not self.b_side.get_active()), "F9"),
                                 ("fullscreen", lambda: w.unfullscreen() if w.is_fullscreen() else w.fullscreen(), "F11"), ("night", self.toggle_night, "<Control>n"),
                                 ("first", lambda: self.go(0), "<Control>Home"), ("last", lambda: self.go(len(self.sheets) - 1), "<Control>End"),
                                 ("next-page", lambda: self.go(self.current() + 1), "<Control>Page_Down"), ("prev-page", lambda: self.go(self.current() - 1), "<Control>Page_Up")):
            self.action(name, run, *keys)
        w.connect("close-request", lambda *_: self.remember() or False)
        return w

    def do_open(self, files, _n, _hint):
        self.activate()
        if files and files[0].get_path():
            GLib.idle_add(lambda: self.load(Path(files[0].get_path())) and False)

    def open_dialog(self):
        self.pick_open(lambda f: self.load(f[0]), "Open a document", patterns=("application/pdf",))

    # -- a document --------------------------------------------------------------------------------------------
    def load(self, path: Path, password: str | None = None):
        try:
            doc = Poppler.Document.new_from_file(Gio.File.new_for_path(str(path)).get_uri(), password)
        except GLib.Error as e:
            if e.matches(Poppler.error_quark(), Poppler.Error.ENCRYPTED):
                return self.ask_password(path, password is not None)
            return self.error("Couldn't open the document", e)
        self.remember()
        self.doc, self.path, self.hit, self.found, self.selected = doc, path, None, [], None
        while c := self.column.get_first_child():
            self.column.remove(c)
        self.sheets = [Sheet(self, i) for i in range(doc.get_n_pages())]
        for s in self.sheets:
            self.column.append(s)
        self.stack.set_visible_child_name("doc")
        self.get_active_window().set_title(doc.get_title() or path.name)
        self.of.set_label(f"of {len(self.sheets)}")
        self.pager.set_visible(True)
        for b in self.tools:
            b.set_visible(True)
        self.load_chapters()
        self.fit = True
        try:
            page = json.loads(PLACES.read_text()).get(str(path), 0)
        except (OSError, ValueError, AttributeError):
            page = 0
        page = max(0, min(len(self.sheets) - 1, page)) if isinstance(page, int) else 0
        self.aim = page, -8 / max(1, self.sheets[page].height)
        self.tops = []
        GLib.timeout_add(60, self.fit_width, True)

    def ask_password(self, path, again: bool):
        entry = Adw.PasswordEntryRow(title="Password")
        g = Adw.PreferencesGroup()
        g.add(entry)
        d = Adw.AlertDialog(heading="This document is locked", body="That password didn't open it. Try again." if again else path.name, extra_child=g, close_response="cancel", default_response="go")
        d.add_response("cancel", "Cancel")
        d.add_response("go", "Open")
        d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        d.connect("response", lambda _d, r: r == "go" and self.load(path, entry.get_text()))
        d.present(self.get_active_window())

    def remember(self):
        """Keep the page each of the last hundred documents was left at."""
        if self.aim is not None:
            return
        if self.path is None or not self.sheets:
            return
        try:
            known = json.loads(PLACES.read_text())
        except (OSError, ValueError):
            known = {}
        known.pop(str(self.path), None)
        known[str(self.path)] = self.current()
        paths.ensure(PLACES.parent)
        paths.atomic_write(PLACES, json.dumps(dict(list(known.items())[-100:])))

    def load_chapters(self):
        self.chapters.remove_all()
        try:
            it = Poppler.IndexIter.new(self.doc)
        except TypeError:                               # how the binding says that a document has no chapters
            it = None

        def walk(it, depth):
            while it is not None:
                a = it.get_action()
                row = Gtk.ListBoxRow(child=label(a.any.title or "…", ellipsize=Pango.EllipsizeMode.END, margin_start=8 + depth * 14, margin_top=6, margin_bottom=6, margin_end=8, tooltip_text=a.any.title))
                row.dest = a.goto_dest.dest.copy() if a.type == Poppler.ActionType.GOTO_DEST and a.goto_dest.dest else None
                self.chapters.append(row)
                child = it.get_child()
                if child is not None and depth < 3:
                    walk(child, depth + 1)
                if not it.next():
                    break
        if it is not None:
            walk(it, 0)
        self.b_side.set_visible(it is not None)
        if it is None:
            self.b_side.set_active(False)

    # -- moving about ------------------------------------------------------------------------------------------
    GAP = 14

    def top(self, index: int) -> float:
        """Where a page begins, counted rather than asked for: right also before the window has laid the pages out."""
        return self.tops[index] if index < len(self.tops) else 0

    def current(self) -> int:
        at = self.scroll.get_vadjustment().get_value() + self.scroll.get_height() / 3
        lo, hi = 0, len(self.sheets) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            lo, hi = (mid, hi) if self.top(mid) <= at else (lo, mid - 1)
        return lo

    def go(self, index: int, y: float = 0):
        if self.sheets:
            index = max(0, min(len(self.sheets) - 1, index))
            self.scroll.get_vadjustment().set_value(self.top(index) + y - 8)

    def go_dest(self, dest):
        if dest.type == Poppler.DestType.NAMED:
            dest = self.doc.find_dest(dest.named_dest)
        if dest is not None and dest.page_num > 0:
            s = self.sheets[min(dest.page_num, len(self.sheets)) - 1]
            self.go(s.index, (s.height - dest.top) * self.zoom if dest.change_top and dest.top else 0)

    def moved(self):
        if self.sheets:
            now = self.current()
            if not self.at.has_focus() and not self.at.get_state_flags() & Gtk.StateFlags.FOCUS_WITHIN:
                self.at.set_text(str(now + 1))
            for s in self.sheets:
                if s.picture is not None and abs(s.index - now) > 6:
                    s.picture = None

    def wheel(self, c, _dx, dy) -> bool:
        if self.doc and c.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            self.set_zoom(self.zoom * (1.1 if dy < 0 else 1 / 1.1))
            return True
        return False

    def set_zoom(self, z: float, keep_fit: bool = False):
        if not self.sheets:
            return
        z = max(0.2, min(5.0, z))
        if self.aim is None:
            page = self.current()
            self.aim = page, (self.scroll.get_vadjustment().get_value() - self.top(page)) / max(1, self.sheets[page].height * self.zoom)
        self.fit, self.zoom = keep_fit, z
        self.tops, y = [], self.GAP
        for s in self.sheets:
            s.resize()
            self.tops.append(y)
            y += round(s.height * z) + self.GAP
        GLib.timeout_add(60, self.settle)

    def settle(self) -> bool:
        if self.aim is None or not self.sheets:
            return False
        page, part = self.aim
        adj, goal = self.scroll.get_vadjustment(), self.top(self.aim[0]) + part * self.sheets[page].height * self.zoom
        total = self.tops[-1] + round(self.sheets[-1].height * self.zoom) + self.GAP
        if abs(adj.get_upper() - max(total, adj.get_page_size())) > 4:
            return True                                 # not laid out yet: look again
        self.aim = None
        adj.set_value(goal)
        return False

    def fit_width(self, asked: bool = False):
        if self.sheets and self.scroll.get_width() <= 60 and asked:
            return True                                 # the window isn't there yet
        if self.sheets:
            z = min(2.4, (self.scroll.get_width() - 44) / max(s.width for s in self.sheets))
            if asked or abs(z - self.zoom) > 0.01:
                self.set_zoom(z, keep_fit=True)
        return False

    def toggle_night(self):
        self.night = not self.night
        for s in self.sheets:
            s.queue_draw()

    # -- text --------------------------------------------------------------------------------------------------
    def unselect(self):
        if self.selected is not None:
            self.selected.chosen = None
            self.selected.queue_draw()
            self.selected = None

    def copy(self):
        text = self.selected.text() if self.selected else ""
        if text:
            Gdk.Display.get_default().get_clipboard().set(text)
            self.toast("Copied")

    def clear_find(self):
        self.found, self.hit = [], None
        for s in self.sheets:
            if s.hits:
                s.hits = []
                s.queue_draw()
        self.count.set_label("")

    def find(self):
        self.clear_find()
        text = self.search.get_text().strip()
        if len(text) < 2 or not self.doc:
            return
        for s in self.sheets:
            s.hits = s.page.find_text(text)
            self.found += [(s.index, n) for n in range(len(s.hits))]
            if s.hits:
                s.queue_draw()
        here = self.current()
        self.hit = next((f for f in self.found if f[0] >= here), self.found[0] if self.found else None)
        self.show_hit()

    def step(self, by: int):
        if self.found:
            self.hit = self.found[(self.found.index(self.hit) + by) % len(self.found)]
            self.show_hit()

    def show_hit(self):
        if self.hit is None:
            return self.count.set_label("Not found")
        self.count.set_label(f"{self.found.index(self.hit) + 1} of {len(self.found)}")
        s = self.sheets[self.hit[0]]
        self.go(s.index, (s.height - s.hits[self.hit[1]].y2) * self.zoom - self.scroll.get_height() / 3)
        for x in self.sheets:
            if x.hits:
                x.queue_draw()


def main() -> int:
    return Reader().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
