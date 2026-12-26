# SPDX-License-Identifier: GPL-3.0-or-later
"""The E.G.O resources the team holds, off the top bar of the map and off the
list beside a fight. Both write them in the tan digits of the shop's cost, only
smaller. Their blue part is compared: it leaves out the icons the digits reach
into, a node's price behind the bar, and the list of a fight while it is dimmed
or has just changed (then red or blue). The icons of that list have a rim, lighter
than any digit, which the first of two digits touches: there the digits are told
by their colour, which they keep to the edge in a window of any size."""

from .utils.utils import *               # noqa: F401,F403 (bot module style)
from . import hollow

SINS = ("wrath", "lust", "sloth", "gluttony", "gloom", "pride", "envy")
_TALL = 34                               # pixels of a digit as they are compared
_FITS = 0.75
_LIT = 85                                # the blue part of a digit in full light is about 130
_EDGE = 40                               # and at its edge
_RED, _GREEN = (0.62, 1.1), (0.33, 0.6)  # that much more than blue, by the blue part
_digits = {}


def _shapes() -> dict:
    if not _digits:
        for digit in range(10):
            tpl = cv2.imread(PTH["cost%d" % digit])
            rows, cols = np.where(tpl.max(axis=2) > 120)
            tpl = tpl.min(axis=2)[rows.min():rows.max() + 1, cols.min():cols.max() + 1]
            _digits[digit] = cv2.copyMakeBorder(cv2.resize(tpl, (tpl.shape[1], _TALL)), 2, 2, 2, 2,
                                                cv2.BORDER_CONSTANT)
    return _digits


def _in_tan(view):
    """The blue part of a fight's digits alone."""
    blue, green, red = np.moveaxis(view.astype(np.float32), 2, 0)
    kept = blue >= _EDGE
    for part, (low, high) in ((red, _RED), (green, _GREEN)):
        more = (part - blue) / np.maximum(blue, 1)
        kept &= (more >= low) & (more <= high)
    view = np.where(kept, blue, 0).astype(np.uint8)
    return view if view.max() >= _LIT else np.zeros_like(view)


def _lit(view):
    view = view.min(axis=2)
    return np.where(view < _LIT, 0, view).astype(np.uint8)


def _number(region, tall, digits=_lit):
    """The number in a place of the screen whose digits are `tall` pixels
    high, None without a clear one."""
    view = digits(hollow._frame(region))
    view = cv2.resize(view, None, fx=_TALL / tall, fy=_TALL / tall, interpolation=cv2.INTER_CUBIC)
    view = cv2.copyMakeBorder(view, 4, 4, 4, 4, cv2.BORDER_REPLICATE)
    marks = []
    for digit, tpl in _shapes().items():
        best = cv2.matchTemplate(view, tpl, cv2.TM_CCOEFF_NORMED).max(axis=0)
        marks += [(float(best[x]), x + tpl.shape[1] / 2, digit) for x in np.where(best >= _FITS)[0]]
    taken = []
    for _score, x, digit in sorted(marks, reverse=True):
        if all(abs(x - at) > 10 for at, _digit in taken):
            taken.append((x, digit))
    return int("".join(str(digit) for _x, digit in sorted(taken))) if taken else None


def on_the_map(sin: str):
    return _number((round(683 + 91.4 * SINS.index(sin)), 40, 53, 40), 31)


def in_a_fight(sin: str):
    return _number((1846, round(209 + 48.67 * SINS.index(sin)), 40, 34), 24, _in_tan)
