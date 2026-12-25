"""What keeps the desktop light and what the names on the tiles say."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ashref.core import config, recording, weather

try:
    from ashref.core import motion
    from ashref.core.gallery import Gallery  # noqa: F401
    WHY = ""
except (ImportError, ValueError) as e:
    WHY = str(e) or "no GTK"


class Location(unittest.TestCase):
    def test_the_town_of_the_internet_address(self):
        with mock.patch.object(weather, "_get", return_value={"city": "Oran", "region": "Oran", "country": "Algeria", "latitude": "35.69111", "longitude": "-0.64167"}):
            self.assertEqual(weather.here(), {"name": "Oran", "region": "Algeria", "lat": 35.69, "lon": -0.64})

    def test_an_answer_without_a_place(self):
        for bad in ({}, {"latitude": "nil", "longitude": "nil"}, {"latitude": "900", "longitude": "0"}):
            with mock.patch.object(weather, "_get", return_value=bad), self.assertRaises(weather.NoAnswer):
                weather.here()

    def test_nobody_is_asked_without_a_press(self):
        with mock.patch.object(weather, "_get") as asked:
            weather.places("O")
            asked.assert_not_called()


class Pace(unittest.TestCase):
    def test_a_frame_that_came_too_early_waits_a_little(self):
        clock = mock.Mock(get_frame_time=lambda: 10_001_000)
        with mock.patch.object(motion.time, "sleep") as slept:
            self.assertEqual(motion.pace(clock, 10.0), 10.001)
            self.assertAlmostEqual(slept.call_args.args[0], 0.0025, 4)
            slept.reset_mock()
            motion.pace(clock, 9.995)                     # 200 pictures a second and slower ones do not wait
            motion.pace(clock, 0.0)
            slept.assert_not_called()


class Films(unittest.TestCase):
    def test_what_can_be_chosen_is_what_the_recorder_knows(self):
        self.assertEqual(config.SCHEMA["record.rate"].choices, recording.RATES)
        self.assertEqual(set(config.SCHEMA["record.quality"].choices), set(recording.QUALITY))
