import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from weather_tracker.air_quality import category, load_air_quality, validate
from weather_tracker.forecast import day_bounds
from weather_tracker.providers.open_meteo import normalize
from weather_tracker.forecast import validate as validate_weather

ROOT = Path(__file__).resolve().parents[1]


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "weather_config.json").read_text())
        self.now = datetime(
            2026, 12, 7, 17, 30, tzinfo=ZoneInfo(self.config["timezone"])
        )
        self.begin, self.end = day_bounds(self.now)
        self.times = [self.begin.timestamp() + i * 3600 for i in range(49)]
        self.air = {
            "fetched_at": self.now.isoformat(),
            "hourly": [{"time": t, "aqi": 27} for t in self.times],
        }
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cache = Path(self.temp.name) / "air.json"

    def test_humidity_and_solar_data_survive_validated_cache_round_trip(self):
        payload = {
            "hourly": {
                "time": self.times,
                "temperature_2m": [60] * 49,
                "relative_humidity_2m": [45] * 49,
            },
            "daily": {
                "time": [self.begin.timestamp()],
                "sunrise": [self.begin.timestamp() + 7 * 3600],
                "sunset": [self.begin.timestamp() + 17 * 3600],
            },
        }
        data = normalize(payload, self.now)
        self.assertEqual(validate_weather(data), data)
        self.assertEqual(data["hourly"][0]["humidity"], 45)
        payload["hourly"]["relative_humidity_2m"][0] = 105
        self.assertIsNone(normalize(payload, self.now)["hourly"][0]["humidity"])
        payload["daily"]["sunset"] = []
        with self.assertRaises(ValueError):
            normalize(payload, self.now)

    def test_aqi_cache_refresh_and_independent_outage_fallback(self):
        load_air_quality(self.config, self.cache, Mock(return_value=self.air), self.now)
        fetch = Mock(return_value=self.air)
        load_air_quality(
            self.config, self.cache, fetch, self.now + timedelta(minutes=1)
        )
        fetch.assert_not_called()
        _, stale = load_air_quality(
            self.config,
            self.cache,
            Mock(side_effect=OSError("Offline")),
            self.now + timedelta(minutes=16),
        )
        self.assertTrue(stale)
        data, stale = load_air_quality(
            self.config,
            self.cache,
            Mock(side_effect=OSError("Offline")),
            self.now + timedelta(days=3),
        )
        self.assertIsNone(data)
        self.assertTrue(stale)

    def test_aqi_cache_cannot_move_to_another_location(self):
        load_air_quality(self.config, self.cache, Mock(return_value=self.air), self.now)
        config = dict(self.config, latitude=40)
        data, stale = load_air_quality(
            config, self.cache, Mock(side_effect=OSError("Offline")), self.now
        )
        self.assertIsNone(data)
        self.assertTrue(stale)

    def test_invalid_aqi_data_and_category_boundaries(self):
        self.air["hourly"][0]["aqi"] = -1
        self.assertIsNone(validate(self.air)["hourly"][0]["aqi"])
        self.air["hourly"][1]["time"] = self.air["hourly"][0]["time"]
        with self.assertRaises(ValueError):
            validate(self.air)
        for value, expected in (
            (50, "Good"),
            (51, "Moderate"),
            (101, "USG"),
            (151, "Unhealthy"),
            (301, "Hazardous"),
        ):
            self.assertEqual(category(value), expected)


if __name__ == "__main__":
    unittest.main()
