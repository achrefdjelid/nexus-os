"""The icons on the desktop: they lie on a grid, can be moved with the pointer, and are renamed where they are."""
from __future__ import annotations

from pathlib import Path

from ..core import places
from ..core.ui import Gdk, Gio, GLib, GObject, Gtk, Pango, box, label

TRASH_KEY = "/trash"                                     # not the name of any file: names have no slash


class Icon(Gtk.Box):
    """One file, folder or the trash."""
    def __init__(self, field, name: str, gicon: Gio.Icon, path: Path | None):
        pixels, width = places.SIZES[field.size]
        super().__init__(css_classes=["nx-icon", field.size], orientation=Gtk.Orientation.VERTICAL, spacing=4, focusable=True, width_request=width)
        self.field, self.path, self.name = field, path, name
        self.key = TRASH_KEY if path is None else path.name
        self.image = Gtk.Image(gicon=gicon, pixel_size=pixels, halign=Gtk.Align.CENTER)
        # One character is all the text asks for, so the name is as wide as the cell and never makes it wider.
        self.text = label(name, "di", xalign=0.5, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, natural_wrap_mode=Gtk.NaturalWrapMode.NONE, lines=2, ellipsize=Pango.EllipsizeMode.END,
                          justify=Gtk.Justification.CENTER, width_chars=1, max_width_chars=1, hexpand=True)
        self.append(self.image)
        self.append(self.text)
        self.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.entry = None
        press = Gtk.GestureClick(button=1)
        press.connect("pressed", self.pressed)
        press.connect("released", self.released)
        self.add_controller(press)

    def is_selected(self) -> bool:
        return bool(self.get_state_flags() & Gtk.StateFlags.SELECTED)

    def select(self, on: bool):
        (self.set_state_flags(Gtk.StateFlags.SELECTED, False) if on else self.unset_state_flags(Gtk.StateFlags.SELECTED))

    def pressed(self, gesture, count, _x, _y):
        if self.entry:
            return
        self.grab_focus()
        more = bool(gesture.get_current_event_state() & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK))
        if count == 2 and not more:
            self.field.emit("opened", self)
        elif more:
            self.select(not self.is_selected())
        elif not self.is_selected():                     # a press on one of several may be the start of moving them all
            self.field.only(self)

    def released(self, gesture, count, _x, _y):
        if count == 1 and not self.entry and not gesture.get_current_event_state() & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
            self.field.only(self)

    # -- a new name, typed in place of the old one
    def edit(self, done):
        """`done(text)` gets the new name; it is not called when nothing changed or Escape was pressed."""
        if self.entry:
            return
        e = self.entry = Gtk.Entry(text=self.name, css_classes=["di-edit"], width_chars=6, max_width_chars=6, xalign=0.5, hexpand=True)
        self.text.set_visible(False)
        self.append(e)

        def finish(keep: bool):
            if self.entry is not e:
                return
            self.entry = None
            text = e.get_text().strip()
            self.grab_focus()
            self.remove(e)
            self.text.set_visible(True)
            if keep and text and text != self.name:
                done(text)
            self.field.emit("named")
        e.connect("activate", lambda *_: finish(True))
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape and (finish(False), True)[1])
        e.add_controller(keys)
        inner = e.get_delegate()

        def left(*_):
            if not inner.has_focus():
                GLib.idle_add(lambda: finish(True) or False)
        e.grab_focus()
        stem = len(self.path.stem) if self.path and self.path.is_file() and self.path.suffix != ".desktop" else -1
        e.select_region(0, stem)
        GLib.timeout_add(250, lambda: self.entry is e and inner.connect("notify::has-focus", left) and False)       # not before the focus has arrived


class Field(Gtk.Widget):
    """All icons of one desktop."""
    __gsignals__ = {"opened": (GObject.SignalFlags.RUN_FIRST, None, (object,)), "named": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, settings):
        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.VISIBLE)
        self.settings, self.icons, self.now, self.area = settings, [], {}, (0, 0)
        self.grabbed: Icon | None = None                 # the icon that is being pulled, and where in it the pointer holds it
        self.hold = (0.0, 0.0)
        self.others = lambda: []                         # what else lies on the desktop: rectangles in the coordinates of this widget

    @property
    def size(self) -> str:
        return self.settings.get("desktop.icon_size")

    @property
    def cell(self) -> tuple[int, int]:
        return places.SIZES[self.size][1], places.height(self.size, self.settings.get("appearance.font_size") * self.settings.get("appearance.text_scale"))

    def grid(self) -> tuple[int, int]:
        w, h = self.area
        return max(1, w // self.cell[0]), max(1, h // self.cell[1])

    def do_size_allocate(self, width, height, baseline):
        if (width, height) != self.area:
            self.area = (width, height)
            self.arrange()
        w, h = self.cell
        for icon in self.icons:
            x, y = self.now.get(icon.key, (0, 0))
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = x * w, y * h, w, min(h, max(1, icon.measure(Gtk.Orientation.VERTICAL, w)[0]))
            icon.size_allocate(r, -1)

    def do_measure(self, _orientation, _for_size):
        for icon in self.icons:                          # GTK wants to have asked before it is given a place
            icon.measure(Gtk.Orientation.HORIZONTAL, -1)
        return 0, 0, -1, -1

    # -- contents
    def clear(self):
        for icon in self.icons:
            icon.unparent()
        self.icons = []

    def add(self, icon: Icon):
        self.icons.append(icon)
        icon.set_parent(self)

    def closed(self) -> set:
        return set().union(*(places.under(r, self.cell) for r in self.others()))

    def arrange(self):
        self.now = places.arrange([i.key for i in self.icons], places.cells(self.settings.get("desktop.places")), self.grid(), self.closed())

    def settle(self):
        """Lay every icon into its cell."""
        self.arrange()
        self.queue_allocate()

    def remember(self, now: dict):
        """Keep these places. Those of icons that are not shown at present stay as they were."""
        kept = places.cells(self.settings.get("desktop.places"))
        self.settings.set("desktop.places", {k: list(v) for k, v in {**kept, **now}.items()})
        self.settle()

    def shift(self, x: float, y: float):
        """The pulled icon was let go with the pointer at x, y; what is selected goes with it."""
        icon, self.grabbed = self.grabbed, None
        if icon is None or icon.key not in self.now:
            return
        w, h = self.cell
        at = self.now[icon.key]
        by = round((x - self.hold[0]) / w) - at[0], round((y - self.hold[1]) / h) - at[1]
        if by != (0, 0):
            self.remember(places.move(self.now, [i.key for i in (self.selected() if icon.is_selected() else [icon])], by, self.grid(), self.closed()))

    def expect(self, key: str, x: float, y: float):
        """An icon with this name is about to come: it belongs into the cell at x, y, if that is free."""
        if not self.settings.get("desktop.icons") or not getattr(self.get_root(), "primary", True):
            return                                       # it is not going to be seen here: only the main display shows the files
        columns, rows = self.grid()
        at = min(max(0, int(x // self.cell[0])), columns - 1), min(max(0, int(y // self.cell[1])), rows - 1)
        if key not in self.now and at not in self.now.values() and at not in self.closed():
            self.remember({**self.now, key: at})

    def renamed(self, old: str, new: str):
        """An icon with a new name stays where it is."""
        if self.settings.get("desktop.places") and old in self.now:
            kept = {**places.cells(self.settings.get("desktop.places")), **self.now, new: self.now[old]}
            self.settings.set("desktop.places", {k: list(v) for k, v in kept.items() if k != old})

    # -- selection
    def selected(self) -> list[Icon]:
        return [i for i in self.icons if i.is_selected()]

    def only(self, icon: Icon | None):
        for i in self.icons:
            i.select(i is icon)

    def all(self):
        for i in self.icons:
            i.select(True)

    def step(self, dx: int, dy: int):
        """The arrow keys go to the nearest icon in that direction."""
        chosen = self.selected()
        if not chosen:
            return self.icons and self.only(self.icons[0])
        x, y = self.now[chosen[-1].key]
        ahead = [(abs(b - y) * 3 + abs(a - x) if dx else abs(a - x) * 3 + abs(b - y), i) for i in self.icons
                 for a, b in [self.now[i.key]] if (a - x) * dx + (b - y) * dy > 0]
        if ahead:
            self.only(min(ahead, key=lambda t: t[0])[1])
            self.selected()[0].grab_focus()
