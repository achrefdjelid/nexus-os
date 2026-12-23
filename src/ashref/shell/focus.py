"""Carries out the focus: ends it on time, starts it by the timetable, puts the applications that wait away, and says at the
end what was kept back. The rules are in core/focus.py."""
from __future__ import annotations

import datetime as dt
import time

from ..core import focus, ui
from ..core.ui import GLib


class Focus:
    def __init__(self, shell):
        self.shell, self.settings = shell, shell.settings
        self.on = bool(self.settings.get("notifications.dnd"))
        self.seen, self.timer = "", 0
        self.settings.on_change(self.changed)
        self.look()
        GLib.timeout_add_seconds(20, self.look)

    def changed(self, key, _value):
        if key == "notifications.dnd":
            now = bool(self.settings.get(key))
            if now != self.on:
                self.on = now
                (self.began if now else self.ended)()
        if key in ("focus.until", "focus.schedule", "notifications.dnd"):
            self.arm()

    def arm(self):
        """Be there when it ends, not up to twenty seconds later."""
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        until = self.settings.get("focus.until")
        if self.settings.get("notifications.dnd") and until:
            self.timer = GLib.timeout_add(int(max(0.2, min(until - time.time(), 3600)) * 1000) + 50, self.rang)

    def rang(self) -> bool:
        self.timer = 0
        self.look()
        return False

    def look(self) -> bool:
        s, until = self.settings, self.settings.get("focus.until")
        if s.get("notifications.dnd") and until and time.time() >= until:
            focus.end(s)
        entry = focus.due(s.get("focus.schedule"), dt.datetime.now())
        if entry and entry[2] != self.seen:              # once for each time it is due: whoever stops it early is left alone
            self.seen = entry[2]
            if not s.get("notifications.dnd"):
                focus.begin(s, entry[0], until=entry[1].timestamp())
        for bars in self.shell.bars.values():
            for bar in bars:
                bar.load_status()
        return True

    def toggle(self):
        if self.settings.get("notifications.dnd"):
            focus.end(self.settings)
        else:
            focus.begin(self.settings, self.settings.get("focus.mode"), self.settings.get("focus.length"))

    def began(self):
        self.shell.notifications.held = []
        away = focus.mode(self.settings).pause
        for v in list(self.shell.windows.views.values()):
            info = ui.find_app(v["app-id"])
            if info and info.get_id() in away and not v.get("minimized"):
                self.shell.windows.minimize(v["id"])

    def ended(self):
        n = self.shell.notifications
        there = {x.id for x in n.history}
        held, n.held = [x for x in n.held if x.id in there], []
        if held and self.settings.get("focus.summary"):
            title, text = focus.summary(held)
            n.post(title, text, "ashref-bell-symbolic", actions=(("Show them", lambda: self.shell.toggle("center")),))

    def waits(self, info) -> bool:
        """An application that was put aside for now: ask before it opens."""
        ident = info.get_id() or ""
        if not focus.paused(self.settings, ident):
            return False
        mode, left = focus.mode(self.settings), focus.left(self.settings)
        self.shell.notifications.post(f"{info.get_display_name()} waits until you are done", f"{mode.name}" + (f", {left}." if left else "."), mode.icon, sure=True,
                                      actions=(("Open anyway", lambda: self.shell.launch(info, sure=True)), ("End the focus", lambda: focus.end(self.settings))))
        return True
