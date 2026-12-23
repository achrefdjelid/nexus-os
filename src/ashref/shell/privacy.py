"""Keeps an eye on the camera and the microphones: a sign in the bar while something uses them, the diary behind
Settings > Privacy, and the mute of microphones that cannot be switched off otherwise."""
from __future__ import annotations

import os
import re
import subprocess

from ..core import guard, paths, sensors, ui
from ..core.ui import Gio, GLib, GObject

SIGNS = {"camera": "camera-web-symbolic", "microphone": "audio-input-microphone-symbolic"}


def diary_file():
    return paths.STATE / "privacy.json"


def who(entry: dict) -> tuple[str, str]:
    """(id, name) of the application a process belongs to: by its container, by its program or that of its parents, or as it calls itself."""
    names = [entry.get("binary", "")]
    pid = entry.get("pid", 0)
    for _ in range(5):
        if pid <= 1:
            break
        try:
            if m := re.search(r"app-flatpak-([\w.-]+?)-\d+\.scope", (open(f"/proc/{pid}/cgroup").read())):
                info = ui.find_app(m[1])
                return m[1] + ".desktop", info.get_display_name() if info else m[1]
            names.append(os.path.basename(os.readlink(f"/proc/{pid}/exe")))
            pid = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    names = [n for n in names if n and n not in ("systemd", "bwrap", "python3", "bash", "sh", "wayfire")]
    for name in names:
        for info in Gio.AppInfo.get_all():
            exe = os.path.basename(info.get_executable() or "")
            line = info.get_commandline() or ""
            if info.should_show() and (exe == name or re.search(rf"(^|[/ ]){re.escape(name)}( |$)", line)):
                return info.get_id() or name, info.get_display_name()
        if info := ui.find_app(name):
            return info.get_id() or name, info.get_display_name()
    name = entry.get("name") or "A program"
    return (names[0] if names else name), name


class Privacy(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, shell):
        super().__init__()
        self.shell, self.settings = shell, shell.settings
        self.now: dict[str, dict[str, str]] = {"camera": {}, "microphone": {}}
        self.diary = sensors.Diary(diary_file())
        self.due = self.later = 0
        self.busy = self.again = False
        try:
            self.watch = sensors.Watch()
            GLib.io_add_watch(self.watch.fd, GLib.IO_IN, lambda *_: (self.watch.read() and self.soon()) or True)
        except (OSError, AttributeError) as e:
            shell.log.warning("the camera can't be watched: %s", e)
        shell.status.connect("recording", lambda *_: self.soon())
        self.rules = Gio.File.new_for_path("/" + str(sensors.RULES)).monitor_directory(Gio.FileMonitorFlags.NONE, None)
        self.rules.connect("changed", lambda *_: self.soon())
        ui.run_async(lambda: guard.refresh(self.settings))
        self.soon()

    def soon(self):
        if self.later:                                       # do not wait for the slow round
            GLib.source_remove(self.later)
            self.later = 0
        if not self.due:
            self.due = GLib.timeout_add(350, self.look)

    def look(self) -> bool:
        """One look at a time: a slow one that ends after a newer one would bring back what is over."""
        self.due = self.later = 0
        if self.busy:
            self.again = True
            return False
        self.busy, self.again = True, False

        def work():
            out = {"camera": {}, "microphone": {}}
            for what, found in (("camera", sensors.watching()), ("microphone", sensors.listening())):
                for e in found:
                    if e["pid"] != os.getpid():
                        ident, name = who(e)
                        out[what][ident] = name
            ours, mute = set(self.settings.get("privacy.muted")), not sensors.is_on("microphone")
            if mute or ours:                                 # the microphone of a Bluetooth headset has no device file
                for s in sensors.sources().values():
                    if mute != bool(s.get("mute")) and (mute or s["name"] in ours):
                        subprocess.run(["pactl", "set-source-mute", s["name"], str(int(mute))], capture_output=True, timeout=5, check=False)
                        ours.add(s["name"])
            return out, sorted(ours) if mute else []

        def after():
            self.busy = False
            if self.again:
                self.soon()
            elif not self.due and any(self.now.values()):      # should the end of it ever go unnoticed
                self.later = GLib.timeout_add_seconds(5, self.look)

        def failed(e):
            self.shell.log.info("privacy: %s", e)
            after()

        def done(result):
            now, muted = result
            if muted != self.settings.get("privacy.muted"):
                self.settings.set("privacy.muted", muted)
            changed = now != self.now
            self.now = now
            if self.settings.get("privacy.diary") and self.diary.update(now):
                try:
                    self.diary.save()
                except OSError as e:
                    self.shell.log.warning("privacy diary: %s", e)
            if changed:
                self.emit("changed")
                for bars in self.shell.bars.values():
                    for bar in bars:
                        bar.load_status()
            after()
        ui.run_async(work, done, failed)
        return False

    def signs(self) -> list[tuple[str, str]]:
        """What the bar shows: (icon, words)."""
        if not self.settings.get("privacy.sign"):
            return []
        return [(SIGNS[what], f"{', '.join(sorted(apps.values()))} {'uses' if len(apps) == 1 else 'use'} the {what}") for what, apps in self.now.items() if apps]
