"""What 4.7.2 is about: scales, and memory that is given back."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ashref.core import sizes  # noqa: E402

try:
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk
    SCREEN = Gtk.init_check() and Gdk.Display.get_default() is not None
except (ImportError, ValueError):
    SCREEN = False


class Some(dict):
    def __missing__(self, key):
        return {"top.size": 40, "bar.size": 68, "side.show": "auto", "bar.layout": "studio", "top.show": "always", "bar.autohide": False, "bar.position": "bottom"}[key]

    def get(self, key):
        return self[key]


class Scales(unittest.TestCase):
    def test_one_scale_is_recommended_for_each_display(self):
        for name, w, h, mm, best in (("eDP-1", 2880, 1800, (302, 188), 2.0), ("eDP-1", 1920, 1200, (302, 188), 1.25), ("HDMI-A-1", 1920, 1080, (527, 296), 1.0),
                                     ("DP-1", 3840, 2160, (597, 336), 1.5), ("DP-2", 1920, 1080, (0, 0), 1.0)):
            offered = sizes.offers(name, w, h, mm, 1.0)
            self.assertEqual([s for s, r in offered if r], [best], (name, w, h))
            self.assertIn(1.0, [s for s, _r in offered])

    def test_the_scale_in_use_is_always_offered(self):
        self.assertIn(3.0, [s for s, _r in sizes.offers("eDP-1", 1280, 800, (0, 0), 3.0)])
        self.assertNotIn(3.0, [s for s, _r in sizes.offers("eDP-1", 1280, 800, (0, 0), 1.0)])

    def test_the_bars_leave_room_for_a_window_at_every_scale(self):
        for w, h in ((1280, 800), (1366, 768), (1920, 1080), (1920, 1200), (2560, 1600), (2880, 1800), (3840, 2160)):
            for s, _r in sizes.offers("eDP-1", w, h, (0, 0), 1.0):
                pw, ph = int(w / s), int(h / s)
                fw, fh = sizes.free(Some(), pw, ph)
                self.assertGreater(fw, 0.80 * pw, (w, h, s))
                self.assertGreater(fh, 0.70 * ph, (w, h, s))


@unittest.skipUnless(SCREEN, "needs a graphical session")
class GivenBack(unittest.TestCase):
    def test_a_part_that_is_thrown_away_is_freed(self):
        """A widget whose handlers know it is a ring that only ui.scrap cuts."""
        import gc
        from ashref.core import ui
        freed = []

        class Part(Gtk.Box):
            def __init__(self):
                super().__init__()
                self.key = Gtk.Button()
                self.key.connect("clicked", lambda *_: self.key)
                self.append(self.key)
                m = Gtk.EventControllerMotion()
                m.connect("enter", lambda *_: self.key)
                self.add_controller(m)
        row, loop = Gtk.Box(), GLib.MainLoop()
        for _ in range(5):
            part = Part()
            part.weak_ref(lambda: freed.append(1))
            row.append(part)
            ui.scrap(part)
            row.remove(part)
        del part
        GLib.timeout_add(3400, loop.quit)
        loop.run()
        gc.collect()
        self.assertEqual(len(freed), 5)

    def test_what_found_a_new_place_stays_whole(self):
        from ashref.core import ui
        old, new, key, loop = Gtk.Box(), Gtk.Window(), Gtk.Button(label="stay"), GLib.MainLoop()
        old.append(key)
        ui.scrap(old)
        old.remove(key)
        new.set_child(key)
        GLib.timeout_add(3000, loop.quit)
        loop.run()
        self.assertEqual(key.get_label(), "stay")
        self.assertIs(key.get_root(), new)


if __name__ == "__main__":
    unittest.main()
