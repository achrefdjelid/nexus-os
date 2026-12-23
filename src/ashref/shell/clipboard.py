"""Super + V: everything that was copied, to be chosen and pasted again."""
from __future__ import annotations

import shutil
import subprocess
import time

from ..core import clipboard, ui
from ..core.clipboard import History
from ..core.ui import Gdk, GdkPixbuf, GLib, Gtk, Pango, box, button, label
from .layer import Overlay

SIGNS = {"text": "text-x-generic-symbolic", "link": "insert-link-symbolic", "image": "image-x-generic-symbolic", "files": "folder-symbolic"}
EMPTY = {"": "Text, links, pictures and files you copy appear here.", "text": "No text has been copied yet.", "link": "No link has been copied yet.",
         "image": "No picture has been copied yet.", "files": "No file has been copied yet."}


def read(limit: int = clipboard.MAX_PICTURE) -> tuple[str, bytes] | None:
    """What is on the clipboard now, in the format worth keeping. Password managers mark what they copy; that is left alone."""
    def paste(*args) -> bytes:
        return subprocess.run(["wl-paste", "--no-newline", *args], capture_output=True, timeout=10).stdout
    types = paste("--list-types").decode("utf-8", "replace").split("\n")
    if "x-kde-passwordManagerHint" in types and paste("--type", "x-kde-passwordManagerHint").strip() == b"secret":
        return None
    kind = clipboard.choose(types)
    if not kind:
        return None
    data = paste("--type", kind)
    return (kind, data) if 0 < len(data) <= limit else None


def write(kind: str, data: bytes) -> None:
    subprocess.run(["wl-copy", "--type", kind], input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=True)


class Clipboard(Overlay):
    kind = "clipboard"

    def __init__(self, shell):
        super().__init__(shell)
        self.history = History(limit=shell.settings.get("clipboard.limit"))
        self.small: dict[str, Gdk.Texture] = {}          # thumbnails of copied pictures
        self.show = ""
        self.entry = Gtk.Entry(placeholder_text="Search what you copied", css_classes=["nx-search"], primary_icon_name="edit-paste-symbolic", hexpand=True)
        self.entry.connect("changed", lambda *_: self.load())
        self.entry.connect("activate", lambda *_: (r := self.list.get_selected_row()) and self.pick(r))
        self.tabs = box(spacing=4, css=("clip-tabs",))
        first = None
        for kind, name in clipboard.KINDS:
            b = Gtk.ToggleButton(label=name, css_classes=["flat", "clip-tab"], group=first, active=not kind, focus_on_click=False)
            first = first or b
            b.connect("toggled", lambda b, kind=kind: b.get_active() and self.choose(kind))
            self.tabs.append(b)
        self.first = first
        self.list = Gtk.ListBox(css_classes=["nx-results"], activate_on_single_click=True)
        self.list.connect("row-activated", lambda _l, r: self.pick(r))
        self.none = label("", "dim", xalign=0.5, margin_top=40, margin_bottom=40, wrap=True, justify=Gtk.Justification.CENTER)
        self.list.set_placeholder(self.none)
        self.card.append(box(self.entry, css=("nx-searchbar",)))
        self.card.append(self.tabs)
        self.scroller = Gtk.ScrolledWindow(child=self.list, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.card.append(self.scroller)
        self.card.append(box(label("Enter pastes · pinned entries stay after signing out", ("dim", "small"), hexpand=True, ellipsize=Pango.EllipsizeMode.END),
                             button(label="Clear", tip="Remove everything that isn't pinned", click=lambda: (self.history.clear(), self.load()), css=("flat", "small")), css=("nx-foot",)))
        self.card.set_size_request(500, 560)

    def refresh(self):
        self.place("middle")
        self.entry.set_text("")
        self.first.set_active(True)
        self.load()
        self.entry.grab_focus()

    def choose(self, kind: str):
        self.show = kind
        self.load()

    # -- the list
    def load(self):
        self.list.remove_all()
        query = self.entry.get_text()
        self.none.set_label("Nothing matches these words." if query else EMPTY[self.show])
        for item in self.history.search(query, self.show)[:100]:
            self.list.append(self.row(item))
        have = {i["id"] for i in self.history.items}
        self.small = {k: v for k, v in self.small.items() if k in have}
        if first := self.list.get_row_at_index(0):
            self.list.select_row(first)
        self.scroller.get_vadjustment().set_value(0)

    def row(self, item: dict) -> Gtk.ListBoxRow:
        kind = item["kind"]
        if kind == "image":
            what = Gtk.Picture(content_fit=Gtk.ContentFit.SCALE_DOWN, halign=Gtk.Align.START, can_shrink=True, css_classes=["clip-picture"])
            what.set_size_request(-1, 92)
            what.update_property([Gtk.AccessibleProperty.LABEL], ["Copied picture"])
            self.thumbnail(item, what)
            about = f"Picture · {item['size'][0]} × {item['size'][1]}" if item["size"][0] else "Picture"
        elif kind == "files":
            n = len(item["files"])
            what = label(", ".join(item["text"].split("\n"))[:300], lines=2, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, ellipsize=Pango.EllipsizeMode.END)
            about = "File" if n == 1 else f"{n} files"
        else:
            text = item["text"].strip()
            what = label(" ".join(text.split())[:300], lines=3, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, ellipsize=Pango.EllipsizeMode.END)
            lines = text.count("\n") + 1
            about = "Link" if kind == "link" else f"Text · {lines} lines" if lines > 1 else "Text"
        ident = item["id"]
        pin = button("view-pin-symbolic", tip="Unpin" if item["pinned"] else "Pin: keep it, also after signing out", click=lambda: (self.history.toggle_pin(ident), self.load()),
                     css=("flat", "circular") + (("pinned",) if item["pinned"] else ()))
        drop = button("window-close-symbolic", tip="Remove", click=lambda: (self.history.remove(ident), self.load()), css=("flat", "circular"))
        words = box(what, label(f"{about} · {clipboard.ago(item['time'])}", ("dim", "small")), vertical=True, spacing=3, hexpand=True)
        row = Gtk.ListBoxRow(child=box(Gtk.Image(icon_name=SIGNS[kind], valign=Gtk.Align.START, margin_top=3, css_classes=["dim"]), words, pin, drop, spacing=10))
        for b in (pin, drop):
            b.set_valign(Gtk.Align.CENTER)
        row.item = item
        return row

    def thumbnail(self, item: dict, picture: Gtk.Picture):
        ident, path = item["id"], self.history.picture(item)
        if ident in self.small:
            picture.set_paintable(self.small[ident])
        elif path:
            def done(pixbuf):
                self.small[ident] = Gdk.Texture.new_for_pixbuf(pixbuf)
                picture.set_paintable(self.small[ident])
            ui.run_async(lambda: GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), 380, 92, True), done, lambda e: self.shell.log.info("thumbnail: %s", e))

    # -- choosing
    def pick(self, row):
        item, windows = row.item, self.shell.windows
        target = windows.views.get(windows.last) if windows.last is not None else None
        self.close_panel()

        def work():
            write(*self.history.content(item))
            if not self.shell.settings.get("clipboard.paste") or target is None or target.get("minimized") or not shutil.which("wtype"):
                return
            GLib.idle_add(lambda: windows.give_back() and False)
            time.sleep(0.22)                                 # until the window has the keyboard again
            subprocess.run(clipboard.paste_keys(target["app-id"]), timeout=5, capture_output=True, check=True)
        ui.run_async(work, None, lambda e: self.shell.notifications.post("Couldn't paste", str(e), "dialog-error-symbolic"))

    def on_key(self, c, key, code, state):
        row = self.list.get_selected_row()
        if key in (Gdk.KEY_Down, Gdk.KEY_Up) and row:
            if nxt := self.list.get_row_at_index(row.get_index() + (1 if key == Gdk.KEY_Down else -1)):
                self.list.select_row(nxt)
                ok, b = nxt.compute_bounds(self.list)
                if ok:
                    self.scroller.get_vadjustment().clamp_page(b.get_y() - 6, b.get_y() + b.get_height() + 6)
            return True
        if key == Gdk.KEY_Delete and row and not self.entry.get_text():
            self.history.remove(row.item["id"])
            self.load()
            return True
        if key in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            order = [k for k, _n in clipboard.KINDS]
            at = (order.index(self.show) + (1 if key == Gdk.KEY_Tab else -1)) % len(order)
            tab = self.tabs.get_first_child()
            for _ in range(at):
                tab = tab.get_next_sibling()
            tab.set_active(True)
            return True
        return super().on_key(c, key, code, state)
