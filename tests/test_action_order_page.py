# SPDX-License-Identifier: GPL-3.0-or-later
"""The MARKET ACTIONS box: what a shop visit does, in the user's order, for
each run, and what becomes of settings saved before there was one."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from tests.test_basic_view import page, store  # noqa: E402,F401

DEFAULT = ["swap", "buy", "fuse", "sell", "enhance"]
MAO = ["swap", "buy", "enhance", "fuse", "enhance"]


def _drop(stack, carried, y):
    """Let something go over the stack at that height."""
    from PySide6.QtCore import QMimeData, QPointF, Qt
    from PySide6.QtGui import QDropEvent
    import gui_v2.mirror_dungeon_page as M
    mime = QMimeData()
    mime.setData(M._ACTION_MIME, carried.encode())
    stack.dropEvent(QDropEvent(QPointF(20, y), Qt.DropAction.MoveAction, mime,
                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))


def _laid_out(stack):
    stack.setGeometry(0, 0, 460, 400)
    stack.layout().activate()
    return [c.geometry().center().y() for c in stack._cards]


def _pick(pg, label):
    """The run picked by hand, or none."""
    if label:
        pg._custom_strategy.set_selected(label)
    pg._custom_run.setChecked(bool(label))
    pg._sync_run()


# --- the box ---------------------------------------------------------------

def test_the_box_starts_with_the_order_the_shop_always_had(page):
    from wbcore.market_catalog import MARKET_ACTIONS
    import gui_v2.mirror_dungeon_page as M
    stack = page._action_stack
    assert stack.actions() == list(MARKET_ACTIONS) == DEFAULT
    assert [c._rank.text() for c in stack._cards] == list("12345")
    assert sorted(M._ACTIONS) == sorted(page._action_chips) == sorted(DEFAULT)
    assert page._actions_reset.isHidden() and page.state()["market_actions"] == {}
    for card in stack._cards:                          # every mark paints
        card.grab()
    assert not hasattr(page, "_default_market_workflow")
    assert "default_market_workflow" not in page.state()["market_controls"]


def test_a_click_adds_an_action_last_and_a_drag_puts_it_in_between(page, store):
    stack = page._action_stack
    page._action_chips["buy"].click()
    assert stack.actions() == DEFAULT + ["buy"]
    assert store["mirror"]["market_actions"] == {"normal": DEFAULT + ["buy"]}
    assert not page._actions_reset.isHidden()
    assert page._action_chips["enhance"].carries() == "new:enhance"
    mids = _laid_out(stack)
    _drop(stack, "new:enhance", mids[1] + 3)           # under Buy, over Fuse
    assert stack.actions() == ["swap", "buy", "enhance", "fuse", "sell", "enhance", "buy"]
    assert [c._rank.text() for c in stack._cards] == list("1234567")
    assert store["mirror"]["market_actions"]["normal"] == stack.actions()


def test_a_row_is_moved_by_its_place_even_when_an_action_is_there_twice(page):
    stack = page._action_stack
    stack.set_actions(["buy", "enhance", "fuse", "enhance"])
    last = stack._cards[3]
    assert last.carries() == "row:3"
    _laid_out(stack)
    _drop(stack, last.carries(), 1)                    # the second Enhance, to the top
    assert stack.actions() == ["enhance", "buy", "enhance", "fuse"]
    assert stack._cards[0] is last and last._rank.text() == "1"
    _laid_out(stack)
    _drop(stack, last.carries(), 390)
    assert stack.actions() == ["buy", "enhance", "fuse", "enhance"] and stack._cards[3] is last


def test_with_every_action_taken_off_the_box_says_the_shop_is_left(page, store):
    from gui_v2.run_config import build_settings
    stack = page._action_stack
    stack._cards[2].remove.click()
    assert stack.actions() == ["swap", "buy", "sell", "enhance"]
    while stack._cards:
        stack._cards[0].remove.click()
    assert stack.actions() == [] and not stack._none.isHidden()
    assert "leaves the shop" in stack._none.TEXT
    stack._none.grab()
    assert store["mirror"]["market_actions"] == {"normal": []}
    assert build_settings(page.state())["market_actions"] == []
    _drop(stack, "new:buy", 10)                        # the empty box takes a drag too
    assert stack.actions() == ["buy"] and stack._none.isHidden()
    page._actions_reset.click()
    assert stack.actions() == DEFAULT and page._actions_reset.isHidden()
    assert store["mirror"]["market_actions"] == {}


def test_what_is_not_an_action_is_not_taken(page):
    from PySide6.QtCore import QMimeData, QPointF, Qt
    from PySide6.QtGui import QDropEvent
    import gui_v2.mirror_dungeon_page as M
    stack = page._action_stack
    mime = QMimeData()
    mime.setData(M._SKILL_CARD_MIME, b"new:buy")
    stack.dropEvent(QDropEvent(QPointF(5, 5), Qt.DropAction.MoveAction, mime,
                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    assert stack.actions() == DEFAULT


def test_every_run_has_an_order_of_its_own(page, store):
    from gui_v2.run_config import HOLLOW_LABEL, MAO_LABEL, SAIKAI_LABEL, build_settings
    from tests.conftest import destroy
    import gui_v2.mirror_dungeon_page as M
    stack = page._action_stack
    page._action_chips["swap"].click()
    own = DEFAULT + ["swap"]
    _pick(page, MAO_LABEL)
    assert stack.actions() == MAO and page._actions_reset.isHidden()
    assert build_settings(page.state())["market_actions"] == MAO
    stack._cards[0].remove.click()
    assert page.state()["market_actions"] == {"normal": own, "mao": MAO[1:]}
    assert build_settings(page.state())["market_actions"] == MAO[1:]
    for label in (HOLLOW_LABEL, SAIKAI_LABEL):
        _pick(page, label)
        assert stack.actions() == DEFAULT == build_settings(page.state())["market_actions"]
    _pick(page, None)
    assert stack.actions() == own
    page._actions_reset.click()                        # this run's order only
    assert page.state()["market_actions"] == {"mao": MAO[1:]}
    _pick(page, MAO_LABEL)
    pg = M.MirrorDungeonPage()                         # and after a restart
    try:
        assert pg._action_stack.actions() == MAO[1:]
        assert not pg._actions_reset.isHidden()
        assert pg.state()["market_actions"] == {"mao": MAO[1:]}
    finally:
        destroy(pg)


# --- the order the tags were put in ------------------------------------------

def test_the_tags_are_saved_and_shown_in_the_order_they_were_put_in(page, store):
    from gui_v2.run_config import build_settings
    from tests.conftest import destroy
    import gui_v2.mirror_dungeon_page as M
    g = page._market_gallery
    if len(g._tiles) < 4:
        pytest.skip("market catalog unavailable")
    d, c, b, a = sorted(g._tiles, reverse=True)[:4]
    put_in = [c, a, d, b]
    g.reset()                                           # the starter tags
    for key in ("buy", "fuse", "enhance2"):
        for name in put_in:
            g.toggle_tag(key, name)
        assert store["mirror"]["market_gifts"][key] == put_in
        assert build_settings(page.state())["market_gifts"][key] == put_in
    pg = M.MirrorDungeonPage()
    try:
        row = pg._market_gallery._tag_rows["buy"]
        chips = [row.itemAt(i).widget() for i in range(row.count() - 1)]
        assert [(w.name(), w._number) for w in chips] == list(zip(put_in, (1, 2, 3, 4)))
        assert pg.state()["market_gifts"]["fuse"] == put_in
    finally:
        destroy(pg)


# --- the settings ------------------------------------------------------------

def test_junk_in_a_saved_list_is_dropped():
    from gui_v2 import run_config as RC
    assert RC.clean_actions(["fuse", "dance", None, 3, "buy", "fuse", ["buy"]]) == [
        "fuse", "buy", "fuse"]
    md = {"market_actions": {"normal": ["fuse", "?"], "mao": "buy"}}
    assert RC.market_actions(md) == ["fuse"]
    mao = dict(md, custom_run=True, custom_strategy=RC.MAO_LABEL)
    assert RC.market_actions(mao) == MAO                # not a list: the run's own
    for broken in (None, [], "swap"):
        assert RC.market_actions({"market_actions": broken}) == DEFAULT
    assert RC.market_actions({"market_actions": {"normal": []}}) == []


def test_an_old_save_loses_the_switch_and_keeps_what_it_did():
    from copy import deepcopy
    from gui_v2 import run_config as RC
    from wbcore.market_catalog import SAIKAI_MARKET_TAGS
    now = {"market_controls": {"refresh_count": 0, "own_keywords": False},
           "market_gifts_saikai": {"fuse": ["B", "A"]}}
    assert RC.upgraded_market(now) is now               # nothing to do
    saikai = {"custom_run": True, "custom_strategy": RC.SAIKAI_LABEL,
              "market_controls": {"default_market_workflow": True, "refresh_count": 0,
                                  "refresh_until_cost": True},
              "market_gifts": {"fuse": ["A", "B"]},
              "market_gifts_saikai": {k: sorted(v) + ["Mine"]
                                      for k, v in SAIKAI_MARKET_TAGS.items()}}
    was = deepcopy(saikai)
    got = RC.upgraded_market(saikai)
    assert saikai == was                                # the caller's is left alone
    assert got["market_controls"]["refresh_count"] >= RC.SAIKAI_REFRESHES
    assert got["market_controls"]["refresh_until_cost"] is False
    assert got["market_gifts"]["fuse"][:2] == was["market_gifts"]["fuse"]
    for mode, sheet in SAIKAI_MARKET_TAGS.items():
        kept = sorted(sheet) if mode == "buy" else sheet  # Buy was in the user's order
        assert got["market_gifts_saikai"][mode] == kept + ["Mine"], mode
    off = dict(saikai, market_controls={"default_market_workflow": False, "refresh_count": 0,
                                        "refresh_until_cost": True})
    assert RC.upgraded_market(off)["market_controls"] == {
        "refresh_count": 0, "refresh_until_cost": True, "own_keywords": False}


def test_an_old_save_of_a_planned_run_gets_the_sheets_order_back():
    from gui_v2 import run_config as RC
    for label, slot in ((RC.HOLLOW_LABEL, "hollow"), (RC.MAO_LABEL, "mao")):
        seed, floors = RC.PLANNED_SLOTS[slot]()
        old = {"custom_run": True, "custom_strategy": label,
               "market_controls": {"default_market_workflow": False},
               "market_gifts_" + slot: {k: sorted(v) for k, v in seed.items()},
               "market_floors": {slot: {"4": {"tags": {"fuse": sorted(seed["fuse"])}}}}}
        got = RC.upgraded_market(old)
        for mode, names in seed.items():
            if mode != "buy":
                assert got["market_gifts_" + slot][mode] == names
        assert got["market_floors"][slot]["4"]["tags"]["fuse"] == seed["fuse"]


@pytest.mark.parametrize("bad", [
    {"market_controls": None}, {"market_controls": []},
    {"market_controls": {"default_market_workflow": True}, "market_floors": [1]},
    {"market_controls": {"default_market_workflow": True, "refresh_count": None},
     "market_floors": {"mao": {"1": None, "2": {"tags": "x"}}, "saikai": 4},
     "market_gifts_mao": "x", "market_gifts_hollow": {"fuse": "y"}}])
def test_a_broken_old_save_still_loads(bad):
    from gui_v2 import run_config as RC
    got = RC.upgraded_market(bad)
    assert "default_market_workflow" not in (got.get("market_controls") or {})


# --- the plate keeps the config's name -----------------------------------------

@pytest.mark.parametrize("switch", [True, False])
def test_a_saved_config_keeps_its_name_over_the_change(store, switch):
    from tests.conftest import destroy
    import gui_v2.mirror_dungeon_page as M
    pg = M.MirrorDungeonPage()
    names = sorted(pg._market_gallery._tiles)[:3]
    if len(names) < 3:
        destroy(pg)
        pytest.skip("market catalog unavailable")
    for name in (names[2], names[0]):
        pg._market_gallery.toggle_tag("fuse", name)
    old = pg.state()
    destroy(pg)
    # As it was saved before: the switch in, the actions out, every tag's
    # list there, by the alphabet.
    old["market_controls"].pop("own_keywords")
    old["market_controls"]["default_market_workflow"] = switch
    old.pop("market_actions")
    old["market_gifts"] = {**dict.fromkeys(M._MARKET_MODE_KEYS, []),
                           "fuse": [names[0], names[2]]}
    mark = M.MirrorDungeonPage._fingerprint
    probe = M.MirrorDungeonPage()
    # Its fingerprint left the empty lists out.
    print_of = mark(probe, dict(old, market_gifts={"fuse": [names[0], names[2]]}),
                    ("buy", "card"))
    destroy(probe)
    store["mirror"] = old
    store["md_config"] = {"saved": "Mine", "fingerprint": print_of}
    before = dict(store["md_config"])
    pg = M.MirrorDungeonPage()
    try:
        assert pg._config_plate.text() == "MINE"
        assert store["md_config"] == before             # nothing is saved while it loads
        pg._action_chips["buy"].click()
        assert pg._config_plate.text() == "CUSTOM"
        assert store["md_config"]["fingerprint"] != before["fingerprint"]
        pg._action_stack._cards[-1].remove.click()
        assert pg._config_plate.text() == "MINE"        # back to what was saved
    finally:
        destroy(pg)
    store["mirror"] = dict(old, retry_count=old.get("retry_count", 0) + 3)
    store["md_config"] = before
    pg = M.MirrorDungeonPage()                          # it had been changed since
    try:
        assert pg._config_plate.text() == "CUSTOM"
    finally:
        destroy(pg)
