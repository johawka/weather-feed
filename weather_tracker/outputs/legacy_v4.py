"""Send a rendered monochrome frame to the Waveshare 2.13-inch V4 panel."""

import os
import sys
import time
from weather_tracker.paths import ROOT


def display(image, rotation):
    os.environ["GPIOZERO_PIN_FACTORY"] = "lgpio"
    vendor = str(ROOT / "vendor")
    if vendor not in sys.path:
        sys.path.insert(0, vendor)
    from waveshare_epd import epd2in13_V4

    class Display(epd2in13_V4.EPD):
        def ReadBusy(self):
            start = time.monotonic()
            while epd2in13_V4.epdconfig.digital_read(self.busy_pin) == 1:
                if time.monotonic() - start > 20:
                    raise TimeoutError("Display BUSY timed out")
                time.sleep(0.01)

    panel = Display()
    try:
        if panel.init() == -1:
            raise RuntimeError("V4 panel initialization failed")
        panel.display(panel.getbuffer(image.rotate(rotation)))
        panel.sleep()
    finally:
        epd2in13_V4.epdconfig.module_exit(cleanup=True)
