"""The person's own account on this computer: the name and picture the desktop shows. There is no online account."""
from __future__ import annotations

import os
import pwd
from pathlib import Path

FACE = Path.home() / ".face"            # where Linux desktops and login screens look for it


def login() -> str:
    return pwd.getpwuid(os.getuid()).pw_name


def name() -> str:
    user = pwd.getpwuid(os.getuid())
    return user.pw_gecos.split(",")[0] or user.pw_name


def picture() -> Path | None:
    return FACE if FACE.is_file() else None


def set_picture(source: Path | None) -> None:
    """Store a square copy of a picture as the account's picture; None removes it."""
    if source is None:
        FACE.unlink(missing_ok=True)
        return
    from gi.repository import GdkPixbuf
    pix = GdkPixbuf.Pixbuf.new_from_file(str(source))
    pix = pix.apply_embedded_orientation() or pix
    side = min(pix.get_width(), pix.get_height())
    pix = pix.new_subpixbuf((pix.get_width() - side) // 2, (pix.get_height() - side) // 2, side, side).scale_simple(256, 256, GdkPixbuf.InterpType.HYPER)
    part = FACE.with_name(".face.part")
    pix.savev(str(part), "png", [], [])
    os.chmod(part, 0o644)
    part.replace(FACE)


def avatar(size: int):
    """The account's picture or initials, as a widget."""
    from .ui import Adw, Gdk, GLib
    a = Adw.Avatar(size=size, text=name(), show_initials=True)
    if picture():
        try:
            a.set_custom_image(Gdk.Texture.new_from_filename(str(FACE)))
        except GLib.Error:
            pass
    return a
