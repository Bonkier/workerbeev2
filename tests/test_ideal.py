# SPDX-License-Identifier: GPL-3.0-or-later
"""Ideal: Yi Sang's Fell Bullet in every fight, one weak friend at a time or
seven that collect what the shot costs, and Bullet Hell's fight at the later
bosses."""
import pytest

from wbcore import (aim as A, battle, bot, bullet as B, grab, hollow as H, ideal as I, move as M, pack,
                    saikai, shop as S)
from wbcore.utils import params as p
from wbcore.utils.paths import REG

ORDER = ["YISANG", "SINCLAIR", "OUTIS", "HONGLU", "RODION", "MEURSAULT", "HEATHCLIFF", "ISHMAEL",
         "RYOSHU", "DONQUIXOTE", "GREGOR", "FAUST"]


@pytest.fixture(autouse=True)
def a_run(monkeypatch):
    for name, value in dict(RUN_SCRIPT="ideal", LVL=1, NODE_KIND="Normal", HOLLOW_NODE="Normal",
                            HOLLOW_TURN=0, HOLLOW_RETRIES=0, FACES={}, BULLET_SQUAD=list(ORDER),
                            IDEAL_DOWN=set(), IDEAL_FIGHTS=1, IDEAL_WON=1, SELECTED=["YISANG", "RODION"],
                            IDEAL_STOCK={"wrath": 9, "pride": 9}, IDEAL_COLLECT=False,
                            HOLLOW_AIM_CHECKED=True).items():
        monkeypatch.setattr(p, name, value, raising=False)


def _boxes(*names):
    """The 0 marks of these sinners on the map's strip."""
    x0, y, w, _h = REG["alldead"]
    col = w / len(H.ROSTER)
    return [(int(x0 + (H.ROSTER.index(n) + 0.4) * col), y, 12, 20) for n in names]


def test_the_run_is_played_by_this_module():
    assert H.hollow_run() is I
    for module in (battle, bot, M, S, grab):
        assert module.hollow_run is H.hollow_run
    assert S._planned_run()
    for name in ("begin_run", "squad_for", "forfeit_threshold", "read_map", "paid_refreshes",
                 "enhance_ready", "sell_ready", "SELL_FROM_FLOOR", "FIRST_UPTIE", "market_plan",
                 "shop_visit", "own_turn", "pack_for"):
        assert all(hasattr(module, name) for module in (H, B, I)), name


# --- the packs -----------------------------------------------------------

BOTH = {"Fragment of Conceit", "Clear Mirror, Calm Water"}


@pytest.mark.parametrize("floor, name, crafted, before, wants", [
    (3, "Hatred and Despair", BOTH, "HellsChicken", "Hatred and Despair"),
    (3, "Hatred and Despair", {"Fragment of Conceit"}, "HellsChicken", "S.E.A."),
    (3, "Hatred and Despair", None, "", "S.E.A."),
    (4, "Line 2", BOTH, "SEA", "Hatred and Despair"),
    (4, "Line 2", BOTH, "HatredandDespair", "Line 2"),
    # A pack of the user's own stays, and so does a floor without one.
    (3, "To be Cleaved", set(), "HellsChicken", "To be Cleaved"),
    (4, "Miracle in District 20", BOTH, "SEA", "Miracle in District 20"),
    (3, None, set(), "HellsChicken", None)])
def test_the_knight_waits_for_both_crafts(monkeypatch, floor, name, crafted, before, wants):
    monkeypatch.setattr(p, "CUSTOM_FUSE_DONE", crafted, raising=False)
    monkeypatch.setattr(p, "FLOOR_PACK", before)
    assert I.pack_for(floor, name) == wants
    assert B.pack_for(floor, name) == H.pack_for(floor, name) == name


def test_the_floor_screen_asks_the_run(monkeypatch):
    monkeypatch.setattr(p, "HARD", True)
    monkeypatch.setattr(p, "CUSTOM_FUSE_DONE", set(), raising=False)
    monkeypatch.setattr(p, "PACK_SEARCH_FLOORS", {3: "Hatred and Despair"}, raising=False)
    assert [key for _stem, key in pack._configured_search_candidates(3)] == ["SEA"]
    monkeypatch.setattr(p, "RUN_SCRIPT", "bullet")
    assert [key for _stem, key in pack._configured_search_candidates(3)] == ["HatredandDespair"]


# --- who fights ----------------------------------------------------------

SEVEN = ["YISANG", "OUTIS", "ISHMAEL", "SINCLAIR", "HEATHCLIFF", "RODION", "RYOSHU"]


@pytest.mark.parametrize("node, stock, fights, collects", [
    ("Normal", (0, 0), 0, True), ("Normal", (2, 40), 3, True), ("Normal", (3, 4), 3, False),
    ("Normal", (8, 3), 3, True), ("Boss", (4, 20), 3, True), ("Boss", (5, 20), 3, False),
    # The bar did not read: only the first fight is sure to be short.
    ("Normal", (None, 12), 0, True), ("Normal", (None, 12), 2, False)])
def test_seven_collect_when_the_next_shot_is_not_paid_for(monkeypatch, node, stock, fights, collects):
    monkeypatch.setattr(p, "IDEAL_STOCK", dict(zip(("wrath", "pride"), stock)))
    monkeypatch.setattr(p, "IDEAL_FIGHTS", fights)
    squad = I.squad_for(node)
    assert p.IDEAL_COLLECT is collects and (squad == SEVEN) is collects


@pytest.mark.parametrize("floor, node, down, squad", [
    # Those with a Wrath skill first. Sinclair, or Hong Lu without him, is kept for the boss.
    (1, "Normal", (), ["YISANG", "HEATHCLIFF"]),
    (2, "Focused", ("HEATHCLIFF",), ["YISANG", "ISHMAEL"]),
    (2, "Normal", ("HEATHCLIFF", "ISHMAEL"), ["YISANG", "RODION"]),
    (2, "Normal", ("HEATHCLIFF", "ISHMAEL", "RODION"), ["YISANG", "HONGLU"]),
    (2, "Normal", ("HEATHCLIFF", "ISHMAEL", "RODION", "SINCLAIR"), ["YISANG", "OUTIS"]),
    (2, "Normal", [n for n in I.TARGETS if n != "SINCLAIR"], ["YISANG", "SINCLAIR"]),
    (2, "Normal", [n for n in I.TARGETS if n != "HONGLU"], ["YISANG", "HONGLU"]),
    (2, "Boss", ("HEATHCLIFF",), ["YISANG", "SINCLAIR"]),
    (1, "Boss", ("SINCLAIR", "OUTIS"), ["YISANG", "HONGLU"]),
    (1, "Boss", ("HONGLU", "SINCLAIR"), ["YISANG", "HEATHCLIFF"]),
    (1, "Boss", ("HONGLU", "SINCLAIR", "HEATHCLIFF", "ISHMAEL"), ["YISANG", "RODION"]),
    (3, "Normal", (), ["YISANG", "ISHMAEL"]),
    (3, "Normal", ("ISHMAEL", "HEATHCLIFF"), ["YISANG", "RYOSHU"]),
    (3, "Normal", ORDER[1:-1], ["YISANG", ORDER[-1]]),
    (4, "Boss", ("ISHMAEL",), [n for n in ORDER if n != "ISHMAEL"]),
    (5, "Boss", (), ORDER)])
def test_who_goes_with_him(monkeypatch, floor, node, down, squad):
    monkeypatch.setattr(p, "LVL", floor)
    monkeypatch.setattr(p, "IDEAL_DOWN", set(down))
    assert I.squad_for(node) == squad and not p.IDEAL_COLLECT


@pytest.mark.parametrize("floor, node, down, tough, squad", [
    (2, "Normal", (), ("HEATHCLIFF",), ["YISANG", "ISHMAEL"]),
    (2, "Normal", ("ISHMAEL",), ("HEATHCLIFF",), ["YISANG", "RODION"]),
    (2, "Boss", (), ("SINCLAIR",), ["YISANG", "HONGLU"]),
    # Hong Lu is the boss's when Sinclair is not the one for it.
    (2, "Normal", ("ISHMAEL", "HEATHCLIFF", "RODION"), ("SINCLAIR",), ["YISANG", "OUTIS"])])
def test_who_survived_the_shot_does_not_go_alone_again(monkeypatch, floor, node, down, tough, squad):
    for name, value in (("LVL", floor), ("IDEAL_DOWN", set(down)), ("IDEAL_TOUGH", set(tough))):
        monkeypatch.setattr(p, name, value)
    assert I.squad_for(node) == squad and not p.IDEAL_COLLECT


@pytest.mark.parametrize("node, down, tough", [
    ("Normal", ("SINCLAIR", "HONGLU", "OUTIS"), ("ISHMAEL", "HEATHCLIFF", "RODION")),
    ("Boss", ("SINCLAIR", "HONGLU"), ("OUTIS", "ISHMAEL", "HEATHCLIFF", "RODION"))])
def test_without_a_friend_for_the_shot_seven_go(monkeypatch, node, down, tough):
    monkeypatch.setattr(p, "IDEAL_DOWN", set(down))
    monkeypatch.setattr(p, "IDEAL_TOUGH", set(tough))
    squad = I.squad_for(node)
    assert p.IDEAL_COLLECT and squad[:3] == ["YISANG", *[n for n in I.COLLECTORS if n not in down][:2]]


def test_only_a_fight_of_two_is_lost_because_of_the_friend(monkeypatch):
    monkeypatch.setattr(p, "SELECTED", ["YISANG", "OUTIS"])
    assert I.another_friend() is True and p.IDEAL_TOUGH == {"OUTIS"}
    for squad in (SEVEN, ORDER, ["YISANG"]):
        monkeypatch.setattr(p, "SELECTED", squad)
        assert I.another_friend() is False and p.IDEAL_TOUGH == {"OUTIS"}


@pytest.mark.parametrize("wrath, first", [
    (2, ["SINCLAIR", "OUTIS", "HEATHCLIFF", "ISHMAEL", "HONGLU", "RODION"]),
    (3, ORDER[1:7]), (None, ORDER[1:7])])
def test_a_short_stock_brings_those_with_wrath_forward_at_the_later_bosses(monkeypatch, wrath, first):
    monkeypatch.setattr(p, "LVL", 3)
    monkeypatch.setattr(p, "IDEAL_STOCK", {"pride": 0} if wrath is None else {"wrath": wrath, "pride": 0})
    squad = I.squad_for("Boss")
    assert squad[:7] == ["YISANG", *first] and set(squad) == set(ORDER) and not p.IDEAL_COLLECT


@pytest.mark.parametrize("node, down, squad", [
    # One of those who collect is missing: there are enough of them.
    ("Normal", ("RODION",), [n for n in SEVEN if n != "RODION"]),
    # Two are left: a third comes along, the others stay for the boss.
    ("Normal", ("OUTIS", "ISHMAEL", "SINCLAIR", "RODION"), ["YISANG", "HEATHCLIFF", "RYOSHU", "MEURSAULT"]),
    ("Focused", SEVEN[1:], ["YISANG", "MEURSAULT", "DONQUIXOTE", "GREGOR"]),
    # The boss gets all who are left, seven at most.
    ("Boss", SEVEN[1:], ["YISANG", "MEURSAULT", "DONQUIXOTE", "GREGOR", "FAUST", "HONGLU"]),
    ("Boss", ("RODION", "HONGLU"), ["YISANG", "OUTIS", "ISHMAEL", "SINCLAIR", "HEATHCLIFF", "RYOSHU", "MEURSAULT"])])
def test_the_others_step_in_for_those_who_collect(monkeypatch, node, down, squad):
    monkeypatch.setattr(p, "IDEAL_STOCK", {"wrath": 1, "pride": 9})
    monkeypatch.setattr(p, "IDEAL_DOWN", set(down))
    assert I.squad_for(node) == squad and p.IDEAL_COLLECT


def test_everybody_else_down_leaves_him_alone(monkeypatch):
    monkeypatch.setattr(p, "IDEAL_DOWN", set(ORDER) - {"YISANG"})
    assert I.squad_for("Normal") == ["YISANG"]


def test_the_strip_tells_who_is_down_and_only_he_ends_the_run():
    assert I.forfeit_threshold(_boxes("RODION", "GREGOR"), REG["alldead"]) > len(H.ROSTER)
    assert p.IDEAL_DOWN == {"RODION", "GREGOR"}
    assert I.forfeit_threshold(_boxes("YISANG", "RODION"), REG["alldead"]) == 1


# --- a turn --------------------------------------------------------------

@pytest.fixture
def turn(monkeypatch):
    done = []
    monkeypatch.setattr(H, "_slot_xs", lambda *a: [817, 939])
    monkeypatch.setattr(B, "_his_slot", lambda slots: (817, "free"))
    monkeypatch.setattr(B, "_somebody", lambda x: False)            # his own second slot
    monkeypatch.setattr(B, "_load", lambda x, overclocked: done.append(("load", x, overclocked)) or True)
    monkeypatch.setattr(A, "lay_defences", lambda columns: done.extend(("guard", x) for x in columns))
    monkeypatch.setattr(H, "_drag_in_the_ego",
                        lambda *g: done.append(("drag", *sorted(g[2]))) or True)
    monkeypatch.setattr(I.aim, "card_sins", lambda row: [("", "")] * len(row))
    monkeypatch.setattr(I.stock, "in_a_fight", lambda sin: 9)
    monkeypatch.setitem(p.IDEAL_STOCK, "wrath", 9)
    monkeypatch.setattr(H, "win_rate", lambda: done.append("win rate"))
    monkeypatch.setattr(H, "execute_and_hold", lambda enter=True: done.append(("go", enter)))
    monkeypatch.setattr(B, "boss_turn", lambda guards, turns: done.append(("boss", guards, turns)))
    return done


GEARS = ((700, 850), (1100, 850))


def test_the_shot_goes_off_overclocked_with_his_second_skill_on_guard(turn):
    p.IDEAL_FIGHTS = 1
    assert I.own_turn(*GEARS)
    assert p.IDEAL_FIGHTS == 2 and p.HOLLOW_TURN == 1
    assert turn == [("load", 817, True), ("guard", 952), ("drag",), ("go", False)]


@pytest.mark.parametrize("held, turns, loads", [
    # As long as the next fight would be short of it, but not for ever.
    (2, 0, []), (4, 3, []), (4, 4, [("load", 817, False)]), (5, 1, [("load", 817, False)]),
    (6, 1, [("load", 817, True)]), (None, 0, [("load", 817, False)])])
def test_the_shot_waits_for_enough_wrath(turn, monkeypatch, held, turns, loads):
    p.IDEAL_COLLECT, p.HOLLOW_TURN, p.IDEAL_FIGHTS = True, turns, 3
    monkeypatch.setattr(I.stock, "in_a_fight", lambda sin: held)
    p.IDEAL_STOCK.clear()
    monkeypatch.setattr(I.aim, "card_sins", lambda row: [("lust", "wrath"), ("pride", "gluttony")])
    I.own_turn(*GEARS)
    assert turn == loads + ([("guard", 952), ("drag",)] if loads else [("drag", 1)]) + [("go", False)]


@pytest.mark.parametrize("played, stock, loads", [
    # Turn 2: only the overclocked one, which ends the fight. Turn 3: any.
    (1, (3, 6), []), (1, (4, 8), []), (1, (None, 6), []), (1, (3, 9), [("load", 817, True)]),
    (2, (0, 5), []), (2, (1, 9), []), (2, (3, 5), []), (2, (3, 6), [("load", 817, False)]),
    (2, (4, 8), [("load", 817, False)]), (2, (3, 9), [("load", 817, True)]),
    (2, (None, 6), [("load", 817, False)])])
@pytest.mark.parametrize("won, node", [(0, "Normal"), (2, "Boss")])
def test_the_first_fight_and_a_boss_wait_for_the_overclock(turn, monkeypatch, won, node, played, stock, loads):
    p.IDEAL_COLLECT, p.HOLLOW_TURN, p.IDEAL_WON, p.HOLLOW_NODE = True, played, won, node
    monkeypatch.setattr(I.stock, "in_a_fight", dict(zip(("wrath", "pride"), stock)).get)
    p.IDEAL_STOCK.clear()
    I.own_turn(*GEARS)
    assert [step for step in turn if step[0] == "load"] == loads


def test_a_lost_first_fight_is_still_the_first(turn, monkeypatch):
    monkeypatch.setattr(H, "_remember_face", lambda name: None)
    monkeypatch.setattr(I.stock, "on_the_map", lambda sin: 3)
    I.begin_run()
    p.HOLLOW_AIM_CHECKED = True
    I.read_map()
    for _try in range(2):
        p.HOLLOW_TURN = 0
        I.own_turn(*GEARS)
        assert p.IDEAL_WON == 0
    assert p.IDEAL_FIGHTS == 2
    I.read_map()                                          # won: the map shows again
    assert p.IDEAL_WON == 2


WEAK = [("gloom", "wrath"), ("lust", "pride"), ("lust", "lust")]
FAIR = [("wrath", "lust"), ("gluttony", "wrath"), ("pride", "envy")]


@pytest.mark.parametrize("sins, stock, again", [
    (WEAK, (0, 5), True), (FAIR, (0, 5), False), (WEAK, (1, 5), False), (WEAK, (0, 9), True),
    # Three that can give either: two Wrath and one Pride, and nothing to spare.
    ([("wrath", "pride")] * 3, (0, 5), False), ([("wrath", "pride")] * 3, (0, 4), True),
    # A card or a counter that did not read may be what is missing.
    (WEAK[:2] + [("", "")], (0, 5), False), ([], (0, 5), False), (WEAK, (None, 5), False)])
def test_a_first_hand_without_a_shot_in_it_is_dealt_again(turn, monkeypatch, sins, stock, again):
    monkeypatch.setattr(H, "_slot_xs", lambda *a: [695, 817, 939])
    monkeypatch.setattr(H, "_retry_stage", lambda: turn.append("again") or True)
    monkeypatch.setattr(I.aim, "card_sins", lambda row: sins)
    monkeypatch.setattr(I.stock, "in_a_fight", dict(zip(("wrath", "pride"), stock)).get)
    monkeypatch.setattr(I.time, "sleep", lambda s: None)
    p.IDEAL_STOCK.clear()
    p.IDEAL_COLLECT, p.IDEAL_WON = True, 0
    assert I.own_turn(*GEARS)
    assert (turn == ["again"]) is again


@pytest.mark.parametrize("name, value", [("HOLLOW_TURN", 1), ("HOLLOW_RETRIES", I.MAX_HANDS),
                                         ("IDEAL_WON", 1), ("IDEAL_COLLECT", False)])
def test_no_other_turn_is_dealt_again(turn, monkeypatch, name, value):
    monkeypatch.setattr(H, "_retry_stage", lambda: turn.append("again") or True)
    monkeypatch.setattr(I.aim, "card_sins", lambda row: WEAK)
    monkeypatch.setattr(I.stock, "in_a_fight", lambda sin: 0)
    p.IDEAL_COLLECT, p.IDEAL_WON = True, 0
    monkeypatch.setattr(p, name, value)
    I.own_turn(*GEARS)
    assert "again" not in turn and turn[-1][0] == "go"


def test_a_hand_that_cannot_be_dealt_again_is_played(turn, monkeypatch):
    monkeypatch.setattr(H, "_retry_stage", lambda: False)
    monkeypatch.setattr(I.aim, "card_sins", lambda row: WEAK)
    monkeypatch.setattr(I.stock, "in_a_fight", lambda sin: 0)
    p.IDEAL_COLLECT, p.IDEAL_WON = True, 0
    I.own_turn(*GEARS)
    assert turn[-1] == ("go", False)


def test_a_fight_that_collects_waits_for_the_counters(turn, monkeypatch):
    shown = [None, 4, None, 30, 6, 30]                    # Wrath and Pride, look after look
    monkeypatch.setattr(I.stock, "in_a_fight", lambda sin: shown.pop(0))
    monkeypatch.setattr(I.time, "sleep", lambda s: None)
    p.IDEAL_COLLECT, p.IDEAL_FIGHTS = True, 3
    I.own_turn(*GEARS)
    assert not shown and turn[0] == ("load", 817, True)   # 6 Wrath: enough for both
    shown += [None, None]
    p.IDEAL_COLLECT = False
    I.own_turn(*GEARS)                                    # any other fight looks once
    assert not shown and p.IDEAL_STOCK["pride"] == 30 - 9 - 9


def test_the_stock_is_carried_on_when_the_map_does_not_show_it(turn, monkeypatch):
    I.own_turn(*GEARS)
    assert p.IDEAL_STOCK == {"wrath": 6, "pride": 0}              # the overclocked shot
    monkeypatch.setattr(I.stock, "on_the_map", lambda sin: {"pride": 31}.get(sin))
    monkeypatch.setattr(H, "_remember_face", lambda name: None)
    I.read_map()
    assert p.IDEAL_STOCK == {"wrath": 6, "pride": 31}


def test_a_shot_that_cannot_be_paid_leaves_a_turn_of_cards(turn, monkeypatch):
    p.IDEAL_COLLECT = True
    monkeypatch.setattr(B, "_load", lambda x, overclocked: False)
    I.own_turn(*GEARS)
    assert turn == [("drag",), ("go", False)]
    p.IDEAL_COLLECT = False                       # two or three cards go by win rate
    I.own_turn(*GEARS)
    assert turn[2:] == ["win rate", ("go", True)]


@pytest.mark.parametrize("cards, stock, won, top", [
    # Only the cards give Wrath: it comes first, for this shot and the next.
    ([("wrath", "pride"), ("pride", "wrath"), ("wrath", "wrath"), ("pride", "pride")], (0, 9), 1, {0}),
    # With enough of it the Pride that is missing is taken, and no more.
    ([("wrath", "pride"), ("pride", "wrath"), ("wrath", "wrath"), ("pride", "pride")], (9, 6), 1, {1}),
    ([("wrath", "pride"), ("pride", "wrath"), ("wrath", "wrath"), ("pride", "pride")], (9, 7), 1, set()),
    ([("wrath", "pride"), ("pride", "wrath"), ("wrath", "wrath"), ("pride", "pride")], (9, 9), 1, {0}),
    # The fight in which it was seen, turn 4: Pride from both the first and the fourth.
    ([("pride", "envy"), ("envy", "gluttony"), ("gluttony", "gluttony"), ("wrath", "pride"),
      ("lust", "sloth"), ("lust", "")], (9, 4), 0, {0}),
    ([("gloom", "gluttony"), ("pride", "lust"), ("lust", "pride"), ("", "envy"), ()], (0, 0), 1, {1}),
    ([], (0, 0), 1, set())])
def test_the_cards_are_chosen_by_what_the_shot_lacks(monkeypatch, cards, stock, won, top):
    monkeypatch.setattr(p, "IDEAL_STOCK", dict(zip(("wrath", "pride"), stock)))
    monkeypatch.setattr(p, "IDEAL_WON", won)
    assert I._to_collect(cards) == top


@pytest.mark.parametrize("state, badge, cards, steps", [
    # Two are faster, one of the slower two is his own second skill.
    ("free", 939, "lust/wrath lust/pride envy/pride pride/pride wrath/lust",
     [("guard", 586), ("guard", 708), ("guard", 952), ("drag", 4)]),
    ("corroded", 939, "lust/wrath lust/pride envy/pride pride/pride lust/wrath",
     [("guard", 586), ("guard", 708), ("guard", 952), ("drag",)]),
    # Six Wrath are left after the shot, no Pride: that is what is missing.
    ("free", None, "wrath/lust wrath/lust pride/envy pride/wrath wrath/pride",
     [("guard", 586), ("guard", 708), ("drag", 3)]),
    ("free", None, "wrath/lust wrath/lust pride/envy lust/gloom pride/gloom",
     [("guard", 586), ("guard", 708), ("drag", 4)])])
def test_only_who_is_slower_plays_a_card_beside_the_shot(turn, monkeypatch, state, badge, cards, steps):
    monkeypatch.setattr(H, "_slot_xs", lambda *a: [573, 695, 817, 939, 1061])
    monkeypatch.setattr(B, "_his_slot", lambda slots: (817, state))
    # Once the E.G.O menu has been open, no portrait but his is lit for a while.
    monkeypatch.setattr(B, "_somebody", lambda x: x != badge and not turn)
    monkeypatch.setattr(I.aim, "card_sins", lambda row: [tuple(two.split("/")) for two in cards.split()])
    I.own_turn(*GEARS)
    assert [step for step in turn if step[0] != "load"] == steps + [("go", False)]


def test_a_boss_gets_the_shot_as_soon_as_it_is_paid_for(turn, monkeypatch):
    p.IDEAL_COLLECT, p.HOLLOW_TURN = True, 1
    stock = {"wrath": 3, "pride": 17}                       # what a boss of floor 1 was lost with
    monkeypatch.setattr(I.stock, "in_a_fight", lambda sin: stock[sin])
    I.own_turn(*GEARS)
    assert not [step for step in turn if step[0] == "load"]
    p.HOLLOW_NODE = "Boss"
    I.own_turn(*GEARS)
    assert ("load", 817, True) in turn
    del turn[:]
    stock["wrath"] = 1
    I.own_turn(*GEARS)
    assert not [step for step in turn if step[0] == "load"]


def test_nobody_hits_before_the_shot_while_collecting_either(turn, monkeypatch):
    p.IDEAL_COLLECT, p.HOLLOW_TURN = True, 1
    monkeypatch.setattr(H, "_slot_xs", lambda *a: [695, 817, 939])
    monkeypatch.setattr(I.aim, "card_sins", lambda row: [("wrath", "lust")] * 3)
    I.own_turn(*GEARS)
    # The E.G.O and the guards lie below.
    assert turn == [("load", 817, True), ("guard", 708), ("guard", 952), ("drag",), ("go", False)]
    del turn[:]
    monkeypatch.setattr(B, "_load", lambda x, overclocked: False)
    I.own_turn(*GEARS)
    assert turn == [("drag", 0, 1, 2), ("go", False)]


def test_a_chain_that_does_not_start_goes_by_win_rate(turn, monkeypatch):
    monkeypatch.setattr(H, "_drag_in_the_ego", lambda *g: False)
    I.own_turn(*GEARS)
    assert turn[-2:] == ["win rate", ("go", True)]


def test_focused_fights_and_the_full_squad_are_bullet_hells(turn, monkeypatch):
    I.own_turn()
    monkeypatch.setattr(p, "SELECTED", list(ORDER))
    I.own_turn(*GEARS)
    assert turn == [("boss", None, 4)] * 2


@pytest.mark.parametrize("key, turns", [(saikai.KNIGHT, 2), (saikai.ROSES, 4), ("SEA", 4), ("", 4)])
def test_the_knight_falls_on_two_turns_or_is_fought_anew(turn, monkeypatch, key, turns):
    monkeypatch.setattr(p, "FLOOR_PACK", key)
    I.own_turn()
    assert turn == [("boss", None, turns)]


# --- the shop ------------------------------------------------------------

@pytest.mark.parametrize("floor, healed", [(1, (None, False)), (4, (None, False)), (5, (0, True))])
def test_only_he_is_healed_and_only_at_the_end(monkeypatch, floor, healed):
    monkeypatch.setattr(p, "LVL", floor)
    seen = []
    monkeypatch.setattr(H, "heal_visit", lambda target, full: seen.append((target, full)) or True)
    assert I.shop_visit() and seen == [healed]


def test_the_shop_spends_from_floor_2_on():
    assert [I.paid_refreshes("", f) for f in (1, 2, 5)] == [False, True, True]
    assert [I.enhance_ready((), f) for f in (1, 2)] == [False, True]
    assert not I.sell_ready(B.MARKET_FUSE, 2) and I.sell_ready(B.MARKET_FUSE, 3)
    assert not I.sell_ready((), 3)
    assert list(I.market_plan()["fuse"]) == list(B.MARKET_FUSE) and I.FIRST_UPTIE == ("Stone Tomb", 2)
