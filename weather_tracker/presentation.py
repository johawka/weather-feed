"""Weather chart and display customization settings."""

PIGMENTS = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "yellow": (255, 255, 0),
    "red": (255, 0, 0),
    "blue": (0, 0, 255),
    "green": (0, 255, 0),
}
CHART_COLORS = {name: rgb for name, rgb in PIGMENTS.items() if name != "white"}
CHARTS = ("temperature", "wind", "aqi", "rain", "humidity")
THEMES = ("light", "dark")


def selected_charts(config):
    charts = config.get("charts", list(CHARTS))
    if not isinstance(charts, list) or not charts:
        raise ValueError("charts must be a non-empty list")
    if any(key not in CHARTS for key in charts):
        raise ValueError(f"charts must use names from: {', '.join(CHARTS)}")
    if len(set(charts)) != len(charts):
        raise ValueError("charts must not contain duplicates")
    return charts


def chart_colors(config):
    theme = config.get("theme", "light")
    if theme not in THEMES:
        raise ValueError("theme must be light or dark")
    overrides = config.get("chart_colors", {})
    if not isinstance(overrides, dict):
        raise ValueError("chart_colors must be a JSON object")
    colors = dict.fromkeys(CHARTS, PIGMENTS["black"])
    for chart, name in overrides.items():
        if chart not in colors:
            raise ValueError(f"Unknown chart color key: {chart}")
        if not isinstance(name, str) or name not in CHART_COLORS:
            raise ValueError(f"Color for {chart} must be one of {', '.join(CHART_COLORS)}")
        colors[chart] = CHART_COLORS[name]
    return colors
