"""Bounded HTTPS JSON requests for external providers."""

import json
from urllib.request import Request, urlopen

MAX_RESPONSE_BYTES = 2 * 1024 * 1024


def fetch_json(url):
    request = Request(url, headers={"User-Agent": "eink-readout-personal-weather/3.0"})
    with urlopen(request, timeout=20) as response:
        content = response.read(MAX_RESPONSE_BYTES + 1)
    if len(content) > MAX_RESPONSE_BYTES:
        raise ValueError("Weather response exceeds the 2 MiB limit")
    return json.loads(content)
