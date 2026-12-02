# SPDX-License-Identifier: GPL-3.0-or-later
"""A skill swap the game refuses: its menu stays up with Confirm grey (a
Ryōshū 1>3 on some IDs). The bot keeps a picture, closes the menu with
Cancel instead of shopping on behind it, and leaves that swap alone for
the rest of the run."""
import logging

import pytest

from wbcore import shop as S
from wbcore.utils import params as p


@pytest.fixture
def menu(monkeypatch):
    """A Super Shop with one Ryōshū offer; clicks and taps are recorded,
    and Confirm stays grey while `refuse` is set."""
    state = {"up": False, "taps": [], "clicks": [], "dumps": [],
             "refuse": True, "grey_matches": False, "cancel_art": True}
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
        if name == "packconfirm":
            if state["refuse"]:
                return state["grey_matches"]
            if state["taps"].count("packconfirm") == 2:
                state["up"] = False                    # the second Confirm commits it
        return True

    monkeypatch.setattr(S, "_scan_active_sinner_offer", scan)
    monkeypatch.setattr(S, "_wait_for_skill_replace_menu", lambda **_kw: state["up"])
    monkeypatch.setattr(S.LocateGray, "check", lambda *_a, **_kw: state["up"])
    monkeypatch.setattr(S.LocateRGB, "check", lambda *_a, **_kw: False)
    monkeypatch.setattr(S, "win_click", click)
    monkeypatch.setattr(S, "tap_center", tap)
    monkeypatch.setattr(S, "dump_template_diag",
                        lambda tag, *names, **_kw: state["dumps"].append((tag, names)))
    monkeypatch.setattr(S.time, "sleep", lambda *_a: None)
    return state


def test_a_refused_swap_is_pictured_cancelled_and_not_tried_again(menu, caplog):
    with caplog.at_level(logging.WARNING):
        assert S.do_skill_replace() == 0
    assert not menu["up"]                              # closed, not shopped behind
    assert menu["taps"].count("Cancel") == 1
    assert menu["dumps"] == [("skill_swap", ("packconfirm", "Cancel",
                                             "srep_menu", "srep_swap13"))]
    assert p.SKILL_REPLACE_REFUSED == {("Ryōshū", "1>3")}
    assert p.SKILL_REPLACE_REMAINING["Ryōshū"]["1>3"] == 3     # nothing spent
    assert "Confirm stays grey for Ryōshū 1>3" in caplog.text
    # The next shop of the run takes the next swap on the list.
    assert S._pick_swap_with_quota("Ryōshū") == "1>2"
    p.SKILL_REPLACE_REFUSED.add(("Ryōshū", "1>2"))
    assert S._pick_swap_with_quota("Ryōshū") is None


def test_a_grey_confirm_that_matches_is_still_a_refusal(menu):
    """It scores 0.899 against the 0.9 gate: a match on it is no swap."""
    menu["grey_matches"] = True
    assert S.do_skill_replace() == 0
    assert not menu["up"] and p.SKILL_REPLACE_REFUSED == {("Ryōshū", "1>3")}
    assert p.SKILL_REPLACE_REMAINING["Ryōshū"]["1>3"] == 3 and p.RUN_SKILL_REPLACES == 0


def test_the_cancel_spot_is_clicked_when_its_art_is_not_found(menu):
    menu["cancel_art"] = False
    assert S.do_skill_replace() == 0
    assert menu["clicks"][-1] == S._SKILL_REPLACE_CANCEL and not menu["up"]


def test_a_swap_the_game_takes_is_left_as_it_was(menu):
    menu["refuse"] = False
    assert S.do_skill_replace() == 1
    assert "Cancel" not in menu["taps"] and not menu["dumps"]
    assert not p.SKILL_REPLACE_REFUSED
    assert p.SKILL_REPLACE_REMAINING["Ryōshū"]["1>3"] == 2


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
