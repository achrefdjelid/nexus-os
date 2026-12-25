"""Start the night light with the temperature of the settings, or tell the one that runs a new temperature ("again")."""
import os
import signal
import sys
from pathlib import Path

from ..core.config import Settings

at = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "ashref-night"
at.write_text(f"{Settings().get('display.night_temperature')}\n")
if "again" in sys.argv:
    os.kill(int(os.environ["MAINPID"]), signal.SIGHUP)
else:
    os.execv("/usr/lib/ashref/ashref-night", ["ashref-night", str(at)])
