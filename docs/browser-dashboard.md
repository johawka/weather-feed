# Browser dashboard

The web app runs on standard Python and Pillow, with no Raspberry Pi or SPI dependency. Run `python -m weather_tracker.web` from the repo root for a loopback-only preview. A hosted instance needs a production WSGI server and an HTTPS endpoint for browser location permission.

## Follow a request

1. [Browser controls](../weather_tracker/web_assets/dashboard.js) send a JSON POST to `/api/dashboard`. An empty object selects Dallas. A ZIP string goes through the existing [ZIP resolver](../weather_tracker/location.py). Browser coordinates bypass ZIP geocoding and use the device's configured time zone.
2. The [WSGI app](../weather_tracker/web.py) validates the input and calls the same [provider selection](../weather_tracker/sources.py) and [conditions loader](../weather_tracker/conditions.py) used by the command-line dashboard.
3. The [dashboard model](../weather_tracker/dashboard_model.py) computes chart values and feed status. The [Spectra 6 renderer](../weather_tracker/outputs/spectra6.py) renders the 600 × 400 PNG. The response contains that PNG and a text summary drawn from the same model.

The response is marked `Cache-Control: no-store`. The server reuses its weather and AQI file caches across requests, using a fixed number of slots and reserving one slot for Dallas. The preview cache is removed on exit. The browser keeps its location selection in page memory. Only a manually selected ZIP appears in a share link.

## Add a screen or layout

The browser sends the Screen and Layout values with the selected location. The first pair is the 3.6-inch Spectra 6 screen and the five-chart dashboard. To add a preview, register the supported screen and layout pair in `DISPLAY_RENDERERS` and add the matching options to [the browser controls](../weather_tracker/web_assets/index.html). A renderer takes the shared dashboard model and returns a Pillow image. The server rejects unsupported pairs before contacting the weather feeds.

## Host it

Instantiate `weather_tracker.web.create_app(cache_directory)` once per worker and pass the returned WSGI application to your server. Give each worker a private writable cache directory. Terminate TLS at your host or reverse proxy and apply request rate limits there before making the demo public. Keep request-body logging disabled, since location requests include approximate coordinates. Consult the [Open-Meteo API terms](https://open-meteo.com/en/terms) for attribution and usage limits.
