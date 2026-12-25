"""The networks and devices around, inside the quick panel: the arrow on the Wi-Fi and Bluetooth tiles leads here."""
from __future__ import annotations

from ..core import nets, radios, system
from ..core.ui import GLib, Gtk, Pango, box, button, clear, label, run_async

LOOK, SEARCH = 1500, 20                 # milliseconds between two looks, seconds between two searches; only while the list is on the screen
BLUEZ, DEVICE = "org.bluez", "org.bluez.Device1"


class Near(Gtk.Box):
    """A heading with the way back and the switch, a list, and the way to the Settings."""
    title, page = "", ""

    def __init__(self, panel):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10, css_classes=["pad", "near"])
        self.panel, self.shell, self.drawn, self.timer, self.count, self.busy = panel, panel.shell, None, 0, 0, False
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text=self.title)
        self.switch.connect("notify::active", lambda s, _p: self.busy or self.turn(s.get_active()))
        self.append(box(button("go-previous-symbolic", tip="Back", click=panel.back, css=("flat", "circular")), label(self.title, "near-title", hexpand=True), self.switch, spacing=8))
        self.list = box(vertical=True, spacing=4, css=("cc-section", "near-list"))
        self.append(self.list)
        last = Gtk.Button(css_classes=["flat", "near-row"], child=box(Gtk.Image(icon_name="emblem-system-symbolic"), label(f"{self.title} settings", hexpand=True), Gtk.Image(icon_name="go-next-symbolic"), spacing=12))
        last.connect("clicked", lambda *_: self.settings())
        self.append(last)

    def settings(self):
        self.panel.close_panel()
        self.shell.settings_page(self.page)

    def start(self):
        self.drawn, self.count = None, 0
        self.look()
        self.timer = self.timer or GLib.timeout_add(LOOK, self.look)

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def look(self) -> bool:
        if self.count % max(1, SEARCH * 1000 // LOOK) == 0:
            self.search()
        self.count += 1
        self.load()
        return True

    def say(self, text: str, wait: bool = False):
        parts = [Gtk.Spinner(spinning=True)] if wait else []
        self.list.append(box(*parts, label(text, "dim", wrap=True, xalign=0), spacing=10, css=("near-word",)))

    def row(self, icon: str, name: str, about: str, click, on: bool = False, end: str = "") -> Gtk.Button:
        words = box(label(name, "near-name", ellipsize=Pango.EllipsizeMode.END), label(about, ("small", "dim"), ellipsize=Pango.EllipsizeMode.END), vertical=True, hexpand=True)
        inside = box(Gtk.Image(icon_name=icon), words, spacing=12)
        if end:
            inside.append(Gtk.Image(icon_name=end))
        b = Gtk.Button(css_classes=["flat", "near-row"] + (["on"] if on else []), child=inside)
        b.connect("clicked", lambda *_: click())
        self.list.append(b)
        return b

    def turned(self, on: bool, usable: bool = True):
        self.busy = True
        self.switch.set_active(on)
        self.switch.set_sensitive(usable)
        self.busy = False

    def turn(self, on: bool): ...
    def search(self): ...
    def load(self): ...


class Networks(Near):
    title, page = "Wi-Fi", "network"

    def __init__(self, panel):
        self.asking, self.wrong, self.joining = "", "", ""          # the network whose password is asked for, what went wrong, the one on its way
        super().__init__(panel)

    def start(self):
        self.asking = self.wrong = self.joining = ""
        super().start()

    def turn(self, on):
        self.shell.status.set_wifi(on)
        self.load()

    def search(self):
        device = self.shell.status.wifi_device()
        if device and self.shell.status.wifi()[0]:
            def done(d, r):
                try:
                    d.request_scan_finish(r)
                except GLib.Error:           # refused while a search is under way or just over
                    pass
            device.request_scan_async(None, done)

    def load(self):
        st = self.shell.status
        device, (on, busy) = st.wifi_device(), st.wifi()
        found = nets.in_reach(device) if device and on and not busy else []
        now = (bool(device), on, busy, self.asking, self.wrong, self.joining, [(n, a.get_strength() // 25, h) for n, a, h in found])
        if now == self.drawn or (self.asking and self.drawn and self.drawn[3:5] == now[3:5]):       # a list that moves under somebody who is typing is no help
            return
        self.drawn = now
        self.turned(on, bool(device))
        clear(self.list)
        if not device:
            return self.say("No Wi-Fi adapter was found")
        if busy:
            return self.say("Turning Wi-Fi on…" if on else "Turning Wi-Fi off…", True)
        if not on:
            return self.say("Wi-Fi is off")
        if not found:
            return self.say("Searching for networks…", True)
        for name, ap, here in found:
            lock, mine = nets.secured(ap), nets.known(st.nm, device, name) is not None
            about = self.wrong if self.wrong and name == self.asking else "Connecting…" if name == self.joining else "Connected" if here else "Saved" if mine else "Secured" if lock else "Open: others can read what you send"
            self.row(nets.signal_icon(ap.get_strength()), name, about, lambda name=name, ap=ap, here=here: self.press(name, ap, here), here, "channel-secure-symbolic" if lock else "")
            if name == self.asking:
                self.form(name, ap)

    def form(self, name, ap):
        entry = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Password", hexpand=True)

        def go():
            if len(entry.get_text()) >= nets.LEAST:
                self.join(name, ap, entry.get_text())
            else:
                entry.add_css_class("error")
        entry.connect("activate", lambda *_: go())
        self.list.append(box(entry, button(label="Connect", click=go, css=("suggested-action",)), spacing=8, css=("near-form",)))
        entry.grab_focus()

    def press(self, name, ap, here):
        st, self.wrong = self.shell.status, ""
        if here:
            return self.settings()
        if nets.known(st.nm, st.wifi_device(), name) or not nets.secured(ap):
            self.join(name, ap, None)
        elif nets.enterprise(ap):              # it wants a user name or a certificate
            self.settings()
        else:
            self.asking = "" if self.asking == name else name
            self.load()

    def join(self, name, ap, password):
        def done(error):
            if error:
                self.shell.log.warning("wifi: %s", error)
                self.wrong, self.asking = str(error), name if nets.secured(ap) else ""
            self.joining = ""
            if self.timer:
                self.load()
        self.asking, self.wrong, self.joining = "", "", name
        self.load()
        nets.join(self.shell.status.nm, self.shell.status.wifi_device(), ap, password, done)


class Devices(Near):
    title, page = "Bluetooth", "bluetooth"

    def __init__(self, panel):
        self.moving: dict[str, str] = {}          # device -> what is happening to it
        super().__init__(panel)

    def turn(self, on):
        self.shell.status.set_bluetooth(on)
        self.load()

    def load(self):
        on, busy = self.shell.status.bluetooth()
        if not on or busy:
            return self.show_devices(on, busy, {})
        run_async(lambda: system.call(BLUEZ, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", reply="(a{oa{sa{sv}}})", timeout=4000),
                  lambda things: self.show_devices(on, busy, things), lambda _e: self.show_devices(on, busy, {}))

    def show_devices(self, on, busy, things):
        mine = sorted(((p, i[DEVICE], i.get("org.bluez.Battery1", {}).get("Percentage")) for p, i in things.items() if i.get(DEVICE, {}).get("Paired")),
                      key=lambda d: (not d[1].get("Connected"), str(d[1].get("Alias", "")).casefold()))
        there = self.shell.status.adapter() is not None or radios.has_bluetooth()
        now = (on, busy, there, dict(self.moving), [(p, d.get("Alias"), d.get("Connected"), d.get("Icon"), b) for p, d, b in mine])
        if now == self.drawn:
            return
        self.drawn = now
        self.turned(on, there)
        clear(self.list)
        if not there:
            return self.say("No Bluetooth adapter was found")
        if busy:
            return self.say("Turning Bluetooth on…" if on else "Turning Bluetooth off…", True)
        if not on:
            return self.say("Bluetooth is off")
        for path, d, battery in mine:
            joined = bool(d.get("Connected"))
            about = self.moving.get(path) or ("Connected" + (f" · battery {battery} %" if battery is not None else "") if joined else "Not connected")
            self.row((d.get("Icon") or "bluetooth") + "-symbolic", str(d.get("Alias") or d.get("Address", "")), about, lambda path=path, joined=joined: self.move(path, not joined), joined)
        if not mine:
            self.say("No devices yet")
        self.row("list-add-symbolic", "Add a device", "Search and pair in the Settings", self.settings)

    def move(self, path, on):
        if path in self.moving:
            return
        self.moving[path] = "Connecting…" if on else "Disconnecting…"
        self.load()

        def over(problem=None):
            self.moving.pop(path, None)
            if problem:
                self.shell.log.warning("bluetooth: %s", problem)
                self.moving[path] = "Couldn't connect" if on else "Couldn't disconnect"
                GLib.timeout_add_seconds(4, lambda: self.moving.pop(path, None) and False)
            if self.timer:
                self.load()
        run_async(lambda: system.call(BLUEZ, path, DEVICE, "Connect" if on else "Disconnect", timeout=30000), lambda _r: over(), over)
