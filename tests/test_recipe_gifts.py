# SPDX-License-Identifier: GPL-3.0-or-later
"""Gifts that only a recipe gives: the table, their shelf pictures, and what
the shop does for one on the Fuse list. The shop is a made-up one that goes
by the game's rules; the catalogue is the real one."""
import types

import pytest

from tests.test_walpurgis_gifts import NEAREST, _load, _nearest, _read, catalogue  # noqa: F401
from wbcore import mao
from wbcore import market_catalog as MC
from wbcore import shop as S
from wbcore.utils import params as p

# Recipe gifts whose picture came into the catalogue with the table.
NEW = ("Secret Cookbook", "Soothe the Dead", "Purloined Flame", "Hemorrhagic Shock",
       "Coupled Oscillation", "Surging Globe", "Impending Wave", "Cask Spirits", "Insulator",
       "T-5 Perpetual Motion Machine", "T-1 Perpetual Motion Machine", "Uniform - Liu Assoc.")
EFFIGY, RUIN, TRANCE, THRILL = "Eerie Effigy", "Ruin", "Enrapturing Trance", "Thrill"
SHARD, STAKE = "Shard of Apocalypse", "Bone Stake"
BRANCH, REVOLVER = "Thunderbranch", "Broken Revolver"
BATTERY, CUFFS, BUNDLE = "Standard-duty Battery", "Thorny Rope Cuffs", "Talisman Bundle"
# Gifts of other keywords, by tier: two 3s and a 2 make a tier 4, one 3 and two
# 2s a tier 3.
VIOLIN, CROWN, URN, LEDGER = "Broken Violin", "Crown of Thorns", "Golden Urn", "Black Ledger"
# The one recipe with a gift of another keyword in it, a Blunt one.
UNIFORM, NECKTIE, STAR, SUN = "Uniform - Liu Assoc.", "Red Necktie", "Lowest Star", "Polarization"


# --- the table ---------------------------------------------------------------

def test_every_recipe_is_of_gifts_the_scan_knows(catalogue):
    for name, parts in MC.RECIPES.items():
        gifts = [catalogue[n] for n in parts]
        others = [n for n in parts if catalogue[n]["keyword"] != catalogue[name]["keyword"]]
        assert others == ([STAR] if name == UNIFORM else []), name
        # A tier 3 comes of a 2 and a 1, a tier 4 of a 3, another 3 or a 2, and a 1.
        tiers = tuple(g["tier"] for g in gifts)
        assert tiers in {3: ((2, 1),), 4: ((3, 3, 1), (3, 2, 1))}[catalogue[name]["tier"]], name
        assert all(g["sell_path"] for g in [catalogue[name]] + gifts)
        assert all(catalogue[n]["buy_path"] for n in parts if not MC.made_of(n))
    for name, parts in MC.PACK_RECIPES.items():
        assert {name, *parts} <= set(catalogue), name
    used = [n for parts in (*MC.RECIPES.values(), *MC.PACK_RECIPES.values()) for n in parts]
    assert len(used) == len(set(used))                     # no gift goes into two


def test_the_parts_go_down_to_the_last_gift():
    assert MC.made_of(RUIN) == (EFFIGY, BRANCH, REVOLVER) and MC.made_of(THRILL) == ()
    assert MC.recipe_parts([RUIN]) == [EFFIGY, SHARD, STAKE, BRANCH, REVOLVER]
    assert MC.recipe_parts([THRILL]) == []


@pytest.mark.parametrize("keyword", ("burn", "bleed", "tremor", "rupture", "sinking", "poise",
                                     "charge"))
def test_a_status_keyword_starts_with_its_recipes_and_all_that_goes_into_them(keyword):
    tags = MC.starter_tags([keyword])
    plain, *recipes = tags["fuse"]
    assert not MC.made_of(plain) and len(recipes) == 2 and all(map(MC.made_of, recipes))
    assert {n for n in MC.recipe_parts(recipes) if not MC.made_of(n)} <= set(tags["buy"])


def test_the_new_pictures_are_no_other_gifts(catalogue):
    cells = _load(catalogue, "sell_path", (89, 88), 3)
    for name in NEW:
        assert _read(catalogue[name]["sell_path"]).shape[:2] == (89, 88)
        image, template = cells[name]
        assert S._ccoeff_best(image, template)[0] >= 0.99
        score, other = _nearest(name, cells)
        assert score < NEAREST, (name, other, round(score, 3))


# --- the shop ------------------------------------------------------------------

SPOTS = [(x, y) for y in (395, 625) for x in (937, 1167, 1398, 1628)]
PRICE = {1: 150, 2: 200, 3: 250, 4: 400}
RESULT = {frozenset(parts): name for name, parts in MC.RECIPES.items()}


class Shop:
    """What the run owns, the shelves it is shown and its cost. The exact
    gifts of a recipe fuse into its gift, any others into the next of
    `gives`; a `stuck` menu refuses the recipes."""

    def __init__(self):
        self.owned, self.shelves, self.funds, self.stuck = [], [[]], 1000, False
        self.gives, self.fused, self.uptied, self.log = [], [], [], []

    def inventory(self):
        cat, keep, have = MC.load_market_catalog(), p.MARKET_GIFTS.get("keep_fuse") or [], {}
        pool, spare = ({t: [] for t in PRICE} for _ in range(2))
        for name in self.owned:
            if name in keep:
                have["kept:" + name] = (name, 0, 0)
                continue
            pool[cat[name]["tier"]].append((name, 0, 0))
            if cat[name]["keyword"].upper() not in p.TEAM:
                spare[cat[name]["tier"]].append((name, 0, 0))
        return spare, pool, have

    def fuse(self, spots):
        names = [spot[0] for spot in spots]
        spots.clear()
        self.fused.append(set(names))
        got = RESULT.get(frozenset(names))
        if got and self.stuck:
            return
        self.owned = [n for n in self.owned if n not in names] + [got or self.gives.pop(0)]

    def buy(self, spot, funds, **_k):
        name = self.shelves[0][SPOTS.index(spot)]
        price = PRICE[MC.load_market_catalog()[name]["tier"]]
        assert funds == self.funds
        if price > funds:
            return None
        self.funds -= price
        self.shelves[0].remove(name)
        self.owned.append(name)
        self.log.append("buy " + name)
        return self.funds

    def refresh(self):
        p.SHELF_REFRESHES += 1
        self.shelves = self.shelves[1:] or [[]]
        return True


@pytest.fixture
def shop(monkeypatch):
    game = Shop()
    tier = lambda name: MC.load_market_catalog()[name]["tier"]      # noqa: E731
    for name, stand_in in (
            ("now", types.SimpleNamespace(button=lambda *a, **k: False)),
            ("time", types.SimpleNamespace(sleep=lambda s: None, time=lambda: 0.0)),
            ("get_inventory", game.inventory), ("perform_clicks", game.fuse),
            ("_open_fuse_menu", lambda: game.log.append("menu") or True),
            ("_reopen_fuse_menu", lambda: game.log.append("menu again") or True),
            ("_select_fuse_keyword", lambda checks: True), ("close_panel", lambda: None),
            ("_shelf_has_catalog", lambda name: (1, 1) if name in game.owned else None),
            ("update_shelf", lambda: list(game.shelves[0])),
            ("get_shop", lambda shelf: {t: [SPOTS[i] for i, n in enumerate(shelf) if tier(n) == t]
                                        for t in PRICE}),
            ("_shelf_gifts", lambda shelf, names: {n: SPOTS[i] for i, n in enumerate(shelf)
                                                   if n in names}),
            ("_buy_shelf_gift", game.buy), ("new_shelf", game.refresh),
            ("_settled_cost", lambda *a, **k: game.funds), ("balance", lambda: game.funds),
            ("_enhance_catalog", lambda targets, **k: game.uptied.append(list(targets))),
            ("win_moveTo", lambda *a, **k: None),
            ("dump_template_diag", lambda tag, *a, **k: game.log.append("picture " + tag))):
        monkeypatch.setattr(S, name, stand_in)
    for name, value in (("RUN_SCRIPT", ""), ("TEAM", ["RUPTURE"]), ("LVL", 3), ("SUPER", "shop"),
                        ("EXTREME", False), ("WISHMAKING", False), ("MARKET_ACTIONS", None),
                        ("MARKET_GIFTS", {}), ("MARKET_REFRESH_COUNT", 0),
                        ("MARKET_REFRESH_UNTIL_COST", False), ("BUY_EGO_FUEL", True),
                        ("SKIP_EGO_BUYING", False), ("SKIP_EGO_FUSION", False),
                        ("SKIP_EGO_ENHANCING", False), ("SKIP_GIFT_LIST", False),
                        ("CUSTOM_FUSE_DONE", set()), ("CUSTOM_ENHANCE_DONE", {}),
                        ("CUSTOM_FUSE_ACTIVE", False), ("RUN_BOUGHT", set()), ("RUN_HELD", set()),
                        ("RUN_SPENT", set()), ("SWAPS_OPEN", False), ("SHELF_REFRESHES", 0),
                        ("SKILL_REPLACE_ACTIVE", set()), ("FORFEIT_FLOORS", set())):
        monkeypatch.setattr(p, name, value, raising=False)
    return game


def test_the_exact_gifts_are_fused_and_nothing_else(shop):
    shop.owned = [CUFFS, "Lithograph", BUNDLE, BATTERY]
    p.MARKET_GIFTS = {"fuse": [TRANCE]}
    S.run_market(["fuse"])
    assert shop.fused == [{BATTERY, CUFFS, BUNDLE}]
    assert shop.owned == ["Lithograph", TRANCE] and p.CUSTOM_FUSE_DONE == {TRANCE}
    assert p.RUN_SPENT == {BATTERY, CUFFS, BUNDLE}
    S.run_market(["buy", "fuse"])                          # made: no menu, no gift of it bought
    assert shop.log == ["menu"]


def test_a_run_without_a_gift_list_fuses_all_the_same(shop):
    """A user's report: no gift was ever fused. The switch for the list of
    gifts in Stats was off, and fusing hung on it."""
    p.SKIP_GIFT_LIST = True
    shop.owned, shop.gives, shop.funds = [VIOLIN, CROWN, URN], [THRILL], 0
    p.MARKET_GIFTS = {"fuse": [THRILL, TRANCE]}
    assert S._recipes_owed() == [TRANCE]
    S.run_market(["fuse"])
    assert shop.fused == [{VIOLIN, CROWN, URN}] and shop.owned == [THRILL]


def test_a_part_with_a_recipe_of_its_own_comes_first(shop):
    shop.owned = [REVOLVER, SHARD, BRANCH, STAKE]
    p.MARKET_GIFTS = {"fuse": [RUIN]}
    S.run_market(["fuse"])
    assert shop.fused == [{SHARD, STAKE}, {EFFIGY, BRANCH, REVOLVER}]
    assert shop.owned == [RUIN] and p.CUSTOM_FUSE_DONE == {RUIN}
    # One floor on, with the first half made and the rest still missing.
    shop.owned, shop.fused = [SHARD, STAKE], []
    p.CUSTOM_FUSE_DONE, p.RUN_SPENT = set(), set()
    S.run_market(["fuse"])
    assert shop.fused == [{SHARD, STAKE}] and shop.owned == [EFFIGY]
    assert not p.CUSTOM_FUSE_DONE and S._parts_wanted() == [BRANCH, REVOLVER]


def test_a_recipe_waits_for_no_target_that_is_short(shop, caplog):
    shop.owned, shop.funds = [BUNDLE, CUFFS, BATTERY], 0
    p.MARKET_GIFTS = {"fuse": [THRILL, TRANCE]}
    with caplog.at_level("INFO"):
        S.run_market(["fuse"])
    assert shop.fused == [{BATTERY, CUFFS, BUNDLE}] and p.CUSTOM_FUSE_DONE == {TRANCE}
    assert "no more fuel" in caplog.text


def test_what_goes_into_a_recipe_is_no_fuel(shop):
    p.MARKET_GIFTS, shop.funds = {"fuse": [THRILL, RUIN, TRANCE]}, 0
    shop.owned = [BRANCH, BATTERY, SHARD, BUNDLE, VIOLIN, URN]
    S.run_market(["fuse"])
    assert shop.fused == []                                # a tier 3 short, with two in hand
    shop.owned, shop.gives = shop.owned + [CROWN], [THRILL]
    S.run_market(["fuse"])
    assert shop.fused == [{VIOLIN, CROWN, URN}] and p.CUSTOM_FUSE_DONE == {THRILL}
    assert shop.owned == [BRANCH, BATTERY, SHARD, BUNDLE, THRILL]


def test_a_missing_part_is_fused_for_with_gifts_nobody_needs(shop, caplog):
    shop.owned = [CUFFS, VIOLIN, URN, BUNDLE, LEDGER, "Deathseeker", "Harestride"]
    shop.gives = [BATTERY]
    p.MARKET_GIFTS = {"fuse": [TRANCE]}
    with caplog.at_level("INFO"):
        S.run_market(["fuse"])
    assert "fusing for 'Standard-duty Battery', which goes into 'Enrapturing Trance'" in caplog.text
    assert shop.fused == [{VIOLIN, URN, LEDGER}, {BATTERY, CUFFS, BUNDLE}]
    assert p.CUSTOM_FUSE_DONE == {TRANCE}


def test_a_part_of_another_keyword_is_bought_and_never_fused_for(shop, monkeypatch, caplog):
    monkeypatch.setattr(p, "TEAM", ["BURN"])
    p.MARKET_GIFTS = {"fuse": [UNIFORM]}
    shop.owned = [NECKTIE, SUN, VIOLIN, URN, LEDGER, "Four-leaf Clover"]
    with caplog.at_level("INFO"):
        S.run_market(["fuse"])
    assert shop.fused == [] and "'Uniform - Liu Assoc.' still takes Lowest Star" in caplog.text
    shop.shelves = [[STAR]]
    S.run_market(["fuse"])
    assert shop.fused == [{NECKTIE, STAR, SUN}] and p.CUSTOM_FUSE_DONE == {UNIFORM}


def test_the_teams_gifts_and_the_fuel_of_a_target_are_not_spent_on_a_part(shop, monkeypatch):
    monkeypatch.setattr(p, "BUY_EGO_FUEL", False)
    p.MARKET_GIFTS = {"fuse": [TRANCE]}
    shop.owned = [CUFFS, BUNDLE, "Deathseeker", "Fluorescent Lamp", "Harestride"]
    S.run_market(["fuse"])
    assert shop.fused == []                                # gifts of the team's own keyword
    shop.owned = [CUFFS, BUNDLE, VIOLIN, URN, LEDGER]
    p.MARKET_GIFTS = {"fuse": [THRILL, TRANCE]}
    S.run_market(["fuse"])
    assert shop.fused == []                                # Thrill is only a tier 3 short
    p.LVL, shop.gives = 5, [BATTERY]
    S.run_market(["fuse"])                                 # the last shop: no use in keeping them
    assert shop.fused == [{VIOLIN, URN, LEDGER}, {BATTERY, CUFFS, BUNDLE}]


def test_a_recipe_that_fails_is_tried_once_a_shop(shop, caplog):
    shop.owned, shop.stuck = [BATTERY, CUFFS, BUNDLE], True
    p.MARKET_GIFTS = {"fuse": [TRANCE]}
    with caplog.at_level("INFO"):
        S.run_market(["fuse"])
    assert shop.fused == [{BATTERY, CUFFS, BUNDLE}]
    assert "'Enrapturing Trance' did not come of its recipe" in caplog.text
    assert shop.log == ["menu", "picture recipe", "menu again"]
    assert not p.CUSTOM_FUSE_DONE and not p.RUN_SPENT      # they are still there
    shop.stuck = False
    S.run_market(["fuse"])
    assert p.CUSTOM_FUSE_DONE == {TRANCE}


# --- the parts ------------------------------------------------------------------

def test_the_parts_are_bought_after_the_gifts_tagged_buy(shop):
    p.MARKET_GIFTS = {"buy": ["Fluorescent Lamp"], "fuse": [TRANCE]}
    shop.shelves = [[CUFFS, "Nebulizer", BATTERY, "Fluorescent Lamp"]]
    S.run_market(["buy", "fuse"])
    assert shop.log == ["buy Fluorescent Lamp", "buy " + BATTERY, "buy " + CUFFS, "menu"]
    # Without a Buy in the list the Fuse takes them off the shelf first.
    shop.log.clear()
    shop.shelves = [[BUNDLE, "Nebulizer"]]
    S.run_market(["fuse"])
    assert shop.log == ["buy " + BUNDLE, "menu"] and p.CUSTOM_FUSE_DONE == {TRANCE}


def test_a_part_that_is_gone_is_not_bought_again(shop):
    p.MARKET_GIFTS = {"buy": [BUNDLE, SHARD], "fuse": [RUIN, TRANCE]}
    p.RUN_SPENT = {BUNDLE, SHARD, STAKE}
    shop.shelves = [[STAKE, BUNDLE, SHARD, REVOLVER]]
    S.run_market(["buy"])
    assert shop.log == ["buy " + REVOLVER]


@pytest.mark.parametrize("funds, bought", ((500, [BUNDLE, VIOLIN]), (330, [VIOLIN])))
def test_a_fuel_trip_takes_a_part_with_the_cost_the_fuel_leaves(shop, funds, bought):
    p.MARKET_GIFTS, p.LVL = {"fuse": [THRILL, TRANCE]}, 4
    shop.owned, shop.funds, shop.gives = [CROWN, URN], funds, [THRILL]
    shop.shelves = [["Lithograph"], [VIOLIN, BUNDLE]]      # the trip's first refresh is free
    S.run_market(["fuse"])
    assert shop.log == ["menu", *("buy " + n for n in bought), "menu again"]
    assert shop.fused == [{CROWN, VIOLIN, URN}] and p.CUSTOM_FUSE_DONE == {THRILL}
    assert (BUNDLE in shop.owned) == (BUNDLE in bought) == (BUNDLE in p.RUN_BOUGHT)


def test_the_shop_leaves_the_parts_with_the_fuel_buying_off(shop, monkeypatch):
    monkeypatch.setattr(p, "BUY_EGO_FUEL", False)
    p.MARKET_GIFTS = {"buy": [CUFFS], "fuse": [TRANCE]}
    shop.shelves = [[CUFFS, BATTERY, BUNDLE]]
    S.run_market(["buy", "fuse"])
    assert shop.log == ["buy " + CUFFS, "menu"]            # only what is tagged


def test_a_part_tagged_keep_leaves_the_recipe_alone(shop, caplog):
    shop.owned = [BATTERY, CUFFS, BUNDLE]
    shop.shelves = [[SHARD, BRANCH]]
    p.MARKET_GIFTS = {"fuse": [TRANCE], "keep_fuse": [BUNDLE]}
    with caplog.at_level("INFO"):
        S.run_market(["buy", "fuse"])
    assert shop.fused == [] and shop.log == []
    assert "'Enrapturing Trance' is not crafted, Talisman Bundle is tagged Keep" in caplog.text


def test_a_part_is_not_sold_while_its_recipe_is_owed(shop, monkeypatch):
    menus = []
    monkeypatch.setattr(S, "Action", lambda *a, **k: types.SimpleNamespace(
        execute=lambda _c: menus.append("sell")))
    monkeypatch.setattr(S, "_owned_pages", lambda: iter(()))
    p.MARKET_GIFTS = {"fuse": [TRANCE], "sell": [BUNDLE]}
    S.run_market(["sell"])
    assert menus == []
    p.CUSTOM_FUSE_DONE = {TRANCE}
    S.run_market(["sell"])
    assert menus == ["sell"]


def test_a_part_is_uptied_at_the_last_shop_only(shop, monkeypatch, caplog):
    p.MARKET_GIFTS = {"fuse": [TRANCE], "enhance1": [BUNDLE], "enhance2": ["Fluorescent Lamp"]}
    with caplog.at_level("INFO"):
        S.run_market()
    assert shop.uptied == [[("Fluorescent Lamp", 2)]]
    assert "not uptied yet, a recipe takes them: Talisman Bundle" in caplog.text
    both = [("Talisman Bundle", 1), ("Fluorescent Lamp", 2)]
    for name, value in (("LVL", 5), ("FORFEIT_FLOORS", {4}), ("CUSTOM_FUSE_DONE", {TRANCE}),
                        ("SKIP_EGO_FUSION", True)):
        shop.uptied.clear()
        with monkeypatch.context() as m:
            m.setattr(p, name, value)
            S.run_market(["enhance"])
        assert shop.uptied == [both], name
    # A Fuse still to come at the last shop may take it.
    shop.uptied.clear()
    p.LVL = 5
    S.run_market(["enhance", "fuse", "enhance"])
    assert shop.uptied == [[("Fluorescent Lamp", 2)], both]


# --- the scripted runs -------------------------------------------------------------

def test_a_recipe_on_the_mao_runs_list_brings_its_parts():
    plan = mao.market_plan({"fuse": [THRILL, RUIN], "buy": [STAKE], "enhance2": [BRANCH]})
    assert plan["fuse"] == [THRILL, RUIN]
    assert plan["extra"] == [STAKE, SHARD, BRANCH, REVOLVER]
    assert set(plan["keep"]) == {THRILL, RUIN, EFFIGY, SHARD, STAKE, BRANCH, REVOLVER}
    kept = mao.market_plan({"fuse": [RUIN], "keep_fuse": [BRANCH]})
    assert kept["extra"] == [] and kept["keep"] == [BRANCH, RUIN]
