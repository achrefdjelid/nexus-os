"""The mouse wheel moves pages smoothly, in every window of Ashref OS.

GTK jumps by a step for every notch of a wheel. Here each notch moves a goal, and the page glides there with the display's own
rhythm; turning the wheel further only moves the goal on. Touchpads are left alone: they already deliver a fine movement."""
from __future__ import annotations

import math

from gi.repository import Gdk, Gtk

from . import motion

LAG = 0.075                                              # seconds in which about two thirds of the way are done
KEEP = ("own-wheel",)                                    # a widget with this style class does something else with the wheel


def step(page: float) -> float:
    """How far one notch goes in a view that is `page` pixels high."""
    return min(max(48.0, 1.45 * page ** (2 / 3)), page * 0.8) if page > 0 else 48.0


def approach(at: float, goal: float, seconds: float) -> float:
    """Where a page is after so many seconds on its way to `goal`."""
    return goal + (at - goal) * math.exp(-seconds / LAG)


def room(adj: Gtk.Adjustment, down: bool) -> bool:
    """Whether there is anything left to see in that direction."""
    return adj.get_value() < adj.get_upper() - adj.get_page_size() - 0.5 if down else adj.get_value() > adj.get_lower() + 0.5


class Ride:
    """One page on its way."""

    def __init__(self, view: Gtk.ScrolledWindow, adj: Gtk.Adjustment, over):
        self.view, self.adj, self.over = view, adj, over
        self.at = self.goal = self.set = adj.get_value()
        self.last = 0
        self.tick = view.add_tick_callback(self.frame)

    def push(self, by: float):
        end = self.adj.get_upper() - self.adj.get_page_size()
        if (self.goal - self.at) * by < 0:               # turned round: do not finish the way in the old direction first
            self.goal = self.at
        self.goal = min(max(self.goal + by, self.adj.get_lower()), max(end, self.adj.get_lower()))

    def frame(self, _w, clock) -> bool:
        now = motion.pace(clock, self.last)
        seconds = min(0.05, now - self.last) if self.last else 1 / 60
        self.last = now
        if abs(self.adj.get_value() - self.set) > 2:     # somebody else moved the page: the scrollbar, the keyboard, the program
            return self.stop()
        self.at = approach(self.at, self.goal, seconds)
        if abs(self.goal - self.at) < 0.4:
            self.at = self.goal
        surface = self.view.get_native().get_surface() if self.view.get_native() else None
        grain = max(1.0, surface.get_scale() if surface else 1.0)        # whole dots of the display keep text sharp, at 125 % as well
        self.adj.set_value(round(self.at * grain) / grain)
        self.set = self.adj.get_value()
        return True if self.at != self.goal else self.stop()

    def stop(self) -> bool:
        self.over(self)
        return False


class Wheel:
    """Watches one window."""

    def __init__(self, window: Gtk.Window, settings):
        self.window, self.settings, self.rides = window, settings, {}
        c = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        c.connect("scroll", self.turned)
        window.add_controller(c)

    def under(self, event) -> Gtk.Widget | None:
        """The widget under the pointer. A menu or a list that drops down has a surface of its own."""
        # The event itself does not say where the pointer is, and asking it for its device crashes the bindings.
        surface = event.get_surface()
        native = Gtk.Native.get_for_surface(surface)
        ok, x, y, _keys = surface.get_device_position(self.window.get_display().get_default_seat().get_pointer())
        if native is None or not ok:
            return None
        dx, dy = native.get_surface_transform()
        return native.pick(x - dx, y - dy, Gtk.PickFlags.DEFAULT)

    def turned(self, controller, _dx, dy) -> bool:
        event = controller.get_current_event()
        if not dy or event is None or controller.get_unit() != Gdk.ScrollUnit.WHEEL or not motion.on(self.settings, "scroll"):
            return False
        if controller.get_current_event_state() & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        w = self.under(event)
        while w is not None:
            if isinstance(w, (Gtk.Range, Gtk.SpinButton)) and not isinstance(w.get_parent(), Gtk.Scrollbar) or any(w.has_css_class(c) for c in KEEP):
                return False
            if isinstance(w, Gtk.ScrolledWindow):
                if type(w.get_child()).__name__ == "Terminal":       # a terminal counts in lines, and programs in it want the wheel
                    return False
                if w.get_policy()[1] != Gtk.PolicyType.NEVER and room(w.get_vadjustment(), dy > 0):
                    self.go(w, dy * step(w.get_vadjustment().get_page_size()))
                    return True
                if w in self.rides:                      # arriving at the end: the page around it does not take over in the same turn
                    return True
            w = w.get_parent()
        return False

    def go(self, view: Gtk.ScrolledWindow, by: float):
        ride = self.rides.get(view)
        if ride is None:
            ride = self.rides[view] = Ride(view, view.get_vadjustment(), lambda r: self.rides.pop(r.view, None))
        ride.push(by)


def smooth(app: Gtk.Application, settings) -> None:
    """Every window the application opens from now on scrolls smoothly."""
    app.connect("window-added", lambda _a, w: setattr(w, "nx_wheel", getattr(w, "nx_wheel", None) or Wheel(w, settings)))
