"""Observable system state for the panel and quick settings: network, Bluetooth, sound, battery, brightness."""
from __future__ import annotations

import logging
import subprocess

import gi

from ..core import system
from ..core.ui import Gio, GLib, GObject, run_async

gi.require_version("NM", "1.0")
from gi.repository import NM  # noqa: E402

log = logging.getLogger("nexus.status")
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

    # -- network
    def _nm_ready(self, _src, res):
        try:
            self.nm = NM.Client.new_finish(res)
        except GLib.Error as e:
            log.warning("NetworkManager is not available: %s", e.message)
            return
        for sig in ("notify::state", "notify::wireless-enabled", "notify::primary-connection", "notify::connectivity",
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

    def bluetooth_on(self) -> bool:
        a = self.adapter()
        v = a.get_cached_property("Powered") if a else None
        return bool(v and v.unpack())

    def set_bluetooth(self, on: bool):
        if a := self.adapter():
            if on:
                subprocess.run(["rfkill", "unblock", "bluetooth"], capture_output=True, timeout=5)
            a.call("org.freedesktop.DBus.Properties.Set", GLib.Variant("(ssv)", ("org.bluez.Adapter1", "Powered", GLib.Variant("b", on))),
                   0, 5000, None, lambda p, r: _finish(p, r))


def _finish(proxy, res):
    try:
        proxy.call_finish(res)
    except GLib.Error as e:
        log.warning("%s", e.message)


def wifi_icon(strength: int) -> str:
    level = "none" if strength < 10 else "weak" if strength < 35 else "ok" if strength < 55 else "good" if strength < 80 else "excellent"
    return f"network-wireless-signal-{level}-symbolic"
