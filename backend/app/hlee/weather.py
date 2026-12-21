"""HLEE real-time weather: Open-Meteo (free, no API key).

Backend-cached fetch with timeout; stale-cache and labelled simulated
fallback. Real observed values are never fabricated: every payload
carries `source` (open_meteo | open_meteo_stale_cache |
fallback_simulated) and the provider observation timestamp.
"""
from __future__ import annotations
import json, time, urllib.parse, urllib.request

DEFAULT_LAT, DEFAULT_LON, DEFAULT_LABEL = 40.6782, -73.9442, "Brooklyn, NY"
CACHE_TTL_S = 600
_cache: dict = {}

# WMO weather codes (Open-Meteo) -> (HLEE weather, condition label)
WMO = {
    0: ("clear", "Clear sky"), 1: ("clear", "Mainly clear"),
    2: ("partly_cloudy", "Partly cloudy"), 3: ("overcast", "Overcast"),
    45: ("fog", "Fog"), 48: ("fog", "Depositing rime fog"),
    51: ("mist", "Light drizzle"), 53: ("light_rain", "Drizzle"),
    55: ("light_rain", "Dense drizzle"), 56: ("light_rain", "Freezing drizzle"),
    57: ("light_rain", "Freezing drizzle"),
    61: ("light_rain", "Slight rain"), 63: ("light_rain", "Rain"),
    65: ("heavy_rain", "Heavy rain"), 66: ("light_rain", "Freezing rain"),
    67: ("heavy_rain", "Freezing rain"),
    71: ("snow", "Slight snow"), 73: ("snow", "Snow"), 75: ("snow", "Heavy snow"),
    77: ("snow", "Snow grains"),
    80: ("light_rain", "Slight rain showers"), 81: ("heavy_rain", "Rain showers"),
    82: ("heavy_rain", "Violent rain showers"),
    85: ("snow", "Snow showers"), 86: ("snow", "Heavy snow showers"),
    95: ("thunderstorm", "Thunderstorm"),
    96: ("thunderstorm", "Thunderstorm with hail"),
    99: ("thunderstorm", "Thunderstorm with heavy hail"),
}

def map_wmo(code, cloud_cover=None, is_day=True):
    weather, label = WMO.get(int(code) if code is not None else -1,
                             ("partly_cloudy", "Unknown conditions"))
    # Refine clear-sky states by measured cloud cover.
    if weather == "clear" and cloud_cover is not None:
        if cloud_cover >= 70: weather = "overcast"
        elif cloud_cover >= 35: weather = "partly_cloudy"
    return weather, label

def conditions_for(weather, temperature_c=None, wind_kmh=None, is_day=True,
                   cloud_cover=None):
    """Biologically meaningful condition tags for the affinity engine."""
    c = set()
    if weather in ("light_rain", "heavy_rain", "thunderstorm", "mist"):
        c.add("rain")
    if weather == "heavy_rain": c.add("heavy_rain")
    if weather == "thunderstorm": c.add("thunderstorm")
    if weather == "snow": c.add("snow")
    if weather in ("fog", "mist"): c.add("fog")
    if weather == "sandstorm": c.add("sandstorm")
    if weather == "clear" and is_day and (cloud_cover is None or cloud_cover < 35):
        c.add("sunny")
    if weather in ("clear", "partly_cloudy"): c.add("clear")
    if wind_kmh is not None and wind_kmh >= 25: c.add("wind")
    if temperature_c is not None:
        if temperature_c >= 30: c.add("heat")
        if temperature_c <= 0: c.add("cold")
    if not is_day: c.add("night")
    return sorted(c)

def _fetch(lat, lon):
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "timezone": "auto",
        "forecast_days": 2,
        "current": ("temperature_2m,relative_humidity_2m,apparent_temperature,"
                    "is_day,precipitation,rain,showers,snowfall,weather_code,"
                    "cloud_cover,pressure_msl,wind_speed_10m,"
                    "wind_direction_10m,wind_gusts_10m"),
        "hourly": ("temperature_2m,precipitation_probability,precipitation,"
                   "weather_code,cloud_cover,wind_speed_10m")})
    req = urllib.request.Request(
        f"https://api.open-meteo.com/v1/forecast?{q}",
        headers={"User-Agent": "PokeBio-HLEE/1.0"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode())

def _normalize(raw, lat, lon, label, source):
    cur = raw.get("current") or {}
    weather, cond_label = map_wmo(cur.get("weather_code"),
                                  cur.get("cloud_cover"), bool(cur.get("is_day", 1)))
    hourly = raw.get("hourly") or {}
    times = hourly.get("time") or []
    now = cur.get("time") or ""
    forecast = []
    for i, t in enumerate(times):
        if t < now[:13] or len(forecast) >= 8: continue
        code = (hourly.get("weather_code") or [None] * len(times))[i]
        w, lbl = map_wmo(code, (hourly.get("cloud_cover") or [None] * len(times))[i])
        forecast.append({
            "time": t, "weather": w, "condition": lbl,
            "temperature_c": (hourly.get("temperature_2m") or [None] * len(times))[i],
            "precipitation_mm": (hourly.get("precipitation") or [None] * len(times))[i],
            "precipitation_probability": (hourly.get("precipitation_probability") or [None] * len(times))[i],
            "wind_kmh": (hourly.get("wind_speed_10m") or [None] * len(times))[i]})
    is_day = bool(cur.get("is_day", 1))
    return {
        "source": source, "provider": "Open-Meteo (free, no key)",
        "location": {"lat": lat, "lon": lon, "label": label,
                     "timezone": raw.get("timezone")},
        "observed_at": now, "weather": weather, "condition": cond_label,
        "weather_code": cur.get("weather_code"), "is_day": is_day,
        "temperature_c": cur.get("temperature_2m"),
        "apparent_temperature_c": cur.get("apparent_temperature"),
        "humidity": (cur.get("relative_humidity_2m") / 100
                     if cur.get("relative_humidity_2m") is not None else None),
        "precipitation_mm": cur.get("precipitation"),
        "rain_mm": cur.get("rain"), "snowfall_cm": cur.get("snowfall"),
        "cloud_cover": cur.get("cloud_cover"),
        "pressure_hpa": cur.get("pressure_msl"),
        "wind_kmh": cur.get("wind_speed_10m"),
        "wind_gusts_kmh": cur.get("wind_gusts_10m"),
        "wind_direction_deg": cur.get("wind_direction_10m"),
        "conditions": conditions_for(weather, cur.get("temperature_2m"),
                                     cur.get("wind_speed_10m"), is_day,
                                     cur.get("cloud_cover")),
        "forecast_hourly": forecast,
        "label": "real observed weather (Open-Meteo)" if source == "open_meteo"
                 else "stale cached real weather (provider unreachable)"}

def live_weather(lat=DEFAULT_LAT, lon=DEFAULT_LON, label=DEFAULT_LABEL,
                 _fetcher=None, _now=None):
    lat = max(-90.0, min(90.0, float(lat))); lon = max(-180.0, min(180.0, float(lon)))
    key = (round(lat, 2), round(lon, 2))
    now = time.time() if _now is None else _now
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_TTL_S and _fetcher is None:
        out = dict(hit[1]); out["cached"] = True
        out["location"] = {**out["location"], "label": label}
        return out
    try:
        raw = (_fetcher or _fetch)(lat, lon)
        out = _normalize(raw, lat, lon, label, "open_meteo")
        out["cached"] = False
        _cache[key] = (now, out)
        return out
    except Exception as e:
        if hit:
            out = dict(hit[1]); out["source"] = "open_meteo_stale_cache"
            out["cached"] = True
            out["label"] = "stale cached real weather (provider unreachable)"
            out["location"] = {**out["location"], "label": label}
            return out
        return {"source": "fallback_simulated", "provider": "Open-Meteo (free, no key)",
                "location": {"lat": lat, "lon": lon, "label": label},
                "observed_at": None, "weather": None, "condition": None,
                "conditions": [], "forecast_hourly": [], "cached": False,
                "error": type(e).__name__,
                "label": "provider unreachable and no cache — simulated weather remains in effect (labelled fallback, no fabricated observations)"}

def apply_live(state, live):
    """Drive authoritative HLEE state from a real observation."""
    if not live.get("weather"):
        return state.snapshot()
    state.weather = live["weather"]
    state.weather_source = live["source"]
    state.location_label = live["location"]["label"]
    state.observed_at = live.get("observed_at")
    state.temperature_c = live.get("temperature_c")
    state.humidity = live.get("humidity")
    state.wind_kmh = live.get("wind_kmh")
    state.cloud_cover = live.get("cloud_cover")
    state.precipitation_mm = live.get("precipitation_mm")
    state.is_day = live.get("is_day", True)
    state.conditions = live.get("conditions") or []
    obs = live.get("observed_at") or ""
    if len(obs) >= 16 and obs[14:16].isdigit():
        state.hour = int(obs[11:13]) + int(obs[14:16]) / 60
    precip = live.get("precipitation_mm") or 0
    state.soil_moisture = min(1, max(.05, state.soil_moisture + precip * .02))
    state.creek_level = min(1, max(.1, state.creek_level + precip * .03))
    state.events.append({"tick": state.tick, "type": "live_weather",
                         "weather": state.weather, "source": live["source"],
                         "observed_at": state.observed_at})
    state.events = state.events[-50:]
    return state.snapshot()
