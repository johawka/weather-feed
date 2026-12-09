"""Resolve an exact US ZIP code before loading the weather feeds."""

import json
import logging
import re
from zoneinfo import ZoneInfoNotFoundError

from weather_tracker.data import validate_location
from weather_tracker.storage import write_json_atomic


def resolve_zip(config, cache, zip_code=None, *, geocode, source):
    """Override the config with the ZIP's city, coordinates, and time zone."""
    if zip_code is None:
        zip_code = config.get("zip_code")
    if zip_code is None:
        return config
    if not isinstance(zip_code, str) or not re.fullmatch(r"[0-9]{5}", zip_code):
        raise ValueError("Use a five-digit US ZIP code, quoted as a string in JSON")

    identity = {"version": 1, "source": source, "zip_code": zip_code}
    invalid_result = (KeyError, ValueError, TypeError, OverflowError, ZoneInfoNotFoundError)
    try:
        saved = json.loads(cache.read_text())
        if saved["identity"] == identity:
            return {**config, **validate_location(saved["location"])}
    except (OSError,) + invalid_result:
        pass

    location = validate_location(geocode(zip_code))
    try:
        write_json_atomic(cache, {"identity": identity, "location": location})
    except OSError as exc:
        logging.warning("Could not save ZIP lookup cache: %s", exc)
    return {**config, **location}
