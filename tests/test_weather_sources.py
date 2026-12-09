import tempfile
import unittest
from datetime import datetime
from functools import partial
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from weather_tracker.air_quality import load_air_quality
from weather_tracker.conditions import load_conditions, merge_forecasts
from weather_tracker.forecast import load_forecast
from weather_tracker.location import resolve_zip
from weather_tracker.series import day_rows, value_at
from weather_tracker.sources import REGISTRY, prepare_sources


class SourcesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.zone = ZoneInfo("America/Chicago")
        self.now = datetime(2026, 12, 8, 0, 30, tzinfo=self.zone)
        self.start = self.now.replace(minute=0).timestamp()
        self.config = {
            "location": "Dallas, TX", "latitude": 32.78, "longitude": -96.80,
            "timezone": self.zone.key, "temperature_unit": "fahrenheit",
        }

    def data(self, key, first, second, offset=0):
        return {
            "fetched_at": self.now.isoformat(),
            "hourly": [
                {"time": self.start + offset, key: first},
                {"time": self.start + offset + 3600, key: second},
            ],
        }

    def test_feeds_invalidate_same_location_cache_when_source_changes(self):
        for loader, key in ((load_forecast, "temperature"), (load_air_quality, "aqi")):
            with self.subTest(key=key):
                cache = self.root / f"{key}.json"
                loader(self.config, cache, Mock(return_value=self.data(key, 40, 50)),
                       self.now, source="provider-a")
                replacement = Mock(return_value=self.data(key, 70, 80))
                data, stale = loader(self.config, cache, replacement, self.now, source="provider-b")
                self.assertFalse(stale)
                self.assertEqual(data["hourly"][0][key], 70)
                replacement.assert_called_once_with(self.config)

    def test_location_cache_isolates_geocoders_for_one_zip(self):
        cache = self.root / "zip.json"
        place = {k: self.config[k] for k in ("location", "latitude", "longitude", "timezone")}
        resolve_zip(self.config, cache, "75201", geocode=Mock(return_value=place), source="first")
        second = Mock(return_value={**place, "location": "Dallas example"})
        result = resolve_zip(self.config, cache, "75201", geocode=second, source="second")
        second.assert_called_once_with("75201")
        self.assertEqual(result["location"], "Dallas example")

    def test_config_selects_normalized_adapters_and_keeps_aqi_on_weather_failure(self):
        weather = Mock(side_effect=OSError("weather offline"))
        air = Mock(return_value=self.data("aqi", 50, 150, 1800))
        config = {**self.config, "sources": {"weather": "example", "air_quality": "example"}}
        with (
            patch.dict(REGISTRY["weather"], {"example": weather}),
            patch.dict(REGISTRY["air_quality"], {"example": air}),
        ):
            resolved, weather_loader, air_loader = prepare_sources(config, self.root / "zip.json")
        data, weather_stale, air_stale = load_conditions(
            resolved, self.root / "wx.json", self.root / "aqi.json",
            weather_loader=partial(weather_loader, now=self.now),
            air_loader=partial(air_loader, now=self.now),
        )
        self.assertEqual((weather_stale, air_stale), (True, False))
        self.assertEqual(data["hourly"][0]["aqi"], 50)

    def test_offset_feeds_keep_weather_interpolation_and_aqi_steps(self):
        data = merge_forecasts(self.data("temperature", 60, 66), self.data("aqi", 50, 150, 1800))
        weather = day_rows(data, self.now, "temperature")
        air = day_rows(data, self.now, "aqi")
        self.assertEqual(value_at(weather, self.now.timestamp(), "temperature"), 63)
        self.assertEqual(value_at(air, self.now.timestamp() + 1800, "aqi"), 50)
        self.assertEqual(value_at(air, self.now.timestamp() + 3600, "aqi"), 150)
