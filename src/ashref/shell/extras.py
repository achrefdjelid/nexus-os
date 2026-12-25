"""What the desktop does for the optional parts and for laptops: it says when something finished while its window was closed, runs
the phone link, points out NVIDIA's driver once, and saves power when a battery runs low."""
from __future__ import annotations

from pathlib import Path

from ..core import ollama, sets
from ..core.ui import Gio, GLib, run_async

LOW, EMPTY = 10, 5                      # percent at which the battery is mentioned


def saver(battery: dict | None, at: int, profile: str, profiles: list[str], before: str) -> tuple[str, str]:
    """Which power mode to switch to ("" for none) and which one to come back to later. `before` is the mode the saver has replaced."""
    if battery is None or "power-saver" not in profiles:
        return "", before
    if at and not battery["charging"] and battery["percent"] <= at:
        return ("power-saver", profile) if profile != "power-saver" and not before else ("", before)
    if before and battery["charging"]:
        return (before if profile == "power-saver" else ""), ""
    return "", before


class Extras:
    def __init__(self, shell):
        self.shell, self.before, self.told = shell, "", set()
        self.seen = {"sets": sets.state().get("time", 0), "ollama": ollama.state().get("time", 0)}
        self.watches, self.first = [], False
        self.fed = None                       # whether the charger was connected when last looked
        for name, path in (("sets", sets.STATE), ("ollama", ollama.STATE)):
            watch = Gio.File.new_for_path(str(path)).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            watch.connect("changed", lambda *_a, name=name: self.news(name))
            self.watches.append(watch)
        shell.status.connect("changed", lambda *_: self.power())
        self.phone()
        GLib.timeout_add_seconds(6, self.offer_driver)

    # -- installed or fetched while nobody looked
    def news(self, name: str):
        now = (sets if name == "sets" else ollama).state()
        if name == "sets" and now.get("first") and now.get("on"):
            names = [n for n in now.get("names", []) if n in sets.SETS]
            if now.get("phase") == "download" and not self.first and names:
                self.first = True
                page = sets.SETS[names[0]].group
                self.shell.notifications.post("Your programs are on the way", ", ".join(sets.SETS[n].title for n in names) + ". You can use the computer meanwhile.", "ashref-bag-symbolic",
                                              actions=(("Show", lambda: self.shell.settings_page("developer" if page == "designer" else page)),))
            if now.get("phase") == "failed" and len(names) > 1:           # they are tried again one by one
                return
        if now.get("phase") not in ("done", "failed") or now.get("time", 0) <= self.seen[name]:
            return
        self.seen[name] = now["time"]
        post, failed = self.shell.notifications.post, now["phase"] == "failed"
        if name == "ollama":
            show = (("Ask something", lambda: self.shell.toggle("assistant")),) if not failed else (("Show", lambda: self.shell.settings_page("assistant")),)
            return post("The offline assistant isn't ready" if failed else "The offline assistant is ready",
                        now.get("error", "") if failed else "It works without internet now. Super + Space opens it.", "ashref-spark-symbolic", actions=show)
        names = [n for n in now.get("names", []) if n in sets.SETS]
        page = {"phone": "phone", "driver": "driver"}.get(sets.SETS[names[0]].group, "developer") if names else "developer"
        what = ", ".join(sets.SETS[n].title for n in names)
        show = (("Show", lambda: self.shell.settings_page(page)),)
        if failed:
            post("That didn't work", now.get("error", ""), "dialog-warning-symbolic", 2, actions=show)
        elif now.get("restart"):
            post("Restart to finish", f"{what} is {'installed' if now.get('on') else 'removed'}." + (" Read the code in Settings first; the next start asks for it." if now.get("code") else ""), "ashref-chip-symbolic", 2, actions=show, sure=True)
        else:
            post("Installed" if now.get("on") else "Removed", what, "ashref-code-symbolic", actions=show)
        self.phone()

    def phone(self):
        """The phone link runs when it is installed and wanted."""
        there = Path("/usr/bin/kdeconnect-cli").exists()
        self.shell.unit("start" if there and self.shell.settings.get("phone.on") else "stop", "ashref-phone.service")

    # -- the driver
    def offer_driver(self) -> bool:
        s = self.shell.settings
        if s.get("session.driver_offered") or Path("/run/live/medium").exists():
            return False

        def found(card):
            if card and card["fits"] and card["driver"] in ("nouveau", ""):
                s.set("session.driver_offered", True)
                self.shell.notifications.post("Your NVIDIA card can do more", "It runs with the free driver now. With NVIDIA's own, web pages, films and games are much smoother.", "ashref-chip-symbolic",
                                              actions=(("Show the driver", lambda: self.shell.settings_page("driver")),))
        run_async(sets.nvidia_card, found)
        return False

    # -- the battery
    def power(self):
        st, s = self.shell.status, self.shell.settings
        b = st.battery
        if b is None:
            return
        if b["charging"] is not self.fed:
            self.fed = b["charging"]
            self.shell.calm_displays()
        to, self.before = saver(b, s.get("power.saver_at"), st.profile, st.profiles, self.before)
        if to:
            st.set_profile(to)
            if to == "power-saver":
                self.shell.notifications.post("Saving power", f"The battery is at {b['percent']} %. The usual mode comes back with the charger.", "battery-caution-symbolic")
        if b["charging"]:
            self.told.clear()
            return
        for level in (EMPTY, LOW):
            if b["percent"] <= level and level not in self.told:
                self.told |= {LOW, level}
                left = f" About {b['to_empty'] // 60} minutes are left." if b.get("to_empty") else ""
                self.shell.notifications.post("The battery is almost empty" if level == EMPTY else "The battery is low", f"{b['percent']} %.{left} Connect the charger.", "battery-caution-symbolic", 2, sure=True)
                break

