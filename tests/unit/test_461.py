"""What came with 4.6.1: sizes that follow the display, programs that suit a file, types and icons for source code."""
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from ashref.core import sizes, wfconfig  # noqa: E402


def edid(w: int, h: int) -> bytes:
    b = bytearray(128)
    b[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    b[21], b[22], b[54] = w // 10, h // 10, 1
    b[54 + 12], b[54 + 13], b[54 + 14] = w & 255, h & 255, (w >> 8) << 4 | h >> 8
    return bytes(b)


class Sizes(unittest.TestCase):
    def test_displays_people_have(self):
        for name, w, h, mm, scale in (("eDP-1", 1920, 1080, (309, 174), 1.25), ("eDP-1", 1366, 768, (309, 174), 1.0), ("eDP-1", 2880, 1800, (302, 189), 2.0),
                                      ("HDMI-A-1", 1920, 1080, (527, 296), 1.0), ("DP-1", 3840, 2160, (597, 336), 1.5), ("HDMI-A-1", 3840, 2160, (1210, 680), 1.0),
                                      ("Virtual-1", 1920, 1080, (0, 0), 1.0)):
            self.assertEqual(sizes.suits(name, w, h, mm), scale, (name, w, h, mm))

    def test_the_size_is_read_from_the_display(self):
        self.assertEqual(sizes.millimetres(edid(309, 174)), (309, 174))
        self.assertEqual(sizes.millimetres(b"rubbish"), (0, 0))
        with tempfile.TemporaryDirectory() as tmp:
            for name, status in (("card1-eDP-1", "connected"), ("card1-DP-2", "disconnected")):
                at = Path(tmp) / name
                at.mkdir()
                (at / "status").write_text(status + "\n")
                (at / "modes").write_text("1920x1080\n1280x720\n")
                (at / "edid").write_bytes(edid(309, 174))
            found = sizes.connected(Path(tmp))
        self.assertEqual(found, [("eDP-1", 1920, 1080, (309, 174))])
        self.assertEqual(sizes.plan(found, {}), {"eDP-1": 1.25})
        self.assertEqual(sizes.plan(found, {"eDP-1": {"scale": 1.0}}), {})                   # a choice is kept

    def test_steps_stop_while_there_is_room_for_windows(self):
        self.assertEqual(sizes.step(1.0, 1, 1920, 1080), 1.1)
        self.assertEqual(sizes.step(1.75, 1, 1920, 1080), 1.75)
        self.assertEqual(sizes.step(0.75, -1, 1920, 1080), 0.75)


class Desktop(unittest.TestCase):
    def test_super_down_is_not_wayfires_own(self):
        text = Path(wfconfig.__file__).read_text()
        self.assertRegex(text, r'"ashref-steady": \{"restore"')
        self.assertNotRegex(text, r'"restore": "<super> KEY_DOWN \|')


class Displays(unittest.TestCase):
    def test_the_way_back_to_100_percent_passes_through_099(self):
        """GTK 4.18 takes the display for half its size otherwise (wfconfig.write)."""
        with tempfile.TemporaryDirectory() as tmp:
            from ashref.core.config import Settings
            s = Settings(Path(tmp) / "settings.json")
            s.set("display.outputs", {"eDP-1": {"scale": 1.0}})
            self.assertIn("[output:eDP-1]\nscale = 1.0", wfconfig.render(s))
            self.assertIn("[output:eDP-1]\nscale = 0.99", wfconfig.render(s, through=("eDP-1",)))
            s.set("display.outputs", {})
            s.set("display.size", {"eDP-1": 1.0})
            self.assertIn("[output:eDP-1]\nscale = 0.99", wfconfig.render(s, through=("eDP-1",)))

    def test_every_file_in_files_can_be_dragged_without_being_chosen_first(self):
        text = (ROOT / "src/ashref/apps/files.py").read_text()
        menu = text[text.index("def cell_menu"):text.index("def add_controllers")]
        self.assertIn("Gtk.DragSource", menu)
        self.assertIn("select_item", menu)

    def test_windows_are_held_to_the_sizes_their_programs_allow(self):
        text = (ROOT / "src/wayfire/steady.cpp").read_text()
        self.assertIn("get_min_size", text)
        self.assertIn("new_transaction_signal", text)


class Empty(unittest.TestCase):
    def test_a_new_file_is_what_its_name_says(self):
        try:
            from gi.repository import Gio
        except ImportError:
            self.skipTest("no GLib here")
        from ashref.core import openers
        with tempfile.TemporaryDirectory() as tmp:
            for name, kind in (("main.c", "text/x-csrc"), ("style.css", "text/css"), ("page.html", "text/html"), ("nothing", "text/plain")):
                (Path(tmp) / name).touch()
                self.assertEqual(openers.type_of(Gio.File.new_for_path(f"{tmp}/{name}")), kind)


class Languages(unittest.TestCase):
    def test_every_language_has_a_type_and_an_icon_in_every_template(self):
        listed = set(re.findall(r"^(text/x-[^=]+|text/css|application/[^=]+)=", (ROOT / "packaging/desktop/misc/mimeapps.list").read_text(), re.M))
        self.assertLessEqual({"text/x-csrc", "text/x-python", "text/css"}, listed)
        for theme in sorted((ROOT / "data/icons").glob("Ashref-*")):
            if not (theme / "scalable/mimetypes").is_dir():
                continue
            there = {p.stem for p in (theme / "scalable/mimetypes").glob("*.svg")}
            for kind in ("text-x-csrc", "text-x-c++src", "text-x-python", "text-css", "text-html", "text-x-java", "text-rust", "text-x-go"):
                self.assertIn(kind, there, theme.name)

    def test_the_list_of_types_can_be_read(self):
        root = ET.parse(ROOT / "packaging/desktop/misc/ashref-languages.xml").getroot()
        self.assertGreater(len(root), 5)


if __name__ == "__main__":
    unittest.main()
