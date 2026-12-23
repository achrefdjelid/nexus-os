"""Applications from Flathub, for one user: installed in the home folder, so no administrator is involved, each in its own container.

Flathub signs what it publishes; its key is in data/store/flathub.flatpakrepo, which is part of the system.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Callable

from . import paths

REMOTE = "flathub"


def _lib():
    import gi
    gi.require_version("Flatpak", "1.0")
    from gi.repository import Flatpak, Gio, GLib
    return Flatpak, Gio, GLib


def there() -> bool:
    try:
        _lib()
        return True
    except (ImportError, ValueError):
        return False


def installation():
    Flatpak, _Gio, GLib = _lib()
    own = Flatpak.Installation.new_user(None)
    try:
        own.get_remote_by_name(REMOTE, None)
    except GLib.Error:
        data = (paths.SHARE / "store/flathub.flatpakrepo").read_bytes()
        own.add_remote(Flatpak.Remote.new_from_file(REMOTE, GLib.Bytes.new(data)), True, None)
        own.drop_caches(None)
    return own


def installed() -> dict[str, str]:
    """Application -> version. Without touching the network, and empty when nothing was ever installed from there."""
    if not (Path.home() / ".local/share/flatpak/app").is_dir() or not there():
        return {}
    Flatpak, _Gio, _GLib = _lib()
    return {r.get_name(): r.get_appdata_version() or "" for r in Flatpak.Installation.new_user(None).list_installed_refs_by_kind(Flatpak.RefKind.APP, None)}


def size(app: str) -> tuple[int, int]:
    """Bytes to download and on the drive, for the application alone."""
    own = installation()
    ref = own.fetch_remote_ref_sync(REMOTE, _lib()[0].RefKind.APP, app, None, "stable", None)
    return ref.get_download_size(), ref.get_installed_size()


def pending() -> list[str]:
    """Installed applications and parts of theirs that have an update."""
    if not installed():
        return []
    return [r.get_name() for r in installation().list_installed_refs_for_update(None)]


def _run(fill: Callable, tell: Callable[[float, str], None]) -> None:
    Flatpak, _Gio, GLib = _lib()
    t = Flatpak.Transaction.new_for_installation(installation(), None)
    t.set_no_interaction(True)
    fill(t)
    state = {"n": 0, "all": 1}

    def ready(t):
        state["all"] = max(1, len(t.get_operations()))
        return True

    def begins(_t, op, progress):
        state["n"] += 1
        n, name = state["n"], op.get_ref().split("/")[1]
        progress.set_update_frequency(300)
        progress.connect("changed", lambda p: tell(min(1.0, (n - 1 + p.get_progress() / 100) / state["all"]), f"{name}: {p.get_status()}"))
    t.connect("ready", ready)
    t.connect("new-operation", begins)
    t.connect("operation-error", lambda _t, op, _e, _d: op.get_operation_type() != Flatpak.TransactionOperationType.INSTALL or not op.get_ref().startswith("app/"))
    t.run(None)


def install(app: str, tell=lambda _f, _t: None) -> None:
    _run(lambda t: t.add_install(REMOTE, f"app/{app}/x86_64/stable", None), tell)


def remove(app: str, tell=lambda _f, _t: None) -> None:
    _run(lambda t: t.add_uninstall(f"app/{app}/x86_64/stable"), tell)
    subprocess.run(["flatpak", "uninstall", "--user", "--unused", "-y", "--noninteractive"], capture_output=True, timeout=600, check=False)       # parts nothing uses any more


def update(tell=lambda _f, _t: None) -> None:
    def fill(t):
        for r in installation().list_installed_refs_for_update(None):
            t.add_update(r.format_ref(), None, None)
    if installed():
        _run(fill, tell)


def main() -> int:
    """Once a day (ashref-apps-update.timer): new versions of these applications, if the computer updates itself at all."""
    if not installed():
        return 0
    from . import system
    try:
        if not json.loads(json.dumps(system.ashrefd("GetAutomaticUpdates"))):
            return 0
    except system.SystemProblem:
        pass
    update()
    return 0


if __name__ == "__main__":
    sys.exit(main())
