"""Unit tests for what version 2.1 brought: movement as settings, the typefaces, the Store's own words and the drawn icons."""
import configparser
import gzip
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE = Path(os.environ.get("ASHREF_CODE") or ROOT / "src")
sys.path.insert(0, str(CODE))
from ashref.core import catalogue, config, fonts, motion, wfconfig  # noqa: E402

KINDS = [k.split(".")[1] for k in config.SCHEMA if k.startswith("motion.") and k not in ("motion.on", "motion.speed", "motion.minimize_length")]
OFF = {"windows": "none", "minimize": "none"}


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def settings(self, **values):
        s = config.Settings(self.dir / "settings.json")
        if values:
            s.update({k.replace("__", "."): v for k, v in values.items()})
        return s


class Motion(Temp):
    def compositor(self, s) -> configparser.ConfigParser:
        c = configparser.ConfigParser(interpolation=None, strict=False)
        c.read_string(wfconfig.render(s, software=False))
        return c

    def test_one_switch_stops_everything(self):
        s = self.settings(motion__on=False)
        self.assertFalse([k for k in KINDS if motion.on(s, k)])
        self.assertIn("transition: none", motion.css(s))
        self.assertNotIn("animate", self.compositor(s)["core"]["plugins"].split())

    def test_every_kind_is_a_switch_of_its_own(self):
        self.assertGreater(len(KINDS), 10)
        for kind in KINDS:
            with self.subTest(kind=kind):
                s = self.settings(**{f"motion__{k}": config.SCHEMA[f"motion.{k}"].default for k in KINDS} |
                                  {f"motion__{kind}": OFF.get(kind, False)})
                self.assertFalse(motion.on(s, kind))
                self.assertEqual([k for k in KINDS if not motion.on(s, k)], [kind])

    def test_the_compositor_follows(self):
        s = self.settings(motion__windows="fade", motion__minimize="none")
        c = self.compositor(s)
        self.assertIn("toplevel", c["animate"]["fade_enabled_for"])
        self.assertEqual(c["animate"]["zoom_enabled_for"], "none")
        self.assertRegex(c["animate"]["duration"], r"^[01](ms)?\b")
        self.assertEqual(self.compositor(self.settings(motion__snap=False))["grid"]["type"], "none")

    def test_speed_changes_every_length(self):
        slow, fast = motion.ms(self.settings(motion__speed=1.7), 300), motion.ms(self.settings(motion__speed=0.6), 300)
        self.assertEqual((slow, fast), (510, 180))
        lengths = [int(n) for n in re.findall(r"(\d+)ms", motion.css(self.settings(motion__speed=1.0)))]
        half = [int(n) for n in re.findall(r"(\d+)ms", motion.css(self.settings(motion__speed=0.5)))]
        self.assertEqual(len(lengths), len(half))
        self.assertTrue(all(abs(a / 2 - b) <= 1 for a, b in zip(lengths, half)))

    def test_movements_start_and_arrive(self):
        for ease in (motion.ease_out, motion.ease_in_out):
            steps = [ease(i / 50) for i in range(51)]
            self.assertAlmostEqual(steps[0], 0), self.assertAlmostEqual(steps[-1], 1)
            self.assertEqual(steps, sorted(steps))


class Fonts(Temp):
    def test_choices_match_the_settings(self):
        self.assertEqual({k for k, _t, _f in fonts.FACES}, set(config.SCHEMA["appearance.typeface"].choices))
        self.assertEqual({k for k, _t, _w in fonts.WEIGHTS}, set(config.SCHEMA["appearance.font_weight"].choices))

    def test_the_standard_typeface(self):
        s = self.settings()
        self.assertEqual(fonts.name(s), "Quicksand Medium 11")
        self.assertIn('"Quicksand"', fonts.css(s))
        self.assertEqual(fonts.name(self.settings(appearance__typeface="roboto", appearance__font_weight="regular", appearance__font_size=13)), "Roboto 13")

    def test_letters_fit_the_pixels_only_where_pixels_are_few(self):
        s = self.settings()
        self.assertTrue(fonts.crisp(s, [1, 1]))
        self.assertFalse(fonts.crisp(s, [1, 1.5]))
        self.assertTrue(fonts.crisp(self.settings(appearance__font_sharp="sharp"), [2]))
        self.assertFalse(fonts.crisp(self.settings(appearance__font_sharp="smooth"), [1]))


class StoreWords(Temp):
    def store(self, words: str) -> catalogue.Catalogue:
        app = {"id": "x", "text": "", "group": "media", "icon": "a.png", "shots": [], "url": "", "licence": "", "by": "", "words": "", "users": 1, "part": "main"}
        with gzip.open(self.dir / "catalogue.json.gz", "wt") as f:
            json.dump({"apps": [app | {"pkg": "zed", "name": "Zed (GTK UI)", "summary": "A  player of films."}, app | {"pkg": "vlc", "name": "VLC media player", "summary": "Read things"}]}, f)
        (self.dir / "words.tsv").write_text(words)
        return catalogue.Catalogue(self.dir)

    def test_our_words_replace_and_come_first(self):
        c = self.store("# head\nvlc\tVLC\tPlays every video\nmissing\tNo\tNothing\n")
        self.assertEqual([a["pkg"] for a in c.apps], ["vlc", "zed"])
        self.assertEqual((c.apps[0]["name"], c.apps[0]["summary"]), ("VLC", "Plays every video"))
        self.assertEqual((c.apps[1]["name"], c.apps[1]["summary"]), ("Zed", "Player of films"))
        self.assertEqual([a["pkg"] for a in c.search("media player")], ["vlc"])      # the old name still finds it

    @unittest.skipUnless((ROOT / "data/store/words.tsv").exists() and (ROOT / "data/store/catalogue.json.gz").exists(), "only in the source tree")
    def test_the_real_words_are_well_formed(self):
        known = catalogue.Catalogue(ROOT / "data/store").by_pkg
        rows = [r.split("\t") for r in (ROOT / "data/store/words.tsv").read_text().splitlines() if not r.startswith("#")]
        self.assertGreater(len(rows), 150)
        self.assertEqual(len({r[0] for r in rows}), len(rows))
        for r in rows:
            self.assertEqual(len(r), 3, r)
            self.assertIn(r[0], known)
            self.assertLessEqual(len(r[2]), 60, r[0])


@unittest.skipUnless((ROOT / "data/icons").exists(), "only in the source tree")
class Icons(unittest.TestCase):
    def test_every_drawing_is_valid(self):
        files = list((ROOT / "data/icons").rglob("*.svg"))
        self.assertGreater(len(files), 60)
        for f in files:
            self.assertTrue(ET.parse(f).getroot().tag.endswith("svg"), f.name)

    def test_every_application_has_its_icon(self):
        have = {f.stem for f in (ROOT / "data/icons/hicolor").rglob("*.*")}
        for f in (ROOT / "packaging").rglob("org.ashrefos.*.desktop"):
            if m := re.search(r"^Icon=(org\.ashrefos\.\S+)", f.read_text(), re.M):
                self.assertIn(m[1], have, f.name)

    def test_the_theme_lists_its_folders(self):
        folder = ROOT / "data/icons/Ashref"
        c = configparser.ConfigParser(interpolation=None)
        c.read(folder / "index.theme")
        for d in c["Icon Theme"]["Directories"].split(","):
            self.assertTrue((folder / d).is_dir(), d)
            self.assertIn(d, c.sections())


if __name__ == "__main__":
    unittest.main()
