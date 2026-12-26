# SPDX-License-Identifier: GPL-3.0-or-later
"""The Hard Mao custom run: its fights, its pick on the gift reward screen,
its shops, and what the run builder, the preset, the page and the Settings
card make of it. The screens are drawn or stubbed."""
import logging
import os
import types

import cv2
import numpy as np
import pytest

pytest.importorskip("PySide6")

from gui_v2 import run_config as RC
from gui_v2 import run_summary as RS
from tests.test_basic_view import page, store  # noqa: F401  (fixtures)
from tests.test_hollow import screen  # noqa: F401
from wbcore import battle, shop as S
from wbcore import grab as G
from wbcore import mao as M
from wbcore.utils import params as p
from wbcore.utils import utils as U

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEAM = ["Hong Lu", "Outis", "Meursault", "Ryōshū", "Faust", "Sinclair", "Heathcliff"]
MAO = ("Faust", "Outis", "Ryōshū")
PACKS = {1: "Flat-broke gamblers", 2: "Hell's Chicken", 3: "S.E.A.",
         4: "Hatred and Despair", 5: "Line 2"}


def _rows(sections):
    return {label: value for _cap, rows in sections for label, value in rows}


def _hsv(h, s, v):
    return tuple(int(c) for c in cv2.cvtColor(np.uint8([[[h, s, v]]]), cv2.COLOR_HSV2BGR)[0, 0])


def test_every_template_ships_and_is_in_the_table():
    for name in ("mao_faust", "mao_lasso", "mao_lasso_tile", "mao_lasso_name"):
        assert os.path.isfile(os.path.join(ROOT, "ImageAssets", "UI", "mao", name + ".png"))
        assert cv2.imread(U.PTH[name]) is not None, name


# --- the fights --------------------------------------------------------------

@pytest.mark.parametrize("floor, node, by_hand", [
    (1, "Normal", True), (1, "Boss", True),
    (2, "Normal", True), (2, "", True), (2, "Boss", False),
    (3, "Risky", True), (3, "Boss", False),
    (4, "Normal", False), (5, "Boss", False)])
def test_floors_1_to_3_are_chained_but_for_the_bosses_of_2_and_3(monkeypatch, floor, node, by_hand):
    monkeypatch.setattr(p, "LVL", floor)
    monkeypatch.setattr(p, "NODE_KIND", node)
    assert M.chains_by_hand() is by_hand


@pytest.fixture
def turn(monkeypatch):
    """A win rate turn with its steps recorded, at the floor 2 boss."""
    log = {"calls": [], "ready": 787, "aimed": True, "lit": None, "by hand": True}
    call = log["calls"].append
    monkeypatch.setattr(M, "_lasso_ready", lambda: call("lasso") or log["ready"])
    monkeypatch.setattr(M, "_aim_lasso", lambda column: call("aim") or log["aimed"])
    monkeypatch.setattr(M, "_lasso_tile", lambda timeout: log["lit"])
    monkeypatch.setattr(M, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(M, "execute_and_hold", lambda: call("hold"))
    monkeypatch.setattr(M, "_set_win_rate", lambda: call("win rate"))
    monkeypatch.setattr(M.aim, "everybody_on_the_boss", lambda parts: call(
        "by hand" if not parts else "the signpost by hand") or log["by hand"])
    monkeypatch.setattr(M, "gui", types.SimpleNamespace(press=lambda key, *a: call(key)))
    monkeypatch.setattr(M, "time", types.SimpleNamespace(sleep=lambda s: None))
    for name, value in (("LVL", 2), ("NODE_KIND", "Boss"), ("FLOOR_PACK", "HellsChicken"),
                        ("SKIP_EGO_BATTLE", False), ("MAO_TURN", 9), ("MAO_LASSO_OVER", True)):
        monkeypatch.setattr(p, name, value)
    M.begin_battle()
    return log


PLAIN = ["win rate", "hold"]


def test_the_chicken_boss_opens_with_lasso_once(turn):
    M.win_rate_turn(False)
    assert turn["calls"] == ["lasso", "aim", "hold"]
    del turn["calls"][:]
    M.win_rate_turn(False)
    assert turn["calls"] == PLAIN
    del turn["calls"][:]
    M.begin_battle()                                  # retried after a defeat
    M.win_rate_turn(False)
    assert turn["calls"] == ["lasso", "aim", "hold"]


def test_a_lasso_that_would_not_go_gets_turn_2_and_no_more(turn):
    turn["ready"] = None
    for expected in (["lasso"] + PLAIN, ["lasso"] + PLAIN, PLAIN):
        del turn["calls"][:]
        M.win_rate_turn(False)
        assert turn["calls"] == expected
    turn.update(ready=787, aimed=False)
    M.begin_battle()
    del turn["calls"][:]
    M.win_rate_turn(False)
    assert turn["calls"] == ["lasso", "aim"] + PLAIN


def test_a_lasso_win_rate_throws_by_itself_is_the_only_one(turn):
    turn.update(aimed=False, lit=(796, 859))
    M.win_rate_turn(False)
    assert turn["calls"] == ["lasso", "aim", "win rate", "hold"]
    del turn["calls"][:]
    M.win_rate_turn(False)
    assert turn["calls"] == PLAIN


@pytest.mark.parametrize("changes, focused, due", [
    ({}, False, True),
    ({"SKIP_EGO_BATTLE": True}, False, False),
    ({"FLOOR_PACK": "SEA"}, False, False),
    ({"FLOOR_PACK": ""}, False, True),                # the pack was not read: floor 2 it is
    ({"FLOOR_PACK": "", "LVL": 3}, False, False),
    ({"NODE_KIND": "Normal"}, True, False),
    ({"NODE_KIND": ""}, True, True),                  # the node was not read: a focused fight
    ({"NODE_KIND": ""}, False, False)])
def test_when_lasso_is_thrown(turn, monkeypatch, changes, focused, due):
    for name, value in changes.items():
        monkeypatch.setattr(p, name, value)
    M.win_rate_turn(focused)
    assert turn["calls"] == (["lasso", "aim", "hold"] if due else PLAIN)


def test_the_knights_second_turn_is_aimed_by_hand(turn, monkeypatch):
    monkeypatch.setattr(p, "LVL", 4)
    monkeypatch.setattr(p, "FLOOR_PACK", "HatredandDespair")
    for expected in (PLAIN, ["win rate", "by hand", "hold"], PLAIN):
        del turn["calls"][:]
        M.win_rate_turn(True)
        assert turn["calls"] == expected
    M.begin_battle()                                  # retried after a defeat
    turn["by hand"] = False                           # no slot found, or START did not show
    M.win_rate_turn(True)
    del turn["calls"][:]
    M.win_rate_turn(True)
    assert turn["calls"] == ["win rate", "by hand", "win rate", "hold"]
    for node, pack in (("Normal", "HatredandDespair"), ("Boss", "TobeCleaved"), ("Boss", "")):
        monkeypatch.setattr(p, "NODE_KIND", node)
        monkeypatch.setattr(p, "FLOOR_PACK", pack)
        monkeypatch.setattr(p, "MAO_TURN", 1)
        del turn["calls"][:]
        M.win_rate_turn(True)
        assert turn["calls"] == PLAIN


def test_the_roses_second_turn_goes_to_the_signpost(turn, monkeypatch):
    monkeypatch.setattr(p, "LVL", 5)
    monkeypatch.setattr(p, "FLOOR_PACK", "Line2")
    for expected in (PLAIN, ["win rate", "the signpost by hand", "hold"], PLAIN):
        del turn["calls"][:]
        M.win_rate_turn(True)
        assert turn["calls"] == expected


def test_win_rate_is_not_switched_off_again(monkeypatch):
    asked, on = [], {"winrate_on": True, "damage_on": False}
    monkeypatch.setattr(M, "now", types.SimpleNamespace(button=lambda name, *a, **k: on[name]))
    monkeypatch.setattr(M, "choose_by", asked.append)
    monkeypatch.setattr(p, "BOSS_DAMAGE_FLOORS", set())
    M._set_win_rate()
    assert asked == []
    on["winrate_on"] = False
    M._set_win_rate()
    assert asked == ["winrate_on"]


@pytest.mark.parametrize("floor, node, floors, sign", [
    (4, "Boss", {3, 4, 5}, "damage_on"), (4, "Normal", {3, 4, 5}, "winrate_on"),
    (2, "Boss", {3, 4, 5}, "winrate_on"), (4, "", {3, 4, 5}, "winrate_on"),
    (4, "Boss", set(), "winrate_on")])
def test_the_bosses_that_are_fought_by_damage_rate(monkeypatch, floor, node, floors, sign):
    asked = []
    monkeypatch.setattr(M, "now", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(M, "choose_by", asked.append)
    for name, value in (("LVL", floor), ("NODE_KIND", node), ("BOSS_DAMAGE_FLOORS", floors)):
        monkeypatch.setattr(p, name, value)
    M._set_win_rate()
    assert asked == [sign]


def test_a_menu_without_the_card_ends_it_for_the_battle(monkeypatch):
    pressed, answer = [], {}
    monkeypatch.setattr(M, "_set_win_rate", lambda: pressed.append("p"))
    monkeypatch.setattr(M, "_choose_lasso", lambda: answer["column"])
    for column, ready, over, presses in ((787, 787, False, 1),     # chosen
                                         (0, None, False, 0),      # would not take: turn 2
                                         (None, None, True, 0)):   # not equipped
        monkeypatch.setattr(p, "MAO_LASSO_OVER", False)
        del pressed[:]
        answer["column"] = column
        assert M._lasso_ready() == ready
        assert p.MAO_LASSO_OVER is over and len(pressed) == presses


def test_faust_is_the_sinner_whose_menu_has_the_card(monkeypatch):
    monkeypatch.setattr(M, "LocateRGB", types.SimpleNamespace(locate=lambda *a, **k: None))
    monkeypatch.setattr(M, "_badge_columns", lambda: [545, 666, 787])
    monkeypatch.setattr(M, "_hold_badge", lambda x: "plate" if x == 666 else None)
    monkeypatch.setattr(M, "_choose_card", lambda plate: True)
    assert M._choose_lasso() == 666
    monkeypatch.setattr(M, "_choose_card", lambda plate: False)
    assert M._choose_lasso() == 0
    monkeypatch.setattr(M, "_hold_badge", lambda x: None)
    assert M._choose_lasso() is None


@pytest.fixture
def mao_screen(screen, monkeypatch):
    """A drawn frame the run's own reads capture from."""
    from wbcore import hollow as H
    monkeypatch.setattr(M, "gui", U.gui)
    assert M._frame is H._frame
    return screen


def test_the_badges_are_found_by_their_orange_frames(mao_screen):
    for x in (590, 712, 1200):
        cv2.rectangle(mao_screen.canvas, (x - 40, 950), (x + 40, 1040), _hsv(12, 230, 240), 9)
    assert M._badge_columns() == pytest.approx([590, 712, 1200], abs=4)


def test_a_chosen_card_is_told_by_its_yellow_border(mao_screen):
    plate = (700, 480, 100, 30)
    assert M._card_chosen(plate) is False
    cx, cy = 750, 495
    cv2.rectangle(mao_screen.canvas, (cx - 146, cy - 330), (cx + 183, cy + 241), _hsv(20, 255, 250), 6)
    assert M._card_chosen(plate) is True
    mao_screen.canvas[200:1000, 890:960] = 30                          # one side covered
    assert M._card_chosen(plate) is False


def _slot(canvas, x, y, size=72):
    ring = M._slot_template(size) > 127
    canvas[y - size // 2:y - size // 2 + size,
           x - size // 2:x - size // 2 + size][ring] = _hsv(4, 180, 160)


def _clock(monkeypatch):
    """Time that passes only in the module's own sleeps."""
    clock = {"t": 0.0}
    monkeypatch.setattr(M, "time", types.SimpleNamespace(
        time=lambda: clock["t"], sleep=lambda s: clock.update(t=clock["t"] + s)))
    return clock


def test_lasso_is_aimed_at_the_middle_slot_of_the_big_chicken(mao_screen, monkeypatch):
    for x, y in ((1150, 411), (1248, 411), (1346, 411),          # the boss, on the right
                 (700, 420), (870, 520), (960, 300)):            # chicks, one slot each
        _slot(mao_screen.canvas, x, y)
    slots = M._slot_frames()
    assert len(slots) == 6
    row = M._boss_slots(slots)
    assert [round(x / 10) for x, _y in row] == [115, 125, 135]
    _clock(monkeypatch)
    targets = M._boss_targets()
    assert targets[0][0] == pytest.approx(1248, abs=4) and targets[0][1] == pytest.approx(411, abs=4)
    assert len(targets) == 4 and targets[-1] == M._BIG_CHICKEN    # a fixed point last
    # Two rows as long as each other: the one further right.
    assert M._boss_slots([(500, 400), (600, 400), (1200, 400), (1300, 400)])[0][0] == 1200


def test_the_boss_is_read_once_the_camera_has_stopped(monkeypatch):
    clock = _clock(monkeypatch)
    still = [(1169, 425), (1256, 425), (1343, 425)]

    def moving_in():
        off = max(0, int(40 * (1.5 - clock["t"])))
        return [(x + off, y - off) for x, y in still]
    monkeypatch.setattr(M, "_slot_frames", moving_in)
    assert M._boss_targets()[0] == (1256, 425) and clock["t"] >= M._AIM_SETTLE
    # Two looks agree before the camera has begun to move: not enough.
    clock["t"] = 0.0
    monkeypatch.setattr(M, "_slot_frames",
                        lambda: still if clock["t"] >= 1 else [(x + 300, 288) for x, _y in still])
    assert M._boss_targets()[0] == (1256, 425)


@pytest.fixture
def chicken(monkeypatch):
    """The boss as the aim meets it: the pointer, the card lit in Faust's
    column at x 787, whether a skill is being aimed, and the slot Lasso is
    `on`: a click there takes it off again. `named`: the slot in the plain
    view whose clash panel names Lasso."""
    game = types.SimpleNamespace(lit="top", on=None, aiming=False, at=(0, 0), clicks=[], pictures=[],
                                 refuses=(), answers=True, lights=True, stuck=False, read_from=[],
                                 named=None, moves=[])

    def move(point, **_kw):
        game.at = tuple(point)
        game.moves.append(game.at)

    def click(point=None, **_kw):
        game.at = tuple(point or game.at)
        game.clicks.append(game.at)
        if game.aiming:
            game.aiming = game.stuck
            took = not game.stuck and game.at not in game.refuses and game.at != game.on
            game.lit, game.on = ("lasso", game.at) if took else (None, None)
        elif game.answers:
            game.aiming, game.lit = True, None

    def tile(timeout=0):
        pointed = game.lights and game.at[1] in M._EGO_SLOT_YS
        return (796, 859) if pointed or game.lit != "top" else None
    seen = types.SimpleNamespace(button=lambda name, **k: not game.aiming)
    _clock(monkeypatch)
    for name, value in (("win_moveTo", move), ("win_click", click), ("_lasso_tile", tile), ("now", seen),
                        ("loc", seen), ("wait_while_condition", lambda still, **k: not still()),
                        ("_slot_frames", lambda: [(1160, 420), (1450, 288), (1523, 288), (1595, 287)]),
                        ("LocateGray", types.SimpleNamespace(check=lambda *a, **k: game.at == game.named)),
                        ("_boss_targets", lambda: [(1256, 425), (1169, 425), (1343, 425)]),
                        ("_start_shown", lambda wait: game.read_from.append(game.at) or game.lit is not None),
                        ("_drop_lasso", lambda: game.clicks.append("dropped")),
                        ("dump_template_diag", lambda tag, *a, **k: game.pictures.append(tag))):
        monkeypatch.setattr(M, name, value)
    return game


def test_faust_s_bottom_slot_is_clicked_when_win_rate_took_the_skill_above(chicken):
    assert M._aim_lasso(787) is True
    assert chicken.clicks == [(794, 885), (1256, 425)] and not chicken.pictures
    assert chicken.read_from == [M._PARK]             # the boss's info box covers START


def test_lasso_taken_by_win_rate_goes_to_another_slot_than_its_own(chicken):
    chicken.lit, chicken.on = "lasso", (1256, 425)    # win rate has put it on the middle slot
    assert M._aim_lasso(787) is True
    assert chicken.clicks == [(796, 859), (1169, 425)] and not chicken.pictures
    # That one refused as well: the third, and the middle one only then.
    chicken.lit, chicken.on, chicken.refuses = "lasso", (1256, 425), ((1169, 425), (1343, 425))
    del chicken.clicks[:]
    assert M._aim_lasso(787) is True
    assert chicken.clicks[1::2] == [(1169, 425), (1343, 425), (1256, 425)]


@pytest.mark.parametrize("named, looks", [((1523, 288), 1), ((1450, 288), 2), ((1595, 287), 3)])
def test_a_lasso_that_is_on_the_boss_already_is_left_there(chicken, named, looks):
    chicken.lit, chicken.named = "lasso", named
    assert M._aim_lasso(787) is True and chicken.clicks == []
    assert len(chicken.moves) == looks + 1 and chicken.moves[-1] == M._PARK
    # Faust's Lasso not lit: win rate did not take it, so nothing to look for.
    chicken.lit, chicken.on = "top", None
    del chicken.moves[:]
    assert M._aim_lasso(787) is True and named not in chicken.moves


def test_a_lasso_on_a_chick_is_aimed_at_the_boss(chicken, monkeypatch):
    chicken.lit = "lasso"
    assert M._aim_lasso(787) is True and chicken.clicks == [(796, 859), (1169, 425)]
    monkeypatch.setattr(M, "_slot_frames", lambda: [(1160, 420)])         # the boss does not read
    chicken.lit, chicken.named = "lasso", (1160, 420)
    assert M._on_the_boss() is False


@pytest.mark.parametrize("badge, slot", [(545, 566), (787, 794), (909, 909), (1273, 1252)])
def test_the_bottom_slot_is_clicked_in_every_column(chicken, badge, slot):
    chicken.lights = False                            # nothing lit there: clicked all the same
    assert M._aim_lasso(badge) is True
    assert chicken.clicks[0] == (slot, 885) and chicken.pictures == ["mao_lasso"]


def test_nothing_is_pointed_at_on_a_phone(chicken, monkeypatch):
    monkeypatch.setattr(p, "LIMBUS_NAME", "BlueStacks App Player")
    chicken.lights = False                            # a touch screen lights nothing up
    assert M._aim_lasso(787) is True and not chicken.pictures
    assert chicken.clicks == [(794, 885), (1256, 425)] and (794, 885) not in chicken.moves
    # Win rate took Lasso by itself: where it goes cannot be asked, so it is aimed anew.
    chicken.lit, chicken.on, chicken.named = "lasso", (1256, 425), (1256, 425)
    del chicken.clicks[:]
    assert M._aim_lasso(787) is True
    assert chicken.clicks == [(796, 859), (1169, 425)] and not chicken.pictures


def test_an_aim_the_game_drops_is_made_again_on_another_slot(chicken):
    chicken.refuses = ((1256, 425),)
    assert M._aim_lasso(787) is True and not chicken.pictures
    assert chicken.clicks == [(794, 885), (1256, 425), (796, 859), (1169, 425)]
    chicken.refuses = ((1256, 425), (1169, 425), (1343, 425))
    chicken.lit = "top"
    del chicken.clicks[:]
    assert M._aim_lasso(787) is False and chicken.pictures == ["mao_lasso"]
    assert chicken.clicks[1::2] == [(1256, 425), (1169, 425), (1343, 425)]


def test_a_lasso_that_cannot_be_aimed_is_let_go(chicken):
    chicken.stuck = True                              # the aiming view stays open
    assert M._aim_lasso(787) is False
    assert chicken.clicks[1:] == [(1256, 425), (1169, 425), (1343, 425), "dropped"]
    chicken.aiming, chicken.answers = False, False    # the card is never picked up
    chicken.lit = "top"
    del chicken.clicks[:]
    assert M._aim_lasso(787) is False
    assert chicken.clicks == [(794, 885)] * 2 and chicken.pictures == ["mao_lasso"]


@pytest.fixture
def one_turn(monkeypatch):
    """battle.fight on a screen that shows the skill chain once and then
    whatever comes after the turn."""
    state = {"turns": [], "after": ["Move"], "shown": None}

    def played(kind):
        state["turns"].append(kind)
        state["shown"] = state["after"].pop(0)

    def button(name, *a, **k):
        if name == "RetryStage" and state["shown"] == "RetryStage":
            state["shown"] = None                      # asked once, answered below
            return True
        return name == "pause" and not state["turns"] or name == state["shown"]
    monkeypatch.setattr(battle, "now", types.SimpleNamespace(button=button))
    monkeypatch.setattr(battle, "now_rgb", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(battle, "loc", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "winrate"))
    monkeypatch.setattr(battle.LocateEdges, "try_locate", lambda *a, **k: (100, 800, 40, 40))
    monkeypatch.setattr(battle, "screenshot", lambda region=None: np.zeros((10, 900, 3), np.uint8))
    monkeypatch.setattr(battle, "is_ego", lambda: None)
    monkeypatch.setattr(battle, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(battle, "loading_halt", lambda: None)
    monkeypatch.setattr(battle, "chain", lambda *a, **k: played("chain"))
    monkeypatch.setattr(battle, "hold_through_turn", lambda: None)
    monkeypatch.setattr(battle, "gui", types.SimpleNamespace(
        center=lambda box: (box[0], box[1]), press=lambda *a: None,
        ImageNotFoundException=battle.gui.ImageNotFoundException,
        getActiveWindowTitle=lambda: p.LIMBUS_NAME))
    monkeypatch.setattr(battle.time, "sleep", lambda s: None)
    monkeypatch.setattr(M, "win_rate_turn", lambda focused: played("win rate") or setattr(
        p, "MAO_TURN", p.MAO_TURN + 1))
    for name, value in (("RUN_SCRIPT", "mao"), ("WINRATE", False), ("LVL", 1), ("NODE_KIND", "Normal"),
                        ("MAO_TURN", 5), ("MAO_LASSO_OVER", True), ("RUN_BATTLES_WON", 0),
                        ("RUN_BATTLES_LOST", 0)):
        monkeypatch.setattr(p, name, value)
    return state


def test_the_fight_loop_chains_or_wins_by_rate_as_the_run_says(one_turn, monkeypatch):
    assert battle.fight() is True
    assert one_turn["turns"] == ["chain"]
    for floor, node in ((2, "Boss"), (4, "Normal")):
        one_turn.update(turns=[], after=["Move"], shown=None)
        monkeypatch.setattr(p, "LVL", floor)
        monkeypatch.setattr(p, "NODE_KIND", node)
        assert battle.fight() is True
        assert one_turn["turns"] == ["win rate"], floor


def test_a_turn_of_an_ordinary_run_is_held_as_well(one_turn, monkeypatch):
    for name, value in (("RUN_SCRIPT", ""), ("WINRATE", True), ("SKIP_EGO_BATTLE", True)):
        monkeypatch.setattr(p, name, value)
    monkeypatch.setattr(battle, "hold_through_turn",
                        lambda: one_turn["turns"].append("held") or one_turn.update(shown="Move"))
    assert battle.fight() is True
    assert one_turn["turns"] == ["held"]


def test_a_retried_boss_starts_from_turn_one(one_turn, monkeypatch):
    monkeypatch.setattr(p, "LVL", 2)
    monkeypatch.setattr(p, "NODE_KIND", "Boss")
    one_turn["after"] = ["RetryStage", "Move"]
    seen = []
    begin = M.begin_battle
    monkeypatch.setattr(M, "begin_battle", lambda: seen.append(p.MAO_TURN) or begin())
    assert battle.fight() is True
    assert one_turn["turns"] == ["win rate"] * 2
    assert seen == [5, 1] and p.MAO_TURN == 1


# --- the gift rewards ----------------------------------------------------------

def test_what_a_trial_adds_to_max_hp():
    assert M.trial_hp("Headstrong", 0, 1) == 0 and M.trial_hp("DefenseLevelUp", 2, 5) == 0
    assert M.trial_hp("Resilient", 1, 1) == 2.5 and M.trial_hp("Growth", 1, 1) == 5
    assert M.trial_hp("Resilient", 3, 2) == 5 and M.trial_hp("Resilient", 2, 2) == 7.5
    assert M.trial_hp("Resilient", 0, 2) == 7.5       # the numeral unread: the worse of the two
    assert M.trial_hp("BasePower", 0, 5) == 5 and M.trial_hp("Growth", 4, 4) == 30
    assert M.trial_hp("Keen", 2, 1) == 7.5            # not on that floor's list: the others'
    for floor, trials in M.TRIAL_HP.items():
        assert set(trials) <= set(G.HP_TRIALS), floor


def _numeral(text, height=26):
    """A trial label's strip with a Roman numeral drawn right after it."""
    strip = np.full((52, 1920, 3), 15, np.uint8)
    x, top, foot = 512, 13, 13 + height
    for ch in text:
        if ch == "I":
            cv2.line(strip, (x + 1, top), (x + 1, foot), (220, 220, 220), 3)
            x += 9
        else:
            cv2.line(strip, (x + 1, top), (x + 9, foot), (220, 220, 220), 3)
            cv2.line(strip, (x + 17, top), (x + 9, foot), (220, 220, 220), 3)
            x += 25
    return strip


def test_the_numeral_after_a_trial_is_read():
    box = (400, 5, 105, 42)
    for value, text in enumerate(("", "I", "II", "III", "IV", "V")):
        assert M.read_numeral(_numeral(text), box) == value, text


@pytest.fixture
def rewards(monkeypatch):
    """A gift reward screen of three cards: their trials, the gifts of the
    plan among them and the clicks. get_gift knows none of them."""
    log = {"clicks": [], "gifts": {}, "numerals": {}, "trials": []}
    boxes = lambda: [(x, name, (x - 60, 5, 120, 40)) for x, name in log["trials"]]
    monkeypatch.setattr(G, "trial_boxes", lambda strip: boxes())
    monkeypatch.setattr(M, "read_numeral", lambda strip, box: log["numerals"].get(box[0] + 60, 0))
    monkeypatch.setattr(G, "get_gift", lambda image, owned_x: image)

    def reward_at(name, view):
        x = log["gifts"].get(name)
        return (x, 300) if x and view[:, x - 20:x + 20].any() else None
    monkeypatch.setattr(M, "_reward_at", reward_at)
    monkeypatch.setattr(M, "win_click", lambda *a, **k: log["clicks"].append(
        a[0][0] if isinstance(a[0], tuple) else a[0]))
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1920, 1080))
    monkeypatch.setattr(p, "LVL", 1)
    monkeypatch.setattr(p, "MARKET_GIFTS", RC.mao_market_seed()[0])
    monkeypatch.setattr(p, "MAO_OWNED", set())
    monkeypatch.setattr(p, "CUSTOM_FUSE_DONE", set())
    log["image"] = np.full((110, 1920, 3), 90, np.uint8)
    log["strip"] = np.zeros((52, 1920, 3), np.uint8)
    return log


def _pick(log, count=1, owned_x=()):
    taken, image = [], log["image"]
    for _ in range(count):
        image = M.get_gift_low_hp(image, list(owned_x), log["strip"], taken=taken)
    return taken


def test_the_lowest_max_hp_trial_wins_even_over_a_plan_gift(rewards):
    rewards.update(trials=[(400, "Growth"), (900, "Resilient"), (1400, "DefenseLevelUp")],
                   gifts={"Talisman Bundle": 400}, numerals={400: 1, 900: 1})
    assert _pick(rewards) == [1400] and rewards["clicks"] == [1400]


def test_with_max_hp_on_every_card_the_lowest_is_taken(rewards):
    rewards.update(trials=[(400, "Growth"), (900, "Resilient"), (1400, "Growth")],
                   numerals={400: 1, 900: 1, 1400: 1})
    assert _pick(rewards) == [900]


def test_among_equals_a_missing_plan_gift_comes_first(rewards):
    rewards.update(trials=[(400, "Headstrong"), (900, "DefenseLevelUp"), (1400, "DefenseSkillUp")],
                   gifts={"Thrill": 1400, "Deathseeker": 900})
    assert _pick(rewards, 2) == [1400, 900]
    p.MAO_OWNED = {"Thrill", "Deathseeker"}           # had already: nothing to prefer
    del rewards["clicks"][:]
    assert _pick(rewards) == [400]


def test_a_second_copy_of_a_plan_gift_is_the_last_resort(rewards):
    # The card on the left carries the lowest trial, but it is Owned and is
    # a gift the crafts must not spend.
    rewards.update(trials=[(400, "Headstrong"), (900, "Resilient"), (1400, "Growth")],
                   gifts={"Talisman Bundle": 400}, numerals={900: 1, 1400: 1})
    p.MAO_OWNED = {"Talisman Bundle"}
    assert _pick(rewards, owned_x=[470]) == [900]
    rewards.update(trials=[(400, "Headstrong")])      # the only card there is
    del rewards["clicks"][:]
    assert _pick(rewards, owned_x=[470]) == [400]


def test_two_picks_are_two_cards_the_lowest_first(rewards):
    rewards.update(trials=[(400, "Growth"), (900, "Resilient"), (1400, "Headstrong")],
                   numerals={400: 1, 900: 1})
    assert _pick(rewards, 2) == [1400, 900]
    assert rewards["clicks"] == [1400, 900]


def test_the_reward_screen_hands_the_trials_to_the_run(rewards, monkeypatch):
    rewards.update(trials=[(400, "Growth"), (900, "Headstrong")], numerals={400: 1})
    monkeypatch.setattr(G, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name in ("EGObin", "trials")))
    monkeypatch.setattr(G, "now_click", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(G.LocateRGB, "locate_all", lambda *a, **k: [])
    monkeypatch.setattr(G, "screenshot", lambda region=None: rewards["image"].copy())
    monkeypatch.setattr(G, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G, "_PICKS", {"at": 0.0, "taken": []})
    for name, value in (("RUN_SCRIPT", "mao"), ("HARD", True), ("EXTREME", False)):
        monkeypatch.setattr(p, name, value)
    assert G.grab_EGO() is True
    assert rewards["clicks"] == [900, 400]            # Hard: two gifts, the free one first


# --- the shop ------------------------------------------------------------------

TALISMAN, POWDER, THRILL = "Talisman Bundle", "Smoking Gunpowder", "Thrill"
BRANCH, BATTERY = "Thunderbranch", "Standard-duty Battery"
WINE, SEEKER = "Trash Crab Brain Wine", "Deathseeker"


def test_the_tags_become_a_plan_in_the_order_they_were_put_in():
    tags, floors = RC.mao_market_seed()
    plan = M.market_plan(tags)
    assert plan["hunt"] == [TALISMAN]
    assert plan["fuse"] == [THRILL, BRANCH, BATTERY]
    assert plan["extra"] == [WINE, SEEKER]
    assert plan["levels"] == {TALISMAN: 2, POWDER: 2, THRILL: 2, BRANCH: 2}
    assert plan["keep"] == list(M.MARKET_KEEP) and M._BOLUS in plan["keep"]
    assert "Fragment of Desire" not in plan["keep"] and "Dry-to-the-Bone Breast" not in plan["keep"]
    assert floors == {"1": {"steps": {"skip_ego_fusion": True}}}
    assert M.market_plan(None) == {"hunt": [], "fuse": [], "extra": [], "levels": {}, "keep": []}
    # A gift both bought and fused is a craft, and one uptie means one.
    own = M.market_plan({"buy": ["Bone Stake", THRILL, TALISMAN], "fuse": [BATTERY, THRILL],
                         "enhance1": ["Bone Stake"], "enhance2": [THRILL, TALISMAN]})
    assert own["hunt"] == ["Bone Stake", TALISMAN] and own["fuse"] == [BATTERY, THRILL]
    assert list(own["levels"].items()) == [(THRILL, 2), (TALISMAN, 2), ("Bone Stake", 1)]


def test_every_gift_of_the_plan_is_in_the_catalogue():
    from wbcore.market_catalog import load_market_catalog
    cat = load_market_catalog()
    assert set(M.MARKET_KEEP) <= set(cat)
    rest = M.MARKET_KEEP[1:]
    assert {n: cat[n]["tier"] for n in rest} == {
        TALISMAN: 1, POWDER: 2, THRILL: 4, BRANCH: 3, BATTERY: 3, WINE: 3, SEEKER: 3}
    # The keyword its refresh and its fuse tab are set to.
    assert {S._keyword_checks(cat[n]["keyword"])[0] for n in rest} == {"Rupture"}


@pytest.fixture
def shop(monkeypatch):
    """A shop visit: one shelf per refresh, {gift: price} with "t3" or "t2"
    names for the gifts nobody tagged, the cost, and what was done with it."""
    log = {"funds": 1000, "shelves": [], "at": 0, "owned": {M._BOLUS, POWDER}, "done": [],
           "swaps": [], "crafts": set()}

    def shelf():
        while len(log["shelves"]) <= log["at"]:
            log["shelves"].append({"t1": 150})
        return log["shelves"][log["at"]]

    def spots():
        return {name: (100 + 200 * i, 400) for i, name in enumerate(sorted(shelf()))
                if shelf()[name] <= log["funds"]}

    def tier(name):
        return int(name[1]) if name[0] == "t" and name[1].isdigit() else 0

    def buy(pos, funds, **k):
        name = next(n for n, at in spots().items() if at == pos)
        log["funds"] -= shelf().pop(name)
        log["done"].append("buy " + name)
        if not tier(name):
            log["owned"].add(name)
        return log["funds"]

    def new_shelf(keyword=None):
        fee = S._keyword_fee() if keyword else S._refresh_fee()
        log["funds"] -= fee
        log["at"] += 1
        p.SHELF_REFRESHES += 1
        log["done"].append("%s %d" % (keyword.title() if keyword else "refresh", fee))
        return True

    def enhance(targets, sure=False):
        assert sure                                    # it only names gifts it has
        for name, level in targets:
            log["funds"] -= S._uptie_reserve([(name, level)], p.CUSTOM_ENHANCE_DONE)
            p.CUSTOM_ENHANCE_DONE[name] = level
            log["done"].append("uptie " + name)

    def session(names, done, **k):
        log["session"] = dict(k, names=list(names), kept=list(p.MARKET_GIFTS["keep_fuse"]))
        done |= log["crafts"]
        log["owned"] |= log["crafts"]
        log["done"].append("craft")
    for name, value in (
            ("update_shelf", lambda: None), ("_settled_cost", lambda *a, **k: log["funds"]),
            ("get_shop", lambda _s: {t: [at for n, at in spots().items() if tier(n) == t]
                                     for t in (1, 2, 3)}),
            ("_shelf_gifts", lambda _s, names: {n: at for n, at in spots().items() if n in names}),
            ("_buy_shelf_gift", buy), ("new_shelf", new_shelf), ("_enhance_catalog", enhance),
            ("_fuse_session", session), ("open_swaps", lambda: list(log["swaps"])),
            ("owned_catalog", lambda names: log["owned"] & set(names)),
            ("close_panel", lambda: None)):
        monkeypatch.setattr(S, name, value)
    monkeypatch.setattr(M, "ClickAction", lambda *a, **k: types.SimpleNamespace(execute=lambda *_: None))
    for name, value in (("LVL", 1), ("RUN_SCRIPT", "mao"), ("SUPER", "shop"), ("BUFF", [1] + [0] * 9),
                        ("SHELF_REFRESHES", 0), ("MARKET_GIFTS", RC.mao_market_seed()[0]),
                        ("SKIP_EGO_BUYING", False), ("SKIP_EGO_FUSION", True), ("WISHMAKING", False),
                        ("SKIP_EGO_ENHANCING", False), ("CUSTOM_ENHANCE_DONE", {}),
                        ("CUSTOM_FUSE_DONE", set()), ("MAO_OWNED", set()),
                        ("RUN_BOUGHT", set()), ("RUN_HELD", set()), ("SWAPS_OPEN", False),
                        ("SKILL_REPLACE_ACTIVE", set())):
        monkeypatch.setattr(p, name, value)
    return log


def test_floor_1_hunts_the_talisman_upties_and_stocks_fuel(shop):
    shop["funds"] = 900                                # none to spare for fuel before the hunt
    shop["shelves"] = [{"t1": 150, "t3a": 250}, {"t2a": 200}, {TALISMAN: 140, "t2b": 200}]
    M.market()
    assert shop["done"][:4] == ["refresh 0", "Rupture 105", "buy " + TALISMAN, "uptie " + TALISMAN]
    assert shop["done"][4] == "uptie " + POWDER
    assert p.CUSTOM_ENHANCE_DONE == {TALISMAN: 2, POWDER: 2}
    assert shop["done"][5:] == ["buy t2b"]             # fuel with what is left, no craft
    assert "craft" not in shop["done"] and TALISMAN in p.MAO_OWNED
    assert p.RUN_BOUGHT == {TALISMAN}                  # a fuse session must see it to go on


def test_fuel_on_a_shelf_about_to_go_is_bought_with_what_the_hunt_can_spare(shop):
    shop["funds"] = 2000
    shop["shelves"] = [{"t1": 150, "t3a": 250, "t2a": 200}, {TALISMAN: 140}]
    M.market()
    assert shop["done"][:3] == ["buy t3a", "buy t2a", "refresh 0"]


def test_the_hunt_stops_at_its_cap_or_when_the_upties_would_go_unpaid(shop, caplog):
    shop["funds"] = 5000
    with caplog.at_level(logging.INFO):
        M.market()
    hunted = [d for d in shop["done"] if d.startswith("Rupture")]
    assert hunted == ["Rupture %d" % (105 + 15 * i) for i in range(6)]  # six on floor 1
    assert "%s not found after 6 Keyword Refresh(es)" % TALISMAN in caplog.text
    # Later floors look twice; nothing is looked for that the cost would not cover.
    shop.update(funds=5000, at=0, shelves=[], done=[])
    p.LVL, p.SHELF_REFRESHES, p.CUSTOM_ENHANCE_DONE, p.MAO_OWNED = 3, 0, {}, set()
    M.market()
    assert [d for d in shop["done"] if d.startswith("Rupture")] == ["Rupture 105", "Rupture 120"]
    shop.update(funds=400, at=0, shelves=[], done=[])
    p.LVL, p.SHELF_REFRESHES, p.CUSTOM_ENHANCE_DONE, p.MAO_OWNED = 1, 0, {}, set()
    M.market()
    assert shop["done"] == ["refresh 0", "uptie " + POWDER]      # 180 of the 400 are its ++


def test_crafts_come_after_the_upties_ranked_before_them(shop):
    p.LVL, p.SKIP_EGO_FUSION = 2, False
    shop["owned"] |= {TALISMAN}
    shop["crafts"] = {THRILL}
    shop["swaps"] = [75]
    M.market()
    done = shop["done"]
    assert done[:4] == ["uptie " + TALISMAN, "uptie " + POWDER, "craft", "uptie " + THRILL]
    session = shop["session"]
    assert session["names"] == [THRILL, BRANCH, BATTERY]
    # Kept back while buying fuel: the swap still open, then the upties of
    # what is ranked before each craft.
    assert session["keep"] == {THRILL: 75, BRANCH: 75 + 300, BATTERY: 75 + 300 + 225}
    assert set(session["kept"]) == set(session["aside"]) == set(M.MARKET_KEEP)
    assert session["buy_allowed"] and session["outright"]
    assert p.MARKET_GIFTS["keep_fuse"] == list(M.MARKET_KEEP)
    assert p.CUSTOM_FUSE_DONE == {THRILL} and THRILL in p.MAO_OWNED
    assert {TALISMAN, POWDER} <= p.RUN_HELD            # a look without them is not believed


def test_the_optional_gifts_wait_for_floor_4_or_a_finished_plan(shop):
    shop["owned"] |= {TALISMAN}
    p.LVL, p.SKIP_EGO_FUSION = 3, False
    shop["shelves"] = [{WINE: 260}]
    M.market()
    assert "buy " + WINE not in shop["done"]           # the crafts are still owed
    p.LVL, p.SHELF_REFRESHES, p.MAO_OWNED = 4, 0, set()
    shop.update(at=0, done=[], funds=1500)
    M.market()
    assert "buy " + WINE in shop["done"]
    p.LVL, p.SHELF_REFRESHES, p.MAO_OWNED = 3, 0, set()          # everything done by floor 3
    p.CUSTOM_ENHANCE_DONE = {n: 2 for n in M.MARKET_ENHANCE_TWICE}
    shop["owned"] |= {THRILL, BRANCH, BATTERY}
    shop.update(at=0, done=[], funds=600, shelves=[{SEEKER: 260}])
    M.market()
    assert shop["done"][0] == "buy " + SEEKER and "craft" not in shop["done"]


def test_what_is_left_goes_to_shelves_for_the_open_swaps(shop):
    p.LVL, p.SKIP_EGO_FUSION = 5, False
    p.CUSTOM_ENHANCE_DONE = {n: 2 for n in M.MARKET_ENHANCE_TWICE}
    shop["owned"] |= set(M.MARKET_KEEP)
    shop.update(funds=200, swaps=[75])
    M.market()
    assert shop["done"] == ["refresh 0", "refresh 30", "refresh 45"]
    assert shop["funds"] == 125                        # a fourth would leave less than the swap
    shop.update(funds=200, swaps=[], done=[], at=0)
    p.SHELF_REFRESHES = 1
    M.market()
    assert shop["done"] == []                          # nothing left to look for


@pytest.mark.parametrize("floor, looks", [(4, 12), (5, 4)])
def test_the_last_shop_looks_only_a_few_times_for_a_swap(shop, floor, looks):
    p.LVL, p.SKIP_EGO_FUSION = floor, False
    p.CUSTOM_ENHANCE_DONE = {n: 2 for n in M.MARKET_ENHANCE_TWICE}
    shop["owned"] |= set(M.MARKET_KEEP)
    shop.update(funds=5000, swaps=[75])
    M.market()
    assert len(shop["done"]) == looks and all(d.startswith("refresh") for d in shop["done"])


def test_the_shop_steps_the_user_switches_off_stay_off(shop):
    p.SKIP_EGO_BUYING, p.SKIP_EGO_ENHANCING = True, True
    shop["shelves"] = [{TALISMAN: 100, "t3a": 200}]
    M.market()
    assert not [d for d in shop["done"] if d.startswith(("buy", "uptie", "Rupture"))]


def test_one_step_failing_leaves_the_others_standing(shop, monkeypatch, caplog):
    def broken(*a):
        raise RuntimeError("the shelf went away")
    monkeypatch.setattr(M, "_hunt", broken)
    with caplog.at_level(logging.WARNING):
        M.market()
    assert "MAO: the hunt errored: the shelf went away" in caplog.text
    assert "uptie " + POWDER in shop["done"]


def test_the_market_is_the_runs_own(shop, monkeypatch):
    calls = []
    monkeypatch.setattr(M, "market", calls.append)
    monkeypatch.setattr(p, "MARKET_ACTIONS", ["swap", "fuse", "nonsense"])
    S.run_market()
    S.run_market(["buy"])
    assert calls == [["swap", "fuse"], ["buy"]] and S._planned_run()


def test_the_actions_decide_what_a_visit_does_and_when(shop, monkeypatch):
    def visit(actions, **state):
        p.LVL, p.SKIP_EGO_FUSION, p.SHELF_REFRESHES = 2, False, 0
        p.CUSTOM_ENHANCE_DONE, p.CUSTOM_FUSE_DONE, p.MAO_OWNED = {}, set(), set()
        shop.update(dict(funds=1500, at=0, shelves=[{TALISMAN: 140}], done=[],
                         owned={M._BOLUS, POWDER}, swaps=[]), **state)
        M.market(actions)
        return shop["done"]
    assert visit([]) == []
    monkeypatch.setattr(S, "_heal_turn", lambda *a: shop["done"].append("heal"))
    assert visit(["enhance", "heal"]) == ["uptie " + POWDER, "heal"]
    assert visit(["enhance"]) == ["uptie " + POWDER]
    assert visit(["buy"])[0] == "buy " + TALISMAN and "craft" not in shop["done"]
    assert not [d for d in shop["done"] if d.startswith("uptie")]
    # The crafts first, every uptie after them.
    done = visit(["fuse", "enhance"], owned={M._BOLUS, POWDER, TALISMAN})
    assert done[:3] == ["craft", "uptie " + TALISMAN, "uptie " + POWDER]
    swaps = []
    monkeypatch.setattr(S, "do_skill_replace", lambda: swaps.append(p.SWAPS_OPEN))
    visit(["enhance", "swap"])
    assert swaps == [True]


def test_a_keyword_refresh_counts_once_another_shelf_hangs_there(monkeypatch):
    clicks, screen = [], {"shelf": 40, "takes": True, "window": False}

    def click(x, y, **k):
        clicks.append((x, y))
        screen["window"] = False
        if screen["takes"]:
            screen["shelf"] += 60
    monkeypatch.setattr(S, "_keyword_checks", lambda kw: [None, None, None, kw] if kw == "Rupture" else None)
    monkeypatch.setattr(S, "screenshot", lambda region=None: np.full(
        (region[3], region[2], 3), screen["shelf"], np.uint8))
    monkeypatch.setattr(S, "wait_still", lambda *a, **k: True)
    monkeypatch.setattr(S, "_settled_cost", lambda *a, **k: pytest.fail("the red cost is slow to read"))
    monkeypatch.setattr(S, "Action", lambda *a, **k: types.SimpleNamespace(
        execute=lambda _c: screen.update(window=True)))
    monkeypatch.setattr(S, "click_rgb", types.SimpleNamespace(button=lambda name, *a, **k: clicks.append(name)))
    monkeypatch.setattr(S, "win_click", click)
    monkeypatch.setattr(S, "wait_while_condition", lambda cond, **k: True)
    monkeypatch.setattr(S, "connection", lambda: None)
    for name, value in (("BUFF", [1] + [0] * 9), ("SHELF_REFRESHES", 0), ("SUPER", "shop")):
        monkeypatch.setattr(p, name, value)
    assert S._keyword_fee() == 90 and S._refresh_fee() == 0
    assert S._keyword_refresh("Rupture") is True
    assert clicks == ["Rupture", (1194, 841)]
    assert p.SHELF_REFRESHES == 1
    screen["takes"] = False
    assert S._keyword_refresh("Rupture") is False and p.SHELF_REFRESHES == 1
    assert S._keyword_refresh("Nothing") is False
    # A plain refresh paid for raises both fees.
    p.SHELF_REFRESHES = 3
    assert S._refresh_fee() == 60 and S._keyword_fee() == 135


# --- the run -------------------------------------------------------------------

_MD = {"custom_run": True, "custom_strategy": RC.MAO_LABEL, "run_count": 3}


def test_the_builder_sets_the_run_up():
    count, teams, settings, hard = RC.build_md_run(dict(_MD), {}, {})
    assert (count, hard) == (3, True)
    assert settings["run_script"] == "mao" and settings["hard_from_floor"] == 1
    assert settings["winrate"] is False and settings["infinity"] is False
    assert settings["market_actions"] == ["swap", "heal", "buy", "enhance", "fuse", "enhance"]
    assert settings["buff"] == [1, 0, 1, 1, 0, 0, 0, 0, 0, 0]
    assert settings["starter_gift"] == "Smoking Gunpowder"
    assert settings["pack_search"] is True and settings["pack_search_floors"] == PACKS
    assert settings["market_floors"] == {1: {"skip_ego_fusion": True}}
    team = teams[0]
    assert team["sinners"] == [RC._SINNER_INDEX[n] for n in TEAM]
    assert team["affinity"] == [RC._STATUS_INDEX["Rupture"]] and team["swap_exclude"] == []
    assert {pack: list(on) for pack, on in team["priority"][1].items()} == {
        "FlatbrokeGamblers": [1], "HellsChicken": [2], "SEA": [3],
        "HatredandDespair": [4], "Line2": [5]}


def test_the_users_own_picks_reach_the_run():
    swaps = RC.swap_seed("mao")
    md = dict(_MD, starter_gift="Barbed Lasso", hard_from_floor=3, grace={"Star Shower": 2},
              behaviour={"swap_max_energy": True, "winrate": True},
              mao_order=["Outis", "Faust"], mao_exclude=["Outis", "Nobody"], mao_status="Burn",
              skill_replace=swaps, market_gifts_mao={"buy": [TALISMAN], "enhance2": [TALISMAN]},
              packs={"3": {"SEA": "priority", "VainPride": "avoid"}},
              pack_search_cfg={"floors": {"2": {"enabled": False, "pack": "Hell's Chicken"},
                                          "3": {"enabled": True, "pack": "Not A Pack"}}})
    _count, teams, settings, _hard = RC.build_md_run(md, {}, {})
    assert settings["starter_gift"] == "Barbed Lasso" and settings["hard_from_floor"] == 3
    assert settings["buff"] == [0, 0, 0, 2, 0, 0, 0, 0, 0, 0]
    assert settings["swap_max_energy"] is True and settings["winrate"] is False
    assert settings["skill_replace"] == swaps
    assert settings["market_gifts"]["buy"] == [TALISMAN] and not settings["market_gifts"].get("fuse")
    # A floor whose named pack is switched off is not searched; an unknown
    # name leaves the sheet's.
    assert settings["pack_search_floors"] == {k: v for k, v in PACKS.items() if k != 2}
    team = teams[0]
    assert team["sinners"][:2] == [RC._SINNER_INDEX["Outis"], RC._SINNER_INDEX["Faust"]]
    assert team["swap_exclude"] == [RC._SINNER_INDEX["Outis"]]
    assert team["affinity"] == [RC._STATUS_INDEX["Burn"]]


def test_a_cleared_market_slot_is_the_sheets_plan_again():
    seed, _floors = RC.mao_market_seed()
    assert RC.planned_tags("mao", None) == seed and RC.planned_tags("mao", {"buy": ["X"]})["fuse"] == seed["fuse"]
    own = {"enhance2": [POWDER]}
    assert RC.planned_tags("mao", own) is own


def test_the_start_summary_says_what_the_run_will_do():
    rows = _rows(RS.md_summary(dict(
        _MD, difficulty="Hard", hard_from_floor=1, skill_replace=RC.swap_seed("mao"),
        behaviour={"swap_max_energy": True, "winrate": True}, mao_exclude=TEAM, bank_last=False,
        gift_search=["Heishou Bolus - Mao"])))
    assert rows["Difficulty"] == "Hard on every floor"
    assert rows["Graces"].startswith("Star of the Beginning, Interstellar Travel, Star Shower")
    assert rows["Team name"] == "Rupture"
    assert rows["Fights"].startswith("Skills get chained one by one on floors 1 to 3")
    assert "Lasso" in rows["Fights"]
    market = rows["Market"]
    assert "Uses Keyword Refresh for Talisman Bundle." in market
    assert "Takes %s, %s when they show up" % (WINE, SEEKER) in market
    assert "fuel for Thrill, Thunderbranch, Standard-duty Battery." in market
    # An order of the user's own is named ahead of the plan.
    own = _rows(RS.md_summary(dict(_MD, market_actions={"mao": ["fuse", "buy"]})))["Market"]
    assert market.startswith("Heals first. ")
    assert own == "Fuse, Buy. " + market[len("Heals first. "):]
    assert _rows(RS.md_summary(dict(_MD, market_actions={"mao": []})))["Market"].startswith("Nothing")
    assert rows["Packs"] == ", ".join(PACKS.values())
    assert "Always pick winrate" not in rows["Switched on"]        # it does not apply here
    text = repr(RS.md_summary(dict(_MD, custom_strategy=RC.HOLLOW_LABEL)))
    assert "Rupture" not in text and "Lasso" not in text


# --- the preset, the page and the Settings card -------------------------------------

def test_the_preset_writes_the_run_and_the_team(page, store):  # noqa: F811
    from gui_v2 import presets as P
    fresh = page._defaults
    store["mirror"] = {"run_count": 7, "behaviour": {"altf4": True},
                       "skill_replace": {"active": ["Gregor"]}}
    store["app_settings"] = {"custom_teams": {"Hard Mao": {"order": ["Faust"], "configured": True},
                                              "Hollow": {"order": ["Gregor"]}}}
    assert P.apply("mao", fresh)
    m = store["mirror"]
    assert m["custom_run"] is True and m["custom_strategy"] == RC.MAO_LABEL and m["run_count"] == 7
    assert m["difficulty"] == "Hard" and m["hard_from_floor"] == 1
    assert m["behaviour"]["altf4"] is False and m["behaviour"]["swap_max_energy"] is True
    assert m["behaviour"]["winrate"] is False
    assert m["gift_search"] == ["Heishou Bolus - Mao"] and m["starter_gift"] == POWDER
    assert m["market_gifts_mao"] == RC.mao_market_seed()[0]
    assert m["market_floors"] == {"mao": {"1": {"steps": {"skip_ego_fusion": True}}}}
    assert m["skill_replace"] == RC.swap_seed("mao")
    assert {int(f): e["pack"] for f, e in m["pack_search_cfg"]["floors"].items() if e["enabled"]} == PACKS
    teams = store["app_settings"]["custom_teams"]
    assert teams["Hard Mao"]["order"] == TEAM and teams["Hard Mao"]["exclude"] == TEAM
    assert teams["Hard Mao"]["keyword"] == "Rupture" and teams["Hard Mao"]["configured"] is False
    assert teams["Hollow"] == {"order": ["Gregor"]}
    assert P.active(True, RC.MAO_LABEL) == "mao" and P.floor_code(P.get("mao")["mirror"]) == "5H"
    assert [n[0] for n in P.get("mao")["needs"]] == ["Identities", "Substitutes", "E.G.O"]
    page._restore_state()
    assert page._config_plate.text() == "HARD MAO" and page._market_slot == "mao"
    assert page._preset_buttons["mao"].is_active()
    page._on_skill_sinner_toggle_active("Faust")        # any other setting makes it Custom
    page._save_state()
    assert page._config_plate.text() == "CUSTOM"


def test_the_run_sheet_shows_the_skill_swaps(page):  # noqa: F811
    from gui_v2 import presets as P
    from gui_v2.preset_details import _facts
    facts = dict(_facts(P.get("mao")))
    assert facts["Skill swaps"] == "Faust, Outis, Ryōshū: Skill 2 to Skill 3 x2, on floors 3, 4 and 5"
    assert facts["Team name"] == "Rupture" and facts["Difficulty"].startswith("5H")
    assert [name for _k, name in facts["Starting gifts"]] == [POWDER, "Barbed Lasso"]
    assert "Skill swaps" not in dict(_facts(P.get("hollow")))


def _pick_run(pg, label):
    pg._custom_run.setChecked(True)
    pg._custom_strategy._buttons[label].click()


def test_the_run_keeps_its_own_tags_graces_and_swaps(page):  # noqa: F811
    page._on_skill_sinner_toggle_active("Gregor")
    page._skill_repeats["Gregor"]["1>3"] = 1
    chips = page._grace_chips
    chips["Chance Comet"].set_state(2)
    own = {n: c.state() for n, c in chips.items()}
    before = page.state()
    assert before["skill_replace"]["active"] == ["Gregor"] and before["skill_slots"] == {}

    _pick_run(page, RC.MAO_LABEL)
    st = page.state()
    assert st["custom_strategy"] == RC.MAO_LABEL and st["hard_from_floor"] == 1
    assert st["difficulty"] == "Hard" and st["gift_search"] == ["Heishou Bolus - Mao"]
    assert {n: c.state() for n, c in chips.items() if c.state()} == RC.RUN_GRACE_SEEDS["mao"]
    assert st["skill_replace"] == RC.swap_seed("mao")
    assert st["skill_slots"] == {"normal": before["skill_replace"]}
    assert set(st["market_gifts_mao"]["fuse"]) == {THRILL, BRANCH, BATTERY}
    page._on_skill_sinner_toggle_active("Faust")        # the run's swaps are the user's to change

    page._custom_strategy._buttons[RC.HOLLOW_LABEL].click()      # another run: the user's own
    assert page.state()["skill_replace"] == before["skill_replace"]
    page._custom_run.setChecked(False)
    st = page.state()
    assert st["skill_replace"] == before["skill_replace"] and st["gift_search"] == []
    assert {n: c.state() for n, c in chips.items()} == own
    assert set(st["skill_slots"]) == {"mao"}            # its change is kept for the next pick
    _pick_run(page, RC.MAO_LABEL)
    assert page.state()["skill_replace"]["active"] == ["Outis", "Ryōshū"]


def test_the_runs_swaps_survive_a_restart(page, store):  # noqa: F811
    import json
    page._on_skill_sinner_toggle_active("Gregor")
    _pick_run(page, RC.MAO_LABEL)
    page._on_skill_sinner_toggle_active("Faust")
    saved = json.loads(json.dumps(page.state()))
    page._on_skill_sinner_toggle_active("Outis")
    store["mirror"] = saved
    page._restore_state()
    assert page.state()["skill_replace"]["active"] == ["Outis", "Ryōshū"]
    page._custom_run.setChecked(False)
    assert page.state()["skill_replace"]["active"] == ["Gregor"]


def test_settings_holds_the_runs_team(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from tests.conftest import destroy
    import gui_v2.settings_page as SP
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(SP, "load_section", lambda name: {})
    monkeypatch.setattr(SP, "save_section", lambda *a, **k: None)
    pg = SP.SettingsPage()
    try:
        w = pg._team_widgets
        cfg = pg.custom_teams_config()
        assert cfg["mao_order"] == TEAM and cfg["mao_status"] == "Rupture"
        assert set(cfg["mao_exclude"]) == set(TEAM)
        assert not pg.custom_team_configured("Hard Mao")
        pg.show_team("Hard Mao")
        assert w["s3_only_row"].isHidden() and w["heal_row"].isHidden()
        assert w["order"]._chips["Faust"].isEnabled() and w["order_label"].text() == "Sinner order"
        pg._restore_teams({"Hard Mao": {"order": ["Outis", "Nobody"], "exclude": ["Outis"],
                                        "exclude_set": True, "keyword": "Burn"}})
        cfg = pg.custom_teams_config()
        assert cfg["mao_order"] == ["Outis"] and cfg["mao_exclude"] == ["Outis"]
        assert cfg["mao_status"] == "Burn"
        assert pg.custom_team_configured("Hard Mao") and not pg.custom_team_configured("Hollow")
        pg._restore_teams({"Hard Mao": {"order": []}})  # left empty: the preset's
        assert pg.custom_teams_config()["mao_order"] == TEAM
    finally:
        destroy(pg)
