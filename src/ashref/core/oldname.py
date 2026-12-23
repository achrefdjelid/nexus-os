"""Up to version 4.3.1 the parts of this system carried another name: packages, commands, folders, application ids.

This module is the only part of the desktop that still knows it. It moves what an earlier version has stored to where this
version looks: for the system once at the start of the computer (as root), for an account when it signs in (as that person).
Going back to a snapshot of such a version needs the opposite, so every step works in both directions."""
from __future__ import annotations

import logging
import os
import pwd
import re
import subprocess
import sys
from pathlib import Path

log = logging.getLogger("ashref.oldname")
OLD, NEW = "nexus", "ashref"
FOLDERS = ("var/lib/{}", "var/lib/{}-greeter", "var/lib/{}-snapshots", "var/log/{}", "etc/{}")
# Files outside the packages that name the system: written by its services or by the installer.
FILES = ("etc/apt/sources.list.d/{}-nvidia.sources", "etc/modprobe.d/{}-nvidia.conf", "etc/modules-load.d/{}-phone.conf", "etc/initramfs-tools/conf.d/{}-umask",
         "etc/systemd/journald.conf.d/{}.conf", "etc/polkit-1/rules.d/39-{}-ask.rules", "etc/apt/apt.conf.d/53{}-automatic")
SKELETON = ("etc/skel/.config/mimeapps.list",)
HOMES = (".config/{}", ".local/share/{}", ".local/state/{}", ".cache/{}")
SMALL = 4 * 1024 ** 2


def _patterns(old: str, new: str) -> list[tuple[re.Pattern, str]]:
    """What in a settings file is a name of the system. The person's own words are left alone, whatever they contain."""
    O, N = old.capitalize(), new.capitalize()
    return [(re.compile(p), r) for p, r in (
        (rf"\borg([./]){old}os\b", rf"org\g<1>{new}os"),
        (rf"(/usr/(?:share|lib)/){old}(?![\w-])", rf"\g<1>{new}"),
        (rf"(\.(?:config|cache|local/share|local/state)/){old}(?![\w-])", rf"\g<1>{new}"),
        (rf"(?:(?<=/bin/)|(?<=lib/{new}/)|(?<![\w./-])){old}-([a-z]+-symbolic|app|guard|session|sandbox|idle|lock|snapshot|ollama|logo)\b", rf"{new}-\g<1>"),
        (rf"\bX-{O}-", f"X-{N}-"), (rf"\b{O}-dark\b", f"{N}-dark"))]


def reword(text: str, old: str = OLD, new: str = NEW) -> str:
    for pattern, by in _patterns(old, new):
        text = pattern.sub(by, text)
    return text


def _rewrite(path: Path, change) -> None:
    """Change a text file in place of itself; owner and rights stay."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > SMALL:
            return
        text = path.read_text("utf-8")
        if (new := change(text)) == text:
            return
        st, part = path.stat(), path.with_name(f".{path.name}.part")
        part.write_text(new, "utf-8")
        os.chmod(part, st.st_mode & 0o7777)
        if os.geteuid() == 0:
            os.chown(part, st.st_uid, st.st_gid)
        part.replace(path)
    except (OSError, UnicodeDecodeError) as e:
        log.warning("%s keeps the earlier names: %s", path, e)


def _move(source: Path, target: Path) -> None:
    """Move a file or folder. Where both exist, folders are joined and the file that was in use until now counts."""
    if source.is_symlink() or not source.is_dir():
        if source.is_symlink() or source.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
        return
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        return
    for child in list(source.iterdir()):
        try:
            _move(child, target / child.name)
        except OSError as e:
            log.warning("%s stays where it is: %s", child, e)
    try:
        source.rmdir()
    except OSError:
        pass


def _links(folder: Path, old: str, new: str) -> None:
    """The person's own services: what is switched on is a link that carries the unit's name."""
    for here, _dirs, files in os.walk(folder, topdown=False):
        for name in files:
            path = Path(here) / name
            if path.is_symlink() and old in os.readlink(path):
                target = os.readlink(path).replace(f"{old}-", f"{new}-")
                path.unlink()
                path.with_name(name.replace(f"{old}-", f"{new}-", 1) if name.startswith(f"{old}-") else name).symlink_to(target)
        path = Path(here)
        if path.name.startswith(f"{old}-"):
            _move(path, path.with_name(path.name.replace(f"{old}-", f"{new}-", 1)))


def home(folder: Path, back: bool = False) -> bool:
    """The settings and data of one account; runs as its owner. Returns whether there was something to do."""
    old, new = (NEW, OLD) if back else (OLD, NEW)
    if not any((folder / h.format(old)).is_dir() for h in HOMES):
        return False
    for h in HOMES:
        try:
            _move(folder / h.format(old), folder / h.format(new))
        except OSError as e:
            log.warning("%s: %s", h, e)

    def names(text: str) -> str:
        return reword(text, old, new)
    data = folder / HOMES[1].format(new)
    for place in (folder / HOMES[0].format(new), folder / HOMES[2].format(new)):
        for f in place.rglob("*"):
            if f.suffix in (".json", ".bak", ".ini", ".conf"):
                _rewrite(f, names)
    for name in ("spaces.json", "spaces-time.json", "usage.json"):
        _rewrite(data / name, names)
    for f in (data / "plugins").rglob("*"):
        if f.suffix == ".py":
            _rewrite(f, lambda t: re.sub(rf"\b(from|import) {old}\b", rf"\1 {new}", names(t)))
        elif f.suffix == ".json":
            _rewrite(f, names)
    apps = folder / ".local/share/applications"
    for f in (folder / ".config/mimeapps.list", apps / "mimeapps.list"):
        _rewrite(f, names)
    for place in (apps, folder / ".config/autostart", _desktop(folder)):
        for f in place.glob("*.desktop"):
            _rewrite(f, names)
            if f.name.startswith(f"org.{old}os."):
                _move(f, f.with_name(f.name.replace(f"org.{old}os.", f"org.{new}os.", 1)))
    _links(folder / ".config/systemd/user", old, new)
    for f in (folder / ".local/share/systemd/timers").glob(f"stamp-{old}-*"):
        _move(f, f.with_name(f.name.replace(old, new, 1)))
    return True


def _desktop(folder: Path) -> Path:
    try:
        m = re.search(r'^XDG_DESKTOP_DIR="\$HOME/?([^"]*)"', (folder / ".config/user-dirs.dirs").read_text(), re.M)
        return folder / m[1] if m and m[1] else folder / "Desktop"
    except OSError:
        return folder / "Desktop"


def system(root: Path = Path("/"), back: bool = False) -> bool:
    """What the services of the system keep. Runs as root."""
    old, new = (NEW, OLD) if back else (OLD, NEW)
    found = False
    for f in FOLDERS:
        if (source := root / f.format(old)).is_dir() and not source.is_symlink():
            _move(source, root / f.format(new))
            found = True
    _rewrite(root / "etc" / new / "bootloader.conf", lambda t: reword(t, old, new))
    if back:
        return found                    # the settings themselves came back with the snapshot
    for f in FILES:
        source, target = root / f.format(old), root / f.format(new)
        if source.is_file():
            _move(source, target)
            _rewrite(target, lambda t: reword(t).replace("NEXUS OS", "Ashref OS").replace(f"40-{OLD}-", f"40-{NEW}-"))
            found = True
    for f in SKELETON:
        _rewrite(root / f, reword)
    # The computer's own name, if it is the one it was given when nobody chose another.
    host = root / "etc/hostname"
    if host.is_file() and host.read_text().strip() == OLD:
        host.write_text(NEW + "\n")
        _rewrite(root / "etc/hosts", lambda t: re.sub(rf"(?m)(?<=\s){OLD}(?=\s|$)", NEW, t))
        if root == Path("/"):
            subprocess.run(["hostname", NEW], check=False)
        found = True
    return found


def homes_back() -> None:
    """For a snapshot of an earlier version: every account's settings return to where that version looks, each as its owner."""
    for p in pwd.getpwall():
        if 1000 <= p.pw_uid < 60000 and Path(p.pw_dir).is_dir():
            # A child of this process, because the files of this version are gone by now. A link in there leads it nowhere the person may not go.
            if (child := os.fork()) == 0:
                try:
                    os.setgroups([])
                    os.setgid(p.pw_gid)
                    os.setuid(p.pw_uid)
                    home(Path(p.pw_dir), back=True)
                finally:
                    os._exit(0)
            os.waitpid(child, 0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if os.geteuid() == 0:
        print("taken over" if system() else "nothing to take over")
