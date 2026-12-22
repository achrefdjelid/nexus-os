"""Polkit authentication agent: the dialog that asks for a password before an administrative action.

The password goes straight to polkit's own setuid helper through a pipe. It is not stored or logged.
"""
from __future__ import annotations

import logging
import os
import pwd

import gi

gi.require_version("Polkit", "1.0")
gi.require_version("PolkitAgent", "1.0")
from gi.repository import Polkit, PolkitAgent  # noqa: E402

from ..core.ui import Adw, Gio, GLib, Gtk, box, button, label  # noqa: E402
from .layer import Overlay  # noqa: E402

log = logging.getLogger("nexus.polkit")


class Prompt(Overlay):
    kind = "auth"
    dim = True

    def __init__(self, shell, message: str, identities, cookie: str, finish):
        super().__init__(shell)
        self.cookie, self.finish_cb, self.session, self.done = cookie, finish, None, False
        self.handlers, self.ended, self.asked, self.queued = [], False, False, None
        users = [i for i in identities if isinstance(i, Polkit.UnixUser)]
        users.sort(key=lambda i: i.get_uid() != os.getuid())
        self.users = users
        names = [pwd.getpwuid(u.get_uid()).pw_gecos.split(",")[0] or pwd.getpwuid(u.get_uid()).pw_name for u in users]
        self.who = Gtk.DropDown.new_from_strings(names)
        self.who.set_visible(len(users) > 1)
        self.who.connect("notify::selected", lambda *_: self.begin())
        self.entry = Gtk.PasswordEntry(show_peek_icon=True, placeholder_text="Password", hexpand=True, activates_default=False)
        self.entry.connect("activate", lambda *_: self.submit())
        self.note = label(css=("small", "err"), wrap=True, xalign=0.5)
        self.ok = button(label="Authenticate", click=self.submit, css=("suggested-action",))
        self.card.append(box(Gtk.Image(icon_name="security-high-symbolic", pixel_size=36), label("Administrator access", "h2", xalign=0.5),
                             label(message, "dim", wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER, max_width_chars=42),
                             label(names[0] if len(users) == 1 else "", xalign=0.5, visible=len(users) == 1), self.who, self.entry, self.note,
                             box(button(label="Cancel", click=self.close_panel), self.ok, spacing=8, homogeneous=True), vertical=True, spacing=12, css=("pad", "roomy")))
        self.card.set_size_request(380, -1)
        self.place("center", "center")
        self.open_panel()
        if users:
            self.begin()
        else:
            GLib.idle_add(lambda: self.finish(False) and False)

    def refresh(self):
        self.entry.grab_focus()

    def begin(self):
        """Start a PAM conversation for the selected account."""
        self.drop()
        s = PolkitAgent.Session.new(self.users[self.who.get_selected() if self.who.get_visible() else 0], self.cookie)
        self.handlers = [s.connect("completed", self.completed), s.connect("request", self.request),
                         s.connect("show-error", lambda _s, t: self.note.set_label(t)), s.connect("show-info", lambda _s, t: self.note.set_label(t))]
        self.session, self.ended, self.asked = s, False, False
        self.ok.set_sensitive(False)
        s.initiate()

    def drop(self):
        """Let go of the current conversation. A conversation that already ended must not be cancelled again."""
        s, self.session = self.session, None
        if s is not None:
            for h in self.handlers:
                s.disconnect(h)
            if not self.ended:
                s.cancel()

    def request(self, session, prompt, echo_on):
        """The helper is ready for input; only now may a response be sent."""
        if session is not self.session:
            return
        self.asked = True
        text = prompt.strip().rstrip(":").strip()
        self.entry.set_property("placeholder-text", text if text and text.lower() != "password" else "Password")
        self.entry.set_sensitive(True)
        self.ok.set_sensitive(True)
        self.entry.grab_focus()
        if self.queued is not None:
            self.submit()

    def submit(self):
        text = self.entry.get_text() if self.queued is None else self.queued
        if not self.session or not self.asked:
            self.queued = text      # typed before the helper asked: send it as soon as it does
            return
        self.queued, self.asked = None, False
        self.ok.set_sensitive(False)
        self.entry.set_sensitive(False)
        self.entry.set_text("")
        self.session.response(text)

    def completed(self, session, granted):
        if session is not self.session or self.done:
            return
        self.ended = True
        if granted:
            self.finish(True)
            return
        self.note.set_label("That password isn't right. Try again.")
        GLib.idle_add(lambda: (not self.done and self.begin()) and False)   # start again outside this signal

    def finish(self, ok: bool):
        if not self.done:
            self.done = True
            self.queued = None
            self.drop()
            self.finish_cb(ok)
            self.destroy()

    def close_panel(self):
        self.finish(False)


AGENT = Gio.DBusNodeInfo.new_for_xml("""<node><interface name="org.freedesktop.PolicyKit1.AuthenticationAgent">
  <method name="BeginAuthentication">
    <arg type="s" name="action_id" direction="in"/><arg type="s" name="message" direction="in"/><arg type="s" name="icon_name" direction="in"/>
    <arg type="a{ss}" name="details" direction="in"/><arg type="s" name="cookie" direction="in"/><arg type="a(sa{sv})" name="identities" direction="in"/>
  </method>
  <method name="CancelAuthentication"><arg type="s" name="cookie" direction="in"/></method>
</interface></node>""").interfaces[0]
PATH = "/org/nexusos/PolkitAgent"
AUTHORITY = ("org.freedesktop.PolicyKit1", "/org/freedesktop/PolicyKit1/Authority", "org.freedesktop.PolicyKit1.Authority")


class Agent:
    """Speaks polkit's AuthenticationAgent D-Bus interface directly.

    (libpolkit-agent's Listener class cannot be subclassed safely from Python: the completion callback loses its
    context pointer and the process crashes. The D-Bus interface is the documented, stable contract underneath it.)
    """

    def __init__(self, shell):
        self.shell, self.prompts, self.bus, self.subject = shell, {}, None, None

    def start(self):
        try:
            session = Polkit.UnixSession.new_for_process_sync(os.getpid(), None)
            if session is None:
                raise GLib.Error("no login session")
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self.bus.register_object(PATH, AGENT, self.call, None, None)
            self.subject = ("unix-session", {"session-id": GLib.Variant("s", session.get_session_id())})
            self.bus.call_sync(*AUTHORITY, "RegisterAuthenticationAgent", GLib.Variant("((sa{sv})ss)", (self.subject, os.environ.get("LANG", "en_US.UTF-8"), PATH)),
                               None, Gio.DBusCallFlags.NONE, -1, None)
            log.info("authentication agent registered")
        except GLib.Error as e:
            log.warning("no authentication agent: %s", e.message)

    def stop(self):
        for prompt in list(self.prompts.values()):
            prompt.finish(False)
        if self.bus and self.subject:
            try:
                self.bus.call_sync(*AUTHORITY, "UnregisterAuthenticationAgent", GLib.Variant("((sa{sv})s)", (self.subject, PATH)), None, Gio.DBusCallFlags.NONE, 2000, None)
            except GLib.Error:
                pass

    def from_polkit(self, sender: str) -> bool:
        """Only the polkit daemon may ask for a password prompt. The bus lets nobody but root own its name."""
        try:
            owner = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetNameOwner",
                                       GLib.Variant("(s)", (AUTHORITY[0],)), GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
        except GLib.Error:
            return False
        return sender == owner

    def call(self, _bus, sender, _path, _iface, method, params, invocation):
        if not self.from_polkit(sender):
            log.warning("refused %s from %s: not the polkit daemon", method, sender)
            return invocation.return_dbus_error("org.freedesktop.PolicyKit1.Error.Failed", "Only polkit may use this interface")
        if method == "CancelAuthentication":
            prompt = self.prompts.get(params.unpack()[0])
            if prompt:
                prompt.finish(False)
            return invocation.return_value(None)
        _action, message, _icon, _details, cookie, identities = params.unpack()
        users = [Polkit.UnixUser.new(d["uid"]) for kind, d in identities if kind == "unix-user" and "uid" in d]

        def finish(ok):
            self.prompts.pop(cookie, None)
            if ok:
                invocation.return_value(None)
            else:
                invocation.return_dbus_error("org.freedesktop.PolicyKit1.Error.Cancelled", "Authentication was cancelled")
        if cookie in self.prompts:
            return invocation.return_dbus_error("org.freedesktop.PolicyKit1.Error.Failed", "Already authenticating")
        self.prompts[cookie] = Prompt(self.shell, message, users, cookie, finish)
