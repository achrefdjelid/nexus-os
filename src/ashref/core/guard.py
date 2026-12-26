"""What each application may reach: camera, microphone, personal files, internet.

A program that came as a package runs with all the rights of its user; nothing in it asks. So the limits are put around it:
an application for which something is switched off is started inside a container (bubblewrap) that does not have the thing.
There are no half measures in there: a blocked camera is not in its /dev, blocked files are not in its home.

 camera      no /dev/video*, no way to the cameras of PipeWire, no camera portal
 microphone  no recording device in /dev/snd, and a door of the sound server through which nothing can be recorded
             (packaging/desktop/sound); it still plays
 files       "none": the folders and files one sees in the home are not there, nor other drives; "downloads": only Downloads.
             Its own hidden settings folders stay, or it would start empty every time. A file that is opened with it is there.
 internet    a network of its own that leads nowhere

The entry in the menu is replaced by a copy (in ~/.local/share/applications) that starts it through ashref-guard, so the limits
hold wherever it is started from the desktop. A command typed in a terminal is not limited. Flatpak applications have a container
already; for them its settings are changed instead.

What this is not: a wall against software written to break out. An application can still see what others draw or copy.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import paths

WHAT = ("camera", "microphone", "files", "internet")
ALL = {"camera": True, "microphone": True, "files": "all", "internet": True}
FILES = {"all": "All my files", "downloads": "Only Downloads", "none": "None"}
STARTER = "/usr/lib/ashref/ashref-guard"
MARK = "X-Ashref-Guard"
PLAY_ONLY = "ashref-play"                              # the sound server's door for programs that may not record
# Hidden files that open the door to everything else, or belong to others: never inside, or only to read.
SECRET = (".ssh", ".gnupg", ".password-store", ".aws", ".kube", ".docker", ".netrc", ".git-credentials", ".bash_history", ".local/share/keyrings", ".config/ashref", ".local/share/ashref",
          ".local/state/ashref", ".cache/ashref", ".config/gh")
FIXED = (".bashrc", ".bash_profile", ".bash_login", ".profile", ".bash_logout", ".zshrc", ".zshenv", ".zprofile", ".pam_environment", ".config/autostart", ".config/systemd", ".config/environment.d",
         ".local/share/applications", ".local/share/dbus-1", ".local/share/flatpak", ".local/bin")
PORTALS = ("Settings", "FileChooser", "OpenURI", "Notification", "Inhibit", "NetworkMonitor", "ProxyResolver", "MemoryMonitor", "Trash", "Print", "Request", "Session", "ScreenCast", "GlobalShortcuts")


def rules_of(settings, ident: str) -> dict:
    """What an application may do; everything that nobody has switched off."""
    own = settings.get("privacy.apps").get(ident, {})
    out = dict(ALL)
    for k, v in own.items() if isinstance(own, dict) else ():
        if k == "files" and v in FILES or k != "files" and k in ALL and isinstance(v, bool):
            out[k] = v
    return out


# -- the menu entries
def user_entries() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or paths.HOME / ".local/share") / "applications"


OWN_START = {"/usr/lib/ashref/brave": ("brave-browser", "brave-browser-stable")}


def started_our_way(argv: list[str]) -> list[str]:
    """The same command through the starter this system has for the program. Copies of a menu entry on the desktop and the web
    applications that Brave installs name the program itself; without its starter it asks for the password of the keyring."""
    for starter, names in OWN_START.items():
        if argv and argv[0].startswith("/") and argv[0].rsplit("/", 1)[1] in names and os.access(starter, os.X_OK):
            return [starter, *argv[1:]]
    return argv


def command(settings, info) -> list[str]:
    """What is run to start an application from its menu entry or from a copy of it on the desktop, with the limits the person has set for it."""
    try:
        argv = [a.replace("%%", "%") for a in shlex.split(info.get_commandline() or "") if a not in ("%f", "%F", "%u", "%U", "%i", "%c", "%k", "%d", "%D", "%n", "%N", "%v", "%m")]
    except ValueError:
        argv = []
    argv = started_our_way(argv)
    # The menu learns of a new limit a moment after it was set; the limit counts at once.
    ident = info.get_id() or (Path(info.get_filename()).name if hasattr(info, "get_filename") and info.get_filename() else "")
    if argv and STARTER not in argv and rules_of(settings, ident) != ALL and not (hasattr(info, "get_string") and info.get_string("X-Flatpak")):
        argv = [STARTER, ident, "--", *argv]
    if argv and hasattr(info, "get_boolean") and info.get_boolean("Terminal"):
        argv = ["ashref-app", "terminal", "--", *argv]
    return argv


def start(argv: list[str]) -> None:
    """Run a program in a scope of its own, so that it doesn't end with the program it was started from."""
    name = "".join(c for c in Path(argv[0]).name if c.isalnum() or c in "-_") or "app"
    unit = f"app-ashref-{name}-{time.monotonic_ns()}.scope"
    subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet", "--collect", "--slice=app.slice", f"--unit={unit}", "--", *argv],
                     start_new_session=True, stdin=subprocess.DEVNULL, cwd=Path.home())


def original(ident: str) -> Path | None:
    """The menu entry the application came with: the first one that is not a copy of ours."""
    folders = [user_entries().parent, *(Path(p) for p in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if p)]
    for f in folders:
        p = f / "applications" / ident
        try:
            if p.is_file() and f"\n{MARK}=" not in p.read_text("utf-8", "replace"):
                return p
        except OSError:
            continue
    return None


def flatpak_id(entry: str) -> str:
    """The Flatpak application a menu entry belongs to, or ""."""
    m = re.search(r"^X-Flatpak=([\w.-]+)$", entry, re.M)
    return m[1] if m else ""


def is_users_own(ident: str) -> bool:
    """A menu entry somebody made or changed by hand; it is not replaced, so the application can't be limited."""
    try:
        return f"\n{MARK}=" not in (user_entries() / ident).read_text("utf-8", "replace")
    except OSError:
        return False


def guarded(entry: str, ident: str) -> str:
    """The menu entry, with every command in it started through the guard."""
    out, first = [], True
    for line in entry.splitlines():
        if line.startswith("DBusActivatable="):               # that way it would be started by the bus, past the guard
            continue
        if line.startswith("Exec="):
            line = f"Exec={STARTER} {ident} -- {line[5:].lstrip()}"
        out.append(line)
        if first and line.strip() == "[Desktop Entry]":
            out.append(f"{MARK}=true")
            first = False
    return "\n".join(out) + "\n"


def apply(settings, ident: str) -> None:
    """Make the limits of one application count from its next start on."""
    if not re.fullmatch(r"[\w.+@-]+\.desktop", ident):
        raise ValueError("This application can't be limited.")
    rules, source, copy = rules_of(settings, ident), original(ident), user_entries() / ident
    entry = source.read_text("utf-8", "replace") if source else ""
    app = flatpak_id(entry)
    if app:
        silence(app, not rules["microphone"])
        run = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
        for args in flatpak_calls(app, rules, rules["microphone"] or door_is_shut(run)):
            subprocess.run(["flatpak", *args], capture_output=True, timeout=30, check=False)
        return
    ours = copy.is_file() and f"\n{MARK}=" in copy.read_text("utf-8", "replace")
    if rules == ALL or not source:
        if ours:
            copy.unlink()
        return
    if copy.exists() and not ours:
        raise ValueError("Its menu entry was changed by hand, so it can't be limited.")
    text = guarded(entry, ident)
    if not ours or copy.read_text("utf-8", "replace") != text:
        paths.atomic_write(copy, text, 0o644)


def refresh(settings) -> None:
    """After software was updated: the copies follow the entries they were made from."""
    for ident in settings.get("privacy.apps"):
        try:
            apply(settings, ident)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue


def flatpak_calls(app: str, rules: dict, door: bool = True) -> list[list[str]]:
    """`flatpak` commands that give a Flatpak application exactly these limits. `door`: see container()."""
    out = [["override", "--user", "--reset", app]]
    more = []
    if not rules["camera"]:
        more += ["--nodevice=all", "--device=dri"]                # the graphics card stays
    if not rules["microphone"]:
        if not door:                                         # otherwise play-only.lua keeps the microphones from it, see silence()
            more += ["--nosocket=pulseaudio"]
    if rules["files"] != "all":
        more += ["--nofilesystem=host", "--nofilesystem=home", *(f"--nofilesystem={d}" for d in ("xdg-documents", "xdg-pictures", "xdg-music", "xdg-videos", "xdg-desktop")),
                 "--filesystem=xdg-download" if rules["files"] == "downloads" else "--nofilesystem=xdg-download"]
    if not rules["internet"]:
        more += ["--unshare=network"]
    if not (rules["camera"] and rules["microphone"]):
        more += ["--nofilesystem=xdg-run/pipewire-0"]         # the sound and video server itself, which knows no limits
    if more:                                                  # some may start programs outside their container: a way around every limit
        more += ["--no-talk-name=org.freedesktop.Flatpak", "--no-talk-name=org.freedesktop.systemd1"]
        out.append(["override", "--user", *more, app])
    out.append(["permission-set", "devices", "camera", app, "yes" if rules["camera"] else "no"])
    return out


def silence(app: str, on: bool, folder: Path | None = None) -> None:
    """Put a Flatpak application on the list of those that may play sound but not record (read by play-only.lua), or take it off."""
    path = (folder or Path(os.environ.get("XDG_STATE_HOME") or paths.HOME / ".local/state") / "wireplumber") / "ashref-play-only"
    try:
        apps = {line.partition("=")[0] for line in path.read_text().splitlines() if "=" in line}
    except OSError:
        apps = set()
    new = apps | {app} if on else apps - {app}
    if new != apps:
        paths.atomic_write(path, "[ashref-play-only]\n" + "".join(f"{a}=true\n" for a in sorted(new)), 0o600)


# -- the container
def opened(argv: list[str], home: Path) -> list[Path]:
    """Files among the arguments: somebody opens them with this application, so they are to be there."""
    out = []
    for a in argv:
        u = urlparse(a)
        p = Path(unquote(u.path)) if u.scheme == "file" else Path(a) if a.startswith("/") else None
        try:
            if p and p.is_file() and (p.is_relative_to(home) or str(p).startswith(("/media/", "/mnt/", "/run/media/"))):
                out.append(p)
        except (OSError, ValueError):
            continue
    return out


def bus_rules(ident: str, rules: dict) -> list[str]:
    name = ident.removesuffix(".desktop")
    out = ["--filter", "--own=org.mpris.MediaPlayer2.*", "--own=org.kde.*", "--talk=org.freedesktop.Notifications", "--talk=org.kde.StatusNotifierWatcher", "--talk=org.freedesktop.secrets",
           "--talk=org.freedesktop.ScreenSaver", "--talk=ca.desrt.dconf"]
    if name.count(".") >= 2 and re.fullmatch(r"[A-Za-z_][\w-]*(\.[A-Za-z_][\w-]*)+", name):
        out += [f"--own={name}", f"--own={name}.*"]
    for p in (*PORTALS, *(("Camera",) if rules["camera"] else ())):
        out.append(f"--call=org.freedesktop.portal.Desktop=org.freedesktop.portal.{p}.*@/org/freedesktop/portal/desktop/*")
        out.append(f"--call=org.freedesktop.portal.Desktop=org.freedesktop.portal.{p}.*@/org/freedesktop/portal/desktop")
    out += ["--call=org.freedesktop.portal.Desktop=org.freedesktop.DBus.*@/org/freedesktop/portal/desktop", "--broadcast=org.freedesktop.portal.Desktop=*"]
    if rules["files"] == "all":
        out += ["--talk=org.gtk.vfs.*", "--talk=org.freedesktop.FileManager1", "--talk=org.freedesktop.portal.Documents"]
    return out


def container(ident: str, rules: dict, argv: list[str], env: dict, home: Path, run: Path, bus: Path, tmp: Path, root: Path = Path("/"), door: bool = True) -> list[str]:
    """The bwrap command. `bus`: the filtered message bus; `tmp`: the /tmp that all windows of this application share, because
    programs find their running copy through a socket in there. `door`: whether the play-only door hides the microphones."""
    a = ["bwrap", "--ro-bind", "/", "/", "--proc", "/proc", "--unshare-pid", "--new-session", "--tmpfs", "/run", "--bind", str(tmp), "/tmp", "--tmpfs", "/var/tmp"]
    for p in ("/run/systemd/resolve", "/run/NetworkManager", "/run/udev", "/run/cups"):
        if (root / p[1:]).exists():
            a += ["--ro-bind", p, p]
    if Path("/tmp/.X11-unix").is_dir() and env.get("DISPLAY"):
        a += ["--ro-bind", "/tmp/.X11-unix", "/tmp/.X11-unix"]
    # devices
    if rules["camera"] and rules["microphone"]:
        a += ["--dev-bind", "/dev", "/dev"]
    else:
        a += ["--dev", "/dev"]
        dev = root / "dev"
        wanted = ["dri", "input", "kvm", "fuse", "nvidia-caps", *sorted(p.name for p in [*dev.glob("nvidia*"), *dev.glob("hidraw*")] if p.name != "nvidia-caps")]
        if rules["camera"]:
            wanted += sorted(p.name for p in [*dev.glob("video[0-9]*"), *dev.glob("media[0-9]*")])
        wanted += sorted(f"snd/{p.name}" for p in dev.glob("snd/*") if not p.is_dir() and (rules["microphone"] or not re.fullmatch(r"pcmC\d+D\d+c", p.name)))
        for w in dict.fromkeys(wanted):
            if (dev / w).exists():
                a += ["--dev-bind", f"/dev/{w}", f"/dev/{w}"]
    # the session: display, sound, a filtered bus
    a += ["--perms", "0700", "--dir", str(run)]
    display = env.get("WAYLAND_DISPLAY", "")
    if display and (run / display).exists():
        a += ["--ro-bind", str(run / display), str(run / display)]
    if rules["camera"] and rules["microphone"]:
        for s in ("pipewire-0", "pipewire-0-manager"):
            if (run / s).exists():
                a += ["--ro-bind", str(run / s), str(run / s)]
    if rules["microphone"]:
        if (run / "pulse/native").exists():
            a += ["--ro-bind", str(run / "pulse/native"), str(run / "pulse/native")]
    elif door and (run / "pulse" / PLAY_ONLY).exists():
        a += ["--ro-bind", str(run / "pulse" / PLAY_ONLY), str(run / "pulse/native")]
    a += ["--setenv", "PULSE_SERVER", f"unix:{run}/pulse/native", "--ro-bind", str(bus), str(run / "bus"), "--setenv", "DBUS_SESSION_BUS_ADDRESS", f"unix:path={run}/bus"]
    for name in ("DBUS_SYSTEM_BUS_ADDRESS", "WAYFIRE_SOCKET", "SSH_AUTH_SOCK", "GPG_AGENT_INFO"):
        a += ["--unsetenv", name]
    # the home folder
    a += ["--bind", str(home), str(home)]
    if rules["files"] == "all":
        for p in ("/media", "/mnt", "/run/media"):
            if (root / p[1:]).is_dir():
                a += ["--bind", p, p]
        if (run / "gvfs").is_dir():
            a += ["--bind", str(run / "gvfs"), str(run / "gvfs")]
    else:
        for p in ("/media", "/mnt"):
            if (root / p[1:]).is_dir():
                a += ["--tmpfs", p]
        keep = {env.get("XDG_DOWNLOAD_DIR") or str(home / "Downloads")} if rules["files"] == "downloads" else set()
        for p in sorted(home.iterdir()):
            if p.name.startswith(".") or str(p) in keep or p.is_symlink():
                continue
            a += ["--tmpfs", str(p)] if p.is_dir() else ["--ro-bind", "/dev/null", str(p)]
        for p in opened(argv, home):
            a += ["--bind", str(p), str(p)]
    for name in SECRET:
        p = home / name
        if p.is_symlink() or not p.exists():
            continue
        a += ["--tmpfs", str(p)] if p.is_dir() else ["--ro-bind", "/dev/null", str(p)]
    for name in FIXED:
        p = home / name
        if p.exists() and not p.is_symlink():
            a += ["--ro-bind", str(p), str(p)]
    if not rules["internet"]:
        a += ["--unshare-net"]
    return [*a, "--chdir", str(home), "--"]


def door_is_shut(run: Path) -> bool:
    """Look through the play-only door before a program is let in there: no microphone may be seen. If one is, the program gets no sound."""
    try:
        p = subprocess.run(["pactl", "-f", "json", "list", "sources"], env={**os.environ, "PULSE_SERVER": f"unix:{run}/pulse/{PLAY_ONLY}"}, capture_output=True, text=True, timeout=5, check=True)
        return all(s["name"].endswith(".monitor") or s["name"] == "auto_null" for s in json.loads(p.stdout))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return False


def downloads() -> str:
    try:
        for line in (paths.HOME / ".config/user-dirs.dirs").read_text().splitlines():
            if line.startswith("XDG_DOWNLOAD_DIR="):
                return line.split("=", 1)[1].strip('"').replace("$HOME", str(paths.HOME))
    except OSError:
        pass
    return str(paths.HOME / "Downloads")


def main(argv: list[str]) -> int:
    """ashref-guard APPLICATION.desktop -- COMMAND …"""
    if len(argv) < 3 or argv[1] != "--":
        print(main.__doc__, file=sys.stderr)
        return 2
    from .config import Settings
    os.environ.pop("PYTHONDONTWRITEBYTECODE", None)   # ours, not the application's
    rest = os.environ.pop("PYTHONPATH", "").partition(":")[2]
    if rest:
        os.environ["PYTHONPATH"] = rest
    ident, command = argv[0], started_our_way(argv[2:])
    rules = rules_of(Settings(), ident)
    if rules == ALL:
        os.execvp(command[0], command)
    for tool in ("bwrap", "xdg-dbus-proxy"):
        if not shutil.which(tool):                    # never start it without the limits somebody asked for
            print(f"ashref-guard: {tool} is missing, so {ident} was not started", file=sys.stderr)
            return 1
    run = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    place = run / "ashref-guard" / re.sub(r"[^\w.-]", "_", ident)
    tmp = place / "tmp"
    tmp.mkdir(parents=True, exist_ok=True, mode=0o700)
    for old in place.glob("bus-*"):                   # of windows that are closed
        if not Path("/proc", old.name[4:]).exists():
            old.unlink(missing_ok=True)
    bus = place / f"bus-{os.getpid()}"
    ready, theirs = os.pipe()
    subprocess.Popen(["xdg-dbus-proxy", f"--fd={theirs}", os.environ.get("DBUS_SESSION_BUS_ADDRESS") or f"unix:path={run}/bus", str(bus), *bus_rules(ident, rules)], pass_fds=(theirs,), start_new_session=True)
    os.close(theirs)
    if not os.read(ready, 1):                         # it writes a byte when it listens, and ends when we do
        print("ashref-guard: the message bus could not be filtered", file=sys.stderr)
        return 1
    os.set_inheritable(ready, True)
    env = {**os.environ, "XDG_DOWNLOAD_DIR": downloads()}
    door = rules["microphone"] or door_is_shut(run)
    if not door:
        print(f"ashref-guard: the microphone can't be kept from {ident} otherwise, so it runs without sound", file=sys.stderr)
    args = container(ident, rules, command, env, paths.HOME, run, bus, tmp, door=door)
    args[1:1] = ["--sync-fd", str(ready)]
    os.execvp("bwrap", [*args, *command])


def is_part_of_system(ident: str) -> bool:
    return ident.startswith("org.ashrefos.")


def asks_for(app: str) -> dict:
    """What a Flatpak application was given by its maker; the rest it can't reach whatever is set here."""
    kf: dict[str, set[str]] = {}
    for base in (paths.HOME / ".local/share/flatpak", Path("/var/lib/flatpak")):
        try:
            text = (base / "app" / app / "current/active/metadata").read_text()
        except OSError:
            continue
        block = text.partition("[Context]")[2].partition("\n[")[0]
        for line in block.splitlines():
            k, eq, v = line.partition("=")
            if eq:
                kf[k.strip()] = {x for x in v.strip().split(";") if x}
        break
    else:
        return dict(ALL)
    places = {p.split(":")[0] for p in kf.get("filesystems", ())}
    return {"camera": "all" in kf.get("devices", ()), "microphone": "pulseaudio" in kf.get("sockets", ()), "internet": "network" in kf.get("shared", ()),
            "files": "all" if places & {"host", "home", "~"} else "downloads" if "xdg-download" in places else "none"}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
