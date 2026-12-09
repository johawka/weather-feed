import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from weather_tracker.outputs.snapshot import day_progress, load_weather, render

ROOT = Path(__file__).resolve().parents[1]


class WeatherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cache = Path(self.temp.name) / "weather.json"
        self.config = json.loads((ROOT / "weather_config.json").read_text())
        self.now = datetime(2026, 12, 5, 21, 0, tzinfo=timezone.utc)
        self.data = {"temperature": 71.5, "high": 75, "low": 50, "code": 0,
                     "is_day": 1, "date": "2026-12-05", "fetched_at": self.now.isoformat()}

    def seed(self):
        return load_weather(self.config, self.cache, Mock(return_value=self.data), self.now)

    def test_minute_clock_refresh_does_not_repeat_weather_request(self):
        self.seed()
        fetch = Mock(side_effect=AssertionError("Should use fresh cached weather"))
        data, stale = load_weather(self.config, self.cache, fetch, self.now+timedelta(minutes=1))
        self.assertFalse(stale)
        self.assertEqual(data["temperature"], 71.5)
        fetch.assert_not_called()

    def test_fifteen_minute_expiry_fetches_again(self):
        self.seed()
        fetch = Mock(return_value=dict(self.data, temperature=72))
        data, stale = load_weather(self.config, self.cache, fetch, self.now+timedelta(minutes=15))
        self.assertEqual(data["temperature"], 72)
        fetch.assert_called_once()
        self.assertFalse(stale)

    def test_outage_preserves_weather_but_marks_it_cached(self):
        self.seed()
        data, stale = load_weather(self.config, self.cache, Mock(side_effect=OSError("Offline")),
                                   self.now+timedelta(hours=1))
        self.assertTrue(stale)
        self.assertEqual(data["temperature"], 71.5)

    def test_changed_location_never_reuses_old_weather_on_failure(self):
        self.seed()
        config = dict(self.config, latitude=40)
        data, stale = load_weather(config, self.cache, Mock(side_effect=OSError("Offline")), self.now)
        self.assertIsNone(data)
        self.assertTrue(stale)

    def test_first_boot_offline_still_renders_date_and_clock(self):
        data, stale = load_weather(self.config, self.cache, Mock(side_effect=OSError("Offline")), self.now)
        image = render(self.config, data, stale, self.now)
        self.assertEqual(image.size, (250, 122))
        self.assertEqual(image.mode, "1")

    def test_bar_is_local_wall_clock_and_resets_at_midnight(self):
        zone = ZoneInfo("America/Chicago")
        self.assertEqual(day_progress(datetime(2026, 12, 5, 0, 0, tzinfo=zone)), 0)
        self.assertEqual(day_progress(datetime(2026, 12, 5, 12, 0, tzinfo=zone)), .5)
        self.assertGreater(day_progress(datetime(2026, 12, 5, 23, 59, tzinfo=zone)), .99)


if __name__ == "__main__":
    unittest.main()
