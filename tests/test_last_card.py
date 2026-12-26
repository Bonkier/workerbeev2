# SPDX-License-Identifier: GPL-3.0-or-later
"""Card after floor 5: a run that is Hard on every floor goes past the game's
question for one more reward card and gives floor 6 up. It still counts as
finished and pays in full."""
import types

import pytest

from gui_v2 import run_config as RC
from gui_v2 import run_summary as RS
from tests.test_bank_last_run import _SHOWS, game, params_kept     # noqa: F401 (fixtures)
from tests.test_forfeit_floor import floor                         # noqa: F401 (fixture)
from wbcore import bot as B
from wbcore import forfeit as F
from wbcore import grab as G
from wbcore import pack as P
from wbcore.utils import params as p

YES, NO = (1117, 700), (815, 700)


@pytest.fixture
def run(monkeypatch):
    for name, value in (("LAST_CARD", True), ("PAST_FLOOR_5", False), ("EXTREME", False),
                        ("HARD", True), ("HARD_TARGET", True), ("HARD_FROM_FLOOR", 1),
                        ("FORFEITED", 0), ("FORFEIT_FLOORS", set()), ("LVL", 5),
                        ("RUN_BATTLES_LOST", 0), ("STUCK_FORFEIT", False),
                        ("MOVE_ANIMATION", False), ("BANK_RUN", False)):
        monkeypatch.setattr(p, name, value)
    return p


@pytest.mark.parametrize("changed, goes_on", [
    ({}, True),
    ({"LAST_CARD": False}, False),
    ({"HARD_FROM_FLOOR": 2}, False),            # the game only asks an all-Hard run
    ({"HARD_TARGET": False}, False),
    ({"LAST_CARD": False, "EXTREME": True}, True),
])
def test_the_game_s_switch_is_only_turned_on_for_a_run_it_asks(run, monkeypatch, changed, goes_on):
    for name, value in changed.items():
        monkeypatch.setattr(p, name, value)
    assert B._goes_past_floor_5() is goes_on


@pytest.fixture
def walk(run, monkeypatch):
    """main_loop() from the question on, against what the game shows then."""
    it = types.SimpleNamespace(at="question", clicks=[], ended=[], after="victory")
    shows = {"question": ("suicide", "Confirm.0"), "victory": ("victory",),
             "defeat": ("defeat",), "floor 6": ("PackMenu",)}

    def click(*xy, **_k):
        it.clicks.append(xy)
        it.at = "floor 6" if xy == YES else "victory"

    def pack():
        if it.at != "floor 6":
            return False
        assert F.forfeit_due(6)
        p.FORFEITED, p.LVL, it.at = 6, 6, it.after
        return True
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name in shows[it.at]))
    monkeypatch.setattr(B, "win_click", click)
    monkeypatch.setattr(B, "pack", pack)
    monkeypatch.setattr(B, "dungeon_start", lambda: it.ended.append("start"))
    monkeypatch.setattr(B, "dungeon_end", lambda: it.ended.append("claimed"))
    monkeypatch.setattr(B, "dungeon_fail", lambda: it.ended.append("lost"))
    monkeypatch.setattr(B, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(B, "connection", lambda: None)
    monkeypatch.setattr(B.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    for name in ("move", "fight", "event", "grab_EGO", "confirm", "grab_card", "shop",
                 "get_adversity"):
        monkeypatch.setattr(B, name, lambda: False)
    return it


@pytest.mark.parametrize("after", ["victory", "defeat"])
def test_floor_6_is_given_up_and_the_run_is_a_finished_one(walk, after):
    walk.after = after                          # the game calls it a victory
    assert B.main_loop() is True
    assert walk.clicks == [YES] and walk.ended == ["start", "claimed"]
    assert p.PAST_FLOOR_5 and (p.FORFEITED, p.LVL, p.RUN_BATTLES_LOST) == (0, 5, 0)


def test_without_the_switch_the_run_ends_at_the_question(walk, monkeypatch):
    monkeypatch.setattr(p, "LAST_CARD", False)
    assert B.main_loop() is True
    assert walk.clicks == [NO] and walk.ended == ["start", "claimed"] and not p.PAST_FLOOR_5


def test_a_question_that_comes_up_late_isn_t_taken_for_the_start(walk, monkeypatch):
    """Its Confirm reads like one of the start's, and a step can end on it."""
    looks = []
    seen = B.now.button

    def late(name, *a, **k):
        if name == "suicide" and walk.at == "question":
            looks.append(name)
            return len(looks) > 1
        return seen(name, *a, **k)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(button=late))
    assert B.main_loop() is True
    assert walk.clicks == [YES] and walk.ended == ["start", "claimed"]


def test_a_run_lost_before_the_question_is_still_lost(walk):
    walk.at = "defeat"
    assert B.main_loop() is False
    assert walk.ended == ["start", "lost"] and p.RUN_BATTLES_LOST == 1


@pytest.mark.parametrize("bank", [False, True])
def test_the_reward_is_claimed_from_a_defeat_screen_too(game, bank):
    g = game("defeat", bank=bank)
    B.dungeon_end()
    assert g.at == "lobby" and g.claimed == (not bank) and "GiveUp" not in g.clicks
    assert ("ToWindow" in g.clicks) is bank


def test_the_pack_screen_of_floor_6_is_left_at_once(floor, run, monkeypatch):
    """The game writes no 6 there, and nothing is refreshed or searched."""
    monkeypatch.setattr(p, "PAST_FLOOR_5", True)
    monkeypatch.setattr(P, "_read_floor_number", lambda prev: 2)
    assert P.pack() is True
    assert floor == ["forfeit"] and p.LVL == 6


def test_it_is_given_up_once(run, monkeypatch):
    assert not F.forfeit_due(6)
    monkeypatch.setattr(p, "PAST_FLOOR_5", True)
    assert F.forfeit_due(6)
    monkeypatch.setattr(p, "FORFEITED", 6)
    assert not F.forfeit_due(6)


@pytest.mark.parametrize("offer, taken", [((0, 3, 4), 4), ((0, 1, 2), 1), ((0, 2, 3), 3), ((0, 2), 0)])
def test_only_starlight_is_worth_a_look_there(run, monkeypatch, caplog, offer, taken):
    """Whatever the run's own order says: nothing else is of use any more."""
    left, got = list(offer), []
    monkeypatch.setattr(p, "CARD", [0, 2, 3, 1, 4])
    monkeypatch.setattr(p, "PAST_FLOOR_5", True)
    monkeypatch.setattr(G, "now", types.SimpleNamespace(
        button=lambda name, *a: name == "encounterreward" or name[4:] in map(str, left)))
    monkeypatch.setattr(G, "now_click", types.SimpleNamespace(button=lambda *a: False))
    monkeypatch.setattr(G, "win_moveTo", lambda *a: None)
    monkeypatch.setattr(G, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(G, "wait_still", lambda *a, **k: True)
    monkeypatch.setattr(G, "get_card", got.append)
    with caplog.at_level("INFO"):
        assert G.grab_card() is True
    assert got == ["card%d" % taken]
    assert ("no starlight" in caplog.text) is (taken != 4)
    monkeypatch.setattr(p, "PAST_FLOOR_5", False)
    assert G.grab_card() is True and got[1] == "card0"          # the run's own order


def test_each_run_starts_without_it(params_kept, monkeypatch):
    seen = []

    def loop():
        seen.append((p.LAST_CARD, p.PAST_FLOOR_5))
        p.PAST_FLOOR_5 = True                   # what such a run leaves behind
        return True
    monkeypatch.setattr(B, "main_loop", loop)
    for name in ("set_team", "check_enkephalin", "finish_gift_scan",
                 "late_gift_scan", "snapshot_runwide"):
        monkeypatch.setattr(B, name, lambda *a, **k: None)
    monkeypatch.setattr(B.gui, "set_window", lambda: None)
    monkeypatch.setattr(B.envcheck, "run_start_check", lambda: None)
    monkeypatch.setattr(B.tele, "run_result", lambda *a, **k: None)
    monkeypatch.setattr(B.QMetaObject, "invokeMethod", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(p, "TEAM", ["RUPTURE"])
    for on in (True, False):
        settings = RC.build_settings({"behaviour": {"last_card": on}})
        assert settings["last_card"] is on
        B.execute_me(2, 0, 0, {0: {"sinners": [1]}}, settings, True, object(), None)
    assert seen == [(True, False), (True, False), (False, False), (False, False)]
    assert RC.build_settings({"behaviour": {}})["last_card"] is False


@pytest.mark.parametrize("md, listed", [
    ({"difficulty": "Hard"}, True),
    ({"difficulty": "Normal"}, False),
    ({"difficulty": "Normal", "hard_from_floor": 3}, False),
    ({"custom_run": True, "custom_strategy": "Hard Mao"}, True),
    ({"custom_run": True, "custom_strategy": "SAIKAI [Ryoshu]"}, False),
])
def test_the_run_sheet_names_it_where_it_counts(md, listed):
    md = {**md, "behaviour": {"last_card": True}, "run_count": 3}
    rows = dict(sum((rows for _cap, rows in RS.md_summary(md)), []))
    assert ("Card after floor 5" in rows["Switched on"]) is listed, rows["Difficulty"]
