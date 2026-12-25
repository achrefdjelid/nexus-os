"""Watches for new versions of Ashref OS and tells the user: a notification once per version, and a button in the taskbar
and an entry in the system menu for as long as the version waits. Installing is started in Settings > Updates."""
from __future__ import annotations

import time

from ..core import security, system, updates
from ..core.ui import Gio, GLib, GObject, run_async

FIRST, TICK, EVERY = 40, 600, 3600       # seconds: after signing in, between looks at the clock, between two checks


class Updates(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, shell):
        super().__init__()
        self.shell, self.log = shell, shell.log
        self.running = updates.installed_version()       # the version this desktop was started from
        self.now: dict = {"installed": self.running, "available": "", "news": "", "live": updates.live(), "installing": False, "checked": 0.0}
        self.checking, self.pending, self.told, self.online = False, 0, self.running, False
        self.percent, self.poll = None, 0                # how far an installation is
        self.then = ""                                   # what follows the installation: Reboot, PowerOff, or nothing
        self.note = 0                                    # the notification about the version on offer
        # The version file changes when a new version has been installed, the state folder when somebody checked.
        self.monitors = [Gio.File.new_for_path("/" + updates.VERSION).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None),
                         Gio.File.new_for_path("/" + updates.STATE).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)]
        for m in self.monitors:
            m.connect("changed", lambda _m, f, *_: None if f.get_basename().startswith(updates.PROGRESS) else self.soon())
        self.load()
        shell.status.connect("changed", lambda *_: self.connected())
        GLib.timeout_add_seconds(FIRST, self.tick, True)
        GLib.timeout_add_seconds(TICK, self.tick, False)

    @property
    def offer(self) -> str:
        """The version that waits to be installed, or ""."""
        return "" if self.waiting or self.now["installing"] else self.now["available"]

    @property
    def waiting(self) -> bool:
        """A new version is installed, but this desktop still runs the old one."""
        return bool(self.running and self.now["installed"] and self.now["installed"] != self.running)

    def soon(self):
        """Read the state again once the files have settled."""
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(1500, self._settled)

    def _settled(self):
        self.pending = 0
        self.load()
        return False

    def load(self):
        run_async(updates.status, self.loaded, lambda e: self.log.warning("update state: %s", e))

    def loaded(self, now: dict):
        failed_before, self.now = self.now.get("failed_at"), now
        note, s = self.shell.notifications, self.shell.settings
        if now["installing"]:
            self.soon()
            self.poll = self.poll or GLib.timeout_add(700, self.measure)
        elif self.waiting and self.then:
            method, self.then, self.told = self.then, "", now["installed"]
            run_async(lambda: system.login1(method), None, lambda e: note.post("The update is installed", f"The computer couldn't go down by itself: {e}", "dialog-warning-symbolic", 2))
        elif self.waiting and self.told != now["installed"]:
            self.told = now["installed"]
            note.post(f"Ashref OS {now['installed']} is installed", "Restart when it suits you. Everything goes on as it is until then.", "software-update-available-symbolic",
                      actions=(("Restart…", lambda: self.shell.do("restart")),))
        elif failed_before is not None and now["failed_at"] > failed_before:
            self.then = ""                               # it stays on: somebody has to know
            note.post("The update wasn't installed", now["install_error"], "dialog-warning-symbolic", 2,
                      actions=(("Show the update", lambda: self.shell.settings_page("updates")),))
        if self.offer and s.get("updates.announced") != self.offer:
            s.set("updates.announced", self.offer)
            text = "This USB stick or disc keeps its version. Settings explains how to get the new one." if now["live"] else now["news"] or "It is ready to be installed."
            self.note = note.post(f"Ashref OS {self.offer} is available", text, "software-update-available-symbolic", timeout=20000,
                      actions=(("Show the update", self.open),))
        self.emit("changed")

    def install_then(self, method: str):
        """Install the version on offer and restart or shut down once it is in place. If it isn't, the computer stays on and says why."""
        what = "restarts" if method == "Reboot" else "shuts down"

        def begun(_r):
            self.then = method
            note = self.shell.notifications.post(f"Installing Ashref OS {self.now['available']}", f"The computer {what} by itself once it is done. Save your work.", "software-update-available-symbolic", timeout=0,
                                                 actions=(("Show", self.open), ("Stay on", lambda: setattr(self, "then", "")),))
            self.note = note or self.note
            self.soon()
        run_async(lambda: system.ashrefd("InstallUpdate"), begun, lambda e: self.shell.notifications.post("The update wasn't started", str(e), "dialog-warning-symbolic", 2))

    def measure(self) -> bool:
        found = updates.progress()
        percent = round(found["percent"]) if found else None
        if percent != self.percent:
            self.percent = percent
            self.emit("changed")
        if not self.now["installing"]:
            self.poll, self.percent = 0, None
        return bool(self.poll)

    def open(self):
        """Settings > Updates. The notification has done its job, and would cover the page."""
        self.shell.notifications.close(self.note, 2)
        self.shell.settings_page("updates")

    def connected(self):
        """Just came online (Wi-Fi was joined, the computer woke up): look a few seconds later instead of at the next tick."""
        online = self.shell.status.network()["kind"] in ("wifi", "wired")
        if online and not self.online:
            GLib.timeout_add_seconds(8, self.tick, True)
        self.online = online

    def tick(self, first: bool) -> bool:
        """Ask the channel when the last answer is old, the computer is online and automatic updates are not switched off."""
        due = time.time() - self.now["checked"] > EVERY or self.now["checked"] > time.time()
        if due and updates.channel() and security.automatic_updates() and self.shell.status.network()["kind"] not in ("none", "connecting"):
            self.check()
        return not first

    def check(self):
        if self.checking:
            return
        self.checking = True

        def done(problem=None):
            self.checking = False
            if problem:
                self.log.info("checking for a new version: %s", problem)
            self.load()
        run_async(lambda: system.ashrefd("CheckForUpdates"), lambda _r: done(), done)
