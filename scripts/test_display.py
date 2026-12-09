#!/usr/bin/env python3
import os
import sys
import time
import logging
from pathlib import Path
os.environ["GPIOZERO_PIN_FACTORY"] = "lgpio"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor"))
from PIL import Image, ImageDraw, ImageFont
from waveshare_epd import epd2in13_V4
logging.basicConfig(level=logging.INFO, format="%(message)s")
class Display(epd2in13_V4.EPD):
    def ReadBusy(self):
        start = time.monotonic()
        was_busy = False
        while epd2in13_V4.epdconfig.digital_read(self.busy_pin) == 1:
            was_busy = True
            if time.monotonic() - start > 20:
                raise TimeoutError("Display BUSY did not release within 20 seconds")
            time.sleep(0.01)
        logging.info("BUSY released after %.2fs (observed busy: %s)", time.monotonic()-start, was_busy)
epd = Display()
try:
    logging.info("Initializing 2.13-inch V4")
    epd.init()
    image = Image.new("1", (epd.height, epd.width), 255)
    draw = ImageDraw.Draw(image)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    def font(size):
        return ImageFont.truetype(font_path, size) if Path(font_path).exists() else ImageFont.load_default(size=size)
    draw.rectangle((0, 0, 249, 121), outline=0, width=2)
    draw.text((12, 10), "E-paper demo", font=font(25), fill=0)
    draw.text((12, 47), "Pi 5 + Waveshare V4", font=font(17), fill=0)
    draw.text((12, 76), "Dallas, TX", font=font(17), fill=0)
    draw.text((12, 101), "E-ink display test", font=font(12), fill=0)
    image.save(ROOT / "test_display.png")
    logging.info("Sending test image")
    image = image.rotate(180)
    epd.display(epd.getbuffer(image))
    logging.info("Refresh complete; putting panel to sleep")
    epd.sleep()
    logging.info("SUCCESS: test image sent, panel asleep")
finally:
    epd2in13_V4.epdconfig.module_exit(cleanup=True)
