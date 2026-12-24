"""Assistant side panel and the desktop tools it can use."""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import psutil

from ..core import ai, calendar, fileops, localai, notes, reminders, security, system, ui
from ..core.config import ACCENTS
from ..core.looks import LOOKS
from ..core.index import Index
from ..core.search import PAGES
from ..core.ui import Adw, GLib, Gtk, Pango, box, button, label  # noqa: F401
from .layer import Overlay

PAGE_TITLES = {page[0]: page[1] for page in PAGES}
STARTERS = ("What can you do?", "System status", "Dark mode", "Remind me in 10 minutes to take a break")
QUESTIONS = ("علاش الحاسوب يولي ثقيل؟", "Explain RAM and SSD simply")      # only where a language model can answer them


def make_tools(shell) -> list[ai.Tool]:
    """Runs on worker threads, so anything touching GTK or the settings goes through `on_main`."""
    def on_main(fn):
        done, out = threading.Event(), {}

        def body():
            try:
                out["value"] = fn()
            except Exception as e:
                out["error"] = e
            done.set()
            return False
        if threading.current_thread() is threading.main_thread():
            body()
        else:
            GLib.idle_add(body)
            if not done.wait(10):
                raise TimeoutError("the desktop did not respond")
        if "error" in out:
            raise out["error"]
        return out["value"]

    def set_key(key, value):
        on_main(lambda: shell.settings.set(key, value))

    def open_app(name: str) -> str:
        from ..core import search
        def go():
            apps = [a for a in ui.Gio.AppInfo.get_all() if a.should_show()]
            ranked = sorted(((search.score(name, a.get_display_name(), " ".join(a.get_keywords() if hasattr(a, "get_keywords") else [])), a) for a in apps), key=lambda x: -x[0])
            if not ranked or ranked[0][0] < 45:
                return f"I couldn't find an app called “{name}”."
            shell.launch(ranked[0][1])
            return f"Opened {ranked[0][1].get_display_name()}."
        return on_main(go)

    def set_theme(scheme: str) -> str:
        set_key("appearance.scheme", scheme)
        return f"Switched to {scheme} mode."

    def set_accent(color: str) -> str:
        set_key("appearance.accent", color)
        return f"The accent colour is now {color}."

    def set_template(name: str) -> str:
        on_main(lambda: shell.settings.choose(name))
        return f"The desktop now wears the template {LOOKS[name].name}."

    def set_night_light(on: bool) -> str:
        set_key("display.night_light", on)
        return "Night light is on." if on else "Night light is off."

    def set_do_not_disturb(on: bool) -> str:
        set_key("notifications.dnd", on)
        return "Do not disturb is on: notifications wait in the notification centre." if on else "Do not disturb is off."

    def set_volume(percent: int) -> str:
        system.set_volume(max(0, min(100, percent)))
        return f"Volume set to {max(0, min(100, percent))}%."

    def step_volume(up: bool) -> str:
        now = (system.audio() or {}).get("volume", 50)
        return set_volume(now + (10 if up else -10))

    def step_brightness(up: bool) -> str:
        lights = on_main(shell.lights)
        return set_brightness((lights[0]["level"] if lights else 50) + (15 if up else -15))

    def set_mute(on: bool) -> str:
        system.set_mute(on)
        return "Sound is muted." if on else "Sound is on again."

    def set_brightness(percent: int) -> str:
        lights = on_main(shell.lights)
        if not lights:
            return "This screen has no brightness control the system can reach."
        for entry in lights:
            shell.set_light(entry, max(20 if entry["kind"] == "dim" else 1, min(100, percent)))
        return f"Brightness set to {max(1, min(100, percent))}%."

    def take_screenshot() -> str:
        on_main(lambda: shell.screenshot(False))
        return "Screenshot taken. It is saved in Pictures › Screenshots and copied to the clipboard."

    def lock_screen() -> str:
        on_main(lambda: shell.do("lock"))
        return "The screen is locked."

    def switch_workspace(number: int) -> str:
        def go():
            ws = shell.windows.workspace()
            if not ws or not 1 <= number <= ws[2]:
                return f"There {'are' if ws and ws[2] != 1 else 'is'} {ws[2] if ws else 'no'} workspace{'' if ws and ws[2] == 1 else 's'}."
            shell.windows.switch(number - 1, shell.windows.outputs[0]["id"] if shell.windows.outputs else 0)
            return f"Workspace {number}."
        return on_main(go)

    def open_space(name: str) -> str:
        def go():
            found = shell.spaces.store.find(name)
            if found is None:
                names = ", ".join(s.name for s in shell.spaces.store.load())
                return f"There is no workspace called “{name}”." + (f" You have: {names}." if names else " Make one in the Workspace app.")
            shell.do(f"space-open {found.id}")
            return f"Opening {found.name}."
        return on_main(go)

    def open_settings(page: str) -> str:
        on_main(lambda: shell.settings_page(page))
        return f"Opened Settings › {PAGE_TITLES.get(page, page.capitalize())}."

    def run_command(command: str) -> str:
        """Runs only what the user has just read and allowed, with the user's own rights: sudo has nowhere to ask for a password."""
        command = command.strip()
        if not command or "\x00" in command or len(command) > 2000:
            raise ValueError("there is no such command")
        try:
            p = subprocess.run(["setsid", "--wait", "bash", "-c", command], cwd=str(Path.home()), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=120)
        except subprocess.TimeoutExpired:
            return "The command was stopped after two minutes."
        out = p.stdout.strip()
        return f"Exit status {p.returncode}.\n" + (out if len(out) <= 6000 else out[:3000] + "\n…\n" + out[-3000:])

    def find_software(name: str) -> str:
        on_main(lambda: shell.spawn(["ashref-app", "store", f"--search={name[:80]}"]))
        return f"The Store is looking for “{name}”. Install it from there."

    def set_reminder(seconds: int, text: str) -> str:
        item = on_main(lambda: shell.remind(seconds, text))
        return f"I'll remind you in {reminders.spoken(seconds)}: {item['text']}"

    def search_files(query: str) -> str:
        ix = Index()
        found = ix.search(query, 10)
        ix.close()
        return "\n".join(found) if found else f"No files match “{query}”."

    def read_file(path: str) -> str:
        return ai.read_text(ai.user_path(path))

    def list_folder(path: str) -> str:
        folder = ai.user_path(path)
        if not folder.is_dir():
            raise ValueError(f"{folder.name} is not a folder")
        names = sorted((p.name + ("/" if p.is_dir() else "") for p in folder.iterdir() if not p.name.startswith(".")), key=str.casefold)
        return "\n".join(names[:200]) + (f"\n… and {len(names) - 200} more" if len(names) > 200 else "") if names else "The folder is empty."

    def write_file(path: str, text: str) -> str:
        target = ai.user_path(path, must_exist=False)
        if target.exists():
            raise ValueError(f"{target.name} already exists; the assistant never replaces a file")
        if not target.parent.is_dir():
            raise ValueError(f"the folder {target.parent.name} does not exist")
        with open(target, "x", encoding="utf-8") as f:
            f.write(text)
        return f"Saved {target.relative_to(Path.home())}."

    def create_note(text: str) -> str:
        store = notes.Notes()
        store.add(text)
        store.db.close()
        return "Saved to Notes."

    def find_notes(query: str) -> str:
        store = notes.Notes()
        found = [f"• {store.title(r['body'])}" + (f"\n  {' '.join(r['body'].split())[:160]}" if len(r["body"]) > 80 else "") for r in store.list(query)[:10]]
        store.db.close()
        return "\n".join(found) if found else f"No notes mention “{query}”."

    def add_event(title: str, start: str, minutes: int) -> str:
        begin = dt.datetime.fromisoformat(start).replace(tzinfo=None)
        calendar.Calendar().put(title, begin, begin + dt.timedelta(minutes=max(5, min(minutes, 1440))))
        return f"Added “{title}” on {begin:%A, %-d %B at %H:%M}."

    def list_events(days: int) -> str:
        first = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        days = max(1, min(days, 31))
        found = calendar.Calendar().between(first, first + dt.timedelta(days=days))
        if not found:
            return "Nothing is in the calendar for " + ("today." if days == 1 else f"the next {days} days.")
        return "\n".join(f"• {when:%a %-d %b, %H:%M}  {e.title}" for when, e in found[:40])

    def system_status() -> str:
        m, d, s = psutil.virtual_memory(), psutil.disk_usage("/"), system.summary()
        b = system.battery()
        h = fileops.human_size
        return "\n".join(filter(None, [f"{s['os']}, Linux {s['kernel']}", f"Time: {dt.datetime.now():%A, %-d %B %Y, %H:%M}",
                                       f"Processor: {s['cpu']}, {psutil.cpu_percent(0.3):.0f}% busy",
                                       f"Memory: {h(m.total - m.available)} of {h(m.total)} used", f"Disk: {h(d.free)} of {h(d.total)} free",
                                       f"Battery: {b['percent']}%{' (charging)' if b['charging'] else ''}" if b else ""]))

    def security_status() -> str:
        try:
            firewall = system.firewall()
        except Exception:               # the system service is not reachable: the reading says so
            firewall = None
        return security.as_text(security.checks(on_main(lambda: shell.settings.get("power.lock_after")), firewall))

    def look_at_screen() -> ai.Picture:
        """The screen as it is now, made smaller so it costs less to send."""
        from gi.repository import GdkPixbuf
        with tempfile.TemporaryDirectory() as d:
            shot = Path(d) / "screen.png"
            subprocess.run(["grim", str(shot)], check=True, capture_output=True, timeout=10)
            w, h = GdkPixbuf.Pixbuf.get_file_info(str(shot))[1:]
            k = min(1.0, 1568 / max(w, h))
            small = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(shot), round(w * k), round(h * k), True)
            ok, data = small.save_to_bufferv("jpeg", ["quality"], ["82"])
        if not ok:
            raise RuntimeError("the screenshot could not be encoded")
        return ai.Picture(bytes(data), f"The user's whole screen right now ({w}×{h} pixels, shown smaller).", "image/jpeg")

    text, number, flag = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
    return [
        ai.Tool("open_app", "Open an installed application by its name.", {"name": text}, open_app),
        ai.Tool("open_settings", "Open one page of the Settings app.", {"page": {"type": "string", "enum": sorted(PAGE_TITLES)}}, open_settings),
        ai.Tool("find_software", "Open the Store with a search, so the user can install software. Does not install anything itself.", {"name": text}, find_software),
        ai.Tool("set_theme", "Switch the desktop between dark and light mode.", {"scheme": {"type": "string", "enum": ["dark", "light"]}}, set_theme),
        ai.Tool("set_template", "Change the whole design of the desktop to one of its templates.", {"name": {"type": "string", "enum": list(LOOKS)}}, set_template),
        ai.Tool("set_accent", "Change the accent colour of the desktop.", {"color": {"type": "string", "enum": list(ACCENTS)}}, set_accent),
        ai.Tool("set_night_light", "Turn the warm night-time screen colour on or off.", {"on": flag}, set_night_light),
        ai.Tool("set_do_not_disturb", "Turn Do not disturb on or off.", {"on": flag}, set_do_not_disturb),
        ai.Tool("set_volume", "Set the output volume in percent, 0 to 100.", {"percent": number}, set_volume),
        ai.Tool("step_volume", "Make the sound a little louder (up) or quieter.", {"up": flag}, step_volume),
        ai.Tool("step_brightness", "Make the screen a little brighter (up) or darker.", {"up": flag}, step_brightness),
        ai.Tool("set_mute", "Mute or unmute the sound output.", {"on": flag}, set_mute),
        ai.Tool("set_brightness", "Set the screen brightness in percent, 1 to 100 (laptops and screens with a backlight).", {"percent": number}, set_brightness),
        ai.Tool("take_screenshot", "Save a screenshot to the user's Pictures folder. You do not see the picture; use look_at_screen for that.", {}, take_screenshot),
        ai.Tool("lock_screen", "Lock the screen.", {}, lock_screen),
        ai.Tool("switch_workspace", "Go to a workspace by its number, starting at 1.", {"number": number}, switch_workspace),
        ai.Tool("open_space", "Open one of the user's workspaces (such as Work or Study) by its name: its apps, files and web pages come up on a desktop of their own.", {"name": text}, open_space),
        ai.Tool("set_reminder", "Show the user a reminder after a number of seconds (60 = one minute, 3600 = one hour). It also fires if they sign out and in again.",
                {"seconds": number, "text": text}, set_reminder),
        ai.Tool("search_files", "Search the names and text of files in the user's home folder. Returns up to 10 paths.", {"query": text}, search_files),
        ai.Tool("read_file", "Read a text file from the user's home folder (up to 20,000 characters). Hidden files and folders are refused.", {"path": text}, read_file),
        ai.Tool("list_folder", "List the files and folders inside a folder of the user's home folder.", {"path": text}, list_folder),
        ai.Tool("write_file", "Create a new text file in the user's home folder. Never replaces an existing file.", {"path": text, "text": text}, write_file, model_only=True),
        ai.Tool("create_note", "Save a note in the Notes app.", {"text": text}, create_note),
        ai.Tool("find_notes", "Search the user's notes. Returns titles and the beginning of up to 10 notes.", {"query": text}, find_notes),
        ai.Tool("add_event", "Add a calendar event. start is local time in ISO 8601, for example 2026-03-14T15:00. Call system_status first if you need today's date.",
                {"title": text, "start": text, "minutes": number}, add_event, model_only=True),
        ai.Tool("list_events", "Read the user's calendar from today on, for a number of days (1 = today only).", {"days": number}, list_events),
        ai.Tool("run_command", "Run one shell command as the user, in their home folder, and read what it prints. The user sees the exact command and must allow it. It can't ask questions and has no administrator rights.",
                {"command": {"type": "string", "description": "The command line for bash"}}, run_command, model_only=True),
        ai.Tool("system_status", "Read the current time, OS version, processor, memory, disk and battery state.", {}, system_status),
        ai.Tool("security_status", "Read this computer's protection state: firewall, updates, disk encryption, screen lock, app confinement, sign-in protection.", {}, security_status),
        ai.Tool("look_at_screen", "See a picture of the user's screen as it is right now. Use it when they ask about something they are looking at.", {}, look_at_screen, model_only=True),
    ]


RISKY = re.compile(r"\b(rm|rmdir|dd|mkfs\S*|shred|truncate|chmod|chown|mv|kill|pkill|killall|wipefs|git\s+(reset|clean|push))\b|>|\bcurl\b.*\||\bwget\b.*\|")


def visible(command: str) -> str:
    """The command with everything that would not show, or would show in another order, spelled out."""
    return "".join(c if c.isprintable() or c == "\n" else f"\\u{ord(c):04x}" for c in command)


DESCRIBE = {
    "open_app": lambda a: f"Open “{a['name']}”", "open_settings": lambda a: f"Open the {a['page']} settings",
    "find_software": lambda a: f"Open the Store and search for “{a['name']}”",
    "set_template": lambda a: f"Change the design of the desktop to {a['name']}", "set_theme": lambda a: f"Switch to {a['scheme']} mode", "set_accent": lambda a: f"Change the accent colour to {a['color']}",
    "set_night_light": lambda a: f"Turn night light {'on' if a['on'] else 'off'}", "set_do_not_disturb": lambda a: f"Turn Do not disturb {'on' if a['on'] else 'off'}",
    "set_volume": lambda a: f"Set the volume to {a['percent']}%", "set_mute": lambda a: "Mute the sound" if a["on"] else "Turn the sound back on",
    "step_volume": lambda a: f"Make the sound {'louder' if a['up'] else 'quieter'}", "step_brightness": lambda a: f"Make the screen {'brighter' if a['up'] else 'darker'}",
    "set_brightness": lambda a: f"Set the brightness to {a['percent']}%", "take_screenshot": lambda _a: "Save a screenshot to your Pictures folder",
    "lock_screen": lambda _a: "Lock the screen", "switch_workspace": lambda a: f"Go to workspace {a['number']}",
    "open_space": lambda a: f"Open the workspace “{a['name']}” with everything that belongs to it",
    "set_reminder": lambda a: f"Remind you in {reminders.spoken(max(1, a['seconds']))}: “{a['text'][:120]}”",
    "search_files": lambda a: f"Search your files for “{a['query']}” and share the matching file names with the model",
    "read_file": lambda a: f"Read “{a['path']}” and send its text to the model", "list_folder": lambda a: f"Share the names of what is in “{a['path']}” with the model",
    "write_file": lambda a: f"Create the file “{a['path']}” ({len(a['text'])} characters)",
    "create_note": lambda a: f"Save a note: “{a['text'][:200]}”", "find_notes": lambda a: f"Search your notes for “{a['query']}” and share what matches with the model",
    "add_event": lambda a: f"Add “{a['title']}” to your calendar at {a['start']}", "list_events": lambda a: f"Share your calendar for the next {a['days']} day(s) with the model",
    "run_command": lambda a: f"Run this command: {a['command']}",
    "system_status": lambda _a: "Share this computer's hardware and usage summary with the model",
    "security_status": lambda _a: "Share this computer's protection state with the model",
    "look_at_screen": lambda _a: "Send a picture of everything on your screen right now to the model",
}


class Fetch:
    """The download of a language model. It belongs to the desktop, so it goes on while the panel is closed."""

    def __init__(self, shell):
        self.shell, self.model, self.done, self.watchers = shell, None, 0.0, []
        self.stop = threading.Event()

    def begin(self, model: localai.Model):
        if self.model:
            return
        self.model, self.done, self.stop = model, 0.0, threading.Event()
        stop, last = self.stop, [0.0]

        def progress(share):
            if share - last[0] >= 0.002 or share >= 1:
                last[0] = share
                GLib.idle_add(self.tell, share)

        def finish(error=None):
            self.model = None
            if not stop.is_set():
                if error:
                    self.shell.log.error("model download: %s", error)
                self.shell.notifications.post("The assistant couldn't be set up" if error else "The assistant is ready",
                                              (str(error) if isinstance(error, localai.LocalError) else "Try again later.") if error else "Ask it anything with Super + Space.", "ashref-spark-symbolic")
            self.tell(self.done, error)
        ui.run_async(lambda: localai.download(model, progress, stop.is_set), lambda _r: finish(), finish)
        self.tell(0.0)

    def tell(self, share, error=None):
        self.done = share
        for w in self.watchers:
            w(error)
        return False


class Assistant(Overlay):
    kind = "assistant"

    def __init__(self, shell):
        super().__init__(shell)
        self.tools = make_tools(shell)
        self.backend = None
        self.memory = ai.Transcript()
        self.stop = threading.Event()
        self.running = False
        self.fetch = Fetch(shell)
        self.fetch.watchers.append(lambda error: self.show_setup(error=error))
        self.setup = None
        self.where = label(css=("dim", "small"), wrap=True, xalign=0)
        self.log = box(vertical=True, spacing=10, css=("pad",), valign=Gtk.Align.END, vexpand=True)
        self.scroll = Gtk.ScrolledWindow(child=self.log, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        # Follow the conversation. The new position is set after the layout pass that reported the new height:
        # set during that pass, the list keeps showing the old position until something else redraws it.
        self.scroll.get_vadjustment().connect("changed", lambda a: GLib.idle_add(lambda: a.set_value(a.get_upper() - a.get_page_size()) and False))
        self.entry = Gtk.Entry(placeholder_text="Ask or give a command", hexpand=True, css_classes=["nx-search"])
        self.entry.connect("activate", lambda *_: self.send())
        self.go = button("go-up-symbolic", tip="Send", click=self.send, css=("circular", "suggested-action"))
        head = box(Gtk.Image(icon_name="ashref-spark-symbolic", pixel_size=22, css_classes=["spark"], valign=Gtk.Align.CENTER),
                   box(label("Assistant", "h2"), self.where, vertical=True, hexpand=True),
                   button("edit-clear-all-symbolic", tip="New conversation", click=self.reset, css=("flat", "circular")),
                   button("emblem-system-symbolic", tip="Assistant settings", click=lambda: (self.close_panel(), shell.settings_page("assistant")), css=("flat", "circular")),
                   css=("nx-foot",), spacing=8)
        self.chips = (Adw.WrapBox(child_spacing=6, line_spacing=6, natural_line_length=380, css_classes=["chips"]) if hasattr(Adw, "WrapBox")
                      else Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, column_spacing=6, row_spacing=6, css_classes=["chips"]))
        for text in STARTERS + (QUESTIONS if shell.settings.get("ai.provider") != "builtin" or localai.fits(localai.MODELS["small"]) else ()):
            self.chips.append(button(label=text, click=lambda text=text: self.send(text), css=("chip",)))
        self.card.append(head)
        self.card.append(self.scroll)
        self.card.append(self.chips)
        self.card.append(box(self.entry, self.go, spacing=8, css=("nx-searchbar",)))
        self.card.set_size_request(420, -1)
        shell.settings.on_change(lambda k, _v: k.startswith("ai.") and self.connect_backend())
        self.connect_backend()
        earlier = self.memory.load() if shell.settings.get("ai.remember") else []
        for who, text in earlier[-40:]:
            self.say(who, text)
        if not earlier:
            self.say("bot", "Hello. Ask me to do something on this computer, or pick one of the suggestions below.")
        self.chips.set_visible(not earlier)
        if shell.settings.get("ai.provider") == "builtin" and not self.model().ready() and not earlier:
            self.show_setup(ask=True)

    def model(self) -> localai.Model:
        return localai.MODELS[self.shell.settings.get("ai.local_model")]

    def show_setup(self, ask: bool = False, error=None):
        """The card that offers the language model, and then shows how far its download is."""
        if self.setup is not None and self.setup.get_parent():
            self.log.remove(self.setup)
        self.setup = None
        now = self.fetch.model
        if now is None and not ask and error is None:
            if self.model().ready():
                self.connect_backend()
                self.say("bot", "I'm ready. Ask me anything, in your own language.")
            return
        rows = box(vertical=True, spacing=10, css=("bubble", "ask", "setup"))
        if now:
            bar = Gtk.ProgressBar(fraction=self.fetch.done, hexpand=True, valign=Gtk.Align.CENTER)
            rows.append(label("Setting up the AI", "heading"))
            rows.append(bar)
            rows.append(box(label(f"{self.fetch.done * now.size / 1e9:.2f} of {now.size / 1e9:.1f} GB", ("dim", "small"), hexpand=True), button(label="Stop", click=self.fetch.stop.set, css=("small",)), spacing=8))
        elif not localai.fits(localai.MODELS["small"]):
            rows.append(label("This computer has too little memory for the AI model, so I only carry out commands. Claude or an Ollama server can answer questions: see the assistant's settings.", wrap=True, max_width_chars=40))
        else:
            rows.append(label("Turn on the AI", "heading"))
            rows.append(label("With a language model I can answer questions, explain, write and translate. It is downloaded once and then runs on this computer: what you write to it stays here. "
                              "It is a small model, so check what matters.", wrap=True, max_width_chars=40))
            chosen = self.shell.settings.get("ai.local_model")
            first = None
            for m in localai.MODELS.values():
                b = Gtk.CheckButton(label=f"{m.title} · {m.size / 1e9:.1f} GB", active=m.ident == chosen, group=first, sensitive=localai.fits(m), tooltip_text=m.about)
                first = first or b
                b.connect("toggled", lambda b, m=m: b.get_active() and self.shell.settings.set("ai.local_model", m.ident))
                rows.append(b)
                rows.append(label(m.about, ("dim", "small"), wrap=True, margin_start=28))
            wiki = Gtk.CheckButton(label="Look facts up on Wikipedia", active=True)
            rows.append(wiki)
            rows.append(label("Sends the main words of a question, never the conversation.", ("dim", "small"), wrap=True, margin_start=28))
            if error:
                rows.append(label(str(error) if isinstance(error, localai.LocalError) else "The download didn't finish.", ("error", "small"), wrap=True, max_width_chars=40))
            rows.append(button(label="Download and turn on", css=("suggested-action",), click=lambda: (self.shell.settings.set("ai.lookup", wiki.get_active()), self.fetch.begin(self.model()))))
        self.setup = rows
        self.log.append(rows)

    def connect_backend(self):
        s = self.shell.settings
        self.backend = None
        self.where.set_label({"builtin": ("Runs on this computer" + (", looks facts up on Wikipedia" if s.get("ai.lookup") else ", nothing leaves it")) if self.model().ready() else "Commands. The AI isn't set up yet",
                              "local-commands": "Offline commands. Nothing leaves this computer.",
                              "anthropic": f"Claude ({s.get('ai.model')}). Messages are sent to Anthropic" + (", and it may search the web." if s.get("ai.web_search") else "."),
                              "ollama": f"{s.get('ai.ollama_model') or 'Ollama'}, on this computer. Nothing leaves it." if re.match(r"https?://(127\.0\.0\.1|localhost)[:/]", s.get("ai.ollama_url")) else f"Ollama at {s.get('ai.ollama_url')}"}[s.get("ai.provider")])
        if not s.get("ai.remember"):
            self.memory.clear()

    def refresh(self):
        self.place("side")
        self.entry.grab_focus()

    def reset(self):
        self.stop.set()
        if self.backend:
            self.backend.reset()
        self.memory.clear()
        ui.clear(self.log)
        self.setup = None
        self.chips.set_visible(True)

    def say(self, who: str, text: str) -> Gtk.Label:
        l = label("", ("bubble", who), wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True, max_width_chars=44, xalign=0,
                  halign=Gtk.Align.END if who == "me" else Gtk.Align.START)
        l.set_focusable(False)
        self.show_text(l, text, rich=who == "bot")
        self.log.append(l)
        return l

    @staticmethod
    def show_text(bubble: Gtk.Label, text: str, rich: bool = True) -> None:
        """Answers show light Markdown. Text that would not parse as markup is shown as it is."""
        if rich:
            marked = ai.markup(text)
            try:
                Pango.parse_markup(ai.without_links(marked), -1, "\0")
                bubble.set_markup(marked)
                return
            except GLib.Error:
                pass
        bubble.set_text(text)

    def send(self, typed: str | None = None):
        if self.running:
            self.stop.set()
            return
        text = (typed if typed is not None else self.entry.get_text()).strip()
        if not text:
            return
        if typed is None:
            self.entry.set_text("")
        self.chips.set_visible(False)
        self.say("me", text)
        bubble, parts = self.say("bot", "…"), []
        bubble.add_css_class("thinking")
        self.running, self.stop = True, threading.Event()
        self.go.set_icon_name("media-playback-stop-symbolic")
        stop, remember = self.stop, bool(self.shell.settings.get("ai.remember"))

        def on_text(piece):
            parts.append(piece)
            GLib.idle_add(lambda: (bubble.remove_css_class("thinking"), self.show_text(bubble, "".join(parts).strip() or "…")) and False)

        def work():
            if self.backend is None:
                self.backend = ai.create(self.shell.settings, self.tools, self.memory.context() if remember else None)
            self.backend.ask(text, on_text, self.confirm, stop.is_set)

        def finish(error=None):
            self.running = False
            self.go.set_icon_name("go-up-symbolic")
            bubble.remove_css_class("thinking")
            answer = "".join(parts).strip()
            if not answer:
                self.log.remove(bubble)
            elif remember and not error:
                self.memory.add("me", text)
                self.memory.add("bot", answer)
            if isinstance(error, ai.NeedsModel):
                self.show_setup(ask=True)
            elif error:
                self.say("error", str(error) if isinstance(error, ai.AIError) else "Something went wrong. Details are in the system log.")
                if not isinstance(error, ai.AIError):
                    self.shell.log.error("assistant", exc_info=error)
        ui.run_async(work, lambda _r: finish(), finish)

    def confirm(self, tool: ai.Tool, args: dict) -> bool:
        """Called on the worker thread. Shows an Allow/Decline card and waits for the answer."""
        done, answer, shown = threading.Event(), {"ok": False}, []

        def ask():
            if tool.name == "run_command":         # the whole command, exactly as it would run
                risky = RISKY.search(args["command"])
                card = box(label("Run this command?", "heading"), label(visible(args["command"]), ("mono", "command"), wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=38, selectable=True, xalign=0),
                           label("It can delete or change files. Allow it only if you know what it does." if risky else "It runs with your rights, in your home folder.", ("error",) if risky else ("dim", "small"), wrap=True, max_width_chars=38, xalign=0),
                           vertical=True, spacing=8, css=("bubble", "ask"))
            else:
                card = box(label(DESCRIBE[tool.name](args) + "?", wrap=True, max_width_chars=38, xalign=0), vertical=True, spacing=8, css=("bubble", "ask"))

            def reply(ok):
                answer["ok"] = ok
                self.log.remove(card)
                self.say("did", ("Allowed: " if ok else "Declined: ") + DESCRIBE[tool.name](args))
                done.set()
            card.append(box(button(label="Allow", click=lambda: reply(True), css=("suggested-action", "small")),
                            button(label="Decline", click=lambda: reply(False), css=("small",)), spacing=6))
            self.log.append(card)
            shown.append(card)
            return False
        GLib.idle_add(ask)
        while not done.wait(0.2):
            if self.stop.is_set():                       # the question goes with it: a yes would no longer do anything
                GLib.idle_add(lambda: [self.log.remove(c) for c in shown if c.get_parent()] and False)
                return False
        return answer["ok"]
