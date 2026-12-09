# Data sources and dashboard logic

## Open-Meteo requests

All three requests and their response mappings live in [`open_meteo.py`](../weather_tracker/providers/open_meteo.py).

| Role | Endpoint | What it reads |
| --- | --- | --- |
| ZIP geocoding | `geocoding-api.open-meteo.com/v1/search` | Sends the five-digit ZIP and `countryCode=US`. Requires an exact match in the result's `postcodes`, then reads the city, state, coordinates, and time zone. With coordinates configured directly, there is no geocoding request. |
| Weather forecast | `api.open-meteo.com/v1/forecast` | Requests two days at the resolved coordinates. Reads hourly temperature, wind, precipitation probability, and humidity, current weather code and day/night, and daily sunrise and sunset. The adapter translates weather codes into icon conditions. |
| Air quality | `air-quality-api.open-meteo.com/v1/air-quality` | Requests two days of hourly U.S. AQI at the same coordinates. Pairs `hourly.time` with `hourly.us_aqi`. |

## Plug in another source

Add the adapter under `weather_tracker/providers/`, register its name for the appropriate role in [`sources.py`](../weather_tracker/sources.py), and select that name in the local config's `sources` object. The three roles can be selected independently.

Register the provider's credit and license links in `PROVIDER_ATTRIBUTION`. The PNG and panel display show the names for feeds that supplied data, and the JSON export includes the links. If a result came from ZIP lookup, the Open-Meteo geocoder uses GeoNames location data. [Open-Meteo attribution](https://open-meteo.com/en/licence) · [CAMS citation](https://open-meteo.com/en/docs/air-quality-api#citation)

```json
{
  "sources": {
    "geocoder": "open-meteo",
    "weather": "open-meteo",
    "air_quality": "open-meteo"
  }
}
```

Each adapter accepts a ZIP string for geocoding or the resolved config for a forecast. It returns the following normalized data or raises `ValueError` or `OSError` when the request fails.

- **Geocoder** returns `location`, `latitude`, `longitude`, and an IANA `timezone`.
- **Weather** returns a timezone-aware ISO 8601 `fetched_at` and ascending `hourly` rows. Each row has a Unix timestamp in seconds as `time`, plus `temperature` in the configured unit, `wind` in mph, and `rain` and `humidity` in percent. The existing `rain` field represents the probability of precipitation, including rain and snow, over the preceding hour. Optional `solar` rows use `time`, `sunrise`, and `sunset` in Unix seconds. Optional `current` has `time`, an `is_day` boolean, and a `condition` of `sun`, `partly`, `cloud`, `fog`, `rain`, `snow`, `storm`, or `unknown`.
- **Air quality** returns a timezone-aware ISO 8601 `fetched_at` and ascending `hourly` rows with `time` in Unix seconds and `aqi` on the U.S. scale. The readout holds the latest hourly value for up to one hour.
- Use `null` for missing readings. The adapter converts provider field names and units before returning data. The cache loaders validate those records and keep each provider's data under its own cache identity.

## Trace a reading

[`conditions.py`](../weather_tracker/conditions.py) preserves each feed’s sample times when joining the data. [`series.py`](../weather_tracker/series.py) computes values at a timestamp, and [`dashboard_model.py`](../weather_tracker/dashboard_model.py) adds chart summaries and ranges. [`spectra6.py`](../weather_tracker/outputs/spectra6.py) draws the model, and [`eink.py`](../weather_tracker/outputs/eink.py) sends the resulting image to the panel.

| Dashboard item | Logic |
| --- | --- |
| Temperature | Interpolate between valid hourly values. Show daily highs and lows with full hourly coverage, and label the available range when coverage is partial. |
| Wind | Read hourly speeds, show the daily maximum, and expand the scale for stronger winds. |
| Air quality | Hold the most recent U.S. AQI reading for up to an hour and show its category. |
| Precipitation | Use each probability for the preceding hourly interval. Show a dry-day summary only when zero-probability intervals cover the entire local day. |
| Humidity | Interpolate between valid hourly relative humidity values on a 0–100% scale. |
| Clock, sunrise, and sunset | Use the location’s time zone, local day boundaries, and solar event timestamps. |

Run the tests without the panel using `.venv/bin/python -m unittest discover -s tests -q`.
