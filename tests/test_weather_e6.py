import json
import sys
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from weather_tracker.outputs.spectra6 import RED, render
from weather_tracker.forecast import day_bounds

ROOT = Path(__file__).resolve().parents[1]


class E6Tests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "weather_config.json").read_text())
        self.now = datetime(
            2026, 12, 7, 16, 30, tzinfo=ZoneInfo(self.config["timezone"])
        )
        begin, _ = day_bounds(self.now)
        self.data = {
            "fetched_at": self.now.isoformat(),
            "current": {},
            "hourly": [
                {
                    "time": begin.timestamp() + 3600 * i,
                    "temperature": 60,
                    "wind": 8,
                    "rain": 20,
                }
                for i in range(25)
            ],
        }

    def test_native_size_and_only_supported_pigments(self):
        image = render(self.config, self.data, now=self.now)
        self.assertEqual(image.size, (600, 400))
        self.assertEqual(image.mode, "RGB")
        colors = {color for _, color in image.getcolors(256)}
        self.assertLessEqual(
            colors,
            {
                (0, 0, 0),
                (255, 255, 255),
                (255, 255, 0),
                (255, 0, 0),
                (0, 0, 255),
                (0, 255, 0),
            },
        )

    def test_chart_data_remains_black_while_icons_use_color(self):
        for i, row in enumerate(self.data["hourly"]):
            row["temperature"] = 60 + i
        image = render(self.config, self.data, now=self.now)
        begin, end = day_bounds(self.now)
        marker = round(
            20
            + 560
            * (self.now.timestamp() - begin.timestamp())
            / (end.timestamp() - 60 - begin.timestamp())
        )
        self.assertIn(
            RED,
            {
                color
                for _, color in image.crop(
                    (marker - 14, 65, marker + 15, 345)
                ).getcolors(256)
            },
        )
        for bounds in ((0, 65, marker - 14, 345), (marker + 15, 65, 600, 345)):
            self.assertLessEqual(
                {color for _, color in image.crop(bounds).getcolors(256)},
                {(0, 0, 0), (255, 255, 255)},
            )

    def test_custom_chart_color_and_dark_theme_keep_native_pigments(self):
        config = {**self.config, "chart_colors": {"temperature": "green"}}
        light = render(config, self.data, now=self.now)
        self.assertEqual(light.getpixel((0, 0)), (255, 255, 255))
        self.assertIn((0, 255, 0), {color for _, color in light.getcolors(256)})
        dark = render({**config, "theme": "dark"}, self.data, now=self.now)
        self.assertEqual(dark.getpixel((0, 0)), (0, 0, 0))
        self.assertIn((0, 255, 0), {color for _, color in dark.getcolors(256)})
        self.assertLessEqual(
            {color for _, color in dark.getcolors(256)},
            {color for _, color in light.getcolors(256)},
        )
        with self.assertRaisesRegex(ValueError, "Color for temperature"):
            render({**config, "chart_colors": {"temperature": "purple"}}, self.data)

    def test_aqi_number_and_category_stay_to_the_right_of_the_icon(self):
        config = {**self.config, "charts": ["aqi"]}
        for row in self.data["hourly"]:
            row["aqi"] = 58
        original_text = ImageDraw.ImageDraw.text
        original_paste = Image.Image.paste

        for now in (self.now, self.now.replace(hour=23, minute=59)):
            labels = {}
            icons = []

            def capture_text(draw, xy, label, *args, **kwargs):
                if label in ("58", "Moderate"):
                    labels[label] = (draw.textbbox(xy, label, font=kwargs["font"]), kwargs["font"].size)
                return original_text(draw, xy, label, *args, **kwargs)

            def capture_icon(image, tile, box=None, mask=None):
                if isinstance(tile, Image.Image) and tile.size == (28, 28):
                    icons.append(box)
                return original_paste(image, tile, box, mask)

            with (
                patch.object(ImageDraw.ImageDraw, "text", capture_text),
                patch.object(Image.Image, "paste", capture_icon),
            ):
                render(config, self.data, now=now)

            self.assertEqual(len(icons), 1)
            number, number_size = labels["58"]
            category, category_size = labels["Moderate"]
            self.assertLessEqual(icons[0][0] + 28, number[0])
            self.assertLess(number[2], category[0])
            self.assertLessEqual(category[2], 580)
            self.assertGreater(number_size, category_size)

    def test_missing_tracks_offline_edges_and_dst_render(self):
        for row in self.data["hourly"]:
            row.update(wind=None, rain=None)
        for hour in (0, 12, 23):
            for data in (None, self.data):
                with self.subTest(hour=hour, offline=data is None):
                    image = render(
                        self.config, data, True, self.now.replace(hour=hour, minute=59)
                    )
                    self.assertEqual(image.size, (600, 400))
        for month, day in ((3, 8), (11, 1)):
            self.assertEqual(
                render(
                    self.config, None, True, self.now.replace(month=month, day=day)
                ).size,
                (600, 400),
            )

    def test_official_driver_packs_native_landscape_to_four_bit_pixels(self):
        import importlib.util

        fake_config = types.ModuleType("waveshare_epd.epdconfig")
        for pin in ("RST_PIN", "DC_PIN", "BUSY_PIN", "CS_PIN"):
            setattr(fake_config, pin, 0)
        package = types.ModuleType("waveshare_epd")
        package.__path__ = []
        package.epdconfig = fake_config
        with patch.dict(
            sys.modules,
            {"waveshare_epd": package, "waveshare_epd.epdconfig": fake_config},
        ):
            spec = importlib.util.spec_from_file_location(
                "waveshare_epd.epd3in6e", ROOT / "vendor/waveshare_epd/epd3in6e.py"
            )
            driver = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(driver)
            buf = driver.EPD().getbuffer(render(self.config, self.data, now=self.now))
        self.assertEqual(len(buf), 120000)
        self.assertLessEqual(
            {n for b in buf for n in (b >> 4, b & 15)}, {0, 1, 2, 3, 5, 6}
        )


if __name__ == "__main__":
    unittest.main()
