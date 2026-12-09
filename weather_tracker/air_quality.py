"""Validate and cache normalized US AQI forecasts."""

import json
import logging
from datetime import datetime, timezone
from http.client import HTTPException
from zoneinfo import ZoneInfo

from weather_tracker.data import day_bounds, number, timestamp
from weather_tracker.series import category
from weather_tracker.storage import write_json_atomic


def validate(data):
    updated = datetime.fromisoformat(data["fetched_at"])
    if updated.tzinfo is None:
        raise ValueError("AQI cache timestamp lacks timezone")
    rows, previous = [], None
    for row in data["hourly"]:
        stamp = timestamp(row["time"])
        if stamp is None or previous is not None and stamp <= previous:
            raise ValueError("Invalid AQI timestamps")
        previous = stamp
        rows.append({"time": stamp, "aqi": number(row.get("aqi"), 0)})
    if len(rows) < 2 or not any(r["aqi"] is not None for r in rows):
        raise ValueError("No valid AQI data")
    return {"fetched_at": updated.isoformat(), "hourly": rows}


def load_air_quality(config, path, fetch, now=None, *, source="default"):
    now = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(config["timezone"]))
    identity = {k: config[k] for k in ("latitude", "longitude", "timezone")}
    identity.update(source=source, version=1)
    start, end = day_bounds(now)

    def covers(data):
        return any(
            start.timestamp() <= r["time"] < end.timestamp() and r["aqi"] is not None
            for r in data["hourly"]
        )

    errors = (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        HTTPException,
    )
    cached = None
    try:
        stored = json.loads(path.read_text())
        if stored["identity"] != identity:
            raise ValueError("AQI source or location changed")
        candidate = validate(stored["forecast"])
        updated = datetime.fromisoformat(candidate["fetched_at"])
        age = now.timestamp() - updated.timestamp()
        if age >= 0 and covers(candidate):
            cached = candidate
            if age < 900 and updated.astimezone(now.tzinfo).date() == now.date():
                return cached, False
    except errors:
        pass
    try:
        data = validate(fetch(config))
        if not covers(data):
            raise ValueError("AQI forecast does not cover today")
    except errors as exc:
        logging.warning("AQI request failed: %s", exc)
        return cached, True
    try:
        write_json_atomic(path, {"identity": identity, "forecast": data})
    except OSError as exc:
        logging.warning("Could not save AQI cache: %s", exc)
    return data, False
