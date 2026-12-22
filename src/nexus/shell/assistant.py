"""Assistant side panel and the desktop tools it can use."""
from __future__ import annotations

import datetime as dt
import threading

import psutil

from ..core import ai, calendar, fileops, notes, system, ui
from ..core.index import Index
from ..core.ui import Adw, GLib, Gtk, Pango, box, button, label
from .layer import Overlay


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
        on_main(lambda: shell.settings.set("appearance.scheme", scheme))
        return f"Switched to {scheme} mode."

    def set_volume(percent: int) -> str:
        system.set_volume(max(0, min(100, percent)))
        return f"Volume set to {max(0, min(100, percent))}%."

    def search_files(query: str) -> str:
        ix = Index()
        found = ix.search(query, 10)
        ix.close()
        return "\n".join(found) if found else f"No files match “{query}”."

    def create_note(text: str) -> str:
        store = notes.Notes()
        store.add(text)
        store.db.close()
        return "Saved to Notes."

    def add_event(title: str, start: str, minutes: int) -> str:
        begin = dt.datetime.fromisoformat(start).replace(tzinfo=None)
        calendar.Calendar().put(title, begin, begin + dt.timedelta(minutes=max(5, min(minutes, 1440))))
        return f"Added “{title}” on {begin:%A, %-d %B at %H:%M}."

    def system_status() -> str:
        m, d, s = psutil.virtual_memory(), psutil.disk_usage("/"), system.summary()
        b = system.battery()
        h = fileops.human_size
        return "\n".join(filter(None, [f"{s['os']}, Linux {s['kernel']}", f"Time: {dt.datetime.now():%A, %-d %B %Y, %H:%M}",
                                       f"Processor: {s['cpu']}, {psutil.cpu_percent(0.3):.0f}% busy",
                                       f"Memory: {h(m.total - m.available)} of {h(m.total)} used", f"Disk: {h(d.free)} of {h(d.total)} free",
                                       f"Battery: {b['percent']}%{' (charging)' if b['charging'] else ''}" if b else ""]))
    text = {"type": "string"}
    return [
        ai.Tool("open_app", "Open an installed application by its name.", {"name": text}, open_app),
        ai.Tool("set_theme", "Switch the desktop between dark and light mode.", {"scheme": {"type": "string", "enum": ["dark", "light"]}}, set_theme),
        ai.Tool("set_volume", "Set the output volume in percent, 0 to 100.", {"percent": {"type": "integer"}}, set_volume),
        ai.Tool("search_files", "Search the names and text of files in the user's home folder. Returns up to 10 paths.", {"query": text}, search_files),
        ai.Tool("create_note", "Save a note in the Notes app.", {"text": text}, create_note),
        ai.Tool("add_event", "Add a calendar event. start is local time in ISO 8601, for example 2026-03-14T15:00. Call system_status first if you need today's date.",
                {"title": text, "start": text, "minutes": {"type": "integer"}}, add_event),
        ai.Tool("system_status", "Read the current time, OS version, processor, memory, disk and battery state.", {}, system_status),
    ]


DESCRIBE = {"open_app": lambda a: f"Open “{a['name']}”", "set_theme": lambda a: f"Switch to {a['scheme']} mode",
            "set_volume": lambda a: f"Set the volume to {a['percent']}%", "search_files": lambda a: f"Search your files for “{a['query']}” and share the matching file names with the model",
            "create_note": lambda a: f"Save a note: “{a['text'][:200]}”", "add_event": lambda a: f"Add “{a['title']}” to your calendar at {a['start']}",
            "system_status": lambda _a: "Share this computer's hardware and usage summary with the model"}


class Assistant(Overlay):
    kind = "assistant"

    def __init__(self, shell):
        super().__init__(shell)
        self.tools = make_tools(shell)
        self.backend = None
        self.stop = threading.Event()
        self.running = False
        self.where = label(css=("dim", "small"))
        self.log = box(vertical=True, spacing=10, css=("pad",), valign=Gtk.Align.END, vexpand=True)
        self.scroll = Gtk.ScrolledWindow(child=self.log, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroll.get_vadjustment().connect("changed", lambda a: a.set_value(a.get_upper()))
        self.entry = Gtk.Entry(placeholder_text="Ask or give a command", hexpand=True, css_classes=["nx-search"])
        self.entry.connect("activate", lambda *_: self.send())
        self.go = button("go-up-symbolic", tip="Send", click=self.send, css=("circular", "suggested-action"))
        head = box(box(label("Assistant", "h2"), self.where, vertical=True, hexpand=True),
                   button("edit-clear-all-symbolic", tip="New conversation", click=self.reset, css=("flat", "circular")),
                   button("emblem-system-symbolic", tip="Assistant settings", click=lambda: (self.close_panel(), shell.settings_page("assistant")), css=("flat", "circular")), css=("nx-foot",), spacing=4)
        self.card.append(head)
        self.card.append(self.scroll)
        self.card.append(box(self.entry, self.go, spacing=8, css=("nx-searchbar",)))
        self.card.set_size_request(400, -1)
        shell.settings.on_change(lambda k, _v: k.startswith("ai.") and self.connect_backend())
        self.connect_backend()
        self.say("bot", ai.Offline.HELP if shell.settings.get("ai.provider") == "local-commands" else "How can I help?")

    def connect_backend(self):
        s = self.shell.settings
        self.backend = None
        self.where.set_label({"local-commands": "Offline commands. Nothing leaves this computer.",
                              "anthropic": f"Claude ({s.get('ai.model')}). Messages are sent to Anthropic.",
                              "ollama": f"Ollama at {s.get('ai.ollama_url')}"}[s.get("ai.provider")])

    def refresh(self):
        self.place("end", "fill")
        self.entry.grab_focus()

    def reset(self):
        self.stop.set()
        if self.backend:
            self.backend.reset()
        ui.clear(self.log)

    def say(self, who: str, text: str) -> Gtk.Label:
        l = label(text, ("bubble", who), wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, selectable=True, max_width_chars=42,
                  halign=Gtk.Align.END if who == "me" else Gtk.Align.START)
        l.set_focusable(False)
        self.log.append(l)
        return l

    def send(self):
        if self.running:
            self.stop.set()
            return
        text = self.entry.get_text().strip()
        if not text:
            return
        self.entry.set_text("")
        self.say("me", text)
        bubble, parts = self.say("bot", "…"), []
        self.running, self.stop = True, threading.Event()
        self.go.set_icon_name("media-playback-stop-symbolic")
        stop = self.stop

        def on_text(piece):
            parts.append(piece)
            GLib.idle_add(lambda: bubble.set_label("".join(parts).strip() or "…") or False)

        def work():
            if self.backend is None:
                self.backend = ai.create(self.shell.settings, self.tools)
            self.backend.ask(text, on_text, self.confirm, stop.is_set)

        def finish(error=None):
            self.running = False
            self.go.set_icon_name("go-up-symbolic")
            if not "".join(parts).strip():
                self.log.remove(bubble)
            if error:
                self.say("error", str(error) if isinstance(error, ai.AIError) else "Something went wrong. Details are in the system log.")
                if not isinstance(error, ai.AIError):
                    self.shell.log.error("assistant", exc_info=error)
        ui.run_async(work, lambda _r: finish(), finish)

    def confirm(self, tool: ai.Tool, args: dict) -> bool:
        """Called on the worker thread. Shows an Allow/Decline card and waits for the answer."""
        done, answer = threading.Event(), {"ok": False}

        def ask():
            card = box(label(DESCRIBE[tool.name](args) + "?", wrap=True, max_width_chars=38), vertical=True, spacing=8, css=("bubble", "ask"))

            def reply(ok):
                answer["ok"] = ok
                self.log.remove(card)
                self.say("did", ("Allowed: " if ok else "Declined: ") + DESCRIBE[tool.name](args))
                done.set()
            card.append(box(button(label="Allow", click=lambda: reply(True), css=("suggested-action", "small")),
                            button(label="Decline", click=lambda: reply(False), css=("small",)), spacing=6))
            self.log.append(card)
            return False
        GLib.idle_add(ask)
        while not done.wait(0.2):
            if self.stop.is_set():
                return False
        return answer["ok"]
