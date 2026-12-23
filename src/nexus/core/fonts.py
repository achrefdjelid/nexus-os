"""The typeface of the interface: which one, how heavy, how large and how it is put on the pixels."""
from __future__ import annotations

# One typeface for the whole system, in every template. Quicksand: wide, round and soft.
FACES = (("ashref", "Ashref (Quicksand)", "Quicksand"), ("inter", "Inter", "Inter"), ("roboto", "Roboto", "Roboto"),
         ("manrope", "Manrope", "Manrope"), ("open-sans", "Open Sans", "Open Sans"))
WEIGHTS = (("regular", "Light", 400), ("medium", "Normal", 500), ("semibold", "Strong", 600))
PANGO = {400: "", 500: "Medium", 600: "Semi-Bold"}


def family(settings) -> str:
    return next(f for k, _t, f in FACES if k == settings.get("appearance.typeface"))


def weight(settings) -> int:
    return next(w for k, _t, w in WEIGHTS if k == settings.get("appearance.font_weight"))


def name(settings) -> str:
    """The way GTK and GSettings write a font: family, weight, size."""
    return " ".join(p for p in (family(settings), PANGO[weight(settings)], str(settings.get("appearance.font_size"))) if p)


def crisp(settings, scales: list[float]) -> bool:
    """Whether letters are fitted to the pixels. That makes them sharp on an ordinary display, where a stroke is about one pixel
    wide; on a scaled one there are pixels enough, and fitting would only spoil the shapes."""
    choice = settings.get("appearance.font_sharp")
    return choice == "sharp" or choice == "auto" and all(s == 1 for s in scales)


def css(settings) -> str:
    return f'window {{ font-family: "{family(settings)}", "Vazirmatn", "Noto Sans", sans-serif; font-weight: {weight(settings)}; }}\n'
