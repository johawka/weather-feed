# E-ink Weather Tracker

See how local weather changes through the day on a **Waveshare 3.6-inch Spectra 6 e-paper display**. Temperature, wind, air quality, precipitation chance, and humidity share one timeline, with sunrise and sunset marked below it.

![Dallas, TX weather dashboard with five charts and a local day-progress bar](docs/images/dallas-spectra6.png)

Rendered at the panel’s native 600 × 400 resolution using public Dallas, TX weather data.

Forecast and air-quality data are adapted into charts from Open-Meteo and the Copernicus Atmosphere Monitoring Service (CAMS). [Open-Meteo](https://open-meteo.com/) · [CAMS](https://atmosphere.copernicus.eu/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

## Run the live dashboard in a browser

Use Python 3.11 or newer. From the repo root, install the dependency and start the local server.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m weather_tracker.web
```

Open [localhost:8000](http://localhost:8000). It starts on Dallas, TX and uses the same 600 × 400 renderer as the panel. Enter a US ZIP code or share a link such as `/?zip=02108`. The page refreshes every five minutes while visible. The weather and AQI feeds use their existing caches.

**Use my location** asks the browser for permission. On success, the page shows a filled location icon and the label **Located**. If location is denied, unavailable, or times out, the page returns to live Dallas weather with the hollow **Default location** icon. A manually selected ZIP uses the hollow icon and the label **ZIP location**.

The browser rounds coordinates to two decimal places before sending them in a request body. The dashboard uses those coordinates and the device time zone, labels the forecast **Near you**, and keeps the coordinates out of share links. Open-Meteo receives the approximate coordinates to fetch weather and AQI. The browser app uses the shipped configuration and a separate, bounded cache. See the [web app guide](docs/browser-dashboard.md) for how to run it behind HTTPS and trace a request.

## Try a preview

Use Python 3.11 or newer. From the repo root, install the Python dependency and render the Dallas dashboard. The preview uses live feeds and needs no panel.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python dashboard.py --config weather_config.json --output weather-e6.png
```

Open `weather-e6.png` to see the frame. For a different US ZIP code, run `.venv/bin/python dashboard.py --zip 02108`. Keep any leading zero.

## Put it on the board

Follow the [Raspberry Pi setup](docs/hardware-setup.md) to connect the matching HAT+, enable SPI, and install the driver dependencies. Then send the first Dallas frame.

```bash
.venv/bin/python dashboard.py --config weather_config.json --display
```

See the [3.6-inch driver-board schematic](docs/hardware-setup.md#panel-schematic) and [automatic refresh setup](docs/hardware-setup.md#refresh-automatically) in the hardware guide.

## Make it yours

Copy [`weather_config.json`](weather_config.json) to `weather_config.local.json` and edit the local copy. The dashboard and its systemd service pick it up automatically. Keep the rest of the settings when adding these keys.

```json
{
  "zip_code": "02108",
  "theme": "dark",
  "charts": ["temperature", "rain", "wind"],
  "chart_colors": {
    "temperature": "red",
    "rain": "blue",
    "wind": "green"
  }
}
```

- **Location.** Set `zip_code` to a five-digit string. The lookup supplies the city, coordinates, and time zone. Set it to `null` to enter those values directly. Git ignores the local config and lookup caches.
- **Charts.** The example keeps temperature, precipitation chance, and wind for a quicker glance. The `rain` config key selects the precipitation chart, which includes rain and snow. Change the list to pick the charts and their order. The shipped config shows all five.
- **Appearance.** Pick the light or dark theme and use black, red, blue, yellow, or green for chart lines, bars, and temperature markers. A chart without a custom color uses the theme’s foreground color.

## Build on it

The e-ink renderer and the JSON export use the same chart data and calculations. Export the configured dashboard for another display or widget using `python3 dashboard.py --format json --output weather-dashboard.json`. Omit `--output` to write JSON to stdout.

The [data source guide](docs/data-sources.md) covers ZIP lookup, the weather and AQI requests, chart calculations, and how to register a different provider.

| Path | Responsibility |
| --- | --- |
| [`dashboard.py`](dashboard.py) and [`weather_tracker/app.py`](weather_tracker/app.py) | CLI, settings, and output selection |
| [`weather_tracker/providers/`](weather_tracker/providers/) and [`sources.py`](weather_tracker/sources.py) | Provider adapters and registry |
| [`conditions.py`](weather_tracker/conditions.py) | Combine independently cached weather and AQI series |
| [`dashboard_model.py`](weather_tracker/dashboard_model.py) and [`series.py`](weather_tracker/series.py) | Shared chart calculations and display data |
| [`weather_tracker/outputs/`](weather_tracker/outputs/) | Renderers and panel drivers |

Run the tests without a panel using `.venv/bin/python -m unittest discover -s tests -q`. CI runs the same tests, including a PNG and JSON smoke test with fixture data, on Python 3.11 and 3.13.

## Working with a coding agent

1. From the repo root, run `git status --short` to check for local edits and `git ls-files` to see what the project tracks.
2. Read this README for the project goal and current status. Trace `dashboard.py` into the app and use the repository layout to find its model or output. Use the [chart logic guide](docs/data-sources.md#trace-a-reading) to find the logic for the item you are changing. Check `requirements.txt` for dependencies, `deploy/systemd/` for startup behavior, and `vendor/README.md` for driver provenance.
3. If the checkout has no `AGENTS.md`, create one at the repo root. Record the entry points, the checks available in your environment, and any hardware verification still needed. Keep demo data generic with `Dallas, TX`. Git ignores the file, so a fresh checkout uses this README to bootstrap its own local guidance.

Claude Code can read `AGENTS.md` directly when no `CLAUDE.md` or `CLAUDE.local.md` takes precedence. If your setup needs a `CLAUDE.md`, put `@AGENTS.md` on its own line in that local file to load the shared guide. Git ignores both instruction files and `.claude/`.

## License and attribution

The project code is available under the [MIT License](LICENSE). Bundled [Waveshare drivers](vendor/README.md), [fonts](assets/fonts/README.md), and [Lucide icons](assets/icons/lucide/README.md) carry their upstream notices.

The default Open-Meteo hosted free API is for non-commercial use. The data license and the hosted API terms apply to the data and service. [Open-Meteo data license](https://open-meteo.com/en/licence) · [Hosted API terms](https://open-meteo.com/en/terms)
