"""Media Player: video and audio playback (GStreamer) with a play queue."""
from __future__ import annotations

import sys
from pathlib import Path

from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label

SUFFIXES = {".mp4", ".mkv", ".webm", ".ogv", ".mov", ".avi", ".m4v", ".mp3", ".flac", ".ogg", ".oga", ".opus", ".wav", ".m4a", ".aac"}


def clock(us: int) -> str:
    s = max(0, us) // 1_000_000
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class Media(AshrefApp):
    name = "Media"
    size = (960, 620)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.queue: list[Gio.File] = []
        self.index, self.stream, self.seeking, self.hide_timer, self.pending = -1, None, False, 0, []

    def title(self):
        return "Media Player"

    def build(self):
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, hexpand=True, vexpand=True)
        self.art = box(Gtk.Image(icon_name="audio-x-generic-symbolic", pixel_size=96, css_classes=["dim"]), label("", "title-2", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER),
                       vertical=True, spacing=18, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.empty = Adw.StatusPage(icon_name="org.ashrefos.Media", title="Play something", description="Drop video or audio files here, or choose them.")
        self.empty.set_child(button(label="Open…", click=self.open_dialog, css=("pill", "suggested-action")))
        self.empty.get_child().set_halign(Gtk.Align.CENTER)
        self.stage = Gtk.Stack(css_classes=["stage"], vexpand=True)
        for name, child in (("empty", self.empty), ("video", self.picture), ("audio", self.art)):
            self.stage.add_named(child, name)
        self.b_play = button("media-playback-start-symbolic", tip="Play or pause (Space)", click=self.toggle, css=("circular", "suggested-action"))
        self.b_prev = button("media-skip-backward-symbolic", tip="Previous", click=lambda: self.play_index(self.index - 1), css=("flat",))
        self.b_next = button("media-skip-forward-symbolic", tip="Next", click=lambda: self.play_index(self.index + 1), css=("flat",))
        self.seek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.seek.set_hexpand(True); self.seek.set_draw_value(False)
        self.seek.connect("change-value", self.on_seek)
        self.elapsed, self.total = label("0:00", ("small", "mono")), label("0:00", ("small", "mono"))
        self.volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.05)
        self.volume.set_value(1.0); self.volume.set_size_request(96, -1); self.volume.set_draw_value(False)
        self.volume.connect("value-changed", lambda s: self.stream and self.stream.set_volume(s.get_value()))
        self.b_mute = button("audio-volume-high-symbolic", tip="Mute (M)", click=self.mute, css=("flat",))
        self.b_loop = Gtk.ToggleButton(icon_name="media-playlist-repeat-symbolic", tooltip_text="Repeat the queue", css_classes=["flat"])
        self.b_full = button("view-fullscreen-symbolic", tip="Full screen (F)", click=self.fullscreen, css=("flat",))
        self.controls = box(box(self.elapsed, self.seek, self.total, spacing=10),
                            box(self.b_prev, self.b_play, self.b_next, Gtk.Box(hexpand=True), self.b_loop, self.b_mute, self.volume, self.b_full, spacing=8),
                            vertical=True, spacing=4, margin_start=14, margin_end=14, margin_top=6, margin_bottom=10)
        self.list = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.list.connect("row-activated", lambda _l, row: self.play_index(row.get_index()))
        self.list.set_placeholder(label("The queue is empty", "dim", xalign=0.5, margin_top=24))
        side = box(label("Queue", "section", margin_start=14, margin_top=10, margin_bottom=4), Gtk.ScrolledWindow(child=self.list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER),
                   vertical=True, width_request=250)
        self.side = Gtk.Revealer(child=box(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), side), transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT)
        self.header = Adw.HeaderBar()
        self.header.pack_start(button("document-open-symbolic", label="Open", click=self.open_dialog))
        toggle = Gtk.ToggleButton(icon_name="view-list-symbolic", tooltip_text="Show the queue")
        toggle.bind_property("active", self.side, "reveal-child", 0)
        self.header.pack_end(toggle)
        self.header.pack_end(button("list-add-symbolic", tip="Add files to the queue", click=lambda: self.open_dialog(add=True)))
        w = self.window(box(box(self.stage, self.controls, vertical=True, hexpand=True), self.side), self.header)
        for name, run, keys in (("open", self.open_dialog, ["<Control>o"]), ("toggle", self.toggle, ["space", "k"]), ("back", lambda: self.jump(-10), ["Left"]),
                                ("ahead", lambda: self.jump(10), ["Right"]), ("louder", lambda: self.volume.set_value(self.volume.get_value() + 0.05), ["Up"]),
                                ("quieter", lambda: self.volume.set_value(self.volume.get_value() - 0.05), ["Down"]), ("mute", self.mute, ["m"]),
                                ("fullscreen", self.fullscreen, ["f", "F11"]), ("leave", lambda: w.is_fullscreen() and self.fullscreen(), ["Escape"]),
                                ("next", lambda: self.play_index(self.index + 1), ["n"]), ("prev", lambda: self.play_index(self.index - 1), ["p"])):
            self.action(name, run, *keys)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _t, value, *_: self.add(value.get_files(), play=not self.queue) or True)
        w.add_controller(drop)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda *_: self.wake())
        w.add_controller(motion)
        w.connect("close-request", lambda *_: self.stop() or False)
        self.sync()
        if self.pending:
            self.add(self.pending, play=True)
        return w

    def do_open(self, files, _n, _hint):
        if self.get_active_window() is None:
            self.pending = list(files)
            self.activate()
        else:
            self.queue.clear()
            self.add(list(files), play=True)
            self.get_active_window().present()

    def open_dialog(self, add=False):
        def got(paths):
            if not add:
                self.queue.clear()
            self.add([Gio.File.new_for_path(str(p)) for p in paths], play=not add or self.index < 0)
        self.pick_open(got, "Open media", patterns=("video/*", "audio/*"), multiple=True)

    def add(self, files, play=False):
        start = len(self.queue)
        for f in files:
            path = f.get_path()
            if path and Path(path).is_dir():
                self.queue += [Gio.File.new_for_path(str(p)) for p in sorted(Path(path).iterdir()) if p.suffix.lower() in SUFFIXES]
            else:
                self.queue.append(f)
        self.load_queue()
        if play and len(self.queue) > start:
            self.play_index(start)

    def load_queue(self):
        while r := self.list.get_first_child():
            self.list.remove(r)
        for n, f in enumerate(self.queue):
            row = box(Gtk.Image(icon_name="media-playback-start-symbolic" if n == self.index else "audio-x-generic-symbolic", pixel_size=14),
                      label(f.get_basename(), ellipsize=Pango.EllipsizeMode.MIDDLE, hexpand=True), spacing=8)
            self.list.append(row)

    # -- playback
    def stop(self):
        if self.stream:
            self.stream.pause()
            self.picture.set_paintable(None)
            self.stream.clear() if hasattr(self.stream, "clear") else None
            self.stream = None

    def play_index(self, index: int):
        if not self.queue:
            return
        if index >= len(self.queue):
            if not self.b_loop.get_active():
                return self.sync()
            index = 0
        if index < 0:
            index = 0
        self.stop()
        self.index = index
        f = self.queue[index]
        s = self.stream = Gtk.MediaFile.new_for_file(f)
        s.set_volume(self.volume.get_value())
        s.connect("notify::timestamp", lambda *_: self.tick())
        s.connect("notify::duration", lambda *_: self.tick())
        s.connect("notify::playing", lambda *_: self.sync())
        s.connect("notify::prepared", lambda *_: self.sync())
        s.connect("notify::ended", lambda st, _p: st.get_ended() and st is self.stream and GLib.idle_add(lambda: self.play_index(self.index + 1) and False))
        s.connect("notify::error", self.on_error)
        self.picture.set_paintable(s)
        s.play()
        self.art.get_last_child().set_label(Path(f.get_basename()).stem)
        self.load_queue()
        self.sync()

    def on_error(self, stream, _p):
        err = stream.get_error()
        if err is not None and stream is self.stream:
            name = self.queue[self.index].get_basename()
            self.stop()
            self.sync()
            self.error(f"Couldn't play {name}", err.message)

    def toggle(self):
        if self.stream is None:
            return self.play_index(max(self.index, 0)) if self.queue else self.open_dialog()
        if self.stream.get_ended():
            self.stream.seek(0)
        self.stream.set_playing(not self.stream.get_playing())

    def jump(self, seconds: int):
        s = self.stream
        if s and s.is_seekable():
            s.seek(max(0, min(s.get_duration(), s.get_timestamp() + seconds * 1_000_000)))

    def on_seek(self, _scale, _scroll, value):
        if self.stream and self.stream.is_seekable():
            self.stream.seek(int(max(0, min(value, self.stream.get_duration()))))
        return False

    def mute(self):
        if self.stream:
            self.stream.set_muted(not self.stream.get_muted())
            self.sync()

    def tick(self):
        s = self.stream
        if s is None:
            return
        self.seek.set_range(0, max(1, s.get_duration()))
        self.seek.set_value(s.get_timestamp())
        self.elapsed.set_label(clock(s.get_timestamp())); self.total.set_label(clock(s.get_duration()))

    def sync(self):
        s = self.stream
        playing = bool(s and s.get_playing())
        self.b_play.set_icon_name("media-playback-pause-symbolic" if playing else "media-playback-start-symbolic")
        self.stage.set_visible_child_name("empty" if s is None else "video" if s.has_video() or not s.is_prepared() else "audio")
        self.b_prev.set_sensitive(self.index > 0); self.b_next.set_sensitive(0 <= self.index < len(self.queue) - 1)
        self.seek.set_sensitive(bool(s)); self.b_mute.set_icon_name("audio-volume-muted-symbolic" if s and s.get_muted() else "audio-volume-high-symbolic")
        w = self.get_active_window()
        if w:
            w.set_title(self.queue[self.index].get_basename() if s and 0 <= self.index < len(self.queue) else "Media Player")
        self.inhibit(playing and bool(s and s.has_video()))

    def inhibit(self, on: bool):
        """Keep the screen awake while a video plays."""
        cookie = getattr(self, "cookie", 0)
        if on and not cookie:
            self.cookie = Gtk.Application.inhibit(self, self.get_active_window(), Gtk.ApplicationInhibitFlags.IDLE, "Playing a video")
        elif not on and cookie:
            self.uninhibit(cookie); self.cookie = 0

    def fullscreen(self):
        w = self.get_active_window()
        full = not w.is_fullscreen()
        w.fullscreen() if full else w.unfullscreen()
        self.header.set_visible(not full)
        self.side.set_visible(not full)
        self.wake()

    def wake(self):
        """In full screen, show the controls while the pointer moves and hide them afterwards."""
        self.controls.set_visible(True)
        if self.hide_timer:
            GLib.source_remove(self.hide_timer); self.hide_timer = 0
        w = self.get_active_window()
        if w and w.is_fullscreen():
            def hide():
                self.hide_timer = 0
                if w.is_fullscreen() and self.stream and self.stream.get_playing():
                    self.controls.set_visible(False)
                return False
            self.hide_timer = GLib.timeout_add(2500, hide)


def main() -> int:
    return Media().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
