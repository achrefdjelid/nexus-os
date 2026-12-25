"""The page with all applications: it slides up over the whole screen, with a search field above pages of large icons.

The nine-dot key beside the A opens it, three fingers pushed up on a touchpad (src/wayfire/swipe.cpp), and Super + Shift + A."""
from __future__ import annotations

from ..core import liquid, search, ui
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, Pango, box, button, label
from . import pins
from .launcher import Launcher
from .layer import Overlay

CELL, TALL, ICON = 158, 152, 84           # what an application takes up at the usual size, and its picture


def grid_size(width: int, height: int) -> tuple[int, int, float]:
    """(columns, rows, size) for a screen: at most seven by five, and smaller pictures where the screen is small."""
    k = max(0.66, min(1.25, height / 1000))
    return max(3, min(7, int(width * 0.84 // (CELL * k)))), max(2, min(5, int((height - 230 * k) // (TALL * k)))), k


class Apps(Overlay):
    kind = "apps"
    layer = "overlay"                     # above the bars, which it covers

    def __init__(self, shell):
        super().__init__(shell)
        self.root.rise = True
        self.known: list = []
        self.found: list = []
        self.flows: list = []
        self.size: tuple = ()
        self.laid, self.tiles = None, {}                  # what the pages show now, and the tiles by application
        self.entry = Gtk.Entry(placeholder_text="Search applications", css_classes=["nx-search"], primary_icon_name="system-search-symbolic", width_request=440, halign=Gtk.Align.CENTER)
        self.entry.connect("changed", lambda *_: self.show_apps())
        self.entry.connect("activate", lambda *_: self.found and self.entry.get_text().strip() and self.launch(self.found[0]))
        self.pages = Adw.Carousel(allow_scroll_wheel=True, allow_long_swipes=False, hexpand=True, vexpand=True, spacing=60)
        self.dots = Adw.CarouselIndicatorDots(carousel=self.pages, halign=Gtk.Align.CENTER)
        self.none = Adw.StatusPage(icon_name="system-search-symbolic", title="No application found", css_classes=["compact"])
        self.none.set_child(button(label="Look in the Store", css=("suggested-action", "pill"), click=self.to_store))
        self.none.get_child().set_halign(Gtk.Align.CENTER)
        self.stack = Gtk.Stack(vexpand=True)
        self.stack.add_named(self.pages, "pages")
        self.stack.add_named(self.none, "none")
        self.page = box(self.entry, self.stack, self.dots, vertical=True, css=("apps-page",))
        self.card.append(self.page)
        self.card.set_halign(Gtk.Align.FILL)
        self.card.set_valign(Gtk.Align.FILL)
        click = Gtk.GestureClick()
        click.connect("released", self.beside)
        self.card.add_controller(click)
        apps = Gio.AppInfoMonitor.get()
        self.hook = apps, apps.connect("changed", lambda *_: (ui.refresh_apps(), self.fill()))
        self.fill()

    apps, children = Launcher.apps, staticmethod(Launcher.children)
    tile_menu, to_desktop, to_store, launch = Launcher.tile_menu, Launcher.to_desktop, Launcher.to_store, Launcher.launch

    def dispose_panel(self):
        self.hook[0].disconnect(self.hook[1])
        ui.scrap(self)
        self.destroy()

    def beside(self, _g, _n, x, y):
        """A click next to the icons closes the page."""
        w = self.card.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w and w is not self.card:
            if isinstance(w, (Gtk.FlowBoxChild, Gtk.Editable, Gtk.Button, Adw.CarouselIndicatorDots)):
                return
            w = w.get_parent()
        self.close_panel()

    def fill(self):
        self.known = self.apps()
        self.laid, self.tiles = None, {}
        self.show_apps()

    def prepare(self, monitor):
        """Build the pages before anybody asks for them, so that they are there with the first push of the fingers."""
        self.fit(monitor.get_geometry())

    def refresh(self):
        self.fit(self.monitor.get_geometry() if self.monitor else None)
        if self.entry.get_text():
            self.entry.set_text("")
        elif self.pages.get_n_pages():
            self.pages.scroll_to(self.pages.get_nth_page(0), False)
        for flow in self.flows:
            flow.unselect_all()
        self.entry.grab_focus()

    def fit(self, geo):
        if geo and self.size != (geo.width, geo.height):
            self.size = geo.width, geo.height
            self.page.set_margin_top(round(geo.height * 0.055))
            self.page.set_margin_bottom(round(geo.height * 0.035))
            self.page.set_spacing(round(geo.height * 0.028))
            self.laid, self.tiles = None, {}
            self.show_apps()

    def matching(self, text: str) -> list:
        if not text:
            return self.known
        def points(a):
            more = " ".join(x for x in (a.get_description(), a.get_generic_name() if hasattr(a, "get_generic_name") else "", *(a.get_keywords() if hasattr(a, "get_keywords") else ())) if x)
            return search.score(text, a.get_display_name(), more)
        rated = sorted(((points(a), a) for a in self.known), key=lambda x: -x[0])
        return [a for p, a in rated if p > 0]

    def show_apps(self):
        if not self.size:                                 # it is filled when it opens and knows its screen
            return
        self.found = self.matching(self.entry.get_text().strip())
        names = [a.get_id() or a.get_name() for a in self.found]
        if self.laid == names:
            return
        self.laid = names
        for flow in self.flows:
            flow.remove_all()                             # the tiles are used again
        self.flows = []
        while self.pages.get_n_pages():
            self.pages.remove(self.pages.get_nth_page(0))
        across, down, k = grid_size(*self.size)
        for i in range(0, len(self.found), across * down):
            flow = liquid.Grid(max_children_per_line=across, min_children_per_line=across, homogeneous=True, valign=Gtk.Align.START, halign=Gtk.Align.CENTER,
                               selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True, row_spacing=2, column_spacing=6)
            flow.connect("child-activated", lambda _g, c: self.launch(c.info))
            for a in self.found[i:i + across * down]:
                key = a.get_id() or a.get_name()
                self.tiles[key] = self.tiles.get(key) or self.tile(a, k)
                flow.append(self.tiles[key])
            self.flows.append(flow)
            self.pages.append(box(flow, vertical=True, hexpand=True))
        self.dots.set_opacity(1 if self.pages.get_n_pages() > 1 else 0)
        self.stack.set_visible_child_name("pages" if self.found else "none")

    def tile(self, a, k: float) -> Gtk.FlowBoxChild:
        name = label(a.get_display_name(), xalign=0.5, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END, justify=Gtk.Justification.CENTER, max_width_chars=13, valign=Gtk.Align.START)
        face = box(Gtk.Image(gicon=a.get_icon() or Gio.ThemedIcon.new("application-x-executable"), pixel_size=round(ICON * k)), name, vertical=True, spacing=8, css=("tile",))
        face.set_size_request(round((CELL - 24) * k), round((TALL - 16) * k))
        child = Gtk.FlowBoxChild(child=face)
        child.info = a
        g = Gtk.GestureClick(button=3)
        g.connect("released", lambda *_: self.tile_menu(a, child))
        child.add_controller(g)
        if a.get_id():
            pins.draggable(child, self.shell, a.get_id(), "menu", began=self.step_aside, ended=lambda _landed: self.step_out())
        return child

    def now(self) -> dict:
        """For the tests: what is on the page, and where the first icon of the page in view lies."""
        n, at = self.pages.get_n_pages(), round(self.pages.get_position())
        first = self.pages.get_nth_page(at).get_first_child().get_child_at_index(0) if n else None
        ok, b = first.compute_bounds(self) if first else (False, None)
        return {"names": [a.get_display_name() for a in self.found], "pages": n, "at": at, "first": [round(b.get_x() + b.get_width() / 2), round(b.get_y() + b.get_height() / 2)] if ok else None}

    def turn(self, by: int) -> None:
        n = self.pages.get_n_pages()
        at = max(0, min(n - 1, round(self.pages.get_position()) + by))
        if n:
            self.pages.scroll_to(self.pages.get_nth_page(at), True)

    def on_key(self, c, key, code, state):
        typing = self.entry.has_focus() or (self.get_focus() is not None and self.get_focus().is_ancestor(self.entry))
        if key == Gdk.KEY_Escape and self.entry.get_text():
            self.entry.set_text("")
            self.entry.grab_focus()
            return True
        if key in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up) or typing and not self.entry.get_text() and key in (Gdk.KEY_Right, Gdk.KEY_Left):
            self.turn(1 if key in (Gdk.KEY_Page_Down, Gdk.KEY_Right) else -1)
            return True
        if typing and key == Gdk.KEY_Down and self.pages.get_n_pages():
            flow = self.pages.get_nth_page(round(self.pages.get_position())).get_first_child()
            if first := flow.get_child_at_index(0):
                flow.select_child(first)
                first.grab_focus()
            return True
        if not typing and (ch := Gdk.keyval_to_unicode(key)) > 32 and not state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK):
            self.entry.set_text(self.entry.get_text() + chr(ch))      # typing goes on in the field
            self.entry.grab_focus_without_selecting()
            self.entry.set_position(-1)
            return True
        return super().on_key(c, key, code, state)
