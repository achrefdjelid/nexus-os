"""While the screen is recorded the bar shows a red sign with the time; a click on it ends the recording."""
from __future__ import annotations

import json
import time
from pathlib import Path

from ..core import paths, recording, wfconfig
from ..core.ui import Gio, GLib, GObject


class Recorder(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, shell):
        super().__init__()
        self.shell, self.now, self.timer = shell, recording.state(), 0
        self.monitor = Gio.File.new_for_path(str(recording.NOTE.parent)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.monitor.connect("changed", lambda _m, f, new, _e: {x.get_basename() for x in (f, new) if x} & {recording.NOTE.name, recording.LAST.name} and self.look())
        if self.now:
            self.timer = GLib.timeout_add_seconds(1, self.tick)
        self.keep_awake()                                    # a recording may have ended while the desktop was not running
        GLib.timeout_add(2500, lambda: self.look() and False)

    @property
    def time(self) -> str:
        return recording.length(time.time() - self.now["since"]) if self.now else ""

    def look(self):
        before, self.now = self.now, recording.state()
        if self.now and not self.timer:
            self.timer = GLib.timeout_add_seconds(1, self.tick)
        if bool(before) != bool(self.now):
            self.keep_awake()
        if not self.now:
            self.over()                                      # also for one that failed before it was seen here
        self.emit("changed")

    def keep_awake(self):
        """The screen stays on while it is recorded."""
        try:
            wfconfig.write(self.shell.settings, self.shell.software, testing=paths.testing())
        except OSError as e:
            self.shell.log.warning("recorder: %s", e)

    def tick(self):
        if self.now and not recording.state():               # it ended without saying so
            self.look()
        if not self.now:
            self.timer = 0
            return False
        self.emit("changed")
        return True

    def over(self):
        try:
            last = json.loads(recording.LAST.read_text())
            if last.get("told"):
                return
            paths.atomic_write(recording.LAST, json.dumps(last | {"told": True}))      # once, also when the desktop starts again
        except (OSError, ValueError):
            return
        post, spawn = self.shell.notifications.post, self.shell.spawn
        if last["file"]:
            path = Path(last["file"])
            post("The recording is saved" if last.get("whole", True) else "The recording may be damaged", f"{path.name}\n{last['problem']}".strip(), "org.ashrefos.Recorder", actions=(("Play", lambda: spawn(["ashref-app", "media", str(path)])), ("Show in Files", lambda: spawn(["ashref-app", "files", str(path.parent)]))), sure=True)
        else:
            post("The screen wasn't recorded", last["problem"], "dialog-error-symbolic", sure=True)
