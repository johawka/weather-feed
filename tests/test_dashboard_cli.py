import io
import json
import runpy
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PIL import Image

from weather_tracker.data import day_bounds
from weather_tracker.paths import ROOT


class DashboardCliTests(unittest.TestCase):
    def test_fixture_generates_widget_json_and_a_panel_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            config_path = ROOT / "weather_config.json"
            config = json.loads(config_path.read_text())
            now = datetime.now(ZoneInfo(config["timezone"]))
            begin, end = (int(t.timestamp()) for t in day_bounds(now))
            weather = {
                "fetched_at": now.isoformat(),
                "hourly": [
                    {"time": stamp, "temperature": 60, "rain": 0}
                    for stamp in range(begin, end + 1, 3600)
                ],
            }
            air = {
                "fetched_at": now.isoformat(),
                "hourly": [
                    {"time": stamp, "aqi": 25}
                    for stamp in range(begin, end + 1, 3600)
                ],
            }
            png = temp / "dashboard.png"
            exported_json = temp / "widget.json"
            previous_json = '{"previous": true}'
            exported_json.write_text(previous_json)
            exported_json.chmod(0o640)
            original_replace = Path.replace
            before_replace = []

            def observe_replace(source, destination):
                if destination == exported_json:
                    before_replace.append(destination.read_text())
                return original_replace(source, destination)

            cli = [
                str(ROOT / "dashboard.py"), "--config", str(config_path),
                "--cache", str(temp / "weather.json"), "--air-cache", str(temp / "air.json"),
            ]
            with (
                patch("weather_tracker.providers.open_meteo.fetch_json",
                      side_effect=AssertionError("Smoke test must not use the network")),
                patch.dict("weather_tracker.sources.REGISTRY", {
                    "weather": {"open-meteo": lambda _: weather},
                    "air_quality": {"open-meteo": lambda _: air},
                }),
            ):
                with patch("sys.argv", [*cli, "--format", "json"]), redirect_stdout(io.StringIO()) as output:
                    runpy.run_path(cli[0], run_name="__main__")
                with patch("sys.argv", [*cli, "--output", str(png)]):
                    runpy.run_path(cli[0], run_name="__main__")
                with (
                    patch("sys.argv", [*cli, "--format", "json", "--output", str(exported_json)]),
                    patch.object(Path, "replace", observe_replace),
                ):
                    runpy.run_path(cli[0], run_name="__main__")

            model = json.loads(output.getvalue())
            self.assertEqual(before_replace, [previous_json])
            self.assertEqual(json.loads(exported_json.read_text())["location"], model["location"])
            self.assertEqual(stat.S_IMODE(exported_json.stat().st_mode), 0o640)
            self.assertEqual(model["schema_version"], 1)
            self.assertEqual(model["location"], "Dallas, TX")
            self.assertEqual(model["sources"]["weather"]["status"], "fresh")
            self.assertEqual(model["sources"]["air_quality"]["status"], "fresh")
            self.assertEqual(model["charts"]["temperature"]["current"]["value"], 60)
            self.assertEqual(
                [credit["name"] for credit in model["sources"]["air_quality"]["attribution"]],
                ["Open-Meteo", "CAMS"],
            )
            with Image.open(png) as image:
                image.load()
                self.assertEqual(image.size, (600, 400))
                self.assertEqual(image.mode, "RGB")
