"""System tray: a StatusNotifierWatcher and host, the protocol used by current Linux applications."""
from __future__ import annotations

import logging

from ..core.ui import Gdk, Gio, GLib, GObject, Gtk

log = logging.getLogger("ashref.tray")
ITEM = "org.kde.StatusNotifierItem"
WATCHER_XML = """<node><interface name="org.kde.StatusNotifierWatcher">
  <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
  <method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
  <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
  <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
  <property name="ProtocolVersion" type="i" access="read"/>
  <signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
  <signal name="StatusNotifierItemUnregistered"><arg type="s"/></signal>
  <signal name="StatusNotifierHostRegistered"/>
</interface></node>"""


class Item:
    def __init__(self, bus, name: str, path: str, changed):
        self.bus, self.name, self.path, self.changed = bus, name, path, changed
        self.props: dict = {}
        self.sub = bus.signal_subscribe(name, ITEM, None, path, None, 0, lambda *_: self.load())
        self.load()

    def load(self):
        def done(bus, res):
            try:
                self.props = bus.call_finish(res).unpack()[0]
                self.changed()
            except GLib.Error as e:
                log.info("tray item %s: %s", self.name, e.message)
        self.bus.call(self.name, self.path, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (ITEM,)),
                      GLib.VariantType("(a{sv})"), 0, 3000, None, done)

    def close(self):
        self.bus.signal_unsubscribe(self.sub)

    @property
    def title(self):
        return self.props.get("Title") or self.props.get("Id") or self.name

    def image(self) -> Gtk.Image:
        name = self.props.get("IconName")
        if name:
            return Gtk.Image.new_from_file(name) if name.startswith("/") else Gtk.Image.new_from_icon_name(name)
        maps = [m for m in self.props.get("IconPixmap") or [] if m[0] > 0 and m[1] > 0 and len(m[2]) == m[0] * m[1] * 4]
        if maps:
            w, h, data = min(maps, key=lambda m: abs(m[0] - 22))
            return Gtk.Image.new_from_paintable(Gdk.MemoryTexture.new(w, h, Gdk.MemoryFormat.A8R8G8B8, GLib.Bytes.new(bytes(data)), w * 4))
        return Gtk.Image.new_from_icon_name("application-x-executable-symbolic")

    def send(self, method: str, x=0, y=0):
        self.bus.call(self.name, self.path, ITEM, method, GLib.Variant("(ii)", (x, y)), None, 0, 3000, None, None)


class Menu:
    """Shows a com.canonical.dbusmenu menu as a GTK popover."""
    def __init__(self, item: Item, parent: Gtk.Widget):
        self.item, self.parent, self.path = item, parent, item.props.get("Menu")
        item.bus.call(item.name, self.path, "com.canonical.dbusmenu", "GetLayout", GLib.Variant("(iias)", (0, -1, [])),
                      None, 0, 3000, None, self.loaded)

    def loaded(self, bus, res):
        try:
            root = bus.call_finish(res).unpack()[1]
        except GLib.Error as e:
            log.info("tray menu: %s", e.message)
            return
        group = Gio.SimpleActionGroup()
        pop = Gtk.PopoverMenu.new_from_model(self.build(root, group))
        pop.insert_action_group("tray", group)
        pop.set_parent(self.parent)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()

    def build(self, node, group) -> Gio.Menu:
        menu, section = Gio.Menu(), Gio.Menu()
        for child in node[2]:
            ident, props, _kids = child
            if props.get("type") == "separator":
                menu.append_section(None, section)
                section = Gio.Menu()
                continue
            if props.get("visible") is False:
                continue
            text = props.get("label", "").replace("__", "\0").replace("_", "").replace("\0", "_")
            if props.get("children-display") == "submenu":
                section.append_submenu(text, self.build(child, group))
                continue
            action = Gio.SimpleAction.new(f"i{ident}", None)
            action.set_enabled(props.get("enabled", True))
            action.connect("activate", lambda _a, _p, i=ident: self.item.bus.call(
                self.item.name, self.path, "com.canonical.dbusmenu", "Event",
                GLib.Variant("(isvu)", (i, "clicked", GLib.Variant("s", ""), 0)), None, 0, 3000, None, None))
            group.add_action(action)
            section.append(text, f"tray.i{ident}")
        menu.append_section(None, section)
        return menu


class Tray(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__()
        self.items: dict[str, Item] = {}
        self.watches: dict[str, int] = {}
        Gio.bus_own_name(Gio.BusType.SESSION, "org.kde.StatusNotifierWatcher", 0, self.acquired, None, None)

    def acquired(self, bus, _name):
        self.bus = bus
        bus.register_object("/StatusNotifierWatcher", Gio.DBusNodeInfo.new_for_xml(WATCHER_XML).interfaces[0],
                            self.called, self.get_prop, None)

    def get_prop(self, _b, _s, _p, _i, name):
        return {"RegisteredStatusNotifierItems": GLib.Variant("as", list(self.items)),
                "IsStatusNotifierHostRegistered": GLib.Variant("b", True), "ProtocolVersion": GLib.Variant("i", 0)}[name]

    def called(self, bus, sender, _path, _iface, method, params, invocation):
        invocation.return_value(None)
        if method != "RegisterStatusNotifierItem":
            return
        arg = params.unpack()[0]
        name, path = (sender, arg) if arg.startswith("/") else (arg, "/StatusNotifierItem")
        key = f"{name}{path}"
        if key in self.items or len(self.items) >= 32:
            return
        self.items[key] = Item(bus, name, path, lambda: self.emit("changed"))
        self.watches[key] = Gio.bus_watch_name_on_connection(bus, name, 0, None, lambda *_: self.gone(key))
        self.signal("StatusNotifierItemRegistered", key)

    def gone(self, key):
        if key in self.items:
            self.items.pop(key).close()
            Gio.bus_unwatch_name(self.watches.pop(key))
            self.signal("StatusNotifierItemUnregistered", key)
            self.emit("changed")

    def signal(self, name, key):
        self.bus.emit_signal(None, "/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher", name, GLib.Variant("(s)", (key,)))
