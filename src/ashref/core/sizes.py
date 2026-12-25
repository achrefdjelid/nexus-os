"""How large everything is drawn on a display, so that words have about the same size in the hand on a small dense laptop screen and on a
monitor. Read from what the display says about itself; whoever chooses a size keeps it."""
from __future__ import annotations

import re
from pathlib import Path

STEPS = (0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0)
CHOICE = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)           # what is chosen by itself: sizes that stay sharp
LEAST = 1024, 576                                          # room that has to be left for windows, in points
DRM = Path("/sys/class/drm")
PANEL = re.compile(r"(eDP|LVDS|DSI)-")


def room(width: int, height: int, scale: float) -> bool:
    w, h = max(width, height) / scale, min(width, height) / scale
    return w >= LEAST[0] and h >= LEAST[1]


def suits(name: str, width: int, height: int, mm: tuple[int, int]) -> float:
    """The scale for a display of this many pixels and millimetres."""
    if min(mm) < 100 or max(mm) > 1000 or min(width, height) < 600:           # not said, a projector or a television, or too small to give anything away
        return 1.0
    dpi = (width ** 2 + height ** 2) ** 0.5 / ((mm[0] ** 2 + mm[1] ** 2) ** 0.5 / 25.4)
    want = dpi / (122 if PANEL.match(name) else 110)                            # a laptop is nearer to the eyes than a monitor
    return min((s for s in CHOICE if s == 1.0 or room(width, height, s)), key=lambda s: (abs(s - want), s))


def millimetres(edid: bytes) -> tuple[int, int]:
    """The size of the picture as the display gives it: exact in its first timing, else in whole centimetres."""
    if len(edid) < 128 or edid[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return 0, 0
    d = edid[54:72]
    if d[0] or d[1]:
        w, h = d[12] | (d[14] & 0xF0) << 4, d[13] | (d[14] & 0x0F) << 8
        if w > 60 and h > 60:
            return w, h
    return edid[21] * 10, edid[22] * 10


def connected(root: Path = DRM) -> list[tuple[str, int, int, tuple[int, int]]]:
    """The displays that are plugged in: connector, preferred size, millimetres. Works before the desktop has started."""
    out = []
    for at in sorted(root.glob("card*-*")):
        try:
            if (at / "status").read_text().strip() != "connected":
                continue
            size = re.match(r"(\d+)x(\d+)", (at / "modes").read_text())
            if size:
                out.append((at.name.split("-", 1)[1], int(size[1]), int(size[2]), millimetres((at / "edid").read_bytes())))
        except OSError:
            continue
    return out


def plan(displays, chosen: dict) -> dict[str, float]:
    """{connector: scale} for the displays that nobody has chosen a scale for."""
    out = {}
    for name, w, h, mm in displays:
        o = chosen.get(name) or {}
        if m := re.match(r"(\d+)x(\d+)", str(o.get("mode", ""))):
            w, h = int(m[1]), int(m[2])
        if "scale" not in o:
            out[name] = suits(name, w, h, mm)
    return out


def step(now: float, by: int, width: int, height: int) -> float:
    """The next larger or smaller size that leaves enough room on a display of width x height pixels."""
    more = [s for s in STEPS if (s > now + 0.01 if by > 0 else s < now - 0.01) and (by < 0 or room(width, height, s))]
    return (min(more) if by > 0 else max(more)) if more else now
