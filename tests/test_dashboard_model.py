import json
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from weather_tracker.dashboard_model import build_dashboard
from weather_tracker.data import day_bounds
from weather_tracker.providers.open_meteo import normalize


class DashboardModelTests(unittest.TestCase):
    def setUp(self):
        self.zone = ZoneInfo("America/Chicago")
        self.now = datetime(2026, 12, 8, 0, 30, tzinfo=self.zone)
        start = self.now.replace(minute=0).timestamp()
        self.data = {
            "hourly": [
                {"time": start, "temperature": 60, "aqi": 50},
                {"time": start + 3600, "temperature": 66, "aqi": 150},
            ],
        }
        self.config = {
            "location": "Dallas, TX", "timezone": self.zone.key,
            "temperature_unit": "fahrenheit", "theme": "dark",
            "charts": ["aqi", "temperature"],
            "chart_colors": {"temperature": "red"},
        }

    def test_shared_chart_model_has_readings_ranges_and_order(self):
        model = build_dashboard(self.config, self.data, now=self.now)
        exported = json.loads(json.dumps(model, allow_nan=False))
        self.assertEqual(exported["schema_version"], 1)
        self.assertEqual(list(exported["charts"]), ["aqi", "temperature"])
        aqi = exported["charts"]["aqi"]
        temperature = exported["charts"]["temperature"]
        self.assertEqual(aqi["current"], {"value": 50, "label": "AQI 50 · Good", "category": "Good"})
        self.assertEqual(aqi["plot"], "step")
        self.assertEqual(aqi["color"], "#ffffff")
        self.assertEqual(temperature["current"]["value"], 63)
        self.assertEqual(temperature["summary"]["label"], "Range 60–66°")
        self.assertEqual(temperature["summary"]["coverage"], "partial-day")
        self.assertEqual(temperature["range"], [59, 67])
        self.assertEqual(temperature["color"], "#ff0000")

    def test_hiding_a_chart_does_not_change_source_status(self):
        model = build_dashboard(
            {**self.config, "charts": ["temperature"]}, self.data, now=self.now,
        )
        self.assertEqual(list(model["charts"]), ["temperature"])
        self.assertEqual(model["sources"]["air_quality"]["status"], "fresh")

    def test_invalid_chart_selection_is_rejected(self):
        for charts in ([], ["wind", "wind"], ["unknown"]):
            with self.subTest(charts=charts), self.assertRaises(ValueError):
                build_dashboard({**self.config, "charts": charts}, self.data, now=self.now)

    def test_precipitation_probability_includes_snow(self):
        begin = self.now.replace(minute=0).timestamp()
        forecast = normalize({
            "current": {"time": begin, "weather_code": 71, "is_day": 1},
            "hourly": {
                "time": [begin, begin + 3600],
                "precipitation_probability": [90, 90],
            },
        }, self.now)
        model = build_dashboard({**self.config, "charts": ["rain"]}, forecast, now=self.now)
        self.assertEqual(model["condition"]["kind"], "snow")
        self.assertEqual(model["charts"]["rain"]["label"], "Precipitation")
        self.assertEqual(model["charts"]["rain"]["current"]["value"], 90)

    def test_current_readings_can_use_next_days_samples(self):
        now = self.now.replace(hour=23, minute=45)
        before = now.timestamp() - 900
        after = now.timestamp() + 2700
        data = {"hourly": [
            {"time": before, "temperature": 60},
            {"time": after, "temperature": 64},
        ]}
        model = build_dashboard(self.config, data, now=now)
        chart = model["charts"]["temperature"]
        self.assertEqual(chart["current"], {"value": 61, "label": "61°F"})
        self.assertEqual(chart["points"], [{"time": before, "value": 60}])
        self.assertEqual(chart["summary"]["high"]["value"], 60)

    def test_dry_summary_requires_coverage_of_the_whole_day(self):
        config = {**self.config, "charts": ["rain"]}
        for now in (
            self.now,
            datetime(2026, 3, 8, 12, tzinfo=self.zone),
            datetime(2026, 11, 1, 12, tzinfo=self.zone),
        ):
            begin, end = (int(t.timestamp()) for t in day_bounds(now))
            full = [
                {"time": stamp, "rain": 0}
                for stamp in range(begin + 3600, end + 1, 3600)
            ]
            partial = [
                {"time": begin + i * 1800, "rain": 0} for i in range(1, 25)
            ]
            wet = [*full[:-1], {**full[-1], "rain": 10}]
            for rows, expected in ((full, True), (partial, False), (full[1:], False), (wet, False)):
                with self.subTest(date=now.date(), count=len(rows), expected=expected):
                    result = build_dashboard(config, {"hourly": rows}, now=now)
                    self.assertEqual(result["charts"]["rain"]["summary"]["dry_day"], expected)

    def test_temperature_extrema_require_all_local_hourly_slots(self):
        config = {**self.config, "charts": ["temperature"]}
        for now in (
            self.now,
            datetime(2026, 3, 8, 12, tzinfo=self.zone),
            datetime(2026, 11, 1, 12, tzinfo=self.zone),
        ):
            start, end = (int(t.timestamp()) for t in day_bounds(now))
            full = [
                {"time": stamp, "temperature": 60 if stamp == start else 64}
                for stamp in range(start, end, 3600)
            ]
            for rows, coverage, label in (
                (full, "full-day", "H 64°  L 60°"),
                (full[:2] + full[3:], "partial-day", "Range 60–64°"),
            ):
                with self.subTest(day=now.date(), coverage=coverage):
                    summary = build_dashboard(
                        config, {"hourly": rows}, now=now,
                    )["charts"]["temperature"]["summary"]
                    self.assertEqual(summary["coverage"], coverage)
                    self.assertEqual(summary["label"], label)
