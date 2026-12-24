# SPDX-License-Identifier: GPL-3.0-or-later
"""A shop visit as the user's list of actions: what runs, in which order and
with which gifts, with the screen stubbed."""
import types

import pytest

from wbcore import shop as S
from wbcore.utils import params as p

TIERS = {"Alpha": 1, "Bravo": 2, "Coral": 3, "Delta": 4, "Echo": 2}


@pytest.fixture
def visit(monkeypatch):
    """A run without a script of its own. log["shelves"]: what each shelf
    sells, {gift: price}; log["owned"]: what the run has."""
    log = {"funds": 1000, "shelves": [{}], "at": 0, "owned": [], "done": [], "stuck": set(),
           "session": [], "uptied": []}

    def shelf():
        while len(log["shelves"]) <= log["at"]:
            log["shelves"].append({})
        return log["shelves"][log["at"]]

    def spots(names):
        # A shelf moves up with every purchase.
        return {n: (100 * i, 0) for i, n in enumerate(shelf()) if n in names}

    def buy(pos, funds, **_k):
        name = list(shelf())[pos[0] // 100]
        assert funds == log["funds"]
        if name in log["stuck"] or shelf()[name] > log["funds"]:
            log["done"].append("stuck " + name)
            return None
        log["funds"] -= shelf().pop(name)
        log["owned"].append(name)
        log["done"].append("buy " + name)
        return log["funds"]

    def refresh():
        p.SHELF_REFRESHES += 1
        log["at"] += 1
        log["done"].append("refresh")
        return True

    def session(names, done, **k):
        log["session"].append(dict(k, names=list(names),
                                   kept=list(p.MARKET_GIFTS["keep_fuse"])))
        log["done"].append("fuse")
    monkeypatch.setattr(S, "update_shelf", lambda: None)
    monkeypatch.setattr(S, "_shelf_gifts", lambda _s, names: spots(names))
    monkeypatch.setattr(S, "_buy_shelf_gift", buy)
    monkeypatch.setattr(S, "_settled_cost", lambda *a, **k: log["funds"])
    monkeypatch.setattr(S, "balance", lambda: log["funds"])
    monkeypatch.setattr(S, "new_shelf", refresh)
    monkeypatch.setattr(S, "_fuse_session", session)
    monkeypatch.setattr(S, "_enhance_catalog", lambda targets, **k: (
        log["uptied"].append(list(targets)), log["done"].append("enhance")))
    monkeypatch.setattr(S, "do_skill_replace", lambda: log["done"].append("swap"))
    monkeypatch.setattr(S, "close_panel", lambda: log["done"].append("close"))
    import wbcore.market_catalog as MC
    monkeypatch.setattr(MC, "load_market_catalog",
                        lambda: {n: {"tier": t, "keyword": "poise"} for n, t in TIERS.items()})
    for name, value in (("RUN_SCRIPT", ""), ("LVL", 3), ("SUPER", "shop"), ("EXTREME", False),
                        ("MARKET_ACTIONS", None), ("MARKET_GIFTS", {}), ("MARKET_REFRESH_COUNT", 0),
                        ("MARKET_REFRESH_UNTIL_COST", False), ("BUY_EGO_FUEL", True),
                        ("SKIP_EGO_BUYING", False), ("SKIP_EGO_FUSION", False),
                        ("SKIP_EGO_ENHANCING", False), ("SKIP_EGO_CHECK", False),
                        ("CUSTOM_FUSE_DONE", set()), ("CUSTOM_ENHANCE_DONE", {}),
                        ("RUN_BOUGHT", set()), ("SWAPS_OPEN", False), ("SHELF_REFRESHES", 0),
                        ("SKILL_REPLACE_ACTIVE", set())):
        monkeypatch.setattr(p, name, value, raising=False)
    return log


# --- the list ------------------------------------------------------------------

def test_the_usual_order_stands_until_one_is_set(visit):
    assert S.visit_actions() == ["swap", "heal", "buy", "fuse", "sell", "enhance"]
    p.MARKET_ACTIONS = ["enhance", "buy", "dance", "enhance"]
    assert S.visit_actions() == ["enhance", "buy", "enhance"]       # one may stand twice
    p.MARKET_ACTIONS = []
    assert S.visit_actions() == []                                  # nothing to do is a choice


def test_the_actions_run_in_the_order_they_are_in(visit):
    p.MARKET_GIFTS = {"buy": ["Alpha"], "fuse": ["Delta"], "enhance2": ["Bravo"]}
    visit["shelves"] = [{"Alpha": 150}]
    S.run_market()
    assert visit["done"] == ["swap", "buy Alpha", "fuse", "enhance"]
    visit.update(done=[], shelves=[{"Alpha": 150}], at=0)
    p.MARKET_ACTIONS, p.RUN_BOUGHT = ["enhance", "fuse", "buy", "enhance", "swap"], set()
    S.run_market()
    assert visit["done"] == ["enhance", "fuse", "buy Alpha", "enhance", "swap"]
    visit["done"].clear()
    S.run_market([])
    assert visit["done"] == []


def test_one_action_failing_leaves_the_others_standing(visit, monkeypatch, caplog):
    def broken(*_a, **_k):
        raise RuntimeError("the menu went away")
    p.MARKET_GIFTS = {"fuse": ["Delta"], "enhance1": ["Bravo"]}
    monkeypatch.setattr(S, "_fuse_session", broken)
    with caplog.at_level("WARNING"):
        S.run_market()
    assert visit["done"] == ["swap", "close", "enhance"]
    assert "Market: fuse errored: the menu went away" in caplog.text

    def stopped(*_a, **_k):
        raise S.StopExecution()
    monkeypatch.setattr(S, "_fuse_session", stopped)
    with pytest.raises(S.StopExecution):                            # Stop is no error to pass over
        S.run_market()


def test_the_steps_switched_off_stay_off_wherever_they_stand(visit, monkeypatch):
    p.MARKET_GIFTS = {"buy": ["Alpha"], "fuse": ["Delta"], "enhance2": ["Bravo"]}
    visit["shelves"] = [{"Alpha": 150}]
    for flag in ("SKIP_EGO_BUYING", "SKIP_EGO_FUSION", "SKIP_EGO_ENHANCING"):
        monkeypatch.setattr(p, flag, True)
    S.run_market()
    assert visit["done"] == ["swap"]


# --- buy -------------------------------------------------------------------------

def test_the_gifts_are_bought_in_the_order_they_were_put_in(visit):
    """The report: bought alphabetically, not as listed."""
    p.MARKET_GIFTS = {"buy": ["Echo", "Alpha", "Coral"]}
    visit["shelves"] = [{"Alpha": 150, "Bravo": 200, "Coral": 250, "Echo": 200}]
    S.run_market(["buy"])
    assert visit["done"] == ["buy Echo", "buy Alpha", "buy Coral"]
    assert p.RUN_BOUGHT == {"Echo", "Alpha", "Coral"} and visit["funds"] == 400


def test_a_gift_further_down_is_bought_without_the_ones_before_it(visit, caplog):
    """The report: the next gift on the list was not bought while an
    earlier one was not owned, although the shop had it."""
    p.MARKET_GIFTS = {"buy": ["Echo", "Delta", "Bravo", "Coral"]}
    visit["shelves"] = [{"Coral": 250, "Bravo": 200}]               # neither Echo nor Delta
    S.run_market(["buy"])
    assert visit["done"] == ["buy Bravo", "buy Coral"]
    # Nor does one that is too dear, or will not sell, hold back the rest.
    visit.update(funds=460, done=[], stuck={"Echo"},
                 shelves=[{"Alpha": 150, "Delta": 600, "Echo": 200, "Coral": 250}])
    p.MARKET_GIFTS, p.RUN_BOUGHT = {"buy": ["Delta", "Echo", "Coral", "Alpha"]}, set()
    with caplog.at_level("INFO"):
        S.run_market(["buy"])
    assert visit["done"] == ["stuck Delta", "stuck Echo", "buy Coral", "buy Alpha"]
    visit.update(funds=200, done=[], stuck=set(), shelves=[{"Alpha": 150, "Delta": 400}])
    p.RUN_BOUGHT = set()
    with caplog.at_level("INFO"):
        S.run_market(["buy"])
    assert visit["done"] == ["buy Alpha"]                            # 400 is not even tried
    assert "'Delta' is on the shelf, but 200 cost does not cover it" in caplog.text


def test_the_shelf_is_refreshed_as_often_as_set_and_no_longer_than_needed(visit):
    p.MARKET_GIFTS = {"buy": ["Echo", "Alpha"]}
    p.MARKET_REFRESH_COUNT = 3
    visit["shelves"] = [{}, {"Alpha": 150}, {}, {"Echo": 200}, {}]
    S.run_market(["buy"])
    assert visit["done"] == ["refresh", "buy Alpha", "refresh", "refresh", "buy Echo"]
    visit.update(done=[], at=0, shelves=[{}, {"Echo": 200, "Alpha": 150}])
    p.RUN_BOUGHT = set()
    S.run_market(["buy"])                                            # both in hand: enough
    assert visit["done"] == ["refresh", "buy Echo", "buy Alpha"]
    visit.update(done=[], at=0, shelves=[], funds=180)
    p.RUN_BOUGHT = set()
    S.run_market(["buy"])                                            # not down to nothing
    assert visit["done"] == []
    visit.update(funds=1000)
    p.MARKET_GIFTS = {}
    S.run_market(["buy"])                                            # no tag, nothing to look for
    assert visit["done"] == []


def test_until_the_cost_runs_out_has_its_cap(visit):
    p.MARKET_GIFTS = {"buy": ["Echo"]}
    p.MARKET_REFRESH_UNTIL_COST = True
    S.run_market(["buy"])
    assert visit["done"] == ["refresh"] * S._MARKET_REFRESH_CAP


# --- fuse and enhance --------------------------------------------------------------

def test_the_fuse_targets_go_in_as_they_were_put_in(visit):
    p.MARKET_GIFTS = {"fuse": ["Echo", "Alpha", "Delta"], "keep_fuse": ["Coral"],
                      "enhance1": ["Delta"], "enhance2": ["Bravo", "Alpha"]}
    S.run_market()
    kw = visit["session"][0]
    assert kw["names"] == ["Echo", "Alpha", "Delta"]
    assert kw["kept"] == kw["aside"] == ["Echo", "Alpha", "Delta", "Bravo", "Coral"]
    assert p.MARKET_GIFTS["keep_fuse"] == ["Coral"]                  # only for the session
    assert kw["outright"] and kw["hold"] and kw["buy_allowed"]
    assert visit["uptied"] == [[("Delta", 1), ("Bravo", 2), ("Alpha", 2)]]
    # Cost is kept back for the upties of gifts the run has, not for every tag.
    assert kw["keep"](set()) == 0
    assert kw["keep"]({"Bravo"}) == 60 + 120
    visit["session"].clear()
    p.LVL, p.BUY_EGO_FUEL = 5, False
    S.run_market(["enhance", "fuse"])                                # no uptie after it: none
    kw = visit["session"][0]
    assert kw["keep"]({"Bravo"}) == 0
    assert kw["hold"] is False and kw["buy_allowed"] is False        # the last shop: all goes


def test_a_crafted_target_is_not_crafted_again(visit):
    p.MARKET_GIFTS, p.CUSTOM_FUSE_DONE = {"fuse": ["Echo", "Alpha"]}, {"Echo"}
    S.run_market(["fuse"])
    assert visit["session"][0]["names"] == ["Alpha"]
    p.CUSTOM_FUSE_DONE = {"Echo", "Alpha"}
    S.run_market(["fuse"])
    assert len(visit["session"]) == 1


# --- sell --------------------------------------------------------------------------

@pytest.fixture
def sell_menu(visit, monkeypatch):
    """The sell menu over the owned shelf: a gift sells for 75."""
    menu = {"picked": None}

    def scan(_page, _reg, names, **_k):
        return {n: (10 * i, 5) for i, n in enumerate(visit["owned"]) if n in names}

    def click(pos, **_k):
        menu["picked"] = visit["owned"][pos[0] // 10]

    def sold():
        name = menu["picked"]
        if name not in visit["stuck"]:
            visit["owned"].remove(name)
            visit["funds"] += 75
        visit["done"].append("sell " + name)
    monkeypatch.setattr(S, "Action", lambda *a, **k: types.SimpleNamespace(
        execute=lambda _c: visit["done"].append("menu")))
    monkeypatch.setattr(S, "_owned_pages", lambda: iter([None]))
    monkeypatch.setattr(S, "_market_scan", scan)
    monkeypatch.setattr(S, "win_click", click)
    monkeypatch.setattr(S, "_sell_chosen", sold)
    return menu


def test_the_gifts_tagged_sell_are_sold_and_nothing_else(visit, sell_menu, caplog):
    visit["owned"] = ["Alpha", "Bravo", "Coral", "Delta", "Echo"]
    p.MARKET_GIFTS = {"sell": ["Echo", "Alpha", "Coral", "Delta"],
                      "keep_sell": ["Coral"], "fuse": ["Delta"]}
    with caplog.at_level("INFO"):
        S.run_market(["sell"])
    assert [d for d in visit["done"] if d.startswith("sell")] == ["sell Echo", "sell Alpha"]
    assert visit["owned"] == ["Bravo", "Coral", "Delta"] and visit["funds"] == 1150
    # Not owned: one look, and the menu is closed again.
    visit["done"].clear()
    S.run_market(["sell"])
    assert visit["done"] == ["menu", "close"]


def test_a_gift_that_will_not_sell_is_tried_once(visit, sell_menu, caplog):
    visit.update(owned=["Alpha", "Bravo"], stuck={"Alpha"})
    p.MARKET_GIFTS = {"sell": ["Alpha", "Bravo"]}
    with caplog.at_level("INFO"):
        S.run_market(["sell"])
    assert [d for d in visit["done"] if d.startswith("sell")] == ["sell Alpha", "sell Bravo"]
    assert "'Alpha' would not sell" in caplog.text and visit["owned"] == ["Alpha"]


# --- swap, and the visit around it ---------------------------------------------------

def test_the_swap_offers_wait_for_their_turn(visit, monkeypatch):
    monkeypatch.setattr(p, "SKILL_REPLACE_ACTIVE", {"Faust"})
    monkeypatch.setattr(p, "SKILL_REPLACE_ORDER", {"Faust": ["1>3"]}, raising=False)
    monkeypatch.setattr(p, "SKILL_REPLACE_REMAINING", {"Faust": {"1>3": 1}}, raising=False)
    monkeypatch.setattr(p, "SKILL_REPLACE_REFUSED", set(), raising=False)
    monkeypatch.setattr(p, "SKILL_REPLACE_SKIP_FLOORS", (), raising=False)
    monkeypatch.setattr(p, "SKILL_REPLACE_SINNERS_THIS_SHOP", set(), raising=False)
    monkeypatch.setattr(p, "SKILL_REPLACE_USED_THIS_SHOP", 0, raising=False)
    assert S.open_swaps() == []
    S.run_market(["swap"])
    assert visit["done"] == ["swap"] and S.open_swaps() == [120]


def test_a_shelf_shown_before_the_swaps_turn_takes_no_swap(monkeypatch):
    seen = []
    monkeypatch.setattr(S, "_refresh_shelf", lambda: seen.append("refresh"))
    monkeypatch.setattr(S, "do_skill_replace", lambda: seen.append("swap"))
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    monkeypatch.setattr(p, "SKILL_REPLACE_ACTIVE", {"Faust"})
    monkeypatch.setattr(p, "SWAPS_OPEN", False)
    assert S.new_shelf() and seen == ["refresh"]
    monkeypatch.setattr(p, "SWAPS_OPEN", True)
    assert S.new_shelf() and seen == ["refresh", "refresh", "swap"]


@pytest.fixture
def shop_door(visit, monkeypatch):
    """shop() from its entrance to its leave, the actions noted only."""
    log = []
    monkeypatch.setattr(S, "apply_floor_config", lambda *a: None)
    monkeypatch.setattr(S, "now_click", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(S, "now", types.SimpleNamespace(button=lambda name, *a, **k: name == "shop"))
    monkeypatch.setattr(S, "revive_idiots", lambda: log.append("revive"))
    monkeypatch.setattr(S, "heal_all", lambda: log.append("heal"))
    monkeypatch.setattr(S, "leave", lambda: log.append("leave"))
    monkeypatch.setattr(S, "scan_run_gifts", lambda: log.append("scan"))
    monkeypatch.setattr(S, "_take_turn", lambda action, actions, later: log.append((action, later)))
    monkeypatch.setattr(S, "run_market", lambda actions: log.append(list(actions)))
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    for name, value in (("SKIP_RESTSHOP", False), ("DEAD", 1), ("SKIP", False), ("RUN_SHOP_VISITS", 0)):
        monkeypatch.setattr(p, name, value, raising=False)
    return log


def test_the_swaps_and_the_heal_that_lead_come_first(shop_door):
    rest = ["buy", "fuse", "sell", "enhance"]
    S.shop()
    assert shop_door == [("swap", ["heal"] + rest), ("heal", rest), rest, "leave"]
    shop_door.clear()
    p.MARKET_ACTIONS = ["buy", "swap"]
    p.SWAPS_OPEN = True
    S.shop()
    assert shop_door == [["buy", "swap"], "leave"]                   # no heal in it, no heal
    assert p.SWAPS_OPEN is False                                     # until its turn
    shop_door.clear()
    p.MARKET_ACTIONS = ["sell", "heal", "buy"]                       # paid by what was sold
    S.shop()
    assert shop_door == [["sell", "heal", "buy"], "leave"]


def test_no_action_just_leaves(shop_door, caplog, monkeypatch):
    monkeypatch.setattr(S, "buy_skill3", lambda: shop_door.append("skill 3"))
    monkeypatch.setattr(S, "_refresh_shelf", lambda: shop_door.append("refresh"))
    p.MARKET_ACTIONS = []
    for p.LVL, p.EXTREME in ((1, 0), (5, 0), (12, 1)):               # floor 5 lists the gifts else
        monkeypatch.setattr(p, "RUN_GIFTS_SCANNED", False, raising=False)
        shop_door.clear()
        with caplog.at_level("INFO"):
            S.shop()
        assert shop_door == ["leave"], p.LVL
    assert "no action is set; leaving the shop" in caplog.text


def test_a_floor_whose_market_is_skipped_still_heals(shop_door, monkeypatch):
    monkeypatch.setattr(p, "SKIP", True)
    p.LVL = 7
    for actions, want in ((None, ("heal", ["buy", "fuse", "sell", "enhance"])),
                          (["buy", "heal", "sell"], ("heal", ["heal", "sell"]))):
        shop_door.clear()
        p.MARKET_ACTIONS = actions
        S.shop()
        assert want in shop_door and shop_door[-1] == "leave"
        assert not [d for d in shop_door if isinstance(d, list)]


def test_what_a_heal_does(visit, monkeypatch):
    import wbcore.hollow as H
    log = []

    def revive():
        log.append("revive")
        p.DEAD = 0
    monkeypatch.setattr(S, "revive_idiots", revive)
    monkeypatch.setattr(S, "heal_all", lambda: log.append("heal"))
    monkeypatch.setattr(H, "shop_visit", lambda: log.append("hollow"))

    def heal(dead, floor=1, run=""):
        log.clear()
        p.DEAD, p.LVL, p.RUN_SCRIPT = dead, floor, run
        S.run_market(["heal"])
        return list(log)
    assert heal(2) == ["revive", "heal"]
    p.LVL = 1
    log.clear()
    S.run_market(["heal"])                                           # everybody is up again
    assert log == [] == heal(0)
    assert heal(0, 13) == ["heal", "heal"]
    assert heal(1, 20) == ["revive"] + ["heal"] * 4
    assert heal(1, run="hollow") == ["hollow"]


def test_the_runs_that_start_without_a_heal(monkeypatch):
    monkeypatch.setattr(p, "MARKET_ACTIONS", None)
    for run, heals in (("", True), ("hollow", True), ("mao", True), ("saikai_ryoshu", False)):
        monkeypatch.setattr(p, "RUN_SCRIPT", run)
        assert ("heal" in S.visit_actions()) is heals, run
    monkeypatch.setattr(p, "MARKET_ACTIONS", ["heal"])               # but it can be put in
    assert S.visit_actions() == ["heal"]


def test_a_sinner_is_revived_once(visit, monkeypatch):
    done = []

    def act(what, *a, **k):
        return types.SimpleNamespace(execute=lambda *_a, **_k: done.append(what))
    monkeypatch.setattr(S, "ClickAction", act)
    monkeypatch.setattr(S, "Action", act)
    monkeypatch.setattr(S, "connection", lambda: None)
    monkeypatch.setattr(S, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    monkeypatch.setattr(p, "SKIP_SINNER_HEALING", False)
    monkeypatch.setattr(p, "SUPER", "shop")
    monkeypatch.setattr(p, "DEAD", 3)
    visit["funds"] = 250
    S.revive_idiots()
    assert done.count("no_hp") == 2 and p.DEAD == 1                  # money for two
    visit["funds"] = 400
    S.revive_idiots()
    assert done.count("no_hp") == 3 and p.DEAD == 0
    done.clear()
    S.revive_idiots()
    assert done == []


def test_every_floors_shop_runs_the_list(shop_door):
    p.MARKET_ACTIONS = ["buy"]
    for p.LVL in (1, 2, 5):
        shop_door.clear()
        S.shop()
        assert ["buy"] in shop_door, p.LVL
