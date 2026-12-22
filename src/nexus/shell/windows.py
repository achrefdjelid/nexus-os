"""Live model of open windows and workspaces, fed by the compositor's event stream."""
from __future__ import annotations

import logging

from ..core.ui import GLib, GObject
from ..core.wayfire import Wayfire, WayfireError

log = logging.getLogger("nexus.windows")


class Windows(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
                    "workspace": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__()
        self.wf = Wayfire()
        self.views: dict[int, dict] = {}
        self.outputs: list[dict] = []
        self.focused: int | None = None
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
        if changed:
            self.emit("changed")
        if moved:
            self.emit("workspace")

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
