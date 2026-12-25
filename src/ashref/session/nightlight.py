"""Start the night light with the temperature of the settings, or tell the one that runs a new temperature ("again"). Switched off, it
goes back to daylight as slowly as it came and then ends by itself."""
import os
import signal
import sys
from pathlib import Path

from ..core.config import Settings

at = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "ashref-night"
s = Settings()
at.write_text(f"{s.get('display.night_temperature')}\n" if s.get("display.night_light") else "6500 end\n")
if "again" in sys.argv:
    os.kill(int(os.environ["MAINPID"]), signal.SIGHUP)
else:
    os.execv("/usr/lib/ashref/ashref-night", ["ashref-night", str(at)])
