"""Client side of the system: ashrefd plus the standard D-Bus services. No function here blocks for long."""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from pathlib import Path

import gi
from gi.repository import Gio, GLib

log = logging.getLogger("ashref.system")
AUTH = Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION


class SystemProblem(RuntimeError):
    pass


def clean_error(e: GLib.Error) -> str:
    remote = Gio.DBusError.get_remote_error(e)
    Gio.DBusError.strip_remote_error(e)
    if remote and "NotAuthorized" in remote or "not authorized" in e.message.lower():
        return "This action wasn't authorized."
    return e.message


def call(name: str, path: str, iface: str, method: str, sig: str = "", *args, reply: str | None = None,
         session: bool = False, timeout: int = 120_000):
    """One synchronous D-Bus call. Use it from a worker thread when it may prompt for a password."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION if session else Gio.BusType.SYSTEM, None)
    try:
        r = bus.call_sync(name, path, iface, method, GLib.Variant(f"({sig})", args) if sig else None,
                          GLib.VariantType(reply) if reply else None, AUTH, timeout, None)
    except GLib.Error as e:
        raise SystemProblem(clean_error(e)) from None
    out = r.unpack()
    return out[0] if len(out) == 1 else out or None


def prop(name: str, path: str, iface: str, key: str, session: bool = False):
    return call(name, path, "org.freedesktop.DBus.Properties", "Get", "ss", iface, key, session=session, timeout=5000)


def ashrefd(method: str, sig: str = "", *args):
    return call("org.ashrefos.System1", "/org/ashrefos/System1", "org.ashrefos.System1", method, sig, *args, timeout=1_800_000)


def firewall() -> dict:
    return json.loads(ashrefd("GetFirewall"))


# -- power and session
def login1(method: str) -> None:
    call("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", method, "b", True)


def can(method: str) -> bool:
    try:
        return call("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", f"Can{method}",
                    timeout=5000) in ("yes", "challenge")
    except SystemProblem:
        return False


def battery() -> dict | None:
    """The combined battery reported by UPower, or None on machines without one."""
    path, name = "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower"
    try:
        p = call(name, path, "org.freedesktop.DBus.Properties", "GetAll", "s", f"{name}.Device", timeout=5000)
    except SystemProblem:
        return None
    if not p.get("IsPresent") or p.get("Type") != 2:
        return None
    return {"percent": round(p["Percentage"]), "charging": p["State"] in (1, 4, 5), "icon": p["IconName"],
            "to_empty": p["TimeToEmpty"], "to_full": p["TimeToFull"]}


PORTABLE = {8, 9, 10, 11, 14, 30, 31, 32}               # SMBIOS chassis types: laptop, notebook, sub-notebook, tablet, convertible, detachable


def portable(root: Path = Path("/sys/class")) -> bool:
    """Whether this is a laptop or a tablet: it has a battery of its own, or its maker says so. The battery of a mouse doesn't count."""
    for supply in (root / "power_supply").glob("*"):
        try:
            if (supply / "type").read_text().strip() == "Battery" and not ((supply / "scope").exists() and (supply / "scope").read_text().strip() == "Device"):
                return True
        except OSError:
            continue
    try:
        return int((root / "dmi/id/chassis_type").read_text()) in PORTABLE
    except (OSError, ValueError):
        return False


def on_battery(root: Path = Path("/sys/class/power_supply")) -> bool:
    """Whether the computer runs on its own battery now: it has one, and nothing that charges it is connected."""
    def read(supply, what):
        try:
            return (supply / what).read_text().strip()
        except OSError:
            return ""
    own = [s for s in root.glob("*") if read(s, "scope") != "Device"]                      # not the battery of a mouse
    return any(read(s, "type") == "Battery" for s in own) and not any(read(s, "type") != "Battery" and read(s, "online") not in ("", "0") for s in own)


# -- audio through the PulseAudio protocol served by PipeWire
def _pactl(*args) -> str:
    p = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=5, env={**os.environ, "LC_ALL": "C"})
    if p.returncode:
        raise SystemProblem(p.stderr.strip() or "The sound system isn't running.")
    return p.stdout


def audio(kind: str = "sink") -> dict | None:
    """Volume and mute state of the default device, or None when there is no such device."""
    try:
        devices = json.loads(_pactl("-f", "json", "list", f"{kind}s") or "[]")
        default = _pactl(f"get-default-{kind}").strip()
    except (SystemProblem, ValueError, OSError, subprocess.TimeoutExpired):
        return None
    devices = [d for d in devices if not d["name"].endswith(".monitor") and d["name"] != "auto_null"]
    d = next((d for d in devices if d["name"] == default), None)
    if d is None:
        return None
    levels = [int(v["value_percent"].strip().rstrip("%")) for v in d["volume"].values()]
    return {"name": d["name"], "label": d["description"], "volume": max(levels, default=0), "muted": d["mute"],
            "devices": [(x["name"], x["description"]) for x in devices]}


def set_volume(percent: int, kind: str = "sink") -> None:
    _pactl(f"set-{kind}-volume", f"@DEFAULT_{kind.upper()}@", f"{max(0, min(150, int(percent)))}%")


def set_mute(state: bool, kind: str = "sink") -> None:
    _pactl(f"set-{kind}-mute", f"@DEFAULT_{kind.upper()}@", "1" if state else "0")


def set_default_device(name: str, kind: str = "sink") -> None:
    _pactl(f"set-default-{kind}", name)


# -- screen brightness
def backlight() -> int | None:
    for d in sorted(Path("/sys/class/backlight").glob("*")):
        try:
            return round(100 * int((d / "brightness").read_text()) / int((d / "max_brightness").read_text()))
        except (OSError, ValueError, ZeroDivisionError):
            continue
    return None


def set_backlight(percent: int) -> None:
    subprocess.run(["brightnessctl", "--quiet", "--class=backlight", "set", f"{max(1, min(100, int(percent)))}%"], check=True, timeout=5)


# -- displays
def outputs() -> list[dict]:
    p = subprocess.run(["wlr-randr", "--json"], capture_output=True, text=True, timeout=5)
    if p.returncode:
        raise SystemProblem("The display list isn't available.")
    return json.loads(p.stdout)


# -- hardware and software summary
def summary() -> dict:
    import platform
    import psutil
    cpu = next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                if l.startswith("model name")), platform.machine())
    release = platform.freedesktop_os_release()

    def dmi(n):
        try:
            return Path(f"/sys/class/dmi/id/{n}").read_text().strip()
        except OSError:
            return ""
    disk = psutil.disk_usage("/")
    return {"os": release.get("PRETTY_NAME", "Ashref OS"), "kernel": platform.release(), "host": platform.node(),
            "device": " ".join(x for x in (dmi("sys_vendor"), dmi("product_name")) if x) or "Unknown", "cpu": cpu,
            "threads": os.cpu_count(), "memory": psutil.virtual_memory().total, "disk_total": disk.total,
            "disk_free": disk.free, "firmware": "UEFI" if Path("/sys/firmware/efi").exists() else "BIOS",
            "virtual": subprocess.run(["systemd-detect-virt", "--vm"], capture_output=True, text=True).stdout.strip()}


def gpu_names() -> list[str]:
    try:
        out = subprocess.run(["lspci", "-mm"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = []
    for line in out.splitlines():
        f = re.findall(r'"([^"]*)"', line)
        if len(f) >= 3 and re.search("VGA|3D|Display", f[0]):
            found.append(f"{f[1]} {f[2]}")
    return found
