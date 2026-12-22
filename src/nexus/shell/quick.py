"""Quick settings."""
from __future__ import annotations

from ..core import system, ui
from ..core.ui import GLib, Gtk, Pango, box, button, label
from .layer import Overlay


class Slider(Gtk.Box):
    """Icon button plus slider. Moves are applied at most every 40 ms, so dragging stays smooth."""
    def __init__(self, icon: str, tip: str, apply, click=None, top=100):
        super().__init__(spacing=8)
        self.apply, self.wanted, self.timer, self.busy = apply, None, 0, False
        self.icon = button(icon, tip=tip, click=click or (lambda: None), css=("flat", "circular"))
        self.scale = Gtk.Scale(adjustment=Gtk.Adjustment(lower=0, upper=top, step_increment=5, page_increment=10), hexpand=True, draw_value=False)
        self.scale.update_property([Gtk.AccessibleProperty.LABEL], [tip])
        self.value = label(css=("small", "tnum"), width_chars=5, xalign=1)
        self.scale.connect("value-changed", self.moved)
        for w in (self.icon, self.scale, self.value):
            self.append(w)

    def show_value(self, v: int):
        if not self.timer:
            self.busy = True
            self.scale.set_value(v)
            self.value.set_label(f"{v}%")
            self.busy = False

    def moved(self, scale):
        v = round(scale.get_value())
        self.value.set_label(f"{v}%")
        if not self.busy:
            self.wanted = v
            if not self.timer:
                self.timer = GLib.timeout_add(40, self.flush)

    def flush(self):
        v, self.wanted = self.wanted, None
        if v is None:
            self.timer = 0
            return False
        ui.run_async(lambda: self.apply(v))
        return True


class Tile(Gtk.Button):
    def __init__(self, icon: str, title: str, click, more=None):
        super().__init__(css_classes=["nx-tile"])
        self.image, self.title = Gtk.Image(icon_name=icon), label(title, "tt", ellipsize=Pango.EllipsizeMode.END)
        self.sub = label(css=("small", "ts"), ellipsize=Pango.EllipsizeMode.END, max_width_chars=14)
        self.set_child(box(self.image, box(self.title, self.sub, vertical=True, valign=Gtk.Align.CENTER, hexpand=True), spacing=12))
        self.connect("clicked", lambda *_: click())
        if more:
            g = Gtk.GestureClick(button=3)
            g.connect("released", lambda *_: more())
            self.add_controller(g)

    def show_state(self, on: bool, sub: str, icon: str | None = None, usable=True):
        (self.add_css_class if on else self.remove_css_class)("on")
        self.sub.set_label(sub)
        self.set_sensitive(usable)
        self.update_state([Gtk.AccessibleState.PRESSED], [int(on)])
        if icon:
            self.image.set_from_icon_name(icon)


class Quick(Overlay):
    kind = "quick"

    def __init__(self, shell):
        super().__init__(shell)
        s = shell.settings
        self.grid = Gtk.Grid(row_spacing=8, column_spacing=8, column_homogeneous=True)
        page = shell.settings_page
        self.net = Tile("network-wireless-symbolic", "Network", self.toggle_wifi, lambda: page("network"))
        self.bt = Tile("bluetooth-symbolic", "Bluetooth", lambda: shell.status.set_bluetooth(not shell.status.bluetooth_on()), lambda: page("bluetooth"))
        self.dark = Tile("weather-clear-night-symbolic", "Dark mode", lambda: shell.do("theme"), lambda: page("appearance"))
        self.night = Tile("night-light-symbolic", "Night light", lambda: s.set("display.night_light", not s.get("display.night_light")), lambda: page("display"))
        self.dnd = Tile("notifications-disabled-symbolic", "Do not disturb", lambda: shell.do("dnd"))
        self.shot = Tile("camera-photo-symbolic", "Screenshot", lambda: (self.close_panel(), GLib.timeout_add(250, lambda: shell.do("screenshot") or False)))
        self.tiles = [self.net, self.bt, self.dark, self.night, self.dnd, self.shot]
        self.volume = Slider("audio-volume-high-symbolic", "Mute", system.set_volume,
                             lambda: shell.do("volume-mute"))
        self.light = Slider("display-brightness-symbolic", "Brightness", system.set_backlight)
        self.device = label(css=("small", "dim"), ellipsize=Pango.EllipsizeMode.END, margin_start=44)
        self.power = label(css=("small", "dim"), hexpand=True)
        foot = box(self.power, button("emblem-system-symbolic", tip="Settings", click=lambda: (self.close_panel(), page("")), css=("flat",)),
                   button("system-lock-screen-symbolic", tip="Lock", click=lambda: (self.close_panel(), shell.do("lock")), css=("flat",)),
                   button("system-shutdown-symbolic", tip="Power", click=lambda: (self.close_panel(), shell.do("power-menu")), css=("flat",)), spacing=4)
        self.card.append(box(self.grid, self.volume, self.device, self.light, foot, vertical=True, spacing=10, css=("pad",)))
        self.card.set_size_request(360, -1)
        shell.status.connect("changed", lambda *_: self.get_visible() and self.load())
        s.on_change(lambda *_: self.get_visible() and self.load())

    def refresh(self):
        self.place("end", "end" if self.shell.settings.get("panel.position") == "bottom" else "start")
        ui.clear(self.grid)
        tiles = list(self.tiles)
        for _p, t in self.shell.plugins.call("toggle"):
            try:
                tile = Tile(str(t.get("icon", "application-x-addon-symbolic")), str(t["title"]), lambda t=t: (t["set"](not t["get"]()), self.load()))
                tile.show_state(bool(t["get"]()), "Plugin")
                tiles.append(tile)
            except Exception:
                self.shell.log.exception("plugin toggle")
        for i, t in enumerate(tiles):
            self.grid.attach(t, i % 2, i // 2, 1, 1)
        self.load()

    def toggle_wifi(self):
        nm = self.shell.status.nm
        if nm and self.shell.status.wifi_device():
            nm.dbus_set_property("/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager", "WirelessEnabled",
                                 GLib.Variant("b", not nm.wireless_get_enabled()), -1, None, None)
        else:
            self.close_panel()
            self.shell.settings_page("network")

    def load(self):
        st, s = self.shell.status, self.shell.settings
        net = st.network()
        wifi = st.wifi_device()
        self.net.title.set_label("Wi-Fi" if wifi else "Network")
        self.net.show_state(net["kind"] in ("wifi", "wired", "connecting"), net["label"], net["icon"])
        self.bt.show_state(st.bluetooth_on(), "On" if st.bluetooth_on() else "Off" if st.adapter() else "No adapter", usable=st.adapter() is not None)
        dark = s.get("appearance.scheme") == "dark"
        self.dark.show_state(dark, "On" if dark else "Off")
        self.night.show_state(s.get("display.night_light"), f"{s.get('display.night_temperature')} K" if s.get("display.night_light") else "Off")
        self.dnd.show_state(s.get("notifications.dnd"), "On" if s.get("notifications.dnd") else "Off")
        self.shot.show_state(False, "Save the screen")
        a = st.audio
        self.volume.set_sensitive(a is not None)
        self.volume.icon.set_icon_name(st.volume_icon())
        self.volume.show_value(a["volume"] if a else 0)
        self.device.set_label(a["label"] if a else "No sound device")
        level = system.backlight()
        self.light.set_visible(level is not None)
        if level is not None:
            self.light.show_value(level)
        b = st.battery
        if b:
            secs = b["to_full"] if b["charging"] else b["to_empty"]
            left = f", {secs // 3600}:{secs % 3600 // 60:02d} {'until full' if b['charging'] else 'left'}" if secs else ""
            self.power.set_label(f"Battery {b['percent']}%{left}")
        else:
            self.power.set_label("")
