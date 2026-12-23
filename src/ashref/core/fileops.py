"""File operations with progress, cancellation and conflict handling. Used by Files and the desktop."""
from __future__ import annotations

import os
import shutil
import stat
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from .validate import filename

CHUNK = 1 << 20


class Cancelled(Exception):
    pass


@dataclass
class Job:
    """Tracks one copy or move. `progress` is called with (done_bytes, total_bytes, current_name)."""
    progress: Callable[[int, int, str], None] = lambda *_: None
    cancelled: threading.Event = field(default_factory=threading.Event)
    total: int = 0
    done: int = 0
    errors: list[str] = field(default_factory=list)

    def check(self):
        if self.cancelled.is_set():
            raise Cancelled()

    def advance(self, n: int, name: str):
        self.done += n
        self.progress(self.done, self.total, name)


def unique(target: Path) -> Path:
    """Return a free name: 'a.txt' becomes 'a (2).txt'; 'x.tar.gz' keeps its double suffix."""
    if not os.path.lexists(target):
        return target
    name = target.name
    suffix = "" if target.is_dir() else "".join(target.suffixes[-2:]) if ".tar." in name else target.suffix
    stem = name[:len(name) - len(suffix)] if suffix else name
    n = 2
    while os.path.lexists(candidate := target.with_name(f"{stem} ({n}){suffix}")):
        n += 1
    return candidate


def tree_size(path: Path) -> int:
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        return st.st_size
    total = 0
    for base, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    return total


def _copy_file(src: Path, dst: Path, job: Job) -> None:
    part = dst.with_name(f".{dst.name[:200]}.ashref-part")
    try:
        with open(src, "rb") as fi, open(part, "xb") as fo:
            while chunk := fi.read(CHUNK):
                job.check()
                fo.write(chunk)
                job.advance(len(chunk), src.name)
        shutil.copystat(src, part, follow_symlinks=False)
        os.replace(part, dst)
    except FileExistsError:
        part.unlink(missing_ok=True)
        return _copy_file(src, dst, job)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _copy_tree(src: Path, dst: Path, job: Job) -> None:
    job.check()
    st = os.lstat(src)
    if stat.S_ISLNK(st.st_mode):
        os.symlink(os.readlink(src), dst)
    elif stat.S_ISDIR(st.st_mode):
        dst.mkdir(exist_ok=True)
        for entry in sorted(os.scandir(src), key=lambda e: e.name):
            try:
                _copy_tree(Path(entry.path), dst / entry.name, job)
            except OSError as e:
                job.errors.append(f"{entry.path}: {e.strerror or e}")
        shutil.copystat(src, dst, follow_symlinks=False)
    elif stat.S_ISREG(st.st_mode):
        _copy_file(src, dst, job)
    else:
        job.errors.append(f"{src}: special files are not copied")


def _guard(src: Path, folder: Path) -> None:
    if not os.path.lexists(src):
        raise FileNotFoundError(f"“{src.name}” no longer exists.")
    real_src, real_folder = src.resolve(), folder.resolve()
    if src.is_dir() and not src.is_symlink() and (real_folder == real_src or real_src in real_folder.parents):
        raise ValueError(f"“{src.name}” can't be placed inside itself.")


def copy(sources: Iterable[Path], folder: Path, job: Job | None = None) -> list[Path]:
    job, folder, sources = job or Job(), Path(folder), [Path(s) for s in sources]
    for s in sources:
        _guard(s, folder)
    job.total += sum(tree_size(s) for s in sources)
    made = []
    for src in sources:
        dst = unique(folder / src.name)
        try:
            _copy_tree(src, dst, job)
        except BaseException:
            _discard(dst)
            raise
        made.append(dst)
    return made


def move(sources: Iterable[Path], folder: Path, job: Job | None = None) -> list[Path]:
    job, folder, sources = job or Job(), Path(folder), [Path(s) for s in sources]
    for s in sources:
        _guard(s, folder)
    made = []
    for src in sources:
        job.check()
        if src.parent.resolve() == folder.resolve():
            made.append(src)
            continue
        dst = unique(folder / src.name)
        try:
            os.rename(src, dst)
        except OSError as e:
            if e.errno != 18:  # EXDEV: another filesystem, so copy first and delete only after full success
                raise
            before = len(job.errors)
            job.total += tree_size(src)
            try:
                _copy_tree(src, dst, job)
            except BaseException:
                _discard(dst)
                raise
            if len(job.errors) > before:
                raise OSError(f"“{src.name}” was not fully copied, so the original was kept.")
            _discard(src)
        made.append(dst)
    return made


def _discard(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def rename(path: Path, name: str) -> Path:
    path, target = Path(path), Path(path).with_name(filename(name))
    if target == path:
        return path
    if os.path.lexists(target) and not (target.exists() and os.path.samefile(path, target)):
        raise FileExistsError(f"“{name}” already exists here.")
    os.rename(path, target)
    return target


def name_launcher(path: Path, name: str) -> None:
    """Change the name a .desktop file shows. The file keeps its own name, its owner and whether it may be started."""
    name = " ".join(name.split())
    if not name:
        raise ValueError("The name is empty.")
    out, inside, written = [], False, False
    for line in Path(path).read_text("utf-8").splitlines():
        if line.startswith("["):
            if inside and not written:
                out.append(f"Name={name}")
                written = True
            inside = line.strip() == "[Desktop Entry]"
        elif inside and line.split("=", 1)[0].split("[", 1)[0].strip() == "Name":
            if not written:
                out.append(f"Name={name}")
                written = True
            continue                                     # translations of the old name go
        out.append(line)
    if inside and not written:
        out.append(f"Name={name}")
        written = True
    if not written:
        raise ValueError("This is not a launcher.")
    Path(path).write_text("\n".join(out) + "\n", "utf-8")


def new_folder(parent: Path, name: str = "New folder") -> Path:
    target = unique(Path(parent) / filename(name))
    target.mkdir()
    return target


def new_file(parent: Path, name: str = "New file.txt") -> Path:
    target = unique(Path(parent) / filename(name))
    target.touch(exist_ok=False)
    return target


def delete_forever(paths: Iterable[Path]) -> None:
    for p in paths:
        _discard(Path(p))


def trash(paths: Iterable[Path]) -> None:
    from gi.repository import Gio
    for p in paths:
        Gio.File.new_for_path(os.fspath(p)).trash(None)


def human_size(n: float) -> str:
    if n < 1000:
        return f"{int(n)} B"
    for unit in ("kB", "MB", "GB", "TB"):
        n /= 1000
        if n < 999.5 or unit == "TB":
            return f"{n:.1f} {unit}" if n < 100 else f"{n:.0f} {unit}"


def trusted_launcher(path: Path) -> bool:
    """Whether a .desktop file may be started by opening it, instead of being shown as text.

    A launcher can run any command, so the file must be marked executable by its owner, and nobody else may be able to
    rewrite it. Files saved by the browser, unpacked from archives or copied from other drives are not executable."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    return (path.suffix == ".desktop" and stat.S_ISREG(st.st_mode) and st.st_uid in (os.getuid(), 0)
            and bool(st.st_mode & stat.S_IXUSR) and not st.st_mode & (stat.S_IWGRP | stat.S_IWOTH))
