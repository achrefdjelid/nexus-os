"""Files: browse folders, manage files, search, the trash, archives and removable drives."""
from __future__ import annotations

import os
import re
import stat
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..core import archive, fileops, guard, openers
from ..core.frame import Frame  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label, run_async
from .openwith import Chooser

ATTRS = ("standard::name,standard::display-name,standard::icon,standard::content-type,standard::size,standard::type,"
         "standard::is-hidden,standard::is-backup,standard::is-symlink,time::modified,trash::orig-path,trash::deletion-date")
PLACES = [("Home", "user-home-symbolic", None), ("Desktop", "user-desktop-symbolic", GLib.UserDirectory.DIRECTORY_DESKTOP),
          ("Documents", "folder-documents-symbolic", GLib.UserDirectory.DIRECTORY_DOCUMENTS),
          ("Downloads", "folder-download-symbolic", GLib.UserDirectory.DIRECTORY_DOWNLOAD),
          ("Music", "folder-music-symbolic", GLib.UserDirectory.DIRECTORY_MUSIC),
          ("Pictures", "folder-pictures-symbolic", GLib.UserDirectory.DIRECTORY_PICTURES),
          ("Videos", "folder-videos-symbolic", GLib.UserDirectory.DIRECTORY_VIDEOS)]
SORTS = {"name": "Name", "modified": "Last modified", "size": "Size", "type": "Type"}
SEARCH_LIMIT = 500


def file_of(info: Gio.FileInfo) -> Gio.File:
    return info.get_attribute_object("standard::file")


def is_dir(info: Gio.FileInfo) -> bool:
    return info.get_file_type() == Gio.FileType.DIRECTORY


def kind(info: Gio.FileInfo) -> str:
    if openers.application(info, file_of(info).get_path() if file_of(info) else None):
        return "Application"
    return Gio.content_type_get_description(info.get_content_type() or "") or ""


def when(info: Gio.FileInfo) -> str:
    m = info.get_modification_date_time()
    if m is None:
        return ""
    m = m.to_local()
    return m.format("%H:%M") if m.format("%F") == GLib.DateTime.new_now_local().format("%F") else m.format("%-d %b %Y")


class FilesWindow:
    def __init__(self, app: "Files", start: Gio.File):
        self.app = app
        self.back, self.forward, self.folder = [], [], None
        self.cut = False
        self.watcher, self.recheck, self.mismatches = None, 0, 0   # see watch()
        self.deep = None  # list store with recursive search results, when a search is shown
        self.thumbs: dict[str, Gdk.Texture] = {}
        self.pool = ThreadPoolExecutor(max_workers=2)
        s = app.settings
        self.hidden, self.sort, self.mode = False, "name", "grid"

        self.dir = Gtk.DirectoryList.new(ATTRS, None)
        self.dir.connect("notify::loading", lambda *_: self.update_status())
        self.dir.connect("notify::error", self.on_list_error)
        self.filter = Gtk.CustomFilter.new(self.visible)
        self.filtered = Gtk.FilterListModel(model=self.dir, filter=self.filter)
        self.sorter = Gtk.CustomSorter.new(self.compare)
        self.selection = Gtk.MultiSelection(model=Gtk.SortListModel(model=self.filtered, sorter=self.sorter))
        self.selection.connect("selection-changed", lambda *_: self.update_status())
        self.selection.connect("items-changed", lambda *_: self.update_status())

        self.grid = Gtk.GridView(model=self.selection, factory=self.factory(self.grid_cell, self.grid_bind), max_columns=24, min_columns=2,
                                 enable_rubberband=True, css_classes=["files"])
        self.grid.connect("activate", lambda _v, pos: self.open_item(self.selection.get_item(pos)))
        self.columns = Gtk.ColumnView(model=self.selection, enable_rubberband=True, show_row_separators=False)
        self.columns.connect("activate", lambda _v, pos: self.open_item(self.selection.get_item(pos)))
        for title, fill, expand in (("Name", self.name_cell, True), ("Size", lambda i: "" if is_dir(i) else fileops.human_size(i.get_size()), False),
                                    ("Modified", when, False), ("Type", kind, False)):
            self.columns.append_column(Gtk.ColumnViewColumn(title=title, expand=expand, resizable=True, factory=self.column_factory(fill)))
        self.views = Gtk.Stack()
        for name, view in (("grid", self.grid), ("list", self.columns)):
            scroll = Gtk.ScrolledWindow(child=view, hscrollbar_policy=Gtk.PolicyType.NEVER if name == "grid" else Gtk.PolicyType.AUTOMATIC)
            self.views.add_named(scroll, name)
            self.add_controllers(view, scroll)
        self.empty = Adw.StatusPage(icon_name="folder-symbolic", title="This folder is empty")
        self.views.add_named(self.empty, "empty")

        # header
        self.crumbs = box(spacing=2, css=("pathbar",))
        self.location = Gtk.Entry(hexpand=True)
        self.location.connect("activate", lambda e: self.go_text(e.get_text()))
        esc = Gtk.EventControllerKey()
        esc.connect("key-pressed", lambda _c, key, *_: key == Gdk.KEY_Escape and (self.path_stack.set_visible_child_name("crumbs") or True))
        self.location.add_controller(esc)
        self.path_stack = Gtk.Stack(hexpand=True)
        self.path_stack.add_named(Gtk.ScrolledWindow(child=self.crumbs, vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.EXTERNAL), "crumbs")
        self.path_stack.add_named(self.location, "entry")
        self.search = Gtk.SearchEntry(placeholder_text="Search this folder — Enter searches subfolders too", hexpand=True)
        self.search.connect("search-changed", self.on_search)
        self.search.connect("activate", lambda *_: self.deep_search())
        self.search.connect("stop-search", lambda *_: self.search_button.set_active(False))
        self.search_bar = Gtk.SearchBar(child=self.search, show_close_button=False)
        self.search_bar.connect_entry(self.search)
        self.search_button = Gtk.ToggleButton(icon_name="system-search-symbolic", tooltip_text="Search (Ctrl+F)")
        self.search_button.bind_property("active", self.search_bar, "search-mode-enabled", 1)
        self.search_button.connect("toggled", lambda b: None if b.get_active() else self.end_search())
        header = Adw.HeaderBar(title_widget=self.path_stack)
        self.b_back = button("go-previous-symbolic", tip="Back (Alt+Left)", click=self.go_back)
        self.b_fwd = button("go-next-symbolic", tip="Forward (Alt+Right)", click=self.go_forward)
        self.b_up = button("go-up-symbolic", tip="Parent folder (Alt+Up)", click=self.go_up)
        for b in (self.b_back, self.b_fwd, self.b_up):
            header.pack_start(b)
        menu = Gio.Menu()
        sec = Gio.Menu()
        sec.append("New folder", "win.new-folder"); sec.append("New file", "win.new-file"); sec.append("Open terminal here", "win.terminal")
        menu.append_section(None, sec)
        sec = Gio.Menu()
        for key, title in SORTS.items():
            sec.append(f"Sort by {title.lower()}", f"win.sort::{key}")
        menu.append_section(None, sec)
        sec = Gio.Menu()
        sec.append("Show hidden files", "win.hidden"); sec.append("Refresh", "win.refresh"); sec.append("Keyboard shortcuts", "win.shortcuts")
        menu.append_section(None, sec)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Menu", primary=True))
        self.mode_button = button("view-list-symbolic", tip="Switch between grid and list", click=self.toggle_mode)
        header.pack_end(self.mode_button)
        header.pack_end(self.search_button)

        # sidebar
        self.places: dict[str, tuple] = {}               # name -> what a click does, the folder
        self.volumes = Gio.VolumeMonitor.get()
        for sig in ("mount-added", "mount-removed", "volume-added", "volume-removed"):
            self.volumes.connect(sig, lambda *_: self.load_places())
        self.volumes.connect("mount-removed", lambda _m, mount: self.gone(mount.get_root()))

        # progress and status
        self.bar = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER, show_text=False)
        self.bar_text = label("", "small")
        self.job = None
        self.progress = Gtk.Revealer(child=box(box(self.bar_text, self.bar, vertical=True, spacing=4, hexpand=True),
                                               button("process-stop-symbolic", tip="Cancel", click=lambda: self.job and self.job.cancelled.set(), css=("flat",)),
                                               spacing=10, css=("statusbar",)))
        self.status = label("", hexpand=True)
        self.free = label("")
        body = box(self.search_bar, self.views, self.progress, box(self.status, self.free, spacing=12, css=("statusbar",)), vertical=True)
        self.views.set_vexpand(True)
        self.frame = Frame(app, "Files", body, header, lambda ident: self.places[ident][0](), wide=180)
        self.win = app.window(self.frame)
        self.win.files = self
        self.menu = Gtk.PopoverMenu(has_arrow=False, halign=Gtk.Align.START)
        self.menu.set_parent(self.views)
        self.actions()
        self.load_places()
        self.go(start, record=False)

    # -- model -------------------------------------------------------------------------------------------------
    def visible(self, info) -> bool:
        if not self.hidden and (info.get_is_hidden() or info.get_is_backup()):
            return False
        openers.application(info, file_of(info).get_path())      # asked first, so that it is sorted and found by its own name
        text = self.search.get_text().strip().casefold()
        return not text or self.deep is not None or text in info.get_display_name().casefold()

    def compare(self, a, b, _data=None) -> int:
        da, db = is_dir(a), is_dir(b)
        if da != db:
            return -1 if da else 1
        if self.sort == "size":
            ka, kb = b.get_size(), a.get_size()
        elif self.sort == "modified":
            ka = b.get_attribute_uint64("time::modified"); kb = a.get_attribute_uint64("time::modified")
        elif self.sort == "type":
            ka, kb = a.get_content_type() or "", b.get_content_type() or ""
        else:
            ka = kb = 0
        if ka == kb:
            ka, kb = a.get_display_name().casefold(), b.get_display_name().casefold()
        return (ka > kb) - (ka < kb)

    def factory(self, setup, bind) -> Gtk.SignalListItemFactory:
        f = Gtk.SignalListItemFactory()
        f.connect("setup", lambda _f, item: setup(item))
        f.connect("bind", lambda _f, item: bind(item))
        return f

    def grid_cell(self, item):
        image = Gtk.Image(pixel_size=56)
        text = label("", xalign=0.5, justify=Gtk.Justification.CENTER, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=2,
                     ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=14, width_chars=14)
        cell = box(image, text, vertical=True, spacing=6)
        cell.image, cell.text = image, text
        item.set_child(cell)
        self.cell_menu(cell, item)

    def grid_bind(self, item):
        info, cell = openers.named(item.get_item()), item.get_child()
        cell.text.set_label(info.get_display_name())
        cell.set_opacity(0.55 if info.get_is_hidden() or (self.cut and file_of(info).get_uri() in self.app.clip_uris) else 1)
        path = file_of(info).get_path()
        ctype = info.get_content_type() or ""
        if path and ctype.startswith("image/") and info.get_size() < 30_000_000:
            if path in self.thumbs:
                cell.image.set_from_paintable(self.thumbs[path])
                return
            self.pool.submit(self.thumbnail, path, item)
        cell.image.set_from_gicon(info.get_icon() or Gio.ThemedIcon.new("text-x-generic"))

    def thumbnail(self, path: str, item):
        try:
            from gi.repository import GdkPixbuf
            texture = Gdk.Texture.new_for_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 112, 112, True))
        except GLib.Error:
            return
        def show():
            if len(self.thumbs) > 400:
                self.thumbs.clear()
            self.thumbs[path] = texture
            info = item.get_item()
            if info is not None and item.get_child() and file_of(info).get_path() == path:
                item.get_child().image.set_from_paintable(texture)
        GLib.idle_add(show)

    def name_cell(self, info):
        return info

    def column_factory(self, fill) -> Gtk.SignalListItemFactory:
        def setup(item):
            if fill == self.name_cell:
                cell = box(Gtk.Image(pixel_size=20), label("", ellipsize=Pango.EllipsizeMode.MIDDLE), spacing=8)
            else:
                cell = label("", "dim")
            item.set_child(cell)
            self.cell_menu(cell, item)

        def bind(item):
            info, cell = openers.named(item.get_item()), item.get_child()
            if fill == self.name_cell:
                cell.get_first_child().set_from_gicon(info.get_icon() or Gio.ThemedIcon.new("text-x-generic"))
                cell.get_last_child().set_label(info.get_display_name())
            else:
                cell.set_label(fill(info))
        return self.factory(setup, bind)

    def cell_menu(self, cell, item):
        click = Gtk.GestureClick(button=3)

        def pressed(g, _n, x, y):
            pos = item.get_position()
            if not self.selection.is_selected(pos):
                self.selection.select_item(pos, True)
            g.set_state(Gtk.EventSequenceState.CLAIMED)
            px, py = cell.translate_coordinates(self.views, x, y)
            self.popup(px, py)
        click.connect("pressed", pressed)
        cell.add_controller(click)
        # Each entry carries its own drag: one that was not chosen before is chosen by it, and empty space goes on drawing the selection frame.
        drag = Gtk.DragSource(actions=Gdk.DragAction.COPY | Gdk.DragAction.MOVE)

        def prepare(source, x, y):
            if not self.selection.is_selected(item.get_position()):
                self.selection.select_item(item.get_position(), True)
            chosen = self.selected()
            source.set_icon(Gtk.WidgetPaintable.new(cell).get_current_image(), int(x), int(y))
            return Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_list([file_of(i) for i in chosen])) if chosen else None
        drag.connect("prepare", prepare)
        cell.add_controller(drag)

    def add_controllers(self, view, scroll):
        click = Gtk.GestureClick(button=3)
        def pressed(_g, _n, x, y):
            self.selection.unselect_all()
            self.popup(*scroll.translate_coordinates(self.views, x, y))
        click.connect("pressed", pressed)
        scroll.add_controller(click)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
        drop.connect("drop", lambda _t, value, *_: self.dropped(value.get_files()))
        drop.connect("enter", lambda *_: scroll.add_css_class("drop-target") or Gdk.DragAction.COPY)
        drop.connect("leave", lambda *_: scroll.remove_css_class("drop-target"))
        scroll.add_controller(drop)

    def popup(self, x, y):
        menu = Gio.Menu()
        chosen = self.selected()
        trash = self.in_trash()
        def section(*rows):
            sec = Gio.Menu()
            for text, action in rows:
                sec.append(text, f"win.{action}")
            menu.append_section(None, sec)
        if trash:
            section(*([("Restore", "restore"), ("Delete forever", "delete")] if chosen else []), ("Empty the trash", "empty-trash"))
        elif chosen:
            section(("Open", "open"), ("Open with…", "open-with"))
            section(("Cut", "cut"), ("Copy", "copy"), ("Rename…", "rename"), ("Move to trash", "trash"))
            section(("Extract here", "extract") if len(chosen) == 1 and archive.is_archive(chosen[0].get_name()) else ("Compress…", "compress"), *([("Send to a phone…", "share")] if all(i.get_file_type() == Gio.FileType.REGULAR for i in chosen) else []))
            section(("Properties", "properties"),)
        else:
            section(("New folder", "new-folder"), ("New file", "new-file"), ("Paste", "paste"))
            section(("Select all", "select-all"), ("Open terminal here", "terminal"), ("Properties", "properties"))
        self.menu.set_menu_model(menu)
        rect = Gdk.Rectangle(); rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        self.menu.set_pointing_to(rect)
        self.menu.popup()

    def selected(self) -> list[Gio.FileInfo]:
        bits = self.selection.get_selection()
        return [self.selection.get_item(bits.get_nth(i)) for i in range(bits.get_size())]

    def selected_paths(self) -> list[Path]:
        return [Path(p) for p in (file_of(i).get_path() for i in self.selected()) if p]

    # -- navigation --------------------------------------------------------------------------------------------
    def in_trash(self) -> bool:
        return self.folder is not None and self.folder.get_uri_scheme() == "trash"

    def path(self) -> Path | None:
        p = self.folder.get_path() if self.folder else None
        return Path(p) if p else None

    def go(self, folder: Gio.File, record=True):
        if self.folder is not None and record and not folder.equal(self.folder):
            self.back.append(self.folder); self.forward.clear()
        self.folder = folder
        if self.search_button.get_active():
            self.search_button.set_active(False)
        self.end_search()
        self.dir.set_file(folder)
        self.watch(folder)
        self.load_crumbs()
        self.path_stack.set_visible_child_name("crumbs")
        self.b_back.set_sensitive(bool(self.back)); self.b_fwd.set_sensitive(bool(self.forward))
        self.b_up.set_sensitive(folder.get_parent() is not None)
        self.win.set_title(self.folder_name(folder))
        self.mark_place()
        self.update_status()

    def watch(self, folder: Gio.File):
        """Keep the listing honest when files appear by being renamed into place.

        The list model watches the folder itself, but it asks for a new file's details a moment after the file is
        created. A program that writes "name.part" and renames it to "name" at once (this app's own copy does, so do
        most editors when they save) has renamed the file by then: the question fails, the rename refers to a file
        the model never listed, and the new file stays invisible until the folder is opened again. So every change
        is followed, a little later, by a comparison of the listing with the folder; a difference that is still there
        on the second look reloads the listing.
        """
        if self.watcher is not None:
            self.watcher.cancel()
        self.watcher, self.mismatches, self.stale = None, 0, False
        if folder.get_path() is None:
            return
        try:
            self.watcher = folder.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error:
            return
        self.watcher.connect("changed", self.folder_changed)

    def folder_changed(self, _watcher, file, _other, event):
        """The model doesn't look at a file again when only its content changes; the name and the picture of an application stand in there."""
        if event == Gio.FileMonitorEvent.CHANGES_DONE_HINT and (file.get_basename() or "").endswith(".desktop"):
            self.stale = True
        self.compare_soon()

    def relist_trash(self):
        """The trash is not a folder on disk that watch() could compare against: list it again after changing it."""
        def again():
            if self.in_trash():
                self.dir.set_file(None)
                self.dir.set_file(self.folder)
            return False
        GLib.timeout_add(400, again)

    def compare_soon(self):
        if not self.recheck:
            self.recheck = GLib.timeout_add(500, self.compare_listing)

    def compare_listing(self):
        self.recheck = 0
        path = self.path()
        if path is None:
            return False
        if self.dir.is_loading():
            self.compare_soon()
            return False
        try:
            on_disk = set(os.listdir(path))
        except OSError:
            return False
        listed = {self.dir.get_item(i).get_name() for i in range(self.dir.get_n_items())}
        if on_disk == listed and not self.stale:
            self.mismatches = 0
        elif self.mismatches == 0 and not self.stale:
            self.mismatches = 1                # the model may still be catching up: look once more
            self.compare_soon()
        else:
            self.mismatches, self.stale = 0, False
            self.dir.set_file(None)
            self.dir.set_file(self.folder)
        return False

    @staticmethod
    def folder_name(folder: Gio.File) -> str:
        if folder.get_uri_scheme() == "trash":
            return "Trash"
        if folder.get_path() == str(Path.home()):
            return "Home"
        return folder.get_basename() if folder.get_parent() else "Computer"

    def go_text(self, text: str):
        text = text.strip()
        f = Gio.File.new_for_uri(text) if "://" in text else Gio.File.new_for_path(os.path.expanduser(text))
        if f.query_file_type(Gio.FileQueryInfoFlags.NONE, None) == Gio.FileType.DIRECTORY:
            self.go(f)
        elif f.query_exists(None) and f.get_parent():
            self.go(f.get_parent())
        else:
            self.app.toast("That location doesn't exist")

    def go_back(self):
        if self.back:
            self.forward.append(self.folder); self.go(self.back.pop(), record=False)

    def go_forward(self):
        if self.forward:
            self.back.append(self.folder); self.go(self.forward.pop(), record=False)

    def go_up(self):
        if self.folder.get_parent():
            self.go(self.folder.get_parent())

    def load_crumbs(self):
        while c := self.crumbs.get_first_child():
            self.crumbs.remove(c)
        chain, f = [], self.folder
        while f is not None:
            chain.append(f); f = f.get_parent()
        home = Gio.File.new_for_path(str(Path.home()))
        chain.reverse()
        if any(c.equal(home) for c in chain):
            chain = chain[next(i for i, c in enumerate(chain) if c.equal(home)):]
        for n, f in enumerate(chain):
            b = button(label=self.folder_name(f), click=lambda f=f: self.go(f), css=("flat",))
            if n == len(chain) - 1:
                b.add_css_class("heading")
            self.crumbs.append(b)
            if n < len(chain) - 1:
                self.crumbs.append(label("/", "dim"))
        self.location.set_text(self.folder.get_path() or self.folder.get_uri())

    def mark_place(self):
        """Light the entry of the folder that is shown."""
        self.frame.choose(next((k for k, (_go, f) in self.places.items() if f is not None and self.folder is not None and f.equal(self.folder)), None))

    def load_places(self):
        self.places, items, extras = {}, [], {}

        def row(text, icon, go, file=None, extra=None):
            ident = f"{len(items)}"
            items.append((ident, text, icon))
            self.places[ident] = go, file
            if extra:
                extras[ident] = extra
        for text, icon, special in PLACES:
            p = GLib.get_user_special_dir(special) if special is not None else str(Path.home())
            if p and os.path.isdir(p) and (special is None or p != str(Path.home())):
                f = Gio.File.new_for_path(p)
                row(text, icon, lambda f=f: self.go(f), f)
        trash = Gio.File.new_for_uri("trash:///")
        row("Trash", "user-trash-symbolic", lambda: self.go(trash), trash)
        root = Gio.File.new_for_path("/")
        row("Computer", "drive-harddisk-symbolic", lambda: self.go(root), root)
        seen = set()
        for m in self.volumes.get_mounts():
            if m.is_shadowed():
                continue
            seen.add(m.get_volume())
            f = m.get_root()
            eject = (lambda m=m: button("media-eject-symbolic", tip=f"Safely remove {m.get_name()}", css=("flat",), click=lambda: self.unmount(m))) if m.can_unmount() else None
            row(m.get_name(), "drive-removable-media-symbolic", lambda f=f: self.go(f), f, eject)
        for v in self.volumes.get_volumes():
            if v not in seen and v.can_mount():
                row(v.get_name(), "drive-removable-media-symbolic", lambda v=v: self.mount(v))
        self.frame.set_items(items, extras=extras)
        self.mark_place()

    def mount(self, volume):
        def done(v, res):
            try:
                v.mount_finish(res)
                self.go(v.get_mount().get_root())
            except GLib.Error as e:
                self.app.error(f"Couldn't open {volume.get_name()}", e)
        volume.mount(Gio.MountMountFlags.NONE, Gtk.MountOperation(parent=self.win), None, done)

    def gone(self, root: Gio.File):
        """A drive was taken out while its files were on show."""
        if self.folder and (self.folder.has_prefix(root) or self.folder.equal(root)):
            self.go(Gio.File.new_for_path(str(Path.home())))

    def unmount(self, mount):
        def done(m, res):
            try:
                m.eject_with_operation_finish(res) if m.can_eject() else m.unmount_with_operation_finish(res)
                self.app.toast(f"{mount.get_name()} can be removed now")
            except GLib.Error as e:
                self.app.error(f"Couldn't remove {mount.get_name()}", e)
        if self.folder.has_prefix(mount.get_root()) or self.folder.equal(mount.get_root()):
            self.go(Gio.File.new_for_path(str(Path.home())))
        op = Gtk.MountOperation(parent=self.win)
        (mount.eject_with_operation if mount.can_eject() else mount.unmount_with_operation)(Gio.MountUnmountFlags.NONE, op, None, done)

    def on_list_error(self, *_):
        err = self.dir.get_error()
        if err is not None:
            self.empty.set_title("This folder can't be opened"); self.empty.set_description(err.message)
            self.views.set_visible_child_name("empty")

    def update_status(self):
        n = self.selection.get_n_items()
        chosen = self.selected()
        if self.dir.get_error() is None:
            if n == 0 and not self.dir.is_loading():
                searching = bool(self.search.get_text().strip())
                self.empty.set_title("Nothing found" if searching else "The trash is empty" if self.in_trash() else "This folder is empty")
                self.empty.set_description("Press Enter to search in subfolders too." if searching and self.deep is None else "")
                self.empty.set_icon_name("system-search-symbolic" if searching else "user-trash-symbolic" if self.in_trash() else "folder-symbolic")
                self.views.set_visible_child_name("empty")
            else:
                self.views.set_visible_child_name(self.mode)
        if chosen:
            size = sum(i.get_size() for i in chosen if not is_dir(i))
            text = f"{len(chosen)} selected" + (f" · {fileops.human_size(size)}" if size else "")
            if len(chosen) == 1:
                text = chosen[0].get_display_name() + (f" · {fileops.human_size(size)}" if not is_dir(chosen[0]) else "")
        else:
            text = "Loading…" if self.dir.is_loading() else f"{n} item{'' if n == 1 else 's'}"
        self.status.set_label(text)
        p = self.path()
        try:
            self.free.set_label(f"{fileops.human_size(os.statvfs(p).f_bavail * os.statvfs(p).f_frsize)} free" if p else "")
        except OSError:
            self.free.set_label("")
        for name, on in (("open", chosen), ("open-with", len(chosen) == 1), ("cut", chosen and p), ("copy", chosen), ("rename", len(chosen) == 1 and p),
                         ("trash", chosen and p), ("delete", chosen), ("compress", chosen and p), ("share", chosen and p), ("extract", len(chosen) == 1 and p),
                         ("paste", p is not None), ("new-folder", p is not None), ("new-file", p is not None), ("terminal", p is not None),
                         ("restore", chosen and self.in_trash()), ("empty-trash", self.in_trash() and n)):
            self.win.lookup_action(name).set_enabled(bool(on))

    # -- search ------------------------------------------------------------------------------------------------
    def on_search(self, *_):
        if self.deep is not None:
            self.end_search(keep_text=True)
        self.filter.changed(Gtk.FilterChange.DIFFERENT)
        self.update_status()

    def end_search(self, keep_text=False):
        if self.deep is not None:
            self.deep = None
            self.filtered.set_model(self.dir)
        if not keep_text and self.search.get_text():
            self.search.set_text("")
        self.filter.changed(Gtk.FilterChange.DIFFERENT)

    def deep_search(self):
        text, root = self.search.get_text().strip().casefold(), self.path()
        if not text or root is None:
            return
        store = Gio.ListStore.new(Gio.FileInfo)
        self.deep = store
        self.filtered.set_model(store)
        self.status.set_label("Searching…")

        def work():
            found = []
            for folder, dirs, names in os.walk(root):
                dirs[:] = [d for d in dirs if self.hidden or not d.startswith(".")]
                for name in dirs + names:
                    if text in name.casefold() and (self.hidden or not name.startswith(".")):
                        f = Gio.File.new_for_path(os.path.join(folder, name))
                        try:
                            info = f.query_info(ATTRS, Gio.FileQueryInfoFlags.NONE, None)
                        except GLib.Error:
                            continue
                        info.set_attribute_object("standard::file", f)
                        found.append(info)
                        if len(found) >= SEARCH_LIMIT:
                            return found
                if self.deep is not store:
                    return found
            return found

        def done(found):
            if self.deep is store:
                store.splice(0, 0, found)
                self.update_status()
                more = " (showing the first 500)" if len(found) >= SEARCH_LIMIT else ""
                self.status.set_label(f"{len(found)} found in {self.folder_name(self.folder)} and its subfolders{more}")
        run_async(work, done)

    # -- actions -----------------------------------------------------------------------------------------------
    def actions(self):
        w, app = self.win, self.app
        def add(name, run, *keys):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_: run())
            w.add_action(a)
            if keys:
                app.set_accels_for_action(f"win.{name}", list(keys))
        add("open", lambda: [self.open_item(i) for i in self.selected()[:12]]); add("open-with", self.open_with)
        add("cut", lambda: self.copy(True), "<Control>x"); add("copy", lambda: self.copy(False), "<Control>c"); add("paste", self.paste, "<Control>v")
        add("rename", self.rename, "F2"); add("trash", self.trash, "Delete"); add("delete", self.delete, "<Shift>Delete")
        add("new-folder", self.new_folder, "<Control><Shift>n"); add("new-file", self.new_file); add("compress", self.compress); add("share", lambda: GLib.spawn_async(["/usr/bin/ashref-app", "share", *(str(p) for p in self.selected_paths())]))
        add("extract", self.extract); add("properties", self.properties, "<Alt>Return"); add("terminal", self.terminal)
        add("select-all", lambda: self.selection.select_all(), "<Control>a"); add("refresh", lambda: self.go(self.folder, record=False), "F5", "<Control>r")
        add("back", self.go_back, "<Alt>Left"); add("forward", self.go_forward, "<Alt>Right"); add("up", self.go_up, "<Alt>Up", "BackSpace")
        add("location", self.edit_location, "<Control>l"); add("find", lambda: self.search_button.set_active(True), "<Control>f")
        add("restore", self.restore); add("empty-trash", self.empty_trash); add("shortcuts", self.shortcuts, "<Control>question")
        add("new-window", lambda: FilesWindow(app, self.folder).win.present(), "<Control>n")
        hidden = Gio.SimpleAction.new_stateful("hidden", None, GLib.Variant("b", False))
        def toggle_hidden(a, _p):
            self.hidden = not self.hidden
            a.set_state(GLib.Variant("b", self.hidden)); self.filter.changed(Gtk.FilterChange.DIFFERENT)
        hidden.connect("activate", toggle_hidden)
        w.add_action(hidden); app.set_accels_for_action("win.hidden", ["<Control>h"])
        sort = Gio.SimpleAction.new_stateful("sort", GLib.VariantType("s"), GLib.Variant("s", "name"))
        def set_sort(a, value):
            self.sort = value.get_string(); a.set_state(value); self.sorter.changed(Gtk.SorterChange.DIFFERENT)
        sort.connect("activate", set_sort)
        w.add_action(sort)

    def edit_location(self):
        self.path_stack.set_visible_child_name("entry")
        self.location.grab_focus()

    def toggle_mode(self):
        self.mode = "list" if self.mode == "grid" else "grid"
        self.mode_button.set_icon_name("view-grid-symbolic" if self.mode == "list" else "view-list-symbolic")
        self.update_status()

    def open_item(self, info):
        f = file_of(info)
        if is_dir(info) and not self.in_trash():
            self.go(f)
        elif self.in_trash():
            self.app.toast("Restore the item to open it")
        elif openers.application(info, f.get_path()):
            own = Gio.DesktopAppInfo.new_from_filename(f.get_path())
            self.guard(f"Couldn't open {info.get_display_name()}", lambda: guard.start(guard.command(self.app.settings, own)))
        else:
            try:
                openers.launch(f, self.win.get_display().get_app_launch_context())
            except GLib.Error as e:
                self.app.error(f"Couldn't open {info.get_display_name()}", e)

    def open_with(self):
        info = self.selected()[0]
        d = Adw.Dialog(title="Open with", content_width=430)
        view = Adw.ToolbarView(content=Chooser(file_of(info), info.get_content_type() or "application/octet-stream", d.close, lambda e: self.app.error("Couldn't start the application", e)))
        view.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Open with", subtitle=info.get_display_name())))
        d.set_child(view)
        d.present(self.win)

    def copy(self, cut: bool):
        files = [file_of(i) for i in self.selected()]
        if not files:
            return
        self.cut = cut
        self.app.clip_uris = {f.get_uri() for f in files}
        self.win.get_clipboard().set_content(Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_list(files)))
        self.app.toast(f"{len(files)} item{'' if len(files) == 1 else 's'} ready to {'move' if cut else 'copy'}")

    def paste(self):
        target = self.path()
        if target is None:
            return
        def got(clip, res):
            try:
                files = clip.read_value_finish(res).get_files()
            except GLib.Error:
                self.app.toast("There's nothing to paste")
                return
            sources = [Path(f.get_path()) for f in files if f.get_path()]
            moving = self.cut and {f.get_uri() for f in files} == self.app.clip_uris
            self.transfer(sources, target, moving)
            if moving:
                self.cut = False; self.app.clip_uris = set()
        self.win.get_clipboard().read_value_async(Gdk.FileList, GLib.PRIORITY_DEFAULT, None, got)

    def dropped(self, files) -> bool:
        target = self.path()
        sources = [Path(f.get_path()) for f in files if f.get_path()]
        sources = [s for s in sources if target and s.parent != target]
        if not sources or target is None:
            return False
        try:
            same = all(os.stat(s.parent).st_dev == os.stat(target).st_dev for s in sources)
        except OSError:
            same = False
        self.transfer(sources, target, same)
        return True

    def transfer(self, sources: list[Path], target: Path, move: bool):
        if not sources:
            return
        if self.job is not None:
            self.app.toast("Wait for the current operation to finish")
            return
        verb = "Moving" if move else "Copying"
        def progress(done, total, name):
            GLib.idle_add(lambda: (self.bar.set_fraction(done / total if total else 0), self.bar_text.set_label(f"{verb} {name}")) and False)
        self.job = job = fileops.Job(progress=progress)
        self.bar.set_fraction(0); self.bar_text.set_label(f"{verb}…"); self.progress.set_reveal_child(True)
        def finish(result):
            self.job = None
            self.progress.set_reveal_child(False)
            if isinstance(result, fileops.Cancelled):
                self.app.toast("Cancelled")
            elif isinstance(result, Exception):
                self.app.error(f"{verb} didn't finish", result)
            elif job.errors:
                self.app.error("Some items were skipped", "\n".join(job.errors[:8]))
            else:
                self.app.toast(f"{len(result)} item{'' if len(result) == 1 else 's'} {'moved' if move else 'copied'}")
        run_async(lambda: (fileops.move if move else fileops.copy)(sources, target, job), finish, finish)

    def guard(self, heading: str, work, done=None):
        """Run a quick file operation and show a dialog if it fails."""
        try:
            result = work()
        except (OSError, ValueError, GLib.Error, archive.ArchiveError) as e:
            self.app.error(heading, e)
            return None
        if done:
            done(result)
        return result

    def select_path(self, path: Path):
        def find():
            for i in range(self.selection.get_n_items()):
                if file_of(self.selection.get_item(i)).get_path() == str(path):
                    self.selection.select_item(i, True)
                    (self.grid if self.mode == "grid" else self.columns).scroll_to(i, *((Gtk.ListScrollFlags.FOCUS, None) if self.mode == "grid" else (None, Gtk.ListScrollFlags.FOCUS, None)))
                    return False
            return False
        GLib.timeout_add(350, find)

    def new_folder(self):
        self.app.prompt("New folder", "New folder", "Create", lambda name: self.guard("Couldn't create the folder", lambda: fileops.new_folder(self.path(), name), self.select_path))

    def new_file(self):
        self.app.prompt("New file", "New file.txt", "Create", lambda name: self.guard("Couldn't create the file", lambda: fileops.new_file(self.path(), name), self.select_path), select=(0, 8))

    def rename(self):
        info, path = self.selected()[0], self.selected_paths()[0]
        if openers.application(info, str(path)):          # the name it is shown with, not the one of the file
            old = info.get_display_name()
            self.app.prompt("Rename", old, "Rename", lambda name: self.guard("Couldn't rename", lambda: fileops.name_launcher(path, name)), select=(0, len(old)))
            return
        stem = len(path.name) - len("".join(path.suffixes[-1:])) if path.is_file() else len(path.name)
        self.app.prompt("Rename", path.name, "Rename", lambda name: self.guard("Couldn't rename", lambda: fileops.rename(path, name), self.select_path), select=(0, stem or len(path.name)))

    def trash(self):
        if self.in_trash():
            return self.delete()
        paths = self.selected_paths()
        if paths:
            self.guard("Couldn't move to the trash", lambda: fileops.trash(paths), lambda _r: self.app.toast(f"{len(paths)} item{'' if len(paths) == 1 else 's'} moved to the trash"))

    def delete(self):
        chosen = self.selected()
        if not chosen:
            return
        names = chosen[0].get_display_name() if len(chosen) == 1 else f"{len(chosen)} items"
        def run():
            def work():
                for i in chosen:
                    f = file_of(i)
                    fileops.delete_forever([Path(f.get_path())]) if f.get_path() and not self.in_trash() else self.delete_gio(f)
            run_async(work, lambda _r: (self.app.toast("Deleted"), self.relist_trash()), lambda e: self.app.error("Couldn't delete", e))
        self.app.confirm(f"Delete {names} forever?", "This can't be undone.", "Delete", run)

    def delete_gio(self, f: Gio.File):
        if f.query_file_type(Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None) == Gio.FileType.DIRECTORY:
            for child in f.enumerate_children("standard::name", Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None):
                self.delete_gio(f.get_child(child.get_name()))
        f.delete(None)

    def restore(self):
        failed = []
        for info in self.selected():
            orig = info.get_attribute_byte_string("trash::orig-path")
            try:
                if not orig:
                    raise GLib.Error("the original location is unknown")
                dest = fileops.unique(Path(orig))
                dest.parent.mkdir(parents=True, exist_ok=True)
                file_of(info).move(Gio.File.new_for_path(str(dest)), Gio.FileCopyFlags.NOFOLLOW_SYMLINKS, None, None, None)
            except (GLib.Error, OSError) as e:
                failed.append(f"{info.get_display_name()}: {getattr(e, 'message', e)}")
        self.relist_trash()
        if failed:
            self.app.error("Some items couldn't be restored", "\n".join(failed))
        else:
            self.app.toast("Restored")

    def empty_trash(self):
        def run():
            items = [file_of(self.selection.get_item(i)) for i in range(self.selection.get_n_items())]
            run_async(lambda: [self.delete_gio(f) for f in items], lambda _r: (self.app.toast("The trash is empty"), self.relist_trash()), lambda e: (self.relist_trash(), self.app.error("Couldn't empty the trash", e)))
        self.app.confirm("Empty the trash?", "Everything in the trash will be deleted forever.", "Empty", run)

    def compress(self):
        paths, folder = self.selected_paths(), self.path()
        name = (paths[0].stem if len(paths) == 1 else folder.name or "Archive") + ".zip"
        body = "End the name with " + ", ".join(archive.FORMATS) + " to choose the format."
        def run(text):
            def work():
                return archive.create(fileops.unique(folder / fileops_name(text)), paths)
            self.bar_text.set_label("Compressing…"); self.bar.pulse(); self.progress.set_reveal_child(True)
            def finish(result):
                self.progress.set_reveal_child(False)
                if isinstance(result, Exception):
                    self.app.error("Couldn't create the archive", result)
                else:
                    self.select_path(result)
            run_async(work, finish, finish)
        self.app.prompt("Compress", name, "Create", run, body=body, select=(0, len(name) - 4))

    def extract(self):
        src, folder = self.selected_paths()[0], self.path()
        self.bar_text.set_label(f"Extracting {src.name}…"); self.bar.pulse(); self.progress.set_reveal_child(True)
        def finish(result):
            self.progress.set_reveal_child(False)
            if isinstance(result, Exception):
                self.app.error("Couldn't extract the archive", result)
            else:
                self.select_path(result)
        run_async(lambda: archive.extract(src, folder), finish, finish)

    def terminal(self):
        self.guard("Couldn't open the terminal", lambda: GLib.spawn_async(["ashref-app", "terminal", f"--cwd={self.path()}"], flags=GLib.SpawnFlags.SEARCH_PATH))

    def properties(self):
        chosen = self.selected()
        info = openers.named(chosen[0]) if chosen else self.folder.query_info(ATTRS, Gio.FileQueryInfoFlags.NONE, None)
        f = file_of(chosen[0]) if chosen else self.folder
        group = Adw.PreferencesGroup()
        def row(title, value):
            r = Adw.ActionRow(title=title, subtitle=value, subtitle_selectable=True, css_classes=["property"])
            group.add(r)
            return r
        row("Name", info.get_display_name() if chosen else self.folder_name(self.folder))
        row("Type", kind(info) or "Unknown")
        size = row("Size", "Calculating…" if is_dir(info) else f"{fileops.human_size(info.get_size())} ({info.get_size():,} bytes)")
        row("Location", (f.get_parent().get_path() or f.get_parent().get_uri()) if f.get_parent() else "/")
        if info.get_modification_date_time():
            row("Modified", info.get_modification_date_time().to_local().format("%-d %B %Y, %H:%M"))
        if chosen and not is_dir(info) and not openers.application(info, f.get_path()):
            now = Gio.AppInfo.get_default_for_type(info.get_content_type() or "application/octet-stream", False)
            opens = row("Opens with", now.get_display_name() if now else "Nothing yet")
            opens.add_suffix(button(label="Change…", css=("flat",), click=lambda: (d.close(), self.open_with())))
        path = f.get_path()
        if path:
            try:
                st = os.lstat(path)
                import grp, pwd
                def name(fn, i):
                    try:
                        return fn(i)[0]
                    except KeyError:
                        return str(i)
                row("Owner", f"{name(pwd.getpwuid, st.st_uid)} : {name(grp.getgrgid, st.st_gid)}")
                row("Permissions", f"{stat.filemode(st.st_mode)}  ({stat.S_IMODE(st.st_mode):o})")
                if stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid():
                    sw = Adw.SwitchRow(title="Allow running as a program", active=bool(st.st_mode & stat.S_IXUSR))
                    sw.connect("notify::active", lambda s, _p: self.guard("Couldn't change the permissions", lambda: os.chmod(
                        path, (os.stat(path).st_mode | 0o111) if s.get_active() else (os.stat(path).st_mode & ~0o111))))
                    group.add(sw)
            except OSError:
                pass
            if is_dir(info):
                run_async(lambda: fileops.tree_size(Path(path)), lambda n: size.set_subtitle(f"{fileops.human_size(n)} ({n:,} bytes)"), lambda e: size.set_subtitle("Unknown"))
        d = Adw.Dialog(title="Properties", content_width=420)
        view = Adw.ToolbarView(content=box(group, vertical=True, margin_top=6, margin_bottom=18, margin_start=18, margin_end=18))
        view.add_top_bar(Adw.HeaderBar())
        d.set_child(view)
        d.present(self.win)

    def shortcuts(self):
        rows = [("Ctrl+L", "Type a location"), ("Ctrl+F", "Search"), ("Ctrl+H", "Show hidden files"), ("Ctrl+N", "New window"), ("Ctrl+Shift+N", "New folder"),
                ("F2", "Rename"), ("Delete", "Move to trash"), ("Shift+Delete", "Delete forever"), ("Ctrl+C / X / V", "Copy, cut, paste"),
                ("Alt+Left / Right / Up", "Back, forward, parent folder"), ("Alt+Return", "Properties"), ("F5", "Refresh")]
        group = Adw.PreferencesGroup()
        for keys, what in rows:
            r = Adw.ActionRow(title=what); r.add_suffix(label(keys, ("dim", "mono"))); group.add(r)
        d = Adw.Dialog(title="Keyboard shortcuts", content_width=420)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box(group, vertical=True, margin_top=6, margin_bottom=18, margin_start=18, margin_end=18),
                                                          propagate_natural_height=True, max_content_height=520))
        view.add_top_bar(Adw.HeaderBar()); d.set_child(view); d.present(self.win)


def fileops_name(text: str) -> str:
    from ..core import validate
    name = validate.filename(text)
    return name if archive.is_archive(name) else name + ".zip"


class Files(AshrefApp):
    name = "Files"
    size = (1000, 660)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.clip_uris: set[str] = set()

    def build(self):
        return FilesWindow(self, Gio.File.new_for_path(str(Path.home()))).win

    def do_open(self, files, _n, _hint):
        for f in files:
            if f.query_file_type(Gio.FileQueryInfoFlags.NONE, None) != Gio.FileType.DIRECTORY and f.get_uri_scheme() != "trash":
                f = f.get_parent() if f.query_exists(None) and f.get_parent() else Gio.File.new_for_path(str(Path.home()))       # a stick can be gone again by now
            FilesWindow(self, f).win.present()


def main() -> int:
    return Files().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
