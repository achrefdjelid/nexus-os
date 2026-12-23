"""How each template is built: not its colours, but where things are and what shape they have.

A template (nexus.core.looks) chooses one form for each part of the system. The names are read by the code that builds the part:

    nav       the places of an application window (nexus.core.frame): a list at the side, a capsule, tabs, a rail, keys at the foot
    menu      the applications menu (nexus.shell.launcher)
    quick     the switches of the Control Center (nexus.shell.quick)
    clock, gauge, graph    the widgets of the desktop (nexus.shell.widgets), and the drawings of the System Hub
    hub       the arrangement of the System Hub (nexus.apps.hub)
    shelf     an application in the Store (nexus.apps.store)
    side      the side panel (nexus.shell.side)
    controls  where a window has its buttons"""
from __future__ import annotations

RIGHT, LEFT = ":minimize,maximize,close", "close,minimize,maximize:"
PLAIN = {"nav": "side", "menu": "panel", "quick": "tiles", "clock": "dial", "gauge": "ring", "graph": "area", "hub": "classic", "shelf": "tile", "side": "panel", "controls": RIGHT}
FORMS = {
    "ashref": {},
    "clear": {"nav": "capsule", "menu": "sheet", "quick": "switches", "clock": "digits", "gauge": "tube", "graph": "area", "hub": "capsule", "shelf": "row", "side": "pieces", "controls": LEFT},
    "aurora": {"nav": "bubbles", "menu": "bubbles", "quick": "bubbles", "clock": "orb", "gauge": "orb", "graph": "pills", "hub": "orbs", "shelf": "orb", "side": "bubbles"},
    "clay": {"nav": "blocks", "menu": "blocks", "quick": "keys", "clock": "flip", "gauge": "ticks", "graph": "bars", "hub": "blocks", "shelf": "row", "side": "blocks"},
    "ember": {"nav": "foot", "menu": "column", "quick": "cards", "clock": "thin", "gauge": "knob", "graph": "line", "hub": "rooms", "shelf": "card", "side": "bubbles"},
    "skyline": {"nav": "tabs", "menu": "poster", "quick": "round", "clock": "date", "gauge": "bar", "graph": "area", "hub": "hero", "shelf": "poster", "side": "panel"},
    "orbit": {"nav": "rail", "menu": "theatre", "quick": "stack", "clock": "halo", "gauge": "halo", "graph": "glow", "hub": "featured", "shelf": "poster", "side": "labels"},
    "velvet": {"nav": "fade", "menu": "list", "quick": "pills", "clock": "welcome", "gauge": "line", "graph": "marker", "hub": "welcome", "shelf": "row", "side": "text"},
    "atelier": {"nav": "tray", "menu": "desk", "quick": "wells", "clock": "roman", "gauge": "cell", "graph": "steps", "hub": "gallery", "shelf": "disc", "side": "discs"},
    "denim": {"nav": "pads", "menu": "pads", "quick": "capsules", "clock": "sunken", "gauge": "trough", "graph": "pills", "hub": "mosaic", "shelf": "pill", "side": "pads", "controls": LEFT},
    "haven": {"nav": "rooms", "menu": "rooms", "quick": "devices", "clock": "home", "gauge": "slide", "graph": "line", "hub": "devices", "shelf": "device", "side": "panel"},
    "monolith": {"nav": "slabs", "menu": "stack", "quick": "slabs", "clock": "slab", "gauge": "donut", "graph": "bars", "hub": "stack", "shelf": "slab", "side": "slabs"},
    "onyx": {"nav": "lens", "menu": "lens", "quick": "lenses", "clock": "lens", "gauge": "vial", "graph": "glow", "hub": "lenses", "shelf": "lens", "side": "bubbles", "controls": LEFT},
}


def of(settings, part: str) -> str:
    return (PLAIN | FORMS.get(settings.get("appearance.template"), {}))[part]
