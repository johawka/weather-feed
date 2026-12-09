# Set up the 3.6-inch dashboard

Use a Raspberry Pi running Raspberry Pi OS and the **Waveshare 3.6-inch e-Paper HAT+ (E)** with its matching 600 × 400 Spectra 6 panel. With the Pi powered off, connect the panel and HAT as shown in the manufacturer’s setup instructions. [Waveshare panel guide](https://www.waveshare.com/wiki/3.6inch_e-Paper_HAT%2B_%28E%29_Manual)

## Panel schematic

Waveshare publishes the schematic for the matching **3.6-inch e-Paper HAT+ (E) driver board**. It shows the Raspberry Pi header, display connector, and driver circuitry. [Driver-board schematic PDF](https://files.waveshare.com/wiki/3.6inch_e-Paper_HAT%2B_E/3.6inch_e-Paper_HAT%2B_Schematic.pdf)

See the [Dallas dashboard preview](../README.md) for the on-screen layout.

## Get the first frame

1. On the Pi, run `sudo raspi-config` and enable SPI under **Interface Options → SPI**. Reboot if prompted. [Raspberry Pi SPI setup](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-or-disable-spi)
2. Check that `python3 --version` reports Python 3.11 or newer. From the repo root on the Pi, install the system packages and create the Python environment. The environment uses the GPIO and SPI packages installed by Raspberry Pi OS.

   ```bash
   sudo apt update
   sudo apt install python3-venv python3-spidev python3-gpiozero python3-lgpio
   python3 -m venv --system-site-packages .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

3. Send a Dallas frame to the display.

   ```bash
   .venv/bin/python dashboard.py --config weather_config.json --display
   ```

Look for `Weather frame displayed; panel asleep` in the terminal and the Dallas dashboard on the panel. A full refresh normally flickers and takes about 15 seconds. The command also writes `weather-e6.png` so you can compare the rendered frame with the panel. For your own ZIP and chart choices, follow [Make it yours](../README.md#make-it-yours) and run `.venv/bin/python dashboard.py --display` to use the local config. [Waveshare panel guide](https://www.waveshare.com/wiki/3.6inch_e-Paper_HAT%2B_%28E%29_Manual)

Allow at least 180 seconds of uptime after reboot before a manual panel refresh. If the command reports a deferred refresh, wait the reported time and retry. PNG and JSON previews are available immediately.

If initialization fails, check that SPI is enabled and the user running the app can access `/dev/spidev0.0`. With the Pi off, check the panel model and ribbon connection. To check weather data and rendering independently, [generate a preview](../README.md#try-a-preview) on the same Pi.

## Refresh automatically

The supplied systemd user service expects the repo at `~/weather-feed`. If you need a new checkout, run `git clone https://github.com/johawka/weather-feed.git ~/weather-feed` and complete the first-frame steps there. Install the units from the repo root.

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/eink-weather-e6.service deploy/systemd/eink-weather-e6.timer ~/.config/systemd/user/
```

If you cloned elsewhere, edit `WorkingDirectory` and `ExecStart` in `~/.config/systemd/user/eink-weather-e6.service` before starting the timer. Use the same Linux account for manual and scheduled refreshes. All checkouts share the refresh lock for SPI bus 0 in `/run/lock`. When switching from an older version, stop its timer and allow 180 seconds after its last refresh before starting this version.

```bash
systemctl --user daemon-reload
systemctl --user enable --now eink-weather-e6.timer
systemctl --user list-timers eink-weather-e6.timer
```

The timer starts the first run after five minutes and then waits five minutes after each completed run. The clock on the screen shows the time of the last rendered frame. To let the user timer run without a login session, enable lingering with `sudo loginctl enable-linger "$(id -un)"`.
