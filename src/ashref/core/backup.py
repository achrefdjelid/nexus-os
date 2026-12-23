"""Backups: dated snapshots of the home folder made with rsync.

Unchanged files are hard-linked to the previous snapshot, so each snapshot is a complete, browsable folder that only
costs the space of what changed. A snapshot counts only after it is finished and renamed into place.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

FOLDER, META = "AshrefBackups", ".ashref-snapshot.json"
EARLIER, EARLIER_META = "NexusBackups", ".nexus-snapshot.json"        # as versions before 4.4 called them
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}_\d{6}")
EXCLUDES = ["/.cache/", "/.local/share/Trash/", "/.local/state/", "/snap/", "node_modules/", "__pycache__/", ".ashref-part"]


class BackupError(RuntimeError):
    pass


@dataclass(frozen=True)
class Snapshot:
    path: Path
    created: float
    files: int
    bytes: int

    @property
    def name(self) -> str:
        return self.path.name


class Backup:
    def __init__(self, target: Path, home: Path | None = None):
        self.target = Path(target)
        self.home = Path(home or os.environ["HOME"]).resolve()
        if (old := self.target / EARLIER).is_dir() and not (self.target / FOLDER).exists():
            try:
                old.rename(self.target / FOLDER)
            except OSError:
                pass                                                       # a drive that can only be read: see below
        base = self.target / (FOLDER if (self.target / FOLDER).exists() or not old.is_dir() else EARLIER)
        self.root = base / f"{os.uname().nodename}-{self.home.name}"
        if not self.root.exists() and os.uname().nodename == "ashref" and (was := base / f"nexus-{self.home.name}").is_dir():
            try:
                was.rename(self.root)                                      # the computer's name changed with the system's
            except OSError:
                self.root = was

    def check(self) -> None:
        if not self.target.is_dir():
            raise BackupError("The backup location isn't available. Is the drive connected?")
        if self.target.resolve() == self.home or self.home in self.target.resolve().parents:
            raise BackupError("Choose a location outside your home folder.")
        if not os.access(self.target, os.W_OK):
            raise BackupError("You don't have permission to write to this location.")

    def snapshots(self) -> list[Snapshot]:
        out = []
        for d in sorted(self.root.glob("*")) if self.root.is_dir() else []:
            if STAMP.fullmatch(d.name):
                try:
                    meta = json.loads(next(f for f in (d / META, d / EARLIER_META) if f.is_file()).read_text())
                    out.append(Snapshot(d, meta["created"], meta["files"], meta["bytes"]))
                except (OSError, ValueError, KeyError, StopIteration):
                    continue
        return out

    def create(self, keep: int = 10, cancelled=lambda: False) -> Snapshot:
        self.check()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        previous = self.snapshots()
        now = time.time()
        final = self.root / time.strftime("%Y-%m-%d_%H%M%S", time.localtime(now))
        part = self.root / "in-progress"
        if part.exists():
            shutil.rmtree(part)
        argv = ["rsync", "-aH", "--stats", "--no-specials", "--no-devices", *(f"--exclude={e}" for e in EXCLUDES)]
        if previous:
            argv.append(f"--link-dest={previous[-1].path}")
        p = subprocess.Popen([*argv, f"{self.home}/", f"{part}/"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, errors="replace", env={**os.environ, "LC_ALL": "C"})
        while True:
            try:
                out, err = p.communicate(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if cancelled():
                    p.terminate()
                    p.wait()
                    shutil.rmtree(part, ignore_errors=True)
                    raise BackupError("The backup was cancelled.")
        if p.returncode not in (0, 24):  # 24: files vanished while copying, which is normal on a live home folder
            shutil.rmtree(part, ignore_errors=True)
            raise BackupError(err.strip().splitlines()[0] if err.strip() else f"rsync failed ({p.returncode})")

        def stat(label):
            m = re.search(rf"{label}: ([\d,]+)", out)
            return int(m.group(1).replace(",", "")) if m else 0
        meta = {"created": now, "files": stat("Number of files"), "bytes": stat("Total file size")}
        (part / META).write_text(json.dumps(meta))
        os.rename(part, final)
        for old in self.snapshots()[:-max(1, keep)]:
            shutil.rmtree(old.path)
        return Snapshot(final, now, meta["files"], meta["bytes"])

    def restore(self, snapshot: Snapshot, relative: str = "", into: Path | None = None) -> Path:
        """Copy a snapshot, or one path inside it, back. Restores to a new folder unless `into` is given."""
        source = (snapshot.path / relative).resolve()
        if source != snapshot.path.resolve() and snapshot.path.resolve() not in source.parents:
            raise BackupError("That path is not inside the snapshot.")
        if not source.exists():
            raise BackupError("That item is not in this snapshot.")
        dest = Path(into) if into else self.home / f"Restored {snapshot.name}"
        dest.mkdir(parents=True, exist_ok=True)
        src = f"{source}/" if source.is_dir() else os.fspath(source)
        p = subprocess.run(["rsync", "-aH", "--backup", "--suffix=.before-restore", f"--exclude=/{META}", f"--exclude=/{EARLIER_META}",
                            src, f"{dest}/"], capture_output=True, text=True, errors="replace")
        if p.returncode:
            raise BackupError(p.stderr.strip().splitlines()[0] if p.stderr.strip() else "The restore failed.")
        return dest

    def delete(self, snapshot: Snapshot) -> None:
        if snapshot.path.parent.resolve() != self.root.resolve() or not STAMP.fullmatch(snapshot.name):
            raise BackupError("That is not a snapshot of this computer.")
        shutil.rmtree(snapshot.path)


def main() -> int:
    """Scheduled backup (ashref-backup.timer): back up to the configured location and tell the user how it went."""
    from .config import Settings
    s = Settings()
    target = s.get("backup.target")

    def tell(title: str, body: str, urgent=False):
        subprocess.run(["notify-send", "-a", "Backup", "-i", "org.ashrefos.Backup", *(["-u", "critical"] if urgent else []), title, body], check=False)
    if not target:
        print("no backup location is configured")
        return 0
    try:
        snap = Backup(Path(target)).create(keep=s.get("backup.keep"))
    except BackupError as e:
        tell("The automatic backup didn't run", str(e), urgent=True)
        print(e)
        return 1
    tell("Backup finished", f"{snap.files:,} files are safe in {target}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
