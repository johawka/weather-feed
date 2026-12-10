import base64
import json
import unittest
from datetime import datetime, timezone
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator
from zoneinfo import ZoneInfo

from PIL import Image

from weather_tracker.data import day_bounds
from weather_tracker.sources import REGISTRY
from weather_tracker.web import create_app


class BrowserDashboardTests(unittest.TestCase):
    def setUp(self):
        cache = self.enterContext(TemporaryDirectory())
        self.app = validator(create_app(cache))
        self.enterContext(patch.dict(REGISTRY["geocoder"], {
            "open-meteo": self.zip_location,
        }))
        self.weather_locations = []
        self.enterContext(patch.dict(REGISTRY["weather"], {"open-meteo": self.forecast}))
        self.enterContext(patch.dict(REGISTRY["air_quality"], {"open-meteo": self.air_quality}))

    def request(self, path="/api/dashboard", method="POST", body=b"{}", mime="application/json"):
        environ, response = {}, {}
        setup_testing_defaults(environ)
        environ.update(PATH_INFO=path, QUERY_STRING="", REQUEST_METHOD=method, CONTENT_TYPE=mime,
                       CONTENT_LENGTH=str(len(body)), **{"wsgi.input": BytesIO(body)})

        def start_response(status, headers, exc_info=None):
            response.update(status=int(status[:3]), headers=dict(headers))

        output = self.app(environ, start_response)
        try:
            return response, b"".join(output)
        finally:
            output.close()

    def model(self, location):
        response, body = self.request(body=json.dumps(location).encode())
        self.assertEqual(200, response["status"], body[:100])
        self.assertEqual("no-store", response["headers"]["Cache-Control"])
        return json.loads(body)

    def zip_location(self, code):
        if code != "02108":
            raise ValueError("No ZIP match")
        return {"location": "Boston, Massachusetts", "latitude": 42.35843,
                "longitude": -71.05977, "timezone": "America/New_York"}

    @staticmethod
    def stamps(config):
        now = datetime.now(timezone.utc)
        start, _ = day_bounds(now.astimezone(ZoneInfo(config["timezone"])))
        return now.isoformat(), [start.timestamp() + 3600 * hour for hour in range(25)]

    def forecast(self, config):
        self.weather_locations.append((config["latitude"], config["longitude"]))
        updated, stamps = self.stamps(config)
        return {"fetched_at": updated, "hourly": [
            {"time": stamp, "temperature": 60, "wind": 8, "rain": 15, "humidity": 48}
            for stamp in stamps
        ]}

    def air_quality(self, config):
        updated, stamps = self.stamps(config)
        return {"fetched_at": updated, "hourly": [{"time": stamp, "aqi": 24} for stamp in stamps]}

    def test_default_uses_live_feeds_and_panel_dimensions(self):
        data = self.model({"screen": "spectra-6-3in6", "layout": "five-chart"})
        self.assertEqual(("Dallas, TX", "default"), (data["location"], data["mode"]))
        self.assertEqual("fresh", data["sources"]["weather"]["status"])
        self.assertEqual("fresh", data["sources"]["air_quality"]["status"])
        self.assertEqual(5, len(data["readings"]))
        self.assertEqual((600, 400), (data["width"], data["height"]))
        with Image.open(BytesIO(base64.b64decode(data["image"]))) as frame:
            self.assertEqual((600, 400), frame.size)
        self.model({})
        self.assertEqual(1, len(self.weather_locations))

    def test_zip_and_browser_coordinates_follow_separate_location_paths(self):
        by_zip = self.model({"zip": "02108"})
        located = self.model({"latitude": 42.35843, "longitude": -71.05977,
                              "timezone": "America/New_York"})
        self.assertEqual(("Boston, Massachusetts", "zip"), (by_zip["location"], by_zip["mode"]))
        self.assertEqual(("Near you", "located"), (located["location"], located["mode"]))
        self.assertEqual([(42.35843, -71.05977), (42.36, -71.06)], self.weather_locations)
        self.assertNotIn("latitude", located)
        self.assertNotIn("longitude", located)

    def test_invalid_inputs_do_not_call_weather_feeds(self):
        for bad in (b"[]", b"{" * 1025, b'{"zip":2108}', b'{"zip":"123456"}',
                    b'{"screen":"unknown"}', b'{"layout":"unknown"}', b'{"screen":[]}',
                    b'{"latitude":true,"longitude":0,"timezone":"UTC"}',
                    b'{"latitude":0,"longitude":181,"timezone":"UTC"}',
                    b'{"latitude":0,"longitude":0,"timezone":"../etc/passwd"}'):
            with self.subTest(body=bad[:50]):
                self.assertEqual(400, self.request(body=bad)[0]["status"])
        self.assertEqual(400, self.request(mime="text/plain")[0]["status"])
        self.assertEqual(422, self.request(body=b'{"zip":"00000"}')[0]["status"])
        self.assertEqual([], self.weather_locations)

    def test_only_known_static_files_are_served(self):
        response, body = self.request("/", "GET", b"")
        self.assertIn(b"Use my location", body)
        self.assertIn("script", body.decode())
        self.assertIn("geolocation=(self)", response["headers"]["Permissions-Policy"])
        self.assertNotIn("Access-Control-Allow-Origin", response["headers"])
        self.assertEqual(404, self.request("/weather_config.local.json", "GET", b"")[0]["status"])
        self.assertEqual(405, self.request("/api/dashboard", "GET", b"")[0]["status"])
