#!/usr/bin/env python3
"""Live full-screen temperature, wind and rain-chance chart for the e-paper HAT."""
import argparse
import logging
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageChops, ImageDraw, ImageFont

from weather_tracker.outputs.icons import draw_icon
from weather_tracker.data import day_bounds
from weather_tracker.series import day_rows, value_at, wind_ceiling

from weather_tracker.paths import ROOT



def render(config, data, stale=False, now=None):
    now = (now or datetime.now(ZoneInfo(config["timezone"]))).astimezone(ZoneInfo(config["timezone"]))
    start, end = day_bounds(now)
    begin, finish = start.timestamp(), end.timestamp()
    rows = day_rows(data, now)
    image = Image.new("L", (250, 122), 255)
    current = (data or {}).get("current", {})
    recent = current.get("time") is not None and abs(now.timestamp()-current["time"]) < 7200
    kind = current.get("condition", "unknown") if recent and not stale else "unknown"
    icon = Image.new("L", (70, 100), 255)
    draw_icon(ImageDraw.Draw(icon), kind, current.get("is_day", True))
    bounds = ImageChops.invert(icon).getbbox()
    if bounds:
        icon = icon.crop(bounds)
        icon.thumbnail((12, 12), Image.Resampling.LANCZOS)
    left, right = 37, 241
    occupied = []

    def font(size=10, bold=False):
        weight = "Bold" if bold else "Regular"
        return ImageFont.truetype(str(ROOT/f"assets/fonts/AtkinsonHyperlegible-{weight}.ttf"), size)

    # Compose the icon before opening the drawing context.
    city = config.get("location", "")
    city_size = 9
    while city_size > 6 and font(city_size, True).getlength(city) > 104:
        city_size -= 1
    city_x = 19
    if bounds:
        icon_x = 3
        image.paste(icon, (icon_x, 1))
        occupied.append((icon_x, 1, icon_x+icon.width, 1+icon.height))
    draw = ImageDraw.Draw(image)

    def text(x, y, value, size=10, bold=False, reserve=False):
        x, y = round(x), round(y)
        face = font(size, bold)
        box = draw.textbbox((0, 0), value, font=face)
        draw.text((x, y-box[1]), value, font=face, fill=0)
        rect = (x, y, x+draw.textlength(value, font=face), y+box[3]-box[1])
        if reserve:
            occupied.append(rect)
        return rect

    def x(stamp):
        return round(left+(right-left)*max(0, min(1, (stamp-begin)/(finish-begin))))

    # Keep the location in the existing top margin, outside the chart lanes.
    text(city_x, 3, city, city_size, True, reserve=True)

    marker = x(now.timestamp())
    clock = now.strftime("%I:%M %p").lstrip("0")
    readings = [value_at(rows, now.timestamp(), k) for k in ('temperature', 'wind', 'rain')]
    unit = 'F' if config['temperature_unit'] == 'fahrenheit' else 'C'
    labels = [f"{round(readings[0])}°{unit}" if readings[0] is not None else None,
              f"{round(readings[1])} mph" if readings[1] is not None else None,
              f"{round(readings[2])}%" if readings[2] is not None else None]
    width = max([font(9, True).getlength(clock)]+[font(10, True).getlength(v) for v in labels if v])
    side = 1 if marker+9+width <= right else -1
    def following_x(value, size=10):
        return marker+9 if side == 1 else marker-9-font(size, True).getlength(value)
    clock_width = font(9, True).getlength(clock)
    clock_x = marker-9-clock_width if marker-9-clock_width >= left else marker+9
    occupied.append((clock_x-1, 10, clock_x+clock_width+1, 19))
    if stale:
        if data:
            updated = datetime.fromisoformat(data['fetched_at']).astimezone(now.tzinfo)
            status = f"Cached {updated:%H:%M}"
        else:
            status = 'Offline'
        text(100, 3, status, 8, True, reserve=True)

    # Tiny thermometer, wind and droplet icons identify each lane.
    draw.rounded_rectangle((13, 23, 17, 33), radius=2, outline=0)
    draw.ellipse((11, 30, 19, 38), outline=0)
    draw.line((15, 26, 15, 35), fill=0)

    draw.line((8, 63, 23, 63), fill=0)
    draw.arc((19, 59, 25, 65), 270, 90, fill=0)
    draw.line((8, 67, 19, 67), fill=0)
    draw.arc((16, 67, 22, 73), 270, 90, fill=0)

    draw.polygon(((15, 89), (10, 97), (10, 100), (13, 103), (17, 103), (20, 100), (20, 97)), outline=0)

    text(3, 41, "TEMP", 8, True)
    text(3, 76, "WIND", 8, True)
    text(4, 105, "RAIN", 8, True)
    valid_temp = [r for r in rows if r["temperature"] is not None]
    today_temp = [r for r in valid_temp if r["time"] < finish]
    temp_point = None
    if valid_temp:
        low = min(r["temperature"] for r in valid_temp)
        high = max(r["temperature"] for r in valid_temp)
        if high-low < 2:
            middle = (high+low)/2
            low, high = middle-1, middle+1
        def ty(value):
            return round(47-(value-low)*27/(high-low))
        # Do not bridge a missing hour, even if surrounding values exist.
        previous = None
        for row in rows:
            if row["temperature"] is None:
                previous = None
                continue
            point = (x(row["time"]), ty(row["temperature"]))
            draw.ellipse((point[0]-1, point[1]-1, point[0]+1, point[1]+1), fill=0)
            if previous and row["time"]-previous[0]["time"] <= 3600:
                draw.line((previous[1], point), fill=0, width=2)
                if previous[0]["time"] <= now.timestamp() <= row["time"]:
                    fraction = (now.timestamp()-previous[0]["time"])/(row["time"]-previous[0]["time"])
                    value = previous[0]["temperature"] + fraction*(row["temperature"]-previous[0]["temperature"])
                    temp_point = ty(value)
            previous = (row, point)
        if today_temp:
            daily_high = round(max(r['temperature'] for r in today_temp))
            daily_low = round(min(r['temperature'] for r in today_temp))
            summary = f"H {daily_high}°  L {daily_low}°"
            text(right-font(8, True).getlength(summary), 2, summary, 8, True, reserve=True)
    else:
        text(105, 30, "No data", 10)


    wind_rows = [r for r in rows if r["time"] < finish and r["wind"] is not None]
    if wind_rows:
        ceiling = wind_ceiling([r["wind"] for r in wind_rows])
        for row in wind_rows:
            px, py = x(row["time"]), round(81-row["wind"]*20/ceiling)
            draw.line((px, py, px, 81), fill=0)
            draw.ellipse((px-2, py-2, px+2, py+2), fill=255, outline=0)
        peak = max(wind_rows, key=lambda r: r["wind"])
        px, py = x(peak["time"]), round(81-peak["wind"]*20/ceiling)
        draw.ellipse((px-2, py-2, px+2, py+2), fill=0)
        summary = f"{round(peak['wind'])} mph"
        text(right-font(8, True).getlength(summary), 50, summary, 8, True, reserve=True)
    else:
        text(105, 66, "No data", 10)


    # Open-Meteo probabilities describe the PRECEDING hour, so 01:00 maps
    # to the 00:00–01:00 bar; tomorrow's 00:00 is today's final interval.
    rain_rows = [r for r in rows if begin < r["time"] <= finish and r["rain"] is not None]
    if rain_rows:
        for row in rain_rows:
            start_x, end_x = x(max(begin, row["time"]-3600)), x(row["time"])
            height = round(row["rain"]*18/100)
            if height:
                draw.rectangle((start_x+1, 108-height, max(start_x+1, end_x-2), 108), fill=0)
            else:
                draw.point((round((start_x+end_x)/2), 108), fill=0)
        peak = max(rain_rows, key=lambda r: r['rain'])
        summary = f"{round(peak['rain'])}%"
        text(right-font(8, True).getlength(summary), 84, summary, 8, True, reserve=True)
    else:
        text(105, 97, "No data", 10)

    def current_label(value, y):
        width = font(10, True).getlength(value)
        cx = following_x(value)
        draw.rectangle((round(cx)-2, y-2, round(cx+width)+2, y+9), fill=255)
        text(cx, y, value, 10, True, reserve=True)
    draw.rectangle((round(clock_x)-1, 10, round(clock_x+clock_width)+1, 19), fill=255)
    text(clock_x, 11, clock, 9, True, reserve=True)
    for label, y in zip(labels, (28, 67, 96)):
        if label:
            current_label(label, y)

    if today_temp:
        for label, row in (("H", max(today_temp, key=lambda r: r['temperature'])),
                           ("L", min(today_temp, key=lambda r: r['temperature']))):
            px, py = x(row['time']), ty(row['temperature'])
            draw.ellipse((px-2, py-2, px+2, py+2), fill=0)
            width = font(9, True).getlength(label)
            label_x = px-width/2
            label_y = py+6 if label == 'H' else py-13
            rect = (label_x-1, label_y-1, label_x+width+1, label_y+8)
            if any(rect[0] < r[2]+1 and rect[2] > r[0]-1 and rect[1] < r[3]+1 and rect[3] > r[1]-1 for r in occupied):
                label_y = py+6
            draw.rectangle((round(label_x)-1, label_y-1, round(label_x+width)+1, label_y+8), fill=255)
            text(label_x, label_y, label, 9, True, reserve=True)

    # Break the now line around annotations so it cannot strike through text.
    for py in range(0, 114, 4):
        if not any(r[0]-2 <= marker <= r[2]+2 and r[1]-2 <= py <= r[3]+2 for r in occupied):
            draw.line((marker, py, marker, py+1), fill=0)
    clock_edge = round(clock_x+clock_width+2) if clock_x < marker else round(clock_x-2)
    draw.line((clock_edge, 15, marker, 15), fill=0)
    draw.line((marker, 12, marker, 18), fill=0)
    if temp_point is not None:
        draw.ellipse((marker-3, temp_point-3, marker+3, temp_point+3), fill=255, outline=0)
        draw.ellipse((marker-1, temp_point-1, marker+1, temp_point+1), fill=0)

    wind_now = value_at(rows, now.timestamp(), 'wind')
    if wind_now is not None and wind_rows:
        wind_y = round(81-wind_now*20/ceiling)
        draw.line((marker, wind_y, marker, 81), fill=0, width=2)
        draw.ellipse((marker-3, wind_y-3, marker+3, wind_y+3), fill=255, outline=0)
        draw.ellipse((marker-1, wind_y-1, marker+1, wind_y+1), fill=0)

    rain_now = value_at(rows, now.timestamp(), 'rain')
    if rain_now is not None:
        rain_y = round(108-rain_now*18/100)
        draw.line((marker, rain_y, marker, 108), fill=0, width=2)
        draw.ellipse((marker-3, rain_y-3, marker+3, rain_y+3), fill=255, outline=0)
        draw.ellipse((marker-1, rain_y-1, marker+1, rain_y+1), fill=0)

    draw.line((left, 112, right, 112), fill=0)
    if marker > left:
        draw.rectangle((left, 111, marker, 113), fill=0)
    for hour, label in ((0, '12AM'), (6, '6AM'), (12, '12PM'), (18, '6PM'), (24, '11:59PM')):
        stamp = end.timestamp()-60 if hour == 24 else datetime.combine(now.date(), datetime.min.time().replace(hour=hour), now.tzinfo).timestamp()
        tick = x(stamp)
        draw.line((tick, 110, tick, 114), fill=0)
        if tick <= marker:
            draw.line((tick, 111, tick, 113), fill=255)
        size = 7 if hour == 24 else 8
        width = font(size, True).getlength(label)
        text(max(left, min(tick-width/2, right-width)), 116, label, size, True)
    return image.point(lambda value: 255 if value >= 128 else 0, mode="1")


def main():
    from weather_tracker.sources import prepare_sources, read_config

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--zip", dest="zip_code")
    parser.add_argument("--cache", type=Path, default=ROOT/".weather-chart-cache.json")
    parser.add_argument("--output", type=Path, default=ROOT/"weather-chart.png")
    parser.add_argument("--display", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        config, weather_loader, _ = prepare_sources(
            read_config(args.config), args.cache.with_suffix(".location.json"), args.zip_code
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    data, stale = weather_loader(config, args.cache)
    now = datetime.now(ZoneInfo(config["timezone"]))
    image = render(config, data, stale, now)
    image.save(args.output)
    image.resize((1000, 488), Image.Resampling.NEAREST).save(
        args.output.with_name(args.output.stem+"-large.png"))
    logging.info("%s | %s | %s | %s hourly points", config["location"], now.isoformat(),
                 "cached/unavailable" if stale else "fresh forecast", len(day_rows(data, now)))
    if args.display:
        from weather_tracker.outputs.legacy_v4 import display
        display(image, config.get("rotation", 180))
        logging.info("Live weather chart displayed; panel asleep")


if __name__ == "__main__":
    main()
