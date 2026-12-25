"""Version 4.7.1: every defect that was confirmed for it has a test here that fails without its repair."""
from __future__ import annotations

import http.client
import json
import re
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "packaging/desktop/misc/brave").is_file()
if SOURCE:
    sys.path.insert(0, str(ROOT / "src"))
from ashref.core import motion, paths, share  # noqa: E402

CSS = ROOT / "data/css" if SOURCE else paths.SHARE / "css"


class Looks(unittest.TestCase):
    def test_nothing_in_a_switch_changes_its_size_while_it_is_pressed(self):
        """The drop of Liquid Glass did; GTK took that for a pull, and a tap did nothing."""
        for f in CSS.rglob("*.css"):
            for rule, body in re.findall(r"([^{}]+)\{([^{}]*)\}", f.read_text()):
                if "switch" in rule and ":active" in rule:
                    self.assertIsNone(re.search(r"(?<![a-z-])(min-width|min-height|margin|padding|border-width)", body), f"{f.name}: {rule.strip()}")

    def test_the_calculator_fits_its_window(self):
        body = re.search(r"\.calc-key \{([^}]*)\}", (CSS / "apps.css").read_text())[1]
        self.assertLessEqual(int(re.search(r"min-height: (\d+)px", body)[1]), 40)

    def test_what_goes_away_sets_off_gently_and_arrives(self):
        self.assertEqual((motion.leave(0), motion.leave(1)), (0, 1))
        self.assertLess(motion.leave(0.1), 0.05)
        steps = [motion.leave(i / 50) for i in range(51)]
        self.assertEqual(steps, sorted(steps))


@unittest.skipUnless(SOURCE, "needs the source tree")
class Pdf(unittest.TestCase):
    HOME = ROOT / "data/brave-pdf"

    def test_the_page_may_reach_nothing_but_the_file(self):
        m = json.loads((self.HOME / "manifest.json").read_text())
        rules = m["content_security_policy"]["extension_pages"]
        self.assertIn("default-src 'none'", rules)
        self.assertNotIn("eval", rules)                  # an old hole of PDF.js needs it
        self.assertNotRegex(rules, r"https?:|\*")
        self.assertEqual((m["permissions"], m["host_permissions"]), (["webNavigation"], ["file:///*"]))
        self.assertNotIn("web_accessible_resources", m)  # no website can open it

    def test_scripts_in_a_file_stay_off(self):
        ours = (self.HOME / "web/ours.js").read_text()
        self.assertIn('"enableScripting", false', ours)
        self.assertIn('"isEvalSupported", false', ours)

    def test_brave_gets_it_only_when_it_is_whole(self):
        run = lambda where: subprocess.run(["sh", str(ROOT / "packaging/desktop/misc/brave"), "a.pdf"], capture_output=True, text=True, timeout=20,  # noqa: E731
                                           env={"PATH": "/usr/bin:/bin", "HOME": self.t, "ASHREF_SHOW": "1", "ASHREF_PDF": where, "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent"}).stdout
        with tempfile.TemporaryDirectory() as self.t:
            self.assertNotIn("--load-extension", run(self.t))
            for f in ("web/viewer.js", "build/pdf.worker.js"):
                p = Path(self.t, f)
                p.parent.mkdir(exist_ok=True)
                p.touch()
            self.assertIn(f"--load-extension={self.t}", run(self.t))
            self.assertTrue(run(self.t).strip().endswith("a.pdf"))


@unittest.skipUnless(SOURCE, "needs the source tree")
class Gestures(unittest.TestCase):
    def test_three_fingers_down_do_one_thing(self):
        text = (ROOT / "src/ashref/core/wfconfig.py").read_text()
        self.assertEqual(text.count("swipe down 3"), 1)
        self.assertNotRegex(text, r'\["toggle"\] \+= " \| swipe down 3"')


if __name__ == "__main__":
    unittest.main()
