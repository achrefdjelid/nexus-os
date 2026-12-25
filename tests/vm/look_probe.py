"""Runs on the test machine, in the template in use. `calculator`: does its content fit into its window? `switch`: a window with one switch
in its middle, to be tapped; how often it changed goes to /tmp/switch-probe."""
import sys

sys.path.insert(0, "/usr/lib/ashref")
from ashref.apps.calculator import Calculator  # noqa: E402
from ashref.core.ui import AshrefApp, Adw, GLib, Gtk, box  # noqa: E402


class Tap(AshrefApp):
    name = "Tap"
    size = (400, 300)

    def build(self):
        self.times = 0
        s = Gtk.Switch(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, vexpand=True)
        s.connect("notify::active", self.turned)
        self.turned()
        return self.window(box(s, vertical=True), Adw.HeaderBar())

    def turned(self, *_):
        with open("/tmp/switch-probe", "w") as f:
            f.write(str(self.times))
        self.times += 1


def look(app):
    w = app.get_active_window()
    needs, has = w.get_child().measure(Gtk.Orientation.VERTICAL, w.get_width())[0], w.get_height()
    print(needs, has, needs <= has, flush=True)
    app.quit()


if sys.argv[1] == "switch":
    Tap().run([])
else:
    c = Calculator()
    GLib.timeout_add(1500, look, c)
    c.run([])
