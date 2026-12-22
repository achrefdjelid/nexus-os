"""Terminal: tabs that run your shell (or a given command) in a real pseudo-terminal."""
from __future__ import annotations

import os
import pwd
import sys
import warnings

import gi

gi.require_version("Vte", "3.91")
from gi.repository import Vte  # noqa: E402

from ..core import theme  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, NexusApp, Pango, box, button  # noqa: E402

warnings.filterwarnings("ignore", category=DeprecationWarning)  # VTE's replacement for the title signal isn't in every 0.7x release
PCRE2_CASELESS, PCRE2_MULTILINE = 0x00000008, 0x00000400
URL = r"(?:https?|ftp)://[\w\-.~:/?#\[\]@!$&'()*+,;=%]+[\w\-~/#@$&*+=%]"
PALETTES = {  # 16 ANSI colours tuned for each background
    "dark": ["#22272a", "#f0715f", "#8fc47a", "#e8b65a", "#6aa8e8", "#c08be0", "#5cc4c0", "#d5d2ca",
             "#586063", "#ff8f7d", "#a8dc92", "#f6cd7b", "#8dc0f5", "#d6a8f0", "#7edcd8", "#f6f4ee"],
    "light": ["#2c3133", "#c23a2a", "#3c7d2a", "#946200", "#1f62b0", "#8540ad", "#1b7f7b", "#b9b5aa",
              "#5d6466", "#d94f3d", "#4f9a38", "#b07a00", "#2f7bd0", "#9d57c6", "#22999a", "#1c1f20"],
}


def rgba(value: str) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(value)
    return c


class Tab:
    def __init__(self, win: "TerminalWindow", cwd: str | None, command: list[str] | None):
        self.win, self.pid = win, None
        t = self.term = Vte.Terminal(scrollback_lines=10000, scroll_on_keystroke=True, allow_hyperlink=True,
                                     audible_bell=False, hexpand=True, vexpand=True)
        t.set_font(Pango.FontDescription("JetBrains Mono 11"))
        t.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)
        t.set_mouse_autohide(True)
        t.search_set_wrap_around(True)
        self.url_tag = t.match_add_regex(Vte.Regex.new_for_match(URL, -1, PCRE2_MULTILINE), 0)
        t.match_set_cursor_name(self.url_tag, "pointer")
        self.widget = Gtk.ScrolledWindow(child=t, hscrollbar_policy=Gtk.PolicyType.NEVER)
        user = pwd.getpwuid(os.getuid())
        argv = command or [os.environ.get("SHELL") or user.pw_shell or "/bin/bash"]
        env = dict(os.environ, TERM="xterm-256color", COLORTERM="truecolor")
        env.pop("GSK_RENDERER", None)
        t.spawn_async(Vte.PtyFlags.DEFAULT, cwd if cwd and os.path.isdir(cwd) else user.pw_dir, argv, [f"{k}={v}" for k, v in env.items()],
                      GLib.SpawnFlags.SEARCH_PATH, None, None, -1, None, self.spawned)
        t.connect("child-exited", lambda *_: win.close_tab(self, force=True))
        t.connect("window-title-changed", lambda *_: win.retitle(self))
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", self.clicked)
        t.add_controller(click)
        self.title = os.path.basename(argv[0])

    def spawned(self, _term, pid, error, *_):
        if error is not None:
            self.term.feed(f"\r\nCould not start the program: {error.message}\r\n".encode())
        self.pid = pid

    def clicked(self, gesture, _n, x, y):
        button_no = gesture.get_current_button()
        if button_no == 3:
            self.win.popup(self, x, y)
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        elif button_no == 1 and gesture.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            url = self.term.check_hyperlink_at(x, y) or self.term.check_match_at(x, y)[0]
            if url:
                Gio.AppInfo.launch_default_for_uri(url, None)
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def cwd(self) -> str | None:
        try:
            return os.readlink(f"/proc/{self.pid}/cwd") if self.pid else None
        except OSError:
            return None

    def busy(self) -> bool:
        """True while a program other than the shell itself is running in this tab."""
        try:
            return self.pid is not None and os.tcgetpgrp(self.term.get_pty().get_fd()) != self.pid
        except OSError:
            return False


class TerminalWindow:
    def __init__(self, app: "Terminal", cwd, command):
        self.app, self.tabs, self.scale = app, {}, 1.0
        self.view = Adw.TabView()
        self.view.connect("close-page", self.on_close_page)
        self.view.connect("notify::selected-page", lambda *_: self.sync_title())
        bar = Adw.TabBar(view=self.view, autohide=True)
        header = Adw.HeaderBar()
        header.pack_start(button("tab-new-symbolic", tip="New tab (Ctrl+Shift+T)", click=lambda: self.new_tab()))
        menu = Gio.Menu()
        for text, action in (("New window", "win.new-window"), ("Find…", "win.find"), ("Copy", "win.copy"), ("Paste", "win.paste"),
                             ("Select all", "win.select-all"), ("Larger text", "win.zoom-in"), ("Smaller text", "win.zoom-out"), ("Clear", "win.reset")):
            menu.append(text, action)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="Menu", primary=True))
        self.find = Gtk.SearchEntry(placeholder_text="Find in the output", hexpand=True)
        self.find.connect("search-changed", self.search)
        self.find.connect("activate", lambda *_: self.current().term.search_find_previous())
        self.find.connect("stop-search", lambda *_: (self.find_bar.set_search_mode(False), self.current().term.grab_focus()))
        self.find_bar = Gtk.SearchBar(child=box(self.find, button("go-up-symbolic", tip="Previous", click=lambda: self.current().term.search_find_previous()),
                                                button("go-down-symbolic", tip="Next", click=lambda: self.current().term.search_find_next()), spacing=6))
        self.find_bar.connect_entry(self.find)
        content = box(bar, self.find_bar, self.view, vertical=True)
        self.win = app.window(content, header, title="Terminal")
        self.win.add_css_class("terminal")
        self.win.connect("close-request", self.on_close_window)
        self.menu = Gtk.PopoverMenu(has_arrow=False, halign=Gtk.Align.START, menu_model=self.context_menu())
        self.menu.set_parent(self.view)
        for name, run, keys in (("new-tab", lambda: self.new_tab(), ["<Control><Shift>t"]), ("new-window", lambda: TerminalWindow(app, self.current().cwd(), None).win.present(), ["<Control><Shift>n"]),
                                ("close-tab", lambda: self.close_tab(self.current()), ["<Control><Shift>w"]), ("copy", lambda: self.current().term.copy_clipboard_format(Vte.Format.TEXT), ["<Control><Shift>c"]),
                                ("paste", lambda: self.current().term.paste_clipboard(), ["<Control><Shift>v"]), ("select-all", lambda: self.current().term.select_all(), ["<Control><Shift>a"]),
                                ("find", lambda: (self.find_bar.set_search_mode(True), self.find.grab_focus()), ["<Control><Shift>f"]),
                                ("zoom-in", lambda: self.zoom(1.1), ["<Control>plus", "<Control>equal"]), ("zoom-out", lambda: self.zoom(1 / 1.1), ["<Control>minus"]),
                                ("zoom-reset", lambda: self.zoom(0), ["<Control>0"]), ("reset", lambda: self.current().term.reset(True, True), ["<Control><Shift>k"]),
                                ("next-tab", lambda: self.view.select_next_page(), ["<Control>Page_Down"]), ("prev-tab", lambda: self.view.select_previous_page(), ["<Control>Page_Up"])):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _p, run=run: self.tabs and run())
            self.win.add_action(a)
            app.set_accels_for_action(f"win.{name}", keys)
        app.settings.on_change(lambda key, _v: key.startswith("appearance.") and self.recolor())
        self.new_tab(cwd, command)

    @staticmethod
    def context_menu() -> Gio.Menu:
        menu = Gio.Menu()
        first, second = Gio.Menu(), Gio.Menu()
        first.append("Copy", "win.copy"); first.append("Paste", "win.paste"); first.append("Select all", "win.select-all")
        second.append("New tab", "win.new-tab"); second.append("Find…", "win.find"); second.append("Clear", "win.reset")
        menu.append_section(None, first); menu.append_section(None, second)
        return menu

    def popup(self, tab, x, y):
        px, py = tab.term.translate_coordinates(self.view, x, y)
        rect = Gdk.Rectangle(); rect.x, rect.y, rect.width, rect.height = int(px), int(py), 1, 1
        self.menu.set_pointing_to(rect)
        self.menu.popup()

    def current(self) -> Tab:
        page = self.view.get_selected_page()
        return self.tabs.get(page) if page else None

    def colors(self, tab: Tab):
        scheme = self.app.settings.get("appearance.scheme")
        t = theme.tokens(scheme, self.app.settings.get("appearance.accent"), self.app.settings.get("appearance.high_contrast"))
        tab.term.set_colors(rgba(t["fg"]), rgba(t["view"]), [rgba(c) for c in PALETTES[scheme]])
        tab.term.set_color_cursor(rgba(t["accent"]))
        tab.term.set_font_scale(self.scale)

    def recolor(self):
        for tab in self.tabs.values():
            self.colors(tab)

    def new_tab(self, cwd=None, command=None):
        current = self.current()
        tab = Tab(self, cwd or (current.cwd() if current else None), command)
        page = self.view.append(tab.widget)
        page.set_title(tab.title)
        self.tabs[page] = tab
        tab.page = page
        self.colors(tab)
        self.view.set_selected_page(page)
        tab.term.grab_focus()

    def retitle(self, tab: Tab):
        tab.title = tab.term.get_window_title() or tab.title
        tab.page.set_title(tab.title)
        self.sync_title()

    def sync_title(self):
        tab = self.current()
        if tab:
            self.win.set_title(tab.title)
            tab.term.grab_focus()

    def zoom(self, factor: float):
        self.scale = max(0.5, min(3.0, self.scale * factor)) if factor else 1.0
        self.recolor()

    def search(self, entry):
        text = entry.get_text()
        term = self.current().term
        term.search_set_regex(Vte.Regex.new_for_search(GLib.Regex.escape_string(text, -1), -1, PCRE2_MULTILINE | PCRE2_CASELESS) if text else None, 0)
        if text:
            term.search_find_previous()

    # -- closing: ask before killing a running program
    def close_tab(self, tab: Tab, force=False):
        if tab and tab.page in self.tabs:
            tab.force = force
            self.view.close_page(tab.page)

    def on_close_page(self, view, page):
        tab = self.tabs.get(page)
        def finish(ok: bool):
            if ok:
                self.tabs.pop(page, None)
            view.close_page_finish(page, ok)
            if ok and not self.tabs:
                self.win.destroy()
        if tab is None or getattr(tab, "force", False) or not tab.busy():
            finish(True)
        else:
            self.ask("Close this tab?", "A program is still running in it and will be stopped.", lambda: finish(True), lambda: finish(False))
        return True

    def on_close_window(self, *_):
        if any(t.busy() for t in self.tabs.values()):
            self.ask("Close the terminal?", "Programs are still running and will be stopped.", self.win.destroy, lambda: None)
            return True
        return False

    def ask(self, heading, body, yes, no):
        d = Adw.AlertDialog(heading=heading, body=body, close_response="cancel", default_response="cancel")
        d.add_response("cancel", "Cancel"); d.add_response("close", "Close")
        d.set_response_appearance("close", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda _d, r: yes() if r == "close" else no())
        d.present(self.win)


class Terminal(NexusApp):
    name = "Terminal"
    size = (860, 540)

    def __init__(self, cwd, command):
        super().__init__(flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.cwd, self.command = cwd, command

    def build(self):
        return TerminalWindow(self, self.cwd, self.command).win


def main() -> int:
    args, cwd, command = sys.argv[1:], None, None
    if "--" in args:
        i = args.index("--")
        args, command = args[:i], args[i + 1:] or None
    for a in args:
        if a.startswith("--cwd="):
            cwd = a[6:]
        elif a in ("-h", "--help"):
            print("usage: nexus-app terminal [--cwd=FOLDER] [-- COMMAND [ARGUMENTS]]")
            return 0
    return Terminal(cwd, command).run(sys.argv[:1])


if __name__ == "__main__":
    sys.exit(main())
