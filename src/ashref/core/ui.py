"""GTK foundation shared by all Ashref OS apps."""
from __future__ import annotations

import ctypes
import gc
import logging
import os
import sys
import threading
from pathlib import Path
from typing import Callable

import gi

from . import shaders

shaders.use()               # before GTK is loaded
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Graphene, Gsk, Gtk, Pango  # noqa: E402,F401

from . import fonts, forms, iconset, liquid, motion, paths, sizes, theme, wfconfig  # noqa: E402
from .config import Settings  # noqa: E402
from .log import setup  # noqa: E402
from .scroll import smooth  # noqa: E402

log = logging.getLogger("ashref.ui")


def look_file() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent") / "ashref-look"


def software_rendering() -> bool:
    """Whether the desktop is drawn without a 3D driver. The shell asks the graphics driver and notes the answer for apps;
    without that note the session's environment says."""
    try:
        return look_file().read_text().strip() == "software"
    except OSError:
        return os.environ.get("GSK_RENDERER") == "cairo"


class Styler:
    """Loads the stylesheets and keeps colours in step with the settings."""

    def __init__(self, settings: Settings, sheets: list[str], app: bool = False, software: bool | None = None):
        """`software` says whether the desktop is drawn without a 3D driver; apps take the shell's word for it."""
        self.settings, self.app, self.texts = settings, app, {}
        self.software = software_rendering() if software is None else software
        display = Gdk.Display.get_default()
        self.vars, self.extra = Gtk.CssProvider(), Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(display, self.vars, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        Gtk.StyleContext.add_provider_for_display(display, self.extra, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
        self.look = Gtk.CssProvider()                        # the style sheet of the template: above the common ones, below what moves
        self.look.connect("parsing-error", lambda _p, sec, err: log.warning("template css: %s: %s", sec.to_string(), err.message))
        Gtk.StyleContext.add_provider_for_display(display, self.look, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        for name in sheets:
            p = Gtk.CssProvider()
            p.connect("parsing-error", lambda _p, sec, err: log.warning("css: %s: %s", sec.to_string(), err.message))
            p.load_from_path(str(paths.SHARE / "css" / name))
            Gtk.StyleContext.add_provider_for_display(display, p, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.apply()
        self.due = 0
        settings.on_change(lambda key, _v: key.startswith(("appearance.", "motion.")) and self.soon())

    def put(self, provider: Gtk.CssProvider, text: str) -> None:
        """Every sheet that is loaded makes GTK work out the look of everything anew, also when nothing in it is new."""
        if self.texts.get(provider) != text:
            self.texts[provider] = text
            provider.load_from_string(text)

    def soon(self):
        """A template changes many settings at once; the styles are put together once for all of them."""
        def now():
            self.due = 0
            self.apply()
            return False
        self.due = self.due or GLib.idle_add(now, priority=GLib.PRIORITY_DEFAULT)

    def apply(self):
        s = self.settings
        scheme = s.get("appearance.scheme")
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_DARK if scheme == "dark" else Adw.ColorScheme.FORCE_LIGHT)
        self.effects = wfconfig.effects(s.get("appearance.effects"), self.software)
        self.material = theme.material(self.effects, s.get("appearance.high_contrast"))
        self.depth = not self.software and self.effects != "off"   # GTK draws perspective only with a GPU renderer
        self.put(self.vars, theme.css_variables(scheme, s.get("appearance.accent"), s.get("appearance.high_contrast"),
                                                       self.material, self.app, s.get("appearance.template")))
        sheet = paths.SHARE / "css/looks" / f"{s.get('appearance.template')}.css"
        self.put(self.look, sheet.read_text() if sheet.is_file() and not s.get("appearance.high_contrast") else "")
        g = Gtk.Settings.get_for_display(Gdk.Display.get_default())
        for name, value in (("gtk-icon-theme-name", iconset.name(s)), ("gtk-decoration-layout", forms.of(s, "controls"))):
            if g.get_property(name) != value:
                g.set_property(name, value)
        self.put(self.extra, fonts.css(s) + motion.css(s))
        self.set_type()
        liquid.prepare(s)
        if self.app:
            if g.get_property("gtk-enable-animations") != motion.on(s, "pages"):
                g.set_property("gtk-enable-animations", motion.on(s, "pages"))


    def set_type(self):
        """The same as what the shell publishes for other programs, set directly so that it takes effect at once."""
        display = Gdk.Display.get_default()
        monitors, g = display.get_monitors(), Gtk.Settings.get_for_display(display)

        def give(name: str, value) -> None:              # GTK works everything out anew for each of these, also for the value it has
            if g.get_property(name) != value:
                g.set_property(name, value)
        give("gtk-cursor-blink", False)                  # it fades, and for that GTK draws the whole window without a pause, as long as a field has the keyboard
        crisp = fonts.crisp(self.settings, [monitors.get_item(i).get_scale() for i in range(monitors.get_n_items())])
        give("gtk-font-name", fonts.name(self.settings))
        give("gtk-font-rendering", Gtk.FontRendering.MANUAL if crisp else Gtk.FontRendering.AUTOMATIC)
        give("gtk-hint-font-metrics", crisp)
        give("gtk-xft-hinting", 1)
        give("gtk-xft-hintstyle", "hintslight")


def run_async(work: Callable, done: Callable | None = None, failed: Callable[[Exception], None] | None = None) -> threading.Thread:
    """Run `work` on a thread, then deliver the result or the exception on the main loop."""
    def body():
        try:
            result = work()
        except Exception as e:
            if failed:
                GLib.idle_add(lambda e=e: failed(e) and False)
            else:
                log.exception("background task failed")
            return
        if done:
            GLib.idle_add(lambda: done(result) and False)
    t = threading.Thread(target=body, daemon=True)
    t.start()
    return t


def button(icon: str | None = None, label: str | None = None, tip: str | None = None, click: Callable | None = None,
           css: tuple = ()) -> Gtk.Button:
    b = Gtk.Button()
    if icon and label:
        b.set_child(Adw.ButtonContent(icon_name=icon, label=label))
    elif icon:
        b.set_icon_name(icon)
    else:
        b.set_label(label or "")
    if tip:
        b.set_tooltip_text(tip)
        b.update_property([Gtk.AccessibleProperty.LABEL], [tip])
    if click:
        b.connect("clicked", lambda *_: click())
    for c in css:
        b.add_css_class(c)
    return b


def label(text: str = "", css: tuple | str = (), **props) -> Gtk.Label:
    props.setdefault("xalign", 0)
    l = Gtk.Label(label=text, **props)
    for c in (css,) if isinstance(css, str) else css:
        l.add_css_class(c)
    return l


def box(*children, vertical=False, spacing=0, css: tuple = (), **props) -> Gtk.Box:
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing, **props)
    for c in children:
        b.append(c)
    for c in css:
        b.add_css_class(c)
    return b


_tidy = 0


def tidy() -> bool:
    """Give the memory of what was thrown away back to the system; the C library keeps it otherwise."""
    global _tidy
    _tidy = 0
    gc.collect()
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except AttributeError:
        pass                                             # another C library than Debian's
    return False


def scrap(widget: Gtk.Widget) -> None:
    """Call this right before a window is destroyed, or a part taken out of one, that is never shown again.

    A widget has a handler, the handler knows `self`, and `self` has the widget: Python can't see such a ring when one half of it lies in
    GTK, so nothing in it was ever freed. Every bar that was built anew stayed in memory, with all its icons. This cuts the rings, a
    little later, when timers and movements that still know the parts have ended. What has found a new place by then stays whole."""
    parts, todo = [], [widget]
    while todo:
        w = todo.pop()
        parts.append(w)
        child = w.get_first_child()
        while child is not None:
            todo.append(child)
            child = child.get_next_sibling()

    def apart():
        own = {id(w) for w in parts}
        for w in parts:                                  # from the outside in: whoever holds a part lets go of it first
            root = w.get_root()
            if root is None or id(root) in own:
                for c in [*w.observe_controllers()]:         # GTK keeps these, and their handlers, until the widget itself is freed
                    w.remove_controller(c)
                    c.run_dispose()
                w.run_dispose()
                getattr(w, "__dict__", {}).clear()
        parts.clear()
        global _tidy
        _tidy = _tidy or GLib.timeout_add(400, tidy)
        return False
    GLib.timeout_add(2500, apart)


def clear(container) -> None:
    while child := container.get_first_child():
        container.remove(child)


def icon_for(app_id: str) -> Gio.Icon:
    """Icon of a desktop app from a window's app id, which may differ in case from the desktop file."""
    info = find_app(app_id)
    return info.get_icon() if info and info.get_icon() else Gio.ThemedIcon.new_from_names(
        [app_id, app_id.lower(), "application-x-executable-symbolic"])


_apps: dict[str, Gio.AppInfo] = {}


def refresh_apps(*_):
    _apps.clear()


def find_app(app_id: str):
    if not _apps:
        for a in Gio.AppInfo.get_all():
            key = (a.get_id() or "").removesuffix(".desktop").lower()
            _apps[key] = a
            wm = a.get_startup_wm_class() if hasattr(a, "get_startup_wm_class") else None
            if wm:
                _apps.setdefault(wm.lower(), a)
    key = app_id.lower().removesuffix(".desktop")
    return _apps.get(key) or next((a for k, a in _apps.items() if k.rsplit(".", 1)[-1] == key), None)


def fit(width: int, height: int) -> tuple[int, int]:
    """A start size for a window that fits on the smallest connected display and leaves the panel free."""
    display = Gdk.Display.get_default()
    monitors = display.get_monitors() if display else None
    every = [monitors.get_item(i).get_geometry() for i in range(monitors.get_n_items())] if monitors else []
    if not every:
        return width, height
    settings = Settings()
    rooms = [sizes.free(settings, g.width, g.height) for g in every]
    return max(360, min(width, min(w for w, _h in rooms))), max(300, min(height, min(h for _w, h in rooms)))


CALM, QUICK = 8, 2           # pixels the pointer travels before a drag begins: for files and tabs, and for a window held by its title bar


def is_grip(w: Gtk.Widget | None) -> bool:
    """Whether pressing on this widget takes hold of the window, rather than of something in it."""
    while w is not None:
        if isinstance(w, Gtk.WindowHandle):
            return True
        if isinstance(w, (Gtk.Button, Gtk.Editable, Gtk.Range)) or any(isinstance(c, Gtk.DragSource) for c in w.observe_controllers()):
            return False
        w = w.get_parent()
    return False


def steady(w: Gtk.Window) -> None:
    """GTK lets a window go only after the pointer has travelled eight pixels, and then the window jumps after it. Held by its
    title bar it follows at once; two pixels are left, so that a hand that trembles can still double-click."""
    def pressed(_g, _n, x, y):
        w.get_settings().set_property("gtk-dnd-drag-threshold", QUICK if is_grip(w.pick(x, y, Gtk.PickFlags.DEFAULT)) else CALM)
    press = Gtk.GestureClick(button=1, propagation_phase=Gtk.PropagationPhase.CAPTURE)
    press.connect("pressed", pressed)
    w.add_controller(press)


ROOMY = 1240          # from this width on a window shows everything a little larger


class AshrefApp(Adw.Application):
    """Base class: application id, styling, standard shortcuts, error dialogs and toasts."""
    PREFIX = "org.ashrefos"
    name = "App"
    icon = "application-x-executable"
    size = (980, 680)

    def __init__(self, flags=Gio.ApplicationFlags.DEFAULT_FLAGS):
        super().__init__(application_id=f"{self.PREFIX}.{self.name}", flags=flags)
        self.settings = Settings()
        self.log = setup(f"ashref-{self.name.lower()}")

    def do_startup(self):
        Adw.Application.do_startup(self)
        GLib.set_application_name(self.title())
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(str(paths.SHARE / "icons"))
        self.styler = Styler(self.settings, ["apps.css", "forms.css"], app=True)
        smooth(self, self.settings)
        self.action("quit", lambda: self.quit(), "<Control>q")
        self.action("close-window", lambda: (w := self.get_active_window()) and w.close(), "<Control>w")
        self.setup()

    def title(self) -> str:
        return self.name

    def setup(self):
        """Override to register actions."""

    def build(self) -> Gtk.Window:
        raise NotImplementedError

    def do_activate(self):
        w = self.get_active_window() or self.build()
        w.present()

    def window(self, content: Gtk.Widget, header: Gtk.Widget | None = None, size=None, title: str | None = None) -> Adw.ApplicationWindow:
        width, height = fit(*(size or self.size))
        w = Adw.ApplicationWindow(application=self, title=title or self.title(), default_width=width, default_height=height, width_request=360, height_request=300)
        w.toasts = Adw.ToastOverlay()
        if header is not None:
            view = Adw.ToolbarView(content=content)
            view.add_top_bar(header)
            w.toasts.set_child(view)
        else:
            w.toasts.set_child(content)
        w.set_content(w.toasts)

        def margins(key="bar.layout", _v=None):
            """In the studio layout a maximised window has a margin all round, so it keeps its round corners."""
            if key == "bar.layout":
                (w.add_css_class if self.settings.get("bar.layout") == "studio" else w.remove_css_class)("studio")
        margins()
        self.settings.on_change(margins)
        large = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f"min-width: {ROOMY}px"))       # a large window has room for larger words
        large.connect("apply", lambda *_: w.add_css_class("roomy"))
        large.connect("unapply", lambda *_: w.remove_css_class("roomy"))
        w.add_breakpoint(large)
        steady(w)
        return w

    def action(self, name: str, run: Callable, *accels: str, param: str | None = None) -> Gio.SimpleAction:
        a = Gio.SimpleAction.new(name, GLib.VariantType(param) if param else None)
        a.connect("activate", lambda _a, p: run(p.unpack()) if param else run())
        self.add_action(a)
        if accels:
            self.set_accels_for_action(f"app.{name}", list(accels))
        return a

    def toast(self, text: str, action: str | None = None, run: Callable | None = None):
        w = self.get_active_window() or (self.get_windows() or [None])[0]
        if w is None or not hasattr(w, "toasts"):
            self.log.info("%s", text)
            return
        t = Adw.Toast(title=GLib.markup_escape_text(text), timeout=8 if action else 4)   # long enough to reach the button
        if action:
            t.set_button_label(action)
            t.connect("button-clicked", lambda *_: run())
        w.toasts.add_toast(t)

    def error(self, heading: str, e: Exception | str):
        text = e.message if isinstance(e, GLib.Error) else str(e)
        self.log.error("%s: %s", heading, text)
        d = Adw.AlertDialog(heading=heading, body=text)
        d.add_response("ok", "Close")
        d.present(self.get_active_window())

    def confirm(self, heading: str, body: str, verb: str, run: Callable, destructive=True):
        d = Adw.AlertDialog(heading=heading, body=body, close_response="cancel", default_response="cancel")
        d.add_response("cancel", "Cancel")
        d.add_response("go", verb)
        d.set_response_appearance("go", Adw.ResponseAppearance.DESTRUCTIVE if destructive else Adw.ResponseAppearance.SUGGESTED)
        d.connect("response", lambda _d, r: r == "go" and run())
        d.present(self.get_active_window())

    def prompt(self, heading: str, value: str, verb: str, run: Callable[[str], None], body: str = "", select: tuple | None = None):
        entry = Gtk.Entry(text=value, activates_default=True)
        d = Adw.AlertDialog(heading=heading, body=body, extra_child=entry, close_response="cancel", default_response="go")
        d.add_response("cancel", "Cancel")
        d.add_response("go", verb)
        d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        entry.connect("changed", lambda *_: d.set_response_enabled("go", bool(entry.get_text().strip())))
        d.connect("response", lambda _d, r: r == "go" and run(entry.get_text()))
        d.present(self.get_active_window())
        entry.grab_focus()
        if select:
            entry.select_region(*select)

    @staticmethod
    def dialog_failed(e: GLib.Error) -> bool:
        """True for real file dialog errors; closing the dialog is not an error."""
        return not (e.matches(Gtk.DialogError.quark(), Gtk.DialogError.DISMISSED)
                    or e.matches(Gtk.DialogError.quark(), Gtk.DialogError.CANCELLED))

    def pick_open(self, run: Callable[[list[Path]], None], title="Open", patterns: tuple = (), multiple=False, folder=False):
        d = Gtk.FileDialog(title=title)
        if patterns:
            f = Gtk.FileFilter(name="Supported files")
            for p in patterns:
                f.add_mime_type(p) if "/" in p else f.add_suffix(p)
            store = Gio.ListStore.new(Gtk.FileFilter)
            store.append(f)
            store.append(Gtk.FileFilter(name="All files", patterns=["*"]))
            d.set_filters(store)

        def done(dialog, res):
            try:
                if folder:
                    got = [dialog.select_folder_finish(res)]
                elif multiple:
                    got = list(dialog.open_multiple_finish(res))
                else:
                    got = [dialog.open_finish(res)]
            except GLib.Error as e:
                if self.dialog_failed(e):
                    self.error("Couldn't open the file", e)
                return
            run([Path(g.get_path()) for g in got if g.get_path()])
        (d.select_folder if folder else d.open_multiple if multiple else d.open)(self.get_active_window(), None, done)

    def pick_save(self, run: Callable[[Path], None], name: str, title="Save"):
        d = Gtk.FileDialog(title=title, initial_name=name)

        def done(dialog, res):
            try:
                got = dialog.save_finish(res)
            except GLib.Error as e:
                if self.dialog_failed(e):
                    self.error("Couldn't save the file", e)
                return
            run(Path(got.get_path()))
        d.save(self.get_active_window(), None, done)
