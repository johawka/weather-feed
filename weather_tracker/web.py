"""Serve the Spectra 6 dashboard and its location controls as a WSGI app."""

import argparse
import base64
import json
import re
from hashlib import sha256
from http import HTTPStatus
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from wsgiref.simple_server import make_server
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from weather_tracker.conditions import load_conditions
from weather_tracker.dashboard_model import build_dashboard
from weather_tracker.data import number
from weather_tracker.outputs.spectra6 import render_dashboard
from weather_tracker.paths import ROOT
from weather_tracker.sources import prepare_sources, read_config

ASSETS = Path(__file__).with_name("web_assets")
DEFAULT_SCREEN = "spectra-6-3in6"
DEFAULT_LAYOUT = "five-chart"
DISPLAY_RENDERERS = {(DEFAULT_SCREEN, DEFAULT_LAYOUT): render_dashboard}
STATIC_ROUTES = {
    "/": (ASSETS / "index.html", "text/html; charset=utf-8"),
    "/dashboard.css": (ASSETS / "dashboard.css", "text/css; charset=utf-8"),
    "/dashboard.js": (ASSETS / "dashboard.js", "text/javascript; charset=utf-8"),
    "/dashboard-font.ttf": (
        ROOT / "assets/fonts/AtkinsonHyperlegible-Bold.ttf", "font/ttf"
    ),
}


def read_request(environ):
    """Read the selected renderer and location inputs from a bounded JSON body."""
    if environ.get("CONTENT_TYPE", "").split(";", 1)[0] != "application/json":
        raise ValueError("Send a JSON location request.")
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
        if not 0 < length <= 1024:
            raise ValueError
        payload = json.loads(environ["wsgi.input"].read(length))
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid location request.") from exc
    if not isinstance(payload, dict):
        raise ValueError("Invalid location request.")
    screen = payload.pop("screen", DEFAULT_SCREEN)
    layout = payload.pop("layout", DEFAULT_LAYOUT)
    if not isinstance(screen, str) or not isinstance(layout, str):
        raise ValueError("Invalid screen or layout.")
    renderer = DISPLAY_RENDERERS.get((screen, layout))
    if renderer is None:
        raise ValueError("That screen and layout combination is unavailable.")
    return renderer, read_location(payload)


def read_location(payload):
    """Accept Dallas, a five-digit ZIP, or approximate browser coordinates."""
    if not payload:
        return "default", None, {}
    if payload.keys() == {"zip"}:
        code = payload["zip"]
        if isinstance(code, str) and re.fullmatch(r"[0-9]{5}", code):
            return "zip", code, {}
        raise ValueError("Enter a five-digit US ZIP code.")
    if payload.keys() != {"latitude", "longitude", "timezone"}:
        raise ValueError("Invalid location request.")
    latitude, longitude, zone = (payload[k] for k in ("latitude", "longitude", "timezone"))
    if not isinstance(zone, str) or len(zone) > 80:
        raise ValueError("The device time zone is unavailable.")
    try:
        ZoneInfo(zone)
        latitude = number(latitude, -90, 90)
        longitude = number(longitude, -180, 180)
    except (ZoneInfoNotFoundError, OverflowError, ValueError) as exc:
        raise ValueError("Invalid browser location.") from exc
    if latitude is None or longitude is None:
        raise ValueError("Invalid browser location.")
    return "located", None, {
        "latitude": round(latitude, 2) + 0.0,
        "longitude": round(longitude, 2) + 0.0,
        "timezone": zone,
        "location": "Near you",
    }


def create_app(cache_dir):
    """Create a public dashboard using the shipped settings and a private cache directory."""
    config = read_config(ROOT / "weather_config.json")
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Fixed slots bound storage. Existing loaders verify identity after a collision.
    slots = [Lock() for _ in range(64)]

    def application(environ, start_response):
        def reply(status, body, content_type, headers=()):
            start_response(f"{status.value} {status.phrase}", [
                ("Content-Type", content_type),
                ("Content-Length", str(len(body))),
                ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "no-referrer"),
                ("Permissions-Policy", "geolocation=(self)"),
                ("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; "
                 "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"),
                *headers,
            ])
            return [body]

        def json_reply(status, data, headers=()):
            return reply(status, json.dumps(data, allow_nan=False).encode(), "application/json",
                         [("Cache-Control", "no-store"), *headers])

        path = environ["PATH_INFO"]
        method = environ["REQUEST_METHOD"]
        if path in STATIC_ROUTES:
            if method != "GET":
                return json_reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Use GET."}, [("Allow", "GET")])
            asset, content_type = STATIC_ROUTES[path]
            return reply(HTTPStatus.OK, asset.read_bytes(), content_type)
        if path != "/api/dashboard":
            return json_reply(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
        if method != "POST":
            return json_reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Use POST."}, [("Allow", "POST")])
        try:
            renderer, (mode, zip_code, location) = read_request(environ)
        except ValueError as exc:
            return json_reply(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

        # Keep Dallas insulated from cache churn caused by user-supplied locations.
        digest = sha256(json.dumps([zip_code, location]).encode()).digest()
        slot = 0 if mode == "default" else 1 + digest[0] % (len(slots) - 1)
        cache = cache_dir / str(slot)
        with slots[slot]:
            try:
                settings, weather, air = prepare_sources(
                    {**config, **location}, cache.with_suffix(".zip.json"), zip_code
                )
            except ValueError:
                return json_reply(HTTPStatus.UNPROCESSABLE_ENTITY, {
                    "error": "Could not look up that ZIP code. Check the ZIP or try again later."
                })
            data, stale, air_stale = load_conditions(
                settings, cache.with_suffix(".weather.json"), cache.with_suffix(".aqi.json"),
                weather_loader=weather, air_loader=air,
            )
        model = build_dashboard(settings, data, stale, air_stale=air_stale)
        frame = BytesIO()
        image = renderer(model)
        image.save(frame, format="PNG")
        return json_reply(HTTPStatus.OK, {
            "location": model["location"],
            "mode": mode,
            "as_of": model["as_of"],
            "timezone": model["timezone"],
            "sources": model["sources"],
            "readings": [{key: chart[key] for key in ("label", "current", "summary")}
                         for chart in model["charts"].values()],
            "width": image.width,
            "height": image.height,
            "image": base64.b64encode(frame.getvalue()).decode("ascii"),
        })

    return application


def main():
    parser = argparse.ArgumentParser(description="Preview the live browser dashboard locally.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="weather-feed-web-") as cache:
        with make_server("127.0.0.1", args.port, create_app(cache)) as server:
            print(f"Weather Feed is running at http://localhost:{server.server_port}", flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
