"""The bars. In the "taskbar" arrangement there is one: a bar with the A button, search and workspaces at one end, applications in the middle, and tray, status
and clock at the other end. It lies along any edge of the screen, as one strip, one floating strip or three islands,
and everything about it is a setting (bar.* in core/config.py).

In the "studio" arrangement the same parts are shared out between two: a bar along the top (system menu, workspaces, search,
tray, status, clock) and a dock with the applications. The side panel is in side.py."""
from __future__ import annotations

import math
import time

import cairo

from ..core import focus, liquid, motion, recording, sizes, ui, weather
from ..core.ui import Gdk, Gio, GLib, GObject, Gtk, Pango, box, label
from . import glass, pins
from .glass import Graphene, Gsk
from .layer import EDGES, Layer, attach
from .tray import Menu

SMALLEST = 22                # an icon on a crowded bar
GAP = 8                      # distance of a floating bar from the edges of the screen
SYSTEM_MENU = [[("about", "About this computer"), ("settings", "Settings"), ("store", "Store"), ("monitor", "System monitor"), ("terminal", "Terminal")],
               [("bar", "Taskbar and dock"), ("shortcuts", "Keyboard shortcuts"), ("theme", "Switch between light and dark")],
               [("lock", "Lock"), ("power-menu", "Log out or shut down…")]]


def dock_edge(settings, role: str = "dock") -> str:
    """The edge the dock lies at. The upper one belongs to the bar of the studio arrangement."""
    p = settings.get("bar.position")
    return "bottom" if role != "bar" and p == "top" else p


def thick(settings, role: str, monitor) -> int:
    """How high a bar is on this display: "top", "dock" or "bar". Thinner where the display has few points (sizes.compact)."""
    at = monitor.get_geometry() if monitor is not None else None
    return sizes.bar(settings, role, *((at.width, at.height) if at else (1920, 1080)))


def crowded(length: float, room: float, icons: int, size: int, base: int) -> int:
    """How large the icons of a bar are drawn. `length` is what the bar would take now, with `icons` icons of `size`; `room` is what it has.
    They keep their own size `base` as long as there is room for it, and get smaller together when there is not."""
    over = length + (base - size) * icons - room
    return base if over <= 0 or not icons else max(min(SMALLEST, base), base - math.ceil(over / icons))


def popup_menu(owner: Gtk.Widget, sections: list[list[tuple[str, object]]], position=None) -> Gtk.PopoverMenu:
    """Show a menu at a widget. Every section is a list of (text, function)."""
    menu, group, n = Gio.Menu(), Gio.SimpleActionGroup(), 0
    for part in sections:
        section = Gio.Menu()
        for text, run in part:
            a = Gio.SimpleAction.new(f"a{n}", None)
            a.connect("activate", lambda *_, run=run: run())
            group.add_action(a)
            section.append(text, f"task.a{n}")
            n += 1
        if part:
            menu.append_section(None, section)
    pop = Gtk.PopoverMenu.new_from_model(menu)
    pop.insert_action_group("task", group)
    if position is not None:
        pop.set_position(position)
    pop.set_parent(owner)
    pop.connect("closed", lambda p: GLib.timeout_add(200, lambda: p.unparent() or False))   # after the chosen action has run
    pop.popup()
    return pop


class AppIcon(Gtk.Widget):
    """An icon that comes towards the pointer, dips when pressed and hops while its application starts.

    Only the drawing changes, never the layout. At rest the picture is drawn at its own size, pixel for pixel: it is made for the very number of
    dots it covers at the scale of the display, also at 125 or 175 %, laid onto whole dots, and made again when the scale changes."""
    __gtype_name__ = "AshrefAppIcon"
    GROW = 1.2

    def __init__(self, icon, size: int, monitor, settings, name: str | None = None):
        super().__init__(can_target=False, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.size, self.settings = size, settings
        self.icon, self.called, self.sharp = icon, name, 0.0
        self.draw_for(monitor.get_scale())
        self.grow, self.goal, self.press, self.hop, self.tick, self.last = 0.0, 0.0, 0.0, 0.0, 0, 0.0
        self.down = False
        self.until = 0.0

    def resize(self, size: int) -> None:
        if size != self.size:
            self.size, self.sharp = size, 0.0             # other pictures: made when it is drawn next
            self.queue_resize()

    def draw_for(self, sharp: float) -> None:
        """The two pictures, at rest and under the pointer, for a display of this scale."""
        if sharp == self.sharp:
            return
        self.sharp, theme = sharp, Gtk.IconTheme.get_for_display(Gdk.Display.get_default())

        def picture(dots):
            return theme.lookup_icon(self.called, None, dots, 1, Gtk.TextDirection.NONE, 0) if self.called else theme.lookup_by_gicon(self.icon, dots, 1, Gtk.TextDirection.NONE, 0)
        self.dots = max(1, round(self.size * sharp))
        self.rest, self.large = picture(self.dots), picture(math.ceil(self.size * self.GROW * sharp))

    def do_measure(self, _orientation, _for_size):
        return self.size, self.size, -1, -1

    def hover(self, on: bool):
        self.goal = 1.0 if on else 0.0
        self.wake()

    def pressed(self, on: bool):
        self.down = on
        self.wake()

    def start_hopping(self, seconds: float = 6.0):
        self.until = time.monotonic() + seconds
        self.wake()

    def stop_hopping(self):
        self.until = 0.0

    def wake(self):
        if motion.on(self.settings, "bar_icons") and not self.tick:
            self.last = 0.0
            self.tick = self.add_tick_callback(self.step)

    def step(self, _w, clock) -> bool:
        now = clock.get_frame_time() / 1e6
        dt = min(0.05, now - self.last) if self.last else 0.016
        self.last = now
        k = 1 - math.exp(-dt * 18)
        self.grow += (self.goal - self.grow) * k
        self.press += ((1.0 if self.down else 0.0) - self.press) * min(1, k * 1.6)
        hopping = time.monotonic() < self.until
        if hopping or self.hop > 0:
            self.hop += dt / 0.62                         # one hop takes 0.62 s; the one under way is finished
            if self.hop >= 1:
                self.hop = self.hop - 1 if hopping else 0.0
        self.queue_draw()
        if not hopping and self.hop == 0 and abs(self.goal - self.grow) < 0.004 and not self.down and self.press < 0.01:
            self.grow, self.press, self.tick = self.goal, 0.0, 0
            return False
        return True

    def do_snapshot(self, snapshot):
        s, native = self.size, self.get_native()
        surface = native.get_surface() if native else None
        if surface:
            self.draw_for(surface.get_scale())
        more = 0.06 if liquid.state.on else self.GROW - 1        # there the drop of glass shows where the pointer is
        factor = (1 + more * self.grow) * (1 - 0.12 * self.press)
        lift = -math.sin(self.hop * math.pi) * s * 0.26
        if factor == 1 and lift == 0:
            k, side = self.sharp, self.dots / self.sharp
            ok, at = self.compute_point(native, Graphene.Point().init((s - side) / 2, (s - side) / 2)) if native else (False, None)
            snapshot.save()
            if ok:                                       # from where it would lie to the nearest whole dot
                snapshot.translate(Graphene.Point().init(round(at.x * k) / k - at.x + (s - side) / 2, round(at.y * k) / k - at.y + (s - side) / 2))
            self.rest.snapshot(snapshot, side, side)
            snapshot.restore()
            return
        side = s * factor
        snapshot.save()
        snapshot.translate(Graphene.Point().init((s - side) / 2, (s - side) / 2 + lift - self.grow * s * 0.04))
        self.large.snapshot(snapshot, side, side)
        snapshot.restore()


def lively(button: Gtk.Widget, icon: AppIcon) -> None:
    """Connect a button's pointer events to its icon."""
    m = Gtk.EventControllerMotion()
    m.connect("enter", lambda *_: icon.hover(True))
    m.connect("leave", lambda *_: icon.hover(False))
    button.add_controller(m)
    g = Gtk.GestureClick(button=1, propagation_phase=Gtk.PropagationPhase.CAPTURE)
    g.connect("pressed", lambda *_: icon.pressed(True))
    for sig in ("released", "cancel", "unpaired-release"):
        g.connect(sig, lambda *_: icon.pressed(False))
    button.add_controller(g)


def quiet(widget: Gtk.Widget, settings) -> None:
    """Take the names off that would pop up under the pointer, unless they are wanted. Screen readers still find them."""
    if settings.get("bar.tips"):
        return
    if text := widget.get_tooltip_text():
        widget.update_property([Gtk.AccessibleProperty.LABEL], [text])
        widget.set_tooltip_text(None)
    child = widget.get_first_child()
    while child:
        quiet(child, settings)
        child = child.get_next_sibling()


def hint(owner: Gtk.Widget, text: str, side: Gtk.PositionType, settings) -> Gtk.Popover:
    """The name of an entry, shown beside it while the pointer is on it."""
    tip = Gtk.Popover(position=side, autohide=False, has_arrow=False, can_focus=False, can_target=False, css_classes=["bar-tip"], child=Gtk.Label(label=text))
    out = {Gtk.PositionType.TOP: (0, -8), Gtk.PositionType.BOTTOM: (0, 8), Gtk.PositionType.LEFT: (-8, 0), Gtk.PositionType.RIGHT: (8, 0)}[side]
    tip.set_offset(*out)
    if not settings.get("bar.tips"):
        return tip
    tip.set_parent(owner)
    wait = [0]

    def show():
        wait[0] = 0
        if tip.get_child().get_label():
            tip.popup()
        return False

    def enter(*_):
        if not wait[0]:
            wait[0] = GLib.timeout_add(380, show)

    def leave(*_):
        if wait[0]:
            GLib.source_remove(wait[0])
            wait[0] = 0
        tip.popdown()
    hover = Gtk.EventControllerMotion()
    hover.connect("enter", enter)
    hover.connect("leave", leave)
    owner.add_controller(hover)
    click = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
    click.connect("pressed", leave)
    owner.add_controller(click)
    owner.connect("destroy", leave)
    return tip


class Task(Gtk.Button):
    """One application on the bar."""
    def __init__(self, bar, app_id: str, info, views: list[dict]):
        super().__init__(css_classes=["task"], has_frame=False, focus_on_click=False)
        self.bar, self.app_id, self.info, self.views = bar, app_id, info, []
        self.icon = AppIcon(ui.icon_for(app_id if info is None else info.get_id()), bar.icon_size, bar.monitor, bar.shell.settings)
        self.title = label("", "task-title", ellipsize=Pango.EllipsizeMode.END, max_width_chars=18)
        self.reveal = Gtk.Revealer(child=self.title, transition_type=Gtk.RevealerTransitionType.SLIDE_RIGHT, transition_duration=motion.ms(bar.shell.settings, 260) if motion.on(bar.shell.settings, "bar_icons") else 0, visible=not bar.upright)
        self.mark = Gtk.Box(css_classes=["mark"], can_target=False, halign=bar.at["mark"][0], valign=bar.at["mark"][1])
        face = Gtk.Overlay(child=box(self.icon, self.reveal, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, css=("task-face",)))
        face.add_overlay(self.mark)
        self.set_child(face)
        self.tip = hint(self, "", bar.at["tip"], bar.shell.settings)
        lively(self, self.icon)
        self.connect("clicked", self.on_click)
        for n, fn in ((2, self.new_window), (3, self.menu)):
            g = Gtk.GestureClick(button=n)
            g.connect("released", lambda _g, _n, _x, _y, fn=fn: fn())
            self.add_controller(g)
        if info is not None:
            pins.draggable(self, bar.shell, info.get_id(), "bar", lambda: self.add_css_class("lifted"), self.let_down, bar.icon_size)
        self.update(views)

    def let_down(self, landed: str):
        """After it was carried: let go away from the bar, it no longer has a place there."""
        self.remove_css_class("lifted")
        s = self.bar.shell.settings
        if landed != "bar" and self.info.get_id() in (have := [i.get_id() for p in s.get("panel.pinned") if (i := ui.find_app(p))]):
            s.set("panel.pinned", [i for i in have if i != self.info.get_id()])

    def name(self) -> str:
        return self.info.get_display_name() if self.info else (self.views[0]["title"] if self.views else self.app_id)

    def update(self, views):
        if len(views) > len(self.views):
            self.icon.stop_hopping()
        self.views = views
        active = next((v for v in views if v["activated"]), None)
        for css, on in (("running", bool(views)), ("active", active is not None), ("several", len(views) > 1)):
            (self.add_css_class if on else self.remove_css_class)(css)
        how, name = self.bar.shell.settings.get("bar.labels"), self.name()
        self.title.set_label((active or views[0])["title"] or name if views else name)
        self.worded = not self.bar.upright and bool(views) and (how == "always" or how == "active" and active is not None)
        self.reveal.set_reveal_child(self.worded and self.bar.words)
        self.tip.get_child().set_label(name)
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"{name}, {len(views)} windows" if len(views) > 1 else name])

    def on_click(self, *_):
        self.bar.shell.windows.click(self.views) if self.views else self.new_window()

    def new_window(self):
        if self.info:
            self.icon.start_hopping()
            self.bar.shell.launch(self.info)

    def menu(self):
        shell, s = self.bar.shell, self.bar.shell.settings
        parts = [[(v["title"][:60] or self.name(), lambda v=v: shell.windows.activate(v["id"])) for v in self.views[:10]]]
        own = []
        if self.info:
            own.append(("New window" if self.views else "Open", self.new_window))
            for name in self.info.list_actions() if hasattr(self.info, "list_actions") else []:
                text = self.info.get_action_name(name)
                if text.casefold() not in [t.casefold() for t, _run in own]:
                    own.append((text, lambda n=name: self.info.launch_action(n, None)))
            ident, pinned = self.info.get_id(), s.get("panel.pinned")
            if ident in pinned:
                own.append(("Remove from the taskbar", lambda: s.set("panel.pinned", [p for p in pinned if p != ident])))
            else:
                own.append(("Keep in the taskbar", lambda: s.set("panel.pinned", [*pinned, ident])))
        parts.append(own)
        if self.views:
            n = len(self.views)
            parts.append([("Close" if n == 1 else f"Close {n} windows", lambda: [shell.windows.close(v["id"]) for v in list(self.views)])])
        self.bar.hold(popup_menu(self, parts, self.bar.at["tip"]))


class Taskbar(Gtk.Window):
    def __init__(self, shell, monitor, role: str = "bar"):
        """`role` is "bar" for the one taskbar, "top" or "dock" for the two of the studio arrangement."""
        s = shell.settings
        self.role = role
        self.position, self.style = ("top", {"strip": "floating", "pieces": "islands", "bare": "islands"}[s.get("top.style")]) if role == "top" else (dock_edge(s), "dock") if role == "dock" else (s.get("bar.position"), s.get("bar.style"))
        super().__init__(application=shell, css_classes=["nx-panel", "nx-bar", f"role-{role}", self.style, self.position] + ([f"top-{s.get('top.style')}"] if role == "top" else []))
        self.shell, self.monitor = shell, monitor
        self.upright = self.position in ("left", "right")
        self.thick = thick(s, role, monitor)
        self.tight = 0 if (wide := monitor.get_geometry().width) >= 1000 else 1 if wide >= 760 else 2        # how much has to be left out of a bar
        self.icon_size = max(20, round(self.thick * (0.70 if role == "dock" else 0.66)))
        self.auto = s.get("top.show") == "auto" if role == "top" else s.get("bar.autohide")
        S, E, C = Gtk.Align.START, Gtk.Align.END, Gtk.Align.CENTER
        P = Gtk.PositionType
        self.at = {"bottom": {"mark": (C, E), "tip": P.TOP}, "top": {"mark": (C, S), "tip": P.BOTTOM},
                   "left": {"mark": (S, C), "tip": P.RIGHT}, "right": {"mark": (E, C), "tip": P.LEFT}}[self.position]
        gap = GAP if self.style != "full" else 0
        self.room = self.thick + gap                      # what windows keep clear of
        along = "" if role == "dock" else "top bottom" if self.upright else "left right"        # a dock is as long as what it holds
        # A dock that hides lies at the very edge of the display, where the pointer calls it, not in front of the spacer there (see Strut).
        self.edgeways = role == "dock" and self.auto and not shell.insets(monitor)[{"left": "start", "right": "end"}.get(self.position, self.position)]
        attach(self, "top", f"{self.position} {along}", "panel", monitor, exclusive=-1 if self.edgeways else 0 if self.auto else self.room + (GAP if role != "bar" else 0), keyboard="demand")
        self.set_size_request(self.room if self.upright else -1, -1 if self.upright else self.room)
        self.tasks: dict[str, Task] = {}
        self.order: list[str] = []
        self.region, self.held, self.timers, self.hide_timer, self.hint_timer = None, set(), [], 0, 0
        self.long, self.words, self.now_size, self.shown = 0, True, self.icon_size, None
        if role != "top":
            self.connect("realize", lambda *_: self.get_frame_clock().connect_after("layout", self.fit))
        self.build(gap)
        tasks = [(shell.windows, "changed", self.load_tasks)]
        rest = [(shell.windows, "workspace", self.load_spaces), (shell.status, "changed", self.load_status), (shell.tray, "changed", self.load_tray),
                (shell.notifications, "changed", self.load_badge), (shell.updates, "changed", self.load_update), (shell.weather, "changed", self.load_sky), (shell.recorder, "changed", self.load_film)]
        wanted = tasks if role == "dock" else rest if role == "top" else tasks + rest
        self.hooks = [(o, o.connect(sig, lambda *_, fn=fn: fn())) for o, sig, fn in wanted]
        self.off = s.on_change(self.on_setting)
        self.clock_timer = 0
        for _o, _sig, f in wanted:
            f()
        if role != "dock":
            self.tick()
        if role == "top":
            self.landing = pins.Landing(self, self.kept, False, "top", lambda: list(self.kept_apps.items()), self.take_top, lambda: monitor.get_geometry().width * 0.22, 30)
            self.load_kept()
        else:
            self.landing = pins.Landing(self, self.row, self.upright, "bar", lambda: [(t.info.get_id() if t.info else k, t) for k in self.order if (t := self.tasks.get(k))], self.take, self.most, self.icon_size)
        self.connect("realize", lambda *_: GLib.idle_add(self.shape))
        self.connect("notify::default-width", lambda *_: GLib.idle_add(self.shape))
        if self.style in ("islands", "dock"):       # islands change their length: looked at after each picture that is drawn, so a still bar costs nothing
            self.connect("realize", lambda *_: self.get_frame_clock().connect("after-paint", lambda *_: self.shape() and None))
        self.slide = motion.Glide(self, lambda at: Layer.set_margin(self, EDGES[self.position], -round(at)))
        if self.auto:
            self.watch_pointer()
            GLib.timeout_add(1500, lambda: self.conceal() or False)

    # -- construction
    def build(self, gap: int):
        shell, s, upright = self.shell, self.shell.settings, self.upright
        way = {"vertical": upright}
        # The A button: the applications menu; its right-click menu holds what belongs to the system.
        self.start = Gtk.Button(css_classes=["task", "nx-start"], has_frame=False, focus_on_click=False)
        self.start.icon = AppIcon(None, round(self.thick * 0.6) if self.role == "top" else round(self.icon_size * (1 if self.role == "dock" else 1.12)), self.monitor, s, "ashref-logo")
        face = box(self.start.icon, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, spacing=8, css=("task-face",))
        brand = s.get("top.brand") if self.role == "top" else "both"
        self.start.icon.set_visible(brand != "name")
        if self.role == "top" and brand in ("both", "name") or self.role == "bar" and not upright and self.monitor.get_geometry().width >= 1500:
            if not self.tight or brand == "name":
                face.append(label("Ashref OS", "brand"))
        self.start.set_child(face)
        name = "System menu" if self.role == "top" else "Applications"
        self.start.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.start.connect("clicked", lambda *_: self.system_menu(self.start) if self.role == "top" else shell.toggle("launcher", self.monitor))
        lively(self.start, self.start.icon)
        hint(self.start, name, self.at["tip"], s)
        g = Gtk.GestureClick(button=3)
        g.connect("released", lambda *_: self.system_menu(self.start))
        self.start.add_controller(g)
        head = box(*([] if brand == "none" else [self.start]), spacing=4, css=("bar-part",), **way)
        self.nine, self.dots = None, None
        self.opens: dict[str, list[Gtk.Button]] = {}      # the keys that open a panel; while it is open they stay pressed
        if self.role != "top" and s.get("bar.apps"):       # nine dots: the page with all applications
            size = round(self.icon_size * (0.94 if self.role == "dock" else 1.0))
            dots = box(Gtk.Image(icon_name="ashref-nine-symbolic", pixel_size=round(size * 0.52), hexpand=True), css=("nine-face",), halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            dots.set_size_request(size, size)
            self.dots = dots
            self.nine = Gtk.Button(child=box(dots, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, css=("task-face",)), css_classes=["task", "nx-nine"], has_frame=False, focus_on_click=False)
            self.nine.set_hexpand(False)                    # its picture wants the middle of its tile, not a share of the bar
            self.nine.update_property([Gtk.AccessibleProperty.LABEL], ["All applications"])
            self.nine.connect("clicked", lambda *_: shell.toggle("apps", self.monitor))
            hint(self.nine, "All applications", self.at["tip"], s)
            self.opens["apps"] = [self.nine]
            head.append(self.nine)
        find = None
        if s.get("bar.search"):
            find = Gtk.Button(css_classes=["bar-find" if self.role == "top" and self.style == "islands" else "bar-search"], has_frame=False, focus_on_click=False, valign=Gtk.Align.FILL if self.role == "top" and self.style == "islands" else Gtk.Align.CENTER, halign=Gtk.Align.CENTER, tooltip_text="Search (Super)")
            wide = not upright and (self.role != "top" or s.get("top.search") == "field") and self.monitor.get_geometry().width >= (1000 if self.role == "top" else 1200)
            find.set_child(box(Gtk.Image(icon_name="system-search-symbolic"), *([label("Search apps, files, settings…" if self.role == "top" else "Search", "dim")] if wide else []), spacing=9))
            if wide:
                find.add_css_class("wide")
            find.connect("clicked", lambda *_: shell.toggle("launcher", self.monitor))
            if self.role != "top":
                head.append(find)
        self.spaces = liquid.Row(chosen=lambda k: k.has_css_class("on"), grow=2, spacing=0, css=("spaces",), halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, **way)
        self.spaces.set_visible(False)
        head.append(self.spaces)
        self.kept, self.kept_apps = liquid.Row(hover=True, radius=12, spacing=2, css=("kept",), valign=Gtk.Align.CENTER), {}      # what was dropped on the bar along the top
        if self.role == "top":
            head.append(self.kept)

        self.row = liquid.Row(hover=True, radius=20, face=lambda k: k.icon.get_parent() if hasattr(k, "icon") else k, spacing=2, **way)
        scroller = Gtk.ScrolledWindow(child=self.row, propagate_natural_width=not upright, propagate_natural_height=upright, css_classes=["task-row"],
                                      hscrollbar_policy=Gtk.PolicyType.NEVER if upright else Gtk.PolicyType.EXTERNAL,
                                      vscrollbar_policy=Gtk.PolicyType.EXTERNAL if upright else Gtk.PolicyType.NEVER)
        if not upright:                                   # the wheel moves a row that is longer than the bar
            wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
            wheel.connect("scroll", lambda _c, _x, y: scroller.get_hadjustment().set_value(scroller.get_hadjustment().get_value() + y * 60) or True)
            scroller.add_controller(wheel)
        self.scroller = scroller
        middle = box(scroller, css=("bar-part",), **way)

        self.update_text = label()
        self.update = Gtk.Button(child=box(Gtk.Image(icon_name="software-update-available-symbolic"), *([] if upright or self.tight else [self.update_text]), spacing=6),
                                 css_classes=["nx-update"], visible=False, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER, focus_on_click=False)
        self.update.connect("clicked", lambda *_: shell.do("update"))
        self.film = Gtk.Button(child=box(Gtk.Image(icon_name="media-record-symbolic"), *([] if upright else [label("0:00", ("small", "tnum"), width_chars=5, xalign=0.5)]), spacing=4), css_classes=["nx-film"], visible=False, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER,
                               focus_on_click=False, tooltip_text="The screen is being recorded. Click to end it")
        self.film.connect("clicked", lambda *_: recording.stop())
        for pill in (self.update, self.film):                # inside the round end of the glass, not over its edge
            for side, room in ((pill.set_margin_top, 9), (pill.set_margin_bottom, 4)) if upright else ((pill.set_margin_start, 9), (pill.set_margin_end, 4)):
                side(room)
        self.tray = liquid.Row(hover=True, spacing=0, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER, **way)
        tail = box(self.update, self.film, self.tray, spacing=2, css=("bar-part",), **way)
        if s.get("bar.assistant"):
            spark = Gtk.Button(icon_name="ashref-spark-symbolic", css_classes=["bar-button", "nx-spark"], has_frame=False, focus_on_click=False, tooltip_text="Assistant (Super + Space)")
            spark.connect("clicked", lambda *_: shell.toggle("assistant", self.monitor))
            self.opens["assistant"] = [spark]
            tail.append(spark)
        self.sky = Gtk.Button(child=box(spacing=6, valign=Gtk.Align.CENTER, **way), css_classes=["bar-button", "nx-sky"], has_frame=False, focus_on_click=False, visible=False)
        self.sky.connect("clicked", lambda *_: shell.spawn(["ashref-app", "weather"]))
        tail.append(self.sky)
        self.status = box(spacing=9, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, **way)
        quick = Gtk.Button(child=self.status, css_classes=["bar-button", "nx-status"], has_frame=False, focus_on_click=False, tooltip_text="Control Center (Super + A)")
        quick.connect("clicked", lambda *_: shell.toggle("quick", self.monitor))
        self.opens["quick"] = [quick]
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL | Gtk.EventControllerScrollFlags.DISCRETE)
        scroll.connect("scroll", lambda _c, _x, y: shell.do("volume-down" if y > 0 else "volume-up") or True)
        quick.add_controller(scroll)
        tail.append(quick)
        self.clock, self.date = label(css="clock", xalign=0.5 if upright else 1), label(css="date", xalign=0.5 if upright else 1)
        self.badge = label(css="badge", valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER, visible=False)
        stacked = self.role != "top" and (upright or self.thick >= 46)
        when = box(self.clock, self.date, vertical=stacked, spacing=0 if stacked else 8, valign=Gtk.Align.CENTER) if stacked else box(self.date, self.clock, spacing=8, valign=Gtk.Align.CENTER)
        if self.role == "top":                            # the bell has a button of its own there
            bell = Gtk.Button(child=box(Gtk.Image(icon_name="ashref-bell-symbolic"), self.badge, spacing=6, valign=Gtk.Align.CENTER), css_classes=["bar-button", "nx-bell"], has_frame=False,
                              focus_on_click=False, tooltip_text="Notifications (Super + N)")
            bell.connect("clicked", lambda *_: shell.toggle("center", self.monitor))
            self.opens["center"] = [bell]
            if s.get("top.bell"):
                tail.insert_child_after(bell, self.tray)
        clock = Gtk.Button(child=box(when, *([] if self.role == "top" else [self.badge]), spacing=8, vertical=upright, valign=Gtk.Align.CENTER), css_classes=["bar-button", "nx-clock"], has_frame=False, focus_on_click=False,
                           tooltip_text="Notifications and calendar (Super + N)")
        clock.connect("clicked", lambda *_: shell.toggle("center", self.monitor))
        self.opens.setdefault("center", [clock])
        if self.role != "top" or s.get("top.clock"):
            tail.append(clock)

        if self.role == "dock":
            self.build_dock(middle, gap)
            quiet(self, s)
            return
        if self.role == "top":
            self.build_top(head, find, tail, clock, gap)
            quiet(self, s)
            return
        parts = (head, middle, tail)
        self.ends = (head, tail)
        if self.style == "islands":
            self.panes = []
            for i, part in enumerate(parts):
                pane = glass.Pane("bar-pane", monitor=self.monitor, origin=self.origin, vertical=upright)
                pane.append(part)
                pane.set_hexpand(False)                   # an island is as long as what it carries
                pane.set_vexpand(False)
                self.panes.append(pane)
            parts = self.panes
        bar = Gtk.CenterBox(orientation=Gtk.Orientation.VERTICAL if upright else Gtk.Orientation.HORIZONTAL, css_classes=["bar"], shrink_center_last=False)
        if s.get("bar.align") == "start" and self.role == "bar":
            bar.set_start_widget(box(parts[0], parts[1], spacing=4 if self.style != "islands" else GAP, **way))
        else:
            bar.set_start_widget(parts[0])
            bar.set_center_widget(parts[1])
        bar.set_end_widget(parts[2])
        self.line, self.parts = bar, parts
        edges = {"top": gap if self.position != "bottom" else 0, "bottom": gap if self.position != "top" else 0,
                 "start": gap if self.position != "right" else 0, "end": gap if self.position != "left" else 0} if gap else {}
        if self.style == "islands":
            content = bar
        else:
            content = glass.Pane("bar-pane", monitor=self.monitor, origin=self.origin, vertical=upright)
            bar.set_hexpand(True)
            bar.set_vexpand(True)
            content.append(bar)
            self.panes = [content]
        for k, v in edges.items():
            getattr(content, f"set_margin_{k}")(v)
        self.set_child(content)
        quiet(self, s)
        g = Gtk.GestureClick(button=3)
        g.connect("released", self.bar_menu)
        bar.add_controller(g)

    def show_open(self, panel: str, on: bool):
        for b in self.opens.get(panel, ()):
            (b.add_css_class if on else b.remove_css_class)("open")

    def build_top(self, head, find, tail, clock, gap: int):
        """The upper bar: on one pane, or every part on a pane of its own, with or without a background."""
        s, where = self.shell.settings, self.shell.settings.get("top.search_at")
        bar = Gtk.CenterBox(css_classes=["bar"], shrink_center_last=False)
        middle = box(*([find] if find else []), css=("bar-part",))
        self.panes = []
        if self.style != "islands":
            start, end = box(head, *([middle] if where == "start" else []), spacing=8), box(*([middle] if where == "end" else []), tail, spacing=8)
            bar.set_start_widget(start)
            bar.set_center_widget(middle if where == "center" else None)
            bar.set_end_widget(end)
            bar.set_hexpand(True)
            bar.set_vexpand(True)
            content = glass.Pane("bar-pane", monitor=self.monitor, origin=self.origin, vertical=False)
            content.append(bar)
            self.panes.append(content)
        else:
            bare, plain = s.get("top.style") == "bare", s.get("top.plain")

            def piece(name: str, part: Gtk.Widget) -> glass.Pane:
                pane = glass.Pane("bar-pane", f"piece-{name}", monitor=self.monitor, origin=self.origin, vertical=False, plain=bare or name in plain)
                part.set_hexpand(True)
                pane.append(part)
                pane.set_hexpand(False)
                self.panes.append(pane)
                return pane
            first, last = box(spacing=GAP), box(spacing=GAP)
            if self.start.get_parent():
                first.append(piece("brand", (head.remove(self.start), self.start)[1]))
            spaces = piece("spaces", (head.remove(self.spaces), self.spaces)[1])
            self.spaces.bind_property("visible", spaces, "visible", GObject.BindingFlags.SYNC_CREATE)
            first.append(spaces)
            kept = piece("kept", (head.remove(self.kept), self.kept)[1])
            self.kept.bind_property("visible", kept, "visible", GObject.BindingFlags.SYNC_CREATE)
            first.append(kept)
            seek = piece("search", middle) if find else None
            if seek and where != "center":
                (first if where == "start" else last).append(seek)
            elif seek:
                bar.set_center_widget(seek)
            timed = clock.get_parent() is tail
            if timed:
                tail.remove(clock)
            last.append(piece("status", tail))
            if timed:
                last.append(piece("clock", clock))
            bar.set_start_widget(first)
            bar.set_end_widget(last)
            content = bar
        for side in ("top", "start", "end"):
            getattr(content, f"set_margin_{side}")(gap)
        self.set_child(content)
        g = Gtk.GestureClick(button=3)
        g.connect("released", self.bar_menu)
        bar.add_controller(g)

    def build_dock(self, apps: Gtk.Widget, gap: int):
        """The A button, a thin line and the applications, on a pane as long as they are."""
        way = {"vertical": self.upright}
        for key in (self.start, self.nine):
            if key and key.get_parent():
                key.get_parent().remove(key)
        line = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL if self.upright else Gtk.Orientation.VERTICAL, css_classes=["dock-line"])
        pane = glass.Pane("bar-pane", monitor=self.monitor, origin=self.origin, vertical=self.upright)
        inner = box(self.start, *([self.nine] if self.nine else []), line, apps, spacing=4, css=("bar",), hexpand=True, vexpand=True, **way)
        pane.append(inner)
        pane.set_size_request(self.thick if self.upright else -1, -1 if self.upright else self.thick)
        getattr(pane, {"bottom": "set_margin_bottom", "left": "set_margin_start", "right": "set_margin_end"}[self.position])(gap)
        self.panes = [pane]
        self.set_child(pane)
        g = Gtk.GestureClick(button=3)
        g.connect("released", self.bar_menu)
        inner.add_controller(g)

    def origin(self) -> tuple[float, float]:
        """Where this surface's corner is on the screen."""
        geo = self.monitor.get_geometry()
        if self.role == "dock":                           # in the middle of what the other bars leave free
            room, w, h = self.shell.insets(self.monitor), self.get_width(), self.get_height()
            if self.edgeways:
                room = dict.fromkeys(room, 0)
            if self.upright:
                return (geo.width - w if self.position == "right" else 0 if self.edgeways else room["start"] - w - (GAP if not self.auto else 0)), room["top"] + (geo.height - room["top"] - room["bottom"] - h) / 2
            return room["start"] + (geo.width - room["start"] - room["end"] - w) / 2, geo.height - h
        return (geo.width - self.get_width() if self.position == "right" else 0), (geo.height - self.get_height() if self.position == "bottom" else 0)

    def dispose_bar(self):
        for obj, h in self.hooks:
            obj.disconnect(h)
        self.off()
        for t in [*self.timers, self.clock_timer, self.hide_timer, self.hint_timer]:
            if t:
                GLib.source_remove(t)
        ui.scrap(self)
        self.destroy()

    def on_setting(self, key, _value):
        if key in ("panel.pinned", "bar.labels"):
            if self.role != "top":
                self.load_tasks()
        elif key == "top.apps":
            if self.role == "top":
                self.load_kept()
        elif key == "workspaces.count" and self.role != "dock":
            GLib.timeout_add(400, lambda: self.shell.windows.reload() or self.load_spaces() or False)
        elif key == "panel.clock_24h" and self.role != "dock":
            self.tick()
        elif key == "bar.weather" and self.role != "dock":
            self.load_sky()
        elif key.startswith(("notifications.", "display.night_light")) and self.role != "dock":
            self.load_status()

    def fit(self, *_) -> None:
        """Whole icons, however many there are. And a dock is as long as what it holds. The layer shell library asks for a window's length when it appears and when its default size is
        set, not when its content changes, so it is told here; the measures are remembered by GTK and cost nothing while nothing changed."""
        self.make_room()
        if self.role != "dock":
            return
        along = Gtk.Orientation.VERTICAL if self.upright else Gtk.Orientation.HORIZONTAL
        long = self.panes[0].measure(along, -1)[1] if self.panes else 0
        if long > 0 and long != self.long:
            self.long = long
            if desk := self.shell.desktops.get(self.monitor):
                desk.look_again()                         # whether the widgets have room beside it
            self.set_default_size(-1 if self.upright else long, long if self.upright else -1)

    def space(self) -> float:
        """How much room there is for the parts of the bar. A dock gets no longer than what the other bars leave free."""
        if self.role != "dock":
            return self.line.get_height() if self.upright else self.line.get_width()
        geo, room = self.monitor.get_geometry(), self.shell.insets(self.monitor)
        near, far = (room["top"], room["bottom"]) if self.upright else (room["start"], room["end"])
        if self.edgeways:                                 # it stands in the middle of the whole display, not of what is free
            near = far = max(near, far)
        return (geo.height if self.upright else geo.width) - near - far - 2 * GAP

    def make_room(self) -> None:
        """When the applications need more room than there is, the names of the windows go first, then all icons get smaller together. Only a
        row that is too long even then moves under the wheel, and it ends after a whole icon."""
        space, parts = self.space(), self.panes if self.role == "dock" else self.parts
        tasks = [t for k in self.order if (t := self.tasks.get(k))]
        if space <= 1 or not tasks:
            return
        along = Gtk.Orientation.VERTICAL if self.upright else Gtk.Orientation.HORIZONTAL

        def long(w) -> int:
            return w.measure(along, -1)[1]
        row = long(self.row)
        rest = sum(long(p) for p in parts) - long(self.scroller) + (0 if self.role == "dock" else 2 * GAP)      # everything on the bar but the applications
        now = 0 if self.upright else sum(long(t.reveal) for t in tasks)
        named = 0 if self.upright else sum(long(t.title) for t in tasks if t.worded)
        fixed = [self.start.icon, *([self.dots] if self.dots else [])] if self.role == "dock" else []
        n = len(tasks) + len(fixed)
        bare = rest + row - now
        words = crowded(bare + named, space, n, self.now_size, self.icon_size) == self.icon_size
        size = crowded(bare + (named if words else 0), space, n, self.now_size, self.icon_size)
        if words != self.words:
            self.words = words
            for t in tasks:
                t.reveal.set_reveal_child(t.worded and words)
        if size != self.now_size:
            self.now_size = size
            for t in tasks:
                t.icon.resize(size)
            if fixed:
                self.start.icon.resize(size)
                if self.dots:
                    self.dots.set_size_request(round(size * 0.94), round(size * 0.94))
                    self.dots.get_first_child().set_pixel_size(round(size * 0.94 * 0.52))
            if not self.hint_timer:
                self.hint_timer = GLib.timeout_add(350, self.point_out)
            return                                        # measured again before anything is drawn
        left = space - rest
        fits = row <= left + 0.5
        if not fits:
            cell = max(long(t) for t in tasks) + self.row.get_spacing()
            left = max(cell, (left + self.row.get_spacing()) // cell * cell) - self.row.get_spacing()
        most = -1 if fits else int(left)
        side = "max-content-height" if self.upright else "max-content-width"
        if self.scroller.get_property(side) != most:
            self.scroller.set_property(side, most)
        # Shadows reach out of the row. Only a row that moves is cut off at its ends.
        cut = Gtk.Overflow.VISIBLE if fits else Gtk.Overflow.HIDDEN
        for w in (self.scroller, self.scroller.get_child()):
            if w.get_overflow() != cut:
                w.set_overflow(cut)
        if fits:
            self.shown = None
        elif (active := next((t for t in tasks if t.has_css_class("active")), None)) is not None and active is not self.shown:
            ok, b = active.compute_bounds(self.row)
            if ok and b.get_width() > 1:
                self.shown = active
                at, size = (b.get_y(), b.get_height()) if self.upright else (b.get_x(), b.get_width())
                (self.scroller.get_vadjustment() if self.upright else self.scroller.get_hadjustment()).clamp_page(at, at + size)

    # -- the surface spans the edge, but only the glass takes clicks
    def shape(self) -> bool:
        surface = self.get_surface()
        if surface is None or self.style == "full" or self.auto:
            return False
        rects = [(0, 0, max(1, self.get_width()), max(1, self.get_height()))] if self.shell.carrying else []       # all of the bar can take what is carried
        for p in self.panes:
            ok, b = p.compute_bounds(self)
            if ok and b.get_width() > 1:
                rects.append((math.floor(b.get_x()), math.floor(b.get_y()), math.ceil(b.get_width()), math.ceil(b.get_height())))
        if rects and rects != self.region:
            self.region = rects
            surface.set_input_region(cairo.Region([cairo.RectangleInt(*r) for r in rects]))
            self.queue_draw()                             # the compositor hears of it with the next picture, and an idle bar draws none
        return False

    # -- hiding by itself: the bar slides out and leaves two pixels to call it back with
    def watch_pointer(self):
        m = Gtk.EventControllerMotion()
        m.connect("enter", lambda *_: self.reveal())
        m.connect("leave", lambda *_: self.later())
        self.add_controller(m)
        self.pointer = m

    def hold(self, popover):
        """A menu that belongs to the bar keeps it in view."""
        self.held.add(popover)
        popover.connect("closed", lambda p: (self.held.discard(p), self.auto and self.later()))

    def reveal(self):
        if self.hide_timer:
            GLib.source_remove(self.hide_timer)
            self.hide_timer = 0
        self.glide(0)

    def later(self):
        if not self.hide_timer:
            self.hide_timer = GLib.timeout_add(500, self.conceal)

    def conceal(self) -> bool:
        self.hide_timer = 0
        if self.auto and not self.held and not self.shell.carrying and not self.pointer.contains_pointer() and not any(p.is_open() for p in self.shell.panels.values()):
            self.glide(self.room - 2)
        return False

    def glide(self, target: float):
        s = self.shell.settings
        length = motion.ms(s, 380 if target == 0 else 460) if motion.on(s, "bar_hide") else 0
        self.slide.to(target, length, motion.ease_out if target == 0 else motion.ease_in_out)

    # -- menus
    def system_menu(self, owner):
        shell = self.shell
        run = {"about": lambda: shell.settings_page("about"), "settings": lambda: shell.settings_page(""), "store": lambda: shell.spawn(["ashref-app", "store"]),
               "monitor": lambda: shell.spawn(["ashref-app", "monitor"]), "terminal": lambda: shell.spawn(["ashref-app", "terminal"]), "bar": lambda: shell.settings_page("taskbar")}
        news = self.update_label()
        parts = ([[(news + "…", lambda: shell.do("update"))]] if news else []) + \
                [[(text, run.get(name) or (lambda name=name: shell.do(name))) for name, text in part] for part in SYSTEM_MENU]
        self.hold(popup_menu(owner, parts, self.at["tip"]))

    def bar_menu(self, gesture, _n, x, y):
        owner = gesture.get_widget()
        w = owner.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not owner:
            if isinstance(w, Gtk.Button):
                return                                    # that button has a menu of its own
            w = w.get_parent()
        s = self.shell.settings
        what = "taskbar" if self.role == "bar" else "dock"
        moves = [(f"Move the {what} to the {p}", lambda p=p: s.set("bar.position", p)) for p in ("bottom", *(("top",) if self.role == "bar" else ()), "left", "right") if p != dock_edge(s, self.role)]
        auto = s.get("bar.autohide")
        if self.role == "top":
            tick = lambda key, value, text: (("✓ " if s.get(key) == value else "") + text, lambda: s.set(key, value))  # noqa: E731
            pop = popup_menu(owner, [[tick("top.style", "strip", "One bar"), tick("top.style", "pieces", "Separate boxes"), tick("top.style", "bare", "No background")],
                                     [tick("top.show", "always", "Always show it"), tick("top.show", "auto", "Hide it automatically"), ("Take it away", lambda: self.take_away())],
                                     [("Top bar settings", lambda: self.shell.settings_page("taskbar"))]], self.at["tip"])
        else:
            pop = popup_menu(owner, [moves, [(f"Always show the {what}" if auto else f"Hide the {what} automatically", lambda: s.set("bar.autohide", not auto))],
                                     [("System monitor", lambda: self.shell.spawn(["ashref-app", "monitor"])), ("Taskbar and dock settings", lambda: self.shell.settings_page("taskbar"))]], self.at["tip"])
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
        pop.set_pointing_to(r)
        self.hold(pop)

    def take_away(self):
        self.shell.settings.set("top.show", "never")
        self.shell.notifications.post("The top bar is hidden", "Settings > Taskbar and dock > Top bar brings it back.", "ashref-logo",
                                      actions=(("Bring it back", lambda: self.shell.settings.set("top.show", "always")),))

    # -- applications
    def load_tasks(self):
        groups = self.shell.windows.by_app()
        order: list[tuple[str, object, list]] = []
        for ident in self.shell.settings.get("panel.pinned"):
            if info := ui.find_app(ident):
                key = next((g for g in groups if (i := ui.find_app(g)) and i.get_id() == info.get_id()), None)
                order.append((info.get_id(), info, groups.pop(key, []) if key else []))
        for g, v in groups.items():
            info = ui.find_app(g)
            order.append((info.get_id() if info else g, info, v))
        wanted = [o[0] for o in order]
        for key in [k for k in self.tasks if k not in wanted]:
            self.let_go(self.tasks.pop(key))
        previous = None
        for key, info, views in order:
            if key in self.tasks:
                self.tasks[key].update(views)
            else:
                self.tasks[key] = Task(self, key, info, views)
                self.tasks[key].icon.resize(self.now_size)
                if self.order:                            # not when the bar itself appears
                    self.tasks[key].add_css_class("fresh")
                self.row.append(self.tasks[key])
            self.row.reorder_child_after(self.tasks[key], previous)
            previous = self.tasks[key]
        self.order = wanted
        if not self.hint_timer:
            self.hint_timer = GLib.timeout_add(350, self.point_out)     # once the row has its new shape

    def let_go(self, task):
        """Take an application off the bar: it shrinks away first."""
        s = self.shell.settings
        ui.scrap(task)
        if not motion.on(s, "bar_icons"):
            self.row.remove(task)
            return
        task.set_sensitive(False)
        task.add_css_class("leaving")
        GLib.timeout_add(motion.ms(s, 180), lambda: task.get_parent() is self.row and self.row.remove(task) or False)

    def point_out(self) -> bool:
        """Tell the compositor where the icons are, for windows that shrink into them."""
        self.hint_timer, spots, surface = 0, {}, self.get_surface()
        output = next((o["id"] for o in self.shell.windows.outputs if o["name"] == self.monitor.get_connector()), None)
        for task in self.tasks.values():
            ok, b = task.icon.compute_bounds(self)
            if ok and surface is not None:
                spots |= {v["app-id"]: (surface, b.get_x(), b.get_y(), max(1, b.get_width()), max(1, b.get_height())) for v in task.views if v.get("output-id") == output}
        if self.shell.settings.get("motion.minimize") != "icon":        # a spot without a size: windows shrink where they are
            spots = {app: (spot[0], 0, 0, 0, 0) for app, spot in spots.items()}
        self.shell.hints.place(spots)
        return False

    def launching(self, info):
        """An application was started from somewhere else, such as the menu: its icon here shows that it is coming."""
        if t := self.tasks.get(info.get_id()):
            t.icon.start_hopping()

    def most(self) -> float:
        """How long the row of icons may get while it is carried to: without an end as long as one more finds room, if need be with smaller icons."""
        tasks = [t for t in self.tasks.values() if t.get_parent() is self.row]
        if not tasks:
            return math.inf
        length = [(w.get_height() if self.upright else w.get_width()) for w in (self.panes[0] if self.role == "dock" else self.row, *tasks)]
        rest = length[0] if self.role == "dock" else length[0] + sum((p.get_height() if self.upright else p.get_width()) for p in self.ends) + 40
        fixed = 1 + bool(self.dots) if self.role == "dock" else 0
        small = min(SMALLEST, self.icon_size)
        one = min(length[1:]) - self.now_size + small + self.row.get_spacing()
        return math.inf if rest - (self.now_size - small) * (len(tasks) + fixed) + one <= self.space() else 0.0

    def take(self, ident: str, place: int, instead: str | None) -> None:
        """Keep an application at a place of the bar. The place counts running applications too, which are not kept."""
        have = [i.get_id() for p in self.shell.settings.get("panel.pinned") if (i := ui.find_app(p))]
        shown = [t.info.get_id() if t.info else k for k in self.order if (t := self.tasks.get(k))]
        self.shell.settings.set("panel.pinned", pins.among(have, shown, ident, place, instead))

    def take_top(self, ident: str, place: int, instead: str | None) -> None:
        self.shell.settings.set("top.apps", pins.placed([i for i in self.shell.settings.get("top.apps") if ui.find_app(i)], ident, place, instead))

    def load_kept(self):
        """The applications on the bar along the top, as small icons after the workspaces."""
        for b in self.kept_apps.values():
            ui.scrap(b)
            self.kept.remove(b)
        self.kept_apps = {}
        s = self.shell.settings
        for ident in s.get("top.apps"):
            info = ui.find_app(ident)
            if info is None:
                continue
            icon = AppIcon(ui.icon_for(info.get_id()), max(18, round(self.thick * 0.56)), self.monitor, s)
            b = Gtk.Button(child=icon, css_classes=["bar-button", "kept-app"], has_frame=False, focus_on_click=False, valign=Gtk.Align.CENTER, tooltip_text=info.get_display_name())
            lively(b, icon)
            b.connect("clicked", lambda _b, info=info: self.front_or_start(info))

            def off(landed="", ident=ident):
                if landed != "top":
                    s.set("top.apps", [i for i in s.get("top.apps") if i != ident])

            def down(landed, b=b, off=off):
                b.remove_css_class("lifted")
                off(landed)
            g = Gtk.GestureClick(button=3)
            g.connect("released", lambda _g, _n, _x, _y, b=b, info=info, off=off: self.hold(popup_menu(b, [[("Open", lambda: self.shell.launch(info))], [("Remove from the top bar", off)]], self.at["tip"])))
            b.add_controller(g)
            pins.draggable(b, self.shell, info.get_id(), "top", lambda b=b: b.add_css_class("lifted"), down, 32)
            self.kept.append(b)
            self.kept_apps[info.get_id()] = b
        self.kept.set_visible(bool(self.kept_apps))
        quiet(self.kept, s)
        GLib.idle_add(self.shape)

    def front_or_start(self, info):
        views = next((v for g, v in self.shell.windows.by_app().items() if (i := ui.find_app(g)) and i.get_id() == info.get_id()), [])
        self.shell.windows.click(views) if views else self.shell.launch(info)

    def carry(self, on: bool):
        """Something is being carried: the whole bar listens, also where it shows nothing."""
        if self.role == "top":
            self.kept.set_visible(on or bool(self.kept_apps))
        self.region = None
        self.shape()
        if self.auto:                                     # one that hides by itself stays in view meanwhile
            self.reveal() if on else self.later()
        if not on:
            self.landing.close(at_once=True)

    def load_spaces(self):
        """The desktops as dots; after them the name of the space the person is in, and what is left on its focus timer."""
        ui.clear(self.spaces)
        here, keeper = self.shell.windows.workspace(self.monitor.get_connector()), self.shell.spaces
        dots = bool(self.shell.settings.get("bar.spaces") and here and here[2] >= 2)
        mine = keeper is not None and self.monitor is self.shell.main_monitor()
        names = {}
        if mine and here:
            names = {min(s.desk, here[2]) - 1: s.name for s in keeper.store.load() if s.id in keeper.now["open"]}
        if dots:
            output, current, count = here
            for i in range(count):
                name = f"Workspace {i + 1}" + (f" · {names[i]}" if i in names else "")
                b = Gtk.Button(css_classes=["space"] + (["on"] if i == current else []) + (["used"] if i in names else []), tooltip_text=name, valign=Gtk.Align.CENTER,
                               halign=Gtk.Align.CENTER, focus_on_click=False)
                b.update_property([Gtk.AccessibleProperty.LABEL], [name])
                b.connect("clicked", lambda _b, i=i: self.shell.windows.switch(i, output))
                self.spaces.append(b)
        space = keeper.current() if mine else None
        if space is not None:
            timer = keeper.now["timer"]
            text = f"{keeper.left()} min" if timer and timer["space"] == space.id else ""
            words = [] if self.upright else [label(space.name, "space-name", ellipsize=Pango.EllipsizeMode.END, max_width_chars=16)] + ([label(text, ("space-time", "tnum"))] if text else [])
            chip = Gtk.Button(child=box(Gtk.Image(icon_name=space.sign), *words, spacing=7, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER), css_classes=["bar-button", "nx-space"], has_frame=False,
                              focus_on_click=False, tooltip_text=f"{space.name}: tasks, notes and the focus timer" + (f" ({text} left)" if text else ""))
            chip.connect("clicked", lambda *_: self.shell.do(f"space-show {space.id}"))
            self.spaces.append(chip)
        self.spaces.set_visible(dots or space is not None)
        quiet(self.spaces, self.shell.settings)

    # -- clock, status, tray, update
    def tick(self):
        """Update once a minute, exactly when the minute changes."""
        now, day = time.localtime(), self.shell.settings.get("panel.clock_24h")
        if self.upright:
            self.clock.set_label(time.strftime("%H\n%M" if day else "%-I\n%M", now))
            self.date.set_label(time.strftime("%-d\n%b", now))
            self.clock.set_justify(Gtk.Justification.CENTER)
            self.date.set_justify(Gtk.Justification.CENTER)
        else:
            self.clock.set_label(time.strftime("%H:%M" if day else "%-I:%M %p", now))
            self.date.set_label(time.strftime("%A, %-d %b" if self.role == "top" and self.monitor.get_geometry().width >= 1500 else "%a %-d %b", now))
        self.date.set_visible(self.shell.settings.get("bar.date") and self.tight < 2)
        if self.clock_timer:
            GLib.source_remove(self.clock_timer)
        self.clock_timer = GLib.timeout_add(int((60 - time.time() % 60) * 1000) + 50, self._ticked)
        return False

    def _ticked(self):
        self.clock_timer = 0
        return self.tick()

    def load_status(self):
        ui.clear(self.status)
        s = self.shell.status
        icons = []
        for name, tip in self.shell.privacy.signs() if self.shell.privacy else ():
            self.status.append(Gtk.Image(icon_name=name, tooltip_text=tip, css_classes=["in-use"]))
        if self.shell.settings.get("notifications.dnd"):
            mode, left = focus.mode(self.shell.settings), focus.left(self.shell.settings)
            icons.append((mode.icon, mode.name + (f", {left}" if left else "")))
        if s.bluetooth_on():
            icons.append(("bluetooth-active-symbolic", "Bluetooth on"))
        net = s.network()
        icons.append((net["icon"], f"Network: {net['label']}"))
        icons.append((s.volume_icon(), f"Volume {s.audio['volume']}%" if s.audio else "No sound device"))
        for name, tip in icons:
            self.status.append(Gtk.Image(icon_name=name, tooltip_text=tip))
        if s.battery:
            self.status.append(box(Gtk.Image(icon_name=s.battery["icon"]), label(f"{s.battery['percent']}%", "small"), spacing=4, vertical=self.upright))
        quiet(self.status, self.shell.settings)

    def load_film(self):
        now = self.shell.recorder.now
        self.film.set_visible(bool(now))
        if now and (text := self.film.get_child().get_first_child().get_next_sibling()):
            text.set_label(self.shell.recorder.time)

    def load_sky(self):
        """The weather beside the buttons, once a town was chosen."""
        now, inner = self.shell.weather.now, self.sky.get_child()
        self.sky.set_visible(bool(now) and self.shell.settings.get("bar.weather"))
        if now:
            ui.clear(inner)
            inner.append(Gtk.Image(icon_name=weather.icon(now["now"]["code"], now["now"]["day"])))
            inner.append(label(weather.degrees(now["now"]["temp"]), ("small", "tnum"), xalign=0.5))
            self.sky.set_tooltip_text(f"{now['place']['name']}: {weather.words(now['now']['code'])}, {weather.degrees(now['now']['temp'])}")
            quiet(inner, self.shell.settings)

    def load_tray(self):
        ui.clear(self.tray)
        for item in self.shell.tray.items.values():
            if item.props.get("Status") == "Passive":
                continue
            b = Gtk.Button(child=item.image(), css_classes=["bar-button", "nx-tray"], has_frame=False, focus_on_click=False, tooltip_text=item.title)
            b.connect("clicked", lambda b, item=item: Menu(item, b) if item.props.get("ItemIsMenu") else item.send("Activate"))
            g = Gtk.GestureClick(button=3)
            g.connect("released", lambda _g, _n, _x, _y, item=item, b=b: Menu(item, b) if item.props.get("Menu") else item.send("ContextMenu"))
            b.add_controller(g)
            self.tray.append(b)
        quiet(self.tray, self.shell.settings)

    def load_badge(self):
        n = len(self.shell.notifications.history)
        self.badge.set_visible(n > 0)
        self.badge.set_label(str(min(n, 99)))

    def update_label(self) -> str:
        """What the bar and the system menu say about a new version of Ashref OS; "" when there is nothing to say."""
        u = self.shell.updates
        if u.now["installing"]:
            return "Installing the update"
        return "Finish the update" if u.waiting else f"Update to Ashref OS {u.offer}" if u.offer else ""

    def load_update(self):
        text, u = self.update_label(), self.shell.updates
        self.update.set_visible(bool(text))
        self.update_text.set_label((f"Installing {u.percent}%" if u.percent is not None else "Installing…") if u.now["installing"] else "Restart to finish" if u.waiting else f"Update {u.offer}")
        self.update.set_tooltip_text(text)
        quiet(self.update, self.shell.settings)
