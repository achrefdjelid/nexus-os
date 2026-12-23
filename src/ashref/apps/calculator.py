"""Calculator: type or tap an expression; exact decimal arithmetic with functions, memory of the last answer and a history."""
from __future__ import annotations

import sys
from decimal import Decimal

from ..core import calc
from ..core.ui import Adw, Gdk, Gtk, AshrefApp, Pango, box, button, label

KEYS = [  # label, text to insert (or command), style
    [("sin", "sin(", "fn"), ("cos", "cos(", "fn"), ("tan", "tan(", "fn"), ("ln", "ln(", "fn"), ("log", "log(", "fn")],
    [("√", "sqrt(", "fn"), ("x²", "^2", "fn"), ("xʸ", "^", "fn"), ("π", "pi", "fn"), ("e", "e", "fn")],
    [("C", "clear", "fn"), ("(", "(", "fn"), (")", ")", "fn"), ("%", "%", "fn"), ("÷", "/", "op")],
    [("7", "7", ""), ("8", "8", ""), ("9", "9", ""), ("n!", "!", "fn"), ("×", "*", "op")],
    [("4", "4", ""), ("5", "5", ""), ("6", "6", ""), ("Ans", "ans", "fn"), ("−", "-", "op")],
    [("1", "1", ""), ("2", "2", ""), ("3", "3", ""), ("⌫", "back", "fn"), ("+", "+", "op")],
    [("0", "0", ""), (".", ".", ""), ("±", "negate", "fn"), ("=", "equals", "go")],
]


class Calculator(AshrefApp):
    name = "Calculator"
    size = (400, 640)

    def build(self):
        self.ans = Decimal(0)
        self.degrees = True
        self.entry = Gtk.Entry(placeholder_text="Type a calculation", css_classes=["calc-input"], xalign=1, hexpand=True)
        self.entry.connect("changed", lambda *_: self.preview())
        self.entry.connect("activate", lambda *_: self.equals())
        self.result = label("0", ("calc-result",), xalign=1, selectable=True, ellipsize=Pango.EllipsizeMode.END)
        self.note = label("", ("dim", "small"), xalign=1)
        grid = Gtk.Grid(row_spacing=7, column_spacing=7, row_homogeneous=True, column_homogeneous=True, vexpand=True,
                        margin_start=14, margin_end=14, margin_bottom=14, margin_top=6)
        for r, row in enumerate(KEYS):
            col = 0
            for text, what, style in row:
                b = Gtk.Button(label=text, css_classes=["calc-key"] + ([style] if style else []))
                b.set_focus_on_click(False)
                b.connect("clicked", lambda _b, what=what: self.press(what))
                width = 2 if what == "equals" else 1
                grid.attach(b, col, r, width, 1)
                col += width
        self.history = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        self.history.connect("row-activated", lambda _l, row: (self.entry.set_text(row.expr), self.entry.set_position(-1), self.pop.popdown()))
        self.history.set_placeholder(label("Your calculations appear here.", "dim", xalign=0.5, margin_top=24, margin_bottom=24, margin_start=24, margin_end=24))
        self.pop = Gtk.Popover(child=Gtk.ScrolledWindow(child=self.history, propagate_natural_height=True, max_content_height=360, min_content_width=300,
                                                        hscrollbar_policy=Gtk.PolicyType.NEVER))
        header = Adw.HeaderBar()
        header.pack_start(Gtk.MenuButton(icon_name="document-open-recent-symbolic", popover=self.pop, tooltip_text="History"))
        self.mode = Gtk.ToggleButton(label="DEG", tooltip_text="Angles in degrees or radians", css_classes=["flat"])
        self.mode.connect("toggled", self.toggle_mode)
        header.pack_end(self.mode)
        display = box(self.entry, self.result, self.note, vertical=True, spacing=2, css=("calc-display",))
        w = self.window(box(display, grid, vertical=True), header)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        w.add_controller(keys)
        self.entry.grab_focus()
        return w

    def toggle_mode(self, b):
        self.degrees = not b.get_active()
        b.set_label("DEG" if self.degrees else "RAD")
        self.preview()

    def on_key(self, _c, key, _code, state):
        if key == Gdk.KEY_Escape:
            self.press("clear")
            return True
        if not self.entry.has_focus() and not (state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK)):
            self.entry.grab_focus_without_selecting()
        return False

    def press(self, what: str):
        e = self.entry
        if what == "clear":
            e.set_text("")
        elif what == "equals":
            self.equals()
        elif what == "back":
            pos = e.get_position()
            if pos > 0:
                e.delete_text(pos - 1, pos)
        elif what == "negate":
            text = e.get_text()
            e.set_text(text[2:-1] if text.startswith("-(") and text.endswith(")") else f"-({text})" if text else "-")
            e.set_position(-1)
        else:
            pos = e.get_position()
            e.insert_text(what, pos)
            e.set_position(pos + len(what))
        e.grab_focus_without_selecting()

    def show(self, text: str):
        """Put a result on the display, in smaller type when it is long, so that no digit is cut off."""
        self.result.set_label(text)
        for name, on in (("long", 13 < len(text) <= 17), ("longer", len(text) > 17)):
            self.result.add_css_class(name) if on else self.result.remove_css_class(name)

    def compute(self) -> Decimal | None:
        text = self.entry.get_text().strip()
        return calc.evaluate(text, self.degrees, self.ans) if text else None

    def preview(self):
        try:
            value = self.compute()
            self.show(calc.pretty(value) if value is not None else calc.pretty(self.ans))
            self.result.remove_css_class("dim")
            self.note.set_label("")
        except calc.CalcError:
            self.result.add_css_class("dim")  # the expression is incomplete while typing; say why only on "="

    def equals(self):
        text = self.entry.get_text().strip()
        if not text:
            return
        try:
            value = self.compute()
        except calc.CalcError as e:
            self.note.set_label(str(e))
            return
        self.ans = value
        shown = calc.pretty(value)
        row = Gtk.ListBoxRow(child=box(label(text, "dim", xalign=1, ellipsize=Pango.EllipsizeMode.START), label(shown, "heading", xalign=1),
                                       vertical=True, margin_top=8, margin_bottom=8, margin_start=12, margin_end=12))
        row.expr = text
        self.history.prepend(row)
        self.show(shown)
        self.result.remove_css_class("dim")
        self.note.set_label(f"{text} =")
        self.entry.set_text("")


def main() -> int:
    return Calculator().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
