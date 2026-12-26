"""4.7.6: whole icons on every bar, pictures drawn whole, applications in Files, panels made ready."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ashref.core import guard, shaders
try:
    from gi.repository import Gio
    from ashref.core import openers
    WHY = "" if hasattr(Gio, "DesktopAppInfo") else "no menu entries here"
except (ImportError, ValueError) as e:
    WHY = str(e) or "no GIO"
try:
    from ashref.shell import taskbar
    NO_BARS = ""
except (ImportError, ValueError, OSError) as e:             # needs the layer shell
    NO_BARS = str(e) or "no layer shell"
ROOT = Path(__file__).resolve().parents[2]


class Whole(unittest.TestCase):
    def test_nothing_is_left_out_of_a_picture(self):
        self.assertEqual(shaders.whole(""), "occlusion")
        self.assertEqual(shaders.whole("mipmap,blit"), "mipmap:blit:occlusion")
        for enough in ("occlusion", "all", "clear:occlusion"):
            self.assertEqual(shaders.whole(enough), enough)

    def test_every_program_asks_for_it(self):
        with mock.patch.dict(os.environ, {"GSK_RENDERER": "cairo"}):
            os.environ.pop("GSK_GPU_DISABLE", None)
            shaders.use()
            self.assertEqual(os.environ["GSK_GPU_DISABLE"], "occlusion")


@unittest.skipIf(NO_BARS, NO_BARS)
class Crowded(unittest.TestCase):
    def test_icons_keep_their_size_while_there_is_room(self):
        self.assertEqual(taskbar.crowded(1000, 1000, 14, 49, 49), 49)
        self.assertEqual(taskbar.crowded(300, 1000, 0, 49, 49), 49)

    def test_it_settles_at_once_and_everything_fits(self):
        for n in range(1, 60):
            for room in (560, 730, 1182, 1900):
                length = lambda size: 150 + n * (size + 16)          # noqa: E731
                size = taskbar.crowded(length(49), room, n, 49, 49)
                self.assertEqual(size, taskbar.crowded(length(size), room, n, size, 49))          # no to and fro
                self.assertTrue(size == taskbar.SMALLEST or length(size) <= room, (n, room, size))

    def test_a_small_bar_keeps_its_small_icons(self):
        self.assertEqual(taskbar.crowded(5000, 100, 30, 20, 20), 20)


@unittest.skipIf(WHY, WHY)
class Applications(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def file(self, name, mode, text="[Desktop Entry]\nType=Application\nName=Code::Blocks IDE\nExec=true %F\nIcon=codeblocks\n"):
        p = Path(self.dir.name) / name
        p.write_text(text)
        p.chmod(mode)
        info = Gio.File.new_for_path(str(p)).query_info("standard::*", Gio.FileQueryInfoFlags.NONE, None)
        return p, info

    def test_an_application_shows_its_name_and_picture(self):
        p, info = self.file("codeblocks.desktop", 0o755)
        self.assertTrue(openers.application(info, str(p)))
        self.assertEqual(info.get_display_name(), "Code::Blocks IDE")
        self.assertEqual(info.get_icon().to_string(), "codeblocks")
        self.assertTrue(openers.application(info, str(p)))

    def test_any_other_file_stays_what_it_is(self):
        for name, mode in (("holiday.desktop", 0o644), ("open.desktop", 0o777), ("notes.txt", 0o755)):
            p, info = self.file(name, mode)
            self.assertFalse(openers.application(info, str(p)), name)
            self.assertEqual(info.get_display_name(), name)
        p, info = self.file("broken.desktop", 0o755, "nothing\n")
        self.assertFalse(openers.application(info, str(p)))
        self.assertFalse(openers.application(info, None))

    def test_a_copy_on_the_desktop_keeps_the_limits(self):
        p, _info = self.file("codeblocks.desktop", 0o755)
        own = Gio.DesktopAppInfo.new_from_filename(str(p))
        free, limited = {"privacy.apps": {}}, {"privacy.apps": {"codeblocks.desktop": {"internet": False}}}
        self.assertEqual(guard.command(free, own), ["true"])
        self.assertEqual(guard.command(limited, own), [guard.STARTER, "codeblocks.desktop", "--", "true"])


class First(unittest.TestCase):
    def test_the_desktop_comes_before_the_programs(self):
        text = (ROOT / "build/02-packages.sh").read_text()
        self.assertIn("system/session-.scope:Scope:400:", text)
        self.assertIn("user/session.slice:Slice:400:", text)
        self.assertNotIn("app.slice:Slice", text)
