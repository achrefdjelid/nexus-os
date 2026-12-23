"""Archive support on top of libarchive (bsdtar) and 7-Zip.

Extraction always goes to a new private folder first and the result is checked before it is moved into place, so a
hostile archive cannot write outside the chosen destination.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .fileops import unique

FORMATS = {".zip": "ZIP", ".tar.gz": "Tar, gzip", ".tar.xz": "Tar, xz", ".tar.zst": "Tar, Zstandard", ".7z": "7-Zip"}
READABLE = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.zst", ".tzst", ".tar.bz2", ".tbz2", ".7z",
            ".rar", ".iso", ".cpio", ".jar", ".deb", ".cab")


class ArchiveError(RuntimeError):
    pass


@dataclass(frozen=True)
class Entry:
    name: str
    size: int
    is_dir: bool
    modified: str


def is_archive(path) -> bool:
    return str(path).lower().endswith(READABLE)


def strip_suffix(name: str) -> str:
    for s in sorted(READABLE, key=len, reverse=True):
        if name.lower().endswith(s):
            return name[:-len(s)] or name
    return name


def _run(argv: list[str], cwd=None) -> str:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C.UTF-8", "HOME": os.environ.get("HOME", "/")}
    p = subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       errors="replace")
    if p.returncode:
        text = (p.stderr or p.stdout).strip()
        if "assphrase" in text or "assword" in text or "encrypted" in text:
            raise ArchiveError("This archive is encrypted. Encrypted archives aren't supported.")
        raise ArchiveError(text.splitlines()[-1] if text else "The archive could not be read.")
    return p.stdout


def listing(path: Path) -> list[Entry]:
    """List entries by parsing `bsdtar -tvf`, whose columns match `ls -l`."""
    out = []
    for line in _run(["bsdtar", "-tvf", os.fspath(path)]).splitlines():
        parts = line.split(None, 8)
        if len(parts) < 9:
            continue
        name = parts[8].split(" -> ")[0] if parts[0][0] == "l" else parts[8]
        size = int(parts[4]) if parts[4].isdigit() else 0
        out.append(Entry(name.removeprefix("./"), size, parts[0][0] == "d" or name.endswith("/"),
                         " ".join(parts[5:8])))
    return [e for e in out if e.name not in ("", ".")]


def _check_tree(root: Path) -> None:
    real = root.resolve()
    for base, dirs, files in os.walk(root):
        for n in dirs + files:
            p = Path(base) / n
            if p.is_symlink():
                target = (p.parent / os.readlink(p)).resolve()
                if target != real and real not in target.parents:
                    p.unlink()  # a link that leaves the folder is dropped


def extract(path: Path, folder: Path, members: list[str] | None = None) -> Path:
    """Extract into `folder`. A single top-level item is placed directly; several go into a new named folder."""
    path, folder = Path(path).resolve(), Path(folder)
    staging = Path(tempfile.mkdtemp(prefix=".ashref-extract-", dir=folder))
    try:
        # Without -P bsdtar refuses absolute paths, '..' and writing through symlinks.
        _run(["bsdtar", "--no-same-owner", "--no-same-permissions", "-xf", os.fspath(path), "-C", os.fspath(staging),
              *(["--", *members] if members else [])])
        _check_tree(staging)
        items = list(staging.iterdir())
        if not items:
            raise ArchiveError("The archive is empty.")
        if len(items) == 1:
            target = unique(folder / items[0].name)
            os.rename(items[0], target)
        else:
            target = unique(folder / strip_suffix(path.name))
            os.rename(staging, target)
            target.chmod(0o755)
        return target
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def create(target: Path, sources: list[Path]) -> Path:
    target, sources = Path(target), [Path(s) for s in sources]
    suffix = next((s for s in FORMATS if target.name.endswith(s)), None)
    if not suffix:
        raise ArchiveError("Choose a ZIP, TAR or 7-Zip archive name.")
    if not sources:
        raise ArchiveError("Nothing was selected.")
    parent = sources[0].parent
    if any(s.parent != parent for s in sources):
        raise ArchiveError("Select items from one folder.")
    target = unique(target)
    part = target.with_name(f".{target.name}.part{suffix}")
    names = [f"./{s.name}" for s in sources]
    try:
        if suffix == ".7z":
            _run(["7z", "a", "-bd", "-y", os.fspath(part), "--", *names], cwd=parent)
        else:
            _run(["bsdtar", "-a", "-cf", os.fspath(part), "--", *names], cwd=parent)
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)
    return target
