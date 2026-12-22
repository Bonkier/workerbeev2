# SPDX-License-Identifier: GPL-3.0-or-later
"""Starter tags: what an ordinary run buys, fuses and upties until its tags
are changed, who gets them, and each team's share of a rotation's tags."""
from __future__ import annotations

import json
from copy import deepcopy

import pytest

pytest.importorskip("PySide6")

from tests.test_basic_view import page, store  # noqa: E402,F401
from wbcore.market_catalog import (STARTER_TAGS, load_market_catalog,  # noqa: E402
                                   starter_tags)

TEAMS = [{"name": "Burn", "affinities": ["Burn", "Wrath"]},
         {"name": "Rupture", "affinities": ["Rupture", "Envy"]},
         {"name": "Slash", "affinities": ["Slash"]}]
ROTATION = ("Burn", "Rupture", "Slash")
MODES = ("keep_fuse", "keep_sell", "sell", "buy", "fuse", "enhance1", "enhance2")
OLD_FLOW = {"default_market_workflow": True, "refresh_count": 0,
            "refresh_until_cost": False, "buy_ego_fuel": False}


def _page():
    import gui_v2.mirror_dungeon_page as M
    return M.MirrorDungeonPage()


def _reopened(store):
    """The page of the next start, from what was saved."""
    store["mirror"] = json.loads(json.dumps(store["mirror"]))
    return _page()


# --- the table -------------------------------------------------------------

@pytest.mark.parametrize("keyword", sorted(STARTER_TAGS))
def test_every_starter_gift_is_one_the_shop_can_handle(keyword):
    cat, tags = load_market_catalog(), starter_tags([keyword])
    assert set(tags) == {"buy", "fuse", "enhance2"}
    for mode, names in tags.items():
        assert len(names) == len(set(names)) > 0
        assert {cat[n]["keyword"] for n in names} == {keyword}
        # Bought by its shop picture, crafted and uptied by its owned one.
        picture = "buy_path" if mode == "buy" else "sell_path"
        assert all(cat[n].get(picture) for n in names), mode
    # A plain fusion of a keyword gives a tier 4 of it, uptied first; the
    # recipes of a status keyword give the other two.
    assert [cat[n]["tier"] for n in tags["fuse"]] == [4] * (
        1 if keyword in ("slash", "pierce", "blunt") else 3)
    assert tags["enhance2"][0] == tags["buy"][0] == tags["fuse"][0]


def test_a_team_of_one_attack_type_buys_every_gift_of_it():
    cat = load_market_catalog()
    buy = starter_tags(["Slash"])["buy"]
    assert set(buy) == {n for n, e in cat.items() if e["keyword"] == "slash"}
    assert buy[0] == "Sundered Memory"
    tiers = [cat[n]["tier"] for n in buy[1:]]
    assert tiers == sorted(tiers, reverse=True)


def test_the_keywords_of_a_rotation_come_one_after_the_other():
    burn, rupture = starter_tags(["Burn"]), starter_tags(["Rupture"])
    both = starter_tags(["Burn", "Wrath", "Rupture", "Envy", "Burn"])
    assert both == {m: burn[m] + rupture[m] for m in burn}
    assert starter_tags(["Wrath"]) == starter_tags([]) == {}
    both["buy"].clear()                                # a copy, not the table
    assert starter_tags(["Burn"]) == burn


# --- the page --------------------------------------------------------------

def test_a_fresh_install_starts_with_its_teams_tags(page, store):
    from gui_v2.run_config import build_settings
    g, state = page._market_gallery, page.state()
    want = starter_tags(ROTATION)
    assert {m: v for m, v in g.config().items() if v} == want
    assert state["market_gifts"] == {} and store == {}     # nothing of its own yet
    assert g._start_btn.isHidden()
    assert build_settings(state)["market_gifts"] == want
    assert state["market_controls"] == {"refresh_count": 2, "refresh_until_cost": False,
                                        "buy_ego_fuel": True, "own_keywords": True}
    assert not page._own_keywords_row.isHidden() and page._own_keywords_row.isEnabled()


def test_the_starter_tags_follow_the_teams(page, store):
    page._set_teams([TEAMS[2]])
    assert page._market_gallery.config()["buy"] == starter_tags(["Slash"])["buy"]
    assert not page._own_keywords_row.isEnabled()          # one team: all of them are its own
    page._set_teams([TEAMS[2], {"name": "Bleed", "affinities": ["Bleed"]}])
    want = starter_tags(["Slash", "Bleed"])
    assert {m: v for m, v in page._market_gallery.config().items() if v} == want
    assert page._own_keywords_row.isEnabled()
    assert store["mirror"]["market_gifts"] == {}


def test_a_changed_row_stays_and_the_others_still_follow(page, store):
    from tests.conftest import destroy
    g = page._market_gallery
    g.toggle_tag("buy", "Talisman Bundle")                 # off
    buy = g.config()["buy"]
    assert "Talisman Bundle" not in buy and len(buy) == len(starter_tags(ROTATION)["buy"]) - 1
    assert store["mirror"]["market_gifts"] == {"buy": buy}
    assert not g._start_btn.isHidden()
    page._set_teams([TEAMS[1]])
    assert g.config()["buy"] == buy
    assert g.config()["fuse"] == starter_tags(["Rupture"])["fuse"]
    again = _reopened(store)
    assert again._market_gallery.config() == g.config()
    destroy(again)
    g._start_btn.click()                                   # Starter tags
    assert {m: v for m, v in g.config().items() if v} == starter_tags(["Rupture"])
    assert store["mirror"]["market_gifts"] == {} and g._start_btn.isHidden()


def test_clear_all_stays_cleared(page, store):
    from tests.conftest import destroy
    from gui_v2.run_config import build_settings
    g = page._market_gallery
    g.reset()
    assert store["mirror"]["market_gifts"] == {"buy": [], "fuse": [], "enhance2": []}
    assert not g._start_btn.isHidden()
    again = _reopened(store)
    assert not any(again._market_gallery.config().values())
    assert not any(build_settings(again.state())["market_gifts"].values())
    destroy(again)


def test_an_uptie_put_on_by_hand_takes_the_starter_one_off(page, store):
    from gui_v2.run_config import build_settings
    g = page._market_gallery
    g.toggle_tag("enhance1", "Thrill")                     # an enhance2 starter
    assert "Thrill" not in g.config()["enhance2"]
    gifts = build_settings(page.state())["market_gifts"]
    assert gifts["enhance1"] == ["Thrill"] and "Thrill" not in gifts["enhance2"]


def test_the_link_is_for_what_a_run_starts_with(page):
    from gui_v2.run_config import MAO_LABEL, planned_tags
    g = page._market_gallery
    page._custom_strategy.set_selected(MAO_LABEL)
    page._custom_run.setChecked(True)
    page._sync_run()
    assert page._market_slot == "mao" and g._start_btn.isHidden()
    assert not page._own_keywords_row.isEnabled()          # its plan is its own
    g.toggle_tag("buy", "Trash Crab Brain Wine")           # off
    assert not g._start_btn.isHidden()
    g._start_btn.click()
    assert {m: v for m, v in g.config().items() if v} == {
        m: v for m, v in planned_tags("mao", None).items() if v}
    page._floor_bar._buttons["Floor 2"].click()            # a floor's own start empty
    g.toggle_tag("buy", "Thrill")
    assert g._start_btn.isHidden()


def test_a_page_that_loads_saves_nothing(store):
    from tests.conftest import destroy
    store["mirror"] = {"teams": TEAMS, "market_controls": dict(OLD_FLOW),
                       "market_gifts": dict.fromkeys(MODES, [])}
    before = deepcopy(store)
    pg = _page()
    try:
        assert pg._market_gallery.config()["fuse"] == starter_tags(ROTATION)["fuse"]
        assert store == before
    finally:
        destroy(pg)


# --- the plate ---------------------------------------------------------------

@pytest.mark.parametrize("key", ("hollow", "saikai", "mao"))
@pytest.mark.parametrize("old", ("released", "test version"))
def test_a_preset_keeps_its_name_over_the_change(page, store, key, old):
    """Whoever ran a preset has it on the plate again after the update."""
    from tests.conftest import destroy
    from gui_v2 import presets as P
    assert P.apply(key, page._defaults)
    controls = store["mirror"]["market_controls"]
    controls.pop("own_keywords")
    if old == "released":                                  # the presets switched the old flow off
        controls["default_market_workflow"] = False
        store["mirror"].pop("market_actions", None)
    store["mirror"]["market_gifts"] = dict.fromkeys(MODES, [])
    again = _reopened(store)
    try:
        assert again._config_plate.text() == P.get(key)["title"].upper()
        assert again.state()["market_gifts"] == {}
    finally:
        destroy(again)


# --- settings saved before -----------------------------------------------------

def _upgraded(gifts, controls, **more):
    from gui_v2.run_config import upgraded_market
    saved = {"teams": TEAMS, "market_gifts": gifts, **more}
    if controls is not None:
        saved["market_controls"] = controls
    before = deepcopy(saved)
    got = upgraded_market(saved)
    assert saved == before                                 # what was read stays as read
    assert upgraded_market(got) is got                     # and once is enough
    return got


@pytest.mark.parametrize("controls", (
    None, {}, dict(OLD_FLOW), {"refresh_count": 3}, dict(OLD_FLOW, refresh_count=5),
    dict(OLD_FLOW, default_market_workflow=False)))
def test_whoever_had_no_tag_gets_the_starter_tags(controls):
    from gui_v2.run_config import MARKET_CONTROLS, build_settings
    got = _upgraded(dict.fromkeys(MODES, []), controls)
    assert got["market_gifts"] == {} and got["market_controls"]["own_keywords"] is True
    assert build_settings(got)["market_gifts"] == starter_tags(ROTATION)
    if not controls or controls.get("default_market_workflow"):
        # The old flow bought fuel and refreshed by itself.
        count = max(2, (controls or {}).get("refresh_count", 0))
        assert got["market_controls"] == {**MARKET_CONTROLS, "refresh_count": count}


def test_the_old_flows_own_tags_stay_in_front():
    """The old flow bought by keyword and looked at no Buy tag: what had
    been put on by hand comes first, then what the flow went for."""
    tags = dict(dict.fromkeys(MODES, []), buy=["Lunar Memory", "Thrill"], enhance1=["Fiery Down"],
                keep_sell=["Thorny Path"])
    got = _upgraded(tags, dict(OLD_FLOW))["market_gifts"]
    start = starter_tags(ROTATION)
    assert got["buy"][:2] == tags["buy"] and got["buy"].count("Thrill") == 1
    assert set(got["buy"]) == set(start["buy"]) | {"Lunar Memory"}
    assert got["enhance1"] == ["Fiery Down"] and got["keep_sell"] == ["Thorny Path"]
    assert set(got) == {"buy", "enhance1", "keep_sell"}    # the rest follows the teams


def test_a_run_by_its_tags_alone_stays_as_it_was():
    """With the old flow off the tags were all that counted: nothing is
    added, and every run of the rotation still goes for all of them."""
    from gui_v2.run_config import build_md_run
    tags = dict(dict.fromkeys(MODES, []), buy=["Thrill"])
    off = dict(OLD_FLOW, default_market_workflow=False, refresh_count=4)
    got = _upgraded(tags, off)
    assert got["market_gifts"] == tags
    assert got["market_controls"] == {"refresh_count": 4, "refresh_until_cost": False,
                                      "buy_ego_fuel": False, "own_keywords": False}
    _count, teams, settings, _hard = build_md_run(got, {})
    assert {m: v for m, v in settings["market_gifts"].items() if v} == {"buy": ["Thrill"]}
    assert not any("market_gifts" in team for team in teams.values())


def test_a_setup_of_the_test_version_keeps_its_way_of_buying():
    was = {"refresh_count": 1, "refresh_until_cost": False, "buy_ego_fuel": True}
    got = _upgraded(dict.fromkeys(MODES, []), was)
    assert got["market_controls"] == {**was, "own_keywords": True}
    tagged = _upgraded({"buy": ["Thrill"]}, was)
    assert tagged["market_controls"] == {**was, "own_keywords": True}
    assert tagged["market_gifts"] == {"buy": ["Thrill"]}


# --- each team's share ------------------------------------------------------------

def _state(**more):
    return {"teams": TEAMS, "market_controls": {"own_keywords": True}, **more}


def test_every_run_of_a_rotation_goes_for_its_own_teams_gifts():
    from gui_v2.run_config import build_md_run
    cat = load_market_catalog()
    floors = {"normal": {"3": {"tags": {"buy": ["Downpour", "Thrill"]},
                               "steps": {"skip_restshop": True}},
                         "4": {"steps": {"skip_ego_buying": True}}}}
    own = {"buy": ["Glimpse of Flames", "Lunar Memory", "Thrill", "Downpour"],
           "keep_sell": ["Thrill"]}
    _count, teams, settings, _hard = build_md_run(
        _state(market_gifts=own, market_floors=floors), {})
    shares = [teams[k]["market_gifts"] for k in sorted(teams)]
    # What no team of the rotation is about is everyone's.
    assert [s["buy"] for s in shares] == [
        ["Glimpse of Flames", "Lunar Memory", "Downpour"], ["Lunar Memory", "Thrill", "Downpour"],
        ["Lunar Memory", "Downpour"]]
    for word, share in zip(("burn", "rupture", "slash"), shares):
        assert share["fuse"] == STARTER_TAGS[word]["fuse"]
        assert {cat[n]["keyword"] for n in share["enhance2"]} == {word}
        assert share["keep_sell"] == ["Thrill"]            # a Keep holds for every run
    assert settings["market_gifts"]["buy"] == own["buy"]
    burn = teams[0]["market_floors"]
    assert burn[3]["market_gifts"]["buy"][0] == "Downpour" and burn[3]["skip_restshop"]
    assert "Thrill" not in burn[3]["market_gifts"]["buy"]
    assert teams[1]["market_floors"][3]["market_gifts"]["buy"][:2] == ["Downpour", "Thrill"]
    assert burn[4] == {"skip_ego_buying": True}


@pytest.mark.parametrize("change", (
    {"market_controls": {"own_keywords": False}}, {"market_controls": {}},
    {"teams": TEAMS[:1]}, {"teams": [TEAMS[0], dict(TEAMS[0], name="Again")]},
    {"teams": [TEAMS[0], {"name": "Sins", "affinities": ["Wrath"]}]}))
def test_there_is_nothing_to_share_out(change):
    from gui_v2.run_config import build_md_run, shares_tags
    md = dict(_state(), **change)
    assert not shares_tags(md)
    _count, teams, settings, _hard = build_md_run(md, {})
    assert not any("market_gifts" in team for team in teams.values())
    assert settings["market_gifts"]["buy"]


def test_a_scripted_run_has_its_own_tags_whatever_the_rotation_is():
    from gui_v2.run_config import MAO_LABEL, build_md_run, planned_tags
    _count, teams, settings, _hard = build_md_run(
        _state(custom_run=True, custom_strategy=MAO_LABEL), {})
    assert settings["market_gifts"] == planned_tags("mao", None)
    assert not any("market_gifts" in team for team in teams.values())


def test_the_bot_shops_with_the_tags_of_the_team_it_takes(monkeypatch):
    from gui_v2.run_config import build_md_run
    from wbcore import bot as B
    from wbcore import shop as S
    from wbcore.utils import params as p
    floors = {"normal": {"2": {"tags": {"buy": ["Thrill"]}}}}
    _count, teams, settings, hard = build_md_run(_state(market_floors=floors), {})
    names = ("HARD", "EXTREME", "TEAM", "NAME_ORDER", "DUPLICATES", "GIFTS", "SELECTED",
             "SWAP_EXCLUDE", "PRIORITY_INPUT", "AVOID_INPUT", "PICK", "IGNORE", "PICK_ALL",
             "KEYWORDLESS", "MARKET_GIFTS", "MARKET_FLOORS", "SHOP_RUNWIDE", "LVL", "MARKET_ACTIONS")
    for name in names:
        monkeypatch.setattr(p, name, deepcopy(getattr(p, name, None)), raising=False)
    p.HARD, p.EXTREME = hard, False
    p.MARKET_GIFTS, p.MARKET_FLOORS = dict(settings["market_gifts"]), settings["market_floors"]
    S.snapshot_runwide()
    for key, word in ((0, "burn"), (1, "rupture"), (2, "slash"), (0, "burn")):
        B.set_team(key, teams, {})
        for floor in (1, 2):
            S.apply_floor_config(floor)
            assert p.MARKET_GIFTS["fuse"] == STARTER_TAGS[word]["fuse"], (word, floor)
            first = p.MARKET_GIFTS["buy"][0]
            assert (first == "Thrill") is (word == "rupture")
    # A rotation that shares nothing out leaves the run-wide tags alone.
    plain = {k: {n: v for n, v in t.items() if not n.startswith("market_")}
             for k, t in teams.items()}
    held = p.MARKET_GIFTS
    B.set_team(1, plain, {})
    assert p.MARKET_GIFTS is held
