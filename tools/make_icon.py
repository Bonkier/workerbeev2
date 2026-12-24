# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws app_icon.ico: the bee of the window's own pixel art, at every size
Windows asks for.

    python tools/make_icon.py

The small sizes are the 16 and 24 pixel sprites of gui_v2/web/src/sprites.py.
From 32 pixels on the same bee is drawn on a grid of its own, so a bigger icon
gets more detail instead of bigger squares."""

import os
import struct
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "gui_v2", "web", "src"))
import sprites  # noqa: E402

COLORS = {name: tuple(int(value[i:i + 2], 16) for i in (4, 2, 0)) + (255,)
          for name, value in dict(
              line="54340b", leg="6e4511", eye="161412", white="ffffff",
              yellow="ffd23f", light="ffe37e", amber="eda71c", dark="c97f0c",
              stripe="5e3b0e", stripe_light="7c5216", stripe_dark="42280a",
              wing="fff6d8", wing_dark="e6dab2", vein="cfc096").items()}
SAMPLES = 8                                    # points looked at along a pixel


def _ellipse(x, y, cx, cy, rx, ry, power=2.0, turn=0):
    a = np.deg2rad(turn)
    u = (x - cx) * np.cos(a) + (y - cy) * np.sin(a)
    v = (y - cy) * np.cos(a) - (x - cx) * np.sin(a)
    return np.abs(u / rx) ** power + np.abs(v / ry) ** power <= 1


def bee(n: int) -> np.ndarray:
    """The bee on n x n pixels, in the proportions of the 24 pixel sprite."""
    y, x = (np.mgrid[:n * SAMPLES, :n * SAMPLES] + 0.5) / (n * SAMPLES) * 24
    y = y - 0.4
    big = n > 40
    outline = max(1, round(n / 32))
    image = np.zeros((n, n, 4), np.uint8)

    def pixels(shape, share=0.5):
        return cv2.resize(shape.astype(np.float32), (n, n),
                          interpolation=cv2.INTER_AREA) >= share

    def smooth(mask):
        """A round edge without single pixels standing out of it."""
        k = max(3, n // 8 | 1)
        mask = np.pad(mask, k).astype(np.uint8)
        for size in ((k, 1), (1, k)):
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones(size, np.uint8))
        return mask[k:-k, k:-k] > 0

    def grown(mask):
        shape = cv2.MORPH_ELLIPSE if outline > 1 else cv2.MORPH_CROSS
        size = 2 * outline + 1
        return cv2.dilate(mask.astype(np.uint8), cv2.getStructuringElement(shape, (size, size))) > 0

    def fill(mask, color):
        image[mask] = COLORS[color]

    legs = np.zeros(x.shape, bool)
    for cx in (6.4, 10.4, 15.0):
        legs |= (np.abs(x - cx) < 0.55) & (y > 18.2) & (y < 21.3)
        legs |= (x > cx - 1.5) & (x < cx + 0.55) & (np.abs(y - 20.95) < 0.42)
    feelers = np.zeros(x.shape, bool)
    for foot, tip in ((18.0, 19.4), (20.1, 21.9)):
        way = np.clip((8.9 - y) / 4.2, 0, 1) ** 1.6
        feelers |= (np.abs(x - (foot + (tip - foot) * way)) < 0.45) & (y > 4.6) & (y < 9.4)
        feelers |= _ellipse(x, y, tip + 0.35, 4.4, 0.8, 0.8)
    fill(pixels(legs, 0.45), "leg")
    fill(pixels(feelers, 0.45), "leg")

    back = smooth(pixels(_ellipse(x, y, 7.1, 5.3, 3.3, 4.5, turn=-26)))
    front = smooth(pixels(_ellipse(x, y, 12.4, 5.2, 3.5, 4.6, turn=26)))
    fill(grown(back) | grown(front), "line")
    fill(back, "wing_dark")
    fill(back & pixels(y < 4.6 + 0.12 * x), "wing")
    fill(grown(front) & back, "vein")
    fill(front, "wing")
    fill(front & pixels(x + 0.55 * y > 17.0), "wing_dark")
    if n >= 40:
        if n >= 60:
            way = 11.6 + 2.0 * np.clip((8.8 - y) / 6.2, 0, 1)
            fill(front & pixels((np.abs(x - way) < 0.2) & (y > 2.6) & (y < 8.8)), "vein")
        fill(back & pixels(_ellipse(x, y, 6.3, 3.4, 0.9, 1.5, turn=-26)), "white")
        fill(front & pixels(_ellipse(x, y, 11.6, 3.3, 0.75, 1.4, turn=20)), "white")

    body = smooth(pixels(_ellipse(x, y, 11.9, 13.9, 10.95, 5.3, 2.9)
                         | _ellipse(x, y, 16.9, 13.7, 5.95, 5.3, 2.35)))
    fill(grown(body), "line")
    fill(body, "yellow")
    arch = (x - 12) ** 2
    fill(body & pixels(y < 10.7 + 0.02 * arch), "light")
    fill(body & pixels(y > 16.4 - 0.012 * arch), "amber")
    fill(body & pixels(y > 17.9 - 0.012 * arch), "dark")
    bend = 0.0495 * (y - 13.9) ** 2
    for left, right in ((5.0, 7.7), (10.6, 13.4)):
        stripe = body & pixels((x > left - bend) & (x < right - bend))
        fill(stripe, "stripe")
        fill(stripe & pixels(y < 10.9), "stripe_light")
        fill(stripe & pixels(y > 17.0), "stripe_dark")
    fill(body & pixels((x > 15.2) & (x < 18.4) & (y > 9.95) & (y < 10.55)), "white")

    left, top, width, height = (round(v * n / 24) for v in (
        (17.5, 11.75, 2.3, 3.8) if big else (17.9, 11.95, 1.9, 3.4)))
    eye = np.zeros((n, n), bool)
    eye[top:top + height, left:left + width] = True
    if width > 3:
        for row in (top, top + height - 1):
            eye[row, [left, left + width - 1]] = False
    fill(eye, "eye")
    inset, glint = int(width > 3), max(1, width // 2 - (n > 32))
    right = left + width - inset
    image[top + inset:top + inset + glint, right - glint:right] = COLORS["white"]
    return image


def _framed(sprite: str, n: int) -> np.ndarray:
    art = sprites.arr(sprite)
    drawn = art[:, :, 3] > 0
    art = art[drawn.any(axis=1)][:, drawn.any(axis=0)]
    h, w = art.shape[:2]
    image = np.zeros((n, n, 4), np.uint8)
    image[(n - h + 1) // 2:][:h, (n - w) // 2:][:, :w] = art
    return image


def _centred(image: np.ndarray) -> np.ndarray:
    rows = np.flatnonzero((image[:, :, 3] > 0).any(axis=1))
    return np.roll(image, (len(image) - 1 - rows[-1] - rows[0]) // 2, axis=0)


def images() -> dict:
    def times(image, k):
        return image.repeat(k, 0).repeat(k, 1)
    made = {16: _framed(sprites.BEE16, 16), 20: _framed(sprites.BEE16, 20),
            24: _framed(sprites.BEE24, 24)}
    made.update({n: bee(n) for n in (32, 40, 48, 64)})
    made.update({96: times(made[48], 2), 128: times(made[64], 2), 256: times(made[64], 4)})
    return {n: _centred(image) for n, image in made.items()}


def _entry(image: np.ndarray) -> bytes:
    """One picture of the file: PNG at 256 pixels, a plain bitmap below."""
    n = len(image)
    if n == 256:
        return cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tobytes()
    upside_down = image[::-1]
    clear = np.packbits(upside_down[:, :, 3] == 0, axis=1)
    clear = np.pad(clear, ((0, 0), (0, -clear.shape[1] % 4)))
    head = struct.pack("<3I2H6I", 40, n, 2 * n, 1, 32, 0,
                       upside_down.nbytes + clear.nbytes, 0, 0, 0, 0)
    return head + upside_down.tobytes() + clear.tobytes()


def main() -> None:
    entries = [(n, _entry(image)) for n, image in images().items()]
    table, data = struct.pack("<3H", 0, 1, len(entries)), b""
    start = len(table) + 16 * len(entries)
    for n, blob in entries:
        table += struct.pack("<4B2H2I", n % 256, n % 256, 0, 0, 1, 32, len(blob), start + len(data))
        data += blob
    path = os.path.join(ROOT, "app_icon.ico")
    with open(path, "wb") as f:
        f.write(table + data)
    print("%s: %d sizes, %d KB" % (path, len(entries), len(table + data) // 1024))


if __name__ == "__main__":
    main()
