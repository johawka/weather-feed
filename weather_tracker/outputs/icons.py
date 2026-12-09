"""Draw a weather icon from a normalized condition."""

import math


def draw_icon(draw, kind, is_day=True):
    def sun(cx, cy, radius=10):
        draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), outline=0, width=2)
        for i in range(8):
            angle = i*math.pi/4
            draw.line((round(cx+math.cos(angle)*(radius+4)), round(cy+math.sin(angle)*(radius+4)),
                       round(cx+math.cos(angle)*(radius+9)), round(cy+math.sin(angle)*(radius+9))),
                      fill=0, width=2)

    def cloud():
        draw.ellipse((10, 57, 31, 78), fill=0)
        draw.ellipse((22, 46, 47, 74), fill=0)
        draw.ellipse((36, 57, 58, 78), fill=0)
        draw.rectangle((20, 66, 48, 78), fill=0)

    if kind == "sun":
        if is_day:
            sun(34, 62, 12)
        else:
            draw.ellipse((16, 43, 52, 79), fill=0)
            draw.ellipse((27, 38, 58, 69), fill=255)
    elif kind == "unknown":
        draw.ellipse((16, 44, 52, 80), outline=0, width=2)
        draw.line((22, 50, 46, 74), fill=0, width=2)
    else:
        if kind == "partly":
            sun(24, 47, 8)
        cloud()
        if kind in ("rain", "snow"):
            for x in (21, 34, 47):
                if kind == "rain":
                    draw.line((x, 82, x-3, 87), fill=0, width=2)
                else:
                    draw.line((x-2, 84, x+2, 84), fill=0)
                    draw.line((x, 82, x, 86), fill=0)
        elif kind == "storm":
            draw.polygon([(34, 75), (27, 84), (33, 84), (29, 91), (43, 80), (36, 80)], fill=0)
        elif kind == "fog":
            draw.line((12, 82, 56, 82), fill=0, width=2)
            draw.line((17, 87, 51, 87), fill=0, width=2)
