import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import Mock

from weather_tracker.location import resolve_zip
from weather_tracker.providers.open_meteo import geocode_zip


class LocationTests(unittest.TestCase):
    def test_exact_zip_with_leading_zero_is_cached(self):
        approximate = {"country_code": "US", "postcodes": ["02109"], "name": "Other"}
        exact = {
            "name": "Boston", "admin1": "Massachusetts", "country_code": "US",
            "postcodes": ["02108"], "latitude": 42.36, "longitude": -71.06,
            "timezone": "America/New_York",
        }
        fetch = Mock(return_value={"results": [approximate, exact]})
        geocode = partial(geocode_zip, fetch=fetch)
        config = {"zip_code": "02108", "theme": "dark"}
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp) / "location.json"
            result = resolve_zip(config, cache, geocode=geocode, source="open-meteo")
            self.assertEqual(result["location"], "Boston, Massachusetts")
            self.assertEqual(result["timezone"], "America/New_York")
            self.assertEqual(result["theme"], "dark")
            self.assertIn("name=02108", fetch.call_args.args[0])
            self.assertEqual(resolve_zip(config, cache, geocode=geocode, source="open-meteo"), result)
            fetch.assert_called_once()
            fetch.return_value = {"results": [exact]}
            with self.assertRaisesRegex(ValueError, "No exact US ZIP match for 10001"):
                resolve_zip(config, cache, "10001", geocode=geocode, source="open-meteo")

    def test_invalid_zip_is_rejected_before_lookup(self):
        fetch = Mock()
        with self.assertRaisesRegex(ValueError, "five-digit US ZIP"):
            resolve_zip({"zip_code": 2108}, Path("unused"), geocode=fetch, source="test")
        fetch.assert_not_called()
