# SPDX-License-Identifier: GPL-3.0-or-later
"""Packs picked as priority are taken in the order they were picked, on each
floor in that floor's own."""

import pytest
from PySide6.QtWidgets import QApplication

from gui_v2 import run_config as R
from gui_v2 import settings
from gui_v2.mirror_dungeon_page import _pick_order
from wbcore.utils import utils
from wbcore.utils.paths import HARD_FLOORS

_app = QApplication.instance() or QApplication([])


@pytest.fixture
def hard(monkeypatch):
    monkeypatch.setattr(utils.p, "HARD", True)
    monkeypatch.setattr(utils.p, "EXTREME", False)


def order(packs, everywhere=None):
    priority, _avoid = R._build_packs(packs, everywhere)
    return utils.generate_packs_pr(priority)


def test_each_floor_has_an_order_of_its_own(hard):
    both = [k for k in HARD_FLOORS[4] if k in HARD_FLOORS[5]]
    if len(both) < 2:
        pytest.skip("no two packs are on floor 4 and floor 5")
    a, b = both[:2]
    packs = {"4": {b: "priority", a: "priority"}, "5": {a: "priority", b: "priority"}}
    got = order(packs)
    assert got["floor4"] == [b, a] and got["floor5"] == [a, b]


def test_avoided_packs_between_do_not_disturb_it(hard):
    first, off, second = list(HARD_FLOORS[1])[:3][::-1]
    got = order({"1": {first: "priority", off: "avoid", second: "priority"}})
    assert got["floor1"] == [first, second]


def test_all_floors_picks_keep_theirs(hard):
    a, b = list(HARD_FLOORS[2])[:2]
    got = order({}, {b: "priority", a: "priority"})
    assert got["floor2"] == [b, a]


def test_an_old_pin_without_a_place_still_works(hard):
    a, b = list(HARD_FLOORS[3])[:2]
    assert utils.generate_packs_pr(([a, b], {a: 3, b: [3]}))["floor3"] == [a, b]


def test_only_floors_with_several_picks_have_an_order():
    state = {"packs": {"1": {"x": "priority", "y": "avoid"},
                       "2": {"b": "priority", "a": "priority"}},
             "global_packs": {"c": "avoid"}}
    assert _pick_order(state) == {"2": ["b", "a"]}


def test_another_order_makes_a_saved_config_custom():
    from gui_v2.mirror_dungeon_page import MirrorDungeonPage
    from tests.conftest import destroy
    md = MirrorDungeonPage()
    try:
        a, b = list(md._floor_packs._chips[1])[:2]
        state = dict(md.state(), packs={"1": {a: "priority", b: "priority"}})
        turned = dict(state, packs={"1": {b: "priority", a: "priority"}})
        assert md._fingerprint(state) != md._fingerprint(turned)
        assert md._fingerprint(state, picks=False) == md._fingerprint(turned, picks=False)
    finally:
        destroy(md)


def test_a_config_saved_before_packs_had_an_order_keeps_its_name():
    from gui_v2.mirror_dungeon_page import MirrorDungeonPage
    from tests.conftest import destroy
    md = MirrorDungeonPage()
    try:
        a, b = list(md._floor_packs._chips[1])[:2]
        settings.save_section("mirror", dict(
            md.state(), packs={"1": {a: "priority", b: "priority"}}))
        md._restore_state()
        md._origin = {"saved": "mine",
                      "fingerprint": md._fingerprint(md.state(), picks=False)}
        md._carry_origin()
        assert md._origin["fingerprint"] == md._fingerprint(md.state())
    finally:
        destroy(md)
