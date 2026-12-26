# SPDX-License-Identifier: GPL-3.0-or-later
"""The E.G.O resources, off the map's top bar and off the list beside a fight."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from wbcore import stock as K
from wbcore.utils.paths import PTH


@pytest.fixture(params=[1920, 1600, 1366, 1280])
def screen(in_a_window, request):
    image = np.full((1080, 1920, 3), 14, np.uint8)
    in_a_window(image, request.param)
    return image


_TAN = (0.8, 0.92, 1.0)           # what makes the shop's digits those beside a fight


def _write(image, number, right, middle, tall, colour=(1, 1, 1)):
    """A number as the game shows it: the shop's digits, smaller, ending at `right`."""
    row = np.hstack([cv2.imread(PTH["cost" + d]) for d in str(number)])
    row = cv2.resize(row, None, fx=tall / 35, fy=tall / 35, interpolation=cv2.INTER_AREA)
    h, w = row.shape[:2]
    image[middle - h // 2:middle - h // 2 + h, right - w:right] = np.clip(row * colour, 0, 255)


@pytest.mark.parametrize("wrath, pride", [(0, 5), (17, 93), (2, 86), (4, 31), (10, 7)])
def test_the_counters_of_a_fight(screen, wrath, pride):
    for number, middle in ((wrath, 226), (pride, 469)):
        _write(screen, number, 1881, middle, 24, _TAN)
    assert K.in_a_fight("wrath") == wrath and K.in_a_fight("pride") == pride
    assert K.in_a_fight("sloth") is None


def test_the_first_of_two_digits_may_touch_the_icon(screen):
    column = cv2.imread(str(Path(__file__).parent / "data" / "stock_fight.png"))
    screen[205:205 + column.shape[0], 1826:1826 + column.shape[1]] = column
    assert [K.in_a_fight(sin) for sin in K.SINS] == [5, 13, 16, 18, 13, 74, 16]


@pytest.mark.parametrize("colour", [(0.1, 0.1, 0.9), (1, 0.5, 0.1), (0.4, 0.46, 0.5)])
def test_a_counter_in_motion_does_not_count(screen, colour):
    """Red after a loss, blue after a gain, and dim until the turn begins."""
    _write(screen, 35, 1881, 226, 24, colour)
    assert K.in_a_fight("wrath") is None


@pytest.mark.parametrize("wrath, pride", [(0, 5), (17, 93), (6, 128)])
def test_the_counters_of_the_map(screen, wrath, pride):
    for number, middle in ((wrath, 709), (pride, 1166)):
        _write(screen, number, middle + 8 * len(str(number)), 60, 31)
    # The price of a node lies behind it, darker and smaller.
    _write(screen, 85, 1257 + 20, 64, 24, (0.45, 0.45, 0.45))
    assert K.on_the_map("wrath") == wrath and K.on_the_map("pride") == pride
    assert K.on_the_map("envy") is None
