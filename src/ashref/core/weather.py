"""The weather, from Open-Meteo (open-meteo.com): no account, no key. What is typed in the search is sent there, and the place that was
chosen, rounded to about a kilometre. Where the computer is gets looked up only by `here()`, when somebody presses "Use my location". The application, the bar and the widget share one answer,
kept for half an hour."""
from __future__ import annotations

import datetime as dt
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from . import paths

FILE = paths.CACHE / "weather.json"
FORECAST, PLACES = "https://api.open-meteo.com/v1/forecast", "https://geocoding-api.open-meteo.com/v1/search"
HERE = "https://get.geojs.io/v1/ip/geo.json"
AGENT = {"User-Agent": "AshrefOS"}
FRESH, OLD = 1800, 6 * 3600                    # seconds: when to ask again; when an answer is too old to be shown
MOST = 2_000_000

# WMO code -> words, scene (core/sky.py), icon by day, icon by night
_SUN, _FEW, _GREY, _FOG = ("weather-clear", "weather-clear-night"), ("weather-few-clouds", "weather-few-clouds-night"), ("weather-overcast",) * 2, ("weather-fog",) * 2
_DRIP, _RAIN, _SNOW, _STORM = ("weather-showers-scattered",) * 2, ("weather-showers",) * 2, ("weather-snow",) * 2, ("weather-storm",) * 2
CODES = {0: ("Clear", "clear", _SUN), 1: ("Mostly clear", "few", _FEW), 2: ("Partly cloudy", "few", _FEW), 3: ("Overcast", "cloudy", _GREY), 45: ("Fog", "fog", _FOG), 48: ("Freezing fog", "fog", _FOG),
         51: ("Light drizzle", "rain", _DRIP), 53: ("Drizzle", "rain", _DRIP), 55: ("Heavy drizzle", "rain", _RAIN), 56: ("Freezing drizzle", "rain", _DRIP), 57: ("Freezing drizzle", "rain", _RAIN),
         61: ("Light rain", "rain", _DRIP), 63: ("Rain", "rain", _RAIN), 65: ("Heavy rain", "rain", _RAIN), 66: ("Freezing rain", "rain", _RAIN), 67: ("Freezing rain", "rain", _RAIN),
         71: ("Light snow", "snow", _SNOW), 73: ("Snow", "snow", _SNOW), 75: ("Heavy snow", "snow", _SNOW), 77: ("Snow grains", "snow", _SNOW), 80: ("Light showers", "rain", _DRIP), 81: ("Showers", "rain", _RAIN),
         82: ("Heavy showers", "rain", _RAIN), 85: ("Snow showers", "snow", _SNOW), 86: ("Heavy snow showers", "snow", _SNOW), 95: ("Thunderstorm", "storm", _STORM), 96: ("Thunderstorm with hail", "storm", _STORM), 99: ("Thunderstorm with hail", "storm", _STORM)}


class NoAnswer(Exception):
    """Open-Meteo could not be reached, or answered with something else."""


def words(code: int) -> str:
    return CODES.get(code, CODES[3])[0]


def scene(code: int) -> str:
    return CODES.get(code, CODES[3])[1]


def icon(code: int, day: bool = True) -> str:
    return CODES.get(code, CODES[3])[2][0 if day else 1] + "-symbolic"


def _get(address: str, asked: dict) -> dict:
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{address}?{urllib.parse.urlencode(asked)}", headers=AGENT), timeout=15) as r:
            found = json.loads(r.read(MOST))
    except urllib.error.HTTPError as e:            # it was reached, and refused
        raise NoAnswer("The weather service gave no answer. Try again later.") from e
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise NoAnswer("The weather service can't be reached. Is this computer online?") from e
    if not isinstance(found, dict) or found.get("error"):
        raise NoAnswer("The weather service gave no answer for this place.")
    return found


def places(name: str) -> list[dict]:
    """Towns with that name: [{"name", "region", "lat", "lon"}]"""
    if len(name.strip()) < 2:
        return []
    out = []
    for r in _get(PLACES, {"name": name.strip(), "count": 8, "language": "en", "format": "json"}).get("results") or []:
        region = ", ".join(dict.fromkeys(x for x in (r.get("admin1"), r.get("country")) if x and x != r["name"]))
        out.append({"name": str(r["name"]), "region": region, "lat": round(float(r["latitude"]), 2), "lon": round(float(r["longitude"]), 2)})
    return out


def here() -> dict:
    """The town this internet address belongs to, as geojs.io knows it. It is the town of the provider's line, so it can be the next one."""
    try:
        found = _get(HERE, {})
    except NoAnswer as e:
        raise NoAnswer("Your location can't be looked up now. Type the name of your town instead.") from e
    try:
        lat, lon = round(float(found["latitude"]), 2), round(float(found["longitude"]), 2)
    except (KeyError, TypeError, ValueError) as e:
        raise NoAnswer("Your location wasn't found. Type the name of your town instead.") from e
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise NoAnswer("Your location wasn't found. Type the name of your town instead.")
    name = str(found.get("city") or found.get("region") or found.get("country") or "Here")[:80]
    return {"name": name, "region": ", ".join(dict.fromkeys(str(x)[:80] for x in (found.get("region"), found.get("country")) if x and x != name)), "lat": lat, "lon": lon}


def understand(raw: dict, place: dict, unit: str) -> dict:
    """The answer in the form the rest of the system uses. Times are those of the place."""
    try:
        now, hours, days = raw["current"], raw["hourly"], raw["daily"]
        out = {"place": place, "unit": unit, "time": time.time(), "offset": int(raw.get("utc_offset_seconds", 0)),
               "now": {"temp": round(now["temperature_2m"]), "feels": round(now["apparent_temperature"]), "humidity": round(now["relative_humidity_2m"]), "wind": round(now["wind_speed_10m"]),
                       "from": round(now["wind_direction_10m"]), "code": int(now["weather_code"]), "day": bool(now["is_day"])}, "hours": [], "days": []}
        start = now["time"][:13]
        for i, t in enumerate(hours["time"]):
            if t[:13] >= start and len(out["hours"]) < 24 and hours["temperature_2m"][i] is not None:
                out["hours"].append({"time": t[11:16], "temp": round(hours["temperature_2m"][i]), "code": int(hours["weather_code"][i] or 0), "rain": int(hours["precipitation_probability"][i] or 0), "day": bool(hours["is_day"][i])})
        for i, t in enumerate(days["time"]):
            if days["temperature_2m_max"][i] is not None:
                out["days"].append({"date": t, "high": round(days["temperature_2m_max"][i]), "low": round(days["temperature_2m_min"][i]), "code": int(days["weather_code"][i] or 0), "rain": int(days["precipitation_probability_max"][i] or 0),
                                    "uv": round(days["uv_index_max"][i] or 0), "sunrise": days["sunrise"][i][11:16], "sunset": days["sunset"][i][11:16]})
        if not out["days"] or not out["hours"]:
            raise ValueError("empty")
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise NoAnswer("The weather service answered with something this version doesn't understand.") from e
    return out


def ask(place: dict, unit: str = "celsius") -> dict:
    """Ask now, and keep the answer. Takes a moment: not for the main loop."""
    raw = _get(FORECAST, {"latitude": place["lat"], "longitude": place["lon"], "timezone": "auto", "forecast_days": 7, "temperature_unit": unit, "wind_speed_unit": "mph" if unit == "fahrenheit" else "kmh",
                          "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m,wind_direction_10m",
                          "hourly": "temperature_2m,weather_code,precipitation_probability,is_day",
                          "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,uv_index_max,precipitation_probability_max"})
    out = understand(raw, place, unit)
    paths.atomic_write(FILE, json.dumps(out))
    return out


def says_something(found: dict, oldest: float = OLD) -> bool:
    """Is this answer young enough to be shown?"""
    return 0 <= time.time() - found["time"] < oldest


def kept(place: dict, unit: str = "celsius", oldest: float = OLD) -> dict | None:
    """The last answer, when it is for this place and not too old."""
    try:
        out = json.loads(FILE.read_text())
        return out if out["place"] == place and out["unit"] == unit and says_something(out, oldest) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def get(place: dict, unit: str = "celsius") -> dict:
    """The weather there: the kept answer while it is fresh, else a new one, else the old one while it still says something."""
    if found := kept(place, unit, FRESH):
        return found
    try:
        return ask(place, unit)
    except NoAnswer:
        if found := kept(place, unit):
            return found
        raise


def degrees(value: int) -> str:
    return f"{value}°".replace("-", "−")


def compass(angle: int) -> str:
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[round(angle / 45) % 8]


def its_day(found: dict) -> dt.date:
    """The date in the town when it was asked: there it may be tomorrow already."""
    return (dt.datetime.fromtimestamp(found["time"], dt.timezone.utc) + dt.timedelta(seconds=found["offset"])).date()


def day_name(date: str, today: dt.date | None = None) -> str:
    d, today = dt.date.fromisoformat(date), today or dt.date.today()
    return "Today" if d == today else "Tomorrow" if d == today + dt.timedelta(days=1) else d.strftime("%A")
