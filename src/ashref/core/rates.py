"""Every display at the fastest rate it offers.

A monitor names one mode it prefers, and that is often 60 Hz on a panel that can do 144, 165 or 200. The desktop starts there; this
module works out what to switch to. The size of the picture never changes, and a mode somebody chose in Settings stays theirs."""
from __future__ import annotations

import re


def text(mode: dict) -> str:
    return f"{mode['width']}x{mode['height']}@{round(mode['refresh'] * 1000)}"


def label(name: str, o: dict) -> str:
    return " ".join(x for x in (o.get("make"), o.get("model")) if x and x != "(null)") or name


def plan(outs: list[dict], chosen: dict, fast: dict, refused: list) -> tuple[dict, list[dict]]:
    """What to run by itself, {connector: mode}, and what is worth telling: [{"name", "label", "now", "best", "mode", "old", "own"}].

    `chosen` are the user's settings per display, `fast` the modes picked here before, `refused` those that did not work or were
    turned down ("connector mode")."""
    modes, news = {}, []
    for o in outs:
        name, offers = o["name"], o.get("modes") or []
        now = next((m for m in offers if m.get("current")), None)
        if not o.get("enabled", True) or now is None or now["refresh"] <= 0:
            continue
        best = max((m for m in offers if (m["width"], m["height"]) == (now["width"], now["height"]) and f"{name} {text(m)}" not in refused), key=lambda m: m["refresh"], default=now)
        own = bool((chosen.get(name) or {}).get("mode"))
        gain = best["refresh"] > now["refresh"] * 1.05
        if gain:
            news.append({"name": name, "label": label(name, o), "now": round(now["refresh"]), "best": round(best["refresh"]), "mode": text(best), "old": text(now), "own": own})
        if not own and (gain or fast.get(name) == text(now)):
            modes[name] = text(best)
    return modes, news


BUILT_IN = re.compile(r"(eDP|LVDS|DSI)-")


def calm(outs: list[dict], chosen: dict) -> dict:
    """The quiet rate for a laptop's own screen on battery, {connector: mode}: about 60 Hz, where it would run faster. A screen that draws
    144 pictures a second takes much more than one that draws 60. A mode somebody chose in Settings stays."""
    modes = {}
    for o in outs:
        offers = o.get("modes") or []
        now = next((m for m in offers if m.get("current")), None)
        if not BUILT_IN.match(o["name"]) or not o.get("enabled", True) or now is None or (chosen.get(o["name"]) or {}).get("mode"):
            continue
        same = [m for m in offers if (m["width"], m["height"]) == (now["width"], now["height"])]
        quiet = [m for m in same if 59 <= m["refresh"] <= 75]
        if quiet and max(m["refresh"] for m in same) > 75:
            modes[o["name"]] = text(min(quiet, key=lambda m: m["refresh"]))
    return modes


def running(outs: list[dict], name: str, mode: str) -> bool:
    return any(o["name"] == name and any(m.get("current") and text(m) == mode for m in o.get("modes") or []) for o in outs)
