"""Switches for Wi-Fi and Bluetooth that answer at once.

A radio needs up to several seconds to come up. What somebody asked for is shown right away and holds until the radio has followed;
if it does not follow, the switch goes back to how things really are."""
from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path

from . import system

log = logging.getLogger("ashref.radios")
RFKILL = "/usr/sbin/rfkill"             # not among the programs a user finds by name
BLUEZ, ADAPTER = "org.bluez", "org.bluez.Adapter1"
PATIENCE = 12.0              # seconds a radio has to follow


class Wish:
    def __init__(self):
        self.on: bool | None = None
        self.until = 0.0

    def ask(self, on: bool) -> None:
        self.on, self.until = on, time.monotonic() + PATIENCE

    def drop(self) -> None:
        self.on = None

    def now(self, real: bool) -> tuple[bool, bool]:
        """How the switch stands, and whether the radio is still on its way there."""
        if self.on is not None and (real == self.on or time.monotonic() > self.until):
            self.on = None
        return (real, False) if self.on is None else (self.on, True)


def has_bluetooth(sys: Path = Path("/sys/class")) -> bool:
    """Whether there is an adapter. Many laptops take it off the bus while it is switched off; its switch (rfkill) stays."""
    if any((sys / "bluetooth").glob("hci*")):
        return True
    for kind in (sys / "rfkill").glob("rfkill*/type"):
        try:
            if kind.read_text().strip() == "bluetooth":
                return True
        except OSError:
            pass
    return False


def set_bluetooth(on: bool, wait=time.sleep) -> None:
    """Switch the adapter and see to it that it happens. Blocks for up to twelve seconds: call it from a thread.

    An adapter that was blocked is not ready the moment it is freed: BlueZ refuses for some tenths of a second, and an adapter
    that had left the bus has to be found again first."""
    if on:
        try:
            subprocess.run([RFKILL, "unblock", "bluetooth"], capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("rfkill: %s", e)
    end, problem = time.monotonic() + PATIENCE - 1, None
    while time.monotonic() < end:
        try:
            things = system.call(BLUEZ, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", reply="(a{oa{sa{sv}}})", timeout=4000)
            found = {path: i[ADAPTER] for path, i in things.items() if ADAPTER in i}
            if not found and not on:
                return
            for path, a in found.items():
                if bool(a.get("Powered")) != on:
                    from .ui import GLib
                    system.call(BLUEZ, path, "org.freedesktop.DBus.Properties", "Set", "ssv", ADAPTER, "Powered", GLib.Variant("b", on), timeout=8000)
            if found:
                return
            problem = system.SystemProblem("No Bluetooth adapter answered")
        except system.SystemProblem as e:
            problem = e
        wait(0.3)
    raise problem or system.SystemProblem("Bluetooth didn't answer")
