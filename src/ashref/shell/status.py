"""Observable system state for the panel and quick settings: network, Bluetooth, sound, battery, brightness."""
from __future__ import annotations

import logging

import gi

from ..core import nets, radios, system
from ..core.ui import Gio, GLib, GObject, run_async

gi.require_version("NM", "1.0")
from gi.repository import NM  # noqa: E402

log = logging.getLogger("ashref.status")
PROFILES, PROFILES_AT = "org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles"


class Status(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ()), "recording": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__()
        self.audio: dict | None = None
        self.battery: dict | None = None
        self.nm: NM.Client | None = None
        self.bt: Gio.DBusObjectManagerClient | None = None
        self._audio_timer = 0
        self.wish = {"wifi": radios.Wish(), "bluetooth": radios.Wish()}
        self.profile, self.profiles = "", []              # power-profiles-daemon: the one in use, and those this computer has
        NM.Client.new_async(None, self._nm_ready)
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        bus.signal_subscribe("org.freedesktop.UPower", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                             "/org/freedesktop/UPower/devices/DisplayDevice", None, 0, lambda *_: self.load_battery())
        Gio.DBusObjectManagerClient.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START,
                                                "org.bluez", "/", None, None, None, self._bt_ready)
        bus.signal_subscribe(PROFILES, "org.freedesktop.DBus.Properties", "PropertiesChanged", PROFILES_AT, None, 0, lambda *_: self.load_profiles())
        self.load_battery()
        self.load_profiles()
        self._watch_audio()

    def notify_change(self, *_):
        self.emit("changed")

    # -- battery
    def load_battery(self):
        def done(b):
            if b != self.battery:
                self.battery = b
                self.emit("changed")
        run_async(system.battery, done)

    # -- power profiles
    def load_profiles(self):
        def ask():
            p = system.call(PROFILES, PROFILES_AT, "org.freedesktop.DBus.Properties", "GetAll", "s", PROFILES, timeout=8000)
            order = ["power-saver", "balanced", "performance"]
            # The service lists its modes even where nothing carries them out: every driver is then "placeholder".
            real = any(x.get(k) not in (None, "", "placeholder") for x in p["Profiles"] for k in ("CpuDriver", "PlatformDriver", "Driver"))
            return p["ActiveProfile"], sorted((x["Profile"] for x in p["Profiles"] if real), key=lambda n: order.index(n) if n in order else 9)

        def done(found):
            if found != (self.profile, self.profiles):
                self.profile, self.profiles = found
                self.emit("changed")
        run_async(ask, done, lambda e: log.info("no power profiles: %s", e))

    def set_profile(self, name: str):
        run_async(lambda: system.call(PROFILES, PROFILES_AT, "org.freedesktop.DBus.Properties", "Set", "ssv", PROFILES, "ActiveProfile", GLib.Variant("s", name)),
                  failed=lambda e: log.warning("power profile: %s", e))

    # -- audio: `pactl subscribe` prints one line per change
    def _watch_audio(self) -> bool:
        self.load_audio()
        try:
            proc = Gio.Subprocess.new(["pactl", "subscribe"], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            log.warning("no audio events: %s", e.message)
            return False
        stream = Gio.DataInputStream.new(proc.get_stdout_pipe())

        def line(s, res):
            try:
                text = s.read_line_finish_utf8(res)[0]
            except GLib.Error:
                text = None
            if text is None:
                GLib.timeout_add_seconds(5, self._watch_audio)  # the sound server restarted
                return
            if "source" in text:
                self.emit("recording")                          # somebody may have begun or stopped to record
            if ("sink" in text or "source" in text or "server" in text) and not self._audio_timer:
                self._audio_timer = GLib.timeout_add(60, self._audio_flush)
            s.read_line_async(0, None, line)
        stream.read_line_async(0, None, line)
        return False

    def _audio_flush(self):
        self._audio_timer = 0
        self.load_audio()
        return False

    def load_audio(self):
        def done(a):
            if a != self.audio:
                self.audio = a
                self.emit("changed")
        run_async(system.audio, done)

    def volume_icon(self) -> str:
        a = self.audio
        if a is None or a["muted"] or a["volume"] == 0:
            return "audio-volume-muted-symbolic"
        return f"audio-volume-{'low' if a['volume'] < 34 else 'medium' if a['volume'] < 67 else 'high'}-symbolic"

    # -- radios: see core/radios.py
    def _ask(self, radio: str, on: bool):
        self.wish[radio].ask(on)
        self.emit("changed")
        GLib.timeout_add(int(radios.PATIENCE * 1000) + 100, lambda: self.emit("changed") and False)       # it has followed by then, or not

    def _failed(self, radio: str, e):
        log.warning("%s: %s", radio, e)
        self.wish[radio].drop()
        self.emit("changed")

    def wifi(self) -> tuple[bool, bool]:
        """Whether Wi-Fi is on, and whether it is only just being switched."""
        return self.wish["wifi"].now(bool(self.nm and self.nm.wireless_get_enabled()))

    def set_wifi(self, on: bool):
        def done(c, res):
            try:
                c.dbus_set_property_finish(res)
            except GLib.Error as e:
                self._failed("wifi", e.message)
        if self.nm:
            self._ask("wifi", on)
            self.nm.dbus_set_property("/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager", "WirelessEnabled", GLib.Variant("b", on), -1, None, done)

    # -- network
    def _nm_ready(self, _src, res):
        try:
            self.nm = NM.Client.new_finish(res)
        except GLib.Error as e:
            log.warning("NetworkManager is not available: %s", e.message)
            return
        for sig in ("notify::state", "notify::wireless-enabled", "notify::primary-connection", "notify::connectivity", "notify::wireless-hardware-enabled",
                    "device-added", "device-removed"):
            self.nm.connect(sig, self.notify_change)
        self.emit("changed")

    def wifi_device(self):
        return next((d for d in self.nm.get_devices() if d.get_device_type() == NM.DeviceType.WIFI), None) if self.nm else None

    def network(self) -> dict:
        """{'kind': none|wired|wifi|connecting|unavailable, 'label', 'icon'}"""
        if not self.nm or not self.nm.get_nm_running():
            return {"kind": "unavailable", "label": "Not available", "icon": "network-offline-symbolic"}
        if self.nm.get_state() == NM.State.CONNECTING:
            return {"kind": "connecting", "label": "Connecting…", "icon": "network-wireless-acquiring-symbolic"}
        conn = self.nm.get_primary_connection()
        if conn is None:
            return {"kind": "none", "label": "Not connected", "icon": "network-offline-symbolic"}
        if conn.get_connection_type() == "802-11-wireless":
            dev = next(iter(conn.get_devices()), None)
            ap = dev.get_active_access_point() if dev and hasattr(dev, "get_active_access_point") else None
            return {"kind": "wifi", "label": conn.get_id(), "icon": wifi_icon(ap.get_strength() if ap else 0)}
        return {"kind": "wired", "label": "Wired" if conn.get_connection_type() == "802-3-ethernet" else conn.get_id(),
                "icon": "network-wired-symbolic"}

    def wifi_name(self) -> str:
        """The wireless network this computer has joined, also when another connection is the one in use."""
        device = self.wifi_device()
        ap = device.get_active_access_point() if device and device.get_state() == NM.DeviceState.ACTIVATED else None
        return nets.ssid(ap) if ap else ""

    # -- bluetooth
    def _bt_ready(self, _src, res):
        try:
            self.bt = Gio.DBusObjectManagerClient.new_for_bus_finish(res)
        except GLib.Error as e:
            log.info("Bluetooth is not available: %s", e.message)
            return
        for sig in ("object-added", "object-removed", "interface-proxy-properties-changed", "notify::name-owner"):
            self.bt.connect(sig, self.notify_change)
        self.emit("changed")

    def adapter(self) -> Gio.DBusProxy | None:
        for o in self.bt.get_objects() if self.bt else []:
            if p := o.get_interface("org.bluez.Adapter1"):
                return p
        return None

    def bluetooth(self) -> tuple[bool, bool]:
        """Whether Bluetooth is on, and whether it is only just being switched."""
        a = self.adapter()
        v = a.get_cached_property("Powered") if a else None
        return self.wish["bluetooth"].now(bool(v and v.unpack()))

    def bluetooth_on(self) -> bool:
        return self.bluetooth()[0]

    def set_bluetooth(self, on: bool):
        self._ask("bluetooth", on)
        run_async(lambda: radios.set_bluetooth(on), failed=lambda e: self._failed("bluetooth", e))


def wifi_icon(strength: int) -> str:
    level = "none" if strength < 10 else "weak" if strength < 35 else "ok" if strength < 55 else "good" if strength < 80 else "excellent"
    return f"network-wireless-signal-{level}-symbolic"
