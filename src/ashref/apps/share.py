"""Quick Share: files and text between this computer and a phone on the same network (ashref.core.share does the work)."""
from __future__ import annotations

import sys
from pathlib import Path

from ..core import paths, share, system, theme
from ..core.fileops import human_size
from ..core.ui import Adw, AshrefApp, Gdk, Gio, GLib, Gtk, Pango, box, button, clear, label, run_async


class Code(Gtk.DrawingArea):
    """The QR code: dark on white in every template, or cameras don't read it."""
    def __init__(self):
        super().__init__(content_width=220, content_height=220, halign=Gtk.Align.CENTER, css_classes=["qr"], overflow=Gtk.Overflow.HIDDEN)
        self.squares: list[list[bool]] = []
        self.update_property([Gtk.AccessibleProperty.LABEL], ["QR code with the address of Quick Share"])
        self.set_draw_func(self.draw)

    def show(self, text: str):
        self.squares = share.qr(text) if text else []
        self.set_visible(bool(self.squares))
        self.queue_draw()

    def draw(self, _a, cr, w, h):
        n = len(self.squares)
        if not n:
            return
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        one = min(w, h) // (n + 4)                        # whole pixels, so that no hair lines show between the squares
        x0, y0 = (w - one * n) // 2, (h - one * n) // 2
        cr.set_source_rgb(0.05, 0.07, 0.12)
        for y, row in enumerate(self.squares):
            for x, on in enumerate(row):
                if on:
                    cr.rectangle(x0 + x * one, y0 + y * one, one, one)
        cr.fill()


class Share(AshrefApp):
    name = "Share"
    size = (920, 640)

    def __init__(self):
        super().__init__(Gio.ApplicationFlags.HANDLES_OPEN)
        self.share = None

    def title(self) -> str:
        return "Quick Share"

    def do_open(self, files, _n, _hint):
        self.do_activate()
        self.put([Path(f.get_path()) for f in files if f.get_path()])

    def do_shutdown(self):
        """However the program is left. The firewall closes the door by itself when the connection to it ends."""
        try:
            if self.share:
                self.dead = True
                self.share.end()
        finally:
            Adw.Application.do_shutdown(self)

    def build(self):
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or str(Path.home() / "Downloads")
        self.pending, self.where, self.dead = 0, "", False
        self.asked, self.opening, self.seen, self.gone = 0, False, False, False      # questions to the firewall; whether its service was there, and went away
        self.share = share.Share(Path(folder), GLib.get_host_name(), theme.of(self.settings)["accent"], lambda: GLib.idle_add(self.soon), lambda what: GLib.idle_add(self.arrived, what),
                                 paths.DATA / "share" if self.settings.get("share.encrypt") else None)
        self.share.tidy()
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)      # held: the firewall closes the door when this connection ends
        self.code = Code()
        self.address, self.digits = label("", ("heading", "tnum"), xalign=0.5, selectable=True, wrap=True, wrap_mode=Pango.WrapMode.CHAR, justify=Gtk.Justification.CENTER), label("", ("title-1", "tnum"), xalign=0.5)
        self.state = label("", ("dim", "small"), xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        self.warns = label("The phone warns once, because this computer made its certificate itself. Choose Advanced (iPhone: Show Details), then go on to the page.", ("dim", "small"), xalign=0.5, wrap=True, max_width_chars=34, justify=Gtk.Justification.CENTER, visible=False)
        self.enter = label("", ("dim", "small"), xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        left = box(label("Point the phone's camera here", "title-4", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER), self.code, label("or open this address in its browser", ("dim", "small"), xalign=0.5), self.address,
                   self.warns, self.enter, self.digits, self.state, vertical=True, spacing=10, css=("card", "share-code"), valign=Gtk.Align.START)
        self.offers = Adw.PreferencesGroup(title="For the phone", description="Drop files on this window, or choose them")
        self.offers.set_header_suffix(box(button("edit-paste-symbolic", tip="Offer the text of the clipboard", css=("flat",), click=self.paste), add := button(label="Add files", css=("suggested-action",), click=self.pick), spacing=6))
        self.moves = Adw.PreferencesGroup(title="On the way", visible=False)
        self.got = Adw.PreferencesGroup(title="From the phone", description=f"Files are put into {Path(folder).name}")
        self.got.set_header_suffix(button("folder-open-symbolic", tip="Open the folder", css=("flat",), click=lambda: Gtk.FileLauncher.new(Gio.File.new_for_path(folder)).launch(self.get_active_window(), None, None)))
        self.rows: dict[Adw.PreferencesGroup, list] = {self.offers: [], self.moves: [], self.got: []}
        self.set_rows(self.got, [Adw.ActionRow(title="Nothing yet", css_classes=["dim"])])
        note = Adw.PreferencesGroup()
        r = Adw.ActionRow(title="For networks you trust", subtitle="Both devices must be on the same network. Nothing goes over the internet. The door closes with this window.", subtitle_lines=0)
        r.add_prefix(Gtk.Image(icon_name="security-medium-symbolic"))
        note.add(r)
        self.secret = Adw.SwitchRow(title="Encrypt on the way", active=self.settings.get("share.encrypt"))
        self.secret.add_prefix(Gtk.Image(icon_name="channel-secure-symbolic"))
        self.secret.connect("notify::active", lambda *_: self.encrypt(self.secret.get_active()))
        note.add(self.secret)
        self.explain()
        right = box(self.moves, self.offers, self.got, note, vertical=True, spacing=20, hexpand=True)
        flow = Adw.BreakpointBin(width_request=340, height_request=300)
        both = box(left, right, spacing=22, margin_top=6, margin_bottom=26, margin_start=22, margin_end=22)
        flow.set_child(Gtk.ScrolledWindow(child=both, hscrollbar_policy=Gtk.PolicyType.NEVER))
        point = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 700px"))
        point.add_setter(both, "orientation", Gtk.Orientation.VERTICAL)
        flow.add_breakpoint(point)
        w = self.window(flow, Adw.HeaderBar())
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _t, files, _x, _y: self.put([Path(f.get_path()) for f in files.get_files() if f.get_path()]) or True)
        w.add_controller(drop)
        w.connect("close-request", self.leaving)
        self.action("add", self.pick, "<Control>o")
        self.show_all()
        w.set_focus(add)                                 # not the address, which would be drawn selected
        self.begin()
        GLib.timeout_add_seconds(4, self.begin)
        Gio.bus_watch_name_on_connection(self.bus, "org.ashrefos.System1", Gio.BusNameWatcherFlags.NONE, self.service_came, self.service_went)
        return w

    def set_rows(self, group, rows):
        for r in self.rows[group]:
            group.remove(r)
        self.rows[group] = rows
        for r in rows:
            group.add(r)

    # -- the door
    def begin(self):
        """Open at the address of this computer; look again now and then, as networks come and go."""
        if self.dead:
            return False
        here = next(iter(share.addresses()), "")
        if here != self.where or here and not self.share.server:
            self.where = here
            self.asked, self.opening = self.asked + 1, False         # an answer that is still on its way is about the address before
            try:
                self.share.start(here) if here else self.share.stop()
            except OSError as e:
                self.log.warning("no server: %s", e)
                self.share.stop()
                self.where = ""
                self.state.set_label("Quick Share is open already, perhaps for another person on this computer.")
            else:
                if here:
                    self.open_door()
                else:
                    self.state.set_label("This computer is on no local network. Connect it to the Wi-Fi the phone uses.")
            self.show_code()
        elif self.share.seen and self.where and not self.opening:
            self.state.set_label("A phone is connected" if GLib.get_real_time() / 1e6 - self.share.seen < 9 else "Waiting for the phone")
        return True

    def explain(self):
        self.secret.set_subtitle_lines(0)
        self.secret.set_subtitle("Who listens in on the network reads nothing." if self.share.keep else "Off: whoever listens in on the network can read what is sent. Only for a phone that refuses the page otherwise.")

    def encrypt(self, on: bool):
        """Another address, so another QR code, and what was opened on a phone before doesn't work any more."""
        self.settings.set("share.encrypt", on)
        self.share.keep, self.where = paths.DATA / "share" if on else None, ""
        self.share.stop()
        self.explain()
        self.begin()

    def open_door(self):
        """Ask the firewall to let the phone through. Only the answer to the latest question counts."""
        self.asked, self.opening, self.gone = self.asked + 1, True, False
        turn = self.asked

        def told(text):
            if turn == self.asked and not self.dead:
                self.opening = False
                self.state.set_label(text)

        def failed(e):
            self.log.warning("the firewall stays closed: %s", e)
            told("The firewall stays closed, so the phone may not get through.")
        self.state.set_label("Opening the firewall…")
        run_async(lambda: system.ashrefd("OpenShare"), lambda _r: told("Waiting for the phone"), failed)

    def service_came(self, *_):
        """The system service closes the door when it starts, for example in the middle of an update: ask it again."""
        again, self.seen, self.gone = self.gone, True, False
        if again and self.where and not self.dead:
            self.open_door()

    def service_went(self, *_):
        self.gone = self.seen

    def show_code(self):
        self.code.show(self.share.link)
        self.address.set_label(self.share.address if self.share.keep else self.share.address.removeprefix("http://"))
        self.warns.set_visible(bool(self.share.keep and self.where))
        digits = self.share.digits
        self.enter.set_label("and enter" if digits else "Too many wrong tries. Use the QR code, or open Quick Share again.")
        self.digits.set_label(f"{digits[:3]} {digits[3:]}" if self.where and digits else "")

    def leaving(self, w):
        def close():
            self.dead = True
            w.set_visible(False)
            self.quit()                                  # do_shutdown does the rest
        if self.share.moving:
            self.confirm("Stop in the middle?", "A file is still on its way.", "Stop", close)
        else:
            close()
        return True

    # -- the lists
    def soon(self):
        if not self.pending and not self.dead:
            self.pending = GLib.timeout_add(120, self.show_all)
        return False

    def show_all(self):
        self.pending = 0
        rows = []
        for o in self.share.list():
            r = Adw.ActionRow(title=GLib.markup_escape_text(o["name"] if "size" in o else o["text"].splitlines()[0][:80]), subtitle=human_size(o["size"]) if "size" in o else "Text", title_lines=1)
            r.add_suffix(button("window-close-symbolic", tip="Take it back", css=("flat",), click=lambda i=o["id"]: self.share.withdraw(i)))
            rows.append(r)
        self.set_rows(self.offers, rows or [Adw.ActionRow(title="Nothing on offer", css_classes=["dim"])])
        rows = []
        for m in list(self.share.moving.values()):
            r = Adw.ActionRow(title=GLib.markup_escape_text(m["name"]), subtitle=("Coming in: " if m["in"] else "Going out: ") + f"{human_size(m['done'])} of {human_size(m['size'])}", title_lines=1)
            r.add_suffix(Gtk.ProgressBar(fraction=m["done"] / m["size"] if m["size"] else 0, valign=Gtk.Align.CENTER, width_request=130))
            rows.append(r)
        self.set_rows(self.moves, rows)
        self.moves.set_visible(bool(rows))
        self.show_code()
        return False

    def put(self, paths: list[Path]):
        folders = [p for p in paths if p.is_dir()]
        for p in paths:
            if not p.is_dir():
                self.share.offer(p)
        if folders:
            self.toast("A folder can't be offered as it is. Compress it in Files first")

    def pick(self):
        def done(d, result):
            try:
                self.put([Path(f.get_path()) for f in d.open_multiple_finish(result) if f.get_path()])
            except GLib.Error:
                pass
        Gtk.FileDialog(title="Files for the phone").open_multiple(self.get_active_window(), None, done)

    def paste(self):
        def done(board, result):
            try:
                text = board.read_text_finish(result)
            except GLib.Error:
                text = ""
            if text and text.strip():
                self.share.offer_text(text.strip())
            else:
                self.toast("There is no text on the clipboard")
        Gdk.Display.get_default().get_clipboard().read_text_async(None, done)

    def arrived(self, what: dict):
        if "text" in what:
            text = what["text"]
            r = Adw.ActionRow(title=GLib.markup_escape_text(text[:400]), subtitle="Text", title_lines=3)
            if text.startswith(("http://", "https://")) and len(text.split()) == 1:
                r.add_suffix(button("web-browser-symbolic", tip="Open the link", css=("flat",), click=lambda: Gtk.UriLauncher.new(text).launch(self.get_active_window(), None, None)))
            r.add_suffix(button("edit-copy-symbolic", tip="Copy", css=("flat",), click=lambda: (Gdk.Display.get_default().get_clipboard().set_content(Gdk.ContentProvider.new_for_value(text)), self.toast("Copied"))))
            title = "A text from the phone"
        else:
            path = what["path"]
            r = Adw.ActionRow(title=GLib.markup_escape_text(path.name), subtitle=human_size(what["size"]), title_lines=1)
            r.add_suffix(button("folder-open-symbolic", tip="Show it in Files", css=("flat",), click=lambda: Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).open_containing_folder(self.get_active_window(), None, None)))
            r.add_suffix(button(label="Open", css=("flat",), click=lambda: Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(self.get_active_window(), None, None)))
            title = f"“{path.name}” came from the phone"
        old = [x for x in self.rows[self.got] if not x.has_css_class("dim")][:19]
        self.set_rows(self.got, [])
        self.set_rows(self.got, [r, *old])
        w = self.get_active_window()
        if not (w and w.is_active()):
            n = Gio.Notification.new(title)
            self.send_notification(None, n)
        return False


if __name__ == "__main__":
    sys.exit(Share().run(sys.argv))
