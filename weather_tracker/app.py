"""Load dashboard settings, collect weather data, and select an output."""

import argparse
import json
import logging
from pathlib import Path

from weather_tracker.conditions import load_conditions
from weather_tracker.dashboard_model import build_dashboard
from weather_tracker.paths import ROOT
from weather_tracker.presentation import THEMES, chart_colors, selected_charts
from weather_tracker.storage import write_json_atomic


def main():
    from weather_tracker.sources import prepare_sources, read_config

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="Override the default or local config")
    parser.add_argument("--zip", dest="zip_code", help="Use an exact five-digit US ZIP code")
    parser.add_argument("--theme", choices=THEMES, help="Override the config's display theme")
    parser.add_argument(
        "--cache", type=Path, default=ROOT / ".weather-chart-cache.json"
    )
    parser.add_argument(
        "--air-cache", type=Path, default=ROOT / ".air-quality-cache.json"
    )
    parser.add_argument("--format", choices=("png", "json"), default="png",
                        help="Render a panel frame or export the dashboard data")
    parser.add_argument("--output", type=Path, help="Write the selected output to this path")
    parser.add_argument("--display", action="store_true")
    args = parser.parse_args()
    if args.display and args.format != "png":
        parser.error("--display requires PNG output")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        config = read_config(args.config)
        if args.theme:
            config["theme"] = args.theme
        chart_colors(config)
        selected_charts(config)
        config, weather_loader, air_loader = prepare_sources(
            config, args.cache.with_suffix(".location.json"), args.zip_code
        )
    except (OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    data, stale, air_stale = load_conditions(
        config, args.cache, args.air_cache, weather_loader=weather_loader,
        air_loader=air_loader,
    )
    model = build_dashboard(config, data, stale, air_stale=air_stale)
    if args.format == "json":
        if args.output:
            write_json_atomic(args.output, model, private=False, indent=2, allow_nan=False)
        else:
            print(json.dumps(model, indent=2, allow_nan=False))
        return

    from weather_tracker.outputs.spectra6 import render_dashboard

    image = render_dashboard(model)
    logging.info(
        "%d charts rendered; weather_stale=%s AQI_stale=%s",
        len(model["charts"]), stale, air_stale,
    )
    if args.display:
        from weather_tracker.outputs.eink import RefreshTooSoon, display

        try:
            display(image, config.get("rotation", 180))
        except RefreshTooSoon as exc:
            logging.info("Panel refresh deferred: %s", exc)
            return
        logging.info("Weather frame displayed; panel asleep")
    image.save(args.output or ROOT / "weather-e6.png")


if __name__ == "__main__":
    main()
