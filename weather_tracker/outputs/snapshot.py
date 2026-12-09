#!/usr/bin/env python3
"""Personal e-paper weather and date display using Open-Meteo."""
import argparse
import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

from weather_tracker.outputs.icons import draw_icon
from weather_tracker.providers.open_meteo import description, fetch_weather

from weather_tracker.paths import ROOT


def cache_identity(config):
    return {key: config[key] for key in ("latitude", "longitude", "timezone", "temperature_unit")}


def load_weather(config, cache, fetch=fetch_weather, now=None):
    now = now or datetime.now(timezone.utc)
    cached = None
    try:
        stored = json.loads(cache.read_text())
        if stored["identity"] != cache_identity(config):
            raise ValueError("Cached weather belongs to another location or unit")
        candidate = stored["weather"]
        updated = datetime.fromisoformat(candidate["fetched_at"])
        if updated.tzinfo is None:
            raise ValueError("Cache timestamp has no timezone")
        for key in ("temperature", "high", "low"):
            if not isinstance(candidate[key], (int, float)) or not math.isfinite(candidate[key]):
                raise ValueError("Invalid cached value")
        int(candidate["code"])
        candidate["date"]
        age = (now-updated).total_seconds()
        if age >= 0:
            cached = candidate
        if 0 <= age < 900 and candidate["date"] == now.astimezone(ZoneInfo(config["timezone"])).date().isoformat():
            return candidate, False
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        data = fetch(config)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        logging.warning("Weather request failed: %s", exc)
        return cached, True
    try:
        temporary = cache.with_suffix(cache.suffix + ".tmp")
        temporary.write_text(json.dumps({"identity": cache_identity(config), "weather": data}))
        temporary.replace(cache)
    except OSError as exc:
        logging.warning("Could not save weather cache: %s", exc)
    return data, False


def day_progress(now):
    """Wall-clock position on a 24-hour scale, including local DST days."""
    return (now.hour*3600 + now.minute*60 + now.second)/86400


def render(config, data, stale=False, now=None):
    now = now or datetime.now(ZoneInfo(config["timezone"]))
    now = now.astimezone(ZoneInfo(config["timezone"]))
    image = Image.new("L", (250, 122), 255)
    draw = ImageDraw.Draw(image)
    font_path = ROOT / "assets/fonts/AtkinsonHyperlegible-Bold.ttf"

    def text(x, y, value, size, width, fill=0):
        face = ImageFont.truetype(str(font_path), size)
        value = str(value)
        if draw.textlength(value, font=face) > width:
            while value and draw.textlength(value + "...", font=face) > width:
                value = value[:-1]
            value += "..."
        box = draw.textbbox((0, 0), value, font=face)
        draw.text((x, y-box[1]), value, font=face, fill=fill)

    draw.rounded_rectangle((3, 2, 246, 27), radius=5, fill=0)
    text(11, 8, f"{now:%a, %b} {now.day}  {now.year}", 17, 158, 255)
    text(174, 12, "Open-Meteo.com", 7, 68, 255)
    if data:
        condition, kind = description(data["code"])
        if stale:
            updated = datetime.fromisoformat(data["fetched_at"]).astimezone(ZoneInfo(config["timezone"]))
            condition = f"Cached {updated:%m/%d}"
        icon = Image.new("L", (70, 94), 255)
        draw_icon(ImageDraw.Draw(icon), kind, bool(data.get("is_day", 1)))
        icon = icon.crop((0, 30, 70, 94)).resize((60, 55), Image.Resampling.LANCZOS)
        image.paste(icon, (3, 29))
        draw = ImageDraw.Draw(image)
        unit = "F" if config["temperature_unit"] == "fahrenheit" else "C"
        text(76, 32, f"{round(data['temperature'])}°{unit}", 40, 166)
        text(78, 69, condition, 12, 160)
        today = now.date().isoformat()
        daily = (f"H {round(data['high'])}°  L {round(data['low'])}°"
                 if data["date"] == today else "Forecast stale")
        text(139, 85, daily, 11, 105)
    else:
        text(13, 38, "Weather unavailable", 22, 227)
        text(13, 62, "Will retry automatically", 14, 227)
    text(8, 85, config["location"], 10, 129)
    text(9, 98, "AM", 9, 25)
    text(225, 98, "PM", 9, 21)
    clock = now.strftime("%I:%M %p").lstrip("0")
    face = ImageFont.truetype(str(font_path), 12)
    text((250-draw.textlength(clock, font=face))/2, 96, clock, 12, 130)
    left, right, top, bottom = 8, 241, 111, 119
    marker = left + round((right-left)*day_progress(now))
    draw.rounded_rectangle((left, top, right, bottom), radius=3, outline=0, width=1)
    if marker > left:
        draw.rectangle((left+1, top+1, min(marker, right-1), bottom-1), fill=0)
    noon = round((left+right)/2)
    draw.line((noon, top-1, noon, bottom+1), fill=0)
    if marker >= noon:
        draw.line((noon, top+1, noon, bottom-1), fill=255)
    draw.polygon([(marker-2, top-4), (marker+2, top-4), (marker, top-1)], fill=0)
    return image.point(lambda value: 255 if value >= 128 else 0, mode="1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "weather_config.json")
    parser.add_argument("--output", type=Path, default=ROOT / "weather-preview.png")
    parser.add_argument("--cache", type=Path, default=ROOT / ".weather-cache.json")
    parser.add_argument("--display", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    config = json.loads(args.config.read_text())
    if config["temperature_unit"] not in ("fahrenheit", "celsius"):
        parser.error("temperature_unit must be fahrenheit or celsius")
    data, stale = load_weather(config, args.cache)
    image = render(config, data, stale)
    image.save(args.output)
    image.resize((1000, 488), Image.Resampling.NEAREST).save(
        args.output.with_name(args.output.stem + "-large.png"))
    logging.info("%s: %s", config["location"], "cached/unavailable" if stale else "fresh weather")
    if args.display:
        from weather_tracker.outputs.legacy_v4 import display
        display(image, config.get("rotation", 180))
        logging.info("Weather/date screen displayed; panel asleep")


if __name__ == "__main__":
    main()
