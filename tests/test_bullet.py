# SPDX-License-Identifier: GPL-3.0-or-later
"""Bullet Hell: Faust clears the way as in Hollow, Yi Sang's Fell Bullet
takes the bosses from floor 3 on, and the shops follow a plan of their own."""
import logging
import os

import cv2
import numpy as np
import pytest

from wbcore import aim as A, battle, bot, bullet as B, event as E, hollow as H, move as M, shop as S
from wbcore.market_catalog import load_market_catalog
from wbcore.utils import params as p, utils as U
from wbcore.utils.paths import PTH, REG

TWELVE = ["YISANG", "SINCLAIR", "HONGLU", "HEATHCLIFF", "RODION", "OUTIS", "MEURSAULT",
          "RYOSHU", "DONQUIXOTE", "ISHMAEL", "GREGOR", "FAUST"]


@pytest.fixture(autouse=True)
def a_run(monkeypatch):
    for name, value in dict(RUN_SCRIPT="bullet", LVL=3, HOLLOW_NODE="Boss", HOLLOW_TURN=0,
                            HOLLOW_RETRIES=0, HOLLOW_FALLBACK=[], HOLLOW_HEAL="", FACES={},
                            SKIP_SINNER_HEALING=False, BULLET_SQUAD=list(TWELVE),
                            SELECTED=list(TWELVE)).items():
        monkeypatch.setattr(p, name, value, raising=False)


def test_the_run_is_played_by_this_module():
    assert H.hollow_run() is B
    for module in (battle, bot, M, S):
        assert module.hollow_run is H.hollow_run
    assert S._planned_run()


@pytest.mark.parametrize("script, module", [("hollow", H), ("mao", None), ("saikai_ryoshu", None), ("", None)])
def test_the_other_runs_keep_theirs(monkeypatch, script, module):
    monkeypatch.setattr(p, "RUN_SCRIPT", script)
    assert H.hollow_run() is module


# --- who fights ----------------------------------------------------------

def test_yi_sang_leads_and_faust_comes_last_whatever_order_the_team_has(monkeypatch):
    monkeypatch.setattr(p, "SELECTED", ["FAUST", "SINCLAIR", "YISANG", "OUTIS"])
    B.begin_run()
    assert p.BULLET_SQUAD == ["YISANG", "SINCLAIR", "OUTIS", "FAUST"]
    assert p.SELECTED == ["FAUST"]


@pytest.mark.parametrize("floor, node, everybody", [
    (1, "Boss", False), (2, "Boss", False), (3, "Boss", True), (4, "Boss", True), (5, "Boss", True),
    (3, "Miniboss", True), (1, "Miniboss", False), (4, "Normal", False), (5, "Focused", False), (3, "", False)])
def test_all_twelve_go_to_the_bosses_from_floor_3_on(monkeypatch, floor, node, everybody):
    monkeypatch.setattr(p, "LVL", floor)
    assert B.squad_for(node) == (TWELVE if everybody else ["FAUST"])


def test_who_leads_tells_the_two_kinds_of_fight_apart(monkeypatch):
    assert B.leads()
    monkeypatch.setattr(p, "SELECTED", ["FAUST"])
    assert not B.leads()


def test_only_the_two_who_carry_the_run_end_it():
    x0, y, w, _h = strip = REG["alldead"]
    col = w / 12

    def dead(*names):
        return [(int(x0 + col * H.ROSTER.index(n) + col / 2 - 10), y, 20, 20) for n in names]
    eleven = [n for n in H.ROSTER if n not in ("FAUST", "YISANG")]
    assert len(dead(*eleven)) < B.forfeit_threshold(dead(*eleven), strip)
    for name in ("FAUST", "YISANG"):
        assert len(dead(name)) >= B.forfeit_threshold(dead(name), strip)
    assert B.forfeit_threshold([], strip) > 0


# --- the shop ------------------------------------------------------------

def test_the_plan_names_gifts_the_shop_knows():
    known = load_market_catalog()
    for name in B.MARKET_PROTECTED + B.MARKET_FUSE + B.MARKET_ENHANCE_TWICE + (B.FIRST_UPTIE[0],):
        assert name in known, name


def test_the_plan_crafts_three_and_never_burns_grand_welcome():
    plan = B.market_plan()
    assert plan["fuse"] == ["Fragment of Conceit", "Clear Mirror, Calm Water", "Fragment of Allurement"]
    assert "Grand Welcome" in plan["protected"] and "Stone Tomb" in plan["protected"]
    assert plan["enhance2"] == ["Clear Mirror, Calm Water"] and not plan["enhance1"]
    assert B.market_plan(crafted=plan["fuse"][:2])["fuse"] == ["Fragment of Allurement"]


def test_the_market_tags_replace_the_plan():
    plan = B.market_plan(tags={"keep_fuse": ["Oracle"], "fuse": ["Punctured Memory"],
                               "enhance2": ["Stone Tomb", "Oracle"]})
    assert plan["protected"] == ["Oracle"] and plan["fuse"] == ["Punctured Memory"]
    assert plan["enhance2"] == ["Oracle"]             # the starting gift's is the first shop's


@pytest.mark.parametrize("floor, spends", [(1, False), (2, False), (3, True), (5, True)])
def test_the_first_two_floors_only_collect(monkeypatch, floor, spends):
    monkeypatch.setattr(p, "LVL", floor)
    assert B.paid_refreshes("Fragment of Conceit") is spends
    assert B.enhance_ready([]) is spends
    assert B.sell_ready(B.MARKET_FUSE) is spends
    assert not B.sell_ready([])


@pytest.mark.parametrize("floor, chosen, healed", [
    (1, "HONGLU", (5, False)), (1, "", (None, False)), (1, "YISANG", (None, False)),
    (1, "FAUST", (None, False)), (3, "HONGLU", (None, False)), (5, "HONGLU", (0, True))])
def test_the_heals(monkeypatch, floor, chosen, healed):
    seen = []
    monkeypatch.setattr(p, "LVL", floor)
    monkeypatch.setattr(p, "HOLLOW_HEAL", chosen)
    monkeypatch.setattr(H, "heal_visit", lambda target, full: seen.append((target, full)) or True)
    assert B.shop_visit() and seen == [healed]


# --- a turn --------------------------------------------------------------

@pytest.fixture
def turn(monkeypatch):
    calls, state = [], {"yisang": (653, True), "box": (1088, 508, 184, 30), "over": True, "red": None}
    monkeypatch.setattr(H, "check_attack_position", lambda: None)
    monkeypatch.setattr(B.stock, "in_a_fight", lambda sin: state.get("held", {}).get(sin, 30))
    monkeypatch.setattr(H, "_gear_slots", lambda: [])
    monkeypatch.setattr(H, "_face_slot", lambda xs, who="FAUST": (
        state["yisang"] if who == "YISANG" else (state.get(who.lower()), True)))
    monkeypatch.setattr(B, "_reddest", lambda xs: state["red"])
    monkeypatch.setattr(B, "_sane", lambda x: state.get("sane", False))
    monkeypatch.setattr(H, "open_ego_menu", lambda x, alone=True, card=None: calls.append(
        "menu:%d:%s" % (x, card.plates[0])) or state["box"])
    monkeypatch.setattr(H, "_affordable", lambda box, timer=0.3: state.get("paid", True))
    monkeypatch.setattr(H, "_menu_open", lambda: True)
    monkeypatch.setattr(H, "_close_menu", lambda: calls.append("close"))
    monkeypatch.setattr(H, "overclock", lambda box, card: calls.append("overclock") or state["over"])
    monkeypatch.setattr(H, "slot_card", lambda box, overclocked, card: calls.append("slot:%s" % overclocked) or True)
    monkeypatch.setattr(H, "win_rate", lambda: calls.append("winrate") or True)
    monkeypatch.setattr(H, "execute_and_hold", lambda enter=True: calls.append("execute"))
    monkeypatch.setattr(H, "_retry_stage", lambda: calls.append("retry") or True)
    monkeypatch.setattr(A, "defend", lambda xs, more=(): calls.append("guard:%s" % list(xs)) or (
        not more or A.onto_the_boss(more)))
    monkeypatch.setattr(B, "_somebody", lambda x: x + 13 not in state.get("badges", ()))
    monkeypatch.setattr(A, "card_sins", lambda row: [state.get("cards", {}).get(x, ("lust", "lust")) for x in row])
    monkeypatch.setattr(A, "chosen_card", lambda x: ((x, 866), True))        # the lower one, always
    monkeypatch.setattr(A, "onto_the_boss", lambda cards: not cards or calls.append(
        "pride:%s" % [c[0] for c in cards]) or True)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    return calls, state


def test_the_shot_is_overclocked_and_the_faster_ones_stand_on_guard(turn):
    calls, state = turn
    state["sinclair"], state["honglu"] = 1019, 1263
    B.boss_turn()
    assert calls == ["menu:653:bullet_plate", "overclock", "slot:True", "winrate",
                     "guard:[544, 1032, 1276]", "execute"]


@pytest.mark.parametrize("guards, cards, by_hand", [
    # He stands at 666, so 544 is on guard and 788 to 1276 act after him.
    ((), {}, []),
    ((), {788: ("pride", "lust")}, [788]),
    ((), {788: ("pride", "lust"), 1154: ("pride", "gloom"), 1276: ("pride", "envy")}, [788, 1154]),
    ((), {788: ("lust", "pride"), 1154: ("pride", "gloom"), 1276: ("pride", "envy")}, [1154]),
    ((), {788: ("lust", "pride"), 1154: ("pride", "pride"), 1276: ("pride", "envy")}, []),
    ((), {544: ("pride", "lust"), 666: ("pride", "lust")}, []),
    (("SINCLAIR",), {788: ("pride", "lust"), 1032: ("pride", "lust"), 1276: ("pride", "envy")}, [788]),
    (("SINCLAIR", "HONGLU"), {788: ("pride", "lust")}, [])])
def test_three_pride_skills_load_the_shot(turn, guards, cards, by_hand):
    calls, state = turn
    state["sinclair"], state["honglu"], state["cards"] = 1019, 910 - 13, cards
    B.boss_turn(guards)
    assert calls[3] == "winrate" and calls[4].startswith("guard:[544") and calls[-1] == "execute"
    assert calls[5:-1] == (["pride:[%s]" % ", ".join(str(A.card(x, False)[0]) for x in by_hand)] if by_hand else [])


@pytest.mark.parametrize("cards, badges, guards, by_hand", [
    # He stands at 666, so 544 comes before him.
    ({}, (), [544, 788, 910, 1032, 1154, 1276], []),
    ({544: ("pride", "pride"), 666: ("pride", "pride")}, (), [544, 788, 910, 1032, 1154, 1276], []),
    ({788: ("pride", "lust")}, (), [544, 910, 1032, 1154, 1276], [788]),
    # Two are enough, the slowest ones, whichever card win rate has chosen.
    ({788: ("pride", "lust"), 1032: ("lust", "pride"), 1276: ("pride", "envy")}, (),
     [544, 788, 910, 1154], [1276, 1032]),
    # His second slot follows his first: its evade is the second Pride skill.
    ({788: ("pride", "lust"), 1032: ("lust", "pride"), 1276: ("pride", "envy")}, (788,),
     [544, 788, 910, 1032, 1154], [1276]),
    ({788: ("pride", "pride")}, (788,), [544, 788, 910, 1032, 1154, 1276], [])])
def test_the_rest_is_on_guard_and_the_slowest_bring_the_pride(turn, cards, badges, guards, by_hand):
    calls, state = turn
    state["cards"], state["badges"] = cards, badges
    B.boss_turn(None)
    assert calls[3:5] == ["winrate", "guard:%s" % guards] and calls[-1] == "execute"
    spots = [A.card(x, "pride" == cards[x][1])[0] for x in by_hand]
    assert calls[5:-1] == (["pride:%s" % spots] if spots else [])


@pytest.mark.parametrize("held, cards, guards, by_hand", [
    # He stands at 666. The plain shot leaves one Wrath of three.
    ({"wrath": 3}, {544: ("wrath", "lust"), 788: ("wrath", "lust"), 910: ("pride", "wrath"),
                    1032: ("wrath", "wrath"), 1154: ("lust", "wrath"), 1276: ("pride", "envy")},
     [544, 788], [(1154, True), (1032, True), (1276, False), (910, False)]),
    ({"wrath": 2}, {788: ("wrath", "lust")}, [544, 910, 1032, 1154, 1276], [(788, False)]),
    # Four leave two: one more is enough, and the rest is Pride.
    ({"wrath": 4}, {788: ("wrath", "lust"), 1154: ("pride", "wrath"), 1276: ("pride", "envy")},
     [544, 788, 910, 1032], [(1154, True), (1276, False)]),
    ({"wrath": 5}, {788: ("wrath", "lust")}, [544, 788, 910, 1032, 1154, 1276], []),
    ({"wrath": None}, {788: ("wrath", "lust")}, [544, 788, 910, 1032, 1154, 1276], [])])
def test_beside_a_plain_shot_the_slower_ones_bring_wrath_for_the_next(turn, held, cards, guards, by_hand):
    calls, state = turn
    state["cards"], state["held"], state["sane"] = cards, held, True
    B.boss_turn(None)
    spots = [A.card(x, lower)[0] for x, lower in by_hand]
    assert calls[:3] == ["menu:653:bullet_plate", "slot:False", "winrate"]
    assert calls[3:] == ["guard:%s" % guards, *(["pride:%s" % spots] if spots else []), "execute"]
    del calls[:]
    state["sane"] = False
    B.boss_turn(None)                                 # overclocked it goes through all of them
    if held["wrath"] and held["wrath"] >= 3:
        pride = [x for x in (1276, 1154, 1032, 910, 788) if "pride" in cards.get(x, ())][:2]
        assert calls[5:-1] == (["pride:%s" % [A.card(x, cards[x][1] == "pride")[0] for x in pride]]
                               if pride else [])
    else:
        assert calls[4:] == ["guard:%s" % guards, *(["pride:%s" % spots] if spots else []), "execute"]


def test_the_counters_are_waited_for_while_a_turn_begins(monkeypatch):
    looks = []
    monkeypatch.setattr(B.time, "sleep", lambda s: looks.append(s))
    monkeypatch.setattr(B.stock, "in_a_fight", lambda sin: 4 if len(looks) > 3 or sin == "pride" else None)
    assert B._in_stock() == {"wrath": 4, "pride": 4} and len(looks) == 4
    monkeypatch.setattr(B.stock, "in_a_fight", lambda sin: None)
    assert B._in_stock() == {"wrath": None, "pride": None} and len(looks) == 14


def test_bullet_hell_does_not_ask_for_them(turn, monkeypatch):
    monkeypatch.setattr(B.stock, "in_a_fight", lambda sin: pytest.fail("not asked for"))
    B.boss_turn()
    monkeypatch.setattr(p, "LVL", 5)
    B.boss_turn(None)


@pytest.mark.parametrize("colour, sane", [
    ((105, 105, 106), False), ((74, 74, 88), False), ((137, 123, 118), False), ((39, 40, 52), False),
    ((31, 33, 115), False), ((94, 77, 65), True), ((126, 100, 77), True), ((90, 69, 50), True),
    ((194, 104, 17), True)])
def test_the_badge_tells_his_sanity(screen, colour, sane):
    for x in (237, 531, 888):
        screen[:] = 20
        cv2.circle(screen, (x + 49, 1039), 21, colour, -1)
        U._reset_pipeline_cache()
        assert B._sane(x) is sane


@pytest.mark.parametrize("sane, last, how", [(False, False, ["overclock", "slot:True"]),
                                             (True, False, ["slot:False"]), (False, True, ["slot:False"])])
def test_only_without_sanity_the_shot_is_overclocked(turn, monkeypatch, sane, last, how):
    calls, state = turn
    state["sane"] = sane
    monkeypatch.setattr(p, "LVL", 5 if last else 4)
    for guards in (B.PRIDE_GUARDS, None):
        del calls[:]
        B.boss_turn(guards)
        assert calls[1:1 + len(how)] == how


@pytest.mark.parametrize("held, by_hand", [
    ({"wrath": 0, "pride": 62}, [(544, False), (910, True), (1276, True)]),
    ({"wrath": 1, "pride": 0}, [(544, False), (788, True), (910, True), (1276, True)]),
    ({"wrath": 9, "pride": 5}, [(788, True), (910, False)]),
    ({"wrath": None, "pride": None}, [(544, False), (788, True), (910, True), (1276, True)])])
def test_a_turn_he_cannot_pay_for_brings_the_resources(turn, held, by_hand):
    calls, state = turn
    state["paid"], state["held"] = False, held
    state["cards"] = {544: ("wrath", "lust"), 666: ("wrath", "pride"), 788: ("envy", "pride"),
                      910: ("pride", "wrath"), 1032: ("gloom", "lust"), 1276: ("wrath", "wrath")}
    B.boss_turn(None)
    assert calls == ["menu:653:bullet_plate", "close", "winrate", "guard:[666]",
                     "pride:%s" % [A.card(x, lower)[0] for x, lower in by_hand], "execute"]


def test_a_sinners_own_slot_has_a_sanity_badge(screen):
    # A dark portrait holds no more colour than the arrow of a second slot.
    screen[:] = 12
    for x, colour in ((531, (105, 105, 106)), (653, (54, 54, 55)), (775, (31, 33, 115)), (897, (194, 104, 17))):
        cv2.circle(screen, (x + 49, 1039), 21, colour, -1)
    cv2.circle(screen, (1032, 990), 30, (52, 78, 104), -1)
    U._reset_pipeline_cache()
    assert [B._somebody(x) for x in (531, 653, 775, 897, 1019, 1141)] == [True] * 4 + [False] * 2


def test_without_a_target_everybody_hits(turn, monkeypatch):
    calls, state = turn
    monkeypatch.setattr(A, "defend", lambda xs, more=(): False)
    for state["paid"] in (True, False):
        p.HOLLOW_TURN = 0
        B.boss_turn(None)
        assert calls[-3:] == ["winrate", "winrate", "execute"]


def test_win_rate_takes_over_when_no_slot_of_the_boss_is_found(turn, monkeypatch):
    calls, state = turn
    state["cards"] = {788: ("pride", "lust")}
    monkeypatch.setattr(A, "onto_the_boss", lambda cards: False)
    B.boss_turn()
    assert calls[-3:] == ["guard:[544]", "winrate", "execute"]
    monkeypatch.setattr(A, "defend", lambda xs, more=(): False)
    monkeypatch.setattr(A, "onto_the_boss", lambda cards: True)
    del calls[:]
    B.boss_turn()
    assert calls[-3:] == ["winrate", "winrate", "execute"]


def test_the_resources_or_the_overclock_may_be_missing(turn):
    calls, state = turn
    state["over"] = False
    B.boss_turn()
    assert calls[:4] == ["menu:653:bullet_plate", "overclock", "slot:False", "winrate"]
    del calls[:]
    p.HOLLOW_TURN, state["paid"] = 0, False
    B.boss_turn()                                     # then everybody hits
    assert calls == ["menu:653:bullet_plate", "close", "winrate", "execute"]


def test_a_shot_left_over_from_the_last_turn_is_not_loaded_again(turn, monkeypatch):
    calls, _state = turn
    asked = []
    monkeypatch.setattr(H, "_slotted", lambda card, conf: asked.append(card.sign) or p.HOLLOW_TURN > 1)
    B.boss_turn()                                     # a fight begins without one
    assert calls[0].startswith("menu:")
    del calls[:]
    B.boss_turn()
    assert asked == ["bullet_slot"] * 2 and calls == ["winrate", "guard:[544]", "execute"]


@pytest.mark.parametrize("x, dx", [(237, -5), (469, -8), (835, -31), (1330, -31)])
def test_the_loaded_shot_is_seen_in_his_own_slot(turn, screen, x, dx):
    calls, _state = turn
    sign = cv2.imread(PTH[B.FELL_BULLET.sign])
    p.HOLLOW_TURN = 2
    for column, there in ((x, True), (x - 116, False), (x + 116, False)):
        screen[:] = 20
        screen[888:888 + sign.shape[0], column + dx:column + dx + sign.shape[1]] = sign
        U._reset_pipeline_cache()
        del calls[:]
        assert B._load(x, True) and (calls == []) is there


def test_corroded_the_game_has_chosen_already(turn):
    calls, state = turn
    state["yisang"], state["red"] = (None, False), 653
    B.boss_turn()
    assert calls == ["winrate", "guard:[544]", "execute"]


def test_started_in_the_middle_of_a_fight_the_run_finds_him_by_his_card(turn, monkeypatch):
    calls, state = turn
    state["yisang"] = (None, False)
    opened = []
    monkeypatch.setattr(H, "open_ego_menu", lambda x, alone=True, card=None: (
        opened.append(x) or (state["box"] if x == 897 else None)))
    row = [531, 653, 775, 897, 1019]
    assert B._his_slot(row) == (897, "free") and opened == row[:4]
    face, _colour = p.FACES["YISANG"]
    assert face.shape == (48, 54)
    assert B._his_slot(row) == (None, "") and opened == row[:4]     # known now, and not there
    p.FACES.clear()
    assert B._his_slot(row[:3]) == (None, "") and not p.FACES
    state["red"] = 775                                # corroded he needs no search
    assert B._his_slot(row) == (775, "corroded") and opened == row[:4] + row[:3]


def test_a_turn_without_him_is_win_rate(turn):
    calls, state = turn
    p.FACES["YISANG"] = "his face"
    for yisang in ((653, False), (None, False)):
        p.HOLLOW_TURN, state["yisang"] = 0, yisang
        B.boss_turn()
    assert calls == ["winrate", "execute"] * 2


def test_on_floor_5_the_card_is_used_as_it_is_and_nobody_guards(turn, monkeypatch):
    calls, _state = turn
    monkeypatch.setattr(p, "LVL", 5)
    for _ in range(4):
        B.boss_turn()
    assert calls == ["menu:653:bullet_plate", "slot:False", "winrate", "execute"] * 4


def test_a_boss_that_stands_after_four_turns_is_fought_anew(turn, monkeypatch):
    calls, _state = turn
    for _ in range(4):
        B.boss_turn()
    assert calls.count("execute") == 4 and "retry" not in calls
    del calls[:]
    B.boss_turn()
    assert calls == ["retry"]
    monkeypatch.setattr(p, "HOLLOW_RETRIES", B.MAX_RETRIES)
    B.boss_turn()
    assert calls[-1] == "execute"


def test_a_turn_without_the_resources_is_not_one_of_the_four(turn):
    calls, state = turn
    for state["paid"] in (False, True, False, True):      # he waits, shoots, waits, shoots
        B.boss_turn(None, turns=2)
    assert "retry" not in calls and p.BULLET_UNPAID == 2
    state["held"] = {"wrath": 1, "pride": 53}
    B.boss_turn(None, turns=2)
    assert calls[-1] == "retry"
    p.HOLLOW_TURN, state["paid"] = 0, True                # as _retry_stage leaves it
    del calls[:]
    for _ in range(3):
        B.boss_turn(None, turns=2)
    assert p.BULLET_UNPAID == 0 and calls[-1] == "retry" and calls.count("execute") == 2


@pytest.mark.parametrize("held, plays_on", [
    ({"wrath": 1, "pride": 53}, False), ({"wrath": 3, "pride": 58}, True), ({"wrath": 2, "pride": 6}, True),
    ({"wrath": 9, "pride": 5}, False), ({"wrath": None, "pride": 58}, False)])
@pytest.mark.parametrize("how", ["free", "corroded", ""])
def test_a_shot_he_can_still_pay_for_comes_before_a_start_over(turn, monkeypatch, held, plays_on, how):
    calls, state = turn
    monkeypatch.setattr(B, "_his_slot", lambda xs: (653 if how else None, how))
    p.HOLLOW_TURN, state["held"] = 2, held
    B.boss_turn(None, turns=2)
    assert (calls[-1] == "retry") is not (plays_on and bool(how))
    del calls[:]
    p.HOLLOW_TURN = 4                                     # there is an end to it
    B.boss_turn(None, turns=2)
    assert calls == ["retry"]


@pytest.mark.parametrize("held, wrath", [({"wrath": 5, "pride": 60}, 2), ({"wrath": 9, "pride": 60}, 0),
                                         ({"wrath": None, "pride": 60}, 0)])
def test_corroded_he_shoots_twice_and_the_slower_ones_bring_the_wrath(turn, monkeypatch, held, wrath):
    calls, state = turn
    monkeypatch.setattr(B, "_his_slot", lambda xs: (544, "corroded"))
    state["held"], state["cards"] = held, {x: ("lust", "wrath") for x in (788, 910, 1032)}
    B.boss_turn(None)
    played = [c for c in calls if c.startswith("pride:")]
    assert played == (["pride:%s" % [A.card(x, True)[0] for x in (1032, 910)]] if wrath else [])


def test_a_shot_from_before_an_interruption_is_not_taken_out(turn, monkeypatch):
    calls, _state = turn
    asked = []
    monkeypatch.setattr(H, "_slotted", lambda card, conf=0.8: asked.append(conf) or True)
    for _ in range(2):
        B.boss_turn()
    assert asked == [0.87, 0.8] and not [c for c in calls if c.startswith(("menu", "slot", "over"))]


def test_the_red_portrait_is_his(monkeypatch):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    monkeypatch.setattr(H, "_frame", lambda r: frame[r[1]:r[1] + r[3], r[0]:r[0] + r[2]])
    assert B._reddest(B._SLOTS) is None
    frame[950:1010, 775 - 18:775] = (20, 20, 230)
    assert B._reddest(B._SLOTS) is None               # a third of it: an orange ring
    frame[950:1010, 775 - 18:775 + 20] = (20, 20, 230)
    assert B._reddest(B._SLOTS) == 775


# --- the storage room ----------------------------------------------------

@pytest.mark.parametrize("title", ["choice_dofine", "choice_binary"])
@pytest.mark.parametrize("script, at, row", [
    ("bullet", 295, 520), ("ideal", 295, 520), ("hollow", 295, 316),
    ("bullet", 710, 316)])                            # nothing below the last row
def test_the_answer_without_sp_is_taken(monkeypatch, script, at, row, title):
    lines = {"textEGO": [(1500, 345, 61, 27), (1500, 555, 61, 27)], title: [(1102, at, 284, 40)]}
    clicked = []

    class Lines:
        def locate_all(self, path, region=None, conf=None, **_kw):
            return list(lines.get(os.path.splitext(os.path.basename(path))[0], []))

        def get_conf(self, path, region=None, **_kw):
            return 0.3

    monkeypatch.setattr(p, "RUN_SCRIPT", script)
    monkeypatch.setattr(p, "TEAM", ["PIERCE"])
    monkeypatch.setattr(E, "LocateGray", Lines())
    monkeypatch.setattr(E, "now_click", type("N", (), {"button": staticmethod(lambda *a, **k: False)}))
    monkeypatch.setattr(E, "is_choice_made", lambda: True)
    monkeypatch.setattr(E, "win_click", lambda at, **_kw: clicked.append(E._row(at[1])))
    monkeypatch.setattr(E, "screenshot", lambda *_a, **_kw: None)
    assert E._choose() and clicked == [E._row(row)]


# --- started in the middle of a floor -------------------------------------

@pytest.fixture
def screen(monkeypatch):
    frame = np.full((1080, 1920, 3), 20, np.uint8)
    U._reset_pipeline_cache()
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1920, 1080))
    monkeypatch.setattr(U, "gui", type("Display", (), {"screenshot": staticmethod(
        lambda region=(0, 0, 1920, 1080): frame[region[1]:region[1] + region[3],
                                                region[0]:region[0] + region[2]].copy())}))
    yield frame
    U._reset_pipeline_cache()


@pytest.mark.parametrize("number", [1, 2, 3, 4, 5])
def test_the_map_tells_the_floor(monkeypatch, caplog, screen, number):
    from wbcore import pack
    switched = []
    monkeypatch.setattr(pack, "_maybe_switch_difficulty", switched.append)
    monkeypatch.setattr(p, "FLOOR_PACK", "", raising=False)
    monkeypatch.setattr(p, "EXTREME", False)
    monkeypatch.setattr(p, "LVL", 1)
    digit = cv2.imread(PTH["floor%d" % number])
    screen[133:133 + digit.shape[0], 370:370 + digit.shape[1]] = digit
    with caplog.at_level(logging.INFO):
        M.read_floor()
    assert p.LVL == number and switched == ([] if number == 1 else [number])
    monkeypatch.setattr(p, "LVL", 2)
    monkeypatch.setattr(p, "FLOOR_PACK", "Line2")     # the pack screen has told it
    M.read_floor()
    assert p.LVL == 2


@pytest.mark.parametrize("red, node", [(0.17, "Boss"), (0.04, "")])
def test_a_boss_is_known_by_its_shield_beside_the_panel(monkeypatch, red, node):
    entered = []
    monkeypatch.setattr(M, "_panel_red", red)
    monkeypatch.setattr(M, "_entering_node", entered.append)
    assert M._entered_unknown() and entered == [node]


def test_the_pictures_are_there():
    for name in B.FELL_BULLET.plates + (B.FELL_BULLET.warning, B.FELL_BULLET.sign) + E._HEAL_SP:
        assert cv2.imread(PTH[name]) is not None, name
