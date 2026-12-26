# SPDX-License-Identifier: GPL-3.0-or-later
"""The Thrillvade custom run: every floor on Normal, six sinners who only
dodge once the shop has made Thrill, a shop that spends on that gift first,
and what the builder, the preset, the page and the run sheet make of it."""
import types

import numpy as np
import pytest

from gui_v2 import run_config as RC
from gui_v2 import run_summary as RS
from tests.test_basic_view import page, store  # noqa: F401  (fixtures)
from tests.test_forfeit_floor import floor  # noqa: F401  (fixture)
from tests.test_mao import _pick_run, _rows, one_turn, rewards, shop  # noqa: F401  (fixtures)
from wbcore import aim, battle, hollow
from wbcore import grab as G
from wbcore import mao as M
from wbcore import pack as P
from wbcore import shop as S
from wbcore import thrill as T
from wbcore.market_catalog import RUN_ACTIONS, load_market_catalog
from wbcore.utils import params as p

TEAM = ["Outis", "Ryōshū", "Yi Sang", "Hong Lu", "Faust", "Don Quixote"]
PACKS = {1: "Flat-broke gamblers", 2: "Hell's Chicken", 3: "Emotional Craving",
         4: "Addicting Lust", 5: "Degraded Gloom"}
# The packs of the sheet, best first, by the names the pack reader uses.
GOOD = {1: ["FlatbrokeGamblers", "TheForgotten", "NagelundHammer", "NestWorkshopandTechnology"],
        2: ["HellsChicken", "NestWorkshopandTechnology", "SEA", "FlatbrokeGamblers", "TobePierced"],
        3: ["EmotionalCraving", "EmotionalSeduction", "TobePierced"],
        4: ["AddictingLust", "TreadwheelSloth", "DegradedGloom"],
        5: ["DegradedGloom", "TreadwheelSloth", "AddictingLust"]}
ROW = [596, 718, 840, 962, 1084, 1206]
_MD = {"custom_run": True, "custom_strategy": RC.THRILL_LABEL}


def _built(**md):
    return RC.build_md_run(dict(_MD, **md), {}, {})


# --- what the page hands over ------------------------------------------------

def test_every_floor_is_normal_and_every_pack_of_the_sheet_counts():
    _count, teams, settings, hard = _built()
    assert settings["run_script"] == "thrill" and hard is False
    assert settings["hard_from_floor"] == 99 and settings["pack_search_floors"] == PACKS
    team = teams[0]
    pins = team["priority"][1]
    for floor, good in GOOD.items():
        on_it = {key: place[floor] for key, place in pins.items() if floor in place}
        assert sorted(on_it, key=on_it.get) == good
    assert not set(pins) & set(team["avoid"][0])
    assert team["sinners"] == [RC._SINNER_INDEX[n] for n in TEAM]
    assert team["affinity"] == [RC._STATUS_INDEX["Rupture"]]


def test_a_floor_switched_to_hard_is_the_users():
    settings, hard = _built(hard_from_floor=5)[2:]
    assert settings["hard_from_floor"] == 5 and hard is True


def test_the_graces_are_the_four_of_the_sheet():
    assert RC.PRESET_GRACES[RC.THRILL_LABEL] == [
        "Star of the Beginning", "Interstellar Travel", "Star Shower", "Perfected Possibility"]


def test_the_plan_crafts_thrill_and_buys_by_the_floor():
    tags, floors = RC.PLANNED_SLOTS["thrill"]()
    plan = M.market_plan(tags)
    assert plan["fuse"] == [T.THRILL] and plan["hunt"] == [] and plan["extra"] == []
    assert list(plan["levels"].items()) == [
        (n, 2) for n in (T.THRILL, T.LASSO, T.VIAL, T.NIXIE, T.DOWNPOUR)]
    assert {f: e["tags"]["buy"] for f, e in floors.items()} == {
        "2": [T.VIAL, T.NIXIE], "3": [T.VIAL, T.NIXIE], "4": [T.VIAL, T.NIXIE, T.DOWNPOUR]}
    assert set(plan["keep"]) | {T.FODDER} <= set(load_market_catalog())


def test_the_start_summary_says_what_the_run_will_do():
    rows = _rows(RS.md_summary(dict(
        _MD, difficulty="Normal", hard_from_floor=0, behaviour={"swap_max_energy": True},
        thrill_order=TEAM, thrill_exclude=TEAM, starter_gift=T.LASSO)))
    assert rows["Difficulty"] == "Normal on every floor" and rows["Packs"] == ", ".join(PACKS.values())
    assert rows["Sinner order"].startswith("Outis, Ryōshū")
    assert "defense skills" in rows["Fights"] and "floor 3 on" in rows["Shop heals"]
    assert rows["Market"].startswith("Spends everything on Thrill first")
    assert "Downpour on floor 4" in rows["Market"]


def test_the_preset_writes_the_run_and_the_team(page, store):  # noqa: F811
    from gui_v2 import presets as P
    from gui_v2.preset_details import _facts
    assert P.apply("thrill", page._defaults)
    m = store["mirror"]
    assert m["custom_run"] is True and m["custom_strategy"] == RC.THRILL_LABEL
    assert m["difficulty"] == "Normal" and m["hard_from_floor"] == 0
    assert m["starter_gift"] == T.LASSO and m["gift_search"] == []
    assert {int(f): e["pack"] for f, e in m["pack_search_cfg"]["floors"].items() if e["enabled"]} == PACKS
    team = store["app_settings"]["custom_teams"]["Thrillvade"]
    assert team["order"] == TEAM and set(team["exclude"]) == set(TEAM)
    assert P.floor_code(P.get("thrill")["mirror"]) == "5N"
    assert dict(_facts(P.get("thrill")))["Starlight per run"] == "+15.24"
    page._restore_state()
    assert page._config_plate.text() == "THRILLVADE" and page._market_slot == "thrill"
    assert not any(page._floor_is_hard(f) for f in range(1, 6))


def test_picking_the_run_by_hand_leaves_no_floor_on_hard(page):  # noqa: F811
    _pick_run(page, RC.IDEAL_LABEL)
    assert all(page._floor_is_hard(f) for f in range(1, 6))
    _pick_run(page, RC.THRILL_LABEL)
    assert not any(page._floor_is_hard(f) for f in range(1, 6))
    assert page.state()["hard_from_floor"] == 0


# --- the fights --------------------------------------------------------------

@pytest.fixture
def fight(monkeypatch):
    """One turn with every input written down. `chosen` is which card of a
    column is the chosen one: "U" the upper, "l" the lower, None for a sinner
    who cannot act."""
    log = {"did": [], "chosen": dict.fromkeys(ROW, "l"), "started": True, "misses": 0, "given": False}

    def onto(cards):
        log["did"].append(("aim", [x for x, _y in cards]))
        for at, card in enumerate(cards):
            if at >= log["misses"]:
                log["chosen"][min(ROW, key=lambda x: abs(aim.card(x, True)[0] - card[0]))] = "l"
        log["misses"] = 0
        return True
    did = log["did"].append
    for where, name, value in (
            (hollow, "win_rate", lambda: did("win rate")),
            (hollow, "execute_and_hold", lambda *a, **k: did("enter") or log["given"]),
            (aim, "portraits", lambda: list(ROW)),
            (aim, "chosen_card", lambda x: log["chosen"][x] and ((x, 0), log["chosen"][x] == "l")),
            (aim, "onto_the_boss", onto),
            (aim, "win_click", lambda x, y, **k: did(("portrait", x))),
            (T, "win_click", lambda x, y, **k: did(("portrait", x))),
            (aim.time, "sleep", lambda s: None),
            (battle, "chain", lambda *a, **k: did(("chain", k))),
            (battle, "chain_started", lambda: log["started"]),
            (battle, "hold_through_turn", lambda: did("hold"))):
        monkeypatch.setattr(where, name, value)
    monkeypatch.setattr(p, "THRILL_TURN", 0)
    monkeypatch.setattr(p, "THRILL_LEFT", False)
    monkeypatch.setattr(p, "MAO_OWNED", {T.THRILL, T.LASSO})
    return log


def _aimed(*columns):
    return ("aim", [aim.card(x, True)[0] for x in columns])


@pytest.mark.parametrize("gears", [(), ((100, 800), (1300, 800))])
def test_without_thrill_win_rate_takes_the_turn(fight, monkeypatch, gears):
    monkeypatch.setattr(p, "MAO_OWNED", {T.LASSO})
    T.own_turn(*gears)
    assert fight["did"] == ["win rate", "enter"] and p.THRILL_TURN == 1


def test_everybody_dodges_along_the_lower_row(fight):
    T.own_turn((100, 800), (1300, 800))
    assert fight["did"] == [("portrait", x) for x in ROW] + [("chain", {"lower_row": True}), "hold"]


def test_a_chain_the_game_drops_is_still_played(fight):
    fight["started"] = False
    T.own_turn((100, 800), (1300, 800))
    assert fight["did"][-1] == "enter"


def test_in_a_focused_fight_whoever_would_attack_is_aimed(fight):
    fight["chosen"].update({596: "U", 962: "U", 1206: None})
    T.own_turn()
    assert fight["did"] == ["win rate", *(("portrait", x) for x in ROW), _aimed(596, 962), "enter"]


def test_a_card_that_did_not_take_is_aimed_once_more(fight):
    fight["chosen"].update({596: "U", 962: "U"})
    fight["misses"] = 1
    T.own_turn()
    assert fight["did"][-3:] == [_aimed(596, 962), _aimed(596), "enter"]


def test_a_turn_not_everybody_has_a_card_for_goes_by_win_rate(fight, monkeypatch):
    monkeypatch.setattr(aim, "onto_the_boss", lambda cards: False)
    T.own_turn()
    assert fight["did"][-2:] == ["win rate", "enter"]


def test_dodges_win_rate_passed_over_are_not_clicked_away(fight, monkeypatch):
    fight["given"], fight["started"] = True, False
    T.own_turn((100, 800), (1300, 800))
    assert p.THRILL_LEFT
    fight["did"].clear()
    T.own_turn((100, 800), (1300, 800))
    assert not any(step[0] == "portrait" for step in fight["did"])
    fight["did"].clear()
    fight["given"] = False
    fight["chosen"].update(dict.fromkeys(ROW, "U"))
    fight["chosen"][718] = "l"                      # an attack, or it had not been chosen
    T.own_turn()
    assert fight["did"] == ["win rate", ("portrait", 718), _aimed(*(x for x in ROW if x != 718)), "enter"]
    assert not p.THRILL_LEFT
    monkeypatch.setattr(aim, "onto_the_boss", lambda cards: False)
    T.own_turn()
    assert p.THRILL_LEFT
    T.begin_battle()
    assert not p.THRILL_LEFT


def test_the_chain_follows_the_lower_row(monkeypatch):
    at, held = [], []
    monkeypatch.setattr(battle, "win_moveTo", lambda *a, **k: at.append(a[0] if len(a) == 1 else a))
    monkeypatch.setattr(battle, "gui", types.SimpleNamespace(
        mouseDown=lambda: held.append("down"), mouseUp=lambda: held.append("up")))
    monkeypatch.setattr(battle, "skill3_columns", lambda *a: pytest.fail("nothing to compare"))
    monkeypatch.setattr(p, "MOUSE_SPEED", 170)
    battle.chain((300, 850), (300 + 140 + 115 * 6, 850), None, lower_row=True)
    assert len(at) == 8 and len({y for _x, y in at[1:7]}) == 1 and held == ["down", "up"]
    assert at[1][1] == 850 - 46 + 190


def test_the_fight_loop_hands_the_turns_over(one_turn, monkeypatch):  # noqa: F811
    turns = one_turn["turns"]

    def own(*gears):
        turns.append(len(gears))
        one_turn["shown"] = one_turn["after"].pop(0)
    monkeypatch.setattr(T, "own_turn", own)
    monkeypatch.setattr(p, "RUN_SCRIPT", "thrill")
    monkeypatch.setattr(p, "THRILL_TURN", 4)
    assert battle.fight() is True
    assert turns == [2] and p.THRILL_TURN == 0


# --- the reward screen -------------------------------------------------------------

@pytest.fixture
def loot(rewards, monkeypatch):  # noqa: F811
    monkeypatch.setattr(T, "win_click", lambda at, **k: rewards["clicks"].append(at[0]))
    monkeypatch.setattr(G, "_take", lambda image, owned_x, taken: rewards["clicks"].append("usual") or image)
    monkeypatch.setattr(p, "MARKET_GIFTS", RC.thrill_market_seed()[0])
    return rewards


def test_the_first_free_gift_is_the_fuel_for_thrill(loot):
    loot["gifts"] = {T.FODDER: 900}
    taken = []
    T.free_pick(loot["image"], [], taken)
    assert taken == [900] and loot["clicks"] == [900]
    p.MAO_OWNED = {T.THRILL}                          # crafted already: nothing to feed
    T.free_pick(loot["image"], [], [])
    assert loot["clicks"] == [900, "usual"]


def test_a_gift_of_the_plan_comes_before_the_fuel(loot):
    loot["gifts"] = {T.FODDER: 900, T.THRILL: 400}
    T.free_pick(loot["image"], [], [])
    assert loot["clicks"] == [400]


def test_with_trials_on_offer_the_lowest_max_hp_is_taken(loot, monkeypatch):
    loot.update(trials=[(400, "Growth"), (900, "Headstrong")], numerals={400: 1})
    monkeypatch.setattr(G, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name in ("EGObin", "trials")))
    monkeypatch.setattr(G, "now_click", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(G.LocateRGB, "locate_all", lambda *a, **k: [])
    monkeypatch.setattr(G, "screenshot", lambda region=None: loot["image"].copy())
    monkeypatch.setattr(G, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setattr(G, "_PICKS", {"at": 0.0, "taken": []})
    for name, value in (("RUN_SCRIPT", "thrill"), ("HARD", False), ("EXTREME", False)):
        monkeypatch.setattr(p, name, value)
    assert G.grab_EGO() is True
    assert loot["clicks"] == [900]


# --- the shop ------------------------------------------------------------------------

@pytest.fixture
def store_visit(shop, monkeypatch):  # noqa: F811
    """The shop of the Mao tests under this run's tags. A sold gift brings
    60 cost, and an uptie the cost does not cover is not made."""
    shop["owned"] = {T.LASSO}
    shop["spare"] = {1: 3, 2: 1, 3: 0, 4: 0}

    def sell(gifts, tiers=(2, 1, 3, 4), limit=None):
        while shop["funds"] < sum(gifts.values()):
            tier = next((t for t in tiers if shop["spare"][t]), None)
            if tier is None:
                return False
            shop["spare"][tier] -= 1
            shop["funds"] += 60
            shop["done"].append("sell %d" % tier)
        return True

    def enhance(targets, sure=False):
        for name, level in targets:
            for want in range(level, p.CUSTOM_ENHANCE_DONE.get(name, 0), -1):
                bill = S._uptie_reserve([(name, want)], p.CUSTOM_ENHANCE_DONE)
                if bill <= shop["funds"]:
                    shop["funds"] -= bill
                    p.CUSTOM_ENHANCE_DONE[name] = want
                    shop["done"].append("uptie %s to %d" % (name, want))
                    break
    monkeypatch.setattr(S, "_enhance_catalog", enhance)
    monkeypatch.setattr(S, "sell", sell)
    monkeypatch.setattr(S, "revive_idiots", lambda: shop["done"].append("revive"))
    monkeypatch.setattr(S, "heal_all", lambda: shop["done"].append("heal"))
    tags, floors = RC.thrill_market_seed()

    def visit(floor, funds, crafts=(), dead=0):
        shop.update(funds=funds, crafts=set(crafts))
        del shop["done"][:]
        for name, value in (("RUN_SCRIPT", "thrill"), ("LVL", floor), ("DEAD", dead), ("SKIP_EGO_FUSION", False),
                            ("SHELF_REFRESHES", 0),
                            ("MARKET_GIFTS", {**tags, **floors.get(str(floor), {}).get("tags", {})})):
            setattr(p, name, value)
        S.run_market(list(RUN_ACTIONS["thrill"]))
        return shop["done"]
    return visit


def test_no_cost_goes_to_an_uptie_before_thrill_is_there(store_visit):
    assert store_visit(1, 300) == ["craft"]


def test_thrill_is_uptied_first_and_the_rest_is_sold_for_it(store_visit):
    done = store_visit(1, 250, crafts=[T.THRILL])
    assert done == ["craft", "sell 1", "uptie Thrill to 2", "sell 1", "sell 1", "sell 2",
                    "uptie Barbed Lasso to 2"]
    assert p.CUSTOM_ENHANCE_DONE == {T.THRILL: 2, T.LASSO: 2}


def test_what_the_cost_does_not_reach_waits_for_the_next_shop(store_visit, shop):  # noqa: F811
    shop["spare"] = {1: 1, 2: 0, 3: 0, 4: 0}
    assert store_visit(1, 250, crafts=[T.THRILL]) == ["craft", "sell 1", "uptie Thrill to 2"]
    assert store_visit(2, 190)[0] == "uptie Barbed Lasso to 2"


def test_the_other_gifts_are_bought_once_nothing_is_owed(store_visit, shop):  # noqa: F811
    p.MAO_OWNED = {T.THRILL}
    shop["owned"].add(T.THRILL)
    p.CUSTOM_ENHANCE_DONE.update({T.THRILL: 2, T.LASSO: 2})
    shop["shelves"] = [{"t1": 150}, {T.VIAL: 250, "t2": 200}]
    done = store_visit(3, 1200)
    assert done[:3] == ["heal", "refresh 0", "buy " + T.VIAL]
    assert "uptie %s to 2" % T.VIAL in done and "buy t2" not in done


def test_refreshes_are_paid_only_for_what_the_vial_needs(store_visit, shop):  # noqa: F811
    p.MAO_OWNED = {T.THRILL}
    shop["owned"].add(T.THRILL)
    p.CUSTOM_ENHANCE_DONE.update({T.THRILL: 2, T.LASSO: 2})
    shop["shelves"] = [{"t1": 150}] * 8
    # Without the Vial: the shelf, the free refresh, and nothing sold.
    assert store_visit(2, 300) == ["refresh 0"]
    p.MAO_OWNED.add(T.VIAL)
    shop["owned"].add(T.VIAL)
    p.CUSTOM_ENHANCE_DONE[T.VIAL] = 2
    assert store_visit(2, 460) == ["sell 1", "sell 1", "sell 1", "sell 2", "refresh 0",
                                   "Tremor 105", "Tremor 120", "Tremor 135", "Tremor 150"]


@pytest.mark.parametrize("floor, dead, did", [
    (1, 0, []), (1, 2, ["revive", "heal"]), (3, 0, ["heal"]), (5, 1, ["revive", "heal"])])
def test_who_a_shop_heals(store_visit, shop, floor, dead, did):  # noqa: F811
    p.RUN_SCRIPT, p.LVL, p.DEAD = "thrill", floor, dead
    S._heal_turn()
    assert shop["done"] == did


# --- the pack screen ---------------------------------------------------------------------

@pytest.mark.parametrize("script, only", [("thrill", None), ("ideal", "HellsChicken")])
def test_any_pack_of_the_sheet_is_taken_on_sight(floor, monkeypatch, script, only):  # noqa: F811
    seen = []
    monkeypatch.setattr(P, "_configured_search_candidates", lambda level: [("ps_x", "HellsChicken")])
    monkeypatch.setattr(P, "_evaluate_packs", lambda level, regions, skip, skips, **k: seen.append(k["only"]) or 1)
    monkeypatch.setattr(p, "RUN_SCRIPT", script)
    monkeypatch.setattr(p, "FORFEIT_FLOORS", set())
    assert P.pack() is True and seen[0] == only


@pytest.mark.parametrize("offered, taken", [
    (("Normal", "Focused", None), "Normal"), (("Normal", "Focused", "Event"), "Event"),
    (("Risky", "Focused", None), "Risky"), (("Miniboss", None, "Focused"), "Focused")])
def test_the_way_through_a_floor(monkeypatch, offered, taken):
    from wbcore import move as V
    monkeypatch.setattr(p, "LVL", 3)
    monkeypatch.setattr(p, "RUN_SCRIPT", "thrill")
    assert V.next_step([list(offered)], []) == (offered.index(taken), taken)
    # A focused fight further on counts as well.
    assert V.next_step([["Normal", "Risky"], ["Focused", "Normal"]], [])[1] == "Risky"
