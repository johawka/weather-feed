"""Pure time-series helpers shared by monochrome and E6 renderers."""

import math

from weather_tracker.data import day_bounds


HOUR_SECONDS = 3600


def metric_rows(data, key=None):
    data = data or {}
    rows = data.get("hourly", [])
    sample_times = data.get("sample_times")
    if sample_times is None or key is None:
        return rows
    times = set(sample_times["air_quality" if key == "aqi" else "weather"])
    return [row for row in rows if row["time"] in times]


def day_rows(data, now, key=None):
    start, end = day_bounds(now)
    begin, finish = start.timestamp(), end.timestamp()
    return [row for row in metric_rows(data, key) if begin <= row["time"] <= finish]


def dry_day(rows, begin, finish):
    """Require zero-probability forecast intervals to cover the entire local day."""
    covered = begin
    for row in rows:
        interval_end = row["time"]
        interval_start = interval_end - HOUR_SECONDS
        if interval_end <= begin:
            continue
        if interval_start >= finish:
            break
        probability = row.get("rain")
        if probability is None:
            continue
        if probability != 0 or interval_start > covered:
            return False
        covered = max(covered, interval_end)
    return covered >= finish


def wind_ceiling(values):
    return max(20, math.ceil(max(values, default=0) / 5) * 5)


def value_at(rows, stamp, key):
    """Interpolate continuous values; preserve the rain interval and AQI step."""
    if key == "rain":
        row = next((r for r in rows if stamp < r["time"] <= stamp + HOUR_SECONDS), None)
        return row.get(key) if row else None
    before = next((r for r in reversed(rows) if r["time"] <= stamp), None)
    if key == "aqi":
        return before.get(key) if before and stamp - before["time"] < HOUR_SECONDS else None
    after = next((r for r in rows if r["time"] >= stamp), None)
    if not before or not after or before.get(key) is None or after.get(key) is None:
        return None
    span = after["time"] - before["time"]
    if span > HOUR_SECONDS:
        return None
    fraction = (stamp - before["time"]) / span if span else 0
    return before[key] + fraction * (after[key] - before[key])


def category(value):
    value = round(value)
    for ceiling, label in (
        (50, "Good"),
        (100, "Moderate"),
        (150, "USG"),
        (200, "Unhealthy"),
        (300, "Very unhealthy"),
    ):
        if value <= ceiling:
            return label
    return "Hazardous"
