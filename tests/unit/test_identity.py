"""Unit tests for what version 4.0 brought: templates that are built differently, icons that can be moved and renamed, smooth
scrolling, the progress of an update, everyday changes without a password, and how Brave is started.

python3 -m unittest discover -s tests/unit"""
import configparser
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, os.environ.get("ASHREF_CODE") or str(ROOT / "src"))
from ashref.core import config, fileops, fonts, forms, gauges, looks, places, scroll, updates  # noqa: E402

SOURCE = (ROOT / "src/ashref").is_dir()
HERE = "needs the source tree"


class Temp(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)


class Forms(unittest.TestCase):
    def test_every_template_says_how_it_is_built(self):
        self.assertEqual(set(forms.FORMS), set(looks.LOOKS))
        for name, form in forms.FORMS.items():
            self.assertLessEqual(set(form), set(forms.PLAIN), name)

    def test_no_two_templates_share_a_way_to_go_about(self):
        for part in ("nav", "menu", "quick", "clock", "gauge", "hub", "browser"):
            used = [(forms.PLAIN | f)[part] for f in forms.FORMS.values()]
            self.assertEqual(len(set(used)), len(used), part)

    def test_the_colours_of_charts_and_spaces_can_be_seen(self):
        from ashref.core import theme
        for name, look in looks.LOOKS.items():
            for scheme, least in (("light", 1.6), ("dark", 2.0)):
                got = theme.series({"appearance.template": name, "appearance.scheme": scheme, "appearance.accent": look.accent})
                ground = theme.tokens(scheme, look.accent, look=name)["window"]
                self.assertEqual(len(set(got)), 5, f"{name}, {scheme}")
                for color in got:
                    self.assertGreaterEqual(theme.contrast(color, ground), least, f"{name}, {scheme}: {color}")

    def test_no_template_repaints_the_writing_on_the_chosen_row(self):
        """A rule for the rows of one arrangement is stronger than the shared one for the chosen row: it must say that colour again."""
        for sheet in [*(ROOT / "data/css/looks").glob("*.css"), ROOT / "data/css/forms.css"]:
            text = sheet.read_text()
            for form in re.findall(r"^(\.nav-[a-z]+) \.set-rail > row \{[^}]*(?<![-\w])color:", text, re.M):
                self.assertRegex(text, re.escape(form) + r" \.set-rail > row:selected \{[^}]*color: var\(--nx-pick-ink\)", sheet.name)

    def test_every_gauge_can_be_drawn(self):
        import cairo
        for name, form in forms.FORMS.items():
            kind = (forms.PLAIN | form)["gauge"]
            for at in (-1, 0, 0.004, 0.5, 1, 7):
                s = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 80)
                gauges.gauge(kind, cairo.Context(s), 200, 80, at, (1, 1, 1), (0.2, 0.5, 0.9), (0.5, 0.2, 0.9))
                self.assertTrue(any(s.get_data()), f"{name}: nothing was drawn at {at}")

    def test_every_graph_can_be_drawn(self):
        import cairo
        for name, form in forms.FORMS.items():
            s = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 60)
            rows = (([0.0] * 59 + [120.0], (0.2, 0.5, 0.9)), ([40.0] * 60, (0.5, 0.2, 0.9)))
            gauges.graph((forms.PLAIN | form)["graph"], cairo.Context(s), 200, 60, rows, (1, 1, 1))
            self.assertTrue(any(s.get_data()), name)

    @unittest.skipUnless(SOURCE, HERE)
    def test_every_template_has_its_own_icons_for_the_same_things(self):
        sets = {n: {str(p.relative_to(ROOT / "data/icons" / look.icons)) for p in (ROOT / "data/icons" / look.icons).rglob("*.svg")}
                for n, look in looks.LOOKS.items() if n != "ashref"}
        first = next(iter(sets.values()))
        self.assertGreater(len(first), 40)
        for name, have in sets.items():
            self.assertEqual(have, first, name)
        files = [f"apps/org.ashrefos.{a}.svg" for a in ("Files", "Store", "Settings")]
        for f in files:
            drawn = {(ROOT / "data/icons" / look.icons / "scalable" / f).read_bytes() for n, look in looks.LOOKS.items() if n != "ashref"}
            self.assertEqual(len(drawn), len(sets), f)

    @unittest.skipUnless(SOURCE, HERE)
    def test_the_sheets_know_the_forms(self):
        """A form that a template uses has rules somewhere, or it is the plain one."""
        for name, form in forms.FORMS.items():
            if name == "ashref":
                continue
            sheet = (ROOT / f"data/css/looks/{name}.css").read_text()
            self.assertIn("how it is built", sheet, name)

    @unittest.skipUnless(SOURCE, HERE)
    def test_a_template_does_not_wipe_out_what_shows_that_something_is_chosen(self):
        """`background:` on a key in a template's sheet also takes away the fill its chosen state has in the common sheets."""
        def rules(text):
            for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", text, flags=re.S)):
                for s in sel.split(","):
                    yield " ".join(s.split()), body
        states = (":checked", ":selected", ".on", ".active")
        common = [r for f in ("shell.css", "apps.css", "forms.css") for r in rules((ROOT / "data/css" / f).read_text())]
        filled = {s for s, body in common if s.endswith(states) and re.search(r"background(-image|-color)?:", body)}
        for f in sorted((ROOT / "data/css/looks").glob("*.css")):
            own = list(rules(f.read_text()))
            for s, body in own:
                if re.search(r"background:", body):
                    for state in states:
                        if s + state in filled:
                            self.assertTrue(any(o == s + state and "background" in b for o, b in own), f"{f.name}: {s} hides the fill of {s}{state}")

    def test_one_typeface(self):
        self.assertEqual(fonts.FACES[0][2], "Quicksand")
        self.assertNotIn("appearance.typeface", looks.KEYS)
        for look in looks.LOOKS.values():
            self.assertNotIn("appearance.typeface", look.start)


class Places(unittest.TestCase):
    def test_icons_follow_each_other_until_one_is_moved(self):
        self.assertEqual(places.arrange(["a", "b", "c"], {}, (4, 2)), {"a": (0, 0), "b": (0, 1), "c": (1, 0)})

    def test_a_moved_icon_stays_and_a_new_one_takes_a_free_cell(self):
        at = places.move(places.arrange(["a", "b"], {}, (4, 4)), ["a"], (2, 1), (4, 4))
        self.assertEqual(at, {"a": (2, 1), "b": (0, 1)})
        self.assertEqual(places.arrange(["a", "b", "new"], at, (4, 4)), {"a": (2, 1), "b": (0, 1), "new": (0, 0)})

    def test_an_icon_does_not_cover_another_or_leave_the_screen(self):
        now = places.arrange(["a", "b", "c"], {}, (3, 3))
        at = places.move(now, ["a"], (0, 1), (3, 3))
        self.assertEqual(len(set(at.values())), 3)
        x, y = places.move(now, ["c"], (90, 90), (3, 3))["c"]
        self.assertEqual((x, y), (2, 2))

    def test_a_smaller_screen_brings_them_back(self):
        self.assertEqual(places.arrange(["b", "a"], {"a": (9, 9)}, (3, 3)), {"a": (2, 2), "b": (0, 0)})
        self.assertEqual(places.arrange(["a"], {"a": (2, 1)}, (3, 3), {(2, 0), (2, 1), (2, 2)}), {"a": (1, 1)})
        full = places.arrange(list("abcdef"), {k: (9, 9) for k in "abcdef"}, (2, 2))
        self.assertEqual(len(set(full.values())), 6, "more icons than room still have a cell each")

    def test_cells_shrink_with_the_icons(self):
        small, medium, large = (places.SIZES[s][1] * places.height(s, 11) for s in ("small", "medium", "large"))
        self.assertLess(small, medium)
        self.assertLess(medium, large)

    def test_nonsense_in_the_settings_file_is_left_out(self):
        self.assertEqual(places.cells({"a": [1, 2], "b": [1], "c": "x", "d": [-1, 0], "e": [True, 1]}), {"a": (1, 2)})

    def test_the_settings_know_the_sizes(self):
        self.assertEqual(set(config.SCHEMA["desktop.icon_size"].choices), set(places.SIZES))


class Room(unittest.TestCase):
    OLD = {"x": 82, "y": 60, "width": 1190, "height": 660}
    NEW = {"x": 212, "y": 60, "width": 1060, "height": 660}

    def beside(self, *g):
        from ashref.shell.windows import beside
        return beside(dict(zip(("x", "y", "width", "height"), g)), self.OLD, self.NEW)

    def test_a_window_moves_from_under_a_wider_panel(self):
        self.assertEqual(self.beside(127, 62, 900, 600), (212, 62, 900, 600))
        self.assertEqual(self.beside(100, 62, 1100, 600), (212, 62, 1060, 600), "too wide for the room: it becomes narrower")

    def test_what_is_clear_or_was_put_outside_stays(self):
        self.assertIsNone(self.beside(300, 100, 600, 400))
        self.assertIsNone(self.beside(20, 100, 600, 400))
        self.assertIsNone(self.beside(900, 100, 600, 400))


class Launchers(Temp):
    def test_a_launcher_gets_another_name(self):
        f = self.dir / "x.desktop"
        f.write_text("[Desktop Entry]\nName=Old\nName[fr]=Vieux\nExec=true\n[Desktop Action a]\nName=Keep\n")
        os.chmod(f, 0o755)
        fileops.name_launcher(f, "  My \n game ")
        text = f.read_text()
        self.assertIn("Name=My game\nExec=true", text)
        self.assertNotIn("Vieux", text)
        self.assertIn("Name=Keep", text)
        self.assertEqual(f.stat().st_mode & 0o777, 0o755)

    def test_an_empty_name_is_refused(self):
        f = self.dir / "x.desktop"
        f.write_text("[Desktop Entry]\nName=Old\n")
        with self.assertRaises(ValueError):
            fileops.name_launcher(f, "  ")
        self.assertIn("Old", f.read_text())


class Scrolling(unittest.TestCase):
    def test_a_page_glides_to_its_goal_and_not_past_it(self):
        at, seen = 0.0, []
        for _ in range(60):
            at = scroll.approach(at, 100, 1 / 60)
            seen.append(at)
        self.assertEqual(seen, sorted(seen))
        self.assertTrue(99 < at <= 100)
        self.assertLess(seen[0], 40, "the first picture must not jump")

    def test_the_pace_does_not_depend_on_the_display(self):
        fast = slow = 0.0
        for _ in range(12):
            fast = scroll.approach(fast, 100, 1 / 120)
        for _ in range(6):
            slow = scroll.approach(slow, 100, 1 / 60)
        self.assertAlmostEqual(fast, slow, 6)

    def test_a_notch_never_skips_a_page(self):
        for page in (0, 20, 200, 900, 2000):
            self.assertGreater(scroll.step(page), 0)
            self.assertTrue(page == 0 or scroll.step(page) <= page)
        self.assertFalse(math.isnan(scroll.step(0)))


class Progress(Temp):
    def test_apt_reports_become_one_bar(self):
        self.assertEqual(updates.measure("dlstatus:1:50.0:Retrieving"), {"stage": "download", "part": 50.0, "percent": 30.0})
        self.assertEqual(updates.measure("pmstatus:ashref-desktop:50.0:Installing: x"), {"stage": "install", "part": 50.0, "percent": 80.0})
        self.assertEqual(updates.measure("pmstatus:x:100:done")["percent"], 100.0)
        for other in ("", "pmerror:x:50:broken", "pmconffile:/etc/x:1:a", "dlstatus:1:abc:x", "dlstatus:1"):
            self.assertIsNone(updates.measure(other), other)

    def test_the_bar_never_goes_back(self):
        f, seen = self.dir / updates.STATE / updates.PROGRESS, []
        f.parent.mkdir(parents=True)

        def lines():
            for part in (10, 60, 20, 100):
                yield f"dlstatus:1:{part}:x\n"
                seen.append(json.loads(f.read_text())["percent"])
        updates.follow(lines(), f)
        self.assertEqual(seen, [6.0, 36.0, 36.0, 60.0])
        self.assertEqual(updates.progress(self.dir)["percent"], 60.0)
        f.write_text("[broken")
        self.assertIsNone(updates.progress(self.dir))
        f.unlink()
        self.assertIsNone(updates.progress(self.dir))


class Quiet(unittest.TestCase):
    def test_nothing_locks_or_sleeps_by_itself(self):
        for key in ("power.lock_after", "power.suspend_after"):
            self.assertEqual(config.SCHEMA[key].default, 0, key)
        self.assertFalse(config.SCHEMA["power.lock_on_sleep"].default)
        self.assertFalse(config.SCHEMA["bar.tips"].default)


@unittest.skipUnless(SOURCE, HERE)
class Everyday(Temp):
    RULE = ROOT / "packaging/desktop/polkit/40-ashref-everyday.rules"

    def ask(self, action, **who):
        """What the rule answers, asked in a JavaScript engine."""
        who = {"local": True, "active": True, "sudo": True} | who
        script = ("let rule; const polkit = {addRule: f => { rule = f; }, Result: {YES: 'yes', AUTH_ADMIN_KEEP: 'ask'}};\n" + self.RULE.read_text() +
                  f"\nconst subject = {{local: {json.dumps(who['local'])}, active: {json.dumps(who['active'])}, isInGroup: g => g === 'sudo' && {json.dumps(who['sudo'])}}};\n"
                  f"print(String(rule({{id: {json.dumps(action)}}}, subject)));\n")
        f = self.dir / "rule.js"
        f.write_text(script)
        return subprocess.run(["gjs", str(f)], capture_output=True, text=True, timeout=20).stdout.strip()

    if shutil.which("gjs") or not os.environ.get("ASHREF_IN_IMAGE"):      # the image has no JavaScript engine of its own
        test_everyday_things_need_no_password_and_the_rest_does = unittest.skipUnless(shutil.which("gjs"), "needs gjs")(lambda self: self.everyday())
        test_only_for_an_administrator_who_sits_at_the_computer = unittest.skipUnless(shutil.which("gjs"), "needs gjs")(lambda self: self.administrator())

    def everyday(self):
        self.assertEqual(self.ask("org.ashrefos.system.install-update"), "yes")
        self.assertEqual(self.ask("org.freedesktop.packagekit.package-install"), "yes")
        for action in ("org.ashrefos.system.users", "org.freedesktop.policykit.exec", "org.freedesktop.packagekit.package-install-untrusted",
                       "org.freedesktop.udisks2.modify-device-system", "org.freedesktop.systemd1.manage-units", "org.ashrefos.system.ask-less"):
            self.assertEqual(self.ask(action), "undefined", action)

    def administrator(self):
        for who in ({"local": False}, {"active": False}, {"sudo": False}):
            self.assertEqual(self.ask("org.ashrefos.system.install-update", **who), "undefined", who)

    def test_the_actions_exist(self):
        policy = (ROOT / "packaging/desktop/polkit/org.ashrefos.system.policy").read_text()
        for action in re.findall(r'"(org\.ashrefos\.system\.[a-z-]+)"', self.RULE.read_text()):
            self.assertIn(f'<action id="{action}">', policy)


@unittest.skipUnless(SOURCE, HERE)
class Brave(Temp):
    def options(self, driver="", **env):
        sys_ = self.dir / "sys"
        shutil.rmtree(sys_, ignore_errors=True)
        if driver:
            (sys_ / "drivers" / driver).mkdir(parents=True)
            (sys_ / "class/drm/card0/device").mkdir(parents=True)
            (sys_ / "class/drm/card0/device/driver").symlink_to(sys_ / "drivers" / driver)
        clean = {"PATH": "/usr/bin:/bin", "HOME": str(self.dir), "XDG_STATE_HOME": str(self.dir / "state"), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent", "ASHREF_SHOW": "1", "ASHREF_SYS": str(sys_)}
        return subprocess.run(["sh", str(ROOT / "packaging/desktop/misc/brave"), "https://example.org"], env=clean | env, capture_output=True, text=True, timeout=20).stdout

    def test_it_draws_on_the_card_only_with_a_known_driver(self):
        self.assertIn("--enable-gpu-rasterization", self.options("amdgpu"))
        self.assertNotIn("--enable-gpu-rasterization", self.options("nouveau"))
        self.assertNotIn("--enable-gpu-rasterization", self.options())
        self.assertNotIn("--enable-gpu-rasterization", self.options("i915", ASHREF_SAFE_GRAPHICS="1"))

    def test_the_address_stays_last_and_the_display_is_used_directly(self):
        out = self.options(WAYLAND_DISPLAY="wayland-1")
        self.assertTrue(out.strip().endswith("https://example.org"), out)
        self.assertIn("--ozone-platform=wayland", out)

    def test_no_password_for_a_locked_keyring_and_it_stays_so(self):
        self.assertIn("--password-store=basic", self.options())
        self.assertIn("--password-store=basic", self.options())
        self.assertTrue((self.dir / "state/ashref/brave-own-store").exists())

    def test_copies_of_its_menu_entry_use_it_too(self):
        """An icon copied to the desktop and the web applications Brave installs name the program itself."""
        from unittest import mock

        from ashref.core import guard
        with mock.patch.object(guard.os, "access", return_value=True):
            self.assertEqual(guard.started_our_way(["/usr/bin/brave-browser-stable", "--app-id=abc"]), ["/usr/lib/ashref/brave", "--app-id=abc"])
            self.assertEqual(guard.started_our_way(["/opt/brave.com/brave/brave-browser", "https://a.b"]), ["/usr/lib/ashref/brave", "https://a.b"])
            for other in (["/usr/bin/gimp", "brave-browser"], ["brave-browser"], []):
                self.assertEqual(guard.started_our_way(other), other)
        with mock.patch.object(guard.os, "access", return_value=False):       # without the starter nothing changes
            self.assertEqual(guard.started_our_way(["/usr/bin/brave-browser"]), ["/usr/bin/brave-browser"])

    def test_the_menu_entries_use_it(self):
        found = list((ROOT / "packaging/desktop/overrides").glob("*.desktop"))
        self.assertTrue(found)
        for f in found:
            c = configparser.ConfigParser(interpolation=None, strict=False)
            c.optionxform = str
            c.read(f)
            self.assertTrue(c["Desktop Entry"]["Exec"].startswith("/usr/lib/ashref/brave"), f.name)


class IconSets(unittest.TestCase):
    """What Settings, Icons calls "Ashref OS" shows the same pictures in every template."""
    def test_the_icons_of_the_system_are_there_in_every_template(self):
        root = ROOT / "data/icons"
        ours = {p.name: p.read_bytes() for p in (root / "Ashref-apps/scalable/apps").glob("*.svg")}
        self.assertGreater(len(ours), 20)
        for other in root.glob("Ashref-apps-*"):
            self.assertEqual({p.name: p.read_bytes() for p in (other / "scalable/apps").glob("*.svg")}, ours, other.name)


class Columns(unittest.TestCase):
    def test_cards_never_stand_one_below_the_other_where_two_fit(self):
        try:
            from ashref.core.gallery import columns
        except (ImportError, ValueError) as e:
            self.skipTest(str(e))
        for count in range(2, 40):
            for width in range(520, 2600, 60):
                self.assertGreaterEqual(columns(count, width, 250, 14), 2, (count, width))

if __name__ == "__main__":
    unittest.main()
