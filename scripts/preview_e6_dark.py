#!/usr/bin/env python3
"""Render a dark preview; physical display is optional and leaves the timer paused."""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from weather_tracker.outputs.spectra6 import ROOT, render
from weather_tracker.outputs.colors import dark_frame
from weather_tracker.conditions import load_conditions
from weather_tracker.sources import prepare_sources, read_config


def check_display_ready(last_frame, now=None):
    from weather_tracker.outputs.eink import check_refresh_ready

    for unit in ("eink-weather-e6.timer", "eink-weather-e6.service"):
        result = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode not in (0, 3, 4):
            raise ValueError(f"Cannot inspect {unit}: {result.stderr.strip()}")
        if result.stdout.strip() in (
            "active",
            "activating",
            "deactivating",
            "reloading",
        ):
            raise ValueError(f"{unit} must be inactive before a physical preview")
    check_refresh_ready(last_frame, now)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--zip", dest="zip_code")
    parser.add_argument("--output", type=Path, default=ROOT / "weather-e6-dark.png")
    parser.add_argument(
        "--display",
        action="store_true",
        help="Pi only; stop the normal timer first and allow 180s after the last refresh",
    )
    args = parser.parse_args()
    if args.display:
        from weather_tracker.outputs.eink import STATE_PATH, display

        try:
            check_display_ready(STATE_PATH)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    cache = ROOT / ".weather-chart-cache.json"
    try:
        config, weather_loader, air_loader = prepare_sources(
            read_config(args.config), cache.with_suffix(".location.json"), args.zip_code
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    data, stale, air_stale = load_conditions(
        config, cache, ROOT / ".air-quality-cache.json",
        weather_loader=weather_loader, air_loader=air_loader,
    )
    config["theme"] = "dark"
    frame = render(config, data, stale, air_stale=air_stale)
    if args.display:
        display(frame, config.get("rotation", 180))
        frame.save(ROOT / "weather-e6.png")
        print(
            "Dark preview displayed. The normal timer remains paused."
        )

    frame.save(args.output)
    print(f"Dark preview saved: {args.output}")


if __name__ == "__main__":
    main()
