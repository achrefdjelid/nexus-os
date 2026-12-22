"""Start wlsunset with a constant colour temperature."""
import os

from ..core.config import Settings

t = Settings().get("display.night_temperature")
# A "day" that lasts one minute keeps the night temperature on until the service is stopped.
os.execvp("wlsunset", ["wlsunset", "-t", str(t), "-T", str(t + 100), "-S", "23:58", "-s", "00:00", "-d", "1"])
