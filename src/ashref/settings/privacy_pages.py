"""Settings pages for what may interrupt, what applications may reach, and the snapshots of the system."""
from __future__ import annotations

import json
import time

from ..core import fileops, focus, guard, paths, sensors, snapshots, system
from ..core.ui import Adw, Gio, GLib, Gtk, box, button, find_app, label, run_async
from .widgets import Page, Rows, note

esc = GLib.markup_escape_text


def installed_apps() -> list[Gio.AppInfo]:
    return sorted((a for a in Gio.AppInfo.get_all() if a.should_show() and a.get_id()), key=lambda a: a.get_display_name().casefold())


def choose_apps(page: Page, title: str, about: str, chosen: list[str], done, apps=None):
    """A dialog with a list of applications to tick. `apps`: (id, name, icon) instead of the installed ones."""
    entries = apps if apps is not None else [(a.get_id(), a.get_display_name(), a.get_icon()) for a in installed_apps()]
    ticked = set(chosen)
    rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START)
    for ident, name, icon in entries:
        tick = Gtk.CheckButton(active=ident in ticked, valign=Gtk.Align.CENTER)
        tick.connect("toggled", lambda b, ident=ident: (ticked.add if b.get_active() else ticked.discard)(ident))
        row = Adw.ActionRow(title=esc(name), activatable_widget=tick)
        if icon:
            row.add_prefix(Gtk.Image(gicon=icon, pixel_size=28))
        row.add_suffix(tick)
        rows.append(row)
    if not entries:
        rows.append(Adw.ActionRow(title="No application has sent a message yet"))
    search = Gtk.SearchEntry(placeholder_text="Find an application")
    rows.set_filter_func(lambda r: search.get_text().casefold() in (r.get_title() or "").casefold())
    search.connect("search-changed", lambda *_: rows.invalidate_filter())
    box_ = box(label(about, "dim", wrap=True), search, Gtk.ScrolledWindow(child=rows, vexpand=True, min_content_height=340, hscrollbar_policy=Gtk.PolicyType.NEVER), vertical=True, spacing=12)
    d = Adw.AlertDialog(heading=title, extra_child=box_, content_width=480)
    d.add_response("cancel", "Cancel")
    d.add_response("ok", "Done")
    d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("ok")
    d.connect("response", lambda _d, r: r == "ok" and done([e[0] for e in entries if e[0] in ticked]))
    d.present(page.app.get_active_window())


class Notifications(Page):
    def build(self):
        s = self.settings
        g = self.group("Focus", "While you focus, messages wait quietly in the list (Super + N). Urgent ones always come through.")
        self.now = Adw.ActionRow()
        self.stop = button(label="End", click=lambda: focus.end(s))
        self.stop.set_valign(Gtk.Align.CENTER)
        self.now.add_suffix(self.stop)
        g.add(self.now)
        self.modes = {}
        for ident, (name, icon, about) in focus.MODES.items():
            row = Adw.ExpanderRow(title=name, subtitle=about)
            row.add_prefix(Gtk.Image(icon_name=icon))
            start = button(label="Start", tip=f"Start: {name}", click=lambda ident=ident: focus.begin(s, ident, s.get("focus.length")), css=("flat",))
            start.set_valign(Gtk.Align.CENTER)
            row.add_suffix(start)
            allow, pause = Adw.ActionRow(title="Messages that still appear"), Adw.ActionRow(title="Applications that wait", subtitle="")
            for r, change in ((allow, self.pick_allow), (pause, self.pick_pause)):
                b = button(label="Choose…", tip=f"{r.get_title()}: {name}", click=lambda ident=ident, change=change: change(ident))
                b.set_valign(Gtk.Align.CENTER)
                r.add_suffix(b)
                row.add_row(r)
            self.modes[ident] = allow, pause
            g.add(row)
        self.combo(g, "focus.length", "A focus lasts", [(m, t) for m, t in focus.LENGTHS], "You can end it at any time")
        self.switch(g, "focus.fullscreen", "Quiet in full screen", "Nothing pops up over a film, a game or a presentation")
        self.switch(g, "focus.summary", "Tell me what I missed", "One message at the end instead of many")
        self.plan = self.group("Timetable", "The focus starts and ends by itself at these times.", button("list-add-symbolic", label="Add", click=lambda: self.edit(None), css=("flat",)))
        self.plan_rows: list[Gtk.Widget] = []
        self.apps = self.group("Applications", "Silent: only in the list, never as a pop-up. Off: not at all.")
        self.app_rows: list[Gtk.Widget] = []
        s.on_change(lambda key, _v: key.startswith(("focus.", "notifications.")) and self.get_mapped() and self.shown())
        self.shown()

    def shown(self):
        s = self.settings
        on, mode = s.get("notifications.dnd"), focus.mode(s)
        self.now.set_title(f"{mode.name} is on" if on else "No focus is running")
        self.now.set_subtitle(focus.left(s) or "Until you end it" if on else "Start one here, in the Control Center or in the notification list")
        self.stop.set_visible(on)
        known = s.get("notifications.known")
        for ident, (allow, pause) in self.modes.items():
            m = focus.mode(s, ident)
            allow.set_subtitle(esc(", ".join(known.get(k, k) for k in m.allow) or "Only urgent ones"))
            names = [a.get_display_name() if (a := find_app(i)) else i.removesuffix(".desktop") for i in m.pause]
            pause.set_subtitle(esc(", ".join(names) or "None. Chosen applications are put away, and ask before they open."))
        for r in self.plan_rows:
            self.plan.remove(r)
        self.plan_rows = []
        for n, e in enumerate(s.get("focus.schedule")):
            try:
                row = Adw.ActionRow(title=f"{focus.MODES[e['mode']][0]}, {e['from']} to {e['to']}", subtitle=focus.words_of(e["days"]), activatable=True)
            except (KeyError, TypeError, IndexError):
                continue
            row.connect("activated", lambda _r, n=n: self.edit(n))
            on_ = Gtk.Switch(active=e.get("on", True), valign=Gtk.Align.CENTER)
            on_.connect("notify::active", lambda w, _p, n=n: self.change(n, on=w.get_active()))
            drop = button("user-trash-symbolic", tip="Delete", click=lambda n=n: self.change(n, None), css=("flat", "circular"))
            drop.set_valign(Gtk.Align.CENTER)
            row.add_suffix(drop)
            row.add_suffix(on_)
            self.plan.add(row)
            self.plan_rows.append(row)
        if not self.plan_rows:
            row = Adw.ActionRow(title="Nothing planned", subtitle="For example: Study, 18:00 to 20:00, Monday to Friday")
            self.plan.add(row)
            self.plan_rows.append(row)
        for r in self.app_rows:
            self.apps.remove(r)
        self.app_rows = []
        for key, name in sorted(known.items(), key=lambda kv: str(kv[1]).casefold()):
            row = Adw.ActionRow(title=esc(str(name)))
            app = find_app(key)
            row.add_prefix(Gtk.Image(gicon=app.get_icon(), pixel_size=28) if app and app.get_icon() else Gtk.Image(icon_name="application-x-executable-symbolic", pixel_size=22))
            bar, first = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER), None
            for value, text in focus.RULES.items():
                b = Gtk.ToggleButton(label=text, active=focus.rule(s, key) == value, group=first)
                first = first or b
                b.connect("toggled", lambda b, key=key, value=value: b.get_active() and focus.rule(s, key) != value and focus.set_rule(s, key, value))
                bar.append(b)
            row.add_suffix(bar)
            self.apps.add(row)
            self.app_rows.append(row)
        if not self.app_rows:
            row = Adw.ActionRow(title="No application has sent a message yet", subtitle="Each one appears here after its first message")
            self.apps.add(row)
            self.app_rows.append(row)

    def pick_allow(self, ident: str):
        known = self.settings.get("notifications.known")
        apps = [(k, str(n), a.get_icon() if (a := find_app(k)) else None) for k, n in sorted(known.items(), key=lambda kv: str(kv[1]).casefold())]
        choose_apps(self, "Messages that still appear", "Applications are listed here after their first message.", focus.mode(self.settings, ident).allow,
                    lambda ids: focus.change(self.settings, ident, allow=ids), apps)

    def pick_pause(self, ident: str):
        choose_apps(self, "Applications that wait", "Their windows are put away when the focus begins. Opening one asks you first.", focus.mode(self.settings, ident).pause,
                    lambda ids: focus.change(self.settings, ident, pause=ids))

    # -- the timetable
    def change(self, n: int, values: dict | None = None, **more):
        plan = self.settings.get("focus.schedule")
        if n >= len(plan):
            return
        if values is None and not more:
            plan.pop(n)
        else:
            plan[n] = {**plan[n], **(values or {}), **more}
        self.settings.set("focus.schedule", plan)

    def edit(self, n: int | None):
        plan = self.settings.get("focus.schedule")
        e = plan[n] if n is not None else {"mode": "study", "from": "18:00", "to": "20:00", "days": [0, 1, 2, 3, 4], "on": True}
        names = list(focus.MODES)
        what = Adw.ComboRow(title="Focus", model=Gtk.StringList.new([focus.MODES[m][0] for m in names]), selected=names.index(e["mode"]))
        start, stop = Adw.EntryRow(title="From", text=e["from"]), Adw.EntryRow(title="To", text=e["to"])
        days = box(spacing=4, halign=Gtk.Align.CENTER, homogeneous=True)
        ticks = []
        for i, d in enumerate(focus.DAYS):
            b = Gtk.ToggleButton(label=d, active=i in e["days"], css_classes=["small"])
            ticks.append(b)
            days.append(b)
        rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        for r in (what, start, stop):
            rows.append(r)
        d = Adw.AlertDialog(heading="Timetable", extra_child=box(rows, days, vertical=True, spacing=14), content_width=460)
        d.add_response("cancel", "Cancel")
        d.add_response("ok", "Save")
        d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)

        def check(*_):
            good = any(t.get_active() for t in ticks)
            for r in (start, stop):
                try:
                    focus.minutes_of(r.get_text())
                    r.remove_css_class("error")
                except ValueError:
                    r.add_css_class("error")
                    good = False
            d.set_response_enabled("ok", good)
        for w, sig in ((start, "changed"), (stop, "changed"), *((t, "toggled") for t in ticks)):
            w.connect(sig, check)
        check()

        def save(_d, r):
            if r != "ok":
                return
            entry = {"mode": names[what.get_selected()], "from": start.get_text().strip(), "to": stop.get_text().strip(), "days": [i for i, t in enumerate(ticks) if t.get_active()], "on": True}
            if n is None:
                self.settings.set("focus.schedule", [*self.settings.get("focus.schedule"), entry])
            else:
                self.change(n, entry)
        d.connect("response", save)
        d.present(self.app.get_active_window())


def ago(at: float) -> str:
    s = max(0, time.time() - at)
    if s < 90:
        return "just now"
    if s < 5400:
        return f"{round(s / 60)} minutes ago"
    day = time.strftime("%A, %H:%M", time.localtime(at)) if s < 6 * 86400 else time.strftime("%-d %B, %H:%M", time.localtime(at))
    return time.strftime("today, %H:%M", time.localtime(at)) if time.strftime("%F", time.localtime(at)) == time.strftime("%F") else day


class Privacy(Page):
    ICONS = {"camera": "camera-web-symbolic", "microphone": "audio-input-microphone-symbolic", "files": "folder-documents-symbolic", "internet": "network-workgroup-symbolic"}
    NAMES = {"camera": "Camera", "microphone": "Microphone", "files": "My files", "internet": "Internet"}

    def build(self):
        s = self.settings
        g = self.group("This computer", "Off means off for every application, also after a restart.")
        self.loading, self.timer = False, 0
        self.main = {}
        for what in ("camera", "microphone"):
            row = Adw.SwitchRow(title=self.NAMES[what], subtitle_lines=0)
            row.add_prefix(Gtk.Image(icon_name=self.ICONS[what]))
            row.connect("notify::active", self.switch_off, what)
            self.main[what] = row
            g.add(row)
        self.switch(g, "privacy.sign", "Show a sign in the bar", "A red sign while something uses the camera or the microphone")
        self.can = self.group("Who may use what", "Choose a permission to see and change it for every application.")
        self.cards = {}
        for what in guard.WHAT:
            row = Adw.ActionRow(title=self.NAMES[what], activatable=True)
            row.add_prefix(Gtk.Image(icon_name=self.ICONS[what]))
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _r, what=what: self.by_permission(what))
            self.cards[what] = row
            self.can.add(row)
        self.used = Rows(self.group("Recently used", "Which applications used the camera or the microphone in the last two weeks. Kept only on this computer.",
                                    button(label="Clear", tip="Clear the list", click=self.forget, css=("flat",))))
        self.switch(self.group(), "privacy.diary", "Remember who used them")
        self.list_group = self.group("Applications", "A change counts from the next start of the application.")
        self.find = Gtk.SearchEntry(placeholder_text="Find an application")
        self.find.connect("search-changed", lambda *_: self.filter())
        self.list_group.add(self.find)
        self.apps = Rows(self.list_group)
        g = self.group("Good to know")
        note(g, "How a limit works", "A limited application runs in a container that lacks what you switched off. It counts when the application is started from the desktop, not for a command in a terminal.", "dialog-information-symbolic")
        note(g, "What it is not", "It is no protection against software made to break out. Install only what you trust. The applications of Ashref OS are part of the system and are not listed.", "dialog-warning-symbolic")
        s.on_change(lambda key, _v: key == "privacy.apps" and self.get_mapped() and self.summaries())

    # -- reading
    def entries(self):
        out = []
        for a in installed_apps():
            ident = a.get_id()
            if guard.is_part_of_system(ident):
                continue
            source = guard.original(ident)
            if source is None:
                continue
            flat = guard.flatpak_id(source.read_text("utf-8", "replace"))
            out.append((ident, a.get_display_name(), a.get_icon(), guard.asks_for(flat) if flat else dict(guard.ALL)))
        return out

    def shown(self):
        self.known = self.entries()
        self.apps.set([self.app_row(*e) for e in self.known])
        self.filter()
        self.summaries()
        self.look()
        if not self.timer:
            self.timer = GLib.timeout_add_seconds(2, self.look)

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def look(self) -> bool:
        def work():
            return {w: (sensors.present(w), sensors.is_on(w)) for w in self.main}, sensors.Diary(paths.STATE / "privacy.json").entries, [w["name"] for w in sensors.watching()], [w["name"] for w in sensors.listening()]

        def got(result):
            state, diary, seen, heard = result
            self.loading = True
            for what, row in self.main.items():
                there, on = state[what]
                users = seen if what == "camera" else heard
                last = next((e for e in reversed(diary) if e["what"] == what), None)
                row.set_active(on)
                row.set_subtitle(esc(("" if there else "None is connected. ") + ("Off for every application" if not on else f"In use now by {', '.join(sorted(set(users)))}" if users else f"Last used by {last['name']}, {ago(last['to'])}" if last else "Not in use")))
            self.loading = False
            rows, had = [], set()
            for e in reversed(diary):
                if (e["what"], e["app"]) in had or len(rows) >= 12:
                    continue
                had.add((e["what"], e["app"]))
                times = sum(1 for o in diary if (o["what"], o["app"]) == (e["what"], e["app"]))
                rows.append((e["name"], f"{self.NAMES[e['what']]} · {ago(e['to'])} · {times} time{'' if times == 1 else 's'}", self.ICONS[e["what"]]))
            if rows != getattr(self, "was", None):
                self.was = rows
                out = []
                for name, words, icon in rows or [("Nothing yet", "", "object-select-symbolic")]:
                    r = Adw.ActionRow(title=esc(name), subtitle=esc(words))
                    r.add_prefix(Gtk.Image(icon_name=icon))
                    out.append(r)
                self.used.set(out)
        run_async(work, got, lambda e: None)
        return True

    def summaries(self):
        rules = {i: guard.rules_of(self.settings, i) for i, *_ in self.known}
        for what, row in self.cards.items():
            may = [n for i, n, _icon, asks in self.known if asks[what] not in (False, "none") and rules[i][what] not in (False, "none")]
            not_ = len(self.known) - len(may)
            row.set_subtitle(f"{len(may)} application{'' if len(may) == 1 else 's'} may" + (f", {not_} may not" if not_ else ""))
        for row in self.apps.rows:
            row.set_subtitle(self.words(rules[row.ident]))

    @staticmethod
    def words(rules: dict) -> str:
        off = [n for n, k in (("camera", "camera"), ("microphone", "microphone"), ("internet", "internet")) if not rules[k]]
        if rules["files"] != "all":
            off.append("files" if rules["files"] == "none" else "files except Downloads")
        return "No " + ", no ".join(off) if off else "Not limited"

    def filter(self):
        want = self.find.get_text().casefold()
        for row in self.apps.rows:
            row.set_visible(want in row.get_title().casefold())

    # -- changing
    def switch_off(self, row, _p, what):
        if self.loading:
            return
        on = row.get_active()
        self.run(lambda: system.ashrefd("SetSensor", "sb", what, on), what=f"The {what} wasn't switched", after=self.look)

    def allow(self, ident: str, what: str, value):
        now = self.settings.get("privacy.apps")
        rules = {**guard.rules_of(self.settings, ident), what: value}
        less = {k: v for k, v in rules.items() if v != guard.ALL[k]}
        if less:
            now[ident] = less
        else:
            now.pop(ident, None)
        self.settings.set("privacy.apps", now)
        self.run(lambda: guard.apply(self.settings, ident), what="The limit wasn't set")

    def control(self, ident: str, name: str, what: str, asks: dict) -> Gtk.Widget:
        value, free = guard.rules_of(self.settings, ident)[what], not guard.is_users_own(ident)
        if what == "files":
            keys = [k for k in guard.FILES if k == "none" or asks[what] == "all" or k == asks[what]]
            w = Gtk.DropDown.new_from_strings([guard.FILES[k] for k in keys])
            w.set_selected(keys.index(value) if value in keys else 0)
            w.connect("notify::selected", lambda w, _p: self.allow(ident, what, "all" if w.get_selected() == 0 else keys[w.get_selected()]))
            w.set_sensitive(free and asks[what] != "none")
        else:
            w = Gtk.Switch(active=value and asks[what], sensitive=free and asks[what])
            w.connect("notify::active", lambda w, _p: self.allow(ident, what, w.get_active()))
        w.set_valign(Gtk.Align.CENTER)
        w.update_property([Gtk.AccessibleProperty.LABEL], [f"{self.NAMES[what]}: {name}"])
        return w

    def app_row(self, ident, name, icon, asks):
        exp = Adw.ExpanderRow(title=esc(name))
        exp.ident = ident
        if icon:
            exp.add_prefix(Gtk.Image(gicon=icon, pixel_size=28))
        exp.filled = False

        own = guard.is_users_own(ident)

        def fill(*_):
            if not exp.filled:
                exp.filled = True
                for what in guard.WHAT:
                    r = Adw.ActionRow(title=self.NAMES[what], subtitle="Its menu entry was made by hand, so it can't be limited" if own else "" if asks[what] not in (False, "none") else "Its container has none anyway")
                    r.add_prefix(Gtk.Image(icon_name=self.ICONS[what]))
                    r.add_suffix(self.control(ident, name, what, asks))
                    exp.add_row(r)
        exp.connect("notify::expanded", fill)
        return exp

    def by_permission(self, what: str):
        rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START)
        for ident, name, icon, asks in self.known:
            r = Adw.ActionRow(title=esc(name))
            if icon:
                r.add_prefix(Gtk.Image(gicon=icon, pixel_size=28))
            r.add_suffix(self.control(ident, name, what, asks))
            rows.append(r)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box(rows, vertical=True, margin_top=6, margin_bottom=18, margin_start=18, margin_end=18), hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        d = Adw.Dialog(title=f"{self.NAMES[what]}: who may use it", content_width=520, content_height=600, child=view)
        d.connect("closed", lambda *_: self.shown())
        d.present(self.app.get_active_window())

    def forget(self):
        diary = sensors.Diary(paths.STATE / "privacy.json")
        diary.entries = []
        diary.save()
        self.look()


class Snapshots(Page):
    def build(self):
        self.state = self.group("Snapshots", "A snapshot keeps the programs and the system's settings as they are now. If an update or a change goes wrong, you go back to it. "
                                "One is made by itself before every update and before important changes.",
                                button("list-add-symbolic", label="Make one now", click=self.make, css=("flat",)))
        self.planned = Adw.ActionRow(title="The computer goes back at the next start")
        for text, run, css in (("Cancel", self.cancel, ()), ("Restart now", self.restart, ("suggested-action",))):
            b = button(label=text, click=run, css=css)
            b.set_valign(Gtk.Align.CENTER)
            self.planned.add_suffix(b)
        self.state.add(self.planned)
        self.busy = Adw.ActionRow(title="Making a snapshot…", subtitle="This can take a minute. You can go on working.")
        self.busy.add_prefix(Adw.Spinner())
        self.busy.set_visible(False)
        self.state.add(self.busy)
        self.rows = Rows(self.state)
        g = self.group("Good to know")
        self.space = note(g, "Space", "…", "drive-harddisk-symbolic")
        note(g, "Your files are not in it", "Documents, pictures and everything else in your home folder stay as they are when you go back. The Backup app keeps copies of those.", "folder-documents-symbolic")
        note(g, "It is no backup", "Programs, settings of the system and the boot files are in it. Databases, mail, containers and other data that programs keep in /var are not, nor are Flatpak applications.", "dialog-information-symbolic")
        note(g, "When the desktop does not start", "Choose \u201cRecovery\u201d in the start menu of the computer, then \u201cGo back to a snapshot\u201d.", "document-revert-symbolic")
        note(g, "It is on the same drive", "A snapshot does not help when the drive itself breaks.", "dialog-warning-symbolic")

    def shown(self):
        def got(text):
            data = json.loads(text)
            self.planned.set_visible(bool(data["planned"]))
            aim = next((s for s in data["all"] if s["id"] == data["planned"]), None)
            if aim:
                self.planned.set_subtitle(esc(f"To {self.when(aim)}"))
            rows = [self.row(s) for s in data["all"]]
            if not rows:
                rows = [Adw.ActionRow(title="The live system keeps no snapshots" if data["live"] else "No snapshot yet", subtitle="Install Ashref OS on a drive first" if data["live"] else "The first one is made before the next update, or make one now")]
            self.rows.set(rows)
            if data["all"]:
                run_async(lambda: system.ashrefd("SnapshotSize"), lambda n: self.space.set_subtitle(f"The snapshots use {fileops.human_size(int(n))}. Old automatic ones are deleted by themselves; yours stay until you delete them."), lambda e: None)
            else:
                self.space.set_subtitle("What does not change is not stored twice, so a snapshot is small at first and grows with later updates.")
        self.run(lambda: system.ashrefd("ListSnapshots"), got, "The snapshots can't be read")

    @staticmethod
    def when(s: dict) -> str:
        return time.strftime("%-d %B %Y, %H:%M", time.localtime(s["time"]))

    def row(self, s: dict) -> Gtk.Widget:
        r = Adw.ActionRow(title=esc(s["title"] or snapshots.KINDS.get(s["kind"], "Snapshot")), subtitle=esc(f"{self.when(s)} · Ashref OS {s['version']} · {s['packages']:,} packages"))
        r.add_prefix(Gtk.Image(icon_name={"update": "software-update-available-symbolic", "manual": "document-save-symbolic", "safety": "document-revert-symbolic"}.get(s["kind"], "preferences-system-symbolic")))
        for b in (button(label="Go back…", tip=f"Go back to {self.when(s)}", click=lambda: self.go_back(s)), button("user-trash-symbolic", tip="Delete this snapshot", click=lambda: self.delete(s), css=("flat", "circular"))):
            b.set_valign(Gtk.Align.CENTER)
            r.add_suffix(b)
        return r

    def make(self):
        entry = Adw.EntryRow(title="Name", text="")
        rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        rows.append(entry)
        d = Adw.AlertDialog(heading="Make a snapshot", body="For example: Everything works", extra_child=rows)
        d.add_response("cancel", "Cancel")
        d.add_response("ok", "Make it")
        d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("ok")

        def go(_d, r):
            if r == "ok":
                self.busy.set_visible(True)
                self.run(lambda: system.ashrefd("CreateSnapshot", "s", entry.get_text().strip()[:80]), what="The snapshot wasn't made", after=lambda: (self.busy.set_visible(False), self.shown()))
        d.connect("response", go)
        d.present(self.app.get_active_window())

    def go_back(self, s: dict):
        what = label("Comparing with the system of now…", "dim", wrap=True)
        too = Gtk.CheckButton(label="Also the look and settings of the desktop")
        d = Adw.AlertDialog(heading=f"Go back to {self.when(s)}?", body="The computer does it while it starts the next time. Your files are not touched. A snapshot of now is made first, so you can return.",
                            extra_child=box(what, too, vertical=True, spacing=12), content_width=480)
        d.add_response("cancel", "Cancel")
        d.add_response("later", "At the next start")
        d.add_response("now", "Restart now")
        d.set_response_appearance("now", Adw.ResponseAppearance.DESTRUCTIVE)

        def compared(text):
            c = json.loads(text)
            parts = [f"{len(c[k])} {words}" for k, words in (("changed", "packages get their version of then"), ("new", "packages installed since are removed"), ("gone", "removed packages come back"), ("settings", "system settings change back")) if c[k]]
            what.set_label("; ".join(parts).capitalize() + "." if parts else "Nothing in the system has changed since.")
            names = [n for k in ("new", "gone") for n in c[k]][:12] + [e[0] for e in c["changed"]][:12]
            what.set_tooltip_text("\n".join(names) or None)
        run_async(lambda: system.ashrefd("SnapshotChanges", "s", s["id"]), compared, lambda e: what.set_label("What would change could not be read."))

        def go(_d, r):
            if r == "cancel":
                return
            self.busy.set_visible(True)
            self.run(lambda: system.ashrefd("RestoreSnapshot", "sb", s["id"], too.get_active()), done=lambda _r: r == "now" and self.restart(), what="Going back wasn't prepared",
                     after=lambda: (self.busy.set_visible(False), self.shown()))
        d.connect("response", go)
        d.present(self.app.get_active_window())

    def restart(self):
        self.run(lambda: system.login1("Reboot"), what="The computer didn't restart")

    def cancel(self):
        self.run(lambda: system.ashrefd("CancelRestore"), what="It wasn't cancelled", after=self.shown)

    def delete(self, s: dict):
        d = Adw.AlertDialog(heading="Delete this snapshot?", body=f"{s['title'] or snapshots.KINDS.get(s['kind'], 'Snapshot')}, {self.when(s)}. You can't go back to it afterwards.")
        d.add_response("cancel", "Cancel")
        d.add_response("ok", "Delete")
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda _d, r: r == "ok" and self.run(lambda: system.ashrefd("DeleteSnapshot", "s", s["id"]), what="It wasn't deleted", after=self.shown))
        d.present(self.app.get_active_window())


PAGES = {"notifications": Notifications, "privacy": Privacy, "snapshots": Snapshots}
