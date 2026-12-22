"""Store: find, install, remove and update software from the signed Debian archive, through PackageKit.

Every change is carried out by the PackageKit system service after polkit has authorised it; this app never runs as root
and only installs packages whose signatures apt has verified.
"""
from __future__ import annotations

import subprocess
import sys

import gi

gi.require_version("PackageKitGlib", "1.0")
from gi.repository import PackageKitGlib as Pk  # noqa: E402

from ..core import fileops  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, NexusApp, Pango, box, button, label, run_async  # noqa: E402

FEATURED = {  # category -> package names in the Debian archive
    "Internet": ["firefox-esr", "thunderbird", "chromium", "transmission-gtk", "telegram-desktop"],
    "Office": ["libreoffice-writer", "libreoffice-calc", "libreoffice-impress", "evince", "gnucash"],
    "Graphics": ["gimp", "inkscape", "krita", "darktable", "blender"],
    "Sound and video": ["vlc", "audacity", "obs-studio", "kdenlive", "rhythmbox"],
    "Development": ["build-essential", "code-oss", "geany", "meld", "podman"],
    "Games": ["supertuxkart", "0ad", "gnome-chess", "aisleriot", "minetest"],
    "Tools": ["keepassxc", "gparted", "htop", "timeshift", "flatpak"],
}
PROTECTED = ("nexus-", "linux-image", "systemd", "wayfire", "greetd", "libc6", "apt", "dpkg", "grub", "network-manager", "python3")


def pid_name(package_id: str) -> str:
    return package_id.split(";", 1)[0]


class Store(NexusApp):
    name = "Store"
    size = (1000, 700)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option("search", ord("s"), GLib.OptionFlags.NONE, GLib.OptionArg.STRING, "Search for this software", "TEXT")

    def do_command_line(self, cl):
        """`--search=TEXT` opens the results for TEXT, also in a Store that is already running. Nothing is installed."""
        wanted = cl.get_options_dict().lookup_value("search", GLib.VariantType("s"))
        self.activate()
        if wanted and wanted.get_string().strip():
            self.search.set_text(wanted.get_string().strip()[:80])
            self.find()
        return 0

    def build(self):
        self.task = Pk.Task()
        self.busy_with = None
        self.search = Gtk.SearchEntry(placeholder_text="Search software", width_request=320)
        self.search.connect("activate", lambda *_: self.find())
        self.search.connect("stop-search", lambda *_: self.search.set_text(""))
        self.stack = Adw.ViewStack()
        self.explore = box(vertical=True, spacing=22, margin_top=18, margin_bottom=24, margin_start=18, margin_end=18)
        self.installed = Adw.PreferencesGroup(title="Applications on this computer")
        self.updates = Adw.PreferencesGroup(title="Updates")
        self.results = Adw.PreferencesGroup()
        def page(child):
            return Gtk.ScrolledWindow(child=Adw.Clamp(child=child, maximum_size=860), hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.b_check = button(label="Check for updates", click=lambda: self.load_updates(refresh=True))
        self.b_update = button(label="Update all", click=self.update_all, css=("suggested-action",))
        up = box(box(self.b_check, self.b_update, spacing=10, halign=Gtk.Align.END), self.updates, vertical=True, spacing=14, margin_top=18, margin_bottom=24, margin_start=18, margin_end=18)
        self.stack.add_titled_with_icon(page(self.explore), "explore", "Explore", "starred-symbolic")
        self.stack.add_titled_with_icon(page(box(self.installed, vertical=True, margin_top=18, margin_bottom=24, margin_start=18, margin_end=18)), "installed", "Installed", "view-grid-symbolic")
        self.updates_page = self.stack.add_titled_with_icon(page(up), "updates", "Updates", "software-update-available-symbolic")
        self.stack.add_named(page(box(self.results, vertical=True, margin_top=18, margin_bottom=24, margin_start=18, margin_end=18)), "results")
        self.stack.connect("notify::visible-child-name", self.on_page)
        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        header.pack_start(self.search)
        self.progress = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER)
        self.progress_text = label("", "small")
        self.banner = Gtk.Revealer(child=box(self.progress_text, self.progress, spacing=12, css=("statusbar",)))
        w = self.window(box(self.stack, self.banner, vertical=True), header)
        self.stack.set_vexpand(True)
        self.action("find", lambda: self.search.grab_focus(), "<Control>f")
        self.rows: dict[str, list] = {"installed": [], "updates": [], "results": []}
        self.load_explore()
        return w

    # -- PackageKit helpers ------------------------------------------------------------------------------------
    def progress_cb(self, progress, _kind, _data=None):
        pct = progress.get_percentage()
        status = Pk.status_enum_to_string(progress.get_status()).replace("-", " ").capitalize()
        GLib.idle_add(lambda: (self.progress.set_fraction(pct / 100) if 0 <= pct <= 100 else self.progress.pulse(),
                               self.progress_text.set_label(f"{self.busy_with}: {status.lower()}" if self.busy_with else status)) and False)

    def query(self, work, done, what="Couldn't reach the package service"):
        run_async(work, done, lambda e: self.error(what, e))

    def change(self, title: str, work, done):
        """Run one install/remove/update at a time and show its progress."""
        if self.busy_with:
            return self.toast("Wait for the current task to finish")
        self.busy_with = title
        self.progress.set_fraction(0); self.progress_text.set_label(title); self.banner.set_reveal_child(True)
        def finish(result):
            self.busy_with = None
            self.banner.set_reveal_child(False)
            if isinstance(result, Exception):
                msg = result.message if isinstance(result, GLib.Error) else str(result)
                if "not authorized" not in msg.lower() and "cancel" not in msg.lower():
                    self.error(f"{title} didn't finish", msg)
            else:
                done(result)
        run_async(work, finish, finish)

    @staticmethod
    def flt(text: str):
        return Pk.filter_bitfield_from_string(text)

    # -- pages -------------------------------------------------------------------------------------------------
    def on_page(self, *_):
        name = self.stack.get_visible_child_name()
        if name == "installed":
            self.load_installed()
        elif name == "updates" and not self.rows["updates"]:
            self.load_updates()

    def fill(self, key: str, group: Adw.PreferencesGroup, rows: list):
        for r in self.rows[key]:
            group.remove(r)
        self.rows[key] = rows
        for r in rows:
            group.add(r)

    @staticmethod
    def note(title: str, subtitle: str = "") -> Adw.ActionRow:
        return Adw.ActionRow(title=title, subtitle=subtitle)

    def package_row(self, pkg) -> Adw.ActionRow:
        name, installed = pkg.get_name(), pkg.get_info() == Pk.InfoEnum.INSTALLED
        row = Adw.ActionRow(title=GLib.markup_escape_text(name), subtitle=GLib.markup_escape_text(pkg.get_summary() or ""), subtitle_lines=2, activatable=True)
        known = Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).has_icon(name)
        icon = Gtk.Image(icon_name=name if known else "package-x-generic", pixel_size=40)
        row.add_prefix(icon)
        row.add_suffix(label(pkg.get_version(), ("dim", "small")))
        if installed:
            b = button(label="Remove", click=lambda: self.remove(pkg), css=("destructive-action",))
            b.set_sensitive(not name.startswith(PROTECTED))
            b.set_tooltip_text("Part of the system" if name.startswith(PROTECTED) else None)
        else:
            b = button(label="Install", click=lambda: self.install(pkg), css=("suggested-action",))
        b.set_valign(Gtk.Align.CENTER)
        row.add_suffix(b)
        row.connect("activated", lambda *_: self.details(pkg))
        return row

    def load_explore(self):
        names = [n for group in FEATURED.values() for n in group]
        def work():
            res = self.task.resolve(self.flt("newest;arch"), names, None, lambda *_: None, None)
            best = {}
            for p in res.get_package_array():
                if p.get_name() not in best or p.get_info() == Pk.InfoEnum.INSTALLED:
                    best[p.get_name()] = p
            return best
        def done(best):
            while c := self.explore.get_first_child():
                self.explore.remove(c)
            for category, pkgs in FEATURED.items():
                found = [best[n] for n in pkgs if n in best]
                if found:
                    g = Adw.PreferencesGroup(title=category)
                    for p in found:
                        g.add(self.package_row(p))
                    self.explore.append(g)
            if not best:
                self.explore.append(Adw.StatusPage(icon_name="network-offline-symbolic", title="The software catalogue isn't available",
                                                   description="Connect to the internet, then choose Updates → Check for updates."))
        self.explore.append(Adw.StatusPage(title="Loading the catalogue…"))
        self.query(work, done)

    def load_installed(self):
        """Applications with a launcher, grouped by the package that owns them."""
        def work():
            files = {}
            for app in Gio.AppInfo.get_all():
                path = app.get_filename() if hasattr(app, "get_filename") else None
                if path and app.should_show() and path.startswith("/usr/share/applications/"):
                    files[path] = app
            out = subprocess.run(["dpkg-query", "-S", *files], capture_output=True, text=True).stdout if files else ""
            owners = {}
            for line in out.splitlines():
                pkg, _, path = line.partition(": ")
                if path in files:
                    owners.setdefault(pkg.split(":")[0], []).append(files[path])
            res = self.task.resolve(self.flt("installed"), list(owners), None, lambda *_: None, None) if owners else None
            return owners, {p.get_name(): p for p in res.get_package_array()} if res else {}
        def done(result):
            owners, pkgs = result
            rows = []
            for name in sorted(owners, key=lambda n: owners[n][0].get_display_name().casefold()):
                apps, pkg = owners[name], pkgs.get(name)
                if pkg is None:
                    continue
                names = sorted(a.get_display_name() for a in apps)
                title = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
                row = Adw.ActionRow(title=GLib.markup_escape_text(title), title_lines=1, tooltip_text=", ".join(names) if len(names) > 3 else None,
                                    subtitle=f"{name} {pkg.get_version()}", activatable=True)
                row.add_prefix(Gtk.Image(gicon=apps[0].get_icon(), pixel_size=40) if apps[0].get_icon() else Gtk.Image(icon_name="package-x-generic", pixel_size=40))
                b = button(label="Remove", click=lambda pkg=pkg: self.remove(pkg), css=("destructive-action",))
                b.set_valign(Gtk.Align.CENTER); b.set_sensitive(not name.startswith(PROTECTED))
                b.set_tooltip_text("Part of the system" if name.startswith(PROTECTED) else None)
                row.add_suffix(b)
                row.connect("activated", lambda _r, pkg=pkg: self.details(pkg))
                rows.append(row)
            self.fill("installed", self.installed, rows or [self.note("No applications found")])
        self.query(work, done)

    def load_updates(self, refresh=False):
        self.fill("updates", self.updates, [self.note("Checking…")])
        def work():
            if refresh:
                self.task.refresh_cache_sync(True, None, self.progress_cb, None)
            return self.task.get_updates(self.flt("none"), None, lambda *_: None, None).get_package_array()
        def done(pkgs):
            self.pending = pkgs
            rows = []
            for p in pkgs:
                row = Adw.ActionRow(title=GLib.markup_escape_text(p.get_name()), subtitle=GLib.markup_escape_text(p.get_summary() or ""))
                row.add_suffix(label(p.get_version(), ("dim", "small")))
                if p.get_info() == Pk.InfoEnum.SECURITY:
                    row.add_prefix(Gtk.Image(icon_name="security-high-symbolic", tooltip_text="Security update"))
                rows.append(row)
            self.updates.set_description(f"{len(pkgs)} update{'' if len(pkgs) == 1 else 's'} available" if pkgs else "")
            self.fill("updates", self.updates, rows or [self.note("Everything is up to date", "Security updates are also installed automatically in the background.")])
            self.b_update.set_sensitive(bool(pkgs))
            self.updates_page.set_badge_number(len(pkgs))
        if refresh:
            self.change("Checking for updates", work, done)
        else:
            self.query(work, done)

    def update_all(self):
        ids = [p.get_id() for p in getattr(self, "pending", [])]
        if ids:
            self.change("Installing updates", lambda: self.task.update_packages_sync(ids, None, self.progress_cb, None),
                        lambda _r: (self.toast("Updates installed. Restart to finish updates of the system core."), self.load_updates()))

    def find(self):
        text = self.search.get_text().strip()
        if len(text) < 2:
            return
        self.stack.set_visible_child_name("results")
        self.results.set_title(f"Results for “{GLib.markup_escape_text(text)}”")
        self.fill("results", self.results, [self.note("Searching…")])
        def work():
            words = text.split()
            pkgs = self.task.search_details(self.flt("newest;arch"), words, None, lambda *_: None, None).get_package_array()
            best = {}
            for p in pkgs:
                if p.get_name() not in best or p.get_info() == Pk.InfoEnum.INSTALLED:
                    best[p.get_name()] = p
            q = text.casefold()
            def rank(p):
                n = p.get_name().casefold()
                return (n != q, not n.startswith(q), q not in n, n.startswith("lib") or n.endswith(("-dev", "-doc", "-dbg", "-data", "-common")), n)
            return sorted(best.values(), key=rank)[:60]
        self.query(work, lambda pkgs: self.fill("results", self.results, [self.package_row(p) for p in pkgs] or [self.note("Nothing found", "Try another word.")]))

    # -- changes -----------------------------------------------------------------------------------------------
    def refresh_all(self):
        self.load_explore()
        if self.rows["results"] and self.search.get_text().strip():
            self.find()
        if self.stack.get_visible_child_name() == "installed":
            self.load_installed()

    def install(self, pkg):
        self.change(f"Installing {pkg.get_name()}", lambda: self.task.install_packages_sync([pkg.get_id()], None, self.progress_cb, None),
                    lambda _r: (self.toast(f"{pkg.get_name()} is installed"), self.refresh_all()))

    def remove(self, pkg):
        self.confirm(f"Remove {pkg.get_name()}?", "The application is removed; your documents and its settings in your home folder stay.", "Remove",
                     lambda: self.change(f"Removing {pkg.get_name()}", lambda: self.task.remove_packages_sync([pkg.get_id()], False, True, None, self.progress_cb, None),
                                         lambda _r: (self.toast(f"{pkg.get_name()} was removed"), self.refresh_all())))

    def details(self, pkg):
        group = Adw.PreferencesGroup()
        text = label("Loading…", wrap=True, selectable=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        d = Adw.Dialog(title=pkg.get_name(), content_width=560, content_height=520)
        body = box(label(pkg.get_summary() or "", "title-4", wrap=True), text, group, vertical=True, spacing=14, margin_top=6, margin_bottom=20, margin_start=20, margin_end=20)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=body, hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        d.set_child(view)
        d.present(self.get_active_window())
        def done(items):
            if not items:
                return text.set_label("No further information is available.")
            i = items[0]
            text.set_label((i.get_description() or "").strip() or "No description.")
            for title, value in (("Version", pkg.get_version()), ("Size", fileops.human_size(i.get_size())), ("Licence", "" if (i.get_license() or "unknown") == "unknown" else i.get_license()),
                                 ("Source", pkg.get_data() or ""), ("Website", i.get_url() or "")):
                if value:
                    group.add(Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(str(value)), css_classes=["property"], subtitle_selectable=True))
        self.query(lambda: self.task.get_details([pkg.get_id()], None, lambda *_: None, None).get_details_array(), done)


def main() -> int:
    return Store().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
