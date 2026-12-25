"""Joining a wireless network: one way for the Settings and for the quick panel."""
from __future__ import annotations

import gi

gi.require_version("NM", "1.0")
from gi.repository import GLib, NM  # noqa: E402

LEAST = 8                       # letters in a Wi-Fi password


def ssid(thing) -> str:
    data = thing.get_ssid()
    return NM.utils_ssid_to_utf8(data.get_data()) if data else ""


def secured(ap) -> bool:
    return bool(ap.get_wpa_flags() or ap.get_rsn_flags())


def enterprise(ap) -> bool:
    return bool((ap.get_rsn_flags() | ap.get_wpa_flags()) & getattr(NM, "80211ApSecurityFlags").KEY_MGMT_802_1X)


def signal_icon(strength: int) -> str:
    return "network-wireless-signal-{}-symbolic".format("excellent" if strength > 75 else "good" if strength > 50 else "ok" if strength > 25 else "weak")


def in_reach(device) -> list[tuple[str, object, bool]]:
    """(name, access point, in use) for every network once: that in use first, then the strongest."""
    active, best = device.get_active_access_point(), {}
    here = lambda ap: bool(active and ap.get_path() == active.get_path())  # noqa: E731
    for ap in device.get_access_points():
        name = ssid(ap)
        if name and (name not in best or here(ap) or (ap.get_strength() > best[name].get_strength() and not here(best[name]))):
            best[name] = ap
    return [(name, ap, here(ap)) for name, ap in sorted(best.items(), key=lambda kv: (not here(kv[1]), -kv[1].get_strength()))]


def known(client, device, name: str):
    """The saved connection for this network, or None. (Not with the device's own filter_connections: from Python every call of it gives back
    one hold too many on each connection it finds, and after some calls the program falls over.)"""
    for c in client.get_connections():
        radio, about = c.get_setting_wireless(), c.get_setting_connection()
        if radio and ssid(radio) == name and radio.get_mode() in (None, "", "infrastructure") and about.get_interface_name() in (None, "", device.get_iface()):
            return c
    return None


WAITING: set = set()            # connections under way; without somebody holding them they would not be heard of again


def join(client, device, ap, password: str | None, done) -> None:
    """Connect. A saved network needs no password. `done(None)` is called once the connection stands, `done(what went wrong)` when it does not
    come about; a network that was added for it is then taken away again, or its wrong password would be tried for ever."""
    name = ssid(ap)

    def follow(active, fresh: bool):
        def changed(*_):
            """NetworkManager takes the connection apart while it tells of its end: what is done about it waits until that is over."""
            if active in WAITING and active.get_state() in (NM.ActiveConnectionState.ACTIVATED, NM.ActiveConnectionState.DEACTIVATED):
                WAITING.discard(active)
                GLib.idle_add(over, active.get_state(), active.get_state_reason())

        def over(state, why):
            if state == NM.ActiveConnectionState.ACTIVATED:
                return done(None)
            if fresh and (saved := known(client, device, name)):
                saved.delete_async(None, _gone, None)
            R = NM.ActiveConnectionStateReason
            done("The password may be wrong" if why in (R.NO_SECRETS, R.LOGIN_FAILED) or (fresh and password and why == R.DEVICE_DISCONNECTED) else "The network didn't answer")
            return False
        WAITING.add(active)
        active.connect("notify::state", changed)
        changed()

    def finished(finish, fresh):
        def end(_c, result):
            try:
                active = finish(result)
            except GLib.Error as e:
                return done(e.message)
            follow(active, fresh)
        return end
    if (saved := known(client, device, name)) and password is None:
        return client.activate_connection_async(saved, device, ap.get_path(), None, finished(client.activate_connection_finish, False))
    conn, about, radio = NM.SimpleConnection.new(), NM.SettingConnection.new(), NM.SettingWireless.new()
    about.set_property("id", name); about.set_property("type", "802-11-wireless")
    radio.set_property("ssid", ap.get_ssid())
    conn.add_setting(about); conn.add_setting(radio)
    if password is not None:
        flags, has, lock = getattr(NM, "80211ApSecurityFlags"), ap.get_rsn_flags() | ap.get_wpa_flags(), NM.SettingWirelessSecurity.new()
        lock.set_property("key-mgmt", "sae" if has & flags.KEY_MGMT_SAE and not has & flags.KEY_MGMT_PSK else "wpa-psk")
        lock.set_property("psk", password)
        conn.add_setting(lock)
    client.add_and_activate_connection_async(conn, device, ap.get_path(), None, finished(client.add_and_activate_connection_finish, True))


def _gone(connection, result, _data=None):
    try:
        connection.delete_finish(result)
    except GLib.Error:                          # somebody else was quicker
        pass
