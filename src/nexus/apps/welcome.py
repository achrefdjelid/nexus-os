"""Welcome: a short first-run tour that also applies the look you pick."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from ..core import account
from ..core.config import ACCENT_PAIRS, ACCENTS
from ..core.gallery import Gallery
from ..core.looks import LOOKS
from ..core.ui import Adw, Gio, GLib, Gtk, NexusApp, box, button, label

SHORTCUTS = [("Super", "Launcher and search"), ("Super + A", "Quick settings"), ("Super + N", "Notifications and calendar"), ("Super + Space", "Assistant"),
             ("Super + Tab", "All windows"), ("Super + Arrow keys", "Snap a window"), ("Super + 1 … 4", "Switch workspace"), ("Super + /", "All shortcuts")]


class Welcome(NexusApp):
    name = "Welcome"
    size = (760, 600)

    def page(self, title: str, text: str, *children, icon: str | None = None, art: Gtk.Widget | None = None) -> Gtk.Widget:
        col = box(vertical=True, spacing=14, valign=Gtk.Align.CENTER, hexpand=True, margin_start=48, margin_end=48, margin_top=12, margin_bottom=12)
        if art:
            col.append(art)
        if icon:
            col.append(Gtk.Image(icon_name=icon, pixel_size=96))
        col.append(label(title, "title-1", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER))
        col.append(label(text, "dim", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=60))
        for c in children:
            col.append(c)
        return col

    def build(self):
        s = self.settings
        live = Path("/run/live").exists() or "boot=live" in Path("/proc/cmdline").read_text()
        self.carousel = Adw.Carousel(vexpand=True, allow_scroll_wheel=False)
        first = [button(label="Install Ashref OS…", css=("pill",), click=lambda: Gio.DesktopAppInfo.new("org.nexusos.Installer.desktop").launch([], None))] if live else []
        intro = ("You are running the live system: nothing is written to this computer until you install. " if live else "") + \
                "This short tour sets up the look and shows where things are."
        self.carousel.append(self.page("Welcome to Ashref OS", intro, *[box(*first, halign=Gtk.Align.CENTER)] if first else [], art=account.figure(190)))

        modes = box(spacing=10, halign=Gtk.Align.CENTER, css=("linked",))
        group, self.modes = None, {}
        for key, text in (("dark", "Night (dark)"), ("light", "Day (light)")):
            b = Gtk.ToggleButton(label=text, active=s.get("appearance.scheme") == key, group=group)
            group, self.modes[key] = group or b, b
            b.connect("toggled", lambda b, key=key: b.get_active() and s.get("appearance.scheme") != key and s.set("appearance.scheme", key))
            modes.append(b)
        swatches = box(spacing=12, halign=Gtk.Align.CENTER)
        group = None
        for key, colors in ACCENTS.items():
            if key != "lagoon" and any(look.accent == key for look in LOOKS.values()):
                continue                                 # the colour of a template comes with the template
            b = Gtk.ToggleButton(css_classes=["swatch"], tooltip_text=key.capitalize(), active=s.get("appearance.accent") == key, group=group)
            group = group or b
            css = Gtk.CssProvider()
            css.load_from_string(f".swatch-{key} {{ background-image: linear-gradient(135deg, {colors}, {ACCENT_PAIRS[key]}); }}")
            Gtk.StyleContext.add_provider_for_display(b.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 3)
            b.add_css_class(f"swatch-{key}")
            b.update_property([Gtk.AccessibleProperty.LABEL], [f"{key} accent colour"])
            b.connect("toggled", lambda b, key=key: b.get_active() and s.set("appearance.accent", key))
            swatches.append(b)
        s.on_change(lambda key, _v: key == "appearance.scheme" and self.modes[s.get(key)].set_active(True))      # a template may bring its own
        self.carousel.append(self.page("Choose a design", "Every design has a night and a day. The desktop changes at once, and you can change it again in Settings.", modes, Gallery(s, (4, 4), 88, about=False)))
        self.carousel.append(self.page("Make it yours", "Pick another accent colour if you like, or keep the one that comes with the design.", swatches))

        keys = Gtk.Grid(row_spacing=8, column_spacing=22, halign=Gtk.Align.CENTER)
        for n, (combo, what) in enumerate(SHORTCUTS):
            keys.attach(label(combo, ("mono", "heading"), xalign=1), 0, n, 1, 1)
            keys.attach(label(what), 1, n, 1, 1)
        self.carousel.append(self.page("Find your way around", "The bar at the top has search, notifications and the system status. The panel at the side takes you to the places you need most, and the dock holds the applications menu and your apps. Right-click the dock to move, resize or hide it; Settings can turn all of it into one taskbar.", keys))

        links = box(spacing=10, halign=Gtk.Align.CENTER)
        for text, app in (("Open Settings", "settings"), ("Browse the Store", "store"), ("Set up backups", "backup")):
            links.append(button(label=text, css=("pill",), click=lambda app=app: GLib.spawn_async(["nexus-app", app], flags=GLib.SpawnFlags.SEARCH_PATH)))
        self.carousel.append(self.page("You're set", "The assistant (Super + Space) works offline for commands like “dark mode” or “open files”. "
                                                     "Connecting it to an online model is optional and only happens if you add a key in Settings.", links, icon="emblem-ok-symbolic"))
        self.back = button(label="Back", click=lambda: self.move(-1))
        self.next = button(label="Next", click=lambda: self.move(1), css=("suggested-action",))
        dots = Adw.CarouselIndicatorDots(carousel=self.carousel, hexpand=True)
        bar = box(self.back, dots, self.next, spacing=12, margin_start=18, margin_end=18, margin_bottom=16, margin_top=6)
        self.carousel.connect("page-changed", lambda *_: self.sync())
        w = self.window(box(self.carousel, bar, vertical=True), Adw.HeaderBar(show_title=False, css_classes=["flat"]))
        w.connect("close-request", lambda *_: s.set("session.welcomed", True) and False)
        self.sync()
        return w

    def sync(self):
        i, n = round(self.carousel.get_position()), self.carousel.get_n_pages()
        self.back.set_visible(i > 0)
        self.next.set_label("Done" if i == n - 1 else "Next")

    def move(self, by: int):
        i, n = round(self.carousel.get_position()), self.carousel.get_n_pages()
        if i + by >= n:
            self.settings.set("session.welcomed", True)
            return self.quit()
        self.carousel.scroll_to(self.carousel.get_nth_page(max(0, i + by)), True)


def main() -> int:
    return Welcome().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
