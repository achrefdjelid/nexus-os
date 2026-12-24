"""The weather when something goes wrong, and which widgets have room: the parts without windows."""
import datetime as dt
import http.client
import io
import json
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

try:
    from ashref.core import weather
    WHY = ""
except (ImportError, ValueError, OSError) as e:
    WHY = str(e)
try:
    from ashref.apps import weather as app
    from ashref.shell import weather as bar
    GTK = ""
except (ImportError, ValueError, OSError) as e:
    GTK = str(e)
try:
    from ashref.shell import desktop
    LAYER = ""
except (ImportError, ValueError, OSError) as e:             # needs the layer shell
    LAYER = str(e)

ORAN, ALGIERS = {"name": "Oran", "lat": 35.7, "lon": -0.63}, {"name": "Algiers", "lat": 36.75, "lon": 3.06}


def answer(place, age=0, unit="celsius", offset=3600):
    return {"place": place, "unit": unit, "time": time.time() - age, "offset": offset}


@unittest.skipIf(WHY, WHY)
class Asking(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.file = Path(d.name) / "weather.json"
        p = mock.patch.object(weather, "FILE", self.file)
        p.start()
        self.addCleanup(p.stop)

    def test_an_answer_that_breaks_off_leaves_the_kept_one(self):
        old = answer(ORAN, 2400)
        self.file.write_text(json.dumps(old))
        for wrong in (http.client.IncompleteRead(b""), http.client.BadStatusLine("x"), OSError("away")):
            with mock.patch("urllib.request.urlopen", side_effect=wrong):
                self.assertEqual(weather.get(ORAN), old)
                self.assertRaises(weather.NoAnswer, weather.get, ALGIERS)

    def test_a_refusal_does_not_blame_the_network(self):
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.HTTPError("https://x", 429, "Too many", {}, io.BytesIO(b"{}"))), self.assertRaises(weather.NoAnswer) as c:
            weather.ask(ORAN)
        self.assertNotIn("online", str(c.exception))

    def test_an_old_answer_says_nothing(self):
        self.assertEqual([weather.says_something(answer(ORAN, age)) for age in (0, weather.OLD - 60, weather.OLD + 60, -600)], [True, True, False, False])

    def test_today_is_the_day_of_the_town(self):
        asked = dt.datetime(2026, 12, 23, 13, tzinfo=dt.timezone.utc).timestamp()
        here = weather.its_day({"time": asked, "offset": 13 * 3600})
        self.assertEqual([weather.day_name(d, here) for d in ("2026-12-24", "2026-12-25")], ["Today", "Tomorrow"])
        self.assertEqual(weather.its_day({"time": asked, "offset": -14 * 3600}), dt.date(2026, 12, 22))


@unittest.skipIf(WHY or GTK, WHY or GTK)
class Failing(unittest.TestCase):
    def fail(self, found, new):
        me = mock.Mock(asked=0, found=found)
        me.settings.get.side_effect = {"weather.place": ORAN, "weather.unit": "celsius"}.get
        with mock.patch.object(app, "run_async") as run:
            app.Weather.load(me, new)
        run.call_args[0][2](weather.NoAnswer("no"))
        return me.pages.set_visible_child_name.call_args[0][0], me.toast.called, me.found

    def test_the_sheet_stays_only_while_it_says_something(self):
        young, old = answer(ORAN, 3600), answer(ORAN, weather.OLD + 60)
        self.assertEqual(self.fail(young, True), ("sheet", True, young))
        self.assertEqual(self.fail(young, False), ("sheet", False, young))
        self.assertEqual(self.fail(old, False), ("trouble", False, None))

    def test_another_town_is_asked_for_after_a_failure(self):
        chosen = {"weather.place": ORAN, "weather.unit": "celsius"}
        shell = mock.Mock()
        shell.settings.get.side_effect = chosen.get
        with mock.patch.object(bar, "run_async") as run, mock.patch.object(bar.GLib, "timeout_add_seconds"), mock.patch.object(bar.weather, "kept", return_value=None):
            w = bar.Weather(shell)
            w.look()
            chosen["weather.place"] = ALGIERS
            w.now = new = answer(ALGIERS)
            run.call_args[0][2](weather.NoAnswer("no"))
            self.assertEqual((run.call_count, w.asking, w.now), (2, True, new))
            run.call_args[0][2](weather.NoAnswer("no"))      # the same town: not again and again
            self.assertEqual((run.call_count, w.asking, w.now), (2, False, None))


class Pane:
    """A widget that is so high, as GTK measures it: nothing while it is hidden."""
    def __init__(self, tall):
        self.tall, self.seen, self.next = tall, True, None

    def measure(self, *_):
        return (0, self.tall if self.seen else 0, -1, -1)

    def get_visible(self):
        return self.seen

    def set_visible(self, on):
        self.seen = on

    def get_next_sibling(self):
        return self.next


@unittest.skipIf(LAYER, LAYER)
class Room(unittest.TestCase):
    def test_widgets_come_back_and_keep_clear_of_the_taskbar(self):
        panes = [Pane(200), Pane(200), Pane(200)]            # 624 with the gaps between them
        panes[0].next, panes[1].next = panes[1], panes[2]
        chosen, size = {"desktop.widgets": ["clock", "storage", "calendar"], "bar.layout": "taskbar"}, SimpleNamespace(height=768)
        margin = SimpleNamespace(bottom=68)
        me = mock.Mock()
        me.shell.settings.get.side_effect = chosen.get
        me.monitor.get_geometry.return_value = size
        me.widgets.get_first_child.return_value = panes[0]
        me.widgets.measure.return_value = (0, 300, -1, -1)
        me.widgets.get_spacing.return_value = 12
        me.widgets.get_margin_top.return_value = 16
        me.widgets.get_margin_start.return_value = me.widgets.get_margin_end.return_value = 16
        me.widgets.get_margin_bottom.side_effect = lambda: margin.bottom

        def seen(height):
            size.height = height
            desktop.Desktop.leave_out(me)
            return [p.seen for p in panes]
        self.assertEqual(seen(16 + 624 + 68), [True] * 3)
        self.assertEqual(seen(16 + 624 + 67), [True, False, True])
        self.assertEqual(seen(1080), [True] * 3)


if __name__ == "__main__":
    unittest.main()
