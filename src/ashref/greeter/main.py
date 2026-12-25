"""Login screen. Runs as the unprivileged _greetd user inside cage; greetd and PAM do the authentication."""
from __future__ import annotations

import json
import pwd
import sys
import time

from pathlib import Path

from ..core import account, looks, paths, system, theme, ui
from ..core.config import ACCENTS
from ..core.log import setup
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, box, button, label
from .greetd import AuthError, Greetd

SESSION = ["/usr/bin/ashref-session"]
LOOK = Path("/var/lib/ashref/login-look.json")


def users() -> list[tuple[str, str]]:
    found = [(u.pw_name, u.pw_gecos.split(",")[0] or u.pw_name) for u in pwd.getpwall()
             if 1000 <= u.pw_uid < 60000 and not u.pw_shell.endswith(("nologin", "false"))]
    return sorted(found, key=lambda u: u[1].casefold())


def login_look() -> tuple[str, str]:
    """The template and the accent colour the login screen wears: those of the person who chose last (see ashrefd, SetLoginLook)."""
    try:
        found = json.loads(LOOK.read_text())
        look, accent = found["template"], found["accent"]
    except (OSError, ValueError, KeyError, TypeError):
        look, accent = looks.DEFAULT, ""
    look = look if look in looks.LOOKS else looks.DEFAULT
    return look, accent if accent in ACCENTS else looks.of(look).accent


class Greeter(Adw.Application):
    def __init__(self):
        super().__init__(application_id="org.ashrefos.Greeter", flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.log, self.busy = setup("ashref-greeter"), False

    def do_activate(self):
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(str(paths.SHARE / "icons"))
        look, accent = login_look()
        Gtk.Settings.get_default().set_property("gtk-icon-theme-name", looks.of(look).icons)      # our mark as this template draws it
        for css in (theme.css_variables("dark", accent, look=look), theme.cover((paths.SHARE / "css/greeter.css").read_text(), look, accent)):
            p = Gtk.CssProvider()
            p.load_from_string(css)
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.people = users()
        self.clock, self.date = label(css="g-clock", xalign=0.5), label(css="g-date", xalign=0.5)
        self.avatar = Gtk.Image(icon_name=account.LOGO, pixel_size=104, css_classes=["g-logo"])      # nobody's own picture can be read before they log in
        self.name = label(css="g-name", xalign=0.5)
        self.entry = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Password", css_classes=["g-entry"])
        self.entry.connect("activate", lambda *_: self.login())
        self.go = button("go-next-symbolic", tip="Log in", click=self.login, css=("suggested-action", "circular"))
        self.message = label(css="g-msg", xalign=0.5, wrap=True)
        self.message.set_size_request(-1, 24)
        self.picker = box(spacing=8, halign=Gtk.Align.CENTER, visible=len(self.people) > 1)
        self.toggles = []
        for i, (_u, full) in enumerate(self.people):
            b = Gtk.ToggleButton(child=box(Adw.Avatar(size=26, text=full, show_initials=True), label(full), spacing=8), css_classes=["g-user"])
            if self.toggles:
                b.set_group(self.toggles[0])
            b.connect("toggled", lambda b, i=i: b.get_active() and self.choose(i))
            self.toggles.append(b)
            self.picker.append(b)
        form = box(self.avatar, self.name, box(self.entry, self.go, spacing=8, halign=Gtk.Align.CENTER), self.message, self.picker, vertical=True, spacing=14,
                   valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER, css=("g-form",))
        top = box(self.clock, self.date, vertical=True, valign=Gtk.Align.START, halign=Gtk.Align.CENTER, margin_top=64)
        foot = box(*[button(i, tip=t, click=lambda m=m: self.power(m), css=("g-power", "circular")) for i, t, m in (
            ("weather-clear-night-symbolic", "Suspend", "Suspend"), ("system-reboot-symbolic", "Restart", "Reboot"), ("system-shutdown-symbolic", "Shut down", "PowerOff")) if system.can(m)],
            spacing=10, halign=Gtk.Align.END, valign=Gtk.Align.END, margin_end=28, margin_bottom=28)
        mark = box(Gtk.Image(icon_name="ashref-mark-symbolic", pixel_size=22), label("Ashref OS", "g-mark"), spacing=10, halign=Gtk.Align.START, valign=Gtk.Align.END, margin_start=28, margin_bottom=34)
        layers = Gtk.Overlay(child=Gtk.Picture(file=Gio.File.new_for_path(str(theme.wallpaper("dark", look))), content_fit=Gtk.ContentFit.COVER))
        for w in (box(hexpand=True, vexpand=True, css=("g-shade",)), top, form, foot, mark):
            layers.add_overlay(w)
        self.win = Gtk.ApplicationWindow(application=self, child=layers, decorated=False)
        self.win.fullscreen()
        self.win.present()
        self.tick()
        GLib.timeout_add_seconds(5, lambda: self.tick() or True)
        if self.people:
            self.choose(0)
        else:
            self.message.set_label("No user accounts exist. Start Ashref OS recovery from the boot menu.")
            self.entry.set_sensitive(False)
            self.go.set_sensitive(False)

    def tick(self):
        self.clock.set_label(time.strftime("%H:%M"))
        self.date.set_label(time.strftime("%A, %-d %B"))

    def choose(self, i: int):
        self.user, full = self.people[i]
        self.name.set_label(full)
        self.message.set_label("")
        self.entry.set_text("")
        self.entry.grab_focus()

    def power(self, method):
        ui.run_async(lambda: system.login1(method), failed=lambda e: self.message.set_label(str(e)))

    def set_busy(self, on: bool):
        self.busy = on
        for w in (self.entry, self.go, self.picker):
            w.set_sensitive(not on)

    def login(self):
        if self.busy:
            return
        self.set_busy(True)
        self.message.set_label("")
        secret, user = self.entry.get_text(), self.user

        def failed(e):
            self.set_busy(False)
            self.entry.set_text("")
            self.message.set_label(str(e) if isinstance(e, AuthError) else "The login service isn't responding.")
            # The journal gets the reason for a refusal, never what was typed.
            (self.log.error if not isinstance(e, AuthError) else self.log.warning)("login refused: %s", e)
            self.entry.grab_focus()
        ui.run_async(lambda: Greetd().login(user, secret, SESSION), lambda _r: self.quit(), failed)


if __name__ == "__main__":
    sys.exit(Greeter().run([sys.argv[0]]))
