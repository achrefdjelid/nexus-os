"""Voice Memos: record what you say, listen to it again."""
from __future__ import annotations

import datetime as dt
import sys
import time
from pathlib import Path

import cairo
import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402

from ..core.memos import Memos as Store, loudness  # noqa: E402
from ..core.recording import length  # noqa: E402
from ..core.ui import Adw, AshrefApp, Gio, GLib, Gtk, Pango, box, button, clear, label  # noqa: E402

STEP = 50                    # milliseconds between two looks at the loudness


class Wave(Gtk.DrawingArea):
    """Round bars as high as the sound was loud. `done` of them, from the left, are drawn in the accent colour."""
    def __init__(self, width: int, height: int, live: bool = False):
        super().__init__(content_width=width, content_height=height, css_classes=["accent"], valign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.bars, self.done, self.live = [], 1.0, live
        self.set_draw_func(self.draw)

    def show(self, bars, done: float = 1.0):
        self.bars, self.done = bars, done
        self.queue_draw()

    def draw(self, _a, cr, w, h):
        c, wide, gap = self.get_color(), 3.0, 2.4
        n = int(w // (wide + gap))
        bars = ([0.0] * (n - len(self.bars)) + list(self.bars[-n:])) if self.live else self.bars
        if not bars:
            return
        step = w / len(bars)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(min(wide, step * 0.6))
        for i, b in enumerate(bars):
            cr.set_source_rgba(c.red, c.green, c.blue, 1.0 if i < self.done * len(bars) else 0.32)
            half = max(0.6, b * (h / 2 - 3))
            cr.move_to((i + 0.5) * step, h / 2 - half)
            cr.line_to((i + 0.5) * step, h / 2 + half)
            cr.stroke()


class Memos(AshrefApp):
    name = "Memos"
    size = (560, 700)

    def title(self) -> str:
        return "Voice Memos"

    def build(self):
        Gst.init(None)
        music = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC) or str(Path.home() / "Music")
        self.store, self.pipe, self.path, self.levels, self.begun, self.player, self.playing, self.ticker, self.cookie = Store(Path(music) / "Voice Memos"), None, None, [], 0.0, None, None, 0, 0
        self.time, self.state = label("0:00", ("title-1", "tnum"), xalign=0.5), label("", "dim", xalign=0.5)
        self.wave = Wave(420, 90, live=True)
        self.wave.set_hexpand(True)
        self.key = Gtk.Button(child=Gtk.Image(icon_name="audio-input-microphone-symbolic", pixel_size=30), css_classes=["memo-key", "suggested-action", "circular"], halign=Gtk.Align.CENTER, tooltip_text="Record (Ctrl+R)")
        self.key.connect("clicked", lambda *_: self.press())
        top = box(self.time, self.wave, self.key, self.state, vertical=True, spacing=12, css=("card", "memo-top"))
        self.list = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        self.none = label("Nothing recorded yet", "dim", xalign=0.5, margin_top=12)
        col = box(top, self.list, self.none, vertical=True, spacing=18, margin_top=4, margin_bottom=24, margin_start=20, margin_end=20)
        head = Adw.HeaderBar()
        head.pack_end(button("folder-open-symbolic", tip="Open the folder", click=self.show_folder))
        w = self.window(Gtk.ScrolledWindow(child=Adw.Clamp(child=col, maximum_size=640), hscrollbar_policy=Gtk.PolicyType.NEVER), head)
        w.connect("close-request", lambda *_: (self.finish(), self.quiet()) and False)
        self.action("record", self.press, "<Control>r")
        self.reload()
        return w

    def do_shutdown(self):
        if getattr(self, "store", None):                       # Ctrl+Q ends the program without closing the window
            self.finish()
            self.quiet()
        AshrefApp.do_shutdown(self)

    def show_folder(self):
        self.store.folder.mkdir(parents=True, exist_ok=True)
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(self.store.folder))).launch(self.get_active_window(), None, None)

    # -- recording
    def press(self):
        self.finish() if self.pipe else self.begin()

    def begin(self):
        self.quiet()
        try:
            self.path = self.store.fresh()
            self.pipe = Gst.parse_launch(f"pulsesrc client-name=\"Voice Memos\" ! audioconvert ! audioresample ! audio/x-raw,rate=48000,channels=1 ! level interval={STEP * 1000000} ! opusenc bitrate=64000 ! oggmux ! filesink name=out")
            self.pipe.get_by_name("out").set_property("location", str(self.path))
        except (OSError, GLib.Error) as e:
            self.pipe = None
            self.error("Nothing can be recorded", e)
            return
        bus = self.pipe.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self.heard)
        self.levels, self.begun = [], time.monotonic()
        self.pipe.set_state(Gst.State.PLAYING)
        self.show_key(True)

    def show_key(self, on: bool):
        self.key.get_child().set_from_icon_name("media-playback-stop-symbolic" if on else "audio-input-microphone-symbolic")
        for css, wanted in (("destructive-action", on), ("suggested-action", not on)):
            (self.key.add_css_class if wanted else self.key.remove_css_class)(css)
        self.key.set_tooltip_text("Stop (Ctrl+R)" if on else "Record (Ctrl+R)")
        self.state.set_label("Recording" if on else "Press to record")
        if not on:
            self.time.set_label("0:00")
            self.wave.show([])
        if on and not self.cookie:                             # the computer doesn't fall asleep over it
            self.cookie = Gtk.Application.inhibit(self, self.get_active_window(), Gtk.ApplicationInhibitFlags.IDLE, "Recording a memo")
        elif not on and self.cookie:
            self.uninhibit(self.cookie)
            self.cookie = 0

    def heard(self, _bus, m):
        if m.type == Gst.MessageType.ELEMENT and m.get_structure() and m.get_structure().get_name() == "level":
            values = m.get_structure().get_value("rms")
            self.levels.append(loudness(max(values)) if values else 0.0)
            self.wave.show(self.levels[-200:])
            self.time.set_label(length(len(self.levels) * STEP / 1000))
        elif m.type == Gst.MessageType.ERROR:
            e, _more = m.parse_error()
            writing = m.src is not None and m.src.get_name() == "out"
            self.drop()
            if writing:
                self.error("The memo can't be written", e.message)
                return
            self.error("The microphone can't be used", "Is one connected, and allowed in Settings > Privacy?\n" + e.message)
        elif m.type == Gst.MessageType.EOS:
            self.kept()

    def finish(self):
        """Tell the file that this was all; it is written to the end before anything else happens."""
        if self.pipe:
            self.pipe.send_event(Gst.Event.new_eos())
            m = self.pipe.get_bus().timed_pop_filtered(3 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
            self.kept() if m and m.type == Gst.MessageType.EOS else self.drop()
        return True

    def drop(self):
        if self.pipe:
            self.pipe.get_bus().remove_signal_watch()
            self.pipe.set_state(Gst.State.NULL)
            self.pipe = None
            if self.path and self.path.exists():
                if self.path.stat().st_size == 0:
                    self.path.unlink()
                else:                                          # what was said until then
                    self.note()
            self.show_key(False)
            self.reload()

    def kept(self):
        if self.pipe:
            self.pipe.get_bus().remove_signal_watch()
            self.pipe.set_state(Gst.State.NULL)
            self.pipe = None
            self.note()
            self.show_key(False)
            self.reload()

    def note(self):
        try:
            self.store.keep(self.path, self.levels, len(self.levels) * STEP / 1000)
        except OSError as e:                                   # a full drive; the sound itself is there
            self.log.warning("memos: %s", e)

    # -- the list
    def reload(self):
        clear(self.list)
        found = self.store.list()
        self.none.set_visible(not found)
        self.list.set_visible(bool(found))
        for m in found:
            play = button("media-playback-start-symbolic", tip="Play", css=("circular",))
            play.set_valign(Gtk.Align.CENTER)
            wave = Wave(130, 34)
            wave.set_hexpand(True)
            wave.show(m["bars"], 1.0)
            under = label(f"{dt.datetime.fromtimestamp(m['time']).strftime('%-d %b, %H:%M')}   {length(m['seconds'])}", ("dim", "small", "tnum"))
            row = box(play, box(label(m["name"], "heading", ellipsize=Pango.EllipsizeMode.END, max_width_chars=24), under, vertical=True, spacing=2), wave,
                      button("document-edit-symbolic", tip="Rename", css=("flat",), click=lambda m=m: self.rename(m)), button("user-trash-symbolic", tip="Move to trash", css=("flat",), click=lambda m=m: self.trash(m)),
                      spacing=12, margin_top=10, margin_bottom=10, margin_start=12, margin_end=8)
            play.connect("clicked", lambda b, m=m, wave=wave: self.play(m, b, wave))
            self.list.append(Gtk.ListBoxRow(child=row, activatable=False))
        if not self.pipe:
            self.state.set_label("Press to record")

    def rename(self, m):
        def go(name):
            if name.strip():
                try:
                    self.quiet()
                    self.store.rename(m["path"], name)
                except OSError as e:
                    self.error("It wasn't renamed", e)
                self.reload()
        self.prompt("Rename", m["name"], "Rename", go)

    def trash(self, m):
        self.quiet()
        try:
            Gio.File.new_for_path(str(m["path"])).trash(None)
            self.toast("Moved to the trash")
        except GLib.Error as e:
            self.error("It couldn't be moved to the trash", e)
        self.reload()

    # -- listening
    def play(self, m, key, wave):
        again = self.playing and self.playing[0]["path"] == m["path"]
        self.quiet()
        if again or self.pipe:
            return
        self.player = Gst.ElementFactory.make("playbin", None)
        self.player.set_property("uri", m["path"].as_uri())
        self.player.set_property("flags", 2)                       # sound only
        self.playing = m, key, wave
        self.player.set_state(Gst.State.PLAYING)
        key.set_icon_name("media-playback-stop-symbolic")
        self.ticker = GLib.timeout_add(60, self.follow)

    def follow(self):
        if not self.player:
            return False
        m = self.player.get_bus().pop_filtered(Gst.MessageType.EOS | Gst.MessageType.ERROR)
        if m:
            self.ticker = 0
            if m.type == Gst.MessageType.ERROR:
                self.toast("This memo can't be played")
            self.quiet()
            return False
        ok, at = self.player.query_position(Gst.Format.TIME)
        there, whole = self.player.query_duration(Gst.Format.TIME)
        if ok and there and whole > 0:
            self.playing[2].show(self.playing[0]["bars"], at / whole)
        return True

    def quiet(self):
        if self.ticker:
            GLib.source_remove(self.ticker)
            self.ticker = 0
        if self.player:
            self.player.set_state(Gst.State.NULL)
            self.player = None
            m, key, wave = self.playing
            key.set_icon_name("media-playback-start-symbolic")
            wave.show(m["bars"], 1.0)
            self.playing = None
        return True


if __name__ == "__main__":
    sys.exit(Memos().run(sys.argv))
