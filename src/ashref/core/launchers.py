"""Launchers on the desktop: an application that was installed gets its icon there by itself, and one that was removed takes it along.

A launcher that the system put on the desktop carries the line X-Ashref-Launcher=true. Only those are taken away again."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .ui import Gio, GLib

MARK = "X-Ashref-Launcher=true"


def folder() -> Path:
    return Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or Path.home() / "Desktop")


def marked(text: str) -> str:
    """The launcher's text with the mark in its main group."""
    lines = text.splitlines()
    if MARK in lines or "[Desktop Entry]" not in lines:
        return text
    lines.insert(lines.index("[Desktop Entry]") + 1, MARK)
    return "\n".join(lines) + "\n"


def put(info, where: Path | None = None) -> Path:
    """Copy the launcher of an application to the desktop. One that is there already is left as it is."""
    where = where or folder()
    source = Path(info.get_filename())
    target = where / source.name
    if not target.exists():
        where.mkdir(parents=True, exist_ok=True)
        half = where / f".{source.name}.new"             # the desktop watches the folder: it is to see the whole file, not its beginning
        half.write_text(marked(source.read_text(encoding="utf-8")), encoding="utf-8")
        half.chmod(0o755)                                # a launcher is started from the desktop only when it is marked so
        half.rename(target)
    return target


def take(names: list[str], where: Path | None = None) -> list[str]:
    """Take away what `put` brought. A launcher that the person made or copied stays."""
    gone = []
    for name in names:
        path = (where or folder()) / Path(name).name
        try:
            if path.is_file() and MARK in path.read_text(encoding="utf-8").splitlines():
                path.unlink()
                gone.append(path.name)
        except (OSError, UnicodeDecodeError):
            continue
    return gone


def of_package(pkg: str, first: str = "", hub: bool = False) -> list:
    """The applications that a package brought and that menus show, the most fitting one first. `hub`: it is from Flathub."""
    if hub:
        return [a for a in Gio.AppInfo.get_all() if a.get_id() in (f"{pkg}.desktop", pkg)][:1]
    out = subprocess.run(["dpkg-query", "-L", pkg], capture_output=True, text=True, check=False).stdout.splitlines()
    ids = [p.rsplit("/", 1)[1] for p in out if p.startswith("/usr/share/applications/") and p.endswith(".desktop")]
    ids.sort(key=lambda i: i.removesuffix(".desktop") != first)
    found = []
    for i in dict.fromkeys([f"{first}.desktop"] * bool(first) + ids):
        try:
            info = Gio.DesktopAppInfo.new(i)
        except TypeError:
            continue
        if info and info.should_show():
            found.append(info)
    return found
