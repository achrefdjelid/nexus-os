import sys, gi
from ctypes import CDLL
CDLL("libgtk4-layer-shell.so.0")
gi.require_version("Gtk", "4.0"); gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk, Gtk4LayerShell as L, GLib, Gdk
layer, bg, kb = sys.argv[1], sys.argv[2], sys.argv[3]
app = Gtk.Application(application_id="org.ashrefos.Exp" + layer.capitalize())
def act(app):
    w = Gtk.Window(application=app, css_classes=["exp"])
    L.init_for_window(w); L.set_layer(w, {"top": L.Layer.TOP, "overlay": L.Layer.OVERLAY}[layer]); L.set_namespace(w, "exp")
    for e in (L.Edge.TOP, L.Edge.BOTTOM, L.Edge.LEFT, L.Edge.RIGHT): L.set_anchor(w, e, True)
    L.set_exclusive_zone(w, -1)
    L.set_keyboard_mode(w, {"none": L.KeyboardMode.NONE, "exclusive": L.KeyboardMode.EXCLUSIVE}[kb])
    css = Gtk.CssProvider(); css.load_from_string(f"window.exp {{ background: {bg}; }} .sq {{ background: #ff0000; min-width: 200px; min-height: 200px; }}")
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 900)
    w.set_child(Gtk.Box(css_classes=["sq"], halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER))
    w.present(); GLib.timeout_add(3500, app.quit)
app.connect("activate", act); app.run([])
