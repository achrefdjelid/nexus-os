#!/usr/bin/env python3
"""Draws the icon themes in the usual sizes while the package is built. Opening an SVG with shadows takes some 25 ms each time, a finished
picture under 1 ms: a menu full of applications is there at once. Larger sizes still come from the SVG.

Usage: tools/icon_sizes.py FOLDER_WITH_THEMES"""
import hashlib
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ALL = (24, 32, 40, 48, 64, 96, 128)
FEW = (32, 48, 64, 96)              # the sets of the templates, which fewer people use
CONTEXTS = {"apps": "Applications", "places": "Places", "devices": "Devices", "mimetypes": "MimeTypes"}


def draw(job):
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    folder, source, size, target = job
    os.chdir(folder)
    GdkPixbuf.Pixbuf.new_from_file_at_scale(source, size, size, True).savev(target, "png", ["compression"], ["9"])


def index(theme: Path, kinds: list[str], sizes: tuple):
    """Every size serves what is asked for down to the next smaller one, the SVG everything above."""
    head = (theme / "index.theme").read_text().split("\n\n")[0].split("Directories=")[0]
    parts, below = [], 1
    for size in sizes:
        parts += [(f"{size}x{size}/{k}", k, size, below, size) for k in kinds]
        below = size + 1
    parts += [(f"scalable/{k}", k, 256, below, 1024) for k in kinds]
    (theme / "index.theme").write_text(head + "Directories=" + ",".join(p[0] for p in parts) + "\n" + "".join(
        f"\n[{d}]\nContext={CONTEXTS[k]}\nSize={size}\nType=Scalable\nMinSize={lo}\nMaxSize={hi}\n" for d, k, size, lo, hi in parts))


def main() -> int:
    root = Path(sys.argv[1])
    themes = sorted(p for p in root.glob("Ashref*") if (p / "index.theme").is_file())
    jobs, links = {}, []
    for theme in themes:
        kinds = [k for k in CONTEXTS if (theme / "scalable" / k).is_dir()]
        sizes = ALL if theme.name.startswith("Ashref-apps") or theme.name == "Ashref" else FEW
        if (theme / "scalable").is_symlink():
            other = os.readlink(theme / "scalable").removesuffix("/scalable")
            for size in sizes:
                (theme / f"{size}x{size}").unlink(missing_ok=True)
                (theme / f"{size}x{size}").symlink_to(f"{other}/{size}x{size}")
        else:
            for k in kinds:
                for svg in sorted((theme / "scalable" / k).glob("*.svg")):
                    same = hashlib.sha256(svg.read_bytes()).hexdigest()
                    for size in sizes:
                        to = theme / f"{size}x{size}" / k / f"{svg.stem}.png"
                        to.parent.mkdir(parents=True, exist_ok=True)
                        if (theme, same, size) in jobs:                  # the same picture under another name
                            links.append((to, theme / jobs[theme, same, size][3]))
                        else:
                            jobs[theme, same, size] = (str(theme), str(svg.relative_to(theme)), size, str(to.relative_to(theme)))
        index(theme, kinds, sizes)
    with ProcessPoolExecutor() as pool:
        list(pool.map(draw, jobs.values(), chunksize=16))
    for to, source in links:
        to.unlink(missing_ok=True)
        to.symlink_to(os.path.relpath(source, to.parent))
    print(f"icons: {len(jobs)} pictures for {len(themes)} themes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
