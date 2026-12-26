# SPDX-License-Identifier: GPL-3.0-or-later
"""SAIKAI as the guide sheet has it: the two bosses with a first turn of their
own, the nodes it walks, its packs with Pack Search, Ryoshu's skill swaps, and
the preset that writes all of it."""
import pytest

from gui_v2 import presets as P, run_config as RC, run_summary as RS
from wbcore import aim as A, battle, hollow as H, move as M, saikai as K
from wbcore.market_catalog import SAIKAI_MARKET_TAGS
from wbcore.utils import params as p, utils as U

_MD = {"custom_run": True, "custom_strategy": RC.SAIKAI_LABEL}
PACKS = {1: "Flat-broke gamblers", 2: "Hell's Chicken", 3: "Hatred and Despair",
         4: "Line 2", 5: "MADNESS Line 1"}


@pytest.fixture
def fight(monkeypatch):
    """A boss fight of the run; what gets pressed ends up in the list."""
    done = []
    for name, value in dict(RUN_SCRIPT="saikai_ryoshu", NODE_KIND="Boss", LVL=3,
                            FLOOR_PACK=K.KNIGHT, SAIKAI_BOSS_TURN=0).items():
        monkeypatch.setattr(p, name, value, raising=False)
    monkeypatch.setattr(H, "win_rate", lambda: done.append("win rate"))
    monkeypatch.setattr(H, "choose_by", lambda sign: done.append(sign))
    monkeypatch.setattr(H, "execute_and_hold", lambda *a: done.append("go"))
    monkeypatch.setattr(A, "portraits", lambda: [544, 666, 788])
    monkeypatch.setattr(A, "defend", lambda columns: done.append(("evade", columns)) or True)
    monkeypatch.setattr(A, "everybody_on_the_boss", lambda parts=(): done.append(("aim", parts)) or True)
    monkeypatch.setattr(A, "past_the_roses", lambda: done.append("past") or True)
    return done


# --- the two bosses ------------------------------------------------------

@pytest.mark.parametrize("change, planned", [
    ({}, True), ({"FLOOR_PACK": K.ROSES}, True), ({"FLOOR_PACK": "HellsChicken"}, False),
    ({"FLOOR_PACK": ""}, False), ({"NODE_KIND": "Focused"}, False), ({"RUN_SCRIPT": "mao"}, False)])
def test_only_the_two_bosses_have_a_plan(fight, monkeypatch, change, planned):
    for name, value in change.items():
        monkeypatch.setattr(p, name, value)
    assert K.has_a_plan() is planned


def test_the_knights_first_turn_goes_by_on_evades_alone(fight):
    K.boss_turn()
    assert fight == ["win rate", ("evade", [544, 666, 788]), "go"]
    K.boss_turn()
    assert fight[3:] == ["damage_on", "go"]


def test_the_roses_are_opened_on_the_flesh(fight, monkeypatch):
    monkeypatch.setattr(p, "FLOOR_PACK", K.ROSES)
    K.boss_turn()
    assert fight == ["win rate", ("aim", (A.FLESH, A.SIGNPOST)), "go"]
    K.boss_turn()
    assert fight[3:] == ["damage_on", "past", "go"]
    monkeypatch.setattr(A, "past_the_roses", lambda: False)
    K.boss_turn()
    assert fight[6:] == ["damage_on", "damage_on", "go"]


def test_win_rate_stands_in_when_the_plan_fails(fight, monkeypatch):
    monkeypatch.setattr(A, "defend", lambda *a: False)
    K.boss_turn()
    assert fight == ["win rate", "win rate", "go"]


def test_a_new_fight_starts_from_the_first_turn(fight, monkeypatch):
    monkeypatch.setattr(p, "SAIKAI_BOSS_TURN", 4)
    battle.saikai.begin_battle()
    K.boss_turn()
    assert ("evade", [544, 666, 788]) in fight


# --- the way through a floor ---------------------------------------------

@pytest.mark.parametrize("floor, offered, taken", [
    (1, ("Normal", "Focused", None), "Normal"), (2, ("Normal", "Focused", None), "Focused"),
    (5, ("Normal", "Focused", "Event"), "Event"), (3, ("Risky", "Normal", None), "Normal"),
    (4, ("Miniboss", None, "Focused"), "Focused")])
def test_focused_nodes_come_first_from_floor_2_on(monkeypatch, floor, offered, taken):
    monkeypatch.setattr(p, "LVL", floor)
    monkeypatch.setattr(p, "RUN_SCRIPT", "saikai_ryoshu")
    assert M.next_step([list(offered)], []) == (offered.index(taken), taken)


def test_two_quick_fights_beat_one_risky_one_and_a_quick_one(monkeypatch):
    monkeypatch.setattr(p, "LVL", 3)
    monkeypatch.setattr(p, "RUN_SCRIPT", "saikai_ryoshu")
    assert M.next_step([["Risky", "Focused"], ["Focused", "Focused"]], [])[1] == "Focused"


# --- packs, swaps, shop ---------------------------------------------------

def test_every_floor_hunts_the_sheets_pack():
    _count, teams, settings, hard = RC.build_md_run(dict(_MD), {}, {})
    assert settings["pack_search_floors"] == PACKS and settings["hard_from_floor"] == 4 and hard
    names, floors = teams[0]["priority"]
    assert [n for n in names if 3 in floors[n]] == ["HatredandDespair", "TobeCleaved"]
    assert [list(floors[key]) for key in ("FlatbrokeGamblers", "HellsChicken", "Line2")] == [
        [1], [2], [4]]
    assert {key for key, on in floors.items() if 5 in on} == {
        "Line1", "Line4Sec3", "Line4Sec4", "MiracleinDistrict20BokGak", "Line3"}


def test_the_order_of_the_packs_on_floor_5(monkeypatch):
    monkeypatch.setattr(p, "HARD", True)
    monkeypatch.setattr(p, "EXTREME", False)
    team = RC.build_md_run(dict(_MD), {}, {})[1][0]
    pick = U.generate_packs_pr(team["priority"])
    assert pick["floor5"][:3] == ["Line1", "Line4Sec3", "Line4Sec4"]
    assert pick["floor4"] == ["Line2"] and pick["floor2"] == ["HellsChicken"]


def test_ryoshu_turns_her_first_skill_into_her_third_twice():
    swap = RC.swap_seed("saikai")
    assert swap["active"] == ["Ryōshū"] and swap["skip_floors"] == []
    assert swap["order"]["Ryōshū"][0] == "1>3"
    assert swap["repeats"]["Ryōshū"] == {"1>3": 2, "2>3": 0, "1>2": 0}
    assert not any(any(own.values()) for n, own in swap["repeats"].items() if n != "Ryōshū")


def test_the_needle_stays_as_it_is():
    needle = "Contaminated Needle & Thread"
    assert needle in SAIKAI_MARKET_TAGS["buy"] and needle not in SAIKAI_MARKET_TAGS["enhance2"]


def test_the_preset_writes_the_sheets_run():
    preset = next(x for x in P.PRESETS if x["key"] == "saikai")
    mirror = preset["mirror"]
    assert {f: e["pack"] for f, e in mirror["pack_search_cfg"]["floors"].items()
            if e["enabled"]} == {str(f): name for f, name in PACKS.items()}
    assert mirror["skill_replace"] == RC.swap_seed("saikai")
    five = mirror["packs"]["5"]
    assert five["Line1"] == "priority" and five["Line4"] == "avoid"
    assert not {"Line3", "Line4Sec3", "Line4Sec4", "MiracleinDistrict20BokGak"} & set(five)
    shown = dict(RS.md_summary(dict(_MD, pack_search_cfg=mirror["pack_search_cfg"]))[2][1])
    assert shown["Pack search"].startswith("One pack per floor")
