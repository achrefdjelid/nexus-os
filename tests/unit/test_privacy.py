"""Permissions of applications, the switches for camera and microphone, focus, and the Store's other sources."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from ashref.core import flathub, focus, guard, makers, sensors  # noqa: E402
from ashref.core.catalogue import Catalogue  # noqa: E402
from ashref.core.config import Settings  # noqa: E402

ENTRY = "[Desktop Entry]\nName=Cam\nExec=/usr/bin/cam --x %U\nDBusActivatable=true\nActions=new;\nType=Application\n\n[Desktop Action new]\nName=New\nExec=cam --new\n"


class Temp(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.settings = Settings(self.dir / "settings.json")


class Guard(Temp):
    def setUp(self):
        super().setUp()
        self.home, self.data = self.dir / "home", self.dir / "share"
        (self.data / "applications").mkdir(parents=True)
        (self.home / ".local/share").mkdir(parents=True)
        (self.data / "applications/cam.desktop").write_text(ENTRY)
        p = mock.patch.dict(os.environ, {"XDG_DATA_DIRS": str(self.data), "XDG_DATA_HOME": str(self.home / ".local/share")})
        p.start()
        self.addCleanup(p.stop)

    def test_entry_is_replaced_only_while_limited(self):
        copy = self.home / ".local/share/applications/cam.desktop"
        self.settings.set("privacy.apps", {"cam.desktop": {"camera": False}})
        guard.apply(self.settings, "cam.desktop")
        text = copy.read_text()
        self.assertEqual(text.count(f"Exec={guard.STARTER} cam.desktop -- "), 2)
        self.assertNotIn("DBusActivatable", text)
        self.assertEqual(guard.original("cam.desktop"), self.data / "applications/cam.desktop")
        self.settings.set("privacy.apps", {})
        guard.apply(self.settings, "cam.desktop")
        self.assertFalse(copy.exists())

    def test_somebodys_own_entry_is_left_alone(self):
        copy = self.home / ".local/share/applications/cam.desktop"
        copy.parent.mkdir()
        copy.write_text(ENTRY.replace("Name=Cam", "Name=Mine"))
        self.settings.set("privacy.apps", {"cam.desktop": {"camera": False}})
        with self.assertRaises(ValueError):
            guard.apply(self.settings, "cam.desktop")
        self.assertTrue(guard.is_users_own("cam.desktop"))
        self.assertIn("Name=Mine", copy.read_text())

    def test_rules_ignore_nonsense(self):
        self.settings.set("privacy.apps", {"a.desktop": {"camera": "no", "files": "some", "internet": False, "x": 1}, "b.desktop": 3})
        self.assertEqual(guard.rules_of(self.settings, "a.desktop"), {**guard.ALL, "internet": False})
        self.assertEqual(guard.rules_of(self.settings, "b.desktop"), guard.ALL)
        with self.assertRaises(ValueError):
            guard.apply(self.settings, "../x.desktop")

    def args(self, **less):
        for d in ("Documents", "Downloads", ".ssh", ".config"):
            (self.home / d).mkdir(exist_ok=True)
        (self.home / "secret.txt").write_text("x")
        root = self.dir / "root"
        for f in ("dev/video0", "dev/snd/pcmC0D0c", "dev/snd/pcmC0D0p", "dev/snd/controlC0", "dev/dri/card0"):
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            (root / f).touch()
        run = self.dir / "run"
        for f in ("pulse/native", f"pulse/{guard.PLAY_ONLY}", "pipewire-0", "wayland-1"):
            (run / f).parent.mkdir(parents=True, exist_ok=True)
            (run / f).touch()
        self.run_ = run
        return guard.container("cam.desktop", {**guard.ALL, **less}, [], {"WAYLAND_DISPLAY": "wayland-1"}, self.home, run, run / "bus-1", self.dir, root)

    def test_camera_off(self):
        a = self.args(camera=False)
        self.assertNotIn("/dev/video0", a)
        self.assertIn("/dev/snd/pcmC0D0c", a)
        self.assertNotIn(str(self.run_ / "pipewire-0"), a)
        self.assertNotIn("--unshare-net", a)

    def test_microphone_off(self):
        a = self.args(microphone=False)
        self.assertIn("/dev/video0", a)
        self.assertNotIn("/dev/snd/pcmC0D0c", a)
        self.assertIn("/dev/snd/pcmC0D0p", a)
        self.assertIn(str(self.run_ / "pulse" / guard.PLAY_ONLY), a)
        self.assertNotIn(str(self.run_ / "pipewire-0"), a)

    def test_files_and_internet_off(self):
        a = self.args(files="none", internet=False)
        self.assertIn("--unshare-net", a)
        hidden = {a[i + 1] for i, x in enumerate(a) if x == "--tmpfs"}
        self.assertLessEqual({str(self.home / d) for d in ("Documents", "Downloads", ".ssh")}, hidden)
        self.assertNotIn(str(self.home / ".config"), hidden)
        b = self.args(files="downloads")
        self.assertNotIn(str(self.home / "Downloads"), {b[i + 1] for i, x in enumerate(b) if x == "--tmpfs"})
        self.assertIn(str(self.home / ".ssh"), {b[i + 1] for i, x in enumerate(b) if x == "--tmpfs"})

    def test_an_opened_file_is_there(self):
        f = self.home / "a b.txt"
        f.write_text("x")
        self.assertEqual(guard.opened([f.as_uri(), "/etc/passwd", "https://x.org", "--y"], self.home), [f])

    def test_flatpak(self):
        calls = guard.flatpak_calls("org.a.B", {**guard.ALL, "microphone": False, "internet": False})
        self.assertIn("--reset", calls[0])
        self.assertNotIn("--nosocket=pulseaudio", calls[1])          # it still plays
        self.assertIn("--unshare=network", calls[1])
        self.assertIn("--no-talk-name=org.freedesktop.Flatpak", calls[1])
        self.assertIn("--nosocket=pulseaudio", guard.flatpak_calls("org.a.B", {**guard.ALL, "microphone": False}, door=False)[1])
        self.assertEqual(guard.flatpak_calls("org.a.B", dict(guard.ALL))[1], ["permission-set", "devices", "camera", "org.a.B", "yes"])


class Silence(Temp):
    def test_the_list_the_sound_server_reads(self):
        for app, on in (("org.a.B", True), ("org.c.D", True), ("org.a.B", True), ("org.a.B", False)):
            guard.silence(app, on, self.dir)
        self.assertEqual((self.dir / "ashref-play-only").read_text(), "[ashref-play-only]\norg.c.D=true\n")


class Sensors(Temp):
    def test_switch(self):
        for name in sensors.NAMES:
            self.assertTrue(sensors.is_on(name, self.dir))
            sensors.switch(name, False, self.dir)
            self.assertFalse(sensors.is_on(name, self.dir))
            self.assertIn('MODE="0000"', sensors.rule_file(name, self.dir).read_text())
            sensors.switch(name, True, self.dir)
            self.assertTrue(sensors.is_on(name, self.dir))
        with self.assertRaises(ValueError):
            sensors.switch("../x", False, self.dir)

    def test_diary(self):
        d = sensors.Diary(self.dir / "d.json")
        self.assertTrue(d.update({"camera": {"cam": "Cam"}, "microphone": {}}, 1000))
        self.assertFalse(d.update({"camera": {"cam": "Cam"}, "microphone": {}}, 1010))
        self.assertTrue(d.update({"camera": {}, "microphone": {"cam": "Cam"}}, 1020))
        self.assertEqual([(e["what"], e["from"], e["to"]) for e in d.entries], [("camera", 1000, 1020), ("microphone", 1020, 1020)])
        d.save()
        self.assertEqual((self.dir / "d.json").stat().st_mode & 0o077, 0)
        self.assertEqual(len(sensors.Diary(self.dir / "d.json").entries), 2)
        d.update({"camera": {}, "microphone": {}}, 1030)
        d.update({"camera": {"x": "X"}, "microphone": {}}, 1000 + 20 * 86400)
        self.assertEqual([e["app"] for e in d.entries], ["x"])

    def test_watch_sees_a_camera_being_opened(self):
        (self.dir / "video0").touch()
        w = sensors.Watch(self.dir)
        self.addCleanup(os.close, w.fd)
        self.assertFalse(w.read())
        (self.dir / "video0").open().close()
        self.assertTrue(w.read())
        (self.dir / "other").touch()
        self.assertFalse(w.read())
        (self.dir / "video1").touch()
        self.assertTrue(w.read())


class Focus(Temp):
    def test_begin_and_end(self):
        s = self.settings
        focus.begin(s, "study", 25)
        self.assertTrue(s.get("notifications.dnd"))
        self.assertGreater(s.get("focus.until"), time.time() + 24 * 60)
        self.assertEqual(focus.verdict(s, "chat", 1, False, False), "quiet")
        self.assertEqual(focus.verdict(s, "chat", 2, False, False), "show")
        focus.end(s)
        self.assertEqual(focus.verdict(s, "chat", 1, False, False), "show")

    def test_rules(self):
        s = self.settings
        focus.set_rule(s, "chat", "off")
        self.assertEqual(focus.verdict(s, "chat", 1, False, False), "drop")
        focus.set_rule(s, "chat", "quiet")
        self.assertEqual(focus.verdict(s, "chat", 1, False, False), "quiet")


class Makers(Temp):
    def test_archive_comes_and_goes(self):
        for name, (_pkg, _maker, address, file, key) in makers.MAKERS.items():
            (self.dir / "usr/share/ashref/keys").mkdir(parents=True, exist_ok=True)
            (self.dir / "usr/share/ashref/keys" / key).write_bytes((ROOT / "packaging/desktop/keys" / key).read_bytes())
            makers.switch(name, True, self.dir, refresh=False)
            text = (self.dir / "etc/apt/sources.list.d" / file).read_text()
            self.assertIn(address, text)
            self.assertTrue((self.dir / "usr/share/keyrings" / key).stat().st_size > 500)
            makers.switch(name, False, self.dir)
            self.assertFalse((self.dir / "etc/apt/sources.list.d" / file).exists())
        with self.assertRaises(ValueError):
            makers.switch("x", True, self.dir)

    def test_catalogue(self):
        c = Catalogue(ROOT / "data/store")
        self.assertEqual(c.search("vs code")[0]["pkg"], "code")
        self.assertEqual(c.by_pkg["code"]["part"], "vscode")
        for a in c.apps:
            if a["part"] == "flathub":
                self.assertRegex(a["pkg"], r"^[\w-]+(\.[\w-]+){2,}$")
                self.assertTrue(c.icon(a), a["pkg"])
        from ashref.core.catalogue import GROUPS
        self.assertLessEqual({a["group"] for a in c.apps}, {g for g, _t, _i in GROUPS})

    def test_store_page_names_exist(self):
        c = Catalogue(ROOT / "data/store")
        import ast
        tree = ast.parse((ROOT / "src/ashref/apps/store.py").read_text())
        values = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("HERO", "SHELVES")}
        names = [p for p, _l in values["HERO"]] + [p for _t, _s, pkgs, _g in values["SHELVES"] for p in pkgs]
        self.assertEqual([n for n in names if n not in c.by_pkg], [])

    def test_nothing_from_flathub_yet(self):
        with mock.patch.object(Path, "home", return_value=self.dir):
            self.assertEqual(flathub.installed(), {})
            self.assertEqual(flathub.pending(), [])


class Listening(unittest.TestCase):
    def test_only_recordings_from_a_microphone_count(self):
        lists = {"sources": [{"index": 1, "name": "alsa_input.mic"}, {"index": 2, "name": "alsa_output.x.monitor"}],
                 "source-outputs": [{"source": 1, "properties": {"application.name": "Call", "application.process.id": "42"}}, {"source": 2, "properties": {"application.name": "Screen"}},
                                    {"source": 1, "corked": True, "properties": {"application.name": "Waiting"}}]}
        with mock.patch.object(sensors, "_json", lambda _verb, what: lists[what]):
            self.assertEqual(sensors.listening(), [{"name": "Call", "binary": "", "pid": 42}])


class Door(unittest.TestCase):
    def test_a_door_that_shows_a_microphone_is_not_used(self):
        def seen(*names):
            return mock.patch.object(guard.subprocess, "run", lambda *a, **k: mock.Mock(stdout=json.dumps([{"name": n} for n in names])))
        for names, shut in (((), True), (("alsa_output.a.monitor",), True), (("alsa_output.a.monitor", "alsa_input.mic"), False)):
            with self.subTest(names=names), seen(*names):
                self.assertEqual(guard.door_is_shut(Path("/run/user/1")), shut)
        with mock.patch.object(guard.subprocess, "run", side_effect=OSError):
            self.assertFalse(guard.door_is_shut(Path("/run/user/1")))


if __name__ == "__main__":
    unittest.main()
