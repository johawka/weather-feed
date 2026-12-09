"""Validate and cache normalized hourly weather forecasts."""

import json
import logging
from datetime import datetime, timezone
from http.client import HTTPException
from zoneinfo import ZoneInfo

from weather_tracker.data import WEATHER_CONDITIONS, day_bounds, number, timestamp

VERSION = 3
from weather_tracker.storage import write_json_atomic


def validate(data):
    """Validate normalized records regardless of their source."""
    updated = datetime.fromisoformat(data["fetched_at"])
    if updated.tzinfo is None:
        raise ValueError("Forecast timestamp lacks timezone")
    rows = []
    previous = None
    for row in data["hourly"]:
        stamp = timestamp(row["time"])
        if stamp is None or previous is not None and stamp <= previous:
            raise ValueError("Invalid or unordered forecast timestamps")
        previous = stamp
        rows.append({
            "time": stamp,
            "temperature": number(row.get("temperature")),
            "wind": number(row.get("wind"), 0),
            "rain": number(row.get("rain"), 0, 100),
            "humidity": number(row.get("humidity"), 0, 100),
        })
    if len(rows) < 2 or not any(
        row[key] is not None for row in rows for key in ("temperature", "wind", "rain", "humidity")
    ):
        raise ValueError("No valid hourly weather values")
    current = data.get("current") or {}
    solar = []
    previous = None
    for event in data.get("solar", []):
        stamp = timestamp(event["time"])
        if stamp is None or previous is not None and stamp <= previous:
            raise ValueError("Invalid or unordered solar day timestamps")
        previous = stamp
        solar.append({
            "time": stamp, "sunrise": timestamp(event.get("sunrise")),
            "sunset": timestamp(event.get("sunset")),
        })
    condition = current.get("condition")
    return {
        "fetched_at": updated.isoformat(),
        "hourly": rows,
        "solar": solar,
        "current": {
            "time": timestamp(current.get("time")),
            "condition": condition if condition in WEATHER_CONDITIONS else "unknown",
            "is_day": current.get("is_day") is True,
        },
    }


def covers_day(data, now):
    start, end = day_bounds(now)
    return any(
        start.timestamp() <= row["time"] < end.timestamp()
        and any(
            row.get(key) is not None
            for key in ("temperature", "wind", "rain", "humidity")
        )
        for row in data["hourly"]
    )


def identity(config, source):
    return {
        "version": VERSION,
        "source": source,
        "latitude": config["latitude"],
        "longitude": config["longitude"],
        "timezone": config["timezone"],
        "temperature_unit": config["temperature_unit"],
        "wind_unit": "mph",
    }


def load_forecast(config, path, fetch, now=None, *, source="default"):
    now = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(config["timezone"]))
    cached = None
    try:
        stored = json.loads(path.read_text())
        if stored["identity"] != identity(config, source):
            raise ValueError("Cache settings changed")
        candidate = validate(stored["forecast"])
        updated = datetime.fromisoformat(candidate["fetched_at"])
        age = now.timestamp() - updated.timestamp()
        if age >= 0 and covers_day(candidate, now):
            cached = candidate
            if age < 900 and updated.astimezone(now.tzinfo).date() == now.date():
                return cached, False
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        HTTPException,
    ):
        pass
    try:
        data = validate(fetch(config))
        if not covers_day(data, now):
            raise ValueError("API forecast does not cover today")
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        HTTPException,
    ) as exc:
        logging.warning("Forecast request failed: %s", exc)
        return cached, True
    try:
        write_json_atomic(path, {"identity": identity(config, source), "forecast": data})
    except OSError as exc:
        logging.warning("Could not save forecast cache: %s", exc)
    return data, False
