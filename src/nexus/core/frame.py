"""The window of an application that has places to go to: Settings, the Store, Files.

The template decides what the places look like and where they are (nexus.core.forms, "nav"):

    side, bubbles, blocks, fade    a list at the side; the style sheets make of it a blue rail, glass bubbles, standing keys, a black panel
    capsule                        one capsule of words above the page
    tabs                           search, words and the account in one row above the page
    rail                           pictures with their names under them, at the side
    foot                           a bar of round keys that floats at the foot of the window
    tray                           a list in a sunken tray: a round key with a card behind it for every place
    slabs                          a list of thick slabs, each with a tab that sticks out behind it
    pads                           round keys side by side, with their names under them; the chosen one is pressed in
    rooms                          a large title, and the places as chips under it
    lens                           a row of glass lenses above the page; the chosen one opens and shows its name

The parts of the application (page, header, search field, account) are handed in once. They are taken along when the template changes."""
from __future__ import annotations

from . import forms, ui
from .ui import Adw, GLib, Gtk, Pango, box, label

LISTS = ("side", "bubbles", "blocks", "fade", "tray", "slabs")


class Strip(Gtk.Box):
    """Keys of which one is chosen. `show` says what is on them: "text", "icon", "both", or "stack" (the name under the picture).
    `across` puts them in rows of that many."""

    def __init__(self, picked, show: str = "text", vertical: bool = False, css=(), spacing: int = 4, across: int = 0):
        super().__init__(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing, css_classes=["strip", f"strip-{show}", *css])
        self.picked, self.show, self.keys, self.busy, self.across = picked, show, {}, False, across

    def fill(self, items, extras=None):
        ui.clear(self)
        self.keys, first = {}, None
        if self.across:
            grid = Gtk.Grid(column_homogeneous=True, column_spacing=self.get_spacing(), row_spacing=self.get_spacing(), hexpand=True)
            self.append(grid)
        for n, (ident, title, icon) in enumerate(items):
            image, name = Gtk.Image(icon_name=icon), label(title, "strip-name", ellipsize=Pango.EllipsizeMode.END if self.show == "stack" else Pango.EllipsizeMode.NONE)
            badge = label("", "badge", visible=False, valign=Gtk.Align.CENTER)
            if self.show == "stack":
                name.set_xalign(0.5)
                name.set_max_width_chars(10)
                image.set_halign(Gtk.Align.CENTER)        # a round key stays round over a long name
                face = box(image, name, vertical=True, spacing=4, halign=Gtk.Align.CENTER)
            else:
                face = box(*([] if self.show == "text" else [image]), *([] if self.show == "icon" else [name]), badge, spacing=9, halign=Gtk.Align.START if self.get_orientation() == Gtk.Orientation.VERTICAL and self.show == "both" else Gtk.Align.CENTER)
            if n and self.show == "text" and not self.has_css_class("chips"):
                self.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, css_classes=["strip-line"]))
            b = Gtk.ToggleButton(child=face, css_classes=["flat", "strip-key"], group=first, focus_on_click=False)
            b.badge, b.ident = badge, ident
            if self.show == "icon":
                b.set_tooltip_text(title)
            b.update_property([Gtk.AccessibleProperty.LABEL], [title])
            first = first or b
            b.connect("clicked", lambda b: self.press(b))
            self.keys[ident] = b
            more = extras[ident]() if extras and ident in extras else None
            if self.across:
                cell = b
                if self.has_css_class("lenses"):          # these stay round
                    b.set_halign(Gtk.Align.CENTER)
                if more:                                  # a small key at the corner of the large one
                    cell = Gtk.Overlay(child=b)
                    more.set_halign(Gtk.Align.END)
                    more.set_valign(Gtk.Align.START)
                    cell.add_overlay(more)
                grid.attach(cell, n % self.across, n // self.across, 1, 1)
                continue
            self.append(b)
            if more:
                self.append(more)

    def press(self, b):
        b.set_active(True)
        if not self.busy:
            self.picked(b.ident)

    def choose(self, ident):
        self.busy = True
        for k, b in self.keys.items():
            b.set_active(k == ident)
        self.busy = False

    def badge(self, ident, text: str):
        if ident in self.keys:
            self.keys[ident].badge.set_label(text)
            self.keys[ident].badge.set_visible(bool(text))


class Reel(Gtk.Box):
    """A row of keys that may be longer than its place: the wheel moves it, and an arrow shows at an end where there is more."""

    def __init__(self, strip: Strip):
        # what the template puts round the row belongs to the reel, so that it keeps its shape when the row is cut
        around = [c for c in ("capsule", "foot") if strip.has_css_class(c)]
        super().__init__(css_classes=["reel", *around])
        self.strip = strip
        self.view = Gtk.ScrolledWindow(child=strip, vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                       propagate_natural_width=True, propagate_natural_height=True, hexpand=True)
        self.at = self.view.get_hadjustment()
        self.less, self.more = (ui.button(icon, tip=tip, css=("flat", "reel-end"), click=lambda d=d: self.move(d))
                                for icon, tip, d in (("go-previous-symbolic", "Back", -1), ("go-next-symbolic", "More", 1)))
        for w in (self.less, self.view, self.more):
            self.append(w)
        for sig in ("changed", "value-changed"):
            self.at.connect(sig, lambda *_: GLib.idle_add(self.ends))
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self.wheel)
        self.view.add_controller(wheel)
        self.ends()

    def room(self) -> float:
        return self.at.get_upper() - self.at.get_page_size()

    def ends(self):
        long = self.room() > 1
        self.less.set_visible(long and self.at.get_value() > 1)
        self.more.set_visible(long and self.at.get_value() < self.room() - 1)
        return False

    def move(self, way: float):
        self.at.set_value(min(max(0, self.room()), max(0, self.at.get_value() + way * self.at.get_page_size() * 0.6)))

    def wheel(self, _c, dx, dy):
        if self.room() <= 1:
            return False
        self.at.set_value(min(self.room(), max(0, self.at.get_value() + (dx or dy) * 60)))
        return True


def slab(face: Gtk.Widget) -> Gtk.Widget:
    """A thick slab with the tab that sticks out behind it."""
    face.add_css_class("slab")
    face.set_hexpand(True)
    return box(face, box(Gtk.Image(icon_name="go-next-symbolic", pixel_size=12), css=("slab-tab",), valign=Gtk.Align.CENTER))


class List(Gtk.ListBox):
    """The same as a list, with an optional second line and headings."""

    def __init__(self, picked, css=()):
        super().__init__(css_classes=["set-rail", *css])
        self.rows = {}
        self.connect("row-activated", lambda _l, r: picked(r.ident))
        self.set_header_func(self.heading)

    @staticmethod
    def heading(row, before):
        wanted = row.section and (before is None or before.section != row.section)
        row.set_header(label(row.section, "section", margin_start=16, margin_top=12, margin_bottom=2) if wanted else None)

    def fill(self, items, about=None, sections=None, extras=None):
        ui.clear(self)
        self.rows = {}
        for ident, title, icon in items:
            words = [label(title, "set-area", ellipsize=Pango.EllipsizeMode.END)]
            if about and about.get(ident):
                words.append(label(about[ident], ("dim", "small", "about"), ellipsize=Pango.EllipsizeMode.END))
            badge = label("", "badge", visible=False, valign=Gtk.Align.CENTER)
            sign = box(Gtk.Image(icon_name=icon, pixel_size=18, halign=Gtk.Align.CENTER, hexpand=True), css=("sign",), valign=Gtk.Align.CENTER)
            sign.set_hexpand(False)
            face = box(sign, box(*words, vertical=True, valign=Gtk.Align.CENTER, hexpand=True), badge, *([extras[ident]()] if extras and ident in extras else []), spacing=12)
            row = Gtk.ListBoxRow(child=slab(face) if self.has_css_class("list-slabs") else face)
            row.ident, row.section, row.badge = ident, (sections or {}).get(ident, ""), badge
            row.update_property([Gtk.AccessibleProperty.LABEL], [title])
            self.rows[ident] = row
            self.append(row)

    def choose(self, ident):
        self.select_row(self.rows.get(ident)) if ident in self.rows else self.unselect_all()

    def badge(self, ident, text: str):
        if ident in self.rows:
            self.rows[ident].badge.set_label(text)
            self.rows[ident].badge.set_visible(bool(text))


class Frame(Adw.Bin):
    def __init__(self, app, title: str, page: Gtk.Widget, header: Gtk.Widget, picked, search: Gtk.Widget | None = None, foot: Gtk.Widget | None = None, wide: int = 250):
        super().__init__()
        self.app, self.title, self.picked, self.wide = app, title, picked, wide
        self.parts = {"page": page, "header": header, "search": search, "foot": foot}
        self.slots: list[tuple[Gtk.Box, Gtk.Widget]] = []
        self.items, self.about, self.sections, self.extras, self.badges, self.chosen = [], {}, {}, {}, {}, None
        self.split = self.nav = None
        self.build()
        self.due = 0
        app.settings.on_change(lambda key, _v: key == "appearance.template" and self.later())

    def later(self):
        def now():
            self.due = 0
            self.build()
            return False
        self.due = self.due or GLib.idle_add(now)

    # -- what the application says
    def set_items(self, items, about=None, sections=None, extras=None):
        """`items` are (ident, title, icon name); `extras` makes a button that belongs to an item, such as the one that ejects a drive."""
        self.items, self.about, self.sections, self.extras = list(items), about or {}, sections or {}, extras or {}
        self.fill()

    def choose(self, ident):
        self.chosen = ident
        self.nav.choose(ident)

    def badge(self, ident, text: str):
        self.badges[ident] = text
        self.nav.badge(ident, text)

    def show_page(self):
        """On a narrow window the list and the page take turns."""
        if isinstance(self.split, Adw.NavigationSplitView):
            self.split.set_show_content(True)

    # -- construction
    def slot(self, name: str, **props) -> Gtk.Box:
        w = self.parts[name]
        b = Gtk.Box(**props)
        if w is not None:
            b.append(w)
            self.slots.append((b, w))
        b.set_visible(w is not None)
        return b

    def fill(self):
        self.nav.fill(self.items, self.about, self.sections, self.extras) if isinstance(self.nav, List) else self.nav.fill(self.items, self.extras)
        for ident, text in self.badges.items():
            self.nav.badge(ident, text)
        self.nav.choose(self.chosen)

    def build(self):
        self.set_child(None)
        for slot, w in self.slots:
            slot.remove(w)
        self.slots, self.split = [], None
        self.form = forms.of(self.app.settings, "nav")
        for name in [c for c in self.get_css_classes() if c.startswith("nav-")]:
            self.remove_css_class(name)
        self.add_css_class(f"nav-{self.form}")
        page = self.slot("page", hexpand=True, vexpand=True)
        self.parts["page"].set_hexpand(True)
        header = self.slot("header")
        self.parts["header"].set_hexpand(True)
        self.set_child(getattr(self, f"as_{self.form}", self.as_list)(page, header))
        self.fill()

    def as_list(self, page, header):
        self.nav = List(self.picked, css=(f"list-{self.form}",))
        inner = box(self.slot("search", css_classes=["nav-search"]), Gtk.ScrolledWindow(child=self.nav, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True), self.slot("foot", css_classes=["nav-who"]), vertical=True)
        for name in ("search", "foot"):
            if self.parts[name] is not None:
                self.parts[name].set_hexpand(True)
        side = Adw.ToolbarView(content=inner, css_classes=["rail-pane"])
        side.add_top_bar(Adw.HeaderBar(title_widget=label(self.title, "heading", xalign=0.5)))
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(header)
        self.split = Adw.NavigationSplitView(sidebar=Adw.NavigationPage(child=side, title=self.title), content=Adw.NavigationPage(child=view, title=self.title),
                                             min_sidebar_width=self.wide, max_sidebar_width=self.wide + 20, sidebar_width_fraction=0.2)
        self.split.set_show_content(True)
        root = Adw.BreakpointBin(child=self.split, width_request=360, height_request=300)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 720sp"))
        narrow.add_setter(self.split, "collapsed", True)
        root.add_breakpoint(narrow)
        return root

    def as_capsule(self, page, header):
        self.nav = Strip(self.picked, "text", css=("capsule",))
        row = box(box(Reel(self.nav), halign=Gtk.Align.START, hexpand=True), self.slot("search", css_classes=["nav-search"]), self.slot("foot", css_classes=["nav-who"]), spacing=12, css=("nav-row",))
        return box(header, row, page, vertical=True)

    def as_tabs(self, page, header):
        self.nav = Strip(self.picked, "text", css=("tabs",))
        row = box(self.slot("search", css_classes=["nav-search"]), box(Reel(self.nav), halign=Gtk.Align.CENTER, hexpand=True), self.slot("foot", css_classes=["nav-who"]), spacing=12, css=("nav-row",))
        return box(header, row, page, vertical=True)

    def as_rail(self, page, header):
        self.nav = Strip(self.picked, "stack", vertical=True, css=("rail",), spacing=6)
        side = box(self.slot("foot", css_classes=["nav-who"], halign=Gtk.Align.CENTER), Gtk.ScrolledWindow(child=self.nav, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL, vexpand=True), vertical=True, css=("nav-spine",))
        side.set_size_request(104, -1)
        side.set_hexpand(False)                          # a slot that was wide in another form would pull the rail with it
        return Gtk.WindowHandle(child=box(side, box(header, box(self.slot("search", css_classes=["nav-search"], hexpand=True), css=("nav-row",)), page, vertical=True, hexpand=True)))

    def as_foot(self, page, header):
        self.nav = Strip(self.picked, "both", css=("foot",), spacing=6)
        row = box(self.slot("foot", css_classes=["nav-who"], hexpand=True), self.slot("search", css_classes=["nav-search"]), spacing=12, css=("nav-row",))
        bar = box(Reel(self.nav), halign=Gtk.Align.CENTER, css=("nav-dock",))
        return box(header, row, page, bar, vertical=True)

    def as_pads(self, page, header):
        self.nav = Strip(self.picked, "stack", css=("pads",), spacing=2, across=2)
        side = box(self.slot("search", css_classes=["nav-search"]), Gtk.ScrolledWindow(child=self.nav, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL, vexpand=True),
                   self.slot("foot", css_classes=["nav-who"]), vertical=True, css=("pad-plate",))
        side.set_size_request(216, -1)
        side.set_hexpand(False)
        return Gtk.WindowHandle(child=box(side, box(header, page, vertical=True, hexpand=True)))

    def as_rooms(self, page, header):
        self.nav = Strip(self.picked, "text", css=("chips",), spacing=8)
        name = label(self.title, "rooms-title", valign=Gtk.Align.CENTER)
        row = box(name, box(hexpand=True), self.slot("search", css_classes=["nav-search"], valign=Gtk.Align.CENTER), self.slot("foot", css_classes=["nav-who"], valign=Gtk.Align.CENTER), spacing=12, css=("nav-row",))
        return box(header, row, box(Reel(self.nav), css=("chip-row",)), page, vertical=True)

    def as_lens(self, page, header):
        self.nav = Strip(self.picked, "both", css=("lenses",), spacing=10)
        row = box(self.slot("foot", css_classes=["nav-who"], valign=Gtk.Align.CENTER), box(Reel(self.nav), halign=Gtk.Align.CENTER, hexpand=True), self.slot("search", css_classes=["nav-search"], valign=Gtk.Align.CENTER), spacing=12, css=("nav-row",))
        return box(header, row, page, vertical=True)
