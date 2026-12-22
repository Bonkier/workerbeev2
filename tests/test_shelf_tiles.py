# SPDX-License-Identifier: GPL-3.0-or-later
"""The catalogue gifts on the two shelves: the buy shelf is read on its tiles
only, and a gift that looks like another is told from it."""
import cv2
import numpy as np
import pytest

from wbcore import shop as S
from wbcore.market_catalog import load_market_catalog
from wbcore.utils import params as p

SHARP, STAINED = "Sharp Needle & Thread", "Contaminated Needle & Thread"
BUY, OWNED = S.REG["buy_shelf"], S.REG["fuse_shelf"]


@pytest.fixture(autouse=True)
def fhd(monkeypatch):
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1920, 1080))


def _shelf(reg, key, gifts):
    """A shelf with the pictures of `gifts` {name: centre} on it."""
    image = np.random.default_rng(3).integers(8, 24, size=(reg[3], reg[2], 3), dtype=np.uint8)
    for name, (x, y) in gifts.items():
        raw = cv2.imread(load_market_catalog()[name][key])
        h, w = raw.shape[:2]
        top, left = y - reg[1] - h // 2, x - reg[0] - w // 2
        image[top:top + h, left:left + w] = raw
    return image


def test_the_gifts_on_sale_are_found_on_their_tiles():
    on_sale = {"Homeward": (1167, 395), "Thunderbranch": (1628, 625)}
    found = S._shelf_gifts(_shelf(BUY, "buy_path", on_sale), ["Thunderbranch", "Homeward", "Nebulizer"])
    assert set(found) == set(on_sale)
    for name, (x, y) in on_sale.items():
        assert abs(found[name][0] - x) <= 1 and abs(found[name][1] - y) <= 1


def test_what_lies_between_the_tiles_is_no_gift():
    """Homeward read at (843, 522) and Economy Class Discount Voucher at
    (1075, 530) on every shelf of a recorded run: parts of its frame."""
    lures = {"Homeward": (843, 522), "Economy Class Discount Voucher": (1075, 530)}
    assert S._shelf_gifts(_shelf(BUY, "buy_path", lures), list(lures)) == {}
    assert S._shelf_gifts(_shelf(BUY, "buy_path", {}), []) == {}


def test_a_look_alike_on_sale_is_not_bought_for_the_gift():
    shelf = _shelf(BUY, "buy_path", {SHARP: (937, 625)})
    assert S._shelf_gifts(shelf, [STAINED]) == {}
    assert set(S._shelf_gifts(shelf, [STAINED, SHARP])) == {SHARP}
    both = _shelf(BUY, "buy_path", {SHARP: (937, 625), STAINED: (1398, 395)})
    assert set(S._shelf_gifts(both, [STAINED, SHARP])) == {SHARP, STAINED}


def test_a_look_alike_owned_does_not_pass_for_the_gift():
    image = S.amplify(_shelf(OWNED, "path", {SHARP: (1161, 437), "Sword Sharpened with Tears": (1305, 576)}))
    hits = S._market_scan(image, OWNED, [STAINED, SHARP, "Thunderbranch"])
    assert set(hits) == {SHARP}
    image = S.amplify(_shelf(OWNED, "path", {"Thunderbranch": (1305, 576)}))
    assert set(S._market_scan(image, OWNED, ["Thunderbranch", "Sword Sharpened with Tears"])) == {"Thunderbranch"}


@pytest.mark.parametrize("key, slide", [("path", 3), ("buy_path", 2)])
def test_every_pair_that_passes_for_each_other_is_listed(key, slide):
    """A gift added to the catalogue that reads as another one goes on
    shop._TWINS."""
    tpls = {n: S._market_tpl(n, key) for n, e in load_market_catalog().items() if e.get(key)}
    shape = (89, 88, 3) if key == "path" else (48, 48, 3)
    names = [n for n, t in tpls.items() if t is not None and t.shape == shape]
    assert len(names) > 380
    close = set()
    for top in (0, int(shape[0] * S._BADGE_BAND)):               # whole, and without the badge band
        flat = np.stack([tpls[n][top:].astype(np.float32).reshape(-1, 3) for n in names])
        flat = (flat - flat.mean(axis=1, keepdims=True)).reshape(len(names), -1)
        flat /= np.linalg.norm(flat, axis=1, keepdims=True)
        fit = (flat @ flat.T + 1) / 2
        close |= {(names[i], names[j]) for i, j in zip(*np.where(np.triu(fit, 1) >= 0.80))}
    listed = {frozenset(pair) for pair in S._TWINS}
    for a, b in close:
        around = cv2.copyMakeBorder(tpls[a], slide, slide, slide, slide, cv2.BORDER_REPLICATE)
        fit = S._catalog_fit(around, tpls[b])[0]
        assert fit < S._MARKET_CONF or frozenset((a, b)) in listed, (a, b, round(fit, 3))
