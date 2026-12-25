"""The terminal's own settings: themes, colours, letters and behaviour. Every change is seen at once in all open terminals."""
from __future__ import annotations

import gi

gi.require_version("PangoCairo", "1.0")
from gi.repository import PangoCairo  # noqa: E402

from ..core import termstyle, theme  # noqa: E402
from ..core.ui import Adw, Gdk, GLib, Gtk, Pango, box, button, label  # noqa: E402

NAMES = ("Black", "Red", "Green", "Yellow", "Blue", "Magenta", "Cyan", "White")
MINE = ("terminal.text", "terminal.background", "terminal.cursor_colour", "terminal.palette")


def rgba(value: str, alpha: float = 1) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.parse(value)
    c.alpha = alpha
    return c


def hexed(c: Gdk.RGBA) -> str:
    return "#" + "".join(f"{round(v * 255):02x}" for v in (c.red, c.green, c.blue))


def monospace(widget) -> list[str]:
    """The families whose letters are all equally wide."""
    found = sorted({f.get_name() for f in widget.get_pango_context().list_families() if f.is_monospace() and "Emoji" not in f.get_name()}, key=str.casefold)
    return found if termstyle.FONT in found else [termstyle.FONT, *found]


class Sample(Gtk.DrawingArea):
    """A theme as it looks: a prompt, a few words, and its colours."""
    def __init__(self, colours):
        super().__init__(content_width=150, content_height=84, css_classes=["term-sample"])
        self.colours = colours
        self.set_draw_func(self.draw)

    def draw(self, _area, cr, w, h):
        c = self.colours()
        paint = lambda value: Gdk.cairo_set_source_rgba(cr, rgba(value))
        r = 10
        for x, y, a in ((w - r, r, -1), (w - r, h - r, 0), (r, h - r, 1), (r, r, 2)):
            cr.arc(x, y, r, a * 1.5707963, (a + 1) * 1.5707963)
        cr.close_path()
        paint(c["back"])
        cr.fill()
        layout = self.create_pango_layout("")
        layout.set_font_description(Pango.FontDescription(f"{termstyle.FONT} 9"))
        y = 10
        for line in ((("~ $ ", c["sixteen"][2]), ("ls", c["text"])), (("music ", c["sixteen"][4]), ("run.sh ", c["sixteen"][10]), ("a.txt", c["text"]))):
            x = 11
            for text, colour in line:
                layout.set_text(text, -1)
                paint(colour)
                cr.move_to(x, y)
                PangoCairo.show_layout(cr, layout)
                x += layout.get_pixel_size()[0]
            y += 17
        for n in range(1, 7):
            cr.arc(16 + (n - 1) * 16, h - 18, 5, 0, 6.2831853)
            paint(c["sixteen"][n])
            cr.fill()


class Preferences(Adw.PreferencesDialog):
    def __init__(self, app):
        super().__init__(title="Terminal settings", search_enabled=False, content_width=640, content_height=620)
        self.app, self.s, self.quiet = app, app.settings, False
        self.shows = []                          # what brings each control up to date
        self.colours_page()
        self.letters_page()
        self.behaviour_page()
        self.refresh()
        self.live = True
        self.s.on_change(lambda key, _v: self.live and key.startswith(("terminal.", "appearance.")) and self.refresh())
        self.connect("closed", lambda *_: setattr(self, "live", False))

    def now(self) -> dict:
        return termstyle.of(self.s.get, theme.of(self.s))

    def refresh(self):
        self.quiet = True
        for show in self.shows:
            show()
        self.quiet = False

    def put(self, key: str, value):
        if not self.quiet and self.s.get(key) != value:
            self.s.set(key, value)

    def page(self, title: str, icon: str) -> Adw.PreferencesPage:
        page = Adw.PreferencesPage(title=title, icon_name=icon)
        self.add(page)
        return page

    @staticmethod
    def group(page, title: str, about: str = "", suffix=None) -> Adw.PreferencesGroup:
        g = Adw.PreferencesGroup(title=title, description=about, header_suffix=suffix)
        page.add(g)
        return g

    # -- controls that follow one setting
    def switch(self, g, key: str, title: str, about: str = ""):
        row = Adw.SwitchRow(title=title, subtitle=about, subtitle_lines=0)
        row.connect("notify::active", lambda r, _p: self.put(key, r.get_active()))
        self.shows.append(lambda: row.set_active(self.s.get(key)))
        g.add(row)

    def number(self, g, key: str, title: str, low: float, high: float, step: float, about: str = "", digits: int = 0):
        row = Adw.SpinRow.new_with_range(low, high, step)
        row.set_title(title); row.set_subtitle(about); row.set_digits(digits)
        row.connect("notify::value", lambda r, _p: self.put(key, round(r.get_value(), 2) if digits else int(r.get_value())))
        self.shows.append(lambda: row.set_value(self.s.get(key)))
        g.add(row)

    def choice(self, g, key: str, title: str, options: list[tuple], about: str = ""):
        row = Adw.ComboRow(title=title, subtitle=about, model=Gtk.StringList.new([text for _v, text in options]))
        values = [v for v, _t in options]
        row.connect("notify::selected", lambda r, _p: r.get_selected() < len(values) and self.put(key, values[r.get_selected()]))
        self.shows.append(lambda: self.s.get(key) in values and row.set_selected(values.index(self.s.get(key))))
        g.add(row)
        return row

    def colour(self, tip: str, read, write) -> Gtk.ColorDialogButton:
        b = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(title=tip, with_alpha=False), tooltip_text=tip, valign=Gtk.Align.CENTER)
        b.connect("notify::rgba", lambda b, _p: not self.quiet and hexed(b.get_rgba()) != read() and write(hexed(b.get_rgba())))
        self.shows.append(lambda: b.set_rgba(rgba(read())))
        return b

    # -- pages
    def colours_page(self):
        page = self.page("Colours", "applications-graphics-symbolic")
        g = self.group(page, "Theme", "“Like the desktop” follows the template, and Day and Night.")
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=2, max_children_per_line=5, row_spacing=8, column_spacing=8)
        first = None
        for ident, name in [("system", "Like the desktop"), *((i, t[0]) for i, t in termstyle.THEMES.items())]:
            sample = Sample(lambda ident=ident: termstyle.of(self.s.get, theme.of(self.s), ident))
            b = Gtk.ToggleButton(child=box(sample, label(name, "small"), vertical=True, spacing=6), css_classes=["flat", "term-theme"], group=first, tooltip_text=name)
            first = first or b
            b.connect("clicked", lambda _b, ident=ident: self.choose(ident))
            self.shows.append(lambda b=b, ident=ident, sample=sample: (b.set_active(self.s.get("terminal.theme") == ident), sample.queue_draw()))
            flow.append(b)
        g.add(flow)

        self.back = button(label="Back to the theme", click=self.forget, css=("flat",))
        g = self.group(page, "Your own colours", "They go over the theme. Choosing another theme lets them go.", self.back)
        self.shows.append(lambda: self.back.set_sensitive(any(self.s.get(k) for k in MINE)))
        for key, part, title in (("terminal.text", "text", "Text"), ("terminal.background", "back", "Background"), ("terminal.cursor_colour", "cursor", "Cursor")):
            row = Adw.ActionRow(title=title)
            row.add_suffix(self.colour(title, lambda part=part: self.now()[part], lambda value, key=key: self.s.set(key, value)))
            g.add(row)
        grid = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True, margin_top=10, margin_bottom=10, margin_start=10, margin_end=10)
        for n in range(16):
            tip = ("Bright " if n > 7 else "") + (NAMES[n % 8].lower() if n > 7 else NAMES[n])
            b = self.colour(tip, lambda n=n: self.now()["sixteen"][n], lambda value, n=n: self.s.set("terminal.palette", {**self.s.get("terminal.palette"), str(n): value}))
            grid.attach(b, n % 8, n // 8, 1, 1)
        rows = Adw.ExpanderRow(title="The sixteen colours", subtitle="Programs ask for these by number: folders, errors, highlighted code")
        rows.add_row(Gtk.ListBoxRow(child=grid, activatable=False))
        g.add(rows)

        g = self.group(page, "Background")
        self.number(g, "terminal.opacity", "Opacity", 30, 100, 5, "In percent. Below 100 the desktop shows through")

    def choose(self, ident: str):
        self.forget()
        self.put("terminal.theme", ident)
        self.refresh()

    def forget(self):
        for key in MINE:
            self.put(key, type(self.s.get(key))())
        self.refresh()

    def letters_page(self):
        page = self.page("Text", "preferences-desktop-font-symbolic")
        g = self.group(page, "Letters")
        self.choice(g, "terminal.font", "Typeface", [(f, f) for f in monospace(self)], "Those with letters of equal width")
        self.number(g, "terminal.font_size", "Size", 6, 36, 1, "In points. Ctrl + and Ctrl - change it for one window")
        self.number(g, "terminal.line_height", "Line spacing", 1.0, 2.0, 0.05, digits=2)
        self.number(g, "terminal.letter_space", "Letter spacing", 1.0, 2.0, 0.05, digits=2)
        self.switch(g, "terminal.bold_bright", "Bold text in bright colours")
        g = self.group(page, "Cursor")
        self.choice(g, "terminal.cursor", "Shape", [("block", "Block"), ("line", "Line"), ("under", "Underline")])
        self.switch(g, "terminal.blink", "Blinking", "Keeps the computer drawing while nothing else happens")

    def behaviour_page(self):
        page = self.page("Behaviour", "preferences-system-symbolic")
        g = self.group(page, "Window")
        self.number(g, "terminal.padding", "Space around the text", 0, 40, 2, "In pixels")
        self.number(g, "terminal.columns", "Width of a new window", 40, 240, 5, "In letters")
        self.number(g, "terminal.rows", "Height of a new window", 10, 80, 1, "In lines")
        self.switch(g, "terminal.tabs", "Always show the tabs", "Otherwise only when there is more than one")
        self.switch(g, "terminal.scrollbar", "Scroll bar")
        g = self.group(page, "Output")
        self.choice(g, "terminal.lines", "Lines to keep", [(n, f"{n:,}".replace(",", " ") if n else "All of them") for n in termstyle.LINES], "What you can scroll back to")
        self.switch(g, "terminal.scroll_output", "Jump to the end when something is written")
        self.switch(g, "terminal.scroll_key", "Jump to the end when you type")
        g = self.group(page, "Habits")
        self.switch(g, "terminal.copy_select", "Copy what is selected at once")
        self.switch(g, "terminal.bell", "Sound of the bell")
        self.switch(g, "terminal.ask_close", "Ask before closing while a program runs")
        g = self.group(page, "")
        row = Adw.ButtonRow(title="Everything back to how it was", css_classes=["destructive-action"])
        row.connect("activated", lambda *_: self.reset())
        g.add(row)

    def reset(self):
        d = Adw.AlertDialog(heading="Undo all your changes?", body="Theme, colours, letters and behaviour of the terminal go back to how they came.", close_response="cancel", default_response="cancel")
        d.add_response("cancel", "Cancel"); d.add_response("reset", "Undo all")
        d.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda _d, r: r == "reset" and self.put_back())
        d.present(self)

    def put_back(self):
        from ..core.config import SCHEMA
        for key, opt in SCHEMA.items():
            if key.startswith("terminal."):
                self.put(key, type(opt.default)(opt.default))
        GLib.idle_add(lambda: self.refresh() and False)
