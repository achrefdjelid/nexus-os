"""Unit tests for what version 4.2 brought: the workspaces of one's own and the first page of the browser.

python3 -m unittest discover -s tests/unit"""
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, os.environ.get("ASHREF_CODE") or str(ROOT / "src"))
from ashref.core import forms, search, spaces, startpage, theme  # noqa: E402


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.store = spaces.Spaces(self.dir / "spaces.json")


class Model(Temp):
    def test_every_new_space_gets_a_desktop_of_its_own(self):
        made = [self.store.new(kind, desks=4, browser="b.desktop") for kind in ("work", "study", "create", "home")]
        self.assertEqual([s.desk for s in made], [2, 3, 4, 2])                    # the first desktop stays free; then they share
        self.assertEqual([s.name for s in self.store.load()], ["Work", "Study", "Projects", "Personal"])
        self.assertIn("b.desktop", made[0].apps)
        self.assertEqual(self.store.new("work", desks=1).desk, 1)

    def test_only_apps_that_are_installed_belong_to_it(self):
        s = self.store.new("work", "  My   thesis ", installed=lambda a: "files.desktop" if "Files" in a else None, folder=self.dir)
        self.assertEqual((s.name, s.apps, s.files), ("My thesis", ["files.desktop"], [str(self.dir)]))

    def test_saving_finding_and_removing(self):
        a, b = self.store.new("work", "Clinic"), self.store.new("study", "Algebra II")
        a.tasks = [{"text": "one", "done": False}, {"text": "two", "done": True}]
        self.store.save(a)
        self.assertEqual((self.store.get(a.id).left, len(self.store.load())), (1, 2))
        for words, found in (("clinic", a.id), ("work", a.id), ("algebra", b.id), ("STUDY", b.id)):
            self.assertEqual(self.store.find(words).id, found, words)
        self.assertIsNone(self.store.find("garden"))
        self.store.remove(a.id)
        self.assertEqual([s.id for s in self.store.load()], [b.id])

    def test_a_damaged_file_does_no_harm(self):
        f = self.dir / "spaces.json"
        for text in ("", "{", "5", '{"a": 1}', '[1, null, {"id": 7}, {"id": "../../x"}]'):
            f.write_text(text)
            self.assertEqual(self.store.load(), [], text)
        f.write_text(json.dumps([{"id": "abcd1234", "name": 5, "desk": 99, "focus": -3, "hue": 11, "apps": "x", "files": [1, "/a"], "sites": ["javascript:alert(1)", "https://a.b/"],
                                  "tasks": [{"text": ""}, {"text": "t"}, 4], "quiet": "yes"}]))
        s = self.store.load()[0]
        self.assertEqual((s.name, s.desk, s.focus, s.hue, s.apps, s.files, s.sites, s.quiet), ("Space", 9, 1, 3, [], ["/a"], ["https://a.b/"], False))
        self.assertEqual(s.tasks, [{"text": "t", "done": False}])

    def test_addresses(self):
        for typed, address in (("wikipedia.org", "https://wikipedia.org"), ("https://a.b/c?d=e", "https://a.b/c?d=e"), (" a.dz/x ", "https://a.dz/x"), ("a.b:8080/x", "https://a.b:8080/x"),
                               ("javascript:alert(1)", ""), ("file:///etc/passwd", ""), ("two words.com", ""), ("word", ""), ("https://", ""), ("data:text/html,x", "")):
            self.assertEqual(spaces.site(typed), address, typed)

    def test_time_is_kept_for_each_day(self):
        f, today = self.dir / "time.json", dt.date(2026, 12, 23)                  # a Wednesday
        spaces.add_time("a", 30, today, f)
        spaces.add_time("a", 5, today, f)
        spaces.add_time("a", 9, dt.date(2026, 12, 21), f)
        spaces.add_time("a", 7, dt.date(2026, 12, 20), f)                         # the Sunday before is another week
        spaces.add_time("b", 5000, today, f)
        self.assertEqual([m for _d, m in spaces.week("a", today, f)], [9, 0, 35, 0, 0, 0, 0])
        self.assertEqual(dict(spaces.week("b", today, f))[today], 1440)
        spaces.add_time("a", 1, today + dt.timedelta(days=100), f)
        self.assertEqual(spaces.read_time(f)["a"], {"2027-04-02": 1})             # old days are dropped
        f.write_text("[]")
        self.assertEqual(spaces.read_time(f), {})
        self.assertEqual([spaces.spoken(m) for m in (0, 59, 60, 135)], ["0 min", "59 min", "1 h", "2 h 15 min"])

    def test_what_is_open_survives_a_damaged_file(self):
        f = self.dir / "now.json"
        self.assertEqual(spaces.read_now(f)["open"], [])
        f.write_text(json.dumps({"open": ["x"], "current": "x", "timer": {"space": "x", "kind": "party", "until": 1, "minutes": 1}, "before": "no"}))
        self.assertEqual(spaces.read_now(f), {"open": ["x"], "current": "x", "timer": None, "before": None})

    def test_on_which_desktop_a_window_lies(self):
        at = lambda x, w, here: spaces.desk_of({"x": x, "width": w}, here, 1920)  # noqa: E731
        self.assertEqual([at(100, 800, 1), at(2020, 800, 1), at(-1820, 800, 1), at(-300, 800, 0), at(1700, 800, 0)], [2, 3, 1, 1, 2])

    def test_the_search_finds_them(self):
        s = self.store.new("study", "Algebra II")
        found = search.find("algebra", spaces=self.store.load())
        self.assertIn(("Algebra II", f"space-open {s.id}"), [(r.title, r.target) for r in found])


class StartPage(unittest.TestCase):
    def page(self, form="tray", **more):
        given = dict(variables=":root {}", sheet="", font="Quicksand", scheme="light", name="Sam", engine="DuckDuckGo", sites=[("https://a.b/", "A", "")], nonce="n0")
        return startpage.page(form, **(given | more))

    def test_what_comes_from_outside_stays_text(self):
        bad = '"><script>alert(1)</script>'
        html = self.page(name=bad, engine=bad, sites=[(f"https://a.b/{bad}", bad, "")], spaces=[("id", bad, "#fff")])
        self.assertEqual(html.count("<script"), 1)
        self.assertIn('<script nonce="n0">', html)
        self.assertIn("default-src 'none'", html)

    def test_which_sites_are_offered(self):
        marks = [{"url": "https://a.dz/one", "title": "One"}, {"url": "https://a.dz/two", "title": "Two"}, {"url": "javascript:alert(1)", "title": "x"}]
        seen = [("https://www.a.dz/three", "Three"), ("https://b.dz/", "B"), ("https://b.dz/more", "More")]
        self.assertEqual([t for _u, t in startpage.tiles(marks, seen)][:3], ["One", "Two", "b.dz"])
        self.assertNotIn("b.dz", [t for _u, t in startpage.tiles(marks, seen, private=True)])
        self.assertEqual(len(startpage.tiles([], [])), startpage.ROW)
        self.assertNotIn("Wikipedia", [t for _u, t in startpage.tiles([], [("https://en.wikipedia.org/wiki/X", "X")])])
        self.assertEqual(len(startpage.tiles([{"url": f"https://s{i}.dz/", "title": str(i)} for i in range(40)], [])), startpage.TILES)

    def test_a_private_window_says_so(self):
        self.assertIn("Nothing you do here is kept", self.page(private=True))
        self.assertNotIn("Sam", self.page(private=True))

    def test_every_template_has_its_own_first_page(self):
        sheet = (ROOT / "data/css/start.css").read_text()
        self.assertEqual(sheet.count("{"), sheet.count("}"))
        rules = {f["browser"]: sorted(re.findall(rf"\.f-{f['browser']} ([^{{}}]+\{{[^{{}}]*\}})", sheet)) for f in forms.FORMS.values()}
        self.assertEqual(len(rules), len(forms.FORMS))
        for form, own in rules.items():
            self.assertGreaterEqual(len(own), 6, form)
        self.assertEqual(len({str(r) for r in rules.values()}), len(rules))

    def test_text_can_be_read_whatever_picture_is_behind_it(self):
        """A sheet lets a tenth of the wallpaper through, the glass one a sixth: with the worst picture there is, black or white."""
        from ashref.core import looks
        for name in looks.LOOKS:
            for scheme in ("light", "dark"):
                t = theme.tokens(scheme, looks.LOOKS[name].accent, look=name)
                ground = [int(t["window"][i:i + 2], 16) for i in (1, 3, 5)]
                worst = 0 if scheme == "light" else 255
                seen = "#" + "".join(f"{round(c * 0.90 + worst * 0.10):02x}" for c in ground)
                self.assertGreaterEqual(theme.contrast(t["fg"], seen), 4.5, f"{name}, {scheme}")


if __name__ == "__main__":
    unittest.main()
