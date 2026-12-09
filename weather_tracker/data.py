"""Provider-neutral validation and time helpers."""

import math
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


def number(value, minimum=None, maximum=None):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        return None
    if (
        minimum is not None
        and value < minimum
        or maximum is not None
        and value > maximum
    ):
        return None
    return value


def timestamp(value):
    # Reject corrupt/unrenderable epochs; leave timezone headroom near year 9999.
    return number(value, 0, 253370764799)


def day_bounds(now):
    start = datetime.combine(now.date(), time.min, now.tzinfo)
    end = datetime.combine(now.date() + timedelta(days=1), time.min, now.tzinfo)
    return start, end


WEATHER_CONDITIONS = ("sun", "partly", "cloud", "fog", "rain", "snow", "storm", "unknown")


def validate_location(place):
    city = place["location"]
    latitude = number(place["latitude"], -90, 90)
    longitude = number(place["longitude"], -180, 180)
    timezone = place["timezone"]
    if not isinstance(city, str) or not city.strip():
        raise ValueError("ZIP lookup returned no city")
    if latitude is None or longitude is None:
        raise ValueError("Location requires valid latitude and longitude numbers")
    ZoneInfo(timezone)
    return {
        "location": city,
        "latitude": latitude,
        "longitude": longitude,
        "timezone": timezone,
    }
