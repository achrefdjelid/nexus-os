#!/usr/bin/env python3
"""Desktop tests on the live image, driven the way a person would: mouse, keyboard, and then a look at the result.

    tests/vm/desktop.py [--keep] [windows] [shell] [apps] [files] [software] [displays] [extras] [session]

Boots out/ashref-os-*.iso in a VM named "qa" (or uses it if it is already running) and runs the named sections, all of
them when none is named. Each section takes about a minute. What a click or key press did is read back from the
compositor (window position, size, state), from the shell's own state report, or from the files on disk, never from
the fact that the click was sent.

Sections
    windows   move, resize, maximise, snap, full screen, minimise, switch, workspaces, close
    shell     launcher, quick settings, notifications, clipboard, theme, volume, screenshot, lock screen (also killed),
              text console, shell crash
    motion    the selection frame on the desktop, the taskbar gliding in and out, and every kind of movement on and off
    apps      every application starts, shows a window, does one real thing where that can be read back, and closes
    files     the unit tests inside the guest, then create / rename / trash / restore / delete in Files
    software  refresh the package lists, find, install, run and remove a package (skipped without internet)
    displays  a second display is plugged in: panel on both, windows move between them, unplugging brings them back
    icons     names, places and sizes of the icons on the desktop
    extras    the optional parts, the title bar under the pointer, three fingers on a touchpad, a model that asks for a command
    topbar    the bar at the top: styles, switched off, no bubbles
    session   sign out, sign in at the login screen (wrong, then right password), settings kept across sessions
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import re
import sys
import tarfile
import threading
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from vm import VM, VMError, WORK  # noqa: E402

SHOTS = WORK / "test-shots"
USER = "ashref"
ICONS = '''import pathlib, re, gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk
Gtk.init()
theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
names = {n for f in pathlib.Path("/usr/lib/ashref/ashref").rglob("*.py") for n in re.findall(r'"([a-z0-9]+(?:-[a-z0-9]+)*-symbolic)"', f.read_text())}
print(sorted(n for n in names if not theme.has_icon(n)))
'''
ALLOW, DECLINE = (907, 605), (972, 605)   # the keys of the assistant's question, right above its field (Atelier, 1280 x 800)
APPS = ["files", "terminal", "browser", "editor", "calculator", "calendar", "notes", "images", "media", "monitor", "store", "archive", "backup",
        "clock", "reader", "screenshot", "welcome", "hub", "workspace", "vault", "weather", "share", "recorder", "memos", "security", "settings"]


def settings_pages() -> list[str]:
    """Every page Settings lists in its sidebar, read from its own source."""
    text = (ROOT / "src/ashref/settings/main.py").read_text()
    groups = text[text.index("GROUPS = "):text.index("ALIASES = ")]
    return re.findall(r'"([a-z]+)"', "".join(re.findall(r"\[([^\[\]]*)\]", groups)))


def demo_password() -> str:
    """The live session's fixed demo password, as the image itself sets it."""
    text = (ROOT / "packaging/installer/root/usr/lib/ashref/live-setup").read_text()
    return re.search(rf'echo "{USER}:([^"]+)" \| chpasswd', text).group(1)


class Desktop:
    def __init__(self, vm: VM):
        self.vm, self.failed, self.count = vm, [], 0
        SHOTS.mkdir(parents=True, exist_ok=True)

    # -- plumbing
    def check(self, what: str, ok: bool, detail: object = "") -> bool:
        self.count += 1
        print(("PASS  " if ok else "FAIL  ") + what + (f"  [{str(detail)[:300]}]" if detail != "" and not ok else ""), flush=True)
        if not ok:
            self.failed.append(what)
        return bool(ok)

    def step(self, what: str, fn, *args, **kw):
        """Run one check that waits for something; a timeout is that check's failure, not the end of the run."""
        try:
            result = fn(*args, **kw)
            self.check(what, True)
            return result
        except VMError as e:
            self.check(what, False, e)
            return None

    def ush(self, command: str, **kw) -> str:
        return self.vm.ush(command, user=USER, **kw)[1].strip()

    def py(self, code: str) -> str:
        return self.ush("python3 - <<'PYEOF'\n" + code + "\nPYEOF")

    def shot(self, tag: str) -> Path:
        return self.vm.screenshot(SHOTS / f"desktop-{tag}.png")

    def views(self) -> list[dict]:
        out = self.py("from ashref.core.wayfire import Wayfire\nimport json\nprint(json.dumps(Wayfire().views()))")
        return [v for v in json.loads(out.splitlines()[-1]) if v.get("role") == "toplevel" and v.get("mapped")]

    def view(self, app: str) -> dict | None:
        return next((v for v in self.views() if app.lower() in v["app-id"].lower()), None)

    def output(self) -> dict:
        return json.loads(self.py("from ashref.core.wayfire import Wayfire\nimport json\nprint(json.dumps(Wayfire().outputs()[0]))").splitlines()[-1])

    def wait_view(self, app: str, timeout: float = 20) -> dict:
        return self.vm.until(lambda: self.view(app), timeout, 0.4, f"a window of {app}")

    def wait_gone(self, app: str, timeout: float = 8) -> None:
        self.vm.until(lambda: self.view(app) is None, timeout, 0.4, f"the {app} window to close")

    def close_all(self) -> None:
        self.vm.quit_apps()
        self.ush("pkill -f '[a]shref[.]apps[.]welcome'; true")
        try:
            self.vm.until(lambda: not self.views(), 10, 0.5, "all windows to close")
        except VMError:
            pass

    def launch(self, app: str, *args: str) -> dict:
        self.vm.app(app, *args)
        return self.wait_view("settings" if app == "settings" else app)

    def geo(self, app: str) -> tuple[int, int, int, int]:
        g = self.view(app)["geometry"]
        return g["x"], g["y"], g["width"], g["height"]

    def settle(self, app: str, timeout: float = 5) -> tuple[int, int, int, int]:
        """The window's geometry once it has stopped changing (animations off or finished)."""
        last, same, end = None, 0, time.time() + timeout
        while time.time() < end:
            now = self.geo(app)
            same = same + 1 if now == last else 0
            if same >= 2:
                return now
            last = now
            time.sleep(0.25)
        return last

    def state(self) -> dict:
        return self.vm.shell(user=USER)

    def setting(self, key: str):
        return json.loads(self.py(f"from ashref.core.config import Settings\nimport json\nprint(json.dumps(Settings().get({key!r})))").splitlines()[-1])

    # -- sections
    def windows(self) -> None:
        self.close_all()
        self.launch("editor")
        time.sleep(1)
        x, y, w, h = self.settle("editor")
        area = self.output()["workarea"]
        # Resize by the bottom-right corner (done first, while the corner is clear of the panel).
        self.vm.drag(x + w + 2, y + h + 2, x + w - 88, y + h - 58)
        nx, ny, nw, nh = self.settle("editor")
        self.check("dragging a corner resizes the window", abs(nw - (w - 90)) <= 16 and abs(nh - (h - 60)) <= 16 and (nx, ny) == (x, y), (x, y, w, h, nx, ny, nw, nh))
        # Move by the title bar.
        x, y, w, h = nx, ny, nw, nh
        self.vm.drag(x + w // 2, y + 18, x + w // 2 + 130, y + 18 + 70)
        nx, ny, nw, nh = self.settle("editor")
        self.check("dragging the title bar moves the window", abs(nx - x - 130) <= 14 and abs(ny - y - 70) <= 14 and (nw, nh) == (w, h), (x, y, w, h, nx, ny, nw, nh))
        normal = (nx, ny, nw, nh)
        # Maximise and restore with a double click on the title bar.
        self.vm.click(nx + nw // 2, ny + 18, count=2)
        g = self.settle("editor")
        v = self.view("editor")
        self.check("double-clicking the title bar maximises", v["tiled-edges"] == 15 and g == (area["x"], area["y"], area["width"], area["height"]), (g, area, v["tiled-edges"]))
        self.vm.click(g[0] + g[2] // 2, g[1] + 18, count=2)
        self.check("double-clicking again restores the size", self.settle("editor") == normal and self.view("editor")["tiled-edges"] == 0, (self.geo("editor"), normal))
        # Keyboard: maximise, snap to a half, restore.
        self.vm.key("super+m")
        self.settle("editor")
        self.check("Super+M maximises", self.view("editor")["tiled-edges"] == 15)
        self.vm.key("super+m")
        self.settle("editor")
        self.vm.key("super+left")
        g = self.settle("editor")
        self.check("Super+Left snaps to the left half", g[0] == area["x"] and abs(g[2] - area["width"] // 2) <= 2 and g[3] == area["height"], (g, area))
        self.vm.key("super+right")
        g = self.settle("editor")
        self.check("Super+Right snaps to the right half", abs(g[0] - area["x"] - area["width"] // 2) <= 2 and abs(g[2] - area["width"] // 2) <= 2, (g, area))
        self.vm.key("super+down")
        self.check("Super+Down restores the size", self.settle("editor")[2:] == normal[2:], (self.geo("editor"), normal))
        # Full screen.
        out = self.output()["geometry"]
        self.vm.key("super+F11")
        g = self.settle("editor")
        self.check("Super+F11 fills the screen", self.view("editor")["fullscreen"] and g[2:] == (out["width"], out["height"]), (g, out))
        self.vm.key("super+F11")
        self.settle("editor")
        self.check("Super+F11 again leaves full screen", not self.view("editor")["fullscreen"])
        # Minimise; the shell's window list follows; the taskbar brings it back.
        self.vm.key("super+h")
        self.step("Super+H minimises", self.vm.until, lambda: self.view("editor")["minimized"], 5, 0.3, "the window to be minimised")
        shell = [w_ for w_ in self.state()["windows"] if "Editor" in w_["app"]]
        self.check("the shell shows the window as minimised", bool(shell) and shell[0]["minimized"], shell)
        self.py("from ashref.shell.windows import Windows\nw = Windows()\nw.reload()\nv = [v for v in w.views.values() if 'Editor' in v['app-id']]\nw.click(v)")
        self.step("activating it from the window list brings it back", self.vm.until,
                  lambda: not self.view("editor")["minimized"] and self.view("editor")["activated"], 5, 0.3, "the window to return")
        # Two windows: Alt+Tab switches.
        self.launch("calculator")
        self.vm.until(lambda: self.view("calculator")["activated"], 5, 0.3, "the new window to be active")
        self.vm.key("alt+Tab")
        self.step("Alt+Tab switches to the other window", self.vm.until, lambda: self.view("editor")["activated"], 6, 0.3, "focus on the editor")
        # Workspaces. The window switcher takes the keyboard until it has faded out, about a fifth of a second.
        time.sleep(0.6)
        self.vm.key("ctrl+super+right")
        self.step("Ctrl+Super+Right goes to the next workspace", self.vm.until, lambda: self.output()["workspace"]["x"] == 1, 5, 0.3, "workspace 2")
        self.check("windows stay on their workspace", self.geo("editor")[0] < 0 or self.geo("editor")[0] + 5 < 0 or self.view("editor")["geometry"]["x"] < 0, self.geo("editor"))
        self.check("the shell reports the workspace", self.state()["workspace"][1] == 1, self.state()["workspace"])
        self.vm.key("super+1")
        self.step("Super+1 returns to the first workspace", self.vm.until, lambda: self.output()["workspace"]["x"] == 0, 5, 0.3, "workspace 1")
        self.vm.until(lambda: self.view("editor")["activated"] or self.view("calculator")["activated"], 5, 0.3, "a focused window")
        active = "editor" if self.view("editor")["activated"] else "calculator"
        self.vm.key("super+shift+2")
        time.sleep(1.2)
        self.vm.key("super+2")
        self.vm.until(lambda: self.output()["workspace"]["x"] == 1, 5, 0.3, "workspace 2")
        g = self.settle(active)
        self.check("Super+Shift+2 sends the active window to workspace 2", 0 <= g[0] < out["width"], (active, g))
        self.vm.key("super+1")
        self.vm.until(lambda: self.output()["workspace"]["x"] == 0, 5, 0.3, "workspace 1")
        # Close.
        other = "calculator" if active == "editor" else "editor"
        self.vm.until(lambda: self.view(other)["activated"], 5, 0.3, "focus on the remaining window")
        self.vm.key("super+q")
        self.step("Super+Q closes the active window", self.wait_gone, other)
        self.check("its process has ended", self.ush(f"pgrep -fc '[a]shref[.]apps[.]{other}'") == "0")
        self.shot("windows")
        self.close_all()

    def shell(self) -> None:
        self.close_all()
        # Launcher.
        self.vm.key("super")
        self.step("the Super key opens the launcher", self.vm.until, lambda: "launcher" in self.state()["open"], 6, 0.3, "the launcher")
        time.sleep(0.5)
        self.vm.type("calcu")
        time.sleep(1.2)
        self.shot("launcher")
        self.vm.key("enter")
        self.step("typing a name and Enter starts the app", self.wait_view, "calculator")
        self.check("the launcher closes after starting something", "launcher" not in self.state()["open"])
        self.close_all()
        # Quick settings.
        self.vm.key("super+a")
        self.step("Super+A opens quick settings", self.vm.until, lambda: "quick" in self.state()["open"], 6, 0.3, "quick settings")
        self.shot("quick")
        self.vm.key("escape")
        self.step("Escape closes it", self.vm.until, lambda: "quick" not in self.state()["open"], 6, 0.3, "quick settings to close")
        # Notifications.
        self.ush('busctl --user call org.freedesktop.Notifications /org/freedesktop/Notifications org.freedesktop.Notifications Notify susssasa{sv}i '
                 '"desktop test" 0 "" "Backup finished" "42 files copied" 0 0 6000')
        self.step("a notification from an app reaches the shell", self.vm.until,
                  lambda: any("Backup finished" in json.dumps(n) for n in self.state()["notifications"]), 6, 0.3, "the notification")
        time.sleep(0.6)
        self.shot("notification")
        # Clipboard history.
        had = self.state()["clipboard"] or 0
        self.ush("setsid -f wl-copy 'copied by the desktop test' > /dev/null 2>&1 < /dev/null")   # it stays behind to serve the clipboard
        self.step("copied text reaches the clipboard history", self.vm.until, lambda: (self.state()["clipboard"] or 0) == had + 1, 8, 0.4, "the clipboard history to grow")
        self.vm.key("super+v")
        self.step("Super+V opens the clipboard history", self.vm.until, lambda: "clipboard" in self.state()["open"], 6, 0.3, "the clipboard panel")
        time.sleep(0.6)
        self.shot("clipboard")
        self.vm.key("escape")
        self.vm.until(lambda: "clipboard" not in self.state()["open"], 6, 0.3, "the clipboard panel to close")
        # Theme.
        before = self.setting("appearance.scheme")
        other = "light" if before == "dark" else "dark"
        self.vm.shell("theme", user=USER)
        self.step("switching the theme changes the setting", self.vm.until, lambda: self.setting("appearance.scheme") == other, 6, 0.3, "the theme setting")
        self.step("apps are told about it", self.vm.until,
                  lambda: ("dark" in self.ush("gsettings get org.gnome.desktop.interface color-scheme")) == (other == "dark"), 6, 0.3, "the colour scheme")
        time.sleep(1)
        self.shot("theme-" + other)
        self.vm.shell("theme", user=USER)
        self.vm.until(lambda: self.setting("appearance.scheme") == before, 6, 0.3, "the theme to switch back")
        # Volume.
        if self.state()["audio"]:
            vol = self.state()["audio"]["volume"]
            self.vm.shell("volume-up", user=USER)
            self.step("the volume key raises the volume", self.vm.until, lambda: self.state()["audio"]["volume"] == min(100, vol + 5), 6, 0.3, "the volume")
            self.vm.shell("volume-down", user=USER)
        else:
            print("SKIP  the volume key: this machine has no sound device", flush=True)
        # Screenshot.
        n = int(self.ush("ls ~/Pictures/Screenshots 2>/dev/null | wc -l"))
        self.vm.key("sysrq")
        self.step("Print Screen saves a screenshot", self.vm.until, lambda: int(self.ush("ls ~/Pictures/Screenshots 2>/dev/null | wc -l")) == n + 1, 8, 0.5, "the file")
        self.check("the screenshot is a real image", "PNG image data, 1280 x 800" in self.ush("file ~/Pictures/Screenshots/* | tail -1"), self.ush("file ~/Pictures/Screenshots/* | tail -1"))
        # Lock screen.
        self.vm.key("super+l")
        self.step("Super+L locks the screen", self.vm.until, lambda: self.ush("pgrep -c gtklock") != "0", 8, 0.4, "the lock screen")
        time.sleep(1.5)
        self.shot("locked")
        self.vm.type("not-the-password")
        self.vm.key("enter")
        time.sleep(3.5)
        self.check("a wrong password does not unlock", self.ush("pgrep -c gtklock") != "0")
        self.vm.key("ctrl+a")
        self.vm.key("backspace")
        self.vm.type(demo_password())
        self.vm.key("enter")
        self.step("the right password unlocks", self.vm.until, lambda: self.ush("pgrep -c gtklock") == "0", 10, 0.4, "the lock screen to go")
        # A lock screen that dies must neither reveal the desktop nor lock its owner out for good.
        self.vm.key("super+l")
        self.vm.until(lambda: self.ush("pgrep -x gtklock") != "", 8, 0.4, "the lock screen")
        time.sleep(1)
        old = self.ush("pgrep -x gtklock")
        self.vm.sh("pkill -KILL -x gtklock")
        time.sleep(0.4)
        self.vm.key("super")                               # opens the launcher on a desktop that takes input
        self.step("a lock screen that is killed comes back by itself", self.vm.until, lambda: self.ush("pgrep -x gtklock") not in ("", old), 10, 0.4, "a new lock screen")
        self.check("the desktop takes no input while its lock screen is gone", "launcher" not in self.state()["open"], self.state()["open"])
        time.sleep(1.5)
        self.vm.type(demo_password())
        self.vm.key("enter")
        self.step("and unlocks with the password", self.vm.until, lambda: self.ush("pgrep -c gtklock") == "0", 10, 0.4, "the lock screen to go")
        time.sleep(1.5)
        self.check("it stays unlocked", self.ush("pgrep -c gtklock") == "0" and self.ush("systemctl --user is-active ashref-lock.service") != "active")
        # A text console is the way in when the desktop itself is in trouble.
        console = lambda: self.vm.sh("cat /sys/class/tty/tty0/active")[1].strip()  # noqa: E731
        home = console()
        self.vm.key("ctrl+alt+f2")
        self.step("Ctrl+Alt+F2 opens a text console", self.vm.until, lambda: console() == "tty2", 6, 0.4, "the console")
        self.step("with a login prompt", self.vm.until, lambda: self.vm.sh("systemctl is-active getty@tty2.service")[1].strip() == "active", 8, 0.5, "the login prompt")
        self.vm.key(f"ctrl+alt+f{home.removeprefix('tty')}")
        self.step("and the desktop comes back from it", self.vm.until, lambda: console() == home and "windows" in self.state(), 8, 0.4, "the desktop")
        # The shell is restarted if it dies; open apps are not taken down with it.
        self.launch("calculator")
        old = self.ush("pgrep -f '[a]shref[.]shell[.]main'")
        self.ush("pkill -KILL -f '[a]shref[.]shell[.]main'")
        self.step("the shell comes back after a crash", self.vm.until,
                  lambda: self.ush("systemctl --user is-active ashref-shell") == "active" and self.ush("pgrep -f '[a]shref[.]shell[.]main'") not in ("", old), 15, 0.5, "the shell")
        self.step("and answers again", self.vm.until, lambda: "windows" in self.state(), 15, 0.5, "the shell's state")
        self.check("apps survive a shell crash", self.view("calculator") is not None)
        time.sleep(1.5)
        self.shot("after-shell-crash")
        self.close_all()

    def studio(self) -> None:
        """The two arrangements of the desktop, the side panel, and System Hub."""
        self.close_all()
        put = "from ashref.core.config import Settings; s = Settings(); "
        self.py(put + "s.set('side.side', 'left')")           # Atelier has its panel at the right
        self.vm.until(lambda: self.output()["workarea"]["x"] > 60, 8, 0.4, "the panel at the left")
        time.sleep(1)
        out, s = self.output()["geometry"], self.state()
        head = s["main"]
        self.check("the desktop starts in the studio layout", s["layout"] == "studio" and s["side"].get(head) in ("rail", "wide") and s["bars"][head][1] == "dock", s)
        # A maximised window has the same margin on every side of it.
        self.launch("editor")
        time.sleep(0.8)
        self.vm.key("super+m")
        x, y, w, h = self.settle("editor")
        self.check("a maximised window keeps clear of the bar, the panel, the dock and the screen's edge",
                   x > 60 and y > 50 and out["width"] - x - w == 8 and out["height"] - y - h > 60, (x, y, w, h, out))
        self.shot("studio-maximised")
        self.close_all()
        # The dock is as long as what it holds: the icon of an application that isn't pinned makes it longer, and goes with it.
        def dock_end() -> int:
            time.sleep(1.2)
            row = Image.open(self.shot("dock-length")).convert("L").crop((0, out["height"] - 40, out["width"], out["height"] - 39))
            line = list(row.getdata())
            steps = [i for i in range(out["width"] // 2, out["width"] - 100) if abs(line[i] - line[i - 1]) > 14]
            return steps[-1] if steps else 0
        short = dock_end()
        self.launch("editor")
        long = dock_end()
        self.close_all()
        again = dock_end()
        self.check("the dock grows with an application that isn't pinned and shrinks after it", long > short + 20 and abs(again - short) < 4, (short, long, again))
        # The side panel: its first entry opens System Hub, and is lit while that is in front.
        places = self.state()["places"][head]
        self.vm.click(*places["System Hub"])
        self.step("the side panel opens System Hub", self.wait_view, "hub")
        self.step("and lights its entry", self.vm.until, lambda: self.state()["lit"] == "System Hub", 6, 0.3, "the lit entry")
        time.sleep(2)
        self.shot("studio-hub")
        self.vm.click(*places["Files"])
        self.step("another entry opens its application", self.wait_view, "files")
        self.step("and takes the light over", self.vm.until, lambda: self.state()["lit"] == "Files", 6, 0.3, "the lit entry")
        self.vm.click(*places["System Hub"])
        self.step("a click on an open application brings it to the front", self.vm.until, lambda: self.view("hub")["activated"], 6, 0.3, "System Hub in front")
        self.check("and does not start it twice", len([v for v in self.views() if "hub" in v["app-id"].lower()]) == 1)
        self.close_all()
        # Time at the computer: one minute more for every minute.
        read = lambda: int(self.py("from ashref.core import usage\nprint(sum(usage.read().values()))").splitlines()[-1])  # noqa: E731
        had = read()
        self.step("the time at the computer is counted", self.vm.until, lambda: read() > had, 75, 3, "one minute more")
        # Every arrangement of the panels.
        area = lambda: self.output()["workarea"]  # noqa: E731
        for kind in ("never", "wide", "rail"):
            self.py(put + f"s.set('side.show', '{kind}')")
            self.step(f"side panel '{kind}'", self.vm.until, lambda kind=kind: self.state()["side"].get(head, "never") == kind and area()["x"] == {"never": 8, "rail": 82, "wide": 212}[kind], 8, 0.5, "the panel")
        self.py(put + "s.set('side.side', 'right')")
        self.step("the side panel can be at the right", self.vm.until, lambda: area()["x"] == 8 and out["width"] - area()["x"] - area()["width"] == 82, 8, 0.5, "the panel at the right")
        time.sleep(1)
        self.shot("studio-right")
        self.py(put + "s.set('side.side', 'left'); s.set('side.show', 'auto')")
        for edge in ("left", "right", "bottom"):
            self.py(put + f"s.set('bar.position', '{edge}')")
            self.step(f"the dock can be at the {edge}", self.vm.until, lambda edge=edge: self.state()["bars"][head][0] == edge, 8, 0.5, "the dock")
        self.py(put + "s.set('bar.layout', 'taskbar')")
        self.step("the taskbar layout has one bar and no side panel", self.vm.until,
                  lambda: self.state()["layout"] == "taskbar" and not self.state()["side"] and self.state()["bars"][head][1] != "dock" and area()["x"] == 0, 8, 0.5, "the taskbar")
        time.sleep(1)
        self.shot("taskbar-layout")
        self.vm.key("super")
        self.step("the menu opens there too", self.vm.until, lambda: "launcher" in self.state()["open"], 6, 0.3, "the menu")
        self.vm.key("escape")
        self.py(put + "s.set('bar.layout', 'studio')")
        self.step("and the studio layout comes back", self.vm.until, lambda: self.state()["side"].get(head) and self.state()["bars"][head][1] == "dock", 8, 0.5, "the studio layout")
        time.sleep(1)

    def allapps(self) -> None:
        """The page with all applications: the nine dots, the keys, fingers on a touchpad, search and starting one."""
        self.close_all()
        page = lambda: self.state().get("applications") or {}  # noqa: E731
        shut = lambda: "apps" not in self.state()["open"]  # noqa: E731
        opened = lambda: "apps" in self.state()["open"]  # noqa: E731
        self.vm.key("super+shift+a")
        self.step("Super + Shift + A opens the page with all applications", self.vm.until, opened, 6, 0.3, "the page")
        time.sleep(0.8)
        self.shot("all-applications")
        have = page()
        self.check("every application is on it", len(have.get("names", [])) >= 24 and {"Files", "Settings", "Terminal", "Vault"} <= set(have["names"]), have)
        self.vm.type("calcul")
        self.step("typing finds one at once", self.vm.until, lambda: page()["names"][:1] == ["Calculator"], 5, 0.3, "Calculator")
        self.vm.key("ret")
        self.step("Enter starts it", self.wait_view, "calculator")
        self.step("and the page is gone", self.vm.until, shut, 4, 0.3, "the page to close")
        self.close_all()
        self.vm.shell("apps")
        self.step("it opens again, with an empty field", self.vm.until, lambda: opened() and len(page()["names"]) == len(have["names"]), 6, 0.3, "the page")
        time.sleep(0.8)
        self.vm.click(*page()["first"])
        self.step("a click starts an application", self.wait_view, page()["names"][0].split()[0])
        self.close_all()
        self.vm.shell("apps")
        self.vm.until(opened, 6, 0.3, "the page")
        time.sleep(0.8)
        self.vm.click(20, 780)
        self.step("a click beside the icons closes it", self.vm.until, shut, 4, 0.3, "the page to close")
        self.vm.sh("modprobe uinput; cat > /run/touchpad.py", stdin=(ROOT / "tests/vm/touchpad.py").read_text())
        fingers = lambda n, x, y: self.vm.sh(f"python3 /run/touchpad.py {n} {x} {y}")  # noqa: E731
        fingers(3, 0, -0.6)
        self.step("3 fingers pushed up on a touchpad open it", self.vm.until, opened, 5, 0.3, "the page")
        fingers(3, 0, 0.6)
        self.step("3 fingers pulled down close it", self.vm.until, shut, 5, 0.3, "the page to close")
        self.launch("calculator")
        self.launch("notes")
        time.sleep(1.2)
        before = Image.open(self.shot("windows-as-they-were")).convert("L").crop((200, 80, 1000, 680))
        spread = lambda: ImageStat.Stat(ImageChops.difference(before, Image.open(self.shot("windows-spread")).convert("L").crop((200, 80, 1000, 680)))).mean[0] > 4  # noqa: E731
        fingers(4, 0, -0.6)
        self.step("4 fingers pushed up spread the open windows", self.vm.until, spread, 5, 0.3, "the windows to be spread")
        self.check("and not the page", shut())
        fingers(4, 0, 0.6)
        self.step("4 fingers pulled down put them back", self.vm.until, lambda: not spread(), 5, 0.3, "the windows to go back")
        self.close_all()
        fingers(3, 0, 0.6)
        self.check("pulled down once more nothing opens", shut())
        fingers(3, -0.5, 0)
        self.check("sideways goes to the next workspace, not to the page", shut() and self.state()["workspace"][1] == 1, self.state()["workspace"])
        fingers(3, 0.5, 0)
        self.check("and back", self.state()["workspace"][1] == 0, self.state()["workspace"])
        had, seen = self.setting("bar.apps"), self.state()["bars"]
        self.py("from ashref.core.config import Settings\nSettings().set('bar.apps', False)")
        time.sleep(2)
        self.shot("without-nine-dots")
        self.check("the nine dots can be switched off", self.setting("bar.apps") is False and bool(self.state()["bars"]), seen)
        self.py(f"from ashref.core.config import Settings\nSettings().set('bar.apps', {had!r})")

    def icons(self) -> None:
        """The icons on the desktop: names, places and sizes."""
        self.close_all()
        put = "from ashref.core.config import Settings; s = Settings(); "
        had = self.setting("desktop.places")
        self.ush("mkdir -p ~/.qa-aside && mv ~/Desktop/* ~/.qa-aside/ 2>/dev/null; mkdir ~/Desktop/Work; echo hi > ~/Desktop/notes.txt; echo a > ~/Desktop/report.txt")
        at = lambda: self.state()["icons"]  # noqa: E731
        self.step("the desktop shows what is in its folder", self.vm.until, lambda: {"Work", "notes.txt", "report.txt"} <= set(at()), 8, 0.4, "the icons")
        time.sleep(1)

        def mid(name):
            x, y, w, h = at()[name]
            return round(x + w / 2), round(y + h / 3)
        self.vm.click(*mid("notes.txt"))
        self.vm.key("f2")
        time.sleep(0.6)
        self.vm.type("plan")
        self.vm.key("ret")
        self.step("F2 renames a file and keeps its ending", self.vm.until, lambda: "plan.txt" in at() and "notes.txt" not in at(), 6, 0.4, "the new name")
        self.vm.click(*mid("report.txt"))
        self.vm.key("f2")
        time.sleep(0.6)
        self.vm.type("budget")
        self.vm.click(900, 420)
        self.step("a click elsewhere keeps the new name too", self.vm.until, lambda: "budget.txt" in at(), 6, 0.4, "the new name")
        time.sleep(1)                                        # the pressed icon takes its size again
        before = at()
        self.vm.drag(*mid("plan.txt"), 800, 420)
        self.step("an icon can be dragged to another place", self.vm.until, lambda: abs(at()["plan.txt"][0] + at()["plan.txt"][2] / 2 - 800) < 90, 6, 0.4, "the icon at its place")
        moved = at()
        self.check("the others stay where they were", moved["budget.txt"] == before["budget.txt"], (before, moved))
        self.ush("systemctl --user restart ashref-shell")
        self.step("it is still there when the desktop starts again", self.vm.until, lambda: at().get("plan.txt") == moved["plan.txt"], 20, 1, "the icon at its place")
        time.sleep(2)
        self.vm.drag(*mid("budget.txt"), *mid("Work"))
        self.step("a file dropped on a folder goes into it", self.vm.until, lambda: self.ush("ls ~/Desktop/Work") == "budget.txt", 6, 0.4, "the file in the folder")
        wide, edge, side = {}, {}, []
        for size in ("small", "medium", "large"):
            self.py(put + f"s.set('desktop.icon_size', '{size}')")
            time.sleep(1.2)
            side.append(at()["plan.txt"][0])
            wide[size], edge[size] = at()["Work"][2:], min(v[0] for v in at().values())
            self.vm.click(*mid("Work"))
            time.sleep(0.4)
            self.shot(f"icons-{size}")
        self.check("the frame round an icon follows its size", wide["small"][0] < wide["medium"][0] < wide["large"][0] and wide["small"][1] < wide["medium"][1] < wide["large"][1], wide)
        self.check("a moved icon stays on its side of the desktop at every size", min(side) > 400, side)
        area = self.output()["workarea"]
        self.check("small icons begin at the edge", edge["small"] - area["x"] <= 16, (edge, area))
        self.py(put + "s.reset('desktop.icon_size', 'desktop.places')")
        self.ush("rm -rf ~/Desktop/*; mv ~/.qa-aside/* ~/Desktop/ 2>/dev/null; rmdir ~/.qa-aside")
        self.py(put + f"s.set('desktop.places', {had!r})")

    def topbar(self) -> None:
        """What can be chosen about the bar at the top, and the bubbles with names."""
        self.close_all()
        put = "from ashref.core.config import Settings; s = Settings(); "
        area = lambda: self.output()["workarea"]  # noqa: E731
        high = area()["y"]
        for style in ("pieces", "bare", "strip"):
            self.py(put + f"s.set('top.style', '{style}')")
            time.sleep(1.2)
            self.check(f"the top bar as '{style}' keeps its place", area()["y"] == high and self.ush("systemctl --user is-active ashref-shell") == "active", area())
            self.shot(f"top-{style}")
        self.py(put + "s.set('top.show', 'never')")
        self.step("the top bar can be switched off", self.vm.until, lambda: area()["y"] < high, 6, 0.4, "the room at the top")
        self.py(put + "s.reset('top.show', 'top.style')")
        self.step("and comes back", self.vm.until, lambda: area()["y"] == high, 6, 0.4, "the top bar")
        self.vm.move(640, 772)
        time.sleep(1.6)
        self.shot("no-bubble")
        self.check("no bubble with a name over the dock", not self.setting("bar.tips"))

    def templates(self) -> None:
        """Every template, chosen the way a person does it, by night and by day, with a window open."""
        sys.path.insert(0, str(ROOT / "src"))
        from ashref.core import looks
        self.close_all()
        put = "from ashref.core.config import Settings; from ashref.core import looks; s = Settings(); "
        home = {k: self.setting(k) for k in looks.KEYS}
        self.vm.sh("cat > /tmp/look_probe.py", stdin=(ROOT / "tests/vm/look_probe.py").read_text())
        self.vm.app("settings", "--page", "templates")
        self.wait_view("settings")
        time.sleep(1.5)
        self.shot("templates-page")
        pid = self.ush("pgrep -f 'ashref[.]settings[.]main' | head -1")
        shell = self.ush("systemctl --user show ashref-shell -p MainPID --value")
        mark = self.vm.sh("date +%s")[1].strip()
        for name, look in looks.LOOKS.items():
            self.py(put + f"s.choose({name!r})")
            want = look.defaults | {}
            layout, side = want.get("bar.layout", home["bar.layout"]), want.get("side.show", home["side.show"])
            self.step(f"{name}: the desktop takes its arrangement", self.vm.until,
                      lambda: (st := self.state())["layout"] == layout and bool([v for v in st["side"].values() if v]) == (layout == "studio" and side != "never"), 8, 0.4, "the layout")
            for scheme, word in (("dark", "night"), ("light", "day")):
                self.py(put + f"s.set('appearance.scheme', {scheme!r})")
                time.sleep(1.6)
                self.shot(f"template-{name}-{word}")
            for keys, panel in (("super", "launcher"), ("super+a", "quick")):      # each builds these two in its own way
                self.vm.key(keys)
                self.step(f"{name}: {panel} opens", self.vm.until, lambda p=panel: p in self.state()["open"], 6, 0.3, panel)
                time.sleep(0.9)
                self.shot(f"template-{name}-{panel}")
                self.vm.key("esc")
                self.vm.until(lambda p=panel: p not in self.state()["open"], 6, 0.3, f"{panel} to close")
            low = self.ush("timeout 20 python3 /tmp/look_probe.py calculator 2>/dev/null")
            self.check(f"{name}: the calculator shows its last row whole", low.endswith("True"), low)
            self.vm.ush("setsid python3 /tmp/look_probe.py switch >/dev/null 2>&1 &")
            self.wait_view("tap")
            time.sleep(1)
            g = self.view("tap")["geometry"]
            for _ in range(3):
                self.vm.click(g["x"] + g["width"] // 2 + 6, g["y"] + (g["height"] + 46) // 2)
                time.sleep(0.6)
            taps = self.ush("cat /tmp/switch-probe; pkill -f 'look_[p]robe'")
            self.check(f"{name}: every tap turns a switch", taps == "3", taps)
            alive = self.ush("pgrep -f 'ashref[.]settings[.]main' | head -1"), self.ush("systemctl --user show ashref-shell -p MainPID --value")
            self.check(f"{name}: the open window and the desktop change without starting again", alive == (pid, shell) and self.view("settings") is not None, alive)
            self.py(put + "s.reset(*looks.KEYS)")
        said = self.vm.sh(f"journalctl --no-pager --since @{mark} _UID=1000 | grep -E 'Theme pars|Traceback|CRITICAL|can.t be read' | tail -5")[1].strip()
        self.check("no template leaves an error in the log", said == "", said)
        # Sliders that stand: up is more, the wheel works, and the key at the foot mutes.
        self.py(put + "s.choose('denim')")
        time.sleep(2)
        volume = lambda: self.ush("wpctl get-volume @DEFAULT_AUDIO_SINK@")  # noqa: E731
        self.ush("wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.40")
        self.vm.key("super+a")
        time.sleep(1.5)
        self.vm.drag(949, 598, 949, 536)
        self.step("a standing slider follows the pointer upwards", self.vm.until, lambda: float(volume().split()[1]) > 0.65, 5, 0.3, "the sound to get louder")
        if self.state()["audio"]:
            self.vm.click(949, 630)
            self.step("the key at its foot mutes", self.vm.until, lambda: "MUTED" in volume(), 5, 0.3, "the sound to stop")
            self.vm.click(949, 630)
            self.step("and brings the sound back", self.vm.until, lambda: "MUTED" not in volume(), 5, 0.3, "the sound to come back")
        else:
            print("SKIP  the key that mutes: this machine has no sound device", flush=True)
        self.ush("wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.40")
        self.vm.key("esc")
        self.py(put + "s.reset(*looks.KEYS)")
        # What a person changes in a template stays in it.
        self.py(put + "s.choose('ember'); s.set('bar.size', 78); s.choose('monolith')")
        away = self.setting("bar.size")
        self.py(put + "s.choose('ember')")
        self.check("a change made in one template stays in that template", away != 78 and self.setting("bar.size") == 78, (away, self.setting("bar.size")))
        self.py(put + "s.reset(*looks.KEYS); s.choose('monolith')")
        self.step("the login screen is told which template is in use", self.vm.until,
                  lambda: "monolith" in self.vm.sh("cat /var/lib/ashref/login-look.json")[1], 8, 0.5, "the note for the login screen")
        # The lock screen wears it too.
        self.close_all()
        self.ush("ashref-lock")
        self.check("the lock screen comes up in the template", self.ush("pgrep -c gtklock") != "0" and self.ush("grep -cE '@[a-z-]+@' $XDG_RUNTIME_DIR/ashref-lock.css") == "0")
        time.sleep(1)
        self.vm.key("a")
        self.vm.key("backspace")
        time.sleep(0.6)
        self.shot("template-lock")
        self.vm.type(demo_password())
        self.vm.key("enter")
        self.step("and opens with the password", self.vm.until, lambda: self.ush("pgrep -c gtklock") == "0", 12, 0.5, "the lock screen to go")
        # By hand: the first card on the page is the design of version 3.
        self.vm.app("settings", "--page", "templates")
        self.wait_view("settings")
        x, y, w, h = self.settle("settings")
        time.sleep(1)
        self.vm.click(x + round(w * 0.42), y + round(h * 0.62))
        self.step("a click on a card changes the desktop", self.vm.until, lambda: self.setting("appearance.template") == "ashref", 6, 0.4, "the template to change")
        self.close_all()
        time.sleep(1.5)
        now = {k: self.setting(k) for k in looks.KEYS}
        self.py(put + "s.reset(*looks.KEYS); s.choose('ashref')")
        home = {k: self.setting(k) for k in looks.KEYS}
        self.check("the card gives exactly what the design says", now == home, {k: (home[k], now[k]) for k in home if home[k] != now[k]})

    def slides(self, x: int, y: int, seconds: float = 2.2) -> list[int]:
        """Where the taskbar is, over and over, while the pointer goes to (x, y)."""
        code = ("import subprocess, json, time\nend = time.time() + %s\nout = []\nwhile time.time() < end:\n"
                "    r = subprocess.run('busctl --user --json=short call org.ashrefos.Shell /org/ashrefos/Shell org.ashrefos.Shell State', shell=True, capture_output=True, text=True).stdout\n"
                "    out.append(list(json.loads(json.loads(r)['data'][0])['slides'].values())[0])\nprint(json.dumps(out))" % seconds)
        got: list[str] = []
        t = threading.Thread(target=lambda: got.append(self.py(code)))
        t.start()
        time.sleep(0.7)
        self.vm.move(x, y)
        t.join()
        return json.loads(got[0].splitlines()[-1])

    def motion(self) -> None:
        self.close_all()
        put = "from ashref.core.config import Settings; s = Settings(); "
        self.py(put + "s.set('bar.autohide', False)")
        # The selection frame.
        self.ush("mkdir -p ~/Desktop/qa-folder; for n in one two three; do echo $n > ~/Desktop/qa-$n.txt; done")
        time.sleep(2.5)
        out = self.output()["geometry"]
        self.vm.move(out["width"] // 2, out["height"] - 90)
        self.vm.button(True)
        for i in range(1, 21):
            self.vm.move(round(out["width"] / 2 * (1 - i / 20)) + 4, round((out["height"] - 90) * (1 - i / 20)) + 4)
            time.sleep(0.02)
        time.sleep(0.4)
        self.shot("selection")
        self.vm.button(False)
        time.sleep(0.4)
        chosen = self.state()["selected"]
        self.check("dragging over the desktop selects the files inside the frame", {"qa-folder", "qa-one.txt", "qa-two.txt", "qa-three.txt"} <= set(chosen), chosen)
        self.vm.click(out["width"] // 2, out["height"] - 90)
        time.sleep(0.4)
        self.check("a click on an empty place lets go of them", self.state()["selected"] == [], self.state()["selected"])
        self.ush("rm -r ~/Desktop/qa-folder ~/Desktop/qa-*.txt")
        # The taskbar glides.
        middle = (out["width"] // 2, out["height"] // 2)
        self.vm.move(*middle)
        self.py(put + "s.set('motion.speed', 2.0); s.set('bar.autohide', True)")
        thick = None
        try:
            thick = self.vm.until(lambda: list(self.state()["slides"].values())[0] or None, 8, 0.4, "the taskbar to hide")
            time.sleep(1.8)                                    # it may still be on its way
            thick = list(self.state()["slides"].values())[0]
        except VMError as e:
            self.check("the taskbar hides by itself", False, e)
        if thick:
            between = lambda seen: sorted({v for v in seen if 0 < v < thick})  # noqa: E731
            come, go = self.slides(out["width"] // 2, out["height"] - 1), self.slides(*middle, 4)
            self.check("the taskbar glides in, step by step", len(between(come)) >= 3 and come[-1] == 0, come)
            self.check("the taskbar glides out, step by step", len(between(go)) >= 3 and go[-1] == thick, go)
            self.py(put + "s.set('motion.bar_hide', False)")
            time.sleep(2.5)
            come = self.slides(out["width"] // 2, out["height"] - 1)
            self.check("with that animation off it is simply there", not between(come) and come[-1] == 0, come)
        self.vm.move(*middle)
        self.py(put + "s.set('bar.autohide', False); s.set('motion.bar_hide', True); s.set('motion.speed', 1.0)")
        # Every kind of movement, on and off, as the compositor sees it.
        ini = lambda: self.ush("cat ~/.config/ashref/wayfire.ini")  # noqa: E731
        time.sleep(2)                                      # the speed set just now is written there as well
        for key, off, back in (("windows", "'none'", "'zoom'"), ("minimize", "'none'", "'icon'"), ("snap", "False", "True"), ("workspaces", "False", "True"),
                               ("overview", "False", "True"), ("switcher", "False", "True"), ("on", "False", "True")):
            before = ini()
            self.py(put + f"s.set('motion.{key}', {off})")
            time.sleep(1.2)
            during = ini()
            self.py(put + f"s.set('motion.{key}', {back})")
            time.sleep(1.2)
            self.check(f"movement '{key}' can be switched off and on again", during != before and ini() == before)
        # The switch in Settings itself.
        self.launch("settings", "--page", "animations")
        time.sleep(1.5)
        x, y, w, _h = self.settle("settings")
        self.shot("animations")
        for want in (False, True):
            self.vm.click(x + w - 61, y + 192)
            time.sleep(0.8)
            self.check(f"the switch in Settings turns all animations {'on' if want else 'off'}", self.setting("motion.on") is want)
        self.close_all()

    def apps(self) -> None:
        self.close_all()
        home = self.ush("echo $HOME")
        self.py("import zipfile, wave, struct, math, os\n"
                "from pathlib import Path\n"
                "d = Path.home() / 'qa'; d.mkdir(exist_ok=True)\n"
                "(d / 'page.html').write_text('<title>Desktop test page</title><h1>It works</h1>')\n"
                "(d / 'notes.txt').write_text('first line\\n')\n"
                "with zipfile.ZipFile(d / 'bundle.zip', 'w') as z: z.writestr('inside.txt', 'zipped')\n"
                "with wave.open(str(d / 'tone.wav'), 'wb') as w:\n"
                "    w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)\n"
                "    w.writeframes(b''.join(struct.pack('<h', int(9000 * math.sin(i * 0.12))) for i in range(22050 * 8)))\n"
                "import gi; gi.require_version('GdkPixbuf', '2.0')\nfrom gi.repository import GdkPixbuf\n"
                "p = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 320, 200); p.fill(0xd9703aff); p.savev(str(d / 'swatch.png'), 'png', [], [])\n"
                "import cairo\nc = cairo.PDFSurface(str(d / 'paper.pdf'), 420, 595)\nx = cairo.Context(c)\n"
                "for n in range(3): x.move_to(40, 80); x.set_font_size(24); x.show_text(f'Page {n + 1}'); x.show_page()\nc.finish()\n")
        arguments = {"browser": [f"file://{home}/qa/page.html"], "editor": [f"{home}/qa/notes.txt"], "images": [f"{home}/qa/swatch.png"],
                     "archive": [f"{home}/qa/bundle.zip"], "media": [f"{home}/qa/tone.wav"], "files": [f"{home}/qa"], "reader": [f"{home}/qa/paper.pdf"]}
        room = self.output()["workarea"]["height"]
        for app in APPS:
            started = time.time()
            self.ush(f"rm -f /tmp/app-{app}.log")
            self.vm.app(app, *arguments.get(app, []))
            try:
                v = self.wait_view("settings" if app == "settings" else app, 25)
            except VMError as e:
                self.check(f"{app} opens a window", False, f"{e}; log: {self.ush(f'tail -c 400 /tmp/app-{app}.log')}")
                continue
            took = time.time() - started
            time.sleep(1.0)
            extra = ""
            if app == "browser":
                self.step("browser shows the page it was given", self.vm.until, lambda: "Desktop test page" in self.view("browser")["title"], 12, 0.5, "the page title")
            elif app == "terminal":
                time.sleep(1.0)
                self.vm.type("echo typed-in-terminal > ~/qa/term.txt\n")
                self.step("terminal runs what is typed into it", self.vm.until, lambda: self.ush("cat ~/qa/term.txt 2>/dev/null") == "typed-in-terminal", 8, 0.5, "the command's output file")
            elif app == "editor":
                self.vm.key("ctrl+End")
                self.vm.type("second line")
                self.vm.key("ctrl+s")
                self.step("editor saves what is typed", self.vm.until, lambda: self.ush("cat ~/qa/notes.txt") == "first line\nsecond line", 8, 0.5, "the saved file")
            elif app == "media":
                self.step("media player plays sound", self.vm.until, lambda: "tone.wav" in self.ush("pactl list sink-inputs 2>/dev/null") or
                          self.ush("pactl list short sink-inputs 2>/dev/null | wc -l") != "0", 10, 0.5, "an audio stream")
            elif app in ("images", "archive", "reader"):
                name = {"images": "swatch", "archive": "bundle", "reader": "paper"}[app]
                self.check(f"{app} opens the file it was given", name in self.view(app)["title"], self.view(app)["title"])
            log = self.ush(f"cat /tmp/app-{app}.log 2>/dev/null")
            if "Traceback" in log or "CRITICAL" in log:
                extra = log[-400:]
            elif self.geo(app)[3] > room:
                extra = f"higher than the room on the screen: {self.geo(app)} > {room}"
            self.check(f"{app} opens a window ({took:.1f} s) without errors", extra == "", extra)
            self.shot(f"app-{app}")
            self.py(f"from ashref.core.wayfire import Wayfire\nw = Wayfire()\n[w.close_view(v['id']) for v in w.views() if v['id'] == {v['id']}]")
            try:
                self.wait_gone("settings" if app == "settings" else app, 8)
                gone = self.vm.until(lambda: self.ush(f"pgrep -fc '[a]shref[.](apps[.]{app}|settings[.]main)'") == "0" if app != "settings"
                                     else self.ush("pgrep -fc '[a]shref[.]settings[.]main'") == "0", 8, 0.5, "the process to end")
            except VMError as e:
                gone = False
                extra = str(e)
            self.check(f"{app} closes when asked", bool(gone), extra)
            self.vm.quit_apps()
        # Every Settings page builds.
        for page in settings_pages():
            self.ush("rm -f /tmp/app-settings.log")
            self.vm.app("settings", "--page", page)
            try:
                self.wait_view("settings", 20)
                time.sleep(1.2)
                log = self.ush("cat /tmp/app-settings.log 2>/dev/null")
                self.check(f"Settings > {page} opens without errors", "Traceback" not in log, log[-400:])
            except VMError as e:
                self.check(f"Settings > {page} opens", False, e)
            self.ush("pkill -f '[a]shref[.]settings[.]main'; true")
            self.vm.until(lambda: self.view("settings") is None, 8, 0.4, "Settings to close")
        self.brave()
        self.downloads_and_dialogs(home)

    def brave(self) -> None:
        """Brave is part of the image: it opens web pages, in its own sandbox, and its updates have a source."""
        self.check("Brave opens web pages by default", self.ush("xdg-mime query default x-scheme-handler/https") == "brave-browser.desktop", self.ush("xdg-mime query default x-scheme-handler/https"))
        self.check("Ashref OS's Reader opens PDF documents", self.ush("xdg-mime query default application/pdf") == "org.ashrefos.Reader.desktop")
        self.ush("(setsid -f gio open http://127.0.0.1:9/) > /tmp/brave.log 2>&1 < /dev/null")
        self.step("Brave opens a window", self.wait_view, "brave", 45)
        time.sleep(4)
        self.shot("brave")
        self.check("it runs with its sandbox", self.ush("pgrep -af 'brave.*--no-sandbox' | grep -v pgrep") == "")
        self.vm.quit_apps()
        self.ush("pkill -x brave; true")
        self.step("and closes", self.wait_gone, "brave", 12)
        self.check("the installer for updated systems has nothing to do on this image", self.vm.sh("test -e /var/lib/ashref/extras-2.0 && echo done")[1].strip() == "done")

    def workspace(self) -> None:
        """A space of one's own: made by hand, opened on its own desktop, quiet, timed, and closed again."""
        self.close_all()
        self.ush("rm -f ~/.local/share/ashref/spaces*.json; mkdir -p ~/qa; echo hello > ~/qa/space.txt")
        self.vm.shell("space-changed", user=USER)
        read = lambda: json.loads(self.ush("cat ~/.local/share/ashref/spaces.json 2>/dev/null") or "[]")  # noqa: E731
        self.launch("workspace")
        time.sleep(1.2)
        self.vm.key("ctrl+n")
        time.sleep(1)
        self.vm.key("enter")
        self.step("a new space is made with the keyboard alone", self.vm.until, lambda: read(), 6, 0.4, "the space")
        made = read()[0]
        self.check("with apps that fit, a folder and a desktop of its own", made["name"] == "Work" and made["desk"] == 2 and "brave-browser.desktop" in made["apps"]
                   and self.ush("test -d ~/Documents/Work && echo there") == "there", made)
        time.sleep(1)
        self.shot("workspace")
        self.close_all()
        ident = made["id"]
        self.py("from ashref.core.spaces import Spaces\nimport os\ns = Spaces()\nx = s.load()[0]\nx.apps = ['org.ashrefos.Calculator.desktop', 'org.ashrefos.Notes.desktop']\n"
                "x.files = [os.path.expanduser('~/qa/space.txt')]\nx.quiet = True\ns.save(x)")
        opened = lambda: sorted(w["app"].rsplit(".", 1)[-1] for w in self.state()["windows"])  # noqa: E731
        self.vm.shell(f"space-open {ident}", user=USER)
        self.step("opening it starts its apps and its file", self.vm.until, lambda: opened() == ["Calculator", "Editor", "Notes"], 25, 0.5, "the three windows")
        s = self.state()
        self.check("on its own desktop", s["workspace"][1] == 1 and s["space"]["current"] == ident, (s["workspace"], s["space"]))
        self.check("where notifications keep quiet", self.setting("notifications.dnd") is True)
        self.vm.shell(f"space-focus {ident} 1", user=USER)
        self.check("the focus timer runs", (self.state()["space"]["timer"] or {}).get("minutes") == 1, self.state()["space"])
        time.sleep(0.6)
        self.shot("workspace-open")
        self.vm.key("super+1")
        self.step("leaving it ends the quiet", self.vm.until, lambda: self.setting("notifications.dnd") is False and self.state()["space"]["current"] == "", 6, 0.4, "the usual state")
        self.vm.shell(f"space-open {ident}", user=USER)
        self.step("coming back leads to the same desktop", self.vm.until, lambda: self.state()["space"]["current"] == ident, 6, 0.4, "the space")
        time.sleep(3)
        self.check("and starts no app twice", opened().count("Calculator") == 1 and opened().count("Notes") == 1, opened())
        self.step("the time there is counted", self.vm.until, lambda: self.ush("cat ~/.local/share/ashref/spaces-time.json 2>/dev/null").count(ident) == 1, 75, 2, "the first minute")
        self.step("the timer ends and says so", self.vm.until, lambda: self.state()["space"]["timer"] is None and "Time for a break" in json.dumps(self.state()), 80, 1, "the notification")
        self.shot("workspace-break")
        self.vm.shell(f"space-close {ident}", user=USER)
        self.step("closing it closes its windows", self.vm.until, lambda: opened() == [], 10, 0.5, "the windows to close")
        self.check("and nothing is left of it", self.state()["space"]["open"] == [] and self.setting("notifications.dnd") is False, self.state()["space"])
        self.vm.key("super+1")
        self.ush("rm -f ~/.local/share/ashref/spaces*.json")
        self.vm.shell("space-changed", user=USER)
        time.sleep(1)

    def clipboard(self) -> None:
        """Super+V: everything that was copied, by kind, pasted where one was writing; what is pinned outlives the session."""
        self.close_all()
        kinds = lambda: self.state()["copied"]  # noqa: E731
        self.vm.shell("clear-clipboard", user=USER)
        self.ush("mkdir -p ~/qa && cp /usr/share/ashref/wallpapers/$(ls /usr/share/ashref/wallpapers | grep -m1 jpg) ~/qa/pic.jpg 2>/dev/null; "
                 "python3 -c \"import gi; gi.require_version('GdkPixbuf','2.0'); from gi.repository import GdkPixbuf as G; import os; p=G.Pixbuf.new(G.Colorspace.RGB,False,8,320,200); p.fill(0x3366ccff); p.savev(os.path.expanduser('~/qa/blue.png'),'png',[],[])\"")
        def copy(args: str, want: list[str], what: str):
            self.ush(f"setsid -f sh -c {json.dumps('wl-copy ' + args)} > /dev/null 2>&1 < /dev/null")
            self.step(what, self.vm.until, lambda: kinds()[:len(want)] == want, 10, 0.4, "the entry")
        copy("'first words'", ["text"], "a copied text is listed")
        copy("https://www.debian.org/", ["link", "text"], "a copied address is listed as a link")
        copy("--type image/png < ~/qa/blue.png", ["image", "link", "text"], "a copied picture is listed")
        copy("--type text/uri-list file:///etc/hostname", ["files", "image", "link", "text"], "copied files are listed")
        self.ush("setsid -f sh -c \"printf secret | wl-copy --type x-kde-passwordManagerHint\" > /dev/null 2>&1 < /dev/null")
        time.sleep(1.5)
        self.check("a password from a password manager is not", kinds()[:4] == ["files", "image", "link", "text"], kinds())
        self.ush("printf '' > ~/qa/paste.txt; ashref-app editor ~/qa/paste.txt > /dev/null 2>&1 &")
        self.wait_view("editor")
        time.sleep(1.5)
        self.vm.key("super+v")
        self.step("Super+V opens it", self.vm.until, lambda: "clipboard" in self.state()["open"], 6, 0.3, "the clipboard")
        time.sleep(0.8)
        self.shot("clipboard-kinds")
        self.vm.type("first")
        time.sleep(0.8)
        self.vm.key("enter")
        self.step("choosing an entry closes the list", self.vm.until, lambda: "clipboard" not in self.state()["open"], 6, 0.3, "the list to close")
        time.sleep(1.2)
        self.vm.key("ctrl+s")
        self.step("and pastes it where one was writing", self.vm.until, lambda: self.ush("cat ~/qa/paste.txt").strip() == "first words", 6, 0.5, "the pasted words")
        self.close_all()
        self.py("from ashref.core.clipboard import History\nh = History()\ni = next(i for i in h.items if i['kind'] == 'image')\nh.toggle_pin(i['id'])")
        self.check("a pinned picture is kept on the drive", self.ush("ls ~/.local/share/ashref/clipboard | wc -l") == "2" and self.ush("stat -c %a ~/.local/share/ashref/clipboard") == "700", self.ush("ls -la ~/.local/share/ashref/clipboard"))
        self.ush("rm -rf ~/.local/share/ashref/clipboard; systemctl --user restart ashref-shell")
        self.vm.until(lambda: "windows" in self.state(), 20, 1, "the shell")
        time.sleep(3)

    def focus(self) -> None:
        """Notifications in groups, a rule for each application, and a focus that keeps them away for a while."""
        self.close_all()
        def send(app: str, title: str, urgency: int = 1):
            self.ush("busctl --user call org.freedesktop.Notifications /org/freedesktop/Notifications org.freedesktop.Notifications Notify 'susssasa{sv}i' -- "
                     f"{json.dumps(app)} 0 '' {json.dumps(title)} 'some words' 0 1 urgency y {urgency} 5000")
        popups = lambda: self.state()["popups"]  # noqa: E731
        for n in range(3):
            send("Chat", f"Message {n}")
        send("Mail", "A letter")
        send("Mail", "A letter")
        time.sleep(1)
        groups = self.state()["groups"]
        self.check("messages are grouped by application", sorted(groups.values())[-2:] == [1, 3] or {1, 3} <= set(groups.values()), groups)
        self.vm.key("super+n")
        self.step("Super+N opens the notification centre", self.vm.until, lambda: "center" in self.state()["open"], 6, 0.3, self.state()["open"])
        time.sleep(0.8)
        self.shot("center")
        self.vm.key("escape")
        time.sleep(6)
        self.vm.shell("focus-study 1", user=USER)
        self.step("a focus begins", self.vm.until, lambda: self.state()["focus"] == "study", 5, 0.3, "the focus")
        send("Chat", "While studying")
        send("Alarm", "It burns", 2)
        time.sleep(1)
        self.check("it keeps messages away, but not urgent ones", "While studying" not in popups() and "It burns" in popups(), popups())
        self.check("they wait in the list", "While studying" in self.state()["notifications"])
        self.shot("focus")
        self.step("it ends by itself and says what was missed", self.vm.until, lambda: self.state()["focus"] == "" and "While studying" not in popups() and "while you were focused" in json.dumps(self.state()["notifications"]), 75, 1, "the end")
        self.shot("focus-end")
        self.py("from ashref.core.config import Settings\nfrom ashref.core import focus\nfocus.set_rule(Settings(), 'chat', 'off')")
        time.sleep(1)
        send("Chat", "Switched off")
        time.sleep(0.8)
        self.check("an application that is switched off is not heard", "Switched off" not in json.dumps(self.state()["notifications"]), self.state()["notifications"])
        self.py("from ashref.core.config import Settings\nSettings().set('notifications.rules', {})")
        self.py("from ashref.core.config import Settings\nimport time\nt = time.localtime(time.time() - 60)\nu = time.localtime(time.time() + 3600)\n"
                "Settings().set('focus.schedule', [{'mode': 'work', 'from': time.strftime('%H:%M', t), 'to': time.strftime('%H:%M', u), 'days': [0,1,2,3,4,5,6], 'on': True}])")
        self.step("the timetable starts a focus", self.vm.until, lambda: self.state()["focus"] == "work", 70, 1, "the focus of the timetable")
        self.py("from ashref.core.config import Settings\nSettings().set('focus.schedule', [])")
        self.vm.shell("dnd", user=USER)
        self.step("and one can end it", self.vm.until, lambda: self.state()["focus"] == "", 6, 0.3, "the end")

    def privacy(self) -> None:
        """What an application may reach: a virtual camera and sound card, and a program that tries everything."""
        self.close_all()
        self.vm.sh("modprobe vivid n_devs=1; udevadm settle")
        cam = self.ush("ls /dev/video* | head -1")
        self.check("there is a camera to test with", cam.startswith("/dev/video"), cam)
        probe = """import os, socket, subprocess, sys, json, time
def can(f):
    try:
        f(); return True
    except Exception as e:
        return False
def net():
    s = socket.create_connection(('10.0.2.2', 22), 3) if False else socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(('10.0.2.2', 53)); s.send(b'x')
def mic():
    p = subprocess.run(['timeout', '3', 'parecord', '--raw', '/tmp/rec.raw'], capture_output=True); assert os.path.getsize('/tmp/rec.raw') > 0
def play():
    p = subprocess.run(['timeout', '3', 'pactl', 'list', 'short', 'sinks'], capture_output=True, text=True); assert p.returncode == 0 and p.stdout.strip()
out = {'camera': can(lambda: os.close(os.open('CAM', os.O_RDWR))), 'files': os.path.exists(os.path.expanduser('~/Documents/mine.txt')), 'downloads': os.path.exists(os.path.expanduser('~/Downloads/got.txt')),
       'internet': can(net), 'microphone': can(mic), 'play': can(play), 'keys': os.path.exists(os.path.expanduser('~/.ssh/id_test')), 'settings': os.path.exists(os.path.expanduser('~/.config/probe.conf')),
       'mics': [l.split('\\t')[1] for l in subprocess.run(['timeout', '5', 'pactl', 'list', 'short', 'sources'], capture_output=True, text=True).stdout.splitlines() if '.monitor' not in l]}
open(os.path.expanduser('~/.config/probe.out'), 'w').write(json.dumps(out))
time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].replace('.', '').isdigit() else 0)
""".replace("CAM", cam)
        self.ush("mkdir -p ~/Documents ~/Downloads ~/.ssh ~/.config ~/.local/bin; echo x | tee ~/Documents/mine.txt ~/Downloads/got.txt ~/.ssh/id_test ~/.config/probe.conf > /dev/null")
        self.vm.sh("cat > /usr/local/bin/qaprobe.py", stdin=probe)
        self.vm.sh("mkdir -p /usr/local/share/applications; printf '[Desktop Entry]\\nType=Application\\nName=Probe\\nIcon=camera-web\\nExec=/usr/bin/python3 /usr/local/bin/qaprobe.py %%f\\n' > /usr/local/share/applications/qaprobe.desktop; "
                   "update-desktop-database /usr/local/share/applications")
        time.sleep(4)                                      # until the menu has noticed the new entry

        def run(rules: dict) -> dict:
            self.py("from ashref.core.config import Settings\nfrom ashref.core import guard\ns = Settings()\n"
                    f"s.set('privacy.apps', {{'qaprobe.desktop': {rules!r}}} if {bool(rules)} else {{}})\nguard.apply(s, 'qaprobe.desktop')")
            time.sleep(0.5)
            self.ush("rm -f ~/.config/probe.out")
            self.vm.shell("launch qaprobe.desktop", user=USER)
            told = lambda: self.ush("cat ~/.config/probe.out 2>/dev/null").startswith("{")  # noqa: E731
            try:
                self.vm.until(told, 25, 0.5, "the probe")
            except VMError:                                # say what it was waiting for
                print(self.ush("ps -eo pid,etimes,wchan:20,args | grep -v grep | grep -E 'qaprobe|pactl|parecord|bwrap|dbus-proxy'; cat ~/.config/ashref/settings.json | grep -A8 privacy; "
                               "ls -la ~/.local/share/applications; journalctl --user -q --no-pager -n 25 | cut -c1-220"), flush=True)
                raise
            return json.loads(self.ush("cat ~/.config/probe.out"))
        free = run({})
        self.check("without a limit it reaches everything", all(free[k] for k in ("camera", "files", "downloads", "internet", "play", "keys", "settings", "microphone")) and free["mics"], free)
        r = run({"camera": False})
        self.check("camera off: no camera, all else as before", not r["camera"] and r["files"] and r["internet"] and r["microphone"] and r["play"] and not r["keys"], r)
        r = run({"microphone": False})
        self.check("microphone off: it plays but can't record", not r["microphone"] and not r["mics"] and r["play"] and r["camera"] and r["files"], r)
        r = run({"files": "none"})
        self.check("files off: no documents, its own settings stay", not r["files"] and not r["downloads"] and r["settings"] and r["camera"] and r["internet"], r)
        r = run({"files": "downloads"})
        self.check("only Downloads: just those", not r["files"] and r["downloads"], r)
        r = run({"internet": False})
        self.check("internet off: no way out", not r["internet"] and r["files"] and r["play"], r)
        r = run({"camera": False, "microphone": False, "files": "none", "internet": False})
        self.check("everything off at once", not any(r[k] for k in ("camera", "microphone", "files", "downloads", "internet", "keys")) and r["play"], r)
        run({})
        self.check("allowing it again removes the container", self.ush("ls ~/.local/share/applications | grep -c qaprobe") == "0")
        # who uses it now
        self.ush(f"setsid -f python3 -c \"import os,time; os.open('{cam}', os.O_RDWR); time.sleep(6)\" > /dev/null 2>&1 < /dev/null")
        self.step("the bar says that the camera is in use", self.vm.until, lambda: self.state()["in_use"].get("camera"), 6, 0.3, "the sign")
        self.shot("privacy-sign")
        self.step("and when it no longer is", self.vm.until, lambda: not self.state()["in_use"].get("camera"), 12, 0.5, "the sign to go")
        self.ush("setsid -f timeout 5 parecord --raw /dev/null > /dev/null 2>&1 < /dev/null")
        self.step("the same for the microphone", self.vm.until, lambda: self.state()["in_use"].get("microphone"), 6, 0.3, "the sign")
        self.check("the diary remembers both", {e["what"] for e in json.loads(self.ush("cat ~/.local/state/ashref/privacy.json"))} == {"camera", "microphone"}, self.ush("cat ~/.local/state/ashref/privacy.json"))
        # the whole computer
        call = lambda name, on: self.ush(f"systemd-run --user --wait -q busctl call org.ashrefos.System1 /org/ashrefos/System1 org.ashrefos.System1 SetSensor sb {name} {on}; echo $?")  # noqa: E731
        opens = lambda: self.ush(f"python3 -c \"import os; os.open('{cam}', os.O_RDWR)\" 2>/dev/null; echo $?")  # noqa: E731
        self.check("the camera can be switched off for the whole computer", call("camera", "false") == "0" and opens() == "1", self.vm.sh(f"ls -la {cam}; getfacl {cam}")[1])
        self.vm.sh("rmmod vivid; modprobe vivid n_devs=1; udevadm settle")
        self.check("also one that is plugged in later", opens() == "1", self.vm.sh(f"ls -la {cam}")[1])
        self.check("and on again", call("camera", "true") == "0" and opens() == "0", self.vm.sh(f"ls -la {cam}; getfacl {cam}")[1])
        self.check("the microphone too", call("microphone", "false") == "0" and self.vm.sh("stat -c %a /dev/snd/pcmC*c | sort -u")[1].strip() == "0", self.vm.sh("ls -la /dev/snd")[1])
        call("microphone", "true")
        time.sleep(2)
        self.check("and back", self.vm.sh("stat -c %a /dev/snd/pcmC*c | sort -u")[1].strip() != "0" and "yes" not in self.ush("LC_ALL=C pactl get-source-mute @DEFAULT_SOURCE@"), self.ush("pactl list sources"))
        self.ush("ashref-app settings --page privacy > /dev/null 2>&1 &")
        self.wait_view("settings")
        time.sleep(4)
        self.shot("privacy-page")
        self.close_all()
        # A real program in the container: the browser, with a sandbox of its own inside.
        self.py("from ashref.core.config import Settings\nfrom ashref.core import guard\ns = Settings()\ns.set('privacy.apps', {'brave-browser.desktop': {'camera': False, 'files': 'downloads'}})\nguard.apply(s, 'brave-browser.desktop')")
        time.sleep(1)
        self.vm.shell("launch brave-browser.desktop", user=USER)
        self.step("Brave opens its window with limits", self.wait_view, "brave", 40)
        time.sleep(4)
        self.shot("privacy-brave")
        self.check("inside the container", self.ush("pgrep -c bwrap") not in ("0", ""), self.ush("ps aux | grep -c bwrap"))
        self.py("from ashref.core.config import Settings\nfrom ashref.core import guard\ns = Settings()\ns.set('privacy.apps', {})\nguard.apply(s, 'brave-browser.desktop')")
        self.ush("pkill -f brave; true")
        time.sleep(1)
        self.vm.sh("rm -f /usr/local/share/applications/qaprobe.desktop /usr/local/bin/qaprobe.py; rmmod vivid")

    def browser(self) -> None:
        """The system's own browser: its first page belongs to it alone, and a new template rearranges it without losing a tab."""
        self.close_all()
        self.ush("""mkdir -p ~/qa/web && cd ~/qa/web && cat > site.html <<'P'
<!doctype html><title>Site page</title><body style="margin:0"><a href="ashref://go/?q=file:///etc/passwd" style="display:block;height:300px">go</a>
<a href="ashref://start/" style="display:block;height:300px">start</a><iframe src="ashref://start/"></iframe>
<script>fetch('ashref://start/').then(()=>document.title='it was read').catch(()=>{});</script>
P
echo '<!doctype html><title>Second page</title>second' > second.html; setsid -f python3 -m http.server 8125 --bind 127.0.0.1 >/dev/null 2>&1 </dev/null""")
        title = lambda: (self.view("browser") or {}).get("title", "")  # noqa: E731
        try:
            self.vm.until(lambda: "200" in self.ush("curl -sI http://127.0.0.1:8125/site.html | head -1"), 10, 0.5, "the test web server")
            self.vm.app("browser", "http://127.0.0.1:8125/site.html")
            self.vm.until(lambda: "Site page" in title(), 25, 0.5, "the test page")
            x, y, w, h = self.settle("browser")
            for part, at in (("its commands", 0.35), ("its first page", 0.72)):
                self.vm.click(x + w // 2, y + round(h * at))
                time.sleep(1)
                self.check(f"a web site cannot reach {part}", "Site page" in title(), title())
            self.vm.key("ctrl+t")
            self.step("a new tab shows the first page", self.vm.until, lambda: "New tab" in title(), 8, 0.4, "the first page")
            time.sleep(1)
            self.shot("browser-start")
            self.vm.type("127.0.0.1:8125/second.html")
            self.vm.key("enter")
            self.step("an address typed there opens", self.vm.until, lambda: "Second page" in title(), 10, 0.4, "the second page")
            for look in ("ember", "clear", "aurora", "ashref"):
                self.py(f"from ashref.core.config import Settings\nSettings().choose({look!r})")
                time.sleep(1.8)
                self.vm.key("ctrl+pgup")
                time.sleep(0.6)
                one = title()
                self.vm.key("ctrl+pgdn")
                time.sleep(0.6)
                self.check(f"both tabs are still there in {look}, and the keyboard too", "Site page" in one and "Second page" in title(), (one, title()))
            self.vm.key("ctrl+w")
            self.step("closing a tab leaves the other", self.vm.until, lambda: "Site page" in title(), 6, 0.4, "the first tab")
        except VMError as e:
            self.check("the browser section ran", False, e)
        self.check("no error in the browser", "Traceback" not in self.ush("journalctl --user --no-pager --since -2min | grep -A9 'browser.*Traceback'"))
        self.ush("pkill -f '[h]ttp.server 8125'; true")
        self.close_all()

    def downloads_and_dialogs(self, home: str) -> None:
        # A link to something the browser cannot show is saved, under the name it has on the server.
        self.ush("rm -f ~/Downloads/bundle*.zip; cd ~/qa && setsid -f python3 -m http.server 8123 --bind 127.0.0.1 >/dev/null 2>&1 </dev/null")
        try:
            self.vm.until(lambda: "200" in self.ush("curl -sI http://127.0.0.1:8123/bundle.zip | head -1"), 10, 0.5, "the test web server")
            self.vm.app("browser", "http://127.0.0.1:8123/bundle.zip")
            self.wait_view("browser", 25)
            self.step("browser saves a download in Downloads", self.vm.until,
                      lambda: self.ush("cmp -s ~/qa/bundle.zip ~/Downloads/bundle.zip && echo same") == "same", 15, 0.5, "the downloaded file")
            self.step("the tab a download started in shows the start page", self.vm.until,
                      lambda: "New tab" in (self.view("browser") or {}).get("title", ""), 8, 0.5, "the start page")
        except VMError as e:
            self.check("browser downloads a file", False, e)
        self.ush("pkill -f '[h]ttp.server 8123'; true")
        self.vm.quit_apps()
        self.wait_gone("browser", 10)
        # A file chooser is GTK's own, runs inside the application and shares the application's taskbar entry.
        self.vm.app("editor", f"{home}/qa/notes.txt")
        self.wait_view("editor", 20)
        time.sleep(1.0)
        env = self.ush("tr '\\0' '\\n' < /proc/$(pgrep -f '[a]shref[.]apps[.]editor' | head -1)/environ | grep '^GDK_DEBUG='")
        self.check("applications use the built-in file chooser", "no-portals" in env, env)
        self.vm.key("ctrl+o")
        try:
            self.vm.until(lambda: len([v for v in self.views() if "editor" in v["app-id"].lower()]) == 2, 10, 0.5, "the file chooser")
            entries = [w for w in self.state()["windows"] if "editor" in w["app"].lower()]
            self.check("a file chooser shares its application's taskbar entry", len(entries) == 1, entries)
            self.shot("file-chooser")
        except VMError as e:
            self.check("Ctrl+O opens a file chooser", False, e)
        self.vm.key("Escape")
        self.vm.quit_apps()
        # Programs written for GTK 3 follow the dark and light scheme through a theme of their own.
        want = "Ashref-dark" if self.setting("appearance.scheme") == "dark" else "Adwaita"
        got = self.ush("test -f /usr/share/themes/Ashref-dark/gtk-3.0/gtk.css && gsettings get org.gnome.desktop.interface gtk-theme")
        self.check("GTK 3 programs are given the theme that matches the scheme", got == f"'{want}'", got)

    def files(self) -> None:
        self.close_all()
        # The unit tests, including the ones that need the desktop's libraries and are skipped on a build machine.
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for part in ("tests/unit", "src", "data", "packaging", "build", "tools", "VERSION"):
                tar.add(ROOT / part, arcname=part, filter=lambda i: None if "__pycache__" in i.name or i.name.endswith((".jpg", ".otf", ".pf2")) else i)
        self.vm.sh("rm -rf /tmp/qa-src && mkdir -p /tmp/qa-src && base64 -d | tar -xz -C /tmp/qa-src && chown -R ashref: /tmp/qa-src", stdin=base64.b64encode(buf.getvalue()).decode(), timeout=60)
        # ASHREF_IN_IMAGE leaves out the tests of the publisher's repository tool, which needs GnuPG; the image has none.
        out = self.vm.ush("cd /tmp/qa-src && ASHREF_IN_IMAGE=1 python3 -m unittest discover -s tests/unit 2>&1 | tail -4", user=USER, timeout=120)[1]
        ran = re.search(r"Ran (\d+) tests", out)
        self.check(f"unit tests pass inside the system ({ran.group(1) if ran else '?'} tests)", "OK" in out.splitlines()[-1] and "skipped" not in out.splitlines()[-1], out[-300:])
        # Files, with mouse and keyboard.
        self.ush("rm -rf ~/qa-files; mkdir -p ~/qa-files; printf 'keep me' > ~/qa-files/report.txt; gio trash --empty")
        home = self.ush("echo $HOME")
        self.launch("files", f"{home}/qa-files")
        time.sleep(1.5)
        x, y, _w, _h = self.settle("files")
        first, second, trash_row = (x + 296, y + 96), (x + 450, y + 96), (x + 58, y + 424)   # the first two items of the grid; "Trash" in the sidebar
        exists = lambda rel: self.ush(f"test -e ~/qa-files/{rel} && echo yes") == "yes"  # noqa: E731
        trashed = lambda: "summary.txt" in self.ush("gio trash --list")  # noqa: E731
        action = lambda name: self.ush(f"gdbus call --session --dest org.ashrefos.Files --object-path /org/ashrefos/Files/window/1 --method org.gtk.Actions.Activate {name} '[]' '{{}}'")  # noqa: E731
        self.vm.key("ctrl+shift+n")
        time.sleep(1.0)
        self.vm.type("Projects")
        self.vm.key("enter")
        self.step("Ctrl+Shift+N makes a folder", self.vm.until, lambda: self.ush("test -d ~/qa-files/Projects && echo yes") == "yes", 6, 0.4, "the folder")
        time.sleep(1.0)
        self.shot("files")
        self.vm.click(*second)                             # folders sort first: the file is the second item
        time.sleep(0.4)
        self.vm.key("F2")
        time.sleep(0.8)
        self.vm.key("ctrl+a")
        self.vm.type("summary.txt")
        self.vm.key("enter")
        self.step("F2 renames the selected file", self.vm.until, lambda: self.ush("cat ~/qa-files/summary.txt 2>/dev/null") == "keep me" and not exists("report.txt"), 6, 0.4, "the renamed file")
        time.sleep(1.0)
        self.vm.click(*second)
        time.sleep(0.4)
        self.vm.key("ctrl+c")
        time.sleep(0.3)
        self.vm.click(*first, count=2)
        self.step("double-clicking a folder opens it", self.vm.until, lambda: self.view("files")["title"] == "Projects", 6, 0.4, "the folder to open")
        time.sleep(0.6)
        self.vm.key("ctrl+v")
        self.step("copy and paste copies the file into the folder", self.vm.until,
                  lambda: self.ush("cat ~/qa-files/Projects/summary.txt 2>/dev/null") == "keep me" and exists("summary.txt"), 8, 0.4, "the copy")
        time.sleep(2.0)                                    # the listing catches up with a file that was renamed into place
        self.shot("files-pasted")
        self.vm.click(*first)                              # only possible if the pasted file is listed
        time.sleep(0.4)
        self.vm.key("Delete")
        self.step("the pasted file is listed, and Delete moves it to the trash", self.vm.until, lambda: not exists("Projects/summary.txt") and trashed(), 8, 0.4, "the file in the trash")
        self.vm.click(*trash_row)
        self.step("the sidebar opens the trash", self.vm.until, lambda: self.view("files")["title"] == "Trash", 6, 0.4, "the trash")
        time.sleep(1.2)
        self.vm.click(*first)
        time.sleep(0.4)
        self.vm.click(*first, button="right")
        time.sleep(0.8)
        self.shot("files-trash-menu")
        self.vm.key("escape")
        time.sleep(0.4)
        self.vm.click(*first)
        time.sleep(0.3)
        action("restore")                                  # the menu's "Restore", run on what is selected in the window
        self.step("Restore puts a trashed file back where it was", self.vm.until, lambda: self.ush("cat ~/qa-files/Projects/summary.txt 2>/dev/null") == "keep me" and not trashed(), 6, 0.4, "the restored file")
        time.sleep(1.5)
        self.shot("files-trash-after-restore")
        # Back to the folder; delete for good, which asks first.
        self.vm.key("ctrl+l")
        time.sleep(0.6)
        self.vm.key("ctrl+a")
        self.vm.type(f"{home}/qa-files/Projects")
        self.vm.key("enter")
        self.step("typing a location opens it", self.vm.until, lambda: self.view("files")["title"] == "Projects", 6, 0.4, "the folder")
        time.sleep(1.2)
        self.vm.click(*first)
        time.sleep(0.4)
        self.vm.key("shift+Delete")
        time.sleep(1.2)
        self.shot("files-delete-confirm")
        self.check("deleting forever asks first", exists("Projects/summary.txt"))
        self.vm.key("Tab")                                 # the dialog opens on Cancel
        self.vm.key("enter")
        self.step("confirming deletes the file for good", self.vm.until, lambda: not exists("Projects/summary.txt") and not trashed(), 6, 0.4, "the deletion")
        self.close_all()

    def software(self) -> None:
        """The calls the Store makes, for real: needs the internet (the signed Debian archive)."""
        if "1 received" not in self.vm.sh("ping -c1 -W4 deb.debian.org 2>&1")[1]:
            print("SKIP  software: the VM has no internet connection", flush=True)
            return
        code = (
            "import gi, subprocess, sys\nsys.path.insert(0, '/usr/lib/ashref')\nfrom ashref.core import updates\ngi.require_version('PackageKitGlib', '1.0')\nfrom gi.repository import PackageKitGlib as Pk\n"
            "task = Pk.Task(); task.set_interactive(False)\nflt = Pk.filter_bitfield_from_string\nquiet = lambda *_: None\n"
            "state = lambda: subprocess.run(['dpkg-query', '-W', '-f=${Status}', 'cowsay'], capture_output=True, text=True).stdout or 'absent'\n"
            "updates.refresh(task, quiet); print('refreshed', flush=True)\n"
            "pk = [p for p in task.search_details(flt('newest;arch'), ['cowsay'], None, quiet, None).get_package_array() if p.get_name() == 'cowsay']\n"
            "print('found', pk[0].get_id().split(';')[3], flush=True)\n"
            "task.install_packages_sync([pk[0].get_id()], None, quiet, None); print('installed:', state(), flush=True)\n"
            "print('runs:', subprocess.run(['/usr/games/cowsay', 'moo'], capture_output=True, text=True).returncode, flush=True)\n"
            "inst = task.resolve(flt('installed'), ['cowsay'], None, quiet, None).get_package_array()\n"
            "task.remove_packages_sync([inst[0].get_id()], False, True, None, quiet, None); print('removed:', state(), flush=True)\n"
            "print('updates:', len(task.get_updates(flt('none'), None, quiet, None).get_package_array()), flush=True)\n")
        self.ush("cat > /tmp/pk-test.py <<'PYEOF'\n" + code + "PYEOF")
        # Run as a unit of the user's session, as apps are: that is what the system's permission rules look at.
        out = self.vm.ush("timeout 200 systemd-run --user --wait --pipe --collect --quiet python3 /tmp/pk-test.py", user=USER, timeout=220)[1]
        self.check("the package lists are refreshed from the archive", "refreshed" in out, out[-300:])
        self.check("a package is found in the signed Debian archive", "found debian-" in out, out[-300:])
        self.check("it installs", "installed: install ok installed" in out, out[-300:])
        self.check("the installed program runs", "runs: 0" in out, out[-300:])
        self.check("it is removed again", "removed: absent" in out or "removed: deinstall" in out or "removed: unknown" in out, out[-300:])
        self.check("available updates can be listed", "updates: " in out, out[-300:])
        path = self.ush("tr '\\0' '\\n' < /proc/$(pgrep -f '[a]shref[.]shell[.]main' | head -1)/environ | grep ^PATH=")
        self.check("the menus find games, which Debian installs in a folder of their own", "/usr/games" in path, path)

    def displays(self) -> None:
        """A second display is plugged in and out while the desktop runs (a virtual one the compositor provides)."""
        wf = lambda code: self.py("from ashref.core.wayfire import Wayfire\nimport json\nw = Wayfire()\n" + code)  # noqa: E731
        self.close_all()
        self.launch("calculator")
        time.sleep(1)
        wf("w.call('wayfire/create-headless-output', width=1280, height=800)")
        second = lambda: next((m for m in self.state()["monitors"] if m.startswith("HEADLESS")), None)  # noqa: E731
        name = self.step("the shell notices a display that is plugged in", self.vm.until, second, 10, 0.5, "the second display")
        if not name:
            return
        time.sleep(2)
        areas = json.loads(wf("print(json.dumps({o['name']: o['workarea'] for o in w.outputs()}))").splitlines()[-1])
        self.check("the new display gets its own taskbar", areas[name]["height"] < 800, areas)
        self.ush("grim /tmp/both-displays.png")
        (SHOTS / "desktop-displays.png").write_bytes(base64.b64decode(self.vm.sh("base64 -w0 /tmp/both-displays.png", timeout=30)[1]))
        # The pointer now spans both displays, so half the x coordinate reaches the first one.
        x, y, w, _h = self.geo("calculator")
        self.vm.click((x + w // 2) // 2, y + 18)
        self.vm.until(lambda: self.view("calculator")["activated"], 5, 0.3, "the window to be active")
        self.vm.key("super+shift+o")
        self.step("Super+Shift+O moves the window to the other display", self.vm.until, lambda: self.view("calculator")["output-name"] == name, 6, 0.4, "the window on the second display")
        self.vm.key("super+shift+o")
        self.step("and back again", self.vm.until, lambda: self.view("calculator")["output-name"] != name, 6, 0.4, "the window on the first display")
        x, y, w, _h = self.settle("calculator")
        self.vm.drag((x + w // 2) // 2, y + 18, (1280 + 620) // 2, y + 150, steps=24)
        self.step("dragging a window across the edge moves it to the other display", self.vm.until, lambda: self.view("calculator")["output-name"] == name, 6, 0.4, "the window on the second display")
        wf(f"w.call('wayfire/destroy-headless-output', output={name!r})")
        self.step("unplugging a display is noticed", self.vm.until, lambda: second() is None, 10, 0.5, "the display to go")
        v = self.view("calculator")
        self.check("its windows move to the display that is left", v is not None and v["output-name"] != name and 0 <= v["geometry"]["x"] < 1280, v and (v["output-name"], v["geometry"]))
        self.check("the shell is still running", self.ush("systemctl --user is-active ashref-shell") == "active")
        self.close_all()

    def extras(self) -> None:
        """The optional parts as the live system shows them, the title bar under the pointer, the touchpad's gestures, and the assistant's question before a command."""
        self.close_all()
        put = "from ashref.core.config import Settings; s = Settings(); "
        missing = self.vm.sh("cat > /tmp/icons.py; systemd-run -q --machine=ashref@ --user --pipe --wait python3 -W ignore /tmp/icons.py", stdin=ICONS)[1].strip()
        self.check("every symbol the system uses has a picture", missing == "[]", missing[-300:])
        self.check("the assistant starts without any AI", self.setting("ai.provider") == "local-commands", self.setting("ai.provider"))
        self.check("windows do not bend by themselves", self.setting("appearance.elastic") is False)
        # A window stays under the pointer, every time it is taken: from the second move on it used to jump back first.
        self.launch("calculator")
        time.sleep(2)
        x, y, w, h = self.settle("calculator")
        keys = (x + w - 120, y + 6, x + w - 8, y + 40)              # the window's own buttons, to find it in a picture
        for n, (dx, dy) in enumerate(((-200, 40), (60, 30), (90, -30))):
            self.vm.approach(x + 90, y + 16)
            time.sleep(0.4)
            before = Image.open(self.shot(f"grab-{n}")).convert("L").crop(keys)
            self.vm.button(True)
            time.sleep(0.3)
            self.check("pressing the title bar does not move the window", self.geo("calculator") == (x, y, w, h), self.geo("calculator"))
            for i in range(1, 9):
                self.vm.move(x + 90 + dx * i // 8, y + 16 + dy * i // 8)
            time.sleep(0.4)
            now = Image.open(self.shot(f"grab-{n}-held")).convert("L")
            off = {(ex, ey): sum(ImageStat.Stat(ImageChops.difference(before, now.crop((keys[0] + dx + ex, keys[1] + dy + ey, keys[2] + dx + ex, keys[3] + dy + ey)))).sum)
                   for ex in range(-30, 31, 2) for ey in range(-30, 31, 2)}
            self.check(f"the window is under the pointer while it is held (move {n + 1})", min(off, key=off.get) == (0, 0), min(off, key=off.get))
            self.vm.button(False)
            time.sleep(0.8)
            got = self.geo("calculator")
            self.check(f"and stays exactly where it is let go (move {n + 1})", got == (x + dx, y + dy, w, h), (got, (x + dx, y + dy, w, h)))
            x, y, w, h = got
            keys = (x + w - 120, y + 6, x + w - 8, y + 40)
        # In the live system the optional parts are shown, but nothing can be added.
        for page in ("developer", "driver", "phone", "assistant"):
            self.launch("settings", "--page", page)
            time.sleep(1.5)
            self.shot(f"extras-{page}")
        code, out = self.vm.ush("busctl call org.ashrefos.System1 /org/ashrefos/System1 org.ashrefos.System1 ChangeSets asb 1 git true", user=USER)
        self.check("a program that is not the person at the screen can't add programs", code != 0 and "authorized" in out, out)
        code, out = self.vm.ush("busctl call org.ashrefos.System1 /org/ashrefos/System1 org.ashrefos.System1 ChangeSets asb 1 vlc true", user=USER)
        self.check("only the fixed sets are accepted", code != 0, out)
        self.close_all()
        # The tour: the tips can be tried and skipped.
        self.launch("welcome")
        time.sleep(2)
        self.shot("welcome")
        self.py(put + "s.set('session.welcomed', False)")
        x, y, w, h = self.settle("welcome")
        self.check("the welcome window fits on the screen", h <= self.output()["workarea"]["height"], (x, y, w, h))
        self.vm.click(x + 60, y + h - 34)
        self.step("the tour can be skipped", self.wait_gone, "welcome", 8)
        self.check("and does not come back by itself", self.setting("session.welcomed") is True)
        # Three fingers on a touchpad.
        self.vm.sh("cat > /tmp/touch.py", stdin=(ROOT / "tests/vm/touchpad.py").read_text())
        self.vm.sh("modprobe uinput")
        place = lambda: self.state()["workspace"]  # noqa: E731
        first = place()
        self.vm.sh("python3 /tmp/touch.py left 3", timeout=30)
        time.sleep(1.5)
        second = place()
        self.vm.sh("python3 /tmp/touch.py right 3", timeout=30)
        time.sleep(1.5)
        self.check("three fingers to the side change the workspace, and back", second != first and place() == first, (first, second, place()))
        self.py(put + "s.set('input.gestures', False)")
        time.sleep(1.5)
        self.vm.sh("python3 /tmp/touch.py left 3", timeout=30)
        time.sleep(1.5)
        self.check("the gestures can be switched off", place() == first, (first, place()))
        self.py(put + "s.set('input.gestures', True)")
        # A model asks for a command: it is shown, and runs only after a yes. The model is a stand-in that always wants the same.
        self.vm.sh("cat > /tmp/model.py", stdin=(ROOT / "tests/vm/fake_ollama.py").read_text())
        self.ush("setsid -f python3 /tmp/model.py > /tmp/model.log 2>&1 < /dev/null")
        self.py(put + "s.update({'ai.ollama_url': 'http://127.0.0.1:11499', 'ai.ollama_model': 'stand-in', 'ai.provider': 'ollama'})")
        ran = lambda: self.ush("test -e ~/made-by-the-assistant && echo yes || echo no")  # noqa: E731
        self.py(put + "s.set('side.side', 'left')")           # the keys below are measured with the side panel there
        time.sleep(1.5)
        self.vm.shell("assistant", user=USER)
        time.sleep(1.5)
        for want in (False, True):
            self.vm.type("please make the file for me")
            self.vm.key("enter")
            time.sleep(3)
            self.shot(f"command-{'allow' if want else 'decline'}")
            self.check("a command is shown and does not run by itself", ran() == "no")
            # The card is the last thing in the panel, right above the field: "Allow" at its left, "Decline" next to it.
            self.vm.click(*(ALLOW if want else DECLINE))
            time.sleep(2.5)
            self.shot(f"command-{'allowed' if want else 'declined'}")
            self.check("after Allow it runs" if want else "after Decline it does not run", ran() == ("yes" if want else "no"), ran())
            self.vm.click(980, 678)                     # back into the field
        self.vm.shell("assistant", user=USER)
        self.ush("rm -f ~/made-by-the-assistant; pkill -f /tmp/model.py; true")
        self.py(put + "s.update({'ai.provider': 'local-commands', 'ai.ollama_model': '', 'ai.ollama_url': 'http://127.0.0.1:11434'})")

    def daily(self) -> None:
        """The vault, the weather, Quick Share, a recording and a voice memo."""
        self.close_all()
        code = lambda text: self.py("import sys; sys.path.insert(0, '/usr/lib/ashref')\n" + text)
        rules = lambda: self.vm.sh("iptables -S ufw-user-input | grep -c ashref-share; ip6tables -S ufw6-user-input | grep -c ashref-share")[1].split()
        # Quick Share: a door for the time of the window
        self.check("the door for Quick Share is closed", rules() == ["0", "0"], rules())
        self.launch("share")
        self.step("Quick Share opens its door", self.vm.until, lambda: rules()[0] != "0", 10, 0.5, "the firewall rules")
        address = self.ush("ip -4 -o addr show scope global | head -1 | awk '{print $4}' | cut -d/ -f1")
        self.check("the page for the phone answers", "Quick Share" in self.ush(f"curl -s -m 8 http://{address}:47115/"), address)
        self.check("nothing is answered without encryption", self.ush(f"curl -s -m 8 -o /dev/null -w '%{{http_code}}' -d hello http://{address}:47115/abc/text") == "404")
        self.check("without the key there is nothing", self.ush(f"curl -s -m 8 -o /dev/null -w '%{{http_code}}' http://{address}:47115/abc/list") == "404")
        self.vm.sh("rm -rf /tmp/share-page; cat > /tmp/share_page.py", stdin=(Path(__file__).parent / "share_page.py").read_text())
        said = self.ush("(setsid python3 /tmp/share_page.py serve /tmp/share-page >/dev/null 2>&1 &); sleep 2; timeout 45 python3 /tmp/share_page.py use /tmp/share-page 2>/dev/null; pkill -f '[s]hare_page.py serve'")
        self.check("a browser sends and gets files through the encrypted page", said.splitlines()[-1:] == ["ok"], said[-600:])
        self.ush("pkill -9 -f '[a]shref[.]apps[.]share'")
        self.step("the door closes, also when the application dies", self.vm.until, lambda: rules() == ["0", "0"], 10, 0.5, "the rules to go")
        # A recording: sign in the bar's state, a film, nothing left over
        self.ush("rm -rf ~/qa-film")
        home = self.ush("echo $HOME")
        code(f"from ashref.core import recording as r\nr.start({{'output': '', 'area': '', 'sound': 'both', 'rate': 30, 'folder': '{home}/qa-film'}})")
        time.sleep(6)
        busy = code("from ashref.core import recording as r\nprint(bool(r.state()))")
        self.check("the screen is being recorded", busy.endswith("True"), busy)
        self.shot("recording")
        code("from ashref.core import recording as r\nr.stop()")
        self.step("the film is saved", self.vm.until, lambda: "mp4" in self.ush("cat $XDG_RUNTIME_DIR/ashref-recorded.json"), 15, 0.5, "the film")
        self.check("the film has a size, and no sound mixer is left", int(self.ush("stat -c %s ~/qa-film/*.mp4") or 0) > 5000 and self.ush("pactl list short modules | grep -c ashref_recording") == "0", self.ush("ls -l ~/qa-film; pactl list short modules | tail -4"))
        # A memo
        self.launch("memos")
        time.sleep(1.5)
        self.vm.key("ctrl+r")
        time.sleep(3)
        self.vm.key("ctrl+r")
        self.step("a voice memo is kept", self.vm.until, lambda: int(self.ush("cat ~/Music/'Voice Memos'/*.ogg 2>/dev/null | wc -c") or 0) > 300, 10, 0.5, "the memo")
        self.close_all()
        # The vault: made with the keyboard, nothing readable in the file
        self.launch("vault")
        time.sleep(1.5)
        for _ in range(2):
            self.vm.type("Blue-Harbor-Kettle-71")
            self.vm.key("ret")
            time.sleep(0.5)
        self.step("a vault is made", self.vm.until, lambda: self.ush("stat -c %a ~/.local/share/ashref/vault.json 2>/dev/null") == "600", 10, 0.5, "the vault's file")
        self.shot("vault")
        self.close_all()
        # No town, no request
        self.check("the weather asks nothing before a town is chosen", self.setting("weather.place") == {} and self.ush("ls ~/.cache/ashref/weather.json 2>/dev/null") == "")

    def recent(self) -> None:
        """What came with 4.7."""
        self.close_all()
        alive = lambda: self.vm.sh("pgrep -c wayfire")[1].strip()  # noqa: E731
        names = lambda: sorted(v["app-id"].split(".")[-1] for v in self.views())  # noqa: E731
        self.vm.key("super+tab")
        time.sleep(1.2)
        self.check("the overview answers with no window open, and the desktop goes on", alive() != "0" and "windows" in self.state(), self.state())
        self.shot("overview-empty")
        self.vm.key("esc")
        time.sleep(0.8)
        self.close_all()
        for app in ("calculator", "notes"):
            self.launch(app)
        time.sleep(1.5)
        before = {v["app-id"]: tuple(v["geometry"].values()) for v in self.views()}
        self.vm.key("super+tab")
        time.sleep(1.2)
        self.shot("overview")
        self.vm.click(640, 690)
        time.sleep(1.3)
        self.check("a click beside the windows leaves the overview, each window where it was", {v["app-id"]: tuple(v["geometry"].values()) for v in self.views()} == before, (before, names()))
        self.close_all()
        # the four questions about passwords and power
        self.check("no password after the display was off, and none after sleep", self.setting("power.lock_after") in (0, None), self.setting("power.lock_after"))
        # sound comes out; in VirtualBox it did not until something else had opened the chip once
        out = self.ush("python3 -c \"import wave;w=wave.open('/tmp/t.wav','w');w.setparams((1,2,48000,0,'NONE',''));w.writeframes(b'\\x00\\x10'*48000)\"; (timeout 8 paplay /tmp/t.wav && echo played) & sleep 0.6; grep -h state /proc/asound/card*/pcm*p/sub*/status; wait")
        self.check("a sound is played to its end", "RUNNING" in out and out.endswith("played"), out)
        kinds = self.py("from ashref.core import openers\nimport json\nprint(json.dumps({m: [a.get_id() for a in openers.suitable(m)] for m in ('application/pdf', 'text/x-csrc', 'image/png')}))")
        self.check("Open with offers suitable programs only", "org.ashrefos.Reader.desktop" in kinds and "org.ashrefos.Calculator.desktop" not in kinds and "org.ashrefos.Terminal.desktop" not in kinds, kinds)
        icons = self.py("from gi.repository import Gio, Gtk\nGtk.init()\nfrom gi.repository import Gdk\nt = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())\nprint([m for m in ('text-x-python', 'text-css', 'text-x-csrc', 'application-javascript', 'text-rust') if not t.has_icon(m)])")
        self.check("languages have icons of their own", icons.strip().endswith("[]"), icons)

    def session(self) -> None:
        self.close_all()
        self.py("from ashref.core.config import Settings\nSettings().choose('ashref')")
        before = self.setting("appearance.accent")
        self.py("from ashref.core.config import Settings\nfrom ashref.core.config import ACCENTS\ns = Settings()\n"
                "s.set('appearance.accent', next(a for a in ACCENTS if a != s.get('appearance.accent')))")
        changed = self.setting("appearance.accent")
        self.check("a setting can be changed", changed != before, (before, changed))
        self.py("from ashref.core.config import Settings\nSettings().choose('denim')")      # the login screen must follow
        time.sleep(4)
        self.vm.shell("logout", user=USER)
        greeter = lambda: self.vm.sh("pgrep -fc 'ashref[.]greeter[.]main'")[1].strip() != "0"  # noqa: E731
        sessions = lambda: self.vm.sh(f"loginctl list-sessions --no-legend | grep -c ' {USER} .* user '")[1].strip()  # noqa: E731
        try:
            self.vm.until(greeter, 12, 0.5, "the login screen")
        except VMError:
            self.shot("logout-dialog")                     # signing out asks first when the shell shows a confirmation
            self.vm.key("enter")
        self.step("signing out from the shell returns to the login screen", self.vm.until, greeter, 30, 0.5, "the login screen")
        self.step("nobody is logged in after signing out", self.vm.until, lambda: sessions() == "0", 15, 0.5, "the session to end")
        time.sleep(3)
        self.shot("greeter")
        # The login screen takes no typing while a password is being checked, and a refusal is deliberately slow.
        refusals = lambda: int(self.vm.sh("journalctl -b -u greetd --no-pager | grep -c 'authentication error'")[1].strip() or 0)  # noqa: E731
        n = refusals()
        self.vm.type("wrong-password")
        self.vm.key("enter")
        self.step("the login screen refuses a wrong password", self.vm.until, lambda: refusals() > n and sessions() == "0", 20, 0.5, "the refusal")
        time.sleep(1.5)
        self.shot("greeter-wrong")
        self.vm.type(demo_password())
        self.vm.key("enter")
        self.step("the right password starts the desktop", self.vm.until, lambda: self.ush("systemctl --user is-active ashref-shell") == "active", 40, 1, "the desktop")
        self.vm.until(lambda: "windows" in self.state(), 20, 1, "the shell")
        self.check("the template was kept across sessions", self.setting("appearance.template") == "denim", self.setting("appearance.template"))
        self.py("from ashref.core.config import Settings\nSettings().choose('ashref')")
        self.check("the changed setting was kept across sessions", self.setting("appearance.accent") == changed, self.setting("appearance.accent"))
        failed = self.ush("systemctl --user --failed --no-legend")
        self.check("no failed services in the new session", failed == "", failed)
        self.py(f"from ashref.core.config import Settings\nSettings().set('appearance.accent', {before!r})")
        time.sleep(2)
        self.shot("after-login")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sections", nargs="*", choices=["windows", "shell", "studio", "icons", "allapps", "topbar", "templates", "motion", "workspace", "clipboard", "focus", "privacy", "browser", "apps", "files", "software", "displays", "extras", "daily", "recent", "session", []], default=[])
    p.add_argument("--keep", action="store_true", help="leave the VM running afterwards")
    p.add_argument("--name", default="qa")
    a = p.parse_args()
    isos = sorted((ROOT / "out").glob("ashref-os-*.iso"))
    if not isos:
        print("no ISO in out/: run the build first", file=sys.stderr)
        return 2
    vm = VM(a.name)
    d = Desktop(vm)
    try:
        fresh = not vm.running()
        if fresh:
            vm.start(isos[-1])
            print(f"live system reachable after {vm.wait(180):.0f} s", flush=True)
        vm.until(lambda: d.ush("systemctl --user is-active ashref-shell") == "active", 90, 1, "the desktop")
        vm.until(lambda: "windows" in d.state(), 30, 1, "the shell")
        if fresh:
            d.check("a new system wears Atelier", d.setting("appearance.template") == "atelier", d.setting("appearance.template"))
            d.shot("first-look")
            d.py("from ashref.core.config import Settings\nSettings().choose('ashref')")      # the places and sizes below are those of this one
            # Figures for docs/STATUS.md, taken from the system's own clocks and counters.
            up = float(d.ush("systemctl --user show ashref-shell -p ActiveEnterTimestampMonotonic --value") or 0) / 1e6
            print(f"desktop shell running {up:.1f} s after the kernel started", flush=True)
            time.sleep(20)
            print("memory in use, desktop idle: " + d.ush("awk '/MemTotal/{t=$2} /MemAvailable/{a=$2} END{printf \"%d of %d MB\", (t-a)/1024, t/1024}' /proc/meminfo"), flush=True)
        for name in a.sections or ["windows", "shell", "studio", "icons", "allapps", "topbar", "templates", "motion", "workspace", "clipboard", "focus", "privacy", "browser", "apps", "files", "software", "displays", "extras", "daily", "recent", "session"]:
            t = time.time()
            print(f"-- {name}", flush=True)
            try:
                getattr(d, name)()
            except (VMError, KeyError, TypeError, IndexError, ValueError) as e:
                d.check(f"{name}: the section ran to its end", False, f"{type(e).__name__}: {e}")
                try:
                    d.shot(f"{name}-stopped")
                except (VMError, OSError):
                    pass
            print(f"   {name} took {time.time() - t:.0f} s", flush=True)
    except VMError as e:
        d.check("the live system starts", False, e)
    finally:
        if not a.keep:
            try:
                vm.stop()
            except (VMError, OSError):
                pass
    print(f"\n{d.count - len(d.failed)} of {d.count} checks passed" + ("" if not d.failed else "; failed: " + "; ".join(d.failed)))
    return 1 if d.failed else 0


if __name__ == "__main__":
    sys.exit(main())
