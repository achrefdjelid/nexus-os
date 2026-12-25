"""Optional parts of the system: developer tools, the graphics driver, the offline assistant and the link to a phone.

The groups at the top are also used by the Welcome tour, so both show the same state and do the same work."""
from __future__ import annotations

import os
import pwd
import grp
from pathlib import Path

from ..core import ollama, phone, sets, system
from ..core.ui import Adw, GLib, Gtk, button, label, run_async
from .widgets import Page, Rows, note

GB = 1e9


def live() -> bool:
    return Path("/run/live/medium").exists()


class Follow:
    """Calls `look` twice a second while its widget is on screen."""

    def __init__(self, widget: Gtk.Widget, look):
        self.look, self.timer = look, 0
        widget.connect("map", lambda *_: self.on())
        widget.connect("unmap", lambda *_: self.off())

    def on(self):
        self.look()
        self.timer = self.timer or GLib.timeout_add(500, lambda: self.look() or True)

    def off(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0


def progress_row() -> tuple[Adw.ActionRow, Gtk.ProgressBar]:
    row, bar = Adw.ActionRow(), Gtk.ProgressBar(valign=Gtk.Align.CENTER, width_request=220)
    row.add_suffix(bar)
    return row, bar


class SetsGroup(Adw.PreferencesGroup):
    """Sets of programs, each with its own switch between "there" and "not there", and one key for all that are missing."""

    def __init__(self, app, names: list[str], title: str, about: str, together: str = ""):
        super().__init__(title=title, description=about)
        self.app, self.names, self.have, self.last = app, names, {}, None
        self.all = button(label=together, css=("suggested-action",), click=lambda: self.change([n for n in names if not self.have.get(n)], True))
        if together:
            self.set_header_suffix(self.all)
        self.now, self.bar = progress_row()
        self.add(self.now)
        self.rows = {}
        for n in names:
            s = sets.SETS[n]
            row = Adw.ActionRow(title=s.title, subtitle=GLib.markup_escape_text(s.about))
            row.add_prefix(Gtk.Image(icon_name=s.icon))
            key = button(label="Install", click=lambda n=n: self.pressed(n))
            key.set_valign(Gtk.Align.CENTER)
            row.add_suffix(key)
            self.add(row)
            self.rows[n] = row, key
        self.together = together
        Follow(self, self.look)

    def look(self):
        """The state file says what is going on; dpkg's list, read when that changes, says what is there."""
        now = sets.state()
        busy = sets.busy()
        mine = [n for n in now.get("names", []) if n in self.names]
        self.now.set_visible(bool(mine) and (busy or now.get("phase") == "failed"))
        if mine:
            what = ", ".join(sets.SETS[n].title for n in mine)
            words = {"download": "Downloading", "install": "Installing" if now.get("on") else "Removing", "settle": "Building the driver for this computer"}
            self.now.set_title(GLib.markup_escape_text(words[now["phase"]] if busy else "That didn't work"))
            self.now.set_subtitle(GLib.markup_escape_text(what if busy else now.get("error", "")))
            self.bar.set_visible(busy)
            self.bar.set_fraction(min(1.0, now.get("share", 0)))
        mark = (now.get("phase"), busy, now.get("names"), now.get("on"))
        if mark != self.last:
            self.last = mark
            run_async(lambda: {n: sets.installed(n) for n in self.names}, lambda have: self.show_have(have, busy))

    def show_have(self, have: dict, busy: bool):
        self.have = have
        for n, (row, key) in self.rows.items():
            s = sets.SETS[n]
            row.set_subtitle(GLib.markup_escape_text(s.about + (" · Installed" if have[n] else f" · about {s.download} MB to download")))
            key.set_label("Remove" if have[n] else "Install")
            key.set_sensitive(not busy and not live())
        missing = [n for n in self.names if not have[n]]
        self.all.set_visible(bool(self.together) and len(missing) > 1)
        self.all.set_label(f"{self.together} · about {sum(sets.SETS[n].download for n in missing)} MB")
        self.all.set_sensitive(not busy and not live())
        self.changed(have)

    def changed(self, have: dict):
        """For whoever shows more than the rows."""

    def pressed(self, name: str):
        s = sets.SETS[name]
        if self.have.get(name):
            self.app.confirm(f"Remove {s.title}?", "Your own files and projects stay.", "Remove", lambda: self.change([name], False))
        else:
            self.change([name], True)

    def change(self, names: list[str], on: bool):
        if not names:
            return
        self.last = None
        run_async(lambda: system.ashrefd("ChangeSets", "asb", names, on), lambda _r: self.look(),
                  lambda e: self.app.error("That couldn't be started", e) if "wasn't authorized" not in str(e) else None)


def driver_words(card: dict | None) -> tuple[str, str]:
    """What is known about the graphics card, in words: title and text."""
    if card is None:
        names = system.gpu_names()
        return (names[0] if names else "Graphics"), "The drivers for this card are part of the system. There is nothing to install."
    name = next((n for n in system.gpu_names() if "NVIDIA" in n), "NVIDIA graphics card")
    if card["driver"] == "nvidia":
        return name, "Runs with NVIDIA's own driver."
    if not card["fits"]:
        return name, ("This card is newer than the driver Debian offers, so it stays with the free one for now." if card["newer"]
                      else "NVIDIA no longer supports this card in its current driver, so it stays with the free one.")
    return name, "Runs with the free driver. NVIDIA's own one is much faster, also for web pages, films and games."


class DriverGroup(SetsGroup):
    def __init__(self, app):
        self.card = sets.nvidia_card()
        super().__init__(app, ["nvidia"] if self.card and (self.card["fits"] or self.card["driver"] == "nvidia") else [], "Graphics driver", "")
        self.head = Adw.ActionRow(title="…")
        self.head.add_prefix(Gtk.Image(icon_name="ashref-chip-symbolic"))
        self.add(self.head)
        self.after = Adw.ActionRow(visible=False, subtitle_lines=12)
        self.after.add_suffix(b := button(label="Restart…", click=self.restart, css=("suggested-action",)))
        b.set_valign(Gtk.Align.CENTER)
        self.add(self.after)
        if self.rows:
            self.add(Adw.ActionRow(title="What happens", subtitle="A snapshot is taken first. The driver is then built for this computer, which takes a few minutes, and the computer has to restart. "
                                                                  "If the picture fails afterwards, choose “safe graphics” in the start menu and remove the driver here.", subtitle_lines=6))
        run_async(lambda: driver_words(self.card), lambda w: (self.head.set_title(GLib.markup_escape_text(w[0])), self.head.set_subtitle(GLib.markup_escape_text(w[1]))))

    def changed(self, have):
        now = sets.state()
        mine = "nvidia" in now.get("names", []) and now.get("phase") == "done" and now.get("restart") and not restarted_since(now.get("time", 0))
        self.after.set_visible(bool(mine))
        code = now.get("code", "")
        if mine and code and now.get("on"):
            self.after.set_title(f"Code for the next start: {code}")
            self.after.set_subtitle("Secure Boot is on, so the computer asks once whether it may trust this driver. Write the code down, or take a picture of it. After the restart a blue screen appears and waits:\n"
                                    "1. Choose “Enroll MOK” with the arrow keys and press Enter.\n2. Choose “Continue”, then “Yes”.\n3. Type the code and press Enter. Nothing is shown while you type.\n4. Choose “Reboot”.")
        elif mine:
            self.after.set_title("Restart to finish")
            self.after.set_subtitle("The driver changes with the next start.")

    def restart(self):
        self.app.confirm("Restart now?", "Save your work first. Write the code down if one is shown.", "Restart", lambda: run_async(
            lambda: system.call("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "Reboot", "b", True),
            failed=lambda e: self.app.error("The computer didn't restart", e)), destructive=False)


def restarted_since(when: float) -> bool:
    import psutil
    return psutil.boot_time() > when


class OfflineGroup(Adw.PreferencesGroup):
    """The offline assistant (Ollama): what suits this computer, what would be downloaded, and the switch."""

    def __init__(self, app):
        super().__init__(title="Offline assistant", description="An AI model that runs on this computer with Ollama. It is off until you turn it on, and after the download it works without internet. "
                                                                "It never runs a command before you have seen it and allowed it.")
        self.app, self.settings, self.here, self.mark = app, app.settings, None, None
        self.advice = Adw.ActionRow(title="Looking at this computer…", subtitle_lines=6)
        self.advice_icon = Gtk.Image(icon_name="ashref-chip-symbolic")
        self.advice.add_prefix(self.advice_icon)
        self.add(self.advice)
        self.switch = Adw.SwitchRow(title="Offline assistant", subtitle="Answers questions and carries out what you allow. Off frees its memory; the files stay.", visible=False)
        self.switch.connect("notify::active", self.switched)
        self.add(self.switch)
        self.now, self.bar = progress_row()
        stop = button(label="Stop", click=lambda: (ollama.cancel(), self.look()))
        stop.set_valign(Gtk.Align.CENTER)
        self.now.add_suffix(stop)
        self.stop = stop
        self.now.set_visible(False)
        self.add(self.now)
        self.rows = {}
        for m in ollama.MODELS:
            row = Adw.ActionRow(title=m.title, subtitle=m.about, subtitle_lines=3)
            use = button(label="Download", click=lambda m=m: self.use(m))
            drop = button("user-trash-symbolic", tip="Delete this model", css=("flat",), click=lambda m=m: self.drop(m))
            for b in (use, drop):
                b.set_valign(Gtk.Align.CENTER)
                row.add_suffix(b)
            self.add(row)
            self.rows[m.name] = row, use, drop
        self.gone = Adw.ActionRow(title="Remove it completely", visible=False)
        b = button(label="Remove…", css=("destructive-action",), click=self.remove)
        b.set_valign(Gtk.Align.CENTER)
        self.gone.add_suffix(b)
        self.add(self.gone)
        self.loading, self.have = False, []
        Follow(self, self.look)
        run_async(ollama.here, self.show_here)

    def show_here(self, here: dict):
        self.here = here
        gpu = here["gpu"]["name"]
        self.advice.set_title(here["title"])
        self.advice.set_subtitle(GLib.markup_escape_text(here["text"] + (f" Graphics: {gpu}." if gpu else "")))
        self.advice_icon.set_from_icon_name("dialog-warning-symbolic" if here["level"] == "no" else "ashref-chip-symbolic")
        self.mark = None
        self.look()

    def look(self):
        now, busy = ollama.state(), ollama.busy()
        self.now.set_visible(busy or now.get("phase") == "failed")
        self.bar.set_visible(busy); self.stop.set_visible(busy)
        if busy:
            m = ollama.model(now.get("model", ""))
            self.now.set_title({"download": "Downloading the engine", "unpack": "Unpacking the engine", "model": "Downloading the model"}[now["phase"]])
            self.now.set_subtitle(f"{now.get('done', 0) / GB:.2f} of {now.get('total', 0) / GB:.1f} GB" + (f" · {m.title}" if m else "") + ". You can close this window.")
            self.bar.set_fraction(min(1.0, now.get("share", 0)))
        elif now.get("phase") == "failed":
            self.now.set_title("The download didn't finish")
            self.now.set_subtitle(GLib.markup_escape_text(now.get("error", "")))
        mark = now.get("phase"), busy, self.settings.get("ai.provider"), self.settings.get("ai.ollama_model")
        if mark != self.mark:
            self.mark = mark
            run_async(self.read, self.show_have)

    @staticmethod
    def read() -> dict:
        there = ollama.installed()
        found = {"there": there, "on": there and ollama.running(), "space": ollama.space() if there else 0, "have": ollama.on_disk() if there else []}
        return found

    def show_have(self, found: dict):
        self.have, busy, there = found["have"], ollama.busy(), found["there"]
        ours = self.settings.get("ai.provider") == "ollama" and self.settings.get("ai.ollama_url") == ollama.URL
        self.loading = True
        self.switch.set_visible(there and bool(self.have) and not busy)
        self.switch.set_active(found["on"] and ours)
        self.loading = False
        self.gone.set_visible(there and not busy)
        self.gone.set_subtitle(f"Frees {found['space'] / GB:.1f} GB. Commands go on working without it.")
        for m in ollama.MODELS:
            row, use, drop = self.rows[m.name]
            has, best = m.name in self.have, self.here and self.here["model"] == m.name and self.here["level"] != "no"
            size = "On this computer" if has else f"{m.size / GB:.1f} GB" + ("" if there else f" + {ollama.SIZE / GB:.1f} GB for the engine, once") + " to download"
            row.set_subtitle(GLib.markup_escape_text(f"{m.about}.\n{size}" + (" · Suits this computer" if best else "")))
            used = has and ours and self.settings.get("ai.ollama_model") == m.name
            use.set_label("In use" if used else "Use" if has else "Download")
            use.set_sensitive(not busy and not used and not live())
            use.set_css_classes(["suggested-action"] if best and not has else [])
            drop.set_visible(has and not busy)

    def use(self, m):
        if m.name in self.have:
            self.settings.update({"ai.provider": "ollama", "ai.ollama_url": ollama.URL, "ai.ollama_model": m.name})
            return self.run(lambda: ollama.switch(True))
        total, here = ollama.needed(m.name), self.here or {}
        need = (here.get("memory", 0) / 1024 ** 3) < {8: 7, 16: 14.5}[m.memory]
        body = f"{total / GB:.1f} GB are downloaded once: " + (f"{ollama.SIZE / GB:.1f} GB for the engine and {m.size / GB:.1f} GB for the model." if not ollama.installed() else "the model.") + " After that it works without internet."
        if need:
            body += f"\n\nNot recommended: this model needs {m.memory} GB of memory and this computer has {here.get('memory', 0) / 1024 ** 3:.1f} GB. It can become very slow, and programs may close by themselves."
        self.app.confirm(f"Download “{m.title}”?" if not need else "Download it all the same?", body, f"Download {total / GB:.1f} GB", lambda: self.run(lambda: ollama.start(m.name)), destructive=need)

    def run(self, work):
        def done(_r=None):
            self.mark = None
            self.look()
        run_async(work, done, lambda e: (self.app.error("That didn't work", e), done()))

    def switched(self, row, _p):
        if self.loading:
            return
        on = row.get_active()
        if on:
            name = self.settings.get("ai.ollama_model")
            self.settings.update({"ai.provider": "ollama", "ai.ollama_url": ollama.URL, "ai.ollama_model": name if name in self.have else self.have[0]})
        else:
            self.settings.set("ai.provider", "local-commands")
        self.run(lambda: ollama.switch(on))

    def drop(self, m):
        self.app.confirm(f"Delete “{m.title}”?", f"This frees {m.size / GB:.1f} GB. It can be downloaded again.", "Delete", lambda: self.run(lambda: ollama.drop(m.name)))

    def remove(self):
        def gone():
            ollama.remove()
        def go():
            if self.settings.get("ai.provider") == "ollama":
                self.settings.update({"ai.provider": "local-commands", "ai.ollama_model": ""})
            self.run(gone)
        self.app.confirm("Remove the offline assistant?", "The engine and all of its models are deleted from this computer. Your conversations stay until you clear them.", "Remove", go)


# ------------------------------------------------------------------------------------------------------------- pages
def in_docker() -> bool:
    try:
        return pwd.getpwuid(os.getuid()).pw_name in grp.getgrnam("docker").gr_mem
    except KeyError:
        return False


class Developer(Page):
    def build(self):
        if live():
            note(self.group(), "Install Ashref OS first", "The live system forgets everything when it is switched off, so nothing can be added to it.", "dialog-information-symbolic")
        self.sets = SetsGroup(self.app, sets.DEVELOPER, "Developer pack", "Everything is optional. The programs come from the Debian archive, Visual Studio Code from Microsoft's own, and they are updated with the system.", "Install all")
        self.add(self.sets)
        self.add(SetsGroup(self.app, sets.DESIGNER, "Designer pack", "For pictures, drawings, 3D, print and film. All of it is free and comes from the Debian archive.", "Install all"))
        g = self.docker = self.group("Docker")
        self.access = Adw.SwitchRow(title="Use Docker without sudo", subtitle="Whoever can do that can also change everything on this computer, so it asks for your password. It counts from your next sign-in.")
        self.access.connect("notify::active", self.set_access)
        g.add(self.access)
        self.loading = False
        self.sets.changed = lambda have: self.show_docker(have.get("docker", False))
        self.docker.set_visible(False)

    def show_docker(self, there: bool):
        self.docker.set_visible(there)
        self.loading = True
        self.access.set_active(in_docker())
        self.loading = False

    def set_access(self, row, _p):
        if self.loading:
            return
        on = row.get_active()
        self.run(lambda: system.ashrefd("SetContainerAccess", "b", on), lambda _r: self.app.toast("It counts from your next sign-in"), "That wasn't changed", after=lambda: self.show_docker(True))


class Driver(Page):
    def build(self):
        self.add(DriverGroup(self.app))


KINDS = {"phone": "phone-symbolic", "smartphone": "phone-symbolic", "tablet": "computer-apple-ipad-symbolic", "laptop": "computer-symbolic", "desktop": "computer-symbolic"}


class Phone(Page):
    def build(self):
        self.sets = SetsGroup(self.app, ["phone"], "Phone link", "Send files, share the clipboard, see the phone's battery and notifications, and make it ring, over your own Wi-Fi and without an account.")
        self.sets.changed = lambda have: self.show_there(have["phone"])
        self.add(self.sets)
        self.on_group = self.group()
        self.on = self.switch(self.on_group, "phone.on", "Phone link is on", "Off, nothing of it runs and your phone can't reach this computer.")
        self.on.connect("notify::active", lambda *_: GLib.timeout_add(1500, self.refresh) and None)
        self.devices_group = self.group("Phones", suffix=button("view-refresh-symbolic", tip="Look again", css=("flat",), click=self.again))
        self.devices = Rows(self.devices_group)
        g = self.guide = self.group("Connect your phone")
        for n, (title, text) in enumerate((("Install “KDE Connect” on the phone", "It is free, in Google Play, F-Droid and the App Store."),
                                           ("Use the same network", "Phone and computer must be on the same Wi-Fi or router. Guest networks often keep devices apart."),
                                           ("Open the app and choose this computer", "Then press “Request pairing” there, or “Pair” here."),
                                           ("Compare the code on both", "Accept only when both show the same code. After that they find each other by themselves.")), 1):
            row = Adw.ActionRow(title=title, subtitle=text)
            row.add_prefix(label(str(n), ("heading",), width_chars=2))
            g.add(row)
        g = self.wall = self.group("Firewall")
        note(g, "Only your own network can reach it", f"Ports {sets.PHONE_PORTS.replace(':', '–')} are open to addresses of home and office networks, never to the internet. Removing the phone link closes them.", "security-high-symbolic")
        self.there, self.timer = False, 0

    def show_there(self, there: bool):
        self.there = there
        for g in (self.on_group, self.devices_group, self.guide, self.wall):
            g.set_visible(there)
        self.refresh()

    def shown(self):
        self.timer = self.timer or GLib.timeout_add(2500, lambda: self.refresh() or True)

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def again(self):
        run_async(phone.look, lambda _r: self.refresh(), lambda _e: self.refresh())

    def refresh(self) -> bool:
        if self.there and self.settings.get("phone.on"):
            run_async(phone.devices, self.show_devices, lambda _e: self.devices.set([Adw.ActionRow(title="Starting…", subtitle="The phone link isn't answering yet.")]))
        else:
            self.devices.set([Adw.ActionRow(title="The phone link is off")])
        return False

    def show_devices(self, found: list[dict]):
        rows = []
        for d in found:
            words = [d["type"].capitalize()]
            if not d["reachable"]:
                words.append("not in reach")
            elif d["paired"]:
                words.append("connected")
            if d["battery"] is not None:
                words.append(f"battery {d['battery']}%" + (", charging" if d["charging"] else ""))
            if d["asks"] or d["asked"]:
                words = [("It wants to pair. " if d["asks"] else "Accept on the phone. ") + f"Both must show the code {d['code']}"]
            row = Adw.ActionRow(title=GLib.markup_escape_text(d["name"]), subtitle=GLib.markup_escape_text(" · ".join(words)))
            row.add_prefix(Gtk.Image(icon_name=KINDS.get(d["type"], "phone-symbolic")))
            keys = []
            if d["asks"]:
                keys = [("Accept", "acceptPairing", ("suggested-action",)), ("Decline", "cancelPairing", ())]
            elif d["asked"]:
                keys = [("Cancel", "cancelPairing", ())]
            elif not d["paired"]:
                keys = [("Pair", "requestPairing", ("suggested-action",))]
            for text, method, css in keys:
                b = button(label=text, css=css, click=lambda d=d, method=method: self.act(lambda: phone.device(d["id"], method)))
                b.set_valign(Gtk.Align.CENTER)
                row.add_suffix(b)
            if d["paired"]:
                more = [("ashref-bell-symbolic", "Make it ring", lambda d=d: self.act(lambda: phone.ring(d["id"]))), ("edit-paste-symbolic", "Send the clipboard", lambda d=d: self.act(lambda: phone.clipboard(d["id"]))),
                        ("document-send-symbolic", "Send files…", lambda d=d: self.send(d))] if d["reachable"] else []
                for icon, tip, run in (*more, ("user-trash-symbolic", "Forget this phone", lambda d=d: self.app.confirm(f"Forget “{d['name']}”?", "It has to be paired again to connect.", "Forget", lambda: self.act(lambda: phone.device(d["id"], "unpair"))))):
                    b = button(icon, tip=tip, css=("flat",), click=run)
                    b.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(b)
            rows.append(row)
        self.devices.set(rows or [Adw.ActionRow(title="No phone in sight", subtitle="Open KDE Connect on the phone. Both must be on the same network.")])

    def act(self, work):
        self.run(work, lambda _r: GLib.timeout_add(600, self.refresh) and None)

    def send(self, d):
        def chosen(dialog, result):
            try:
                files = [f.get_uri() for f in dialog.open_multiple_finish(result)]
            except GLib.Error:
                return
            self.act(lambda: phone.send(d["id"], files))
            self.app.toast(f"Sending {len(files)} file{'s' if len(files) != 1 else ''} to {d['name']}")
        Gtk.FileDialog(title=f"Send to {d['name']}").open_multiple(self.app.get_active_window(), None, chosen)


PAGES = {"developer": Developer, "driver": Driver, "phone": Phone}
__all__ = ["PAGES", "SetsGroup", "DriverGroup", "OfflineGroup"]
