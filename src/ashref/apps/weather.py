"""Weather: now, the next hours and the week for the towns you choose (ashref.core.weather asks Open-Meteo)."""
from __future__ import annotations

import sys

from ..core import motion, weather
from ..core.sky import Sky
from ..core.ui import Adw, AshrefApp, Gdk, GLib, Gtk, Pango, box, button, clear, label, run_async

MOST = 8                    # towns in the list


class Weather(AshrefApp):
    name = "Weather"
    size = (900, 700)

    def build(self):
        self.asked, self.found = 0, None
        self.head = Adw.HeaderBar(show_title=False, css_classes=["flat"])
        self.head.pack_start(button("system-search-symbolic", tip="Find a town (Ctrl+F)", click=self.search))
        self.towns = Gtk.MenuButton(icon_name="mark-location-symbolic", tooltip_text="Your towns", popover=Gtk.Popover())
        self.head.pack_start(self.towns)
        self.again = button("view-refresh-symbolic", tip="Ask again (F5)", click=lambda: self.load(True))
        self.head.pack_end(self.again)
        self.unit = box(css=("linked",))
        first = None
        for key, text in (("celsius", "°C"), ("fahrenheit", "°F")):
            t = Gtk.ToggleButton(label=text, group=first, active=self.settings.get("weather.unit") == key)
            first = first or t
            t.connect("toggled", lambda b, k=key: b.get_active() and self.turn(k))
            self.unit.append(t)
        self.head.pack_end(self.unit)
        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vexpand=True)
        none = Adw.StatusPage(icon_name="org.ashrefos.Weather", title="Where are you?", description="Choose your town, or let this computer find it. What you type in the search and the position of the town you choose are sent to the weather service, Open-Meteo. “Use my location” asks geojs.io which town your internet address belongs to, and only when you press it.")
        self.locate = button(label="Use my location", click=lambda: self.find_me(self.locate), css=("pill",))
        none.set_child(box(button(label="Choose a town", click=self.search, css=("pill", "suggested-action")), self.locate, spacing=12))
        none.get_child().set_halign(Gtk.Align.CENTER)
        self.pages.add_named(none, "none")
        self.trouble = Adw.StatusPage(icon_name="network-offline-symbolic", title="No weather", child=button(label="Try again", click=lambda: self.load(True), css=("pill",)))
        self.trouble.get_child().set_halign(Gtk.Align.CENTER)
        self.pages.add_named(self.trouble, "trouble")
        self.pages.add_named(Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, width_request=42, height_request=42), "wait")
        self.pages.add_named(self.sheet(), "sheet")
        w = self.window(self.pages, self.head)
        w.connect("notify::is-active", lambda *_: self.breathe())
        self.action("find", self.search, "<Control>f")
        self.action("again", lambda: self.load(True), "F5", "<Control>r")
        GLib.timeout_add_seconds(300, lambda: self.load() or True)
        self.load()
        return w

    def sheet(self) -> Gtk.Widget:
        self.sky = Sky(radius=22, moves=motion.on(self.settings, "windows"))
        self.where, self.big, self.what, self.span = label("", "title-3"), label("", css=("wx-now",)), label("", "title-4"), label("", "tnum")
        words = box(self.where, self.big, self.what, self.span, vertical=True, spacing=2, css=("wx-hero",), valign=Gtk.Align.END, margin_start=26, margin_bottom=20, margin_top=20)
        hero = Gtk.Overlay(child=self.sky, height_request=250)
        hero.add_overlay(words)
        self.hours = box(spacing=4, margin_start=10, margin_end=10, margin_top=12, margin_bottom=12)
        strip = Gtk.ScrolledWindow(child=self.hours, vscrollbar_policy=Gtk.PolicyType.NEVER, css_classes=["card"])
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        self.week = Adw.PreferencesGroup(title="This week")
        self.week_rows = []
        self.facts = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=2, max_children_per_line=4, column_spacing=10, row_spacing=10)
        self.source = Gtk.Label(use_markup=True, css_classes=["dim", "small"], xalign=0.5, label="Weather data by <a href=\"https://open-meteo.com/\">Open-Meteo.com</a>, CC BY 4.0")
        col = box(hero, strip, self.facts, self.week, self.source, vertical=True, spacing=16, margin_top=4, margin_bottom=26, margin_start=20, margin_end=20)
        scroll = Gtk.ScrolledWindow(child=Adw.Clamp(child=col, maximum_size=920), hscrollbar_policy=Gtk.PolicyType.NEVER)

        def roll(c, _x, y):
            step = 60 if c.get_unit() == Gdk.ScrollUnit.WHEEL else 2.5           # a wheel counts in notches, a touchpad in pixels
            scroll.get_vadjustment().set_value(scroll.get_vadjustment().get_value() + y * step)
            return True
        wheel.connect("scroll", roll)
        strip.add_controller(wheel)
        return scroll

    def breathe(self):
        """The sky moves only while somebody looks at it."""
        w = self.get_active_window()
        self.sky.play(bool(w and w.is_active()) and motion.on(self.settings, "windows"))

    # -- which town
    def turn(self, unit: str):
        self.settings.set("weather.unit", unit)
        self.load()

    def load(self, new: bool = False):
        place, unit = self.settings.get("weather.place"), self.settings.get("weather.unit")
        self.unit.set_visible(bool(place))
        self.again.set_visible(bool(place))
        self.fill_towns()
        if not place:
            self.pages.set_visible_child_name("none")
            return
        self.asked += 1
        mine = self.asked
        if not self.found or self.found["place"] != place:
            self.pages.set_visible_child_name("wait")

        def failed(e):
            if mine == self.asked:
                if self.found and self.found["place"] == place and self.found["unit"] == unit and weather.says_something(self.found):
                    self.pages.set_visible_child_name("sheet")
                    if new:                                  # somebody asked; the clock needs no answer
                        self.toast(str(e))
                    return
                self.found = None
                self.trouble.set_description(str(e))
                self.pages.set_visible_child_name("trouble")
        run_async(lambda: (weather.ask if new else weather.get)(place, unit), lambda f: mine == self.asked and self.show(f), failed)

    def choose(self, place: dict):
        self.settings.set("weather.places", ([place] + [p for p in self.settings.get("weather.places") if p != place])[:MOST])
        self.settings.set("weather.place", place)
        self.load()

    def find_me(self, key: Gtk.Button, then=None):
        """The town of this internet address. It is only asked for here, by a press."""
        key.set_sensitive(False)

        def found(place):
            key.set_sensitive(True)
            if then:
                then()
            self.choose(place)
            self.toast(f"{place['name']}. If that is not quite right, search for your town.")

        def failed(e):
            key.set_sensitive(True)
            self.toast(str(e))
        run_async(weather.here, found, failed)

    def forget(self, place: dict):
        left = [p for p in self.settings.get("weather.places") if p != place]
        self.settings.set("weather.places", left)
        if self.settings.get("weather.place") == place:
            self.settings.set("weather.place", left[0] if left else {})
            self.found = None
        self.towns.popdown()
        self.load()

    def fill_towns(self):
        some = self.settings.get("weather.places")
        self.towns.set_visible(bool(some))
        rows = Gtk.ListBox(css_classes=["navigation-sidebar"], selection_mode=Gtk.SelectionMode.NONE, width_request=270)
        for p in some:
            here = p == self.settings.get("weather.place")
            go = Gtk.Button(child=box(Gtk.Image(icon_name="object-select-symbolic", opacity=1 if here else 0), box(label(p["name"], "heading"), label(p["region"], ("dim", "small"), ellipsize=Pango.EllipsizeMode.END), vertical=True), spacing=10),
                            css_classes=["flat"], hexpand=True)
            go.connect("clicked", lambda _b, p=p: (self.towns.popdown(), self.choose(p)))
            rows.append(Gtk.ListBoxRow(child=box(go, button("user-trash-symbolic", tip="Take off the list", css=("flat",), click=lambda p=p: self.forget(p)), spacing=4), activatable=False))
        self.towns.get_popover().set_child(rows)

    def search(self):
        entry, found, note = Gtk.SearchEntry(placeholder_text="Name of a town", hexpand=True, search_delay=350), Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, visible=False), label("", "dim", xalign=0.5, wrap=True)
        d, turn = Adw.Dialog(title="Find a town", content_width=440, content_height=460), [0]
        me = Gtk.Button(child=box(Gtk.Image(icon_name="find-location-symbolic"), label("Use my location"), spacing=8, halign=Gtk.Align.CENTER), tooltip_text="Asks geojs.io which town your internet address belongs to")
        me.connect("clicked", lambda *_: self.find_me(me, d.close))
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box(entry, me, note, found, vertical=True, spacing=14, margin_top=8, margin_bottom=20, margin_start=18, margin_end=18), hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        d.set_child(view)

        def show(places):
            clear(found)
            found.set_visible(bool(places))
            note.set_label("" if places else "No town of that name. Try it in English, or another spelling.")
            for p in places:
                r = Adw.ActionRow(title=GLib.markup_escape_text(p["name"]), subtitle=GLib.markup_escape_text(p["region"]), activatable=True)
                r.add_prefix(Gtk.Image(icon_name="mark-location-symbolic"))
                r.connect("activated", lambda _r, p=p: (d.close(), self.choose(p)))
                found.append(r)

        def look(*_):
            turn[0] += 1
            mine, text = turn[0], entry.get_text().strip()
            if len(text) < 2:
                clear(found)
                found.set_visible(False)
                note.set_label("")
                return
            run_async(lambda: weather.places(text), lambda p: mine == turn[0] and show(p), lambda e: mine == turn[0] and (found.set_visible(False), note.set_label(str(e))))
        entry.connect("search-changed", look)
        entry.connect("activate", lambda *_: (r := found.get_row_at_index(0)) and r.activate())
        d.present(self.get_active_window())
        entry.grab_focus()

    # -- what is shown
    def show(self, f: dict):
        self.found, now, today, deg = f, f["now"], f["days"][0], weather.degrees
        self.pages.set_visible_child_name("sheet")
        self.sky.show(weather.scene(now["code"]), now["day"])
        self.where.set_label(f["place"]["name"])
        self.big.set_label(deg(now["temp"]))
        self.what.set_label(weather.words(now["code"]))
        self.span.set_label(f"High {deg(today['high'])}   Low {deg(today['low'])}   Feels like {deg(now['feels'])}")
        clear(self.hours)
        for i, h in enumerate(f["hours"]):
            self.hours.append(box(label("Now" if not i else h["time"], ("small", "dim", "tnum"), xalign=0.5), Gtk.Image(icon_name=weather.icon(h["code"], h["day"]), pixel_size=24),
                                  label(deg(h["temp"]), ("heading", "tnum"), xalign=0.5), label(f"{h['rain']}%" if h["rain"] >= 10 else " ", ("tiny", "accent"), xalign=0.5), vertical=True, spacing=6, width_request=56))
        clear(self.facts)
        speed = "mph" if f["unit"] == "fahrenheit" else "km/h"
        for icon, title, value, more in (("weather-windy-symbolic", "Wind", f"{now['wind']} {speed}", f"from {weather.compass(now['from'])}"), ("weather-showers-symbolic", "Humidity", f"{now['humidity']}%", "of the air"),
                                         ("weather-clear-symbolic", "UV index", str(today["uv"]), ("Low", "Moderate", "High", "Very high")[(today["uv"] > 2) + (today["uv"] > 5) + (today["uv"] > 7)]),
                                         ("daytime-sunset-symbolic", "Sun", today["sunrise"], f"sets at {today['sunset']}")):
            self.facts.append(Gtk.FlowBoxChild(focusable=False, child=box(box(Gtk.Image(icon_name=icon, css_classes=["accent"]), label(title, ("small", "dim")), spacing=8), label(value, ("title-3", "tnum")), label(more, ("small", "dim")),
                                                         vertical=True, spacing=4, css=("card", "wx-fact"))))
        for r in self.week_rows:
            self.week.remove(r)
        self.week_rows = []
        low, high, here = min(d["low"] for d in f["days"]), max(d["high"] for d in f["days"]), weather.its_day(f)
        for d in f["days"]:
            r = Adw.ActionRow(title=weather.day_name(d["date"], here), subtitle=weather.words(d["code"]) + (f", {d['rain']}% chance of rain" if d["rain"] >= 10 else ""))
            r.add_prefix(Gtk.Image(icon_name=weather.icon(d["code"]), pixel_size=22))
            r.add_suffix(box(label(deg(d["low"]), ("dim", "tnum"), xalign=1, width_chars=4), Span(d["low"], d["high"], low, high), label(deg(d["high"]), ("heading", "tnum"), xalign=0, width_chars=4), spacing=10, valign=Gtk.Align.CENTER))
            self.week.add(r)
            self.week_rows.append(r)


class Span(Gtk.Widget):
    """From the lowest to the highest of a day, on the scale of the week."""
    def __init__(self, low, high, least, most):
        super().__init__(width_request=130, height_request=6, valign=Gtk.Align.CENTER, css_classes=["wx-span"], layout_manager=None, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        wide = max(most - least, 1)
        self.at = (low - least) / wide, (high - least) / wide
        self.bar = box(css=("wx-warm",))
        self.bar.set_parent(self)
        self.connect("destroy", lambda *_: self.bar.unparent())

    def do_size_allocate(self, w, h, _base):
        long = max(h, round((self.at[1] - self.at[0]) * w))
        area = Gdk.Rectangle()
        area.x, area.y, area.width, area.height = min(round(self.at[0] * w), w - long), 0, long, h
        self.bar.size_allocate(area, -1)

    def do_measure(self, way, _for):
        self.bar.measure(way, -1)
        return (0, 0, -1, -1)


if __name__ == "__main__":
    sys.exit(Weather().run(sys.argv))
