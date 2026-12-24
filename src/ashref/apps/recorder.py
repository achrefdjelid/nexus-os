"""Screen recorder: the whole screen or a part of it, with the sound you choose (ashref.core.recording does the work)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from ..core import recording
from ..core.ui import Adw, AshrefApp, Gdk, Gio, GLib, Gtk, box, button, label, run_async


class Recorder(AshrefApp):
    name = "Recorder"
    size = (560, 720)

    def title(self) -> str:
        return "Screen Recorder"

    def build(self):
        s, self.area, self.count, self.was, self.timer, self.due = self.settings, "", 0, None, 0, False
        self.folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS) or Path.home() / "Videos") / "Recordings"
        screens = [m.get_connector() or "" for m in Gdk.Display.get_default().get_monitors()]
        names = [f"Screen {i}" if len(screens) > 1 else "The whole screen" for i in range(1, len(screens) + 1)]
        self.places = [*screens, None]
        self.what = Adw.ComboRow(title="Record", model=Gtk.StringList.new([*names, "A part of the screen"]))
        self.sound = Adw.ComboRow(title="Sound", model=Gtk.StringList.new(list(recording.SOUNDS.values())), selected=list(recording.SOUNDS).index(s.get("record.sound")))
        fastest = max((m.get_refresh_rate() / 1000 for m in Gdk.Display.get_default().get_monitors()), default=60)
        self.rates, self.qualities = recording.rates(fastest), ("small", "good", "best")
        self.rate = Adw.ComboRow(title="Frames per second", subtitle="More is smoother, and more work for the computer", model=Gtk.StringList.new([f"{r} FPS" for r in self.rates]),
                                 selected=self.rates.index(min(s.get("record.rate"), self.rates[-1])))
        self.quality = Adw.ComboRow(title="Quality", subtitle="A better picture makes a larger file", model=Gtk.StringList.new(["Small file", "Good", "Best"]), selected=self.qualities.index(s.get("record.quality")))
        self.wait = Adw.SwitchRow(title="Count to three first", active=s.get("record.wait"))
        g = Adw.PreferencesGroup()
        for r in (self.what, self.sound, self.rate, self.quality, self.wait):
            g.add(r)
        self.sign = Gtk.Image(icon_name="org.ashrefos.Recorder", pixel_size=96)
        self.head, self.text = label("", "title-1", xalign=0.5), label("", "dim", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        self.go = button(label="Start", css=("suggested-action", "pill"), click=self.press)
        self.go.set_halign(Gtk.Align.CENTER)
        films = button(label="Your recordings", css=("flat",), click=self.show_folder)
        films.set_halign(Gtk.Align.CENTER)
        col = box(self.sign, self.head, self.text, g, self.go, films, vertical=True, spacing=14, margin_top=4, margin_bottom=24, margin_start=20, margin_end=20, valign=Gtk.Align.CENTER)
        self.form = g
        w = self.window(Gtk.ScrolledWindow(child=Adw.Clamp(child=col, maximum_size=480), hscrollbar_policy=Gtk.PolicyType.NEVER), Adw.HeaderBar())
        self.show_state()
        GLib.timeout_add(500, lambda: self.show_state() or True)
        return w

    def show_folder(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(self.folder))).launch(self.get_active_window(), None, None)

    def show_state(self):
        now = recording.state()
        self.form.set_sensitive(not now and not self.count)
        if self.count:
            return
        self.go.set_label("Stop" if now else "Start")
        for css, on in (("destructive-action", bool(now)), ("suggested-action", not now)):
            (self.go.add_css_class if on else self.go.remove_css_class)(css)
        self.head.set_label(recording.length(GLib.get_real_time() / 1e6 - now["since"]) if now else "Record your screen")
        self.text.set_label("Recording. The red sign in the bar ends it, too." if now else "The film is put into Videos, in the folder Recordings.")

    def press(self):
        if self.due:                                     # a second click while the window goes away
            return
        if recording.state():
            recording.stop()
            return
        if self.count:                                   # changed their mind while it counted
            self.count = 0
            GLib.source_remove(self.timer)
            self.timer = 0
            self.show_state()
            return
        s = self.settings
        s.set("record.sound", list(recording.SOUNDS)[self.sound.get_selected()])
        s.set("record.rate", self.rates[self.rate.get_selected()])
        s.set("record.quality", self.qualities[self.quality.get_selected()])
        s.set("record.wait", self.wait.get_active())
        place = self.places[self.what.get_selected()]
        if place is None:
            w = self.get_active_window()
            w.set_visible(False)                         # it would be in the way of what is to be framed

            def done(p):
                w.present()
                if p.returncode == 0 and p.stdout.strip():
                    self.begin("", p.stdout.strip())
            GLib.timeout_add(350, lambda: run_async(lambda: subprocess.run(["slurp", "-b", "0c182766", "-c", "6db5bbff", "-w", "2"], capture_output=True, text=True), done, lambda e: (w.present(), self.error("No area was chosen", e))) and False)
        else:
            self.begin(place, "")

    def begin(self, output: str, area: str):
        self.asked = {"output": output, "area": area, "sound": self.settings.get("record.sound"), "rate": self.settings.get("record.rate"), "quality": self.settings.get("record.quality"), "folder": str(self.folder)}
        if self.settings.get("record.wait"):
            self.count = 4
            self.go.set_label("Cancel")
            self.text.set_label("Get ready")
            self.tick()
            self.form.set_sensitive(False)
            self.timer = GLib.timeout_add_seconds(1, self.tick)
        else:
            self.start()

    def tick(self):
        self.count -= 1
        if not self.count:
            self.timer = 0
            self.start()
            return False
        self.head.set_label(str(self.count))
        return True

    def start(self):
        w = self.get_active_window() or self.get_windows()[0]
        w.minimize()                                     # the window would be on the film
        self.due = True

        def go():
            self.due = False
            try:
                recording.start(self.asked)
            except (OSError, RuntimeError) as e:
                w.present()
                self.error("The recording didn't start", e)
            return False
        GLib.timeout_add(450, go)


if __name__ == "__main__":
    sys.exit(Recorder().run(sys.argv))
