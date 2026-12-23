"""Calendar: month view, events with repeats, stored as a standard iCalendar file that other programs can read."""
from __future__ import annotations

import calendar as pycal
import datetime as dt
import sys
from pathlib import Path

from ..core.calendar import REPEATS, Calendar as Store
from ..core.ui import Adw, Gio, GLib, Gtk, AshrefApp, Pango, box, button, label


class When(Adw.ActionRow):
    """A row to pick a date and, unless the event lasts all day, a time."""

    def __init__(self, title: str, value: dt.datetime):
        super().__init__(title=title, title_lines=1)       # the pickers are wide; a squeezed title would wrap letter by letter
        self.date = value.date()
        self.cal = Gtk.Calendar()
        self.cal.connect("day-selected", self.picked)
        self.pop = Gtk.Popover(child=self.cal)
        self.button = Gtk.MenuButton(popover=self.pop, valign=Gtk.Align.CENTER, css_classes=["flat"])
        self.hour = Gtk.SpinButton.new_with_range(0, 23, 1)
        self.minute = Gtk.SpinButton.new_with_range(0, 59, 5)
        for s, v in ((self.hour, value.hour), (self.minute, value.minute)):
            s.set_value(v); s.set_valign(Gtk.Align.CENTER); s.set_orientation(Gtk.Orientation.HORIZONTAL); s.set_width_chars(2)
            s.connect("output", lambda sp: sp.set_text(f"{int(sp.get_value()):02d}") or True)
        self.time = box(self.hour, label(":"), self.minute, spacing=4)
        self.add_suffix(self.button); self.add_suffix(self.time)
        self.cal.select_day(GLib.DateTime.new_local(self.date.year, self.date.month, self.date.day, 0, 0, 0))
        self.show_date()

    def picked(self, cal):
        d = cal.get_date()
        self.date = dt.date(d.get_year(), d.get_month(), d.get_day_of_month())
        self.show_date()
        self.pop.popdown()

    def show_date(self):
        self.button.set_label(self.date.strftime("%a %-d %b %Y"))

    def value(self, all_day: bool) -> dt.datetime:
        return dt.datetime.combine(self.date, dt.time() if all_day else dt.time(int(self.hour.get_value()), int(self.minute.get_value())))


class CalendarApp(AshrefApp):
    name = "Calendar"
    size = (1040, 700)

    def __init__(self):
        super().__init__(flags=Gio.ApplicationFlags.HANDLES_OPEN)

    def build(self):
        self.store = Store()
        self.day = dt.date.today()
        self.month = self.day.replace(day=1)
        self.title_label = label("", "title-2", hexpand=True)
        header = Adw.HeaderBar(show_title=False)
        header.pack_start(button(label="Today", click=lambda: self.go(dt.date.today())))
        header.pack_start(button("go-previous-symbolic", tip="Previous month", click=lambda: self.shift(-1)))
        header.pack_start(button("go-next-symbolic", tip="Next month", click=lambda: self.shift(1)))
        header.pack_start(self.title_label)
        menu = Gio.Menu()
        menu.append("Import events…", "app.import"); menu.append("Export calendar…", "app.export")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True, tooltip_text="Menu"))
        header.pack_end(button("list-add-symbolic", label="New event", click=lambda: self.edit(None), css=("suggested-action",)))
        self.grid = Gtk.Grid(row_homogeneous=True, column_homogeneous=True, hexpand=True, vexpand=True, row_spacing=2, column_spacing=2,
                             margin_start=10, margin_end=6, margin_bottom=10)
        first = pycal.firstweekday()
        names = box(homogeneous=True, margin_start=10, margin_end=6, margin_top=6, margin_bottom=4)
        for i in range(7):
            names.append(label(pycal.day_abbr[(first + i) % 7], ("dim", "small"), xalign=0.08))
        self.agenda_title = label("", "title-4")
        self.agenda = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START)
        self.agenda.connect("row-activated", lambda _l, row: self.edit(row.event, row.occurrence))
        self.agenda.set_placeholder(label("Nothing planned", "dim", xalign=0.5, margin_top=18, margin_bottom=18))
        side = box(self.agenda_title, Gtk.ScrolledWindow(child=self.agenda, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER),
                   vertical=True, spacing=10, margin_top=8, margin_start=8, margin_end=12, margin_bottom=10, width_request=280)
        content = box(box(names, self.grid, vertical=True, hexpand=True), Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), side)
        w = self.window(content, header)
        self.action("import", lambda: self.pick_open(lambda p: self.import_file(p[0]), "Import events", patterns=("ics",)))
        self.action("export", lambda: self.pick_save(self.export, "calendar.ics", "Export calendar"))
        self.action("new", lambda: self.edit(None), "<Control>n")
        if self.store.error:
            GLib.idle_add(lambda: self.error("Calendar problem", self.store.error) and False)
        self.render()
        return w

    def do_open(self, files, _n, _hint):
        self.activate()
        for f in files:
            if f.get_path():
                self.import_file(Path(f.get_path()))

    # -- navigation
    def shift(self, months: int):
        y, m = divmod(self.month.year * 12 + self.month.month - 1 + months, 12)
        self.month = dt.date(y, m + 1, 1)
        self.day = self.month if (self.day.year, self.day.month) != (y, m + 1) else self.day
        self.render()

    def go(self, day: dt.date):
        self.day, self.month = day, day.replace(day=1)
        self.render()

    def render(self):
        self.title_label.set_label(self.month.strftime("%B %Y"))
        while c := self.grid.get_first_child():
            self.grid.remove(c)
        weeks = pycal.Calendar(pycal.firstweekday()).monthdatescalendar(self.month.year, self.month.month)
        start, end = dt.datetime.combine(weeks[0][0], dt.time()), dt.datetime.combine(weeks[-1][-1] + dt.timedelta(days=1), dt.time())
        by_day: dict[dt.date, list] = {}
        for when, ev in self.store.between(start, end):
            by_day.setdefault(when.date(), []).append((when, ev))
        today = dt.date.today()
        for r, week in enumerate(weeks):
            for c, day in enumerate(week):
                num = label(str(day.day), "cal-num", xalign=0.5, halign=Gtk.Align.START)
                cell = box(num, vertical=True, spacing=2)
                events = by_day.get(day, [])
                for when, ev in events[:3]:
                    text = ev.title if ev.all_day else f"{when:%H:%M} {ev.title}"
                    cell.append(label(text, "cal-chip", ellipsize=Pango.EllipsizeMode.END))
                if len(events) > 3:
                    cell.append(label(f"+{len(events) - 3} more", ("dim", "small")))
                b = Gtk.Button(child=cell, css_classes=["cal-day", "flat"] + (["today"] if day == today else []) + (["picked"] if day == self.day else [])
                               + (["other"] if day.month != self.month.month else []))
                b.update_property([Gtk.AccessibleProperty.LABEL], [day.strftime("%A %-d %B") + (f", {len(events)} events" if events else "")])
                b.connect("clicked", lambda _b, day=day: self.pick(day))
                click = Gtk.GestureClick()
                click.connect("pressed", lambda g, n, _x, _y, day=day: n == 2 and self.edit(None, day=day))
                b.add_controller(click)
                self.grid.attach(b, c, r, 1, 1)
        self.agenda_title.set_label(self.day.strftime("%A, %-d %B"))
        while c := self.agenda.get_first_child():
            self.agenda.remove(c)
        for when, ev in by_day.get(self.day, []) if weeks[0][0] <= self.day <= weeks[-1][-1] else self.store.between(
                dt.datetime.combine(self.day, dt.time()), dt.datetime.combine(self.day + dt.timedelta(days=1), dt.time())):
            sub = "All day" if ev.all_day else f"{when:%H:%M} – {when + (ev.end - ev.start):%H:%M}"
            if ev.repeat:
                sub += f" · {REPEATS[ev.repeat].lower()}"
            row = Adw.ActionRow(title=GLib.markup_escape_text(ev.title), subtitle=GLib.markup_escape_text(sub + (f"\n{ev.notes}" if ev.notes else "")), activatable=True)
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.event, row.occurrence = ev, when
            self.agenda.append(row)

    def pick(self, day: dt.date):
        self.day = day
        if day.month != self.month.month:
            self.month = day.replace(day=1)
        self.render()

    # -- events
    def edit(self, event, occurrence=None, day: dt.date | None = None):
        day = day or self.day
        now = dt.datetime.now()
        start = event.start if event else dt.datetime.combine(day, dt.time((now.hour + 1) % 24))
        end = event.end if event else start + dt.timedelta(hours=1)
        title = Adw.EntryRow(title="Title", text=event.title if event else "")
        all_day = Adw.SwitchRow(title="All day", active=bool(event and event.all_day))
        r_start, r_end = When("Starts", start), When("Ends", end - dt.timedelta(days=1) if event and event.all_day and end > start else end)
        repeat = Adw.ComboRow(title="Repeat", model=Gtk.StringList.new(list(REPEATS.values())))
        repeat.set_selected(list(REPEATS).index(event.repeat if event else ""))
        notes = Adw.EntryRow(title="Notes", text=event.notes if event else "")
        all_day.connect("notify::active", lambda *_: [r.time.set_visible(not all_day.get_active()) for r in (r_start, r_end)])
        for r in (r_start, r_end):
            r.time.set_visible(not all_day.get_active())
        group = Adw.PreferencesGroup()
        for row in (title, all_day, r_start, r_end, repeat, notes):
            group.add(row)
        d = Adw.Dialog(title="Edit event" if event else "New event", content_width=580)
        head = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        save = button(label="Save", css=("suggested-action",))
        head.pack_start(button(label="Cancel", click=d.close)); head.pack_end(save)
        body = box(group, vertical=True, spacing=14, margin_top=8, margin_bottom=18, margin_start=18, margin_end=18)
        if event:
            body.append(button(label="Delete event", css=("destructive-action",), click=lambda: (self.store.remove(event.uid), d.close(), self.render(), self.toast("Event deleted"))))
        view = Adw.ToolbarView(content=body)
        view.add_top_bar(head)
        d.set_child(view)

        def commit():
            whole = all_day.get_active()
            s, e = r_start.value(whole), r_end.value(whole)
            if whole:
                e += dt.timedelta(days=1)  # iCalendar stores the end of an all-day event as the following day
            if not title.get_text().strip():
                return title.add_css_class("error")
            if e <= s:
                return self.toast("The event must end after it starts")
            try:
                self.store.put(title.get_text().strip(), s, e, whole, notes.get_text().strip(), list(REPEATS)[repeat.get_selected()], event.uid if event else None)
            except OSError as err:
                return self.error("Couldn't save the event", err)
            d.close()
            self.go(s.date())
        save.connect("clicked", lambda *_: commit())
        title.connect("entry-activated", lambda *_: commit())
        d.present(self.get_active_window())
        title.grab_focus()

    def import_file(self, path: Path):
        try:
            n = self.store.merge(path.read_bytes())
        except (OSError, ValueError) as e:
            return self.error(f"Couldn't import {path.name}", e)
        self.render()
        self.toast(f"Imported {n} event{'' if n == 1 else 's'}")

    def export(self, path: Path):
        try:
            path.write_bytes(self.store.dump())
        except OSError as e:
            return self.error("Couldn't export the calendar", e)
        self.toast(f"Exported to {path.name}")


def main() -> int:
    return CalendarApp().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
