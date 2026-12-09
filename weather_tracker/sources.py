"""Compose independent location, forecast, and AQI providers."""

import json
import logging
from functools import partial
from zoneinfo import ZoneInfoNotFoundError

from weather_tracker.air_quality import load_air_quality
from weather_tracker.data import validate_location
from weather_tracker.forecast import load_forecast
from weather_tracker.location import resolve_zip
from weather_tracker.paths import ROOT
from weather_tracker.providers import open_meteo

REGISTRY = {
    "geocoder": {"open-meteo": open_meteo.geocode_zip},
    "weather": {"open-meteo": open_meteo.fetch_forecast},
    "air_quality": {"open-meteo": open_meteo.fetch_air_quality},
}

PROVIDER_ATTRIBUTION = {"open-meteo": open_meteo.ATTRIBUTION}


def read_config(path=None):
    if path is None:
        local = ROOT / "weather_config.local.json"
        path = local if local.is_file() else ROOT / "weather_config.json"
    config = json.loads(path.read_text())
    if not isinstance(config, dict):
        raise ValueError("Weather config must be a JSON object")
    return config


def prepare_sources(config, location_cache, zip_code=None):
    """Validate config and bind adapters to the shared feed loaders."""
    selections = config.get("sources", {})
    if not isinstance(selections, dict):
        raise ValueError("sources must be a JSON object")
    unknown = selections.keys() - REGISTRY.keys()
    if unknown:
        raise ValueError(f"Unknown source role: {', '.join(sorted(unknown))}")
    names = {}
    adapters = {}
    for role, choices in REGISTRY.items():
        name = selections.get(role, "open-meteo")
        if not isinstance(name, str) or name not in choices:
            raise ValueError(f"Unknown {role} source: {name!r}")
        names[role] = name
        adapters[role] = choices[name]
    if config.get("temperature_unit") not in ("fahrenheit", "celsius"):
        raise ValueError("temperature_unit must be fahrenheit or celsius")

    logging.info(
        "Sources: location=%s weather=%s air_quality=%s",
        names["geocoder"] if zip_code is not None or config.get("zip_code") is not None else "coordinates",
        names["weather"], names["air_quality"],
    )
    try:
        resolved = resolve_zip(
            config, location_cache, zip_code, geocode=adapters["geocoder"],
            source=names["geocoder"],
        )
        config = {**resolved, **validate_location(resolved)}
    except (KeyError, TypeError, OverflowError, ZoneInfoNotFoundError) as exc:
        raise ValueError(f"Invalid location or time zone in weather settings: {exc}") from exc
    config["source_attribution"] = {
        role: PROVIDER_ATTRIBUTION.get(names[role], {}).get(role, [])
        for role in ("weather", "air_quality")
    }
    return (
        config,
        partial(load_forecast, fetch=adapters["weather"], source=names["weather"]),
        partial(load_air_quality, fetch=adapters["air_quality"], source=names["air_quality"]),
    )
