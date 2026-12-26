# SPDX-License-Identifier: GPL-3.0-or-later
"""The way to the mode, from any tab of the main menu to the lobby, and what
the lobby shows of the pass and the week."""

import cv2
import numpy as np

from ..detection import match_under
from ..utils.paths import PTH, REG
from ..vision.finder import UNDER_TEXT
from .assets import picture
from .digits import glyphs, match, read
from .vision import LEAST, PLACES, bright, ncc, score

DRIVE, TILE = picture("word_drive.png", 0), picture("word_schemacraft.png", 0)
DARK = picture("word_drive_dark.png", 0)
# The word on the Drive button in both looks of the game: the rows it is searched
# in, and how far above it the middle of the button lies.
WORDS = ((DRIVE, 955, 1015, 0), (DARK, 1010, 1055, 55))
ICON = cv2.imread(PTH["Drive"], 0)
LIT = ICON > .8 * ICON.max()
BAR = (1352, 1568)                       # the pass bar, from empty to full
NEED, WEEK = 100, 1000                   # EXP of one pass level and of one week


def yellow(img):
    """The captions of the tiles, without the pictures behind them."""
    c = img.astype(np.int16)
    return np.clip(np.minimum(c[:, :, 2], c[:, :, 1]) - c[:, :, 0], 0, 255).astype(np.uint8)


def drive(img):
    """The middle of the Drive button and how much of its contrast is left, (None, 0) without one."""
    for word, top, bottom, up in WORDS:
        g = cv2.cvtColor(img[top:bottom, 1425:1520], cv2.COLOR_BGR2GRAY)
        h, w = word.shape
        v, (x, y) = ncc(g, word)
        if v >= .85:
            return (1425 + x + w // 2, top + y + h // 2 - up), g[y:y + h, x:x + w].std() / word.std()
    x, y, w, h = REG["Drive"]                # a long "Activate Windows" hides the word
    g = cv2.cvtColor(img[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
    hit = match_under(g, ICON, UNDER_TEXT["Drive"])
    if hit is None:
        return None, 0
    cut = g[hit.y:hit.y + hit.h, hit.x:hit.x + hit.w]
    return (x + hit.x + hit.w // 2, y + hit.y + hit.h // 2), np.median(cut[LIT]) / np.median(ICON[LIT])


def covered(img):
    """A window lies over the menu or over the mode's lobby, which show through it dimmed."""
    if 0 < drive(img)[1] < .5:
        return True
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return score(g, "lobby") >= PLACES["marks"]["lobby"][4] and bright(g, "lobby") <= LEAST["lobby"]


def screen(img):
    """("drive", middle of the Schemacraft tile) on the Drive screen, ("menu", middle of
    the Drive button) on the other tabs, (None, None) elsewhere. Under a window that
    dims the menu nothing counts."""
    button, light = drive(img)
    if light < .5:
        return None, None
    v, (x, y) = ncc(yellow(img[100:800, 520:810]), TILE)
    if v < .85:
        return "menu", button
    return "drive", (520 + x + TILE.shape[1] // 2, 100 + y + TILE.shape[0] // 2)


def level(img):
    """The pass level, white figures that shade off to gray."""
    g = img[52:126, 1570:1745].min(2).astype(np.float32)
    ink = np.clip((g - 30) / max(float(np.percentile(g, 97)) - 30, 30) * 1.1, 0, 1)
    got = [match(a[4], "narrow", "0123456789") for a in glyphs(ink, 58, 74)[1:]]      # the first one is the "Lv"
    if not got or min(v for _, v in got) < .6:
        return None
    n = int("".join(d for d, _ in got))
    return n if 0 < n <= 100 else None


def standing(img):
    """What the lobby shows at its top right: {"lv", "have", "need", "week", "of"}. The
    text flickers now and then, so one picture may lack a value."""
    b = img[124:129, 1340:1580].astype(np.int16)
    lit = np.where(((b[:, :, 0] > 170) & (b[:, :, 0] - b[:, :, 2] > 60)).all(0))[0]
    have = 0 if not len(lit) else round(NEED * (1340 + int(lit.max()) + 1 - BAR[0]) / (BAR[1] + 1 - BAR[0]))
    week = read(img, (1636, 156, 66, 36), "blue", lo=15, hi=30, need=.6)[0]
    week = int(week) if week and int(week) <= WEEK else None
    return {"lv": level(img), "have": max(0, min(NEED, have)), "need": NEED, "week": week, "of": WEEK}
