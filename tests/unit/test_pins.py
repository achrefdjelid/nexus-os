"""Applications on the bars and on the desktop: order, places, and which launchers may be taken away again."""
import tempfile
import unittest
from pathlib import Path

try:
    from ashref.core import launchers
    from ashref.shell import pins
    WHY = ""
except (ImportError, ValueError, OSError) as e:
    WHY = str(e)


@unittest.skipIf(WHY, WHY)
class Places(unittest.TestCase):
    def test_a_new_one_goes_where_it_was_let_go(self):
        self.assertEqual(pins.placed(["a", "b", "c"], "x", 1), ["a", "x", "b", "c"])
        self.assertEqual(pins.placed(["a", "b", "c"], "x", 99), ["a", "b", "c", "x"])

    def test_one_that_is_there_moves(self):
        self.assertEqual(pins.placed(["a", "b", "c"], "a", 2), ["b", "c", "a"])
        self.assertEqual(pins.placed(["a", "b", "c"], "c", 0), ["c", "a", "b"])

    def test_without_room_it_takes_the_place_of_another(self):
        self.assertEqual(pins.placed(["a", "b", "c"], "x", 0, "b"), ["a", "x", "c"])
        self.assertEqual(pins.placed(["a", "b", "c"], "c", 0, "a"), ["c", "b"])


class Info:
    def __init__(self, path):
        self.path = path

    def get_filename(self):
        return str(self.path)


@unittest.skipIf(WHY, WHY)
class Launchers(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = self.home / "org.example.App.desktop"
        self.app.write_text("#!/usr/bin/env xdg-open\n[Desktop Entry]\nName=App\nExec=app %U\n\n[Desktop Action new]\nName=New\nExec=app --new\n")
        self.desk = self.home / "Desktop"

    def test_it_comes_and_goes(self):
        target = launchers.put(Info(self.app), self.desk)
        self.assertTrue(target.stat().st_mode & 0o100)
        self.assertEqual(target.read_text().count(launchers.MARK), 1)
        self.assertLess(target.read_text().index(launchers.MARK), target.read_text().index("[Desktop Action"))
        self.assertEqual([p.name for p in self.desk.iterdir()], ["org.example.App.desktop"])
        self.assertEqual(launchers.take([self.app.name], self.desk), [self.app.name])
        self.assertEqual(list(self.desk.iterdir()), [])

    def test_what_the_person_put_there_stays(self):
        self.desk.mkdir()
        own = self.desk / self.app.name
        own.write_text("[Desktop Entry]\nName=Mine\nExec=app\n")
        launchers.put(Info(self.app), self.desk)
        self.assertIn("Mine", own.read_text())
        self.assertEqual(launchers.take([self.app.name], self.desk), [])
        self.assertTrue(own.exists())


if __name__ == "__main__":
    unittest.main()
