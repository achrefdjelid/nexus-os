"""Optional parts of the system, each installed and removed with one press: tools for developers and for designers, NVIDIA's own
driver, and the link to a phone. What was chosen in the installer is fetched after the first start, see `first`.

The lists are fixed here, so what runs as root (ashref-sets.service, started by ashrefd) never installs anything a caller names
freely. The work goes on while no window is open; what it is doing stands in STATE, which everyone may read."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import makers, updates

FOLDER = Path("/var/lib/ashref/sets")
STATE, WANTED = FOLDER / "state.json", FOLDER / "wanted.json"
UNIT = "ashref-sets.service"
IDENT = re.compile(r"[a-z]+")


@dataclass(frozen=True)
class Set:
    title: str
    about: str
    packages: tuple[str, ...]
    icon: str
    maker: str = ""                      # its archive is added first, see ashref.core.makers
    group: str = "developer"
    download: int = 0                    # roughly, in megabytes; the exact number is asked for when there is a network
    tools: tuple[str, ...] = field(default=())       # commands that are there afterwards


SETS = {
    "git": Set("Git", "Keeps the history of your files, with support for large ones", ("git", "git-lfs"), "ashref-clock-symbolic", download=3, tools=("git", "git-lfs")),
    "github": Set("GitHub", "GitHub's own command, gh: sign in, copy projects, pull requests", ("gh",), "ashref-share-symbolic", download=8, tools=("gh",)),
    "vscode": Set("Visual Studio Code", "Microsoft's code editor, from Microsoft's own archive", ("code",), "ashref-code-symbolic", maker="vscode", download=265, tools=("code",)),
    "docker": Set("Docker", "Runs programs in containers, with Compose and Buildx", ("docker.io", "docker-cli", "docker-compose", "docker-buildx"), "package-x-generic-symbolic", download=93, tools=("docker",)),
    "python": Set("Python", "pip, virtual environments, pipx and the headers for extensions", ("python3-pip", "python3-venv", "python3-dev", "pipx"), "ashref-study-symbolic", download=18, tools=("python3", "pip3", "pipx")),
    "node": Set("Node.js", "JavaScript outside the browser, with npm", ("nodejs", "npm"), "application-x-executable-symbolic", download=29, tools=("node", "npm")),
    "cpp": Set("C and C++", "GCC, G++, Make, CMake, Ninja and the GDB debugger", ("build-essential", "gdb", "cmake", "ninja-build", "pkgconf"), "utilities-terminal-symbolic", download=87, tools=("gcc", "g++", "make", "cmake", "ninja", "gdb")),
    "codeblocks": Set("Code::Blocks", "An editor for C and C++ with a compiler and debugger built in", ("codeblocks", "codeblocks-contrib", "build-essential", "gdb"), "ashref-window-symbolic", download=96, tools=("codeblocks",)),
    "java": Set("Java", "The Java development kit, with Maven", ("default-jdk", "maven"), "ashref-work-symbolic", download=141, tools=("java", "javac", "mvn")),
    "php": Set("PHP", "PHP for the command line and its package manager, Composer", ("php-cli", "php-curl", "php-mbstring", "php-xml", "php-sqlite3", "composer"), "network-server-symbolic", download=6, tools=("php", "composer")),
    "go": Set("Go", "The Go compiler and its tools", ("golang-go",), "ashref-pulse-symbolic", download=50, tools=("go",)),
    "rust": Set("Rust", "The Rust compiler, Cargo, the formatter and Clippy", ("rustc", "cargo", "rustfmt", "rust-clippy"), "ashref-star-symbolic", download=127, tools=("rustc", "cargo")),
    "database": Set("Databases", "DB Browser for SQLite: look into database files and change them", ("sqlitebrowser", "sqlite3"), "drive-harddisk-symbolic", download=14, tools=("sqlitebrowser", "sqlite3")),
    "gimp": Set("GIMP", "Edits and retouches photos and pictures", ("gimp",), "image-x-generic-symbolic", group="designer", download=48, tools=("gimp",)),
    "inkscape": Set("Inkscape", "Draws logos, icons and posters that stay sharp at every size", ("inkscape",), "ashref-create-symbolic", group="designer", download=45, tools=("inkscape",)),
    "krita": Set("Krita", "Digital painting, with brushes for pen tablets", ("krita",), "applications-graphics-symbolic", group="designer", download=150, tools=("krita",)),
    "blender": Set("Blender", "3D models, animation and rendering", ("blender",), "package-x-generic-symbolic", group="designer", download=127, tools=("blender",)),
    "scribus": Set("Scribus", "Lays out magazines, books and flyers for printing", ("scribus",), "x-office-document-symbolic", group="designer", download=97, tools=("scribus",)),
    "darktable": Set("darktable", "Develops raw photos from cameras", ("darktable",), "camera-photo-symbolic", group="designer", download=14, tools=("darktable",)),
    "kdenlive": Set("Kdenlive", "Cuts videos, with effects and titles", ("kdenlive",), "video-x-generic-symbolic", group="designer", download=164, tools=("kdenlive",)),
    "fontforge": Set("FontForge", "Makes and changes fonts", ("fontforge",), "font-x-generic-symbolic", group="designer", download=6, tools=("fontforge",)),
    "phone": Set("Phone link", "KDE Connect: files, notifications and the clipboard between this computer and your phone", ("kdeconnect", "qt6-wayland"), "phone-symbolic", group="phone", download=16, tools=("kdeconnect-cli",)),
    "nvidia": Set("NVIDIA driver", "NVIDIA's own driver from the Debian archive", ("nvidia-driver", "nvidia-kernel-dkms", "nvidia-suspend-common", "nvidia-vaapi-driver", "firmware-nvidia-gsp", "linux-headers-amd64"),
                  "ashref-chip-symbolic", group="driver", download=380),
}
DEVELOPER = [k for k, s in SETS.items() if s.group == "developer"]
ALL = {"developer": 810, "designer": 490}               # megabytes for a whole pack: less than the sum, some parts are shared
DESIGNER = [k for k, s in SETS.items() if s.group == "designer"]

# -- the phone link: KDE Connect talks on these ports, and only addresses of home and office networks may reach them
PHONE_PORTS = "1714:1764"
NEARBY = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "fe80::/10", "fc00::/7")

def share_rules() -> list[tuple[str, list[str]]]:
    """The door of Quick Share, as arguments for iptables: one port (core/share.py), open to the same addresses."""
    return [("ip6tables" if ":" in net else "iptables", ["ufw6-user-input" if ":" in net else "ufw-user-input", "-p", "tcp", "-s", net, "--dport", "47115", "-m", "comment", "--comment", "ashref-share", "-j", "ACCEPT"])
            for net in NEARBY]


# -- NVIDIA
NV_SOURCE, NV_OPTIONS, NV_KEY = Path("/etc/apt/sources.list.d/ashref-nvidia.sources"), Path("/etc/modprobe.d/ashref-nvidia.conf"), Path("/var/lib/dkms/mok.pub")
NV_SOURCE_TEXT = """# Added by Ashref OS for NVIDIA's own driver, which Debian keeps in its "non-free" section.
Types: deb
URIs: http://deb.debian.org/debian
Suites: trixie trixie-updates
Components: non-free
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
"""
NV_OPTIONS_TEXT = """# Written by Ashref OS together with NVIDIA's driver: the desktop needs its display part, and pictures must survive sleep.
options nvidia-current-drm modeset=1 fbdev=1
options nvidia-drm modeset=1 fbdev=1
options nvidia-current NVreg_PreserveVideoMemoryAllocations=1
options nvidia NVreg_PreserveVideoMemoryAllocations=1
"""
OLDEST, NEWEST = 0x1340, 0x2b00         # device numbers of the cards version 550 can drive: GeForce 900 up to the RTX 40 series


def installed(name: str, root: Path = Path("/")) -> bool:
    """Whether all packages of a set are there. Reads dpkg's list, so it takes a moment: not for the main loop."""
    try:
        text = (root / "var/lib/dpkg/status").read_text("utf-8", "replace")
    except OSError:
        return False
    have = set(re.findall(r"^Package: (\S+)\nStatus: install ok installed$", text, re.M))
    return set(SETS[name].packages) <= have


def state(folder: Path = FOLDER) -> dict:
    """{"names", "on", "phase": download | install | settle | done | failed, "share", "error", "code", "restart"}; {} before the first time."""
    try:
        found = json.loads((folder / "state.json").read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def busy(folder: Path = FOLDER) -> bool:
    now = state(folder)
    return now.get("phase") in ("download", "install", "settle") and time.time() - now.get("time", 0) < 1800


# ------------------------------------------------------------------------------------------------ what this computer has
def nvidia_card(sys: Path = Path("/sys")) -> dict | None:
    """The NVIDIA card of this computer: {"id", "driver", "fits"}; None without one."""
    for dev in sorted((sys / "bus/pci/devices").glob("*")):
        try:
            vendor, device, kind = ((dev / n).read_text().strip() for n in ("vendor", "device", "class"))
        except OSError:
            continue
        if vendor == "0x10de" and kind.startswith("0x03"):
            driver = os.path.basename(os.path.realpath(dev / "driver")) if (dev / "driver").exists() else ""
            number = int(device, 16)
            return {"id": device[2:], "driver": driver, "fits": OLDEST <= number < NEWEST, "newer": number >= NEWEST}
    return None


def secure_boot() -> bool:
    for f in Path("/sys/firmware/efi/efivars").glob("SecureBoot-*"):
        try:
            return f.read_bytes()[-1:] == b"\x01"
        except OSError:
            pass
    return False


# ---------------------------------------------------------------------------------------------------- the work, as root
class Trouble(Exception):
    """What went wrong, in words for the user."""


ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"}
APT = ["apt-get", "--yes", "-q", "--no-install-recommends", "-o", "DPkg::Lock::Timeout=900", "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold"]


def write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    tmp.chmod(mode)
    tmp.rename(path)


def ran(argv: list[str], timeout: int = 900) -> tuple[int, str]:
    p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=timeout, env=ENV)
    print(f"$ {' '.join(argv)}\n{p.stdout[-6000:]}", flush=True)
    return p.returncode, p.stdout


def reason(out: str) -> str:
    lines = [l[3:].strip() for l in out.splitlines() if l.startswith("E: ")]
    text = lines[-1] if lines else ""
    if re.search(r"Failed to fetch|Could not resolve|Temporary failure|Unable to fetch|Unable to locate package|no installation candidate", out):
        return "The archive can't be reached. Check the internet connection and try again."
    if "enough free space" in out or "No space left" in out:
        return "There isn't enough free space on the drive."
    return text or "The packages could not be installed."


class Work:
    def __init__(self, names: list[str], on: bool):
        self.now = {"names": names, "on": on, "phase": "download", "share": 0.0, "error": "", "code": "", "restart": False}
        self.tell()

    def tell(self, **news):
        self.now |= news | {"time": time.time()}
        write(STATE, json.dumps(self.now))

    def apt(self, *args: str) -> None:
        """Run apt-get and turn its status lines into progress."""
        r, w = os.pipe()
        p = subprocess.Popen([*APT, "-o", f"APT::Status-Fd={w}", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=ENV, pass_fds=(w,))
        os.close(w)
        import threading
        out: list[str] = []
        reader = threading.Thread(target=lambda: out.extend(p.stdout), daemon=True)
        reader.start()
        last = 0.0
        with os.fdopen(r, errors="replace") as status:
            for line in status:
                m = re.match(r"(dlstatus|pmstatus):[^:]*:([\d.]+):", line)
                if m and time.time() - last > 0.3:
                    last = time.time()
                    share = float(m[2]) / 100
                    self.tell(phase="download" if m[1] == "dlstatus" else "install", share=round(0.5 * share if m[1] == "dlstatus" else 0.5 + 0.5 * share, 3))
        code = p.wait()
        reader.join(5)
        text = "".join(out)
        print(f"$ apt-get {' '.join(args)}\n{text[-6000:]}", flush=True)
        if code and not (args == ("update",) and updates.only_channel(text)):
            raise Trouble(reason(text))

    # -- on
    def add(self, names: list[str]) -> None:
        packages = []
        if "nvidia" in names:
            self.nvidia_check()
            write(NV_SOURCE, NV_SOURCE_TEXT)
        for n in names:
            packages += SETS[n].packages
            if SETS[n].maker:
                makers.switch(SETS[n].maker, True)
        self.apt("update")
        code, out = ran([*APT, "--simulate", "install", *packages])
        if code:
            raise Trouble(reason(out))
        gone = re.findall(r"^Remv (\S+)", out, re.M)
        if any(g.startswith("ashref-") for g in gone):
            raise Trouble("This would remove parts of Ashref OS, so nothing was changed.")
        new = re.findall(r"^Inst (\S+) \(", out, re.M)                  # one that is only brought up to date has its old version in between
        for n in names:            # what came with each set, so that taking it away takes exactly that
            write(FOLDER / f"{n}.packages", "\n".join(new) + "\n")
        self.apt("install", *packages)
        if "phone" in names:
            phone_rules(True)
            bluetooth(True)
        if "nvidia" in names:
            self.nvidia_settle()

    @staticmethod
    def nvidia_check() -> None:
        card = nvidia_card()
        if card is None and not Path("/run/ashref-testing").exists():
            raise Trouble("This computer has no NVIDIA graphics card.")
        if card and not card["fits"]:
            raise Trouble("This card is newer than the driver Debian has, so it stays with the free one." if card["newer"] else
                          "NVIDIA no longer supports this card in its current driver, so it stays with the free one.")

    def nvidia_settle(self) -> None:
        """The driver is built for this computer's kernel; make sure of that before the free one steps aside."""
        self.tell(phase="settle", share=0.97)
        kernels = sorted(p.name for p in Path("/lib/modules").iterdir() if (p / "modules.dep").exists() and any(Path("/boot").glob(f"vmlinuz-{p.name}")))
        missing = [k for k in kernels if ran(["modinfo", "-k", k, "nvidia-current"])[0] and ran(["modinfo", "-k", k, "nvidia"])[0]]
        if not kernels or len(missing) == len(kernels):
            self.remove(["nvidia"])
            raise Trouble("The driver could not be built for this kernel. The free driver is back in use.")
        write(NV_OPTIONS, NV_OPTIONS_TEXT)
        for unit in ("nvidia-suspend", "nvidia-hibernate", "nvidia-resume"):
            ran(["systemctl", "enable", f"{unit}.service"])
        if ran(["update-initramfs", "-u", "-k", "all"])[0]:
            self.remove(["nvidia"])
            raise Trouble("The start-up files could not be written. The free driver is back in use.")
        if secure_boot():
            self.now["code"] = self.enrol()
        self.now["restart"] = True

    @staticmethod
    def enrol() -> str:
        """Secure Boot loads only drivers whose maker the firmware knows. This computer signed the driver with a key of its own; the
        firmware asks for a code at the next start before it accepts that key."""
        if not NV_KEY.exists():
            return ""
        if "already enrolled" in ran(["mokutil", "--test-key", str(NV_KEY)])[1]:
            return ""
        import secrets
        code = "".join(secrets.choice("123456789") for _ in range(8))
        p = subprocess.run(["mokutil", f"--generate-hash={code}"], capture_output=True, text=True, env=ENV)
        hashed = FOLDER / "enrol.hash"
        write(hashed, p.stdout, 0o600)
        ran(["mokutil", "--timeout", "-1"])                # the firmware's blue screen waits for an answer; by itself it is gone after ten seconds
        done = subprocess.run(["mokutil", "--import", str(NV_KEY), "--hash-file", str(hashed)], capture_output=True, text=True, env=ENV)
        hashed.unlink(missing_ok=True)
        if p.returncode or done.returncode:
            raise Trouble("The driver is installed, but Secure Boot did not take its key. Turn Secure Boot off in the firmware's settings, or remove the driver.")
        return code

    # -- off
    def remove(self, names: list[str]) -> None:
        for n in names:
            packages = [p for p in SETS[n].packages if p != "git"]             # Git itself is part of the system
            if n == "nvidia":
                packages = [p for p in dict.fromkeys(self.brought(n) + packages) if "nvidia" in p or p.startswith("glx-alternative")]
            if n == "phone":
                phone_rules(False)
                bluetooth(False)
            have = [p for p in packages if ran(["dpkg-query", "-W", "-f", "${db:Status-Status}", p])[1].strip() == "installed"]
            if have:
                code, out = ran([*APT, "--simulate", "remove", *have])
                gone = set(re.findall(r"^Remv (\S+)", out, re.M))
                if code or any(g.startswith("ashref-") for g in gone):
                    raise Trouble("Other parts of the system need these packages, so nothing was removed.")
                # What came along goes too, but only if that takes nothing the user installed for another reason.
                extra = set(re.findall(r"^Remv (\S+)", ran([*APT, "--simulate", "--auto-remove", "remove", *have])[1], re.M))
                self.apt(*(["--auto-remove"] if extra - gone <= set(self.brought(n)) else []), "remove", *have)
            if SETS[n].maker:
                makers.switch(SETS[n].maker, False)
            if n == "nvidia":
                NV_SOURCE.unlink(missing_ok=True)
                NV_OPTIONS.unlink(missing_ok=True)
                ran(["update-initramfs", "-u", "-k", "all"])
                self.now["restart"] = True
            (FOLDER / f"{n}.packages").unlink(missing_ok=True)

    @staticmethod
    def brought(name: str) -> list[str]:
        try:
            return (FOLDER / f"{name}.packages").read_text().split()
        except OSError:
            return []


# KDE Connect asks for Bluetooth when it starts. On a computer without it nobody answers, and it did nothing for 50 seconds. With
# the kernel's part loaded the Bluetooth service runs, has no adapter to show, and answers at once.
BLUETOOTH = Path("/etc/modules-load.d/ashref-phone.conf")


def bluetooth(on: bool) -> None:
    if on:
        BLUETOOTH.write_text("bluetooth\n")
        ran(["modprobe", "bluetooth"])
    else:
        BLUETOOTH.unlink(missing_ok=True)


def phone_rules(on: bool, run=ran) -> None:
    for net in NEARBY:
        for proto in ("tcp", "udp"):
            run(["ufw", *([] if on else ["--force", "delete"]), "allow", "proto", proto, "from", net, "to", "any", "port", PHONE_PORTS])


# -- chosen in the installer. The medium does not carry these programs, so the new system fetches them itself: a timer looks for the list
# after the start, waits for a network, and goes on until everything on it is there.
FIRST = "first.json"
TRIES = 4


def installer_page(group: str) -> str:
    """The settings of an installer page (Calamares' "netinstall") that offers the sets of a group. build/02-packages.sh writes them out."""
    title = {"developer": "Developer pack", "designer": "Designer pack"}[group]
    words = "Tick what you want; it is downloaded after the first start. Leave the boxes empty to go on without."      # the page has room for one line
    lines = ["---", "required: false", "groupsUrl: local", "label:", f"    sidebar: {json.dumps(title)}", f"    title: {json.dumps(words)}", "groups:",
             f"  - name: {json.dumps('Everything')}", f"    description: {json.dumps(f'About {ALL[group]} MB to download')}",
             "    selected: false", "    critical: false", "    expanded: true", "    packages:"]
    for s in SETS.values():
        if s.group == group:
            lines += [f"      - name: {json.dumps(s.title)}", f"        description: {json.dumps(f'{s.about} · about {s.download} MB')}"]
    return "\n".join(lines) + "\n"


def chosen(operations: list) -> list[str]:
    """The sets behind what those pages leave for the installer's jobs: a list of {"install" or "try_install": [title or {"name": title}]}."""
    keys, found = {s.title: k for k, s in SETS.items() if s.group in ("developer", "designer")}, []
    for op in operations or []:
        for kind in ("install", "try_install"):
            for item in op.get(kind) or []:
                name = keys.get(item.get("name") if isinstance(item, dict) else item)
                if name and name not in found:
                    found.append(name)
    return found


def first_list(folder: Path = FOLDER) -> dict:
    """{"names", "tries": how often a set was tried}; {} when nothing is left to fetch."""
    try:
        found = json.loads((folder / FIRST).read_text())
        names = [n for n in found["names"] if n in SETS]
        return {"names": names, "tries": dict(found.get("tries", {}))} if names else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def online() -> bool:
    import socket
    try:
        socket.create_connection(("deb.debian.org", 80), 8).close()
        return True
    except OSError:
        return False


def first(folder: Path = FOLDER, net=online, have=installed, go=None) -> int:
    """Fetch what was chosen in the installer: everything together, and one by one when that does not work, so that one set that can't be
    had doesn't keep the others away. Called by the timer until the list is gone."""
    todo = first_list(folder)
    if not todo:
        (folder / FIRST).unlink(missing_ok=True)
        return 0
    if not net() or busy(folder):
        return 0

    def started(names: list[str]) -> None:
        write(folder / WANTED.name, json.dumps({"names": names, "on": True, "first": True}))
        subprocess.run(["systemctl", "start", UNIT])                 # comes back when the work is done

    go = go or started
    names, tries = [n for n in todo["names"] if not have(n)], todo["tries"]
    if len(names) > 1 and not tries:
        go(names)
        names = [n for n in names if not have(n)]
    for n in list(names):
        go([n])
        tries[n] = tries.get(n, 0) + 1
        if have(n) or tries[n] >= TRIES:
            names.remove(n)
        write(folder / FIRST, json.dumps({"names": names, "tries": tries}))
    if not names:
        (folder / FIRST).unlink(missing_ok=True)
    return 0


def check(names: list[str]) -> list[str]:
    if not names or any(n not in SETS for n in names):
        raise ValueError("There is no such set of programs.")
    return list(dict.fromkeys(names))


def size(names: list[str]) -> int:
    """Bytes to download, by the package lists this computer has; 0 when they don't say."""
    p = subprocess.run([*APT, "--print-uris", "install", *(x for n in names for x in SETS[n].packages)], capture_output=True, text=True, timeout=60, env=ENV)
    return sum(int(m) for m in re.findall(r"^'\S+' \S+ (\d+)", p.stdout, re.M))


def main() -> int:
    os.umask(0o022)
    if "--first" in sys.argv:
        return first()
    try:
        wanted = json.loads(WANTED.read_text())
        names, on = check(wanted["names"]), bool(wanted["on"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        print("nothing to do:", e)
        return 1
    WANTED.unlink(missing_ok=True)
    work = Work(names, on)
    if wanted.get("first"):
        work.tell(first=True)
    try:
        (work.add if on else work.remove)(names)
    except (Trouble, RuntimeError, OSError, subprocess.SubprocessError) as e:
        if on and "nvidia" in names and not installed("nvidia"):
            NV_SOURCE.unlink(missing_ok=True)
        work.tell(phase="failed", error=str(e) if isinstance(e, (Trouble, RuntimeError)) else "Something unexpected went wrong. Details are in the journal.")
        print("failed:", e)
        return 1
    work.tell(phase="done", share=1.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
