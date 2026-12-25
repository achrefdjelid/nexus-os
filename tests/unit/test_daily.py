"""The password vault, the weather, Quick Share, recordings and voice memos: their parts without windows."""
import http.client
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from ashref.core import memos, recording, sets, share, weather
    WHY = ""
except (ImportError, ValueError, OSError) as e:
    WHY = str(e)
try:
    from ashref.core import vault
    VAULT = ""
except ImportError as e:
    VAULT = str(e)


@unittest.skipIf(VAULT, VAULT)
class Vault(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "vault.json"
        self.v = vault.Vault(self.path)
        self.v.create("Blue-Harbor-Kettle-71")

    def test_nothing_readable_in_the_file(self):
        self.v.put({"kind": "login", "title": "GitHub", "user": "ada", "secret": "s3cret-value", "site": "github.com", "note": "mine"})
        text = self.path.read_text()
        for word in ("GitHub", "ada", "s3cret-value", "github.com", "mine", "Kettle"):
            self.assertNotIn(word, text)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_only_the_password_opens_it(self):
        self.v.put({"kind": "key", "title": "API", "user": "", "secret": "abc", "site": "", "note": ""})
        again = vault.Vault(self.path)
        self.assertRaises(vault.Wrong, again.unlock, "blue-harbor-kettle-71")
        self.assertFalse(again.is_open)
        again.unlock("Blue-Harbor-Kettle-71")
        self.assertEqual([e["secret"] for e in again.find()], ["abc"])

    def test_a_changed_file_is_refused(self):
        found = json.loads(self.path.read_text())

        def spoil(x):
            for k, v in x.items():
                if isinstance(v, dict):
                    if spoil(v):
                        return True
                elif isinstance(v, str) and len(v) > 24:
                    x[k] = ("A" if v[0] != "A" else "B") + v[1:]
                    return True
            return False
        self.assertTrue(spoil(found))
        self.path.write_text(json.dumps(found))
        self.assertRaises((vault.Wrong, vault.Damaged), vault.Vault(self.path).unlock, "Blue-Harbor-Kettle-71")

    def test_a_new_password_replaces_the_old_one(self):
        self.v.put({"kind": "login", "title": "a", "user": "", "secret": "x", "site": "", "note": ""})
        self.assertRaises(vault.Wrong, self.v.change_password, "no", "Another-Long-One-5")
        self.v.change_password("Blue-Harbor-Kettle-71", "Another-Long-One-5")
        again = vault.Vault(self.path)
        self.assertRaises(vault.Wrong, again.unlock, "Blue-Harbor-Kettle-71")
        again.unlock("Another-Long-One-5")
        self.assertEqual(len(again.find()), 1)

    def test_the_list_of_a_browser(self):
        found = vault.from_csv("\ufeffname,url,username,password,note\r\nShop,https://www.shop.example/login,ada,\"p,w\",\r\n,https://b.example/,bob,q,\r\n,,,,\r\n")
        self.assertEqual([(e["title"], e["user"], e["secret"]) for e in found], [("Shop", "ada", "p,w"), ("b.example", "bob", "q")])
        self.assertRaises(ValueError, vault.from_csv, "a,b\n1,2\n")
        self.assertEqual((self.v.take_in(found), self.v.take_in(found)), (2, 0))

    def test_made_passwords(self):
        some = {vault.make(20) for _ in range(20)}
        self.assertEqual(len(some), 20)
        self.assertTrue(all(vault.strength(p) == 4 for p in some))
        self.assertEqual([vault.strength(p) for p in ("password", "123456", "aaaaaaaaaaaa")], [0, 0, 0])


@unittest.skipIf(WHY, WHY)
class Sky(unittest.TestCase):
    RAW = {"utc_offset_seconds": 3600, "current": {"time": "2026-12-23T21:15", "temperature_2m": 12.6, "apparent_temperature": 11.4, "relative_humidity_2m": 71, "wind_speed_10m": 7.2, "wind_direction_10m": 350, "weather_code": 3, "is_day": 0},
           "hourly": {"time": ["2026-12-23T20:00", "2026-12-23T21:00", "2026-12-23T22:00"], "temperature_2m": [13, 12.6, None], "weather_code": [3, 3, 3], "precipitation_probability": [0, None, 5], "is_day": [0, 0, 0]},
           "daily": {"time": ["2026-12-23"], "temperature_2m_max": [14.2], "temperature_2m_min": [-0.4], "weather_code": [61], "precipitation_probability_max": [80], "uv_index_max": [1.2], "sunrise": ["2026-12-23T07:57"], "sunset": ["2026-12-23T17:36"]}}

    def test_an_answer(self):
        w = weather.understand(self.RAW, {"name": "Algiers"}, "celsius")
        self.assertEqual((w["now"]["temp"], w["now"]["day"], [h["time"] for h in w["hours"]], w["days"][0]["sunrise"]), (13, False, ["21:00"], "07:57"))

    def test_nonsense_is_said_to_be_nonsense(self):
        for raw in ({}, {"current": 1}, {**self.RAW, "daily": {**self.RAW["daily"], "time": []}}):
            self.assertRaises(weather.NoAnswer, weather.understand, raw, {}, "celsius")

    def test_words_and_pictures_for_every_code(self):
        for code in (0, 1, 2, 3, 45, 48, 51, 55, 56, 61, 65, 66, 71, 75, 77, 80, 82, 85, 95, 96, 99, 12345):
            self.assertTrue(weather.words(code) and weather.scene(code) and weather.icon(code, True).endswith("-symbolic") and weather.icon(code, False).endswith("-symbolic"))
        self.assertEqual((weather.degrees(-3), weather.compass(350), weather.compass(91)), ("−3°", "N", "E"))

    def test_no_place_nothing_asked(self):
        from ashref.core import config
        self.assertEqual(config.SCHEMA["weather.place"].default, {})


@unittest.skipIf(WHY, WHY)
class Sharing(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.folder, self.came = Path(self.dir.name) / "in", []
        self.s = share.Share(self.folder, came=self.came.append, secure=False)
        self.s.start("127.0.0.1", 0)
        self.addCleanup(self.s.stop)
        self.host = self.s.address.removeprefix("http://")

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection(self.host, timeout=10)
        c.request(method, path, body, headers)
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out

    def test_a_file_comes_in(self):
        for _ in range(2):
            self.assertEqual(self.ask("POST", f"/{self.s.key}/file?name=..%2F..%2F.bashrc", b"hello")[0], 200)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["bashrc", "bashrc (2)"])

    def test_without_the_key_nothing(self):
        out = Path(self.dir.name) / "a.txt"
        out.write_text("x")
        self.assertTrue(self.s.offer(out))
        self.assertEqual(self.ask("GET", "/wrong/list")[0], 404)
        self.assertEqual(self.ask("POST", "/wrong/file?name=a", b"x")[0], 404)
        self.assertFalse(self.folder.exists() and any(self.folder.iterdir()))
        self.assertIn(b"a.txt", self.ask("GET", f"/{self.s.key}/list")[1])

    def test_another_website_is_refused(self):
        self.assertEqual(self.ask("GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", f"/{self.s.key}/text", b"hi", Origin="http://evil.example")[0], 403)
        self.assertEqual(self.came, [])

    def test_the_digits(self):
        with mock.patch.object(share.time, "sleep"):
            first = self.s.code
            self.assertEqual(self.ask("POST", "/code", first.encode()), (200, self.s.key.encode()))
            for _ in range(share.WRONG):
                self.assertEqual(self.ask("POST", "/code", b"x")[0], 403)
            self.assertEqual(self.s.wrong, share.WRONG)
            for _ in range(share.ENOUGH):
                self.ask("POST", "/code", b"x")
            self.assertEqual(self.ask("POST", "/code", self.s.code.encode())[0], 403)

    def test_names_and_addresses(self):
        for name, wanted in (("../../etc/passwd", "passwd"), ("C:\\a\\b.txt", "b.txt"), ("...", "File"), ("a\x00b\u202egpj.exe", "a_b_gpj.exe"), ("", "File")):
            self.assertEqual(share.safe_name(name), wanted)
        self.assertLessEqual(len(share.safe_name("ش" * 300 + ".jpeg").encode()), 200)
        self.assertEqual([share.near(a) for a in ("192.168.1.4", "10.0.0.9", "::ffff:192.168.1.4", "8.8.8.8", "2001:4860::1", "x")], [True, True, True, False, False, False])

    def test_the_door_is_for_near_addresses_only(self):
        for tool, rule in sets.share_rules():
            self.assertIn(rule[rule.index("-s") + 1], sets.NEARBY)
            self.assertEqual(rule[rule.index("--dport") + 1], str(share.PORT))


@unittest.skipIf(WHY, WHY)
class Recording(unittest.TestCase):
    def test_what_the_recorder_is_told(self):
        whole = recording.command({"output": "DP-1", "area": "", "rate": 60}, Path("/x/a.mp4"), "")
        self.assertEqual((whole[whole.index("-o") + 1], whole[whole.index("-r") + 1]), ("DP-1", "60"))
        self.assertFalse(any(a.startswith("--audio") for a in whole))
        part = recording.command({"output": "", "area": "1,2 30x40", "rate": 999}, Path("/x/a.mp4"), "mic")
        self.assertEqual((part[part.index("-g") + 1], part[part.index("-r") + 1], "--audio=mic" in part, "-o" in part), ("1,2 30x40", "30", True, False))

    def test_speed_quality_and_who_makes_the_film(self):
        self.assertEqual([recording.rates(r) for r in (59.94, 60, 119.9, 144, 200)], [[30, 60], [30, 60], [30, 60, 120], [30, 60, 120], [30, 60, 120]])
        told = lambda card="", **k: recording.command({"output": "", "area": ""} | k, Path("/x/a.mp4"), "", card)  # noqa: E731
        crf = [int(next(a for a in told(quality=q) if a.startswith("crf=")).split("=")[1]) for q in ("small", "good", "best")]
        self.assertEqual(crf, sorted(crf, reverse=True))
        self.assertIn("120", told(rate=120))
        chip = told("/dev/dri/renderD128", rate=120, quality="best")
        self.assertIn("h264_vaapi", chip)
        self.assertNotIn("-F", chip)                      # the picture would have to leave the graphics memory for that
        self.assertEqual(recording.even("5,6 31x41"), "5,6 30x40")

    def test_the_note_of_a_program_that_is_gone(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(recording, "NOTE", Path(d) / "n.json"):
            self.assertIsNone(recording.state())
            for text in ("", "[]", json.dumps({"pid": os.getpid(), "since": 0, "file": ""}), json.dumps({"pid": 2 ** 22 + 5})):
                recording.NOTE.write_text(text)
                self.assertIsNone(recording.state())

    def test_length(self):
        self.assertEqual([recording.length(s) for s in (0, 61.7, 3725)], ["0:00", "1:01", "1:02:05"])


@unittest.skipIf(WHY, WHY)
class Memo(unittest.TestCase):
    def test_kept_renamed_and_lost(self):
        with tempfile.TemporaryDirectory() as d:
            m = memos.Memos(Path(d) / "Voice Memos", Path(d) / "shapes.json")
            self.assertEqual(m.list(), [])
            one = m.fresh()
            m.keep(one, [0.1, 0.5, 0.2], 3.0)
            two = m.rename(one, "../Idea.ogg")
            self.assertEqual((two.name, two.parent, one.exists()), ("Idea.ogg", m.folder, False))
            self.assertEqual([(x["name"], x["seconds"], max(x["bars"])) for x in memos.Memos(m.folder, m.path).list()], [("Idea", 3.0, 1.0)])
            m.path.write_text("[1]")
            self.assertEqual(memos.Memos(m.folder, m.path).list()[0]["bars"], [])

    def test_the_shape(self):
        self.assertEqual(memos.shape([]), [])
        self.assertEqual(memos.shape([0.0] * 100), [0.0] * memos.BARS)
        self.assertEqual((len(memos.shape([0.5] * 3)), memos.loudness(-90), memos.loudness(0)), (memos.BARS, 0.0, 1.0))


if __name__ == "__main__":
    unittest.main()
