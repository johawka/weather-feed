"""Build the chart data and labels shared by every dashboard output."""

import math
from datetime import datetime
from zoneinfo import ZoneInfo

from weather_tracker.data import day_bounds
from weather_tracker.presentation import PIGMENTS, chart_colors, selected_charts
from weather_tracker.series import HOUR_SECONDS, category, day_rows, dry_day, metric_rows, value_at

LABELS = {
    "temperature": "Temperature",
    "wind": "Wind",
    "aqi": "Air quality",
    "rain": "Precipitation",
    "humidity": "Humidity",
}
PLOTS = {
    "temperature": "line",
    "wind": "bars",
    "aqi": "step",
    "rain": "interval-bars",
    "humidity": "line",
}


def build_dashboard(config, data, stale=False, now=None, air_stale=False):
    """Return a JSON-serializable dashboard in the configured local time zone."""
    zone = ZoneInfo(config["timezone"])
    now = (now or datetime.now(zone)).astimezone(zone)
    start, end = day_bounds(now)
    begin, finish = start.timestamp(), end.timestamp()
    data = data or {}
    theme = config.get("theme", "light")
    colors = chart_colors(config)
    units = {
        "temperature": "°F" if config["temperature_unit"] == "fahrenheit" else "°C",
        "wind": "mph",
        "aqi": "",
        "rain": "%",
        "humidity": "%",
    }
    solar = next(
        (event for event in data.get("solar", [])
         if datetime.fromtimestamp(event["time"], zone).date() == now.date()),
        {},
    )
    current = data.get("current", {})
    condition = current.get("condition", "unknown")
    observed = current.get("time")
    if stale or observed is None or abs(now.timestamp() - observed) >= 7200:
        condition = "unknown"
    sources = config.get("sources", {})
    attribution = config.get("source_attribution", {})
    day = {
        "start": begin,
        "end": finish,
        "sunrise": solar.get("sunrise"),
        "sunset": solar.get("sunset"),
        "progress_percent": max(0, min(100, (now.timestamp() - begin) * 100 / (finish - 60 - begin))),
    }
    charts = {}
    for key in selected_charts(config):
        color = colors[key]
        rgb = PIGMENTS["white"] if theme == "dark" and color == PIGMENTS["black"] else color
        charts[key] = build_chart(key, units[key], rgb, metric_rows(data, key), now.timestamp(), day)

    return {
        "schema_version": 1,
        "location": config["location"],
        "timezone": config["timezone"],
        "as_of": now.isoformat(),
        "theme": theme,
        "condition": {"kind": condition, "is_day": current.get("is_day", True)},
        "day": day,
        "sources": {
            "weather": {
                "name": sources.get("weather", "open-meteo"),
                "status": feed_status(stale, bool(data) and data.get("weather_available", True)),
                "attribution": attribution.get("weather", []),
            },
            "air_quality": {
                "name": sources.get("air_quality", "open-meteo"),
                "status": feed_status(air_stale, any(
                    point.get("aqi") is not None for point in day_rows(data, now, "aqi")
                )),
                "attribution": attribution.get("air_quality", []),
            },
        },
        "charts": charts,
    }


def feed_status(stale, available):
    if not available:
        return "offline"
    return "cached" if stale else "fresh"


def build_chart(key, unit, color, rows, now, day):
    points = [
        {"time": row["time"], "value": row.get(key)}
        for row in rows if day["start"] <= row["time"] <= day["end"]
    ]
    valid = [point for point in points if point["value"] is not None]
    if key == "rain":
        today = [point for point in valid if day["start"] < point["time"] <= day["end"]]
    else:
        today = [point for point in valid if point["time"] < day["end"]]
    chart = {
        "label": LABELS[key],
        "plot": PLOTS[key],
        "unit": unit or "US AQI",
        "color": "#{:02x}{:02x}{:02x}".format(*color),
        "points": points,
        "current": None,
        "summary": None,
        "range": None,
    }
    value = value_at(rows, now, key)
    if value is not None:
        if key == "aqi":
            air_quality = category(value)
            chart["current"] = {
                "value": value,
                "label": f"AQI {round(value)} · {air_quality}",
                "category": air_quality,
            }
        else:
            label = f"{round(value)}{' ' if key == 'wind' else ''}{unit}"
            chart["current"] = {"value": value, "label": label}

    if not today:
        return chart

    high = max(today, key=lambda point: point["value"])
    low = min(today, key=lambda point: point["value"])
    peak = high["value"]
    if key == "temperature":
        values = [point["value"] for point in valid]
        chart["range"] = [min(values) - 1, max(values) + 1]
        full_day = len(today) == math.ceil((day["end"] - day["start"]) / HOUR_SECONDS) and all(
            point["time"] == day["start"] + index * HOUR_SECONDS
            for index, point in enumerate(today)
        )
        low_value = round(low["value"])
        high_value = round(peak)
        chart["summary"] = {
            "label": (
                f"H {high_value}°  L {low_value}°" if full_day
                else f"Range {low_value}–{high_value}°"
            ),
            "coverage": "full-day" if full_day else "partial-day",
            "high": high,
            "low": low,
        }
    else:
        ceiling = 100
        if key == "wind":
            ceiling = max(40, math.ceil(max(point["value"] for point in valid) / 10) * 10)
        elif key == "aqi":
            ceiling = 500
        chart["range"] = [0, ceiling]
        chart["summary"] = {"label": f"{round(peak)}{' ' if key == 'wind' else ''}{unit}", "max": peak}
        if key == "rain":
            chart["summary"]["dry_day"] = dry_day(rows, day["start"], day["end"])

    return chart
