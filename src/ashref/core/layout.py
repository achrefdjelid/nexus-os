"""Where displays stand in relation to each other. Rectangles are (x, y, width, height) in desktop units."""
from __future__ import annotations

Rect = tuple[int, int, int, int]


def logical_size(width: int, height: int, scale: float = 1.0, transform: str = "normal") -> tuple[int, int]:
    """The room a display takes on the desktop: its mode, turned and divided by its scale."""
    if "90" in transform or "270" in transform:
        width, height = height, width
    return round(width / scale), round(height / scale)


def overlap(a: Rect, b: Rect) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _slide(want: int, size: int, at: int, length: int, pull: int) -> int:
    """Along a shared edge: keep the two in touch, and line up their starts, ends or middles when nearly there."""
    for exact in (at, at + length - size, at + (length - size) // 2):
        if abs(want - exact) <= pull:
            return exact
    keep = min(size, length) // 4                     # at least a quarter of the shorter edge stays in contact
    return max(at - size + keep, min(want, at + length - keep))


def snap(moved: Rect, others: list[Rect], pull: int = 160) -> Rect:
    """The place nearest to `moved` that touches one of the others and overlaps none."""
    x, y, w, h = moved
    if not others:
        return 0, 0, w, h
    places = []
    for o in others:
        for px, py in ((o[0] - w, _slide(y, h, o[1], o[3], pull)), (o[0] + o[2], _slide(y, h, o[1], o[3], pull)),
                       (_slide(x, w, o[0], o[2], pull), o[1] - h), (_slide(x, w, o[0], o[2], pull), o[1] + o[3])):
            if not any(overlap((px, py, w, h), q) for q in others):
                places.append((px, py, w, h))
    if not places:                                    # every free edge is taken: go to the far right
        right = max(o[0] + o[2] for o in others)
        places = [(right, others[0][1], w, h)]
    return min(places, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2)


def touching(a: Rect, b: Rect) -> bool:
    return overlap((a[0] - 1, a[1], a[2] + 2, a[3]), b) or overlap((a[0], a[1] - 1, a[2], a[3] + 2), b)


def arrange(rects: dict[str, Rect], anchor: str | None = None) -> dict[str, Rect]:
    """Bring displays together without gaps or overlaps, moving as little as possible, and start the desktop at 0,0."""
    if not rects:
        return {}
    anchor = anchor if anchor in rects else next(iter(rects))
    done = {anchor: rects[anchor]}
    middle = lambda r: (r[0] + r[2] / 2, r[1] + r[3] / 2)  # noqa: E731
    ax, ay = middle(rects[anchor])
    for name in sorted((n for n in rects if n != anchor), key=lambda n: (middle(rects[n])[0] - ax) ** 2 + (middle(rects[n])[1] - ay) ** 2):
        placed = list(done.values())
        fine = not any(overlap(rects[name], p) for p in placed) and any(touching(rects[name], p) for p in placed)
        done[name] = rects[name] if fine else snap(rects[name], placed)
    left, top = min(r[0] for r in done.values()), min(r[1] for r in done.values())
    return {n: (done[n][0] - left, done[n][1] - top, done[n][2], done[n][3]) for n in rects}


def beside(rects: dict[str, Rect], name: str, other: str, side: str) -> dict[str, Rect]:
    """Put one display left of, right of, above or below another."""
    x, y, w, h = rects[other]
    _x, _y, mw, mh = rects[name]
    at = {"left": (x - mw, y), "right": (x + w, y), "above": (x, y - mh), "below": (x, y + h)}[side]
    return arrange(rects | {name: (*at, mw, mh)}, other)
