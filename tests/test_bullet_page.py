# SPDX-License-Identifier: GPL-3.0-or-later
"""Bullet Hell and Ideal outside the fights: what the page hands to the run,
their team cards, their market tags, their presets and the run sheet."""
import pytest

from gui_v2 import presets as P, run_config as RC, run_summary as RS
from gui_v2 import settings_page as SP
from wbcore import bullet as B
from wbcore.market_catalog import load_market_catalog
from wbcore.utils import params as p, utils as U
from wbcore.utils.paths import FLOORS, HARD_FLOORS

PACKS = {1: "Flat-broke gamblers", 2: "Hell's Chicken", 3: "Hatred and Despair",
         4: "Line 2", 5: "Miracle in District 20 BokGak"}
_MD = {"custom_run": True, "custom_strategy": RC.BULLET_LABEL}


_IDEAL = {"custom_run": True, "custom_strategy": RC.IDEAL_LABEL}


def _preset(key="bullet"):
    return next(x for x in P.PRESETS if x["key"] == key)


def _built(**md):
    return RC.build_md_run(dict(_MD, **md), {}, {})


def test_ideal_is_hard_from_the_start_and_needs_no_heal():
    _count, teams, settings, hard = RC.build_md_run(dict(_IDEAL), {}, {})
    assert settings["run_script"] == "ideal" and settings["hard_from_floor"] == 1 and hard
    assert settings["pack_search_floors"] == PACKS and settings["starter_gift"] == "Stone Tomb"
    assert not settings.get("hollow_heal")
    assert teams[0]["sinners"] == RC._IDEAL_SINNERS and teams[0]["sinners"][0] == 0
    floors = teams[0]["priority"][1]
    assert list(floors["SEA"]) == [3] and list(floors["Line3"]) == [5]
    assert RC.own_team(RC.IDEAL_LABEL, {"ideal_status": "Ammo"}) == ("Poise", "Ammo")
    preset = _preset("ideal")
    assert preset["teams"]["Ideal"]["keyword"] == SP.fresh_teams()["Ideal"]["keyword"] == "Ammo"
    assert set(preset["teams"]["Ideal"]["exclude"]) == set(SP.fresh_teams()["Ideal"]["exclude"])
    assert [RC._SINNER_INDEX[n] for n in preset["teams"]["Ideal"]["order"]] == RC._IDEAL_SINNERS
    assert "SEA" not in preset["mirror"]["packs"]["3"]


def test_ideals_run_sheet():
    md = dict(_IDEAL, market_actions=["Heal", "Fuse"], starter_gift="Stone Tomb",
              ideal_status="Ammo")
    sheet = {key: value for _title, rows in RS.md_summary(md) for key, value in rows}
    assert sheet["Team name"] == "Ammo" and sheet["Shop heals"] == "Yi Sang on floor 5"
    assert "every fight" in sheet["Fights"]
    assert "from floor 2 on" in repr(RS.md_summary(md))


def test_what_the_run_is_told():
    _count, teams, settings, hard = _built()
    assert settings["run_script"] == B.BULLET_SCRIPT
    assert settings["hard_from_floor"] == 4 and hard
    assert settings["pack_search_floors"] == PACKS
    assert settings["starter_gift"] == "Stone Tomb"
    assert set(RC.RUN_SEARCH_GIFTS[RC.BULLET_LABEL]) == {"Sharp Needle & Thread", "Grand Welcome"}
    assert [n for n, on in zip(RC._GRACE_ORDER, settings["buff"]) if on] == list(
        RC.PRESET_GRACES[RC.BULLET_LABEL])
    assert settings["hollow_heal"] == "MEURSAULT"
    team = teams[0]
    assert team["sinners"][0] == RC._SINNER_INDEX["Yi Sang"]
    assert team["sinners"][-1] == RC._SINNER_INDEX["Faust"] and len(set(team["sinners"])) == 12
    assert team["affinity"] == [RC._STATUS_INDEX["Poise"]]


@pytest.mark.parametrize("picked, healed", [
    ("Rodion", "RODION"), ("Faust", "MEURSAULT"), ("Yi Sang", "MEURSAULT"), (None, "MEURSAULT")])
def test_who_gets_healed_on_floor_1(picked, healed):
    assert _built(bullet_heal=picked)[2]["hollow_heal"] == healed
    # Hollow's pick is its own.
    hollow = RC.build_md_run({"custom_run": True, "custom_strategy": RC.HOLLOW_LABEL,
                              "hollow_heal": "Gregor", "bullet_heal": "Rodion"}, {}, {})[2]
    assert hollow["hollow_heal"] == "GREGOR"


@pytest.mark.parametrize("hard, floors", [(False, FLOORS), (True, HARD_FLOORS)])
def test_every_pack_is_on_its_floor(monkeypatch, hard, floors):
    monkeypatch.setattr(p, "HARD", hard)
    monkeypatch.setattr(p, "EXTREME", False)
    pick = U.generate_packs_pr(_built()[1][0]["priority"])
    for floor, (key, _name) in RC._BULLET_FLOOR_PACKS.items():
        if hard != (floor >= 4):
            continue
        assert key in floors[floor] and pick["floor%d" % floor][0] == key
    if hard:
        assert pick["floor5"] == ["MiracleinDistrict20BokGak", "Line3"]


def test_its_team_is_the_one_named_after_gear_and_shops_for_poise():
    md = {"bullet_status": "E.G.O Gear"}
    keyword, name = RC.own_team(RC.BULLET_LABEL, md)
    assert (keyword, name) == ("Poise", "E.G.O Gear")
    assert RC.own_team(RC.BULLET_LABEL, {"bullet_status": "Pierce"})[1] == "Pierce"


def test_the_market_tags_are_the_plan():
    tags, floors = RC.PLANNED_SLOTS["bullet"]()
    # A gift that brings Wrath is bought in the first shop only.
    assert floors == {"1": {"tags": {"buy": list(B.MARKET_WRATH)}}}
    assert set(B.MARKET_WRATH) <= set(tags["keep_fuse"]) & set(tags["keep_sell"])
    assert not tags.get("buy")
    plan = B.market_plan(tags=tags)
    assert list(plan["fuse"]) == list(B.MARKET_FUSE)
    # Stone Tomb is enhanced on floor 1 already, so the plan leaves it out.
    assert plan["enhance2"] == list(B.MARKET_ENHANCE_TWICE)
    assert B.FIRST_UPTIE == ("Stone Tomb", 2) and "Stone Tomb" in tags["enhance2"]
    assert {n for mode in tags.values() for n in mode} <= set(load_market_catalog())
    assert set(tags["fuse"]) | set(tags["enhance2"]) <= set(tags["keep_sell"])
    settings = _built()[2]
    assert settings["market_gifts"]["fuse"] == list(B.MARKET_FUSE)


# --- the page -------------------------------------------------------------

def test_the_preset_and_the_run_agree():
    preset = _preset()
    mirror, team = preset["mirror"], preset["teams"]["Bullet Hell"]
    assert mirror["custom_strategy"] == RC.BULLET_LABEL and mirror["hard_from_floor"] == 4
    order = [RC._SINNER_INDEX[n] for n in team["order"]]
    assert order == RC._BULLET_SINNERS
    assert SP.fresh_teams()["Bullet Hell"]["keyword"] == team["keyword"]
    assert set(SP.fresh_teams()["Bullet Hell"]["exclude"]) == set(team["exclude"])
    assert SP.fresh_teams()["Bullet Hell"]["heal"] == team["heal"] == RC.RUN_HEALS[RC.BULLET_LABEL][1]
    for floor, (key, _name) in RC._BULLET_FLOOR_PACKS.items():
        own = mirror["packs"][str(floor)]
        assert own[key] == "priority" and list(own.values()).count("priority") == 1
    assert "Line3" not in mirror["packs"]["5"]


def test_every_portrait_of_the_sheet_is_there():
    import os
    from gui_v2.presets import PRESETS
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "ImageAssets", "presets")
    for preset in PRESETS:
        for _title, _text, pics in preset["needs"]:
            for pic in pics:
                assert os.path.exists(os.path.join(folder, pic["stem"] + ".png")), pic["stem"]


def test_the_run_sheet_says_what_happens():
    md = dict(_MD, bullet_heal="Rodion", bullet_status="E.G.O Gear",
              market_actions=["Heal", "Fuse"], starter_gift="Stone Tomb")
    sheet = {key: value for _title, rows in RS.md_summary(md) for key, value in rows}
    assert sheet["Team name"] == "E.G.O Gear"
    assert "Fell Bullet" in sheet["Fights"] and "Hollow" in sheet["Fights"]
    assert sheet["Pack search"].startswith("One pack per floor")
    text = repr(RS.md_summary(md))
    assert "Fragment of Conceit" in text and "Enhances Stone Tomb on floor 1" in text
