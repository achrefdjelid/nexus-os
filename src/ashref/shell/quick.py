"""The Control Center: connections, sound, brightness of every display, and switches."""
from __future__ import annotations

import time

from ..core import account, focus, forms, motion, radios, system, ui
from ..core.ui import Gdk, GLib, Graphene, Gtk, Pango, box, button, label
from .layer import Overlay
from .near import Devices, Networks

UPRIGHT = ("wells", "capsules", "lenses", "drops")         # templates whose sliders stand: thick columns that fill from below


class Slider(Gtk.Box):
    """Icon button plus slider. Moves are applied at most every 40 ms, so dragging stays smooth."""
    def __init__(self, icon: str, tip: str, apply, click=None, top=100, low=0, upright=False):
        super().__init__(spacing=8)
        self.apply, self.wanted, self.timer, self.busy = apply, None, 0, False
        self.icon = button(icon, tip=tip, click=click or (lambda: None), css=("flat", "circular", f"of-{tip.split()[0].lower()}"))
        self.scale = Gtk.Scale(adjustment=Gtk.Adjustment(lower=low, upper=top, step_increment=5, page_increment=10), hexpand=True, draw_value=False)
        self.scale.update_property([Gtk.AccessibleProperty.LABEL], [tip])
        self.value = label(css=("small", "tnum"), width_chars=5, xalign=1)
        self.scale.connect("value-changed", self.moved)
        if upright:
            C, E = Gtk.Align.CENTER, Gtk.Align.END
            self.add_css_class("upright")
            self.set_hexpand(True)
            self.scale.set_orientation(Gtk.Orientation.VERTICAL)
            self.scale.set_inverted(True)
            self.scale.set_vexpand(True)
            self.scale.set_overflow(Gtk.Overflow.HIDDEN)
            self.scale.set_size_request(60, 158)
            self.value.set_width_chars(0)
            self.value.set_xalign(0.5)
            for w, at in ((self.value, Gtk.Align.START), (self.icon, E)):
                w.set_halign(C)
                w.set_valign(at)
            self.value.set_can_target(False)
            over = Gtk.Overlay(child=self.scale, halign=C, hexpand=True)
            over.add_overlay(self.value)
            over.add_overlay(self.icon)
            self.append(over)
            return
        for w in (self.icon, self.scale, self.value):
            self.append(w)

    def show_value(self, v: int):
        if not self.timer:
            self.busy = True
            self.scale.set_value(v)
            self.value.set_label(f"{v}%")
            self.busy = False

    def moved(self, scale):
        v = round(scale.get_value())
        self.value.set_label(f"{v}%")
        if not self.busy:
            self.wanted = v
            if not self.timer:
                self.timer = GLib.timeout_add(40, self.flush)

    def flush(self):
        v, self.wanted = self.wanted, None
        if v is None:
            self.timer = 0
            return False
        ui.run_async(lambda: self.apply(v))
        return True


class Tile(Gtk.Button):
    def __init__(self, icon: str, title: str, click, more=None, form: str = "tiles", inside=None):
        """`form`: how the template builds it. A knob is a picture of a switch: the whole tile is the button. `inside` gives it an arrow to what lies behind it."""
        super().__init__(css_classes=["nx-tile", f"tile-{form}", "of-" + title.lower().replace(" ", "-")])
        self.image, self.title = Gtk.Image(icon_name=icon), label(title, "tt", ellipsize=Pango.EllipsizeMode.END)
        self.sub = label(css=("small", "ts"), ellipsize=Pango.EllipsizeMode.END, max_width_chars=14)
        C, S, E = Gtk.Align.CENTER, Gtk.Align.START, Gtk.Align.END
        words = box(vertical=True, valign=C, hexpand=True)
        if form not in ("devices", "slabs"):          # these two put them in different places
            words.append(self.title)
            words.append(self.sub)
        self.image.set_halign(C)
        self.image.set_hexpand(True)
        sign = box(self.image, css=("tile-sign",), halign=C, valign=C)
        sign.set_hexpand(False)                       # or the picture in it would push the words away
        knob = box(box(css=("knob-dot",), halign=S, valign=S), css=("knob",), halign=E, valign=C)
        knob.set_visible(title not in ("Screenshot", "Assistant", "Clipboard", "Quick Share", "Record") and not (inside and form == "switches"))      # nothing to switch there; or no room beside the arrow
        if form == "devices":                         # a card for a device: what it does in bold, what it is under it, a small switch
            self.sub.remove_css_class("small")
            self.sub.set_max_width_chars(16)
            self.set_child(box(box(sign, box(hexpand=True), knob), box(self.sub, self.title, vertical=True), vertical=True, spacing=6))
        elif form == "slabs":                         # one slab for each, with a pill at its end that says how it is
            self.title.set_hexpand(True)
            self.sub.set_max_width_chars(18)
            self.set_child(box(sign, self.title, box(self.sub, css=("slab-pill",), valign=C), spacing=12))
        elif form == "dial":                          # a pill switch with its picture in a round well
            self.set_child(box(words, sign, spacing=8))
        elif form in ("bubbles", "pad", "lens"):     # the picture above, its name below
            for w in (self.title, self.sub):
                w.set_xalign(0.5)
                w.set_max_width_chars(14 if form in ("pad", "lens") else 9)
            self.sub.set_visible(False)
            self.set_child(box(sign, words, vertical=True, spacing=6, valign=C))
        elif form == "cards":                         # picture and switch above, words below
            self.set_child(box(box(sign, box(hexpand=True), knob), words, vertical=True, spacing=8))
        elif form == "switches":
            self.set_child(box(sign, words, knob, spacing=10))
        else:
            self.set_child(box(sign, words, spacing=12))
        self.meant = False                            # the press that is going on is on the arrow

        def clicked(*_):
            meant, self.meant = self.meant, False
            (inside if meant else click)()
        self.connect("clicked", clicked)
        if inside:
            arrow = button("go-next-symbolic", tip=f"Show {'networks' if title == 'Network' else 'devices'}", click=inside, css=("flat", "circular", "tile-more"))
            arrow.set_valign(C)
            if form in ("bubbles", "pad", "lens", "cards", "devices"):       # built upright, or with a switch at the end: into a corner that is free
                arrow.add_css_class("small")
                arrow.set_halign(E)
                arrow.set_valign(S if form in ("bubbles", "pad", "lens") else E)
                over = Gtk.Overlay()
                old = self.get_child()
                self.set_child(None)
                over.set_child(old)
                over.add_overlay(arrow)
                self.set_child(over)
            else:
                self.get_child().append(arrow)
            # The tile is a button itself and takes every press before what is in it does, so it is the tile that looks whether the arrow was meant.
            press = Gtk.GestureClick(button=1, propagation_phase=Gtk.PropagationPhase.CAPTURE)

            def pressed(_g, _n, x, y):
                ok, at = arrow.compute_bounds(self)
                self.meant = bool(ok and at.inset(-7, -9).contains_point(Graphene.Point().init(x, y)))
            press.connect("pressed", pressed)
            self.add_controller(press)
        if more:
            g = Gtk.GestureClick(button=3)
            g.connect("released", lambda *_: more())
            self.add_controller(g)

    def show_state(self, on: bool, sub: str, icon: str | None = None, usable=True):
        (self.add_css_class if on else self.remove_css_class)("on")
        self.sub.set_label(sub)
        self.set_sensitive(usable)
        self.update_state([Gtk.AccessibleState.PRESSED], [int(on)])
        if icon:
            self.image.set_from_icon_name(icon)


class Quick(Overlay):
    kind = "quick"

    def __init__(self, shell):
        super().__init__(shell)
        s = shell.settings
        page = shell.settings_page
        form = self.form = forms.of(s, "quick")
        self.across = {"bubbles": 4, "drops": 4, "cards": 3, "slabs": 1}.get(form, 2)
        stands = form in UPRIGHT
        few = {"capsules": "pad", "lenses": "lens", "drops": "bubbles"}.get(form, form)       # these two mix round keys with wide switches
        self.card.add_css_class(f"quick-{form}")

        def tile(icon, title, click, more=None, inside=None):
            return Tile(icon, title, click, more, "dial" if form == "capsules" and title == "Dark mode" else "pill" if form == "drops" and title in ("Network", "Bluetooth") else few, inside)
        self.grid = Gtk.Grid(row_spacing=8, column_spacing=8, column_homogeneous=True)
        self.net = tile("network-wireless-symbolic", "Network", self.toggle_wifi, lambda: page("network"), lambda: self.go("wifi"))
        self.bt = tile("bluetooth-symbolic", "Bluetooth", lambda: shell.status.set_bluetooth(not shell.status.bluetooth_on()), lambda: page("bluetooth"), lambda: self.go("bluetooth"))
        self.dark = tile("weather-clear-night-symbolic", "Dark mode", lambda: shell.do("theme"), lambda: page("appearance"))
        self.night = tile("night-light-symbolic", "Night light", lambda: s.set("display.night_light", not s.get("display.night_light")), lambda: page("display"))
        self.dnd = tile("notifications-disabled-symbolic", "Focus", lambda: shell.do("dnd"), lambda: page("notifications"))
        self.copies = tile("edit-paste-symbolic", "Clipboard", lambda: shell.do("clipboard"), lambda: page("search"))
        self.speed = tile("power-profile-balanced-symbolic", "Performance", self.next_profile, lambda: page("power"))
        self.shot = tile("camera-photo-symbolic", "Screenshot", lambda: (self.close_panel(), shell.spawn(["ashref-app", "screenshot"])))
        self.send = tile("ashref-share-symbolic", "Quick Share", lambda: (self.close_panel(), shell.spawn(["ashref-app", "share"])))
        self.film = tile("media-record-symbolic", "Record", lambda: (self.close_panel(), shell.do("record")))
        self.assist = tile("ashref-spark-symbolic", "Assistant", lambda: (self.close_panel(), shell.do("assistant")), lambda: page("assistant"))
        self.tiles = [self.net, self.bt, self.dark, self.night, self.dnd, self.speed, self.shot, self.copies, self.send, self.film, self.assist]
        # Sound
        self.volume = Slider("audio-volume-high-symbolic", "Volume", system.set_volume, lambda: shell.do("volume-mute"), upright=stands)
        self.mic = Slider("audio-input-microphone-symbolic", "Microphone", lambda v: system.set_volume(v, "source"), lambda: shell.do("mic-mute"), upright=stands)
        self.device = Gtk.DropDown(css_classes=["flat", "nx-device"], hexpand=True, tooltip_text="Where sound is played")
        self.device.connect("notify::selected", self.pick_device)
        self.devices: list[tuple[str, str]] = []
        self.silent = label("No sound device was found on this computer.", ("small", "dim"), wrap=True, visible=False)
        # Brightness: a slider per display
        self.lights = box(vertical=not stands, spacing=6)
        if stands:
            parts = [self.section("Sound and brightness", "sound", box(self.volume, self.lights, self.mic, spacing=10, css=("columns",)), self.device, self.silent)]
        else:
            parts = [self.section("Sound", "sound", self.volume, self.device, self.mic, self.silent), self.section("Brightness", "display", self.lights)]
        self.percent = label("", ("tnum", "small"), width_chars=6, xalign=0.5)
        parts.append(box(Gtk.Image(icon_name="zoom-fit-best-symbolic", margin_start=10, margin_end=4), label("Size of everything", hexpand=True),
                         button("zoom-out-symbolic", tip="Smaller (Super + −)", click=lambda: self.resize_all("size-down"), css=("flat", "circular")), self.percent,
                         button("zoom-in-symbolic", tip="Larger (Super + +)", click=lambda: self.resize_all("size-up"), css=("flat", "circular")), spacing=6, css=("cc-section", "cc-size")))
        self.light_rows: dict[str, tuple] = {}
        self.battery = label(self.beneath(), ("small", "dim"), hexpand=True)
        self.head = box(spacing=10)
        self.now, self.day = label("", "now-time"), label("", "now-day")
        self.plate = Gtk.Grid(row_spacing=8, column_spacing=8, column_homogeneous=True, row_homogeneous=True, css_classes=["cc-plate"])
        self.beside = box(vertical=True, spacing=10, hexpand=True)
        middle = [box(self.plate, self.beside, spacing=12, homogeneous=True)] if form in ("capsules", "lenses") else []
        if form == "lenses":
            self.beside.append(box(label("Today", "now-word"), self.day, box(vexpand=True), self.now, vertical=True, css=("cc-now",), vexpand=True))
        self.grid.add_css_class("cc-grid")
        # On a low display it is higher than the room between the bars, and can be scrolled.
        self.pages = Gtk.Stack(vhomogeneous=False, interpolate_size=True, transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT, transition_duration=motion.ms(s, 200) if motion.on(s, "pages") else 0)
        self.pages.add_named(box(self.head, *middle, self.grid, *parts, vertical=True, spacing=10, css=("pad",)), "main")
        self.near = {"wifi": Networks(self), "bluetooth": Devices(self)}
        for name, w in self.near.items():
            self.pages.add_named(w, name)
        self.scroll = Gtk.ScrolledWindow(child=self.pages, propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.card.append(self.scroll)
        self.card.set_size_request(404 if stands else 392, -1)
        self.hook = shell.status, shell.status.connect("changed", lambda *_: self.is_open() and self.load())
        self.off = s.on_change(lambda *_: self.is_open() and self.load())

    # -- the lists behind the arrows
    def go(self, name: str):
        """The networks or the devices around, in place of the tiles. Without a Wi-Fi adapter there is no list: the Settings know about cables."""
        if name == "wifi" and not self.shell.status.wifi_device():
            self.close_panel()
            return self.shell.settings_page("network")
        self.near[name].start()
        self.scroll.get_vadjustment().set_value(0)
        self.pages.set_visible_child_name(name)

    def back(self):
        for w in self.near.values():
            w.stop()
        self.pages.set_visible_child_name("main")

    def on_key(self, c, key, code, state) -> bool:
        if key == Gdk.KEY_Escape and self.pages.get_visible_child_name() != "main":
            self.back()
            return True
        return super().on_key(c, key, code, state)

    def close_panel(self):
        for w in self.near.values():
            w.stop()
        super().close_panel()

    def dispose_panel(self):
        for w in self.near.values():
            w.stop()
        self.hook[0].disconnect(self.hook[1])
        self.off()
        ui.scrap(self)
        self.destroy()

    def section(self, title: str, page: str, *rows) -> Gtk.Widget:
        more = button("go-next-symbolic", tip=f"{title} settings", click=lambda: (self.close_panel(), self.shell.settings_page(page)), css=("flat", "circular", "nx-more"))
        return box(box(label(title, "section", hexpand=True), more), *rows, vertical=True, spacing=4, css=("cc-section",))

    def beneath(self) -> str:
        """What stands under the name of the account: the battery, where there is one."""
        b = self.shell.status.battery
        if not b:
            return "Local account"
        secs = b["to_full"] if b["charging"] else b["to_empty"]
        left = f", {secs // 3600}:{secs % 3600 // 60:02d} {'until full' if b['charging'] else 'left'}" if secs else ""
        return f"Battery {b['percent']}%{left}"

    def refresh(self):
        self.place("end")
        self.pages.set_visible_child_full("main", Gtk.StackTransitionType.NONE)
        room, screen = self.shell.insets(self.monitor), self.monitor or Gdk.Display.get_default().get_monitors().get_item(0)
        self.scroll.set_max_content_height(max(260, screen.get_geometry().height - room["top"] - room["bottom"] - 24))
        self.scroll.get_vadjustment().set_value(0)
        page = self.shell.settings_page
        ui.clear(self.head)
        if old := self.battery.get_parent():          # the button it stood on may still be about
            old.remove(self.battery)
        who = Gtk.Button(css_classes=["hub-account"], has_frame=False, hexpand=True, tooltip_text="Your account",
                         child=box(account.avatar(34), box(label(account.name(), "rt", ellipsize=Pango.EllipsizeMode.END, max_width_chars=18), self.battery, vertical=True, valign=Gtk.Align.CENTER), spacing=10))
        who.connect("clicked", lambda *_: (self.close_panel(), page("account")))
        for w in (who, button("emblem-system-symbolic", tip="Settings", click=lambda: (self.close_panel(), page("")), css=("flat", "circular")),
                  button("system-lock-screen-symbolic", tip="Lock", click=lambda: (self.close_panel(), self.shell.do("lock")), css=("flat", "circular")),
                  button("system-shutdown-symbolic", tip="Power", click=lambda: (self.close_panel(), self.shell.do("power-menu")), css=("flat", "circular"))):
            self.head.append(w)
        for old in (self.grid, self.plate, *([self.beside] if self.form == "capsules" else [])):
            ui.clear(old)
        if self.form == "capsules":
            for w in (self.day, self.now):
                if w.get_parent():
                    w.unparent()
        tiles = [t for t in self.tiles if t is not self.speed or len(self.shell.status.profiles) > 1]
        for _p, t in self.shell.plugins.call("toggle"):
            try:
                tile = Tile(str(t.get("icon", "application-x-addon-symbolic")), str(t["title"]), lambda t=t: (t["set"](not t["get"]()), self.load()), form={"capsules": "pad", "lenses": "lens", "drops": "bubbles"}.get(self.form, self.form))
                tile.show_state(bool(t["get"]()), "Plugin")
                tiles.append(tile)
            except Exception:
                self.shell.log.exception("plugin toggle")
        if self.form in ("capsules", "lenses"):       # four keys on a plate, the wide switches beside it, the rest below
            first = [self.net, self.bt, self.dnd, self.night]
            wide = [t for t in tiles if t.has_css_class("tile-dial")]
            for i, t in enumerate(first):
                self.plate.attach(t, i % 2, i // 2, 1, 1)
            if self.form == "capsules":                   # the date in a blue tray, and the switch between day and night
                self.beside.append(box(self.day, box(vexpand=True), self.now, vertical=True, css=("cc-now", "w-sunken"), vexpand=True))
            for t in wide:
                self.beside.append(t)
            tiles = [t for t in tiles if t not in first and t not in wide]
            self.across = 5 if len(tiles) == 5 else max(2, min(4, len(tiles)))      # five fit in one row, and a sixth begins a second
            self.day.set_label(time.strftime("%A\n%-d %B"))
            self.now.set_label(time.strftime("%H:%M" if self.shell.settings.get("panel.clock_24h") else "%-I:%M"))
        if self.form == "drops":                          # two long drops on top, round ones under them
            for i, t in enumerate((self.net, self.bt)):
                self.grid.attach(t, i * 2, 0, 2, 1)
            for i, t in enumerate(t for t in tiles if t not in (self.net, self.bt)):
                self.grid.attach(t, i % 4, 1 + i // 4, 1, 1)
            tiles = []
        for i, t in enumerate(tiles):
            n = self.across
            self.grid.attach(t, i % n, i // n, n - i % n if n < 4 and i == len(tiles) - 1 else 1, 1)
        self.load()
        ui.run_async(lambda: system.audio("source"), self.load_mic)

    def resize_all(self, action: str):
        """The panel goes first: it is about to change its own size."""
        self.close_panel()
        GLib.timeout_add(260, lambda: self.shell.do(action) or False)

    def toggle_wifi(self):
        st = self.shell.status
        if st.wifi_device():
            st.set_wifi(not st.wifi()[0])
        else:
            self.close_panel()
            self.shell.settings_page("network")

    def next_profile(self):
        st = self.shell.status
        if st.profiles:
            st.set_profile(st.profiles[(st.profiles.index(st.profile) + 1) % len(st.profiles)] if st.profile in st.profiles else st.profiles[0])

    def pick_device(self, drop, _p):
        i, a = drop.get_selected(), self.shell.status.audio
        if a and i < len(self.devices) and self.devices[i][0] != a["name"]:
            ui.run_async(lambda: system.set_default_device(self.devices[i][0]))

    def load_mic(self, a):
        self.mic.set_visible(a is not None)
        if a:
            self.mic.icon.set_icon_name("microphone-disabled-symbolic" if a["muted"] else "audio-input-microphone-symbolic")
            self.mic.show_value(min(100, a["volume"]))

    def load_lights(self):
        entries = self.shell.lights()
        if [(e["id"], e["kind"]) for e in entries] != [(k, v[1]) for k, v in self.light_rows.items()]:
            ui.clear(self.lights)
            self.light_rows = {}
            for e in entries:
                slider = Slider("display-brightness-symbolic", f"Brightness of {e['name']}", lambda v, e=e: self.shell.set_light(e, v), low=20 if e["kind"] == "dim" else 1, upright=self.form in UPRIGHT)
                if e["kind"] == "dim":
                    slider.set_tooltip_text("This display has no brightness control the computer can reach, so the picture is darkened instead")
                if len(entries) > 1 and self.form in UPRIGHT:
                    slider.scale.set_tooltip_text(e["name"])
                elif len(entries) > 1:
                    self.lights.append(label(e["name"], ("small", "dim"), margin_start=44, ellipsize=Pango.EllipsizeMode.END))
                self.lights.append(slider)
                self.light_rows[e["id"]] = slider, e["kind"]
        for e in entries:
            self.light_rows[e["id"]][0].show_value(e["level"])

    def load(self):
        st, s = self.shell.status, self.shell.settings
        net = st.network()
        if st.wifi_device():                    # the tile is the switch of the radio, whatever carries the connection
            on, busy = st.wifi()
            self.net.title.set_label("Wi-Fi")
            if on and not busy and net["kind"] in ("wifi", "connecting"):
                self.net.show_state(True, net["label"], net["icon"])
            elif on and not busy and (joined := st.wifi_name()):          # joined, while a cable carries the connection
                self.net.show_state(True, joined, "network-wireless-symbolic")
            else:
                self.net.show_state(on, ("Turning on…" if on else "Turning off…") if busy else "Not connected" if on else "Off",
                                    "network-wireless-symbolic" if on else "network-wireless-disabled-symbolic")
        else:
            self.net.title.set_label("Network")
            self.net.show_state(net["kind"] in ("wired", "connecting"), net["label"], net["icon"])
        on, busy = st.bluetooth()
        there = st.adapter() is not None or radios.has_bluetooth()
        self.bt.show_state(on, "No adapter" if not there else ("Turning on…" if on else "Turning off…") if busy else "On" if on else "Off", usable=there)
        dark = s.get("appearance.scheme") == "dark"
        self.dark.title.set_label("Dark mode" if dark else "Light mode")         # the tile says what is on now, not what it could do
        self.dark.show_state(dark, "Night" if dark else "Day", "weather-clear-night-symbolic" if dark else "weather-clear-symbolic")
        self.night.show_state(s.get("display.night_light"), f"{s.get('display.night_temperature')} K" if s.get("display.night_light") else "Off")
        now, on = focus.mode(s), s.get("notifications.dnd")
        self.dnd.show_state(on, (focus.left(s) or now.name) if on else "Off", now.icon)
        self.copies.show_state(False, "Super + V")
        name, about = {"performance": ("Performance", "Full speed"), "balanced": ("Balanced", "Normal speed"), "power-saver": ("Power saver", "Lasts longer")}.get(st.profile, ("Power mode", ""))
        self.speed.title.set_label(name)
        self.speed.show_state(st.profile == "performance", about,
                              f"power-profile-{st.profile}-symbolic" if st.profile else None)
        self.shot.show_state(False, "Capture")
        self.send.show_state(False, "To a phone")
        self.film.show_state(bool(self.shell.recorder.now), "Stop" if self.shell.recorder.now else "The screen")
        self.assist.show_state(False, "Ask something")
        if at := self.monitor or self.shell.focused_monitor():
            self.percent.set_label(f"{round(at.get_scale() * 100)} %")
        a = st.audio
        for w in (self.volume, self.device):
            w.set_visible(a is not None)
        self.silent.set_visible(a is None)
        self.volume.icon.set_icon_name(st.volume_icon())
        if a:
            self.volume.show_value(min(100, a["volume"]))
            if a["devices"] != self.devices:
                self.devices = a["devices"]
                self.device.set_model(Gtk.StringList.new([d[1] for d in self.devices]))
            at = next((i for i, d in enumerate(self.devices) if d[0] == a["name"]), 0)
            if self.device.get_selected() != at:
                self.device.set_selected(at)
            self.device.set_visible(len(self.devices) > 1)
        self.load_lights()
        self.battery.set_label(self.beneath())
