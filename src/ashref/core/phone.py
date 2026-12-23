"""The link to a phone. KDE Connect does the work (ashref-phone.service); this talks to it over the session bus."""
from __future__ import annotations

from . import system

NAME, ROOT = "org.kde.kdeconnect", "/modules/kdeconnect"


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
    _call(f"{ROOT}/devices/{ident}", f"{NAME}.device", method)


def ring(ident: str) -> None:
    _call(f"{ROOT}/devices/{ident}/findmyphone", f"{NAME}.device.findmyphone", "ring")


def clipboard(ident: str) -> None:
    _call(f"{ROOT}/devices/{ident}/clipboard", f"{NAME}.device.clipboard", "sendClipboard")


def send(ident: str, uris: list[str]) -> None:
    for uri in uris:
        _call(f"{ROOT}/devices/{ident}/share", f"{NAME}.device.share", "shareUrl", "s", uri)
