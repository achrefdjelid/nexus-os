"""The camera and the microphones of this computer: switching them off for everybody, and seeing who uses them.

Off means that the kernel's device files can be opened by nobody but root: a rule for udev takes the rights away, now and for
every camera or microphone that is plugged in later. The microphone of a Bluetooth headset has no such file; it is muted by the
desktop instead (ashref.shell.privacy), which a program could undo.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import struct
import subprocess
import time
from pathlib import Path

RULES = Path("etc/udev/rules.d")
NAMES = {"camera": "Camera", "microphone": "Microphone"}
_MATCH = {"camera": ('SUBSYSTEM=="video4linux|media"', ["--subsystem-match=video4linux", "--subsystem-match=media"]),
          "microphone": ('SUBSYSTEM=="sound", KERNEL=="pcmC[0-9]*D[0-9]*c"', ["--subsystem-match=sound", "--sysname-match=pcmC*c"])}
CAPTURE = re.compile(r"pcmC\d+D\d+c")


def rule_file(name: str, root: Path = Path("/")) -> Path:
    if name not in NAMES:
        raise ValueError("There is no such device.")
    return Path(root) / RULES / f"72-ashref-{name}-off.rules"       # after 70-uaccess.rules, before 73-seat-late.rules hands out the rights


def is_on(name: str, root: Path = Path("/")) -> bool:
    return not rule_file(name, root).exists()


def switch(name: str, on: bool, root: Path = Path("/")) -> None:
    f = rule_file(name, root)
    if on:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(f'# Written by Settings > Privacy: nobody may use the {NAMES[name].lower()}. Deleting this file and restarting undoes it.\n{_MATCH[name][0]}, TAG-="uaccess", OWNER="root", GROUP="root", MODE="0000"\n')
    tmp.chmod(0o644)
    tmp.rename(f)


def triggers(name: str) -> list[list[str]]:
    return [["--action=change", *_MATCH[name][1]]]


def nodes(name: str, dev: Path = Path("/dev")) -> list[Path]:
    if name == "camera":
        return sorted([*dev.glob("video[0-9]*"), *dev.glob("media[0-9]*")])
    return sorted(p for p in dev.glob("snd/pcmC*c") if CAPTURE.fullmatch(p.name))


def settle(name: str, on: bool) -> None:
    """udev has done its work; make sure of it, because an access list from before can outlast it."""
    for node in nodes(name):
        try:
            if not on:
                os.chmod(node, 0)
            elif os.stat(node).st_mode & 0o777 == 0:
                os.chmod(node, 0o660)
        except OSError:
            continue


def present(name: str) -> bool:
    """Whether this computer has one at all."""
    if name == "camera":
        return any(p.name.startswith("video") for p in nodes(name))
    return bool(nodes(name)) or bool(sources())


# -- who uses them
def _json(*args) -> list:
    try:
        p = subprocess.run(["pactl", "-f", "json", *args], capture_output=True, text=True, timeout=5, env={**os.environ, "LC_ALL": "C"})
        return json.loads(p.stdout or "[]") if p.returncode == 0 else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def sources() -> dict[int, dict]:
    """Things that record sound, without the outputs' monitors."""
    return {s["index"]: s for s in _json("list", "sources") if not s.get("name", "").endswith(".monitor") and s.get("name") != "auto_null"}


METERS = {"pavucontrol", "org.pulseaudio.pavucontrol", "gnome-control-center", "ashref-shell"}


def listening() -> list[dict]:
    """Programs that record from a microphone now: [{"name", "binary", "pid"}]."""
    real, out = sources(), []
    for s in _json("list", "source-outputs"):
        p = s.get("properties", {})
        if s.get("source") not in real or p.get("application.id") in METERS or p.get("media.name") == "Peak detect" or s.get("corked"):
            continue
        pid = str(p.get("application.process.id", ""))
        out.append({"name": p.get("application.name") or p.get("node.name") or "A program", "binary": p.get("application.process.binary", ""), "pid": int(pid) if pid.isdigit() else 0})
    return out


def watching(proc: Path = Path("/proc")) -> list[dict]:
    """Programs of this user that have a camera open now. The sound system opens cameras for others: then those are named."""
    out, uid = [], os.getuid()
    for d in proc.iterdir():
        if not d.name.isdigit():
            continue
        try:
            if d.stat().st_uid != uid:
                continue
            if not any(re.fullmatch(r"/dev/video\d+", os.readlink(f)) for f in (d / "fd").iterdir()):
                continue
            name = (d / "comm").read_text().strip()
        except OSError:
            continue
        if name in ("pipewire", "wireplumber"):
            out += _through_pipewire()
        else:
            out.append({"name": name, "binary": name, "pid": int(d.name)})
    return out


def _through_pipewire() -> list[dict]:
    try:
        dump = json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5).stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    out = []
    for o in dump:
        info = o.get("info") or {}
        p = info.get("props") or {}
        if o.get("type", "").endswith(":Node") and p.get("media.class") == "Stream/Input/Video" and info.get("state") == "running":
            pid = str(p.get("application.process.id", ""))
            out.append({"name": p.get("application.name") or p.get("node.name") or "A program", "binary": p.get("application.process.binary", ""), "pid": int(pid) if pid.isdigit() else 0})
    return out


class Watch:
    """Tells when a camera is opened or closed (inotify), so that nobody has to look every second. `fd` goes into the main loop."""
    OPEN, CLOSE_W, CLOSE_R, CREATE, DELETE, ATTRIB = 0x20, 0x8, 0x10, 0x100, 0x200, 0x4

    def __init__(self, dev: Path = Path("/dev")):
        self.dev, self.libc = dev, ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify")
        self.wd: dict[int, str] = {}
        self._add(dev, self.CREATE | self.DELETE)
        self.nodes()

    def _add(self, path: Path, mask: int):
        wd = self.libc.inotify_add_watch(self.fd, os.fsencode(path), ctypes.c_uint32(mask))
        if wd >= 0:
            self.wd[wd] = path.name

    def nodes(self):
        for n in self.dev.glob("video[0-9]*"):
            self._add(n, self.OPEN | self.CLOSE_W | self.CLOSE_R)

    def read(self) -> bool:
        """Take what has happened; True when it was about a camera."""
        ours = False
        try:
            data = os.read(self.fd, 65536)
        except OSError:
            return False
        at = 0
        while at + 16 <= len(data):
            wd, mask, _cookie, size = struct.unpack_from("iIII", data, at)
            name = data[at + 16:at + 16 + size].rstrip(b"\0").decode("utf-8", "replace")
            at += 16 + size
            if name.startswith("video"):
                self.nodes()
                ours = True
            elif self.wd.get(wd, "").startswith("video"):
                ours = True
        return ours


class Diary:
    """When which application used the camera or a microphone: the last two weeks, in a file only its owner can read."""
    DAYS, MOST = 14, 400

    def __init__(self, path: Path):
        self.path = path
        try:
            raw = json.loads(path.read_text())
            self.entries = [e for e in raw if isinstance(e, dict) and e.get("what") in NAMES and isinstance(e.get("from"), (int, float)) and isinstance(e.get("to"), (int, float))]
        except (OSError, ValueError, TypeError):
            self.entries = []
        for e in self.entries:
            e.pop("open", None)

    def update(self, now: dict[str, dict[str, str]], at: float | None = None) -> bool:
        """`now`: what -> {application's id: its name} that use it at the moment. True when somebody began or ended."""
        at, changed = time.time() if at is None else at, False
        running = {(e["what"], e["app"]): e for e in self.entries if e.get("open")}
        for what, apps in now.items():
            for app, name in apps.items():
                if e := running.pop((what, app), None):
                    e["to"] = at
                else:
                    self.entries.append({"what": what, "app": app, "name": name, "from": at, "to": at, "open": True})
                    changed = True
        for e in running.values():
            e["to"], changed = at, True
            e.pop("open")
        if changed:
            self.entries = [e for e in self.entries if at - e["to"] < self.DAYS * 86400][-self.MOST:]
        return changed

    def save(self):
        from . import paths
        paths.atomic_write(self.path, json.dumps(self.entries))

    def last(self, what: str, app: str = "") -> dict | None:
        return next((e for e in reversed(self.entries) if e["what"] == what and (not app or e["app"] == app)), None)
