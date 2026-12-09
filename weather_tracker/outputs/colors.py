"""Native Spectra 6 themes and named chart colors."""

from PIL import Image, ImageChops, ImageFilter

from weather_tracker.presentation import PIGMENTS


def quantize_frame(image):
    palette = Image.new("P", (1, 1))
    palette.putpalette([
        component for rgb in PIGMENTS.values() for component in rgb
    ] + [0, 0, 0] * 250)
    return image.quantize(palette=palette, dither=Image.Dither.NONE)


def dark_frame(image):
    """Reverse black and white while keeping the color pigments visible."""
    frame = quantize_frame(image)
    colors = frame.getpalette()
    colors[:6] = [255, 255, 255, 0, 0, 0]
    frame.putpalette(colors)
    color_mask = frame.point(
        [255 if i in (2, 3, 4, 5) else 0 for i in range(256)], mode="L"
    )
    black_background = frame.point([255 if i == 1 else 0 for i in range(256)], mode="L")
    halo = ImageChops.multiply(
        ImageChops.subtract(color_mask.filter(ImageFilter.MaxFilter(3)), color_mask),
        black_background,
    )
    frame = frame.convert("RGB")
    frame.paste(PIGMENTS["white"], (0, 0), halo)
    return frame
