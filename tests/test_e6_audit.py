import copy
from concurrent.futures import ThreadPoolExecutor
import json
import tempfile
import types
import unittest
from contextlib import nullcontext
from datetime import datetime
from http.client import IncompleteRead
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from weather_tracker.outputs import eink
from weather_tracker.outputs.eink import RefreshTooSoon, check_refresh_ready, display, refresh_session
from weather_tracker.air_quality import load_air_quality
from weather_tracker.outputs.spectra6 import render
from weather_tracker.conditions import merge_forecasts
from weather_tracker.forecast import covers_day, day_bounds, load_forecast
from weather_tracker.providers.open_meteo import normalize
from weather_tracker.providers.http import MAX_RESPONSE_BYTES, fetch_json


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / ".e6-panel-state.json"

    def test_refresh_cooldown_applies_after_boot_without_state(self):
        with self.assertRaises(RefreshTooSoon) as failure:
            check_refresh_ready(self.state, now=10)
        self.assertEqual(failure.exception.remaining, 170)
        with self.assertRaises(RefreshTooSoon):
            with refresh_session(self.state, now=179):
                self.fail("A refresh started during the post-boot cooldown")
        self.assertFalse(self.state.exists())
        with refresh_session(self.state, now=180):
            pass

    def test_refresh_timing_and_concurrent_writers_share_one_guard(self):
        with refresh_session(self.state, now=1000):
            with self.assertRaisesRegex(RuntimeError, "Another process"):
                with refresh_session(self.state, now=1200):
                    self.fail("Concurrent refresh acquired the panel")
        with self.assertRaises(RefreshTooSoon):
            check_refresh_ready(self.state, now=1179)
        with refresh_session(self.state, now=1180):
            pass
        self.assertEqual(json.loads(self.state.read_text())["started_at"], 1180)

    def test_refresh_guard_is_shared_across_checkouts(self):
        self.assertFalse(eink.STATE_PATH.is_relative_to(eink.ROOT))
        first = self.state.parent / "first"
        second = self.state.parent / "second"
        with patch.object(eink, "STATE_PATH", self.state):
            with patch.object(eink, "ROOT", first), refresh_session(now=1000):
                with patch.object(eink, "ROOT", second):
                    with self.assertRaisesRegex(RuntimeError, "Another process"):
                        with refresh_session(now=1200):
                            self.fail("Another checkout acquired the panel")
            with patch.object(eink, "ROOT", second):
                with self.assertRaises(RefreshTooSoon):
                    check_refresh_ready(now=1179)

    def test_concurrent_cache_writes_use_distinct_temporary_files(self):
        config = {
            "latitude": 33, "longitude": -96,
            "timezone": "America/Chicago", "temperature_unit": "fahrenheit",
        }
        now = datetime(2026, 12, 8, 12, tzinfo=ZoneInfo(config["timezone"]))
        real_dump = json.dump
        for loader, key in ((load_forecast, "temperature"), (load_air_quality, "aqi")):
            with self.subTest(feed=key):
                cache = self.state.parent / f"{key}.json"
                waiting = Event()
                resume = Event()
                files = []

                def interleave(payload, stream):
                    files.append(stream.name)
                    if payload["forecast"]["hourly"][0][key] == 40:
                        waiting.set()
                        if not resume.wait(10):
                            raise TimeoutError("The second cache writer did not finish")
                    real_dump(payload, stream)

                def load(value):
                    data = {
                        "fetched_at": now.isoformat(),
                        "hourly": [
                            {"time": now.timestamp() + 3600 * index, key: value}
                            for index in range(2)
                        ],
                    }
                    return loader(config, cache, lambda _: data, now)

                with (
                    patch("weather_tracker.storage.json.dump", side_effect=interleave),
                    ThreadPoolExecutor(max_workers=2) as pool,
                ):
                    first = pool.submit(load, 40)
                    try:
                        self.assertTrue(waiting.wait(10))
                        pool.submit(load, 50).result(timeout=10)
                        self.assertEqual(json.loads(cache.read_text())["forecast"]["hourly"][0][key], 50)
                    finally:
                        resume.set()
                    first.result(timeout=10)

                self.assertEqual(len(set(files)), 2)
                self.assertEqual(json.loads(cache.read_text())["forecast"]["hourly"][0][key], 40)

    def test_unrelated_png_does_not_change_physical_refresh_time(self):
        with refresh_session(self.state, now=1000):
            pass
        (self.state.parent / "weather-e6.png").write_bytes(b"new preview")
        with self.assertRaises(RefreshTooSoon):
            check_refresh_ready(self.state, now=1100)
        check_refresh_ready(self.state, now=1180)

    def test_failed_attempt_is_still_throttled_and_bad_state_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "power failure"):
            with refresh_session(self.state, now=1000):
                raise RuntimeError("power failure")
        with self.assertRaises(RefreshTooSoon):
            check_refresh_ready(self.state, now=1100)
        self.state.write_text("{broken")
        with self.assertRaises(ValueError):
            check_refresh_ready(self.state)

    def test_hardware_failure_still_powers_down(self):
        for error in (TimeoutError, KeyboardInterrupt):
            with self.subTest(error=error.__name__):

                class FakePanel:
                    def init(self):
                        raise error("Interrupted initialization")

                config = types.SimpleNamespace(module_exit=Mock())
                package = types.ModuleType("waveshare_epd")
                package.epd3in6e = types.SimpleNamespace(EPD=FakePanel)
                package.epdconfig = config
                with (
                    patch("weather_tracker.outputs.eink.refresh_session", return_value=nullcontext()),
                    patch.dict("sys.modules", {"waveshare_epd": package}),
                    patch("weather_tracker.outputs.eink.sys.path", []),
                ):
                    with self.assertRaises(error):
                        display(Image.new("RGB", (600, 400)))
                config.module_exit.assert_called_once_with(cleanup=True)

    def test_aqi_survives_weather_outage_and_merge_does_not_mutate_inputs(self):
        air = {"hourly": [{"time": 1000, "aqi": 27}]}
        expected = copy.deepcopy(air)
        combined = merge_forecasts(None, air)
        self.assertEqual(combined["hourly"][0]["aqi"], 27)
        self.assertIsNone(combined["hourly"][0]["temperature"])
        self.assertFalse(combined["weather_available"])
        self.assertEqual(air, expected)
        self.assertIsNone(merge_forecasts(None, None))

    def test_large_readings_long_headers_and_polar_solar_labels_stay_in_frame(self):
        now = datetime(2026, 12, 9, tzinfo=ZoneInfo("America/Chicago"))
        start, end = day_bounds(now)
        data = {
            "hourly": [
                {
                    "time": start.timestamp() + i * 3600,
                    "temperature": 60,
                    "wind": 140,
                    "rain": 0,
                    "humidity": 100,
                    "aqi": 500,
                }
                for i in range(25)
            ],
            "solar": [
                {
                    "time": start.timestamp(),
                    "sunrise": start.timestamp() + 60,
                    "sunset": end.timestamp() - 120,
                }
            ],
        }
        config = {
            "timezone": "America/Chicago",
            "temperature_unit": "fahrenheit",
            "location": "A very long city name that must fit beside a Wednesday date",
        }
        original = ImageDraw.ImageDraw.text

        def tracked(draw, xy, label, *args, **kwargs):
            bounds = draw.textbbox(xy, label, font=kwargs.get("font"))
            self.assertGreaterEqual(bounds[0], 0, label)
            self.assertGreaterEqual(bounds[1], 0, label)
            self.assertLessEqual(bounds[2], 600, label)
            self.assertLessEqual(bounds[3], 400, label)
            return original(draw, xy, label, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", tracked):
            for hour in (0, 7, 12, 18, 23):
                with self.subTest(hour=hour):
                    render(config, data, now=now.replace(hour=hour, minute=59))
            render(
                config,
                merge_forecasts(None, {"hourly": data["hourly"]}),
                True,
                now=now,
                air_stale=False,
            )

    def test_humidity_only_forecast_and_unrenderable_solar_values(self):
        now = datetime(2026, 12, 8, tzinfo=ZoneInfo("America/Chicago"))
        start, _ = day_bounds(now)
        payload = {
            "hourly": {
                "time": [start.timestamp(), start.timestamp() + 3600],
                "relative_humidity_2m": [40, 50],
            },
            "daily": {
                "time": [start.timestamp()],
                "sunrise": [1e200],
                "sunset": [None],
            },
        }
        data = normalize(payload, now)
        self.assertTrue(covers_day(data, now))
        self.assertIsNone(data["solar"][0]["sunrise"])
        for row in data["hourly"]:
            row["humidity"] = None
        self.assertFalse(covers_day(data, now))
        payload["hourly"]["time"][1] = 1e200
        with self.assertRaises(ValueError):
            normalize(payload, now)

    @patch("weather_tracker.providers.http.urlopen")
    def test_http_response_size_is_bounded(self, open_url):
        response = open_url.return_value.__enter__.return_value
        response.read.return_value = b" " * (MAX_RESPONSE_BYTES + 1)
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            fetch_json("https://example.test")
        response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)

    def test_truncated_http_response_falls_back_to_aqi_cache(self):
        now = datetime(2026, 12, 8, tzinfo=ZoneInfo("America/Chicago"))
        config = {"latitude": 33, "longitude": -96, "timezone": "America/Chicago"}
        cache = self.state.parent / "aqi.json"
        data = {
            "fetched_at": now.isoformat(),
            "hourly": [
                {"time": now.timestamp(), "aqi": 27},
                {"time": now.timestamp() + 3600, "aqi": 28},
            ],
        }
        load_air_quality(config, cache, Mock(return_value=data), now)
        later = datetime(2026, 12, 8, 1, tzinfo=now.tzinfo)
        cached, stale = load_air_quality(
            config, cache, Mock(side_effect=IncompleteRead(b"")), later
        )
        self.assertTrue(stale)
        self.assertEqual(cached, data)


if __name__ == "__main__":
    unittest.main()
