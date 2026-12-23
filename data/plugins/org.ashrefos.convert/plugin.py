"""Example Ashref OS plugin: launcher results.

`search(text)` is called as the user types in the launcher. Return a list of dictionaries:
    {"title": str, "subtitle": str, "icon": icon name, "command": [program, argument, ...]}
The command runs when the user picks the result. Nothing here touches the network.
"""
import re

# factor to the base unit of each group
LENGTH = {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0, "in": 0.0254, "ft": 0.3048, "yd": 0.9144, "mi": 1609.344}
MASS = {"mg": 1e-6, "g": 0.001, "kg": 1.0, "t": 1000.0, "oz": 0.028349523125, "lb": 0.45359237}
VOLUME = {"ml": 0.001, "l": 1.0, "tsp": 0.00492892159375, "tbsp": 0.01478676478125, "cup": 0.2365882365, "pt": 0.473176473, "gal": 3.785411784}
DATA = {"b": 1.0, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12, "kib": 1024.0, "mib": 1024.0 ** 2, "gib": 1024.0 ** 3, "tib": 1024.0 ** 4}
TIME = {"s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0, "wk": 604800.0}
GROUPS = (LENGTH, MASS, VOLUME, DATA, TIME)
ALIASES = {"meter": "m", "meters": "m", "metre": "m", "metres": "m", "kilometer": "km", "kilometers": "km", "kilometre": "km", "kilometres": "km",
           "mile": "mi", "miles": "mi", "inch": "in", "inches": "in", "foot": "ft", "feet": "ft", "yard": "yd", "yards": "yd", "gram": "g", "grams": "g",
           "kilogram": "kg", "kilograms": "kg", "kilo": "kg", "kilos": "kg", "pound": "lb", "pounds": "lb", "lbs": "lb", "ounce": "oz", "ounces": "oz",
           "liter": "l", "liters": "l", "litre": "l", "litres": "l", "gallon": "gal", "gallons": "gal", "cups": "cup", "pint": "pt", "pints": "pt",
           "second": "s", "seconds": "s", "sec": "s", "minute": "min", "minutes": "min", "hour": "h", "hours": "h", "hr": "h", "day": "d", "days": "d",
           "week": "wk", "weeks": "wk", "celsius": "c", "fahrenheit": "f", "kelvin": "k", "°c": "c", "°f": "f"}
QUERY = re.compile(r"\s*(-?\d+(?:[.,]\d+)?)\s*([a-z°]+)\s+(?:to|in|as|->)\s+([a-z°]+)\s*", re.I)


def unit(name: str) -> str:
    name = name.lower()
    return ALIASES.get(name, name)


def temperature(value: float, src: str, dst: str) -> float:
    kelvin = {"c": value + 273.15, "f": (value - 32) * 5 / 9 + 273.15, "k": value}[src]
    return {"c": kelvin - 273.15, "f": (kelvin - 273.15) * 9 / 5 + 32, "k": kelvin}[dst]


def convert(text: str) -> tuple[float, str, float, str] | None:
    m = QUERY.fullmatch(text)
    if not m:
        return None
    value, src, dst = float(m.group(1).replace(",", ".")), unit(m.group(2)), unit(m.group(3))
    if {src, dst} <= {"c", "f", "k"}:
        return value, src, temperature(value, src, dst), dst
    for group in GROUPS:
        if src in group and dst in group:
            return value, src, value * group[src] / group[dst], dst
    return None


def pretty(number: float) -> str:
    text = f"{number:,.6g}" if abs(number) >= 1e6 or (number and abs(number) < 1e-3) else f"{number:,.4f}".rstrip("0").rstrip(".")
    return text or "0"


def search(text: str) -> list[dict]:
    found = convert(text)
    if not found:
        return []
    value, src, result, dst = found
    names = {"c": "°C", "f": "°F", "k": "K"}
    answer = f"{pretty(result)} {names.get(dst, dst)}"
    return [{"title": answer, "subtitle": f"{pretty(value)} {names.get(src, src)} · press Enter to copy", "icon": "accessories-calculator-symbolic",
             "command": ["wl-copy", "--", answer]}]
