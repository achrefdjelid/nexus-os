#!/usr/bin/env python3
"""Write the colours of the text editor for every template (data/styles), from the template's own table."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ashref.core import looks, theme  # noqa: E402

for name, look in looks.LOOKS.items():
    if name == "ashref":
        continue                                            # ashref-dark.xml and ashref-light.xml
    for scheme, parent in (("dark", "Adwaita-dark"), ("light", "Adwaita")):
        t = theme.tokens(scheme, look.accent, look=name)
        line = theme._mix(t["view"], t["fg"], 0.07)
        number = next(c for c in (theme._mix(t["view"], t["fg"], n / 20) for n in range(6, 21)) if theme.contrast(c, t["view"]) >= 4.5)
        (ROOT / "data/styles" / f"ashref-{name}-{scheme}.xml").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<style-scheme id="ashref-{name}-{scheme}" name="{look.name} {scheme}" parent-scheme="{parent}" version="1.0">
  <style name="text" foreground="{t['fg']}" background="{t['view']}"/>
  <style name="selection" foreground="{t['accent-ink']}" background="{t['accent']}"/>
  <style name="cursor" foreground="{t['accent-text']}"/>
  <style name="current-line" background="{line}"/>
  <style name="current-line-number" foreground="{t['fg']}" background="{line}" bold="true"/>
  <style name="line-numbers" foreground="{number}" background="{t['view']}"/>
</style-scheme>
""")
