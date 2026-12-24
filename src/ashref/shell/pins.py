"""Applications that are carried with the pointer: out of the menu, from the desktop or along a bar, onto any of the bars.

A bar makes room where the icon would go. When it has no room left, the icon under the pointer gives up its place. An icon that is
let go away from every bar is taken off the bar it came from."""
from __future__ import annotations

from pathlib import Path

from gi.repository import Graphene

from ..core import ui
from ..core.ui import Gdk, Gio, GLib, GObject, Gtk

MIME = "application/x-ashref-carried"      # keeps other programs from taking it for text


class Carried(GObject.Object):
    __gtype_name__ = "AshrefCarried"

    def __init__(self, ident: str = "", source: str = ""):
        super().__init__()
        self.ident, self.source, self.landed = ident, source, ""


def provider(thing: Carried) -> Gdk.ContentProvider:
    return Gdk.ContentProvider.new_union([Gdk.ContentProvider.new_for_value(thing), Gdk.ContentProvider.new_for_bytes(MIME, GLib.Bytes.new(b"-"))])


def application(value) -> str:
    """The id of the application that was dropped; "" when it was something else."""
    if isinstance(value, Carried):
        return value.ident
    if isinstance(value, Gdk.FileList) and len(files := value.get_files()) == 1 and (path := files[0].get_path()) and path.endswith(".desktop"):
        if info := ui.find_app(Path(path).name):
            return info.get_id()
        try:                                     # a launcher under another name: the application with the same command
            own = Gio.DesktopAppInfo.new_from_filename(path)
        except TypeError:
            return ""
        if own:
            return next((a.get_id() for a in Gio.AppInfo.get_all() if a.get_id() and a.get_commandline() == own.get_commandline() and a.should_show()), "")
    return ""


def draggable(widget: Gtk.Widget, shell, ident: str, source: str, began=None, ended=None, size: int = 48) -> None:
    """Let `widget` be pulled away as the application `ident`. `ended` is told what took it: the name of a bar, "desktop" or ""."""
    drag, now = Gtk.DragSource(actions=Gdk.DragAction.COPY | Gdk.DragAction.MOVE), {"thing": None}

    def prepare(*_):
        now["thing"] = Carried(ident, source)
        return provider(now["thing"])

    def begin(d, _drag):
        info = ui.find_app(ident)
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        icon = theme.lookup_by_gicon(info.get_icon() if info and info.get_icon() else ui.icon_for(ident), size, widget.get_scale_factor(), Gtk.TextDirection.NONE, 0)
        d.set_icon(icon, size // 2, size // 2)
        shell.carry(True)
        if began:
            began()

    def end(*_):
        thing, now["thing"] = now["thing"], None
        if thing is not None:
            shell.carry(False)
            if ended:
                ended(thing.landed)
    drag.connect("prepare", prepare)
    drag.connect("drag-begin", begin)
    drag.connect("drag-cancel", lambda *_: True)          # it does not fly back: letting go of it somewhere has a meaning
    drag.connect("drag-end", end)
    widget.add_controller(drag)


class Landing:
    """Lets a bar take applications. `row` holds the icons, `entries()` names them in order as (id, widget), and `take(id, place, instead)`
    keeps the application at that place, or in the place of `instead`. `limit()` is the length the icons may take."""

    def __init__(self, surface: Gtk.Widget, row: Gtk.Box, upright: bool, name: str, entries, take, limit=None, size: int = 48):
        self.surface, self.row, self.upright, self.name, self.entries, self.take, self.limit = surface, row, upright, name, entries, take, limit
        self.gap = Gtk.Box(css_classes=["drop-gap", "upright" if upright else "level"], can_target=False)
        self.size, self.place, self.instead = size, None, None
        drop = Gtk.DropTarget(actions=Gdk.DragAction.COPY | Gdk.DragAction.MOVE, preload=True)
        drop.set_gtypes([Carried, Gdk.FileList])
        drop.connect("enter", self.moved)
        drop.connect("motion", self.moved)
        drop.connect("leave", lambda *_: self.close())
        drop.connect("drop", self.dropped)
        surface.add_controller(drop)
        self.drop = drop

    def wanted(self, value) -> str:
        ident = application(value)
        return "" if ident.startswith("place:") and self.name != "side" else ident      # an entry of the side panel that is no application

    def full(self) -> bool:
        return self.limit is not None and self.length() + self.size * 0.7 > self.limit()

    def length(self) -> float:
        """How much of the bar its icons take, without the gap."""
        return sum((w.get_height() if self.upright else w.get_width()) for _i, w in self.entries())

    def moved(self, _t, x, y):
        value = self.drop.get_value()
        ident = self.wanted(value)
        if value is not None and not ident:
            self.close()
            return Gdk.DragAction(0)
        ok, at = self.surface.compute_point(self.row, Graphene.Point().init(x, y))
        if not ok:
            return Gdk.DragAction(0)
        pointer = at.y if self.upright else at.x
        place, under, known, away = 0, None, False, 0.0
        for key, w in self.entries():
            ok, b = w.compute_bounds(self.row)
            if not ok:
                continue
            start, length = (b.get_y(), b.get_height()) if self.upright else (b.get_x(), b.get_width())
            if key == ident:
                known = True
                continue
            far = max(start - pointer, pointer - start - length, 0)
            if under is None or far < away:              # the closest one: between two icons a full bar takes the application too
                under, away = (key, w), far
            if pointer > start + length / 2:
                place += 1
        if under and not known and self.full():
            self.show_gap(None)
            self.swap(under)
        else:
            self.swap(None)
            self.show_gap(place, moving=known)
        return Gdk.DragAction.COPY if isinstance(value, Gdk.FileList) else Gdk.DragAction.MOVE

    def swap(self, under):
        if self.instead and (under is None or under[1] is not self.instead[1]):
            self.instead[1].remove_css_class("giving")
        self.instead = under
        if under:
            under[1].add_css_class("giving")

    def show_gap(self, place: int | None, moving: bool = False):
        if place == self.place:
            return
        self.place = place
        if place is None:
            if self.gap.get_parent():
                self.gap.remove_css_class("open")
            return
        others = [w for k, w in self.entries() if not w.has_css_class("lifted")]
        before = others[place - 1] if 0 < place <= len(others) else None
        if self.gap.get_parent() is None:
            self.row.append(self.gap)
        self.row.reorder_child_after(self.gap, before)
        self.gap.add_css_class("open")

    def close(self, at_once: bool = False):
        self.swap(None)
        self.place = None
        self.gap.remove_css_class("open")
        if at_once and self.gap.get_parent():
            self.row.remove(self.gap)

    def dropped(self, _t, value, x, y) -> bool:
        ident = self.wanted(value)
        if not ident:
            return False
        self.moved(_t, x, y)
        place, instead = self.place, self.instead[0] if self.instead else None
        self.close(at_once=True)
        if place is None and instead is None:
            return False
        if isinstance(value, Carried):
            value.landed = self.name
        self.take(ident, place or 0, instead)
        return True


def placed(have: list[str], ident: str, place: int, instead: str | None = None) -> list[str]:
    """The list with the application at that place among the others, or in the place of another one."""
    if instead is not None and instead in have and instead != ident:
        return [ident if i == instead else i for i in have if i != ident]
    rest = [i for i in have if i != ident]
    rest.insert(max(0, min(place, len(rest))), ident)
    return rest


def among(have: list[str], shown: list[str], ident: str, place: int, instead: str | None = None) -> list[str]:
    """The same for a bar that also shows running applications, which are not kept: `shown` is all of it, and `place` counts them too."""
    others = [i for i in shown if i != ident]
    if instead is not None and instead not in have:      # a running one does not give up its place: the new one goes before it
        place, instead = others.index(instead) if instead in others else len(others), None
    return placed(have, ident, sum(i in have for i in others[:place]), instead)
