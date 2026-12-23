"""Drawings that show how full something is, one kind for each template. They are used on the desktop and in the System Hub.

Every function draws with cairo into a field of w × h: `at` goes from 0 to 1, colours are (red, green, blue)."""
from __future__ import annotations

import math

TAU = math.tau
FULL = (0.93, 0.34, 0.27)                 # a drive that is nearly full
WIDE = ("tube", "bar", "line", "trough", "slide", "vial")            # these are lines; the others are round


def rounded(cr, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


def arc(cr, r, start, sweep, width, color, alpha=1.0):
    cr.set_line_cap(1)
    cr.set_line_width(width)
    cr.set_source_rgba(*color, alpha)
    cr.arc(0, 0, r, start, start + sweep)
    cr.stroke()


def ring(cr, w, h, at, fg, accent, other):
    r = min(w, h) / 2 - 6
    cr.translate(w / 2, h / 2)
    arc(cr, r, math.pi * 0.75, math.pi * 1.5, 8, fg, 0.12)
    arc(cr, r, math.pi * 0.75, math.pi * 1.5 * max(0.02, at), 8, accent)


def tube(cr, w, h, at, fg, accent, other):
    """A glass tube with liquid in it."""
    import cairo
    t = min(h, 22)
    y = (h - t) / 2
    rounded(cr, 1, y, w - 2, t, t / 2)
    cr.set_source_rgba(1, 1, 1, 0.22)
    cr.fill_preserve()
    cr.set_line_width(1.2)
    cr.set_source_rgba(1, 1, 1, 0.62)
    cr.stroke()
    full = max(t - 6, (w - 8) * at)
    g = cairo.LinearGradient(0, 0, w, 0)
    g.add_color_stop_rgba(0, *(c + (1 - c) * 0.45 for c in accent), 1)
    g.add_color_stop_rgba(1, *accent, 1)
    rounded(cr, 4, y + 3, full, t - 6, t / 2)
    cr.set_source(g)
    cr.fill()
    rounded(cr, 9, y + 5, max(2, full - 10), 3, 2)
    cr.set_source_rgba(1, 1, 1, 0.62)
    cr.fill()


def orb(cr, w, h, at, fg, accent, other):
    """A soap bubble that is filled up to a level."""
    import cairo
    r = min(w, h) / 2 - 3
    cx, cy = w / 2, h / 2
    g = cairo.RadialGradient(cx - r * 0.3, cy - r * 0.4, r * 0.1, cx, cy, r)
    g.add_color_stop_rgba(0, 1, 1, 1, 0.80)
    g.add_color_stop_rgba(0.75, *other, 0.20)
    g.add_color_stop_rgba(1, *accent, 0.46)
    cr.arc(cx, cy, r, 0, TAU)
    cr.set_source(g)
    cr.fill()
    cr.save()
    cr.arc(cx, cy, r - 3, 0, TAU)
    cr.clip()
    top = cy + r - 2 * r * max(0.04, at)
    cr.move_to(cx - r, top)
    cr.curve_to(cx - r * 0.4, top - 6, cx + r * 0.3, top + 6, cx + r, top)
    cr.line_to(cx + r, cy + r)
    cr.line_to(cx - r, cy + r)
    cr.close_path()
    g = cairo.LinearGradient(0, top, 0, cy + r)
    g.add_color_stop_rgba(0, *other, 0.62)
    g.add_color_stop_rgba(1, *accent, 0.80)
    cr.set_source(g)
    cr.fill()
    cr.restore()
    cr.set_line_width(1.6)
    cr.set_source_rgba(1, 1, 1, 0.85)
    cr.arc(cx, cy, r, 0, TAU)
    cr.stroke()
    cr.set_line_cap(1)
    cr.set_line_width(3)
    cr.arc(cx, cy, r * 0.80, math.pi * 1.12, math.pi * 1.36)
    cr.stroke()


def ticks(cr, w, h, at, fg, accent, other):
    """A dial cut into a block, with a raised cap in the middle."""
    r = min(w, h) / 2 - 2
    cr.translate(w / 2, h / 2)
    n = 25
    for i in range(n):
        a = math.pi * 0.75 + math.pi * 1.5 * i / (n - 1)
        on = i / (n - 1) <= at
        cr.set_source_rgba(*(accent if on else fg), 1 if on else 0.20)
        cr.set_line_width(3)
        cr.set_line_cap(1)
        cr.move_to(math.cos(a) * r * 0.80, math.sin(a) * r * 0.80)
        cr.line_to(math.cos(a) * r * 0.95, math.sin(a) * r * 0.95)
        cr.stroke()
    cr.set_source_rgba(0, 0, 0, 0.22)
    cr.arc(0, 2.5, r * 0.62, 0, TAU)
    cr.fill()
    cr.set_source_rgb(0.94, 0.93, 0.90)
    cr.arc(0, 0, r * 0.62, 0, TAU)
    cr.fill()


def knob(cr, w, h, at, fg, accent, other):
    """The dial of a thermostat: an arc from cool to warm and a point on it."""
    import cairo
    r = min(w, h) / 2 - 7
    cr.translate(w / 2, h / 2)
    start, sweep = math.pi * 0.75, math.pi * 1.5
    arc(cr, r, start, sweep, 6, fg, 0.16)
    g = cairo.LinearGradient(-r, 0, r, 0)
    for stop, color in ((0, (0.56, 0.84, 0.80)), (0.5, (1, 0.85, 0.63)), (1, (0.96, 0.46, 0.29))):
        g.add_color_stop_rgb(stop, *color)
    cr.set_line_width(6)
    cr.set_source(g)
    cr.arc(0, 0, r, start, start + sweep * max(0.02, at))
    cr.stroke()
    a = start + sweep * at
    cr.set_source_rgb(1, 1, 1)
    cr.arc(math.cos(a) * r, math.sin(a) * r, 5.5, 0, TAU)
    cr.fill()


def bar(cr, w, h, at, fg, accent, other):
    """Ten short lines, of which some are lit."""
    n, gap = 10, 5
    wide = (w - gap * (n - 1)) / n
    t = min(h, 12)
    for i in range(n):
        rounded(cr, i * (wide + gap), (h - t) / 2, wide, t, t / 2)
        lit = min(1, max(0, at * n - i))
        cr.set_source_rgba(*(accent if lit > 0 else fg), 0.35 + 0.65 * lit if lit > 0 else 0.18)
        cr.fill()


def halo(cr, w, h, at, fg, accent, other):
    """A thin line of light."""
    r = min(w, h) / 2 - 8
    cr.translate(w / 2, h / 2)
    arc(cr, r, 0, TAU, 1.5, fg, 0.20)
    start = -math.pi / 2
    for width, alpha in ((14, 0.10), (9, 0.18), (5, 0.32)):
        arc(cr, r, start, TAU * max(0.02, at), width, accent, alpha)
    arc(cr, r, start, TAU * max(0.02, at), 2.5, tuple(c + (1 - c) * 0.35 for c in accent))


def line(cr, w, h, at, fg, accent, other):
    """A hair line, a brighter part, and a mark where it ends."""
    y = round(h / 2) + 0.5
    cr.set_line_cap(1)
    cr.set_line_width(2)
    cr.set_source_rgba(*fg, 0.18)
    cr.move_to(2, y)
    cr.line_to(w - 2, y)
    cr.stroke()
    x = 2 + (w - 4) * at
    cr.set_line_width(3)
    cr.set_source_rgb(*accent)
    cr.move_to(2, y)
    cr.line_to(x, y)
    cr.stroke()
    cr.set_line_width(1.5)
    cr.move_to(x, y - 8)
    cr.line_to(x, y + 8)
    cr.stroke()
    cr.arc(x, y - 8, 3, 0, TAU)
    cr.fill()


def cell(cr, w, h, at, fg, accent, other):
    """A disc in a metal frame that fills with grey from below."""
    import cairo
    r = min(w, h) / 2 - 4
    cx, cy = w / 2, h / 2 - 1
    for i in range(4):                                    # the soft shadow it throws
        cr.set_source_rgba(0, 0, 0, 0.07)
        cr.arc(cx + 1.5, cy + 2.5, r + 1.5 - i, 0, TAU)
        cr.fill()
    g = cairo.LinearGradient(cx - r, cy - r, cx + r, cy + r)
    g.add_color_stop_rgb(0, 1, 1, 1)
    g.add_color_stop_rgb(0.5, 0.74, 0.74, 0.74)
    g.add_color_stop_rgb(1, 0.52, 0.52, 0.53)
    cr.arc(cx, cy, r, 0, TAU)
    cr.set_source(g)
    cr.fill()
    inner = r * 0.84
    cr.save()
    cr.arc(cx, cy, inner, 0, TAU)
    cr.clip()
    cr.set_source_rgb(0.93, 0.93, 0.925)
    cr.paint()
    top = cy + inner - 2 * inner * max(0.04, at)
    cr.rectangle(cx - inner, top, 2 * inner, 2 * inner)
    cr.set_source_rgb(*(FULL if accent == FULL else (0.62, 0.62, 0.625)))
    cr.fill()
    cr.rectangle(cx - inner, top, 2 * inner, 1.5)
    cr.set_source_rgba(0, 0, 0, 0.30)
    cr.fill()
    cr.restore()
    cr.set_source_rgba(0, 0, 0, 0.26)
    cr.set_line_width(1.4)
    cr.arc(cx, cy, inner, math.pi, math.pi * 1.6)
    cr.stroke()


def trough(cr, w, h, at, fg, accent, other):
    """A thick capsule pressed into the sheet, filled up to a straight edge."""
    import cairo
    t = min(h - 2, 24)
    y = (h - t) / 2
    cr.save()
    rounded(cr, 1, y, w - 2, t, t / 2)
    cr.clip()
    cr.set_source_rgba(*fg, 0.10)
    cr.paint()
    cr.rectangle(1, y, max(6, (w - 2) * at), t)
    cr.set_source_rgb(*accent)
    cr.fill()
    g = cairo.LinearGradient(0, y, 0, y + t)              # the shadow of the edge above, the light on the edge below
    g.add_color_stop_rgba(0, 0, 0, 0, 0.26)
    g.add_color_stop_rgba(0.34, 0, 0, 0, 0)
    g.add_color_stop_rgba(0.80, 1, 1, 1, 0)
    g.add_color_stop_rgba(1, 1, 1, 1, 0.34)
    cr.set_source(g)
    cr.paint()
    cr.restore()


def slide(cr, w, h, at, fg, accent, other):
    """The slider of a lamp: a line, its warm part, and a round knob."""
    y, r = h / 2, min(h / 2 - 2, 8)
    x = r + 2 + (w - 2 * r - 4) * at
    for end, color, alpha in ((w - 3, fg, 0.16), (x, accent, 1)):
        rounded(cr, 3, y - 2.5, end - 3, 5, 2.5)
        cr.set_source_rgba(*color, alpha)
        cr.fill()
    for i in range(3):
        cr.set_source_rgba(0, 0, 0, 0.10)
        cr.arc(x, y + 1.5, r + 1 - i * 0.7, 0, TAU)
        cr.fill()
    cr.set_source_rgb(1, 1, 1)
    cr.arc(x, y, r, 0, TAU)
    cr.fill()


def donut(cr, w, h, at, fg, accent, other):
    """A thick ring; what is used is cut into three colours."""
    r = min(w, h) / 2 - 8
    cr.translate(w / 2, h / 2)
    cr.set_line_width(12)
    cr.set_source_rgba(*fg, 0.12)
    cr.arc(0, 0, r, 0, TAU)
    cr.stroke()
    start, sweep = -math.pi / 2, TAU * max(0.02, at)
    for i, color in enumerate((accent, (0.88, 0.13, 0.69), (0.07, 0.79, 0.53)) if accent != FULL else (FULL,) * 3):
        cr.set_source_rgb(*color)
        a = start + sweep * (0, 0.55, 0.82)[i]
        cr.arc(0, 0, r, a, start + sweep * (0.55, 0.82, 1)[i])
        cr.stroke()


def vial(cr, w, h, at, fg, accent, other):
    """A pill of glass: polished black as far as it is full, white frost behind."""
    import cairo
    t = min(h - 4, 22)
    y = (h - t) / 2 - 1
    rounded(cr, 2, y + 3, w - 4, t, t / 2)
    cr.set_source_rgba(0.03, 0.05, 0.16, 0.22)
    cr.fill()
    cr.save()
    rounded(cr, 1, y, w - 2, t, t / 2)
    cr.clip()
    cr.set_source_rgba(0.92, 0.95, 1, 0.80)
    cr.paint()
    cr.rectangle(1, y, max(8, (w - 2) * at), t)
    cr.set_source_rgb(*(FULL if accent == FULL else (0.03, 0.04, 0.08)))
    cr.fill()
    g = cairo.LinearGradient(0, y, 0, y + t * 0.5)
    g.add_color_stop_rgba(0, 1, 1, 1, 0.62)
    g.add_color_stop_rgba(1, 1, 1, 1, 0.04)
    rounded(cr, t * 0.35, y + 2, w - 2 - t * 0.7, t * 0.36, t * 0.18)
    cr.set_source(g)
    cr.fill()
    cr.restore()
    rounded(cr, 1.6, y + 0.6, w - 3.2, t - 1.2, t / 2)
    cr.set_line_width(1.3)
    cr.set_source_rgba(1, 1, 1, 0.85)
    cr.stroke()


KINDS = {"ring": ring, "tube": tube, "orb": orb, "ticks": ticks, "knob": knob, "bar": bar, "halo": halo, "line": line,
         "cell": cell, "trough": trough, "slide": slide, "donut": donut, "vial": vial}


def gauge(kind, cr, w, h, at, fg, accent, other):
    at = min(1, max(0, at))
    KINDS[kind](cr, w, h, at, fg, FULL if at > 0.92 else accent, other)


def graph(kind, cr, w, h, rows, fg):
    """`rows` are (values from 0 to 100, colour); the first one is drawn on top and gets the emphasis of the template."""
    main, color = rows[0]
    if kind == "steps":                                   # narrow wells with a dark block in each
        n = 16
        some, slot = max(1, len(main) // n), w / n
        for i in range(n):
            part = list(main)[len(main) - (n - i) * some:len(main) - (n - i - 1) * some] or [0]
            x, wide, tall = i * slot + slot * 0.18, slot * 0.64, max(4, (h - 4) * min(100, sum(part) / len(part)) / 100)
            rounded(cr, x, 0, wide, h, 4)
            cr.set_source_rgba(*fg, 0.10)
            cr.fill()
            rounded(cr, x + 1.5, h - tall - 1.5, wide - 3, tall, 3)
            cr.set_source_rgba(*(color if i == n - 1 else fg), 1 if i == n - 1 else 0.44)
            cr.fill()
        return
    if kind in ("pills", "bars"):
        n = 15 if kind == "pills" else 12
        some = len(main) // n
        vals = [sum(list(main)[i * some:(i + 1) * some]) / some for i in range(n)]
        slot = w / n
        wide = slot * (0.50 if kind == "pills" else 0.74)
        for i, v in enumerate(vals):
            x, tall = i * slot + (slot - wide) / 2, max(wide if kind == "pills" else 5, (h - 4) * min(v, 100) / 100)
            rounded(cr, x, 0, wide, h, wide / 2 if kind == "pills" else 4)
            cr.set_source_rgba(*fg, 0.09)
            cr.fill()
            if kind == "bars":
                rounded(cr, x, h - tall, wide, tall, 4)
                cr.set_source_rgba(*(c * 0.62 for c in color), 1)
                cr.fill()
                tall = max(3, tall - 3)
                rounded(cr, x, h - tall - 3, wide, tall, 4)
            else:
                rounded(cr, x, h - tall, wide, tall, wide / 2)
            cr.set_source_rgba(*color, 0.45 + 0.55 * i / (n - 1))
            cr.fill()
        return
    if kind in ("area", "glow"):
        cr.set_line_width(1)
        cr.set_source_rgba(*fg, 0.10)
        for k in (0.25, 0.5, 0.75):
            cr.move_to(0, round(h * k) + 0.5)
            cr.line_to(w, round(h * k) + 0.5)
            cr.stroke()
    for values, tone in reversed(rows):
        first = values is main
        pts = [(i * w / (len(values) - 1), h - 4 - (h - 10) * min(v, 100) / 100) for i, v in enumerate(values)]
        cr.new_path()
        cr.move_to(*pts[0])
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            mid = (x0 + x1) / 2
            cr.curve_to(mid, y0, mid, y1, x1, y1)
        path = cr.copy_path()
        if first and kind == "glow":
            for width, alpha in ((10, 0.10), (6, 0.18)):
                cr.set_line_width(width)
                cr.set_source_rgba(*tone, alpha)
                cr.stroke_preserve()
        cr.set_source_rgba(*tone, 0.95 if first or kind == "area" else 0.45)
        cr.set_line_width(1.6 if kind == "line" else 2)
        cr.stroke()
        if first and kind in ("area", "glow"):
            cr.append_path(path)
            cr.line_to(w, h)
            cr.line_to(0, h)
            cr.close_path()
            cr.set_source_rgba(*tone, 0.26 if kind == "area" else 0.14)
            cr.fill()
        if first and kind in ("marker", "line"):
            x, y = pts[-1]
            x -= 4
            if kind == "marker":
                cr.set_line_width(1.2)
                cr.set_source_rgba(*tone, 0.55)
                cr.move_to(x, 0)
                cr.line_to(x, h)
                cr.stroke()
            cr.set_source_rgb(*tone)
            cr.arc(x, y, 3.6, 0, TAU)
            cr.fill()
