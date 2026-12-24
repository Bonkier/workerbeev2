# SPDX-License-Identifier: GPL-3.0-or-later
"""Skill swaps follow the sinner's own list: the first one the game offers
is taken, one that is only short of cost keeps its place for the next shop,
and one the game refuses (Skill 3 still locked on that identity) is left
alone, its menu closed with Cancel instead of shopped behind."""
import logging

import cv2
import numpy as np
import pytest

from wbcore import shop as S
from wbcore.utils import params as p

_KEY = {stem: key for key, stem in S._SKILL_REPLACE_SWAPS_PTH.items()}


@pytest.fixture
def menu(monkeypatch):
    """A Super Shop with one Ryōshū offer; clicks and taps are recorded.
    `locked` swaps never go, the others go while the cost covers them."""
    state = {"up": False, "taps": [], "clicks": [], "dumps": [], "made": [],
             "cost": 600, "locked": set(), "looks_lit": set(), "dark": False,
             "picked": None, "confirms": 0, "reads": 0, "lost": 0,
             "grey_matches": False, "cancel_art": True}
    for name, value in (("SKILL_REPLACE_ACTIVE", {"Ryōshū"}),
                        ("SKILL_REPLACE_ORDER", {"Ryōshū": ["1>3", "1>2"]}),
                        ("SKILL_REPLACE_REMAINING", {"Ryōshū": {"1>3": 3, "1>2": 1}}),
                        ("SKILL_REPLACE_SKIP_FLOORS", set()),
                        ("SKILL_REPLACE_USED_THIS_SHOP", 0),
                        ("SKILL_REPLACE_SINNERS_THIS_SHOP", set()),
                        ("SKILL_REPLACE_REFUSED", set()),
                        ("RUN_SKILL_REPLACES", 0),
                        ("SUPER", "supershop"),
                        ("LVL", 5)):
        monkeypatch.setattr(p, name, value, raising=False)
    for stem in [S._SKILL_REPLACE_MENU] + list(S._SKILL_REPLACE_SWAPS_PTH.values()):
        monkeypatch.setitem(S.PTH, stem, S.PTH.get(stem, stem))

    def goes(key):
        return (key not in state["locked"]
                and state["cost"] >= S._SKILL_REPLACE_COST[key])

    def scan():
        if "Ryōshū" in p.SKILL_REPLACE_SINNERS_THIS_SHOP:
            return None, None, None
        return "Ryōshū", "srep_ryoshu", (1100, 500, 130, 30)

    def click(*args, **_kw):
        point = tuple(args[0]) if len(args) == 1 else tuple(args)
        state["clicks"].append(point)
        if point == (1165, 405):                       # the offer's button
            state["up"] = True
        elif point == S._SKILL_REPLACE_CANCEL:
            state["up"] = False

    def tap(name, region=None, **_kw):
        state["taps"].append(name)
        if name == "Cancel":
            if state["cancel_art"]:
                assert region == S._SKILL_REPLACE_BUTTONS
                state["up"] = False
            return state["cancel_art"]
        if name in _KEY:
            state["picked"], state["confirms"] = _KEY[name], 0
        elif name == "packconfirm":
            if not goes(state["picked"]):
                return state["grey_matches"]
            if state["confirms"] and state["lost"]:    # the game did not take it
                state["lost"] -= 1
                return True
            state["confirms"] += 1
            if state["confirms"] == 2:                 # the second one commits it
                state["cost"] -= S._SKILL_REPLACE_COST[state["picked"]]
                state["made"].append(state["picked"])
                state["up"] = False
        return True

    monkeypatch.setattr(S, "_scan_active_sinner_offer", scan)
    monkeypatch.setattr(S, "_wait_for_skill_replace_menu", lambda **_kw: state["up"])
    monkeypatch.setattr(S, "_swap_lit", lambda key: not state["dark"] and (
        goes(key) or key in state["looks_lit"]))
    monkeypatch.setattr(S, "_swap_priced", lambda _tpl: not state["confirms"])
    monkeypatch.setattr(S, "_settled_cost", lambda *_a, **_kw: state.update(
        reads=state["reads"] + 1) or state["cost"])
    monkeypatch.setattr(S, "wait_still", lambda *_a, **_kw: True)
    monkeypatch.setattr(S.LocateGray, "check", lambda *_a, **_kw: state["up"])
    monkeypatch.setattr(S.LocateRGB, "check", lambda *_a, **_kw: False)
    monkeypatch.setattr(S, "win_click", click)
    monkeypatch.setattr(S, "tap_center", tap)
    monkeypatch.setattr(S, "dump_template_diag",
                        lambda tag, *names, **_kw: state["dumps"].append((tag, names)))
    clock = {"t": 0.0}
    monkeypatch.setattr(S.time, "time", lambda: clock["t"])
    monkeypatch.setattr(S.time, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))
    return state


def _next_shop(cost):
    p.SKILL_REPLACE_USED_THIS_SHOP = 0
    p.SKILL_REPLACE_SINNERS_THIS_SHOP = set()
    return {"cost": cost, "up": False}


def test_a_swap_short_of_cost_keeps_its_place_on_the_list(menu, caplog):
    """The report of December 2026: one shop without the cost for the first
    swap, and every later shop took the second."""
    menu["cost"] = 60
    with caplog.at_level(logging.INFO):
        assert S.do_skill_replace() == 1
    assert menu["made"] == ["1>2"] and not p.SKILL_REPLACE_REFUSED
    assert "Ryōshū 1>3 is not on offer." in caplog.text
    assert "srep_swap13" not in menu["taps"]           # dimmed: never clicked
    menu.update(_next_shop(30))                        # not enough for either
    with caplog.at_level(logging.INFO):
        assert S.do_skill_replace() == 0
    assert "1>3 is not on offer with 30 cost (it takes 120)" in caplog.text
    assert not p.SKILL_REPLACE_REFUSED
    menu.update(_next_shop(600))
    assert S.do_skill_replace() == 1
    assert menu["made"] == ["1>2", "1>3"]


def test_the_list_is_followed_while_the_cost_is_there(menu):
    p.SKILL_REPLACE_ORDER = {"Ryōshū": ["1>2", "1>3"]}
    for _ in range(3):
        menu.update(_next_shop(600))
        assert S.do_skill_replace() == 1
    assert menu["made"] == ["1>2", "1>3", "1>3"]       # its count, then the next
    assert p.SKILL_REPLACE_REMAINING["Ryōshū"] == {"1>3": 1, "1>2": 0}


def test_a_swap_the_identity_cannot_make_gives_way_in_the_same_menu(menu, caplog):
    menu["locked"] = {"1>3"}
    with caplog.at_level(logging.INFO):
        assert S.do_skill_replace() == 1
    assert menu["made"] == ["1>2"] and not menu["up"]
    assert "Ryōshū 1>3 is not on offer." in caplog.text
    assert not menu["dumps"] and "Cancel" not in menu["taps"]
    assert p.SKILL_REPLACE_REMAINING["Ryōshū"] == {"1>3": 3, "1>2": 0}
    # The swap changed her skills, so the refused one is looked at again;
    # still refused with nothing else on the list, it is then left alone.
    assert S._swap_candidates("Ryōshū") == ["1>3"]
    menu.update(_next_shop(600))
    with caplog.at_level(logging.WARNING):
        assert S.do_skill_replace() == 0
    assert "Confirm stays grey for Ryōshū 1>3 with 600 cost" in caplog.text
    assert p.SKILL_REPLACE_REFUSED == {("Ryōshū", "1>3")} and not menu["up"]
    menu.update(_next_shop(600), clicks=[])
    assert S.do_skill_replace() == 0 and not menu["clicks"]


def test_a_lit_swap_that_never_goes_is_pictured_and_cancelled(menu):
    menu.update(locked={"1>3", "1>2"}, looks_lit={"1>3", "1>2"})
    assert S.do_skill_replace() == 0
    assert not menu["up"]                              # closed, not shopped behind
    assert menu["taps"].count("Cancel") == 1
    assert menu["dumps"] == [("skill_swap", ("packconfirm", "Cancel",
                                             "srep_menu", stem))
                             for stem in ("srep_swap13", "srep_swap12")]
    assert p.SKILL_REPLACE_REFUSED == {("Ryōshū", "1>3"), ("Ryōshū", "1>2")}
    assert p.SKILL_REPLACE_REMAINING["Ryōshū"] == {"1>3": 3, "1>2": 1}     # nothing spent


def test_a_grey_confirm_that_matches_is_still_a_refusal(menu):
    """It scores 0.899 against the 0.9 gate: a match on it is no swap."""
    menu.update(locked={"1>3", "1>2"}, looks_lit={"1>3"}, grey_matches=True)
    assert S.do_skill_replace() == 0
    assert not menu["up"] and ("Ryōshū", "1>3") in p.SKILL_REPLACE_REFUSED
    assert p.SKILL_REPLACE_REMAINING["Ryōshū"]["1>3"] == 3 and p.RUN_SKILL_REPLACES == 0


def test_a_menu_with_nothing_lit_tests_the_first_pick_only(menu):
    menu.update(dark=True, locked={"1>3"})
    assert S.do_skill_replace() == 0
    assert "srep_swap13" in menu["taps"] and "srep_swap12" not in menu["taps"]
    menu.update(_next_shop(600), locked=set(), made=[])
    p.SKILL_REPLACE_REFUSED = set()
    assert S.do_skill_replace() == 1 and menu["made"] == ["1>3"]    # a dim display


def test_an_unread_cost_writes_nothing_off(menu, monkeypatch):
    menu["locked"] = {"1>3"}
    p.SKILL_REPLACE_ORDER = {"Ryōshū": ["1>3"]}

    def unread(*_a, **_kw):
        raise RuntimeError("Infinite loop exited")
    monkeypatch.setattr(S, "_settled_cost", unread)
    assert S.do_skill_replace() == 0
    assert not p.SKILL_REPLACE_REFUSED and not menu["up"]


def test_the_cancel_spot_is_clicked_when_its_art_is_not_found(menu):
    menu.update(locked={"1>3", "1>2"}, looks_lit={"1>3"}, cancel_art=False)
    assert S.do_skill_replace() == 0
    assert menu["clicks"][-1] == S._SKILL_REPLACE_CANCEL and not menu["up"]


def test_the_cost_is_only_read_when_no_swap_was_made(menu):
    assert S.do_skill_replace() == 1 and menu["reads"] == 0
    menu.update(_next_shop(60))
    p.SKILL_REPLACE_ORDER = {"Ryōshū": ["1>3"]}
    assert S.do_skill_replace() == 0 and menu["reads"] == 1


def test_a_second_question_that_did_not_take_is_answered_again(menu):
    """It shows no prices any more: the swap is not looked for behind it."""
    menu["lost"] = 1
    assert S.do_skill_replace() == 1
    assert menu["taps"] == ["srep_swap13"] + ["packconfirm"] * 3 and menu["made"] == ["1>3"]


def test_a_swap_the_game_takes_is_left_as_it_was(menu):
    assert S.do_skill_replace() == 1
    assert "Cancel" not in menu["taps"] and not menu["dumps"]
    assert not p.SKILL_REPLACE_REFUSED
    assert p.SKILL_REPLACE_REMAINING["Ryōshū"]["1>3"] == 2


def test_the_squads_order_decides_which_sinner_goes_first(monkeypatch):
    monkeypatch.setattr(p, "SELECTED", ["HONGLU", "OUTIS", "RYOSHU", "FAUST"])
    names = {"Faust", "Ryōshū", "Outis", "Yi Sang", "Gregor"}
    assert S._swap_sinner_order(names) == ["Outis", "Ryōshū", "Faust",
                                           "Yi Sang", "Gregor"]


@pytest.mark.parametrize("ink, lit", [((0, 200, 253), True), ((0, 78, 100), False)])
def test_the_menus_arrow_tells_an_offered_swap_from_a_dimmed_one(monkeypatch, ink, lit):
    """The two yellows of a real menu: 253 on the one swap it offered, 100
    on the two it did not."""
    def shot(region):
        img = np.zeros((region[3], region[2], 3), np.uint8)
        cv2.fillPoly(img, [np.array([[8, 5], [32, 5], [20, 27]])], ink)
        return img
    monkeypatch.setattr(S, "screenshot", shot)
    assert [S._swap_lit(k) for k in ("1>2", "2>3", "1>3")] == [lit] * 3


@pytest.fixture
def params_kept():
    """execute_me sets a few dozen run settings on params; put them back."""
    saved = dict(vars(p))
    yield
    for name in [n for n in vars(p) if n not in saved]:
        delattr(p, name)
    for name, value in saved.items():
        setattr(p, name, value)


def test_every_run_gets_its_own_swap_counts(monkeypatch, params_kept):
    """The counts are for one run: each run of a Start, and a retry after
    a defeat (a new dungeon), gets them in full with nothing refused."""
    from types import SimpleNamespace
    from wbcore import bot
    repeats = {"Ryōshū": {"1>3": 2, "1>2": 1}}
    settings = {"bonus": False, "restart": False, "altf4": (False, False),
                "enkephalin": False, "skip": False, "buff": [0] * 10, "card": [],
                "wishmaking": False, "winrate": False, "infinity": False,
                "keywordless": {},
                "skill_replace": {"active": ["Ryōshū"],
                                  "order": {"Ryōshū": ["1>3", "1>2"]},
                                  "repeats": repeats}}
    seen = []
    won = iter([True, False, True])               # run 2 is lost once, then won

    def dungeon():
        seen.append((dict(p.SKILL_REPLACE_REMAINING["Ryōshū"]),
                     set(p.SKILL_REPLACE_REFUSED)))
        p.SKILL_REPLACE_REMAINING["Ryōshū"].update({"1>3": 0, "1>2": 0})
        p.SKILL_REPLACE_REFUSED.add(("Ryōshū", "1>3"))
        return next(won)

    quiet = lambda *_a, **_kw: None
    monkeypatch.setattr(bot, "main_loop", dungeon)
    for name in ("set_team", "finish_gift_scan", "late_gift_scan"):
        monkeypatch.setattr(bot, name, quiet)
    monkeypatch.setattr(bot, "envcheck", SimpleNamespace(run_start_check=quiet))
    monkeypatch.setattr(bot, "tele", SimpleNamespace(reset=quiet, phase=quiet,
                                                     run=quiet, run_result=quiet))
    monkeypatch.setattr(bot, "QMetaObject", SimpleNamespace(invokeMethod=quiet))
    monkeypatch.setattr(bot.gui, "set_window", quiet)
    monkeypatch.setattr(bot.gui, "_advised_window_size", None, raising=False)
    bot.execute_me(2, 0, 0, {0: {}}, settings, False, None, None)
    assert seen == [({"1>3": 2, "1>2": 1}, set())] * 3
    assert repeats == {"Ryōshū": {"1>3": 2, "1>2": 1}}     # the settings are not spent
