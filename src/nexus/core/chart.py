"""A drawing that knows the colours in use."""
from __future__ import annotations

from . import theme
from .ui import Gdk, Gtk


def rgb(value: str) -> tuple[float, float, float]:
    c = Gdk.RGBA()
    c.parse(value)
    return c.red, c.green, c.blue


class Chart(Gtk.DrawingArea):
    def __init__(self, app, width: int, height: int, draw):
        super().__init__(content_width=width, content_height=height)
        self.app = app

        def paint(_area, cr, w, h):
            t = theme.of(app.settings)

            def color(value, alpha=1.0):
                cr.set_source_rgba(*rgb(value), alpha)
            draw(cr, w, h, t, color)
        self.set_draw_func(paint)
