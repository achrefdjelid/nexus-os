"""The files changed most recently, for the applications menu and the System Hub."""
from __future__ import annotations

import os
from pathlib import Path

from gi.repository import GLib


def recent_files(limit: int = 6) -> list[Path]:
    """The files changed most recently in the usual folders."""
    kinds = (GLib.UserDirectory.DIRECTORY_DOCUMENTS, GLib.UserDirectory.DIRECTORY_DOWNLOAD, GLib.UserDirectory.DIRECTORY_PICTURES, GLib.UserDirectory.DIRECTORY_DESKTOP,
             GLib.UserDirectory.DIRECTORY_VIDEOS, GLib.UserDirectory.DIRECTORY_MUSIC)
    found = []
    for kind in kinds:
        top = GLib.get_user_special_dir(kind)
        if not top or Path(top) == Path.home():
            continue
        folders = [top]
        try:
            folders += [e.path for e in os.scandir(top) if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")][:40]
        except OSError:
            continue
        for folder in folders:
            try:
                found += [(e.stat().st_mtime, e.path) for e in os.scandir(folder) if e.is_file(follow_symlinks=False) and not e.name.startswith(".") and not e.name.endswith(".desktop")]
            except OSError:
                continue
    return [Path(p) for _t, p in sorted(found, reverse=True)[:limit]]
