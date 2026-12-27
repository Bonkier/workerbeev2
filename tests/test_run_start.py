# SPDX-License-Identifier: GPL-3.0-or-later
"""The run start since the Mirror of Sisyphe update: the dungeon connects
before the team screen, the resume table lands on the matching step, and a
Start click that is not followed by the entry dialog is re-located instead
of re-clicked."""
import types

import numpy as np
import pytest

from wbcore import bot as B, lux as L
from wbcore.utils import doctor
from wbcore.utils import params as p
from wbcore.utils import utils as U


def _start_from(monkeypatch, key):
    """dungeon_start with `key` the one marker visible on the first scan;
    returns the action slice handed to chain_actions."""
    seen = []

    def button(name, *a, **k):
        return name == key and not seen
    monkeypatch.setattr(B, "now", types.SimpleNamespace(button=button))
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(B, "chain_actions", lambda _preset, actions: seen.append(list(actions)))
    assert B.dungeon_start() is True
    assert len(seen) == 1
    return seen[0]


def test_the_resume_table_lands_on_the_matching_step(monkeypatch):
    start = _start_from(monkeypatch, "Start")
    assert isinstance(start[2], U.Action) and start[2].key == "Start"
    assert start[2].retries == 0
    entry = _start_from(monkeypatch, "enterInvert")
    assert isinstance(entry[0], U.Action) and entry[0].ver == "connecting"
    assert entry[3] is B.select_team                  # connecting gone, team screen up
    assert _start_from(monkeypatch, "ConfirmTeam")[0] is B.select_team
    assert _start_from(monkeypatch, "enterBonus")[0] is B.select_grace
    confirm = _start_from(monkeypatch, "Confirm.0")[0]
    assert isinstance(confirm, U.Action) and confirm.key == "Confirm.0"
    assert _start_from(monkeypatch, "refuse")[1] is B.select_starting_gift
    assert len(_start_from(monkeypatch, "Confirm")) == 2  # leave the gift menu, wait out loading


def test_the_guide_over_the_team_page_is_closed_before_the_team_is_picked(monkeypatch):
    door = _start_from(monkeypatch, "enterInvert")[2]
    screens, clicks = ["door", "guide", "team"], []
    monkeypatch.setattr(U.time, "sleep", lambda s: None)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "ConfirmTeam" and screens[0] == "team"))
    monkeypatch.setattr(B, "close_guide", lambda: screens[0] == "guide" and bool(screens.pop(0)))
    monkeypatch.setattr(B, "win_click", lambda *xy, **k: clicks.append(xy) or screens.pop(0))
    clock = iter(range(9))
    monkeypatch.setattr(U.time, "time", lambda: next(clock))
    door()
    assert screens == ["team"] and clicks == [(700, 1010)]


def test_an_open_gift_menu_is_searched_from_where_it_is(monkeypatch):
    searched = []
    monkeypatch.setattr(B, "gift_search", lambda targets: searched.append(list(targets)) or 1)
    monkeypatch.setattr(p, "RUN_SCRIPT", "saikai_ryoshu")
    monkeypatch.setattr(p, "GIFT_SEARCH", ["Spiderweb Entangled in Red"])
    tail = _start_from(monkeypatch, "startGift")
    assert len(tail) == 2                                     # leave the menu, wait out loading
    assert searched == [["Spiderweb Entangled in Red"]]


def test_resume_waits_for_the_start_button_to_go(monkeypatch):
    waits = []
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "resume"))
    monkeypatch.setattr(B, "now", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(B, "wait_while_condition",
                        lambda cond, *a, **k: waits.append(k.get("timer")))
    assert B.dungeon_start() is True
    assert waits == [5]


def _preset(monkeypatch):
    checks = []

    class Cl:
        @staticmethod
        def check(path, **params):
            checks.append(params.get("click"))
            return True
    monkeypatch.setattr(U.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(U, "wait_while_condition", lambda *a, **k: False)   # never verifies
    return U.LocatePreset(cl=Cl, click=True), checks


def test_a_screen_still_coming_up_is_waited_for(monkeypatch):
    clock = {"t": 0.0}
    monkeypatch.setattr(B.time, "time", lambda: clock["t"])
    monkeypatch.setattr(B.time, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))
    frames = {"n": 0}

    def shot(region=None):
        frames["n"] += 1
        return np.full((region[3], region[2], 3), max(0, 200 - 40 * frames["n"]), np.uint8)
    monkeypatch.setattr(U, "screenshot", shot)
    region = B.REG["Start"]
    assert B.wait_still(region, timer=1.4)
    assert clock["t"] == pytest.approx(0.7)               # five looks fading, then three alike
    monkeypatch.setattr(U, "screenshot", lambda region=None: np.random.default_rng(
        int(clock["t"] * 100)).integers(0, 255, (region[3], region[2], 3), np.uint8))
    clock["t"] = 0.0
    assert not B.wait_still(region, timer=1.4)
    assert 1.4 <= clock["t"] <= 1.6                       # never still: its time and no longer


def test_the_search_switch_goes_off_once_a_search_took_nothing(monkeypatch):
    monkeypatch.setattr(p, "RUN_SCRIPT", "")
    monkeypatch.setattr(p, "GIFT_SEARCH", ["Blanket"])
    switched = []
    step = _start_from(monkeypatch, "refuse")[0]
    monkeypatch.setattr(B, "ensure_gift_search_on", lambda: switched.append("on"))
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(
        button=lambda name, *a, **k: switched.append(name)))
    monkeypatch.setattr(p, "GIFT_SEARCH_OVER", False)
    step()
    monkeypatch.setattr(p, "GIFT_SEARCH_OVER", True)
    step()
    assert switched == ["on", "giftSearch"]


def test_a_stop_for_good_is_said_with_its_picture(monkeypatch):
    said = []
    monkeypatch.setattr(B, "dungeon_start", lambda: False)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "refuse"))       # the start's screen, over and over
    for phase in ("pack", "move", "fight", "event", "grab_EGO", "confirm", "grab_card", "shop"):
        monkeypatch.setattr(B, phase, lambda *a, **k: False)
    monkeypatch.setattr(B, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    monkeypatch.setattr(B.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(B, "dump_template_diag", lambda *a, **k: None)
    monkeypatch.setattr(U, "LAST_DUMP", {"raw": "C:/x/diag_stuck_final.png"})
    for name, value in (("STUCK_FORFEIT", False), ("EXTREME", False), ("HARD", False),
                        ("ALTF4", False), ("APP", None), ("LVL", 1), ("MOVE_ANIMATION", False),
                        ("WARNING", said.append)):
        monkeypatch.setattr(p, name, value)
    with pytest.raises(B.StopExecution):
        B.main_loop()
    assert said == ["Trouble: gave_up"]
    assert doctor.TROUBLE["floor"] == 1
    assert doctor.TROUBLE["raw"].endswith("diag_stuck_final.png")


def test_a_start_click_without_its_dialog_is_not_reclicked(monkeypatch):
    preset, checks = _preset(monkeypatch)
    with pytest.raises(U.Missed, match="'enterInvert' did not come up after 1 click$"):
        preset.button("Start", ver="enterInvert", retries=0)
    assert checks == [True]                            # the one click, no retry
    del checks[:]
    with pytest.raises(U.Missed, match="after 1 click$"):
        U.Action("Start", ver="enterInvert", retries=0).execute(preset)
    assert checks == [True]


def test_the_default_still_reclicks_three_times(monkeypatch):
    preset, checks = _preset(monkeypatch)
    with pytest.raises(U.Missed, match="after 4 clicks"):
        preset.button("Start", ver="enterInvert")
    assert checks == [True] * 4



@pytest.mark.parametrize("key, missed, closes", [
    ("Drive", "MD", True), ("Drive", "Drive", False), ("MD", "Start", False)])
def test_a_window_over_the_lobby_is_closed(monkeypatch, key, missed, closes):
    """The first lobby of a day lies under the game's attendance window: the
    menu still reads, but its buttons take no click."""
    tries, pressed = [], []
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == key and len(tries) < 2))
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(B, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(B, "_diag_once", lambda *a, **k: None)
    monkeypatch.setattr(B, "_claim_earlier_reward", lambda: False)
    monkeypatch.setattr(B, "_gift_menu_up", lambda: False)
    monkeypatch.setattr(U.time, "sleep", lambda s: None)
    monkeypatch.setattr(U.gui, "press", pressed.append)

    def chain(_preset, _actions):
        tries.append(1)
        if len(tries) == 1:
            raise U.Missed(missed)
    monkeypatch.setattr(B, "chain_actions", chain)
    assert B.dungeon_start() is True
    assert len(tries) == 2 and pressed == (["esc"] if closes else [])


@pytest.mark.parametrize("missed, pressed", [("Lux", ["esc"]), ("Exp", [])])
def test_luxcavation_closes_that_window_too(monkeypatch, missed, pressed):
    keys = []
    monkeypatch.setattr(L, "now", types.SimpleNamespace(button=lambda name, *a, **k: name == "Drive"))
    monkeypatch.setattr(U.time, "sleep", lambda s: None)
    monkeypatch.setattr(U.gui, "press", keys.append)

    def execute(self, preset, ver=None):
        raise U.Missed(missed)
    monkeypatch.setattr(U.Action, "execute", execute)
    L.start_lux()
    assert keys == pressed


def test_a_failed_chain_leaves_a_report_of_the_screen(monkeypatch):
    seen, dumps = [], []

    def button(name, *a, **k):
        return name == "Confirm.0" and not seen
    monkeypatch.setattr(B, "now", types.SimpleNamespace(button=button))
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(B, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(B, "_diag_once", lambda tag, **kw: dumps.append((tag, kw)))

    def chain(_preset, actions):
        seen.append(list(actions))
        raise RuntimeError("Verification failed after 3 retries.")
    monkeypatch.setattr(B, "chain_actions", chain)
    assert B.dungeon_start() is True                      # the next scan finds nothing: entered
    assert dumps and dumps[0][0] == "start_Confirm_0"
    labels = [row[0] for row in dumps[0][1]["extra"]]
    assert "enterBonus" in labels and "Confirm.0" in labels
    assert "Verification failed" in dumps[0][1]["note"]
