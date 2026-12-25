"""Settings pages for the system itself: accounts, security, applications, services, updates, backup, about.

Anything that changes the system goes through the `ashrefd` service or another D-Bus service that asks polkit,
so this app never runs as root and every privileged change is checked, prompted for and written to the audit log.
"""
from __future__ import annotations

import datetime as dt
import grp
import json
import os
import pwd
import subprocess
from pathlib import Path

from ..core import autologin, fileops, glprobe, openers, paths, security, system, updates, validate
from ..core.backup import Backup, BackupError
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, box, button, label, run_async
from .widgets import Page, Rows, action, choice_row, info, note, secret_entry


# ------------------------------------------------------------------------------------------------------------- users
def accounts() -> list[pwd.struct_passwd]:
    return sorted((u for u in pwd.getpwall() if 1000 <= u.pw_uid < 60000 and not u.pw_shell.endswith(("nologin", "false"))), key=lambda u: u.pw_uid)


def admins() -> set[str]:
    try:
        return set(grp.getgrnam("sudo").gr_mem)
    except KeyError:
        return set()


class Users(Page):
    def build(self):
        self.rows = Rows(self.group("Accounts", suffix=button("list-add-symbolic", label="Add", click=self.add_user, css=("flat",))))
        g = self.group("Signing in")
        self.auto = Adw.ComboRow(title="Log in automatically", subtitle="Skips the login screen when the computer starts. Locking the screen and "
                                 "administrator prompts still ask for the password.")
        self.auto.connect("notify::selected", self.set_automatic)
        g.add(self.auto)
        note(g, "Passwords", "Stored as salted yescrypt hashes in /etc/shadow, which only the system can read. Ashref OS has no password hints.",
             "dialog-password-symbolic")

    def shown(self):
        me, adm = os.getuid(), admins()
        rows = []
        for u in accounts():
            name = u.pw_gecos.split(",")[0] or u.pw_name
            exp = Adw.ExpanderRow(title=GLib.markup_escape_text(name), subtitle=f"{u.pw_name} · {'Administrator' if u.pw_name in adm else 'Standard'}" + (" · you" if u.pw_uid == me else ""))
            exp.add_prefix(Adw.Avatar(size=36, text=name, show_initials=True))
            row = Adw.ActionRow(title="Password")
            b = button(label="Change…", click=lambda u=u: self.change_password(u)); b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
            exp.add_row(row)
            sw = Adw.SwitchRow(title="Administrator", subtitle="May install software and change system settings after entering a password", active=u.pw_name in adm)
            sw.connect("notify::active", lambda r, _p, u=u: r.get_active() != (u.pw_name in admins()) and
                       self.run(lambda: system.ashrefd("SetAdministrator", "sb", u.pw_name, r.get_active()), what="Couldn't change the account", after=self.shown))
            exp.add_row(sw)
            if u.pw_uid != me:
                row = Adw.ActionRow(title="Remove this account")
                b = button(label="Remove…", click=lambda u=u: self.remove(u), css=("destructive-action",)); b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
                exp.add_row(row)
            rows.append(exp)
        self.rows.set(rows or [Adw.ActionRow(title="No accounts were found")])
        self.names = [""] + [u.pw_name for u in accounts()]
        chosen = autologin.current()
        self.loading = True
        self.auto.set_model(Gtk.StringList.new(["Nobody"] + self.names[1:]))
        self.auto.set_selected(self.names.index(chosen) if chosen in self.names else 0)
        self.loading = False

    def set_automatic(self, row, _p):
        if getattr(self, "loading", True) or row.get_selected() >= len(self.names):
            return
        name = self.names[row.get_selected()]
        if name != autologin.current():
            self.run(lambda: system.ashrefd("SetAutomaticLogin", "s", name), what="Couldn't change automatic login", after=self.shown,
                     done=lambda _r: self.app.toast(f"{name} will be logged in automatically" if name else "The login screen will always be shown"))

    def form(self, heading: str, fields: list[tuple[str, Gtk.Widget]], verb: str, run, body: str = "", destructive: bool = False):
        g = Adw.PreferencesGroup()
        for title, w in fields:
            if isinstance(w, (Adw.EntryRow, Adw.PasswordEntryRow, Adw.SwitchRow)):
                g.add(w)
            else:
                row = Adw.ActionRow(title=title); row.add_suffix(w); g.add(row)
        d = Adw.AlertDialog(heading=heading, body=body, extra_child=g, close_response="cancel", default_response="go")
        d.add_response("cancel", "Cancel"); d.add_response("go", verb)
        d.set_response_appearance("go", Adw.ResponseAppearance.DESTRUCTIVE if destructive else Adw.ResponseAppearance.SUGGESTED)
        if destructive:
            d.set_default_response("cancel")
        d.connect("response", lambda _d, r: r == "go" and run())
        d.present(self.app.get_active_window())

    def add_user(self):
        full, name = Adw.EntryRow(title="Full name"), Adw.EntryRow(title="User name")
        pw1, pw2 = Adw.PasswordEntryRow(title="Password (8 or more characters)"), Adw.PasswordEntryRow(title="Password again")
        admin = Adw.SwitchRow(title="Administrator")
        def suggest(*_):
            if not name.get_text() or name.get_text() == getattr(suggest, "last", ""):
                suggest.last = "".join(c for c in full.get_text().split(" ")[0].lower() if c.isascii() and c.isalnum())[:30]
                name.set_text(suggest.last)
        full.connect("changed", suggest)
        def go():
            try:
                validate.username(name.get_text()); validate.full_name(full.get_text()); validate.password(pw1.get_text(), name.get_text())
                if pw1.get_text() != pw2.get_text():
                    raise ValueError("The two passwords are different.")
            except ValueError as e:
                return self.app.error("The account wasn't created", e)
            n, f, p, a = name.get_text(), full.get_text(), pw1.get_text(), admin.get_active()
            self.run(lambda: system.ashrefd("CreateUser", "sssb", n, f, p, a), lambda _r: self.app.toast(f"Created the account {n}"), "The account wasn't created", after=self.shown)
        self.form("Add an account", [("", full), ("", name), ("", pw1), ("", pw2), ("", admin)], "Create", go)

    def change_password(self, u):
        pw1, pw2 = Adw.PasswordEntryRow(title="New password"), Adw.PasswordEntryRow(title="New password again")
        def go():
            try:
                validate.password(pw1.get_text(), u.pw_name)
                if pw1.get_text() != pw2.get_text():
                    raise ValueError("The two passwords are different.")
            except ValueError as e:
                return self.app.error("The password wasn't changed", e)
            p = pw1.get_text()
            self.run(lambda: system.ashrefd("SetPassword", "ss", u.pw_name, p), lambda _r: self.app.toast("Password changed"), "The password wasn't changed")
        self.form(f"New password for {u.pw_name}", [("", pw1), ("", pw2)], "Change", go,
                  "At least 8 characters. " + ("You will be asked for your current password." if u.pw_uid == os.getuid()
                                               else "You will be asked for an administrator's password."))

    def remove(self, u):
        files = Adw.SwitchRow(title="Also delete their files", subtitle=u.pw_dir)
        self.form(f"Remove {u.pw_name}?", [("", files)], "Remove",
                  lambda: self.run(lambda: system.ashrefd("DeleteUser", "sb", u.pw_name, files.get_active()), lambda _r: self.app.toast(f"Removed {u.pw_name}"), "The account wasn't removed",
                                   after=self.shown), "The account can no longer sign in. This can't be undone.", destructive=True)


# ---------------------------------------------------------------------------------------------------------- security
class Security(Page):
    MARKS = {security.GOOD: "✓", security.ATTENTION: "!", security.INFO: "i"}

    def build(self):
        self.state = self.group("Security check", "Read from this computer each time the page opens. A line that needs attention says what is missing.")
        self.overall = Adw.ActionRow(title="Checking…")
        self.state.add(self.overall)
        self.found = Rows(self.state)
        self.fw = Adw.SwitchRow(title="Firewall", subtitle="Blocks incoming connections except the ones allowed below. Outgoing connections are not limited.")
        self.fw.connect("notify::active", self.toggle)
        g = self.group("Firewall", suffix=button("list-add-symbolic", label="Add rule", click=self.add_rule, css=("flat",)))
        g.add(self.fw)
        self.rules = Rows(g)
        g = self.group("Password")
        self.ask = Adw.SwitchRow(title="Ask for the password before changes", title_lines=0, subtitle_lines=0,
                                 subtitle="Updates, software, firewall, network and clock. Accounts, passwords and programs that run as root always ask.")
        self.ask.connect("notify::active", self.toggle_ask)
        g.add(self.ask)
        action(g, "Lock and sleep", "When the screen locks and when the computer sleeps", "Power", lambda: self.app.open_page("power"))
        g = self.group("Always in place")
        info(g, "Web content", "Runs in WebKit's sandbox (bubblewrap), separated from your files", False)
        info(g, "Software sources", "Packages are installed only when their signature matches the keys of their archive", False)
        g = self.group("Audit log", "Every administrative change made through Ashref OS, with who asked for it and whether it was allowed. Passwords are never recorded.")
        action(g, "Recent entries", "/var/log/ashref/audit.log", "Show", self.show_audit)
        self.loading = False

    def shown(self):
        self.loading = True
        self.ask.set_active(security.asks())
        self.loading = False

        def got(fw):
            self.loading = True
            self.fw.set_active(fw["enabled"])
            rows = []
            for r in fw["rules"]:
                row = Adw.ActionRow(title=f"{r['action'].capitalize()} port {r['port']}/{r['proto']}", subtitle="Incoming")
                b = button("user-trash-symbolic", tip="Delete this rule", css=("flat",), click=lambda r=r: self.run(
                    lambda: system.ashrefd("DeleteFirewallRule", "iss", int(r["port"]), r["proto"], r["action"]), what="The rule wasn't deleted", after=self.shown))
                b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
                rows.append(row)
            self.rules.set(rows or [Adw.ActionRow(title="No extra rules", subtitle="All incoming connections are blocked while the firewall is on")])
            self.loading = False
        run_async(system.firewall, got, lambda e: self.rules.set([Adw.ActionRow(title="The firewall state isn't available", subtitle=str(e))]))
        lock_after = self.settings.get("power.lock_after")

        def read():
            try:
                firewall = system.firewall()
            except Exception:           # the reading then says that the firewall state isn't available
                firewall = None
            return security.checks(lock_after, firewall)

        def show(found):
            good, attention = security.summary(found)
            self.overall.set_title("Nothing needs attention" if not attention else f"{attention} line{'' if attention == 1 else 's'} below need{'s' if attention == 1 else ''} attention")
            self.overall.set_subtitle(f"{good} protections in place")
            self.overall.remove_css_class("property")
            rows = []
            for c in found:
                row = Adw.ActionRow(title=GLib.markup_escape_text(c.title), subtitle=GLib.markup_escape_text(c.text), css_classes=["property"], subtitle_selectable=True)
                row.add_prefix(Gtk.Label(label=self.MARKS[c.state], css_classes=["nx-state", c.state], valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER))
                rows.append(row)
            self.found.set(rows)
        run_async(read, show)

    def toggle(self, row, _p):
        if not self.loading:
            on = row.get_active()
            self.run(lambda: system.ashrefd("SetFirewallEnabled", "b", on), what="The firewall wasn't changed", after=self.shown)

    def toggle_ask(self, row, _p):
        if not self.loading:
            on = row.get_active()
            self.run(lambda: system.ashrefd("SetAskPassword", "b", on), what="The setting wasn't changed", after=self.shown)

    def add_rule(self):
        port = Gtk.SpinButton.new_with_range(1, 65535, 1); port.set_value(22); port.set_valign(Gtk.Align.CENTER)
        proto, act = choice_row("Protocol", ["TCP", "UDP"]), choice_row("Action", ["Allow", "Deny"])
        g = Adw.PreferencesGroup()
        row = Adw.ActionRow(title="Port"); row.add_suffix(port); g.add(row); g.add(proto); g.add(act)
        d = Adw.AlertDialog(heading="Add a firewall rule", body="Applies to incoming connections on every network.", extra_child=g, close_response="cancel", default_response="go")
        d.add_response("cancel", "Cancel"); d.add_response("go", "Add")
        d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        def go(_d, r):
            if r == "go":
                args = (int(port.get_value()), ["tcp", "udp"][proto.get_selected()], ["allow", "deny"][act.get_selected()])
                self.run(lambda: system.ashrefd("AddFirewallRule", "iss", *args), what="The rule wasn't added", after=self.shown)
        d.connect("response", go)
        d.present(self.app.get_active_window())

    def show_audit(self):
        def got(text):
            entries = json.loads(text)
            lines = [f"{e['time'][:19].replace('T', ' ')}  {e['user']:<10} {e['action']:<22} {e['result']:<8} {json.dumps(e.get('detail', {}), ensure_ascii=False)}" for e in reversed(entries)]
            view = Gtk.TextView(editable=False, monospace=True, cursor_visible=False, top_margin=10, left_margin=12, right_margin=12, bottom_margin=10)
            view.get_buffer().set_text("\n".join(lines) or "Nothing has been recorded yet.")
            d = Adw.Dialog(title="Audit log", content_width=860, content_height=520)
            tv = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=view))
            tv.add_top_bar(Adw.HeaderBar())
            d.set_child(tv)
            d.present(self.app.get_active_window())
        self.run(lambda: system.ashrefd("GetAuditLog", "i", 300), got, "The audit log couldn't be read")


# -------------------------------------------------------------------------------------------------------------- apps
DEFAULTS = [("Web browser", "x-scheme-handler/https", ["x-scheme-handler/http", "text/html"]), ("Text", "text/plain", ["text/x-log"]), ("Source code", "text/x-csrc", list(openers.CODE)),
            ("PDF documents", "application/pdf", []), ("Images", "image/jpeg", ["image/png", "image/webp", "image/gif"]),
            ("Video", "video/mp4", ["video/webm", "video/x-matroska"]), ("Music", "audio/mpeg", ["audio/flac", "audio/ogg"]), ("Files", "inode/directory", []),
            ("Archives", "application/zip", ["application/x-tar", "application/x-7z-compressed"])]
AUTOSTART = paths.CONFIG.parent / "autostart"


class Apps(Page):
    def build(self):
        g = self.group("Default applications", "Which app opens each kind of file or link")
        for title, mime, also in DEFAULTS:
            apps = openers.suitable(mime)
            if not apps:
                continue
            row = choice_row(title, [a.get_display_name() for a in apps])
            current = Gio.AppInfo.get_default_for_type(mime, False)
            ids = [a.get_id() for a in apps]
            if current and current.get_id() in ids:
                row.set_selected(ids.index(current.get_id()))
            def chosen(r, _p, apps=apps, mime=mime, also=also):
                try:
                    openers.always(apps[r.get_selected()], mime, *also)
                except GLib.Error as e:
                    self.app.error("Couldn't change the default", e)
            row.connect("notify::selected", chosen)
            g.add(row)
        self.startup = Rows(self.group("Startup applications", "Started each time you sign in", suffix=button("list-add-symbolic", label="Add", click=self.add_startup, css=("flat",))))
        g = self.group("Installed software")
        action(g, "Install, update or remove applications", "Opens the Store", "Open Store", lambda: subprocess.Popen(["ashref-app", "store"]))

    def entries(self):
        out = []
        for f in sorted(AUTOSTART.glob("*.desktop")) if AUTOSTART.is_dir() else []:
            kf = GLib.KeyFile()
            try:
                kf.load_from_file(str(f), GLib.KeyFileFlags.KEEP_COMMENTS)
                name = kf.get_locale_string("Desktop Entry", "Name", None)
            except GLib.Error:
                continue
            try:
                hidden = kf.get_boolean("Desktop Entry", "Hidden")
            except GLib.Error:   # the key is absent
                hidden = False
            out.append((f, kf, name, not hidden))
        return out

    def shown(self):
        rows = []
        for f, kf, name, on in self.entries():
            row = Adw.SwitchRow(title=GLib.markup_escape_text(name), subtitle=GLib.markup_escape_text(kf.get_string("Desktop Entry", "Exec")), active=on)
            def toggled(r, _p, f=f, kf=kf):
                kf.set_boolean("Desktop Entry", "Hidden", not r.get_active())
                kf.save_to_file(str(f))
            row.connect("notify::active", toggled)
            b = button("user-trash-symbolic", tip="Remove", css=("flat",), click=lambda f=f: (f.unlink(missing_ok=True), self.shown()))
            b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
            rows.append(row)
        self.startup.set(rows or [Adw.ActionRow(title="Nothing starts automatically", subtitle="Apart from the desktop itself")])

    def add_startup(self):
        listbox = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        d = Adw.Dialog(title="Start at sign-in", content_width=460, content_height=560)
        have = {f.name for f, *_ in self.entries()}
        for a in sorted((a for a in Gio.AppInfo.get_all() if a.should_show() and a.get_id() not in have), key=lambda a: a.get_display_name().casefold()):
            row = Adw.ActionRow(title=GLib.markup_escape_text(a.get_display_name()), activatable=True)
            if a.get_icon():
                row.add_prefix(Gtk.Image(gicon=a.get_icon(), pixel_size=28))
            def pick(_r, a=a):
                AUTOSTART.mkdir(parents=True, exist_ok=True)
                kf = GLib.KeyFile()
                kf.set_string("Desktop Entry", "Type", "Application"); kf.set_string("Desktop Entry", "Name", a.get_display_name())
                kf.set_string("Desktop Entry", "Exec", a.get_commandline() or a.get_executable())
                kf.save_to_file(str(AUTOSTART / a.get_id()))
                d.close(); self.shown()
            row.connect("activated", pick)
            listbox.append(row)
        tv = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box(listbox, margin_top=6, margin_bottom=16, margin_start=16, margin_end=16, vertical=True), hscrollbar_policy=Gtk.PolicyType.NEVER))
        tv.add_top_bar(Adw.HeaderBar())
        d.set_child(tv)
        d.present(self.app.get_active_window())


# ---------------------------------------------------------------------------------------------------------- services
SD = ("org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager")
# Stopping one of these ends the session or leaves the system unable to authorise anything, so they get no button.
ESSENTIAL = ("dbus.service", "dbus-broker.service", "greetd.service", "polkit.service", "ashrefd.service", "systemd-logind.service", "systemd-journald.service",
             "systemd-udevd.service", "user@", "ashref-shell.service", "pipewire.service", "wireplumber.service")


class Services(Page):
    def build(self):
        self.scope = choice_row("Show", ["System services", "My session's services"])
        self.scope.connect("notify::selected", lambda *_: self.shown())
        self.only_running = Adw.SwitchRow(title="Only running", active=True)
        self.only_running.connect("notify::active", lambda *_: self.shown())
        g = self.group("Background services", "Programs without a window that the system keeps running. Stopping one the system needs can break things until the next restart.")
        g.add(self.scope); g.add(self.only_running)
        self.rows = Rows(self.group())

    def user(self) -> bool:
        return self.scope.get_selected() == 1

    def shown(self):
        user = self.user()
        def work():
            units = system.call(*SD, "ListUnits", reply="(a(ssssssouso))", session=user, timeout=8000)
            files = dict((Path(p).name, state) for p, state in system.call(*SD, "ListUnitFiles", reply="(a(ss))", session=user, timeout=8000))
            return [(u[0], u[1], u[3], u[4], files.get(u[0], "")) for u in units if u[0].endswith(".service")]
        def got(units):
            rows = []
            for name, desc, active, sub, enabled in sorted(units, key=lambda u: (u[1] or u[0]).casefold()):
                running = active == "active" and sub == "running"
                if self.only_running.get_active() and not running:
                    continue
                row = Adw.ActionRow(title=GLib.markup_escape_text(desc or name), subtitle=f"{name} · {sub}" + (f" · {enabled} at start" if enabled in ("enabled", "disabled") else ""))
                row.add_prefix(Gtk.Image(icon_name="media-playback-start-symbolic" if running else "dialog-warning-symbolic" if active == "failed" else "media-playback-stop-symbolic"))
                essential = name.startswith(ESSENTIAL)
                if essential:
                    row.add_suffix(label("Required", ("dim", "small")))
                else:
                    b = button(label="Stop" if running else "Start", click=lambda name=name, running=running: self.unit("StopUnit" if running else "StartUnit", name))
                    b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
                if enabled in ("enabled", "disabled") and not essential:
                    sw = Gtk.Switch(active=enabled == "enabled", valign=Gtk.Align.CENTER, tooltip_text="Start automatically")
                    sw.connect("notify::active", lambda s, _p, name=name: self.enable(name, s.get_active()))
                    row.add_suffix(sw)
                rows.append(row)
            self.rows.set(rows[:150] or [Adw.ActionRow(title="Nothing to show")])
        run_async(work, got, lambda e: self.rows.set([Adw.ActionRow(title="The service list isn't available", subtitle=str(e))]))

    def unit(self, method: str, name: str):
        user = self.user()
        self.run(lambda: system.call(*SD, method, "ss", name, "replace", session=user, timeout=60000), what=f"Couldn't {'stop' if method == 'StopUnit' else 'start'} {name}",
                 after=lambda: GLib.timeout_add(700, lambda: self.shown() and False))

    def enable(self, name: str, on: bool):
        user = self.user()
        def work():
            if on:
                system.call(*SD, "EnableUnitFiles", "asbb", [name], False, True, session=user, timeout=60000)
            else:
                system.call(*SD, "DisableUnitFiles", "asb", [name], False, session=user, timeout=60000)
            system.call(*SD, "Reload", session=user, timeout=60000)
        self.run(work, what=f"Couldn't change {name}", after=self.shown)


# ----------------------------------------------------------------------------------------------------------- updates
class Updates(Page):
    def build(self):
        self.timer, self.running, self.problem = 0, "", ""
        g = self.group("New versions of Ashref OS")
        self.offer = Adw.ActionRow(title="Looking…", title_lines=0, subtitle_lines=0)
        self.offer.add_prefix(Gtk.Image(icon_name="software-update-available-symbolic", pixel_size=32, margin_top=8, margin_bottom=8))
        self.act = Gtk.Button(valign=Gtk.Align.CENTER, visible=False)
        self.act.connect("clicked", lambda *_: self.step())
        self.offer.add_suffix(self.act)
        g.add(self.offer)
        # How far the download and the installation are. While nothing can be measured yet the bar swings to and fro.
        self.bar = Gtk.ProgressBar(hexpand=True, css_classes=["update-bar"])
        self.stage, self.percent = label("", "heading", hexpand=True), label("", ("heading", "tnum"))
        self.meter = Adw.PreferencesRow(activatable=False, visible=False, title="Progress",
                                        child=box(box(self.stage, self.percent), self.bar, vertical=True, spacing=9, margin_top=14, margin_bottom=16, margin_start=16, margin_end=16))
        g.add(self.meter)
        self.moving, self.checking, self.goal = 0, False, 0.0
        self.versions = Adw.SwitchRow(title="Install new versions automatically", subtitle="When off, you are told about them and choose when to install")
        self.versions.connect("notify::active", self.toggle_versions)
        g.add(self.versions)
        g = self.group("Updates", "Debian's packages come from the signed Debian archive, Ashref OS's own from the Ashref OS update channel.")
        self.auto = Adw.SwitchRow(title="Check for updates and install security updates automatically", subtitle="Security updates once a day, new versions of Ashref OS every hour", title_lines=0)
        self.auto.connect("notify::active", self.toggle)
        g.add(self.auto)
        self.last = info(g, "Last checked", "…", False)
        action(g, "Updates for other software", "The Store lists and installs them", "Open Store", lambda: subprocess.Popen(["ashref-app", "store"]))
        g = self.group("Where Ashref OS comes from")
        self.version = info(g, "Installed version", "…", False)
        self.channel = info(g, "Update channel", "…")
        self.key = info(g, "Signed by", "…")
        g = self.group("Repair and recovery")
        action(g, "Repair packages", "Finishes interrupted installations and fixes broken dependencies", "Repair", self.repair)
        action(g, "Reset desktop settings", "Returns the look and behaviour of your desktop to the defaults. Files and apps are not touched.", "Reset…", self.reset, ("destructive-action",))
        note(g, "If the desktop doesn't start", "Choose “Ashref OS recovery” in the boot menu, or press Ctrl + Alt + F2, sign in and run “sudo ashref-recovery”. "
             "It can repair packages, reset settings, set a new password and rebuild the boot files.", "dialog-information-symbolic")
        self.loading = False

    # -- the row about the newest version: what it says, and what its button does next
    def look(self):
        def work():
            try:        # the version the desktop was started from: an update is in use only after signing in again
                running = json.loads(system.call("org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell", "State", session=True, timeout=5000)).get("version", "")
            except (system.SystemProblem, ValueError):
                running = ""
            return updates.status(), running
        run_async(work, lambda r: self.show(*r), lambda e: self.offer.set_title(str(e)))

    def show(self, now: dict, running: str):
        new, have, busy = now["available"], now["installed"] or "Unknown", now["installing"]
        waiting = bool(running and running != have)
        when = dt.datetime.fromtimestamp(now["checked"]).strftime("%-d %B, %H:%M") if now["checked"] else ""
        failed = now["install_error"] if new and not busy else ""
        self.want, button = "", ""
        if busy:
            title, text = f"Installing Ashref OS {new or ''}…".replace(" …", "…"), "You can keep working. Please don't switch the computer off."
        elif waiting:
            title, text = f"Ashref OS {have} is installed", f"This desktop still runs {running}. Sign out and in again, or restart, to start using the new version."
            self.want, button = "finish", "Sign out or restart…"
        elif new and now["live"]:
            title = f"Ashref OS {new} is available"
            text = f"You are using Ashref OS {have} from a USB stick or disc, which can't be updated. Write the new image to it, or install Ashref OS on a drive: an installed system updates itself."
        elif new:
            title, text = f"Ashref OS {new} is available", (f"The installation didn't finish: {failed}" if failed else now["news"] or f"You have {have}.")
            self.want, button = "install", "Try again" if failed else "Install"
        elif not now["channel"]:
            title, text = f"Ashref OS {have}", "This copy was built without an update channel. New versions are installed by hand."
        else:
            title = "Ashref OS is up to date" if when else f"Ashref OS {have}"
            text = f"Version {have}. " + (f"Last checked {when}." if when else "Not checked for a new version yet.")
            self.want, button = "check", "Check now"
        if self.problem and self.want == "check":
            text = self.problem
        self.offer.set_title(GLib.markup_escape_text(title)); self.offer.set_subtitle(GLib.markup_escape_text(text))
        self.busy = busy
        self.measure(busy)
        self.act.set_visible(bool(button)); self.act.set_label(button); self.act.set_sensitive(True)
        self.act.set_css_classes(["suggested-action"] if self.want in ("install", "finish") else [])
        self.loading = True; self.versions.set_active(now["automatic"]); self.loading = False
        self.versions.set_visible(now["channel"] and not now["live"])
        self.version.set_subtitle(have)
        if busy and not self.timer:
            self.timer = GLib.timeout_add(1500, self.again)

    def measure(self, on: bool):
        """Show the bar and keep it moving, or put it away."""
        self.meter.set_visible(on or self.checking)
        if (on or self.checking) and not self.moving:
            self.bar.set_fraction(0)
            self.moving = GLib.timeout_add(40, self.move)

    def move(self) -> bool:
        if not self.meter.get_visible():
            self.moving = 0
            return False
        found = None if self.checking else updates.progress()
        if found is None:                                # APT is still reading lists, or the channel is being asked
            self.stage.set_label("Checking for a new version…" if self.checking else "Preparing…")
            self.percent.set_label("")
            self.bar.set_pulse_step(0.02)
            self.bar.pulse()
            return True
        self.stage.set_label("Downloading" if found["stage"] == "download" else "Installing")
        goal, at = found["percent"] / 100, self.bar.get_fraction()
        self.bar.set_fraction(goal if at > goal or goal - at < 0.002 else at + (goal - at) * 0.15)
        self.percent.set_label(f"{found['percent']:.0f}%")
        return True

    def again(self):
        self.timer = 0
        self.look()
        return False

    def step(self):
        """The button of the row: check, then install, then sign out."""
        self.act.set_sensitive(False)
        self.problem = ""
        if self.want == "check":
            def bad(e):
                self.problem, self.checking = str(e), False
                self.look()

            def good(_r):
                self.checking = False
                self.look()
            self.checking = True
            self.measure(True)
            run_async(lambda: system.ashrefd("CheckForUpdates"), good, bad)
        elif self.want == "install":
            self.run(lambda: system.ashrefd("InstallUpdate"), what="The update didn't start", after=self.look)
        else:
            self.run(lambda: system.call("org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell", "Do", "s", "power-menu", session=True), after=self.look)

    def toggle_versions(self, row, _p):
        if not self.loading:
            on = row.get_active()
            self.run(lambda: system.ashrefd("SetAutomaticVersions", "b", on), what="The setting wasn't changed", after=self.look)

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.moving:
            GLib.source_remove(self.moving)
            self.moving = 0

    def shown(self):
        self.look()
        def got(on):
            self.loading = True; self.auto.set_active(bool(on)); self.loading = False
            self.versions.set_sensitive(bool(on))      # the daily job does both
        run_async(lambda: system.ashrefd("GetAutomaticUpdates"), got, lambda e: self.auto.set_subtitle(str(e)))
        stamps = [Path(p) for p in ("/var/lib/apt/periodic/update-success-stamp", "/var/lib/apt/lists/partial", "/var/cache/apt/pkgcache.bin")]
        ch = updates.channel()
        self.channel.set_subtitle(ch["url"] if ch else "None: this image was built without one. Ashref OS's own packages change only when a newer image or package is installed by hand.")
        self.key.set_visible(bool(ch))
        if ch:
            self.key.set_subtitle(ch["problem"] or "Key " + updates.grouped(ch["fingerprint"]) + ". Anything not signed with it is refused.")
        times = [p.stat().st_mtime for p in stamps if p.exists()]
        self.last.set_subtitle(dt.datetime.fromtimestamp(max(times)).strftime("%-d %B %Y, %H:%M") if times else "Never")

    def toggle(self, row, _p):
        if not self.loading:
            on = row.get_active()
            self.run(lambda: system.ashrefd("SetAutomaticUpdates", "b", on), what="The setting wasn't changed", after=self.shown)

    def repair(self):
        self.app.toast("Repairing… this can take a few minutes")
        def done(text):
            d = Adw.AlertDialog(heading="Repair finished", body=(text or "Nothing needed repair.").strip()[-1500:])
            d.add_response("ok", "Close")
            d.present(self.app.get_active_window())
        self.run(lambda: system.ashrefd("RepairPackages"), done, "The repair didn't finish")

    def reset(self):
        def go():
            import copy
            from ..core.config import SCHEMA
            self.settings.update({k: copy.deepcopy(o.default) for k, o in SCHEMA.items() if k != "session.welcomed"})
            self.app.toast("Desktop settings were reset")
        self.app.confirm("Reset desktop settings?", "Theme, wallpaper, panel, input, power and search settings return to their defaults. Your files and apps are not touched.",
                         "Reset", go, destructive=True)


# ------------------------------------------------------------------------------------------------------------ backup
class BackupPage(Page):
    def build(self):
        g = self.group("Backup", "Versioned copies of your home folder on another drive.")
        self.where = info(g, "Location", "…", False)
        self.state = info(g, "Last backup", "…", False)
        action(g, "Back up, restore or change the schedule", "Opens the Backup app", "Open Backup", lambda: subprocess.Popen(["ashref-app", "backup"]), ("suggested-action",))

    def shown(self):
        target = self.settings.get("backup.target")
        self.where.set_subtitle(target or "Not set up yet")
        if not target:
            return self.state.set_subtitle("Never")
        def work():
            snaps = Backup(Path(target)).snapshots()
            return snaps[-1] if snaps else None
        def got(s):
            self.state.set_subtitle(f"{dt.datetime.fromtimestamp(s.created).strftime('%-d %B %Y, %H:%M')} · {s.files:,} files · {fileops.human_size(s.bytes)}" if s else "Never")
        run_async(work, got, lambda e: self.state.set_subtitle(str(e) if isinstance(e, BackupError) else "The backup drive isn't connected"))


# ------------------------------------------------------------------------------------------------------------- about
class About(Page):
    def build(self):
        s = system.summary()
        self.summary = s
        head = box(Gtk.Image(icon_name="ashref-logo", pixel_size=84), label(s["os"], "title-1", xalign=0.5), vertical=True, spacing=10, halign=Gtk.Align.CENTER, margin_bottom=6)
        g = self.group()
        g.add(head)
        g = self.group("This computer")
        self.host = Adw.EntryRow(title="Computer name", text=s["host"], show_apply_button=True)
        self.host.connect("apply", self.rename)
        g.add(self.host)
        self.facts = [("Device", s["device"] + (f" (virtual machine: {s['virtual']})" if s["virtual"] not in ("", "none") else "")), ("Processor", f"{s['cpu']} · {s['threads']} threads"),
                      ("Memory", fileops.human_size(s["memory"])), ("Graphics", ", ".join(system.gpu_names()) or "Unknown"),
                      ("System drive", f"{fileops.human_size(s['disk_free'])} free of {fileops.human_size(s['disk_total'])}"), ("Firmware", s["firmware"])]
        for title, value in self.facts:
            info(g, title, value)
        drawing = info(g, "Drawing", "…")
        def probed(name):
            text = (name or "Unknown") + (" (drawn by the processor, so effects are reduced)" if glprobe.is_software(name) else "")
            drawing.set_subtitle(GLib.markup_escape_text(text))
            self.facts.append(("Drawing", text))
        run_async(glprobe.renderer, probed)
        g = self.group("Software")
        release = {}
        try:
            release = dict(l.strip().split("=", 1) for l in Path("/etc/os-release").read_text().splitlines() if "=" in l)
        except OSError:
            pass
        self.soft = [("Ashref OS", release.get("VERSION", "").strip('"') or s["os"]), ("Based on", "Debian 13 “trixie”"), ("Kernel", f"Linux {s['kernel']}"),
                     ("Desktop", f"Ashref OS shell on Wayfire (Wayland), GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}")]
        for title, value in self.soft:
            info(g, title, value)
        action(g, "Copy these details", "Useful when asking for help", "Copy", self.copy)
        note(g, "Licences", "Ashref OS is free software built from Debian packages. Each package's licence is in /usr/share/doc/<package>/copyright.", "text-x-generic-symbolic")

    def copy(self):
        text = "\n".join(f"{t}: {v}" for t, v in [("Computer name", self.host.get_text()), *self.facts, *self.soft])
        Gdk.Display.get_default().get_clipboard().set(text)
        self.app.toast("Copied")

    def rename(self, row):
        try:
            name = validate.hostname(row.get_text())
        except ValueError as e:
            row.set_text(self.summary["host"])
            return self.app.error("That name can't be used", e)
        self.run(lambda: system.call("org.freedesktop.hostname1", "/org/freedesktop/hostname1", "org.freedesktop.hostname1", "SetStaticHostname", "sb", name, True, timeout=60000),
                 lambda _r: self.app.toast(f"This computer is now called {name}"), "The name wasn't changed")


PAGES = {"users": Users, "security": Security, "apps": Apps, "services": Services, "updates": Updates, "backup": BackupPage, "about": About}
__all__ = ["PAGES", "secret_entry"]
