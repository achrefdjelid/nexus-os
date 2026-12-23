"""Backup: versioned copies of your home folder on another drive, with restore."""
from __future__ import annotations

import datetime as dt
import subprocess
import sys
import threading
from pathlib import Path

from ..core import fileops
from ..core.backup import Backup as Engine, BackupError
from ..core.ui import Adw, Gio, GLib, Gtk, AshrefApp, box, button, label, run_async


class BackupApp(AshrefApp):
    name = "Backup"
    size = (720, 660)

    def build(self):
        self.cancel = threading.Event()
        self.running = False
        self.where = Adw.ActionRow(title="Backup location", subtitle_lines=2)
        self.where.add_suffix(button(label="Choose…", click=self.choose))
        self.where.get_last_child()
        keep = Adw.SpinRow.new_with_range(1, 365, 1)
        keep.set_title("Versions to keep"); keep.set_subtitle("Older versions are removed after each backup"); keep.set_value(self.settings.get("backup.keep"))
        keep.connect("notify::value", lambda r, _p: self.settings.set("backup.keep", int(r.get_value())))
        self.auto = Adw.SwitchRow(title="Back up every day", subtitle="Runs in the background while on mains power")
        self.auto.set_active(subprocess.run(["systemctl", "--user", "is-enabled", "ashref-backup.timer"], capture_output=True, text=True).stdout.strip() == "enabled")
        self.auto.connect("notify::active", self.set_auto)
        setup = Adw.PreferencesGroup(title="Settings", description="Backups are plain folders: each version looks like a complete copy, but unchanged files are stored only once.")
        for row in (self.where, keep, self.auto):
            setup.add(row)
        self.snaps = Adw.PreferencesGroup(title="Versions")
        self.rows = []
        self.go = button(label="Back up now", click=self.start, css=("suggested-action", "pill"))
        self.spinner = Adw.Spinner() if hasattr(Adw, "Spinner") else Gtk.Spinner(spinning=True)
        self.state = label("", "dim", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER)
        self.b_cancel = button(label="Cancel", click=self.cancel.set, css=("pill",))
        action = box(box(self.spinner, self.go, self.b_cancel, spacing=10, halign=Gtk.Align.CENTER), self.state, vertical=True, spacing=10)
        page = box(action, setup, self.snaps, vertical=True, spacing=26, margin_top=26, margin_bottom=28, margin_start=18, margin_end=18)
        w = self.window(Gtk.ScrolledWindow(child=Adw.Clamp(child=page, maximum_size=620), hscrollbar_policy=Gtk.PolicyType.NEVER), Adw.HeaderBar())
        self.action("backup-now", self.start, "<Control>b")
        self.refresh()
        return w

    def engine(self) -> Engine | None:
        target = self.settings.get("backup.target")
        return Engine(Path(target)) if target else None

    def choose(self):
        def picked(folders):
            try:
                Engine(folders[0]).check()
            except BackupError as e:
                return self.error("This location can't be used", e)
            self.settings.set("backup.target", str(folders[0]))
            self.refresh()
        self.pick_open(picked, "Choose where to keep backups", folder=True)

    def set_auto(self, row, _p):
        on = row.get_active()
        if on and not self.settings.get("backup.target"):
            row.set_active(False)
            return self.toast("Choose a backup location first")
        r = subprocess.run(["systemctl", "--user", "enable" if on else "disable", "--now", "ashref-backup.timer"], capture_output=True, text=True)
        if r.returncode:
            self.error("Couldn't change the schedule", r.stderr.strip())

    def refresh(self):
        e = self.engine()
        self.where.set_subtitle(str(e.target) if e else "Not chosen yet. Pick a folder on an external or second drive.")
        for r in self.rows:
            self.snaps.remove(r)
        self.rows = []
        snaps = list(reversed(e.snapshots())) if e else []
        for s in snaps:
            when = dt.datetime.fromtimestamp(s.created)
            row = Adw.ActionRow(title=when.strftime("%A %-d %B %Y, %H:%M"), subtitle=f"{s.files:,} files · {fileops.human_size(s.bytes)}")
            row.add_suffix(button("folder-open-symbolic", tip="Browse this version in Files", css=("flat",), click=lambda s=s: Gio.AppInfo.launch_default_for_uri(s.path.as_uri(), None)))
            row.add_suffix(button(label="Restore…", click=lambda s=s: self.restore(s)))
            row.add_suffix(button("user-trash-symbolic", tip="Delete this version", css=("flat",), click=lambda s=s: self.delete(s)))
            self.snaps.add(row); self.rows.append(row)
        if not snaps:
            row = Adw.ActionRow(title="No backups yet", subtitle="The first backup copies everything; later ones only what changed.")
            self.snaps.add(row); self.rows.append(row)
        self.busy(False)
        if snaps:
            self.state.set_label("Last backup: " + dt.datetime.fromtimestamp(snaps[0].created).strftime("%-d %B %Y, %H:%M"))

    def busy(self, on: bool, text: str = ""):
        self.running = on
        self.spinner.set_visible(on); self.b_cancel.set_visible(on); self.go.set_visible(not on)
        self.go.set_sensitive(self.engine() is not None)
        self.state.set_label(text if on else "" if self.engine() else "Choose a backup location to begin.")

    def start(self):
        e = self.engine()
        if e is None or self.running:
            return
        self.cancel.clear()
        self.busy(True, "Backing up your home folder… You can keep working.")
        def done(snap):
            self.refresh()
            self.toast(f"Backup finished: {snap.files:,} files")
        def failed(err):
            self.refresh()
            if "cancelled" not in str(err):
                self.error("The backup didn't finish", err)
        run_async(lambda: e.create(keep=self.settings.get("backup.keep"), cancelled=self.cancel.is_set), done, failed)

    def restore(self, snap):
        e = self.engine()
        d = Adw.AlertDialog(heading="Restore this version?", close_response="cancel", default_response="copy",
                            body="“To a new folder” copies the files next to your current ones, so nothing is replaced.\n\n"
                                 "“Over my home folder” puts every file back in its place. Files that differ are kept with “.before-restore” added to their name.")
        d.add_response("cancel", "Cancel"); d.add_response("home", "Over my home folder"); d.add_response("copy", "To a new folder")
        d.set_response_appearance("home", Adw.ResponseAppearance.DESTRUCTIVE); d.set_response_appearance("copy", Adw.ResponseAppearance.SUGGESTED)
        def answered(_d, response):
            if response == "cancel":
                return
            self.busy(True, "Restoring…")
            def done(dest):
                self.refresh()
                self.toast(f"Restored to {dest.name}", "Open", lambda: Gio.AppInfo.launch_default_for_uri(dest.as_uri(), None))
            run_async(lambda: e.restore(snap, into=e.home if response == "home" else None), done, lambda err: (self.refresh(), self.error("The restore didn't finish", err)))
        d.connect("response", answered)
        d.present(self.get_active_window())

    def delete(self, snap):
        e = self.engine()
        self.confirm("Delete this version?", "Files that exist only in this version will be gone for good.", "Delete",
                     lambda: run_async(lambda: e.delete(snap), lambda _r: self.refresh(), lambda err: self.error("Couldn't delete the version", err)))


def main() -> int:
    return BackupApp().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
