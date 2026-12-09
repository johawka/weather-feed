"""Five native 600×400 weather charts for the Waveshare Spectra 6 HAT+."""

from datetime import datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from PIL import Image, ImageChops, ImageDraw, ImageFont

from weather_tracker.dashboard_model import build_dashboard
from weather_tracker.outputs.colors import dark_frame, quantize_frame
from weather_tracker.outputs.icons import draw_icon

from weather_tracker.paths import ROOT
BLACK, WHITE = ((0, 0, 0), (255, 255, 255))
RED, BLUE, YELLOW = ((255, 0, 0), (0, 0, 255), (255, 255, 0))


def render(config, data, stale=False, now=None, air_stale=False):
    return render_dashboard(build_dashboard(config, data, stale, now, air_stale))


def render_dashboard(model):
    now = datetime.fromisoformat(model["as_of"]).astimezone(ZoneInfo(model["timezone"]))
    day = model["day"]
    begin, finish = day["start"], day["end"] - 60
    image = Image.new("RGB", (600, 400), WHITE)
    icon_paths = ROOT / "assets/icons/lucide"
    kind = model["condition"]["kind"]
    is_day = model["condition"]["is_day"]
    weather_icon = {
        "sun": "sun" if is_day else "moon",
        "partly": "cloud-sun" if is_day else "cloud-moon",
        "cloud": "cloud",
        "fog": "cloud-fog",
        "rain": "cloud-rain",
        "snow": "cloud-snow",
        "storm": "cloud-lightning",
    }.get(kind)
    if weather_icon:
        with Image.open(icon_paths / f"{weather_icon}.png") as icon:
            image.paste(icon.resize((32, 32), Image.Resampling.LANCZOS), (14, 11))
    else:
        icon = Image.new("L", (70, 100), 255)
        draw_icon(ImageDraw.Draw(icon), "unknown", True)
        bounds = ImageChops.invert(icon).getbbox()
        if bounds:
            icon = icon.crop(bounds)
            icon.thumbnail((32, 32))
            image.paste(icon.convert("RGB"), (14, 11))
    draw = ImageDraw.Draw(image)
    occupied = []

    @lru_cache(maxsize=24)
    def font(size):
        return ImageFont.truetype(
            str(ROOT / "assets/fonts/AtkinsonHyperlegible-Bold.ttf"), size
        )

    def text(x, y, label, size=18):
        face = font(size)
        box = draw.textbbox((0, 0), label, font=face)
        draw.text((round(x), round(y) - box[1]), label, font=face, fill=BLACK)
        rect = (x, y, x + face.getlength(label), y + box[3] - box[1])
        occupied.append(rect)

    def tx(stamp):
        return round(20 + 560 * max(0, min(1, (stamp - begin) / (finish - begin))))

    date = now.strftime("%A %b ") + str(now.day)
    date_x = 576 - font(24).getlength(date)
    city = str(model["location"])
    city_size = 28
    while city_size > 16 and font(city_size).getlength(city) > date_x - 71:
        city_size -= 1
    while city and font(city_size).getlength(city) > date_x - 71:
        city = city[:-2].rstrip() + "…" if len(city) > 2 else ""
    text(55, 15, city, city_size)
    text(date_x, 16, date, 24)
    statuses = [
        f"{label} {model['sources'][key]['status']}"
        for key, label in (("weather", "Weather"), ("air_quality", "AQI"))
        if model["sources"][key]["status"] != "fresh"
    ]
    if statuses:
        text(16, 45, " · ".join(statuses), 12)
    credits = dict.fromkeys(
        credit["name"] for source in model["sources"].values()
        if source["status"] != "offline"
        for credit in source.get("attribution", [])
    )
    if credits:
        caption = " · ".join(credits)
        available = 560 - font(12).getlength(" · ".join(statuses))
        if font(12).getlength(caption) <= available:
            text(580 - font(12).getlength(caption), 45, caption, 12)
    marker = tx(now.timestamp())
    markers = []
    extrema = []
    lanes = ((77, 121, 132), (151, 175, 185), (205, 229, 239),
             (258, 280, 289), (304, 326, 332))
    chart_count = len(model["charts"])
    for index, (key, track) in enumerate(model["charts"].items()):
        lane = round(index * (len(lanes) - 1) / (chart_count - 1)) if chart_count > 1 else 2
        top, bottom, summary_y = lanes[lane]
        chart_color = track["color"]
        if model["theme"] == "dark" and chart_color == "#ffffff":
            chart_color = BLACK
        summary = track["summary"]
        if summary is None:
            text(290, top + 4, "Unavailable", 18)
            continue
        low, high = track["range"]
        summary_label = f"{track['label']}  ·  {summary['label']}"
        text(580 - font(16).getlength(summary_label), summary_y, summary_label, 16)

        def ty(v, low=low, high=high, top=top, bottom=bottom):
            return round(
                bottom - max(0, min(1, (v - low) / (high - low))) * (bottom - top)
            )

        previous = None
        if key == "rain":
            for row in track["points"]:
                if row["value"] is None or not begin < row["time"] <= day["end"]:
                    continue
                a, b = (tx(max(begin, row["time"] - 3600)), tx(row["time"]))
                y = ty(row["value"])
                if row["value"] > 0:
                    draw.rectangle((a + 2, y, max(a + 2, b - 3), bottom), fill=chart_color)
            if summary["dry_day"]:
                message = "Dry all day"
                message_width = font(18).getlength(message)
                reading = track["current"]["label"] if track["current"] else ""
                reading_width = font(24).getlength(reading)
                reading_x = (
                    marker + 24
                    if marker + 24 + reading_width <= 580
                    else marker - 24 - reading_width
                )
                blocked = (
                    min(marker - 16, reading_x - 2),
                    max(marker + 16, reading_x + reading_width + 2),
                )
                for message_x in (
                    (20 + 580 - message_width) / 2,
                    20,
                    580 - message_width,
                ):
                    if (
                        message_x + message_width + 8 <= blocked[0]
                        or message_x - 8 >= blocked[1]
                    ):
                        text(message_x, top + 4, message, 18)
                        break
        else:
            for row in track["points"]:
                if row["value"] is None:
                    previous = None
                    continue
                x, y = (tx(row["time"]), ty(row["value"]))
                if key == "wind":
                    if row["value"] > 0:
                        draw.rectangle((x - 3, y, x + 3, bottom), fill=chart_color)
                elif previous and row["time"] - previous[0] <= 3600:
                    if key == "aqi":
                        draw.line(
                            (previous[1], (x, previous[1][1]), (x, y)),
                            fill=chart_color,
                            width=2,
                        )
                    else:
                        draw.line((previous[1], (x, y)), fill=chart_color, width=2)
                previous = (row["time"], (x, y))
            if key == "temperature" and summary.get("coverage", "full-day") == "full-day":
                for letter, row in (("H", summary["high"]), ("L", summary["low"])):
                    x, y = (tx(row["time"]), ty(row["value"]))
                    draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=chart_color)
                    extrema.append((x - 4, y + 5 if letter == "H" else y - 15, letter))
        if key == "aqi":
            text(20, summary_y, "0–500", 12)
        if track["current"] is not None:
            reading = track["current"]
            value = reading["value"]
            icon_x = marker
            half = min(14, (bottom - top) / 2)
            icon_y = round(max(top + half, min(ty(value), bottom - half)))
            ly = icon_y - 9
            if key == "aqi" and "category" in reading:
                number = str(round(value))
                category_x = font(22).getlength(number) + 6
                category = reading["category"]
                width = category_x + font(14).getlength(category)
                icon_x = min(marker, int(580 - 20 - width))
                lx = icon_x + 20
                labels = ((0, 0, number, 22), (category_x, 5, category, 14))
            else:
                label = reading["label"]
                reading_size = 24
                available = max(580 - marker - 24, marker - 24 - 20)
                while reading_size > 16 and font(reading_size).getlength(label) > available:
                    reading_size -= 1
                width = font(reading_size).getlength(label)
                lx = marker + 24 if marker + 24 + width <= 580 else marker - 24 - width
                labels = ((0, 0, label, reading_size),)
            draw.rectangle(
                (round(lx) - 2, ly - 2, round(lx + width) + 2, ly + 21), fill=WHITE
            )
            for dx, dy, label, size in labels:
                text(lx + dx, ly + dy, label, size)
            markers.append(
                (
                    icon_x,
                    icon_y,
                    {
                        "temperature": "thermometer",
                        "wind": "wind",
                        "aqi": "cloud",
                        "rain": "cloud-rain",
                        "humidity": "droplet",
                    }[key],
                )
            )
            occupied.append((icon_x - 16, icon_y - 16, icon_x + 16, icon_y + 16))
    for x, y, letter in extrema:
        width = font(14).getlength(letter)
        if not any(
            x < r[2] + 3 and x + width > r[0] - 3 and y < r[3] + 3 and y + 12 > r[1] - 3
            for r in occupied
        ):
            text(x, y, letter, 14)
    for y in range(70, 360, 7):
        if not any(
            (
                r[0] - 3 <= marker <= r[2] + 3 and r[1] - 3 <= y <= r[3] + 3
                for r in occupied
            )
        ):
            draw.line((marker, y, marker, y + 2), fill=BLACK)
    for key in ("sunrise", "sunset"):
        stamp = day[key]
        if stamp is None or not begin <= stamp <= finish:
            continue
        x = tx(stamp)
        label = (
            datetime.fromtimestamp(stamp, now.tzinfo).strftime("%I:%M%p").lstrip("0")
        )
        draw.line((x, 381, x, 386), fill=BLACK)
        draw.pieslice((x - 6, 387, x + 6, 399), 180, 360, fill=YELLOW, outline=BLACK)
        draw.line((x - 8, 393, x + 8, 393), fill=BLACK)
        draw.line((x, 382, x, 387), fill=BLACK)
        draw.line(
            (
                x - 2,
                384 if key == "sunrise" else 385,
                x,
                382 if key == "sunrise" else 387,
                x + 2,
                384 if key == "sunrise" else 385,
            ),
            fill=BLACK,
        )
        label_width = font(14).getlength(label)
        label_x = x + 13 if x + 13 + label_width <= 580 else x - 13 - label_width
        text(label_x, 385, label, 14)
    bar_top, bar_bottom = (360, 381)
    draw.rounded_rectangle(
        (20, bar_top, 580, bar_bottom), radius=4, fill=WHITE, outline=BLACK, width=2
    )
    if marker > 22:
        draw.rectangle((22, bar_top + 2, min(marker, 578), bar_bottom - 2), fill=BLACK)
    clock = now.strftime("%I:%M %p").lstrip("0")
    face = font(20)
    box = draw.textbbox((0, 0), clock, font=face)
    clock_x = round((20 + 580 - face.getlength(clock)) / 2)
    clock_y = round((bar_top + bar_bottom - (box[3] - box[1])) / 2)
    mask = Image.new("L", (600, 400), 0)
    ImageDraw.Draw(mask).text((clock_x, clock_y - box[1]), clock, font=face, fill=255)
    for py in range(clock_y, clock_y + box[3] - box[1]):
        for px in range(clock_x, round(clock_x + face.getlength(clock)) + 1):
            if mask.getpixel((px, py)) >= 128:
                image.putpixel((px, py), WHITE if px <= marker else BLACK)
    percent = day["progress_percent"]
    label = f"{percent:.0f}%"
    width = font(16).getlength(label)
    percent_x = marker - 10 - width if marker - 10 - width >= 20 else marker + 10
    draw.rectangle(
        (round(percent_x) - 2, 346, round(percent_x + width) + 2, 359), fill=WHITE
    )
    text(percent_x, 347, label, 16)
    edge = round(percent_x + width + 3) if percent_x < marker else round(percent_x - 3)
    draw.line((edge, 354, marker, 354), fill=BLACK)
    draw.line((marker, 351, marker, 360), fill=BLACK)
    text(20, 384, "12AM", 12)
    label = "11:59PM"
    text(580 - font(12).getlength(label), 384, label, 12)
    for px, py, name in markers:
        with Image.open(icon_paths / f"{name}.png") as icon:
            image.paste(WHITE, (px - 15, py - 15, px + 16, py + 16))
            image.paste(
                icon.resize((28, 28), Image.Resampling.LANCZOS), (px - 14, py - 14)
            )
    if model["theme"] == "dark":
        return dark_frame(image)
    return quantize_frame(image).convert("RGB")
