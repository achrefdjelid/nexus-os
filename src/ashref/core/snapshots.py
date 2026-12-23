"""Snapshots of the system: what an update or a changed setting can be undone with. Everything here runs as root.

A snapshot holds the programs (/usr, /opt), the settings of the system (/etc), the boot files (/boot) and the package database.
Personal files are not part of it and are never touched; for those there is Backup. The desktop settings of every account are
kept too and are put back only when that is asked for.

Programs are not copied: the snapshot holds a second name (hard link) of the same file, which costs no room. When a package is
replaced its files get a new content under the old name, and the snapshot still has the old one. Three kinds of files would
not survive that way and are really copied: files that no package owns, files with special rights (dpkg takes the rights away
from every name of such a file before it replaces it), and everything outside /usr and /opt.

Going back happens while the computer starts, before the desktop and the services, through systemd's own mechanism for that
(/system-update, see systemd.offline-updates(7)).
"""
from __future__ import annotations

import json
import logging
import os
import pwd
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import oldname

log = logging.getLogger("ashref.snapshots")
STORE = "var/lib/ashref-snapshots"
RESULT = "var/lib/ashref/restore-result.json"      # readable by everyone: the desktop tells how it went
LINK = "system-update"
KINDS = {"update": "Before an update", "settings": "Before a change of settings", "manual": "Made by you", "safety": "Before going back"}
KEEP, KEEP_SAFETY = 6, 2                          # automatic ones; those somebody made stay until they are deleted
APART = 3600                                      # seconds between two automatic ones
ROOM = 3 * 1024 ** 3                              # what has to stay free
LINKED = ("usr", "opt")
STATE = ("var/lib/dpkg", "var/lib/apt/extended_states", "var/lib/systemd/deb-systemd-helper-enabled", "var/lib/systemd/deb-systemd-helper-masked",
         "var/lib/systemd/deb-systemd-user-helper-enabled", "var/lib/systemd/deb-systemd-user-helper-masked", "var/lib/pam", "var/lib/ucf",
         "var/lib/initramfs-tools", "var/lib/dkms", "var/lib/xml-core", "var/lib/sgml-base", "var/cache/debconf")
# What stays as it is when going back: what belongs to this computer and its drives, saved networks, and who may sign in.
STAY = ("/fstab", "/crypttab", "/machine-id", "/adjtime", "/hostname", "/hosts", "/resolv.conf", "/mtab", "/ashref/bootloader.conf", "/nexus/bootloader.conf", "/NetworkManager/system-connections",
        "/ssh/ssh_host_*", "/passwd*", "/group*", "/shadow*", "/gshadow*", "/subuid*", "/subgid*", "/.pwd.lock")
# The part of GRUB on the drive and these modules belong together; only the menu goes back.
STAY_BOOT = ("/efi", "/grub/i386-pc", "/grub/x86_64-efi", "/grub/grubenv", "/lost+found")
NAME = re.compile(r"\d{8}-\d{6}(?:-\d+)?")


class Problem(Exception):
    """An expected problem whose text is safe to show."""


def _run(argv: list, ok=(0,), **more) -> str:
    p = subprocess.run([str(a) for a in argv], capture_output=True, text=True, errors="replace", env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}, **more)
    if p.returncode not in ok:
        err = (p.stderr or p.stdout).strip().splitlines()
        raise Problem(err[-1] if err else f"{argv[0]} failed ({p.returncode})")
    return p.stdout


def packages(status: Path) -> dict[str, str]:
    """Installed packages and their versions, from dpkg's status file."""
    out, name, there, version = {}, "", False, ""
    try:
        text = status.read_text("utf-8", "replace")
    except OSError:
        return out
    for line in [*text.splitlines(), ""]:
        if not line:
            if name and there:
                out[name] = version
            name, there, version = "", False, ""
        elif line.startswith("Package: "):
            name = line[9:]
        elif line.startswith("Status: "):
            there = line.endswith(" installed")
        elif line.startswith("Version: "):
            version = line[9:]
    return out


def merge(now: str, then: str) -> str:
    """An account file: everything that is there now, and the system accounts of then that are missing."""
    have = {line.split(":", 1)[0] for line in now.splitlines()}
    out = now if not now or now.endswith("\n") else now + "\n"
    for line in then.splitlines():
        name, _, rest = line.partition(":")
        if name and rest and name not in have:
            out += line + "\n"
    return out


class Snapshots:
    def __init__(self, root: Path = Path("/")):
        self.root = Path(root)
        self.store = self.root / STORE
        self.job = self.store / "restore.json"

    # -- what there is
    def folder(self, ident: str) -> Path:
        if not NAME.fullmatch(ident) or not (self.store / ident / "info.json").is_file():
            raise Problem("This snapshot no longer exists.")
        return self.store / ident

    def all(self) -> list[dict]:
        """The newest first."""
        out = []
        try:
            names = sorted((d.name for d in self.store.iterdir() if NAME.fullmatch(d.name)), reverse=True)
        except OSError:
            return out
        for name in names:
            try:
                info = json.loads((self.store / name / "info.json").read_text())
                out.append({"id": name, "kind": str(info["kind"]), "title": str(info["title"]), "time": float(info["time"]), "version": str(info.get("version", "")), "packages": int(info.get("packages", 0))})
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return out

    def planned(self) -> dict | None:
        """The way back that was asked for and has not been taken yet."""
        try:
            job = json.loads(self.job.read_text())
            return job if (self.root / LINK).is_symlink() else None
        except (OSError, ValueError):
            return None

    def size(self) -> int:
        """Bytes that only the snapshots still use."""
        seen: dict[int, list[int]] = {}
        for folder, _dirs, files in os.walk(self.store):
            for f in files:
                try:
                    st = os.lstat(os.path.join(folder, f))
                except OSError:
                    continue
                e = seen.setdefault(st.st_ino, [0, st.st_nlink, st.st_blocks * 512])
                e[0] += 1
        return sum(size for count, links, size in seen.values() if count >= links)

    # -- making one
    def recent(self, seconds: float = APART) -> bool:
        return any(0 <= time.time() - s["time"] < seconds for s in self.all() if s["kind"] in ("update", "settings"))

    def _owned(self) -> set[str]:
        out: set[str] = set()
        for f in (self.root / "var/lib/dpkg/info").glob("*.list"):
            try:
                out.update(f.read_text("utf-8", "surrogateescape").splitlines())
            except OSError:
                continue
        return out

    def _copy(self, source: Path, target: Path, before: Path | None, *more: str) -> None:
        """A real copy; what has not changed since the snapshot before is shared with it."""
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir() and not source.is_symlink():
            link = [f"--link-dest={before}"] if before and before.is_dir() else []
            _run(["rsync", "-aHAX", "--numeric-ids", "--modify-window=-1", *link, *more, f"{source}/", f"{target}/"], ok=(0, 24))        # 24: a file vanished meanwhile
        else:
            shutil.copy2(source, target, follow_symlinks=False)

    def _linked(self, top: str, target: Path, before: Path | None, owned: set[str]) -> None:
        source = self.root / top
        if os.stat(source).st_dev != os.stat(self.store).st_dev:
            raise Problem(f"/{top} is on another file system than /var, which snapshots don't support.")
        _run(["cp", "-al", source, target])
        # /usr/bin/x may be listed as /bin/x: before the folders were merged that was its place.
        for folder, _dirs, files in os.walk(target):
            inside = folder[len(str(target)):]
            for name in files:
                path = os.path.join(folder, name)
                st = os.lstat(path)
                if not os.path.isfile(path) or os.path.islink(path):
                    continue
                short = f"{inside}/{name}"
                mine = f"/{top}{short}" in owned or top == "usr" and short in owned
                if st.st_mode & 0o7000 == 0 and (mine or name.endswith(".pyc")):
                    continue
                old = f"{before}{short}" if before else ""
                try:
                    was = os.lstat(old) if old else None
                except OSError:
                    was = None
                os.unlink(path)
                if was and (was.st_size, was.st_mtime_ns, was.st_mode, was.st_uid, was.st_gid) == (st.st_size, st.st_mtime_ns, st.st_mode, st.st_uid, st.st_gid) and was.st_ino != st.st_ino:
                    os.link(old, path)
                else:
                    _own_copy(f"{source}{short}", path, st)

    def create(self, kind: str, title: str = "") -> str:
        if kind not in KINDS:
            raise Problem("There is no such kind of snapshot.")
        self.store.mkdir(parents=True, exist_ok=True)
        os.chmod(self.store, 0o700)
        for old in self.store.glob("*.partial"):                 # the power went while one was made
            shutil.rmtree(old, ignore_errors=True)
        self.prune(KEEP - 1 if kind in ("update", "settings") else KEEP)
        if shutil.disk_usage(self.store).free < ROOM:
            raise Problem("There is too little free space for a snapshot. 3 GB have to stay free.")
        there = self.all()
        before = self.store / there[0]["id"] if there else None
        ident = base = time.strftime("%Y%m%d-%H%M%S")
        n = 1
        while (self.store / ident).exists():
            n, ident = n + 1, f"{base}-{n}"
        new = self.store / f"{ident}.partial"
        new.mkdir(mode=0o700)
        try:
            def past(what):
                return before / what if before and (before / what).exists() else None
            owned = self._owned()
            for top in LINKED:
                if (self.root / top).is_dir():
                    self._linked(top, new / top, past(top), owned)
            self._copy(self.root / "etc", new / "etc", past("etc"))
            if (self.root / "boot").is_dir():
                self._copy(self.root / "boot", new / "boot", past("boot"), "--exclude=/efi", "--exclude=/lost+found")
            for what in STATE:
                if (self.root / what).exists():
                    self._copy(self.root / what, new / what, past(what), "--exclude=/lock", "--exclude=/lock-frontend", "--exclude=/triggers/Lock")
            self._desktops(new / "desktops")
            found = packages(new / "var/lib/dpkg/status")
            info = {"kind": kind, "title": " ".join(title.split())[:80] or KINDS[kind], "time": time.time(), "version": found.get("ashref-desktop") or found.get("nexus-desktop", ""), "packages": len(found)}
            (new / "info.json").write_text(json.dumps(info))
            new.rename(self.store / ident)
        except BaseException:
            shutil.rmtree(new, ignore_errors=True)
            raise
        os.sync()
        return ident

    def _accounts(self) -> list[pwd.struct_passwd]:
        return [p for p in pwd.getpwall() if 1000 <= p.pw_uid < 60000 and Path(p.pw_dir).is_dir()] if self.root == Path("/") else []

    def _desktops(self, target: Path) -> None:
        """The desktop settings of every account. They are read as that account: a link in there leads nowhere it may not go itself."""
        for p in self._accounts():
            target.mkdir(exist_ok=True, mode=0o700)
            try:
                with open(target / f"{p.pw_name}.tar", "wb") as f:
                    subprocess.run(["tar", "-C", p.pw_dir, "-c", ".config/ashref/settings.json"], stdout=f, stderr=subprocess.DEVNULL, user=p.pw_uid, group=p.pw_gid, extra_groups=[], timeout=20)
            except (OSError, subprocess.SubprocessError) as e:
                log.info("desktop settings of an account were not kept: %s", e)

    def prune(self, keep: int = KEEP) -> None:
        """Take the oldest automatic ones away: beyond the number, and as long as room is short."""
        def automatic():
            return [s for s in self.all() if s["kind"] in ("update", "settings")]
        safety = [s for s in self.all() if s["kind"] == "safety"][KEEP_SAFETY:]
        for s in [*automatic()[max(0, keep):], *safety]:
            self.delete(s["id"])
        while shutil.disk_usage(self.store).free < 2 * ROOM and (rest := automatic()):
            self.delete(rest[-1]["id"])

    def delete(self, ident: str) -> None:
        folder = self.folder(ident)
        if (job := self.planned()) and job.get("id") == ident:
            raise Problem("The computer is about to go back to this snapshot.")
        gone = self.store / f"{ident}.partial"
        folder.rename(gone)
        shutil.rmtree(gone)

    # -- what going back would change
    def changes(self, ident: str) -> dict:
        folder = self.folder(ident)
        then, now = packages(folder / "var/lib/dpkg/status"), packages(self.root / "var/lib/dpkg/status")
        settings = []
        for line in _run(["rsync", "-aHAXn", "--delete", "--no-times", "--checksum", "--out-format=%o %n", *(f"--exclude={s}" for s in STAY), f"{folder}/etc/", f"{self.root / 'etc'}/"], ok=(0, 23, 24)).splitlines():
            what, _, name = line.partition(" ")
            if name and not name.endswith("/") and " -> " not in name:
                settings.append(name if what != "del." else f"{name} (new since)")
        return {"changed": sorted([n, now[n], then[n]] for n in then if n in now and then[n] != now[n]), "gone": sorted(n for n in then if n not in now),
                "new": sorted(n for n in now if n not in then), "settings": sorted(settings)[:400]}

    # -- going back
    def plan(self, ident: str, desktops: bool) -> None:
        """Get everything ready; it happens at the next start."""
        self.folder(ident)
        self.create("safety")
        self.folder(ident)
        self.job.write_text(json.dumps({"id": ident, "desktops": bool(desktops), "tries": 0}))
        link = self.root / LINK
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to("/" + STORE)

    def cancel(self) -> None:
        link = self.root / LINK
        if link.is_symlink() and os.readlink(link) == "/" + STORE:
            link.unlink()
        self.job.unlink(missing_ok=True)

    def restore(self, ident: str, desktops: bool = False, say=lambda _text: None) -> None:
        """Put the system back. Only while nothing else runs: at the start of the computer or in the recovery system."""
        folder, root = self.folder(ident), self.root
        sync = ["rsync", "-aHAX", "--numeric-ids", "--delete", "--modify-window=-1"]        # -1: compare times to the nanosecond
        for n, top in enumerate(LINKED):
            if (folder / top).is_dir():
                say(f"Programs ({n + 1} of {len(LINKED)})")
                (root / top).mkdir(exist_ok=True)
                _run([*sync, f"--link-dest={folder / top}", f"{folder / top}/", f"{root / top}/"], ok=(0, 24))
                self._part(folder / top, root / top)
        say("Settings")
        kept = {n: (root / "etc" / n).read_text("utf-8", "surrogateescape") for n in ("passwd", "group", "shadow", "gshadow") if (root / "etc" / n).is_file()}
        _run([*sync, "--checksum", *(f"--exclude={s}" for s in STAY), f"{folder}/etc/", f"{root / 'etc'}/"], ok=(0, 24))
        for name, now in kept.items():
            old = folder / "etc" / name
            if old.is_file():
                new = merge(now, old.read_text("utf-8", "surrogateescape"))
                if new != now:
                    _rewrite(root / "etc" / name, new)
        for what in STATE:
            source = folder / what
            if source.is_dir():
                (root / what).mkdir(parents=True, exist_ok=True)
                _run([*sync, "--exclude=/lock", "--exclude=/lock-frontend", "--exclude=/triggers/Lock", f"{source}/", f"{root / what}/"], ok=(0, 24))
            elif source.exists():
                shutil.copy2(source, root / what)
        if (folder / "boot").is_dir():
            say("Boot files")
            _run([*sync, "--delete-before", *(f"--exclude={s}" for s in STAY_BOOT), f"{folder}/boot/", f"{root / 'boot'}/"], ok=(0, 24))
        if self.earlier(folder) and root == Path("/"):
            oldname.homes_back()
        if desktops:
            self._put_desktops(folder / "desktops")
        os.sync()

    @staticmethod
    def earlier(folder: Path) -> bool:
        """Whether a snapshot is of a version from before 4.4, whose parts have other names and places."""
        return (folder / "usr/lib/nexus").is_dir() and not (folder / "usr/lib/ashref").is_dir()

    @staticmethod
    def _part(snapshot: Path, live: Path) -> None:
        """Files that were real copies in the snapshot have to be that in the system too, or changing one would change both."""
        for folder, _dirs, files in os.walk(live):
            there = str(snapshot) + folder[len(str(live)):]
            for name in files:
                path = os.path.join(folder, name)
                st = os.lstat(path)
                if st.st_mode & 0o7000 and st.st_nlink > 1 and not os.path.islink(path):
                    try:
                        if os.lstat(os.path.join(there, name)).st_ino == st.st_ino:
                            _own_copy(path, path + ".ashref-new", st)
                            os.replace(path + ".ashref-new", path)
                    except FileNotFoundError:
                        continue

    def _put_desktops(self, source: Path) -> None:
        for p in self._accounts():
            tar = source / f"{p.pw_name}.tar"
            if tar.is_file() and tar.stat().st_size:
                with open(tar, "rb") as f:
                    subprocess.run(["tar", "-C", p.pw_dir, "-x"], stdin=f, stderr=subprocess.DEVNULL, user=p.pw_uid, group=p.pw_gid, extra_groups=[], timeout=20)

    def at_start(self, say=lambda _text: None) -> bool:
        """What ashref-restore.service does. The job ends whatever happens: a computer must not start into this again and again."""
        try:
            job = json.loads(self.job.read_text())
            ident, desktops, tries = str(job["id"]), bool(job["desktops"]), int(job["tries"]) + 1
        except (OSError, ValueError, KeyError, TypeError):
            self.cancel()
            return False
        if tries > 2:
            self.cancel()
            self._tell(ident, False, "It was interrupted twice.")
            return False
        self.job.write_text(json.dumps({"id": ident, "desktops": desktops, "tries": tries}))
        os.sync()
        try:
            self.restore(ident, desktops, say)
        except (Problem, OSError, subprocess.SubprocessError) as e:
            log.exception("going back failed")
            self.cancel()
            self._tell(ident, False, str(e))
            return False
        self.cancel()
        self._tell(ident, True, "")
        if self.earlier(self.store / ident):
            oldname.system(self.root, back=True)              # last of all: it moves the snapshots themselves
            os.sync()
        return True

    def _tell(self, ident: str, ok: bool, problem: str) -> None:
        title = next((s for s in self.all() if s["id"] == ident), {})
        path = self.root / RESULT
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"id": ident, "ok": ok, "problem": problem, "time": time.time(), "of": title.get("time", 0), "title": title.get("title", "")}))
        path.chmod(0o644)
        os.sync()


def _own_copy(source: str, target: str, st: os.stat_result) -> None:
    shutil.copy2(source, target, follow_symlinks=False)          # with its times and extended attributes
    try:
        os.chown(target, st.st_uid, st.st_gid)
    except PermissionError:
        pass                                                     # only in tests, which do not run as root
    os.chmod(target, st.st_mode & 0o7777)                        # after chown, which clears the special rights
    os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))


def _rewrite(path: Path, text: str) -> None:
    st = path.stat()
    new = path.with_name(path.name + ".ashref-new")
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(text)
    try:
        os.chown(new, st.st_uid, st.st_gid)
    except PermissionError:
        pass
    os.chmod(new, st.st_mode & 0o7777)
    new.rename(path)


def replaces(lines: list[str]) -> bool:
    """Whether what APT is about to do changes or removes something that is there. New packages alone need no snapshot.
    `lines`: what DPkg::Pre-Install-Pkgs gets in version 3: name old-version arch multi direction new-version arch multi file."""
    begun = False
    for line in lines:
        if not begun:
            begun = not line.strip()                 # the settings of APT end with an empty line
            continue
        parts = line.split(" ")
        if len(parts) >= 9 and parts[1] != "-" and parts[-1] != "**CONFIGURE**" and parts[1] != parts[5]:
            return True
    return False


def main(argv: list[str]) -> int:
    """ashref-snapshot [--root DIR]: list | create [title] | restore ID | delete ID | hook | before TITLE | at-start

    --root: the mounted drive of a system that is not running, for example from the installation medium."""
    from . import updates
    root = Path("/")
    if len(argv) > 1 and argv[0] == "--root":
        root, argv = Path(argv[1]), argv[2:]
    verb, rest = (argv or ["list"])[0], argv[1:]
    if os.geteuid() != 0:
        print("Run this as root: sudo ashref-snapshot", file=sys.stderr)
        return 1
    os.umask(0o022)
    store = Snapshots(root)
    try:
        if verb == "list":
            for s in store.all():
                print(f"{s['id']}  {time.strftime('%Y-%m-%d %H:%M', time.localtime(s['time']))}  {s['version']:8}  {s['title']}")
        elif verb in ("create", "before"):
            if updates.live():
                raise Problem("The live system keeps no snapshots.")
            print(store.create("manual" if verb == "create" else "update", " ".join(rest)))
        elif verb == "hook":                         # called by APT: whatever goes wrong here must not stop an update
            lines = sys.stdin.read().splitlines()
            if not updates.live() and replaces(lines) and not store.recent():
                print("Making a snapshot of the system…", flush=True)
                store.create("update", "Before software was changed")
        elif verb == "restore" and rest:
            store.restore(rest[0], say=lambda t: print(t, flush=True))
        elif verb == "delete" and rest:
            store.delete(rest[0])
        elif verb == "at-start":
            def say(text):
                print(text, flush=True)
                subprocess.run(["plymouth", "display-message", f"--text=Going back to the snapshot: {text}"], stderr=subprocess.DEVNULL, check=False)
            subprocess.run(["plymouth", "change-mode", "--updates"], stderr=subprocess.DEVNULL, check=False)
            return 0 if store.at_start(say) else 1
        else:
            print(main.__doc__, file=sys.stderr)
            return 2
    except (Problem, OSError, subprocess.SubprocessError) as e:
        print(f"ashref-snapshot: {e}", file=sys.stderr)
        return 0 if verb == "hook" else 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main(sys.argv[1:]))
