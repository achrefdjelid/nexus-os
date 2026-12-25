"""Unit tests for the optional parts (developer pack, NVIDIA driver, phone link, offline assistant), laptops and display rates."""
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, os.environ.get("ASHREF_CODE") or str(ROOT / "src"))
from ashref.core import ai, config, ollama, rates, sets, wfconfig  # noqa: E402

try:
    import gi
    gi.require_version("Gtk", "4.0")
    from ashref.core import system
except (ImportError, ValueError):
    system = None


def card(root: Path, device: str, vendor: str = "0x10de", kind: str = "0x030000", driver: str = "") -> Path:
    at = root / "bus/pci/devices/0000:01:00.0"
    at.mkdir(parents=True, exist_ok=True)
    for name, text in (("vendor", vendor), ("device", device), ("class", kind)):
        (at / name).write_text(text + "\n")
    if driver:
        (root / "drivers" / driver).mkdir(parents=True, exist_ok=True)
        (at / "driver").symlink_to(root / "drivers" / driver)
    return root


class Sets(unittest.TestCase):
    def test_the_lists_are_plain_package_names(self):
        for name, s in sets.SETS.items():
            self.assertRegex(name, r"^[a-z]+$")
            for p in s.packages:
                self.assertRegex(p, r"^[a-z0-9][a-z0-9.+-]+$")
        self.assertLessEqual({"git", "github", "vscode", "codeblocks", "docker", "python", "node", "cpp"}, set(sets.DEVELOPER))
        self.assertLessEqual({"gimp", "inkscape", "krita", "blender"}, set(sets.DESIGNER))
        self.assertEqual(len({s.title for s in sets.SETS.values()}), len(sets.SETS))       # the installer knows a set by its title

    def test_the_installers_choice_becomes_a_list_for_the_first_start(self):
        for group, names in (("developer", sets.DEVELOPER), ("designer", sets.DESIGNER)):
            page = sets.installer_page(group)
            self.assertIn("groupsUrl: local", page)
            self.assertIn("required: false", page)
            for n in names:
                self.assertIn(f'- name: "{sets.SETS[n].title}"', page)
        self.assertEqual(sets.chosen([{"source": "x", "try_install": ["Python", {"name": "GIMP"}, "rm -rf /"]}, {"install": ["Python", "NVIDIA driver"]}]), ["python", "gimp"])
        self.assertEqual(sets.chosen(None), [])

    def test_what_was_chosen_is_fetched_until_it_is_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            at, have, asked, bad = Path(tmp), set(), [], {"krita"}

            def go(names):
                asked.append(list(names))
                if not bad & set(names):
                    have.update(names)
            run = lambda net=True: sets.first(at, net=lambda: net, have=have.__contains__, go=go)          # noqa: E731
            run()
            self.assertEqual(asked, [])
            (at / sets.FIRST).write_text(json.dumps({"names": ["git", "krita", "nothing"]}))
            run(net=False)
            self.assertEqual(asked, [])                                                        # without a network it only waits
            run()
            self.assertEqual(asked, [["git", "krita"], ["git"], ["krita"]])                    # one that can't be had keeps nobody away
            self.assertEqual(sets.first_list(at)["names"], ["krita"])
            for _ in range(sets.TRIES):
                run()
            self.assertFalse((at / sets.FIRST).exists())                                       # and is given up in the end
            self.assertEqual(asked.count(["krita"]), sets.TRIES)

    def test_only_known_sets_are_accepted(self):
        self.assertEqual(sets.check(["git", "git", "node"]), ["git", "node"])
        for bad in ([], ["vlc"], ["git", "; rm -rf /"]):
            with self.assertRaises(ValueError):
                sets.check(bad)

    def test_a_set_is_there_when_all_of_its_packages_are(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "var/lib/dpkg/status"
            f.parent.mkdir(parents=True)
            f.write_text("Package: git\nStatus: install ok installed\nVersion: 1\n\nPackage: git-lfs\nStatus: deinstall ok config-files\n")
            self.assertFalse(sets.installed("git", Path(tmp)))
            f.write_text("Package: git\nStatus: install ok installed\n\nPackage: git-lfs\nStatus: install ok installed\n")
            self.assertTrue(sets.installed("git", Path(tmp)))

    def test_work_that_stopped_long_ago_is_not_busy(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(sets.busy(Path(tmp)))
            for age, expected in ((5, True), (4000, False)):
                (Path(tmp) / "state.json").write_text(json.dumps({"phase": "install", "time": time.time() - age}))
                self.assertIs(sets.busy(Path(tmp)), expected)
            (Path(tmp) / "state.json").write_text("[broken")
            self.assertEqual(sets.state(Path(tmp)), {})

    def test_nvidia_cards(self):
        for device, fits, newer in (("0x1380", True, False), ("0x2684", True, False), ("0x0fc6", False, False), ("0x2c02", False, True)):
            with tempfile.TemporaryDirectory() as tmp:
                found = sets.nvidia_card(card(Path(tmp), device, driver="nouveau"))
                self.assertEqual((found["fits"], found["newer"], found["driver"]), (fits, newer, "nouveau"))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(sets.nvidia_card(card(Path(tmp), "0x73bf", vendor="0x1002")))          # AMD
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(sets.nvidia_card(card(Path(tmp), "0x10f0", kind="0x040300")))         # the card's sound part

    def test_the_phone_is_let_in_from_home_networks_only(self):
        calls = []
        sets.phone_rules(True, calls.append)
        self.assertEqual(len(calls), 2 * len(sets.NEARBY))
        self.assertTrue(all(c[c.index("from") + 1] in sets.NEARBY and c[-1] == "1714:1764" for c in calls))
        off = []
        sets.phone_rules(False, off.append)
        self.assertEqual([["ufw", *c[3:]] for c in off], calls)
        self.assertTrue(all(c[1:3] == ["--force", "delete"] for c in off))

    def test_reasons_are_in_words(self):
        self.assertIn("internet", sets.reason("Err:1 http://deb.debian.org\nE: Failed to fetch http://x"))
        self.assertIn("free space", sets.reason("E: You don't have enough free space in /var/cache/apt/archives/."))
        self.assertEqual(sets.reason("E: Something odd"), "Something odd")


class Advice(unittest.TestCase):
    GB = 1024 ** 3

    def test_memory_decides(self):
        none = {"name": "", "memory": 0, "used": False}
        for have, level, name in ((3.8, "no", "qwen3:1.7b"), (5.6, "no", "qwen3:1.7b"), (7.5, "small", "llama3.2:3b"), (11.6, "small", "llama3.2:3b"), (15.2, "full", "qwen3:8b"), (31, "full", "qwen3:8b")):
            a = ollama.advice(int(have * self.GB), none)
            self.assertEqual((a["level"], a["model"]), (level, name), have)
        self.assertIn("Not recommended", ollama.advice(4 * self.GB, none)["title"])

    def test_a_usable_card_takes_the_warning_away(self):
        self.assertIn("slowly", ollama.advice(16 * self.GB, {"used": False})["text"])
        self.assertNotIn("slowly", ollama.advice(16 * self.GB, {"used": True, "memory": 8})["text"])

    def test_the_size_counts_the_engine_once(self):
        m = ollama.MODELS[0]
        with unittest.mock.patch.object(ollama, "installed", lambda: False):
            self.assertEqual(ollama.needed(m.name), m.size + ollama.SIZE)
        with unittest.mock.patch.object(ollama, "installed", lambda: True):
            self.assertEqual(ollama.needed(m.name), m.size)

    def test_off_until_somebody_turns_it_on(self):
        self.assertEqual(config.SCHEMA["ai.provider"].default, "local-commands")


class FakeOllama(http.server.BaseHTTPRequestHandler):
    script: list = []
    asked: list = []

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.asked.append(body)
        code, lines = self.script.pop(0)
        self.send_response(code)
        self.end_headers()
        self.wfile.write("\n".join(json.dumps(x) for x in lines).encode())


class Talking(unittest.TestCase):
    def setUp(self):
        FakeOllama.script, FakeOllama.asked = [], []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.ran = []
        tools = {"run_command": ai.Tool("run_command", "Run", {"command": {"type": "string", "description": "c"}}, lambda command: self.ran.append(command) or "total 0", model_only=True),
                 "look_at_screen": ai.Tool("look_at_screen", "Look", {}, lambda: "x", model_only=True)}
        self.ollama = ai.Ollama(f"http://127.0.0.1:{self.server.server_port}", "m", tools)

    def ask(self, text, allow):
        said, shown = [], []
        self.ollama.ask(text, said.append, lambda tool, args: shown.append((tool.name, args)) or allow, lambda: False)
        return "".join(said), shown

    CALL = [{"message": {"content": "", "tool_calls": [{"function": {"name": "run_command", "arguments": {"command": "ls"}}}]}}, {"done": True}]
    END = [{"message": {"content": "Your folder is empty."}}, {"done": True}]

    def test_a_command_runs_after_it_was_allowed(self):
        FakeOllama.script = [(200, self.CALL), (200, self.END)]
        said, shown = self.ask("what is in my home folder?", True)
        self.assertEqual((shown, self.ran), ([("run_command", {"command": "ls"})], ["ls"]))
        self.assertIn("empty", said)
        self.assertEqual(FakeOllama.asked[1]["messages"][-1]["content"], "total 0")

    def test_a_declined_command_never_runs(self):
        FakeOllama.script = [(200, self.CALL), (200, self.END)]
        _said, shown = self.ask("what is in my home folder?", False)
        self.assertEqual((len(shown), self.ran), (1, []))
        self.assertIn("declined", FakeOllama.asked[1]["messages"][-1]["content"])

    def test_every_tool_the_model_gets_asks_first(self):
        FakeOllama.script = [(200, self.END)]
        self.ask("tell me something", True)
        self.assertEqual([t["function"]["name"] for t in FakeOllama.asked[0]["tools"]], ["run_command"])       # nothing that shows the screen
        self.assertTrue(self.ollama.tools["run_command"].confirm)

    def test_a_model_without_tools_still_answers(self):
        FakeOllama.script = [(400, [{"error": "m does not support tools"}]), (200, self.END)]
        said, _ = self.ask("tell me something", True)
        self.assertIn("empty", said)
        self.assertNotIn("tools", FakeOllama.asked[1])


class Rates(unittest.TestCase):
    @staticmethod
    def out(name, now, *rates_):
        return {"name": name, "enabled": True, "make": "A", "model": "B", "description": "A B",
                "modes": [{"width": 1920, "height": 1080, "refresh": r, "preferred": r == rates_[0], "current": r == now} for r in rates_]}

    def test_every_display_gets_its_own_fastest_rate(self):
        modes, news = rates.plan([self.out("DP-1", 60.0, 60.0, 144.0, 200.0), self.out("HDMI-A-1", 60.0, 60.0, 75.0), self.out("eDP-1", 60.0, 60.0)], {}, {}, [])
        self.assertIn("200000", modes["DP-1"])
        self.assertIn("75000", modes["HDMI-A-1"])
        self.assertEqual({n["name"] for n in news}, {"DP-1", "HDMI-A-1"})

    def test_what_was_refused_is_not_tried_again(self):
        first, _ = rates.plan([self.out("DP-1", 60.0, 60.0, 144.0)], {}, {}, [])
        again, _ = rates.plan([self.out("DP-1", 60.0, 60.0, 144.0)], {}, {}, [f"DP-1 {first['DP-1']}"])
        self.assertNotEqual(again.get("DP-1"), first["DP-1"])


class Laptop(unittest.TestCase):
    def settings(self, **values):
        tmp = tempfile.mkdtemp()
        s = config.Settings(Path(tmp) / "settings.json")
        s.update({k.replace("__", "."): v for k, v in values.items()})
        return s

    def test_gestures_can_be_switched_off(self):
        self.assertIn("vswipe", wfconfig.render(self.settings()))
        self.assertIn("swipe up 3", wfconfig.render(self.settings()))
        self.assertNotIn("swipe", wfconfig.render(self.settings(input__gestures=False)))

    @unittest.skipIf(system is None, "needs PyGObject")
    def test_a_desktop_is_not_taken_for_a_laptop(self):
        for chassis, battery, scope, expected in (("3", False, "", False), ("10", False, "", True), ("3", True, "Device", False), ("3", True, "", True), ("1", False, "", False)):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "dmi/id").mkdir(parents=True)
                (root / "dmi/id/chassis_type").write_text(chassis)
                if battery:
                    (root / "power_supply/B").mkdir(parents=True)
                    (root / "power_supply/B/type").write_text("Battery\n")
                    if scope:
                        (root / "power_supply/B/scope").write_text(scope)
                self.assertIs(system.portable(root), expected, (chassis, battery, scope))

    @unittest.skipIf(system is None, "needs PyGObject")
    def test_the_power_saver_comes_and_goes(self):
        try:
            from ashref.shell.extras import saver
        except (ImportError, ValueError) as e:
            self.skipTest(str(e))
        every = ["power-saver", "balanced"]
        low, charging = {"percent": 18, "charging": False}, {"percent": 19, "charging": True}
        self.assertEqual(saver(low, 20, "balanced", every, ""), ("power-saver", "balanced"))
        self.assertEqual(saver(low, 20, "balanced", every, "balanced"), ("", "balanced"))       # the user went back by hand: leave it
        self.assertEqual(saver(charging, 20, "power-saver", every, "balanced"), ("balanced", ""))
        self.assertEqual(saver(low, 0, "balanced", every, ""), ("", ""))
        self.assertEqual(saver(None, 20, "balanced", every, ""), ("", ""))


if __name__ == "__main__":
    unittest.main()
