"""Global search: applications, settings pages, actions, calculator, files and plugins, ranked together."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import calc

PAGES = [  # id, title, keywords, icon
    ("home", "Overview", "settings home start summary", "user-home-symbolic"),
    ("account", "Account", "my name picture photo avatar password profile sign in online", "avatar-default-symbolic"),
    ("templates", "Templates", "design theme look style whole glass atelier denim haven monolith onyx aurora clay ember skin", "preferences-desktop-appearance-symbolic"),
    ("appearance", "Style", "appearance theme dark light day night accent colour color effects blur glass transparency", "applications-graphics-symbolic"),
    ("wallpaper", "Wallpaper", "background picture desktop appearance", "folder-pictures-symbolic"),
    ("fonts", "Text and letters", "font text typeface letters bold size thickness sharp appearance", "preferences-desktop-font-symbolic"),
    ("icons", "Icons", "icon set pictures applications apps symbols custom own change template", "view-app-grid-symbolic"),
    ("animations", "Animations", "motion movement effects minimise minimize slide zoom fire speed transition elastic wobbly cube taskbar hide", "media-playlist-shuffle-symbolic"),
    ("taskbar", "Dock and taskbar", "panel dock bar top side panel layout studio position left right top bottom hide size pinned clock workspaces", "view-dual-symbolic"),
    ("desktop", "Desktop and widgets", "icons trash clock calendar performance widgets time at the computer usage count", "user-desktop-symbolic"),
    ("display", "Displays", "monitor screen resolution scaling scale refresh rate hz arrange arrangement second main night light brightness rotate", "video-display-symbolic"),
    ("driver", "Graphics driver", "nvidia geforce card gpu install driver nouveau video games", "ashref-chip-symbolic"),
    ("sound", "Sound", "audio volume speaker microphone output input", "audio-speakers-symbolic"),
    ("keyboard", "Keyboard", "layout language arabic french shortcuts repeat typing num lock caps lock", "input-keyboard-symbolic"),
    ("mouse", "Mouse and touchpad", "pointer speed acceleration scroll scrolling wheel buttons left-handed cursor tap", "input-mouse-symbolic"),
    ("power", "Power and battery", "energy performance saver mode charge", "battery-symbolic"),
    ("sleep", "Screen and sleep", "suspend idle screen off never stay awake turn off shut down by itself minutes", "weather-clear-night-symbolic"),
    ("lock", "Password and lock", "lock screen password automatic login sign in without password restart wake ask", "system-lock-screen-symbolic"),
    ("storage", "Storage", "disk partition drive usb mount space", "drive-harddisk-symbolic"),
    ("network", "Network", "wifi wi-fi internet ethernet wireless hotspot", "network-wireless-symbolic"),
    ("bluetooth", "Bluetooth", "headset pair wireless device", "bluetooth-symbolic"),
    ("phone", "Phone link", "kde connect android iphone mobile pair files clipboard ring", "phone-symbolic"),
    ("apps", "Applications", "installed default startup autostart remove uninstall browser", "view-grid-symbolic"),
    ("developer", "Developer and designer packs", "programming tools git github vscode visual studio code codeblocks docker python node nodejs npm java php go rust gcc c++ cmake compiler design gimp inkscape krita blender scribus darktable kdenlive fonts drawing", "ashref-code-symbolic"),
    ("assistant", "Assistant", "ai model claude ollama api key offline", "ashref-spark-symbolic"),
    ("notifications", "Notifications and focus", "do not disturb silence quiet alerts apps timetable study work mode distraction", "ashref-bell-symbolic"),
    ("search", "Search and clipboard", "index files content copied text pictures history paste", "system-search-symbolic"),
    ("plugins", "Plugins", "extensions add-ons", "application-x-addon-symbolic"),
    ("accessibility", "Accessibility", "contrast large text screen reader magnifier zoom on-screen keyboard motion", "preferences-desktop-accessibility-symbolic"),
    ("privacy", "Privacy", "camera microphone webcam files internet permissions rights access apps allow block", "ashref-privacy-symbolic"),
    ("security", "Security", "firewall ports audit log apparmor protection", "security-high-symbolic"),
    ("users", "Users", "accounts people administrator add remove", "system-users-symbolic"),
    ("updates", "Updates and recovery", "upgrade update repair restore automatic version", "software-update-available-symbolic"),
    ("snapshots", "Snapshots", "go back undo restore system rollback before update recovery", "document-revert-symbolic"),
    ("backup", "Backup", "my files home folder copy restore", "document-save-symbolic"),
    ("services", "Background services", "systemd daemon startup running", "system-run-symbolic"),
    ("about", "About this computer", "version system hardware device name hostname memory processor graphics", "computer-symbolic"),
]
ACTIONS = [  # shell action, title, keywords, icon
    ("lock", "Lock the screen", "lock secure", "system-lock-screen-symbolic"),
    ("power-menu", "Shut down or restart", "power off shutdown reboot restart log out sign out suspend sleep", "system-shutdown-symbolic"),
    ("identify", "Show display numbers", "monitor which screen", "video-display-symbolic"),
    ("screenshot", "Take a screenshot", "screen capture print", "camera-photo-symbolic"),
    ("clipboard", "Clipboard history", "paste copy", "edit-paste-symbolic"),
    ("theme", "Switch between dark and light", "dark mode light mode theme", "weather-clear-night-symbolic"),
    ("dnd", "Focus on or off", "do not disturb notifications silence quiet distraction", "notifications-disabled-symbolic"),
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


def find(query: str, apps=(), files=None, plugins=None, limit: int = 12, spaces=()) -> list[Result]:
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
    for sp in spaces:
        if s := score(query, sp.name, "workspace space open " + sp.kind):
            out.append(Result("action", sp.name, "Open this workspace", sp.sign, f"space-open {sp.id}", s + 5))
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
