"""Building blocks shared by the settings pages. Every row is bound to a real setting or a real system call."""
from __future__ import annotations

from typing import Callable

from ..core import system
from ..core.ui import Adw, GLib, Gtk, Pango, button, label, run_async


WIDE = 100_000        # no limit: whatever the window has


class Page(Adw.PreferencesPage):
    """One settings page. Subclasses fill it in `build` and may refresh it in `shown`."""

    def __init__(self, app):
        super().__init__()
        self.app, self.settings = app, app.settings
        self.build()
        self.widen()

    def widen(self):
        """libadwaita keeps its pages to 600 pixels and offers no property for more. Here a page fills the window it is in."""
        queue = [self]
        while queue:
            w = queue.pop(0)
            if isinstance(w, Adw.Clamp):
                w.set_maximum_size(WIDE)
                w.set_tightening_threshold(WIDE)
                return
            child = w.get_first_child()
            while child:
                queue.append(child)
                child = child.get_next_sibling()

    def build(self):
        raise NotImplementedError

    def shown(self):
        """Called every time the page becomes visible."""

    def hidden(self):
        """Called when another page is shown; stop timers here."""

    def group(self, title: str = "", description: str = "", suffix: Gtk.Widget | None = None) -> Adw.PreferencesGroup:
        g = Adw.PreferencesGroup(title=title, description=description)
        if suffix:
            g.set_header_suffix(suffix)
        self.add(g)
        return g

    # -- rows bound to a key in the settings file
    def switch(self, group, key: str, title: str, subtitle: str = "") -> Adw.SwitchRow:
        row = Adw.SwitchRow(title=title, subtitle=subtitle, active=bool(self.settings.get(key)))
        row.connect("notify::active", lambda r, _p: r.get_active() != self.settings.get(key) and self.settings.set(key, r.get_active()))
        group.add(row)
        return row

    def choice(self, group, key: str, title: str, options: list[tuple[object, str]], subtitle: str = "") -> Adw.ActionRow:
        """A few short choices, all visible side by side."""
        bar = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
        first = None
        for value, text in options:
            b = Gtk.ToggleButton(label=text, active=self.settings.get(key) == value, group=first)
            first = first or b
            b.connect("toggled", lambda b, value=value: b.get_active() and self.settings.set(key, value))
            bar.append(b)
        row = Adw.ActionRow(title=title, subtitle=subtitle)
        row.add_suffix(bar)
        group.add(row)
        return row

    def spin(self, group, key: str, title: str, lo: float, hi: float, step: float = 1, subtitle: str = "", digits: int = 0) -> Adw.SpinRow:
        row = Adw.SpinRow.new_with_range(lo, hi, step)
        row.set_title(title); row.set_subtitle(subtitle); row.set_digits(digits); row.set_value(self.settings.get(key))
        row.connect("notify::value", lambda r, _p: self.settings.set(key, round(r.get_value(), digits) if digits else int(r.get_value())))
        group.add(row)
        return row

    def combo(self, group, key: str, title: str, choices: list[tuple[object, str]], subtitle: str = "") -> Adw.ComboRow:
        row = choice_row(title, [text for _v, text in choices], subtitle)
        values = [v for v, _t in choices]
        current = self.settings.get(key)
        row.set_selected(values.index(current) if current in values else 0)
        row.connect("notify::selected", lambda r, _p: values[r.get_selected()] != self.settings.get(key) and self.settings.set(key, values[r.get_selected()]))
        group.add(row)
        return row

    def slider(self, group, title: str, lo: float, hi: float, step: float, value: float, changed: Callable[[float], None], subtitle: str = "",
               marks: dict[float, str] | None = None) -> tuple[Adw.ActionRow, Gtk.Scale]:
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
        scale.set_value(value); scale.set_size_request(260, -1); scale.set_valign(Gtk.Align.CENTER); scale.set_draw_value(False)
        for at, text in (marks or {}).items():
            scale.add_mark(at, Gtk.PositionType.BOTTOM, text)
        scale.connect("value-changed", lambda s: changed(s.get_value()))
        row = Adw.ActionRow(title=title, subtitle=subtitle)
        row.add_suffix(scale)
        row.set_activatable_widget(scale)
        group.add(row)
        return row, scale

    # -- work that talks to the system
    def run(self, work: Callable, done: Callable | None = None, what: str = "That didn't work", after: Callable | None = None):
        """Run a system call off the main thread; show a dialog if it fails. `after` runs in both cases."""
        def ok(result):
            if done:
                done(result)
            if after:
                after()
        def bad(e):
            if "wasn't authorized" not in str(e):
                self.app.error(what, e)
            if after:
                after()
        run_async(work, ok, bad)


def whole(row, listed: bool) -> Gtk.SignalListItemFactory:
    """Shows longer choices than libadwaita does, in the list with a mark at the one in use."""
    f = Gtk.SignalListItemFactory()

    def bind(_f, item):
        text = item.get_item().get_string()
        words = Gtk.Label(label=text, xalign=0 if listed else 1, hexpand=True, ellipsize=Pango.EllipsizeMode.END, max_width_chars=34, width_chars=min(len(text), 28) if listed else -1)
        if listed:
            b = Gtk.Box(spacing=12)
            b.append(words)
            b.append(Gtk.Image(icon_name="object-select-symbolic", opacity=float(item.get_position() == row.get_selected())))
            words = b
        item.set_child(words)
    f.connect("bind", bind)
    f.connect("unbind", lambda _f, item: item.set_child(None))
    return f


def choice_row(title: str, texts: list[str], subtitle: str = "") -> Adw.ComboRow:
    row = Adw.ComboRow(title=title, subtitle=subtitle, model=Gtk.StringList.new(texts))
    if max(map(len, texts), default=0) > 20:             # libadwaita cuts off what is longer
        row.set_factory(whole(row, False))
        row.set_list_factory(whole(row, True))
    return row


def info(group, title: str, value: str, copyable: bool = True) -> Adw.ActionRow:
    row = Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(str(value)), css_classes=["property"], subtitle_selectable=copyable)
    group.add(row)
    return row


def action(group, title: str, subtitle: str, text: str, run: Callable, css: tuple = (), icon: str | None = None) -> tuple[Adw.ActionRow, Gtk.Button]:
    row = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle))
    b = button(icon, label=text, click=run, css=css)
    b.set_valign(Gtk.Align.CENTER)
    row.add_suffix(b)
    group.add(row)
    return row, b


def note(group, title: str, subtitle: str = "", icon: str | None = None) -> Adw.ActionRow:
    row = Adw.ActionRow(title=GLib.markup_escape_text(title), subtitle=GLib.markup_escape_text(subtitle))
    if icon:
        row.add_prefix(Gtk.Image(icon_name=icon))
    group.add(row)
    return row


class Rows:
    """Keeps the dynamic rows of a group so they can be replaced when the data changes."""

    def __init__(self, group: Adw.PreferencesGroup):
        self.group, self.rows = group, []

    def set(self, rows: list[Gtk.Widget]):
        for r in self.rows:
            self.group.remove(r)
        self.rows = list(rows)
        for r in rows:
            self.group.add(r)


def duration_choices(values: list[int]) -> list[tuple[int, str]]:
    def text(s):
        if s == 0:
            return "Never"
        if s < 60:
            return f"{s} seconds"
        m = s // 60
        return f"{m} minute{'' if m == 1 else 's'}" if m < 60 else f"{m // 60} hour{'' if m == 60 else 's'}"
    return [(v, text(v)) for v in values]


def secret_entry(placeholder: str = "") -> Gtk.PasswordEntry:
    return Gtk.PasswordEntry(show_peek_icon=True, placeholder_text=placeholder, hexpand=True, valign=Gtk.Align.CENTER)


__all__ = ["Page", "Rows", "action", "choice_row", "duration_choices", "info", "note", "secret_entry", "system", "label"]
