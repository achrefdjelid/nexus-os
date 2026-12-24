"""What is carried must not cost the person anything: places on the desktop, applications on the bars, work of the Store that waits."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace as Fake
from unittest import mock

SRC = Path(__file__).resolve().parents[2] / "src/ashref"
try:
    from ashref.shell import icons, pins
    WHY = ""
except (ImportError, ValueError, OSError) as e:
    WHY = str(e)
try:
    from ashref.shell import side, taskbar
    NO_BARS = ""
except (ImportError, ValueError, OSError) as e:             # needs the layer shell
    NO_BARS = str(e)
try:
    from ashref.apps import store
    NO_STORE = ""
except (ImportError, ValueError, OSError) as e:             # needs PackageKit
    NO_STORE = str(e)


class Kept(dict):
    def set(self, key, value):
        self[key] = value


@unittest.skipIf(WHY, WHY)
class Desktop(unittest.TestCase):
    def field(self, now, primary=True, **more):
        kept = Kept({"desktop.icons": True, "desktop.places": {"a": [3, 1], "b": [4, 2]}} | more)
        f = Fake(settings=kept, now=now, cell=(96, 96), grid=lambda: (10, 6), closed=set, settle=lambda: None, get_root=lambda: Fake(primary=primary))
        f.remember = lambda places: icons.Field.remember(f, places)
        return f

    def test_places_of_icons_that_are_not_shown_stay(self):
        f = self.field({icons.TRASH_KEY: (0, 0)}, **{"desktop.icons": False})
        f.remember({icons.TRASH_KEY: (5, 5)})
        self.assertEqual(f.settings["desktop.places"], {"a": [3, 1], "b": [4, 2], icons.TRASH_KEY: [5, 5]})

    def test_only_the_main_desktop_with_its_files_expects_an_icon(self):
        for f in (self.field({}, primary=False), self.field({}, **{"desktop.icons": False})):
            icons.Field.expect(f, "x.desktop", 100, 100)
            self.assertEqual(f.settings["desktop.places"], {"a": [3, 1], "b": [4, 2]})
        f = self.field({"a": (3, 1), "b": (4, 2)})
        icons.Field.expect(f, "x.desktop", 100, 100)
        self.assertEqual(f.settings["desktop.places"], {"a": [3, 1], "b": [4, 2], "x.desktop": [1, 1]})

    def test_a_new_name_keeps_all_places(self):
        f = self.field({"a": (3, 1)})
        icons.Field.renamed(f, "a", "c")
        self.assertEqual(f.settings["desktop.places"], {"b": [4, 2], "c": [3, 1]})


class Entry:
    """An icon of 40 pixels on a bar."""
    def __init__(self, at):
        self.at, self.css = at, set()
        self.add_css_class, self.remove_css_class = self.css.add, self.css.discard

    def get_width(self):
        return 40

    def compute_bounds(self, _row):
        return True, Fake(get_x=lambda: self.at, get_y=lambda: 0, get_width=lambda: 40, get_height=lambda: 40)


@unittest.skipIf(WHY, WHY)
class Bars(unittest.TestCase):
    def landing(self, limit):
        have, taken = {"p1": Entry(0), "p2": Entry(60), "p3": Entry(120)}, []
        here = pins.Landing.__new__(pins.Landing)
        here.__dict__.update(upright=False, name="top", size=40, place=None, instead=None, row=mock.Mock(), limit=lambda: limit, entries=lambda: list(have.items()), take=lambda *a: taken.append(a),
                             surface=Fake(compute_point=lambda _row, p: (True, p)), gap=mock.Mock(), show_gap=lambda place, moving=False: setattr(here, "place", place))
        return here, have, taken

    def test_a_full_bar_takes_it_also_between_two_icons(self):
        for x, instead in ((52, "p2"), (900, "p3"), (10, "p1")):
            here, have, taken = self.landing(120)
            thing = pins.Carried("new", "bar")
            here.drop = Fake(get_value=lambda thing=thing: thing)
            self.assertTrue(here.dropped(None, thing, x, 5))
            self.assertEqual((thing.landed, taken), ("top", [("new", 0, instead)]))
            self.assertFalse(any(w.css for w in have.values()))

    def test_a_bar_with_room_makes_a_gap(self):
        here, _have, taken = self.landing(1000)
        thing = pins.Carried("new", "bar")
        here.drop = Fake(get_value=lambda: thing)
        self.assertTrue(here.dropped(None, thing, 52, 5))
        self.assertEqual(taken, [("new", 1, None)])

    def test_a_running_application_costs_no_kept_one_its_place(self):
        have, shown = ["p1", "p2", "p3"], ["p1", "p2", "p3", "running"]
        self.assertEqual(pins.among(have, shown, "new", 0, "running"), ["p1", "p2", "p3", "new"])
        self.assertEqual(pins.among(have, shown, "new", 0, "p2"), ["p1", "new", "p3"])
        self.assertEqual(pins.among(have, ["p1", "running", "p2", "p3"], "new", 2), ["p1", "new", "p2", "p3"])
        self.assertEqual(pins.among([], ["running"], "new", 0, "running"), ["new"])

    def test_bars_are_not_built_again_for_what_they_take_up_themselves(self):
        tree = ast.parse((SRC / "shell/main.py").read_text())
        value = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "BAR_IN_PLACE")
        self.assertLessEqual({"bar.labels", "top.apps", "side.places"}, set(value))


@unittest.skipIf(NO_BARS, NO_BARS)
class Panels(unittest.TestCase):
    def test_a_window_belongs_to_its_launcher(self):
        apps = {"brave-browser": "brave-browser.desktop", "code": "code.desktop", "code-url": "code.desktop"}
        find = lambda i: Fake(get_id=lambda: apps[k]) if (k := i.lower().removesuffix(".desktop")) in apps else None  # noqa: E731
        with mock.patch.object(side.ui, "find_app", find):
            for app, ident, yes in (("brave-browser", "brave-browser.desktop", True), ("Code-URL", "code.desktop", True), ("org.ashrefos.Files", "org.ashrefos.Files", True),
                                    ("code", "brave-browser.desktop", False), ("", "code.desktop", False), ("code", "", False), ("unknown", "other", False)):
                with self.subTest(app=app, ident=ident):
                    self.assertEqual(side.belongs(app, ident), yes)

    def test_a_bar_stays_in_view_while_something_is_carried(self):
        bar = Fake(auto=True, held=set(), room=60, hide_timer=1, glide=mock.Mock(), pointer=Fake(contains_pointer=lambda: False), shell=Fake(carrying=True, panels={}))
        taskbar.Taskbar.conceal(bar)
        bar.glide.assert_not_called()
        bar.shell.carrying = False
        taskbar.Taskbar.conceal(bar)
        bar.glide.assert_called_once_with(58)


@unittest.skipIf(NO_STORE, NO_STORE)
class Closing(unittest.TestCase):
    def setUp(self):
        self.window = mock.Mock()
        self.window.get_visible.return_value = False
        self.app = Fake(main=self.window, busy_with="Installing A", coming=set(), settings={"desktop.new_apps": True}, catalogue=Fake(by_pkg={}), log=mock.Mock())
        self.app.leave = lambda: store.Store.leave(self.app)

    def test_the_window_is_only_hidden_while_there_is_work(self):
        self.assertTrue(store.Store.closing(self.app))
        self.window.set_visible.assert_called_once_with(False)
        self.app.busy_with = None
        self.assertFalse(store.Store.closing(self.app))

    def test_it_ends_once_the_icon_is_on_the_desktop(self):
        self.app.busy_with, self.app.coming = None, {"a"}
        self.app.leave()
        self.window.destroy.assert_not_called()
        with mock.patch.object(store.launchers, "of_package", return_value=["info"]), mock.patch.object(store.launchers, "put") as put:
            store.Store.to_desktop(self.app, "a")
        put.assert_called_once_with("info")
        self.window.destroy.assert_called_once_with()

    def test_an_open_window_stays(self):
        self.app.busy_with = None
        self.window.get_visible.return_value = True
        self.app.leave()
        self.window.destroy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
