# SPDX-License-Identifier: GPL-3.0-or-later
"""The Mao Normal custom run: Normal up to floor 4, six sinners, damage rate
at the later bosses, the market plan without the two optional gifts, and the
page, the preset and the Settings card it shares with Hard Mao."""

import pytest

from gui_v2 import run_config as RC
from gui_v2 import run_summary as RS
from tests.test_basic_view import page, store  # noqa: F401  (fixtures)
from tests.test_mao import BATTERY, BRANCH, POWDER, SEEKER, TALISMAN, THRILL, WINE, _rows
from wbcore import mao as M
from wbcore.utils import params as p

TEAM = ["Meursault", "Outis", "Ryōshū", "Faust", "Sinclair", "Heathcliff"]
PACKS = {1: "Flat-broke gamblers", 2: "Hell's Chicken", 3: "To be Cleaved",
         4: "Hatred and Despair", 5: "Line 2"}
_MD = {"custom_run": True, "custom_strategy": RC.MAO_NORMAL_LABEL}


def _built(**md):
    return RC.build_md_run(dict(_MD, **md), {}, {})


def test_the_run_is_mao_with_a_plan_of_its_own():
    _count, teams, settings, hard = _built()
    assert settings["run_script"] == "mao" and settings["hard_from_floor"] == 5 and hard
    assert settings["boss_damage_floors"] == [3, 4, 5]
    assert settings["pack_search_floors"] == PACKS
    team = teams[0]
    names, floors = team["priority"]
    assert names == [key for key, _name in RC.run_floor_packs(RC.MAO_NORMAL_LABEL, _MD).values()]
    assert list(floors["TobeCleaved"]) == [3] and list(floors["Line2"]) == [5]
    assert not set(names) & set(team["avoid"][0])
    assert team["sinners"] == [RC._SINNER_INDEX[n] for n in TEAM]
    assert team["affinity"] == [RC._STATUS_INDEX["Rupture"]]


def test_hard_mao_is_as_it_was():
    _count, teams, settings, hard = RC.build_md_run(
        {"custom_run": True, "custom_strategy": RC.MAO_LABEL}, {}, {})
    assert "boss_damage_floors" not in settings and settings["hard_from_floor"] == 1 and hard
    assert len(teams[0]["sinners"]) == 7
    assert settings["pack_search_floors"][3] == "S.E.A."


def test_the_two_runs_keep_a_team_each():
    md = dict(mao_order=["Outis"], mao_exclude=["Outis"], mao_status="Burn",
              mao_normal_order=["Faust", "Ryōshū"], mao_normal_exclude=["Faust"],
              mao_normal_status="Slash")
    normal = _built(**md)[1][0]
    assert normal["sinners"][:2] == [RC._SINNER_INDEX["Faust"], RC._SINNER_INDEX["Ryōshū"]]
    assert normal["swap_exclude"] == [RC._SINNER_INDEX["Faust"]]
    hard = RC.build_md_run(dict(md, custom_run=True, custom_strategy=RC.MAO_LABEL), {}, {})[1][0]
    assert hard["sinners"][0] == RC._SINNER_INDEX["Outis"]
    assert RC.own_team(RC.MAO_NORMAL_LABEL, md)[1] == "Slash"


def test_the_plan_stocks_up_for_two_floors_and_leaves_the_optional_gifts():
    tags, floors = RC.PLANNED_SLOTS["mao_normal"]()
    plan = M.market_plan(tags)
    assert plan["hunt"] == [TALISMAN] and plan["extra"] == []
    assert plan["fuse"] == [THRILL, BRANCH, BATTERY]
    assert plan["levels"] == {TALISMAN: 2, POWDER: 2, THRILL: 2, BRANCH: 2}
    assert not {WINE, SEEKER} & set(plan["keep"]) and M._BOLUS in plan["keep"]
    assert floors == {f: {"steps": {"skip_ego_fusion": True}} for f in ("1", "2")}
    settings = _built()[2]
    assert settings["market_gifts"]["fuse"] == [THRILL, BRANCH, BATTERY]
    assert {f for f, e in settings["market_floors"].items() if e.get("skip_ego_fusion")} == {1, 2}


@pytest.mark.parametrize("floor, node, by_hand, sign", [
    (1, "Normal", True, None), (2, "Boss", False, "winrate_on"), (3, "Boss", False, "damage_on"),
    (3, "Normal", True, None), (4, "Boss", False, "damage_on"), (4, "Normal", False, "winrate_on"),
    (5, "Boss", False, "damage_on"), (5, "Focused", False, "winrate_on")])
def test_how_each_fight_goes(monkeypatch, floor, node, by_hand, sign):
    asked = []
    monkeypatch.setattr(p, "LVL", floor)
    monkeypatch.setattr(p, "NODE_KIND", node)
    monkeypatch.setattr(p, "BOSS_DAMAGE_FLOORS", set(_built()[2]["boss_damage_floors"]))
    monkeypatch.setattr(M, "now", type("N", (), {"button": staticmethod(lambda *a, **k: False)}))
    monkeypatch.setattr(M, "choose_by", asked.append)
    assert M.chains_by_hand() is by_hand
    if not by_hand:
        M._set_win_rate()
        assert asked == [sign]


def test_the_start_summary_says_what_the_run_will_do():
    rows = _rows(RS.md_summary(dict(
        _MD, difficulty="Normal", hard_from_floor=5, skill_replace=RC.swap_seed("mao_normal"),
        behaviour={"swap_max_energy": True}, mao_normal_exclude=TEAM, mao_normal_order=TEAM,
        gift_search=["Heishou Bolus - Mao"])))
    assert rows["Difficulty"] == "Normal, then Hard from floor 5"
    assert rows["Team name"] == "Rupture" and rows["Packs"] == ", ".join(PACKS.values())
    assert rows["Sinner order"].startswith("Meursault, Outis")
    assert "Damage Rate" in rows["Fights"] and rows["Swap exclusion"].count(",") == 5
    assert TALISMAN in rows["Market"] and WINE not in rows["Market"]


def test_the_preset_writes_the_run_and_the_team(page, store):  # noqa: F811
    from gui_v2 import presets as P
    assert P.apply("mao_normal", page._defaults)
    m = store["mirror"]
    assert m["custom_run"] is True and m["custom_strategy"] == RC.MAO_NORMAL_LABEL
    assert m["difficulty"] == "Normal" and m["hard_from_floor"] == 5
    assert m["gift_search"] == ["Heishou Bolus - Mao"] and m["starter_gift"] == POWDER
    assert m["market_gifts_mao_normal"] == RC.PLANNED_SLOTS["mao_normal"]()[0]
    assert set(m["market_floors"]) == {"mao_normal"}
    assert m["skill_replace"] == RC.swap_seed("mao_normal")
    assert {int(f): e["pack"] for f, e in m["pack_search_cfg"]["floors"].items() if e["enabled"]} == PACKS
    team = store["app_settings"]["custom_teams"]["Mao Normal"]
    assert team["order"] == TEAM and set(team["exclude"]) == {*TEAM, "Hong Lu"}
    assert P.active(True, RC.MAO_NORMAL_LABEL) == "mao_normal"
    assert P.floor_code(P.get("mao_normal")["mirror"]) == "4N1H"
    page._restore_state()
    assert page._config_plate.text() == "MAO NORMAL" and page._market_slot == "mao_normal"
    st = page.state()
    assert st["skill_slots"] == {} or "mao_normal" not in st["skill_slots"]
    assert set(st["market_gifts_mao_normal"]["fuse"]) == {THRILL, BRANCH, BATTERY}


def test_the_run_sheet_tells_its_starlight():
    from gui_v2 import presets as P
    from gui_v2.preset_details import _facts
    facts = dict(_facts(P.get("mao_normal")))
    assert facts["Starlight per run"] == "-0.96 to +7.04"
    assert facts["Difficulty"].startswith("4N1H") and facts["Team name"] == "Rupture"
    assert all(preset.get("starlight") for preset in P.PRESETS)


def test_every_unit_of_the_sheet_has_its_picture():
    from pathlib import Path
    from gui_v2 import presets as P
    art = Path(RC.__file__).resolve().parents[1] / "ImageAssets" / "presets"
    for preset in P.PRESETS:
        for _label, _text, units in preset["needs"]:
            assert all((art / (u["stem"] + ".webp")).exists() or (art / (u["stem"] + ".png")).exists()
                       for u in units), preset["key"]
