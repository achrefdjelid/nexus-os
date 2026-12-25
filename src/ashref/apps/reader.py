"""Reader: PDF documents. Read them, find in them, mark them, print them, and show them page by page on the whole screen."""
from __future__ import annotations

import json
import math
import os
import queue
import sys
import threading
from pathlib import Path

import cairo
import gi

gi.require_version("Graphene", "1.0")
gi.require_version("Poppler", "0.18")
from gi.repository import Graphene, Poppler  # noqa: E402

from ..core import paths  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label  # noqa: E402
from .openwith import Chooser  # noqa: E402
from .slides import Slides  # noqa: E402

PLACES = paths.STATE / "reader.json"
PAPERS = {"white": None, "warm": (0.98, 0.93, 0.82), "night": (0.92, 0.93, 0.90)}          # night turns the page's colours around instead
MARK = (1.0, 0.86, 0.25)                                                                     # the colour of a highlight


def turned(cr, turn: int, w: float, h: float) -> None:
    """From here on `cr` draws a page of w x h, turned clockwise by `turn` quarters, with its corner at 0, 0."""
    if turn:
        cr.translate(*((h, 0), (w, h), (0, w))[turn - 1])
        cr.rotate(turn * math.pi / 2)


def paint(page, w: float, h: float, scale: float, paper: str, turn: int) -> cairo.ImageSurface:
    """A page of w x h points as a picture."""
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, max(1, round((h if turn % 2 else w) * scale)), max(1, round((w if turn % 2 else h) * scale)))
    cr = cairo.Context(s)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    cr.scale(scale, scale)
    turned(cr, turn, w, h)
    page.render(cr)
    if paper != "white":                         # at night white paper with black ink becomes dark paper with light ink
        cr.identity_matrix()
        cr.set_operator(cairo.OPERATOR_DIFFERENCE if paper == "night" else cairo.OPERATOR_MULTIPLY)
        cr.set_source_rgb(*PAPERS[paper])
        cr.paint()
    return s


STRIP = 256                                          # dots: how much of a page goes to the graphics card at once


class Picture:
    """A painted page as strips the graphics card keeps. While a page is scrolled nothing of it is painted or sent anew: as one cairo picture
    it was both, some twenty megabytes for every frame at 200 %."""

    def __init__(self, s: cairo.ImageSurface):
        s.flush()
        self.width, self.height, stride = s.get_width(), s.get_height(), s.get_stride()
        data = s.get_data()
        self.strips = [Gdk.MemoryTexture.new(self.width, min(STRIP, self.height - y), Gdk.MemoryFormat.B8G8R8X8 if sys.byteorder == "little" else Gdk.MemoryFormat.X8R8G8B8,
                                             GLib.Bytes.new(bytes(data[y * stride:min(y + STRIP, self.height) * stride])), stride) for y in range(0, self.height, STRIP)]

    def show(self, snapshot, size: float) -> None:
        """Draw it `size` times as large as one dot is one point."""
        for i, t in enumerate(self.strips):
            snapshot.append_texture(t, Graphene.Rect().init(0, i * STRIP * size, self.width * size, t.get_height() * size))


def dots(widget: Gtk.Widget) -> float:
    """How many dots of the display one point is: 1.25 at 125 %."""
    native = widget.get_native()
    surface = native.get_surface() if native else None
    return surface.get_scale() if surface else float(widget.get_scale_factor())


class Painter:
    """Paints pages in a thread of its own, so that scrolling never waits for a page. What was asked for last comes first: it is what is
    in view. Poppler wants one document to stay with one thread, so this one opens the file a second time."""

    def __init__(self, uri: str, password: str | None):
        self.uri, self.password = uri, password
        self.jobs: queue.LifoQueue = queue.LifoQueue()
        threading.Thread(target=self.work, daemon=True, name="painter").start()

    def ask(self, index: int, want: tuple, wanted, done):
        """`wanted()` says, when its turn has come, whether anybody still needs the picture; `done(picture or None)` is called in the main thread."""
        self.jobs.put((index, want, wanted, done))

    def close(self):
        self.jobs.put(None)

    def work(self):
        try:
            doc = Poppler.Document.new_from_file(self.uri, self.password)
        except GLib.Error:
            doc = None                           # moved away meanwhile: the window paints for itself
        while (job := self.jobs.get()) is not None:
            index, want, wanted, done = job
            picture = None
            if wanted() and doc is not None and index < doc.get_n_pages():
                try:
                    page = doc.get_page(index)
                    picture = Picture(paint(page, *page.get_size(), *want))
                except (cairo.Error, MemoryError):
                    pass
            GLib.idle_add(lambda d=done, p=picture: d(p) and False)


class Sheet(Gtk.DrawingArea):
    """One page. It is drawn when it comes into view and forgotten when it has gone far away."""

    def __init__(self, app, index: int):
        super().__init__(halign=Gtk.Align.CENTER, css_classes=["sheet"])
        self.app, self.index = app, index
        self.page = app.doc.get_page(index)
        self.w, self.h = self.page.get_size()                   # as the document has it; width and height are as it is shown, perhaps turned
        self.picture: tuple | None = None
        self.asked: tuple | None = None                         # what the painter is at
        self.changed = 0                                        # marks that only this window's document has
        self.hits: list[Poppler.Rectangle] = []
        self.chosen: Poppler.Rectangle | None = None
        self.set_cursor(Gdk.Cursor.new_from_name("text"))
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda *_: app.unselect())
        drag.connect("drag-update", self.select)
        self.add_controller(drag)
        click = Gtk.GestureClick()
        click.connect("released", self.follow)
        self.add_controller(click)

    @property
    def width(self) -> float:
        return self.h if self.app.turn % 2 else self.w

    @property
    def height(self) -> float:
        return self.w if self.app.turn % 2 else self.h

    def on_page(self, x: float, y: float) -> tuple[float, float]:
        """The point of the document, counted from its top left corner, under a point of the picture."""
        x, y = x / self.app.zoom, y / self.app.zoom
        return ((x, y), (y, self.h - x), (self.w - x, self.h - y), (self.w - y, x))[self.app.turn]

    def shown_y(self, x: float, y: float) -> float:
        """How far down the picture a point of the document is."""
        return (y, x, self.h - y, self.w - x)[self.app.turn]

    def resize(self):
        z = self.app.zoom
        self.set_content_width(round(self.width * z))
        self.set_content_height(round(self.height * z))
        self.asked = None                                       # the old picture stays, stretched, until the new one is there
        self.queue_draw()

    def render(self, scale: float) -> Picture:
        return Picture(paint(self.page, self.w, self.h, scale, self.app.paper, self.app.turn))

    def ask(self, scale: float) -> tuple:
        """Have the page painted for this scale, unless it is there or on its way."""
        want = (round(scale, 4), self.app.paper, self.app.turn)
        if want in (self.asked, self.picture and self.picture[0]):
            return want
        if self.changed:
            self.picture = (want, self.render(scale))
            return want
        self.asked, painter = want, self.app.painter

        def done(picture):
            if self.asked != want or self.app.painter is not painter:
                return
            self.asked = None
            if self.app.near(self.index):
                self.picture = (want, picture or self.render(scale))
                self.queue_draw()
        painter.ask(self.index, want, lambda: self.asked == want and self.app.near(self.index), done)
        return want

    def do_snapshot(self, snapshot):
        w, h, z = self.get_width(), self.get_height(), self.app.zoom
        self.ask(z * dots(self))
        area = Graphene.Rect().init(0, 0, w, h)
        if self.picture is not None and self.picture[0][1:] == (self.app.paper, self.app.turn):
            snapshot.push_clip(area)
            self.picture[1].show(snapshot, z / self.picture[0][0])                  # one of another size is stretched until the right one is there
            snapshot.pop()
        else:
            colour = Gdk.RGBA()
            colour.red, colour.green, colour.blue = {"white": (1, 1, 1), "warm": PAPERS["warm"], "night": tuple(1 - v for v in PAPERS["night"])}[self.app.paper]
            colour.alpha = 1
            snapshot.append_color(colour, area)
        if self.hits or self.chosen is not None:
            self.mark(snapshot.append_cairo(area), z)

    def mark(self, cr, z: float) -> None:
        """What was found and what is chosen, over the page."""
        cr.scale(z, z)
        turned(cr, self.app.turn, self.w, self.h)
        for r in self.hits:
            on = self.app.hit == (self.index, self.hits.index(r))
            cr.set_source_rgba(*((1, 0.55, 0.1, 0.5) if on else (1, 0.85, 0.2, 0.38)))
            cr.rectangle(r.x1, self.h - r.y2, r.x2 - r.x1, r.y2 - r.y1)      # the document counts from the bottom
            cr.fill()
        if self.chosen is not None:
            cr.set_source_rgba(0.55, 0.32, 0.96, 0.35)
            for r in self.lines():
                cr.rectangle(r.x, r.y, r.width, r.height)
            cr.fill()

    def lines(self) -> list:
        """The lines of the chosen text, as rectangles counted from the top left corner of the page."""
        region = self.page.get_selected_region(1.0, Poppler.SelectionStyle.GLYPH, self.chosen)
        return [region.get_rectangle(i) for i in range(region.num_rectangles())]

    def select(self, g, dx, dy):
        _ok, x, y = g.get_start_point()
        r = Poppler.Rectangle()
        (r.x1, r.y1), (r.x2, r.y2) = self.on_page(x, y), self.on_page(x + dx, y + dy)
        self.chosen = r
        self.app.selected = self
        self.queue_draw()

    def text(self) -> str:
        return self.page.get_selected_text(Poppler.SelectionStyle.GLYPH, self.chosen) if self.chosen is not None else ""

    def follow(self, g, n, x, y):
        """A click on a link inside the document jumps there; links to web pages open in the browser."""
        if n != 1 or self.chosen is not None and self.text():
            return
        px, py = self.on_page(x, y)
        py = self.h - py
        for m in self.page.get_link_mapping():
            a = m.area
            if a.x1 <= px <= a.x2 and a.y1 <= py <= a.y2:
                if m.action.type == Poppler.ActionType.GOTO_DEST:
                    self.app.go_dest(m.action.goto_dest.dest)
                elif m.action.type == Poppler.ActionType.URI and m.action.uri.uri.startswith(("http://", "https://")):
                    Gio.AppInfo.launch_default_for_uri(m.action.uri.uri, None)
                return


class Small(Gtk.DrawingArea):
    """A page as a small picture in the side bar."""
    WIDE = 132

    def __init__(self, app):
        super().__init__(css_classes=["sheet"], halign=Gtk.Align.CENTER)
        self.app, self.sheet, self.picture, self.asked = app, None, None, None

    def show(self, sheet):
        self.sheet, self.picture, self.asked = sheet, None, None
        self.set_content_width(self.WIDE)
        self.set_content_height(round(self.WIDE * sheet.height / sheet.width))
        self.queue_draw()

    def do_snapshot(self, snapshot):
        w = self.get_width()
        if self.sheet is None or not self.sheet.width:
            return
        device = dots(self)
        sheet, want = self.sheet, (w * device / self.sheet.width, self.app.paper, self.app.turn)
        if self.picture is None or self.picture[0] != want:
            def done(picture):
                if self.asked == want and self.sheet is sheet:
                    self.asked, self.picture = None, (want, picture or sheet.render(want[0]))
                    self.queue_draw()
            if self.asked != want:
                self.asked = want
                self.app.painter.ask(sheet.index, want, lambda: self.sheet is sheet and self.asked == want and self.get_mapped(), done)
            return
        self.picture[1].show(snapshot, 1 / device)


class Reader(AshrefApp):
    name = "Reader"
    size = (980, 760)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.doc, self.path, self.sheets, self.selected = None, None, [], None
        self.painter: Painter | None = None
        self.zoom, self.hit, self.found = 1.0, None, []
        self.paper, self.turn, self.pair, self.marks = "white", 0, False, 0        # colour of the paper, quarters turned, two pages beside each other, highlights not saved yet
        self.fit: str | None = "width"                  # what the size of the pages follows: "width", "page" or nothing
        self.tops: list[float] = []
        self.seen = -1                                  # the page `moved` tidied up around last
        self.aim: tuple[int, float] | None = None       # the page, and how far into it, to show once the pages have their size

    def build(self):
        empty = Adw.StatusPage(icon_name="org.ashrefos.Reader", title="Open a document", description="PDF files. Drop one here, or choose it.")
        empty.set_child(button(label="Open…", click=self.open_dialog, css=("pill", "suggested-action")))
        empty.get_child().set_halign(Gtk.Align.CENTER)
        self.column = box(vertical=True, spacing=self.GAP, margin_top=self.GAP, margin_bottom=self.GAP, margin_start=14, margin_end=14)
        self.scroll = Gtk.ScrolledWindow(child=self.column, css_classes=["desk"], vexpand=True, hexpand=True)
        self.scroll.get_vadjustment().connect("value-changed", lambda *_: self.moved())
        self.scroll.get_hadjustment().connect("notify::page-size", lambda *_: self.fit and GLib.idle_add(self.refit))
        self.scroll.get_vadjustment().connect("notify::page-size", lambda *_: self.fit == "page" and GLib.idle_add(self.refit))
        wheel = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self.wheel)
        self.scroll.add_controller(wheel)
        self.stack = Gtk.Stack()
        self.stack.add_named(empty, "empty")
        self.stack.add_named(self.scroll, "doc")
        self.chapters = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.chapters.connect("row-activated", lambda _l, r: r.dest is not None and self.go_dest(r.dest))
        self.side = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.pages = Gtk.SingleSelection(model=Gtk.StringList(), autoselect=False)
        rows = Gtk.SignalListItemFactory()
        rows.connect("setup", self.small_new)
        rows.connect("bind", self.small_show)
        self.small = Gtk.ListView(model=self.pages, factory=rows, single_click_activate=True, css_classes=["navigation-sidebar"])
        self.small.connect("activate", lambda _l, n: self.go(n))
        self.side.add_titled(Gtk.ScrolledWindow(child=self.small, hscrollbar_policy=Gtk.PolicyType.NEVER), "pages", "Pages")
        self.side.add_titled(Gtk.ScrolledWindow(child=self.chapters, hscrollbar_policy=Gtk.PolicyType.NEVER), "chapters", "Chapters")
        self.switch = Gtk.StackSwitcher(stack=self.side, halign=Gtk.Align.CENTER, margin_top=8, margin_bottom=4)
        self.split = Adw.OverlaySplitView(sidebar=box(self.switch, self.side, vertical=True), content=self.stack, show_sidebar=False, min_sidebar_width=200, max_sidebar_width=280)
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
        self.b_side = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", tooltip_text="Pages and chapters (F9)", visible=False)
        self.b_side.bind_property("active", self.split, "show-sidebar", 3)
        header.pack_start(self.b_side)
        self.at = Gtk.Entry(width_chars=4, max_width_chars=4, xalign=1, tooltip_text="Go to page", valign=Gtk.Align.CENTER)
        self.at.connect("activate", lambda e: e.get_text().strip().isdigit() and self.go(int(e.get_text()) - 1))
        self.of = label("", "dim")
        self.pager = box(self.at, self.of, spacing=6, visible=False)
        header.pack_start(self.pager)
        self.tools = []
        self.more = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="More", menu_model=self.menu())
        for b in (self.more, button("edit-find-symbolic", tip="Find (Ctrl+F)", click=lambda: self.findbar.set_search_mode(True)),
                  button("video-display-symbolic", tip="Present on the whole screen (F5)", click=lambda: self.present(self.current())),
                  button("zoom-in-symbolic", tip="Zoom in (Ctrl++)", click=lambda: self.set_zoom(self.zoom * 1.15)), button("zoom-out-symbolic", tip="Zoom out (Ctrl+−)", click=lambda: self.set_zoom(self.zoom / 1.15))):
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
                                 ("fit", lambda: self.fit_to("width"), "<Control>0"), ("fit-page", lambda: self.fit_to("page"), "<Control>9"), ("actual", lambda: self.set_zoom(1.0), "<Control>1"),
                                 ("present", lambda: self.present(self.current()), "F5"), ("present-first", lambda: self.present(0), "<Shift>F5"),
                                 ("turn-right", lambda: self.rotate(1), "<Control>r"), ("turn-left", lambda: self.rotate(-1), "<Control><Shift>r"),
                                 ("highlight", self.highlight, "<Control>h"), ("save", self.save, "<Control>s"), ("save-copy", self.save_copy, "<Control><Shift>s"), ("print", self.print, "<Control>p"),
                                 ("open-with", self.open_with), ("show-file", self.show_file), ("properties", self.properties, "<Alt>Return"), ("side", lambda: self.b_side.set_active(not self.b_side.get_active()), "F9"),
                                 ("fullscreen", lambda: w.unfullscreen() if w.is_fullscreen() else w.fullscreen(), "F11"), ("night", lambda: self.set_paper("white" if self.paper == "night" else "night"), "<Control>n"),
                                 ("first", lambda: self.go(0), "<Control>Home"), ("last", lambda: self.go(len(self.sheets) - 1), "<Control>End"),
                                 ("next-page", lambda: self.go(self.current() + self.stride()), "<Control>Page_Down", "<Alt>Right"), ("prev-page", lambda: self.go(self.current() - self.stride()), "<Control>Page_Up", "<Alt>Left")):
            self.action(name, run, *keys)
        self.a_pair = Gio.SimpleAction.new_stateful("pair", None, GLib.Variant("b", False))
        self.a_pair.connect("activate", lambda *_: self.set_pair(not self.pair))
        self.add_action(self.a_pair)
        self.set_accels_for_action("app.pair", ["<Control>2"])
        self.a_paper = Gio.SimpleAction.new_stateful("paper", GLib.VariantType("s"), GLib.Variant("s", self.paper))
        self.a_paper.connect("activate", lambda _a, v: self.set_paper(v.get_string()))
        self.add_action(self.a_paper)
        press = Gtk.GestureClick(button=3)
        press.connect("released", self.context)
        self.column.add_controller(press)
        w.connect("close-request", self.closing)
        return w

    def menu(self) -> Gio.Menu:
        m = Gio.Menu()
        def part(title, *entries):
            sec = Gio.Menu()
            for text, action in entries:
                sec.append(text, f"app.{action}")
            m.append_section(title, sec)
        part(None, ("Present from this page", "present"), ("Present from the first page", "present-first"))
        part("Pages", ("Fit the width", "fit"), ("Fit the whole page", "fit-page"), ("Actual size", "actual"), ("Two pages side by side", "pair"), ("Turn right", "turn-right"), ("Turn left", "turn-left"))
        part("Paper", ("White", "paper::white"), ("Warm", "paper::warm"), ("Night", "paper::night"))
        part(None, ("Highlight the selected text", "highlight"), ("Save", "save"), ("Save a copy…", "save-copy"), ("Print…", "print"))
        part(None, ("Open with…", "open-with"), ("Show in Files", "show-file"), ("Properties", "properties"))
        return m

    def context(self, _g, _n, x, y):
        m = Gio.Menu()
        if self.selected is not None and self.selected.text():
            sec = Gio.Menu()
            sec.append("Copy", "app.copy")
            sec.append("Highlight", "app.highlight")
            m.append_section(None, sec)
        sec = Gio.Menu()
        for text, action in (("Present from this page", "present"), ("Fit the width", "fit"), ("Fit the whole page", "fit-page"), ("Turn right", "turn-right"), ("Print…", "print")):
            sec.append(text, f"app.{action}")
        m.append_section(None, sec)
        at = Gdk.Rectangle()
        at.x, at.y, at.width, at.height = int(x), int(y), 1, 1
        pop = Gtk.PopoverMenu(menu_model=m, pointing_to=at, has_arrow=False, halign=Gtk.Align.START)
        pop.set_parent(self.column)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent) and None)
        pop.popup()

    # -- the pictures of the pages in the side bar
    def small_new(self, _f, item):
        item.set_child(box(Small(self), label("", ("dim", "small"), xalign=0.5), vertical=True, spacing=4, margin_top=6, margin_bottom=4))

    def small_show(self, _f, item):
        picture = item.get_child().get_first_child()
        n = item.get_position()
        if n < len(self.sheets):
            picture.show(self.sheets[n])
            picture.get_next_sibling().set_label(str(n + 1))

    def small_again(self):
        """Draw the small pictures anew: other pages, or the same ones turned."""
        self.pages.set_model(Gtk.StringList.new([str(i + 1) for i in range(len(self.sheets))]))

    def do_open(self, files, _n, _hint):
        self.activate()
        if files and files[0].get_path():
            GLib.idle_add(lambda: self.load(Path(files[0].get_path())) and False)

    def open_dialog(self):
        self.pick_open(lambda f: self.load(f[0]), "Open a document", patterns=("application/pdf",))

    # -- a document --------------------------------------------------------------------------------------------
    def load(self, path: Path, password: str | None = None):
        if self.marks:
            return self.ask_save(lambda: self.load(path, password))
        try:
            doc = Poppler.Document.new_from_file(Gio.File.new_for_path(str(path)).get_uri(), password)
        except GLib.Error as e:
            if e.matches(Poppler.error_quark(), Poppler.Error.ENCRYPTED):
                return self.ask_password(path, password is not None)
            return self.error("Couldn't open the document", e)
        self.remember()
        if self.painter is not None:
            self.painter.close()
        self.painter = Painter(Gio.File.new_for_path(str(path)).get_uri(), password)
        self.doc, self.path, self.hit, self.found, self.selected = doc, path, None, [], None
        self.turn = 0
        self.sheets = [Sheet(self, i) for i in range(doc.get_n_pages())]
        self.arrange()
        self.small_again()
        self.stack.set_visible_child_name("doc")
        self.get_active_window().set_title(doc.get_title() or path.name)
        self.of.set_label(f"of {len(self.sheets)}")
        self.pager.set_visible(True)
        for b in self.tools:
            b.set_visible(True)
        self.load_chapters()
        self.fit = "width"
        try:
            page = json.loads(PLACES.read_text()).get(str(path), 0)
        except (OSError, ValueError, AttributeError):
            page = 0
        page = max(0, min(len(self.sheets) - 1, page)) if isinstance(page, int) else 0
        self.aim = page, -8 / max(1, self.sheets[page].height)
        self.tops = []
        GLib.timeout_add(60, self.refit, True)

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
        self.b_side.set_visible(True)
        self.switch.set_visible(it is not None)
        self.side.set_visible_child_name("chapters" if it is not None else "pages")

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
        return lo - lo % self.stride()

    def stride(self) -> int:
        """How many pages stand beside each other."""
        return 2 if self.pair else 1

    def arrange(self):
        """Put the pages into the column, one or two in each row."""
        while c := self.column.get_first_child():
            self.column.remove(c)
        for s in self.sheets:
            if s.get_parent() is not None:
                s.get_parent().remove(s)
        n = self.stride()
        for i in range(0, len(self.sheets), n):
            self.column.append(self.sheets[i] if n == 1 else box(*self.sheets[i:i + n], spacing=self.GAP, halign=Gtk.Align.CENTER))

    def go(self, index: int, y: float = 0):
        if self.sheets:
            index = max(0, min(len(self.sheets) - 1, index))
            self.scroll.get_vadjustment().set_value(self.top(index) + y - 8)

    def go_dest(self, dest):
        if dest.type == Poppler.DestType.NAMED:
            dest = self.doc.find_dest(dest.named_dest)
        if dest is not None and dest.page_num > 0:
            s = self.sheets[min(dest.page_num, len(self.sheets)) - 1]
            self.go(s.index, s.shown_y(0, s.h - dest.top) * self.zoom if dest.change_top and dest.top else 0)

    def moved(self):
        if self.sheets:
            now = self.current()
            if not self.at.has_focus() and not self.at.get_state_flags() & Gtk.StateFlags.FOCUS_WITHIN:
                self.at.set_text(str(now + 1))
            if self.pages.get_selected() != now and now < self.pages.get_n_items():
                self.pages.set_selected(now)
                if self.split.get_show_sidebar():
                    self.small.scroll_to(now, Gtk.ListScrollFlags.NONE, None)
            if now != self.seen:                             # not for every step of the wheel: a book has a thousand pages
                self.seen = now
                for s in self.sheets:
                    if (s.picture or s.asked) and not self.near(s.index):
                        s.picture = s.asked = None
            for i in (now - 1, now + self.stride() + 1, now + self.stride()):       # what comes next is painted before it is in view
                if 0 <= i < len(self.sheets):
                    self.sheets[i].ask(self.zoom * dots(self.sheets[i]))

    def near(self, index: int) -> bool:
        return abs(index - self.current()) <= 6

    def wheel(self, c, _dx, dy) -> bool:
        if self.doc and c.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            self.set_zoom(self.zoom * (1.1 if dy < 0 else 1 / 1.1))
            return True
        return False

    def set_zoom(self, z: float, fit: str | None = None):
        if not self.sheets:
            return
        z = max(0.2, min(5.0, z))
        if self.aim is None:
            page = self.current()
            self.aim = page, (self.scroll.get_vadjustment().get_value() - self.top(page)) / max(1, self.sheets[page].height * self.zoom)
        self.fit, self.zoom = fit, z
        self.tops, y = [], self.GAP
        for i in range(0, len(self.sheets), self.stride()):
            row = self.sheets[i:i + self.stride()]
            for s in row:
                s.resize()
                self.tops.append(y)
            y += max(round(s.height * z) for s in row) + self.GAP
        GLib.timeout_add(60, self.settle)

    def settle(self) -> bool:
        if self.aim is None or not self.sheets:
            return False
        page, part = self.aim
        adj, goal = self.scroll.get_vadjustment(), self.top(self.aim[0]) + part * self.sheets[page].height * self.zoom
        total = self.tops[-1] + max(round(s.height * self.zoom) for s in self.sheets[-1 - (len(self.sheets) - 1) % self.stride():]) + self.GAP
        if abs(adj.get_upper() - max(total, adj.get_page_size())) > 4:
            return True                                 # not laid out yet: look again
        self.aim = None
        adj.set_value(goal)
        return False

    def refit(self, asked: bool = False):
        """Make the pages as large as the window lets them be, after it changed or when that was asked for."""
        if not self.sheets or self.fit is None:
            return False
        if self.scroll.get_width() <= 60:
            return asked                                # the window isn't there yet
        n = self.stride()
        wide = (self.scroll.get_width() - 44 - (n - 1) * self.GAP) / (n * max(s.width for s in self.sheets))
        z = min(2.4, wide) if self.fit == "width" else min(wide, (self.scroll.get_height() - 2 * self.GAP) / max(s.height for s in self.sheets))
        if asked or abs(z - self.zoom) > 0.01:
            self.set_zoom(z, self.fit)
        return False

    def fit_to(self, what: str):
        self.fit = what
        self.refit(True)

    def keep_place(self):
        """Note the page in view before the pages change their shape; it is in view again afterwards."""
        if self.sheets and self.aim is None:
            self.aim = self.current(), -8 / max(1, self.sheets[self.current()].height)

    def rotate(self, by: int):
        if self.sheets:
            self.keep_place()
            self.turn = (self.turn + by) % 4
            self.reshape()
            self.small_again()

    def set_pair(self, on: bool):
        self.a_pair.set_state(GLib.Variant("b", on))
        if self.sheets:
            self.keep_place()
        self.pair = on
        if self.sheets:
            self.arrange()
            self.reshape()

    def reshape(self):
        if self.fit:
            self.refit(True)
        else:
            self.set_zoom(self.zoom)

    def set_paper(self, name: str):
        self.paper = name
        self.a_paper.set_state(GLib.Variant("s", name))
        for s in self.sheets:
            s.queue_draw()
        self.small_again()

    def present(self, page: int):
        """The document on the whole screen, one page at a time, as in a talk."""
        if self.sheets:
            Slides(self, self.doc, page, self.turn, lambda n: self.go(n))

    # -- marks, copies, paper ----------------------------------------------------------------------------------
    def highlight(self):
        s = self.selected
        if s is None or not s.text():
            return self.toast("Select some text first")
        quads, around = [], None
        for r in s.lines():
            q = Poppler.Quadrilateral()
            for name, x, y in (("p1", r.x, r.y), ("p2", r.x + r.width, r.y), ("p3", r.x, r.y + r.height), ("p4", r.x + r.width, r.y + r.height)):
                p = Poppler.Point()
                p.x, p.y = x, s.h - y
                setattr(q, name, p)
            quads.append(q)
            around = (min(r.x, around[0]), min(r.y, around[1]), max(r.x + r.width, around[2]), max(r.y + r.height, around[3])) if around else (r.x, r.y, r.x + r.width, r.y + r.height)
        area = Poppler.Rectangle()
        area.x1, area.y1, area.x2, area.y2 = around[0], s.h - around[3], around[2], s.h - around[1]
        note = Poppler.AnnotTextMarkup.new_highlight(self.doc, area, quads)
        c = Poppler.Color()
        c.red, c.green, c.blue = (round(v * 65535) for v in MARK)
        note.set_color(c)
        s.page.add_annot(note)
        self.marked(s, 1)

        def undo():
            s.page.remove_annot(note)
            self.marked(s, -1)
        self.toast("Highlighted. Save the document to keep it.", "Undo", undo)

    def marked(self, sheet, by: int):
        self.marks += by
        self.unselect()
        sheet.picture = sheet.asked = None
        sheet.changed += by                      # the painter's own document doesn't have it
        sheet.queue_draw()
        w = self.get_active_window()
        if w is not None:
            name = self.doc.get_title() or self.path.name
            w.set_title(f"• {name}" if self.marks else name)

    def write(self, target: Path):
        """The document with its marks, whole or not at all: it is written beside the target and put in its place."""
        part = target.with_name(f".{target.name}.part")
        try:
            self.doc.save(Gio.File.new_for_path(str(part)).get_uri())
            if target.exists():
                os.chmod(part, target.stat().st_mode & 0o777)
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)

    def save(self) -> bool:
        if self.doc is None or not self.marks:
            return True
        try:
            self.write(self.path)
        except (GLib.Error, OSError) as e:
            self.error("The document wasn't saved", e)
            return False
        self.marks = 0
        self.marked(self.sheets[self.current()], 0)
        self.toast("Saved")
        return True

    def save_copy(self):
        if self.doc is None:
            return
        d = Gtk.FileDialog(title="Save a copy", initial_name=f"{self.path.stem} (copy).pdf", initial_folder=Gio.File.new_for_path(str(self.path.parent)))

        def chosen(dialog, res):
            try:
                target = Path(dialog.save_finish(res).get_path())
            except GLib.Error:
                return                                  # nothing was chosen
            try:
                self.write(target)
            except (GLib.Error, OSError) as e:
                return self.error("The copy wasn't saved", e)
            self.toast(f"Saved as {target.name}")
        d.save(self.get_active_window(), None, chosen)

    def ask_save(self, then):
        d = Adw.AlertDialog(heading="Keep the highlights?", body=f"{self.path.name} has highlights that aren't saved yet.", close_response="cancel", default_response="save")
        for name, text in (("cancel", "Cancel"), ("drop", "Discard"), ("save", "Save")):
            d.add_response(name, text)
        d.set_response_appearance("drop", Adw.ResponseAppearance.DESTRUCTIVE)
        d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)

        def answer(_d, r):
            if r == "drop":
                self.marks = 0
            if r == "drop" or r == "save" and self.save():
                then()
        d.connect("response", answer)
        d.present(self.get_active_window())

    def closing(self, w) -> bool:
        if self.marks:
            self.ask_save(w.close)
            return True
        self.remember()
        return False

    def print(self):
        if self.doc is None:
            return
        op = Gtk.PrintOperation(n_pages=len(self.sheets), current_page=self.current(), job_name=self.path.name, unit=Gtk.Unit.POINTS, use_full_page=True, embed_page_setup=True, show_progress=True)

        def page(_op, ctx, n):
            s, cr = self.sheets[n], ctx.get_cairo_context()
            w, h, across = ctx.get_width(), ctx.get_height(), self.turn % 2 != 0
            on = self.turn if (s.width > s.height) == (w > h) or s.width == s.height else (self.turn + (3 if across else 1)) % 4       # a wide page goes along the long side of the paper
            pw, ph = (s.h, s.w) if on % 2 else (s.w, s.h)
            k = min(w / pw, h / ph)
            cr.translate((w - pw * k) / 2, (h - ph * k) / 2)
            cr.scale(k, k)
            turned(cr, on, s.w, s.h)
            s.page.render_for_printing(cr)
        op.connect("draw-page", page)
        try:
            op.run(Gtk.PrintOperationAction.PRINT_DIALOG, self.get_active_window())
        except GLib.Error as e:
            self.error("The document wasn't printed", e)

    def open_with(self):
        if self.path is None:
            return
        d = Adw.Dialog(title="Open with", content_width=430)
        view = Adw.ToolbarView(content=Chooser(Gio.File.new_for_path(str(self.path)), "application/pdf", d.close, lambda e: self.error("Couldn't start the application", e)))
        view.add_top_bar(Adw.HeaderBar())
        d.set_child(view)
        d.present(self.get_active_window())

    def show_file(self):
        if self.path is not None:
            Gio.AppInfo.launch_default_for_uri(self.path.parent.as_uri(), None)

    def properties(self):
        if self.doc is None:
            return
        doc, group = self.doc, Adw.PreferencesGroup()

        def row(title, value):
            if value:
                group.add(Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(str(value)), subtitle_selectable=True, css_classes=["property"]))
        s, made, changed = self.sheets[self.current()], doc.get_creation_date_time(), doc.get_modification_date_time()
        row("File", self.path.name)
        row("Folder", self.path.parent)
        row("Title", doc.get_title())
        row("Author", doc.get_author())
        row("Subject", doc.get_subject())
        row("Keywords", doc.get_keywords())
        row("Pages", len(self.sheets))
        row("Size of this page", f"{s.w / 72 * 25.4:.0f} × {s.h / 72 * 25.4:.0f} mm")
        row("Size of the file", GLib.format_size(self.path.stat().st_size) if self.path.exists() else "")
        row("Created", made and made.to_local().format("%-d %B %Y, %H:%M"))
        row("Changed", changed and changed.to_local().format("%-d %B %Y, %H:%M"))
        row("Made with", doc.get_creator() or doc.get_producer())
        row("Version", doc.get_pdf_version_string())
        d = Adw.Dialog(title="Properties", content_width=440)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box(group, vertical=True, margin_top=6, margin_bottom=18, margin_start=18, margin_end=18), propagate_natural_height=True, max_content_height=560))
        view.add_top_bar(Adw.HeaderBar())
        d.set_child(view)
        d.present(self.get_active_window())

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
        r = s.hits[self.hit[1]]
        self.go(s.index, s.shown_y(r.x1, s.h - r.y2) * self.zoom - self.scroll.get_height() / 3)
        for x in self.sheets:
            if x.hits:
                x.queue_draw()


def main() -> int:
    return Reader().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
