# SPDX-License-Identifier: GPL-3.0-or-later
"""A template is found under its own name, dots and all; `Confirm.1` still
reads as `Confirm`."""
import os

import cv2
import numpy as np
import pytest

from wbcore import callsite, ops, pack
from wbcore.detection import ColorMode
from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
from wbcore.regionspec import WindowGeometry
from wbcore.utils import params as p
from wbcore.utils.paths import PTH
from wbcore.vision.finder import Finder

_RESOLVERS = (ops._default_template_resolver, callsite._default_template_resolver)


@pytest.mark.parametrize("resolve", _RESOLVERS)
def test_every_template_resolves_to_its_own_file(resolve):
    assert not [name for name in PTH if resolve(name) != PTH[name]]


@pytest.mark.parametrize("resolve", _RESOLVERS)
def test_a_numbered_name_reads_as_its_template(resolve):
    assert resolve("Confirm.1") == resolve("Confirm") == PTH["Confirm"]
    with pytest.raises(KeyError):
        resolve("no such template")


@pytest.fixture
def grid(monkeypatch):
    """The search window's grid with these packs on it, read by the real
    finder; returns the middle of each card."""
    def make(*names):
        x, y, _w, _h = pack._SAIKAI_PACK_GRID
        frame, middles = np.full((1080, 1920, 3), 40, np.uint8), {}
        for i, name in enumerate(names):
            card = cv2.imread(PTH["ps_" + name])
            h, w = card.shape[:2]
            left, top = x + 20 + 180 * i, y + 30
            frame[top:top + h, left:left + w] = card
            middles[name] = (left + w // 2, top + h // 2)
        rgb, gray = (Finder(window=WindowGeometry.identity(), color_mode=mode,
                            backend=lambda r: frame[r.y:r.y + r.h, r.x:r.x + r.w])
                     for mode in (ColorMode.RGB, ColorMode.GRAY))
        monkeypatch.setattr(pack, "ops", ops.Ops(rgb, None, None, default_conf=0.9,
                                                 finder_gray=gray))
        monkeypatch.setattr(pack, "screenshot", lambda region: frame[
            region[1]:region[1] + region[3], region[0]:region[0] + region[2]])
        return middles
    return make


_PACKS = ("Hell's Chicken", "S.E.A.", "Line 2", "Hatred and Despair")


@pytest.mark.parametrize("name", _PACKS)
def test_the_search_finds_the_card_among_the_others(grid, name):
    middles = grid(*_PACKS)
    hit = pack._find_search_card("ps_" + name, PACK_SEARCH_KEYS[name])
    assert hit is not None
    assert max(abs(a - b) for a, b in zip(hit.center, middles[name])) <= 1
    grid(*[other for other in _PACKS if other != name])
    assert pack._find_search_card("ps_" + name, PACK_SEARCH_KEYS[name]) is None


def test_every_pack_that_can_be_picked_can_be_searched_for(grid, monkeypatch):
    grid("Line 2")
    searched = set()
    for hard in (False, True):
        monkeypatch.setattr(p, "HARD", hard)
        for level in range(1, 6):
            for name in PACK_SEARCH_KEYS:
                monkeypatch.setattr(p, "PACK_SEARCH_FLOORS", {level: name}, raising=False)
                for stem, key in pack._configured_search_candidates(level):
                    assert os.path.isfile(pack.ops._template(stem))
                    if stem not in searched:
                        searched.add(stem)
                        pack._find_search_card(stem, key)
    assert "ps_S.E.A." in searched and len(searched) > 60


def test_sea_is_secured_through_the_search_window(grid, monkeypatch):
    middles, clicked = grid(*_PACKS), []
    for name, value in (("_open_search_window", True), ("_search_tab", True),
                        ("_marked_unselectable", False)):
        monkeypatch.setattr(pack, name, lambda *a, _v=value, **k: _v)
    monkeypatch.setattr(pack, "_secure_search_pick",
                        lambda stem, key, hit, tag: clicked.append(hit.center) or True)
    monkeypatch.setattr(pack.time, "sleep", lambda s: None)
    monkeypatch.setattr(p, "HARD", True)
    monkeypatch.setattr(p, "PACK_SEARCH_FLOORS", {3: "S.E.A."}, raising=False)
    monkeypatch.setattr(p, "PICK", {"floor3": ["Line2"]}, raising=False)
    assert pack._configured_pack_search(3) is True
    assert p.PICK["floor3"] == ["SEA", "Line2"]
    assert len(clicked) == 1
    assert max(abs(a - b) for a, b in zip(clicked[0], middles["S.E.A."])) <= 1
