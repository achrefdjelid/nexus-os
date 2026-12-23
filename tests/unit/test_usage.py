"""The count of minutes at the computer."""
import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.environ.get("ASHREF_CODE") or str(Path(__file__).resolve().parents[2] / "src"))
from ashref.core import usage  # noqa: E402


class Usage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "deep/usage.json"
        self.day = dt.date(2026, 12, 23)          # a Wednesday

    def test_minutes_add_up_per_day(self):
        self.assertEqual(usage.add(1, self.day, self.file), 1)
        self.assertEqual(usage.add(2, self.day, self.file), 3)
        usage.add(5, self.day - dt.timedelta(days=1), self.file)
        self.assertEqual(usage.read(self.file), {"2026-12-22": 5, "2026-12-23": 3})

    def test_a_day_has_at_most_its_own_minutes(self):
        self.assertEqual(usage.add(5000, self.day, self.file), 1440)

    def test_old_days_are_dropped(self):
        usage.add(9, self.day - dt.timedelta(days=usage.KEEP + 1), self.file)
        usage.add(1, self.day, self.file)
        self.assertEqual(list(usage.read(self.file)), ["2026-12-23"])

    def test_weeks_run_from_monday_to_sunday(self):
        usage.add(30, self.day, self.file)
        usage.add(10, self.day - dt.timedelta(days=7), self.file)
        now, last = usage.week(self.day, path=self.file), usage.week(self.day, 1, self.file)
        self.assertEqual((now[0][0].weekday(), len(now), [m for _d, m in now]), (0, 7, [0, 0, 30, 0, 0, 0, 0]))
        self.assertEqual([m for _d, m in last], [0, 0, 10, 0, 0, 0, 0])

    def test_a_damaged_file_counts_as_empty(self):
        self.file.parent.mkdir()
        for bad in ("", "[1]", "{\"x\": 1}", "{\"2026-12-23\": \"y\"}", "null"):
            self.file.write_text(bad)
            self.assertEqual(usage.read(self.file), {}, bad)
        self.assertEqual(usage.add(1, self.day, self.file), 1)

    def test_clear(self):
        usage.add(1, self.day, self.file)
        usage.clear(self.file)
        usage.clear(self.file)
        self.assertEqual(usage.read(self.file), {})


if __name__ == "__main__":
    unittest.main()
