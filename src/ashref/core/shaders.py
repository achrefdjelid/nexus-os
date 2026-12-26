"""Round buttons without a cross on them.

GTK draws a soft shadow in eight pieces, and rounds every piece to whole pixels away from its middle. On a shape that is round all the
way the corner pieces touch each other. When they do so between two pixels, which is the rule on a display scaled to 125 % and
during every movement, they overlap by one pixel, and that shows as a dark "+" across the button. Here the pieces share one edge.

The drawing programs are read from the GTK that is installed and handed back to it changed, by way of GLib's G_RESOURCE_OVERLAYS.
If a future GTK has them written differently, nothing is changed. Only the programs of this system do this, each for itself: an
application from elsewhere may bring another GTK.

GTK also leaves out what it takes to be covered by something else. In a translucent bar with round ends it is wrong about that: the last
icon was cut off, and the round ends lay in sharp squares. So everything is drawn (`whole`).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import paths

LIBRARY = Path("/usr/lib/x86_64-linux-gnu/libgtk-4.so.1")
INSIDE = "/org/gtk/libgsk/shaders/gl"
NAMES = ("gskgpuboxshadow.glsl", "gskgpuborder.glsl")
REVISION = 2

PIECES = "  Rect rect = rounded_rect_intersection_slice (outside, inside, slice_index);\n"
SHARED = PIECES + """
  /* where the pieces before this one end, in whole pixels */
  vec2 first_ends = ceil (rounded_rect_intersection_slice (outside, inside, SLICE_TOP_LEFT).bounds.zw);
  float top_ends = first_ends.x, left_ends = first_ends.y;
  float right_ends = ceil (rounded_rect_intersection_slice (outside, inside, SLICE_TOP_RIGHT).bounds.w);
  float bottom_ends = ceil (rounded_rect_intersection_slice (outside, inside, SLICE_BOTTOM_LEFT).bounds.z);
"""
# for each piece: what GTK does with it, and what is added right after
AFTER = (("SLICE_TOP", "rect_round_smaller_larger", "rect.bounds.z = max (rect.bounds.x, rect.bounds.z);"),
         ("SLICE_TOP_RIGHT", "rect_round_larger", "rect.bounds.x = max (rect.bounds.x, top_ends);"),
         ("SLICE_RIGHT", "rect_round_larger_smaller", "rect.bounds.w = max (rect.bounds.y, rect.bounds.w);"),
         ("SLICE_BOTTOM_RIGHT", "rect_round_larger", "rect.bounds.xy = max (rect.bounds.xy, vec2 (bottom_ends, right_ends));"),
         ("SLICE_BOTTOM", "rect_round_smaller_larger", "rect.bounds.z = max (rect.bounds.x, rect.bounds.z);"),
         ("SLICE_BOTTOM_LEFT", "rect_round_larger", "rect.bounds.y = max (rect.bounds.y, left_ends);"),
         ("SLICE_LEFT", "rect_round_larger_smaller", "rect.bounds.w = max (rect.bounds.y, rect.bounds.w);"))


def mend(program: str) -> str | None:
    """The changed program, or None if it isn't the one this was written for."""
    if program.count(PIECES) != 1:
        return None
    head, tail = program.split(PIECES)
    for piece, rounding, more in AFTER:
        old = f"    case {piece}:\n      rect = {rounding} (rect);\n"
        if tail.count(old) != 1:
            return None
        tail = tail.replace(old, f"{old}      {more}\n")
    return head + SHARED + tail


def overlay() -> str | None:
    """The value for G_RESOURCE_OVERLAYS. The changed programs are kept, and made anew after an update of GTK."""
    try:
        found = LIBRARY.stat()
        folder = paths.CACHE / "gtk-shaders" / f"{REVISION}-{found.st_size}-{int(found.st_mtime)}"
        if not all((folder / n).is_file() for n in NAMES):
            ready = {}
            for n in NAMES:
                r = subprocess.run(["gresource", "extract", str(LIBRARY), f"{INSIDE}/{n}"], capture_output=True, text=True, timeout=10)
                ready[n] = mend(r.stdout) if r.returncode == 0 else None
            if not all(ready.values()):
                return None
            paths.ensure(folder)
            for n, text in ready.items():
                (folder / n).write_text(text)
        return f"{INSIDE}={folder}"
    except (OSError, subprocess.SubprocessError):
        return None


def whole(now: str) -> str:
    """The value for GSK_GPU_DISABLE with which nothing is left out of a picture, keeping what was there."""
    words = now.replace(",", " ").replace(":", " ").split()
    return ":".join(words if "occlusion" in words or "all" in words else [*words, "occlusion"])


def use() -> None:
    """For this process; to be called before GTK is loaded. One renderer on every computer: the one these programs belong to."""
    os.environ["GSK_GPU_DISABLE"] = whole(os.environ.get("GSK_GPU_DISABLE", ""))
    if os.environ.get("GSK_RENDERER", "ngl") != "ngl" or "G_RESOURCE_OVERLAYS" in os.environ:
        return
    if not (mended := overlay()):
        return
    from gi.repository import Gio, GLib
    GLib.log_set_handler("GLib-GIO", GLib.LogLevelFlags.LEVEL_MESSAGE, lambda *_: None)         # GLib reports every use of an overlay
    os.environ |= {"GSK_RENDERER": "ngl", "G_RESOURCE_OVERLAYS": mended}
    try:
        Gio.resources_get_info(f"{INSIDE}/{NAMES[0]}", Gio.ResourceLookupFlags.NONE)       # GLib looks at the variable now, and only now
    except GLib.Error:
        pass
    del os.environ["G_RESOURCE_OVERLAYS"]                                                  # programs started from here go without
