"""Welcome: a short first-run tour that also applies the look you pick."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from ..core import account
from ..core.config import ACCENT_PAIRS, ACCENTS
from ..core.gallery import Gallery
from ..core.looks import LOOKS
from ..core.ui import Adw, Gio, GLib, Gtk, AshrefApp, box, button, label

TIPS = [   # icon, title, text, what "Try it" does: an action of the desktop, or an app
    ("system-search-symbolic", "Everything starts with one key", "Press the Super key (the one with the Windows sign) and type: an app, a file, a setting, even a sum such as 12% * 80.", "launcher"),
    ("preferences-system-symbolic", "The quick switches", "Super + A opens sound, Wi-Fi, Bluetooth, brightness, night light and Focus in one place.", "quick"),
    ("edit-paste-symbolic", "Copy more than one thing", "Super + V shows everything you copied, texts and pictures, and pastes any of it again.", "clipboard"),
    ("ashref-window-symbolic", "Windows and workspaces", "Drag a window to an edge and it takes half the screen; Super + Arrow keys do the same. Super + 1 to 4 change the workspace, so that work and study stay apart.", "shortcuts"),
    ("ashref-bag-symbolic", "Get apps in the Store", "Thousands of apps, installed with one press and updated together. What an app may see is shown before you install it.", "app store"),
    ("document-revert-symbolic", "You can always go back", "Before every update the system takes a snapshot. If something goes wrong, Settings > System > Snapshots brings the computer back; your files stay.", "app settings --page snapshots"),
]
SHORTCUTS = [("Super", "Launcher and search"), ("Super + A", "Quick settings"), ("Super + N", "Notifications and calendar"), ("Super + Space", "Assistant"),
             ("Super + Tab", "All windows"), ("Super + Arrow keys", "Snap a window"), ("Super + 1 … 4", "Switch workspace"), ("Super + /", "All shortcuts")]


class Welcome(AshrefApp):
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
        self.tips_at = None
        first = [button(label="Install Ashref OS…", css=("pill",), click=lambda: Gio.DesktopAppInfo.new("org.ashrefos.Installer.desktop").launch([], None))] if live else []
        intro = ("You are running the live system: nothing is written to this computer until you install. " if live else "") + \
                "A few questions set it up the way you like. All of them are optional, and Settings has every one of them again."
        self.carousel.append(self.page("Welcome to Ashref OS", intro, *[box(*first, halign=Gtk.Align.CENTER)] if first else [], art=account.avatar(150)))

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
        # Scrolls on a low display: the highest page decides how high the window is, and its keys have to stay on the screen.
        self.carousel.append(Gtk.ScrolledWindow(child=self.page("Choose a design", "Every design has a night and a day. The desktop changes at once, and you can change it again in Settings.", modes, Gallery(s, 72, about=False, across=5)),
                                                hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.carousel.append(self.page("Make it yours", "Pick another accent colour if you like, or keep the one that comes with the design.", swatches))

        if not live:
            self.offers()
        self.tips_at = self.carousel.get_n_pages()
        ask = box(button(label="Show me the tips", css=("pill", "suggested-action"), click=lambda: self.move(1)), button(label="Skip", css=("pill",), click=self.finish), spacing=10, halign=Gtk.Align.CENTER)
        self.carousel.append(self.page("Would you like a short tutorial?", f"{len(TIPS) + 1} tips, two minutes. You can try each of them right away. The Welcome app shows them again whenever you like.", ask, icon="ashref-star-symbolic"))
        for icon, title, text, run in TIPS:
            self.carousel.append(self.page(title, text, box(button(label="Try it", css=("pill",), click=lambda run=run: self.try_it(run)), halign=Gtk.Align.CENTER), icon=icon))
        keys = Gtk.Grid(row_spacing=8, column_spacing=22, halign=Gtk.Align.CENTER)
        for n, (combo, what) in enumerate(SHORTCUTS):
            keys.attach(label(combo, ("mono", "heading"), xalign=1), 0, n, 1, 1)
            keys.attach(label(what), 1, n, 1, 1)
        self.carousel.append(self.page("Find your way around", "The bar at the top has search, notifications and the system status. The panel at the side takes you to the places you need most, and the dock holds the applications menu and your apps. Right-click the dock to move, resize or hide it; Settings can turn all of it into one taskbar.", keys))

        links = box(spacing=10, halign=Gtk.Align.CENTER)
        for text, app in (("Open Settings", "settings"), ("Browse the Store", "store"), ("Set up backups", "backup")):
            links.append(button(label=text, css=("pill",), click=lambda app=app: GLib.spawn_async(["ashref-app", app], flags=GLib.SpawnFlags.SEARCH_PATH)))
        self.carousel.append(self.page("You're set", "The assistant (Super + Space) carries out commands like “dark mode” or “open files” without any AI. "
                                                     "An offline AI model, or Claude with your own key, can be added in Settings whenever you want.", links, label("Powered by Achref", ("dim", "small"), xalign=0.5), icon="object-select-symbolic"))
        self.back = button(label="Back", click=lambda: self.move(-1))
        self.next = button(label="Next", click=lambda: self.move(1), css=("suggested-action",))
        dots = Adw.CarouselIndicatorDots(carousel=self.carousel, hexpand=True)
        self.skip = button(label="Skip all", click=self.finish, css=("flat",))
        bar = box(self.back, self.skip, dots, self.next, spacing=12, margin_start=18, margin_end=18, margin_bottom=16, margin_top=6)
        self.carousel.connect("page-changed", lambda *_: self.sync())
        w = self.window(box(self.carousel, bar, vertical=True), Adw.HeaderBar(show_title=False, css_classes=["flat"]))
        w.connect("close-request", lambda *_: s.set("session.welcomed", True) and False)
        self.sync()
        return w

    def sync(self):
        i, n = round(self.carousel.get_position()), self.carousel.get_n_pages()
        self.back.set_visible(i > 0)
        self.skip.set_visible(i == 0)
        self.next.set_label("Done" if i == n - 1 else "Next")

    def offers(self):
        """The optional parts, one page each. Nothing is chosen in advance, and Next goes on without them."""
        from ..core import sets
        from ..settings.extras import DriverGroup, OfflineGroup, SetsGroup
        def scrolled(title, text, group):
            page = self.page(title, text, group)
            page.set_valign(Gtk.Align.START)
            self.carousel.append(Gtk.ScrolledWindow(child=page, hexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        card = sets.nvidia_card()
        if card and card["fits"] and card["driver"] != "nvidia":
            self.settings.set("session.driver_offered", True)          # so the desktop doesn't ask a second time
            scrolled("Your NVIDIA graphics card", "It works already. With NVIDIA's own driver, web pages, films and games are much smoother.", DriverGroup(self))
        coming = sets.first_list().get("names", [])                       # chosen in the installer already: no reason to ask again
        if not any(sets.SETS[n].group == "developer" for n in coming):
            scrolled("Do you write programs?", "Pick what you need, or go on without it. The installation continues while you use the computer.", SetsGroup(self, sets.DEVELOPER, "Developer pack", "", "Install all"))
        if not any(sets.SETS[n].group == "designer" for n in coming):
            scrolled("Do you draw, paint or edit?", "Free programs for pictures, 3D, print and film. Pick what you like, or go on without them.", SetsGroup(self, sets.DESIGNER, "Designer pack", "", "Install all"))
        scrolled("An assistant that stays on this computer?", "Optional, and off unless you choose a model here. Nothing is downloaded before you have seen how much it is.", OfflineGroup(self))

    def try_it(self, what: str):
        if what.startswith("app "):
            GLib.spawn_async(["ashref-app", *what.removeprefix("app ").split()], flags=GLib.SpawnFlags.SEARCH_PATH)
        else:
            GLib.spawn_async(["busctl", "--user", "call", "org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell", "Do", "s", what], flags=GLib.SpawnFlags.SEARCH_PATH)

    def finish(self):
        self.settings.set("session.welcomed", True)
        self.quit()

    def move(self, by: int):
        i, n = round(self.carousel.get_position()), self.carousel.get_n_pages()
        if i + by >= n:
            return self.finish()
        self.carousel.scroll_to(self.carousel.get_nth_page(max(0, i + by)), True)


def main() -> int:
    return Welcome().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
