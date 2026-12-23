"""Settings, Personal, Icons: the set the applications wear, and another picture for a single one."""
from __future__ import annotations

from pathlib import Path

from ..core import iconset, looks
from ..core.gallery import Cards
from ..core.ui import Adw, Gio, GLib, Gtk, box, button, label
from .widgets import Page, Rows

SAMPLE = ("Files", "Browser", "Settings", "Store", "Terminal", "Calendar", "Media", "Notes", "Clock", "Images")


def names(info: Gio.AppInfo) -> str:
    """The name an application's icon is looked up by, or nothing when it brings a fixed file."""
    icon = info.get_icon()
    found = icon.get_names() if isinstance(icon, Gio.ThemedIcon) else []
    return found[0] if found and iconset.SAFE.match(found[0]) else ""


def drawn(path: Path, size: int) -> Gtk.Image:
    return Gtk.Image(gicon=Gio.FileIcon.new(Gio.File.new_for_path(str(path))), pixel_size=size)


class Icons(Page):
    def build(self):
        s = self.settings
        g = self.group("Icons of the applications", "They stay the same whichever template you use, unless you choose the ones of the template.")
        cards = Gtk.Box(layout_manager=Cards(least=280, gap=14))
        self.sets, self.samples = {}, {}
        for key, title in (("ashref", "Ashref OS"), ("theme", "")):
            strip = self.samples[key] = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=5, max_children_per_line=5, homogeneous=True,
                                                    column_spacing=6, row_spacing=6, can_target=False, can_focus=False)
            name = label(title, "heading", xalign=0.5)
            b = Gtk.ToggleButton(child=box(strip, name, vertical=True, spacing=12, margin_top=16, margin_bottom=14, margin_start=14, margin_end=14),
                                 css_classes=["wall", "icon-set"], group=self.sets.get("ashref"))
            b.connect("toggled", lambda b, key=key: b.get_active() and s.get("appearance.icons") != key and s.set("appearance.icons", key))
            self.sets[key], strip.title = b, name
            cards.append(b)
        g.add(cards)
        self.reset = button(label="Undo all", tip="Every application gets the icon of the set again", click=lambda: s.set("appearance.icons_own", {}), css=("flat",))
        self.list = Rows(self.group("One by one", "Choose another icon for an application, or a picture of your own.", suffix=self.reset))
        s.on_change(lambda key, _v: key in ("appearance.icons", "appearance.icons_own", "appearance.template") and GLib.idle_add(lambda: self.refresh() and False))
        self.refresh()

    def refresh(self):
        s = self.settings
        look = looks.of(s.get("appearance.template"))
        self.sets[s.get("appearance.icons")].set_active(True)
        for key, theme in (("ashref", "Ashref-apps"), ("theme", look.icons)):
            strip = self.samples[key]
            strip.remove_all()
            for app in SAMPLE:
                if p := iconset.file_of(f"{theme}/{self.own(app)}"):
                    strip.append(drawn(p, 44))
        self.samples["theme"].title.set_label(f"From the template {look.name}")
        chosen = iconset.chosen(s)
        self.reset.set_sensitive(bool(s.get("appearance.icons_own")))
        rows = []
        apps = {n: a for a in Gio.AppInfo.get_all() if a.should_show() and (n := names(a))}
        for n, a in sorted(apps.items(), key=lambda x: x[1].get_display_name().casefold()):
            row = Adw.ActionRow(title=GLib.markup_escape_text(a.get_display_name()), subtitle="Chosen by you" if n in chosen else "", activatable=True)
            row.add_prefix(drawn(chosen[n], 36) if n in chosen else Gtk.Image(gicon=a.get_icon(), pixel_size=36))
            row.add_suffix(button(label="Change…", click=lambda n=n, a=a: self.pick(n, a), css=("flat",)))
            row.connect("activated", lambda _r, n=n, a=a: self.pick(n, a))
            rows.append(row)
        self.list.set(rows)

    @staticmethod
    def own(app: str) -> str:
        from ..core.ui import AshrefApp
        return f"{AshrefApp.PREFIX}.{app}"

    def set_for(self, name: str, choice: str | None):
        own = {k: v for k, v in self.settings.get("appearance.icons_own").items() if k != name}
        self.settings.set("appearance.icons_own", own | ({name: choice} if choice else {}))

    def pick(self, name: str, info: Gio.AppInfo):
        """The icons this application can wear."""
        d = Adw.Dialog(title=f"Icon for {info.get_display_name()}", content_width=560, content_height=560)

        def take(choice):
            self.set_for(name, choice)
            d.close()

        def picture():
            def picked(files):
                try:
                    take(iconset.keep(name, files[0]))
                except (GLib.Error, OSError) as e:
                    self.app.error("This picture can't be used", e)
            self.app.pick_open(picked, "Choose a picture", patterns=("image/*",))
        now = self.settings.get("appearance.icons_own").get(name)

        def grid(choices):
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=4, max_children_per_line=8, homogeneous=True, row_spacing=8, column_spacing=8)
            for choice, tip in choices:
                b = Gtk.Button(child=drawn(iconset.file_of(choice), 56), tooltip_text=tip, css_classes=["flat", "icon-choice", *(["on"] if choice == now else [])])
                b.connect("clicked", lambda _b, c=choice: take(c))
                flow.append(b)
            return flow
        page = box(vertical=True, spacing=14, margin_top=6, margin_bottom=20, margin_start=20, margin_end=20)
        own = iconset.variants(name)
        if own:
            page.append(label("This application", "heading"))
            page.append(grid(own))
        page.append(label("All icons of Ashref OS", "heading"))
        page.append(grid([(c, c.rpartition(".")[2]) for c in iconset.all_ours()]))
        foot = box(button(label="Back to the set", click=lambda: take(None)), button(label="Choose a picture…", click=picture, css=("suggested-action",)),
                   spacing=10, halign=Gtk.Align.END, margin_top=10, margin_bottom=14, margin_end=20)
        foot.get_first_child().set_sensitive(bool(now))
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        view.add_top_bar(Adw.HeaderBar())
        view.add_bottom_bar(foot)
        d.set_child(view)
        d.present(self.app.win if hasattr(self.app, "win") else self.app.get_active_window())
