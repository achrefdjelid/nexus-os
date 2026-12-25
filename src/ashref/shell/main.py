"""ashref-shell: one process that draws the whole desktop interface."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil

from . import layer  # noqa: F401  (must come first: loads the layer-shell library before GTK)
from . import glass
from ..core import account, brightness, focus, fonts, forms, glprobe, guard, iconset, localai, motion, paths, plugins, rates, recording, sizes, snapshots, system, ui, usage, wfconfig
from ..core.reminders import Reminders
from ..core.config import Settings
from ..core.log import setup
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk
from .assistant import Assistant
from .desktop import Desktop
from .hints import Hints
from .apps import Apps
from .launcher import Launcher
from .notifications import Center, Notifications
from .dimmer import Dimmer, Number
from . import clipboard as copied
from .clipboard import Clipboard
from .drives import Drives
from .extras import Extras
from .focus import Focus
from .privacy import Privacy
from .panels import Osd, PowerMenu, Shortcuts
from .polkit import Agent
from .quick import Quick
from .status import Status
from .side import SidePanel
from .spaces import Keeper
from .layer import Strut, afresh
from .taskbar import GAP, Taskbar, dock_edge, thick
from .tray import Tray
from .recorder import Recorder
from .updates import Updates
from .weather import Weather
from .windows import Windows

BUS = "org.ashrefos.Shell"
XML = f"""<node><interface name="{BUS}">
  <method name="Do"><arg type="s" direction="in"/></method>
  <method name="ClipboardChanged"/>
  <method name="State"><arg type="s" direction="out"/></method>
</interface></node>"""
PANELS = {"launcher": Launcher, "apps": Apps, "quick": Quick, "center": Center, "clipboard": Clipboard, "assistant": Assistant,
          "power-menu": PowerMenu, "shortcuts": Shortcuts}
WAYFIRE_KEYS = ("appearance.", "motion.", "workspaces.", "input.", "display.outputs", "display.fast", "display.calm", "display.size", "power.screen_off_after")
BAR_IN_PLACE = ("bar.labels", "top.apps", "side.places")      # settings the taskbar takes up without being built again
SIGNOUT = "ashref-session.target"


class Shell(Adw.Application):
    def __init__(self):
        super().__init__(application_id="org.ashrefos.ShellUI", flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.log = setup("ashref-shell")
        self.settings = Settings()
        self.spaces: Keeper | None = None
        self.privacy: Privacy | None = None
        self.panels: dict[str, layer.Overlay] = {}
        self.bars: dict = {}
        self.carrying = False            # see shell/pins.py
        self.hints = Hints()
        self.apps_timer = 0
        self.app_monitor = ui.Gio.AppInfoMonitor.get()
        self.app_monitor.connect("changed", self.apps_changed)
        self.desktops: dict = {}
        self.sized, self.pixels, self.wide = -9.0, {}, {}                  # when a size was last chosen, the pixels of each display, and the room it had when its bars were built
        self.sides: dict = {}
        self.struts: dict = {}
        self.dimmers: dict = {}
        self.dimmed: dict[str, int] = {}
        self.dim_timer = self.bar_timer = self.look_due = self.login_due = 0

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(str(paths.SHARE / "icons"))
        self.software = glprobe.is_software(glprobe.renderer())
        paths.atomic_write(ui.look_file(), "software\n" if self.software else "gpu\n", 0o644)   # apps style themselves by this
        self.dimmed = self.settings.get("display.dim")
        self.styler = ui.Styler(self.settings, ["shell.css", "forms.css"], software=self.software)
        ui.smooth(self, self.settings)
        self.apply_look()
        self.windows, self.status, self.tray = Windows(), Status(), Tray()
        self.plugins = plugins.Host()
        self.plugins.sync(self.settings.get("plugins.enabled"), plugins.discover())
        self.notifications = Notifications(self)
        self.updates = Updates(self)
        self.weather = Weather(self)
        self.recorder = Recorder(self)
        self.osd = Osd(self)
        self.agent = Agent(self)
        self.agent.start()
        self.settings.on_change(self.on_setting)
        self.apply_desktop()
        self.apply_night_light()
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.register_object("/org/ashrefos/Shell", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], self.called, None, None)
        Gio.bus_own_name_on_connection(bus, BUS, Gio.BusNameOwnerFlags.REPLACE, None, None)
        self.monitors = Gdk.Display.get_default().get_monitors()
        self.monitors.connect("items-changed", lambda *_: GLib.timeout_add(150, self.sync_monitors))
        self.sync_monitors()
        if self.settings.recovered:
            self.notifications.post("Settings restored", "The settings file was damaged, so the last good copy is in use.", "dialog-warning-symbolic")
        GLib.timeout_add(1200, self.first_steps)
        GLib.timeout_add_seconds(60, self.count_minute)
        GLib.timeout_add(2500, self.went_back)
        GLib.timeout_add(3500, self.ready_panels)
        self.spaces = Keeper(self)
        layer.give_back = self.windows.give_back
        self.focus = Focus(self)
        self.privacy = Privacy(self)
        self.extras = Extras(self)
        self.drives = Drives(self)
        self.panel("clipboard")
        self.reminders, self.reminder_timer = Reminders(), 0
        self.arm_reminders()

    def went_back(self) -> bool:
        """The computer has gone back to a snapshot while it started: say how that went, once."""
        try:
            told = json.loads((Path("/") / snapshots.RESULT).read_text())
            when, ok, title = float(told["time"]), bool(told["ok"]), time.strftime("%-d %B, %H:%M", time.localtime(told["of"]))
        except (OSError, ValueError, KeyError, TypeError):
            return False
        if when > self.settings.get("snapshots.told"):
            self.settings.set("snapshots.told", when)
            show = (("Show the snapshots", lambda: self.settings_page("snapshots")),)
            if ok:
                self.notifications.post("The system went back", f"Programs and system settings are those of {title}. Your files were not touched.", "document-revert-symbolic", actions=show, sure=True)
            else:
                self.notifications.post("Going back did not work", str(told.get("problem", "")), "dialog-warning-symbolic", 2, actions=show)
        return False

    @staticmethod
    def locked() -> bool:
        return any(p.info["name"] == "gtklock" for p in psutil.process_iter(["name"]))

    def count_minute(self) -> bool:
        """Another minute of use, unless the screen is locked (see core/usage.py)."""
        if self.settings.get("usage.count"):
            try:
                if not self.locked():
                    usage.add()
                    self.spaces.minute()
            except (OSError, psutil.Error) as e:
                self.log.info("usage: %s", e)
        return True

    # -- reminders: kept in a file, so one that came due while signed out is shown at the next sign-in
    def remind(self, seconds: int, text: str) -> dict:
        item = self.reminders.add(seconds, text)
        self.arm_reminders()
        return item

    def arm_reminders(self):
        if self.reminder_timer:
            GLib.source_remove(self.reminder_timer)
        for item in self.reminders.take_due():
            self.notifications.post("Reminder", item["text"], "alarm-symbolic", 2)
        due = self.reminders.next_due()
        # Wake at least every ten minutes: a timer does not count the time the computer spent asleep.
        self.reminder_timer = GLib.timeout_add(int(max(0.25, min(due - time.time(), 600)) * 1000), self.reminders_due) if due else 0

    def reminders_due(self):
        self.reminder_timer = 0
        self.arm_reminders()
        return False

    def do_activate(self):
        pass

    # -- monitors
    def connected(self) -> list:
        return [self.monitors.get_item(i) for i in range(self.monitors.get_n_items())]

    def main_monitor(self):
        """The display that carries the desktop's icons, widgets and notifications."""
        every, chosen = self.connected(), self.settings.get("display.primary")
        return next((m for m in every if m.get_connector() == chosen), every[0] if every else None)

    def insets(self, monitor) -> dict[str, int]:
        """The room the bars and the side panel take on each side of a display."""
        room = {"top": 0, "bottom": 0, "start": 0, "end": 0}
        s = self.settings
        if monitor is not None and s.get("bar.displays") == "main" and monitor is not self.main_monitor():
            return room
        studio = s.get("bar.layout") == "studio"
        if studio:
            room["top"] = thick(s, "top", monitor or self.main_monitor()) + GAP if s.get("top.show") == "always" else 0
            if monitor is None or monitor is self.main_monitor():
                if wide := SidePanel.room(s, monitor or self.main_monitor()):
                    room["start" if s.get("side.side") == "left" else "end"] = wide + GAP
        if not s.get("bar.autohide"):
            edge = dock_edge(s, "dock" if studio else "bar")
            side = {"left": "start", "right": "end"}.get(edge, edge)
            room[side] += thick(s, "dock" if studio else "bar", monitor or self.main_monitor()) + (GAP + (GAP if room[side] else 0) if studio else GAP if s.get("bar.style") != "full" else 0)
        return room

    def sync_monitors(self, bars_anew: bool = False):
        current, main = self.connected(), self.main_monitor()
        for m in [m for m in self.desktops if m not in current or self.desktops[m].primary != (m is main)]:
            self.desktops.pop(m).dispose_desktop()
        wanted = current if self.settings.get("bar.displays") == "all" else [main]
        for m in [m for m in self.sides if bars_anew or m is not main]:
            self.sides.pop(m).dispose()
        for m in [m for m in self.bars if bars_anew or m not in wanted]:
            for bar in self.bars.pop(m):
                bar.dispose_bar()
            for strut in self.struts.pop(m, ()):
                ui.scrap(strut)
                strut.destroy()
        studio = self.settings.get("bar.layout") == "studio"
        for m in [m for m in self.dimmers if m not in current]:
            self.dimmers.pop(m).destroy()
        for m in current:
            if m not in self.wide:
                m.connect("notify::geometry", self.display_resized)
            self.wide[m] = m.get_geometry().width, m.get_geometry().height
            if m not in self.desktops:
                self.desktops[m] = Desktop(self, m, primary=m is main)
                self.desktops[m].present()
            else:
                self.desktops[m].inset()
            if m in wanted and m not in self.bars:
                # The order matters: each of these takes its room out of what the ones before it left.
                self.bars[m] = ([] if self.settings.get("top.show") == "never" else [Taskbar(self, m, "top")]) if studio else [Taskbar(self, m)]
                for bar in self.bars[m]:
                    bar.present()
            if studio and m is main and m not in self.sides and SidePanel.room(self.settings, m):
                self.sides[m] = SidePanel(self, m)
                self.sides[m].present()
            if studio and m in wanted and not any(b.role == "dock" for b in self.bars[m]):
                self.bars[m].append(Taskbar(self, m, "dock"))
                self.bars[m][-1].present()
                room = self.insets(m)
                self.struts[m] = [Strut(self, m, edge, GAP) for edge, side in (("left", "start"), ("right", "end"), ("bottom", "bottom"), ("top", "top")) if not room[side]]
                for strut in self.struts[m]:
                    strut.present()
        self.apply_dimming()
        ui.run_async(brightness.find_monitors)              # which displays take brightness commands
        GLib.timeout_add(300, self.fit_displays)
        GLib.timeout_add(1500, self.faster_displays)
        return False

    def display_resized(self, m, _spec):
        """Another resolution or scale: the bars are measured against the display, so they are built again."""
        at = m.get_geometry()
        if m in self.connected() and self.wide.get(m) != (at.width, at.height):
            if self.bar_timer:
                GLib.source_remove(self.bar_timer)
            self.bar_timer = GLib.timeout_add(350, self.bars_changed)

    def bars_changed(self):
        """Several settings may change at once: build the taskbars again only once."""
        self.bar_timer = 0
        before = self.windows.areas()
        self.sync_monitors(bars_anew=True)
        GLib.timeout_add(900, self.all_afresh)
        GLib.timeout_add(900, lambda: self.windows.make_room(before) or False)      # once the new bars have taken their room
        return False

    def faster_displays(self) -> bool:
        """Displays start at the rate they prefer, which is often 60 Hz on a panel that can do 144: let each run as fast as it can.
        Where the user has chosen a slower mode, only say so, once each."""
        s = self.settings
        if not s.get("display.fastest"):
            return False

        def found(outs):
            if s.get("display.calm_on_battery") and system.on_battery():         # then its own screen is to be quiet, see calm_displays
                outs = [o for o in outs if not rates.BUILT_IN.match(o["name"])]
            fast, refused = s.get("display.fast"), s.get("display.refused")
            modes, news = rates.plan(outs, s.get("display.outputs"), fast, refused)
            here = {o["name"] for o in outs}
            want = {**{k: v for k, v in fast.items() if k not in here}, **modes}        # one that is unplugged keeps its mode for the next time
            if want != fast:
                s.set("display.fast", want)
            if own := [n for n in news if n["own"] and n["name"] not in s.get("display.offered")]:
                s.set("display.offered", [*s.get("display.offered"), *(n["name"] for n in own)])
                self.notifications.post("Your display can be smoother", f"{own[0]['label']} runs at {own[0]['now']} Hz and can do {own[0]['best']} Hz.", "video-display-symbolic",
                                        actions=((f"Use {own[0]['best']} Hz", lambda n=own[0]: self.choose_mode(n["name"], n["mode"])), ("Display settings", lambda: self.settings_page("display"))))
            if switched := [n for n in news if not n["own"]]:
                GLib.timeout_add(3000, lambda: ui.run_async(system.outputs, lambda outs: check(outs, switched)) and False)

        def check(outs, switched):
            """A cable or an adapter may not carry the rate the monitor offers. Then the display goes back, and it isn't tried again."""
            for n in switched:
                if rates.running(outs, n["name"], n["mode"]):
                    self.notifications.post(f"Your display now runs at {n['best']} Hz", f"{n['label']} offers more than the {n['now']} Hz it started with, so everything moves more smoothly.",
                                            "video-display-symbolic", actions=((f"Go back to {n['now']} Hz", lambda n=n: self.choose_mode(n["name"], n["old"])),))
                    s.set("display.offered", list(dict.fromkeys([*s.get("display.offered"), n["name"]])))        # whoever goes back isn't asked again
                else:
                    s.set("display.refused", [*s.get("display.refused"), f"{n['name']} {n['mode']}"])
                    s.set("display.fast", {k: v for k, v in s.get("display.fast").items() if k != n["name"]})
        ui.run_async(system.outputs, found, lambda e: self.log.info("display modes: %s", e))
        return False

    def calm_displays(self):
        """On battery a laptop's own screen runs at about 60 Hz; with the charger it is as fast as before."""
        s = self.settings
        if not (s.get("display.calm_on_battery") and system.on_battery()):
            if s.get("display.calm"):
                s.set("display.calm", {})
                GLib.timeout_add(1500, self.faster_displays)
            return

        def found(outs):
            want = rates.calm(outs, s.get("display.outputs"))
            if want != s.get("display.calm") and system.on_battery():
                s.set("display.calm", want)
        ui.run_async(system.outputs, found, lambda e: self.log.info("display modes: %s", e))

    def fit_displays(self) -> bool:
        """A display that was plugged in gets the size that suits it (core/sizes.py), unless somebody chose one."""
        s = self.settings
        want = s.get("display.size") | sizes.plan(sizes.connected(), s.get("display.outputs"))
        if want != s.get("display.size"):
            s.set("display.size", want)
        return False

    def resize_all(self, by: int, monitor=None) -> float:
        """Everything on a display one step larger (1) or smaller (-1), or in the size that suits it (0). Returns the new scale."""
        s, m = self.settings, monitor or self.focused_monitor() or self.connected()[0]
        name, at, now = m.get_connector(), m.get_geometry(), self.scale_of(m)
        # A display takes a moment to change; until it has, GTK's numbers belong to the size before.
        if time.monotonic() - self.sized > 2.5 or name not in self.pixels:
            self.pixels[name] = round(at.width * m.get_scale()), round(at.height * m.get_scale())
        elif time.monotonic() - self.sized < 0.4:
            return now                             # the key bounced, or was held while the picture stood still
        self.sized = time.monotonic()
        outs = {k: dict(v) for k, v in s.get("display.outputs").items()}
        mine = outs.setdefault(name, {})
        if by:
            now = mine["scale"] = sizes.step(now, by, *self.pixels[name])
        else:
            mine.pop("scale", None)
            now = s.get("display.size").get(name, 1.0)
        s.set("display.outputs", {k: v for k, v in outs.items() if v})
        return now

    def choose_mode(self, name: str, mode: str):
        outs = self.settings.get("display.outputs")
        self.settings.set("display.outputs", {**outs, name: {**outs.get(name, {}), "mode": mode}})

    # -- brightness: every display has one, by whichever means it offers
    def lights(self) -> list[dict]:
        names = [(m.get_connector() or "", " ".join(x for x in (m.get_manufacturer(), m.get_model()) if x) or m.get_connector() or "Display") for m in self.connected()]
        return brightness.displays(names, self.dimmed)

    def set_light(self, entry: dict, percent: int):
        """Called on a worker thread, because monitors take their time to answer."""
        if entry["kind"] == "dim":
            GLib.idle_add(self.dim, entry["id"], max(20, min(100, int(percent))))
            return
        try:
            brightness.set_level(entry, percent)
        except (OSError, subprocess.SubprocessError) as e:
            self.log.warning("brightness of %s: %s", entry["id"], e)

    def dim(self, connector: str, percent: int) -> bool:
        self.dimmed[connector] = percent
        self.apply_dimming()
        if self.dim_timer:
            GLib.source_remove(self.dim_timer)
        self.dim_timer = GLib.timeout_add(500, self.keep_dimming)    # written once the slider has come to rest
        return False

    def keep_dimming(self) -> bool:
        self.dim_timer = 0
        self.settings.set("display.dim", {k: v for k, v in self.dimmed.items() if v < 100})
        return False

    def apply_dimming(self):
        kinds = {e["id"]: e for e in self.lights()}
        for m in self.connected():
            e = kinds.get(m.get_connector() or "")
            level = e["level"] if e and e["kind"] == "dim" else 100
            if level < 100 and m not in self.dimmers:
                self.dimmers[m] = Dimmer(self, m)
            if m in self.dimmers:
                self.dimmers[m].show_level(level)

    def first_steps(self):
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
        live = Path("/run/live/medium").exists()
        shown = runtime / "ashref-welcomed"          # the live system greets once per start, an installed one once ever
        if (live and not shown.exists()) or not self.settings.get("session.welcomed"):
            shown.touch()
            self.settings.set("session.welcomed", True)
            self.spawn(["ashref-app", "welcome"])
        rescue = runtime / "ashref-rescue"
        if rescue.exists() and time.time() - rescue.stat().st_mtime < 120 and (paths.CONFIG / "settings.json.broken").exists():
            self.notifications.post("Desktop settings were reset", "The desktop could not start with your settings, so it is using the defaults. "
                                    "Your previous settings are kept as settings.json.broken in ~/.config/ashref.", "dialog-warning-symbolic", 2)
        return False

    # -- settings that the shell applies to the system
    def on_setting(self, key, _value):
        if key.startswith(WAYFIRE_KEYS) or key.startswith("a11y."):
            self.look_due = self.look_due or GLib.idle_add(self.look_changed)       # once for all the settings of a template
        if key.startswith("appearance.icons"):
            self.styler.apply()                          # the bar looks its pictures up when it is built
            self.bar_timer = self.bar_timer or GLib.timeout_add(60, self.bars_changed)
        if key == "appearance.template":
            for name in ("launcher", "quick"):            # these are built differently in every template
                if p := self.panels.pop(name, None):
                    p.dispose_panel()
            GLib.timeout_add(1800, self.ready_panels)
        if key in ("appearance.template", "appearance.accent"):
            self.login_due = self.login_due or GLib.timeout_add(1500, self.dress_login)
        if key in ("appearance.effects", "appearance.high_contrast") or key.startswith("motion."):
            self.styler.apply()
            self.apply_look()
        if key.startswith("display.night"):
            self.apply_night_light()
        if key == "display.fastest" and self.settings.get(key):
            self.faster_displays()
        if key == "display.calm_on_battery":
            self.calm_displays()
        if key.startswith("power."):
            self.unit("restart", "ashref-idle.service")
        if key.startswith("search."):
            self.unit("restart", "ashref-indexer.service")
        if key == "clipboard.limit":
            self.panel("clipboard").history.limit = self.settings.get(key)
        if key == "clipboard.enabled":
            self.unit("restart" if self.settings.get("clipboard.enabled") else "stop", "ashref-clipboard.service")
        if key.startswith(("bar.", "side.", "top.")) and key not in BAR_IN_PLACE or key == "display.primary":
            self.bar_timer = self.bar_timer or GLib.timeout_add(60, self.bars_changed)
        if key == "display.dim":
            self.dimmed = self.settings.get(key)
            self.apply_dimming()
        if key == "phone.on":
            self.extras.phone()
        if key == "plugins.enabled":
            self.plugins.sync(self.settings.get(key), plugins.discover())

    def look_changed(self) -> bool:
        self.look_due = 0
        back = tuple(m.get_connector() for m in self.connected() if m.get_scale() > 1.0 and self.scale_of(m) == 1.0)
        wfconfig.write(self.settings, self.software, testing=paths.testing(), through=back)
        if back:
            GLib.timeout_add(450, lambda: wfconfig.write(self.settings, self.software, testing=paths.testing()) and False)
        self.apply_desktop()
        return False

    def scale_of(self, monitor) -> float:
        """The scale the settings give a display; GTK may still have the one before it."""
        s, name = self.settings, monitor.get_connector()
        return (s.get("display.outputs").get(name) or {}).get("scale") or s.get("display.size").get(name, 1.0)

    def dress_login(self) -> bool:
        """The login screen follows the template."""
        self.login_due = 0
        look, accent = self.settings.get("appearance.template"), self.settings.get("appearance.accent")
        ui.run_async(lambda: system.ashrefd("SetLoginLook", "ss", look, accent), failed=lambda e: self.log.warning("login screen: %s", e))
        return False

    def apply_look(self):
        """Tell the glass code which material is in use and whether it may move and lean."""
        GLib.timeout_add(900, self.all_afresh)
        glass.state.material, glass.state.depth, glass.state.motion = self.styler.material, self.styler.depth, motion.on(self.settings, "hover")
        glass.redraw()

    def all_afresh(self) -> bool:
        """Every surface that is there all the time, once a new look or scale has settled."""
        for w in (*self.desktops.values(), *self.sides.values(), *(b for bars in self.bars.values() for b in bars)):
            afresh(w)
        return False

    def unit(self, verb, name):
        subprocess.Popen(["systemctl", "--user", "--no-block", verb, name])

    def apply_desktop(self):
        """Publish the look through GSettings, which GTK, portals and most third-party apps follow."""
        from ..core.theme import GNOME_ACCENT
        s = self.settings
        g = Gio.Settings.new("org.gnome.desktop.interface")
        dark = s.get("appearance.scheme") == "dark"
        for key, value in (("color-scheme", "prefer-dark" if dark else "prefer-light"), ("accent-color", GNOME_ACCENT[s.get("appearance.accent")]),
                           ("gtk-theme", "Ashref-dark" if dark else "Adwaita"), ("font-name", fonts.name(s)), ("monospace-font-name", "JetBrains Mono 11"),
                           ("cursor-theme", "Adwaita"), ("icon-theme", iconset.name(s)), ("font-rendering", "manual" if fonts.crisp(s, [m.get_scale() for m in Gdk.Display.get_default().get_monitors()]) else "automatic"), ("font-hinting", "slight"), ("font-antialiasing", "grayscale")):
            g.set_string(key, value)
        g.set_double("text-scaling-factor", s.get("appearance.text_scale"))
        g.set_int("cursor-size", s.get("appearance.cursor_size"))
        g.set_boolean("enable-animations", motion.on(s, "pages"))
        a = Gio.Settings.new("org.gnome.desktop.a11y.interface")
        a.set_boolean("high-contrast", s.get("appearance.high_contrast"))
        Gio.Settings.new("org.gnome.desktop.wm.preferences").set_string("button-layout", forms.of(s, "controls"))
        # GTK's file dialog opens very small until somebody has resized it once. Give it a start size, once.
        chooser = Gio.Settings.new("org.gtk.gtk4.Settings.FileChooser")
        for key, value in (("window-size", GLib.Variant("(ii)", (940, 620))), ("sidebar-width", GLib.Variant("i", 200))):
            if chooser.get_user_value(key) is None:
                chooser.set_value(key, value)
        for key, name in (("a11y.screen_reader", "ashref-screen-reader.service"), ("a11y.on_screen_keyboard", "ashref-keyboard.service")):
            self.unit("start" if s.get(key) else "stop", name)

    def apply_night_light(self):
        self.unit("reload-or-restart" if self.settings.get("display.night_light") else "try-reload-or-restart", "ashref-night-light.service")

    # -- D-Bus
    def called(self, _b, _s, _p, _i, method, params, inv):
        if method == "Do":
            inv.return_value(None)
            self.do(params.unpack()[0])
        elif method == "ClipboardChanged":
            inv.return_value(None)
            self.read_clipboard()
        else:
            inv.return_value(GLib.Variant("(s)", (json.dumps(self.state()),)))

    def state(self) -> dict:
        """Diagnostic snapshot, used by the automated tests and by `ashref-shell-state`."""
        return {"open": [k for k, p in self.panels.items() if p.is_open()], "monitors": [m.get_connector() for m in self.desktops],
                "windows": [{"app": v["app-id"], "title": v["title"], "active": v["activated"], "minimized": v["minimized"]} for v in self.windows.views.values()],
                "notifications": [n.title for n in self.notifications.history], "software": self.software, "material": glass.state.material,
                "depth": glass.state.depth, "backdrops": sorted(glass.backdrops), "bars": {m.get_connector(): [b[-1].position, b[-1].style, b[-1].thick, list(b[-1].order)] for m, b in self.bars.items()},
                "slides": {m.get_connector(): round(b[-1].slide.at) for m, b in self.bars.items()},
                "layout": self.settings.get("bar.layout"), "side": {m.get_connector(): p.kind for m, p in self.sides.items()},
                "places": {m.get_connector(): p.spots() for m, p in self.sides.items()}, "lit": next((p.lit for p in self.sides.values()), ""),
                "icons": {i.key: r for d in self.desktops.values() for i, r in d.icon_places()}, "selected": sorted(p.name for d in self.desktops.values() for p in d.selected()),
                "main": (m.get_connector() if (m := self.main_monitor()) else None), "lights": self.lights(), "account": account.name(), "tray": [i.title for i in self.tray.items.values()],
                "network": self.status.network()["kind"], "audio": self.status.audio, "battery": self.status.battery, "plugins": list(self.plugins.active),
                "clipboard": len(self.panels["clipboard"].history.items) if "clipboard" in self.panels else None,
                "applications": self.panels["apps"].now() if "apps" in self.panels else None,
                "copied": [i["kind"] for i in self.panels["clipboard"].history.items[:5]] if "clipboard" in self.panels else [],
                "focus": self.settings.get("focus.mode") if self.settings.get("notifications.dnd") else "", "popups": [n.title for n in self.notifications.shown()],
                "in_use": self.privacy.now if self.privacy else {},
                "groups": {k: len(v) for k, v in focus.groups(self.notifications.history)},
                "workspace": self.windows.workspace(), "space": self.spaces.now, "version": self.updates.running,
                "update": {"offer": self.updates.offer, "waiting": self.updates.waiting, "installing": self.updates.now["installing"]}}

    # -- actions
    def panel(self, name: str) -> layer.Overlay:
        if name not in self.panels:
            self.panels[name] = PANELS[name](self)
        return self.panels[name]

    def ready_panels(self) -> bool:
        """Those that are opened most are built before anybody asks for them, one at a time."""
        name = next((n for n in ("quick", "launcher", "apps") if n not in self.panels), None)
        if name:
            panel = self.panel(name)
            if name == "apps" and (monitor := self.focused_monitor()):
                panel.prepare(monitor)
        return name is not None

    def toggle(self, name: str, monitor=None):
        p = self.panel(name)
        showing = p.is_open()
        for other in self.panels.values():
            if other.is_open():
                other.close_panel()
        if not showing:
            p.open_panel(monitor or self.focused_monitor())

    def panel_shown(self, panel, on: bool):
        """The key in the bar that opens a panel stays pressed while the panel is there."""
        name = next((k for k, p in self.panels.items() if p is panel), "")
        if on and name == "quick" and self.notifications.popups:
            self.notifications.popups.clear()                   # they would lie on the panel, and it lists them anyway
        for monitor, bars in self.bars.items():
            for bar in bars:
                if hasattr(bar, "show_open"):
                    bar.show_open(name, on and (panel.monitor is None or bar.monitor is panel.monitor))

    def carry(self, on: bool):
        """An application is on its way with the pointer: every bar makes itself ready to take it."""
        if on != self.carrying:
            self.carrying = on
            for part in [*(b for bars in self.bars.values() for b in bars), *self.sides.values()]:
                part.carry(on)

    def apps_changed(self, *_):
        """Applications came or went. A package's menu entry is unpacked before its program, and an entry without its program
        does not count, so look again once things have been quiet for a moment."""
        def settled():
            self.apps_timer = 0
            ui.refresh_apps()
            ui.run_async(lambda: guard.refresh(self.settings))
            for bar in (b for bars in self.bars.values() for b in bars):
                bar.load_kept() if bar.role == "top" else bar.load_tasks()
            for side in self.sides.values():
                side.load_places()
            for name in ("launcher", "apps"):
                if name in self.panels:
                    self.panels[name].fill()
            return False
        if self.apps_timer:
            GLib.source_remove(self.apps_timer)
        self.apps_timer = GLib.timeout_add_seconds(3, settled)

    def focused_monitor(self):
        view = self.windows.views.get(self.windows.focused)
        name = next((o["name"] for o in self.windows.outputs if view and o["id"] == view.get("output-id")), None)
        return next((m for m in self.desktops if m.get_connector() == name), self.main_monitor())

    def do(self, action: str):
        s = self.settings
        if action in PANELS:
            self.toggle(action)
        elif action.startswith("volume-") or action == "mic-mute":
            self.change_volume(action)
        elif action in ("size-up", "size-down", "size-auto"):
            new = self.resize_all({"size-up": 1, "size-down": -1}.get(action, 0))
            GLib.timeout_add(700, lambda: self.osd.flash("zoom-in-symbolic", min(100, round(new / sizes.STEPS[-1] * 100)), f"{round(new * 100)} %") or False)
        elif action.startswith("brightness-"):
            here = self.focused_monitor()
            entry = next((e for e in self.lights() if e["kind"] == "backlight"), None) or next((e for e in self.lights() if here and e["id"] == here.get_connector()), None)
            if entry:
                new = max(20 if entry["kind"] == "dim" else 1, min(100, entry["level"] + (5 if action.endswith("up") else -5)))
                ui.run_async(lambda: self.set_light(entry, new))
                self.osd.flash("display-brightness-symbolic", new)
        elif action in ("apps-open", "apps-close"):       # fingers pushed up or pulled down on a touchpad
            if ("apps" in self.panels and self.panels["apps"].is_open()) != (action == "apps-open"):
                self.toggle("apps")
        elif action == "restart":                        # after an update: restart or shut down, and nothing else
            self.panel("power-menu").ask()
        elif action == "nothing-open":                   # the overview was asked for on a workspace without windows
            self.osd.flash("ashref-window-symbolic", None, "Nothing is open")
        elif action == "lock":
            subprocess.Popen(["loginctl", "lock-session"])
        elif action == "update":
            self.updates.open()
        elif action == "check-updates":
            self.updates.check()
        elif action == "logout":
            self.logout()
        elif action == "theme":
            s.set("appearance.scheme", "light" if s.get("appearance.scheme") == "dark" else "dark")
        elif action in ("assistant-setup-small", "assistant-setup-large"):      # chosen in Settings: fetch it, and show how far it is
            self.panel("assistant").fetch.begin(localai.MODELS[action.rsplit("-", 1)[1]])
            if not self.panel("assistant").is_open():
                self.toggle("assistant")
        elif action == "reminders":             # the Clock app changed the list
            self.arm_reminders()
        elif action.startswith("space-"):
            self.spaces.do(action)
        elif action == "identify":
            for n, m in enumerate(sorted(self.connected(), key=lambda m: m.get_connector() or ""), 1):
                Number(self, m, n).present()
        elif action.startswith("launch "):      # an application by its desktop id, with its limits and the focus's question
            if info := ui.find_app(action.removeprefix("launch ").removesuffix(".desktop")):
                self.launch(info)
        elif action == "clear-clipboard":       # all that is not pinned
            if "clipboard" in self.panels:
                self.panels["clipboard"].history.clear()
        elif action == "dnd":
            self.focus.toggle()
        elif action.startswith("focus-"):       # "focus-work", or "focus-work 25" for that many minutes
            name, _, minutes = action.removeprefix("focus-").partition(" ")
            focus.begin(s, name, int(minutes) if minutes.isdigit() else s.get("focus.length"))
        elif action == "record":                # a key that starts the recorder, and ends a recording
            recording.stop() if self.recorder.now else self.spawn(["ashref-app", "recorder"])
        elif action in ("screenshot", "screenshot-area"):
            self.screenshot(action.endswith("area"))
        else:
            self.log.warning("unknown action %r", action)

    def change_volume(self, action):
        kind = "source" if action == "mic-mute" else "sink"

        def work():
            a = system.audio(kind)
            if a is None:
                return None
            if action.endswith("mute"):
                system.set_mute(not a["muted"], kind)
            else:
                system.set_volume(min(100, max(0, a["volume"] + (5 if action == "volume-up" else -5))), kind)
                if a["muted"] and action == "volume-up":
                    system.set_mute(False, kind)
            return system.audio(kind)

        def done(a):
            if a is None:
                self.osd.flash("audio-volume-muted-symbolic", None, "No device")
                return
            if kind == "source":
                self.osd.flash("microphone-disabled-symbolic" if a["muted"] else "audio-input-microphone-symbolic", None, "Off" if a["muted"] else "On")
                return
            self.status.audio = a
            self.status.emit("changed")
            self.osd.flash(self.status.volume_icon(), 0 if a["muted"] else a["volume"], "Muted" if a["muted"] else None)
        ui.run_async(work, done, lambda e: self.log.warning("volume: %s", e))

    def screenshot(self, area: bool):
        folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or Path.home() / "Pictures") / "Screenshots"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / time.strftime("Screenshot %Y-%m-%d %H.%M.%S.png")

        def work():
            region = []
            if area:
                p = subprocess.run(["slurp"], capture_output=True, text=True)
                if p.returncode:
                    return False
                region = ["-g", p.stdout.strip()]
            subprocess.run(["grim", *region, str(target)], check=True, capture_output=True)
            with open(target, "rb") as f:
                subprocess.run(["wl-copy", "--type", "image/png"], stdin=f, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            return True
        ui.run_async(work, lambda ok: ok and self.notifications.post("Screenshot saved", f"{target.name}\nAlso copied to the clipboard.", str(target),
                                                                       actions=(("Edit", lambda: self.spawn(["ashref-app", "screenshot", str(target)])),)),
                     lambda e: self.notifications.post("Screenshot failed", str(e), "dialog-error-symbolic"))

    def read_clipboard(self):
        if self.settings.get("clipboard.enabled"):
            def done(found):
                panel = self.panel("clipboard")
                if found and (self.settings.get("clipboard.pictures") or not found[0].startswith("image/")) and panel.history.take(*found):
                    if panel.is_open():
                        panel.load()
                    if not self.settings.get("clipboard.told"):          # once ever: nobody finds a key they have not heard of
                        self.settings.set("clipboard.told", True)
                        self.notifications.post("Copied, and kept", "Super + V shows everything you copied, to paste it again.", "edit-paste-symbolic", actions=(("Show it", lambda: self.toggle("clipboard")),))
            ui.run_async(copied.read, done, lambda e: self.log.info("clipboard: %s", e))

    def copy(self, text: str):
        copied.write("text/plain;charset=utf-8", text.encode())

    def logout(self):
        subprocess.Popen(["ashref-session-end"])

    # -- launching: every app runs in its own systemd scope, so it outlives the shell and has its own resource accounting
    def spawn(self, argv: list[str]):
        name = "".join(c for c in Path(argv[0]).name if c.isalnum() or c in "-_") or "app"
        unit = f"app-ashref-{name}-{time.monotonic_ns()}.scope"
        try:
            subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--slice=app.slice", f"--unit={unit}", "--", *argv],
                             start_new_session=True, stdin=subprocess.DEVNULL, cwd=Path.home())
        except OSError as e:
            self.notifications.post("Couldn't start the app", str(e), "dialog-error-symbolic")

    def launch(self, info, sure: bool = False):
        if not sure and self.focus.waits(info):
            return
        line = info.get_commandline()
        if not line:
            return
        import shlex
        try:
            argv = [a.replace("%%", "%") for a in shlex.split(line) if a not in ("%f", "%F", "%u", "%U", "%i", "%c", "%k", "%d", "%D", "%n", "%N", "%v", "%m")]
        except ValueError:
            argv = []
        argv = guard.started_our_way(argv)
        # The menu learns of a new limit a moment after it was set; the limit counts at once.
        ident = info.get_id() or ""
        if argv and guard.STARTER not in argv and guard.rules_of(self.settings, ident) != guard.ALL and not (hasattr(info, "get_string") and info.get_string("X-Flatpak")):
            argv = [guard.STARTER, ident, "--", *argv]
        if hasattr(info, "get_boolean") and info.get_boolean("Terminal"):
            argv = ["ashref-app", "terminal", "--", *argv]
        if argv:
            for bars in self.bars.values():
                bars[-1].launching(info)
            self.spawn(argv)

    def open_uri(self, uri: str):
        self.spawn(["gio", "open", uri])

    def settings_page(self, page: str):
        self.spawn(["ashref-app", "settings", *([f"--page={page}"] if page else [])])


def main() -> int:
    return Shell().run([sys.argv[0]])


if __name__ == "__main__":
    sys.exit(main())
