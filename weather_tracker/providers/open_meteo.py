"""Open-Meteo endpoint requests and transformations into dashboard data."""

import math
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from weather_tracker.data import number, timestamp, validate_location
from weather_tracker.providers.http import fetch_json

ATTRIBUTION = {
    "weather": [
        {
            "name": "Open-Meteo",
            "url": "https://open-meteo.com/",
            "license": "https://creativecommons.org/licenses/by/4.0/",
        },
    ],
    "air_quality": [
        {
            "name": "Open-Meteo",
            "url": "https://open-meteo.com/",
            "license": "https://creativecommons.org/licenses/by/4.0/",
        },
        {"name": "CAMS", "url": "https://atmosphere.copernicus.eu/"},
    ],
}


def description(code):
    if code == 0:
        return "Clear skies", "sun"
    if code in (1, 2):
        return "Partly cloudy", "partly"
    if code == 3:
        return "Overcast", "cloud"
    if code in (45, 48):
        return "Foggy", "fog"
    if code in (51, 53, 55, 56, 57):
        return "Drizzle", "rain"
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return "Rain showers", "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "Snow", "snow"
    if code in (95, 96, 99):
        return "Thunderstorms", "storm"
    return "Conditions unknown", "unknown"


def normalize(payload, fetched_at):
    hourly = payload["hourly"]
    times = hourly["time"]
    if not isinstance(times, list) or len(times) < 2:
        raise ValueError("No hourly forecast timestamps")
    arrays = {}
    keys = ["temperature_2m", "wind_speed_10m", "precipitation_probability"]
    if "relative_humidity_2m" in hourly:
        keys.append("relative_humidity_2m")
    for key in keys:
        values = hourly.get(key)
        if values is None:
            values = [None] * len(times)
        if not isinstance(values, list) or len(values) != len(times):
            raise ValueError("Mismatched hourly array: " + key)
        arrays[key] = values
    rows = []
    previous = None
    for i, stamp in enumerate(times):
        if timestamp(stamp) is None or previous is not None and stamp <= previous:
            raise ValueError("Invalid or unordered forecast timestamps")
        previous = stamp
        rows.append(
            {
                "time": stamp,
                "temperature": number(arrays["temperature_2m"][i]),
                "wind": number(arrays["wind_speed_10m"][i], 0),
                "rain": number(arrays["precipitation_probability"][i], 0, 100),
            }
        )
        if "relative_humidity_2m" in arrays:
            rows[-1]["humidity"] = number(arrays["relative_humidity_2m"][i], 0, 100)
    if not any(
        row.get(key) is not None
        for row in rows
        for key in ("temperature", "wind", "rain", "humidity")
    ):
        raise ValueError("All hourly weather values are missing")
    current = payload.get("current") or {}
    code = current.get("weather_code")
    daily = payload.get("daily") or {}
    solar = []
    previous = None
    for i, stamp in enumerate(daily.get("time", [])):
        if timestamp(stamp) is None or previous is not None and stamp <= previous:
            raise ValueError("Invalid solar day timestamp")
        previous = stamp
        events = {"time": stamp}
        for key in ("sunrise", "sunset"):
            values = daily.get(key, [])
            if len(values) != len(daily["time"]):
                raise ValueError("Mismatched solar array")
            events[key] = timestamp(values[i])
        solar.append(events)
    return {
        "fetched_at": fetched_at.isoformat(),
        "hourly": rows,
        "solar": solar,
        "current": {
            "time": timestamp(current.get("time")),
            "condition": description(code if type(code) is int else None)[1],
            "is_day": current.get("is_day") == 1,
        },
    }


def fetch_forecast(config):
    params = {
        "latitude": config["latitude"],
        "longitude": config["longitude"],
        "current": "weather_code,is_day",
        "hourly": "temperature_2m,wind_speed_10m,precipitation_probability,relative_humidity_2m",
        "daily": "sunrise,sunset",
        "temperature_unit": config["temperature_unit"],
        "wind_speed_unit": "mph",
        "timezone": config["timezone"],
        "timeformat": "unixtime",
        "forecast_days": 2,
    }
    payload = fetch_json("https://api.open-meteo.com/v1/forecast?" + urlencode(params))
    return normalize(payload, datetime.now(timezone.utc))


def fetch_air_quality(config):
    params = {k: config[k] for k in ("latitude", "longitude", "timezone")}
    params.update(hourly="us_aqi", timeformat="unixtime", forecast_days=2)
    payload = fetch_json(
        "https://air-quality-api.open-meteo.com/v1/air-quality?" + urlencode(params)
    )["hourly"]
    if len(payload["time"]) != len(payload["us_aqi"]):
        raise ValueError("Mismatched AQI arrays")
    return {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "hourly": [
            {"time": stamp, "aqi": aqi}
            for stamp, aqi in zip(payload["time"], payload["us_aqi"])
        ],
    }


def fetch_weather(config):
    params = {
        "latitude": config["latitude"], "longitude": config["longitude"],
        "current": "temperature_2m,weather_code,is_day",
        "daily": "temperature_2m_max,temperature_2m_min",
        "temperature_unit": config["temperature_unit"],
        "timezone": config["timezone"], "forecast_days": 1,
    }
    payload = fetch_json("https://api.open-meteo.com/v1/forecast?" + urlencode(params))
    current, daily = payload["current"], payload["daily"]
    result = {
        "temperature": current["temperature_2m"],
        "code": current["weather_code"], "is_day": current["is_day"],
        "observed_at": current["time"],
        "high": daily["temperature_2m_max"][0],
        "low": daily["temperature_2m_min"][0], "date": daily["time"][0],
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }
    for key in ("temperature", "high", "low"):
        value = result[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("Missing or invalid " + key)
    if not isinstance(result["code"], int):
        raise ValueError("Missing weather code")
    return result


def geocode_zip(zip_code, fetch=fetch_json):
    """Find an exact US ZIP match in the Open-Meteo response."""
    params = urlencode({"name": zip_code, "countryCode": "US", "count": 10})
    try:
        response = fetch(f"https://geocoding-api.open-meteo.com/v1/search?{params}")
    except (OSError, ValueError, HTTPException) as exc:
        raise ValueError(f"ZIP lookup failed for {zip_code}: {exc}") from exc
    if not isinstance(response, dict) or not isinstance(response.get("results", []), list):
        raise ValueError("ZIP lookup returned an unexpected response")
    for place in response.get("results", []):
        if not isinstance(place, dict) or place.get("country_code") != "US":
            continue
        codes = place.get("postcodes")
        if not isinstance(codes, list) or zip_code not in codes:
            continue
        try:
            city = place["name"]
            if not isinstance(city, str) or not city.strip():
                continue
            region = place.get("admin1")
            location = validate_location({
                "location": f"{city}, {region}" if region else city,
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "timezone": place["timezone"],
            })
        except (KeyError, ValueError, TypeError, OverflowError, ZoneInfoNotFoundError):
            continue
        return location
    raise ValueError(f"No exact US ZIP match for {zip_code}; use coordinates in the config if needed")
