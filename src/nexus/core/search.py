"""Global search: applications, settings pages, actions, calculator, files and plugins, ranked together."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import calc

PAGES = [  # id, title, keywords, icon
    ("appearance", "Appearance", "theme dark light accent colour color wallpaper background effects blur animation", "applications-graphics-symbolic"),
    ("desktop", "Desktop and panel", "taskbar dock clock widgets icons workspaces virtual desktops", "user-desktop-symbolic"),
    ("display", "Displays", "monitor screen resolution scaling scale refresh rate night light brightness rotate", "video-display-symbolic"),
    ("sound", "Sound", "audio volume speaker microphone output input", "audio-speakers-symbolic"),
    ("network", "Network", "wifi wi-fi internet ethernet wireless hotspot", "network-wireless-symbolic"),
    ("bluetooth", "Bluetooth", "headset pair wireless device", "bluetooth-symbolic"),
    ("input", "Keyboard and mouse", "touchpad pointer layout language shortcuts repeat typing", "input-keyboard-symbolic"),
    ("power", "Power and battery", "sleep suspend lock idle energy performance", "battery-symbolic"),
    ("storage", "Storage", "disk partition drive usb mount space", "drive-harddisk-symbolic"),
    ("users", "Users", "account password administrator login", "system-users-symbolic"),
    ("security", "Security", "firewall ports audit log apparmor", "security-high-symbolic"),
    ("apps", "Applications", "installed default startup autostart remove uninstall", "view-grid-symbolic"),
    ("services", "Background services", "systemd daemon startup running", "system-run-symbolic"),
    ("updates", "Updates and recovery", "upgrade update repair restore automatic", "software-update-available-symbolic"),
    ("backup", "Backup", "snapshot restore copy", "document-save-symbolic"),
    ("accessibility", "Accessibility", "contrast large text screen reader magnifier zoom on-screen keyboard", "preferences-desktop-accessibility-symbolic"),
    ("search", "Search", "index files content", "system-search-symbolic"),
    ("assistant", "Assistant", "ai claude ollama api key", "user-available-symbolic"),
    ("plugins", "Plugins", "extensions add-ons", "application-x-addon-symbolic"),
    ("about", "About this computer", "version system hardware device name hostname memory processor", "computer-symbolic"),
]
ACTIONS = [  # shell action, title, keywords, icon
    ("lock", "Lock the screen", "lock secure", "system-lock-screen-symbolic"),
    ("power-menu", "Shut down or restart", "power off shutdown reboot restart log out sign out suspend sleep", "system-shutdown-symbolic"),
    ("screenshot", "Take a screenshot", "screen capture print", "camera-photo-symbolic"),
    ("clipboard", "Clipboard history", "paste copy", "edit-paste-symbolic"),
    ("theme", "Switch between dark and light", "dark mode light mode theme", "weather-clear-night-symbolic"),
    ("dnd", "Do not disturb", "notifications silence quiet", "notifications-disabled-symbolic"),
]


@dataclass
class Result:
    kind: str
    title: str
    subtitle: str
    icon: Any
    target: Any
    score: float = field(default=0)


def score(query: str, title: str, extra: str = "") -> float:
    """0 means no match. Prefix beats word start beats substring beats keywords beats scattered letters."""
    q, t = query.casefold().strip(), title.casefold()
    if not q:
        return 0
    if t == q:
        return 100
    if t.startswith(q):
        return 90 - min(len(t), 40) / 10
    words = t.replace("-", " ").split()
    if any(w.startswith(q) for w in words):
        return 75
    if q in t:
        return 60
    parts = q.split()
    pool = words + extra.casefold().split()
    if all(any(w.startswith(p) for w in pool) for p in parts):
        return 48
    if len(q) >= 3:
        it = iter(t)
        if all(c in it for c in q) and len(q) * 2 >= len(t.replace(" ", "")):
            return 25
    return 0


def find(query: str, apps=(), files=None, plugins=None, limit: int = 12) -> list[Result]:
    """`apps` are Gio.AppInfo-like objects, `files` is a callable returning paths, `plugins` a callable returning dicts."""
    out: list[Result] = []
    query = query.strip()
    if not query:
        return out
    if any(c.isdigit() for c in query) and any(c in "+-*/^%!(×÷" or c.isalpha() for c in query):
        try:
            value = calc.pretty(calc.evaluate(query))
            out.append(Result("calc", value, f"{query} =", "accessories-calculator-symbolic", value, 99))
        except calc.CalcError:
            pass
    for a in apps:
        s = score(query, a.get_display_name(), " ".join((a.get_description() or "", " ".join(getattr(a, "get_keywords", list)() or []))))
        if s:
            out.append(Result("app", a.get_display_name(), a.get_description() or "Application", a.get_icon(), a, s + 4))
    for ident, title, words, icon in PAGES:
        if s := score(query, title, words):
            out.append(Result("setting", title, "Settings", icon, ident, s))
    for ident, title, words, icon in ACTIONS:
        if s := score(query, title, words):
            out.append(Result("action", title, "Action", icon, ident, s - 2))
    if files and len(query) >= 2:
        home = os.path.expanduser("~")
        for i, p in enumerate(files(query)):
            path = Path(p)
            s = score(query, path.name) or 22
            out.append(Result("file", path.name, str(path.parent).replace(home, "~", 1), None, path, s * 0.7 - i * 0.1))
    for d in plugins(query) if plugins else ():
        if isinstance(d, dict) and d.get("title") and isinstance(d.get("command"), list):
            out.append(Result("plugin", str(d["title"]), str(d.get("subtitle", "")), str(d.get("icon", "application-x-addon-symbolic")),
                              [str(x) for x in d["command"]], 40))
    return sorted(out, key=lambda r: -r.score)[:limit]
