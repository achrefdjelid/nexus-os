"""Store: discover, install, remove and update software.

The catalogue (names, icons, pictures, descriptions) is part of the system; see ashref.core.catalogue. Software comes from
 Debian, Brave, Microsoft (VS Code), Google (Chrome)   as packages, through the PackageKit system service, after polkit has
                                                       authorised it; apt has verified their signatures
 Flathub                                               into the home folder of this user, each in a container; see ashref.core.flathub
This app never runs as root.
"""
from __future__ import annotations

import subprocess
import sys

import gi

gi.require_version("PackageKitGlib", "1.0")
from gi.repository import GdkPixbuf  # noqa: E402
from gi.repository import PackageKitGlib as Pk  # noqa: E402

from ..core import fileops, flathub, forms, launchers, makers, system, updates  # noqa: E402
from ..core.catalogue import GROUPS, Catalogue, fetch, pictures  # noqa: E402
from ..core.frame import Frame  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, clear, label, run_async  # noqa: E402

HERO = [  # package, headline
    ("code", "Write your own software"), ("com.discordapp.Discord", "Your people, one call away"), ("com.valvesoftware.Steam", "Thousands of games"), ("com.spotify.Client", "All the music"),
    ("brave-browser", "Browse without the ads"), ("libreoffice-writer", "Write, calculate, present"), ("blender", "Make worlds in 3D"), ("supertuxkart", "On your marks"),
    ("kdenlive", "Cut your own film"), ("codeblocks", "Your first line of C"), ("stellarium", "The whole sky, tonight"), ("krita", "Paint without limits")]
SHELVES = [  # title, subtitle, packages, the category behind it
    ("Popular in 2026", "What most people install first", ["google-chrome-stable", "com.discordapp.Discord", "com.spotify.Client", "code", "org.telegram.desktop", "com.rtosta.zapzap", "com.valvesoftware.Steam", "vlc"], ""),
    ("Programming", "Editors and tools for people who write software", ["code", "com.jetbrains.PyCharm-Community", "com.jetbrains.IntelliJ-IDEA-Community", "com.google.AndroidStudio", "dev.zed.Zed", "com.getpostman.Postman",
                                                                        "io.dbeaver.DBeaverCommunity", "org.godotengine.Godot"], "code"),
    ("Good to have", "Tools for every day", ["org.onlyoffice.desktopeditors", "obs-studio", "gimp", "us.zoom.Zoom", "md.obsidian.Obsidian", "org.localsend.localsend_app", "com.bitwarden.desktop", "qbittorrent",
                                             "libreoffice-writer", "thunderbird", "flameshot", "audacity"], "tools"),
    ("For students", "Courses, notes and practice", ["codeblocks", "thonny", "net.ankiweb.Anki", "cc.arduino.IDE2", "libreoffice-impress", "xournalpp", "geogebra", "sqlitebrowser", "octave", "geany", "texstudio", "kalzium", "ktouch"], "learn"),
    ("Time to play", "Launchers for the big ones, and free games", ["org.prismlauncher.PrismLauncher", "com.heroicgameslauncher.hgl", "supertuxkart", "0ad", "luanti", "supertux", "warzone2100", "wesnoth", "gnome-chess", "extremetuxracer", "openttd", "hedgewars", "aisleriot", "frozen-bubble"], "games"),
    ("Make something", "Pictures, film, sound, 3D", ["krita", "inkscape", "blender", "kdenlive", "darktable", "shotcut", "freecad", "lmms", "ardour", "scribus", "digikam", "handbrake"], "create")]
PROTECTED = ("ashref-", "linux-image", "systemd", "wayfire", "greetd", "libc6", "apt", "dpkg", "grub", "network-manager", "python3")


ORIGINS = {"brave": "Brave's own signed repository", "vscode": "Microsoft's own signed archive, added when you install it", "chrome": "Google's own signed archive, added when you install it",
           "flathub": "Flathub, into your home folder and its own container"}


def origin(app: dict) -> str:
    return ORIGINS.get(app["part"], "Debian 13, " + app["part"])


def trust(app: dict) -> str:
    """Who made what is installed, in a few words."""
    if app["part"] == "flathub":
        return "Published by its maker" if app.get("checked") else "Packaged by volunteers"
    return {"brave": "Published by its maker", "vscode": "Published by its maker", "chrome": "Published by its maker"}.get(app["part"], "Built and checked by Debian")


def texture(data: bytes | None) -> Gdk.Texture | None:
    if not data:
        return None
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
    except GLib.Error:
        return None


def tint(data: bytes | None) -> tuple[int, int, int]:
    """The liveliest colour of an icon, for the background it stands on."""
    try:
        loader = GdkPixbuf.PixbufLoader()
        loader.write(data)
        loader.close()
        pix = loader.get_pixbuf().scale_simple(12, 12, GdkPixbuf.InterpType.BILINEAR)
    except (GLib.Error, TypeError, AttributeError):
        return 124, 58, 237
    raw, n, stride = pix.get_pixels(), pix.get_n_channels(), pix.get_rowstride()
    best, score = (124, 58, 237), 30
    for y in range(12):
        for x in range(12):
            p = raw[y * stride + x * n:y * stride + x * n + n]
            if (p[3] if n == 4 else 255) > 160 and (s := max(p[:3]) - min(p[:3])) > score:
                best, score = tuple(p[:3]), s
    return best


class Store(AshrefApp):
    name = "Store"
    size = (1240, 780)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option("search", ord("s"), GLib.OptionFlags.NONE, GLib.OptionArg.STRING, "Search for this software", "TEXT")
        self.add_main_option("show", ord("a"), GLib.OptionFlags.NONE, GLib.OptionArg.STRING, "Open the page of this package", "PACKAGE")

    def do_command_line(self, cl):
        """`--search=TEXT` opens the results for TEXT, also in a Store that is already running. Nothing is installed."""
        def option(name):
            v = cl.get_options_dict().lookup_value(name, GLib.VariantType("s"))
            return v.get_string().strip()[:80] if v else ""
        self.activate()
        if text := option("search"):
            self.search.set_text(text)
            self.find()
        elif (pkg := option("show")) in self.catalogue.by_pkg:
            self.open_app(self.catalogue.by_pkg[pkg])
        return 0

    # -- the window --------------------------------------------------------------------------------------------
    def build(self):
        self.task = Pk.Task()
        self.catalogue = Catalogue()
        self.textures: dict[str, Gdk.Texture | None] = {}
        self.installed_names: set[str] = set()
        self.buttons: dict[str, list[Gtk.Button]] = {}
        self.busy_with, self.busy_pkg, self.part = None, None, 0
        self.queue: list[tuple] = []                      # what waits for the present task: title, package, work, done
        self.trail: list[str] = []
        self.pending: list = []
        self.hub_pending: list[str] = []
        self.coming: set[str] = set()                     # installed, but their icons are not on the desktop yet

        self.search = Gtk.SearchEntry(placeholder_text="Search the Store", search_delay=220)
        self.search.connect("search-changed", lambda *_: self.find())
        self.search.connect("activate", lambda *_: self.find())
        self.search.connect("stop-search", lambda *_: self.search.set_text(""))
        entries = [("home", "Discover", "starred-symbolic", ""), ("installed", "Installed", "object-select-symbolic", ""), ("updates", "Updates", "software-update-available-symbolic", "")]

        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=140, vexpand=True)
        self.back = button("go-previous-symbolic", tip="Back", click=self.go_back, css=("flat",))
        self.back.set_visible(False)
        self.title_label = Adw.WindowTitle(title="Store")
        head = Adw.HeaderBar(title_widget=self.title_label)
        head.pack_start(self.back)
        self.progress = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER)
        self.progress_text = label("", "small")
        self.waiting = label("", ("small", "dim"))
        self.banner = Gtk.Revealer(child=box(self.progress_text, self.progress, self.waiting, spacing=12, css=("statusbar",)))
        self.frame = Frame(self, "Store", box(self.pages, self.banner, vertical=True), head, self.go, self.search, wide=200)
        self.frame.set_items([e[:3] for e in entries] + list(GROUPS), sections={g: "Categories" for g, _t, _i in GROUPS})
        self.settings.on_change(lambda key, _v: key == "appearance.template" and GLib.idle_add(lambda: self.redress() or False))
        w = self.main = self.window(self.frame)
        w.connect("close-request", lambda *_: self.closing())
        self.action("quit", w.close, "<Control>q")
        self.action("find", lambda: self.search.grab_focus(), "<Control>f")
        self.action("back", self.go_back, "<Alt>Left")
        self.make_home()
        self.go("home")
        self.refresh_installed()
        GLib.timeout_add(1500, lambda: self.load_updates(quiet=True) and False)
        return w

    def closing(self) -> bool:
        """While something is at work or waits, closing only hides the window: the work goes on, and opening the Store shows it again."""
        if not self.busy_with and not self.coming:
            return False
        self.main.set_visible(False)
        return True

    def leave(self):
        """The last of the work is done: a Store whose window was closed meanwhile ends now."""
        if not self.busy_with and not self.coming and not self.main.get_visible():
            self.main.destroy()

    def page(self, name: str, *children, width: int = 1180, spacing: int = 22) -> Gtk.Widget:
        """Put a scrolling page into the stack under a name, replacing what was there."""
        body = box(*children, vertical=True, spacing=spacing, margin_top=16, margin_bottom=28, margin_start=22, margin_end=22)
        view = Gtk.ScrolledWindow(child=Adw.Clamp(child=body, maximum_size=width, tightening_threshold=width - 100), hscrollbar_policy=Gtk.PolicyType.NEVER)
        old = self.pages.get_child_by_name(name)
        showing = old is not None and self.pages.get_visible_child() is old
        if old:
            self.pages.remove(old)
        self.pages.add_named(view, name)
        if showing:
            self.pages.set_visible_child(view)
        return view

    def go(self, name: str, remember: bool = True):
        now = self.pages.get_visible_child_name()
        titles = {"home": "Discover", "installed": "Installed", "updates": "Updates"} | {g: t for g, t, _i in GROUPS}
        if name in dict((g, 1) for g, _t, _i in GROUPS):
            self.make_group(name)
        elif name == "installed":
            self.load_installed()
        elif name == "updates":
            self.make_updates()
            self.load_updates()
        if remember and now and now != name:
            self.trail.append(now)
        self.pages.set_visible_child_name(name)
        if name in titles:
            self.title_label.set_title(titles[name])
            self.frame.choose(name)
        self.back.set_visible(bool(self.trail) and name != "home")
        self.frame.show_page()

    def go_back(self):
        while self.trail:
            name = self.trail.pop()
            if self.pages.get_child_by_name(name):
                self.go(name, remember=False)
                if name.startswith("app:"):
                    self.title_label.set_title(self.catalogue.by_pkg[name[4:]]["name"])
                return
        self.go("home", remember=False)

    # -- pieces ------------------------------------------------------------------------------------------------
    def icon(self, app: dict, size: int) -> Gtk.Image:
        key = app["icon"]
        if key not in self.textures:
            self.textures[key] = texture(self.catalogue.icon(app))
        t = self.textures[key]
        return Gtk.Image(paintable=t, pixel_size=size) if t else Gtk.Image(icon_name="package-x-generic", pixel_size=size)

    def install_button(self, pkg: str, big: bool = False) -> Gtk.Button:
        b = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=["pill"] if big else [])
        b.big = big
        b.connect("clicked", lambda *_: self.press(pkg))
        self.buttons.setdefault(pkg, []).append(b)
        self.dress(pkg, b)
        return b

    def dress(self, pkg: str, b: Gtk.Button):
        """Give a button the words and colour that fit the package's present state."""
        have, busy, waits = pkg in self.installed_names, self.busy_pkg == pkg, any(j[1] == pkg for j in self.queue)
        b.set_label((f"{self.part} %" if self.part else "Working…") if busy else "Waiting…" if waits else "Open" if have else "Install")
        b.set_tooltip_text("Click to take it out of the queue" if waits else None)
        b.set_sensitive(not busy)
        classes = ["pill"] if b.big else []
        b.set_css_classes(classes + ([] if have or waits else ["suggested-action"]) + (["busy"] if busy else []))

    def dress_all(self):
        for pkg, group in list(self.buttons.items()):
            group[:] = [b for b in group if b.get_root() is not None or b.get_parent() is not None]
            for b in group:
                self.dress(pkg, b)

    def advanced(self, part: float):
        """How far the present task is, on every button that belongs to it."""
        now = max(0, min(99, int(part * 100)))
        if now != self.part and self.busy_pkg:
            self.part = now
            for b in self.buttons.get(self.busy_pkg, ()):
                self.dress(self.busy_pkg, b)

    def press(self, pkg: str):
        if any(j[1] == pkg for j in self.queue):
            self.queue = [j for j in self.queue if j[1] != pkg]
            return self.tell_queue()
        if pkg in self.installed_names:
            return self.launch(pkg)
        self.install(pkg)

    def launch(self, pkg: str):
        app = self.catalogue.by_pkg.get(pkg, {})
        hub = app.get("part") == "flathub"
        info = next(iter(launchers.of_package(pkg, app.get("id", ""), hub)), None)      # with the limits of Settings > Privacy, if there are any
        if info and info.get_filename():
            return subprocess.Popen(["gio", "launch", info.get_filename()], start_new_session=True)
        if hub:
            return subprocess.Popen(["flatpak", "run", "--user", pkg], start_new_session=True)
        self.toast("Open it from the applications menu")

    def paint(self, widget: Gtk.Widget, app: dict):
        r, g, b = tint(self.catalogue.icon(app))
        css = Gtk.CssProvider()
        css.load_from_string(f"* {{ background-image: linear-gradient(135deg, rgba({r},{g},{b},0.55), rgba({r // 3},{g // 3},{b // 3},0.55)); }}")
        widget.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 5)

    def tile(self, app: dict) -> Gtk.Widget:
        """One application, in the shape of the template (ashref.core.forms, "shelf"). All of them have the same size."""
        form, C = forms.of(self.settings, "shelf"), Gtk.Align.CENTER
        name = label(app["name"], "heading", ellipsize=Pango.EllipsizeMode.END, max_width_chars=16)
        about = label(app["summary"], ("dim", "small"), ellipsize=Pango.EllipsizeMode.END, lines=2, wrap=True, max_width_chars=20, yalign=0, valign=Gtk.Align.START)
        b = self.install_button(app["pkg"])
        if form in ("row", "disc", "pill", "slab"):       # a line with a small key at its end
            about.set_lines(1)
            about.set_wrap(False)
            picture = self.icon(app, 44) if form == "row" else box(self.icon(app, 38), css=(f"shelf-{form}",), valign=C)
            face = box(picture, box(name, about, vertical=True, spacing=2, hexpand=True, valign=C), b, spacing=14, margin_top=12, margin_bottom=12, margin_start=14, margin_end=14)
            card = self.pressable(face, app, 300)
            card.add_css_class(f"card-{form}")
            return card
        if form == "device":                      # like a device of the house: picture, name, what it does, and the key below
            b.set_halign(Gtk.Align.START)
            words = box(name, about, vertical=True, spacing=2)
            words.set_size_request(-1, 60)
            return self.pressable(box(box(self.icon(app, 46), halign=Gtk.Align.START), words, b, vertical=True, spacing=10, margin_top=16, margin_bottom=14, margin_start=18, margin_end=16), app, 204)
        if form in ("orb", "lens"):               # the picture in a bubble, all else under it
            for w in (name, about):
                w.set_xalign(0.5)
                w.set_justify(Gtk.Justification.CENTER)
            about.set_size_request(-1, 38)
            b.set_halign(C)
            ball = box(self.icon(app, 60), css=("shelf-ball" if form == "orb" else "shelf-lens",), halign=C)
            return self.pressable(box(ball, name, about, b, vertical=True, spacing=8, margin_top=16, margin_bottom=16, margin_start=12, margin_end=12), app, 190)
        words = box(name, about, vertical=True, spacing=3, hexpand=True)
        words.set_size_request(-1, 58)
        if form == "card":                        # a square: picture and key above, words below
            b.set_valign(Gtk.Align.START)
            return self.pressable(box(box(self.icon(app, 52), box(hexpand=True), b), words, vertical=True, spacing=14, margin_top=16, margin_bottom=10, margin_start=16, margin_end=16), app, 212)
        icon = self.icon(app, 48)
        icon.set_valign(Gtk.Align.START)
        b.set_hexpand(True)
        return self.pressable(box(box(icon, words, spacing=12), b, vertical=True, spacing=10, margin_top=14, margin_bottom=12, margin_start=14, margin_end=14), app, 212)

    def pressable(self, child: Gtk.Widget, app: dict, width: int) -> Gtk.Widget:
        w = box(child, css=("card", "store-card"), width_request=width, focusable=True, overflow=Gtk.Overflow.HIDDEN)
        child.set_hexpand(True)
        w.update_property([Gtk.AccessibleProperty.LABEL], [app["name"]])
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self.open_app(app))
        w.add_controller(click)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, k, *_: k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space) and (self.open_app(app), True)[1])
        w.add_controller(keys)
        return w

    def redress(self):
        """Another template: build the pages again, with its kind of cards."""
        now = self.pages.get_visible_child_name()
        GLib.source_remove(self.turn_timer) if getattr(self, "turn_timer", 0) else None
        self.turn_timer = 0
        for ident in ["home", *(g for g, _t, _i in GROUPS)]:
            if ident != "home" and (old := self.pages.get_child_by_name(ident)):
                self.pages.remove(old)
        self.make_home()
        self.trail.clear()
        self.go(now if now in ("installed", "updates") or now in {g for g, _t, _i in GROUPS} else "home", remember=False)

    def flow(self, tiles: list[Gtk.Widget], most: int = 4) -> Gtk.FlowBox:
        most = 2 if forms.of(self.settings, "shelf") == "row" else most
        f = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=2, max_children_per_line=most, homogeneous=True, column_spacing=12, row_spacing=12, valign=Gtk.Align.START)
        for t in tiles:
            f.append(t)
            t.get_parent().set_focusable(False)
        return f

    # -- discover ----------------------------------------------------------------------------------------------
    def make_home(self):
        by = self.catalogue.by_pkg
        if not by:
            self.page("home", Adw.StatusPage(icon_name="dialog-warning-symbolic", title="The catalogue is missing", description="Repair the system under Settings › Updates and recovery."))
            return
        self.carousel = Adw.Carousel(spacing=14, allow_long_swipes=True)
        for pkg, line in HERO:
            if pkg in by:
                self.carousel.append(self.hero(by[pkg], line))
        dots = Adw.CarouselIndicatorDots(carousel=self.carousel)
        self.turn_timer = GLib.timeout_add_seconds(8, self.turn)
        parts = [box(self.carousel, dots, vertical=True, spacing=6)]
        for title, sub, pkgs, ident in SHELVES:
            words = box(label(title, "title-3"), label(sub, "dim"), vertical=True, hexpand=True)
            head = box(words, spacing=6)
            if ident:
                head.append(button(label="See all", css=("flat",), click=lambda ident=ident: self.go(ident)))
                head.get_last_child().set_valign(Gtk.Align.CENTER)
            parts.append(box(head, self.flow([self.tile(by[p]) for p in pkgs if p in by][:8]), vertical=True, spacing=10))
        self.page("home", *parts)

    def turn(self) -> bool:
        """Move on to the next banner, unless somebody is looking at it closely."""
        n = self.carousel.get_n_pages()
        if n and self.carousel.get_mapped() and not self.carousel.get_state_flags() & Gtk.StateFlags.PRELIGHT:
            self.carousel.scroll_to(self.carousel.get_nth_page((round(self.carousel.get_position()) + 1) % n), True)
        return True

    def hero(self, app: dict, line: str) -> Gtk.Widget:
        words = box(box(self.icon(app, 44), label(app["name"], "heading"), spacing=10), label(line, "hero-line", wrap=True), label(app["summary"], "hero-sub", wrap=True, max_width_chars=34),
                    vertical=True, spacing=8, valign=Gtk.Align.CENTER, hexpand=True)
        b = self.install_button(app["pkg"], big=True)
        b.set_halign(Gtk.Align.START)
        b.set_margin_top(8)
        words.append(b)
        t = texture(self.catalogue.shot(app))
        side = Gtk.Picture(paintable=t, content_fit=Gtk.ContentFit.COVER, width_request=380, can_shrink=True, css_classes=["shot"], overflow=Gtk.Overflow.HIDDEN) if t else box(self.icon(app, 128), halign=Gtk.Align.CENTER, width_request=380)
        if not t:
            side.get_first_child().set_hexpand(True)
        w = box(words, side, spacing=20, css=("card", "store-hero"), height_request=200, hexpand=True)
        self.paint(w, app)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self.open_app(app))
        w.add_controller(click)
        return w

    # -- a category, and what a search found -------------------------------------------------------------------
    def make_group(self, ident: str):
        if self.pages.get_child_by_name(ident):
            return
        apps = self.catalogue.group(ident)
        title = next(t for g, t, _i in GROUPS if g == ident)
        self.page(ident, box(label(title, "title-1"), label(f"{len(apps)} applications", "dim"), vertical=True, spacing=2), self.more(apps))

    def more(self, apps: list[dict], step: int = 40) -> Gtk.Widget:
        """Tiles, forty at a time: hundreds at once would make the page slow to open."""
        flow = self.flow([])
        b = button(label="Show more", css=("pill",))
        b.set_halign(Gtk.Align.CENTER)
        left = list(apps)

        def add(*_):
            for a in left[:step]:
                t = self.tile(a)
                flow.append(t)
                t.get_parent().set_focusable(False)
            del left[:step]
            b.set_visible(bool(left))
        b.connect("clicked", add)
        add()
        return box(flow, b, vertical=True, spacing=16)

    def find(self):
        text = self.search.get_text().strip()
        if len(text) < 2:
            if self.pages.get_visible_child_name() == "results":
                self.go_back()
            return
        found = self.catalogue.search(text)
        children = [box(label(f"“{text}”", "title-1", ellipsize=Pango.EllipsizeMode.END), label(f"{len(found)} application{'' if len(found) == 1 else 's'}" if found else "No application matches these words", "dim"), vertical=True, spacing=2)]
        if found:
            children.append(self.more(found, 32))
        self.extra = Adw.PreferencesGroup(title="Other packages", description="Command-line tools, languages and libraries")
        ask = button(label="Search all packages", css=("pill",), click=lambda: self.find_packages(text))
        ask.set_halign(Gtk.Align.CENTER)
        self.page("results", *children, self.extra, ask)
        if self.pages.get_visible_child_name() != "results":
            self.go("results")
        self.title_label.set_title("Search")
        self.frame.choose(None)

    def find_packages(self, text: str):
        rows = [Adw.ActionRow(title="Searching…")]
        self.extra.add(rows[0])
        group = self.extra

        def work():
            pkgs = self.task.search_details(self.flt("newest;arch"), text.split(), None, lambda *_: None, None).get_package_array()
            best = {}
            for p in pkgs:
                if p.get_name() not in best or p.get_info() == Pk.InfoEnum.INSTALLED:
                    best[p.get_name()] = p
            q = text.casefold()

            def rank(p):
                n = p.get_name().casefold()
                return (n != q, not n.startswith(q), q not in n, n.startswith("lib") or n.endswith(("-dev", "-doc", "-dbg", "-data", "-common")), n)
            return [p for p in sorted(best.values(), key=rank) if p.get_name() not in self.catalogue.by_pkg][:50]

        def done(pkgs):
            group.remove(rows[0])
            for p in pkgs:
                row = Adw.ActionRow(title=GLib.markup_escape_text(p.get_name()), subtitle=GLib.markup_escape_text(p.get_summary() or ""), subtitle_lines=2)
                row.add_prefix(Gtk.Image(icon_name="package-x-generic", pixel_size=32))
                if p.get_info() == Pk.InfoEnum.INSTALLED:
                    row.add_suffix(label("Installed", "dim"))
                else:
                    b = button(label="Install", click=lambda p=p: self.install(p.get_name()))
                    b.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(b)
                group.add(row)
            if not pkgs:
                group.add(Adw.ActionRow(title="Nothing else was found"))
        self.query(work, done)

    # -- one application ---------------------------------------------------------------------------------------
    def open_app(self, app: dict):
        name = "app:" + app["pkg"]
        words = box(label(app["name"], "title-1", wrap=True), label(app["summary"], wrap=True), label(app["by"] or next(t for g, t, _i in GROUPS if g == app["group"]), ("dim", "small")),
                    vertical=True, spacing=3, valign=Gtk.Align.CENTER, hexpand=True)
        self.remove_button = button(label="Remove", click=lambda: self.remove(app["pkg"], app["name"]), css=("pill",))
        self.remove_button.pkg = app["pkg"]
        self.remove_button.set_valign(Gtk.Align.CENTER)
        self.remove_button.set_visible(app["pkg"] in self.installed_names and not app["pkg"].startswith(PROTECTED))
        head = box(self.icon(app, 96), words, self.remove_button, self.install_button(app["pkg"], big=True), spacing=18, css=("card", "app-head"))
        self.paint(head, app)
        shots = box(spacing=12)
        t = texture(self.catalogue.shot(app))
        if t:
            shots.append(self.big_shot(t))
        strip = Gtk.ScrolledWindow(child=shots, vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, visible=bool(t or app["shots"]))
        if not t and app["shots"]:
            shots.append(box(Adw.Spinner(width_request=32, height_request=32, hexpand=True), height_request=300, width_request=460, css=("shot", "waiting")))
        facts = Adw.PreferencesGroup(title="Details")
        known = {"Package": app["pkg"], "Licence": app["licence"], "Website": app["url"], "Comes from": origin(app), "Made by": trust(app)}
        for title, value in known.items():
            if value:
                facts.add(Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(value), css_classes=["property"], subtitle_selectable=True))
        text = label(app["text"] or app["summary"], wrap=True, selectable=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        like = [a for a in self.catalogue.group(app["group"]) if a is not app][:4]
        self.page(name, head, strip, box(label("About", "title-3"), text, vertical=True, spacing=8), facts, *([box(label("More like this", "title-3"), self.flow([self.tile(a) for a in like]), vertical=True, spacing=10)] if like else []), width=900)
        for old in [c for c in self.trail if c.startswith("app:") and c == name]:
            self.trail.remove(old)
        self.go(name)
        self.title_label.set_title(app["name"])
        if app["shots"]:
            self.load_shots(app, shots, strip, have=t is not None)
        self.load_facts(app, facts)

    @staticmethod
    def big_shot(t: Gdk.Texture) -> Gtk.Widget:
        w = Gtk.Picture(paintable=t, content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True, css_classes=["shot"], overflow=Gtk.Overflow.HIDDEN)
        w.set_size_request(max(160, round(300 * t.get_width() / max(1, t.get_height()))), 300)
        return w

    def load_shots(self, app, shots, strip, have: bool):
        def work():
            return [fetch(pair[0]) for pair in pictures(app)]

        def done(datas):
            found = [t for t in map(texture, datas) if t]
            if found or not have:
                clear(shots)
            for t in found:
                shots.append(self.big_shot(t))
            strip.set_visible(bool(found) or have)

        def failed(e):
            self.log.info("pictures of %s: %s", app["pkg"], e)
            if not have:
                strip.set_visible(False)
        run_async(work, done, failed)

    def load_facts(self, app, facts):
        if app["part"] == "flathub":
            def got(sizes):
                facts.add(Adw.ActionRow(title="Size", subtitle=f"{fileops.human_size(sizes[0])} to download. The first applications from Flathub also bring the parts they share: up to about 1 GB to download, 2 GB on the drive.", subtitle_lines=0, css_classes=["property"]))
            return run_async(lambda: flathub.size(app["pkg"]), got, lambda e: self.log.info("size of %s: %s", app["pkg"], e))

        def work():
            found = self.resolve(app["pkg"])
            if not found:
                return None, None
            return found, (self.task.get_details([found.get_id()], None, lambda *_: None, None).get_details_array() or [None])[0]

        def done(result):
            pkg, detail = result
            if pkg is None and app["part"] in makers.MAKERS:
                return
            if pkg is None:
                return facts.add(Adw.ActionRow(title="Not in the package lists of this computer", subtitle="Choose Updates › Check for updates while connected to the internet."))
            facts.add(Adw.ActionRow(title="Version", subtitle=pkg.get_version(), css_classes=["property"]))
            if detail and detail.get_size():
                facts.add(Adw.ActionRow(title="Size", subtitle=fileops.human_size(detail.get_size()), css_classes=["property"]))
        run_async(work, done, lambda e: self.log.info("details of %s: %s", app["pkg"], e))

    # -- what is on this computer ------------------------------------------------------------------------------
    def refresh_installed(self):
        def work():
            out = subprocess.run(["dpkg-query", "-W", "-f", "${Package}\t${db:Status-Status}\n"], capture_output=True, text=True).stdout
            return {line.split("\t")[0] for line in out.splitlines() if line.endswith(("\tinstalled", "\ttriggers-awaited", "\ttriggers-pending"))} | set(flathub.installed())

        def done(names):
            self.installed_names = names
            self.dress_all()
            b = getattr(self, "remove_button", None)
            if b is not None:
                b.set_visible(b.pkg in names and not b.pkg.startswith(PROTECTED))
        run_async(work, done)

    def load_installed(self):
        """Applications with a launcher, by the package that owns them."""
        if not self.pages.get_child_by_name("installed"):
            self.page("installed", Adw.StatusPage(title="Looking…"))

        def work():
            files = {}
            for app in Gio.AppInfo.get_all():
                path = app.get_filename() if hasattr(app, "get_filename") else None
                if path and app.should_show() and path.startswith("/usr/share/applications/"):
                    files[path] = app
            out = subprocess.run(["dpkg-query", "-S", *files], capture_output=True, text=True).stdout if files else ""
            owners = {}
            for line in out.splitlines():
                pkg, _, path = line.partition(": ")
                if path in files:
                    owners.setdefault(pkg.split(":")[0], []).append(files[path])
            sizes = subprocess.run(["dpkg-query", "-W", "-f", "${Package}\t${Version}\t${Installed-Size}\n", *owners], capture_output=True, text=True).stdout if owners else ""
            hub = flathub.installed()
            for a in Gio.AppInfo.get_all():
                if (name := (a.get_id() or "").removesuffix(".desktop")) in hub or (name := a.get_id()) in hub:
                    owners.setdefault(name, []).append(a)
            return owners, {p: (v, int(s or 0) * 1024) for p, v, s in (line.split("\t") for line in sizes.splitlines())}, hub

        def done(result):
            owners, facts, hub = result
            mine, system_apps = Adw.PreferencesGroup(title="Your applications"), Adw.PreferencesGroup(title="Part of Ashref OS")
            counts = {True: 0, False: 0}
            for name in sorted(owners, key=lambda n: owners[n][0].get_display_name().casefold()):
                own = name.startswith(PROTECTED)
                for app in sorted(owners[name], key=lambda a: a.get_display_name().casefold()) if own else owners[name][:1]:
                    version, size = facts.get(name, ("", 0))
                    row = Adw.ActionRow(title=GLib.markup_escape_text(app.get_display_name()), subtitle=GLib.markup_escape_text((app.get_description() or name) if own else f"{hub[name]} · from Flathub".lstrip(" ·") if name in hub else f"{version} · {fileops.human_size(size)}"),
                                        subtitle_lines=1, activatable=name in self.catalogue.by_pkg)
                    row.add_prefix(Gtk.Image(gicon=app.get_icon(), pixel_size=40) if app.get_icon() else Gtk.Image(icon_name="package-x-generic", pixel_size=40))
                    if name in self.catalogue.by_pkg:
                        row.connect("activated", lambda _r, name=name: self.open_app(self.catalogue.by_pkg[name]))
                    if not own:
                        b = button(label="Remove", click=lambda name=name, app=app: self.remove(name, app.get_display_name()))
                        b.set_valign(Gtk.Align.CENTER)
                        row.add_suffix(b)
                    (system_apps if own else mine).add(row)
                    counts[own] += 1
            if not counts[False]:
                mine.add(Adw.ActionRow(title="Nothing yet", subtitle="What you install appears here"))
            self.page("installed", mine, system_apps, width=860)
        self.query(work, done)

    # -- updates -----------------------------------------------------------------------------------------------
    def make_updates(self):
        if self.pages.get_child_by_name("updates"):
            return
        self.b_check = button(label="Check for updates", click=lambda: self.load_updates(refresh=True), css=("pill",))
        self.b_update = button(label="Update all", click=self.update_all, css=("suggested-action", "pill"))
        self.b_update.set_sensitive(False)
        self.up_state = label("Checking…", "title-2")
        self.up_text = label("", "dim", wrap=True)
        self.up_group = Adw.PreferencesGroup()
        self.up_rows: list = []
        self.page("updates", box(box(self.up_state, self.up_text, vertical=True, hexpand=True, valign=Gtk.Align.CENTER), self.b_check, self.b_update, spacing=10, css=("card", "app-head")), self.up_group, width=860)

    def load_updates(self, refresh=False, quiet=False):
        def work():
            if refresh:
                updates.refresh(self.task, self.progress_cb)
            try:
                self.hub_pending = flathub.pending()
            except GLib.Error as e:
                self.log.info("updates from Flathub: %s", e)
            return Pk.Task().get_updates(self.flt("none"), None, lambda *_: None, None).get_package_array()    # not the one that installs: it may be at work

        def done(pkgs):
            self.pending = pkgs
            n = len(pkgs) + len(self.hub_pending)
            self.frame.badge("updates", str(n) if n else "")
            if self.pages.get_child_by_name("updates"):
                self.show_updates()
        if refresh:
            self.change("Checking for updates", None, work, done)
        elif quiet:
            run_async(work, done, lambda e: self.log.info("updates: %s", e))
        else:
            self.query(work, done)

    def show_updates(self):
        for r in self.up_rows:
            self.up_group.remove(r)
        self.up_rows = []
        n = len(self.pending) + len(self.hub_pending)
        safe = sum(p.get_info() == Pk.InfoEnum.SECURITY for p in self.pending)
        self.up_state.set_label(f"{n} update{'' if n == 1 else 's'} available" if n else "Everything is up to date")
        self.up_text.set_label((f"{safe} of them for security" if safe else "") if n else "Security updates are also installed by themselves, in the background.")
        self.b_update.set_sensitive(bool(n))
        for p in self.pending:
            app = self.catalogue.by_pkg.get(p.get_name())
            row = Adw.ActionRow(title=GLib.markup_escape_text(app["name"] if app else p.get_name()), subtitle=GLib.markup_escape_text(p.get_summary() or ""), subtitle_lines=1)
            row.add_prefix(self.icon(app, 36) if app else Gtk.Image(icon_name="security-high-symbolic" if p.get_info() == Pk.InfoEnum.SECURITY else "package-x-generic", pixel_size=28))
            row.add_suffix(label(p.get_version(), ("dim", "small"), ellipsize=Pango.EllipsizeMode.END, max_width_chars=24))
            self.up_group.add(row)
            self.up_rows.append(row)
        for name in self.hub_pending:
            app = self.catalogue.by_pkg.get(name)
            row = Adw.ActionRow(title=GLib.markup_escape_text(app["name"] if app else name), subtitle="From Flathub")
            row.add_prefix(self.icon(app, 36) if app else Gtk.Image(icon_name="package-x-generic", pixel_size=28))
            self.up_group.add(row)
            self.up_rows.append(row)

    def update_all(self):
        ids, hub = [p.get_id() for p in self.pending], bool(self.hub_pending)

        def work():
            if ids:
                self.task.update_packages_sync(ids, None, self.progress_cb, None)
            if hub:
                flathub.update(self.hub_progress)
        if ids or hub:
            self.change("Installing updates", None, work,
                        lambda _r: (self.toast("Updates installed. Restart to finish updates of the system core."), self.load_updates()))

    # -- PackageKit --------------------------------------------------------------------------------------------
    @staticmethod
    def flt(text: str):
        return Pk.filter_bitfield_from_string(text)

    def resolve(self, name: str):
        found = self.task.resolve(self.flt("newest;arch"), [name], None, lambda *_: None, None).get_package_array()
        return next((p for p in found if p.get_info() == Pk.InfoEnum.INSTALLED), found[0] if found else None)

    def progress_cb(self, progress, _kind, _data=None):
        pct = progress.get_percentage()
        status = Pk.status_enum_to_string(progress.get_status()).replace("-", " ").lower()
        GLib.idle_add(lambda: self.show_progress(pct / 100 if 0 <= pct <= 100 else None, status) or False)

    def hub_progress(self, part: float, text: str):
        """Called from the thread that installs."""
        GLib.idle_add(lambda: self.show_progress(part, text) or False)

    def show_progress(self, part: float | None, text: str):
        if part is None:
            self.progress.pulse()
        else:
            self.progress.set_fraction(part)
            self.advanced(part)
        self.progress_text.set_label(f"{self.busy_with}: {text}" if self.busy_with else text)

    def query(self, work, done, what="Couldn't reach the package service"):
        run_async(work, done, lambda e: self.error(what, e))

    def change(self, title: str, pkg: str | None, work, done):
        """Run one install, removal or update at a time and show its progress. What is asked for meanwhile waits for its turn."""
        if self.busy_with:
            if (title, pkg) != (self.busy_with, self.busy_pkg) and not any(j[:2] == (title, pkg) for j in self.queue):
                self.queue.append((title, pkg, work, done))
            return self.tell_queue()
        self.busy_with, self.busy_pkg, self.part = title, pkg, 0
        self.progress.set_fraction(0)
        self.progress_text.set_label(title)
        self.banner.set_reveal_child(True)
        self.tell_queue()

        def finish(result):
            self.busy_with = self.busy_pkg = None
            following = self.queue.pop(0) if self.queue else None
            self.banner.set_reveal_child(following is not None)
            try:
                if isinstance(result, Exception):
                    msg = result.message if isinstance(result, GLib.Error) else str(result)
                    if "not authorized" in msg.lower() or "cancel" in msg.lower():
                        self.toast(f"{title}: stopped, nothing was changed")
                    else:
                        if not self.main.get_visible():  # it was closed meanwhile, and this has to be seen
                            self.main.present()
                        self.error(f"{title} didn't finish", msg)
                else:
                    if pkg is not None:                  # at once, not after the next look at the package list
                        (self.installed_names.discard if title.startswith("Removing") else self.installed_names.add)(pkg)
                    done(result)
            finally:
                self.dress_all()
                if following:
                    self.change(*following)
                else:
                    self.leave()
        run_async(work, finish, finish)

    def tell_queue(self):
        self.waiting.set_label(f"{len(self.queue)} waiting" if self.queue else "")
        self.dress_all()

    def install(self, pkg: str):
        app = self.catalogue.by_pkg.get(pkg, {})
        name, part = app.get("name", pkg), app.get("part")

        def work():
            if part == "flathub":
                return flathub.install(pkg, self.hub_progress)
            if part in makers.MAKERS:
                system.ashrefd("SetMaker", "sb", part, True)
            found = self.resolve(pkg)
            if found is None:           # the lists are missing or old: fetch them once, then look again
                updates.refresh(self.task, self.progress_cb)
                found = self.resolve(pkg)
            if found is None:
                raise RuntimeError(f"{name} isn't in the package lists of this computer. Check the internet connection and try again.")
            return self.task.install_packages_sync([found.get_id()], None, self.progress_cb, None)

        def done(_r):
            self.toast(f"{name} is installed", "Open", lambda: self.launch(pkg))
            self.after_change()
            self.coming.add(pkg)
            GLib.timeout_add(700, lambda: self.to_desktop(pkg) or False)       # the list of applications hears of it a moment later
        self.change(f"Installing {name}", pkg, work, done)

    def to_desktop(self, pkg: str, again: int = 6):
        """The application's icon comes to the desktop by itself (Settings, Desktop)."""
        try:
            if self.settings.get("desktop.new_apps"):
                app = self.catalogue.by_pkg.get(pkg, {})
                found = launchers.of_package(pkg, app.get("id", ""), app.get("part") == "flathub")
                if not found and again:
                    GLib.timeout_add(900, lambda: self.to_desktop(pkg, again - 1) or False)
                    return
                if found:
                    launchers.put(found[0])
        except (OSError, TypeError, UnicodeDecodeError) as e:
            self.log.warning("no icon on the desktop for %s: %s", pkg, e)
        self.coming.discard(pkg)
        self.leave()

    def remove(self, pkg: str, name: str):
        part, names = self.catalogue.by_pkg.get(pkg, {}).get("part"), []

        def work():
            names.extend(a.get_id() for a in launchers.of_package(pkg, "", part == "flathub" or pkg in flathub.installed()))
            if part == "flathub" or part is None and pkg in flathub.installed():
                return flathub.remove(pkg, self.hub_progress)
            self.task.remove_packages_sync([self.resolve(pkg).get_id()], False, True, None, self.progress_cb, None)
            if part in makers.MAKERS:
                system.ashrefd("SetMaker", "sb", part, False)
        self.confirm(f"Remove {name}?", "The application is removed; your documents and its settings in your home folder stay.", "Remove",
                     lambda: self.change(f"Removing {name}", pkg, work, lambda _r: (launchers.take(names), self.toast(f"{name} was removed"), self.after_change())))

    def after_change(self):
        self.refresh_installed()
        if self.pages.get_visible_child_name() == "installed":
            self.load_installed()


def main() -> int:
    return Store().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
