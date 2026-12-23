"""Unit tests for what version 2.0 brought: arranging displays, the Store's catalogue, the clock, the assistant's own
language model (against stand-ins: no model and no network are needed).

python3 -m unittest discover -s tests/unit"""
import datetime as dt
import gzip
import hashlib
import http.server
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import unittest.mock
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, os.environ.get("ASHREF_CODE") or str(ROOT / "src"))
from ashref.core import ai, catalogue, layout, localai  # noqa: E402


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)


class Displays(unittest.TestCase):
    LEFT, RIGHT = (0, 0, 1920, 1080), (1920, 0, 1280, 1024)

    def test_scale_and_rotation_change_the_size(self):
        self.assertEqual(layout.logical_size(3840, 2160, 2.0), (1920, 1080))
        self.assertEqual(layout.logical_size(1920, 1080, 1.0, "90"), (1080, 1920))

    def test_the_second_display_can_stand_on_any_side(self):
        rects = {"A": self.LEFT, "B": self.RIGHT}
        for side, test in {"left": lambda a, b: b[0] + b[2] == a[0], "right": lambda a, b: a[0] + a[2] == b[0],
                           "above": lambda a, b: b[1] + b[3] == a[1], "below": lambda a, b: a[1] + a[3] == b[1]}.items():
            out = layout.beside(rects, "B", "A", side)
            self.assertTrue(test(out["A"], out["B"]), (side, out))
            self.assertFalse(layout.overlap(out["A"], out["B"]))
            self.assertEqual(min(min(r[0] for r in out.values()), min(r[1] for r in out.values())), 0, "the arrangement starts at 0,0")

    def test_displays_never_overlap_or_drift_apart(self):
        for at in ((300, 200), (-5000, 40), (9000, 9000), (1900, -2000), (0, 0)):
            out = layout.arrange({"A": self.LEFT, "B": (*at, 1280, 1024)}, "A")
            self.assertFalse(layout.overlap(out["A"], out["B"]), at)
            self.assertTrue(layout.touching(out["A"], out["B"]), at)


class Catalogue(Temp):
    def setUp(self):
        super().setUp()
        app = {"id": "x", "summary": "", "text": "", "group": "media", "icon": "a.png", "shots": [], "url": "", "licence": "", "by": "", "words": "", "users": 1, "part": "main"}
        apps = [app | {"pkg": "mpv", "name": "mpv Media Player", "summary": "Play films"}, app | {"pkg": "vlc", "name": "VLC", "summary": "Media player", "words": "vidéo"},
                app | {"pkg": "gimp", "name": "GIMP", "group": "create"}]
        with gzip.open(self.dir / "catalogue.json.gz", "wt") as f:
            json.dump({"apps": apps}, f)
        with zipfile.ZipFile(self.dir / "icons.zip", "w") as z:
            z.writestr("a.png", b"icon")
        self.store = catalogue.Catalogue(self.dir)

    def test_search_puts_the_name_first(self):
        self.assertEqual([a["pkg"] for a in self.store.search("VLC")], ["vlc"])
        self.assertEqual([a["pkg"] for a in self.store.search("media player")], ["mpv", "vlc"])
        self.assertEqual([a["pkg"] for a in self.store.search("video")], ["vlc"])
        self.assertEqual(self.store.search("  "), [])

    def test_missing_files_are_not_fatal(self):
        self.assertEqual(self.store.icon(self.store.by_pkg["vlc"]), b"icon")
        self.assertIsNone(self.store.shot(self.store.by_pkg["vlc"]))
        self.assertEqual(catalogue.Catalogue(self.dir / "nothing").apps, [])

    def test_pictures_that_moved_are_found_again(self):
        base = "https://example.org/media/v/vl/vlc.desktop/"
        pages = {base: '<a href="../">up</a><a href="NEW/">NEW/</a><a href="old.txt">x</a>',
                 base + "NEW/screenshots/": "".join(f'<a href="{n}">x</a>' for n in ("image-1_orig.png", "image-1_624x351.png", "image-1_1248x702.png", "image-2_224x126.png"))}
        with unittest.mock.patch.object(catalogue, "_get", lambda address, timeout=0: pages[address].encode()):
            self.assertEqual(catalogue.present([[base + "OLD/screenshots/image-1_624x351.png"] * 2]),
                             [[base + "NEW/screenshots/image-1_624x351.png", base + "NEW/screenshots/image-1_1248x702.png"], [base + "NEW/screenshots/image-2_224x126.png"] * 2])

    @unittest.skipUnless((ROOT / "data/store/catalogue.json.gz").exists(), "the catalogue is made during the build")
    def test_the_real_catalogue_is_complete(self):
        real = catalogue.Catalogue(ROOT / "data/store")
        self.assertGreater(len(real.apps), 1000)
        for a in real.apps:
            self.assertTrue(a["name"] and a["pkg"] and a["group"] in dict((g, 1) for g, _t, _i in catalogue.GROUPS), a["pkg"])
            self.assertTrue(real.icon(a), a["pkg"])
        self.assertIn("brave-browser", real.by_pkg)


class Clock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from ashref.apps import clock
        except (ImportError, ValueError) as e:
            raise unittest.SkipTest(f"the desktop libraries are not here: {e}")
        cls.clock = clock

    def test_next_time_the_clock_shows_it(self):
        now = dt.datetime(2026, 5, 4, 22, 30)
        self.assertEqual(self.clock.seconds_until(22, 45, now), 900)
        self.assertEqual(self.clock.seconds_until(6, 30, now), 8 * 3600)
        self.assertEqual(self.clock.seconds_until(22, 30, now), 86400)


class Server(http.server.BaseHTTPRequestHandler):
    data, whole, seen = b"", True, []

    def do_GET(self):
        start = int(re.match(r"bytes=(\d+)-", self.headers["Range"])[1])
        Server.seen.append(start)
        part = Server.data[start:]
        cut = len(part) // 2 if not Server.whole else len(part)
        self.send_response(206)
        self.send_header("Content-Length", str(len(part)))
        self.end_headers()
        self.wfile.write(part[:cut])
        Server.whole = True

    def log_message(self, *_):
        pass


class Model(Temp):
    def setUp(self):
        super().setUp()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        Server.data, Server.whole, Server.seen = os.urandom(900_000), True, []
        self.model = localai.Model("t", "Test", "", f"http://127.0.0.1:{self.server.server_port}/m.gguf", len(Server.data), hashlib.sha256(Server.data).hexdigest(), 1)
        p = unittest.mock.patch.object(localai, "FOLDER", self.dir)
        p.start()
        self.addCleanup(p.stop)

    def test_download(self):
        shares = []
        localai.download(self.model, shares.append, lambda: False)
        self.assertTrue(self.model.ready())
        self.assertEqual((self.model.path.read_bytes(), shares[-1]), (Server.data, 1.0))

    def test_it_goes_on_where_it_stopped(self):
        self.model.path.with_suffix(".part").write_bytes(Server.data[:300_000])
        localai.download(self.model, lambda _s: None, lambda: False)
        self.assertEqual((Server.seen, self.model.path.read_bytes() == Server.data), ([300_000], True))

    def test_a_wrong_file_is_thrown_away(self):
        self.model.path.with_suffix(".part").write_bytes(b"x" * 300_000)
        with self.assertRaises(localai.LocalError):
            localai.download(self.model, lambda _s: None, lambda: False)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_stopping_keeps_what_arrived(self):
        localai.download(self.model, lambda _s: None, lambda: bool(Server.seen))
        self.assertFalse(self.model.ready())


class Questions(unittest.TestCase):
    def test_only_questions_of_fact_are_looked_up(self):
        for q in ("Who invented the telephone?", "كم عدد ولايات الجزائر؟", "شكون هو الأمير عبد القادر؟", "quelle est la hauteur de la tour Eiffel ?"):
            self.assertTrue(localai.wants_facts(q), q)
        for q in ("write a poem about the sea", "اكتبلي رسالة لصاحبي", "واش راك؟", "how are you?", "what is my password?", "كيف حالك؟", "translate this: hello?", "x" * 400 + "?"):
            self.assertFalse(localai.wants_facts(q), q)

    def test_only_the_subject_leaves_the_computer(self):
        self.assertEqual(localai.keywords("Can you tell me who invented the telephone please?"), "invented telephone")
        self.assertEqual(localai.keywords("كم عدد ولايات الجزائر؟"), "ولايات الجزائر")
        self.assertEqual(localai.keywords("عاصمة الجزائر وكم عدد ولاياتها؟"), "عاصمة الجزائر ولايات")
        self.assertEqual(localai.keywords("C'est quoi l'intelligence artificielle ?").split()[-2:], ["intelligence", "artificielle"])

    def test_articles_about_something_else_are_dropped(self):
        self.assertTrue(localai.fits_question("ولايات الجزائر", "ولايات الجزائر", "التقسيم الإداري"))
        self.assertFalse(localai.fits_question("السما زرقا", "مصطفى الزرقا", "فقيه سوري"))
        self.assertEqual([localai.language(t) for t in ("السلام", "Où est la gare ?", "Where is it?")], ["ar", "fr", "en"])


class BuiltIn(Temp):
    def ask(self, bot, text):
        said = []
        bot.ask(text, said.append, None, lambda: False)
        return "".join(said)

    def test_commands_first_then_the_model(self):
        run, sent = [], []
        tool = ai.Tool("set_volume", "", {"percent": {"type": "integer"}}, lambda percent: run.append(percent) or "done")
        bot = ai.BuiltIn({"set_volume": tool}, "small", False)
        with unittest.mock.patch.object(localai, "FOLDER", self.dir):
            self.assertEqual((self.ask(bot, "volume 30"), run), ("done", [30]))
            self.assertIn("لاباس", self.ask(bot, "واش راك؟"))
            with self.assertRaises(ai.NeedsModel):
                self.ask(bot, "why is the sky blue?")

        class Engine:
            def start(self, model, cancelled): pass

            def chat(self, messages, on_text, cancelled):
                sent.append(messages)
                on_text("Because.")
                return "Because."
        with unittest.mock.patch.object(localai.Model, "ready", lambda _s: True), unittest.mock.patch.object(localai, "ENGINE_PROCESS", Engine()):
            self.assertEqual(self.ask(bot, "why is the sky blue?"), "Because.")
            self.ask(bot, "and at night?")
        self.assertEqual([m["role"] for m in sent[1]], ["system", "user", "assistant", "user"])
        self.assertEqual(sent[1][1]["content"], "why is the sky blue?")

    def test_the_assistant_opens_a_space(self):
        run = []
        bot = ai.BuiltIn({"open_space": ai.Tool("open_space", "", {"name": {"type": "string"}}, lambda name: run.append(name) or "opened"),
                          "switch_workspace": ai.Tool("switch_workspace", "", {"number": {"type": "integer"}}, lambda number: run.append(number) or "there")}, "small", False)
        for text, name in (("open study workspace", "study"), ("open my clinic space", "clinic"), ("workspace 3", 3), ("افتح مساحة الدراسة", None)):
            self.assertIn(self.ask(bot, text), ("opened", "there"), text)
            if name:
                self.assertEqual(run[-1], name, text)

    def test_looked_up_text_is_named_and_not_kept(self):
        sent = []

        class Engine:
            def start(self, model, cancelled): pass

            def chat(self, messages, on_text, cancelled):
                sent.append(messages[-1]["content"])
                return "69"
        bot = ai.BuiltIn({}, "small", True)
        with unittest.mock.patch.object(localai.Model, "ready", lambda _s: True), unittest.mock.patch.object(localai, "ENGINE_PROCESS", Engine()), \
                unittest.mock.patch.object(localai, "look_up", lambda _t: [("Title", "Beginning", "https://example.org/a")]):
            self.assertIn("[Title](https://example.org/a)", self.ask(bot, "كم عدد ولايات الجزائر؟"))
        self.assertIn("Beginning", sent[0])
        self.assertEqual(bot.messages[0]["content"], "كم عدد ولايات الجزائر؟")

    def test_the_engine_is_shut_in(self):
        line = localai.Engine().command(localai.MODELS["small"])
        self.assertIn("--unshare-all", line)           # no network
        self.assertNotIn(str(Path.home()), [a for i, a in enumerate(line) if line[i - 1] in ("--bind", "--ro-bind")])
        self.assertTrue(line[line.index("--host") + 1].endswith(".sock"))


if __name__ == "__main__":
    unittest.main()
