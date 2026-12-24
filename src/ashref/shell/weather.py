"""The weather for the bar and the desktop. It asks only after a place was chosen, and at most every half hour."""
from __future__ import annotations

from ..core import weather
from ..core.ui import GLib, GObject, run_async

TICK, AGAIN = 300, 8                 # seconds: between looks at the clock; after signing in, when the network is still coming up


class Weather(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, shell):
        super().__init__()
        self.shell, self.now, self.asking, self.online = shell, None, False, None
        s = shell.settings
        s.on_change(lambda key, _v: self.chosen() if key in ("weather.place", "weather.unit") else None)
        shell.status.connect("changed", lambda *_: self.connected())
        self.chosen(ask=False)
        GLib.timeout_add_seconds(AGAIN, lambda: self.look() or False)
        GLib.timeout_add_seconds(TICK, lambda: self.look() or True)

    @property
    def place(self) -> dict:
        return self.shell.settings.get("weather.place")

    def chosen(self, ask: bool = True):
        self.now = weather.kept(self.place, self.shell.settings.get("weather.unit")) if self.place else None
        self.emit("changed")
        if ask:
            self.look()

    def connected(self):
        """The network came back: an old answer is replaced at once."""
        online = self.shell.status.network()["label"]
        if online != self.online:
            self.online = online
            GLib.timeout_add_seconds(3, lambda: self.look() or False)

    def look(self):
        if self.asking or not self.place:
            return
        self.asking, place, unit = True, self.place, self.shell.settings.get("weather.unit")

        def done(found):
            self.asking = False
            if (place, unit) != (self.place, self.shell.settings.get("weather.unit")):
                self.look()                                  # another place was chosen meanwhile
            elif found != self.now:
                self.now = found
                self.emit("changed")

        def failed(e):
            self.asking = False
            self.shell.log.info("weather: %s", e)
            if (place, unit) != (self.place, self.shell.settings.get("weather.unit")):
                self.look()
            elif self.now and not weather.kept(place, unit):     # nothing is better than something from this morning
                self.now = None
                self.emit("changed")
        run_async(lambda: weather.get(place, unit), done, failed)
