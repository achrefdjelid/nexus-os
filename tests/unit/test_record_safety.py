"""Recordings and memos that go wrong are told and leave nothing behind; the glass leaves out what must be seen through."""
import configparser
import fcntl
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

from ashref.core import config, memos, recording, wfconfig

ROOT = Path(__file__).resolve().parents[2]
try:
    from ashref.shell import glass
    from ashref.shell import recorder as sign
    WHY = ""
except (ImportError, ValueError, OSError, RuntimeError) as e:
    WHY = str(e) or "no GTK"


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for name, value in (("NOTE", self.dir / "note.json"), ("LAST", self.dir / "last.json"), ("SPARE", 0), ("PATIENCE", 0.5), ("chip", lambda: "")):
            p = mock.patch.object(recording, name, value)
            p.start()
            self.addCleanup(p.stop)


class Caretaker(Temp):
    def setUp(self):
        super().setUp()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))

    def program(self, name: str, text: str):
        (self.dir / "bin").mkdir(exist_ok=True)
        p = self.dir / "bin" / name
        p.write_text("#!/bin/sh\n" + text)
        p.chmod(0o755)

    def run_it(self, sound: str = "none", stop: float = 0):
        with mock.patch.dict(os.environ, {"PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}"}):
            if stop:
                t = threading.Timer(stop, os.kill, (os.getpid(), signal.SIGINT))
                t.start()
                self.addCleanup(t.cancel)
            code = recording.main({"folder": str(self.dir / "films"), "sound": sound})
        return code, json.loads(recording.LAST.read_text())

    def test_a_graphics_chip_that_cannot_do_it_is_not_the_end(self):
        self.program("wf-recorder", "case \"$*\" in *vaapi*) echo no such encoder >&2; exit 1;; esac\ntrap 'exit 0' INT\nhead -c 5000 /dev/zero > \"$2\"\nsleep 20 & wait\n")
        with mock.patch.object(recording, "chip", lambda: "/dev/dri/renderD128"):
            code, last = self.run_it(stop=1.2)
        self.assertEqual((code, last["problem"], last["whole"]), (0, "", True))

    def test_a_film_that_had_to_be_cut_is_not_called_good(self):
        self.program("wf-recorder", "trap '' INT\nhead -c 5000 /dev/zero > \"$2\"\nexec sleep 20\n")
        code, last = self.run_it(stop=0.6)
        self.assertEqual((code, last["whole"], bool(last["file"])), (1, False, True))
        self.assertIn("may not play", last["problem"])
        self.assertFalse(recording.NOTE.exists())

    def test_a_recorder_that_crashed_is_not_called_good(self):
        self.program("wf-recorder", "head -c 5000 /dev/zero > \"$2\"\nkill -KILL $$\n")
        code, last = self.run_it()
        self.assertEqual((code, last["whole"], bool(last["file"])), (1, False, True))
        self.assertIn("may not play", last["problem"])

    def test_a_film_that_ends_well(self):
        self.program("wf-recorder", "trap 'exit 0' INT\nhead -c 5000 /dev/zero > \"$2\"\nwhile :; do sleep 0.1; done\n")
        code, last = self.run_it(stop=0.6)
        self.assertEqual((code, last["whole"], last["problem"]), (0, True, ""))

    def test_no_sound_service(self):
        self.program("pactl", "exit 1\n")
        code, last = self.run_it("computer")
        self.assertEqual((code, last["file"]), (1, ""))
        self.assertIn("sound service", last["problem"])

    def test_only_one_at_a_time(self):
        recording.LAST.write_text("mine")
        with open(self.dir / "ashref-recording.lock", "w") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX)
            self.assertEqual(recording.main({"folder": str(self.dir / "films")}), 1)
        self.assertEqual((recording.LAST.read_text(), recording.NOTE.exists(), (self.dir / "films").exists()), ("mine", False, False))


@unittest.skipIf(WHY, WHY)
class Sign(Temp):
    def look(self, last: dict | None, times: int = 1) -> list[str]:
        if last is not None:
            recording.LAST.write_text(json.dumps(last))
        told = []
        me = types.SimpleNamespace(now=None, timer=0, emit=lambda *_: None, keep_awake=lambda: None,
                                   shell=types.SimpleNamespace(spawn=None, notifications=types.SimpleNamespace(post=lambda title, *_a, **_k: told.append(title))))
        me.over = lambda: sign.Recorder.over(me)
        for _ in range(times):
            sign.Recorder.look(me)
        return told

    def test_a_failure_nobody_saw_is_told_once(self):
        self.assertEqual(self.look({"file": "", "problem": "no", "whole": True}, 3), ["The screen wasn't recorded"])
        self.assertEqual(self.look(None), [])

    def test_a_cut_film(self):
        self.assertEqual(self.look({"file": "/x/a.mp4", "problem": "", "whole": False}), ["The recording may be damaged"])
        self.assertEqual(self.look({"file": "/x/a.mp4", "problem": ""}), ["The recording is saved"])

    def test_the_tilt_comes_to_rest_under_a_still_pointer(self):
        drawn, now = [], [0]
        me = types.SimpleNamespace(lean=[0.0, 0.0], goal=[0.5, -1.0], glow=0.0, inside=True, tick=7, last=0.0, queue_draw=lambda: drawn.append(1))
        clock = types.SimpleNamespace(get_frame_time=lambda: now[0])
        for _ in range(600):
            now[0] += 16667
            if not glass.Tilt.step(me, None, clock):
                break
        self.assertLess(len(drawn), 200)
        self.assertEqual((me.lean, me.glow, me.tick), ([0.5, -1.0], 1.0, 0))


class Rest(Temp):
    def test_a_rename_that_fails_leaves_no_empty_memo(self):
        m = memos.Memos(self.dir / "Voice Memos", self.dir / "shapes.json")
        gone = m.fresh()
        gone.unlink()
        with self.assertRaises(OSError):
            m.rename(gone, "Idea")
        self.assertEqual(m.list(), [])

    def test_the_glass_leaves_out_the_dimmer_and_the_selection(self):
        s = config.Settings(self.dir / "settings.json")
        for bent, section, key in ((True, "ashref-glass", "views"), (False, "blur", "blur_by_default")):
            c = configparser.ConfigParser(interpolation=None, strict=False)
            with mock.patch.object(wfconfig, "bends", return_value=bent):
                c.read_string(wfconfig.render(s))
            self.assertIn('type is "overlay" & !(app_id is "ashref-dimmer") & !(app_id is "selection")', c[section][key])

    def test_no_lock_and_no_sleep_during_a_recording(self):
        """The commands swayidle gets are run with a stand-in for python, which says whether the screen is recorded."""
        b = self.dir / "bin"
        b.mkdir()
        for name, text in (("swayidle", 'for a in "$@"; do echo "$a"; done'), ("python3", 'case "$*" in *recording*) exit "$NOT";; esac; echo "lock=5 sleep=9 wake=0"'), ("loginctl", "echo locked"), ("systemctl", "echo asleep")):
            (b / name).write_text(f"#!/bin/sh\n{text}\n")
            (b / name).chmod(0o755)
        env = os.environ | {"PATH": f"{b}:{os.environ['PATH']}"}
        lines = subprocess.run(["sh", str(ROOT / "packaging/desktop/bin/ashref-idle")], env=env, capture_output=True, text=True).stdout.splitlines()
        commands = [lines[i + 2] for i, a in enumerate(lines) if a == "timeout"]
        self.assertEqual(len(commands), 2)
        for free, said in (("0", ["", ""]), ("1", ["locked\n", "asleep\n"])):
            self.assertEqual([subprocess.run(["sh", "-c", c], env=env | {"NOT": free}, capture_output=True, text=True).stdout for c in commands], said)


if __name__ == "__main__":
    unittest.main()
