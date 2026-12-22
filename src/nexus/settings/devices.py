"""Settings pages for hardware: displays, sound, network, Bluetooth, input devices, power, storage.

Each page reads the real state of the machine. When a kind of hardware is absent the page says so
instead of showing controls that would do nothing.
"""
from __future__ import annotations

import json
import math
import os
import stat
import struct
import subprocess
import time
import wave
from pathlib import Path

from ..core import fileops, system
from ..core.ui import Adw, Gio, GLib, Gtk, box, button, label, run_async
from .widgets import Page, Rows, action, choice_row, duration_choices, info, note, secret_entry

TRANSFORMS = [("normal", "Normal"), ("90", "Rotated 90°"), ("180", "Upside down"), ("270", "Rotated 270°")]
SCALES = [1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0]


# ---------------------------------------------------------------------------------------------------------- displays
class Display(Page):
    def build(self):
        self.outputs_group = self.group("Displays")
        self.rows = Rows(self.outputs_group)
        self.pending: dict[str, dict] = {}
        self.apply_button = button(label="Apply", click=self.apply, css=("suggested-action",))
        self.apply_button.set_sensitive(False)
        self.outputs_group.set_header_suffix(self.apply_button)
        g = self.group("Brightness and colour")
        level = system.backlight()
        if level is None:
            note(g, "Brightness", "This display has no brightness control that the system can reach. Use the buttons on the monitor.", "display-brightness-symbolic")
        else:
            self.slider(g, "Brightness", 1, 100, 1, level, lambda v: system.set_backlight(int(v)))
        self.switch(g, "display.night_light", "Night light", "Warmer colours between sunset and sunrise. Needs a graphics driver with colour (gamma) control; "
                    "virtual machines usually don't have it.")
        self.slider(g, "Colour temperature", 2500, 6000, 100, self.settings.get("display.night_temperature"),
                    lambda v: self.settings.set("display.night_temperature", int(v)), marks={2500: "Warm", 6000: "Cool"})

    def shown(self):
        self.pending = {}
        self.apply_button.set_sensitive(False)
        try:
            outs = system.outputs()
        except (system.SystemProblem, OSError, ValueError, subprocess.SubprocessError) as e:
            return self.rows.set([Adw.ActionRow(title="The display list isn't available", subtitle=str(e))])
        rows = []
        for o in outs:
            name = o["name"]
            exp = Adw.ExpanderRow(title=GLib.markup_escape_text(f"{o.get('make') or ''} {o.get('model') or ''}".strip() or name), subtitle=name, expanded=True)
            exp.add_prefix(Gtk.Image(icon_name="video-display-symbolic"))
            modes = sorted({(m["width"], m["height"], round(m["refresh"] * 1000)) for m in o.get("modes", [])}, key=lambda m: (-m[0] * m[1], -m[2]))
            current = next(((m["width"], m["height"], round(m["refresh"] * 1000)) for m in o.get("modes", []) if m.get("current")), None)
            if len(outs) > 1:
                on = Adw.SwitchRow(title="Use this display", active=bool(o.get("enabled")))
                on.connect("notify::active", lambda r, _p, name=name: self.change(name, enabled=r.get_active()))
                exp.add_row(on)
            if modes:
                def hz(value: int) -> str:
                    return f"{value / 1000:.2f}".rstrip("0").rstrip(".")
                best = next(((m["width"], m["height"]) for m in o["modes"] if m.get("preferred")), None)
                row = choice_row("Resolution", [f"{w} × {h}  ·  {hz(r)} Hz" for w, h, r in modes], f"Recommended: {best[0]} × {best[1]}" if best else "")
                if current in modes:
                    row.set_selected(modes.index(current))
                row.connect("notify::selected", lambda r, _p, name=name, modes=modes: self.change(name, mode="{}x{}@{}".format(*modes[r.get_selected()])))
                exp.add_row(row)
            scale = float(o.get("scale") or 1.0)
            scales = sorted(set(SCALES) | {scale})
            row = choice_row("Scale", [f"{round(s * 100)} %" for s in scales], "Makes everything larger on dense screens")
            row.set_selected(scales.index(scale))
            row.connect("notify::selected", lambda r, _p, name=name, scales=scales: self.change(name, scale=scales[r.get_selected()]))
            exp.add_row(row)
            row = choice_row("Orientation", [t for _k, t in TRANSFORMS])
            keys = [k for k, _t in TRANSFORMS]
            row.set_selected(keys.index(o.get("transform")) if o.get("transform") in keys else 0)
            row.connect("notify::selected", lambda r, _p, name=name, keys=keys: self.change(name, transform=keys[r.get_selected()]))
            exp.add_row(row)
            size = o.get("physical_size") or {}
            if size.get("width"):
                inches = math.hypot(size["width"], size["height"]) / 25.4
                exp.add_row(Adw.ActionRow(title="Size", subtitle=f"{inches:.1f}″ ({size['width']} × {size['height']} mm)", css_classes=["property"]))
            rows.append(exp)
        self.rows.set(rows or [Adw.ActionRow(title="No displays were found")])

    def change(self, name: str, **values):
        self.pending.setdefault(name, {}).update(values)
        self.apply_button.set_sensitive(True)

    def apply(self):
        before = dict(self.settings.get("display.outputs"))
        after = {k: dict(v) for k, v in before.items()}
        for name, values in self.pending.items():
            after.setdefault(name, {}).update(values)
        self.settings.set("display.outputs", after)
        self.pending = {}
        self.apply_button.set_sensitive(False)
        left = [15]
        d = Adw.AlertDialog(heading="Keep these display settings?", close_response="revert", default_response="keep")
        d.add_response("revert", "Revert"); d.add_response("keep", "Keep")
        d.set_response_appearance("keep", Adw.ResponseAppearance.SUGGESTED)
        def tick():
            left[0] -= 1
            if left[0] <= 0:
                d.close()
                return False
            d.set_body(f"Reverting to the previous settings in {left[0]} seconds.")
            return True
        d.set_body("Reverting to the previous settings in 15 seconds.")
        timer = GLib.timeout_add_seconds(1, tick)
        def answered(_d, response):
            if left[0] > 0:
                GLib.source_remove(timer)
            left[0] = 0
            if response != "keep":
                self.settings.set("display.outputs", before)
            GLib.timeout_add(900, lambda: self.shown() and False)
        d.connect("response", answered)
        d.present(self.app.get_active_window())


# ------------------------------------------------------------------------------------------------------------- sound
def test_tone(path: Path) -> Path:
    """A short two-note chime, written once to the runtime folder."""
    if not path.exists():
        rate = 44100
        frames = bytearray()
        for n, freq in enumerate((660.0, 880.0)):
            for i in range(int(rate * 0.22)):
                env = min(1.0, i / 600) * max(0.0, 1 - i / (rate * 0.22))
                v = int(9000 * env * math.sin(2 * math.pi * freq * i / rate))
                frames += struct.pack("<hh", v if n == 0 else v // 2, v // 2 if n == 0 else v)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate); w.writeframes(bytes(frames))
    return path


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
        tone = test_tone(Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "nexus-test-tone.wav")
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

    def shown(self):
        if self.client is None:
            try:
                self.client = self.NM.Client.new(None)
            except GLib.Error as e:
                return self.wired.set([Adw.ActionRow(title="NetworkManager isn't running", subtitle=e.message)])
        self.refresh()
        self.timer = self.timer or GLib.timeout_add_seconds(4, self.refresh)

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer); self.timer = 0

    def addresses(self, dev) -> str:
        parts = []
        for cfg in (dev.get_ip4_config(), dev.get_ip6_config()):
            if cfg:
                parts += [a.get_address() for a in cfg.get_addresses() if not a.get_address().startswith("fe80")]
        return ", ".join(parts)

    def ssid(self, obj) -> str:
        data = obj.get_ssid()
        return self.NM.utils_ssid_to_utf8(data.get_data()) if data else ""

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
        self.wired.set(wired or [Adw.ActionRow(title="No wired network adapter was found")])
        self.wifi = wifi
        self.wifi_switch.set_visible(wifi is not None)
        self.scan_button.set_visible(wifi is not None)
        rows = []
        if wifi is None:
            rows.append(Adw.ActionRow(title="No Wi-Fi adapter was found", subtitle="If this computer has one, its driver or firmware may be missing. Check Updates, or connect by cable."))
        else:
            self.wifi_switch.set_active(c.wireless_get_enabled())
            if not c.wireless_hardware_get_enabled():
                rows.append(Adw.ActionRow(title="Wi-Fi is switched off by a hardware switch or key"))
            elif c.wireless_get_enabled():
                active = wifi.get_active_access_point()
                best = {}
                for ap in wifi.get_access_points():
                    name = self.ssid(ap)
                    if name and (name not in best or ap.get_strength() > best[name].get_strength() or (active and ap.get_path() == active.get_path())):
                        best[name] = ap
                for name, ap in sorted(best.items(), key=lambda kv: (not (active and kv[1].get_path() == active.get_path()), -kv[1].get_strength())):
                    rows.append(self.ap_row(name, ap, bool(active and ap.get_path() == active.get_path())))
                if not best:
                    rows.append(Adw.ActionRow(title="No networks in range", subtitle="Press the scan button to look again"))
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

    def ap_row(self, name: str, ap, active: bool) -> Adw.ActionRow:
        strength = ap.get_strength()
        secured = bool(ap.get_wpa_flags() or ap.get_rsn_flags())
        icon = "network-wireless-signal-{}-symbolic".format("excellent" if strength > 75 else "good" if strength > 50 else "ok" if strength > 25 else "weak")
        row = Adw.ActionRow(title=GLib.markup_escape_text(name), subtitle=("Connected · " if active else "") + ("Secured" if secured else "Open: others can read what you send") + f" · {strength} %")
        row.add_prefix(Gtk.Image(icon_name=icon))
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
            self.client.dbus_set_property("/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager", "WirelessEnabled", GLib.Variant("b", row.get_active()), -1, None,
                                          lambda c, r: (self.finish(c.dbus_set_property_finish, r), GLib.timeout_add(1500, lambda: self.refresh() and False)))

    def scan(self):
        if self.wifi:
            self.wifi.request_scan_async(None, lambda d, r: (self.finish(d.request_scan_finish, r, "Couldn't scan"), GLib.timeout_add_seconds(3, lambda: self.refresh() and False)))
            self.app.toast("Scanning…")

    def connect_to(self, name: str, ap, secured: bool):
        NM = self.NM
        known = [c for c in self.wifi.filter_connections(self.client.get_connections()) if c.get_setting_wireless() and self.ssid(c.get_setting_wireless()) == name]
        done = lambda c, r, fin: (self.finish(fin, r, f"Couldn't connect to {name}") and self.app.toast(f"Connecting to {name}…"), GLib.timeout_add_seconds(3, lambda: self.refresh() and False))  # noqa: E731
        if known:
            return self.client.activate_connection_async(known[0], self.wifi, ap.get_path(), None, lambda c, r: done(c, r, c.activate_connection_finish))
        flags = getattr(NM, "80211ApSecurityFlags")
        rsn = ap.get_rsn_flags() | ap.get_wpa_flags()
        if secured and rsn & flags.KEY_MGMT_802_1X:
            return self.app.error("This is an enterprise network", "It needs a user name or certificate. Set it up once with “nmtui” in the Terminal; it then appears here.")

        def start(password: str | None):
            conn = NM.SimpleConnection.new()
            s_con = NM.SettingConnection.new()
            s_con.set_property("id", name); s_con.set_property("type", "802-11-wireless")
            s_wifi = NM.SettingWireless.new()
            s_wifi.set_property("ssid", ap.get_ssid())
            conn.add_setting(s_con); conn.add_setting(s_wifi)
            if password is not None:
                s_sec = NM.SettingWirelessSecurity.new()
                sae_only = bool(rsn & flags.KEY_MGMT_SAE) and not rsn & flags.KEY_MGMT_PSK
                s_sec.set_property("key-mgmt", "sae" if sae_only else "wpa-psk")
                s_sec.set_property("psk", password)
                conn.add_setting(s_sec)
            self.client.add_and_activate_connection_async(conn, self.wifi, ap.get_path(), None, lambda c, r: done(c, r, c.add_and_activate_connection_finish))
        if not secured:
            return start(None)
        entry = secret_entry("Password")
        d = Adw.AlertDialog(heading=f"Password for {name}", extra_child=entry, close_response="cancel", default_response="go")
        d.add_response("cancel", "Cancel"); d.add_response("go", "Connect")
        d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        entry.connect("activate", lambda *_: (d.close(), len(entry.get_text()) >= 8 and start(entry.get_text())))
        d.connect("response", lambda _d, r: r == "go" and (start(entry.get_text()) if len(entry.get_text()) >= 8 else self.app.toast("Wi-Fi passwords have at least 8 characters")))
        d.present(self.app.get_active_window())
        entry.grab_focus()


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
AGENT_PATH = "/org/nexusos/BluetoothAgent"


class Bluetooth(Page):
    def build(self):
        self.power = Adw.SwitchRow(title="Bluetooth")
        self.power.connect("notify::active", self.toggle)
        self.find = button("view-refresh-symbolic", tip="Search for devices", click=self.discover, css=("flat",))
        g = self.group("Bluetooth", suffix=self.find)
        g.add(self.power)
        self.status = Rows(g)
        self.devices_group = self.group("Devices", "Put the device you want to add into pairing mode, then search.")
        self.devices = Rows(self.devices_group)
        self.adapter, self.loading, self.timer, self.agent_id, self.bus, self.names = None, False, 0, 0, None, {}

    @staticmethod
    def has_adapter() -> bool:
        return any(Path("/sys/class/bluetooth").glob("hci*"))

    def shown(self):
        if not self.has_adapter():
            self.adapter = None
            self.power.set_visible(False); self.find.set_visible(False); self.devices_group.set_visible(False)
            self.devices.set([])
            return self.status.set([Adw.ActionRow(title="No Bluetooth adapter was found", subtitle="If this computer has one, it may be switched off in the firmware setup or need firmware "
                                                  "that isn't installed. A USB adapter works as soon as it is plugged in.")])
        self.power.set_visible(True); self.find.set_visible(True); self.devices_group.set_visible(True)
        self.refresh()
        self.timer = self.timer or GLib.timeout_add_seconds(3, self.refresh)

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer); self.timer = 0
        if self.adapter:
            run_async(lambda: system.call(BLUEZ, self.adapter, "org.bluez.Adapter1", "StopDiscovery", timeout=3000), None, lambda _e: None)

    def refresh(self):
        def got(objects):
            self.loading = True
            adapters = {p: i["org.bluez.Adapter1"] for p, i in objects.items() if "org.bluez.Adapter1" in i}
            if not adapters:
                self.status.set([Adw.ActionRow(title="The Bluetooth service has no adapter")])
                self.loading = False
                return
            self.adapter, a = next(iter(adapters.items()))
            self.power.set_active(bool(a.get("Powered")))
            self.power.set_subtitle(f"This computer is visible as “{a.get('Alias', '')}”" if a.get("Powered") else "")
            self.status.set([Adw.ActionRow(title="Searching for devices…")] if a.get("Discovering") else [])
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
        if not self.loading and self.adapter:
            on = row.get_active()
            self.run(lambda: system.call(BLUEZ, self.adapter, "org.freedesktop.DBus.Properties", "Set", "ssv", "org.bluez.Adapter1", "Powered", GLib.Variant("b", on), timeout=8000),
                     what="Couldn't switch Bluetooth", after=self.refresh)

    def discover(self):
        if self.adapter:
            self.ensure_agent()
            self.run(lambda: system.call(BLUEZ, self.adapter, "org.bluez.Adapter1", "StartDiscovery", timeout=8000), lambda _r: self.app.toast("Searching for 30 seconds…"),
                     "Couldn't search", after=self.refresh)
            GLib.timeout_add_seconds(30, lambda: self.hidden_stop() and False)

    def hidden_stop(self):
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


class Input(Page):
    def build(self):
        s = self.settings
        self.layouts, self.variants = xkb_layouts()
        codes = [c for c, _t in self.layouts]
        current = (s.get("input.kb_layout").split(",") + [""])[:2]
        g = self.group("Keyboard")
        self.first = choice_row("Layout", [t for _c, t in self.layouts])
        self.first.set_enable_search(True)
        self.first.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.first.set_selected(codes.index(current[0]) if current[0] in codes else codes.index("us") if "us" in codes else 0)
        self.variant = choice_row("Variant", ["Default"])
        self.second = choice_row("Second layout", ["None"] + [t for _c, t in self.layouts], "Switch between the two with Alt + Shift")
        self.second.set_enable_search(True)
        self.second.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"))
        self.second.set_selected(codes.index(current[1]) + 1 if current[1] in codes else 0)
        for row in (self.first, self.variant, self.second):
            g.add(row)
        self.fill_variants(initial=True)
        self.first.connect("notify::selected", lambda *_: (self.fill_variants(), self.save_layout()))
        self.variant.connect("notify::selected", lambda *_: self.save_layout())
        self.second.connect("notify::selected", lambda *_: self.save_layout())
        self.spin(g, "input.repeat_rate", "Repeat speed", 1, 100, 1, "Characters per second while a key is held")
        self.spin(g, "input.repeat_delay", "Delay before repeating", 100, 2000, 50, "Milliseconds")
        test = Adw.EntryRow(title="Type here to try the layout")
        g.add(test)
        action(g, "Keyboard shortcuts", "All desktop shortcuts on one sheet (Super + /)", "Show", lambda: subprocess.Popen(
            ["busctl", "--user", "call", "org.nexusos.Shell", "/org/nexusos/Shell", "org.nexusos.Shell", "Do", "s", "shortcuts"]))
        g = self.group("Mouse and touchpad")
        self.slider(g, "Pointer speed", -1.0, 1.0, 0.05, s.get("input.pointer_speed"), lambda v: s.set("input.pointer_speed", round(v, 2)), marks={-1.0: "Slow", 0.0: "Default", 1.0: "Fast"})
        self.switch(g, "input.natural_scroll", "Natural scrolling", "Content follows your fingers")
        self.switch(g, "input.tap_to_click", "Tap to click", "Touchpads only")
        self.switch(g, "input.left_handed", "Left-handed", "Swaps the primary and secondary buttons")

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


# ------------------------------------------------------------------------------------------------------------- power
class Power(Page):
    def build(self):
        self.battery_group = self.group("Battery")
        self.battery = Rows(self.battery_group)
        g = self.group("Power mode")
        self.profile = choice_row("Mode", ["…"], "Trades speed against energy use and fan noise")
        self.profile.connect("notify::selected", self.set_profile)
        g.add(self.profile)
        self.profiles, self.loading = [], False
        self.no_profiles = note(g, "Power modes aren't available", "This hardware (or virtual machine) offers no way to change them.")
        g = self.group("When idle", "Times are counted from your last key press or pointer movement.")
        times = duration_choices([0, 60, 120, 300, 600, 900, 1800, 3600])
        self.combo(g, "power.screen_off_after", "Turn the screen off after", times)
        self.combo(g, "power.lock_after", "Lock the screen after", times, "Unlocking asks for your password")
        row = self.combo(g, "power.suspend_after", "Suspend after", duration_choices([0, 900, 1800, 3600, 7200]))
        if not system.can("Suspend"):
            row.set_sensitive(False)
            row.set_subtitle("This computer reports that it can't suspend")
        self.timer = 0

    def refresh(self):
        b = system.battery()
        if b is None:
            self.battery.set([Adw.ActionRow(title="No battery", subtitle="This computer runs on mains power only.")])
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
            n, p = "net.hadess.PowerProfiles", "/net/hadess/PowerProfiles"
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
        n, p = "net.hadess.PowerProfiles", "/net/hadess/PowerProfiles"
        self.run(lambda: system.call(n, p, "org.freedesktop.DBus.Properties", "Set", "ssv", n, "ActiveProfile", GLib.Variant("s", name), timeout=8000), what="Couldn't change the power mode")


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
                                 "NEXUS deliberately has no one-click format button here.")
        self.rows = Rows(self.drives)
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


PAGES = {"display": Display, "sound": Sound, "network": Network, "bluetooth": Bluetooth, "input": Input, "power": Power, "storage": Storage}
__all__ = ["PAGES", "box", "info"]
