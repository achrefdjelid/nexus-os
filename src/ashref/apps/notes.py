"""Notes: quick plain-text notes that save themselves, with search, pinning and a 30-day trash."""
from __future__ import annotations

import datetime as dt
import sys

from ..core.notes import Notes as Store
from ..core.ui import Adw, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label


def ago(stamp: float) -> str:
    d = dt.datetime.fromtimestamp(stamp)
    today = dt.date.today()
    if d.date() == today:
        return d.strftime("%H:%M")
    if d.date() == today - dt.timedelta(days=1):
        return "Yesterday"
    return d.strftime("%-d %b") if d.year == today.year else d.strftime("%-d %b %Y")


class Notes(AshrefApp):
    name = "Notes"
    size = (900, 620)

    def build(self):
        self.store = Store()
        self.store.purge()
        self.current, self.timer, self.loading, self.trash = None, 0, False, False
        self.search = Gtk.SearchEntry(placeholder_text="Search notes", hexpand=True)
        self.search.connect("search-changed", lambda *_: self.reload())
        self.list = Gtk.ListBox(css_classes=["navigation-sidebar"], vexpand=True)
        self.list.connect("row-selected", self.on_select)
        self.list.set_placeholder(label("No notes", "dim", xalign=0.5, margin_top=30))
        self.trash_toggle = Gtk.ToggleButton(icon_name="user-trash-symbolic", tooltip_text="Show deleted notes", css_classes=["flat"])
        self.trash_toggle.connect("toggled", self.toggle_trash)
        side_head = Adw.HeaderBar(show_title=False)
        side_head.pack_start(button("list-add-symbolic", tip="New note (Ctrl+N)", click=self.new))
        side_head.pack_end(self.trash_toggle)
        side = Adw.ToolbarView(content=box(box(self.search, margin_start=10, margin_end=10, margin_bottom=6),
                                           Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True), vertical=True), css_classes=["rail-pane"])
        side.add_top_bar(side_head)

        self.text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=18, bottom_margin=40, left_margin=26, right_margin=26, css_classes=["note-body"])
        self.buffer = self.text.get_buffer()
        self.buffer.connect("changed", self.on_changed)
        self.buffer.set_enable_undo(True)
        self.pin = Gtk.ToggleButton(icon_name="view-pin-symbolic", tooltip_text="Keep at the top")
        self.pin.connect("toggled", lambda b: self.current and not self.loading and (self.store.pin(self.current, b.get_active()), self.reload(keep=True)))
        self.b_delete = button("user-trash-symbolic", tip="Delete this note", click=self.delete)
        self.b_restore = button(label="Restore", click=self.restore, css=("suggested-action",))
        self.stamp = label("", ("dim", "small"))
        head = Adw.HeaderBar(title_widget=self.stamp)
        head.pack_end(self.b_delete); head.pack_end(self.pin); head.pack_end(self.b_restore)
        self.stack = Gtk.Stack()
        self.stack.add_named(Gtk.ScrolledWindow(child=self.text, hscrollbar_policy=Gtk.PolicyType.NEVER), "note")
        empty = Adw.StatusPage(icon_name="org.ashrefos.Notes", title="No note selected", description="Create a note or pick one from the list.")
        empty.set_child(button(label="New note", click=self.new, css=("pill", "suggested-action")))
        empty.get_child().set_halign(Gtk.Align.CENTER)
        self.stack.add_named(empty, "empty")
        main = Adw.ToolbarView(content=self.stack)
        main.add_top_bar(head)
        split = Adw.NavigationSplitView(sidebar=Adw.NavigationPage(child=side, title="Notes"), content=Adw.NavigationPage(child=main, title="Note"),
                                        min_sidebar_width=230, max_sidebar_width=300)
        w = self.window(split)
        w.connect("close-request", lambda *_: self.flush() or False)
        self.action("new", self.new, "<Control>n")
        self.action("find", lambda: self.search.grab_focus(), "<Control>f")
        self.reload()
        first = self.list.get_row_at_index(0)
        if first:
            self.list.select_row(first)
        else:
            self.show(None)
        return w

    # -- list
    def reload(self, keep=False):
        chosen = self.current
        self.loading = True
        while r := self.list.get_first_child():
            self.list.remove(r)
        for note in self.store.list(self.search.get_text().strip(), deleted=self.trash):
            lines = note["body"].strip().splitlines()
            preview = next((x.strip() for x in lines[1:] if x.strip()), "No additional text")
            title = box(label(self.store.title(note["body"]) or "New note", "heading", ellipsize=Pango.EllipsizeMode.END, hexpand=True), spacing=6)
            if note["pinned"]:
                title.append(Gtk.Image(icon_name="view-pin-symbolic", pixel_size=12, css_classes=["dim"]))
            row = Gtk.ListBoxRow(child=box(title, box(label(ago(note["updated"]), ("small",)), label(preview, ("dim", "small"), ellipsize=Pango.EllipsizeMode.END), spacing=8),
                                           vertical=True, spacing=2, margin_top=6, margin_bottom=6))
            row.note = note["id"]
            self.list.append(row)
            if keep and note["id"] == chosen:
                self.list.select_row(row)
        self.loading = False

    def on_select(self, _l, row):
        if self.loading:
            return
        self.flush()
        self.show(row.note if row else None)

    def show(self, ident):
        self.current = ident
        note = self.store.get(ident) if ident else None
        self.stack.set_visible_child_name("note" if note else "empty")
        for w in (self.pin, self.b_delete):
            w.set_visible(bool(note) and not self.trash)
        self.b_restore.set_visible(bool(note) and self.trash)
        self.text.set_editable(not self.trash)
        if not note:
            self.stamp.set_label("")
            return
        self.loading = True
        self.buffer.begin_irreversible_action()
        self.buffer.set_text(note["body"])
        self.buffer.end_irreversible_action()
        self.buffer.place_cursor(self.buffer.get_end_iter())
        self.pin.set_active(bool(note["pinned"]))
        self.loading = False
        self.stamp.set_label(("Deleted " if self.trash else "Edited ") + dt.datetime.fromtimestamp(note["deleted"] or note["updated"]).strftime("%-d %B %Y, %H:%M"))

    # -- editing: save shortly after the last keystroke, and always before switching notes or closing
    def on_changed(self, *_):
        if self.loading or not self.current:
            return
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(600, self.flush)

    def flush(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
            if self.current and not self.trash:
                s, e = self.buffer.get_bounds()
                self.store.save(self.current, self.buffer.get_text(s, e, False))
                self.stamp.set_label("Edited " + dt.datetime.now().strftime("%-d %B %Y, %H:%M"))
                self.reload(keep=True)
        return False

    def new(self):
        self.flush()
        if self.trash:
            self.trash_toggle.set_active(False)
        self.search.set_text("")
        ident = self.store.add("")
        self.current = ident
        self.reload(keep=True)
        self.show(ident)
        self.text.grab_focus()

    def delete(self):
        ident = self.current
        if not ident:
            return
        self.flush()
        self.store.delete(ident)
        self.current = None
        self.reload()
        self.show(None)
        self.toast("Note moved to the trash", "Undo", lambda: (self.store.restore(ident), self.reload(), self.select(ident)))

    def select(self, ident):
        for row in self.list:
            if getattr(row, "note", None) == ident:
                self.list.select_row(row)

    def restore(self):
        ident = self.current
        self.store.restore(ident)
        self.trash_toggle.set_active(False)
        self.select(ident)

    def toggle_trash(self, b):
        self.flush()
        self.trash = b.get_active()
        self.current = None
        self.reload()
        self.show(None)
        self.list.get_placeholder().set_label("Deleted notes stay here for 30 days." if self.trash else "No notes")


def main() -> int:
    return Notes().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
