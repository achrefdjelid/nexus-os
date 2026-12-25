"""Security Center: what protects this computer, what has happened, and what is left to do. Every line is read from the running system
when its section is opened. Changes go through ashrefd, which asks for the rights; the protection itself is the system's and stays when
this window is closed or breaks."""
from __future__ import annotations

import json
import subprocess
import sys
import time

from ..core import guardian, paths, security, system
from ..core.frame import Frame
from ..core.ui import Adw, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label, run_async
from ..settings import privacy_pages, system_pages
from ..settings.widgets import Page, Rows, action, info, note

SECTIONS = [("dashboard", "Dashboard", "All at a glance", "security-high-symbolic"),
            ("firewall", "Firewall", "Who may come in", "network-server-symbolic"),
            ("permissions", "App permissions", "Files, camera, network", "preferences-desktop-apps-symbolic"),
            ("apparmor", "AppArmor", "Confined programs", "view-list-symbolic"),
            ("boot", "Secure Boot", "How it started", "media-playback-start-symbolic"),
            ("kernel", "Kernel", "Protections in force", "preferences-system-symbolic"),
            ("encryption", "Encryption", "Drives and passwords", "drive-harddisk-symbolic"),
            ("updates", "Security updates", "Signed, every day", "software-update-available-symbolic"),
            ("holes", "Vulnerabilities", "Holes with a repair", "dialog-warning-symbolic"),
            ("privacy", "Privacy", "Camera, microphone, traces", "ashref-privacy-symbolic"),
            ("events", "Events", "What has happened", "document-open-recent-symbolic"),
            ("integrity", "System files", "Are they unchanged", "folder-documents-symbolic"),
            ("recovery", "Backup and recovery", "Ways back", "document-revert-symbolic"),
            ("audit", "Audit", "Every question, answered", "edit-find-symbolic")]
MARK = {"CRITICAL": ("!!", "attention"), "HIGH": ("!", "attention"), "MEDIUM": ("!", "attention"), "LOW": ("i", "info"), "INFORMATIONAL": ("i", "info")}
KINDS = {"sign-in": "Signing in", "administrator": "Run as administrator", "accounts": "Accounts", "confined": "Confined programs", "firewall": "Firewall", "usb": "USB devices", "updates": "Updates"}


def mark(text: str, state: str) -> Gtk.Label:
    return Gtk.Label(label=text, css_classes=["nx-state", state], valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)


def line(title: str, text: str, sign: str = "", state: str = "info") -> Adw.ActionRow:
    row = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(text), subtitle_selectable=True)
    if sign:
        row.add_prefix(mark(sign, state))
    return row


def check_line(c: security.Check) -> Adw.ActionRow:
    return line(c.title, c.text, system_pages.Security.MARKS[c.state], c.state)


def read_checks(settings) -> list[security.Check]:
    try:
        firewall = system.firewall()
    except Exception:                    # then the line says that the state isn't available
        firewall = None
    return security.checks(settings.get("power.lock_after"), firewall)


def inspected() -> dict:
    return json.loads(system.ashrefd("InspectSystem"))


class Section(Page):
    """A page that says so while it reads, and when it couldn't."""

    def wait_for(self, *parts: Rows):
        """Headings with nothing under them yet stay away until there is an answer."""
        for rows in parts:
            rows.group.set_visible(False)

    def read(self, rows: Rows, work, done, waiting: str = "Reading…"):
        if not rows.rows:
            rows.set([note_row(waiting)])

        def failed(e):
            rows.set([line("This couldn't be read", str(e), "i")])
        run_async(work, done, failed)


def note_row(text: str) -> Adw.ActionRow:
    return Adw.ActionRow(title=text)


class Dashboard(Section):
    def build(self):
        g = self.group("This computer", "Read from the running system each time this page opens")
        self.head = Adw.ActionRow(title="Checking…")
        g.add(self.head)
        self.open_ = Rows(self.group("Needs attention"))
        self.good = Rows(self.group("In place"))
        self.rest = Rows(self.group("Good to know"))
        self.wait_for(self.open_, self.good, self.rest)

    def shown(self):
        def got(found):
            by = {s: [c for c in found if c.state == s] for s in (security.GOOD, security.ATTENTION, security.INFO)}
            n = len(by[security.ATTENTION])
            self.head.set_title("Nothing needs attention" if not n else f"{n} thing{'' if n == 1 else 's'} need{'s' if n == 1 else ''} attention")
            self.head.set_subtitle(f"{len(by[security.GOOD])} protections in place. The audit asks more, and says how bad each finding is.")
            for rows, state in ((self.open_, security.ATTENTION), (self.good, security.GOOD), (self.rest, security.INFO)):
                rows.set([check_line(c) for c in by[state]])
                rows.group.set_visible(bool(by[state]))
        run_async(lambda: read_checks(self.settings), got, lambda e: self.head.set_title(f"The state couldn't be read: {e}"))


class Firewall(Section):
    toggle, add_rule = system_pages.Security.toggle, system_pages.Security.add_rule

    def build(self):
        self.loading = False
        self.fw = Adw.SwitchRow(title="Firewall", subtitle="Blocks incoming connections except the ones allowed below. Outgoing connections are not limited.")
        self.fw.connect("notify::active", self.toggle)
        g = self.group("Incoming connections", suffix=button("list-add-symbolic", label="Add rule", click=self.add_rule, css=("flat",)))
        g.add(self.fw)
        self.rules = Rows(g)
        self.ports = Rows(self.group("Programs that wait for connections", "What a program offers to the network is reached only when a rule above lets it through"))

    def shown(self):
        def got(both):
            fw, _seen = both
            self.found = fw
            system_pages.Security.show_rules(self, fw)
        run_async(lambda: (system.firewall(), None), got, lambda e: self.rules.set([line("The firewall state isn't available", str(e), "i")]))

        def ports(seen):
            rows = [line(f"{e['program'] or 'A program'} · {e['proto'].upper()} {e['port']}", "Only from this computer" if e["reach"] == "this computer" else f"From the network, at {e['address']}",
                         "i" if e["reach"] == "this computer" else "·") for e in seen["listening"]]
            self.ports.set(rows or [note_row("No program waits for connections")])
        self.read(self.ports, inspected, ports)


class Permissions(Section):
    def build(self):
        g = self.group("Hardware and files")
        action(g, "Camera, microphone and location", "Who uses them now, and switches for the whole computer", "Privacy", lambda: self.app.open_page("privacy"))
        self.apps = Rows(self.group("Applications from Flathub", "They run in a sandbox. This is what each may reach outside it."))
        note(self.group("Applications from Debian"), "These may do what you may do", "They come signed from Debian's archive and are not limited by default; those with an AppArmor profile are, see AppArmor.")

    def shown(self):
        def look():
            out = []
            for l in guardian.run(["flatpak", "list", "--app", "--columns=application,name"], 20).splitlines():
                ident, _, name = l.partition("\t")
                if ident:
                    out.append((name or ident, parse_permissions(guardian.run(["flatpak", "info", "--show-permissions", ident.strip()], 10))))
            return out

        def got(apps):
            self.apps.set([line(name, "; ".join(may) or "Nothing outside its sandbox", "!" if any(w in may for w in WIDE) else "✓", security.ATTENTION if any(w in may for w in WIDE) else security.GOOD) for name, may in apps]
                          or [note_row("None is installed")])
        self.read(self.apps, look, got)


WIDE = ("all your files", "every device", "the whole system's files")


def parse_permissions(text: str) -> list[str]:
    """What a Flatpak application may reach, in words, from `flatpak info --show-permissions`."""
    may = []
    for l in text.splitlines():
        key, _, value = l.partition("=")
        parts = [v for v in value.split(";") if v]
        if key == "shared" and "network" in parts:
            may.append("the network")
        elif key == "devices" and "all" in parts:
            may.append("every device")
        elif key == "sockets" and "pulseaudio" in parts:
            may.append("sound and microphone")
        elif key == "filesystems":
            for p in parts:
                name, _, how = p.partition(":")
                words = {"host": "the whole system's files", "home": "all your files"}.get(name)
                if not name.startswith("!"):
                    may.append((words or f"the folder {name}") + (" (read only)" if how == "ro" else ""))
    return may


class AppArmor(Section):
    def build(self):
        self.head = Rows(self.group("Confinement", "A confined program can reach only what its profile lists, even after somebody has broken into it"))
        self.held = Rows(self.group("Enforced"))
        self.told = Rows(self.group("Only watched", "These profiles write down what they would refuse"))
        self.free = Rows(self.group("Named, but not limited", "Profiles that give a program a name and a few rights, without holding it back"))
        self.wait_for(self.held, self.told, self.free)

    def shown(self):
        def got(seen):
            found = seen["profiles"]
            if found is None:
                return self.head.set([line("AppArmor", "The kernel offers no list of profiles: it isn't in use", "!", security.ATTENTION)])
            by = {m: [p["name"] for p in found if p["mode"] in modes] for m, modes in (("held", ("enforce", "kill")), ("told", ("complain", "prompt")), ("free", ("unconfined",)))}
            self.head.set([line("AppArmor is on" if found else "No profile is loaded", "The live system loads none; an installed one does" if not found and seen["live"] else f"{len(by['held'])} profiles enforced, {len(by['told'])} watched, {len(by['free'])} not limiting", "✓" if by["held"] else "!", security.GOOD if by["held"] else security.ATTENTION)])
            for m, rows in (("held", self.held), ("told", self.told), ("free", self.free)):
                rows.set([note_row(GLib.markup_escape_text(n)) for n in by[m]])
                rows.group.set_visible(bool(by[m]))
        self.read(self.head, inspected, got)


class Boot(Section):
    def build(self):
        self.rows = Rows(self.group("How this computer started", "Ashref OS only reads this. It never changes the firmware, its keys or the boot loader's place by itself."))

    def shown(self):
        def got(b):
            sb = b["secure_boot"]
            on = sb == "On"
            na = sb.startswith(("Not", "Unknown"))
            self.rows.set([
                line("Firmware", b["firmware"], "✓" if b["firmware"] == "UEFI" else "i", security.GOOD if b["firmware"] == "UEFI" else "info"),
                line("Secure Boot", sb, "✓" if on else "i" if na else "!", security.GOOD if on else "info" if na else security.ATTENTION),
                line("Kernel lockdown", {"none": "Off. Debian's kernel turns it on together with Secure Boot.", "integrity": "On: not even root can change the running kernel", "confidentiality": "On, at its strictest", "": "Not available"}[b["lockdown"]],
                     "✓" if b["lockdown"] in ("integrity", "confidentiality") else "i", security.GOOD if b["lockdown"] in ("integrity", "confidentiality") else "info"),
                line("Security chip (TPM)", f"Version {b['tpm']}. Ashref OS doesn't use it yet." if b["tpm"] else "None was found", "i"),
                line("Drivers without a signature", {True: "At least one is loaded, usually one built on this computer such as NVIDIA's", False: "None is loaded", None: "Not read"}[b["unsigned_modules"]], "i" if b["unsigned_modules"] is not False else "✓", "info" if b["unsigned_modules"] is not False else security.GOOD),
                line("Kernel", b["kernel"], "i")])
        self.read(self.rows, guardian.boot, got)


class Kernel(Section):
    WORDS = {"kernel.dmesg_restrict": "The kernel's log is for administrators", "kernel.kptr_restrict": "Kernel addresses are hidden", "kernel.yama.ptrace_scope": "A program can look only into programs it started",
             "kernel.kexec_load_disabled": "The running kernel can't be swapped", "kernel.unprivileged_bpf_disabled": "Only administrators load kernel filters", "kernel.perf_event_paranoid": "Measuring the kernel needs an administrator",
             "kernel.randomize_va_space": "Programs lie at another place in memory each time", "kernel.sysrq": "The emergency keys only save, unmount and restart", "vm.unprivileged_userfaultfd": "Page faults are not handed to programs",
             "kernel.core_pattern": "Crashed programs leave no memory dump", "fs.suid_dumpable": "Nor do programs with special rights", "dev.tty.ldisc_autoload": "Old line drivers aren't loaded for anybody",
             "net.core.bpf_jit_harden": "Compiled kernel filters are hardened", "net.ipv4.tcp_syncookies": "Floods of connections are survived"}

    def build(self):
        self.head = Rows(self.group("Protections of the kernel", "Set by /etc/sysctl.d/60-ashref.conf, compared with what is in force now"))
        self.rows = Rows(self.group())

    def shown(self):
        def got(found):
            good, read, differ = found
            self.head.set([line(f"{good} of {read} in force", "All as they should be" if good == read else "These differ: " + ", ".join(differ), "✓" if good == read else "!", security.GOOD if good == read else security.ATTENTION)])
            self.rows.set([line(self.WORDS.get(k, "Network: " + k.split(".", 1)[1] if k.startswith("net.") else k), k + (" is different" if k in differ else ""), "!" if k in differ else "✓", security.ATTENTION if k in differ else security.GOOD) for k in security.HARDENING])
        self.read(self.head, security.kernel, got)


class Encryption(Section):
    def build(self):
        self.rows = Rows(self.group("The drive of the system"))
        g = self.group("Good to know")
        note(g, "It can only be chosen while installing", "Encrypting a drive that is in use can lose everything on it, so Ashref OS doesn't offer it here. Make a backup, then install with “Encrypt”.")
        note(g, "Swap", "Ashref OS swaps into compressed memory, which is gone when the computer is off")
        action(self.group("Passwords"), "Your passwords", "The vault keeps them encrypted with a password only you know", "Open the vault", lambda: subprocess.Popen(["ashref-app", "vault"]))

    def shown(self):
        def got(text):
            state = security.GOOD if text.startswith("On") else security.INFO if text.startswith(("Not", "Unknown")) else security.ATTENTION
            self.rows.set([line("Encryption", text, system_pages.Security.MARKS[state], state)])
        self.read(self.rows, security.encryption, got)


class Holes(Section):
    def build(self):
        self.head = Rows(self.group("Known holes that an update closes", "Compared with the lists of Debian's security archive that were fetched last. Holes nobody has repaired yet aren't listed here."))
        self.rows = Rows(self.group("Waiting"))
        self.wait_for(self.rows)
        action(self.group(), "Install what waits", "Opens the updates of the Store", "Open Store", lambda: subprocess.Popen(["ashref-app", "store"]))

    def shown(self):
        def got(both):
            found, old = both
            urgent = [p for p in found if p["security"]]
            age = "The lists have never been fetched here" if old is None else f"The lists are {old:.0f} hours old" if old < 48 else f"The lists are {old / 24:.0f} days old: connect to the internet to see newer ones"
            self.head.set([line(f"{len(urgent)} security update{'' if len(urgent) == 1 else 's'} wait" if urgent else "No known hole waits for a repair" if old is not None else "Nothing is known yet", age,
                                "!" if urgent else "✓" if old is not None and old < 24 * 7 else "i", security.ATTENTION if urgent else security.GOOD if old is not None and old < 24 * 7 else "info")])
            self.rows.set([line(p["name"], f"{p['now']} → {p['new']}", "!", security.ATTENTION) for p in urgent])
            self.rows.group.set_visible(bool(urgent))
        self.read(self.head, lambda: (guardian.waiting(), guardian.lists_age()), got)


class Events(Section):
    def build(self):
        self.days = 7
        self.rows = Rows(self.group("The last seven days", "From the system's journal: wrong passwords, programs run as administrator, refused connections, USB devices, new accounts"))
        action(self.group("Changes made through Ashref OS"), "Audit log", "Who asked for it, and whether it was allowed", "Show", lambda: system_pages.Security.show_audit(self))

    def shown(self):
        def got(text):
            found = json.loads(text)
            rows = []
            for e in found[:80]:
                when = time.strftime("%a %d %b, %H:%M", time.localtime(e["time"]))
                rows.append(line(e["text"], f"{KINDS.get(e['kind'], e['kind'])} · {when}" + (f" · {e['count']} times" if e["count"] > 1 else ""), *MARK[e["severity"]]))
            self.rows.set(rows or [line("Nothing has happened", "No event of these kinds is in the journal", "✓", security.GOOD)])
        self.read(self.rows, lambda: system.ashrefd("GetSecurityEvents", "i", self.days), got)


class Integrity(Section):
    def build(self):
        g = self.group("The files of the system", "Compares every file that came with a package with the sum the package brought. It finds damage and changes; somebody who already is root could change the sums as well.")
        self.go = action(g, "Check all files", "Reads the whole system: a minute or more", "Check", self.check, css=("suggested-action",))
        self.rows = Rows(self.group("Result"))
        self.rows.group.set_visible(False)

    def check(self):
        row, b = self.go
        b.set_sensitive(False)
        row.set_subtitle("Checking… You can go on working")
        started = time.monotonic()

        def got(text):
            found = json.loads(text)
            odd = [f for f in found if not f["settings"]]
            row.set_subtitle(f"Checked just now, in {time.monotonic() - started:.0f} seconds")
            mine = len(found) - len(odd)
            self.rows.set([line(f"{len(odd)} files differ" if odd else "Every file is as it was delivered", f"{mine} settings file{'' if mine == 1 else 's'} changed, which is what they are for" if mine else "", "!" if odd else "✓", security.ATTENTION if odd else security.GOOD),
                           *(line(f["path"], f"{f['kind'].capitalize()}. Reinstalling its package brings it back.", "!", security.ATTENTION) for f in odd[:100])])
            self.rows.group.set_visible(True)
        self.run(lambda: system.ashrefd("CheckIntegrity"), got, "The files couldn't be checked", after=lambda: (b.set_sensitive(True), row.get_subtitle().startswith("Checking") and row.set_subtitle("Not finished")))


class Recovery(Section):
    def build(self):
        g = self.group("Ways back")
        for title, text, page in (("Snapshots of the system", "Before every update the system is kept as it was; you can go back to it", "snapshots"), ("Backup of your files", "Your home folder, on another drive", "backup")):
            action(g, title, text, "Open", lambda page=page: self.app.open_page(page))
        self.rows = Rows(self.group("Kept"))
        note(self.group("When the computer doesn't start"), "The start menu has “Ashref OS recovery”", "It repairs packages, goes back to a snapshot, and resets the desktop. It asks for an administrator's password.")

    def shown(self):
        def got(text):
            found = json.loads(text)
            found = found if isinstance(found, list) else found.get("snapshots", [])
            self.rows.set([line(f"{len(found)} snapshot{'' if len(found) == 1 else 's'} of the system" if found else "No snapshot yet", "The next update makes one" if not found else "Settings, Snapshots shows what each would change", "✓" if found else "i", security.GOOD if found else "info")])
        self.read(self.rows, lambda: system.ashrefd("ListSnapshots"), got)


class Audit(Section):
    def build(self):
        self.found: list[guardian.Finding] = []
        self.save = button("document-save-symbolic", label="Save the report", click=self.keep, css=("flat",))
        self.save.set_sensitive(False)
        self.head = Rows(self.group("Audit", "Questions about accounts, sources, files, the network, the start and the kernel. No computer is completely safe; this says what was looked at.", suffix=self.save))
        self.open_, self.chosen, self.passed = Rows(self.group("Open")), Rows(self.group("By your choice")), Rows(self.group("In order"))
        self.wait_for(self.open_, self.chosen, self.passed)

    def shown(self):
        def look():
            return guardian.audit(inspected(), read_checks(self.settings), guardian.boot(), guardian.waiting(), guardian.lists_age())

        def got(found):
            self.found = found
            self.save.set_sensitive(True)
            for rows, status in ((self.open_, guardian.OPEN), (self.chosen, guardian.ACCEPTED), (self.passed, guardian.PASSED)):
                part = [f for f in found if f.status == status]
                rows.set([line(f.title, f.evidence, "✓", security.GOOD) if status == guardian.PASSED else line(f"{f.title} · {f.severity.capitalize()}", f"{f.evidence}\n{f.impact} {f.remedy}", *MARK[f.severity]) for f in part])
                rows.group.set_visible(bool(part))
            n = sum(f.status == guardian.OPEN for f in found)
            self.head.set([line(f"{n} open finding{'' if n == 1 else 's'}" if n else "No open finding", f"{len(found)} questions asked", "!" if n else "✓", security.ATTENTION if n else security.GOOD)])
        self.read(self.head, look, got, "Asking…")

    def keep(self):
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) or str(paths.HOME)
        target = f"{folder}/Security audit {time.strftime('%Y-%m-%d %H.%M')}.md"
        try:
            paths.atomic_write(paths.Path(target), guardian.report(self.found, time.strftime("%d %B %Y, %H:%M"), system_version()))
        except OSError as e:
            return self.app.error("The report wasn't saved", e)
        self.app.toast("Saved in Documents")


def system_version() -> str:
    return GLib.get_os_info("VERSION_ID") or ""


class SecurityApp(AshrefApp):
    name = "Security"
    size = (1100, 740)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.pages, self.current = {}, None
        self.add_main_option("page", ord("p"), GLib.OptionFlags.NONE, GLib.OptionArg.STRING, "Open this section", "ID")

    def title(self):
        return "Security Center"

    def do_command_line(self, cl):
        page = cl.get_options_dict().lookup_value("page", GLib.VariantType("s"))
        self.activate()
        if page:
            self.open_page(page.get_string())
        return 0

    def build(self):
        self.classes = {"dashboard": Dashboard, "firewall": Firewall, "permissions": Permissions, "apparmor": AppArmor, "boot": Boot, "kernel": Kernel, "encryption": Encryption, "updates": system_pages.Updates,
                        "holes": Holes, "privacy": privacy_pages.Privacy, "events": Events, "integrity": Integrity, "recovery": Recovery, "audit": Audit}
        self.heading = label("", "set-title", xalign=0, ellipsize=Pango.EllipsizeMode.END, margin_start=12)
        self.stack = Gtk.Stack(vexpand=True)
        self.frame = Frame(self, "Security Center", box(self.heading, Gtk.Separator(css_classes=["set-line"]), self.stack, vertical=True, spacing=8), Adw.HeaderBar(show_title=False), self.open_page)
        self.frame.set_items([(i, t, icon) for i, t, _a, icon in SECTIONS], {i: a for i, _t, a, _icon in SECTIONS})
        w = self.window(self.frame, None)
        self.open_page("dashboard")
        return w

    def open_page(self, ident: str):
        """A section of this window; any other name is a page of Settings."""
        if ident not in self.classes:
            subprocess.Popen(["ashref-app", "settings", "--page", ident])
            return
        if self.current and self.current != ident:
            self.pages[self.current].hidden()
        if ident not in self.pages:
            try:
                page = self.classes[ident](self)
            except Exception as e:                       # one section must never take the others down
                self.log.exception("section %s failed to build", ident)
                page = Adw.StatusPage(icon_name="dialog-error-symbolic", title="This section couldn't be opened", description=str(e))
                page.shown = page.hidden = lambda: None
            self.pages[ident] = page
            self.stack.add_named(page, ident)
        self.current = ident
        self.stack.set_visible_child_name(ident)
        self.heading.set_label(next(t for i, t, _a, _icon in SECTIONS if i == ident))
        self.frame.choose(ident)
        self.frame.show_page()
        self.pages[ident].shown()


def main() -> int:
    return SecurityApp().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
