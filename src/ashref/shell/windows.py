"""Live model of open windows and workspaces, fed by the compositor's event stream."""
from __future__ import annotations

import logging

from ..core.ui import GLib, GObject
from ..core.wayfire import Wayfire, WayfireError

log = logging.getLogger("ashref.windows")


def inside(box: dict, area: dict) -> tuple[int, int, int, int] | None:
    """A window that is larger than the room there is, after a change of scale or resolution: as large as the room, and wholly in it."""
    if box["width"] <= area["width"] + 2 and box["height"] <= area["height"] + 2:
        return None
    across = area.get("across") or area["x"] + area["width"]
    desk = (box["x"] + box["width"] // 2) // across * across             # the workspaces lie side by side
    w, h = min(box["width"], area["width"]), min(box["height"], area["height"])
    x = min(max(box["x"] - desk, area["x"]), area["x"] + area["width"] - w) + desk
    return x, min(max(box["y"], area["y"]), area["y"] + area["height"] - h), w, h


def beside(g: dict, old: dict, new: dict) -> tuple[int, int, int, int] | None:
    """Where a window goes when the room for windows changes from `old` to `new`; None when it can stay. A side on which it already
    lay outside, because somebody put it there, does not count."""
    out = []
    for at, size in (("x", "width"), ("y", "height")):
        a, n = g[at], g[size]
        start, end = new[at], new[at] + new[size]
        if a >= old[at] and a < start:
            a = start
        elif a + n <= old[at] + old[size] and a + n > end:
            a = max(start, end - n)
        if a >= start and a + n > end and g[at] + n <= old[at] + old[size]:
            n = end - a
        out.append((a, n))
    (x, w), (y, h) = out
    return None if (x, y, w, h) == (g["x"], g["y"], g["width"], g["height"]) else (x, y, w, h)


class Windows(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "workspace": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__()
        self.wf = Wayfire()
        self.views: dict[int, dict] = {}
        self.outputs: list[dict] = []
        self.focused: int | None = None
        self.last: int | None = None         # the window that had the keyboard last
        self._pending = 0
        self._connect()

    def _connect(self) -> bool:
        try:
            self.wf.watch(self._event, self._lost)
            self.reload()
        except WayfireError as e:
            log.warning("%s; retrying", e)
            GLib.timeout_add_seconds(2, self._connect)
        return False

    def _lost(self):
        log.warning("lost the compositor event stream")
        GLib.timeout_add_seconds(1, self._connect)

    def _event(self, e: dict):
        if e.get("event") == "view-mapped":
            GLib.timeout_add(450, lambda: self.keep_inside() or False)       # when the window has opened
        if e.get("event", "").startswith(("view-", "wset-", "output-", "plugin-")) and not self._pending:
            self._pending = GLib.timeout_add(25, self._flush)  # merge bursts of events into one refresh

    def _flush(self):
        self._pending = 0
        self.reload()
        return False

    def reload(self):
        try:
            # The compositor may call a window active that has just been minimised; for the person it is not.
            views = {v["id"]: v | {"activated": v["activated"] and not v["minimized"]} for v in self.wf.views()}
            outputs = self.wf.outputs()
        except WayfireError as e:
            log.warning("%s", e)
            return
        views = self.without_dialogs(views)
        def key(v):
            return v["app-id"], v["title"], v["minimized"], v["activated"], v.get("output-id")
        changed = {i: key(v) for i, v in views.items()} != {i: key(v) for i, v in self.views.items()}
        moved = [(o["id"], o["workspace"]) for o in outputs] != [(o["id"], o["workspace"]) for o in self.outputs]
        order = [i for i in self.views if i in views] + [i for i in views if i not in self.views]
        self.views = {i: views[i] for i in order}  # keep taskbar order stable
        self.outputs = outputs
        self.focused = next((i for i, v in views.items() if v["activated"]), None)
        self.last = self.focused if self.focused is not None else self.last
        if changed:
            self.emit("changed")
        if moved:
            self.emit("workspace")

    def areas(self) -> dict[int, dict]:
        """The room for windows on every display."""
        try:
            return {o["id"]: o["workarea"] | {"across": o["geometry"]["width"]} for o in self.wf.outputs()}
        except WayfireError:
            return {}

    def make_room(self, before: dict[int, dict]):
        """The bars or the side panel have changed: windows that were clear of them and now lie under one move beside it."""
        now = self.areas()
        for v in list(self.views.values()):
            old, new = before.get(v.get("output-id")), now.get(v.get("output-id"))
            if not old or not new or old == new or v.get("tiled-edges") or v.get("fullscreen") or v.get("minimized"):
                continue
            to = inside(v["geometry"], new) or beside(v["geometry"], old, new)
            if to:
                try:
                    self.wf.place(v["id"], *to)
                except WayfireError as e:
                    log.warning("%s", e)

    def keep_inside(self):
        """A program that opens a window larger than the room there is gets it as large as the room."""
        now = self.areas()
        for v in list(self.views.values()):
            if (area := now.get(v.get("output-id"))) and not (v.get("tiled-edges") or v.get("fullscreen") or v.get("minimized")) and (to := inside(v["geometry"], area)):
                self._try(self.wf.place, v["id"], *to)

    @staticmethod
    def without_dialogs(views: dict[int, dict]) -> dict[int, dict]:
        """A dialog belongs to the window it was opened from: one taskbar entry, shown active while the dialog has the focus."""
        def root(i: int) -> int:
            seen, j = {i}, i
            while (p := views[j].get("parent", -1)) in views:
                if p in seen:
                    return i                               # parents that form a loop: leave the window alone
                seen.add(p)
                j = p
            return j
        roots = {i: root(i) for i in views}
        for i, r in roots.items():
            if r != i and views[i].get("activated"):
                views[r]["activated"] = True
        return {i: v for i, v in views.items() if roots[i] == i}

    def by_app(self) -> dict[str, list[dict]]:
        groups: dict[str, list[dict]] = {}
        for v in self.views.values():
            groups.setdefault(v["app-id"], []).append(v)
        return groups

    def _try(self, fn, *args):
        try:
            fn(*args)
        except WayfireError as e:
            log.warning("%s", e)

    def activate(self, view: int):
        if self.views.get(view, {}).get("minimized"):
            self._try(self.wf.minimize, view, False)
        self._try(self.wf.focus, view)

    def give_back(self):
        """The keyboard goes back to the window that had it, unless that is closed or put away."""
        if self.last in self.views and not self.views[self.last].get("minimized"):
            self._try(self.wf.focus, self.last)

    def minimize(self, view: int):
        self._try(self.wf.minimize, view, True)

    def close(self, view: int):
        self._try(self.wf.close_view, view)

    def click(self, views: list[dict]):
        """Taskbar behaviour: focus; minimise when already focused; cycle when the app has several windows."""
        ids = [v["id"] for v in views]
        if self.focused in ids:
            if len(ids) == 1:
                self.minimize(ids[0])
            else:
                self.activate(ids[(ids.index(self.focused) + 1) % len(ids)])
        else:
            recent = max(views, key=lambda v: v.get("last-focus-timestamp", 0))
            self.activate(recent["id"])

    def workspace(self, output_name: str | None = None) -> tuple[int, int, int] | None:
        o = next((o for o in self.outputs if output_name in (None, o["name"])), None)
        return (o["id"], o["workspace"]["x"], o["workspace"]["grid_width"]) if o else None

    def switch(self, x: int, output_id: int):
        self._try(self.wf.set_workspace, x, 0, output_id)
