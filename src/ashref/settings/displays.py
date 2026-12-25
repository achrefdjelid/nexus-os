"""Settings > Displays: how the screens stand, what each one shows, brightness and night light."""
from __future__ import annotations

import json
import math
import subprocess

from ..core import brightness, layout, sizes, system, theme
from ..core.ui import Adw, GLib, Gtk, box, button, label, run_async
from .widgets import Page, Rows, choice_row, note

TRANSFORMS = [("normal", "Normal"), ("90", "Rotated 90°"), ("180", "Upside down"), ("270", "Rotated 270°")]
SIDES = [("left", "Left of"), ("right", "Right of"), ("above", "Above"), ("below", "Below")]


def ask_shell(action: str) -> None:
    subprocess.Popen(["busctl", "--user", "call", "org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell", "Do", "s", action], stdout=subprocess.DEVNULL)


class Arrangement(Gtk.DrawingArea):
    """The displays drawn to scale. Drag one to where it stands on the desk; it snaps to its neighbour's edge."""

    def __init__(self, page):
        super().__init__(content_height=230, hexpand=True, focusable=True, css_classes=["arrangement"])
        self.page, self.rects, self.names, self.chosen, self.grab = page, {}, {}, None, None
        self.set_draw_func(self.draw)
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Arrangement of the displays"])
        d = Gtk.GestureDrag()
        d.connect("drag-begin", self.begin)
        d.connect("drag-update", self.update)
        d.connect("drag-end", self.end)
        self.add_controller(d)

    def show(self, rects: dict, names: dict):
        self.rects, self.names = rects, names
        if self.chosen not in rects:
            self.chosen = next(iter(rects), None)
        self.queue_draw()

    def frame(self, w: int, h: int) -> tuple[float, float, float]:
        """Scale and offset that show every display with room around them to drag into."""
        r = self.rects.values() if self.grab is None else self.grab["rects"].values()
        x0, y0 = min(a[0] for a in r), min(a[1] for a in r)
        x1, y1 = max(a[0] + a[2] for a in r), max(a[1] + a[3] for a in r)
        k = min(w * 0.62 / max(1, x1 - x0), h * 0.62 / max(1, y1 - y0))
        return k, w / 2 - k * (x0 + x1) / 2, h / 2 - k * (y0 + y1) / 2

    def draw(self, _area, cr, w, h):
        if not self.rects:
            return
        s = self.page.settings
        t = theme.of(s)
        rgb = lambda c: tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))  # noqa: E731
        k, ox, oy = self.frame(w, h)
        main = self.page.main_name()
        for n, name in sorted(((sorted(self.names).index(m) + 1, m) for m in self.rects), key=lambda i: i[1] == self.chosen):
            x, y, rw, rh = self.rects[name]
            x, y, rw, rh = ox + x * k + 2, oy + y * k + 2, rw * k - 4, rh * k - 4
            big, small = min(16, rw / 4), min(6, rw / 6)          # the same shape as everything else here
            cr.new_sub_path()
            for cx, cy, r, a in ((x + big, y + big, big, math.pi), (x + rw - small, y + small, small, 1.5 * math.pi), (x + rw - big, y + rh - big, big, 0), (x + small, y + rh - small, small, 0.5 * math.pi)):
                cr.arc(cx, cy, r, a, a + math.pi / 2)
            cr.close_path()
            on = name == self.chosen
            cr.set_source_rgb(*rgb(t["accent"] if on else t["raised"]))
            cr.fill_preserve()
            cr.set_source_rgba(*rgb(t["accent-text"] if on else t["dim"]), 0.9)
            cr.set_line_width(1.6)
            cr.stroke()
            cr.set_source_rgb(*rgb(t["accent-ink"] if on else t["fg"]))
            cr.select_font_face("Quicksand")
            for text, size, dy in ((str(n), 26, -2), (name, 11, 17), ("Main" if name == main else "", 10, 32)):
                cr.set_font_size(size)
                e = cr.text_extents(text)
                cr.move_to(x + rw / 2 - e.width / 2 - e.x_bearing, y + rh / 2 + dy)
                cr.show_text(text)

    def begin(self, _g, x, y):
        if not self.rects:
            return
        k, ox, oy = self.frame(self.get_width(), self.get_height())
        px, py = (x - ox) / k, (y - oy) / k
        for name, (rx, ry, rw, rh) in self.rects.items():
            if rx <= px < rx + rw and ry <= py < ry + rh:
                self.chosen = name
                self.grab = {"rects": dict(self.rects), "k": k, "name": name}
        self.queue_draw()

    def update(self, _g, dx, dy):
        if self.grab:
            x, y, w, h = self.grab["rects"][self.grab["name"]]
            self.rects = self.rects | {self.grab["name"]: (round(x + dx / self.grab["k"]), round(y + dy / self.grab["k"]), w, h)}
            self.queue_draw()

    def end(self, _g, dx, dy):
        g, self.grab = self.grab, None
        if g and (abs(dx) > 3 or abs(dy) > 3) and len(self.rects) > 1:
            name = g["name"]
            others = {n: r for n, r in self.rects.items() if n != name}
            # The display that was dragged is placed against the others, which stay where they are.
            self.page.place(layout.arrange(others | {name: layout.snap(self.rects[name], list(others.values()))}, next(iter(others))))
        elif g:
            self.rects = g["rects"]
            self.queue_draw()


class Display(Page):
    def build(self):
        self.pending: dict[str, dict] = {}
        self.outs: list[dict] = []
        self.desk = ""
        self.rects: dict[str, layout.Rect] = {}
        self.apply_button = button(label="Apply", click=self.apply, css=("suggested-action",))
        self.apply_button.set_sensitive(False)
        self.apply_button.set_valign(Gtk.Align.CENTER)
        show = button(label="Show numbers", click=lambda: ask_shell("identify"), css=("flat",))
        show.set_valign(Gtk.Align.CENTER)
        self.where = self.group("Arrangement", "Drag the displays to where they stand on your desk, then press Apply.", suffix=box(show, self.apply_button, spacing=8))
        self.canvas = Arrangement(self)
        self.where.add(self.canvas)
        self.single = self.group("Display")
        self.rows = Rows(self.single)
        g = self.group("Size of everything", "Windows, words and icons, in all programs. Super and + or − does the same from anywhere.")
        row = Adw.ActionRow(title="Larger or smaller", subtitle="On the display this window is on")
        self.size_now = label("", ("tnum",), width_chars=6, xalign=0.5)
        for w in (button("zoom-out-symbolic", tip="Smaller", css=("circular",), click=lambda: self.size("size-down")), self.size_now, button("zoom-in-symbolic", tip="Larger", css=("circular",), click=lambda: self.size("size-up")),
                  button(label="Automatic", tip="The size that suits this display", css=("flat",), click=lambda: self.size("size-auto"))):
            w.set_valign(Gtk.Align.CENTER)
            row.add_suffix(w)
        g.add(row)
        g = self.group("Smoothness")
        self.switch(g, "display.fastest", "Fastest refresh rate", "Each display runs at the highest rate it offers for its resolution: 75, 120, 144, 165, 200 or 240 Hz. A rate you choose above stays as you set it.")
        self.light = Rows(self.group("Brightness"))
        g = self.group("Colour")
        self.switch(g, "display.night_light", "Night light", "Warmer colours between sunset and sunrise. Needs a graphics driver with colour (gamma) control; "
                    "virtual machines usually don't have it.")
        self.slider(g, "Colour temperature", 2500, 6000, 100, self.settings.get("display.night_temperature"),
                    lambda v: self.settings.set("display.night_temperature", int(v)), marks={2500: "Warm", 6000: "Cool"})
        self.asked = False

    def size(self, action: str):
        ask_shell(action)
        GLib.timeout_add(900, lambda: self.shown() and False)

    # -- the present state
    def main_name(self) -> str:
        names = [o["name"] for o in self.outs if o.get("enabled")]
        for chosen in (self.settings.get("display.primary"), self.desk):
            if chosen in names:
                return chosen
        return names[0] if names else ""

    def value(self, o: dict, key: str):
        """What a display will have after Apply."""
        p = self.pending.get(o["name"], {})
        if key == "enabled":
            return p.get("enabled", bool(o.get("enabled")))
        if key == "mode":
            if "mode" in p:
                size, _, rate = p["mode"].partition("@")
                return (*map(int, size.split("x")), int(rate))
            return next(((m["width"], m["height"], round(m["refresh"] * 1000)) for m in o.get("modes", []) if m.get("current")), None)
        if key == "scale":
            return p.get("scale", float(o.get("scale") or 1.0))
        return p.get("transform", o.get("transform") or "normal")

    def measure(self, keep: dict | None = None) -> dict[str, layout.Rect]:
        """The rectangles of the displays in use, brought together after a change of size."""
        found = {}
        for o in self.outs:
            mode = self.value(o, "mode")
            if self.value(o, "enabled") and not mode and o.get("modes"):
                m = next((m for m in o["modes"] if m.get("preferred")), o["modes"][0])
                mode = (m["width"], m["height"], 0)
            if self.value(o, "enabled") and mode:
                at = (keep or {}).get(o["name"]) or (o.get("position", {}).get("x", 0), o.get("position", {}).get("y", 0))
                found[o["name"]] = (at[0], at[1], *layout.logical_size(mode[0], mode[1], self.value(o, "scale"), self.value(o, "transform")))
        return layout.arrange(found, self.main_name())

    def shown(self):
        self.pending = {}
        self.apply_button.set_sensitive(False)
        try:            # nobody chose a main display yet: it is the one the desktop took
            self.desk = json.loads(system.call("org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell", "State", session=True, timeout=1500)).get("main") or ""
        except (system.SystemProblem, ValueError):
            pass
        try:
            self.outs = system.outputs()
        except (system.SystemProblem, OSError, ValueError, subprocess.SubprocessError) as e:
            self.where.set_visible(False)
            return self.rows.set([Adw.ActionRow(title="The display list isn't available", subtitle=str(e))])
        self.rects = self.measure()
        self.refresh()
        self.load_light()
        if not self.asked:                                    # monitors take seconds to answer, so ask once
            self.asked = True
            run_async(brightness.find_monitors, lambda _r: self.load_light())

    def refresh(self):
        several = len(self.outs) > 1
        here = next((o for o in self.outs if o["name"] == self.main_name()), None)
        self.size_now.set_label(f"{round(float(here.get('scale') or 1) * 100)} %" if here else "")
        self.where.set_visible(several)
        self.canvas.show(self.rects, {o["name"]: o for o in self.outs})
        self.single.set_title("Displays" if several else "Display")
        if several:
            self.single.set_header_suffix(None)
        elif self.apply_button.get_parent() is not None and self.apply_button.get_ancestor(Adw.PreferencesGroup) is self.where:
            self.apply_button.get_parent().remove(self.apply_button)   # with one display the arrangement and its header are hidden
            self.single.set_header_suffix(self.apply_button)
        self.rows.set([self.row(n + 1, o, several) for n, o in enumerate(sorted(self.outs, key=lambda o: o["name"]))] or [Adw.ActionRow(title="No displays were found")])

    def row(self, number: int, o: dict, several: bool) -> Adw.ExpanderRow:
        name = o["name"]
        size = o.get("physical_size") or {}
        inches = f" · {math.hypot(size['width'], size['height']) / 25.4:.0f}″" if size.get("width") else ""
        title = f"{o.get('make') or ''} {o.get('model') or ''}".strip() or name
        exp = Adw.ExpanderRow(title=GLib.markup_escape_text(title), subtitle=f"{name}{inches}", expanded=True)
        exp.add_prefix(label(str(number), ("number",), xalign=0.5, valign=Gtk.Align.CENTER) if several else Gtk.Image(icon_name="video-display-symbolic"))
        on = self.value(o, "enabled")
        if several:
            if on:
                main = Adw.SwitchRow(title="Main display", subtitle="Carries the desktop's icons, widgets and notifications", active=name == self.main_name())
                main.set_sensitive(name != self.main_name())
                main.connect("notify::active", lambda r, _p: r.get_active() and (self.settings.set("display.primary", name), GLib.idle_add(lambda: self.refresh() and False)))
                exp.add_row(main)
                if name != self.main_name() and self.main_name() in self.rects and name in self.rects:
                    side = self.side_of(name)
                    place = choice_row("Stands", [f"{t} {self.main_name()}" for _k, t in SIDES])
                    place.set_selected([k for k, _t in SIDES].index(side))
                    place.connect("notify::selected", lambda r, _p: self.place(layout.beside(self.rects, name, self.main_name(), SIDES[r.get_selected()][0])))
                    exp.add_row(place)
            use = Adw.SwitchRow(title="Use this display", active=on)
            use.connect("notify::active", lambda r, _p: self.change(name, enabled=r.get_active()))
            others = [x for x in self.outs if x is not o and self.value(x, "enabled")]
            use.set_sensitive(not on or bool(others))          # one display always stays on
            exp.add_row(use)
        modes = sorted({(m["width"], m["height"], round(m["refresh"] * 1000)) for m in o.get("modes", [])}, key=lambda m: (-m[0] * m[1], -m[2]))
        now = self.value(o, "mode")
        if modes and on:
            dims = list(dict.fromkeys((w, h) for w, h, _r in modes))
            best = next(((m["width"], m["height"]) for m in o["modes"] if m.get("preferred")), None)
            row = choice_row("Resolution", [f"{w} × {h}" + ("  (recommended)" if (w, h) == best else "") for w, h in dims], "Text is sharpest at the recommended size")
            if now and now[:2] in dims:
                row.set_selected(dims.index(now[:2]))
            row.connect("notify::selected", lambda r, _p: self.pick_size(name, dims[r.get_selected()], modes))
            exp.add_row(row)
            rates = [r for w, h, r in modes if now and (w, h) == now[:2]]
            if any(rates):
                row = choice_row("Refresh rate", [f"{r / 1000:.2f}".rstrip("0").rstrip(".") + " Hz" for r in rates], "Higher is smoother")
                if now[2] in rates:
                    row.set_selected(rates.index(now[2]))
                row.set_sensitive(len(rates) > 1)
                row.connect("notify::selected", lambda r, _p: self.change(name, mode="{}x{}@{}".format(*now[:2], rates[r.get_selected()])))
                exp.add_row(row)
        if on:
            scale = self.value(o, "scale")
            size, mm = now[:2] if now else (0, 0), o.get("physical_size") or {}
            offers = sizes.offers(name, *size, (mm.get("width", 0), mm.get("height", 0)) if isinstance(mm, dict) else tuple(mm), scale)
            scales = [s for s, _best in offers]
            row = choice_row("Scale", [f"{round(s * 100)} %" + ("  (recommended)" if best else "") for s, best in offers], "Makes everything larger. The recommended one suits the size of this display")
            row.set_selected(scales.index(scale))
            row.connect("notify::selected", lambda r, _p: self.change(name, scale=scales[r.get_selected()]))
            exp.add_row(row)
            keys = [k for k, _t in TRANSFORMS]
            row = choice_row("Orientation", [t for _k, t in TRANSFORMS])
            row.set_selected(keys.index(self.value(o, "transform")) if self.value(o, "transform") in keys else 0)
            row.connect("notify::selected", lambda r, _p: self.change(name, transform=keys[r.get_selected()]))
            exp.add_row(row)
        return exp

    def side_of(self, name: str) -> str:
        """Where a display stands, seen from the main one."""
        a, b = self.rects[name], self.rects[self.main_name()]
        if a[0] + a[2] <= b[0]:
            return "left"
        if a[0] >= b[0] + b[2]:
            return "right"
        return "above" if a[1] < b[1] else "below"

    # -- changes, which wait for Apply
    def pick_size(self, name: str, size: tuple[int, int], modes: list):
        """A new resolution takes the fastest rate it offers."""
        self.change(name, mode="{}x{}@{}".format(*size, max(r for w, h, r in modes if (w, h) == size)))

    def change(self, name: str, **values):
        self.pending.setdefault(name, {}).update(values)
        self.rects = self.measure({n: r[:2] for n, r in self.rects.items()})
        self.apply_button.set_sensitive(True)
        GLib.idle_add(lambda: self.refresh() and False)

    def place(self, rects: dict[str, layout.Rect]):
        self.rects = rects
        self.apply_button.set_sensitive(True)
        GLib.idle_add(lambda: self.refresh() and False)

    def apply(self):
        before = dict(self.settings.get("display.outputs"))
        after = {k: dict(v) for k, v in before.items()}
        for name, values in self.pending.items():
            after.setdefault(name, {}).update(values)
        if len(self.rects) > 1:
            for name, (x, y, _w, _h) in self.rects.items():
                after.setdefault(name, {})["position"] = f"{x},{y}"
        self.settings.set("display.outputs", after)
        self.pending = {}
        self.apply_button.set_sensitive(False)
        left = [15]
        d = Adw.AlertDialog(heading="Keep these display settings?", close_response="revert", default_response="keep")
        d.add_response("revert", "Revert")
        d.add_response("keep", "Keep")
        d.set_response_appearance("keep", Adw.ResponseAppearance.SUGGESTED)

        def tick():
            left[0] -= 1
            if left[0] <= 0:
                d.close()
                return False
            d.set_body(f"Reverting to the previous settings in {left[0]} seconds.")
            return True
        d.set_body("Reverting to the previous settings in 15 seconds.")
        timer = GLib.timeout_add_seconds(1, tick)

        def answered(_d, response):
            if left[0] > 0:
                GLib.source_remove(timer)
            left[0] = 0
            if response != "keep":
                self.settings.set("display.outputs", before)
            GLib.timeout_add(900, lambda: self.shown() and False)
        d.connect("response", answered)
        d.present(self.app.get_active_window())

    # -- brightness
    def load_light(self):
        names = [(o["name"], f"{o.get('make') or ''} {o.get('model') or ''}".strip() or o["name"]) for o in self.outs if o.get("enabled")]
        rows = []
        for e in brightness.displays(names, self.settings.get("display.dim")):
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 20 if e["kind"] == "dim" else 1, 100, 1)
            scale.set_value(e["level"])
            scale.set_size_request(260, -1)
            scale.set_valign(Gtk.Align.CENTER)
            scale.connect("value-changed", self.moved, e)
            text = {"backlight": "The built-in panel", "ddc": "The monitor's own brightness, set over its cable",
                    "dim": "This display offers no brightness control to the computer, so the picture is darkened instead. Many monitors have a “DDC/CI” switch in their own menu that changes this."}[e["kind"]]
            row = Adw.ActionRow(title=GLib.markup_escape_text(e["name"]), subtitle=text, subtitle_lines=0)
            row.add_suffix(scale)
            rows.append(row)
        self.light.set(rows or [Adw.ActionRow(title="No display is in use")])

    def moved(self, scale, e: dict):
        """Moves are gathered: a monitor needs a moment for each command."""
        e["want"] = int(scale.get_value())
        if e.get("busy"):
            return
        e["busy"] = True

        def send():
            if e["kind"] == "dim":
                self.settings.set("display.dim", {**self.settings.get("display.dim"), e["id"]: e["want"]})
                e["busy"] = False
            else:
                want = e["want"]
                run_async(lambda: brightness.set_level(e, want), lambda _r: again(want), lambda err: (e.update(busy=False), self.app.toast(f"The display didn't take it: {err}")))
            return False

        def again(sent):
            e["busy"] = False
            if e["want"] != sent:
                self.moved(scale, e)
        GLib.timeout_add(120, send)


PAGES = {"display": Display}
__all__ = ["PAGES", "note"]
