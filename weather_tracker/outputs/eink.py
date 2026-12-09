"""Serialize physical E6 refreshes and retain their timing independently of previews."""

import fcntl
import json
import math
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from weather_tracker.paths import ROOT
from weather_tracker.storage import write_json_atomic

# The bundled Raspberry Pi driver opens SPI bus 0, chip select 0.
STATE_PATH = Path("/run/lock/weather-feed-spidev0.0.json")
MIN_REFRESH_SECONDS = 180


class RefreshTooSoon(ValueError):
    def __init__(self, remaining):
        self.remaining = remaining
        super().__init__(
            f"Wait another {math.ceil(remaining)} seconds before refreshing the E6 panel"
        )


def check_refresh_ready(state_path=None, now=None):
    state_path = STATE_PATH if state_path is None else state_path
    now = time.monotonic() if now is None else now
    try:
        fd = os.open(state_path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        # /run is cleared at boot. Linux monotonic time gives a safe lower
        # bound on the time since a refresh from the previous boot.
        if now < MIN_REFRESH_SECONDS:
            raise RefreshTooSoon(MIN_REFRESH_SECONDS - now)
        return
    with os.fdopen(fd, encoding="utf-8") as stream:
        state = json.load(stream)
    started = state.get("started_at") if isinstance(state, dict) else None
    if (
        isinstance(started, bool)
        or not isinstance(started, (int, float))
        or not math.isfinite(started)
        or started < 0
    ):
        raise ValueError(
            "Invalid E6 refresh state; verify the last physical refresh before resetting it"
        )
    age = now - started
    if age < MIN_REFRESH_SECONDS:
        raise RefreshTooSoon(MIN_REFRESH_SECONDS - age)


@contextmanager
def refresh_session(state_path=None, now=None):
    """One cross-process transaction from the refresh attempt through power-down."""
    state_path = STATE_PATH if state_path is None else state_path
    lock_fd = os.open(
        state_path.with_suffix(".lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(lock_fd, "rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another process is refreshing the E6 panel") from exc
        check_refresh_ready(state_path, now)
        write_json_atomic(
            state_path, {"started_at": time.monotonic() if now is None else now}
        )
        yield


def display(image, rotation=180):
    if image.size != (600, 400):
        raise ValueError("The 3.6-inch E6 panel requires a 600×400 landscape image")
    if rotation not in (0, 180):
        raise ValueError("Landscape E6 rotation must be 0 or 180 degrees")
    with refresh_session():
        os.environ.setdefault("GPIOZERO_PIN_FACTORY", "lgpio")
        sys.path.insert(0, str(ROOT / "vendor"))
        from waveshare_epd import epd3in6e, epdconfig

        operation_deadline = time.monotonic() + 180

        class BoundedEPD(epd3in6e.EPD):
            def ReadBusyH(self):
                deadline = min(operation_deadline, time.monotonic() + 60)
                while epdconfig.digital_read(self.busy_pin) == 0:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            "E6 BUSY deadline exceeded; check power, HAT and ribbon cable"
                        )
                    epdconfig.delay_ms(10)
                epdconfig.delay_ms(200)

        try:
            panel = BoundedEPD()
            if panel.init() != 0:
                raise RuntimeError("E6 panel initialization failed")
            panel.display(panel.getbuffer(image.rotate(rotation)))
            panel.sleep()
        finally:
            epdconfig.module_exit(cleanup=True)
