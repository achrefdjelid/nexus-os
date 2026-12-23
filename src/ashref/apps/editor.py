"""Text Editor: tabs, syntax highlighting for 200+ languages, find and replace, safe saving."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import gi

gi.require_version("GtkSource", "5")
from gi.repository import GtkSource  # noqa: E402

from ..core import paths  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label, run_async  # noqa: E402

MAX_BYTES = 40 * 1024 * 1024


class Document:
    def __init__(self, app: "Editor", path: Path | None = None):
        self.app, self.path, self.mtime, self.encoding = app, path, None, "utf-8"
        self.buffer = GtkSource.Buffer(highlight_matching_brackets=True)
        self.view = GtkSource.View(buffer=self.buffer, show_line_numbers=True, highlight_current_line=True, auto_indent=True, tab_width=4,
                                   indent_width=4, insert_spaces_instead_of_tabs=True, smart_backspace=True, monospace=True,
                                   smart_home_end=GtkSource.SmartHomeEndType.BEFORE, top_margin=6, bottom_margin=120, css_classes=["editor"])
        self.widget = Gtk.ScrolledWindow(child=self.view, vexpand=True)
        self.search_settings = GtkSource.SearchSettings(wrap_around=True)
        self.search = GtkSource.SearchContext(buffer=self.buffer, settings=self.search_settings)
        self.buffer.connect("modified-changed", lambda *_: app.retitle(self))
        self.buffer.connect("notify::cursor-position", lambda *_: app.current() is self and app.update_status())
        self.search.connect("notify::occurrences-count", lambda *_: app.current() is self and app.update_matches())

    @property
    def name(self) -> str:
        return self.path.name if self.path else "Untitled"

    def text(self) -> str:
        s, e = self.buffer.get_bounds()
        return self.buffer.get_text(s, e, True)

    def set_language(self, lang):
        self.buffer.set_language(lang)
        self.buffer.set_highlight_syntax(lang is not None)

    def guess_language(self):
        guess, _ = Gio.content_type_guess(self.name, self.text()[:2048].encode())
        self.set_language(GtkSource.LanguageManager.get_default().guess_language(self.name if self.path else None, guess))

    @staticmethod
    def read(path: Path) -> tuple[str, str, float]:
        size = path.stat().st_size
        if size > MAX_BYTES:
            raise ValueError(f"The file is too large to edit here ({size // (1024 * 1024)} MB).")
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            raise ValueError("This isn't a text file.")
        for enc in ("utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else None):
            if enc:
                try:
                    return data.decode(enc), enc, path.stat().st_mtime
                except UnicodeDecodeError:
                    pass
        return data.decode("latin-1"), "latin-1", path.stat().st_mtime

    def loaded(self, text: str, encoding: str, mtime: float):
        self.encoding, self.mtime = encoding, mtime
        self.buffer.begin_irreversible_action()
        self.buffer.set_text(text)
        self.buffer.end_irreversible_action()
        self.buffer.set_modified(False)
        self.buffer.place_cursor(self.buffer.get_start_iter())
        self.guess_language()
        if text.count("\t") > text.count("\n    "):  # follow the file's own indentation
            self.view.set_insert_spaces_instead_of_tabs(False)

    def write(self, path: Path):
        """Write through a temporary file so a crash or a full disk can't destroy the previous content."""
        real = path.resolve() if path.exists() else path
        data = self.text().encode(self.encoding, errors="replace")
        mode = real.stat().st_mode & 0o7777 if real.exists() else 0o644
        tmp = real.with_name(f".{real.name}.ashref-save")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        except PermissionError:  # the folder isn't writable but the file may be: write in place
            with open(real, "wb") as f:
                f.write(data)
        else:
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                os.chmod(tmp, mode)
                os.replace(tmp, real)
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
        self.path, self.mtime = path, real.stat().st_mtime
        self.buffer.set_modified(False)


class Editor(AshrefApp):
    name = "Editor"
    size = (1000, 700)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.docs: dict[Adw.TabPage, Document] = {}
        self.win = None
        self.font_size = 11

    def title(self):
        return "Text Editor"

    def setup(self):
        for name, run, keys in (("new", lambda: self.add(Document(self)), ["<Control>n", "<Control>t"]), ("open", self.open_dialog, ["<Control>o"]),
                                ("save", lambda: self.save(), ["<Control>s"]), ("save-as", lambda: self.save(ask=True), ["<Control><Shift>s"]),
                                ("find", lambda: self.show_find(False), ["<Control>f"]), ("replace", lambda: self.show_find(True), ["<Control>h"]),
                                ("goto", self.goto_line, ["<Control>g"]), ("zoom-in", lambda: self.zoom(1), ["<Control>plus", "<Control>equal"]),
                                ("zoom-out", lambda: self.zoom(-1), ["<Control>minus"]), ("wrap", self.toggle_wrap, ["<Alt>z"])):
            self.action(name, lambda run=run: self.win and run(), *keys)
        self.action("close-window", lambda: self.win and self.current() and self.tabs.close_page(self.tabs.get_selected_page()), "<Control>w")

    def build(self):
        self.tabs = Adw.TabView()
        self.tabs.connect("close-page", self.on_close_page)
        self.tabs.connect("notify::selected-page", lambda *_: (self.update_status(), self.retitle(self.current()), self.find_changed()))
        header = Adw.HeaderBar()
        header.pack_start(button("document-open-symbolic", label="Open", click=self.open_dialog))
        header.pack_start(button("tab-new-symbolic", tip="New document (Ctrl+N)", click=lambda: self.add(Document(self))))
        menu = Gio.Menu()
        for text, action in (("Save as…", "app.save-as"), ("Find…", "app.find"), ("Find and replace…", "app.replace"), ("Go to line…", "app.goto"),
                             ("Wrap long lines", "app.wrap"), ("Larger text", "app.zoom-in"), ("Smaller text", "app.zoom-out")):
            menu.append(text, action)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Menu", primary=True))
        header.pack_end(button(label="Save", click=lambda: self.save(), css=("suggested-action",)))

        self.find = Gtk.SearchEntry(placeholder_text="Find", hexpand=True)
        self.find.connect("search-changed", lambda *_: self.find_changed())
        self.find.connect("activate", lambda *_: self.find_next(True))
        self.find.connect("stop-search", lambda *_: self.hide_find())
        self.matches = label("", ("dim", "small"))
        self.case = Gtk.ToggleButton(label="Aa", tooltip_text="Match case", css_classes=["flat"])
        self.regex = Gtk.ToggleButton(label=".*", tooltip_text="Regular expression", css_classes=["flat"])
        for t in (self.case, self.regex):
            t.connect("toggled", lambda *_: self.find_changed())
        self.replace = Gtk.Entry(placeholder_text="Replace with", hexpand=True)
        self.replace.connect("activate", lambda *_: self.replace_one())
        self.replace_row = box(self.replace, button(label="Replace", click=self.replace_one), button(label="Replace all", click=self.replace_all), spacing=6)
        find_row = box(self.find, self.matches, self.case, self.regex, button("go-up-symbolic", tip="Previous (Shift+Enter)", click=lambda: self.find_next(False)),
                       button("go-down-symbolic", tip="Next (Enter)", click=lambda: self.find_next(True)),
                       button("window-close-symbolic", tip="Close (Esc)", click=self.hide_find, css=("flat",)), spacing=6)
        self.find_bar = Gtk.Revealer(child=box(find_row, self.replace_row, vertical=True, spacing=6, css=("toolbar",), margin_start=6, margin_end=6, margin_top=4, margin_bottom=4))

        self.position = label("", hexpand=True)
        self.lang_button = Gtk.MenuButton(css_classes=["flat"], tooltip_text="Language used for highlighting", direction=Gtk.ArrowType.UP)
        self.lang_button.set_create_popup_func(self.language_popover)
        self.indent = label("")
        status = box(self.position, self.indent, self.lang_button, spacing=14, css=("statusbar",))
        content = box(Adw.TabBar(view=self.tabs, autohide=False), self.find_bar, self.tabs, status, vertical=True)
        self.win = self.window(content, header)
        self.win.connect("close-request", self.on_close_window)
        self.settings.on_change(lambda key, _v: key in ("appearance.scheme", "appearance.template") and [self.style(d) for d in self.docs.values()])
        if not self.docs:
            self.add(Document(self))
        return self.win

    def do_open(self, files, _n, _hint):
        self.activate()
        for f in files:
            if f.get_path():
                self.open_path(Path(f.get_path()))

    # -- documents ---------------------------------------------------------------------------------------------
    def current(self) -> Document | None:
        page = self.tabs.get_selected_page() if self.win else None
        return self.docs.get(page)

    def style(self, doc: Document):
        dark, known = self.settings.get("appearance.scheme") == "dark", GtkSource.StyleSchemeManager.get_default()
        if (own := str(paths.SHARE / "styles")) not in known.get_search_path():
            known.append_search_path(own)
        doc.buffer.set_style_scheme(known.get_scheme(f"ashref-{self.settings.get('appearance.template')}-{'dark' if dark else 'light'}") or known.get_scheme("ashref-dark" if dark else "ashref-light") or known.get_scheme("Adwaita-dark" if dark else "Adwaita"))

    def add(self, doc: Document) -> Document:
        page = self.tabs.append(doc.widget)
        self.docs[page] = doc
        doc.page = page
        self.style(doc)
        self.apply_font(doc)
        self.retitle(doc)
        self.tabs.set_selected_page(page)
        doc.view.grab_focus()
        return doc

    def retitle(self, doc: Document | None):
        if doc is None or not self.win:
            return
        changed = doc.buffer.get_modified()
        doc.page.set_title(("● " if changed else "") + doc.name)
        doc.page.set_tooltip(str(doc.path) if doc.path else "Not saved yet")
        if doc is self.current():
            self.win.set_title(f"{doc.name}{' (changed)' if changed else ''} — Text Editor")

    def open_dialog(self):
        self.pick_open(lambda files: [self.open_path(p) for p in files], title="Open files", multiple=True)

    def open_path(self, path: Path):
        path = path.absolute()
        for doc in self.docs.values():
            if doc.path == path:
                self.tabs.set_selected_page(doc.page)
                return
        if not path.exists():  # like other editors: a new file that gets this name on the first save
            cur = self.current()
            doc = cur if cur and cur.path is None and not cur.buffer.get_modified() and cur.buffer.get_char_count() == 0 else self.add(Document(self))
            doc.path = path
            doc.guess_language()
            self.retitle(doc); self.update_status()
            return
        def done(result):
            cur = self.current()
            reuse = cur and cur.path is None and not cur.buffer.get_modified() and cur.buffer.get_char_count() == 0
            doc = cur if reuse else self.add(Document(self))
            doc.path = path
            doc.loaded(*result)
            self.retitle(doc); self.update_status()
            if result[1] == "latin-1":
                self.toast("The file isn't UTF-8; it was opened as Latin-1")
        run_async(lambda: Document.read(path), done, lambda e: self.error(f"Couldn't open {path.name}", e))

    def save(self, doc: Document | None = None, ask=False, then=None):
        doc = doc or self.current()
        if doc is None:
            return
        def write(path: Path):
            try:
                doc.write(path)
            except OSError as e:
                self.error(f"Couldn't save {path.name}", e.strerror or str(e))
                return
            doc.guess_language() if doc.buffer.get_language() is None else None
            self.retitle(doc); self.update_status()
            self.toast(f"Saved {path.name}")
            if then:
                then()
        if doc.path is None or ask:
            self.pick_save(write, doc.name if doc.path else "Untitled.txt", title="Save as")
            return
        try:
            changed = doc.mtime is not None and doc.path.exists() and doc.path.stat().st_mtime > doc.mtime + 0.001
        except OSError:
            changed = False
        if changed:
            self.confirm(f"{doc.name} changed on disk", "Another program changed this file after you opened it. Saving replaces those changes.",
                         "Save anyway", lambda: write(doc.path))
        else:
            write(doc.path)

    def unsaved_dialog(self, docs: list[Document], finish):
        names = docs[0].name if len(docs) == 1 else f"{len(docs)} documents"
        d = Adw.AlertDialog(heading=f"Save changes to {names}?", body="Your changes will be lost if you don't save them.", close_response="cancel", default_response="save")
        d.add_response("cancel", "Cancel"); d.add_response("discard", "Discard"); d.add_response("save", "Save")
        d.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE); d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        def answered(_d, response):
            if response == "discard":
                finish(True)
            elif response == "save":
                pending = list(docs)
                def step():
                    if not pending:
                        return finish(True)
                    self.save(pending.pop(0), then=step)
                step()
            else:
                finish(False)
        d.connect("response", answered)
        d.present(self.win)

    def on_close_page(self, view, page):
        doc = self.docs.get(page)
        def finish(ok):
            view.close_page_finish(page, ok)
            if ok:
                self.docs.pop(page, None)
                if not self.docs:
                    self.win.destroy()
        if doc and doc.buffer.get_modified():
            self.unsaved_dialog([doc], finish)
        else:
            finish(True)
        return True

    def on_close_window(self, *_):
        dirty = [d for d in self.docs.values() if d.buffer.get_modified()]
        if not dirty:
            return False
        self.unsaved_dialog(dirty, lambda ok: ok and ([d.buffer.set_modified(False) for d in self.docs.values()], self.win.destroy()))
        return True

    # -- view --------------------------------------------------------------------------------------------------
    def apply_font(self, _doc=None):
        if not hasattr(self, "font_css"):
            self.font_css = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.font_css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
        self.font_css.load_from_string(f"textview.editor {{ font-size: {self.font_size}pt; }}")

    def zoom(self, step: int):
        self.font_size = max(7, min(32, self.font_size + step))
        self.apply_font()

    def toggle_wrap(self):
        on = self.current() and self.current().view.get_wrap_mode() == Gtk.WrapMode.NONE
        for d in self.docs.values():
            d.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR if on else Gtk.WrapMode.NONE)
        self.toast("Long lines wrap" if on else "Long lines scroll")

    def update_status(self):
        doc = self.current()
        if doc is None:
            return
        it = doc.buffer.get_iter_at_mark(doc.buffer.get_insert())
        sel = doc.buffer.get_selection_bounds()
        chosen = f" · {abs(sel[1].get_offset() - sel[0].get_offset())} selected" if sel else ""
        self.position.set_label(f"Line {it.get_line() + 1}, column {doc.view.get_visual_column(it) + 1}{chosen} · {doc.buffer.get_line_count()} lines · {doc.encoding.upper()}")
        lang = doc.buffer.get_language()
        self.lang_button.set_label(lang.get_name() if lang else "Plain text")
        self.indent.set_label("Spaces: 4" if doc.view.get_insert_spaces_instead_of_tabs() else "Tabs")

    def language_popover(self, menu_button):
        manager = GtkSource.LanguageManager.get_default()
        langs = sorted((manager.get_language(i) for i in manager.get_language_ids()), key=lambda l: l.get_name().casefold())
        entry = Gtk.SearchEntry(placeholder_text="Language")
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        def add(name, lang):
            row = Gtk.ListBoxRow(child=label(name, margin_top=5, margin_bottom=5, margin_start=8, margin_end=8))
            row.lang, row.key = lang, name.casefold()
            rows.append(row)
        add("Plain text", None)
        for lang in langs:
            if not lang.get_hidden():
                add(lang.get_name(), lang)
        rows.set_filter_func(lambda row: entry.get_text().casefold() in row.key)
        entry.connect("search-changed", lambda *_: rows.invalidate_filter())
        pop = Gtk.Popover(child=box(entry, Gtk.ScrolledWindow(child=rows, min_content_height=300, min_content_width=230, hscrollbar_policy=Gtk.PolicyType.NEVER), vertical=True, spacing=6))
        rows.connect("row-activated", lambda _l, row: (self.current().set_language(row.lang), self.update_status(), pop.popdown()))
        menu_button.set_popover(pop)

    def goto_line(self):
        doc = self.current()
        def go(text):
            try:
                line = max(1, min(int(text.strip()), doc.buffer.get_line_count()))
            except ValueError:
                return self.toast("Type a line number")
            _, it = doc.buffer.get_iter_at_line(line - 1)
            doc.buffer.place_cursor(it)
            doc.view.scroll_to_iter(it, 0.2, False, 0, 0)
            doc.view.grab_focus()
        self.prompt("Go to line", "", "Go", go, body=f"1 – {doc.buffer.get_line_count()}")

    # -- find and replace --------------------------------------------------------------------------------------
    def show_find(self, with_replace: bool):
        doc = self.current()
        self.replace_row.set_visible(with_replace)
        self.find_bar.set_reveal_child(True)
        sel = doc.buffer.get_selection_bounds()
        if sel and sel[0].get_line() == sel[1].get_line():
            self.find.set_text(doc.buffer.get_text(sel[0], sel[1], False))
        self.find.grab_focus()
        self.find_changed()

    def hide_find(self):
        self.find_bar.set_reveal_child(False)
        for d in self.docs.values():
            d.search_settings.set_search_text(None)
        if self.current():
            self.current().view.grab_focus()

    def find_changed(self):
        doc = self.current()
        if doc is None or not self.win or not self.find_bar.get_reveal_child():
            return
        s = doc.search_settings
        s.set_case_sensitive(self.case.get_active()); s.set_regex_enabled(self.regex.get_active())
        s.set_search_text(self.find.get_text() or None)
        self.update_matches()

    def update_matches(self):
        doc = self.current()
        n = doc.search.get_occurrences_count() if doc else -1
        bad = doc and doc.search.get_regex_error() is not None
        self.matches.set_label("Invalid expression" if bad else "" if n < 0 or not self.find.get_text() else "No matches" if n == 0 else f"{n} match{'' if n == 1 else 'es'}")
        (self.find.add_css_class if (n == 0 and self.find.get_text()) or bad else self.find.remove_css_class)("error")

    def find_next(self, forward: bool):
        doc = self.current()
        sel = doc.buffer.get_selection_bounds()
        cursor = doc.buffer.get_iter_at_mark(doc.buffer.get_insert())
        if forward:
            found, start, end, _ = doc.search.forward(sel[1] if sel else cursor)
        else:
            found, start, end, _ = doc.search.backward(sel[0] if sel else cursor)
        if found:
            doc.buffer.select_range(start, end)
            doc.view.scroll_to_iter(start, 0.2, False, 0, 0)
        return found

    def replace_one(self):
        doc = self.current()
        sel = doc.buffer.get_selection_bounds()
        if sel:
            try:
                doc.search.replace(sel[0], sel[1], self.replace.get_text(), -1)
            except GLib.Error:
                pass
        self.find_next(True)

    def replace_all(self):
        doc = self.current()
        try:
            n = doc.search.replace_all(self.replace.get_text(), -1)
        except GLib.Error as e:
            return self.error("Couldn't replace", e)
        self.toast(f"Replaced {n} occurrence{'' if n == 1 else 's'}")


def main() -> int:
    return Editor().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
