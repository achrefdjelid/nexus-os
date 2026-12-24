"""How each template is built: not its colours, but where things are and what shape they have.

A template (ashref.core.looks) chooses one form for each part of the system. The names are read by the code that builds the part:

    nav       the places of an application window (ashref.core.frame): a list at the side, a capsule, tabs, a rail, keys at the foot
    menu      the applications menu (ashref.shell.launcher)
    quick     the switches of the Control Center (ashref.shell.quick)
    clock, gauge, graph    the widgets of the desktop (ashref.shell.widgets), and the drawings of the System Hub
    hub       the arrangement of the System Hub (ashref.apps.hub)
    shelf     an application in the Store (ashref.apps.store)
    side      the side panel (ashref.shell.side)
    spaces    a workspace on the first page of Workspace (ashref.apps.workspace)
    browser   the tabs, the address and the first page of the browser (ashref.apps.browser, ashref.core.startpage)
    controls  where a window has its buttons"""
from __future__ import annotations

RIGHT, LEFT = ":minimize,maximize,close", "close,minimize,maximize:"
PLAIN = {"nav": "side", "menu": "panel", "quick": "tiles", "clock": "dial", "gauge": "ring", "graph": "area", "hub": "classic", "shelf": "tile", "side": "panel", "controls": RIGHT, "spaces": "cards", "browser": "rail"}
FORMS = {
    "ashref": {"spaces": "shelf", "browser": "rail"},
    "atelier": {"nav": "tray", "menu": "desk", "quick": "wells", "clock": "roman", "gauge": "cell", "graph": "steps", "hub": "gallery", "shelf": "disc", "side": "discs", "spaces": "cards", "browser": "tray"},
    "denim": {"nav": "pads", "menu": "pads", "quick": "capsules", "clock": "sunken", "gauge": "trough", "graph": "pills", "hub": "mosaic", "shelf": "pill", "side": "pads", "controls": LEFT, "spaces": "orbs", "browser": "pads"},
    "haven": {"nav": "rooms", "menu": "rooms", "quick": "devices", "clock": "home", "gauge": "slide", "graph": "line", "hub": "devices", "shelf": "device", "side": "panel", "spaces": "cards", "browser": "chips"},
    "monolith": {"nav": "slabs", "menu": "stack", "quick": "slabs", "clock": "slab", "gauge": "donut", "graph": "bars", "hub": "stack", "shelf": "slab", "side": "slabs", "spaces": "rows", "browser": "slabs"},
    "onyx": {"nav": "lens", "menu": "lens", "quick": "lenses", "clock": "lens", "gauge": "vial", "graph": "glow", "hub": "lenses", "shelf": "lens", "side": "bubbles", "controls": LEFT, "spaces": "orbs", "browser": "lens"},
    "clear": {"nav": "capsule", "menu": "sheet", "quick": "switches", "clock": "digits", "gauge": "tube", "graph": "area", "hub": "capsule", "shelf": "row", "side": "pieces", "controls": LEFT, "spaces": "rows", "browser": "capsule"},
    "aurora": {"nav": "bubbles", "menu": "bubbles", "quick": "bubbles", "clock": "orb", "gauge": "orb", "graph": "pills", "hub": "orbs", "shelf": "orb", "side": "bubbles", "spaces": "orbs", "browser": "bubbles"},
    "clay": {"nav": "blocks", "menu": "blocks", "quick": "keys", "clock": "flip", "gauge": "ticks", "graph": "bars", "hub": "blocks", "shelf": "row", "side": "blocks", "spaces": "shelf", "browser": "blocks"},
    "liquid": {"nav": "stream", "menu": "stream", "quick": "drops", "clock": "filled", "gauge": "fluid", "graph": "area", "hub": "glass", "shelf": "orb", "side": "panel", "controls": LEFT, "spaces": "orbs", "browser": "stream"},
    "ember": {"nav": "foot", "menu": "column", "quick": "cards", "clock": "thin", "gauge": "knob", "graph": "line", "hub": "rooms", "shelf": "card", "side": "bubbles", "spaces": "cards", "browser": "foot"},
}


def of(settings, part: str) -> str:
    return (PLAIN | FORMS.get(settings.get("appearance.template"), {}))[part]
