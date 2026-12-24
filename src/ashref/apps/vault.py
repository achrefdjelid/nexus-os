"""Vault: passwords and API keys, encrypted on this computer (ashref.core.vault does the work)."""
from __future__ import annotations

import csv
import datetime as dt
import shutil
import sys
import time
from pathlib import Path

import gi
gi.require_version("Secret", "1")
from gi.repository import Secret  # noqa: E402

from ..core import phone, vault  # noqa: E402
from ..core.ui import Adw, AshrefApp, Gdk, Gio, GLib, Gtk, Pango, box, button, clear, label, run_async  # noqa: E402

QUIET = 300                 # seconds without a touch until the vault closes, when it asks every time
WIPE = 30                   # seconds a copied secret stays on the clipboard
SCHEMA = Secret.Schema.new("org.ashrefos.Vault", Secret.SchemaFlags.NONE, {"for": Secret.SchemaAttributeType.STRING})
ICONS = {"login": "dialog-password-symbolic", "key": "ashref-key-symbolic"}


def now() -> float:
    """Seconds, with the time asleep: time.monotonic() stands still then."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class Vault(AshrefApp):
    name = "Vault"
    size = (960, 660)

    def build(self):
        self.vault, self.chosen, self.kind, self.touched, self.copied, self.wiper = vault.Vault(), "", "", now(), None, 0
        self.drafts, self.aside = {}, []             # what open dialogs hold unsaved; the ids of what the automatic lock put aside
        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.pages.add_named(self.door(), "door")
        self.pages.add_named(self.inside(), "inside")
        w = self.window(self.pages)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda *_: self.touch())
        move = Gtk.EventControllerMotion()
        move.connect("motion", lambda *_: self.touch())
        w.add_controller(keys)
        w.add_controller(move)
        GLib.timeout_add_seconds(5, self.watch)
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self.bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep", "/org/freedesktop/login1", None, 0, lambda *_: self.lock_by_itself())
        except GLib.Error as e:
            self.log.info("the vault won't hear of the computer going to sleep: %s", e.message)
        self.action("new", lambda: self.vault.is_open and self.edit(None), "<Control>n")
        self.action("find", lambda: self.search.grab_focus(), "<Control>f")
        self.action("lock", self.lock, "<Control>l")
        for name, run in (("import", self.bring_csv), ("backup", self.backup), ("restore", self.restore), ("password", self.new_password), ("ask", self.change_asking)):
            self.action(name, run)
        self.knock()
        return w

    # ------------------------------------------------------------------------------------------- the door
    def door(self) -> Gtk.Widget:
        self.d_title, self.d_text = label("", "title-1", wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER), label("", "dim", wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER, max_width_chars=52)
        self.d_one, self.d_two = Adw.PasswordEntryRow(title="Password"), Adw.PasswordEntryRow(title="The same again")
        self.d_stay = Adw.SwitchRow(title="Stay open until I sign out", subtitle="Off, it asks every time, and after five quiet minutes")
        group = Adw.PreferencesGroup()
        for r in (self.d_one, self.d_two, self.d_stay):
            group.add(r)
        self.d_meter = label("", ("small", "dim"), xalign=0.5)
        self.d_wrong = label("", ("small", "error"), xalign=0.5, wrap=True)
        self.d_go = button(label="Open", css=("suggested-action", "pill"), click=self.enter)
        self.d_go.set_halign(Gtk.Align.CENTER)
        self.d_over = button(label="Forgotten?", css=("flat",), click=self.forgotten)
        self.d_over.set_halign(Gtk.Align.CENTER)
        self.d_one.connect("entry-activated", lambda *_: self.d_two.grab_focus() if self.d_two.get_visible() else self.enter())
        self.d_two.connect("entry-activated", lambda *_: self.enter())
        self.d_one.connect("changed", self.measure)
        col = box(Gtk.Image(icon_name="org.ashrefos.Vault", pixel_size=96), self.d_title, self.d_text, group, self.d_meter, self.d_wrong, self.d_go, self.d_over,
                  vertical=True, spacing=12, valign=Gtk.Align.CENTER, margin_top=12, margin_bottom=30, margin_start=24, margin_end=24)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=Adw.Clamp(child=col, maximum_size=440), hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar(show_title=False))
        return view

    def knock(self):
        """Show the door; it opens by itself when the session still holds the key."""
        new = not self.vault.exists()
        self.d_title.set_label("Make your vault" if new else "Your vault is locked")
        self.d_text.set_label("It keeps passwords and API keys, encrypted, on this computer only. Choose a password you won't forget: without it nobody can open the vault, not even you."
                              if new else "Enter the password of the vault.")
        self.d_two.set_visible(new)
        self.d_meter.set_visible(new)
        self.d_over.set_visible(not new)
        self.d_go.set_label("Make the vault" if new else "Open")
        self.d_stay.set_active(self.settings.get("vault.stay"))
        for w in (self.d_one, self.d_two):
            w.set_text("")
        self.d_wrong.set_label("")
        self.pages.set_visible_child_name("door")
        self.d_one.grab_focus()
        if not new and self.settings.get("vault.stay"):
            Secret.password_lookup(SCHEMA, {"for": "vault"}, None, self.key_found)

    def key_found(self, _source, result):
        try:
            key = Secret.password_lookup_finish(result)
            if key and not self.vault.is_open:
                self.vault.unlock_with(bytes.fromhex(key))
                self.opened()
        except (GLib.Error, ValueError, vault.Damaged) as e:
            self.log.info("the session has no key for the vault: %s", e)

    def measure(self, *_):
        text = self.d_one.get_text()
        self.d_meter.set_label(f"{vault.WORDS[vault.strength(text)]} password" if text else "")

    def enter(self):
        one, new = self.d_one.get_text(), not self.vault.exists()
        problem = "" if not new else f"Use at least {vault.SHORTEST} characters." if len(one) < vault.SHORTEST else "The two are not the same." if one != self.d_two.get_text() else ""
        if problem or not one:
            self.d_wrong.set_label(problem)
            return
        self.d_go.set_sensitive(False)
        self.d_wrong.set_label("")
        self.settings.set("vault.stay", self.d_stay.get_active())

        def done(_r=None):
            self.d_go.set_sensitive(True)
            self.remember()
            self.opened()

        def failed(e):
            self.d_go.set_sensitive(True)
            self.d_wrong.set_label(str(e))
            self.d_one.grab_focus()
        run_async(lambda: (self.vault.create if new else self.vault.unlock)(one), done, failed)      # half a second of work, on purpose

    def remember(self):
        """The random key goes into the session's own key ring, which lives in memory only and ends with the session."""
        if self.settings.get("vault.stay") and self.vault.is_open:
            Secret.password_store(SCHEMA, {"for": "vault"}, Secret.COLLECTION_SESSION, "Ashref OS vault", self.vault.key.hex(), None, self.stored)
        else:
            Secret.password_clear(SCHEMA, {"for": "vault"}, None, None)

    def stored(self, _source, result):
        try:
            Secret.password_store_finish(result)
        except GLib.Error as e:
            self.log.info("the vault will ask again: %s", e.message)

    def opened(self):
        for w in (self.d_one, self.d_two):
            w.set_text("")
        self.touched = now()
        self.search.set_text("")
        self.pages.set_visible_child_name("inside")
        run_async(phone.keep_secrets, failed=lambda e: self.log.warning("the phone link may share copied passwords: %s", e))
        aside, self.aside = self.aside, []
        self.reload(aside[-1] if aside else "")
        if aside:
            self.toast("What you hadn't saved when the vault locked itself is here as “Not saved: …”")

    def lock(self):
        if self.vault.is_open:
            self.vault.lock()
            Secret.password_clear(SCHEMA, {"for": "vault"}, None, None)
            for d in list(getattr(self.get_active_window(), "get_dialogs", lambda: [])() or []):
                d.force_close()
            self.drafts.clear()
            self.show_entry(None)
            clear(self.list)
            self.knock()

    def lock_by_itself(self):
        """Nobody asked for this lock, so what is typed in an open dialog goes into the vault first, as an entry of its own."""
        if not self.vault.is_open or self.settings.get("vault.stay"):
            return
        for d, draft in list(self.drafts.items()):
            try:
                if e := draft():
                    self.aside.append(self.vault.put(e | {"title": f"Not saved: {e['title'] or 'without a name'}"})["id"])
            except (OSError, ValueError, vault.Wrong) as x:
                self.log.warning("the vault stays open, because an unsaved entry can't be kept: %s", x)
                return
            self.drafts.pop(d, None)
        self.lock()

    def touch(self, *_):
        if now() - self.touched > QUIET:                    # the first touch after waking up can come before watch()
            self.lock_by_itself()
        self.touched = now()
        return False

    def watch(self):
        if now() - self.touched > QUIET:
            self.lock_by_itself()
        return True

    def forgotten(self):
        self.confirm("Start over with an empty vault?", "A forgotten password can't be brought back, and nobody can open the vault without it. Starting over puts the old vault into the trash, where you still find it if the password comes back to you.",
                     "Start over", self.start_over)

    def start_over(self):
        try:
            Gio.File.new_for_path(str(self.vault.path)).trash(None)
        except GLib.Error as e:
            self.error("The old vault couldn't be put into the trash", e)
        Secret.password_clear(SCHEMA, {"for": "vault"}, None, None)
        self.knock()

    # ------------------------------------------------------------------------------------------- inside
    def inside(self) -> Gtk.Widget:
        self.search = Gtk.SearchEntry(placeholder_text="Search the vault", hexpand=True)
        self.search.connect("search-changed", lambda *_: self.reload())
        self.list = Gtk.ListBox(css_classes=["navigation-sidebar"], vexpand=True)
        self.list.connect("row-selected", lambda _l, r: r and self.show_entry(r.entry))
        self.list.set_placeholder(label("Nothing here", "dim", xalign=0.5, margin_top=30))
        kinds, first = box(css=("linked",), homogeneous=True, margin_start=10, margin_end=10), None
        for key, text in (("", "All"), ("login", "Passwords"), ("key", "API keys")):
            t = Gtk.ToggleButton(label=text, active=not key, group=first)
            first = first or t
            t.connect("toggled", lambda b, k=key: b.get_active() and self.show_kind(k))
            kinds.append(t)
        menu = Gio.Menu()
        for entries in ((("Import from a browser…", "import"),), (("Save a backup…", "backup"), ("Bring back a backup…", "restore")), (("Change the password…", "password"), ("When to ask for the password…", "ask"))):
            part = Gio.Menu()
            for text, action in entries:
                part.append(text, f"app.{action}")
            menu.append_section(None, part)
        head = Adw.HeaderBar(show_title=False)
        head.pack_start(button("list-add-symbolic", tip="New entry (Ctrl+N)", click=lambda: self.edit(None)))
        head.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, tooltip_text="More", primary=True))
        head.pack_end(button("changes-prevent-symbolic", tip="Lock (Ctrl+L)", click=self.lock))
        side = Adw.ToolbarView(content=box(box(self.search, margin_start=10, margin_end=10, margin_bottom=8), kinds,
                                           Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, margin_top=6), vertical=True), css_classes=["rail-pane"])
        side.add_top_bar(head)
        self.right = Gtk.Stack()
        empty = Adw.StatusPage(icon_name="org.ashrefos.Vault", title="Everything in one safe place", description="Add a password or an API key, or bring the list your browser has saved.")
        both = box(button(label="New entry", click=lambda: self.edit(None), css=("pill", "suggested-action")), button(label="Import from a browser", click=self.bring_csv, css=("pill",)), spacing=10, halign=Gtk.Align.CENTER)
        empty.set_child(both)
        self.right.add_named(empty, "empty")
        self.page = box(vertical=True, spacing=18, margin_top=10, margin_bottom=30, margin_start=24, margin_end=24)
        self.right.add_named(Gtk.ScrolledWindow(child=Adw.Clamp(child=self.page, maximum_size=620), hscrollbar_policy=Gtk.PolicyType.NEVER), "entry")
        main = Adw.ToolbarView(content=self.right)
        main.add_top_bar(Adw.HeaderBar(show_title=False))
        return Adw.NavigationSplitView(sidebar=Adw.NavigationPage(child=side, title="Vault"), content=Adw.NavigationPage(child=main, title="Entry"), min_sidebar_width=280, max_sidebar_width=330)

    def show_kind(self, kind: str):
        self.kind = kind
        if self.vault.is_open:
            self.reload()

    def reload(self, choose: str = ""):
        chosen, weak = choose or self.chosen, self.vault.weak()
        clear(self.list)
        found = self.vault.find(self.search.get_text().strip(), self.kind)
        pick = None
        for e in found:
            under = box(label(e["user"] or vault.host(e["site"]) or vault.KINDS[e["kind"]][0], ("dim", "small"), ellipsize=Pango.EllipsizeMode.END, hexpand=True), spacing=6)
            if e["id"] in weak:
                under.append(Gtk.Image(icon_name="dialog-warning-symbolic", pixel_size=12, tooltip_text=weak[e["id"]], css_classes=["warning"]))
            row = Gtk.ListBoxRow(child=box(Gtk.Image(icon_name=ICONS[e["kind"]], pixel_size=18), box(label(e["title"], "heading", ellipsize=Pango.EllipsizeMode.END), under, vertical=True, spacing=1), spacing=12, margin_top=5, margin_bottom=5))
            row.entry = e
            self.list.append(row)
            if e["id"] == chosen:
                pick = row
        pick = pick or self.list.get_row_at_index(0)
        if pick is not None and found:
            self.list.select_row(pick)
        else:
            self.show_entry(None)

    def show_entry(self, e: dict | None):
        self.chosen = e["id"] if e else ""
        clear(self.page)
        self.right.set_visible_child_name("entry" if e else "empty")
        if not e:
            return
        what = vault.KINDS[e["kind"]][0]
        self.page.append(box(Gtk.Image(icon_name=ICONS[e["kind"]], pixel_size=30, css_classes=["accent"]),
                             box(label(e["title"], "title-2", wrap=True), label(f"{what} · changed {dt.datetime.fromtimestamp(e['changed']).strftime('%-d %B %Y')}", ("dim", "small")), vertical=True, spacing=2, hexpand=True),
                             button("document-edit-symbolic", tip="Change", click=lambda: self.edit(e)), button("user-trash-symbolic", tip="Delete", click=lambda: self.delete(e)), spacing=12, valign=Gtk.Align.CENTER))
        g = Adw.PreferencesGroup()
        if e["user"]:
            g.add(self.line("User name", e["user"], copy=("User name", False)))
        if e["secret"]:
            g.add(self.hidden(what, e["secret"]))
        if e["site"]:
            r = self.line("Service" if e["kind"] == "key" else "Website", e["site"], copy=("Address", False))
            if "." in e["site"] and " " not in e["site"]:
                r.add_suffix(button("web-browser-symbolic", tip="Open", css=("flat",), click=lambda: self.visit(e["site"])))
            g.add(r)
        self.page.append(g)
        if why := self.vault.weak().get(e["id"]):
            hint = Adw.PreferencesGroup()
            r = Adw.ActionRow(title=why, subtitle="Change it on the website first, then here.")
            r.add_prefix(Gtk.Image(icon_name="dialog-warning-symbolic", css_classes=["warning"]))
            hint.add(r)
            self.page.append(hint)
        if e["note"]:
            n = Adw.PreferencesGroup(title="Note")
            n.add(Adw.ActionRow(title=GLib.markup_escape_text(e["note"]), title_selectable=True))
            self.page.append(n)

    def line(self, title: str, text: str, copy: tuple[str, bool] | None = None) -> Adw.ActionRow:
        r = Adw.ActionRow(title=title, subtitle=GLib.markup_escape_text(text), css_classes=["property"], subtitle_selectable=True)
        if copy:
            r.add_suffix(button("edit-copy-symbolic", tip="Copy", css=("flat",), click=lambda: self.copy(text, *copy)))
        return r

    def hidden(self, title: str, secret: str) -> Adw.ActionRow:
        r = Adw.ActionRow(title=title, subtitle="•" * 12, css_classes=["property"])
        eye = Gtk.ToggleButton(icon_name="view-reveal-symbolic", tooltip_text="Show", css_classes=["flat"], valign=Gtk.Align.CENTER)

        def turn(b):
            r.set_subtitle(GLib.markup_escape_text(secret) if b.get_active() else "•" * 12)
            b.set_icon_name("view-conceal-symbolic" if b.get_active() else "view-reveal-symbolic")
        eye.connect("toggled", turn)
        r.add_suffix(eye)
        tip = f"Copy. Gone from the clipboard after {WIPE} seconds" + (", but a phone on the phone link may receive and keep it" if phone.paired() else "")
        r.add_suffix(button("edit-copy-symbolic", tip=tip, css=("flat",), click=lambda: self.copy(secret, title, True)))
        return r

    def copy(self, text: str, what: str, secret: bool):
        """Secrets are marked as such, so that the clipboard's history leaves them out, and they don't stay."""
        board = Gdk.Display.get_default().get_clipboard()
        if not secret:
            board.set_content(Gdk.ContentProvider.new_for_value(text))
            self.toast(f"{what} copied")
            return
        plain = GLib.Bytes.new(text.encode())
        self.copied = Gdk.ContentProvider.new_union([Gdk.ContentProvider.new_for_bytes(m, plain) for m in ("text/plain;charset=utf-8", "text/plain", "UTF8_STRING")]
                                                    + [Gdk.ContentProvider.new_for_bytes("x-kde-passwordManagerHint", GLib.Bytes.new(b"secret"))])
        board.set_content(self.copied)
        if self.wiper:
            GLib.source_remove(self.wiper)

        def wipe(mine=self.copied):
            self.wiper = 0
            if board.get_content() is mine or board.get_content() == mine:
                board.set_content(None)
            return False
        self.wiper = GLib.timeout_add_seconds(WIPE, wipe)
        self.toast(f"{what} copied for {WIPE} seconds, while the Vault is open")

    def visit(self, site: str):
        Gtk.UriLauncher.new(site if "://" in site else f"https://{site}").launch(self.get_active_window(), None, None)

    # ------------------------------------------------------------------------------------------- changing it
    def edit(self, e: dict | None):
        old = e or {"kind": self.kind or "login", **dict.fromkeys(vault.FIELDS, "")}
        g, more = Adw.PreferencesGroup(), Adw.PreferencesGroup()
        kind = Adw.ComboRow(title="What is it?", model=Gtk.StringList.new([v[0] for v in vault.KINDS.values()]), selected=list(vault.KINDS).index(old["kind"]))
        title, user, secret, site, note = Adw.EntryRow(title="Name", text=old["title"]), Adw.EntryRow(title="User name or e-mail", text=old["user"]), Adw.PasswordEntryRow(title="Password", text=old["secret"]), Adw.EntryRow(title="Website", text=old["site"]), Adw.EntryRow(title="Note", text=old["note"])
        length = Adw.SpinRow.new_with_range(8, 64, 1)
        length.set_title("Length of a new password")
        length.set_value(20)
        meter = label("", ("dim", "small"), valign=Gtk.Align.CENTER)
        dice = button("view-refresh-symbolic", tip="Make a random password", css=("flat",), click=lambda: secret.set_text(vault.make(int(length.get_value()))))
        dice.set_valign(Gtk.Align.CENTER)
        secret.add_suffix(meter)
        secret.add_suffix(dice)
        for r in (kind, title, user, secret, site):
            g.add(r)
        for r in (note, length):
            more.add(r)
        save = button(label="Save", css=("suggested-action",))

        def look(*_):
            login = kind.get_selected() == 0
            user.set_visible(login)
            length.set_visible(login)
            dice.set_visible(login)
            meter.set_visible(login)
            secret.set_title("Password" if login else "Key")
            site.set_title("Website" if login else "Service")
            meter.set_label(vault.WORDS[vault.strength(secret.get_text())] if secret.get_text() else "")
            save.set_sensitive(bool(title.get_text().strip()))
        for r in (title, secret):
            r.connect("changed", look)
        kind.connect("notify::selected", look)
        look()
        head = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        d = Adw.Dialog(title="Change" if e else "New entry", content_width=480)
        head.pack_start(button(label="Cancel", click=lambda: d.close()))
        head.pack_end(save)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box(g, more, vertical=True, spacing=16, margin_top=12, margin_bottom=24, margin_start=18, margin_end=18), hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True))
        view.add_top_bar(head)
        d.set_child(view)

        def typed():
            k = list(vault.KINDS)[kind.get_selected()]
            return {"kind": k, "title": title.get_text().strip(), "user": user.get_text().strip() if k == "login" else "", "secret": secret.get_text(), "site": site.get_text().strip(), "note": note.get_text()}
        first = typed()

        def draft():
            """What would be lost now, if anything."""
            e = typed()
            return e if e != first and any(e[f] for f in vault.FIELDS) else None
        self.drafts[d] = draft
        d.connect("closed", lambda *_: self.drafts.pop(d, None))

        def keep():
            try:
                new = self.vault.put(typed() | {"id": old.get("id")})
            except (OSError, ValueError, vault.Wrong) as x:
                self.error("It wasn't saved", x)
                return
            self.drafts.pop(d, None)
            d.close()
            self.reload(new["id"])
        save.connect("clicked", lambda *_: keep())
        d.present(self.get_active_window())
        title.grab_focus()

    def delete(self, e: dict):
        def go():
            try:
                gone = self.vault.remove(e["id"])
            except (OSError, vault.Wrong) as x:
                self.error("It wasn't deleted", x)
                return
            self.reload()
            if gone:
                self.toast(f"“{e['title']}” deleted", "Undo", lambda: undo(gone))

        def undo(gone):
            try:
                self.vault.put(gone)
            except (OSError, ValueError, vault.Wrong) as x:
                self.error("It wasn't brought back", x)
                return
            self.reload(gone["id"])
        self.confirm(f"Delete “{e['title']}”?", "It is taken out of the vault.", "Delete", go)

    def choose(self, title: str, done, pattern: str = "", save: str = ""):
        dialog = Gtk.FileDialog(title=title, initial_name=save or None)
        if pattern:
            f = Gtk.FileFilter(name=pattern)
            f.add_pattern(pattern)
            dialog.set_filters(Gio.ListStore.new(Gtk.FileFilter))
            dialog.get_filters().append(f)
            dialog.get_filters().append(Gtk.FileFilter(name="All files", patterns=["*"]))       # an old vault from the trash is called vault.json

        def answered(d, result):
            try:
                found = (d.save_finish if save else d.open_finish)(result)
            except GLib.Error:
                return
            done(Path(found.get_path()))
        (dialog.save if save else dialog.open)(self.get_active_window(), None, answered)

    def bring_csv(self):
        def ask():
            self.choose("The list your browser saved", take, "*.csv")

        def take(path: Path):
            try:
                found = vault.from_csv(path.read_text("utf-8", "replace"))
            except (OSError, ValueError, csv.Error) as e:
                self.error("The list couldn't be read", e)
                return
            try:
                n = self.vault.take_in(found)
            except (OSError, vault.Wrong) as e:
                self.error("Nothing came into the vault", e)
                return
            self.reload()
            self.confirm(f"{n} {'entry' if n == 1 else 'entries'} came into the vault", f"“{path.name}” still holds all of them in the clear, readable for everybody. Better delete it for good.", "Delete the file",
                         lambda: throw_away(path))

        def throw_away(path: Path):
            try:
                path.unlink(missing_ok=True)
            except OSError as e:
                self.error("The file is still there", e)
        d = Adw.AlertDialog(heading="Import from a browser", body="In Brave or Chrome: Settings > Passwords > Settings > Export passwords. In Firefox: Passwords > ⋯ > Export. Then choose the file here.", close_response="no")
        d.add_response("no", "Cancel")
        d.add_response("go", "Choose the file")
        d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        d.connect("response", lambda _d, r: r == "go" and ask())
        d.present(self.get_active_window())

    def backup(self):
        def write(path: Path):
            try:
                shutil.copyfile(self.vault.path, path)
                path.chmod(0o600)
                self.toast("Saved. It opens with the password the vault has now")
            except OSError as e:
                self.error("The backup wasn't saved", e)
        self.choose("Save a backup of the vault", write, save=f"Vault {dt.date.today()}.vault")

    def restore(self):
        def chosen(path: Path):
            self.ask_password("Bring back a backup", "Enter the password that backup was made with. What is in it is added to your vault; nothing is overwritten.", "Open it", lambda p: run_async(lambda: read(path, p), came, lambda e: self.error("The backup wasn't opened", e)))

        def read(path: Path, password: str) -> list[dict]:
            other = vault.Vault(path)
            other.unlock(password)
            return other.entries

        def came(entries):
            try:
                n = self.vault.take_in(entries)
            except (OSError, vault.Wrong) as e:
                self.error("Nothing came back", e)
                return
            self.reload()
            self.toast(f"{n} {'entry' if n == 1 else 'entries'} came back")
        self.choose("Choose a backup of a vault", chosen, "*.vault")

    def ask_password(self, heading: str, body: str, verb: str, done, twice: bool = False):
        rows = [Adw.PasswordEntryRow(title=t) for t in (("Password now", "New password", "The new one again") if twice else ("Password",))]
        g = Adw.PreferencesGroup()
        for r in rows:
            g.add(r)
        d = Adw.AlertDialog(heading=heading, body=body, extra_child=g, close_response="no", default_response="go")
        d.add_response("no", "Cancel")
        d.add_response("go", verb)
        d.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        d.connect("response", lambda _d, r: r == "go" and done(*(x.get_text() for x in rows)))
        d.present(self.get_active_window())

    def new_password(self):
        def go(old, new, again):
            if new != again:
                self.error("The password wasn't changed", "The two new ones are not the same.")
                return
            run_async(lambda: self.vault.new_lock(old, new), change, lambda e: self.error("The password wasn't changed", e))

        def change(lock):
            try:
                self.vault.change_lock(lock)
            except (OSError, vault.Wrong) as e:
                self.error("The password wasn't changed", e)
                return
            self.remember()
            self.toast("The vault has a new password")
        self.ask_password("Change the password of the vault", f"At least {vault.SHORTEST} characters. Backups you saved before keep their old password.", "Change", go, twice=True)

    def change_asking(self):
        d = Adw.AlertDialog(heading="When should the vault ask?", body="Open until you sign out, the key stays in the memory of this session, where programs you start could reach it. Asking every time is the safer way.", close_response="no")
        for key, text in (("no", "Cancel"), ("stay", "Once after signing in"), ("every", "Every time")):
            d.add_response(key, text)
        d.set_response_appearance("stay" if self.settings.get("vault.stay") else "every", Adw.ResponseAppearance.SUGGESTED)

        def answer(_d, r):
            if r != "no":
                self.settings.set("vault.stay", r == "stay")
                self.remember()
        d.connect("response", answer)
        d.present(self.get_active_window())


if __name__ == "__main__":
    sys.exit(Vault().run(sys.argv))
