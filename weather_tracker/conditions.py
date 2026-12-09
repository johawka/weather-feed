"""Combine independently cached weather and AQI without coupling their outages."""

def merge_forecasts(weather, air):
    if weather is None and air is None:
        return None
    rows = {}
    weather_rows = (weather or {}).get("hourly", [])
    air_rows = (air or {}).get("hourly", [])
    for row in weather_rows:
        rows[row["time"]] = dict(row, aqi=None)
    for row in air_rows:
        target = rows.setdefault(row["time"], {"time": row["time"]})
        target["aqi"] = row["aqi"]
    for row in rows.values():
        for key in ("temperature", "wind", "rain", "humidity", "aqi"):
            row.setdefault(key, None)
    combined = dict(weather or {})
    combined.update(
        hourly=[rows[stamp] for stamp in sorted(rows)],
        weather_available=weather is not None,
        sample_times={
            "weather": [row["time"] for row in weather_rows],
            "air_quality": [row["time"] for row in air_rows],
        },
    )
    return combined


def load_conditions(config, weather_cache, air_cache, *, weather_loader, air_loader):
    """Join any two loaders that return (normalized forecast, stale)."""
    weather, weather_stale = weather_loader(config, weather_cache)
    air, air_stale = air_loader(config, air_cache)
    return merge_forecasts(weather, air), weather_stale, air_stale
