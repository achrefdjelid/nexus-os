"""Which icons the applications wear: those of Ashref OS, those of the template, or a picture the person chose for a single one.

Everything is an ordinary icon theme, so every program follows, not only ours. Ashref-apps-NAME (tools/appicons.py) has the system's icons
for the applications and takes the rest from the template NAME. Own choices become a small theme in the person's folder that inherits from
the one in use. Its name changes with its contents: programs notice a new name at once, new files in an old folder only sometimes."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path

from . import looks, paths

HOME = paths.DATA.parent / "icons"                 # where the person's own icon themes belong
KEPT = paths.DATA / "icons"                        # copies of the pictures they chose
OWN = "Ashref-own-"
KINDS = (".svg", ".png")
SYSTEM = next((p for p in (paths.SHARE / "icons", Path("/usr/share/icons")) if (p / "Ashref-apps").is_dir()), Path("/usr/share/icons"))
SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\Z")


def base(settings) -> str:
    """The theme without the choices for single applications."""
    look = looks.of(settings.get("appearance.template")).icons
    ours = "Ashref-apps" + look.removeprefix("Ashref")
    return ours if settings.get("appearance.icons") == "ashref" and (SYSTEM / ours / "index.theme").is_file() else look


def file_of(choice: str) -> Path | None:
    """The picture behind a choice: "THEME/NAME" from one of our sets, or a copy in KEPT."""
    if choice.startswith("/"):
        p = Path(choice)
        return p if p.suffix in KINDS and p.is_file() else None
    theme, _, name = choice.partition("/")
    if not SAFE.match(theme) or not SAFE.match(name):
        return None
    p = SYSTEM / theme / "scalable/apps" / f"{name}.svg"
    return p if p.is_file() else None


def chosen(settings) -> dict[str, Path]:
    found = {name: file_of(str(c)) for name, c in settings.get("appearance.icons_own").items() if SAFE.match(name)}
    return {name: p for name, p in found.items() if p}


def name(settings) -> str:
    """The icon theme to use now. It is made on the way when it doesn't exist yet."""
    under, own = base(settings), chosen(settings)
    if not own:
        return under
    ident = hashlib.sha256(json.dumps([under, sorted((n, str(p), p.stat().st_mtime_ns) for n, p in own.items())]).encode()).hexdigest()[:10]
    theme = HOME / f"{OWN}{ident}"
    if not (theme / "index.theme").is_file():
        try:
            make(theme, under, own)
        except OSError:
            return under
    return theme.name


def make(theme: Path, under: str, own: dict[str, Path]):
    HOME.mkdir(parents=True, exist_ok=True)
    old = sorted((p for p in HOME.glob(f"{OWN}*") if p.is_dir()), key=lambda p: p.stat().st_mtime)
    for p in old[:-1]:                                   # the last one can still be in use for a moment
        shutil.rmtree(p, ignore_errors=True)
    new = HOME / f".{theme.name}.{os.getpid()}"
    apps = new / "scalable/apps"
    apps.mkdir(parents=True)
    for n, p in own.items():
        shutil.copyfile(p, apps / f"{n}{p.suffix}")
    (new / "index.theme").write_text(
        f"[Icon Theme]\nName=Own icons\nComment=Icons chosen in Settings\nInherits={under},Ashref,Adwaita,hicolor\nDirectories=scalable/apps\n\n"
        "[scalable/apps]\nContext=Applications\nSize=64\nType=Scalable\nMinSize=8\nMaxSize=512\n")
    try:
        new.rename(theme)
    except OSError:                                      # another program was quicker
        shutil.rmtree(new, ignore_errors=True)
        if not (theme / "index.theme").is_file():
            raise


def variants(app: str) -> list[tuple[str, str]]:
    """(choice, where it is from) for an application: its icon in every set. Other applications get ours to choose from."""
    out = []
    for theme in ["Ashref-apps", *dict.fromkeys(look.icons for look in looks.LOOKS.values())]:
        choice = f"{theme}/{app}"
        if file_of(choice):
            out.append((choice, "Ashref OS" if theme == "Ashref-apps" else next(k.name for k in looks.LOOKS.values() if k.icons == theme)))
    return out


def all_ours() -> list[str]:
    return [f"Ashref-apps/{p.stem}" for p in sorted((SYSTEM / "Ashref-apps/scalable/apps").glob("*.svg"))]


def keep(app: str, picture: Path) -> str:
    """Copies a picture the person chose, so that it stays when they move the original. Returns the choice to store."""
    if not SAFE.match(app):
        raise ValueError(app)
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    KEPT.mkdir(parents=True, exist_ok=True)
    drawn = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(picture), 256, 256, True)      # raises when it is no picture
    stamp = hashlib.sha256(picture.read_bytes()).hexdigest()[:8]
    to = KEPT / f"{app}-{stamp}{'.svg' if picture.suffix.lower() == '.svg' else '.png'}"
    if to.suffix == ".svg":
        shutil.copyfile(picture, to)
    else:
        side = max(drawn.get_width(), drawn.get_height())
        square = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, side, side)
        square.fill(0)
        drawn = drawn if drawn.get_has_alpha() else drawn.add_alpha(False, 0, 0, 0)
        drawn.copy_area(0, 0, drawn.get_width(), drawn.get_height(), square, (side - drawn.get_width()) // 2, (side - drawn.get_height()) // 2)
        square.savev(str(to), "png", [], [])
    for p in KEPT.glob(f"{app}-????????.*"):
        if p != to:
            p.unlink(missing_ok=True)
    return str(to)
