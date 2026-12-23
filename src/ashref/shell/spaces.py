"""The shell's part of the workspaces (ashref.core.spaces): it opens and closes them, knows in which one the person is, counts the
time there, keeps it quiet and runs the focus timer.

A space is where its desktop is. Whoever changes the desktop, with a press, a key or a gesture, changes the space with it."""
from __future__ import annotations

import json
import time
from pathlib import Path

from ..core import focus, paths, spaces, ui
from ..core.ui import Gio, GLib

APP = "org.ashrefos.Workspace"


class Keeper:
    def __init__(self, shell):
        self.shell, self.store, self.now, self.tick = shell, spaces.Spaces(), spaces.read_now(), 0
        shell.windows.connect("workspace", lambda *_: self.look())
        self.look()
        self.run_timer()

    # -- where the person is
    def here(self) -> tuple[int, int, int] | None:
        """(output, desktop counted from 1, how many there are) of the main display."""
        main = self.shell.main_monitor()
        at = self.shell.windows.workspace(main.get_connector() if main else None)
        return (at[0], at[1] + 1, at[2]) if at else None

    def current(self) -> spaces.Space | None:
        return next((s for s in self.store.load() if s.id == self.now["current"]), None) if self.now["current"] else None

    def look(self):
        """Which space is in front now? Quiet comes and goes with it."""
        at, known = self.here(), {s.id: s for s in self.store.load()}
        self.now["open"] = [i for i in self.now["open"] if i in known]
        if self.now["timer"] and self.now["timer"]["space"] not in known:
            self.now["timer"] = None
        front = next((known[i] for i in reversed(self.now["open"]) if at and min(known[i].desk, at[2]) == at[1]), None)
        quiet, s = bool(front and front.quiet), self.shell.settings
        if quiet and self.now["before"] is None:
            self.now["before"] = s.get("notifications.dnd")
            if not self.now["before"]:
                focus.begin(s, "dnd")
        elif not quiet and self.now["before"] is not None:
            before, self.now["before"] = self.now["before"], None
            if not before:
                focus.end(s)
        self.now["current"] = front.id if front else ""
        self.tell()

    def tell(self):
        """The application and the bars show what is in this file."""
        try:
            paths.atomic_write(spaces.now_file(), json.dumps(self.now))
        except OSError as e:
            self.shell.log.warning("spaces: %s", e)
        for bars in self.shell.bars.values():
            for bar in bars:
                bar.load_spaces()

    def minute(self):
        if self.now["current"]:
            spaces.add_time(self.now["current"])

    # -- what can be asked
    def do(self, action: str):
        verb, _, rest = action.removeprefix("space-").partition(" ")
        ident, _, extra = rest.partition(" ")
        space = self.store.get(ident) or (self.current() if verb in ("show", "focus") else None)
        if verb == "changed":                        # the application has written the file
            self.look()
        elif verb == "stop":
            self.now["timer"] = None
            self.tell()
        elif verb == "show":
            self.show(space)
        elif space is None:
            self.shell.log.warning("no such space: %r", action)
        elif verb == "open":
            self.open(space)
        elif verb == "go":
            self.go(space)
        elif verb == "close":
            self.close(space)
        elif verb in ("focus", "rest"):
            usual = space.focus if verb == "focus" else space.rest
            self.start(space, verb, int(extra) if extra.isdigit() and 1 <= int(extra) <= 180 else usual)

    def go(self, space):
        at = self.here()
        if at:
            self.shell.windows.switch(min(space.desk, at[2]) - 1, at[0])

    def open(self, space):
        """Go to its desktop, then start what is not there yet."""
        self.now["open"] = [*(i for i in self.now["open"] if i != space.id), space.id]
        self.go(space)
        GLib.timeout_add(450, lambda: self.fill(space) or False)       # once the desktop has arrived, or windows would open on the way

    def fill(self, space):
        self.shell.windows.reload()
        self.look()
        running, argv = {v["app-id"].lower() for v in self.on_desk(space)}, []
        for name in space.apps:
            info = ui.find_app(name)
            names = {name.lower().removesuffix(".desktop"), ((info.get_startup_wm_class() if hasattr(info, "get_startup_wm_class") else None) or "").lower()} if info else set()
            if info and not names & running:
                argv.append(info)
        for i, info in enumerate(argv):              # one after another, so that they come up in this order
            GLib.timeout_add(250 * i, lambda info=info: self.shell.launch(info) or False)
        wait = 250 * len(argv) + 300
        for uri in [Path(f).as_uri() for f in space.files if Path(f).is_absolute() and Path(f).exists()] + space.sites:
            GLib.timeout_add(wait, lambda uri=uri: self.shell.open_uri(uri) or False)
            wait += 250

    def on_desk(self, space) -> list[dict]:
        """The windows on the desktop of a space."""
        at = self.here()
        screen = next((o for o in self.shell.windows.outputs if at and o["id"] == at[0]), None)
        if not screen:
            return []
        return [v for v in self.shell.windows.views.values() if v.get("output-id") == at[0] and spaces.desk_of(v["geometry"], at[1] - 1, screen["geometry"]["width"]) == min(space.desk, at[2])]

    def close(self, space):
        """Ask every window there to close. One with unsaved work asks the person first, as always."""
        self.shell.windows.reload()
        for v in self.on_desk(space):
            if v["app-id"] != APP:
                self.shell.windows.close(v["id"])
        self.now["open"] = [i for i in self.now["open"] if i != space.id]
        if self.now["timer"] and self.now["timer"]["space"] == space.id:
            self.now["timer"] = None
        self.look()

    def show(self, space):
        """The application itself, on the desktop where the person is: going to it must not lead away from the work."""
        at = self.here()
        screen = next((o for o in self.shell.windows.outputs if at and o["id"] == at[0]), None)
        for v in self.shell.windows.by_app().get(APP, []):
            g = v["geometry"]
            GLib.timeout_add(500, lambda v=v: self.shell.windows.activate(v["id"]) or False)      # once it shows the right page
            if screen and v.get("output-id") == at[0] and not 0 <= g["x"] + g["width"] // 2 < screen["geometry"]["width"]:
                self.shell.windows._try(self.shell.windows.wf.place, v["id"], (g["x"] + g["width"] // 2) % screen["geometry"]["width"] - g["width"] // 2, g["y"], g["width"], g["height"])
        self.shell.spawn(["ashref-app", "workspace", *([f"--space={space.id}"] if space else [])])

    # -- the focus timer
    def start(self, space, kind: str, minutes: int):
        self.now["timer"] = {"space": space.id, "kind": kind, "minutes": minutes, "until": time.time() + minutes * 60}
        self.tell()
        self.run_timer()

    def left(self) -> int:
        """Minutes that are left, begun ones included."""
        t = self.now["timer"]
        return max(0, int((t["until"] - time.time() + 59.5) // 60)) if t else 0

    def run_timer(self):
        if self.tick or not self.now["timer"]:
            return
        shown = [self.left()]

        def second():
            t = self.now["timer"]
            if not t:
                self.tick = 0
                return False
            if time.time() >= t["until"]:
                self.now["timer"], self.tick = None, 0
                self.tell()
                self.ring(t)
                return False
            if self.left() != shown[0]:
                shown[0] = self.left()
                self.tell()
            return True
        self.tick = GLib.timeout_add_seconds(1, second)

    def ring(self, t: dict):
        space = self.store.get(t["space"])
        if space is None:
            return
        again = ("Focus again", lambda: self.do(f"space-focus {space.id}"))
        if t["kind"] == "focus":
            self.shell.notifications.post("Time for a break", f"{t['minutes']} minutes of focus on {space.name} are done." if t["minutes"] != 1 else f"One minute of focus on {space.name} is done.", space.sign, 2,
                                          actions=((f"Rest {space.rest} min", lambda: self.do(f"space-rest {space.id}")), again))
        else:
            self.shell.notifications.post("The break is over", f"Back to {space.name}?", space.sign, 2, actions=(again,))
