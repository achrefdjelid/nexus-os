"""The templates as cards to choose from: a picture of the desktop that wears each, its name and a line about it."""
from __future__ import annotations

from . import looks, paths, theme
from .ui import Gsk, Graphene, Gtk, Pango, box, label


def picture(template: str, scheme: str) -> str:
    """The picture of a template, or its wallpaper when there is none."""
    shot = paths.SHARE / "looks" / f"{template}-{'night' if scheme == 'dark' else 'day'}.jpg"
    return str(shot if shot.is_file() else theme.wallpaper(scheme, template))


def columns(count: int, width: int, least: int, gap: int, fewest: int = 1) -> int:
    """How many cards stand side by side: as many as fit without getting narrower than `least`, but rather one fewer than a last
    row with a hole in it."""
    fit = max(fewest, min(max(1, count), (width + gap) // (least + gap)))
    whole = [n for n in range(max(fewest, fit - 2, min(2, fit)), fit + 1) if count % n == 0]          # eleven cards are not one below the other
    return whole[-1] if whole else fit


class Cards(Gtk.LayoutManager):
    """Equal cards that always fill the whole width. A last row with fewer of them is stretched, so nothing stays empty.
    With `widest` they grow to that width together and stay in the middle, and in the last row they keep their size."""
    __gtype_name__ = "AshrefCards"

    def __init__(self, least: int = 250, gap: int = 14, fewest: int = 1, most: int = 99, widest: int = 0):
        super().__init__()
        self.least, self.gap, self.fewest, self.most, self.widest = least, gap, fewest, most, widest

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    @staticmethod
    def children(w) -> list:
        out, c = [], w.get_first_child()
        while c:
            if c.should_layout():
                out.append(c)
            c = c.get_next_sibling()
        return out

    def rows(self, w, width: int) -> list[list]:
        cards = self.children(w)
        n = min(self.most, columns(len(cards), width, self.least, self.gap, self.fewest))
        return [cards[i:i + n] for i in range(0, len(cards), n)]

    def lay(self, w, width: int):
        """(card, x, y, width, height) for each card."""
        y, out = 0, []
        left, width = (max(0, width - self.widest) // 2, min(width, self.widest)) if self.widest else (0, width)
        rows = self.rows(w, width)
        for row in rows:
            if self.widest and len(row) < len(rows[0]):              # the last one: as wide as the others, in the middle
                wide = (width - self.gap * (len(rows[0]) - 1)) // len(rows[0])
                left += (width - wide * len(row) - self.gap * (len(row) - 1)) // 2
                width = wide * len(row) + self.gap * (len(row) - 1)
            free = width - self.gap * (len(row) - 1)
            edges = [round(free * i / len(row)) + self.gap * i for i in range(len(row) + 1)]
            wide = [max(1, edges[i + 1] - edges[i] - self.gap) for i in range(len(row))]
            high = max(c.measure(Gtk.Orientation.VERTICAL, max(b, c.measure(Gtk.Orientation.HORIZONTAL, -1)[0]))[1] for c, b in zip(row, wide))
            out += [(c, left + x, y, b, high) for c, x, b in zip(row, edges, wide)]
            y += high + self.gap
        return out, max(0, y - self.gap)

    def do_measure(self, w, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            least = self.fewest * self.least + (self.fewest - 1) * self.gap
            return least, max(least, min(self.most, 2) * (self.least + self.gap) - self.gap), -1, -1
        high = self.lay(w, for_size if for_size > 0 else 2 * self.least + self.gap)[1]
        return high, high, -1, -1

    def do_allocate(self, w, width, _height, _baseline):
        for card, x, y, wide, high in self.lay(w, width)[0]:
            card.allocate(wide, high, -1, Gsk.Transform.new().translate(Graphene.Point().init(x, y)))


class Gallery(Gtk.Box):
    def __init__(self, settings, height: int = 212, about: bool = True, across: int = 0, widest: int = 0):
        """`across` fixes the number of cards in a row; otherwise the width decides."""
        super().__init__(layout_manager=Cards(least=120, fewest=across, most=across, widest=widest) if across else Cards())
        self.settings, self.cards = settings, {}
        for key, look in looks.LOOKS.items():
            shot = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, height_request=height)
            tick = Gtk.Image(icon_name="object-select-symbolic", css_classes=["look-tick"], halign=Gtk.Align.END, valign=Gtk.Align.START, visible=False)
            over = Gtk.Overlay(child=shot, css_classes=["look-shot"], overflow=Gtk.Overflow.HIDDEN)
            over.add_overlay(tick)
            words = [label(look.name, "heading")]
            if about:
                words.append(label(look.about, ("dim", "small"), wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END, max_width_chars=24))
            b = Gtk.Button(child=box(over, box(*words, vertical=True, spacing=2, css=("look-text",)), vertical=True), css_classes=["look-card"], tooltip_text=None if about else look.about)
            b.update_property([Gtk.AccessibleProperty.LABEL], [f"{look.name}: {look.about}"])
            b.connect("clicked", lambda _b, key=key: settings.choose(key))
            self.append(b)
            self.cards[key] = (b, shot, tick)
        settings.on_change(lambda key, _v: key in ("appearance.template", "appearance.scheme") and self.refresh())
        self.refresh()

    def refresh(self):
        scheme, used = self.settings.get("appearance.scheme"), self.settings.get("appearance.template")
        for key, (b, shot, tick) in self.cards.items():
            tick.set_visible(key == used)
            (b.add_css_class if key == used else b.remove_css_class)("on")
            shot.set_filename(picture(key, scheme))
