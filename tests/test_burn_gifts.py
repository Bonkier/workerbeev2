# SPDX-License-Identifier: GPL-3.0-or-later
"""The four Burn gifts that came into the market catalogue in December 2026,
cut from the game's own gift list."""
import pytest

from tests.test_walpurgis_gifts import NEAREST, _load, _nearest, _read, catalogue  # noqa: F401
from wbcore import shop

GIFTS = {"Uniform - Liu Assoc.": 4, "Burning Fate": 4, "Unhatched Embers": 4,
         "Wing-shaped Waxen Candle": 3}


@pytest.mark.parametrize("name", sorted(GIFTS))
def test_a_gift_is_filed_with_both_pictures(catalogue, name):
    entry = catalogue[name]
    assert (entry["keyword"], entry["tier"]) == ("burn", GIFTS[name])
    assert _read(entry["sell_path"]).shape[:2] == (89, 88)
    assert _read(entry["buy_path"]).shape[:2] == (48, 48)


@pytest.mark.parametrize("key, shape, slack", (("sell_path", (89, 88), 3), ("buy_path", (48, 48), 2)))
def test_no_picture_is_mistaken_for_another_gift(catalogue, key, shape, slack):
    pictures = _load(catalogue, key, shape, slack)
    assert set(GIFTS) <= set(pictures)
    for name in GIFTS:
        image, template = pictures[name]
        assert shop._ccoeff_best(image, template)[0] >= 0.99
        score, other = _nearest(name, pictures)
        assert score < NEAREST, (name, other, round(score, 3))
