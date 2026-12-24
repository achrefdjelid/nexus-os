"""The side panel of the studio arrangement: who is signed in, the places one goes to most, and how the system is doing.

It is a wide panel where the display has the room for it and a rail of icons where it has not. The entry of the application
that is in front is lit."""
from __future__ import annotations

from ..core import account, forms, liquid, ui
from ..core.ui import Gtk, Pango, box, label
from . import glass, pins
from .layer import attach
from .taskbar import popup_menu, quiet

WIDE, RAIL = 196, 66
GAP = 8
# (name, icon, what it starts, the id of the window it opens)
PLACES = (("System Hub", "go-home-symbolic", ["hub"], "org.ashrefos.Hub"), ("Files", "folder-symbolic", ["files"], "org.ashrefos.Files"),
          ("Network", "network-wireless-symbolic", ["settings", "--page=network"], ""), ("Terminal", "utilities-terminal-symbolic", ["terminal"], "org.ashrefos.Terminal"),
          ("Settings", "emblem-system-symbolic", ["settings"], "org.ashrefos.Settings"), ("Audio & Media", "folder-music-symbolic", ["media"], "org.ashrefos.Media"),
          ("Store", "ashref-bag-symbolic", ["store"], "org.ashrefos.Store"), ("Activity", "ashref-pulse-symbolic", ["monitor"], "org.ashrefos.Monitor"))


NAMES = {(ident or f"place:{name.lower()}"): (name, icon, argv, ident) for name, icon, argv, ident in PLACES}
USUAL = [(ident or f"place:{name.lower()}") for name, _icon, _argv, ident in PLACES]


def key_of(ident: str) -> str:
    """How an application is written in the setting side.places: the system's own ones without their ending, as in PLACES."""
    short = ident.removesuffix(".desktop")
    return short if short in NAMES else ident


def belongs(app_id: str, ident: str) -> bool:
    """Whether a window with this app-id is one of the application `ident`. Some windows go by another name than their launcher."""
    if not app_id or not ident:
        return False
    if app_id.lower().removesuffix(".desktop") == ident.lower().removesuffix(".desktop"):
        return True
    mine, its = ui.find_app(ident), ui.find_app(app_id)
    return bool(mine and its) and mine.get_id() == its.get_id()


class SidePanel(Gtk.Window):
    @staticmethod
    def shape(settings, monitor) -> str:
        """'wide', 'rail' or 'never' on this display."""
        how = settings.get("side.show")
        if how != "auto" or monitor is None:
            return how if how != "auto" else "wide"
        geo = monitor.get_geometry()
        return "wide" if geo.width >= 1500 and geo.height >= 800 else "rail"

    @classmethod
    def room(cls, settings, monitor) -> int:
        """The width the panel takes, with the gap at the edge of the screen; 0 without a panel."""
        return {"wide": WIDE + GAP, "rail": RAIL + GAP, "never": 0}[cls.shape(settings, monitor)]

    def __init__(self, shell, monitor):
        self.kind, self.form = self.shape(shell.settings, monitor), forms.of(shell.settings, "side")
        super().__init__(application=shell, css_classes=["nx-panel", "nx-side", self.kind, f"side-{self.form}"])
        self.shell, self.monitor = shell, monitor
        at = shell.settings.get("side.side")
        width = self.room(shell.settings, monitor)
        attach(self, "top", f"{at} top bottom", "side", monitor, exclusive=width + GAP, keyboard="demand")
        self.set_size_request(width, -1)
        # "pieces" and "bubbles" have no panel behind them: every part, or every key, floats by itself.
        self.apart = self.form in ("pieces", "bubbles")
        self.pane = glass.Pane("side-pane", monitor=monitor, plain=self.apart)
        self.pane.set_margin_top(0)
        self.pane.set_margin_bottom(GAP)
        (self.pane.set_margin_start if at == "left" else self.pane.set_margin_end)(GAP)
        self.set_child(self.pane)
        self.entries: list[tuple[str, Gtk.Widget]] = []       # the id that is carried, and the widget
        self.build()
        self.hooks = [(o, o.connect("changed", lambda *_, fn=fn: fn())) for o, fn in ((shell.windows, self.load_front), (shell.updates, self.load_state))]
        self.off = shell.settings.on_change(lambda key, _v: key == "side.places" and self.load_places())
        self.load_front()
        self.load_state()

    def dispose(self):
        self.off()
        for obj, h in self.hooks:
            obj.disconnect(h)
        self.destroy()

    # -- construction
    def build(self):
        wide = self.kind == "wide"
        self.who = Gtk.Button(css_classes=["side-who"], has_frame=False, focus_on_click=False, tooltip_text="Your account")
        self.who.connect("clicked", lambda *_: self.shell.settings_page("account"))
        self.load_account()
        self.places: list[tuple[str, Gtk.Button, str, Gtk.Widget]] = []       # name, button, the id of its window, what lies in the row
        self.rows = rows = liquid.Row(lambda: [b for _n, b, _i, _w in self.places], hover=True, chosen=lambda b: b.has_css_class("on"), vertical=True, spacing=4, css=("side-places",))
        scroller = Gtk.ScrolledWindow(child=rows, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL)
        self.pane.append(self.who)
        self.pane.append(scroller)
        self.state = label("", "side-dim", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        if wide:
            self.more = Gtk.Button(label="System overview", css_classes=["side-go"], focus_on_click=False)
            self.pane.append(box(Gtk.Image(icon_name="ashref-mark-symbolic", pixel_size=30), label(f"Ashref OS {self.shell.updates.running}", "side-title", xalign=0.5), self.state, self.more,
                                 vertical=True, spacing=3, css=("side-card",)))
        else:
            self.more = Gtk.Button(icon_name="system-shutdown-symbolic", css_classes=["side-place"], has_frame=False, focus_on_click=False, tooltip_text="Lock, log out or shut down")
            self.pane.append(box(self.more, css=("side-places",), halign=Gtk.Align.CENTER))
        self.more.connect("clicked", lambda *_: self.pressed())
        self.load_places()
        self.landing = pins.Landing(self, rows, True, "side", lambda: [(ident, w) for ident, w in self.entries], self.take, lambda: scroller.get_height() - 12, 46)
        quiet(self, self.shell.settings)

    def kept(self) -> list[str]:
        """The entries in their order: the usual ones until the person changes something."""
        return list(self.shell.settings.get("side.places")) or list(USUAL)

    def keep(self, entries: list[str]):
        self.shell.settings.set("side.places", [] if entries == USUAL else entries or ["place:none"])

    def take(self, ident: str, place: int, instead: str | None):
        shown = [key_of(i) for i, _w in self.entries]     # an application that was removed meanwhile keeps no place
        self.keep(pins.placed(shown, key_of(ident), place, key_of(instead) if instead else None))

    def carry(self, on: bool):
        if not on:
            self.landing.close(at_once=True)

    def load_places(self):
        for _name, _b, _ident, w in self.places:
            self.rows.remove(w)
        self.places, self.entries = [], []
        for key in self.kept():
            info = ui.find_app(key)
            if key in NAMES:
                name, icon, argv, ident = NAMES[key]
                self.add_place(key, name, Gtk.Image(icon_name=icon, pixel_size=18), argv, ident)
            elif info:
                self.add_place(key, info.get_display_name(), Gtk.Image(gicon=info.get_icon(), pixel_size=22, css_classes=["side-app"]), [], info.get_id())
        self.load_front()

    def add_place(self, key: str, name: str, image: Gtk.Image, argv: list[str], ident: str):
        wide = self.kind == "wide"
        if self.form == "pads" and not wide:              # the name in small letters under the picture
            face = box(image, label(name.split()[-1] if name == "System Hub" else name.split()[0], "side-tiny", xalign=0.5, ellipsize=Pango.EllipsizeMode.END, max_width_chars=8), vertical=True, spacing=2)
        else:
            face = box(image, label(name, "side-name", ellipsize=Pango.EllipsizeMode.END), spacing=11) if wide else image
        b = Gtk.Button(child=face, css_classes=["side-place"], has_frame=False, focus_on_click=False)
        b.update_property([Gtk.AccessibleProperty.LABEL], [name])
        if not wide:
            b.set_tooltip_text(name)
        b.connect("clicked", lambda *_: self.go(argv, ident))
        whole = b
        if self.form == "slabs" and wide:                 # a tab sticks out behind every slab
            whole = box(b, box(Gtk.Image(icon_name="go-next-symbolic", pixel_size=12), css=("slab-tab",), valign=Gtk.Align.CENTER))
            b.set_hexpand(True)
        self.rows.append(whole)
        self.places.append((name, b, ident, whole))
        full = (info.get_id() if (info := ui.find_app(ident)) else "") if ident else ""
        self.entries.append((full or key, whole))
        g = Gtk.GestureClick(button=3)
        g.connect("released", lambda *_: popup_menu(b, [[("Open", lambda: self.go(argv, ident)), ("Remove from the side panel", lambda: self.leave(key))],
                                                        [("Put the usual entries back", lambda: self.keep(list(USUAL)))]], Gtk.PositionType.RIGHT if self.shell.settings.get("side.side") == "left" else Gtk.PositionType.LEFT))
        b.add_controller(g)

        def ended(landed: str):
            whole.remove_css_class("lifted")
            if landed != "side":
                self.leave(key)
        pins.draggable(b, self.shell, full or key, "side", lambda: whole.add_css_class("lifted"), ended, 40)
        quiet(b, self.shell.settings)

    def leave(self, key: str):
        self.keep([k for k in self.kept() if k != key])

    def load_account(self):
        first = account.name().split()[0] if account.name().split() else account.login()
        if self.kind == "wide":
            badge = box(Gtk.Image(icon_name="ashref-mark-symbolic", pixel_size=13), label("Ashref OS"), spacing=6, css=("side-badge",), halign=Gtk.Align.CENTER)
            self.who.set_child(box(account.avatar(84), label(f"Hi, {first}!", "side-hi", xalign=0.5, ellipsize=Pango.EllipsizeMode.END, max_width_chars=14), badge, vertical=True, spacing=6))
        else:
            self.who.set_child(account.avatar(42))

    def spots(self) -> dict[str, tuple[int, int]]:
        """Where the middle of each entry is on the display, for the tests."""
        found = {}
        geo = self.monitor.get_geometry()
        for name, b, _ident, _w in self.places:
            ok, r = b.compute_bounds(self)
            if ok:
                left = 0 if self.shell.settings.get("side.side") == "left" else geo.width - self.get_width()
                found[name] = (round(geo.x + left + r.origin.x + r.size.width / 2), round(geo.y + geo.height - self.get_height() + r.origin.y + r.size.height / 2))
        return found

    # -- what it shows
    def load_front(self):
        """Light the entry of the application in front."""
        view = self.shell.windows.views.get(self.shell.windows.focused)
        front = (view or {}).get("app-id", "")
        self.lit = ""
        for name, b, ident, _w in self.places:
            on = belongs(front, ident)
            (b.add_css_class if on else b.remove_css_class)("on")
            self.lit = name if on else self.lit

    def load_state(self):
        u = self.shell.updates
        text = "Installing the update" if u.now["installing"] else "Restart to finish the update" if u.waiting else f"Version {u.offer} is available" if u.offer else "Your system overview"
        self.state.set_label(text)
        if self.kind == "wide":
            self.more.set_label("Update" if u.offer and not u.waiting and not u.now["installing"] else "System overview")

    def pressed(self):
        u = self.shell.updates
        if self.kind == "rail":
            self.shell.do("power-menu")
        elif u.offer and not u.waiting and not u.now["installing"]:
            self.shell.do("update")
        else:
            self.go(["hub"], "org.ashrefos.Hub")

    def go(self, argv: list[str], ident: str):
        """Bring the application to the front, or start it."""
        mine = [v for v in self.shell.windows.views.values() if belongs(v["app-id"], ident)]
        if mine:
            self.shell.windows.activate(max(mine, key=lambda v: v.get("last-focus-timestamp", 0))["id"])
        elif ident and (info := ui.find_app(ident)):
            self.shell.launch(info)
        elif argv:
            self.shell.spawn(["ashref-app", *argv])
