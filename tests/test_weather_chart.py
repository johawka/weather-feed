import copy
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from weather_tracker.forecast import day_bounds, load_forecast
from weather_tracker.providers.open_meteo import normalize
from weather_tracker.outputs.monochrome import day_rows, render, wind_ceiling, value_at

ROOT = Path(__file__).resolve().parents[1]


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT/"weather_config.json").read_text())
        self.zone = ZoneInfo(self.config["timezone"])
        self.now = datetime(2026, 12, 5, 15, 30, tzinfo=self.zone)
        self.start, self.end = day_bounds(self.now)
        self.times = [int(self.start.timestamp())+3600*i for i in range(49)]
        self.payload = {"current": {"time": int(self.now.timestamp()), "weather_code": 0, "is_day": 1},
                        "hourly": {"time": self.times, "temperature_2m": [60+i%10 for i in range(49)],
                                   "wind_speed_10m": [8]*49, "precipitation_probability": [10]*49}}
        self.data = normalize(self.payload, self.now.astimezone(timezone.utc))
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cache = Path(self.temp.name)/"forecast.json"

    def seed(self):
        return load_forecast(self.config, self.cache, Mock(return_value=self.data), self.now)

    def test_hourly_values_match_their_timestamps(self):
        data = normalize(self.payload, self.now)
        self.assertEqual(data["hourly"][4], {"time": self.times[4], "temperature": 64, "wind": 8, "rain": 10})
        self.assertEqual(len(day_rows(data, self.now)), 25)

    def test_mismatched_array_or_duplicate_times_are_rejected(self):
        for field in ("wind_speed_10m", "time"):
            payload = copy.deepcopy(self.payload)
            if field == "time":
                payload["hourly"][field][1] = self.times[0]
            else:
                payload["hourly"][field].pop()
            with self.subTest(field=field), self.assertRaises(ValueError):
                normalize(payload, self.now)

    def test_missing_values_remain_gaps_and_not_zero(self):
        self.payload["hourly"]["temperature_2m"][6] = None
        self.payload["hourly"]["wind_speed_10m"][6] = -1
        self.payload["hourly"]["precipitation_probability"][6] = 101
        row = normalize(self.payload, self.now)["hourly"][6]
        self.assertIsNone(row["temperature"])
        self.assertIsNone(row["wind"])
        self.assertIsNone(row["rain"])

    def test_all_missing_response_is_rejected(self):
        for key in ("temperature_2m", "wind_speed_10m", "precipitation_probability"):
            self.payload["hourly"][key] = [None]*49
        with self.assertRaises(ValueError):
            normalize(self.payload, self.now)

    def test_clock_updates_reuse_weather_for_fifteen_minutes(self):
        self.seed()
        fetch = Mock(return_value=self.data)
        load_forecast(self.config, self.cache, fetch, self.now+timedelta(minutes=1))
        fetch.assert_not_called()
        load_forecast(self.config, self.cache, fetch, self.now+timedelta(minutes=15))
        fetch.assert_called_once()

    def test_midnight_fetches_new_forecast_even_if_cache_is_recent(self):
        before = datetime(2026, 12, 5, 23, 58, tzinfo=self.zone)
        self.data["fetched_at"] = before.isoformat()
        load_forecast(self.config, self.cache, Mock(return_value=self.data), before)
        fetch = Mock(return_value=self.data)
        load_forecast(self.config, self.cache, fetch, before+timedelta(minutes=3))
        fetch.assert_called_once()

    def test_network_failure_returns_cached_forecast_explicitly_stale(self):
        self.seed()
        data, stale = load_forecast(self.config, self.cache, Mock(side_effect=OSError("Offline")),
                                    self.now+timedelta(minutes=16))
        self.assertTrue(stale)
        self.assertEqual(len(data["hourly"]), 49)

    def test_changed_units_or_location_do_not_reuse_cached_forecast(self):
        self.seed()
        for changed in (dict(self.config, temperature_unit="celsius"), dict(self.config, latitude=40)):
            data, stale = load_forecast(changed, self.cache, Mock(side_effect=OSError("Offline")), self.now)
            self.assertIsNone(data)
            self.assertTrue(stale)

    def test_yesterdays_unusable_cache_is_not_plotted_under_today(self):
        self.seed()
        data, stale = load_forecast(self.config, self.cache, Mock(side_effect=OSError("Offline")),
                                    self.now+timedelta(days=3))
        self.assertIsNone(data)
        self.assertTrue(stale)

    def test_null_single_track_and_constant_temperature_render(self):
        data = copy.deepcopy(self.data)
        for row in data["hourly"]:
            row.update(temperature=60, wind=None, rain=0)
        image = render(self.config, data, now=self.now)
        self.assertEqual(image.size, (250, 122))
        self.assertEqual(image.mode, "1")
        self.assertEqual(render(self.config, None, True, self.now).mode, "1")

    def test_strong_winds_are_not_clipped_to_twenty_mph(self):
        self.assertGreaterEqual(wind_ceiling([8, 55, 11]), 55)

    def test_now_readings_use_interpolation_and_the_correct_rain_interval(self):
        rows = [{"time": 0, "temperature": 60, "wind": 4, "rain": 10},
                {"time": 3600, "temperature": 70, "wind": 8, "rain": 30},
                {"time": 7200, "temperature": None, "wind": None, "rain": None}]
        self.assertEqual(value_at(rows, 1800, "temperature"), 65)
        self.assertEqual(value_at(rows, 1800, "wind"), 6)
        self.assertEqual(value_at(rows, 1800, "rain"), 30)
        self.assertIsNone(value_at(rows, 3600, "rain"))
        self.assertIsNone(value_at(rows, 5400, "temperature"))
        self.assertIsNone(value_at(rows, 9000, "wind"))

    def test_civil_day_handles_both_dst_transitions(self):
        for date, hours in (((2026, 3, 8), 23), ((2026, 11, 1), 25)):
            with self.subTest(date=date):
                now = datetime(*date, 12, tzinfo=self.zone)
                start, end = day_bounds(now)
                self.assertEqual((end.timestamp()-start.timestamp())/3600, hours)


if __name__ == "__main__":
    unittest.main()
