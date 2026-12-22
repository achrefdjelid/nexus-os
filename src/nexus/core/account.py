"""The person's own account on this computer: the name and picture the desktop shows. There is no online account."""
from __future__ import annotations

import os
import pwd
from pathlib import Path

from . import paths

FIGURE = paths.SHARE / "pictures/avatar.png"      # drawn by tools/clay.py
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


def _texture(path: Path, size: int = 0):
    """`size`: scale it down for a place this large, with twice the pixels for sharp displays."""
    from .ui import Gdk, GLib
    try:
        if size:
            from gi.repository import GdkPixbuf
            return Gdk.Texture.new_for_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), size * 2, size * 2, True))
        return Gdk.Texture.new_from_filename(str(path))
    except GLib.Error:
        return None


def avatar(size: int):
    """The account's picture, or the figure that stands in for it, as a round widget."""
    from .ui import Adw
    a = Adw.Avatar(size=size, text=name(), show_initials=True, css_classes=["nx-face"])
    a.set_custom_image(_texture(FACE if picture() else FIGURE, size))
    return a


def figure(size: int):
    """The same for a place with room to spare: the figure stands free, a picture of one's own is round."""
    from .ui import Gtk
    if picture() or not (t := _texture(FIGURE, size)):
        return avatar(round(size * 0.84))
    return Gtk.Image(paintable=t, pixel_size=size, halign=Gtk.Align.CENTER)
