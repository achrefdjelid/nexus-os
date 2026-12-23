"""Where the icons of the desktop lie: a grid of cells, filled from the top left downwards.

While nobody has moved an icon they simply follow each other. As soon as one is moved, every icon keeps its cell, and a new one
takes the first cell that is free."""
from __future__ import annotations

Cell = tuple[int, int]                                   # column, row

SIZES = {"small": (32, 76), "medium": (48, 96), "large": (72, 124)}      # the picture, and the width of a cell, in pixels
TEXT = {"small": 0.86, "medium": 0.92, "large": 1.0}     # the size of the name, against the text of the interface


def height(size: str, points: float) -> int:
    """The height of a cell: the picture and two lines of text."""
    return round(SIZES[size][0] + 2 * points * TEXT[size] * 4 / 3 * 1.3 + 18)


def grid(width: int, tall: int, size: str, points: float) -> Cell:
    """How many columns and rows fit."""
    return max(1, width // SIZES[size][1]), max(1, tall // height(size, points))


def cells(kept: dict) -> dict[str, Cell]:
    """The places in the settings file, without what is no place."""
    return {k: (v[0], v[1]) for k, v in kept.items() if isinstance(v, list) and len(v) == 2 and all(type(n) is int and n >= 0 for n in v)}


def under(rect: tuple[float, float, float, float], cell: Cell) -> set[Cell]:
    """The cells a rectangle (x, y, width, height) lies on; no icon is put there."""
    x, y, w, h = rect
    if w <= 0 or h <= 0:
        return set()
    return {(a, b) for a in range(max(0, int(x // cell[0])), int((x + w - 1) // cell[0]) + 1) for b in range(max(0, int(y // cell[1])), int((y + h - 1) // cell[1]) + 1)}


def arrange(names: list[str], kept: dict[str, Cell], size: Cell, closed: frozenset | set = frozenset()) -> dict[str, Cell]:
    """A cell for every name: the kept one, the free one closest to it where that is off the screen, `closed` or taken, or the first free one."""
    out: dict[str, Cell] = {}
    taken: set[Cell] = set(closed)
    for n in names:
        c = kept.get(n)
        if c and c[0] < size[0] and c[1] < size[1] and c not in taken:
            out[n] = c
            taken.add(c)
    for n in names:
        if n in kept and n not in out:
            c = nearest((min(kept[n][0], size[0] - 1), min(kept[n][1], size[1] - 1)), taken, size)
            if c not in taken:
                out[n] = c
                taken.add(c)
    free = ((x, y) for x in range(size[0] + len(names)) for y in range(size[1]) if (x, y) not in taken)
    for n in names:
        if n not in out:
            out[n] = next(free)
    return out


def nearest(want: Cell, taken: set[Cell], size: Cell) -> Cell:
    """The free cell closest to the one that is wanted."""
    free = [(x, y) for x in range(size[0]) for y in range(size[1]) if (x, y) not in taken]
    return min(free, key=lambda c: ((c[0] - want[0]) ** 2 + (c[1] - want[1]) ** 2, c), default=want)


def move(now: dict[str, Cell], names: list[str], by: Cell, size: Cell, closed: frozenset | set = frozenset()) -> dict[str, Cell]:
    """Move some icons by so many cells. What lies in the way stays, and the moved ones settle beside it."""
    out = {k: v for k, v in now.items() if k not in names}
    for n in sorted((n for n in names if n in now), key=lambda n: now[n]):
        want = min(max(0, now[n][0] + by[0]), size[0] - 1), min(max(0, now[n][1] + by[1]), size[1] - 1)
        out[n] = nearest(want, set(out.values()) | closed, size)
    return out
