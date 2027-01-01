"""Draw the launcher banner, demo pictures and store graphics. Run from android/."""

from math import sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

RES = Path("app/src/main/res")
DEMO = Path("app/src/main/assets/demo")
STORE = Path("store")
FONT = Path("../app/fonts/Montserrat.ttf")


def gradient(size, *stops):
    w, h = size
    img = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / (h - 1) * (len(stops) - 1)
        a, b = stops[int(t)], stops[min(int(t) + 1, len(stops) - 1)]
        img.putpixel((0, y), tuple(round(p + (q - p) * (t % 1)) for p, q in zip(a, b)))
    return img.resize(size)


def ridge(d, w, h, base, height, step, phase, color):
    points = [
        (
            x,
            h
            * (
                base
                - height
                * (
                    sin(x / w * step + phase)
                    + 0.45 * sin(x / w * step * 2.7 + phase * 2)
                )
            ),
        )
        for x in range(0, w + 8, 8)
    ]
    d.polygon([(0, h), *points, (w, h)], fill=color)


def sun(img, x, y, r, color, glow):
    halo = Image.new("L", img.size)
    ImageDraw.Draw(halo).ellipse((x - 2 * r, y - 2 * r, x + 2 * r, y + 2 * r), fill=110)
    img.paste(glow, mask=halo.filter(ImageFilter.GaussianBlur(r * 0.7)))
    ImageDraw.Draw(img).ellipse((x - r, y - r, x + r, y + r), fill=color)


def scene(n, size):
    w, h = size
    if n == 0:
        img = gradient(size, (42, 133, 196), (122, 205, 214), (255, 226, 170))
        sun(img, w * 0.68, h * 0.42, h * 0.13, (255, 232, 158), (255, 244, 205))
        d = ImageDraw.Draw(img)
        ridge(d, w, h, 0.66, 0.11, 7, 0.4, (71, 143, 176))
        ridge(d, w, h, 0.78, 0.10, 6, 2.1, (24, 98, 143))
        ridge(d, w, h, 0.93, 0.07, 8, 4.0, (9, 52, 84))
    elif n == 1:
        img = gradient(size, (255, 138, 101), (255, 190, 128), (255, 226, 178))
        sun(img, w * 0.5, h * 0.56, h * 0.17, (255, 246, 214), (255, 232, 190))
        sea = gradient(
            (w, round(h * 0.42)), (226, 116, 102), (91, 62, 120), (38, 32, 78)
        )
        img.paste(sea, (0, h - sea.height))
        d = ImageDraw.Draw(img)
        for i in range(17):
            y = h * (0.6 + 0.022 * i)
            half = w * (0.15 - 0.007 * i) * (1 + 0.35 * sin(i * 2.4))
            d.rounded_rectangle(
                (w / 2 - half, y, w / 2 + half, y + h * 0.006),
                h * 0.003,
                fill=(255, 221, 176),
            )
    else:
        img = gradient(size, (13, 20, 51), (34, 50, 104), (98, 88, 150))
        d = ImageDraw.Draw(img)
        for i in range(260):
            x, y = (i * 7919) % w, (i * 104729) % round(h * 0.62)
            r = 1 + (i % 7 == 0) + (i % 31 == 0)
            d.ellipse((x - r, y - r, x + r, y + r), fill=(214, 224, 255))
        sun(img, w * 0.24, h * 0.27, h * 0.075, (244, 243, 232), (150, 160, 205))
        d = ImageDraw.Draw(img)
        ridge(d, w, h, 0.74, 0.09, 5, 1.2, (40, 42, 92))
        ridge(d, w, h, 0.88, 0.07, 7, 3.3, (18, 22, 56))
    return img


def banner():
    k = 4
    img = gradient((320 * k, 180 * k), (7, 62, 102), (4, 32, 58))
    w, h, x, y = 92 * k, 58 * k, 26 * k, 61 * k
    mask = Image.new("L", (w, h))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), 9 * k, fill=255)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        (x - 4 * k, y - 4 * k, x + w + 4 * k, y + h + 4 * k), 12 * k, fill="white"
    )
    img.paste(scene(0, (w, h)), (x, y), mask)
    font = ImageFont.truetype(FONT, 32 * k)
    font.set_variation_by_axes([700])
    d.text((136 * k, 90 * k), "HassCast", "white", font, anchor="lm")
    return img.resize((320, 180), Image.Resampling.LANCZOS)


def icon():
    """The same drawing as drawable/mark.xml, cropped like a launcher icon."""
    size, k = 512, 512 / 72 * 4
    img = Image.new("RGB", (size * 4, size * 4), (11, 94, 150))
    d = ImageDraw.Draw(img)

    def at(*points):
        return [((x - 18) * k, (y - 18) * k) for x, y in points]

    d.rounded_rectangle(
        at((26, 35), (82, 73))[0] + at((26, 35), (82, 73))[1], 7 * k, "white"
    )
    d.rounded_rectangle(
        at((30, 39), (78, 69))[0] + at((30, 39), (78, 69))[1], 3 * k, (11, 94, 150)
    )
    d.ellipse(
        at((59, 44.5), (69, 54.5))[0] + at((59, 44.5), (69, 54.5))[1], (255, 232, 158)
    )
    d.polygon(at((33, 66), (45.2, 49), (53, 60), (58.2, 54.5), (70, 66)), "white")
    return img.resize((size, size), Image.Resampling.LANCZOS)


def poster(size, title, body):
    w, h = size
    img = scene(0, size)
    shade = Image.linear_gradient("L").rotate(-90).resize(size)
    img.paste(Image.new("RGB", size, (4, 32, 58)), mask=shade)
    d = ImageDraw.Draw(img)
    x = w * 0.07
    for text, y, height, weight in ((title, 0.42, 0.17, 700), (body, 0.61, 0.065, 500)):
        font = ImageFont.truetype(FONT, round(h * height))
        font.set_variation_by_axes([weight])
        d.text((x, h * y), text, "white", font, anchor="lm")
    return img


if __name__ == "__main__":
    for n in range(3):
        scene(n, (3840, 2160)).resize((1920, 1080), Image.Resampling.LANCZOS).save(
            DEMO / f"{n}.jpg", quality=88, optimize=True
        )
    banner().save(RES / "drawable-xhdpi/banner.png", optimize=True)
    icon().save(STORE / "icon.png", optimize=True)
    for lang, body in (
        ("es", "Tus imágenes, en tus televisores"),
        ("en", "Your pictures, on your TVs"),
    ):
        poster((1024, 500), "HassCast", body).save(
            STORE / f"feature-{lang}.png", optimize=True
        )
        poster((1280, 720), "HassCast", body).save(
            STORE / f"banner-{lang}.png", optimize=True
        )
