"""Web Browser: WebKit with tabs, bookmarks, history, downloads, find in page and private windows.

Web content runs in WebKit's own sandboxed processes (bubblewrap); this process never executes page code.
Third-party cookies are refused and cross-site tracking prevention is on. Sites must ask before using the
camera, microphone, location or notifications, and the answer is not remembered.

The template decides where the tabs and the address are and what the first page looks like (ashref.core.forms, "browser"):

    rail      the address and the tabs in the rail at the side     tray      the tabs as cards in a sunken tray under the address
    pads      a column of round keys beside the page               chips     the tabs as chips above a large address
    slabs     thick slabs under the address                        lens      glass lenses in the title bar
    capsule   the address and one capsule of tabs in one row       bubbles   a list of bubbles at the far side of the page
    blocks    a row of keys at the foot of the window              foot      the tabs and the address in a dock at the foot
"""
from __future__ import annotations

import base64
import json
import secrets
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import gi

gi.require_version("WebKit", "6.0")
from gi.repository import WebKit  # noqa: E402

from ..core import account, fileops, fonts, forms, liquid, spaces, startpage, theme, wfconfig  # noqa: E402
from ..core import paths  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, fit, label  # noqa: E402

HOME_PAGE = startpage.START
ENGINES = {"DuckDuckGo": "https://duckduckgo.com/?q=%s", "Startpage": "https://www.startpage.com/sp/search?query=%s",
           "Wikipedia": "https://en.wikipedia.org/wiki/Special:Search?search=%s", "Brave": "https://search.brave.com/search?q=%s"}
SCHEMES = ("http://", "https://", "file://", "about:", "data:", "view-source:")


def to_url(text: str, engine: str) -> str:
    """Turn what was typed in the address bar into a URL: an address is opened, anything else is searched for."""
    text = text.strip()
    if not text:
        return HOME_PAGE
    if text.startswith(SCHEMES):
        return text
    if text.startswith(("/", "~")) and Path(text).expanduser().exists():
        return Path(text).expanduser().resolve().as_uri()
    host = text.split("/", 1)[0].split(":", 1)[0]
    looks_like_host = " " not in text and (host == "localhost" or ("." in host and not host.startswith(".") and not host.endswith(".")))
    if looks_like_host:
        local = host == "localhost" or host.replace(".", "").isdigit()
        return ("http://" if local else "https://") + text
    return ENGINES.get(engine, ENGINES["DuckDuckGo"]).replace("%s", quote(text))


class History:
    def __init__(self, path: Path):
        paths.ensure(path.parent)
        self.db = sqlite3.connect(path)
        self.db.execute("create table if not exists visits (url text primary key, title text, last real, count integer)")

    def add(self, url: str, title: str):
        if url.startswith(("http://", "https://")):
            self.db.execute("insert into visits values (?, ?, ?, 1) on conflict(url) do update set title = excluded.title, last = excluded.last, count = count + 1",
                            (url, title or url, time.time()))
            self.db.commit()

    def search(self, text: str = "", limit: int = 200):
        like = f"%{text}%"
        return self.db.execute("select url, title, last from visits where url like ? or title like ? order by last desc limit ?", (like, like, limit)).fetchall()

    def suggest(self, text: str, limit: int = 6):
        like = f"%{text}%"
        return self.db.execute("select url, title from visits where url like ? or title like ? order by count desc, last desc limit ?", (like, like, limit)).fetchall()

    def top(self, limit: int = 60):
        return self.db.execute("select url, title from visits order by count desc, last desc limit ?", (limit,)).fetchall()

    def remove(self, url: str):
        self.db.execute("delete from visits where url = ?", (url,)); self.db.commit()

    def clear(self):
        self.db.execute("delete from visits"); self.db.commit()


class Bookmarks:
    def __init__(self, path: Path):
        self.path = path
        try:
            self.items: list[dict] = json.loads(path.read_text())
        except (OSError, ValueError):
            self.items = []

    def has(self, url: str) -> bool:
        return any(b["url"] == url for b in self.items)

    def toggle(self, url: str, title: str) -> bool:
        if self.has(url):
            self.items = [b for b in self.items if b["url"] != url]
        else:
            self.items.append({"url": url, "title": title or url})
        paths.atomic_write(self.path, json.dumps(self.items, indent=1))
        return self.has(url)


class TabStrip(Gtk.Box):
    """The tabs of a window as keys: a column or a row, in the shape of the template. `small` shows pictures only, but for the chosen
    tab when `wide` is set. A key can be dragged to another place; the middle button closes it, the right one opens its menu."""

    def __init__(self, window: "BrowserWindow", form: str, column: bool = False, small: bool = False, wide: bool = True):
        super().__init__(orientation=Gtk.Orientation.VERTICAL if column else Gtk.Orientation.HORIZONTAL, spacing=5 if column else 7, css_classes=["btabs", f"btabs-{form}"],
                         accessible_role=Gtk.AccessibleRole.TAB_LIST)
        self.window, self.tabs, self.column, self.small, self.wide, self.keys, self.links = window, window.tabs, column, small, wide, {}, []
        self.update_property([Gtk.AccessibleProperty.LABEL], ["Tabs"])
        self.drop_ = liquid.Drop(self, lambda: self.keys.values(), hover=True, chosen=lambda k: k.has_css_class("on"))
        self.view = Gtk.ScrolledWindow(child=self, propagate_natural_width=True, propagate_natural_height=True, hexpand=True, vexpand=column, css_classes=["btabs-view", f"btabs-view-{form}"],
                                       hscrollbar_policy=Gtk.PolicyType.NEVER if column else Gtk.PolicyType.EXTERNAL, vscrollbar_policy=Gtk.PolicyType.EXTERNAL if column else Gtk.PolicyType.NEVER)
        if not column:                                    # the wheel moves a row, too
            wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES, propagation_phase=Gtk.PropagationPhase.CAPTURE)
            wheel.connect("scroll", lambda _c, dx, dy: self.view.get_hadjustment().set_value(self.view.get_hadjustment().get_value() + (dx or dy) * 60) or True)
            self.view.add_controller(wheel)
        self.link(self.tabs, "page-attached", lambda _v, page, at: self.add(page, at))
        self.link(self.tabs, "page-detached", lambda _v, page, _at: self.drop(page))
        self.link(self.tabs, "page-reordered", lambda _v, page, at: self.place(page, at))
        self.link(self.tabs, "notify::selected-page", lambda *_: self.choose())
        for i in range(self.tabs.get_n_pages()):
            self.add(self.tabs.get_nth_page(i), i)
        self.choose()

    def do_snapshot(self, snapshot):
        self.drop_.draw(snapshot)

    def link(self, thing, signal, run):
        self.links.append((thing, thing.connect(signal, run)))

    def cut(self):
        """The template has changed and another strip takes over."""
        for thing, ident in self.links:
            if thing.handler_is_connected(ident):
                thing.disconnect(ident)
        self.links = []

    def add(self, page: Adw.TabPage, at: int):
        icon, wait, name = Gtk.Image(pixel_size=20 if self.small else 16), Adw.Spinner(visible=False), label("", "btab-name", ellipsize=Pango.EllipsizeMode.END, hexpand=True)
        name.set_width_chars(0 if self.column else 9)
        name.set_max_width_chars(22)
        press = Gtk.Button(child=box(icon, wait, name, spacing=9), css_classes=["flat", "btab-press"], focus_on_click=False, hexpand=True, accessible_role=Gtk.AccessibleRole.TAB)
        press.connect("clicked", lambda *_: self.tabs.set_selected_page(page))
        off = button("window-close-symbolic", tip="Close this tab (Ctrl+W)", css=("flat", "circular", "btab-off"), click=lambda: self.tabs.close_page(page))
        off.set_valign(Gtk.Align.CENTER)
        off.set_focus_on_click(False)
        key = box(press, off, css=("btab",))
        key.page, key.press, key.off, key.named = page, press, off, name

        def say(*_):
            view = page.get_child()
            title = page.get_title() or "New tab"
            name.set_label(title)
            press.set_tooltip_text(title)
            press.update_property([Gtk.AccessibleProperty.LABEL], [title])
            wait.set_visible(page.get_loading())
            icon.set_visible(not page.get_loading())
            if page.get_icon():
                icon.set_from_gicon(page.get_icon())
            else:
                icon.set_from_icon_name("ashref-mark-symbolic" if (view.get_uri() or HOME_PAGE).startswith(HOME_PAGE) else "ashref-window-symbolic")
        for what in ("title", "loading", "icon"):
            self.link(page, f"notify::{what}", say)
        say()
        for number, run in ((2, lambda: self.tabs.close_page(page)), (3, lambda: self.window.tab_menu(page, key))):
            click = Gtk.GestureClick(button=number, propagation_phase=Gtk.PropagationPhase.CAPTURE)
            click.connect("released" if number == 2 else "pressed", lambda _g, _n, _x, _y, run=run: run())
            key.add_controller(click)
        drag = Gtk.DragSource(actions=Gdk.DragAction.MOVE, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        drag.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_value("tab") if self.held(page) else None)
        drag.connect("drag-begin", lambda src, _d: src.set_icon(Gtk.WidgetPaintable.new(key), 20, 16))
        key.add_controller(drag)
        over = Gtk.DropTarget.new(str, Gdk.DragAction.MOVE)
        over.connect("drop", lambda *_: self.dropped(page))
        key.add_controller(over)
        self.keys[page] = key
        self.append(key)
        self.place(page, at)
        self.choose()

    def held(self, page) -> bool:
        self.window.held = page
        return True

    def dropped(self, page) -> bool:
        """The tab that is held takes the place of this one."""
        held, self.window.held = self.window.held, None
        if held is None or held is page or held not in self.keys:
            return False
        return self.tabs.reorder_page(held, self.tabs.get_page_position(page))

    def drop(self, page):
        if key := self.keys.pop(page, None):
            self.remove(key)

    def place(self, page, at: int):
        before = self.keys.get(self.tabs.get_nth_page(at - 1)) if at > 0 else None
        self.reorder_child_after(self.keys[page], before)

    def choose(self):
        on = self.tabs.get_selected_page()
        for page, key in self.keys.items():
            mine = page is on
            (key.add_css_class if mine else key.remove_css_class)("on")
            key.press.update_state([Gtk.AccessibleState.SELECTED], [mine])
            key.named.set_visible(not self.small or (mine and self.wide))
            key.off.set_visible(not self.small or (mine and self.wide))
        if on in self.keys:
            GLib.timeout_add(60, lambda: self.show(self.keys.get(on)) and False)

    def show(self, key):
        """Bring the chosen tab into sight."""
        if key is None or key.get_parent() is not self:
            return
        ok, at = key.compute_bounds(self)
        adj = self.view.get_vadjustment() if self.column else self.view.get_hadjustment()
        if ok:
            start, size = (at.get_y(), at.get_height()) if self.column else (at.get_x(), at.get_width())
            adj.clamp_page(start - 12, start + size + 12)


class BrowserWindow(Adw.ApplicationWindow):
    def __init__(self, app: "Browser", private: bool = False):
        width, height = fit(1180, 780)
        super().__init__(application=app, default_width=width, default_height=height, width_request=420, height_request=320, title="Web Browser")
        self.app, self.private = app, private
        self.session = WebKit.NetworkSession.new_ephemeral() if private else app.session
        if private:
            app.prepare(self.session)
            self.add_css_class("private")
        self.tabs = Adw.TabView()
        self.tabs.connect("notify::selected-page", lambda *_: self.sync())
        self.tabs.connect("close-page", self.on_close_page)
        self.strip = self.held = self.popped = None
        self.url = Gtk.Entry(hexpand=True, placeholder_text="Search or enter an address", input_purpose=Gtk.InputPurpose.URL, max_width_chars=10, css_classes=["address"])
        self.url.connect("activate", lambda e: self.go(e.get_text()))
        self.url.connect("icon-press", lambda _e, pos: pos == Gtk.EntryIconPosition.PRIMARY and self.site_info())
        focus = Gtk.EventControllerFocus()
        focus.connect("enter", lambda *_: GLib.idle_add(lambda: self.url.select_region(0, -1) and False))
        focus.connect("leave", lambda *_: self.suggest.popdown())
        self.url.add_controller(focus)
        self.url.connect("changed", self.on_typed)
        self.suggest_list = Gtk.ListBox(css_classes=["navigation-sidebar"])
        self.suggest_list.connect("row-activated", lambda _l, row: self.go(row.url))
        self.suggest = Gtk.Popover(child=self.suggest_list, autohide=False, has_arrow=False, position=Gtk.PositionType.BOTTOM)
        self.suggest.set_parent(self.url)
        self.b_back = button("go-previous-symbolic", tip="Back (Alt+Left)", click=lambda: self.view and self.view.go_back(), css=("flat",))
        self.b_fwd = button("go-next-symbolic", tip="Forward (Alt+Right)", click=lambda: self.view and self.view.go_forward(), css=("flat",))
        self.b_reload = button("view-refresh-symbolic", tip="Reload (Ctrl+R)", click=self.reload, css=("flat",))
        self.b_star = button("non-starred-symbolic", tip="Bookmark this page (Ctrl+D)", click=self.bookmark, css=("flat",))
        self.b_downloads = Gtk.MenuButton(icon_name="folder-download-symbolic", tooltip_text="Downloads", css_classes=["flat"], visible=False)
        self.downloads = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.b_downloads.set_popover(Gtk.Popover(child=Gtk.ScrolledWindow(child=box(self.downloads, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8, vertical=True),
                                                                         min_content_width=380, max_content_height=420, propagate_natural_height=True,
                                                                         hscrollbar_policy=Gtk.PolicyType.NEVER)))
        menu = Gio.Menu()
        for section in ((("New tab", "win.new-tab"), ("New window", "app.new-window"), ("New private window", "app.new-private")),
                        (("Bookmarks", "win.bookmarks"), ("History", "win.history")),
                        (("Find in page…", "win.find"), ("Zoom in", "win.zoom-in"), ("Zoom out", "win.zoom-out"), ("Actual size", "win.zoom-reset"), ("Print…", "win.print")),
                        (("Save page as…", "win.save"), ("Page source", "win.source"), ("Web inspector", "win.inspect")),
                        (("Clear browsing data…", "win.clear"), ("Search engine…", "win.engine"))):
            s = Gio.Menu()
            for text, action in section:
                s.append(text, action)
            menu.append_section(None, s)
        self.b_menu = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Menu", css_classes=["flat"], primary=True)
        self.b_new = button("list-add-symbolic", tip="New tab (Ctrl+T)", click=lambda: self.new_tab(focus_url=True), css=("flat",))
        self.mark = label("Private", ("private-mark", "small"), valign=Gtk.Align.CENTER, visible=private, tooltip_text="History, cookies and site data from this window are discarded when it closes.")
        self.page_name = label("", "heading", xalign=0.5, ellipsize=Pango.EllipsizeMode.END, hexpand=True)
        self.progress = Gtk.ProgressBar(css_classes=["osd"], valign=Gtk.Align.START, visible=False)
        self.progress.set_can_target(False)
        self.find_entry = Gtk.SearchEntry(placeholder_text="Find in page", width_request=280)
        self.find_entry.connect("search-changed", lambda e: self.find(e.get_text()))
        self.find_entry.connect("activate", lambda *_: self.view and self.view.get_find_controller().search_next())
        self.find_entry.connect("stop-search", lambda *_: self.close_find())
        self.find_count = label("", ("dim", "small"))
        self.find_bar = Gtk.Revealer(child=box(self.find_entry, button("go-up-symbolic", tip="Previous", css=("flat",), click=lambda: self.view and self.view.get_find_controller().search_previous()),
                                               button("go-down-symbolic", tip="Next", css=("flat",), click=lambda: self.view and self.view.get_find_controller().search_next()),
                                               self.find_count, Gtk.Box(hexpand=True), button("window-close-symbolic", tip="Close", css=("flat",), click=self.close_find),
                                               spacing=6, css=("statusbar",)))
        self.hover = label("", ("statusbar", "small", "dim"), halign=Gtk.Align.START, valign=Gtk.Align.END, visible=False, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=90)
        self.hover.set_can_target(False)
        overlay = Gtk.Overlay(child=self.tabs, vexpand=True)
        overlay.add_overlay(self.progress); overlay.add_overlay(self.hover)
        self.toasts = Adw.ToastOverlay(child=overlay)
        self.sheet = box(self.toasts, css=("web-sheet",), vertical=True, hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.arrange()
        self.changes = app.settings.on_change(self.on_setting)
        actions = (("new-tab", lambda: self.new_tab(focus_url=True), ["<Control>t"]), ("close-tab", self.close_tab, ["<Control>w"]), ("reload", self.reload, ["<Control>r", "F5"]),
                   ("focus-url", self.url.grab_focus, ["<Control>l", "<Alt>d"]), ("find", self.open_find, ["<Control>f"]), ("bookmark", self.bookmark, ["<Control>d"]),
                   ("bookmarks", lambda: self.library("bookmarks"), ["<Control><Shift>o"]), ("history", lambda: self.library("history"), ["<Control>h"]),
                   ("zoom-in", lambda: self.zoom(1.1), ["<Control>plus", "<Control>equal"]), ("zoom-out", lambda: self.zoom(1 / 1.1), ["<Control>minus"]),
                   ("zoom-reset", lambda: self.zoom(0), ["<Control>0"]), ("print", lambda: self.view and WebKit.PrintOperation.new(self.view).run_dialog(self), ["<Control>p"]),
                   ("back", lambda: self.view and self.view.go_back(), ["<Alt>Left"]), ("forward", lambda: self.view and self.view.go_forward(), ["<Alt>Right"]),
                   ("save", self.save_page, ["<Control>s"]), ("source", self.view_source, ["<Control>u"]),
                   ("inspect", lambda: self.view and self.view.get_inspector().show(), ["<Control><Shift>i", "F12"]), ("clear", self.clear_data, ["<Control><Shift>Delete"]),
                   ("engine", self.choose_engine, []), ("next-tab", lambda: self.tabs.select_next_page(), ["<Control>Tab", "<Control>Page_Down"]),
                   ("prev-tab", lambda: self.tabs.select_previous_page(), ["<Control><Shift>Tab", "<Control>Page_Up"]),
                   ("stop", self.escape, ["Escape"]), ("fullscreen", lambda: self.unfullscreen() if self.is_fullscreen() else self.fullscreen(), ["F11"]))
        # Ctrl+1 to 8 choose a tab and Ctrl+9 the last one; the second name is what a French keyboard sends for the same key.
        for n, french in enumerate(("ampersand", "eacute", "quotedbl", "apostrophe", "parenleft", "", "egrave", "underscore", "ccedilla"), 1):
            actions += ((f"tab-{n}", lambda n=n: self.pick_tab(n), [f"<Control>{n}", f"<Control>KP_{n}"] + ([f"<Control>{french}"] if french else [])),)
        for name, run, keys in actions:
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _p, run=run: run())
            self.add_action(a)
            app.set_accels_for_action(f"win.{name}", keys)
        self.connect("notify::fullscreened", lambda *_: self.fill_screen())

    # -- where things are ----------------------------------------------------------------------------------------
    def on_setting(self, key: str, _value):
        """Another template: the same window, tabs and pages, put together anew."""
        if not self.due and key.startswith(("appearance.", "panel.clock")):
            def now():
                self.due = 0
                if self.get_application() is None:
                    return False
                if forms.of(self.app.settings, "browser") != self.form:
                    self.arrange()
                self.renew()
                return False
            self.due = GLib.timeout_add(120, now)

    def renew(self):
        """Write the first page again wherever it is open."""
        for i in range(self.tabs.get_n_pages()):
            view = self.tabs.get_nth_page(i).get_child()
            if (view.get_uri() or "").startswith(HOME_PAGE):
                view.reload()

    def fill_screen(self):
        for w in self.chrome:
            w.set_visible(not self.is_fullscreen())
        (self.sheet.add_css_class if self.is_fullscreen() else self.sheet.remove_css_class)("bare")

    due = 0

    def arrange(self):
        self.suggest.popdown()
        for w in (self.b_back, self.b_fwd, self.b_reload, self.url, self.mark, self.b_star, self.b_downloads, self.b_new, self.b_menu, self.page_name, self.sheet, self.find_bar):
            if w.get_parent():                            # every one of them is in a plain box
                w.get_parent().remove(w)
        if self.strip:
            self.strip.cut()
        self.form = forms.of(self.app.settings, "browser")
        self.chrome = []
        content = getattr(self, f"as_{self.form}")()
        content.add_css_class("web")
        content.add_css_class(f"web-{self.form}")
        self.set_content(content)
        self.fill_screen()

    def tabs_as(self, **how) -> Gtk.Widget:
        self.strip = TabStrip(self, self.form, **how)
        return self.strip.view

    def go_keys(self) -> Gtk.Box:
        return box(self.b_back, self.b_fwd, self.b_reload, spacing=3, valign=Gtk.Align.CENTER, css=("web-keys",))

    def page_keys(self, *more) -> Gtk.Box:
        return box(self.mark, self.b_star, self.b_downloads, *more, self.b_menu, spacing=3, valign=Gtk.Align.CENTER, css=("web-keys",))

    def bar(self, start: Gtk.Widget | None, *middle, end: Gtk.Widget | None = None, **props) -> Adw.HeaderBar:
        """The title bar with these parts between the window's own buttons."""
        head = Adw.HeaderBar(title_widget=box(*middle, spacing=10, hexpand=True, css=("web-bar",)), centering_policy=Adw.CenteringPolicy.LOOSE, **props)
        if start:
            head.pack_start(start)
        if end:
            head.pack_end(end)
        self.chrome.append(head)
        return head

    def row(self, *parts, css: str = "") -> Gtk.Widget:
        out = Gtk.WindowHandle(child=box(*parts, spacing=10, css=("web-row", *([css] if css else []))))
        self.chrome.append(out)
        return out

    def page(self) -> Gtk.Box:
        return box(self.sheet, self.find_bar, vertical=True, hexpand=True, vexpand=True)

    def as_rail(self):
        left = Adw.HeaderBar(title_widget=box(), show_end_title_buttons=False)
        left.pack_start(self.go_keys())
        left.pack_end(box(self.b_new, valign=Gtk.Align.CENTER))
        side = box(left, box(self.url, css=("rail-address",)), self.tabs_as(column=True), vertical=True, css=("rail-pane", "web-rail"))
        side.set_size_request(258, -1)
        side.set_hexpand(False)
        self.chrome.append(side)
        return box(side, box(self.bar(None, self.page_name, end=self.page_keys(), show_start_title_buttons=False), self.page(), vertical=True, hexpand=True))

    def as_tray(self):
        top = self.bar(self.go_keys(), self.url, end=self.page_keys())
        return box(top, self.row(self.tabs_as(), self.b_new), self.page(), vertical=True)

    def as_pads(self):
        side = Gtk.WindowHandle(child=box(self.tabs_as(column=True, small=True, wide=False), self.b_new, vertical=True, spacing=8, css=("web-column",)))
        side.set_hexpand(False)
        self.b_new.set_halign(Gtk.Align.CENTER)
        top = self.bar(self.go_keys(), self.url, end=self.page_keys())
        self.chrome.append(side)
        return box(top, box(side, self.page()), vertical=True)

    def as_chips(self):
        top = self.bar(box(self.tabs_as(), box(self.b_new, valign=Gtk.Align.CENTER), spacing=8))
        return box(top, self.row(self.go_keys(), self.url, self.page_keys(), css="web-large"), self.page(), vertical=True)

    def as_slabs(self):
        return box(self.bar(self.go_keys(), self.url, end=self.page_keys()), self.row(self.tabs_as(), self.b_new), self.page(), vertical=True)

    def as_lens(self):
        view = self.tabs_as(small=True)
        view.set_hexpand(False)
        top = self.bar(None, box(hexpand=True), view, box(self.b_new, valign=Gtk.Align.CENTER), box(hexpand=True))
        return box(top, self.row(self.go_keys(), self.url, self.page_keys()), self.page(), vertical=True)

    def as_stream(self):
        """The tabs are drops in a trough of glass; under them one long field in the middle."""
        self.url.set_size_request(320, -1)
        return box(self.bar(self.go_keys(), self.tabs_as(), box(self.b_new, valign=Gtk.Align.CENTER), end=self.page_keys()),
                   self.row(Adw.Clamp(child=self.url, maximum_size=760, hexpand=True)), self.page(), vertical=True)

    def as_capsule(self):
        view = self.tabs_as()
        self.url.set_size_request(200, -1)
        return box(self.bar(self.go_keys(), self.url, view, box(self.b_new, valign=Gtk.Align.CENTER), end=self.page_keys()), self.page(), vertical=True)

    def as_bubbles(self):
        side = Gtk.WindowHandle(child=box(self.tabs_as(column=True), self.b_new, vertical=True, spacing=8, css=("web-column",)))
        side.set_size_request(216, -1)
        side.set_hexpand(False)
        top = self.bar(self.go_keys(), self.url, end=self.page_keys())
        self.chrome.append(side)
        return box(top, box(self.page(), side), vertical=True)

    def as_blocks(self):
        top = self.bar(self.go_keys(), self.url, end=self.page_keys())
        return box(top, self.page(), self.row(self.tabs_as(), self.b_new), vertical=True)

    def as_foot(self):
        view = self.tabs_as(small=True)
        view.set_hexpand(False)
        self.url.set_size_request(260, -1)
        top = self.bar(None, self.page_name)
        dock = box(self.go_keys(), view, self.b_new, self.url, self.page_keys(), spacing=8, css=("web-dock",), hexpand=True)
        return box(top, self.page(), self.row(dock), vertical=True)

    # -- the menu of a tab
    def tab_menu(self, page: Adw.TabPage, key: Gtk.Widget):
        if self.popped:
            self.popped.unparent()
        many, menu = self.tabs.get_n_pages() > 1, Gio.Menu()
        for name, text, run, can in (("tab-reload", "Reload", lambda: page.get_child().reload(), True), ("tab-copy", "Duplicate", lambda: self.copy_tab(page, self), True),
                                     ("tab-move", "Move to a new window", lambda: self.move_tab(page), many), ("tab-others", "Close other tabs", lambda: self.tabs.close_other_pages(page), many),
                                     ("tab-close", "Close", lambda: self.tabs.close_page(page), True)):
            a = Gio.SimpleAction(name=name, enabled=can)
            a.connect("activate", lambda _a, _p, run=run: run())
            self.add_action(a)
            menu.append(text, f"win.{name}")
        self.popped = Gtk.PopoverMenu(menu_model=menu, has_arrow=False)
        self.popped.set_parent(self.sheet)               # not in the key: that may be gone when the menu closes
        ok, at = key.compute_bounds(self.sheet)
        if ok:
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = int(at.get_x()), int(at.get_y()), int(at.get_width()), int(at.get_height())
            self.popped.set_pointing_to(r)
        self.popped.popup()

    def copy_tab(self, page: Adw.TabPage, window: "BrowserWindow"):
        """The same page with its way back, in a tab of `window`."""
        old = page.get_child()
        new = window.new_tab(old.get_uri() or None)
        if not (old.get_uri() or HOME_PAGE).startswith(HOME_PAGE):
            new.stop_loading()
            new.restore_session_state(old.get_session_state())
            now = new.get_back_forward_list().get_current_item()
            new.go_to_back_forward_list_item(now) if now else new.load_uri(old.get_uri())

    def pick_tab(self, n: int):
        many = self.tabs.get_n_pages()
        if n == 9 or n <= many:
            self.tabs.set_selected_page(self.tabs.get_nth_page(many - 1 if n == 9 else n - 1))

    def move_tab(self, page: Adw.TabPage):
        self.copy_tab(page, self.app.new_window(private=self.private, blank=True))
        self.tabs.close_page(page)

    # -- tabs --------------------------------------------------------------------------------------------------
    @property
    def view(self) -> WebKit.WebView | None:
        page = self.tabs.get_selected_page()
        return page.get_child() if page else None

    def new_tab(self, url: str | None = None, related: WebKit.WebView | None = None, select=True, focus_url=False) -> WebKit.WebView:
        if related is not None:
            view = WebKit.WebView(related_view=related)
        else:
            view = WebKit.WebView(network_session=self.session, settings=self.app.web_settings, user_content_manager=self.app.content)
        view.set_vexpand(True)
        page = self.tabs.append(view)
        page.set_title("New tab")
        view.connect("notify::title", lambda v, _p: (page.set_title(v.get_title() or v.get_uri() or "New tab"), self.sync()))
        view.connect("notify::uri", lambda *_: self.sync())
        view.connect("notify::estimated-load-progress", lambda *_: self.sync())
        view.connect("notify::is-loading", lambda v, _p: (page.set_loading(v.is_loading()), self.sync()))
        view.connect("notify::favicon", lambda v, _p: page.set_icon(v.get_favicon()))
        view.private = self.private
        view.connect("load-changed", self.on_load)
        view.connect("load-failed-with-tls-errors", self.on_tls_error)
        view.connect("create", lambda v, _nav: self.new_tab(related=v))
        view.connect("close", lambda v: self.tabs.close_page(self.tabs.get_page(v)))
        view.connect("mouse-target-changed", self.on_hover)
        view.connect("permission-request", self.on_permission)
        view.connect("decide-policy", self.on_policy)
        view.connect("enter-fullscreen", lambda *_: self.fullscreen() or False)
        view.connect("leave-fullscreen", lambda *_: self.unfullscreen() or False)
        view.connect("web-process-terminated", lambda v, reason: self.toast("This page stopped working and was closed. Reload to try again."))
        view.get_find_controller().connect("counted-matches", lambda _c, n: self.find_count.set_label(f"{n} match{'' if n == 1 else 'es'}"))
        view.get_find_controller().connect("failed-to-find-text", lambda *_: self.find_count.set_label("No matches"))
        if select:
            self.tabs.set_selected_page(page)
        if url:
            view.load_uri(url)
        elif related is None:
            self.start_page(view)
        if focus_url or (not url and related is None):
            self.url.grab_focus()
        return view

    def close_tab(self):
        page = self.tabs.get_selected_page()
        if page:
            self.tabs.close_page(page)

    def on_close_page(self, tabs, page):
        tabs.close_page_finish(page, True)
        if tabs.get_n_pages() == 0:
            GLib.idle_add(lambda: self.close() and False)
        return True

    def start_page(self, view: WebKit.WebView):
        ground = Gdk.RGBA()
        ground.parse(theme.of(self.app.settings)["window"])
        view.set_background_color(ground)                 # no white flash before the page is there
        view.load_uri(HOME_PAGE)

    # -- navigation --------------------------------------------------------------------------------------------
    def go(self, text: str):
        self.suggest.popdown()
        view = self.view or self.new_tab()
        url = to_url(text, self.app.engine)
        if url == HOME_PAGE:
            self.start_page(view)
        else:
            view.load_uri(url)
        view.grab_focus()

    def reload(self):
        if self.view:
            self.view.stop_loading() if self.view.is_loading() else self.view.reload()

    def escape(self):
        if self.find_bar.get_reveal_child():
            self.close_find()
        elif self.is_fullscreen():
            self.unfullscreen()
        elif self.view and self.view.is_loading():
            self.view.stop_loading()
        else:
            self.sync()
            self.view and self.view.grab_focus()

    def on_load(self, view, event):
        if event == WebKit.LoadEvent.COMMITTED:
            view.shown = True
            if not (view.get_uri() or "").startswith(HOME_PAGE):
                white = Gdk.RGBA()
                white.parse("#ffffff")                    # what web sites expect
                view.set_background_color(white)
        if event == WebKit.LoadEvent.FINISHED and not self.private:
            self.app.history.add(view.get_uri() or "", view.get_title() or "")

    def on_tls_error(self, view, uri, cert, errors):
        host = GLib.markup_escape_text(urlsplit(uri).hostname or uri)
        view.load_alternate_html(f"""<!doctype html><meta charset=utf-8><title>Connection not secure</title>
            <body style="font:16px Quicksand,sans-serif;max-width:640px;margin:14vh auto;padding:0 24px;background:#14181a;color:#e9e6df">
            <h1 style="color:#e5674c">This connection is not secure</h1>
            <p>The certificate that <b>{host}</b> presented could not be verified, so someone may be impersonating the site.
            Ashref OS did not load the page.</p><p style="opacity:.7">There is no option to continue: passwords and other data you enter could be read by others.</p>""", uri, None)
        return True

    def on_policy(self, view, decision, kind):
        if kind == WebKit.PolicyDecisionType.RESPONSE and not decision.is_mime_type_supported():
            decision.download()
            return True
        if kind == WebKit.PolicyDecisionType.NAVIGATION_ACTION:
            action = decision.get_navigation_action()
            uri = action.get_request().get_uri() or ""
            if uri.startswith((startpage.GO, startpage.SPACE)):       # what the first page can ask for; nobody else can
                decision.ignore()
                if (view.get_uri() or "").startswith(HOME_PAGE) and action.is_user_gesture():
                    if uri.startswith(startpage.GO):
                        self.go((parse_qs(urlsplit(uri).query).get("q") or [""])[0])
                    else:
                        self.app.open_space(uri.removeprefix(startpage.SPACE).strip("/"))
                return True
            middle = action.get_mouse_button() == 2 or (action.get_mouse_button() == 1 and action.get_modifiers() & Gdk.ModifierType.CONTROL_MASK)
            if middle and action.get_navigation_type() == WebKit.NavigationType.LINK_CLICKED:
                decision.ignore()
                self.new_tab(action.get_request().get_uri(), select=False)
                return True
        return False

    def on_permission(self, view, request):
        kinds = {WebKit.GeolocationPermissionRequest: "know your location", WebKit.NotificationPermissionRequest: "show notifications",
                 WebKit.UserMediaPermissionRequest: "use your camera or microphone", WebKit.ClipboardPermissionRequest: "read the clipboard"}
        what = next((text for cls, text in kinds.items() if isinstance(request, cls)), None)
        if what is None:
            request.deny()
            return True
        host = urlsplit(view.get_uri() or "").hostname or "This site"
        d = Adw.AlertDialog(heading=f"Allow {host} to {what}?", body="The permission applies until you close the tab.", close_response="deny", default_response="deny")
        d.add_response("deny", "Don't allow"); d.add_response("allow", "Allow")
        d.connect("response", lambda _d, r: request.allow() if r == "allow" else request.deny())
        d.present(self)
        return True

    def on_hover(self, _view, hit, _mods):
        uri = hit.get_link_uri() if hit.context_is_link() else None
        self.hover.set_label(uri or ""); self.hover.set_visible(bool(uri))

    def sync(self):
        v = self.view
        uri = (v.get_uri() if v else "") or ""
        shown = "" if uri.startswith(HOME_PAGE) or uri == "about:blank" else uri
        if not self.url.has_focus() or not self.url.get_text():
            self.url.handler_block_by_func(self.on_typed); self.url.set_text(shown); self.url.handler_unblock_by_func(self.on_typed)
        secure = uri.startswith("https://")
        self.url.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY, "channel-secure-symbolic" if secure else "channel-insecure-symbolic" if uri.startswith("http://") else "system-search-symbolic" if not shown else None)
        self.url.set_icon_tooltip_text(Gtk.EntryIconPosition.PRIMARY, "Encrypted connection" if secure else "Not encrypted: others on the network can read this page" if uri.startswith("http://") else None)
        self.b_back.set_sensitive(bool(v and v.can_go_back())); self.b_fwd.set_sensitive(bool(v and v.can_go_forward()))
        loading = bool(v and v.is_loading())
        self.b_reload.set_icon_name("process-stop-symbolic" if loading else "view-refresh-symbolic")
        self.progress.set_visible(loading); self.progress.set_fraction(v.get_estimated_load_progress() if v else 0)
        self.b_star.set_icon_name("starred-symbolic" if self.app.bookmarks.has(uri) else "non-starred-symbolic")
        self.b_star.set_sensitive(uri.startswith(("http", "file")))
        self.page_name.set_label((v.get_title() if v else "") or "New tab")
        self.set_title(f"{v.get_title()} · Web Browser" if v and v.get_title() else "Web Browser")

    def on_typed(self, entry):
        text = entry.get_text().strip()
        while r := self.suggest_list.get_first_child():
            self.suggest_list.remove(r)
        if len(text) < 2 or not entry.has_focus() or self.private:
            return self.suggest.popdown()
        rows = self.app.history.suggest(text)
        for url, title in rows:
            row = Gtk.ListBoxRow(child=box(label(title, ellipsize=Pango.EllipsizeMode.END), label(url, ("dim", "small"), ellipsize=Pango.EllipsizeMode.MIDDLE), vertical=True))
            row.url = url
            self.suggest_list.append(row)
        if rows:
            self.suggest.set_size_request(max(360, self.url.get_width()), -1)
            self.suggest.popup()
        else:
            self.suggest.popdown()

    def site_info(self):
        v = self.view
        if not v or not (v.get_uri() or "").startswith("http"):
            return
        ok, cert, errors = v.get_tls_info()
        host = urlsplit(v.get_uri()).hostname
        if ok and cert is not None and not errors:
            body = f"The connection to {host} is encrypted and the site's certificate is valid.\n\nIssued to: {cert.get_subject_name()}\nIssued by: {cert.get_issuer_name()}"
            exp = cert.get_not_valid_after()
            body += f"\nValid until: {exp.format('%-d %B %Y')}" if exp else ""
        else:
            body = f"The connection to {host} is not encrypted. Don't enter passwords or card numbers here."
        d = Adw.AlertDialog(heading=host, body=body)
        d.add_response("ok", "Close")
        d.present(self)

    # -- page tools --------------------------------------------------------------------------------------------
    def toast(self, text: str, action: str | None = None, run=None):
        t = Adw.Toast(title=text, timeout=4)
        if action and run:
            t.set_button_label(action); t.connect("button-clicked", lambda *_: run())
        self.toasts.add_toast(t)

    def zoom(self, factor: float):
        if self.view:
            self.view.set_zoom_level(1.0 if not factor else max(0.3, min(5.0, self.view.get_zoom_level() * factor)))
            self.toast(f"Zoom {self.view.get_zoom_level() * 100:.0f} %")

    def open_find(self):
        self.find_bar.set_reveal_child(True)
        self.find_entry.grab_focus()
        self.find(self.find_entry.get_text())

    def close_find(self):
        self.find_bar.set_reveal_child(False)
        if self.view:
            self.view.get_find_controller().search_finish()
            self.view.grab_focus()

    def find(self, text: str):
        if not self.view:
            return
        fc = self.view.get_find_controller()
        if not text:
            self.find_count.set_label("")
            return fc.search_finish()
        opts = WebKit.FindOptions.CASE_INSENSITIVE | WebKit.FindOptions.WRAP_AROUND
        fc.count_matches(text, opts, 9999)
        fc.search(text, opts, 9999)

    def bookmark(self):
        v = self.view
        if v and (v.get_uri() or "").startswith(("http", "file")):
            added = self.app.bookmarks.toggle(v.get_uri(), v.get_title() or "")
            self.toast("Bookmark added" if added else "Bookmark removed")
            self.sync()

    def save_page(self):
        v = self.view
        if not v or not v.get_uri():
            return
        name = fileops.unique(Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or Path.home()) / ((v.get_title() or "page")[:80].replace("/", "-") + ".mhtml"))
        def done(view, res):
            try:
                view.save_to_file_finish(res)
                self.toast(f"Saved {name.name} in Downloads")
            except GLib.Error as e:
                self.app.error("Couldn't save the page", e)
        v.save_to_file(Gio.File.new_for_path(str(name)), WebKit.SaveMode.MHTML, None, done)

    def view_source(self):
        v = self.view
        if not v or not v.get_main_resource():
            return
        def done(res, result):
            try:
                data = res.get_data_finish(result)
            except GLib.Error as e:
                return self.app.error("Couldn't read the page source", e)
            text = GLib.markup_escape_text(bytes(data).decode("utf-8", "replace"))
            self.new_tab().load_html(f"<!doctype html><meta charset=utf-8><title>Source of {GLib.markup_escape_text(v.get_uri())}</title>"
                                     f"<pre style='font:13px JetBrains Mono,monospace;white-space:pre-wrap;word-break:break-all'>{text}</pre>", "about:blank")
        v.get_main_resource().get_data(None, done)

    def library(self, which: str):
        """Bookmarks or history in a dialog: click to open, the button removes the entry."""
        listbox = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        search = Gtk.SearchEntry(placeholder_text="Search")
        d = Adw.Dialog(title=which.capitalize(), content_width=620, content_height=560)
        def fill():
            while r := listbox.get_first_child():
                listbox.remove(r)
            q = search.get_text().strip().casefold()
            if which == "bookmarks":
                rows = [(b["url"], b["title"], "") for b in self.app.bookmarks.items if q in b["url"].casefold() or q in b["title"].casefold()]
            else:
                rows = [(u, t, time.strftime("%-d %b %H:%M", time.localtime(last))) for u, t, last in self.app.history.search(q)]
            for url, title, when in rows:
                row = Adw.ActionRow(title=GLib.markup_escape_text(title[:90]), subtitle=GLib.markup_escape_text(url[:110]), activatable=True, title_lines=1, subtitle_lines=1)
                if when:
                    row.add_suffix(label(when, ("dim", "small")))
                def remove(url=url, title=title):
                    self.app.bookmarks.toggle(url, title) if which == "bookmarks" else self.app.history.remove(url)
                    fill(); self.sync()
                row.add_suffix(button("user-trash-symbolic", tip="Remove", css=("flat",), click=remove))
                row.connect("activated", lambda _r, url=url: (d.close(), self.new_tab(url)))
                listbox.append(row)
            if not rows:
                listbox.append(Adw.ActionRow(title="Nothing here yet" if not q else "No matches"))
        search.connect("search-changed", lambda *_: fill())
        body = box(search, Gtk.ScrolledWindow(child=listbox, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER), vertical=True, spacing=12, margin_top=6, margin_bottom=16, margin_start=16, margin_end=16)
        view = Adw.ToolbarView(content=body)
        view.add_top_bar(Adw.HeaderBar())
        d.set_child(view)
        fill()
        d.present(self)

    def clear_data(self):
        def run():
            self.app.history.clear()
            self.app.session.get_website_data_manager().clear(WebKit.WebsiteDataTypes.ALL, 0, None, lambda m, r: (m.clear_finish(r), self.toast("Browsing data cleared")))
        d = Adw.AlertDialog(heading="Clear browsing data?", body="This removes history, cookies, the cache and data stored by websites. You will be signed out of sites. Bookmarks are kept.",
                            close_response="cancel", default_response="cancel")
        d.add_response("cancel", "Cancel"); d.add_response("go", "Clear")
        d.set_response_appearance("go", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda _d, r: r == "go" and run())
        d.present(self)

    def choose_engine(self):
        group = Adw.PreferencesGroup(title="Search engine", description="Used when what you type in the address bar isn't an address.")
        first = None
        d = Adw.Dialog(title="Search engine", content_width=420)
        for name in ENGINES:
            check = Gtk.CheckButton(active=name == self.app.engine, group=first)
            first = first or check
            row = Adw.ActionRow(title=name, subtitle=urlsplit(ENGINES[name]).hostname, activatable_widget=check)
            row.add_prefix(check)
            check.connect("toggled", lambda c, name=name: c.get_active() and self.app.set_engine(name))
            group.add(row)
        view = Adw.ToolbarView(content=box(group, vertical=True, margin_top=6, margin_bottom=18, margin_start=16, margin_end=16))
        view.add_top_bar(Adw.HeaderBar())
        d.set_child(view)
        d.present(self)

    # -- downloads ---------------------------------------------------------------------------------------------
    def add_download(self, download: WebKit.Download):
        name, state = label("Starting…", ellipsize=Pango.EllipsizeMode.MIDDLE, hexpand=True), label("", ("dim", "small"))
        bar = Gtk.ProgressBar()
        cancel = button("process-stop-symbolic", tip="Cancel", css=("flat",), click=download.cancel)
        opener = button("folder-open-symbolic", tip="Show in Files", css=("flat",))
        opener.set_visible(False)
        row = Gtk.ListBoxRow(child=box(box(name, state, bar, vertical=True, spacing=4, hexpand=True), cancel, opener, spacing=8, margin_top=8, margin_bottom=8, margin_start=10, margin_end=10),
                             activatable=False)
        self.downloads.prepend(row)
        self.b_downloads.set_visible(True)
        self.b_downloads.add_css_class("accent")

        def decide(dl, suggested):
            folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or Path.home() / "Downloads")
            folder.mkdir(parents=True, exist_ok=True)
            safe = Path(suggested or "download").name.lstrip(".") or "download"   # never let a site choose the folder or create a hidden file
            target = fileops.unique(folder / safe)
            dl.set_allow_overwrite(False)
            dl.set_destination(str(target))
            name.set_label(target.name)
            origin = dl.get_web_view()
            if origin is not None and not getattr(origin, "shown", False) and self.tabs.get_page(origin) is not None:
                self.start_page(origin)                    # a tab opened for a download has no page of its own to show
            return True
        def progress(dl, *_):
            bar.set_fraction(dl.get_estimated_progress())
            state.set_label(f"{fileops.human_size(dl.get_received_data_length())} · {dl.get_estimated_progress() * 100:.0f} %")
        def finished(dl):
            bar.set_visible(False); cancel.set_visible(False)
            dest = dl.get_destination()
            if dest and Path(dest).exists() and not getattr(dl, "broken", False):
                state.set_label(f"Done · {fileops.human_size(Path(dest).stat().st_size)}")
                opener.set_visible(True)
                opener.connect("clicked", lambda *_: Gio.AppInfo.launch_default_for_uri(Path(dest).parent.as_uri(), None))
                self.toast(f"Downloaded {Path(dest).name}", "Show", lambda: Gio.AppInfo.launch_default_for_uri(Path(dest).parent.as_uri(), None))
        def failed(dl, error):
            dl.broken = True
            state.set_label("Cancelled" if error.matches(WebKit.DownloadError.quark(), WebKit.DownloadError.CANCELLED_BY_USER) else f"Failed: {error.message}")
        download.connect("decide-destination", decide)
        download.connect("notify::estimated-progress", progress)
        download.connect("finished", finished)
        download.connect("failed", failed)


class Browser(AshrefApp):
    name = "Browser"

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.add_main_option("private", ord("p"), GLib.OptionFlags.NONE, GLib.OptionArg.NONE, "Open a private window", None)
        self.ready = False
        self.want_private = False

    def title(self):
        return "Web Browser"

    def do_handle_local_options(self, options):
        self.want_private = options.contains("private")
        return -1

    def prepare(self, session: WebKit.NetworkSession):
        session.set_itp_enabled(True)
        session.get_cookie_manager().set_accept_policy(WebKit.CookieAcceptPolicy.NO_THIRD_PARTY)
        session.connect("download-started", lambda _s, dl: self.on_download(dl))

    def setup(self):
        if self.ready:
            return
        self.ready = True
        data, cache = paths.ensure(paths.DATA / "browser"), paths.ensure(paths.CACHE / "browser")
        self.session = WebKit.NetworkSession.new(str(data), str(cache))
        self.session.get_cookie_manager().set_persistent_storage(str(data / "cookies.sqlite"), WebKit.CookiePersistentStorage.SQLITE)
        self.prepare(self.session)
        self.session.get_website_data_manager().set_favicons_enabled(True)
        web = WebKit.WebContext.get_default()
        web.register_uri_scheme("ashref", self.on_own_page)
        web.get_security_manager().register_uri_scheme_as_display_isolated("ashref")      # no web site can open, frame or read it
        self.web_settings = WebKit.Settings(enable_developer_extras=True, enable_smooth_scrolling=True, enable_back_forward_navigation_gestures=True,
                                            javascript_can_open_windows_automatically=False, media_playback_requires_user_gesture=True,
                                            default_font_family="Quicksand", monospace_font_family="JetBrains Mono", enable_webrtc=True, enable_media_stream=True)
        self.web_settings.set_user_agent_with_application_details("AshrefOS", "2.0")
        self.content = WebKit.UserContentManager()
        self.history, self.bookmarks = History(data / "history.db"), Bookmarks(data / "bookmarks.json")
        try:
            self.engine = (data / "engine").read_text().strip()
        except OSError:
            self.engine = "DuckDuckGo"
        if self.engine not in ENGINES:
            self.engine = "DuckDuckGo"
        self.set_accels_for_action("app.close-window", ["<Control><Shift>w"])  # Ctrl+W closes a tab here
        self.action("new-window", lambda: self.new_window(), "<Control>n")
        self.action("new-private", lambda: self.new_window(private=True), "<Control><Shift>n", "<Control><Shift>p")

    # -- the first page
    def on_own_page(self, request: WebKit.URISchemeRequest):
        uri = request.get_uri()
        if uri == startpage.WALL:
            try:
                wall = theme.picture(self.settings)
                data = wall.read_bytes()
                return request.finish(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)), len(data), Gio.content_type_guess(wall.name, None)[0])
            except OSError as e:
                return request.finish_error(GLib.Error(str(e)))
        if uri.rstrip("/") != HOME_PAGE.rstrip("/"):
            return request.finish_error(GLib.Error("There is no such page"))
        private = getattr(request.get_web_view(), "private", False)
        sites = startpage.tiles(self.bookmarks.items, [] if private else self.history.top(), private)
        icons, store = {}, self.session.get_website_data_manager().get_favicon_database()

        def answer():
            text = self.first_page(private, [(u, t, icons.get(u, "")) for u, t in sites]).encode()
            request.finish(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(text)), len(text), "text/html")

        def got(db, res, url):
            try:
                icons[url] = "data:image/png;base64," + base64.b64encode(db.get_favicon_finish(res).save_to_png_bytes().get_data()).decode()
            except GLib.Error:
                icons[url] = ""                          # never seen: it gets its first letter
            if len(icons) == len(sites):
                answer()
        for url, _title in sites if store else ():
            store.get_favicon(url, None, got, url)
        if not store:
            answer()

    def first_page(self, private: bool, sites: list) -> str:
        s = self.settings
        look, scheme, plain = s.get("appearance.template"), s.get("appearance.scheme"), s.get("appearance.high_contrast")
        glass = theme.material(wfconfig.effects(s.get("appearance.effects"), self.styler.software), plain) == "blur"
        mine = [] if private else [(x.id, x.name, theme.series(s)[x.hue]) for x in spaces.Spaces().load()[:6]]
        return startpage.page(forms.of(s, "browser"), theme.css_variables(scheme, s.get("appearance.accent"), plain, "solid", True, look), (paths.SHARE / "css/start.css").read_text("utf-8"),
                              fonts.family(s), scheme, account.name(), self.engine, sites, mine, private, s.get("panel.clock_24h"), glass, secrets.token_urlsafe(12))

    def open_space(self, ident: str):
        if spaces.Spaces().get(ident):
            Gio.bus_get_sync(Gio.BusType.SESSION, None).call("org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell", "Do", GLib.Variant("(s)", (f"space-open {ident}",)), None,
                                                             Gio.DBusCallFlags.NONE, 5000, None, None)

    def set_engine(self, name: str):
        self.engine = name
        paths.atomic_write(paths.DATA / "browser" / "engine", name)

    def new_window(self, urls=(), private=False, blank=False) -> BrowserWindow:
        self.setup()
        w = BrowserWindow(self, private)
        if not blank:
            for u in urls or [None]:
                w.new_tab(u)
        w.present()
        return w

    def do_activate(self):
        self.setup()
        w = self.get_active_window()
        if w is None or self.want_private:
            self.new_window(private=self.want_private)
            self.want_private = False
        else:
            w.present()

    def do_open(self, files, _n, _hint):
        self.setup()
        urls = [f.get_uri() for f in files]
        w = self.get_active_window()
        if isinstance(w, BrowserWindow) and not self.want_private:
            for u in urls:
                w.new_tab(u)
            w.present()
        else:
            self.new_window(urls, private=self.want_private)
            self.want_private = False

    def on_download(self, download: WebKit.Download):
        view = download.get_web_view()
        w = view.get_root() if view else self.get_active_window()
        if isinstance(w, BrowserWindow):
            w.add_download(download)


def main() -> int:
    return Browser().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
