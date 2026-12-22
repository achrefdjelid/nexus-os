"""Settings pages about how the desktop looks and behaves for this user."""
from __future__ import annotations

import subprocess
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

from ..core import ai, paths, plugins  # noqa: E402
from ..core.config import ACCENT_PAIRS, ACCENTS  # noqa: E402
from ..core.ui import Adw, Gdk, Gio, GLib, Gtk, button, find_app, label  # noqa: E402
from .widgets import Page, Rows, action, choice_row, info, note, secret_entry  # noqa: E402

PICTURES = (".jpg", ".jpeg", ".png", ".webp")


class Appearance(Page):
    def build(self):
        s = self.settings
        g = self.group("Theme")
        row = Adw.ActionRow(title="Style", subtitle="Night is dark glass, Day is light glass")
        modes = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
        first = None
        for key, text in (("dark", "Night"), ("light", "Day")):
            b = Gtk.ToggleButton(label=text, active=s.get("appearance.scheme") == key, group=first)
            first = first or b
            b.connect("toggled", lambda b, key=key: b.get_active() and (s.set("appearance.scheme", key), GLib.idle_add(lambda: self.load_walls() and False)))
            modes.append(b)
        row.add_suffix(modes)
        g.add(row)
        row = Adw.ActionRow(title="Accent colour", subtitle="Used for buttons, selections and highlights")
        swatches = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        first = None
        css = Gtk.CssProvider()
        css.load_from_string("".join(f".swatch-{k} {{ background-image: linear-gradient(135deg, {v}, {ACCENT_PAIRS[k]}); }}" for k, v in ACCENTS.items()))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 3)
        for key in ACCENTS:
            b = Gtk.ToggleButton(css_classes=["swatch", f"swatch-{key}"], tooltip_text=key.capitalize(), active=s.get("appearance.accent") == key, group=first)
            first = first or b
            b.update_property([Gtk.AccessibleProperty.LABEL], [f"{key} accent colour"])
            b.connect("toggled", lambda b, key=key: b.get_active() and s.set("appearance.accent", key))
            swatches.append(b)
        row.add_suffix(swatches)
        g.add(row)

        self.walls = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, min_children_per_line=2, column_spacing=10, row_spacing=10, homogeneous=True)
        g = self.group("Wallpaper", suffix=button(label="Choose a picture…", click=self.choose_wallpaper, css=("flat",)))
        g.add(self.walls)
        self.wall_group = None
        self.load_walls()

        g = self.group("Effects")
        self.combo(g, "appearance.effects", "Animations and blur",
                   [("auto", "Automatic"), ("full", "Full"), ("reduced", "Reduced (no blur)"), ("off", "Off")],
                   "Full needs a 3D graphics driver: glass blurs what is behind it, windows and menus move in depth. "
                   "Automatic chooses Full with such a driver and Off without one, where glass shows the blurred wallpaper instead")
        self.switch(g, "appearance.elastic", "Elastic windows", "Windows bend while you move them. Part of the Full effects")
        self.switch(g, "appearance.cube", "Workspaces on a cube", "Ctrl + Super + arrow turns the cube; Ctrl + Alt and a drag spins it. Part of the Full effects, with three or more workspaces")
        self.slider(g, "Text size", 0.75, 2.0, 0.05, s.get("appearance.text_scale"), lambda v: s.set("appearance.text_scale", round(v, 2)),
                    marks={1.0: "100 %", 1.5: "150 %", 2.0: "200 %"})
        self.spin(g, "appearance.cursor_size", "Pointer size", 16, 96, 8, "Applies to newly opened apps")

    def load_walls(self):
        while c := self.walls.get_first_child():
            self.walls.remove(c)
        chosen = self.settings.get("appearance.wallpaper")
        files = sorted((paths.SHARE / "wallpapers").glob("*.jpg"))
        if chosen and Path(chosen) not in files and Path(chosen).is_file():
            files.append(Path(chosen))
        first = None
        for f in files:
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(f), 320, 200, True)
            except GLib.Error:
                continue
            b = Gtk.ToggleButton(css_classes=["wall"], group=first, tooltip_text=f.stem.replace("-", " ").capitalize(),
                                 child=Gtk.Picture(paintable=Gdk.Texture.new_for_pixbuf(pix), content_fit=Gtk.ContentFit.COVER, height_request=104, can_shrink=True))
            first = first or b
            b.set_active(str(f) == chosen or (not chosen and f.name == ("prism-dark.jpg" if self.settings.get("appearance.scheme") == "dark" else "prism-light.jpg")))
            b.connect("toggled", lambda b, f=f: b.get_active() and self.settings.set("appearance.wallpaper", str(f)))
            self.walls.append(b)

    def choose_wallpaper(self):
        def picked(files):
            self.settings.set("appearance.wallpaper", str(files[0]))
            self.load_walls()
        self.app.pick_open(picked, "Choose a wallpaper", patterns=("image/*",))


class Desktop(Page):
    def build(self):
        s = self.settings
        g = self.group("Bar and dock")
        self.switch(g, "panel.clock_24h", "24-hour clock")
        self.switch(g, "dock.magnify", "Icons grow under the pointer", "Needs a 3D graphics driver")
        g = self.group("Apps in the dock", "Add more from the launcher: right-click an app.")
        self.pins = Rows(g)
        g = self.group("Desktop")
        self.switch(g, "desktop.icons", "Show icons", "Files and folders from your Desktop folder")
        for key, title, sub in (("clock", "Clock widget", "Time and date"), ("system", "System widget", "Processor, memory and disk use")):
            row = Adw.SwitchRow(title=title, subtitle=sub, active=key in s.get("desktop.widgets"))
            def toggled(r, _p, key=key):
                have = [w for w in s.get("desktop.widgets") if w != key]
                s.set("desktop.widgets", have + [key] if r.get_active() else have)
            row.connect("notify::active", toggled)
            g.add(row)
        g = self.group("Workspaces")
        self.spin(g, "workspaces.count", "Number of workspaces", 1, 9, 1, "Switch with Super + 1 … 9 or Ctrl + Super + arrow keys")

    def shown(self):
        pinned = self.settings.get("panel.pinned")
        rows = []
        for n, ident in enumerate(pinned):
            app = find_app(ident)
            row = Adw.ActionRow(title=GLib.markup_escape_text(app.get_display_name() if app else ident), subtitle="" if app else "Not installed")
            if app and app.get_icon():
                row.add_prefix(Gtk.Image(gicon=app.get_icon(), pixel_size=28))
            def move(n=n, by=-1):
                items = list(self.settings.get("panel.pinned"))
                if 0 <= n + by < len(items):
                    items[n], items[n + by] = items[n + by], items[n]
                    self.settings.set("panel.pinned", items); self.shown()
            def remove(ident=ident):
                self.settings.set("panel.pinned", [i for i in self.settings.get("panel.pinned") if i != ident]); self.shown()
            up, down = button("go-up-symbolic", tip="Move left", css=("flat",), click=move), button("go-down-symbolic", tip="Move right", css=("flat",), click=lambda n=n: move(n, 1))
            up.set_sensitive(n > 0); down.set_sensitive(n < len(pinned) - 1)
            for b in (up, down, button("user-trash-symbolic", tip="Unpin", css=("flat",), click=remove)):
                b.set_valign(Gtk.Align.CENTER); row.add_suffix(b)
            rows.append(row)
        self.pins.set(rows or [Adw.ActionRow(title="Nothing is pinned")])


class Accessibility(Page):
    def build(self):
        s = self.settings
        g = self.group("Seeing")
        self.switch(g, "appearance.high_contrast", "High contrast", "Stronger borders and no transparency")
        self.slider(g, "Text size", 0.75, 2.0, 0.05, s.get("appearance.text_scale"), lambda v: s.set("appearance.text_scale", round(v, 2)),
                    marks={1.0: "100 %", 1.5: "150 %", 2.0: "200 %"})
        self.spin(g, "appearance.cursor_size", "Pointer size", 16, 96, 8)
        row = Adw.SwitchRow(title="Reduce motion", subtitle="Turns off animations and blur", active=s.get("appearance.effects") == "off")
        row.connect("notify::active", lambda r, _p: s.set("appearance.effects", "off" if r.get_active() else "auto"))
        g.add(row)
        note(g, "Magnifier", "Hold Super and scroll to zoom the whole screen", "zoom-in-symbolic")
        g = self.group("Hearing and speaking")
        self.switch(g, "a11y.screen_reader", "Screen reader", "Orca reads what is on screen aloud. Needs working sound output.")
        g = self.group("Typing")
        self.switch(g, "a11y.on_screen_keyboard", "On-screen keyboard", "Shows a keyboard at the bottom of the screen")
        note(g, "Keyboard shortcuts", "Every desktop action has a shortcut: press Super + / to see them all", "input-keyboard-symbolic")


class Search(Page):
    def build(self):
        g = self.group("File search", "The launcher finds your files by name and by their text. The index is stored on this computer only, in ~/.cache/nexus.")
        self.switch(g, "search.index", "Index my home folder", "Turning this off deletes the index")
        self.switch(g, "search.index_content", "Also index the text inside documents", "Plain text, code and notes up to 1 MB each")
        self.state = info(g, "Index", "…", copyable=False)
        action(g, "Rebuild now", "Normally the index is refreshed every ten minutes in the background", "Rebuild", self.rebuild)
        g = self.group("Clipboard history")
        self.switch(g, "clipboard.enabled", "Remember copied text", "Open with Super + V. Kept in memory only and cleared at log-out.")
        self.spin(g, "clipboard.limit", "Entries to keep", 5, 500, 5)

    def shown(self):
        db = paths.CACHE / "index.db"
        if not db.exists():
            return self.state.set_subtitle("No index yet")
        import sqlite3
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1)
            count = con.execute("select count(*) from files").fetchone()[0]
            con.close()
        except sqlite3.Error:
            return self.state.set_subtitle("The index is being built")
        from ..core.fileops import human_size
        self.state.set_subtitle(f"{count:,} files · {human_size(db.stat().st_size)} on disk")

    def rebuild(self):
        r = subprocess.run(["systemctl", "--user", "restart", "nexus-indexer.service"], capture_output=True, text=True)
        if r.returncode:
            return self.app.error("Couldn't start the indexer", r.stderr.strip())
        self.app.toast("Rebuilding the index in the background")
        GLib.timeout_add_seconds(3, lambda: self.shown() and False)


class Assistant(Page):
    def build(self):
        s = self.settings
        g = self.group("Assistant", "Open it with Super + Space. It can open apps, change settings, set reminders, read files you name and check this "
                       "computer's protection. Whatever a model wants to do or read, it asks you first.")
        self.combo(g, "ai.provider", "Answers come from",
                   [("local-commands", "Built-in commands"), ("anthropic", "Claude (online)"), ("ollama", "Ollama (local)")],
                   "Built-in commands understand a fixed list of requests and never use the network")
        self.switch(g, "ai.remember", "Remember the conversation", "Kept in a file only you can read, on this computer. Turning this off deletes it.")
        g = self.group("Claude", "Your requests, and the results of actions you allow, are sent to Anthropic over HTTPS. Nothing is sent unless Claude is selected above.")
        self.key_state = Adw.ActionRow(title="API key")
        self.key_entry = secret_entry("Paste a key to store it")
        self.key_state.add_suffix(self.key_entry)
        save = button(label="Save", click=self.save_key, css=("suggested-action",)); save.set_valign(Gtk.Align.CENTER)
        self.forget = button(label="Remove", click=lambda: self.save_key(clear=True)); self.forget.set_valign(Gtk.Align.CENTER)
        self.key_state.add_suffix(save); self.key_state.add_suffix(self.forget)
        g.add(self.key_state)
        row = Adw.EntryRow(title="Model", text=s.get("ai.model"), show_apply_button=True)
        row.connect("apply", lambda r: s.set("ai.model", r.get_text().strip() or "claude-opus-5-6"))
        g.add(row)
        self.switch(g, "ai.web_search", "Let Claude search the web", "Anthropic runs the searches and bills them to your key. Answers list their sources.")
        note(g, "Where the key is kept", "In your login keyring, encrypted with your password. It is never written to the settings file or shown again.", "dialog-password-symbolic")
        g = self.group("Ollama", "Runs entirely on this computer. Install Ollama and a model yourself; NEXUS only talks to it.")
        row = Adw.EntryRow(title="Address", text=s.get("ai.ollama_url"), show_apply_button=True)
        row.connect("apply", lambda r: (s.set("ai.ollama_url", r.get_text().strip()), self.load_models()))
        g.add(row)
        self.models = choice_row("Model", ["…"])
        self.models.connect("notify::selected", self.pick_model)
        g.add(self.models)
        self.model_names: list[str] = []

    def shown(self):
        self.refresh_key()
        self.load_models()

    def refresh_key(self):
        def done(key):
            self.key_state.set_subtitle("A key is stored" if key else "No key stored")
            self.forget.set_sensitive(bool(key))
        self.run(ai.load_key, done)

    def save_key(self, clear=False):
        key = "" if clear else self.key_entry.get_text().strip()
        if not clear and len(key) < 20:
            return self.app.toast("That doesn't look like an API key")
        self.key_entry.set_text("")
        self.run(lambda: ai.store_key(key), lambda _r: (self.app.toast("Key removed" if clear else "Key stored in your keyring"), self.refresh_key()),
                 "Couldn't reach the keyring")

    def load_models(self):
        url = self.settings.get("ai.ollama_url")
        def done(names):
            self.model_names = names
            self.models.set_model(Gtk.StringList.new(names or ["No models found"]))
            current = self.settings.get("ai.ollama_model")
            self.models.set_sensitive(bool(names))
            if current in names:
                self.models.set_selected(names.index(current))
        def failed(_e):
            self.model_names = []
            self.models.set_model(Gtk.StringList.new(["Ollama isn't running at this address"]))
            self.models.set_sensitive(False)
        from ..core.ui import run_async
        run_async(lambda: ai.Ollama(url, "").models(), done, failed)

    def pick_model(self, row, _p):
        i = row.get_selected()
        if self.model_names and 0 <= i < len(self.model_names):
            self.settings.set("ai.ollama_model", self.model_names[i])


class Plugins(Page):
    def build(self):
        self.list = Rows(self.group("Plugins", "Plugins add desktop widgets, launcher results or quick-settings switches. They run with your permissions, "
                                    "so only enable ones you trust. Changes apply immediately."))
        g = self.group("Add a plugin")
        action(g, "Plugin folder", "Put a plugin's folder here, then reopen this page", "Open folder", self.open_folder)
        note(g, "Writing one", "A plugin is a folder with manifest.json and a Python file. See the bundled examples and /usr/share/doc/nexus-desktop/PLUGINS.md.", "text-x-script-symbolic")

    def open_folder(self):
        folder = paths.ensure(paths.DATA / "plugins")
        Gio.AppInfo.launch_default_for_uri(folder.as_uri(), None)

    def shown(self):
        enabled = self.settings.get("plugins.enabled")
        rows = []
        for p in plugins.discover():
            row = Adw.SwitchRow(title=GLib.markup_escape_text(p.name), active=p.id in enabled, subtitle_lines=3,
                                subtitle=GLib.markup_escape_text(f"{p.description}\n{'Bundled' if p.system else 'Yours'} · provides {', '.join(p.provides)} · {p.id} {p.version}".strip()))
            def toggled(r, _p, ident=p.id):
                have = [i for i in self.settings.get("plugins.enabled") if i != ident]
                self.settings.set("plugins.enabled", have + [ident] if r.get_active() else have)
            row.connect("notify::active", toggled)
            rows.append(row)
        self.list.set(rows or [Adw.ActionRow(title="No plugins are installed")])


PAGES = {"appearance": Appearance, "desktop": Desktop, "accessibility": Accessibility, "search": Search, "assistant": Assistant, "plugins": Plugins}
__all__ = ["PAGES", "label", "info"]
