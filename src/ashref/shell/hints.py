"""Tells the compositor where each application's icon lies on the taskbar, so that a window shrinks into its icon when it is
minimised and grows out of it again.

The wlr-foreign-toplevel protocol has a request for this (set_rectangle). It wants one of our own surfaces, so it has to go over
GTK's connection to the compositor; there is no binding for that, hence the few direct calls into libwayland-client. They use an
event queue of their own and never touch GTK's. If any of it is missing, windows shrink towards the middle and nothing else changes."""
from __future__ import annotations

import ctypes as C
import logging

from ..core.ui import Gdk

log = logging.getLogger("ashref.hints")
P, I, U, S = C.c_void_p, C.c_int32, C.c_uint32, C.c_char_p


class Interface(C.Structure):
    pass


class Message(C.Structure):
    _fields_ = [("name", S), ("signature", S), ("types", C.POINTER(P))]


Interface._fields_ = [("name", S), ("version", C.c_int), ("method_count", C.c_int), ("methods", C.POINTER(Message)),
                      ("event_count", C.c_int), ("events", C.POINTER(Message))]


class Argument(C.Union):
    _fields_ = [("i", I), ("u", U), ("s", S), ("o", P)]


def pointer(obj) -> int:
    """The address of a GObject."""
    api = C.pythonapi.PyCapsule_GetPointer
    api.restype, api.argtypes = P, [C.py_object, S]
    return api(obj.__gpointer__, None)


class Hints:
    def __init__(self):
        self.handles: dict[int, dict] = {}          # proxy -> {"app": …, "sent": …}
        self.keep: list = []                        # what C still points to
        self.manager = None
        try:
            self._connect()
        except (OSError, AttributeError, ValueError, TypeError) as e:
            log.warning("windows won't shrink into the taskbar: %s", e)

    # -- plumbing
    def _messages(self, *rows):
        """rows: (name, signature, [interface or None per argument])"""
        out = (Message * len(rows))()
        for m, (name, signature, types) in zip(out, rows):
            t = (P * max(1, len(types)))(*[C.cast(C.pointer(x), P) if x is not None else None for x in types])
            self.keep.append(t)
            m.name, m.signature, m.types = name, signature, C.cast(t, C.POINTER(P))
        self.keep.append(out)
        return out

    def _listen(self, proxy: int, *functions):
        table = (P * len(functions))(*[C.cast(f, P) for f in functions])
        self.keep.append(table)
        self.wl.wl_proxy_add_listener(proxy, table, None)

    def _send(self, proxy: int, opcode: int, *args, new: Interface | None = None, version: int | None = None, flags: int = 0):
        a = (Argument * max(1, len(args)))()
        for slot, (kind, value) in zip(a, args):
            setattr(slot, kind, value)
        return self.wl.wl_proxy_marshal_array_flags(proxy, opcode, C.byref(new) if new is not None else None,
                                                    version if version is not None else self.wl.wl_proxy_get_version(proxy), flags, a)

    def _connect(self):
        wl, gtk = C.CDLL("libwayland-client.so.0"), C.CDLL("libgtk-4.so.1")
        self.wl, self.gtk = wl, gtk
        for name, result, args in (("wl_proxy_create_wrapper", P, [P]), ("wl_proxy_wrapper_destroy", None, [P]), ("wl_display_create_queue", P, [P]),
                                   ("wl_proxy_set_queue", None, [P, P]), ("wl_display_roundtrip_queue", C.c_int, [P, P]), ("wl_display_flush", C.c_int, [P]),
                                   ("wl_display_dispatch_queue_pending", C.c_int, [P, P]), ("wl_proxy_add_listener", C.c_int, [P, P, P]),
                                   ("wl_proxy_get_version", U, [P]), ("wl_proxy_marshal_array_flags", P, [P, U, P, U, U, P])):
            f = getattr(wl, name)
            f.restype, f.argtypes = result, args
        for name in ("gdk_wayland_display_get_wl_display", "gdk_wayland_surface_get_wl_surface"):
            f = getattr(gtk, name)
            f.restype, f.argtypes = P, [P]
        registry_i, seat_i, surface_i, output_i = (Interface.in_dll(wl, f"wl_{n}_interface") for n in ("registry", "seat", "surface", "output"))
        self.handle_i, self.manager_i = Interface(), Interface()
        requests = self._messages((b"set_maximized", b"", []), (b"unset_maximized", b"", []), (b"set_minimized", b"", []), (b"unset_minimized", b"", []),
                                  (b"activate", b"o", [seat_i]), (b"close", b"", []), (b"set_rectangle", b"oiiii", [surface_i, None, None, None, None]),
                                  (b"destroy", b"", []))
        events = self._messages((b"title", b"s", [None]), (b"app_id", b"s", [None]), (b"output_enter", b"o", [output_i]), (b"output_leave", b"o", [output_i]),
                                (b"state", b"a", [None]), (b"done", b"", []), (b"closed", b"", []))
        self.handle_i.name, self.handle_i.version = b"zwlr_foreign_toplevel_handle_v1", 1
        self.handle_i.method_count, self.handle_i.methods, self.handle_i.event_count, self.handle_i.events = len(requests), requests, len(events), events
        requests, events = self._messages((b"stop", b"", [])), self._messages((b"toplevel", b"n", [self.handle_i]), (b"finished", b"", []))
        self.manager_i.name, self.manager_i.version = b"zwlr_foreign_toplevel_manager_v1", 1
        self.manager_i.method_count, self.manager_i.methods, self.manager_i.event_count, self.manager_i.events = 1, requests, 2, events

        void = C.CFUNCTYPE
        self.on_text = void(None, P, P, S)(lambda *_: None)
        self.on_app = void(None, P, P, S)(self._named)
        self.on_object = void(None, P, P, P)(lambda *_: None)
        self.on_nothing = void(None, P, P)(lambda *_: None)
        self.on_closed = void(None, P, P)(self._closed)
        self.on_toplevel = void(None, P, P, P)(self._appeared)
        self.on_finished = void(None, P, P)(lambda *_: setattr(self, "manager", None))
        self.on_global = void(None, P, P, U, S, U)(self._global)
        self.on_removed = void(None, P, P, U)(lambda *_: None)

        self.display = gtk.gdk_wayland_display_get_wl_display(pointer(Gdk.Display.get_default()))
        if not self.display:
            raise ValueError("not a Wayland display")
        self.queue = wl.wl_display_create_queue(self.display)
        wrapper = wl.wl_proxy_create_wrapper(self.display)
        wl.wl_proxy_set_queue(wrapper, self.queue)
        self.found = 0
        self.registry = self._send(wrapper, 1, ("o", None), new=registry_i)
        wl.wl_proxy_wrapper_destroy(wrapper)
        self._listen(self.registry, self.on_global, self.on_removed)
        wl.wl_display_roundtrip_queue(self.display, self.queue)
        if not self.found:
            raise ValueError("the compositor offers no window list")
        self.manager = self._send(self.registry, 0, ("u", self.found), ("s", self.manager_i.name), ("u", 1), ("o", None), new=self.manager_i, version=1)
        self._listen(self.manager, self.on_toplevel, self.on_finished)
        wl.wl_display_roundtrip_queue(self.display, self.queue)

    # -- events, delivered only from place()
    def _global(self, _d, _registry, name, interface, _version):
        if interface == b"zwlr_foreign_toplevel_manager_v1":
            self.found = name

    def _appeared(self, _d, _manager, handle):
        self.handles[handle] = {"app": "", "sent": None}
        self._listen(handle, self.on_text, self.on_app, self.on_object, self.on_object, self.on_object, self.on_nothing, self.on_closed)

    def _named(self, _d, handle, app):
        if handle in self.handles:
            self.handles[handle]["app"] = (app or b"").decode("utf-8", "replace")

    def _closed(self, _d, handle):
        if self.handles.pop(handle, None) is not None:
            self._send(handle, 7, flags=1)          # destroy, and free our side with it

    def place(self, spots: dict[str, tuple]) -> None:
        """spots: application id -> (Gdk.Surface of the taskbar, x, y, width, height)"""
        if self.manager is None:
            return
        self.wl.wl_display_dispatch_queue_pending(self.display, self.queue)
        for handle, h in list(self.handles.items()):
            spot = spots.get(h["app"])
            if spot is None:
                continue
            surface = self.gtk.gdk_wayland_surface_get_wl_surface(pointer(spot[0]))
            now = (surface, *spot[1:])
            if surface and now != h["sent"]:
                h["sent"] = now
                self._send(handle, 6, ("o", surface), *(("i", int(n)) for n in spot[1:]))
        self.wl.wl_display_flush(self.display)
