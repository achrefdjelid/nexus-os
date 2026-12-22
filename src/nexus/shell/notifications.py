"""Notification server (org.freedesktop.Notifications), pop-ups, and the notification centre."""
from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass, field

from ..core import calendar, motion, ui
from ..core.ui import Gdk, Gio, GLib, GObject, Gtk, Pango, box, button, label
from . import glass
from .layer import EDGES, Layer, Overlay, attach

XML = """<node><interface name="org.freedesktop.Notifications">
  <method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
    <arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
  <method name="CloseNotification"><arg type="u" direction="in"/></method>
  <method name="GetCapabilities"><arg type="as" direction="out"/></method>
  <method name="GetServerInformation"><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/></method>
  <signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
  <signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
</interface></node>"""
EXPIRED, DISMISSED, CLOSED = 1, 2, 3
LIMIT = 100


def raw_texture(image: tuple) -> Gdk.Texture | None:
    """Convert the spec's raw image structure (width, height, rowstride, alpha, bits, channels, data), checking its sizes."""
    w, h, stride, alpha, bits, channels, data = image
    if bits != 8 or channels != (4 if alpha else 3) or not (0 < w <= 1024 and 0 < h <= 1024) or stride < w * channels \
            or len(data) < stride * (h - 1) + w * channels:
        return None
    fmt = Gdk.MemoryFormat.R8G8B8A8 if alpha else Gdk.MemoryFormat.R8G8B8
    raw = bytes(data).ljust(stride * h, b"\0")
    return Gdk.MemoryTexture.new(w, h, fmt, GLib.Bytes.new(raw), stride)


def plain(body: str) -> str:
    """Notification bodies may contain simple markup. Show the text only; never render untrusted markup."""
    return html.unescape(re.sub(r"<[^<>]{0,200}>", "", body))[:2000].strip()


@dataclass
class Note:
    id: int
    app: str
    icon: str
    title: str
    body: str
    actions: list[tuple[str, str]]
    urgency: int
    transient: bool
    timeout: int
    image: tuple | None = None
    created: float = field(default_factory=time.time)
    desktop: str = ""
    run: dict = field(default_factory=dict)      # what the buttons of the shell's own notifications do


class Notifications(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, shell):
        super().__init__()
        self.shell, self.history, self.bus, self.next = shell, [], None, 1
        self.popups: Popups | None = None
        Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.Notifications", Gio.BusNameOwnerFlags.REPLACE, self.acquired, None, None)

    def acquired(self, bus, _n):
        self.bus = bus
        bus.register_object("/org/freedesktop/Notifications", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], self.called, None, None)

    def called(self, _b, _sender, _p, _i, method, params, inv):
        if method == "Notify":
            app, replaces, icon, title, body, actions, hints, timeout = params.unpack()
            image = hints.get("image-data") or hints.get("image_data") or hints.get("icon_data")
            note = Note(replaces if any(n.id == replaces for n in self.history) else self.next, app[:100],
                        str(hints.get("image-path") or icon), title[:300], plain(body),
                        list(zip(actions[::2], actions[1::2]))[:6], int(hints.get("urgency", 1)), bool(hints.get("transient")), timeout,
                        image, desktop=str(hints.get("desktop-entry", "")))
            self.next = max(self.next, note.id) + 1
            inv.return_value(GLib.Variant("(u)", (note.id,)))
            self.show(note)
        elif method == "CloseNotification":
            inv.return_value(None)
            self.close(params.unpack()[0], CLOSED)
        elif method == "GetCapabilities":
            inv.return_value(GLib.Variant("(as)", (["actions", "body", "icon-static", "persistence"],)))
        else:
            inv.return_value(GLib.Variant("(ssss)", ("nexus-shell", "Ashref OS", "1.0", "1.2")))

    def show(self, note: Note):
        self.history = ([note] + [n for n in self.history if n.id != note.id])[:LIMIT]
        if self.popups is None:
            self.popups = Popups(self)
        centre = self.shell.panels.get("center")
        if (note.urgency == 2 or not self.shell.settings.get("notifications.dnd")) and not (centre and centre.is_open()):
            self.popups.add(note)
        self.emit("changed")

    def post(self, title: str, body: str = "", icon: str = "nexus-mark-symbolic", urgency: int = 1, timeout: int = -1, actions: tuple = ()) -> int:
        """Notification from the shell itself. `actions` are (text, function) pairs; a click on the notification runs the first."""
        note = Note(self.next, "Ashref OS", icon, title, body, [(text, text) for text, _f in actions], urgency, False, timeout, run=dict(actions))
        self.next += 1
        self.show(note)
        return note.id

    def close(self, ident: int, reason: int):
        if not any(n.id == ident for n in self.history):
            return
        self.history = [n for n in self.history if n.id != ident]
        if self.popups:
            self.popups.drop(ident)
        self._signal("NotificationClosed", "(uu)", ident, reason)
        self.emit("changed")

    def expire(self, note: Note):
        self.popups.drop(note.id)
        if note.transient:
            self.close(note.id, EXPIRED)

    def invoke(self, note: Note, action: str):
        if action in note.run:
            self.close(note.id, DISMISSED)
            note.run[action]()
            return
        self._signal("ActionInvoked", "(us)", note.id, action)
        self.close(note.id, DISMISSED)

    def activate(self, note: Note):
        if note.run:
            self.invoke(note, next(iter(note.run)))
        elif any(a == "default" for a, _ in note.actions):
            self.invoke(note, "default")
        else:
            app = note.desktop or note.app
            view = next((v for v in self.shell.windows.views.values() if v["app-id"].lower() == app.lower()), None)
            if view:
                self.shell.windows.activate(view["id"])
            self.close(note.id, DISMISSED)

    def clear(self):
        for n in list(self.history):
            self.close(n.id, DISMISSED)

    def _signal(self, name, sig, *args):
        if self.bus:
            self.bus.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", name, GLib.Variant(sig, args))

    def row(self, note: Note, popup: bool) -> Gtk.Widget:
        if note.image and len(note.image) == 7:
            pic = raw_texture(note.image)
            image = Gtk.Image(paintable=pic, pixel_size=36) if pic else Gtk.Image(icon_name="dialog-information-symbolic", pixel_size=24)
        elif note.icon.startswith(("/", "file://")):
            image = Gtk.Image(file=note.icon.removeprefix("file://"), pixel_size=36)
        elif note.icon:
            image = Gtk.Image(icon_name=note.icon, pixel_size=24 if note.icon.endswith("symbolic") else 32)
        else:
            image = Gtk.Image(gicon=ui.icon_for(note.desktop or note.app), pixel_size=32)
        image.set_valign(Gtk.Align.START)
        top = box(label(note.app or "Application", ("dim", "small"), hexpand=True, ellipsize=Pango.EllipsizeMode.END),
                  label(time.strftime("%H:%M", time.localtime(note.created)), ("dim", "small")),
                  button("window-close-symbolic", tip="Dismiss", click=lambda: self.close(note.id, DISMISSED), css=("flat", "circular", "nx-x")), spacing=8)
        text = box(top, label(note.title, "nt", wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END), vertical=True, spacing=2, hexpand=True)
        if note.body:
            text.append(label(note.body, "nb", wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=3 if popup else 6, ellipsize=Pango.EllipsizeMode.END, max_width_chars=38))
        acts = [(a, t) for a, t in note.actions if a != "default" and t]
        if acts:
            text.append(box(*[button(label=t[:40], click=lambda a=a: self.invoke(note, a), css=("small",)) for a, t in acts[:3]], spacing=6, margin_top=6))
        row = box(image, text, spacing=12, css=("nx-note",) + (("urgent",) if note.urgency == 2 else ()))
        g = Gtk.GestureClick()
        g.connect("released", lambda *_: self.activate(note))
        row.add_controller(g)
        return row


class Popups(Gtk.Window):
    def __init__(self, owner: Notifications):
        super().__init__(application=owner.shell, css_classes=["nx-popups"], resizable=False)
        self.owner, self.cards, self.timers, self.monitor, self.right = owner, {}, {}, None, 0
        self.top = 2
        attach(self, "overlay", "top right", "notifications")
        self.col = box(vertical=True, spacing=2, margin_start=18, margin_end=14, margin_top=6, margin_bottom=22)   # room for the cards' shadows
        self.col.set_size_request(380, -1)
        self.set_child(self.col)

    def place(self):
        """On the main display, in the top right corner, clear of the taskbar wherever that is."""
        self.monitor = self.owner.shell.main_monitor()
        room = self.owner.shell.insets(self.monitor)
        self.top, self.right = room["top"] + 2, room["end"]
        if self.monitor is not None:
            Layer.set_monitor(self, self.monitor)
        Layer.set_margin(self, EDGES["top"], self.top)
        Layer.set_margin(self, EDGES["right"], self.right)

    def add(self, note: Note):
        self.drop(note.id)
        if not self.cards:
            self.place()
        card = glass.Pane("nx-card", "from-right", "popup", monitor=self.monitor, origin=self.origin)
        card.add_tick_callback(lambda w, _c: w.add_css_class("shown") or False)
        card.append(self.owner.row(note, True))
        self.cards[note.id] = card
        self.col.prepend(card)
        for old in list(self.cards)[:-4]:
            self.drop(old)
        if note.urgency < 2 and note.timeout != 0:
            ms = max(2000, min(note.timeout, 20000)) if note.timeout > 0 else 6000
            self.timers[note.id] = GLib.timeout_add(ms, self._expire, note)
        self.set_visible(True)

    def origin(self) -> tuple[int, int]:
        m = self.monitor
        return (m.get_geometry().width - self.get_width() - self.right if m else 0), self.top

    def clear(self):
        """Hide every popup; the notifications stay in the centre."""
        for ident in list(self.cards):
            self.drop(ident)

    def _expire(self, note):
        self.timers.pop(note.id, None)
        self.owner.expire(note)
        return False

    def drop(self, ident: int):
        if t := self.timers.pop(ident, None):
            GLib.source_remove(t)
        if card := self.cards.pop(ident, None):
            s = self.owner.shell.settings
            card.add_css_class("leaving")
            card.remove_css_class("shown")
            if motion.on(s, "notifications") and self.get_mapped():
                GLib.timeout_add(motion.ms(s, 210), self.gone, card)
            else:
                self.gone(card)

    def gone(self, card) -> bool:
        if card.get_parent() is self.col:
            self.col.remove(card)
        if not self.col.get_first_child():
            self.set_visible(False)
        return False


class Center(Overlay):
    """Calendar with today's events, and past notifications."""
    kind = "center"

    def __init__(self, shell):
        super().__init__(shell)
        self.month = Gtk.Calendar(css_classes=["nx-cal"])
        self.month.connect("day-selected", lambda *_: self.load_events())
        self.agenda = box(vertical=True, spacing=4)
        self.list = box(vertical=True, spacing=8)
        self.dnd = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.dnd.connect("notify::active", lambda s, _p: shell.settings.get("notifications.dnd") != s.get_active()
                         and shell.settings.set("notifications.dnd", s.get_active()))
        self.wipe = button(label="Clear all", click=shell.notifications.clear, css=("flat", "small"))
        head = box(label("Notifications", "section", hexpand=True), self.wipe, spacing=8)
        self.card.append(Gtk.ScrolledWindow(child=self.list, propagate_natural_height=True, max_content_height=420, hscrollbar_policy=Gtk.PolicyType.NEVER, css_classes=["pad"]))
        self.card.prepend(box(head, css=("pad-top",), vertical=True))
        self.card.append(box(box(label("Do not disturb", hexpand=True), self.dnd), self.month, self.agenda, vertical=True, spacing=10, css=("pad", "topline")))
        self.card.set_size_request(400, -1)
        shell.notifications.connect("changed", lambda *_: self.is_open() and self.load())

    def refresh(self):
        self.place("end")
        self.dnd.set_active(self.shell.settings.get("notifications.dnd"))
        if self.shell.notifications.popups:  # the same notifications are listed here
            self.shell.notifications.popups.clear()
        self.month.select_day(GLib.DateTime.new_now_local())
        self.load()
        self.load_events()

    def load(self):
        ui.clear(self.list)
        n = self.shell.notifications
        self.wipe.set_visible(bool(n.history))
        for note in n.history:
            self.list.append(n.row(note, False))
        if not n.history:
            self.list.append(label("You're all caught up.", "dim", xalign=0.5, margin_top=18, margin_bottom=18))

    def load_events(self):
        import datetime as dt
        ui.clear(self.agenda)
        d = self.month.get_date()
        day = dt.datetime(d.get_year(), d.get_month(), d.get_day_of_month())
        try:
            events = calendar.Calendar().between(day, day + dt.timedelta(days=1))
        except Exception:
            self.shell.log.exception("calendar")
            events = []
        for start, e in events[:4]:
            when = "All day" if e.all_day else f"{start:%H:%M}"
            self.agenda.append(box(label(when, ("dim", "small", "tnum"), width_chars=7), label(e.title, ellipsize=Pango.EllipsizeMode.END), spacing=8))
        if not events:
            self.agenda.append(label("No events on this day.", ("dim", "small")))
