#!/usr/bin/env python3
"""The way from versions before 4.4 to this one.

Until 4.3.1 the packages were called nexus-*, and an installed computer takes nothing else from its update channel. So the
channel at the old address offers one more package under the old name. It is version 4.3.1 as it was published, plus the new
packages and a job that puts them in its place (packaging/earlier). Until that has happened the desktop goes on working.

    bridge.py --from DIR [--packages DIR] --out DIR      DIR: the old packages; writes what the old address has to offer"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "packaging/earlier"


def field(deb: Path, name: str) -> str:
    return subprocess.run(["dpkg-deb", "-f", str(deb), name], check=True, capture_output=True, text=True).stdout.strip()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="old", type=Path, required=True)
    ap.add_argument("--packages", type=Path, default=ROOT / "out/packages")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    desktop = next(a.packages.glob("ashref-desktop_*.deb"))
    branding = next(a.packages.glob("ashref-branding_*.deb"))
    old = next(a.old.rglob("nexus-desktop_*.deb"))
    version = field(desktop, "Version")
    shutil.rmtree(a.out, ignore_errors=True)
    a.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as tmp:
        d = Path(tmp) / "d"
        subprocess.run(["dpkg-deb", "-R", str(old), str(d)], check=True)
        control = (d / "DEBIAN/control").read_text()
        control = re.sub(r"(?m)^Version: .*$", f"Version: {version}", control)
        control = re.sub(r"(?m)^Depends: .*$", f"Depends: {field(desktop, 'Depends')}", control)
        control = re.sub(r"(?m)^Nexus-News: .*(?:\n[ \t].*)*$", lambda _m: f"Nexus-News: {field(desktop, 'Ashref-News')}", control)
        control = re.sub(r"(?m)^Installed-Size: .*\n", "", control)
        (d / "DEBIAN/control").write_text(control)
        (d / "usr/share/nexus/VERSION").write_text(version + "\n")
        nxt = d / "usr/lib/nexus/next"
        nxt.mkdir()
        shutil.copyfile(desktop, nxt / "ashref-desktop.deb")
        shutil.copyfile(branding, nxt / "ashref-branding.deb")
        shutil.copyfile(HERE / "to-ashref", d / "usr/lib/nexus/to-ashref")
        (d / "usr/lib/nexus/to-ashref").chmod(0o755)
        shutil.copyfile(HERE / "nexus-to-ashref.service", d / "usr/lib/systemd/system/nexus-to-ashref.service")
        post = d / "DEBIAN/postinst"
        post.write_text(post.read_text() + "systemctl enable nexus-to-ashref.service >/dev/null 2>&1 || true\n"
                        "[ ! -d /run/systemd/system ] || systemctl start --no-block nexus-to-ashref.service || true\n")
        pre = d / "DEBIAN/prerm"
        text = pre.read_text()
        line = '[ "$1" != remove ] || rm -f /etc/apt/apt.conf.d/53nexus-automatic\n'      # a choice the person made: the new package takes it over
        assert line in text
        pre.write_text(text.replace(line, "").replace("nexus-extras.timer nexus-restore.service >", "nexus-extras.timer nexus-restore.service nexus-to-ashref.service >"))
        subprocess.run(["chmod", "-R", "u+rwX,go+rX,go-w", str(d)], check=True)
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "-z9", "--build", str(d), str(a.out / f"nexus-desktop_{version}.deb")], check=True, stdout=subprocess.DEVNULL)
    shutil.copy2(next(a.old.rglob("nexus-branding_*.deb")), a.out)
    print(*(f"{p.name}  {p.stat().st_size / 1e6:.0f} MB" for p in sorted(a.out.iterdir())), sep="\n")


if __name__ == "__main__":
    main()
