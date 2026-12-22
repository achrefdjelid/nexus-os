#!/usr/bin/env python3
"""Make the Store's catalogue: data/store/catalogue.json.gz and data/store/icons.zip.

Debian publishes a description of every graphical application in its archive (AppStream "DEP-11"), with icons and
pictures. Reading all of it takes many seconds and needs a connection, so it is boiled down here, once per release, to
what the Store shows. The Store then opens at once, full, with or without a network. The best known applications also
bring one picture of themselves (shots.zip); further pictures are fetched from Debian's server when a page is opened.

A few applications Debian describes without an icon, and Brave, which is not in Debian, are added by hand (EXTRA). Their
icons come from the Papirus theme (GPL-3, package papirus-icon-theme).

    tools/make_store.py [--cache DIR]
"""
from __future__ import annotations

import argparse
import gzip
import html
import io
import json
import lzma
import re
import subprocess
import sys
import tarfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from nexus.core.catalogue import present  # noqa: E402

MIRROR = "https://deb.debian.org/debian/dists/trixie"
MEDIA = "https://appstream.debian.org/media/trixie"
FILES = {"main.yml.xz": f"{MIRROR}/main/dep11/Components-amd64.yml.xz", "main-icons.tar.gz": f"{MIRROR}/main/dep11/icons-128x128.tar.gz",
         "contrib.yml.xz": f"{MIRROR}/contrib/dep11/Components-amd64.yml.xz", "contrib-icons.tar.gz": f"{MIRROR}/contrib/dep11/icons-128x128.tar.gz",
         "main-icons64.tar.gz": f"{MIRROR}/main/dep11/icons-64x64.tar.gz", "contrib-icons64.tar.gz": f"{MIRROR}/contrib/dep11/icons-64x64.tar.gz",
         "papirus.deb": "https://deb.debian.org/debian/pool/main/p/papirus-icon-theme/papirus-icon-theme_20250501-1_all.deb",
         "popcon.gz": "https://popcon.debian.org/by_inst.gz"}
# group -> the menu categories that lead there; the first match wins
GROUPS = [("games", {"Game"}), ("code", {"Development", "IDE", "Debugger"}), ("create", {"Graphics", "AudioVideoEditing", "Photography", "Recorder", "Sequencer", "3DGraphics", "Music"}),
          ("learn", {"Education", "Science", "Math", "Languages"}), ("internet", {"Network", "WebBrowser", "Email", "Chat"}), ("work", {"Office", "WordProcessor", "Calendar", "Finance"}),
          ("media", {"AudioVideo", "Audio", "Video", "Player"}), ("tools", {"Utility", "System", "Settings", "Accessibility"})]
MOVED = {"obs-studio": "create", "kdenlive": "create", "audacity": "create", "handbrake": "media", "godot3-editor": "code", "scratch": "learn", "gimp": "create", "blender": "create",
         "stellarium": "learn", "geogebra": "learn", "gnome-maps": "learn", "vlc": "media", "wireshark": "internet"}
EXTRA = [  # package, name, group, Papirus icon, summary, homepage, licence
    ("brave-browser", "Brave", "internet", "brave", "Private web browser that blocks ads and trackers", "https://brave.com", "MPL-2.0",
     "A fast web browser built on Chromium. Shields block advertisements and trackers on every page, and extensions from the Chrome Web Store work.\n\nBrave comes from its makers' own signed repository, not from Debian."),
    ("darktable", "Darktable", "create", "darktable", "Develop and organise photographs", "https://www.darktable.org", "GPL-3.0+", "A darkroom for photographers: reads the raw files of most cameras, develops them without touching the original, and keeps your collection in order."),
    ("codeblocks", "Code::Blocks", "code", "codeblocks", "Write C and C++ programs", "https://www.codeblocks.org", "GPL-3.0", "A development environment for C, C++ and Fortran with an editor, a debugger and project management. Well suited to courses that start with C."),
    ("emacs", "Emacs", "code", "emacs", "The extensible text editor", "https://www.gnu.org/software/emacs/", "GPL-3.0+", "An editor that can be shaped into almost anything: programming in every language, notes, mail and planning."),
    ("keepassxc", "KeePassXC", "tools", "keepassxc", "Keep your passwords in one encrypted file", "https://keepassxc.org", "GPL-3.0", "Stores passwords, notes and one-time codes in an encrypted file on your own computer, and fills them into the browser."),
    ("bleachbit", "BleachBit", "tools", "bleachbit", "Free disk space and remove traces", "https://www.bleachbit.org", "GPL-3.0+", "Finds caches, logs and leftovers of many programs and removes the ones you choose."),
    ("gcompris-qt", "GCompris", "learn", "gcompris-qt", "Educational games for children from 2 to 10", "https://gcompris.net", "AGPL-3.0", "More than 180 activities: reading, counting, geography, chess, memory and much more. Available in Arabic and French."),
    ("strawberry", "Strawberry", "media", "strawberry", "Play and organise a music collection", "https://www.strawberrymusicplayer.org", "GPL-3.0", "A music player for people with a collection: tags, lyrics, covers, playlists and high quality output."),
    ("extremetuxracer", "Extreme Tux Racer", "games", "extremetuxracer", "Slide down snowy mountains with Tux", "https://sourceforge.net/projects/extremetuxracer/", "GPL-2.0", "Race a penguin down the mountain, collect herring and beat the clock."),
    ("frozen-bubble", "Frozen Bubble", "games", "frozen-bubble", "Pop the frozen bubbles", "http://www.frozen-bubble.org", "GPL-2.0", "The classic bubble shooter with a hundred levels, for one or two players."),
    ("warzone2100", "Warzone 2100", "games", "warzone2100", "3D real-time strategy", "https://wz2100.net", "GPL-2.0+", "Rebuild after the collapse: a large campaign, a deep technology tree, unit design, and battles against others over the network."),
    ("wesnoth", "Battle for Wesnoth", "games", "wesnoth", "Turn-based fantasy strategy", "https://www.wesnoth.org", "GPL-2.0+", "Lead elves, orcs, dwarves and others through many campaigns, alone or with friends."),
    ("pingus", "Pingus", "games", "pingus", "Guide the penguins home", "https://pingus.seul.org", "GPL-3.0+", "A puzzle game in the manner of Lemmings: give the penguins jobs so that they all reach the exit."),
    ("ardour", "Ardour", "create", "ardour", "Record, edit and mix music", "https://ardour.org", "GPL-2.0+", "A complete recording studio: many tracks, effects, automation and MIDI."),
    ("filezilla", "FileZilla", "internet", "filezilla", "Copy files to and from servers", "https://filezilla-project.org", "GPL-2.0+", "Transfers files over FTP, FTPS and SFTP, several at a time, and continues where it stopped."),
    ("timeshift", "Timeshift", "tools", "timeshift", "Return the system to an earlier day", "https://github.com/linuxmint/timeshift", "GPL-3.0+", "Takes snapshots of the system files so that a change that went wrong can be undone. Your own files are left alone."),
    ("vim-gtk3", "Vim", "code", "vim", "The editor for quick hands", "https://www.vim.org", "Vim", "A text editor driven from the keyboard, with a window of its own."),
    ("tuxpaint", "Tux Paint", "learn", "tuxpaint", "Drawing for children", "https://tuxpaint.org", "GPL-2.0+", "Brushes, stamps, magic effects and sounds, made for small hands."),
    ("tuxmath", "Tux Math", "learn", "tuxmath", "Learn to count by playing", "https://www.tux4kids.com", "GPL-3.0+", "Solve the sums before the comets reach the cities."),
    ("hedgewars", "Hedgewars", "games", "hedgewars", "Hedgehogs with rockets", "https://www.hedgewars.org", "GPL-2.0", "Turn-based battles between teams of hedgehogs, alone, on one computer or over the network."),
    ("teeworlds", "Teeworlds", "games", "teeworlds", "Fast platform shooter for many players", "https://www.teeworlds.com", "Zlib", "Jump, hook and shoot your way through small arenas with up to sixteen players."),
]
# The ones the Store's front page and the tops of its categories show: these bring a picture along.
KNOWN = """firefox-esr thunderbird chromium remmina transmission-gtk qbittorrent wireshark hexchat pidgin torbrowser-launcher kdeconnect syncthing-gtk mumble gajim filezilla libreoffice-writer
libreoffice-calc libreoffice-impress evince calibre pdfarranger xournalpp gnucash texstudio foliate okular gimp inkscape krita blender kdenlive obs-studio audacity shotcut scribus freecad librecad openscad
digikam rawtherapee shotwell flameshot simple-scan kolourpaint font-manager picard lmms vlc mpv rhythmbox kodi clementine celluloid handbrake easyeffects quodlibet audacious smplayer elisa shortwave
steam-installer lutris supertuxkart supertux 0ad luanti openttd gnome-chess aisleriot gnome-mines gnome-sudoku gnome-2048 dosbox retroarch dolphin-emu scummvm quadrapassel stellarium gnome-maps geogebra
marble kalzium qalculate-gtk ktouch kstars octave openboard kiwix gnumeric geany kate meld arduino thonny qtcreator sqlitebrowser gnome-boxes git-cola gitg bluefish notepadqq gnome-builder kdevelop poedit
jupyter-notebook gparted virt-manager gnome-disk-utility baobab nextcloud-desktop wine deja-dup gnome-clocks virt-viewer gnome-weather homebank ghostwriter""".split()
INSTEAD = {"emacs-common", "vim-common", "neovim-runtime", "keepassxc-full", "imagemagick-7.q16", "calf-plugins", "planner-data", "pim-data-exporter", "python3-opensnitch-ui", "alsa-tools-gui", "xpdf",
           "xwaylandvideobridge", "krb5-auth-dialog"}     # helpers that are not what somebody looks for
HIDDEN = re.compile(r"^(nexus-|gnome-shell|plasma-|kde-config|xfce4-(panel|settings|session)|mate-(panel|control)|cinnamon|lxqt-|budgie|gnome-control|gnome-software|plasma|discover|synaptic|"
                    r"muon|gnome-initial|gnome-tour|systemsettings|libreoffice-(gtk|kf|qt|plasma)|activity-aware)")


def fetch(cache: Path) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    jobs = [subprocess.Popen(["curl", "-fsSL", "--retry", "3", "-o", str(cache / name), url]) for name, url in FILES.items() if not (cache / name).exists()]
    if any(j.wait() for j in jobs):
        raise SystemExit("the catalogue could not be downloaded")


def settle(apps: list[dict]) -> None:
    """Replace addresses that Debian has moved since it wrote its catalogue."""
    def one(a):
        for _ in range(3):
            try:
                a["shots"] = present(a["shots"])
                return
            except (OSError, ValueError):
                time.sleep(1)
        print("pictures of", a["pkg"], "could not be looked up")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, [a for a in apps if a["shots"] and a["shots"][0][0].startswith(MEDIA)]))


def small_jpeg(data: bytes) -> bytes | None:
    try:
        im = Image.open(io.BytesIO(data)).convert("RGBA")
    except OSError:
        return None
    back = Image.new("RGBA", im.size, (24, 18, 38, 255))
    back.alpha_composite(im)
    out = io.BytesIO()
    back.convert("RGB").save(out, "JPEG", quality=82, optimize=True)
    return out.getvalue()


def papirus(deb: Path, folder: Path) -> Path:
    where = folder / "papirus"
    if not where.exists():
        subprocess.run(["dpkg-deb", "-x", str(deb), str(where)], check=True)
    return where / "usr/share/icons/Papirus/64x64/apps"


def draw(svg: Path) -> bytes:
    """An SVG as a 128 px PNG."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    return bytes(GdkPixbuf.Pixbuf.new_from_file_at_size(str(svg), 128, 128).save_to_bufferv("png", [], [])[1])


def plain(markup: str) -> str:
    """AppStream's small HTML as paragraphs and bullets."""
    text = re.sub(r"\s+", " ", markup)
    text = re.sub(r"<li>\s*", "\n• ", text)
    text = re.sub(r"</(p|ul|ol)>|<p>", "\n\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", re.sub(r"\n{2,}(?=•)", "\n", text)).strip()
    if len(text) > 1400:
        text = text[:1400].rsplit(" ", 1)[0] + " …"
    return text


def picture(entry: dict) -> list[str] | None:
    """The small and the large address of one screenshot."""
    full = entry.get("source-image", {}).get("url")
    small = sorted((t for t in entry.get("thumbnails", []) if t.get("width", 0) >= 500), key=lambda t: t["width"])
    if not full and not small:
        return None
    whole = lambda u: u if "://" in u else f"{MEDIA}/{u}"  # noqa: E731
    large = small[-1]["url"] if small else full
    return [whole(small[0]["url"] if small else full), whole(large)]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, default=ROOT / ".work/dep11")
    cache = p.parse_args().cache
    fetch(cache)
    rank = {}
    for line in gzip.open(cache / "popcon.gz", "rt", errors="replace"):
        parts = line.split()
        if len(parts) > 3 and parts[0].isdigit():
            rank.setdefault(parts[1], int(parts[3]))            # people who use it regularly
    icons: dict[str, bytes] = {}
    for part in ("main-icons64", "contrib-icons64", "main-icons", "contrib-icons"):      # the large one wins
        with tarfile.open(cache / f"{part}.tar.gz") as t:
            for m in t:
                if m.isfile() and m.size < 200_000:
                    icons[Path(m.name).name] = t.extractfile(m).read()
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    apps: dict[str, dict] = {}
    for part in ("main", "contrib"):
        for c in yaml.load_all(lzma.open(cache / f"{part}.yml.xz").read(), Loader=loader):
            if not c or c.get("Type") != "desktop-application" or not c.get("Package") or HIDDEN.match(c["Package"]) or c["Package"] in INSTEAD:
                continue
            icon = next((i["name"] for i in c.get("Icon", {}).get("cached", []) if i["name"] in icons), None)
            name, pkg = c.get("Name", {}).get("C"), c["Package"]
            if not icon or not name:
                continue
            cats = set(c.get("Categories", []))
            group = MOVED.get(pkg) or next((g for g, words in GROUPS if cats & words), "tools")
            shots = [s for s in (picture(e) for e in c.get("Screenshots", [])) if s][:6]
            entry = {"id": c["ID"].removesuffix(".desktop"), "pkg": pkg, "name": name, "summary": (c.get("Summary", {}).get("C") or "").strip().rstrip("."), "text": plain(c.get("Description", {}).get("C") or ""),
                     "group": group, "icon": icon, "shots": shots, "url": c.get("Url", {}).get("homepage", ""), "licence": c.get("ProjectLicense", ""),
                     "by": (c.get("Developer", {}).get("name", {}) or {}).get("C", ""), "words": " ".join(c.get("Keywords", {}).get("C", [])[:12]) if isinstance(c.get("Keywords", {}).get("C"), list) else "",
                     "users": rank.get(pkg, 0), "part": part}
            # A package may carry several launchers. The one named like the package, or with the most to tell, stands for it.
            old = apps.get(pkg)
            weight = lambda e: (pkg.split("-")[0].casefold() in e["name"].casefold().replace(" ", ""), len(e["shots"]) > 0, len(e["text"]))  # noqa: E731
            if old is None or weight(entry) > weight(old):
                apps[pkg] = entry
    theme = papirus(cache / "papirus.deb", cache)
    for pkg, name, group, icon, summary, url, licence, text in EXTRA:
        if pkg not in apps:
            icons[f"extra_{pkg}.png"] = draw(theme / f"{icon}.svg") if (theme / f"{icon}.svg").exists() else b""
            if not icons[f"extra_{pkg}.png"]:
                print("no icon for", pkg)
                continue
            apps[pkg] = {"id": pkg, "pkg": pkg, "name": name, "summary": summary, "text": text, "group": group, "icon": f"extra_{pkg}.png", "shots": [], "url": url, "licence": licence, "by": "",
                         "words": "", "users": rank.get(pkg, 0) or 1000, "part": "brave" if pkg == "brave-browser" else "main"}
    known = [apps[k] for k in KNOWN if k in apps]
    if missing := [k for k in KNOWN if k not in apps]:
        print("not in the catalogue:", *missing)
    settle(known)
    out = ROOT / "data/store"
    out.mkdir(parents=True, exist_ok=True)
    listed = sorted(apps.values(), key=lambda a: -a["users"])
    with open(out / "catalogue.json.gz", "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as f:
        f.write(json.dumps({"apps": listed}, ensure_ascii=False, separators=(",", ":")).encode())
    with zipfile.ZipFile(out / "icons.zip", "w", zipfile.ZIP_STORED) as z:
        for a in listed:
            z.writestr(zipfile.ZipInfo(a["icon"], (2026, 1, 1, 0, 0, 0)), icons[a["icon"]])
    def shot(a):
        data = subprocess.run(["curl", "-fsSL", "--max-time", "30", a["shots"][0][0]], capture_output=True).stdout
        return a, small_jpeg(data) if data else None
    with ThreadPoolExecutor(8) as pool, zipfile.ZipFile(out / "shots.zip", "w", zipfile.ZIP_STORED) as z:
        kept = 0
        for a, data in pool.map(shot, [a for a in known if a["shots"]]):
            if data:
                z.writestr(zipfile.ZipInfo(a["pkg"] + ".jpg", (2026, 1, 1, 0, 0, 0)), data)
                kept += 1
    print(f"{kept} pictures packed")
    print(f"{len(listed)} applications, {sum(bool(a['shots']) for a in listed)} with pictures")


if __name__ == "__main__":
    main()
