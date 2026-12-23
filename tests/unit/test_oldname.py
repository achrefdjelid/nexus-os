"""Taking over what a version before 4.4 has stored, and handing it back when somebody returns to such a version."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ashref.core import backup, config, iconset, oldname, radios, shaders  # noqa: E402


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, name, text=""):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def read(self, name):
        return (self.dir / name).read_text()


class Words(unittest.TestCase):
    PAIRS = {"org.nexusos.Files.desktop": "org.ashrefos.Files.desktop", "/usr/share/nexus/wallpapers/a.jpg": "/usr/share/ashref/wallpapers/a.jpg",
             "/usr/lib/nexus/nexus-guard org.x.desktop": "/usr/lib/ashref/ashref-guard org.x.desktop", "/home/a/.local/share/nexus/icons/b.png": "/home/a/.local/share/ashref/icons/b.png",
             "nexus-app settings": "ashref-app settings", "nexus-spark-symbolic": "ashref-spark-symbolic", "X-Nexus-Guard=1": "X-Ashref-Guard=1"}

    def test_names_of_the_system_change_and_come_back(self):
        for old, new in self.PAIRS.items():
            self.assertEqual(oldname.reword(old), new)
            self.assertEqual(oldname.reword(new, "ashref", "nexus"), old)

    def test_the_persons_own_words_stay(self):
        for text in ("My nexus phone", "/home/a/Pictures/nexus/x.jpg", "Nexus", "/home/a/nexus-photos/1.jpg", "https://nexus.example/nexus-app-store?", "/usr/share/nexus-other/x"):
            self.assertEqual(oldname.reword(text), text)


class Home(Temp):
    def setUp(self):
        super().setUp()
        self.settings = {"panel.pinned": ["org.nexusos.Files.desktop", "firefox.desktop"], "workspaces.count": 6, "plugins.enabled": ["org.nexusos.focus-timer"], "appearance.template": "denim"}
        self.write(".config/nexus/settings.json", json.dumps(self.settings))
        self.write(".config/nexus/wayfire-extra.ini", "[command]\ncommand_x = nexus-app notes\n")
        self.write(".local/share/nexus/notes.db", "I like nexus-app and org.nexusos.Files")
        self.write(".local/share/nexus/models/small.gguf", "model")
        self.write(".local/share/nexus/plugins/mine/plugin.py", "from nexus.core.ui import box\nimport nexus\nx = 'nexus'\n")
        self.write(".local/state/nexus/web-defaults-2.0")
        self.write(".config/mimeapps.list", "text/plain=org.nexusos.Editor.desktop\n")
        self.write(".config/autostart/org.nexusos.Notes.desktop", "Exec=nexus-app notes\n")
        self.write(".local/share/systemd/timers/stamp-nexus-backup.timer")
        wants = self.dir / ".config/systemd/user/timers.target.wants"
        wants.mkdir(parents=True)
        (wants / "nexus-backup.timer").symlink_to("/usr/lib/systemd/user/nexus-backup.timer")

    def test_there(self):
        self.assertTrue(oldname.home(self.dir))
        s = config.Settings(self.dir / ".config/ashref/settings.json")
        self.assertEqual((s.get("panel.pinned"), s.get("workspaces.count"), s.get("appearance.template")), (["org.ashrefos.Files.desktop", "firefox.desktop"], 6, "denim"))
        self.assertEqual(self.read(".local/share/ashref/notes.db"), "I like nexus-app and org.nexusos.Files")        # what somebody wrote is theirs
        self.assertEqual(self.read(".local/share/ashref/models/small.gguf"), "model")
        self.assertEqual(self.read(".local/share/ashref/plugins/mine/plugin.py"), "from ashref.core.ui import box\nimport ashref\nx = 'nexus'\n")
        self.assertIn("ashref-app notes", self.read(".config/ashref/wayfire-extra.ini"))
        self.assertIn("org.ashrefos.Editor", self.read(".config/mimeapps.list"))
        self.assertIn("ashref-app", self.read(".config/autostart/org.ashrefos.Notes.desktop"))
        self.assertEqual(os.readlink(self.dir / ".config/systemd/user/timers.target.wants/ashref-backup.timer"), "/usr/lib/systemd/user/ashref-backup.timer")
        self.assertEqual([p for p in self.dir.rglob("*nexus*")], [])
        self.assertFalse(oldname.home(self.dir))                 # once is enough

    def test_and_back(self):
        oldname.home(self.dir)
        self.assertTrue(oldname.home(self.dir, back=True))
        self.assertEqual(json.loads(self.read(".config/nexus/settings.json")), self.settings)
        self.assertEqual([p for p in self.dir.rglob("*ashref*")], [])

    def test_what_was_used_last_counts(self):
        self.write(".config/ashref/settings.json", "{}")
        self.write(".config/ashref/other.json", "{}")
        oldname.home(self.dir)
        self.assertIn("denim", self.read(".config/ashref/settings.json"))
        self.assertTrue((self.dir / ".config/ashref/other.json").exists())
        self.assertFalse((self.dir / ".config/nexus").exists())


class System(Temp):
    def test_state_and_settings_move(self):
        for name, text in {"var/lib/nexus/login-look.json": "{}", "var/lib/nexus-snapshots/20261223-100000/info.json": "{}", "var/log/nexus/audit.log": "x", "etc/nexus/bootloader.conf": "# read by /usr/lib/nexus/refresh-bootloader.\nMODE=efi",
                           "etc/hostname": "nexus\n", "etc/hosts": "127.0.1.1\tnexus\n10.0.0.1 nexus.example\n", "etc/skel/.config/mimeapps.list": "a=org.nexusos.Reader.desktop\n",
                           "etc/apt/apt.conf.d/53nexus-automatic": 'x { "origin=NEXUS OS,label=NEXUS OS"; };\n', "etc/polkit-1/rules.d/39-nexus-ask.rules": 'action.id == "org.nexusos.system.users"',
                           "var/lib/ashref/other": "new"}.items():
            self.write(name, text)
        self.assertTrue(oldname.system(self.dir))
        self.assertEqual(self.read("etc/ashref/bootloader.conf"), "# read by /usr/lib/ashref/refresh-bootloader.\nMODE=efi")
        self.assertTrue((self.dir / "var/lib/ashref/login-look.json").exists() and (self.dir / "var/lib/ashref/other").exists())
        self.assertIn("origin=Ashref OS,label=Ashref OS", self.read("etc/apt/apt.conf.d/53ashref-automatic"))
        self.assertIn("org.ashrefos.system.users", self.read("etc/polkit-1/rules.d/39-ashref-ask.rules"))
        self.assertEqual(self.read("etc/hostname"), "ashref\n")
        self.assertEqual(self.read("etc/hosts"), "127.0.1.1\tashref\n10.0.0.1 nexus.example\n")
        self.assertEqual([p for p in self.dir.rglob("*nexus*")], [])
        self.assertTrue(oldname.system(self.dir, back=True))
        self.assertTrue((self.dir / "var/lib/nexus-snapshots/20261223-100000/info.json").exists())
        self.assertIn("/usr/lib/nexus/refresh-bootloader", self.read("etc/nexus/bootloader.conf"))

    def test_a_chosen_computer_name_stays(self):
        self.write("etc/hostname", "salon\n")
        self.assertFalse(oldname.system(self.dir))
        self.assertEqual(self.read("etc/hostname"), "salon\n")


@unittest.skipUnless(shutil.which("rsync"), "needs rsync")
class Backups(Temp):
    def test_earlier_backups_can_be_restored(self):
        home, drive = self.dir / "home/me", self.dir / "drive"
        self.write("home/me/a.txt", "one")
        old = drive / "NexusBackups" / f"{os.uname().nodename}-me" / "2026-12-20_101010"
        old.mkdir(parents=True)
        (old / "a.txt").write_text("before")
        (old / ".nexus-snapshot.json").write_text(json.dumps({"created": 1.0, "files": 1, "bytes": 6}))
        b = backup.Backup(drive, home) if hasattr(backup, "Backup") else backup.Backups(drive, home)
        self.assertEqual(len(b.snapshots()), 1)
        b.create()
        self.assertEqual(len(b.snapshots()), 2)
        self.assertFalse((drive / "NexusBackups").exists())
        to = b.restore(b.snapshots()[0])
        self.assertEqual(((to / "a.txt").read_text(), (to / ".nexus-snapshot.json").exists()), ("before", False))


class New(Temp):
    def test_minimising_was_a_switch(self):
        for before, now in ((True, "icon"), (False, "none"), ("place", "place")):
            self.write("settings.json", json.dumps({"motion.minimize": before}))
            self.assertEqual(config.Settings(self.dir / "settings.json").get("motion.minimize"), now)

    def test_a_switch_answers_at_once_and_gives_up_later(self):
        w = radios.Wish()
        self.assertEqual(w.now(False), (False, False))
        w.ask(True)
        self.assertEqual(w.now(False), (True, True))
        self.assertEqual(w.now(True), (True, False))
        w.ask(False)
        w.until = time.monotonic() - 1
        self.assertEqual(w.now(True), (True, False))

    def test_bluetooth_that_left_the_bus(self):
        self.assertFalse(radios.has_bluetooth(self.dir))
        self.write("rfkill/rfkill0/type", "wlan\n")
        self.assertFalse(radios.has_bluetooth(self.dir))
        self.write("rfkill/rfkill1/type", "bluetooth\n")
        self.assertTrue(radios.has_bluetooth(self.dir))

    def test_an_unknown_shader_is_left_alone(self):
        self.assertIsNone(shaders.mend("void main() {}"))

    def test_no_logo_among_the_application_icons(self):
        names = [p.stem for p in (Path(__file__).resolve().parents[2] / "data/icons/Ashref-apps/scalable/apps").glob("*.svg")]
        self.assertGreaterEqual(len(names), 22)
        self.assertFalse([n for n in names if "logo" in n or "Launcher" in n])
        self.assertTrue(hasattr(iconset, "name"))


if __name__ == "__main__":
    unittest.main()
