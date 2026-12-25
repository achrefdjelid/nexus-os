"""Settings pages for hardware: displays, sound, network, Bluetooth, input devices, power, storage.

Each page reads the real state of the machine. When a kind of hardware is absent the page says so
instead of showing controls that would do nothing.
"""
from __future__ import annotations

import json
import os
import pwd
import stat
import subprocess
import time
from pathlib import Path

from ..core import autologin, fileops, nets, radios, security, system
from ..core.tone import test_tone
from ..core.ui import Adw, Gio, GLib, Gtk, box, button, label, run_async
from .widgets import Page, Rows, action, choice_row, duration_choices, info, note, secret_entry

AGAIN = 30                   # seconds between two searches for networks and devices, while their page is open


# ------------------------------------------------------------------------------------------------------------- sound


class Sound(Page):
    def build(self):
        self.parts = {}
        for kind, title, what in (("sink", "Output", "Speakers or headphones"), ("source", "Input", "Microphone")):
            g = self.group(title)
            device = choice_row("Device", ["…"], what)
            device.connect("notify::selected", lambda r, _p, kind=kind: self.pick(kind, r.get_selected()))
            g.add(device)
            _row, scale = self.slider(g, "Volume", 0, 100 if kind == "source" else 150, 1, 0, lambda v, kind=kind: self.set_volume(kind, v), marks={100: "100 %"} if kind == "sink" else None)
            mute = Adw.SwitchRow(title="Mute")
            mute.connect("notify::active", lambda r, _p, kind=kind: self.loading or self.safely(lambda: system.set_mute(r.get_active(), kind)))
            g.add(mute)
            none = Adw.ActionRow(title=f"No {title.lower()} device was found", subtitle="Connect one, or check that it isn't disabled in the firmware setup.", visible=False)
            g.add(none)
            self.parts[kind] = (device, scale, mute, none, [])
        action(self.group(), "Test sound", "Plays a short chime, left then right, on the output device", "Play", self.play)
        self.loading, self.timer = False, 0

    def safely(self, work):
        try:
            work()
        except (system.SystemProblem, OSError, subprocess.SubprocessError) as e:
            self.app.toast(str(e))

    def set_volume(self, kind, value):
        if not self.loading:
            self.safely(lambda: system.set_volume(int(value), kind))

    def pick(self, kind, index):
        names = self.parts[kind][4]
        if not self.loading and 0 <= index < len(names):
            self.safely(lambda: system.set_default_device(names[index], kind))
            GLib.timeout_add(300, lambda: self.refresh() and False)

    def refresh(self):
        self.loading = True
        for kind, (device, scale, mute, none, names) in self.parts.items():
            a = system.audio(kind)
            for w in (device, scale, mute):
                w.set_sensitive(a is not None)
            none.set_visible(a is None)
            if a is None:
                continue
            new = [n for n, _d in a["devices"]]
            if new != names:
                names[:] = new
                device.set_model(Gtk.StringList.new([d for _n, d in a["devices"]]))
            if a["name"] in names:
                device.set_selected(names.index(a["name"]))
            if abs(scale.get_value() - a["volume"]) >= 1:
                scale.set_value(a["volume"])
            mute.set_active(a["muted"])
        self.loading = False
        return True

    def shown(self):
        self.refresh()
        self.timer = self.timer or GLib.timeout_add_seconds(2, self.refresh)

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer); self.timer = 0

    def play(self):
        if system.audio("sink") is None:
            return self.app.toast("There is no output device to play on")
        tone = test_tone(Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "ashref-test-tone.wav")
        try:
            subprocess.Popen(["paplay", str(tone)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.app.error("Couldn't play the test sound", e)


# ----------------------------------------------------------------------------------------------------------- network
class Network(Page):
    def build(self):
        import gi
        gi.require_version("NM", "1.0")
        from gi.repository import NM
        self.NM = NM
        self.client = None
        self.wired = Rows(self.group("Wired"))
        self.wifi_switch = Adw.SwitchRow(title="Wi-Fi")
        self.wifi_switch.connect("notify::active", self.toggle_wifi)
        self.scan_button = button("view-refresh-symbolic", tip="Scan for networks", click=self.scan, css=("flat",))
        g = self.group("Wi-Fi", suffix=self.scan_button)
        g.add(self.wifi_switch)
        self.wifi_group = g
        self.networks = Rows(g)
        self.saved = Rows(self.group("Saved networks"))
        self.loading, self.timer, self.wifi = False, 0, None
        self.wish, self.due, self.search, self.hooked, self.drawn = radios.Wish(), 0, 0, None, None

    def shown(self):
        if self.client is None:
            try:
                self.client = self.NM.Client.new(None)
            except GLib.Error as e:
                return self.wired.set([Adw.ActionRow(title="NetworkManager isn't running", subtitle=e.message)])
            for sig in ("notify::wireless-enabled", "notify::wireless-hardware-enabled", "notify::primary-connection", "device-added", "device-removed", "connection-added", "connection-removed"):
                self.client.connect(sig, self.soon)
        self.refresh()
        self.timer = self.timer or GLib.timeout_add_seconds(4, self.refresh)
        self.look()
        self.search = self.search or GLib.timeout_add_seconds(AGAIN, self.look)

    def hidden(self):
        for name in ("timer", "search", "due"):
            if at := getattr(self, name):
                GLib.source_remove(at)
                setattr(self, name, 0)

    def soon(self, *_):
        """Something changed; networks come in handfuls, so they are drawn together."""
        def now():
            self.due = 0
            self.refresh()
            return False
        if self.timer:                                   # only while the page is open
            self.due = self.due or GLib.timeout_add(120, now)

    def look(self) -> bool:
        """Search for networks. Goes by itself every thirty seconds while the page is open."""
        if self.wifi and self.client.wireless_get_enabled():
            def done(d, r):
                try:
                    d.request_scan_finish(r)
                except GLib.Error as e:                  # refused while a search is under way or just over
                    self.app.log.info("wifi: %s", e.message)
            self.wifi.request_scan_async(None, done)
        return True

    def addresses(self, dev) -> str:
        parts = []
        for cfg in (dev.get_ip4_config(), dev.get_ip6_config()):
            if cfg:
                parts += [a.get_address() for a in cfg.get_addresses() if not a.get_address().startswith("fe80")]
        return ", ".join(parts)

    def refresh(self):
        NM, c = self.NM, self.client
        if c is None:
            return False
        self.loading = True
        wired, wifi = [], None
        for d in c.get_devices():
            kind = d.get_device_type()
            if kind == NM.DeviceType.ETHERNET:
                state = d.get_state()
                up = state == NM.DeviceState.ACTIVATED
                text = "Connected" if up else "Cable unplugged" if state == NM.DeviceState.UNAVAILABLE else "Not connected"
                exp = Adw.ExpanderRow(title=f"Ethernet ({d.get_iface()})", subtitle=text + (f" · {d.get_speed()} Mb/s" if up and d.get_speed() else ""))
                exp.add_prefix(Gtk.Image(icon_name="network-wired-symbolic"))
                if up:
                    ip4 = d.get_ip4_config()
                    for title, value in (("Address", self.addresses(d)), ("Gateway", ip4.get_gateway() if ip4 else ""), ("DNS", ", ".join(ip4.get_nameservers()) if ip4 else ""),
                                         ("Hardware address", d.get_hw_address() or "")):
                        if value:
                            exp.add_row(Adw.ActionRow(title=title, subtitle=value, css_classes=["property"], subtitle_selectable=True))
                wired.append(exp)
            elif kind == NM.DeviceType.WIFI and wifi is None:
                wifi = d
        if wifi is not None and wifi is not self.hooked:
            self.hooked = wifi
            for sig in ("access-point-added", "access-point-removed", "notify::active-access-point"):
                wifi.connect(sig, self.soon)
            wifi.connect("state-changed", lambda *_: (self.soon(), self.look()))       # a radio that has just come up searches at once
        self.wifi = wifi
        self.loading = False
        if (now := self.look_of(c, wifi)) == self.drawn:                               # the same as on the screen: leave it, somebody may be pointing at it
            return True
        self.drawn, self.loading = now, True
        self.wired.set(wired or [Adw.ActionRow(title="No wired network adapter was found")])
        self.wifi_switch.set_visible(wifi is not None)
        self.scan_button.set_visible(wifi is not None)
        rows = []
        if wifi is None:
            rows.append(Adw.ActionRow(title="No Wi-Fi adapter was found", subtitle="If this computer has one, its driver or firmware may be missing. Check Updates, or connect by cable."))
        else:
            on, busy = self.wish.now(c.wireless_get_enabled())
            self.wifi_switch.set_active(on)
            self.scan_button.set_sensitive(on)
            if not c.wireless_hardware_get_enabled():
                rows.append(Adw.ActionRow(title="Wi-Fi is switched off by a hardware switch or key"))
            elif on and (busy or wifi.get_state() < NM.DeviceState.DISCONNECTED):
                rows.append(waiting("Turning Wi-Fi on…"))
            elif on:
                found = nets.in_reach(wifi)
                rows += [self.ap_row(name, ap, here) for name, ap, here in found]
                if not found:
                    rows.append(waiting("Searching for networks…"))
        self.networks.set(rows)
        saved = []
        for conn in c.get_connections():
            s = conn.get_setting_wireless()
            if s is not None:
                row = Adw.ActionRow(title=GLib.markup_escape_text(conn.get_id()))
                b = button(label="Forget", click=lambda conn=conn: conn.delete_async(None, lambda o, r: (self.finish(o.delete_finish, r), self.refresh())))
                b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
                saved.append(row)
        self.saved.set(saved or [Adw.ActionRow(title="None")])
        self.loading = False
        return True

    def look_of(self, c, wifi) -> tuple:
        """Everything the page shows, for comparing. The strength counts in steps of ten."""
        aps, active = (wifi.get_access_points(), wifi.get_active_access_point()) if wifi else ([], None)
        return ([(d.get_iface(), int(d.get_state()), self.addresses(d)) for d in c.get_devices()], c.wireless_get_enabled(), c.wireless_hardware_get_enabled(), self.wish.now(c.wireless_get_enabled()),
                active.get_path() if active else "", sorted((a.get_path(), nets.ssid(a), a.get_strength() // 10) for a in aps), [(n.get_id(), n.get_path()) for n in c.get_connections()])

    def ap_row(self, name: str, ap, active: bool) -> Adw.ActionRow:
        strength = ap.get_strength()
        secured = nets.secured(ap)
        row = Adw.ActionRow(title=GLib.markup_escape_text(name), subtitle=("Connected · " if active else "") + ("Secured" if secured else "Open: others can read what you send") + f" · {strength} %")
        row.add_prefix(Gtk.Image(icon_name=nets.signal_icon(strength)))
        if secured:
            row.add_suffix(Gtk.Image(icon_name="channel-secure-symbolic"))
        b = button(label="Disconnect", click=lambda: self.wifi.disconnect_async(None, lambda o, r: (self.finish(o.disconnect_finish, r), self.refresh()))) if active \
            else button(label="Connect", click=lambda: self.connect_to(name, ap, secured), css=("suggested-action",))
        b.set_valign(Gtk.Align.CENTER)
        row.add_suffix(b)
        return row

    def finish(self, finisher, result, what="That didn't work"):
        try:
            finisher(result)
            return True
        except GLib.Error as e:
            self.app.error(what, e)
            return False

    def toggle_wifi(self, row, _p):
        if not self.loading and self.client:
            self.wish.ask(row.get_active())
            self.client.dbus_set_property("/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager", "WirelessEnabled", GLib.Variant("b", row.get_active()), -1, None,
                                          lambda c, r: (self.finish(c.dbus_set_property_finish, r, "Couldn't switch Wi-Fi") or self.wish.drop(), self.soon()))
            self.refresh()

    def scan(self):
        self.look()
        self.app.toast("Searching…")

    def connect_to(self, name: str, ap, secured: bool):
        def done(error):
            if error:
                self.app.error(f"Couldn't connect to {name}", error)
            else:
                self.app.toast(f"Connected to {name}")
            self.refresh()

        def start(password: str | None):
            self.app.toast(f"Connecting to {name}…")
            nets.join(self.client, self.wifi, ap, password, done)
        if nets.known(self.client, self.wifi, name) or not secured:
            return start(None)
        if nets.enterprise(ap):
            return self.app.error("This is an enterprise network", "It needs a user name or certificate. Set it up once with “nmtui” in the Terminal; it then appears here.")
        entry = secret_entry("Password")
        d = Adw.AlertDialog(heading=f"Password for {name}", extra_child=entry, close_response="cancel", default_response="go")
        d.add_response("cancel", "Cancel"); d.add_response("go", "Connect")
        d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        entry.connect("activate", lambda *_: (d.close(), len(entry.get_text()) >= 8 and start(entry.get_text())))
        d.connect("response", lambda _d, r: r == "go" and (start(entry.get_text()) if len(entry.get_text()) >= 8 else self.app.toast("Wi-Fi passwords have at least 8 characters")))
        d.present(self.app.get_active_window())
        entry.grab_focus()


def waiting(text: str) -> Adw.ActionRow:
    row = Adw.ActionRow(title=text)
    row.add_prefix(Adw.Spinner())
    return row


# --------------------------------------------------------------------------------------------------------- bluetooth
BLUEZ = "org.bluez"
AGENT_XML = """<node><interface name="org.bluez.Agent1">
<method name="Release"/><method name="Cancel"/>
<method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
<method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
<method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
<method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
<method name="RequestAuthorization"><arg type="o" direction="in"/></method>
<method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""
AGENT_PATH = "/org/ashrefos/BluetoothAgent"


class Bluetooth(Page):
    def build(self):
        self.power = Adw.SwitchRow(title="Bluetooth")
        self.power.connect("notify::active", self.toggle)
        self.find = button("view-refresh-symbolic", tip="Search for devices", click=self.discover, css=("flat",))
        g = self.group("Bluetooth", suffix=self.find)
        g.add(self.power)
        self.status = Rows(g)
        self.devices_group = self.group("Devices", "Put the device you want to add into pairing mode; it appears here by itself.")
        self.devices = Rows(self.devices_group)
        self.adapter, self.loading, self.timer, self.agent_id, self.bus, self.names = None, False, 0, 0, None, {}
        self.wish, self.search, self.on, self.drawn = radios.Wish(), 0, False, None

    def shown(self):
        self.drawn = None
        if not radios.has_bluetooth():
            self.adapter = None
            self.power.set_visible(False); self.find.set_visible(False); self.devices_group.set_visible(False)
            self.devices.set([])
            return self.status.set([Adw.ActionRow(title="No Bluetooth adapter was found", subtitle="If this computer has one, it may be switched off in the firmware setup or need firmware "
                                                  "that isn't installed. A USB adapter works as soon as it is plugged in.")])
        self.power.set_visible(True); self.find.set_visible(True); self.devices_group.set_visible(True)
        self.refresh()
        self.timer = self.timer or GLib.timeout_add(1500, self.refresh)
        self.search = self.search or GLib.timeout_add_seconds(AGAIN, self.look)

    def hidden(self):
        for name in ("timer", "search"):
            if at := getattr(self, name):
                GLib.source_remove(at)
                setattr(self, name, 0)
        self.stop_looking()

    def look(self) -> bool:
        """Search for devices. Goes by itself while the page is open: begun when Bluetooth is on, and begun anew every thirty seconds."""
        if self.adapter and self.on:
            self.ensure_agent()

            def work():
                try:
                    system.call(BLUEZ, self.adapter, "org.bluez.Adapter1", "StopDiscovery", timeout=3000)
                except system.SystemProblem:
                    pass
                system.call(BLUEZ, self.adapter, "org.bluez.Adapter1", "StartDiscovery", timeout=8000)
            run_async(work, None, lambda e: self.app.log.info("bluetooth: %s", e))
        return True

    def refresh(self):
        def got(objects):
            adapters = {p: i["org.bluez.Adapter1"] for p, i in objects.items() if "org.bluez.Adapter1" in i}
            if not adapters:
                on, busy = self.wish.now(False)            # switched off so thoroughly that it has left the bus: the switch brings it back
                self.adapter, self.on, self.drawn, self.loading = None, False, None, True
                self.power.set_active(on)
                self.power.set_subtitle("")
                self.status.set([waiting("Turning Bluetooth on…")] if busy else [])
                self.devices.set([])
                self.loading = False
                return
            self.adapter, a = next(iter(adapters.items()))
            on, busy = self.wish.now(bool(a.get("Powered")))
            fresh, self.on = on and not busy and not self.on, on and not busy
            if fresh:
                self.look()
            now = (on, busy, a.get("Alias"), a.get("Discovering"),
                   [(p, [i["org.bluez.Device1"].get(k) for k in ("Alias", "Name", "Paired", "Connected", "Icon")], i.get("org.bluez.Battery1")) for p, i in objects.items() if "org.bluez.Device1" in i])
            if now == self.drawn:
                return
            self.drawn, self.loading = now, True
            self.power.set_active(on)
            self.power.set_subtitle(f"This computer is visible as “{a.get('Alias', '')}”" if on and not busy else "")
            self.status.set([waiting("Turning Bluetooth on…")] if busy and on else [waiting("Searching for devices…")] if on and a.get("Discovering") else [])
            self.devices_group.set_visible(on)
            rows = []
            devs = {p: i["org.bluez.Device1"] for p, i in objects.items() if "org.bluez.Device1" in i}
            self.names = {p: d.get("Alias") or d.get("Address", "") for p, d in devs.items()}
            for path, d in sorted(devs.items(), key=lambda kv: (not kv[1].get("Connected"), not kv[1].get("Paired"), kv[1].get("Alias", ""))):
                if not d.get("Paired") and not d.get("Name"):
                    continue  # nameless devices nearby are noise
                state = "Connected" if d.get("Connected") else "Paired" if d.get("Paired") else "Not set up"
                if "Battery" in objects[path].get("org.bluez.Battery1", {}) or "Percentage" in objects[path].get("org.bluez.Battery1", {}):
                    state += f" · battery {objects[path]['org.bluez.Battery1'].get('Percentage')} %"
                row = Adw.ActionRow(title=GLib.markup_escape_text(self.names[path]), subtitle=state)
                row.add_prefix(Gtk.Image(icon_name=(d.get("Icon") or "bluetooth") + "-symbolic"))
                if d.get("Paired"):
                    b = button(label="Disconnect" if d.get("Connected") else "Connect", click=lambda path=path, on=not d.get("Connected"): self.device(path, "Connect" if on else "Disconnect"))
                    rm = button("user-trash-symbolic", tip="Forget this device", css=("flat",), click=lambda path=path: self.remove(path))
                    rm.set_valign(Gtk.Align.CENTER); row.add_suffix(rm)
                else:
                    b = button(label="Pair", click=lambda path=path: self.pair(path), css=("suggested-action",))
                b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
                rows.append(row)
            self.devices.set(rows or [Adw.ActionRow(title="No devices yet")])
            self.loading = False
        run_async(lambda: system.call(BLUEZ, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", reply="(a{oa{sa{sv}}})", timeout=4000), got,
                  lambda e: self.status.set([Adw.ActionRow(title="The Bluetooth service isn't answering", subtitle=str(e))]))
        return True

    def toggle(self, row, _p):
        if self.loading:
            return
        on = row.get_active()
        self.wish.ask(on)
        self.refresh()

        def failed(e):
            self.wish.drop()
            self.app.error("Couldn't switch Bluetooth", e)
            self.refresh()
        run_async(lambda: radios.set_bluetooth(on), lambda _r: self.refresh(), failed)

    def discover(self):
        self.look()
        self.app.toast("Searching…" if self.on else "Turn Bluetooth on first")

    def stop_looking(self):
        if self.adapter:
            run_async(lambda: system.call(BLUEZ, self.adapter, "org.bluez.Adapter1", "StopDiscovery", timeout=3000), None, lambda _e: None)

    def device(self, path: str, method: str):
        self.run(lambda: system.call(BLUEZ, path, "org.bluez.Device1", method, timeout=30000), what=f"Couldn't {method.lower()}", after=self.refresh)

    def remove(self, path: str):
        self.app.confirm(f"Forget {self.names.get(path, 'this device')}?", "You will have to pair it again to use it.", "Forget",
                         lambda: self.run(lambda: system.call(BLUEZ, self.adapter, "org.bluez.Adapter1", "RemoveDevice", "o", path, timeout=8000), after=self.refresh))

    def pair(self, path: str):
        self.ensure_agent()
        def work():
            system.call(BLUEZ, path, "org.bluez.Device1", "Pair", timeout=90000)
            system.call(BLUEZ, path, "org.freedesktop.DBus.Properties", "Set", "ssv", "org.bluez.Device1", "Trusted", GLib.Variant("b", True), timeout=8000)
            system.call(BLUEZ, path, "org.bluez.Device1", "Connect", timeout=30000)
        self.app.toast("Pairing…")
        self.run(work, lambda _r: self.app.toast("Paired and connected"), "Pairing didn't finish", after=self.refresh)

    # The agent answers BlueZ's questions during pairing (confirm a code, type a PIN).
    def ensure_agent(self):
        if self.agent_id:
            return
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.agent_id = self.bus.register_object(AGENT_PATH, Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0], self.agent_call, None, None)
        for method, sig, args in (("RegisterAgent", "os", (AGENT_PATH, "KeyboardDisplay")), ("RequestDefaultAgent", "o", (AGENT_PATH,))):
            try:
                system.call(BLUEZ, "/org/bluez", "org.bluez.AgentManager1", method, sig, *args, timeout=4000)
            except system.SystemProblem as e:
                self.app.log.warning("bluetooth agent: %s", e)

    def agent_call(self, _bus, _sender, _path, _iface, method, params, invocation):
        args = params.unpack()
        name = self.names.get(args[0], "the device") if args else "the device"
        reject = lambda: invocation.return_dbus_error("org.bluez.Error.Rejected", "Rejected")  # noqa: E731
        if method in ("Release", "Cancel"):
            return invocation.return_value(None)
        if method in ("DisplayPinCode", "DisplayPasskey"):
            code = args[1] if method == "DisplayPinCode" else f"{args[1]:06d}"
            self.app.toast(f"Type {code} on {name}, then press Enter")
            return invocation.return_value(None)
        if method == "AuthorizeService":
            return invocation.return_value(None)   # services of a device the user just paired
        if method in ("RequestConfirmation", "RequestAuthorization"):
            body = f"Check that {name} shows the code {args[1]:06d}." if method == "RequestConfirmation" else f"{name} wants to pair with this computer."
            d = Adw.AlertDialog(heading=f"Pair with {name}?", body=body, close_response="no", default_response="yes")
            d.add_response("no", "Cancel"); d.add_response("yes", "Pair")
            d.connect("response", lambda _d, r: invocation.return_value(None) if r == "yes" else reject())
            return d.present(self.app.get_active_window())
        entry = Gtk.Entry(input_purpose=Gtk.InputPurpose.DIGITS, placeholder_text="Code shown on the device, or 0000")
        d = Adw.AlertDialog(heading=f"Code for {name}", extra_child=entry, close_response="no", default_response="yes")
        d.add_response("no", "Cancel"); d.add_response("yes", "Pair")
        def answered(_d, r):
            text = entry.get_text().strip()
            if r != "yes" or not text.isdigit():
                return reject()
            invocation.return_value(GLib.Variant("(s)", (text,)) if method == "RequestPinCode" else GLib.Variant("(u)", (int(text),)))
        d.connect("response", answered)
        d.present(self.app.get_active_window())


# ------------------------------------------------------------------------------------------------------------- input
def xkb_layouts() -> tuple[list[tuple[str, str]], dict[str, list[tuple[str, str]]]]:
    layouts, variants, section = [], {}, ""
    try:
        for line in Path("/usr/share/X11/xkb/rules/evdev.lst").read_text("utf-8", "replace").splitlines():
            if line.startswith("!"):
                section = line[1:].strip()
            elif line.strip() and section == "layout":
                code, _, text = line.strip().partition(" ")
                layouts.append((code, text.strip()))
            elif line.strip() and section == "variant":
                code, _, rest = line.strip().partition(" ")
                layout, _, text = rest.strip().partition(":")
                variants.setdefault(layout.strip(), []).append((code, text.strip()))
    except OSError:
        pass
    return sorted(layouts, key=lambda kv: kv[1]), variants


class Keyboard(Page):
    CAPS = [("", "Caps Lock"), ("ctrl:nocaps", "Another Ctrl"), ("caps:escape", "Escape"), ("caps:backspace", "Backspace"), ("caps:none", "Nothing")]

    def build(self):
        s = self.settings
        self.layouts, self.variants = xkb_layouts()
        codes = [c for c, _t in self.layouts]
        current = (s.get("input.kb_layout").split(",") + [""])[:2]
        g = self.group("Layout", "Press Alt + Shift to change between the two layouts.")
        self.first = choice_row("First layout", [t for _c, t in self.layouts])
        self.first.set_enable_search(True)
        self.first.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.first.set_selected(codes.index(current[0]) if current[0] in codes else codes.index("us") if "us" in codes else 0)
        self.variant = choice_row("Variant", ["Default"])
        self.second = choice_row("Second layout", ["None"] + [t for _c, t in self.layouts])
        self.second.set_enable_search(True)
        self.second.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.second.set_selected(codes.index(current[1]) + 1 if current[1] in codes else 0)
        for row in (self.first, self.variant, self.second):
            g.add(row)
        self.fill_variants(initial=True)
        self.first.connect("notify::selected", lambda *_: (self.fill_variants(), self.save_layout()))
        self.variant.connect("notify::selected", lambda *_: self.save_layout())
        self.second.connect("notify::selected", lambda *_: self.save_layout())
        g.add(Adw.EntryRow(title="Type here to try it"))
        g = self.group("Typing")
        self.slider(g, "Repeat speed", 5, 80, 1, s.get("input.repeat_rate"), lambda v: s.set("input.repeat_rate", int(v)), "While a key is held", marks={5: "Slow", 30: "Default", 80: "Fast"})
        self.slider(g, "Delay before repeating", 150, 1000, 10, s.get("input.repeat_delay"), lambda v: s.set("input.repeat_delay", int(v)), marks={150: "Short", 400: "Default", 1000: "Long"})
        g = self.group("Special keys")
        self.switch(g, "input.numlock", "Number pad on when the desktop starts", "Num Lock")
        options = s.get("input.kb_options").split(",")
        values = [v for v, _t in self.CAPS]
        row = choice_row("The Caps Lock key works as", [t for _v, t in self.CAPS])
        row.set_selected(next((values.index(o) for o in options if o in values and o), 0))
        row.connect("notify::selected", lambda r, _p: s.set("input.kb_options", ",".join([o for o in s.get("input.kb_options").split(",") if o and o not in values] + [v for v in [values[r.get_selected()]] if v])))
        g.add(row)
        g = self.group("Shortcuts")
        action(g, "Keyboard shortcuts", "All of them on one sheet (Super + /)", "Show", lambda: subprocess.Popen(
            ["busctl", "--user", "call", "org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell", "Do", "s", "shortcuts"], stdout=subprocess.DEVNULL))
        action(g, "On-screen keyboard, large pointer and more", "", "Accessibility", lambda: self.app.open_page("accessibility"))

    def fill_variants(self, initial=False):
        code = self.layouts[self.first.get_selected()][0] if self.layouts else "us"
        self.variant_codes = [""] + [c for c, _t in self.variants.get(code, [])]
        self.variant.set_model(Gtk.StringList.new(["Default"] + [t for _c, t in self.variants.get(code, [])]))
        want = self.settings.get("input.kb_variant").split(",")[0] if initial else ""
        self.variant.set_selected(self.variant_codes.index(want) if want in self.variant_codes else 0)

    def save_layout(self):
        if not self.layouts:
            return
        first = self.layouts[self.first.get_selected()][0]
        variant = self.variant_codes[self.variant.get_selected()] if self.variant.get_selected() < len(self.variant_codes) else ""
        second = self.layouts[self.second.get_selected() - 1][0] if self.second.get_selected() > 0 else ""
        self.settings.update({"input.kb_layout": f"{first},{second}" if second and second != first else first,
                              "input.kb_variant": f"{variant}," if second and second != first else variant})


def has_touchpad() -> bool:
    try:
        return "touchpad" in Path("/proc/bus/input/devices").read_text(errors="replace").lower()
    except OSError:
        return False


class Mouse(Page):
    def build(self):
        s = self.settings
        speed = {-1.0: "Slow", 0.0: "Default", 1.0: "Fast"}
        g = self.group("Mouse")
        self.slider(g, "Pointer speed", -1.0, 1.0, 0.05, s.get("input.pointer_speed"), lambda v: s.set("input.pointer_speed", round(v, 2)), marks=speed)
        self.combo(g, "input.pointer_accel", "Acceleration", [("adaptive", "The faster you move, the further it goes"), ("flat", "None, best for games")])
        self.slider(g, "Wheel speed", 0.2, 4.0, 0.1, s.get("input.scroll_speed"), lambda v: s.set("input.scroll_speed", round(v, 1)), marks={0.2: "Slow", 1.0: "Default", 4.0: "Fast"})
        self.switch(g, "input.mouse_natural_scroll", "Reverse the wheel", "The page follows your finger, as on a phone")
        self.switch(g, "input.left_handed", "Left-handed", "Swaps the two main buttons")
        self.switch(g, "input.middle_emulation", "Middle click with both buttons", "For a mouse without a middle button")
        self.spin(g, "appearance.cursor_size", "Pointer size", 16, 96, 8, "Applies to newly opened apps")
        g = self.group("Touchpad", "" if has_touchpad() else "No touchpad was found on this computer. These take effect when one is connected.")
        self.slider(g, "Pointer speed", -1.0, 1.0, 0.05, s.get("input.touchpad_speed"), lambda v: s.set("input.touchpad_speed", round(v, 2)), marks=speed)
        self.slider(g, "Scrolling speed", 0.2, 4.0, 0.1, s.get("input.touchpad_scroll_speed"), lambda v: s.set("input.touchpad_scroll_speed", round(v, 1)), marks={0.2: "Slow", 1.0: "Default", 4.0: "Fast"})
        self.switch(g, "input.tap_to_click", "Tap to click")
        self.switch(g, "input.natural_scroll", "Reverse scrolling", "The page follows your fingers, as on a phone")
        self.switch(g, "input.gestures", "Gestures with three and four fingers", "Three: sideways moves between workspaces, up shows all applications. Four: up shows the open windows side by side. Down closes either. On a touchscreen, three down shows all workspaces")
        self.switch(g, "input.touchpad_while_typing", "Keep it on while typing", "Off avoids accidental touches")
        g = self.group("Try it")
        pad = Gtk.Label(label="Click, double-click or scroll here", css_classes=["card", "try-pad", "own-wheel"], height_request=96)
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", lambda c, n, _x, _y: pad.set_label({1: "Main button", 2: "Middle button", 3: "Second button"}.get(c.get_current_button(), f"Button {c.get_current_button()}") + (", double click" if n == 2 else "")))
        wheel = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.BOTH_AXES)
        wheel.connect("scroll", lambda _c, dx, dy: (pad.set_label("Scrolling " + ("down" if dy > 0 else "up" if dy < 0 else "right" if dx > 0 else "left")), True)[1])
        pad.add_controller(click)
        pad.add_controller(wheel)
        g.add(pad)


# ------------------------------------------------------------------------------------------------------------- power
PROFILES = "org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles"


class Power(Page):
    def build(self):
        self.battery_group = self.group("Battery")
        self.battery = Rows(self.battery_group)
        self.portable = system.portable()
        self.battery_group.set_visible(self.portable)            # a desktop computer has nothing to show here
        if self.portable:
            self.combo(self.battery_group, "power.saver_at", "Save power when the battery is low", [(0, "Never"), (10, "From 10 %"), (20, "From 20 %"), (30, "From 30 %"), (50, "From 50 %")],
                       "Switches to the power saver, and back when the charger is connected")
            self.switch(self.battery_group, "display.calm_on_battery", "Calm screen on battery", "The built-in screen runs at about 60 Hz without the charger, and at full speed with it")
        g = self.group("Power mode")
        self.profile = choice_row("Mode", ["…"], "Trades speed against energy use and fan noise")
        self.profile.connect("notify::selected", self.set_profile)
        g.add(self.profile)
        self.profiles, self.loading = [], False
        self.no_profiles = note(g, "Power modes aren't available", "This hardware (or virtual machine) offers no way to change them.")
        action(self.group(), "When the screen and the computer go off", "", "Screen and sleep", lambda: self.app.open_page("sleep"))
        self.timer = 0

    def refresh(self):
        if not self.portable:
            return True
        b = system.battery()
        if b is None:
            self.battery.set([Adw.ActionRow(title="The battery isn't answering", subtitle="It may have been taken out.")])
        else:
            left = b["to_full"] if b["charging"] else b["to_empty"]
            when = f" · about {left // 3600} h {left % 3600 // 60:02d} min {'until full' if b['charging'] else 'left'}" if left else ""
            row = Adw.ActionRow(title=f"{b['percent']} %", subtitle=("Charging" if b["charging"] else "On battery") + when)
            row.add_prefix(Gtk.Image(icon_name=b["icon"] or "battery-symbolic"))
            row.add_suffix(Gtk.LevelBar(min_value=0, max_value=100, value=b["percent"], width_request=180, valign=Gtk.Align.CENTER))
            self.battery.set([row])
        return True

    def shown(self):
        self.refresh()
        self.timer = self.timer or GLib.timeout_add_seconds(20, self.refresh)
        def got(result):
            names, active = result
            self.loading = True
            self.profiles = names
            titles = {"power-saver": "Power saver", "balanced": "Balanced", "performance": "Performance"}
            self.profile.set_model(Gtk.StringList.new([titles.get(n, n) for n in names] or ["…"]))
            self.profile.set_visible(len(names) > 1); self.no_profiles.set_visible(len(names) <= 1)
            if active in names:
                self.profile.set_selected(names.index(active))
            self.loading = False
        def work():
            n, p = PROFILES
            found = system.prop(n, p, n, "Profiles")
            # The service lists its modes even where nothing carries them out: every driver is then "placeholder".
            real = any(x.get(k) not in (None, "", "placeholder") for x in found for k in ("CpuDriver", "PlatformDriver", "Driver"))
            return [x["Profile"] for x in found] if real else [], system.prop(n, p, n, "ActiveProfile")
        run_async(work, got, lambda _e: got(([], "")))

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer); self.timer = 0

    def set_profile(self, row, _p):
        if self.loading or not self.profiles:
            return
        name = self.profiles[row.get_selected()]
        n, p = PROFILES
        self.run(lambda: system.call(n, p, "org.freedesktop.DBus.Properties", "Set", "ssv", n, "ActiveProfile", GLib.Variant("s", name), timeout=8000), what="Couldn't change the power mode")


TIMES = [60, 120, 180, 300, 600, 900, 1200, 1500, 1800, 2700, 3600, 7200, 10800, 18000, 0]


class Sleep(Page):
    """What the computer does by itself while nobody uses it."""
    def build(self):
        g = self.group("Screen", "Times are counted from your last key press or pointer movement. A film that plays keeps the computer awake.")
        self.combo(g, "power.screen_off_after", "Turn the screen off after", duration_choices(TIMES), "Never keeps it on. The computer goes on working behind a dark screen")
        g = self.group("Computer")
        row = self.combo(g, "power.suspend_after", "Put it to sleep after", duration_choices(TIMES), "Everything stays open and is there again within seconds")
        if not system.can("Suspend"):
            row.set_sensitive(False)
            row.set_subtitle("This computer reports that it can't sleep")
        self.combo(g, "power.off_after", "Shut it down after", duration_choices([900, 1800, 3600, 7200, 10800, 18000, 28800, 43200, 0]),
                   "A message comes a minute before, and any key or movement stops it. Save your work: whatever is open is closed")
        action(self.group(), "Whether your password is asked for afterwards", "", "Password and lock", lambda: self.app.open_page("lock"))


class Lock(Page):
    """Every occasion on which the password can be asked for, each with a switch of its own."""
    def build(self):
        self.loading = True
        g = self.group("Now")
        self.now = note(g, "", "", "dialog-password-symbolic")
        g = self.group("When the computer starts")
        self.auto = Adw.SwitchRow(title="Ask for the password after a start or restart", title_lines=0, subtitle_lines=0)
        self.auto.connect("notify::active", self.set_automatic)
        g.add(self.auto)
        g = self.group("While you are signed in", "Super + L locks the screen at any time, whatever is chosen here.")
        self.away = self.switch(g, "power.lock_on_sleep", "Ask for the password after sleep")
        self.combo(g, "power.lock_after", "Lock the screen after", duration_choices(TIMES), "Counted from your last key press. Never lets you go on without a password, also after the screen went off")
        g = self.group("Changes to the system")
        self.ask = Adw.SwitchRow(title="Ask for the password before changes", title_lines=0, subtitle_lines=0,
                                 subtitle="Updates, software, firewall, network and clock. Accounts, passwords and programs that run as root always ask.")
        self.ask.connect("notify::active", self.toggle_ask)
        g.add(self.ask)
        action(self.group(), "Your password", "", "Change…", lambda: self.app.open_page("account"))
        self.settings.on_change(lambda key, _v: key.startswith("power.lock") and self.tell())

    def shown(self):
        self.loading = True
        me, chosen = pwd.getpwuid(os.getuid()).pw_name, autologin.current()
        self.auto.set_active(chosen != me)
        self.auto.set_subtitle(f"Now {chosen} is signed in by itself. Off signs you in instead" if chosen and chosen != me else
                               "Off takes you straight to the desktop. The password of an encrypted drive is still asked for: without it nothing can be read")
        self.ask.set_active(security.asks())
        self.loading = False
        self.tell()

    def tell(self):
        s, when = self.settings, []
        if self.auto.get_active():
            when.append("after a start")
        if s.get("power.lock_on_sleep"):
            when.append("after sleep")
        if s.get("power.lock_after"):
            when.append(f"after {round(s.get('power.lock_after') / 60)} minutes away")
        self.now.set_title("You go straight in" if not when else "Your password is asked for")
        self.now.set_subtitle("No password after a restart, after sleep or after the screen went off. Anybody who can reach this computer can use it." if not when else
                              (", ".join(when[:-1]) + " and " + when[-1] if len(when) > 1 else when[0]).capitalize() + ".")

    def set_automatic(self, row, _p):
        if self.loading:
            return
        name = "" if row.get_active() else pwd.getpwuid(os.getuid()).pw_name
        self.run(lambda: system.ashrefd("SetAutomaticLogin", "s", name), what="This wasn't changed", after=self.shown,
                 done=lambda _r: self.app.toast("You will go straight to the desktop" if name else "Your password will be asked for after a start"))

    def toggle_ask(self, row, _p):
        if not self.loading:
            on = row.get_active()
            self.run(lambda: system.ashrefd("SetAskPassword", "b", on), what="The setting wasn't changed", after=self.shown)


# ----------------------------------------------------------------------------------------------------------- storage
def tree_size(path: Path, deadline: float) -> int:
    """Bytes used by a file or folder. Symlinks and other mounted file systems are not followed."""
    try:
        st = path.lstat()
    except OSError:
        return 0
    if not stat.S_ISDIR(st.st_mode):
        return st.st_size
    total = 0
    stack = [str(path)]
    while stack and time.monotonic() < deadline:
        try:
            with os.scandir(stack.pop()) as entries:
                for e in entries:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if not os.path.ismount(e.path):
                                stack.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


class Storage(Page):
    def build(self):
        self.drives = self.group("Drives and partitions", "To create, resize or format partitions, install GParted from the Store. "
                                 "Ashref OS deliberately has no one-click format button here.")
        self.rows = Rows(self.drives)
        g = self.group("USB drives")
        self.choice(g, "drives.plugged", "When one is plugged in", [("open", "Open it"), ("tell", "Only tell me"), ("nothing", "Nothing")], "The message has a button for opening it and one for removing it safely")
        self.home = Rows(self.group("Your home folder", f"What uses space in {Path.home()}"))

    def shown(self):
        self.load()
        self.home.set([Adw.ActionRow(title="Measuring…")])
        def measure():
            deadline = time.monotonic() + 45
            out = []
            for p in sorted(Path.home().iterdir()):
                if p.name == ".cache" or (p.name.startswith(".") and p.name not in (".local", ".config")):
                    continue
                out.append((tree_size(p, deadline), p))
            return sorted(out, key=lambda item: -item[0])[:8]
        def done(items):
            total = max((s for s, _p in items), default=1) or 1
            rows = []
            for size, p in items:
                row = Adw.ActionRow(title=GLib.markup_escape_text(p.name), subtitle=fileops.human_size(size), activatable=True)
                row.add_suffix(Gtk.LevelBar(min_value=0, max_value=1, value=size / total, width_request=160, valign=Gtk.Align.CENTER))
                row.connect("activated", lambda _r, p=p: Gio.AppInfo.launch_default_for_uri(p.as_uri(), None))
                rows.append(row)
            self.home.set(rows or [Adw.ActionRow(title="Empty")])
        run_async(measure, done, lambda e: self.home.set([Adw.ActionRow(title="Couldn't measure", subtitle=str(e))]))

    def load(self):
        try:
            data = json.loads(subprocess.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,TYPE,FSTYPE,MOUNTPOINTS,LABEL,MODEL,RM,RO,TRAN,FSUSED,FSSIZE"],
                                             capture_output=True, text=True, timeout=10, check=True).stdout)["blockdevices"]
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            return self.rows.set([Adw.ActionRow(title="The drive list isn't available", subtitle=str(e))])
        rows = []
        for d in data:
            if d["type"] not in ("disk", "rom") or d["name"].startswith(("loop", "zram", "ram")):
                continue
            kind = {"usb": "USB", "nvme": "NVMe", "sata": "SATA", "virtio": "Virtual"}.get(d.get("tran") or "", "")
            title = (d.get("model") or "").strip() or ("Optical drive" if d["type"] == "rom" else "Drive")
            exp = Adw.ExpanderRow(title=GLib.markup_escape_text(title), expanded=True,
                                  subtitle=" · ".join(x for x in (fileops.human_size(int(d["size"] or 0)), kind, "removable" if d.get("rm") else "", d["path"]) if x))
            exp.add_prefix(Gtk.Image(icon_name="drive-removable-media-symbolic" if d.get("rm") else "media-optical-symbolic" if d["type"] == "rom" else "drive-harddisk-symbolic"))
            parts = self.flatten(d.get("children") or ([d] if d.get("fstype") else []))
            for p in parts:
                exp.add_row(self.part_row(p))
            if not parts:
                exp.add_row(Adw.ActionRow(title="No partitions" if int(d["size"] or 0) else "No disc inserted"))
            rows.append(exp)
        self.rows.set(rows or [Adw.ActionRow(title="No drives were found")])

    def flatten(self, nodes, depth=0):
        out = []
        for n in nodes:
            n["depth"] = depth
            out.append(n)
            out += self.flatten(n.get("children") or [], depth + 1)
        return out

    def part_row(self, p) -> Adw.ActionRow:
        mounts = [m for m in (p.get("mountpoints") or []) if m]
        fs = p.get("fstype") or ("encrypted" if p["type"] == "crypt" else "no file system")
        names = {"crypto_LUKS": "encrypted (LUKS)", "vfat": "FAT", "swap": "swap", "squashfs": "read-only image", "iso9660": "disc image"}
        text = [names.get(fs, fs), fileops.human_size(int(p["size"] or 0))]
        if mounts:
            text.append("at " + ", ".join("[swap]" if m == "[SWAP]" else m for m in mounts))
        row = Adw.ActionRow(title=GLib.markup_escape_text(("↳ " * p["depth"]) + (p.get("label") or p["name"])), subtitle=" · ".join(text))
        if p.get("fssize") and p.get("fsused") is not None:
            used, size = int(p["fsused"]), int(p["fssize"])
            bar = Gtk.LevelBar(min_value=0, max_value=1, value=used / size if size else 0, width_request=140, valign=Gtk.Align.CENTER)
            row.add_suffix(bar); row.add_suffix(label(f"{fileops.human_size(size - used)} free", ("dim", "small")))
        system_mounts = {"/", "/boot", "/boot/efi", "/home", "[SWAP]", "/run/live/medium", "/usr/lib/live/mount/medium"}
        mountable = fs not in ("no file system", "swap", "crypto_LUKS", "encrypted", "squashfs") and p["type"] in ("part", "disk", "crypt", "rom", "lvm")
        if mounts and not set(mounts) & system_mounts and not any(m.startswith(("/run/live", "/usr/lib/live")) for m in mounts):
            b = button(label="Unmount", click=lambda: self.mount(p, False))
            o = button("folder-open-symbolic", tip="Open in Files", css=("flat",), click=lambda: Gio.AppInfo.launch_default_for_uri(Path(mounts[0]).as_uri(), None))
            o.set_valign(Gtk.Align.CENTER); row.add_suffix(o)
            b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
        elif not mounts and mountable:
            b = button(label="Mount", click=lambda: self.mount(p, True))
            b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
        return row

    def mount(self, p, on: bool):
        obj = "/org/freedesktop/UDisks2/block_devices/" + p["name"].replace("-", "_2d")
        self.run(lambda: system.call("org.freedesktop.UDisks2", obj, "org.freedesktop.UDisks2.Filesystem", "Mount" if on else "Unmount", "a{sv}", {}, timeout=60000),
                 lambda r: self.app.toast(f"Mounted at {r}" if on else "Unmounted. It is safe to remove."), "Couldn't " + ("mount" if on else "unmount"), after=self.load)


PAGES = {"sound": Sound, "network": Network, "bluetooth": Bluetooth, "keyboard": Keyboard, "mouse": Mouse, "power": Power, "sleep": Sleep, "lock": Lock, "storage": Storage}
__all__ = ["PAGES", "box", "info"]
