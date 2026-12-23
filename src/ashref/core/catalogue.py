"""The Store's catalogue: what applications there are, how they look and what they are good for.

Made by tools/make_store.py from what Debian publishes, and part of the ashref-desktop package, so the Store is full from
the first moment and without a network. Whether an application is installed, and in which version, PackageKit knows.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import unicodedata
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import paths

AGENT = {"User-Agent": "software-store"}
LIMIT = 6_000_000
GROUPS = [("internet", "Internet", "network-workgroup-symbolic"), ("work", "Office", "x-office-document-symbolic"), ("create", "Create", "applications-graphics-symbolic"),
          ("media", "Music and video", "applications-multimedia-symbolic"), ("games", "Games", "applications-games-symbolic"), ("learn", "Learning", "accessories-dictionary-symbolic"),
          ("code", "Programming", "utilities-terminal-symbolic"), ("tools", "Tools", "applications-utilities-symbolic")]


class Catalogue:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or paths.SHARE / "store"
        try:
            with gzip.open(self.folder / "catalogue.json.gz") as f:
                self.apps: list[dict] = json.load(f)["apps"]
        except (OSError, ValueError, KeyError):
            self.apps = []
        self.by_pkg = {a["pkg"]: a for a in self.apps}
        self._own_words()
        self.icons, self.shots = self._zip("icons.zip"), self._zip("shots.zip")
        self._words = {a["pkg"]: fold(" ".join((a["name"], a["pkg"], a["summary"], a["words"]))) for a in self.apps}

    def _own_words(self):
        """Names and descriptions written for this Store, for the applications people look for most; they also come first.
        The others keep what their makers say, tidied up."""
        try:
            rows = [line.split("\t") for line in (self.folder / "words.tsv").read_text().splitlines() if line and not line.startswith("#")]
        except OSError:
            rows = []
        place = {}
        for n, (pkg, name, about) in enumerate(rows):
            if a := self.by_pkg.get(pkg):
                a["words"] = f"{a['words']} {a['name']} {a['summary']}"        # still found by its old name
                a["name"], a["summary"] = name, about
                place[pkg] = n
        for a in self.apps:
            if a["pkg"] not in place:
                a["name"] = re.sub(r"\s*\((?:installer|as root|GTK UI|Qt UI|Terminal)\)$", "", a["name"])
                a["summary"] = tidy(a["summary"])
        self.apps.sort(key=lambda a: place.get(a["pkg"], len(place)))

    def _zip(self, name: str) -> zipfile.ZipFile | None:
        try:
            return zipfile.ZipFile(self.folder / name)
        except (OSError, zipfile.BadZipFile):
            return None

    @staticmethod
    def _read(z: zipfile.ZipFile | None, name: str) -> bytes | None:
        try:
            return z.read(name) if z else None
        except (KeyError, OSError, zipfile.BadZipFile):
            return None

    def icon(self, app: dict) -> bytes | None:
        return self._read(self.icons, app["icon"])

    def shot(self, app: dict) -> bytes | None:
        """The picture that came with the system, if this application has one."""
        return self._read(self.shots, app["pkg"] + ".jpg")

    def group(self, ident: str) -> list[dict]:
        return [a for a in self.apps if a["group"] == ident]

    def search(self, text: str, limit: int = 80) -> list[dict]:
        words = fold(text).split()
        if not words:
            return []
        q, found = " ".join(words), []
        for n, a in enumerate(self.apps):
            if all(w in self._words[a["pkg"]] for w in words):
                name = fold(a["name"])
                found.append(((name != q and a["pkg"] != q, not name.startswith(q), q not in name, n), a))
        return [a for _k, a in sorted(found, key=lambda f: f[0])][:limit]


def tidy(text: str) -> str:
    text = " ".join(text.split()).rstrip(".")
    text = re.sub(r"^(?:an?|the) (?=\w)", "", text, flags=re.I)
    return text[:1].upper() + text[1:]


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


# -- pictures on Debian's server
def _get(address: str, timeout: float = 15) -> bytes:
    if not address.startswith("https://"):
        raise ValueError("only https addresses are fetched")
    with urllib.request.urlopen(urllib.request.Request(address, headers=AGENT), timeout=timeout) as r:
        data = r.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("the picture is too large")
    return data


def _listing(address: str) -> list[str]:
    return re.findall(r'href="([^"?/.][^"]*)"', _get(address).decode("utf-8", "replace"))


def present(shots: list[list[str]]) -> list[list[str]]:
    """Where an application's pictures are now. Debian files them under a checksum that changes whenever the application
    is published again, while the catalogue keeps the old one; the server's own listing knows the present one."""
    base, _, _rest = shots[0][0].partition("/screenshots/")
    folder = base.rsplit("/", 1)[0] + "/"
    for sub in [n for n in _listing(folder) if n.endswith("/")]:
        try:
            names = _listing(f"{folder}{sub}screenshots/")
        except urllib.error.HTTPError:
            continue
        found: dict[int, dict[int, str]] = {}
        for n in names:
            if m := re.fullmatch(r"image-(\d+)_(\d+)x\d+(?:@1)?\.png", n):
                found.setdefault(int(m[1]), {})[int(m[2])] = f"{folder}{sub}screenshots/{n}"
        if found:
            return [[sizes.get(624) or sizes[max(sizes)], sizes[max(sizes)]] for _n, sizes in sorted(found.items())][:6]
    return []


def fetch(address: str) -> bytes:
    """One picture, kept in the cache folder afterwards."""
    keep = paths.CACHE / "store" / (hashlib.sha256(address.encode()).hexdigest()[:32] + ".img")
    if keep.is_file():
        return keep.read_bytes()
    data = _get(address)
    keep.parent.mkdir(parents=True, exist_ok=True)
    paths.atomic_write(keep, data)
    return data


def pictures(app: dict) -> list[list[str]]:
    """The addresses of an application's pictures: small and large of each. Looks them up again when they have moved."""
    if not app["shots"]:
        return []
    try:
        fetch(app["shots"][0][0])
        return app["shots"]
    except (OSError, ValueError) as e:
        if isinstance(e, urllib.error.HTTPError) and e.code in (404, 410) and app["shots"][0][0].startswith("https://appstream.debian.org/"):
            app["shots"] = present(app["shots"])
            return app["shots"]
        raise
