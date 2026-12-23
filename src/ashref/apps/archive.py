"""Archive Manager: look inside zip, tar and 7z archives, extract all or part, create new archives."""
from __future__ import annotations

import sys
from pathlib import Path

from ..core import archive, fileops, validate
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label, run_async


class Archive(AshrefApp):
    name = "Archive"
    size = (860, 600)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.path, self.entries, self.prefix, self.pending = None, [], "", None

    def title(self):
        return "Archive Manager"

    def build(self):
        self.list = Gtk.ListBox(css_classes=["navigation-sidebar"], selection_mode=Gtk.SelectionMode.MULTIPLE, activate_on_single_click=False)
        self.list.connect("row-activated", lambda _l, row: row.is_dir and self.enter(row.full))
        self.list.connect("selected-rows-changed", lambda *_: self.update())
        self.crumbs = box(spacing=2, css=("pathbar",), margin_start=8, margin_top=6, margin_bottom=6)
        self.empty = Adw.StatusPage(icon_name="org.ashrefos.Archive", title="Open or create an archive",
                                    description="Drop an archive here to look inside, or drop other files to compress them.")
        self.empty.set_child(box(button(label="Open…", click=self.open_dialog, css=("pill", "suggested-action")), button(label="New archive…", click=self.new_dialog, css=("pill",)),
                                 spacing=10, halign=Gtk.Align.CENTER))
        self.busy = Adw.StatusPage(title="Working…")
        self.busy.set_child(Gtk.ProgressBar(halign=Gtk.Align.CENTER, width_request=240))
        self.stack = Gtk.Stack(vexpand=True)
        self.stack.add_named(self.empty, "empty")
        self.stack.add_named(box(self.crumbs, Gtk.Separator(), Gtk.ScrolledWindow(child=self.list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER), vertical=True), "list")
        self.stack.add_named(self.busy, "busy")
        self.status = label("", hexpand=True)
        self.b_extract = button(label="Extract all…", click=lambda: self.extract(False), css=("suggested-action",))
        self.b_selected = button(label="Extract selected…", click=lambda: self.extract(True))
        header = Adw.HeaderBar()
        header.pack_start(button("document-open-symbolic", label="Open", click=self.open_dialog))
        header.pack_start(button("list-add-symbolic", tip="Create a new archive (Ctrl+N)", click=self.new_dialog))
        header.pack_end(self.b_extract); header.pack_end(self.b_selected)
        w = self.window(box(self.stack, box(self.status, css=("statusbar",)), vertical=True), header)
        self.action("open", self.open_dialog, "<Control>o"); self.action("new", self.new_dialog, "<Control>n")
        self.action("up", lambda: self.prefix and self.enter(self.prefix.rstrip("/").rpartition("/")[0]), "BackSpace", "<Alt>Up")
        self.action("select-all", lambda: self.list.select_all(), "<Control>a")
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _t, value, *_: self.dropped([Path(f.get_path()) for f in value.get_files() if f.get_path()]) or True)
        w.add_controller(drop)
        self.pulse = GLib.timeout_add(120, lambda: (self.stack.get_visible_child_name() == "busy" and self.busy.get_child().pulse()) or True)
        self.update()
        if self.pending:
            self.open_path(self.pending)
        return w

    def do_open(self, files, _n, _hint):
        path = next((Path(f.get_path()) for f in files if f.get_path()), None)
        if self.get_active_window() is None:
            self.pending = path
            self.activate()
        elif path:
            self.open_path(path)

    def work(self, title: str, job, done):
        self.busy.set_title(title)
        self.stack.set_visible_child_name("busy")
        def failed(e):
            self.update()
            self.error("That didn't work", e)
        run_async(job, lambda r: (done(r), self.update()), failed)

    def dropped(self, paths: list[Path]):
        if len(paths) == 1 and archive.is_archive(paths[0]):
            self.open_path(paths[0])
        elif paths:
            self.create(paths)

    def open_dialog(self):
        self.pick_open(lambda p: self.open_path(p[0]), "Open an archive", patterns=tuple(s.lstrip(".") for s in archive.READABLE))

    def open_path(self, path: Path):
        def done(entries):
            self.path, self.entries, self.prefix = path, entries, ""
            self.get_active_window().set_title(path.name)
            self.show()
        self.work(f"Reading {path.name}…", lambda: archive.listing(path), done)

    # -- browsing inside the archive
    def enter(self, prefix: str):
        self.prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""
        self.show()

    def show(self):
        while r := self.list.get_first_child():
            self.list.remove(r)
        while c := self.crumbs.get_first_child():
            self.crumbs.remove(c)
        parts = self.prefix.strip("/").split("/") if self.prefix else []
        self.crumbs.append(button(label=self.path.name, click=lambda: self.enter(""), css=("flat",)))
        for i, part in enumerate(parts):
            self.crumbs.append(label("/", "dim"))
            self.crumbs.append(button(label=part, click=lambda i=i: self.enter("/".join(parts[:i + 1])), css=("flat",)))
        children: dict[str, tuple[bool, int, str, str]] = {}
        for e in self.entries:
            name = e.name.strip("/")
            if self.prefix and not name.startswith(self.prefix) or name == self.prefix.strip("/"):
                continue
            rest = name[len(self.prefix):]
            head, sep, _tail = rest.partition("/")
            if not head:
                continue
            if sep:  # something deeper: its top folder is listed here even if the archive has no entry for the folder itself
                children.setdefault(head, (True, 0, "", self.prefix + head))
            else:
                children[head] = (e.is_dir, e.size, e.modified, name)
        for name, (is_dir, size, modified, full) in sorted(children.items(), key=lambda kv: (not kv[1][0], kv[0].casefold())):
            row = Gtk.ListBoxRow(child=box(Gtk.Image(icon_name="folder-symbolic" if is_dir else "text-x-generic-symbolic"),
                                           label(name, hexpand=True, ellipsize=Pango.EllipsizeMode.MIDDLE), label(modified, ("dim", "small")),
                                           label("" if is_dir else fileops.human_size(size), ("dim", "small", "mono"), xalign=1, width_chars=9), spacing=10))
            row.is_dir, row.full = is_dir, full
            self.list.append(row)
        self.update()

    def update(self):
        opened = self.path is not None
        self.stack.set_visible_child_name("list" if opened else "empty")
        chosen = self.list.get_selected_rows()
        self.b_extract.set_visible(opened); self.b_selected.set_visible(opened); self.b_selected.set_sensitive(bool(chosen))
        if opened:
            files = [e for e in self.entries if not e.is_dir]
            self.status.set_label(f"{len(chosen)} selected" if chosen else f"{len(files)} files · {fileops.human_size(sum(e.size for e in files))} unpacked")
        else:
            self.status.set_label("")

    def extract(self, selected: bool):
        members = None
        if selected:
            members = [row.full + ("/" if row.is_dir else "") for row in self.list.get_selected_rows()]
        def chosen(folders):
            def done(target):
                self.toast(f"Extracted to {target.name}", "Open", lambda: Gio.AppInfo.launch_default_for_uri(target.as_uri(), None))
            self.work("Extracting…", lambda: archive.extract(self.path, folders[0], members), done)
        self.pick_open(chosen, "Extract into", folder=True)

    # -- creating
    def new_dialog(self):
        self.pick_open(self.create, "Choose what to compress", multiple=True)

    def create(self, sources: list[Path]):
        if not sources:
            return
        default = (sources[0].stem if len(sources) == 1 else sources[0].parent.name or "Archive") + ".zip"
        def named(text):
            try:
                name = validate.filename(text)
            except ValueError as e:
                return self.error("That name can't be used", e)
            if not archive.is_archive(name):
                name += ".zip"
            target = fileops.unique(sources[0].parent / name)
            self.work(f"Creating {target.name}…", lambda: archive.create(target, sources), lambda t: (self.toast(f"Created {t.name}"), self.open_path(t)))
        self.prompt("New archive", default, "Create", named, body="Formats: " + ", ".join(f"{k} ({v})" for k, v in archive.FORMATS.items())
                    + f"\nIt is saved next to the files, in {sources[0].parent}.", select=(0, len(default) - 4))


def main() -> int:
    return Archive().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
