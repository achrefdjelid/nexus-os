"""Snapshots of the system, on a small made-up system in a temporary folder."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ashref.core import snapshots  # noqa: E402

STATUS = "Package: ashref-desktop\nStatus: install ok installed\nVersion: 4.2.1\n\nPackage: tool\nStatus: install ok installed\nVersion: 1\n\nPackage: old\nStatus: deinstall ok config-files\nVersion: 3\n"


@unittest.skipUnless(shutil.which("rsync"), "needs rsync")
class Snapshots(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.room = snapshots.ROOM
        snapshots.ROOM = 0
        for name, text in {"usr/bin/tool": "one", "usr/bin/special": "setuid", "usr/lib/cache": "made here", "opt/app/run": "app", "etc/tool.conf": "a=1", "etc/fstab": "drive 1",
                           "etc/passwd": "root:x:0:0\n_daemon:x:101:1\n", "etc/machine-id": "me", "boot/vmlinuz-1": "kernel 1", "boot/grub/grub.cfg": "menu 1", "boot/grub/i386-pc/core.img": "grub 1",
                           "boot/efi/x": "esp", "var/lib/dpkg/status": STATUS, "var/lib/dpkg/info/tool.list": "/.\n/usr/bin/tool\n/usr/bin/special\n/opt/app/run\n", "home/me/letter": "mine"}.items():
            self.write(name, text)
        (self.dir / "usr/bin/special").chmod(0o4755)
        self.s = snapshots.Snapshots(self.dir)

    def tearDown(self):
        snapshots.ROOM = self.room
        shutil.rmtree(self.dir)

    def write(self, name, text):
        """The way dpkg does it: a new file takes the old one's name."""
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        new = p.with_name(p.name + ".dpkg-new")
        new.write_text(text)
        new.rename(p)

    def read(self, name):
        return (self.dir / name).read_text()

    def test_there_and_back(self):
        first = self.s.create("manual", "  my   own ")
        info = self.s.all()[0]
        self.assertEqual((info["id"], info["title"], info["version"], info["packages"]), (first, "my own", "4.2.1", 2))
        kept = self.dir / snapshots.STORE / first
        self.assertEqual(kept.stat().st_mode & 0o777, 0o700)
        self.assertEqual((kept.parent.stat().st_mode & 0o777), 0o700)
        ino = lambda p: p.stat().st_ino                                                    # noqa: E731
        self.assertEqual(ino(kept / "usr/bin/tool"), ino(self.dir / "usr/bin/tool"))       # shared, no room needed
        self.assertNotEqual(ino(kept / "usr/bin/special"), ino(self.dir / "usr/bin/special"))
        self.assertEqual((kept / "usr/bin/special").stat().st_mode & 0o7777, 0o4755)
        self.assertNotEqual(ino(kept / "usr/lib/cache"), ino(self.dir / "usr/lib/cache"))
        self.assertFalse((kept / "boot/efi").exists())
        self.assertFalse((kept / "home").exists())
        # An update: replaced, new and removed files, changed settings, a new account, another drive table.
        (self.dir / "usr/bin/special").chmod(0o600)                                        # as dpkg does before it replaces one
        for name, text in {"usr/bin/tool": "two", "usr/bin/new": "x", "usr/bin/special": "newer", "etc/tool.conf": "a=2", "etc/added.conf": "b", "etc/fstab": "drive 2", "boot/vmlinuz-2": "kernel 2",
                           "boot/grub/grub.cfg": "menu 2", "boot/grub/i386-pc/core.img": "grub 2", "etc/passwd": "root:x:0:0\nguest:x:1001:1001\n",
                           "var/lib/dpkg/status": STATUS.replace("Version: 1\n", "Version: 2\n") + "\nPackage: more\nStatus: install ok installed\nVersion: 5\n", "home/me/letter": "mine, longer"}.items():
            self.write(name, text)
        (self.dir / "usr/lib/cache").write_text("changed in place")
        (self.dir / "opt/app/run").unlink()
        c = self.s.changes(first)
        self.assertEqual((c["changed"], c["new"], c["gone"]), ([["tool", "2", "1"]], ["more"], []))
        self.assertIn("tool.conf", c["settings"])
        self.assertIn("added.conf (new since)", c["settings"])
        self.assertNotIn("fstab", c["settings"])
        said = []
        self.s.restore(first, say=said.append)
        self.assertTrue(said)
        for name, text in {"usr/bin/tool": "one", "usr/bin/special": "setuid", "usr/lib/cache": "made here", "opt/app/run": "app", "etc/tool.conf": "a=1", "etc/fstab": "drive 2", "boot/vmlinuz-1": "kernel 1",
                           "boot/grub/grub.cfg": "menu 1", "boot/grub/i386-pc/core.img": "grub 2", "boot/efi/x": "esp", "home/me/letter": "mine, longer", "var/lib/dpkg/status": STATUS}.items():
            self.assertEqual(self.read(name), text, name)
        for name in ("usr/bin/new", "etc/added.conf", "boot/vmlinuz-2"):
            self.assertFalse((self.dir / name).exists(), name)
        self.assertEqual(self.read("etc/passwd"), "root:x:0:0\nguest:x:1001:1001\n_daemon:x:101:1\n")
        live = self.dir / "usr/bin/special"
        self.assertEqual(live.stat().st_mode & 0o7777, 0o4755)
        self.assertNotEqual(ino(live), ino(kept / "usr/bin/special"))
        self.assertEqual(self.s.changes(first)["changed"], [])

    def test_at_start(self):
        ident = self.s.create("update", "Before 9.9")
        self.write("usr/bin/tool", "two")
        self.s.plan(ident, False)
        self.assertEqual(os.readlink(self.dir / "system-update"), "/" + snapshots.STORE)
        self.assertEqual(self.s.planned()["id"], ident)
        self.assertRaises(snapshots.Problem, self.s.delete, ident)
        self.assertEqual([s["kind"] for s in self.s.all()], ["safety", "update"])
        self.assertTrue(self.s.at_start())
        self.assertEqual(self.read("usr/bin/tool"), "one")
        self.assertFalse((self.dir / "system-update").is_symlink())
        told = json.loads((self.dir / snapshots.RESULT).read_text())
        self.assertEqual((told["ok"], told["title"]), (True, "Before 9.9"))
        self.assertFalse(self.s.at_start())                     # nothing left to do, and no loop
        # Interrupted again and again: the computer starts as usual after two attempts.
        self.s.plan(ident, False)
        self.s.job.write_text(json.dumps({"id": ident, "desktops": False, "tries": 2}))
        self.assertFalse(self.s.at_start())
        self.assertFalse((self.dir / "system-update").is_symlink())
        self.assertFalse(json.loads((self.dir / snapshots.RESULT).read_text())["ok"])

    def test_number_and_names(self):
        mine = self.s.create("manual", "keep me")
        for n in range(snapshots.KEEP + 3):
            self.s.create("update", str(n))
        kinds = [s["kind"] for s in self.s.all()]
        self.assertEqual((kinds.count("update"), kinds.count("manual")), (snapshots.KEEP, 1))
        self.assertTrue(self.s.recent())
        self.assertGreater(self.s.size(), 0)
        for bad in ("../../etc", "20260101-000000", ""):
            self.assertRaises(snapshots.Problem, self.s.delete, bad)
        self.s.delete(mine)
        self.assertNotIn(mine, [s["id"] for s in self.s.all()])
        snapshots.ROOM = 1 << 60
        self.assertRaises(snapshots.Problem, self.s.create, "manual")

    def test_what_apt_says(self):
        head = ["VERSION 3", "APT::Architecture=amd64", ""]
        new = "code - - none < 1.99 amd64 no /var/cache/apt/archives/code.deb"
        self.assertFalse(snapshots.replaces([*head, new]))
        self.assertFalse(snapshots.replaces([*head, "tool 1 amd64 no = 1 amd64 no **CONFIGURE**"]))
        self.assertTrue(snapshots.replaces([*head, new, "tool 1 amd64 no < 2 amd64 no /x.deb"]))
        self.assertTrue(snapshots.replaces([*head, "tool 1 amd64 no > - - none **REMOVE**"]))
        self.assertFalse(snapshots.replaces([]))


if __name__ == "__main__":
    unittest.main()
