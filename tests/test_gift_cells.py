# SPDX-License-Identifier: GPL-3.0-or-later
"""The owned shelf in the game's Dark UI mode: the gifts hang on black cells
there, and on golden ones once they are uptied. Their pictures come out of the
usual ones, and the badges of tier 1 and 2 have dark pictures of their own:
without them no such gift counted as fuel, and a floor 3 shop with five of
them could not craft. The strips are cut from the game."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from wbcore import gift_cells as G, shop as S
from wbcore.market_catalog import load_market_catalog
from wbcore.utils import params as p
from wbcore.utils.paths import PTH
from wbcore.utils import utils as U
from wbcore.vision.finder import LOOK

_STRIPS = Path(__file__).parent / "data" / "shelf_dark"
_VIEW = (920, 295, 790, 482)
_X = (1017, 1161, 1305, 1449, 1593)
PLAIN = dict(zip(("Sharp Needle & Thread", "Grand Welcome", "Stone Tomb", "Carmilla",
                  "Talisman Bundle"), _X))
UPTIED = dict(zip(("Clear Mirror, Calm Water", "Sundered Memory", "Non-disclosure Agreement",
                   "Spiderweb Entangled in Red", "Out-of-style Rouge Clothing"), _X))


@pytest.fixture
def shelf(monkeypatch):
    def show(name):
        strip, y = cv2.imread(str(_STRIPS / (name + ".png"))), 410 if name == "fuel" else 372
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[y:y + strip.shape[0], 944:944 + strip.shape[1]] = strip

        def shot(region=(0, 0, 1920, 1080)):
            x, y, w, h = map(int, region)
            return frame[y:y + h, x:x + w].copy()
        monkeypatch.setattr(S, "screenshot", shot)
        return shot(_VIEW)
    for name, value in (("WINDOW", (0, 0, 1920, 1080)), ("RUN_SCRIPT", None), ("GIFTS", []),
                        ("KEYWORDLESS", {}), ("MARKET_GIFTS", {}), ("CUSTOM_FUSE_ACTIVE", False)):
        monkeypatch.setattr(p, name, value)
    monkeypatch.setitem(LOOK, "dark", True)
    return show


@pytest.mark.parametrize("strip, y, gifts, others", [
    ("plain", 438, PLAIN, ("Smoking Gunpowder", "Cigarette Holder", "Torn Bandolier")),
    ("uptied", 640, UPTIED, ("Fragment of Conceit", "Emerald Elytra", "Artistic Sense"))])
def test_the_gifts_on_a_dark_shelf_have_their_names(shelf, strip, y, gifts, others):
    found = S._market_scan(S.amplify(shelf(strip)), _VIEW, list(gifts) + list(others))
    assert set(found) == set(gifts)
    for name, x in gifts.items():
        assert abs(found[name][0] - x) <= 3 and abs(found[name][1] - y) <= 4, name


SALE = {"Polarization": (1167, 395), "Skeletal Crumbs": (1398, 395), "Carpenter's Nail": (1628, 395),
        "Layered Bandages": (937, 625), "Bone Stake": (1167, 625)}
SALE2 = {"Wrist Guards": (1167, 395), "Tomorrow’s Fortune": (1398, 395), "Carpenter's Nail": (1628, 395),
         "Pendant of Nostalgia": (937, 625), "T-1B Octagonal Bolt": (1167, 625)}


@pytest.mark.parametrize("strip, gifts", [("sale", SALE), ("sale2", SALE2)])
def test_what_a_dark_shop_sells_has_its_name(monkeypatch, strip, gifts):
    """The first place holds a skill swap, and none of its lookers may be read there."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[345:675, 880:1690] = cv2.imread(str(_STRIPS / (strip + ".png")))
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1920, 1080))
    monkeypatch.setitem(LOOK, "dark", True)
    x, y, w, h = S.REG["buy_shelf"]
    found = S._shelf_gifts(frame[y:y + h, x:x + w], [
        *SALE, *SALE2, "Embers", "Shadow Monster", "Strange Glyph Talisman", "Thunderbranch"])
    assert set(found) == set(gifts)
    for name, (at, row) in gifts.items():
        assert abs(found[name][0] - at) <= 4 and abs(found[name][1] - row) <= 4, name


@pytest.mark.parametrize("strip, top, tiers", [
    ("plain", 295, {1: 1, 2: 2, 3: 2}), ("fuel", 295, {1: 4, 2: 5}),
    ("uptied", 560, {3: 2, 4: 3})])
def test_every_tier_counts_on_a_dark_shelf(shelf, strip, top, tiers):
    shelf(strip)
    _plain, every, _kept = S.inventory_check((920, top, 790, 777 - top), 0, market_mode="fuse", top=top)
    assert {tier: len(at) for tier, at in every.items() if at} == tiers


def test_a_keywords_icon_is_told_from_the_others(shelf):
    view, rows = shelf("fuel"), ([], [])
    for kind in ("Burn", "Bleed", "Tremor", "Rupture", "Sinking", "Poise", "Charge",
                 "Slash", "Pierce", "Blunt"):
        for x, y, _w, _h in U.LocateRGB.locate_all(
                PTH["big" + kind], region=_VIEW, image=view, threshold=50,
                conf=S._ICON_CONF, method=cv2.TM_SQDIFF_NORMED):
            rows[y > 580].append((int(x), kind))
    assert [[kind for _x, kind in sorted(row)] for row in rows] == [
        ["Poise", "Sinking", "Rupture"], ["Rupture", "Poise", "Sinking", "Tremor"]]


def test_the_usual_picture_is_taken_apart_and_hung_on_the_dark_cells():
    usual, dark, uptied = G._plain_cells()
    y, x, h, w = 6, 7, 89, 88
    gift = usual[y:y + h, x:x + w].copy()
    cv2.circle(gift, (44, 50), 18, (40, 60, 210), -1)
    plain, golden = G.in_dark(gift)
    for made, cell in ((plain, dark), (golden, uptied)):
        assert tuple(made[50, 44]) == (40, 60, 210)
        assert np.abs(made[:20].astype(int) - cell[y:y + 20, x:x + w]).max() <= 1
    big = np.zeros((usual.shape[0] + 1, 40, 3), np.uint8)
    assert G.in_dark(big) == (big, big)               # not a picture of this shelf


def test_only_the_owned_shelf_in_the_dark_look_takes_them(shelf, monkeypatch):
    name = "Stone Tomb"
    assert name in load_market_catalog()
    assert isinstance(S._market_tpl(name), tuple)
    assert not isinstance(S._market_tpl(name, "buy_path"), tuple)
    monkeypatch.setitem(LOOK, "dark", False)
    assert not isinstance(S._market_tpl(name), tuple)
