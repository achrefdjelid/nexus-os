"""Workspace: a place for each thing the person does, such as work, a course or a project.

A space keeps its applications, files, web pages, tasks and notes together. "Open" goes to a desktop of its own and starts all of it;
the shell does that and counts the time (ashref.shell.spaces), this window is where spaces are made and looked after."""
from __future__ import annotations

import datetime as dt
import itertools
import json
import sys
import time
from pathlib import Path

from ..core import forms, gauges, spaces, theme
from ..core.chart import Chart, rgb
from ..core.frame import Frame
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, AshrefApp, Pango, box, button, clear, find_app, label

START, CENTER, END, FILL = Gtk.Align.START, Gtk.Align.CENTER, Gtk.Align.END, Gtk.Align.FILL
SHELL = ("org.ashrefos.Shell", "/org/ashrefos/Shell", "org.ashrefos.Shell")
OWN = "org.ashrefos.workspace"


def count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def summary(s: spaces.Space) -> str:
    parts = [count(len(v), one) for v, one in ((s.apps, "app"), (s.files, "file"), (s.sites, "web page")) if v]
    return " · ".join(parts) or "Nothing in it yet"


class Workspace(AshrefApp):
    name = "Workspace"
    size = (1080, 780)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option("space", ord("s"), GLib.OptionFlags.NONE, GLib.OptionArg.STRING, "Show this space", "ID")
        self.store, self.at, self.watching = spaces.Spaces(), "", None

    def do_command_line(self, cl):
        v = cl.get_options_dict().lookup_value("space", GLib.VariantType("s"))
        self.activate()
        if v and self.store.get(v.get_string()):
            self.open_page(v.get_string())
        return 0

    # -- the window
    def build(self):
        self.now, self.due, self.tick = spaces.read_now(), 0, 0
        self.view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, hexpand=True)
        add = button("list-add-symbolic", "New space", click=self.create, css=("flat", "sp-new"))
        self.frame = Frame(self, "Workspace", self.view, Adw.HeaderBar(show_title=False), self.open_page, foot=add, wide=214)
        w = self.window(self.frame)
        self.action("new", self.create, "<Control>n")
        self.file = Gio.File.new_for_path(str(spaces.now_file()))
        self.watching = self.file.monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.watching.connect("changed", lambda *_: self.soon())
        self.settings.on_change(lambda key, _v: key in ("appearance.template", "appearance.scheme", "appearance.accent") and self.soon(True))
        w.connect("notify::is-active", lambda *_: w.is_active() and self.soon())
        w.connect("close-request", lambda *_: self.keep_note() or False)
        self.items()
        self.open_page("")
        GLib.timeout_add_seconds(1, self.second)
        return w

    def soon(self, all_: bool = False):
        """The shell has changed something: say so on the page, without taking away what is being typed."""
        self.anew = getattr(self, "anew", False) or all_

        def do():
            self.due = 0
            was, self.now = self.now, spaces.read_now()
            if self.anew or {k: was[k] for k in ("open", "current")} != {k: self.now[k] for k in ("open", "current")}:
                self.anew = False
                self.open_page(self.at)
            elif was["timer"] != self.now["timer"] and self.clock is not None:
                self.say_keys()                           # only the card of the timer: the page stays as it is
                self.say_time()
            return False
        self.due = self.due or GLib.timeout_add(120, do)

    def second(self) -> bool:
        if self.now["timer"] and getattr(self, "clock", None) is not None:
            self.say_time()
        return True

    def items(self):
        self.frame.set_items([("", "All spaces", "view-app-grid-symbolic")] + [(s.id, s.name, s.sign) for s in self.store.load()])

    def open_page(self, ident: str):
        self.keep_note()
        self.clock = self.note = None
        space = self.store.get(ident) if ident else None
        same, up = self.at == (space.id if space else ""), self.view.get_vadjustment().get_value()
        self.at = space.id if space else ""
        self.frame.choose(self.at)
        page = self.space_page(space) if space else self.home()
        self.view.set_child(Adw.Clamp(child=page, maximum_size=1080, tightening_threshold=900))
        self.frame.show_page()
        if same:                                         # the same page again: stay where one was reading
            GLib.idle_add(lambda: self.view.get_vadjustment().set_value(up) or False)

    def ask(self, action: str):
        """Something the shell does: opening, closing, the timer."""
        def answer(bus, res):
            try:
                bus.call_finish(res)
            except GLib.Error as e:
                self.error("The desktop didn't answer", e)
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call(*SHELL, "Do", GLib.Variant("(s)", (action,)), None, Gio.DBusCallFlags.NONE, 5000, None, answer)

    def save(self, space: spaces.Space, page: bool = True):
        self.store.save(space)
        self.ask("space-changed")
        if page:
            self.open_page(self.at)

    # -- pieces
    def hue(self, i: int) -> str:
        return theme.series(self.settings)[i % 4]

    def sign(self, space, size: int = 52) -> Gtk.Widget:
        """The picture of a space on a plate of its colour."""
        color = self.hue(space.hue)
        round_ = forms.of(self.settings, "spaces") == "orbs"

        def plate(cr, w, h, t, paint):
            import cairo
            gauges.rounded(cr, 0, 0, w, h, w / 2 if round_ else w * 0.30)
            r, g, b = rgb(color)
            light = cairo.LinearGradient(0, 0, 0, h)
            light.add_color_stop_rgb(0, *(c + (1 - c) * 0.22 for c in (r, g, b)))
            light.add_color_stop_rgb(1, r, g, b)
            cr.set_source(light)
            cr.fill()
        r, g, b = rgb(color)
        dark = 0.299 * r + 0.587 * g + 0.114 * b > 0.60       # which ink can be read on it
        over = Gtk.Overlay(child=Chart(self, size, size, plate), halign=CENTER, valign=CENTER)
        over.add_overlay(Gtk.Image(icon_name=space.sign, pixel_size=round(size * 0.46), halign=CENTER, valign=CENTER, css_classes=["ink-dark" if dark else "ink-light"]))
        return over

    def card(self, title: str, *rows, tail: Gtk.Widget | None = None, **props) -> Gtk.Box:
        head = [box(label(title, "hub-title", hexpand=True), *([tail] if tail else []), spacing=8)] if title else []
        return box(*head, *rows, vertical=True, spacing=10, css=("raised", "hub-card"), hexpand=True, **props)

    def acts(self, space, small: bool = False) -> list[Gtk.Widget]:
        css = ("hub-small",) if small else ("hub-act",)
        if space.id in self.now["open"]:
            here = self.now["current"] == space.id
            return [button(label="You are here" if here else "Go there", css=("suggested-action", *css), click=lambda: self.ask(f"space-go {space.id}")),
                    button(label="Close", css=css, tip="Ask its windows to close", click=lambda: self.ask(f"space-close {space.id}"))]
        return [button(label="Open", css=("suggested-action", *css), tip=f"Go to workspace {space.desk} and start everything in it", click=lambda: self.start(space))]

    def start(self, space):
        if not (space.apps or space.files or space.sites):
            self.toast("Add what belongs to it first")
            return
        self.ask(f"space-open {space.id}")

    # -- all spaces
    def home(self) -> Gtk.Widget:
        all_, form = self.store.load(), forms.of(self.settings, "spaces")
        hello = label("What are you working on?" if all_ else "A place for everything you do", "hub-hello", wrap=True)
        about = label("Each space opens its own apps, files and web pages on a workspace of its own." if all_ else
                      "A space keeps the apps, files, web pages, tasks and notes of one thing together. One press opens all of it. Choose the first:", "hub-sub", wrap=True)
        parts = [box(hello, about, vertical=True, spacing=4, css=("sp-head",))]
        if all_:
            across = 1 if form == "rows" else 3
            grid = Gtk.Grid(column_spacing=16, row_spacing=14 if form == "rows" else 16, column_homogeneous=True)
            for i, s in enumerate(all_):
                grid.attach(self.face(s, form), i % across, i // across, 1, 1)
            for i in range(len(all_), across):            # a lone card keeps its size
                grid.attach(box(hexpand=True), i, 0, 1, 1)
            parts += [grid, self.week_card(all_)]
        else:
            grid = Gtk.Grid(column_spacing=16, row_spacing=16, column_homogeneous=True)
            for i, kind in enumerate(spaces.KINDS):
                title, words, icon, hue, *_ = spaces.KINDS[kind]
                face = box(self.sign(spaces.Space("", title, icon=icon, hue=hue)), box(label(title, "hub-title"), label(words, "hub-under", wrap=True), vertical=True, spacing=2, valign=CENTER, hexpand=True), spacing=16)
                b = Gtk.Button(child=face, css_classes=["raised", "hub-card", "sp-kind"], hexpand=True)
                b.connect("clicked", lambda _b, kind=kind: self.create(kind))
                grid.attach(b, i % 2, i // 2, 1, 1)
            parts.append(grid)
        return box(*parts, vertical=True, spacing=18, css=("hub", "sp-page"))

    def face(self, s, form: str) -> Gtk.Widget:
        """A space on the first page, in the shape of the template."""
        today = dict(spaces.week(s.id)).get(dt.date.today(), 0)
        state = "You are here" if self.now["current"] == s.id else f"Open on workspace {s.desk}" if s.id in self.now["open"] else f"{spaces.spoken(today)} today" if today else ""
        name, under = label(s.name, "hub-title", ellipsize=Pango.EllipsizeMode.END), label(summary(s), "hub-under", ellipsize=Pango.EllipsizeMode.END)
        tasks = label(count(s.left, "task") + " to do" if s.left else "No tasks", "hub-under")
        mark = label(state, "slab-pill" if form == "rows" else "sp-state", visible=bool(state), ellipsize=Pango.EllipsizeMode.END)
        act = box(*self.acts(s, True), spacing=8)
        if form == "rows":
            body = box(self.sign(s, 46), box(name, under, vertical=True, spacing=1, valign=CENTER, hexpand=True), box(mark, valign=CENTER), box(tasks, valign=CENTER), act, spacing=16)
            act.set_valign(CENTER)
        elif form == "orbs":
            for w in (name, under, tasks, mark):
                w.set_xalign(0.5)
            act.set_halign(CENTER)
            body = box(self.sign(s, 84), name, under, tasks, mark, act, vertical=True, spacing=7)
        elif form == "shelf":
            head = Gtk.Overlay(child=Chart(self, 200, 84, lambda cr, w, h, t, paint: self.band(cr, w, h, s.hue)), css_classes=["sp-band"], overflow=Gtk.Overflow.HIDDEN)
            head.add_overlay(box(self.sign(s, 52), halign=START, valign=END, margin_start=14, margin_bottom=12))
            body = box(head, name, under, box(tasks, box(hexpand=True), mark, spacing=8), act, vertical=True, spacing=8)
        else:
            body = box(box(self.sign(s), box(hexpand=True), box(mark, valign=START)), name, under, tasks, act, vertical=True, spacing=7)
        out = box(body, css=("raised", "hub-card", f"sp-{form}"), hexpand=True)
        body.set_hexpand(True)
        press = Gtk.GestureClick()
        press.connect("released", lambda *_: self.open_page(s.id))
        out.add_controller(press)
        out.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        return out

    def band(self, cr, w, h, hue: int):
        r, g, b = rgb(self.hue(hue))
        cr.set_source_rgba(r, g, b, 0.34)
        cr.paint()
        for i, (x, y, size) in enumerate(((0.70, 0.90, 0.95), (0.92, 0.25, 0.60), (0.46, 0.10, 0.38))):
            cr.set_source_rgba(r, g, b, 0.30 + 0.12 * i)
            cr.arc(w * x, h * y, h * size, 0, 6.2832)
            cr.fill()

    def week_card(self, all_) -> Gtk.Widget:
        weeks = [(s, spaces.week(s.id)) for s in all_]
        total = sum(m for _s, days in weeks for _d, m in days)
        legend = box(spacing=18)
        for s, days in weeks[:6]:
            dot = Chart(self, 12, 12, lambda cr, w, h, t, paint, s=s: (paint(self.hue(s.hue)), cr.arc(w / 2, h / 2, 5, 0, 6.2832), cr.fill()))
            dot.set_valign(CENTER)
            legend.append(box(dot, label(s.name, "small", ellipsize=Pango.EllipsizeMode.END, max_width_chars=14), label(spaces.spoken(sum(m for _d, m in days)), ("dim", "small")), spacing=7))
        chart = Chart(self, 420, 170, lambda cr, w, h, t, paint: self.draw_week(cr, w, h, t, paint, [(self.hue(s.hue), days) for s, days in weeks]))
        chart.set_hexpand(True)
        return self.card("This week", chart, Gtk.ScrolledWindow(child=legend, vscrollbar_policy=Gtk.PolicyType.NEVER), tail=label(spaces.spoken(total) if total else "Time shows here once you work in a space", "hub-under"))

    def draw_week(self, cr, w, h, t, paint, rows):
        """Bars for seven days, one colour above the other."""
        foot, head, slot = 24, 6, w / 7
        room = h - foot - head
        top = max(60, max(sum(days[i][1] for _c, days in rows) for i in range(7)))
        from ..core import fonts
        cr.select_font_face(fonts.family(self.settings))
        cr.set_font_size(12)
        for i in range(7):
            x, y, wide = slot * (i + 0.5), head + room, min(40, slot * 0.5)
            gauges.rounded(cr, x - wide / 2, head, wide, room, 8)
            paint(t["fg"], 0.07)
            cr.fill_preserve()
            cr.save()
            cr.clip()
            for color, days in rows:
                tall = room * days[i][1] / top
                paint(color)
                cr.rectangle(x - wide / 2, y - tall, wide, tall)
                cr.fill()
                y -= tall
            cr.restore()
            day = rows[0][1][i][0] if rows else dt.date.today()
            paint(t["fg"] if day == dt.date.today() else t["dim"])
            text = f"{day:%a}"
            cr.move_to(x - cr.text_extents(text).x_advance / 2, h - 6)
            cr.show_text(text)

    # -- one space
    def space_page(self, s) -> Gtk.Widget:
        self.space = s
        today = dict(spaces.week(s.id)).get(dt.date.today(), 0)
        where = "You are in it now" if self.now["current"] == s.id else f"Open on workspace {s.desk}" if s.id in self.now["open"] else f"Opens on workspace {s.desk}"
        menu = Gio.Menu()
        for text, action in (("Rename…", "app.space-rename"), ("Delete…", "app.space-delete")):
            menu.append(text, action)
        self.action("space-rename", lambda: self.prompt("Rename this space", s.name, "Rename", lambda text: self.change(name=" ".join(text.split())[:40])))
        self.action("space-delete", self.delete)
        more = Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu, tooltip_text="More", css_classes=["flat", "circular"], valign=CENTER)
        words = box(label(s.name, "hub-hello", ellipsize=Pango.EllipsizeMode.END), label(where + (f" · {spaces.spoken(today)} today" if today else ""), "hub-sub", wrap=True), vertical=True, spacing=2, hexpand=True, valign=CENTER)
        acts = self.acts(s)
        for a in acts:
            a.set_valign(CENTER)
        head = box(self.sign(s, 68), words, *acts, more, spacing=16, css=("raised", "hub-card", "sp-top"))
        left, right = box(self.focus_card(s), self.note_card(s), vertical=True, spacing=16, hexpand=True), box(self.task_card(s), self.week_one(s), vertical=True, spacing=16, hexpand=True)
        return box(head, self.things_card(s), box(left, right, spacing=16, homogeneous=True), self.options_card(s), vertical=True, spacing=16, css=("hub", "sp-page"))

    def change(self, page: bool = True, **what):
        s = self.store.get(self.at)
        if s is None:
            return
        for key, value in what.items():
            setattr(s, key, value)
        self.space = s
        self.save(s, page)
        if self.clock is not None and {"focus", "rest"} & set(what):
            self.say_keys()
            self.say_time()
        if "name" in what or "icon" in what:
            self.items()
            self.frame.choose(self.at)

    def delete(self):
        s = self.space
        self.confirm(f"Delete “{s.name}”?", "Its list of apps, its tasks and its notes are deleted. Your files, folders and apps stay where they are.", "Delete", lambda: self.gone(s))

    def gone(self, s):
        self.note = None
        self.store.remove(s.id)
        self.ask("space-changed")
        self.items()
        self.open_page("")
        self.toast(f"“{s.name}” was deleted", "Undo", lambda: (self.store.save(s), self.ask("space-changed"), self.items(), self.open_page(s.id)))

    # what opens with it
    def things_card(self, s) -> Gtk.Widget:
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=8, max_children_per_line=8, min_children_per_line=1, homogeneous=True, css_classes=["sp-things"])
        for kind, value in [("apps", a) for a in s.apps] + [("files", f) for f in s.files] + [("sites", u) for u in s.sites]:
            title, icon, there = self.thing(kind, value)
            image = Gtk.Image(gicon=icon, pixel_size=30)
            face = Gtk.Button(child=box(image, label(title, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=16, hexpand=True), spacing=10), css_classes=["flat", "sp-thing"], tooltip_text=value if there else f"{value} is not there any more", hexpand=True)
            if not there:
                face.add_css_class("dim")
            face.connect("clicked", lambda _b, kind=kind, value=value: self.open_thing(kind, value))
            off = button("window-close-symbolic", tip=f"Take {title} out of this space", css=("flat", "circular", "sp-off"), click=lambda kind=kind, value=value: self.change(**{kind: [x for x in getattr(self.space, kind) if x != value]}))
            off.set_valign(CENTER)
            flow.append(Gtk.FlowBoxChild(child=box(face, off, css=("sp-item",)), focusable=False))
        add = Gio.Menu()
        for text, action in (("Application…", "app.add-app"), ("Files…", "app.add-files"), ("Folder…", "app.add-folder"), ("Web page…", "app.add-site"), ("What is open now…", "app.add-open")):
            add.append(text, action)
        self.action("add-app", self.add_app)
        self.action("add-files", lambda: self.pick_open(self.add_files, "Files that open with this space", multiple=True))
        self.action("add-folder", lambda: self.pick_open(self.add_files, "A folder that opens with this space", folder=True))
        self.action("add-site", lambda: self.prompt("Add a web page", "", "Add", self.add_site, "Its address, such as wikipedia.org"))
        self.action("add-open", self.add_open)
        tail = Gtk.MenuButton(child=Adw.ButtonContent(icon_name="list-add-symbolic", label="Add"), menu_model=add, css_classes=["sp-add"], valign=CENTER)
        empty = label("Nothing yet. Add the apps, files and web pages you need for it.", "hub-under", wrap=True)
        return self.card("Opens with this space", flow if summary(s) != "Nothing in it yet" else empty, tail=tail)

    @staticmethod
    def thing(kind: str, value: str) -> tuple[str, Gio.Icon, bool]:
        if kind == "apps":
            info = find_app(value)
            return (info.get_display_name(), info.get_icon() or Gio.ThemedIcon.new("application-x-executable"), True) if info else (value.removesuffix(".desktop").rsplit(".", 1)[-1], Gio.ThemedIcon.new("application-x-executable"), False)
        if kind == "sites":
            return value.split("://", 1)[1].removeprefix("www.").rstrip("/"), Gio.ThemedIcon.new("text-html"), True
        path = Path(value)
        there = path.exists()
        return path.name or value, Gio.content_type_get_icon("inode/directory" if path.is_dir() or not path.suffix else Gio.content_type_guess(path.name, None)[0]), there

    def open_thing(self, kind: str, value: str):
        try:
            if kind == "apps":
                if info := find_app(value):
                    info.launch([], self.get_active_window().get_display().get_app_launch_context())
            else:
                Gio.AppInfo.launch_default_for_uri(value if kind == "sites" else Path(value).as_uri(), None)
        except GLib.Error as e:
            self.error("Couldn't open it", e)

    def add_files(self, paths_: list[Path]):
        have = self.space.files
        self.change(files=have + [str(p) for p in paths_ if str(p) not in have])

    def add_site(self, text: str):
        url = spaces.site(text)
        if not url:
            self.toast("That is not the address of a web page")
        elif url not in self.space.sites:
            self.change(sites=[*self.space.sites, url])

    def pick_apps(self, title: str, rows: list, chosen: set):
        """A list of applications to tick; what is ticked is added."""
        listbox, ticks = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, valign=START), {}
        search = Gtk.SearchEntry(placeholder_text="Search", hexpand=True)
        def one(ident, name, icon):
            tick = Gtk.CheckButton(active=ident in chosen, valign=CENTER)
            row = Adw.ActionRow(title=GLib.markup_escape_text(name), activatable_widget=tick)
            row.add_prefix(Gtk.Image(gicon=icon, pixel_size=28))
            row.add_suffix(tick)
            ticks[ident] = tick
            listbox.append(row)
        left = iter(rows)

        def some(n: int = 4) -> bool:
            """A few at a time: the window comes at once, and the rows below its edge while it moves."""
            for r in itertools.islice(left, n):
                one(*r)
            return len(ticks) < len(rows) and d.get_parent() is not None
        listbox.set_filter_func(lambda row: search.get_text().strip().casefold() in row.get_title().casefold())
        search.connect("search-changed", lambda *_: listbox.invalidate_filter())
        d = Adw.Dialog(title=title, content_width=440, content_height=min(600, 190 + 56 * len(rows)))

        def add():
            new = [i for i, t in ticks.items() if t.get_active() and i not in self.space.apps]
            d.close()
            if new:
                self.change(apps=self.space.apps + new)
        body = box(search, Gtk.ScrolledWindow(child=listbox, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER), button(label="Add", css=("suggested-action", "pill"), click=add), vertical=True, spacing=12, margin_top=6, margin_bottom=16, margin_start=16, margin_end=16)
        view = Adw.ToolbarView(content=body)
        view.add_top_bar(Adw.HeaderBar())
        d.set_child(view)
        some(9)
        d.present(self.get_active_window())
        GLib.timeout_add(16, some)

    def have(self) -> set[str]:
        """What belongs to the space already, by the names the applications have here."""
        return {info.get_id() for x in self.space.apps if (info := find_app(x))} | set(self.space.apps)

    def add_app(self):
        have = self.have()
        rows = [(a.get_id(), a.get_display_name(), a.get_icon() or Gio.ThemedIcon.new("application-x-executable")) for a in Gio.AppInfo.get_all()
                if a.should_show() and a.get_id() and a.get_id() not in have and a.get_id().lower() != f"{OWN}.desktop"]
        self.pick_apps("Add applications", sorted(rows, key=lambda r: r[1].casefold()), set())

    def add_open(self):
        """The applications that have a window now."""
        have = self.have()
        try:
            got = Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(*SHELL, "State", None, None, Gio.DBusCallFlags.NONE, 5000, None)
            windows = json.loads(got.unpack()[0])["windows"]
        except (GLib.Error, ValueError, KeyError) as e:
            self.error("Couldn't see what is open", e)
            return
        rows = {}
        for w in windows:
            info = find_app(w["app"]) if w["app"].lower() != OWN else None
            if info and info.get_id() not in have:
                rows[info.get_id()] = (info.get_id(), info.get_display_name(), info.get_icon() or Gio.ThemedIcon.new("application-x-executable"))
        if rows:
            self.pick_apps("Open now", list(rows.values()), set(rows))
        else:
            self.toast("Nothing else is open")

    # the timer
    def focus_card(self, s) -> Gtk.Widget:
        kind = forms.of(self.settings, "gauge")
        size = (300, 34) if kind in gauges.WIDE else (150, 150)

        def draw(cr, w, h, tokens, _paint):
            now = self.now["timer"]
            at = min(1, max(0, 1 - (now["until"] - time.time()) / (60 * max(1, now["minutes"])))) if now and now["space"] == s.id else 0
            gauges.KINDS[kind](cr, w, h, at, rgb(tokens["fg"]), rgb(self.hue(s.hue)), rgb(tokens["accent2"]))
        self.dial = Chart(self, *size, draw)
        self.dial.set_halign(FILL if kind in gauges.WIDE else CENTER)
        self.clock, self.what = label("", ("sp-clock", "tnum"), xalign=0.5), label("", "hub-under", xalign=0.5)
        self.keys = box(spacing=10, halign=CENTER)
        self.say_keys()
        self.say_time()
        return self.card("Focus", self.dial, self.clock, self.what, self.keys)

    def say_keys(self):
        t, s = self.now["timer"], self.space
        if t and t["space"] == s.id:
            keys = [button(label="Stop", css=("hub-act",), click=lambda: self.ask("space-stop"))]
        else:
            keys = [button(label=f"Focus {s.focus} min", css=("suggested-action", "hub-act"), click=lambda: self.ask(f"space-focus {s.id}")), button(label=f"Rest {s.rest} min", css=("hub-act",), click=lambda: self.ask(f"space-rest {s.id}"))]
        clear(self.keys)
        for k in keys:
            self.keys.append(k)

    def say_time(self):
        t, s = self.now["timer"], self.space
        mine = t if t and t["space"] == s.id else None
        left = max(0, round(mine["until"] - time.time())) if mine else s.focus * 60
        self.clock.set_label(f"{left // 60}:{left % 60:02d}")
        self.what.set_label(("Time to rest" if mine["kind"] == "rest" else "Keep going") if mine else f"Then {s.rest} minutes of rest")
        self.dial.queue_draw()

    # tasks
    def task_card(self, s) -> Gtk.Widget:
        rows, entry = box(vertical=True, spacing=2), Gtk.Entry(placeholder_text="Add a task", hexpand=True)
        left = label("", "hub-under")

        def fill():
            clear(rows)
            left.set_label(f"{self.space.left} to do" if self.space.left else "All done" if self.space.tasks else "")
            for i, task in sorted(enumerate(self.space.tasks), key=lambda it: it[1]["done"]):
                tick = Gtk.CheckButton(active=task["done"], valign=CENTER)
                tick.update_property([Gtk.AccessibleProperty.LABEL], [task["text"]])
                text = label(task["text"], ("dim", "struck") if task["done"] else (), wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, hexpand=True)
                tick.connect("toggled", lambda _t, i=i: keep([t | {"done": not t["done"]} if j == i else t for j, t in enumerate(self.space.tasks)]))
                off = button("user-trash-symbolic", tip="Delete this task", css=("flat", "circular", "sp-off"), click=lambda i=i: keep([t for j, t in enumerate(self.space.tasks) if j != i]))
                off.set_valign(CENTER)
                rows.append(box(tick, text, off, spacing=8, css=("sp-task",)))

        def keep(tasks):
            self.change(False, tasks=tasks)
            GLib.idle_add(lambda: fill() or False)        # the box that was pressed must live until its signal is over

        def add(*_):
            text = " ".join(entry.get_text().split())
            if text:
                entry.set_text("")
                keep([*self.space.tasks, {"text": text[:300], "done": False}])
        entry.connect("activate", add)
        fill()
        return self.card("Tasks", box(entry, button("list-add-symbolic", tip="Add this task", click=add), spacing=8), rows, tail=left)

    # notes
    def note_card(self, s) -> Gtk.Widget:
        self.note = Gtk.TextBuffer(text=s.note)
        self.note.connect("changed", lambda *_: self.write_soon())
        text = Gtk.TextView(buffer=self.note, wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=10, bottom_margin=10, left_margin=12, right_margin=12, css_classes=["sp-note"], accepts_tab=False)
        text.update_property([Gtk.AccessibleProperty.LABEL], [f"Notes about {s.name}"])
        return self.card("Notes", Gtk.ScrolledWindow(child=text, min_content_height=150, max_content_height=340, propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER, css_classes=["sp-paper"]))

    def write_soon(self):
        if self.tick:
            GLib.source_remove(self.tick)

        def write():
            self.tick = 0
            self.keep_note()
            return False
        self.tick = GLib.timeout_add(700, write)

    def keep_note(self):
        if self.tick:
            GLib.source_remove(self.tick)
            self.tick = 0
        if getattr(self, "note", None) is None or not self.at:
            return
        text = self.note.get_text(*self.note.get_bounds(), False)
        s = self.store.get(self.at)
        if s and s.note != text:
            s.note = text
            self.space = s
            self.store.save(s)

    def week_one(self, s) -> Gtk.Widget:
        days = spaces.week(s.id)
        chart = Chart(self, 260, 150, lambda cr, w, h, t, paint: self.draw_week(cr, w, h, t, paint, [(self.hue(s.hue), days)]))
        chart.set_hexpand(True)
        return self.card("Time this week", chart, tail=label(spaces.spoken(sum(m for _d, m in days)), "hub-under"))

    # options
    def options_card(self, s) -> Gtk.Widget:
        group = Adw.PreferencesGroup()

        def number(title, about, key, low, high):
            row = Adw.SpinRow(title=title, subtitle=about, adjustment=Gtk.Adjustment(value=getattr(s, key), lower=low, upper=high, step_increment=1, page_increment=5))
            row.connect("notify::value", lambda r, _p: self.change(False, **{key: int(r.get_value())}))
            group.add(row)
        quiet = Adw.SwitchRow(title="Quiet", subtitle="No notifications while you are in this space", active=s.quiet)
        quiet.connect("notify::active", lambda r, _p: self.change(False, quiet=r.get_active()))
        group.add(quiet)
        number("Workspace", "The one it opens on. Super and the number goes there", "desk", 1, max(1, self.settings.get("workspaces.count")))
        number("Focus", "Minutes", "focus", 1, 180)
        number("Rest", "Minutes", "rest", 1, 60)
        icons = Adw.ActionRow(title="Picture and colour")
        first = None
        for key, icon in spaces.ICONS.items():
            b = Gtk.ToggleButton(icon_name=icon, active=s.icon == key, group=first, css_classes=["flat", "circular"], valign=CENTER, tooltip_text=key.capitalize())
            first = first or b
            b.connect("toggled", lambda b, key=key: b.get_active() and GLib.idle_add(lambda: self.change(icon=key) or False))
            icons.add_suffix(b)
        for i in range(4):
            dot = Chart(self, 22, 22, lambda cr, w, h, t, paint, i=i: (paint(self.hue(i)), cr.arc(w / 2, h / 2, 9 if s.hue == i else 7, 0, 6.2832), cr.fill(), paint(t["fg"], 1.0 if s.hue == i else 0.0), cr.set_line_width(2), cr.arc(w / 2, h / 2, 10, 0, 6.2832), cr.stroke()))
            b = button(css=("flat", "circular"), tip=f"Colour {i + 1}", click=lambda i=i: self.change(hue=i))
            b.set_child(dot)
            b.set_valign(CENTER)
            icons.add_suffix(b)
        group.add(icons)
        return self.card("How it works", group)

    # -- a new one
    def create(self, kind: str = "work"):
        kind = kind if kind in spaces.KINDS else "work"
        entry, first, picked, typed = Gtk.Entry(text=spaces.KINDS[kind][0], activates_default=True), None, [kind], [False]
        entry.connect("changed", lambda *_: typed.__setitem__(0, entry.get_text() not in [k[0] for k in spaces.KINDS.values()]))
        chips = box(spacing=8, homogeneous=True)

        def pick(b, key):
            if b.get_active():
                picked[0] = key
                if not typed[0]:
                    entry.set_text(spaces.KINDS[key][0])
        for key, (title, _about, icon, *_rest) in spaces.KINDS.items():
            b = Gtk.ToggleButton(child=box(Gtk.Image(icon_name=spaces.ICONS[icon], pixel_size=22), label(title, "small", xalign=0.5), vertical=True, spacing=5), active=key == kind, group=first, css_classes=["sp-chip"])
            first = first or b
            b.connect("toggled", pick, key)
            chips.append(b)
        folder = Gtk.CheckButton(label="Make a folder for it in Documents", active=True)
        d = Adw.AlertDialog(heading="New space", body="It starts with a few apps that fit. You can change everything later.", extra_child=box(chips, entry, folder, vertical=True, spacing=14), close_response="cancel", default_response="go")
        d.add_response("cancel", "Cancel")
        d.add_response("go", "Create")
        d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        entry.connect("changed", lambda *_: d.set_response_enabled("go", bool(entry.get_text().strip())))
        d.connect("response", lambda _d, r: r == "go" and self.make(picked[0], entry.get_text(), folder.get_active()))
        d.present(self.get_active_window())

    def make(self, kind: str, name: str, with_folder: bool):
        name, folder = " ".join(name.split())[:40], None
        if with_folder:
            folder = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) or Path.home() / "Documents") / (name.replace("/", "-").lstrip(".") or "Space")
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                self.toast(f"The folder couldn't be made: {e.strerror}")
                folder = None
        web = Gio.AppInfo.get_default_for_type("x-scheme-handler/https", False)
        s = self.store.new(kind, name, self.settings.get("workspaces.count"), lambda a: (i := find_app(a)) and i.get_id(), web.get_id() if web else "org.ashrefos.Browser", folder)
        self.ask("space-changed")
        self.items()
        self.open_page(s.id)


def main() -> int:
    return Workspace().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
