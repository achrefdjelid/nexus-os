"""The link to a phone. KDE Connect does the work (ashref-phone.service); this talks to it over the session bus."""
from __future__ import annotations

import contextlib
import re
import subprocess

from . import paths, system

NAME, ROOT = "org.kde.kdeconnect", "/modules/kdeconnect"
KEPT = paths.CONFIG.parent / "kdeconnect"        # its own settings


def _call(path: str, interface: str, method: str, signature: str = "", *args):
    return system.call(NAME, path, interface, method, signature, *args, session=True, timeout=6000)


def _all(path: str, interface: str) -> dict:
    return _call(path, "org.freedesktop.DBus.Properties", "GetAll", "s", interface)


def devices() -> list[dict]:
    """Phones and computers in reach, and those that were paired before."""
    out = []
    for ident in _call(ROOT, f"{NAME}.daemon", "devices"):
        at = f"{ROOT}/devices/{ident}"
        p = _all(at, f"{NAME}.device")
        d = {"id": ident, "name": str(p.get("name", ident)), "type": str(p.get("type", "phone")), "reachable": bool(p.get("isReachable")), "paired": bool(p.get("isPaired")),
             "asks": bool(p.get("isPairRequestedByPeer")), "asked": bool(p.get("isPairRequested")), "code": str(p.get("verificationKey", "")), "battery": None, "charging": False}
        if d["reachable"] and d["paired"]:
            try:
                b = _all(f"{at}/battery", f"{NAME}.device.battery")
                d |= {"battery": b["charge"] if b.get("charge", -1) >= 0 else None, "charging": bool(b.get("isCharging"))}
            except (system.SystemProblem, KeyError):
                pass                                        # a computer without one, or not told yet
        if d["reachable"] or d["paired"]:
            out.append(d)
    return sorted(out, key=lambda d: (not d["asks"], not d["paired"], d["name"].lower()))


def look() -> None:
    """Announce this computer again, for a phone that has just joined the network."""
    _call(ROOT, f"{NAME}.daemon", "forceOnNetworkChange")


def device(ident: str, method: str) -> None:
    if method not in ("requestPairing", "acceptPairing", "cancelPairing", "unpair"):
        raise ValueError(method)
    if method in ("requestPairing", "acceptPairing"):
        with contextlib.suppress(OSError, ValueError):
            _no_secrets(ident)                              # before the pairing, which is when KDE Connect reads it
    _call(f"{ROOT}/devices/{ident}", f"{NAME}.device", method)


def ring(ident: str) -> None:
    _call(f"{ROOT}/devices/{ident}/findmyphone", f"{NAME}.device.findmyphone", "ring")


def clipboard(ident: str) -> None:
    _call(f"{ROOT}/devices/{ident}/clipboard", f"{NAME}.device.clipboard", "sendClipboard")


def send(ident: str, uris: list[str]) -> None:
    for uri in uris:
        _call(f"{ROOT}/devices/{ident}/share", f"{NAME}.device.share", "shareUrl", "s", uri)


# -- copied passwords stay on this computer
def paired() -> list[str]:
    """The ids of the phones that were paired, from KDE Connect's own list; it needn't run."""
    try:
        return re.findall(r"^\[([\w-]+)\]\s*$", (KEPT / "trusted_devices").read_text("utf-8", "replace"), re.M | re.A)
    except OSError:
        return []


def _no_secrets(ident: str) -> bool:
    """KDE Connect shares the clipboard, and also what is marked as a password unless it is told not to. True when that was written now;
    a choice that is there already stays."""
    if not re.fullmatch(r"[\w-]+", ident, re.A):
        raise ValueError(ident)
    at = KEPT / ident / "kdeconnect_clipboard" / "config"
    lines = at.read_text().splitlines() if at.exists() else []
    if any(x.split("=", 1)[0].strip() == "sendPassword" for x in lines):
        return False
    if "[General]" not in lines:
        lines.insert(0, "[General]")
    lines.insert(lines.index("[General]") + 1, "sendPassword=false")
    paths.atomic_write(at, "\n".join(lines) + "\n")
    return True


def keep_secrets() -> None:
    """For every paired phone. The link starts again when something was written, because it reads its settings only then. Not on the main loop."""
    if any([_no_secrets(i) for i in paired()]):
        subprocess.run(["systemctl", "--user", "try-restart", "ashref-phone.service"], capture_output=True, timeout=60, check=False)
