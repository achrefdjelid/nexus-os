"""A stick or a drive was plugged in: make its files available, say so, and open it, as people expect.

What was already there when the desktop started is left alone. A stick can have several parts; they are handled together."""
from __future__ import annotations

from ..core.ui import Gio, GLib

SETTLE = 700                           # milliseconds in which the parts of one drive turn up


def size_of(root: Gio.File) -> str:
    try:
        i = root.query_filesystem_info("filesystem::size,filesystem::free", None)
        total, free = i.get_attribute_uint64("filesystem::size"), i.get_attribute_uint64("filesystem::free")
        return f"{GLib.format_size(free)} free of {GLib.format_size(total)}" if total else ""
    except GLib.Error:
        return ""


class Drives:
    def __init__(self, shell):
        self.shell, self.notes = shell, []          # (the drive, its volumes, its mounts, the notification about it)
        self.fresh: dict[object, list] = {}
        self.monitor = Gio.VolumeMonitor.get()
        self.monitor.connect("volume-added", lambda _m, v: self.added(v))
        for sig in ("volume-removed", "drive-disconnected"):
            self.monitor.connect(sig, lambda _m, _v: GLib.timeout_add(150, self.removed) and None)

    @staticmethod
    def wanted(volume) -> bool:
        """Whether it was plugged in by somebody: a stick, a card, a drive on a cable. Not a disk inside the computer."""
        drive = volume.get_drive()
        return drive is not None and (drive.is_removable() or drive.is_media_removable()) and (volume.can_mount() or volume.get_mount() is not None)

    def added(self, volume):
        if self.shell.settings.get("drives.plugged") == "nothing" or not self.wanted(volume):
            return
        drive = volume.get_drive()
        if drive not in self.fresh:
            self.fresh[drive] = []
            GLib.timeout_add(SETTLE, lambda: self.mount(drive, self.fresh.pop(drive)) and False)
        self.fresh[drive].append(volume)

    def mount(self, drive, volumes: list):
        left, ready, locked = [len(volumes)], [], []

        def one(volume, problem=None):
            mount = volume.get_mount()
            if mount is not None:
                ready.append(mount)
            elif problem is not None:
                locked.append((volume, problem))
            left[0] -= 1
            if not left[0]:
                self.tell(drive, volumes, ready, locked)

        def done(volume, res):
            try:
                volume.mount_finish(res)
                one(volume)
            except GLib.Error as e:
                one(volume, e)
        for v in volumes:
            if v.get_mount() is not None:
                one(v)
            else:                              # without anything to ask with: an encrypted drive answers with an error, and Files asks for the password
                v.mount(Gio.MountMountFlags.NONE, None, None, done)

    def tell(self, drive, volumes: list, ready: list, locked: list):
        s, post = self.shell.settings, self.shell.notifications.post
        away = ("Safely remove", lambda: self.eject(drive, volumes, ready))
        if ready:
            first = ready[0]
            show = lambda: self.open(first)  # noqa: E731
            note = post(first.get_name(), " · ".join(x for x in ("Plugged in", size_of(first.get_root()), f"{len(ready)} parts" if len(ready) > 1 else "") if x),
                        "drive-removable-media-symbolic", actions=(("Open", show), away), sure=True)
            if s.get("drives.plugged") == "open" and not self.shell.locked():
                show()
        else:
            name = volumes[0].get_name() if volumes else drive.get_name()
            note = post(name, "Plugged in. It is locked with a password, or its format is not known here.", "drive-removable-media-symbolic",
                        actions=(("Open Files", lambda: self.shell.spawn(["ashref-app", "files"])),), sure=True)
            for _v, e in locked:
                self.shell.log.info("drive: %s", e.message)
        self.notes.append((drive, volumes, note))

    def open(self, mount):
        self.shell.spawn(["ashref-app", "files", mount.get_root().get_path() or mount.get_root().get_uri()])

    def eject(self, drive, volumes: list, mounts: list):
        post, name = self.shell.notifications.post, mounts[0].get_name() if mounts else drive.get_name()

        def done(finish, res):
            try:
                finish(res)
                post(f"{name} can be removed now", "", "media-eject-symbolic", sure=True)
            except GLib.Error as e:
                if mounts and not any(v.get_mount() for v in volumes):       # everything is written; only the power could not be cut
                    self.shell.log.info("drive: %s", e.message)
                    post(f"{name} can be removed now", "", "media-eject-symbolic", sure=True)
                else:
                    self.notes.append((drive, volumes, post(f"{name} is still in use", e.message, "dialog-warning-symbolic", 2, sure=True)))
        if drive.can_eject():
            drive.eject_with_operation(Gio.MountUnmountFlags.NONE, None, None, lambda d, r: done(d.eject_with_operation_finish, r))
        elif mounts:
            mounts[0].unmount_with_operation(Gio.MountUnmountFlags.NONE, None, None, lambda m, r: done(m.unmount_with_operation_finish, r))

    def removed(self) -> bool:
        """Gone: a message that offers to open it would lead nowhere. The objects of a drive outlive it, so what is still there is asked for."""
        there = self.monitor.get_volumes()
        for entry in [e for e in self.notes if not any(v in there for v in e[1])]:
            self.notes.remove(entry)
            self.shell.notifications.close(entry[2], 3)
        return False
