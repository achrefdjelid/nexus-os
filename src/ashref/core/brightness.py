"""Brightness of every display, whichever way it can be controlled.

  backlight  a laptop's own panel, through the kernel
  ddc        a monitor's own brightness, over the display cable (DDC/CI, through ddcutil). Most monitors can do it;
             some need it switched on in their menu, and televisions usually cannot.
  dim        neither of these: the desktop darkens the picture it sends. The monitor's lamp stays as it is.
"""
from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading

from . import system

log = logging.getLogger("ashref.brightness")
BUILT_IN = ("eDP", "LVDS", "DSI")
_lock = threading.Lock()               # one conversation at a time: monitors answer slowly and one by one
_ddc: dict[str, dict] | None = None    # connector -> {"bus", "max", "level"}


def parse_detect(text: str) -> dict[str, int]:
    """Connector -> I2C bus number, from `ddcutil detect --terse`. Displays that do not answer are listed as invalid."""
    found: dict[str, int] = {}
    for block in re.split(r"\n(?=\S)", text):
        if not re.match(r"Display \d+", block):
            continue
        bus, drm = re.search(r"/dev/i2c-(\d+)", block), re.search(r"DRM[ _]connector:\s+card\d+-(\S+)", block)
        if bus and drm:
            found[drm[1]] = int(bus[1])
    return found


def parse_level(text: str) -> tuple[int, int] | None:
    """(now, most) from `ddcutil getvcp 10 --terse`: "VCP 10 C 75 100"."""
    m = re.search(r"VCP 10 C (\d+) (\d+)", text)
    return (int(m[1]), int(m[2])) if m and int(m[2]) > 0 else None


def _ddcutil(*args: str, timeout: float = 20) -> str:
    p = subprocess.run(["ddcutil", *args], capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise OSError((p.stderr or p.stdout).strip()[:300] or "ddcutil failed")
    return p.stdout


def find_monitors() -> None:
    """Ask the attached monitors whether they take commands. Takes seconds, so it runs on a thread."""
    global _ddc
    found: dict[str, dict] = {}
    if shutil.which("ddcutil"):
        with _lock:
            try:
                for connector, bus in parse_detect(_ddcutil("detect", "--terse")).items():
                    try:
                        if level := parse_level(_ddcutil("getvcp", "10", "--terse", "--bus", str(bus))):
                            found[connector] = {"bus": bus, "level": level[0], "max": level[1]}
                    except (OSError, subprocess.TimeoutExpired) as e:
                        log.info("%s does not answer: %s", connector, e)
            except (OSError, subprocess.TimeoutExpired) as e:
                log.info("no monitor control: %s", e)
    _ddc = found


def _short(connector: str) -> str:
    return re.sub(r"^HDMI-[AB]-", "HDMI-", connector)


def displays(connectors: list[tuple[str, str]], dimmed: dict) -> list[dict]:
    """One entry per display: {"id", "name", "kind", "level"} with the level in percent. Quick: nothing is asked here."""
    out, panel = [], system.backlight()
    for connector, name in connectors:
        ddc = next((d for c, d in (_ddc or {}).items() if _short(c) == _short(connector)), None)
        if panel is not None and connector.startswith(BUILT_IN):
            out.append({"id": connector, "name": name, "kind": "backlight", "level": panel})
        elif ddc:
            out.append({"id": connector, "name": name, "kind": "ddc", "level": round(100 * ddc["level"] / ddc["max"])})
        else:
            level = dimmed.get(connector, 100)
            out.append({"id": connector, "name": name, "kind": "dim", "level": level if isinstance(level, int) and 20 <= level <= 100 else 100})
    return out


def set_level(entry: dict, percent: int) -> None:
    """Change a backlight or a monitor. (Software dimming is a setting, display.dim, which the shell draws.)"""
    percent = max(1, min(100, int(percent)))
    if entry["kind"] == "backlight":
        system.set_backlight(percent)
    elif entry["kind"] == "ddc":
        with _lock:
            ddc = next((d for c, d in (_ddc or {}).items() if _short(c) == _short(entry["id"])), None)
            if ddc:
                value = round(percent * ddc["max"] / 100)
                _ddcutil("setvcp", "10", str(value), "--bus", str(ddc["bus"]), "--noverify")
                ddc["level"] = value
