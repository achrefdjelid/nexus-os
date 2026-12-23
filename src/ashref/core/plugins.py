"""Plugins: folders with a manifest.json and a Python module, loaded into the shell.

A plugin runs with the user's full permissions, like any program they start. That is why nothing is loaded until the
user turns it on in Settings, and a plugin that raises is disabled for the session without taking the shell down.

manifest.json: {"id": "org.example.thing", "name": "...", "description": "...", "version": "1.0", "module": "plugin.py",
                "provides": ["widget", "search", "toggle"]}
The module defines any of:
  widget() -> Gtk.Widget                          shown on the desktop
  search(text: str) -> list[dict]                 results: {"title", "subtitle", "icon", "command": [argv]}
  toggle() -> {"title", "icon", "get": fn, "set": fn}   shown in quick settings
"""
from __future__ import annotations

import importlib.util
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

from . import paths

log = logging.getLogger("ashref.plugins")
ID = re.compile(r"[a-zA-Z0-9_-]+(\.[a-zA-Z0-9_-]+)+")
KINDS = ("widget", "search", "toggle")


@dataclass
class Plugin:
    id: str
    name: str
    description: str
    version: str
    folder: Path
    module: str
    provides: list[str]
    system: bool = False
    code: ModuleType | None = field(default=None, repr=False)
    error: str = ""


def parse_manifest(folder: Path, system: bool = False) -> Plugin:
    m = json.loads((folder / "manifest.json").read_text("utf-8"))
    if not isinstance(m, dict) or not ID.fullmatch(str(m.get("id", ""))):
        raise ValueError("the id must look like org.example.name")
    module = str(m.get("module", "plugin.py"))
    if "/" in module or not module.endswith(".py"):
        raise ValueError("module must be a .py file in the plugin folder")
    provides = m.get("provides", [])
    if not provides or any(p not in KINDS for p in provides):
        raise ValueError(f"provides must list at least one of {', '.join(KINDS)}")
    return Plugin(m["id"], str(m.get("name", m["id"])), str(m.get("description", "")), str(m.get("version", "")),
                  folder, module, list(provides), system)


def discover(folders: list[tuple[Path, bool]] | None = None) -> list[Plugin]:
    folders = folders or [(paths.SHARE / "plugins", True), (paths.DATA / "plugins", False)]
    found: dict[str, Plugin] = {}
    for base, system in folders:
        for d in sorted(base.iterdir()) if base.is_dir() else []:
            if (d / "manifest.json").is_file():
                try:
                    p = parse_manifest(d, system)
                    found.setdefault(p.id, p)
                except (ValueError, OSError) as e:
                    log.warning("ignoring plugin %s: %s", d, e)
    return list(found.values())


class Host:
    def __init__(self):
        self.active: dict[str, Plugin] = {}

    def sync(self, enabled: list[str], available: list[Plugin]) -> None:
        self.active = {i: p for i, p in self.active.items() if i in enabled}
        for p in available:
            if p.id in enabled and p.id not in self.active:
                try:
                    spec = importlib.util.spec_from_file_location("ashref_plugin_" + re.sub(r"\W", "_", p.id), p.folder / p.module)
                    p.code = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(p.code)
                    self.active[p.id] = p
                except Exception as e:
                    p.error = f"{type(e).__name__}: {e}"
                    log.exception("plugin %s failed to load", p.id)

    def call(self, kind: str, *args) -> list[tuple[Plugin, object]]:
        out = []
        for p in list(self.active.values()):
            if kind in p.provides and hasattr(p.code, kind):
                try:
                    out.append((p, getattr(p.code, kind)(*args)))
                except Exception as e:
                    p.error = f"{type(e).__name__}: {e}"
                    log.exception("plugin %s failed in %s; disabled for this session", p.id, kind)
                    self.active.pop(p.id, None)
        return out
