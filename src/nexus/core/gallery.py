"""The templates as cards to choose from: a picture of the desktop that wears each, its name and a line about it."""
from __future__ import annotations

from . import looks, paths, theme
from .ui import Gtk, Pango, box, label


def picture(template: str, scheme: str) -> str:
    """The picture of a template, or its wallpaper when there is none."""
    shot = paths.SHARE / "looks" / f"{template}-{'night' if scheme == 'dark' else 'day'}.jpg"
    return str(shot if shot.is_file() else theme.wallpaper(scheme, template))


class Gallery(Gtk.FlowBox):
    def __init__(self, settings, columns: tuple[int, int] = (2, 3), height: int = 212, about: bool = True):
        super().__init__(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=columns[0], max_children_per_line=columns[1], homogeneous=True, column_spacing=14, row_spacing=14)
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
