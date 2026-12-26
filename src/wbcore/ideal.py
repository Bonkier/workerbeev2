# SPDX-License-Identifier: GPL-3.0-or-later
"""Ideal: Yi Sang's Fell Bullet in every fight, on Hard from the first floor.

The shot wants a friend to die for it, so this run lives on weak sinners,
and the next floor brings all of them back. The first fight, and any that the
team could not pay a shot in, has seven of them collect Wrath and Pride. The
others Yi Sang takes with one more, whom the overclocked shot goes through on
its way to the enemies. From floor 3 on everybody who is still up comes to the
boss, which is Bullet Hell's fight (bullet.py), and so is the plan for the
shops, a floor earlier here."""

import logging

from .utils.utils import *               # noqa: F401,F403 (bot module style)
from .utils import params as p
from . import aim, bullet, hollow, stock
from .bullet import (FIRST_UPTIE, GUNNER, OVERCLOCKED, PLAIN,  # noqa: F401 (the runs' hooks)
                     market_plan)
from .hollow import ROSTER

IDEAL_SCRIPT = "ideal"
KEY = (GUNNER,)                   # the run is lost without him
# Whose first or second skill is Wrath, the surest first. Hong Lu's may be, too,
# but he is kept for a floor's boss.
WRATHFUL = ("OUTIS", "ISHMAEL", "SINCLAIR", "HEATHCLIFF")
COLLECTORS = (*WRATHFUL, "RODION", "RYOSHU")
SQUAD = 7
# Who goes with him to be shot. It has to kill, or it stops at one enemy, so
# they are those with little HP whom Pierce hits twice as hard. Outis lives
# through it as long as she is unhurt. The dead give resources back for the
# sins of their first two skills: a fight ends with about two Wrath more than
# it began with when one of those is Wrath and with two less when none is, and
# the later bosses take all that a run can bring them. So the wrathful come
# first. Pride hits Sinclair with Branch of Knowledge and Hong Lu with
# Repudiation twice as hard, too, and half of what the shot does to everybody
# goes onto every enemy: one of them is kept for the floor's boss. The shot
# reaches seven, one friend and the six enemies of a normal fight. With a
# second friend one of the six gets away, for another turn and another shot.
# Without any of these seven go.
TARGETS = ("HEATHCLIFF", "ISHMAEL", "SINCLAIR", "RODION", "HONGLU", "OUTIS")
BOSS_TARGETS = ("SINCLAIR", "HONGLU")
PARTNERS = 1
# What the next shot needs in stock. Of the Pride Grand Welcome brings 5 to
# every fight. A boss takes more than one shot.
WRATH, BOSS_WRATH, PRIDE = 3, 5, 9 - 5
# The run's first fight and a floor's boss get the shot as soon as it can be
# overclocked: that one hits more than twice as hard and ends a normal fight,
# the plain one leaves half of it. From turn 3 on the plain one has to do. Any
# other fight that collects holds the shot back until the next one is paid for,
# too, but not for ever.
WAIT = 2
ENOUGH, PATIENCE = 5, 4
# How often that first fight is started over for a hand with too little Wrath
# or Pride in it. It costs ten seconds.
MAX_HANDS = 5
# Friends to collect with at least, whoever they are.
FEW = 3
_PAYS = ("wrath", "pride")
# The boss of floor 3 only falls in time to both of these. The shot of turn 1
# goes through all friends and the one after it hits twice. She does not fall
# later without a third.
KNIGHT, KNIGHT_CRAFTS = "Hatred and Despair", (hollow._CONCEIT, hollow._MIRROR)
KNIGHT_PACK, KNIGHT_TURNS = "HatredandDespair", 2

MARKET_FROM_FLOOR = SELL_FROM_FLOOR = 2


# --- squad ---------------------------------------------------------------

def begin_run():
    bullet.begin_run()
    p.IDEAL_DOWN, p.IDEAL_FIGHTS, p.IDEAL_STOCK, p.IDEAL_COLLECT = set(), 0, {}, False
    p.IDEAL_WON, p.IDEAL_TOUGH = 0, set()
    p.SELECTED = [GUNNER]


def _alive() -> list:
    return [n for n in p.BULLET_SQUAD if n not in p.IDEAL_DOWN]


def _keep(read, paid=None) -> bool:
    """Keeps what `read` tells of Wrath and Pride, less what was just paid.
    What does not read stays as it was. True when both did."""
    seen = {sin: read(sin) for sin in _PAYS}
    p.IDEAL_STOCK.update({sin: n - (paid or {}).get(sin, 0) for sin, n in seen.items() if n is not None})
    return None not in seen.values()


def _pays(cost) -> bool:
    """Whether the stock pays for a shot. What did not read is taken as there."""
    return all(p.IDEAL_STOCK.get(sin, need) >= need for sin, need in cost.items())


def _plan(collecting: bool) -> tuple:
    """(whether the shot stays back this turn, whether it is to be overclocked)"""
    if not collecting:
        return False, True
    if not p.IDEAL_WON or p.HOLLOW_NODE == "Boss":
        much = "wrath" in p.IDEAL_STOCK and _pays(OVERCLOCKED)
        return not much and (p.HOLLOW_TURN <= WAIT or not _pays(PLAIN)), much
    held = p.IDEAL_STOCK.get("wrath", ENOUGH)
    return held < ENOUGH and p.HOLLOW_TURN <= PATIENCE, held > ENOUGH


def _short(node: str) -> bool:
    """Whether the team cannot pay for the shots this node takes."""
    wrath, pride = p.IDEAL_STOCK.get("wrath"), p.IDEAL_STOCK.get("pride")
    if wrath is None or pride is None:
        return not p.IDEAL_FIGHTS
    return wrath < (BOSS_WRATH if node == "Boss" else WRATH) or pride < PRIDE


def _friends(node, floor, alive) -> list:
    """Those one of whom goes with him alone, the best one first."""
    kept = next((n for n in BOSS_TARGETS if n in alive and n not in p.IDEAL_TOUGH), GUNNER)
    order = [n for n in TARGETS if n != kept] + [kept]
    if node == "Boss":
        order = [kept, *order]
    elif floor >= bullet.BOSS_FROM_FLOOR:
        # The later bosses want those whom Pierce hits hardest among the first
        # seven, and the shot is strong enough by then to kill anybody.
        order = ["ISHMAEL", "HEATHCLIFF", "RYOSHU", *order, *alive]
    return [n for n in dict.fromkeys(order) if n in alive and n not in (GUNNER, *p.IDEAL_TOUGH)]


def another_friend() -> bool:
    """After a lost fight. Whoever was with him alone did not die of the shot
    and would not the next time either. True when the run is to go back to the
    map for somebody else."""
    if len(p.SELECTED) != 1 + PARTNERS:
        return False
    p.IDEAL_TOUGH.add(p.SELECTED[1])
    logging.info("IDEAL: lost with %s, somebody else goes with Yi Sang.", p.SELECTED[1])
    return True


def squad_for(node: str) -> list:
    floor, alive, node = int(getattr(p, "LVL", 1) or 1), _alive(), str(node)
    everybody = floor >= bullet.BOSS_FROM_FLOOR and node in ("Boss", "Miniboss")
    if everybody:
        p.IDEAL_COLLECT = False
        if p.IDEAL_STOCK.get("wrath", WRATH) < WRATH:       # the first turn has to bring it
            alive.sort(key=lambda n: n not in (GUNNER, *WRATHFUL))
        return alive
    friends = _friends(node, floor, alive)
    p.IDEAL_COLLECT = _short(node) or not friends
    if p.IDEAL_COLLECT:
        # Those who collect are the first to die for the shot, and alone he
        # loses. The others step in, all of them at the boss: the next floor
        # brings everybody back.
        friends = [n for n in COLLECTORS if n in alive]
        others = [n for n in alive if n not in (GUNNER, *COLLECTORS)]
        others.sort(key=lambda n: n in BOSS_TARGETS)
        friends += others if node == "Boss" else others[:max(0, FEW - len(friends))]
        return [GUNNER] + friends[:SQUAD - 1]
    return [GUNNER] + friends[:PARTNERS]


def forfeit_threshold(dead_boxes, strip) -> int:
    """The run ends with Yi Sang. The others die for the shot, and who did
    is kept for the choice of the next squad."""
    p.IDEAL_DOWN = hollow.down_in(dead_boxes, strip)
    if GUNNER in p.IDEAL_DOWN:
        logging.info("IDEAL: Yi Sang is down; the run cannot go on.")
        return 1
    return len(ROSTER) + 1


def read_map():
    for name in ROSTER:
        hollow._remember_face(name)
    p.IDEAL_WON = p.IDEAL_FIGHTS          # a lost one starts over without the map
    _keep(stock.on_the_map)
    logging.info("IDEAL: %s Wrath and %s Pride in stock.", *(p.IDEAL_STOCK.get(s, "?") for s in _PAYS))


def pack_for(floor: int, name):
    """The pack to look for on a floor. A run that is still short of a craft
    takes S.E.A. on floor 3 and meets the Knight of Despair on floor 4."""
    if floor == 3 and name == KNIGHT and not hollow.all_crafted(p.CUSTOM_FUSE_DONE, KNIGHT_CRAFTS):
        return "S.E.A."
    return KNIGHT if floor == 4 and name == "Line 2" and p.FLOOR_PACK == "SEA" else name


# --- the shop ------------------------------------------------------------

def paid_refreshes(name: str, floor=None) -> bool:
    return int(floor or getattr(p, "LVL", 1) or 1) >= MARKET_FROM_FLOOR


def enhance_ready(crafted, floor=None, targets=None) -> bool:
    return paid_refreshes("", floor)


def sell_ready(crafted, floor=None, targets=None) -> bool:
    return (int(floor or getattr(p, "LVL", 1) or 1) > SELL_FROM_FLOOR
            and hollow.all_crafted(crafted, bullet.MARKET_FUSE if targets is None else targets))


def shop_visit() -> bool:
    """Only the last shop heals, and only Yi Sang: his SP has to stay low up
    to the boss of floor 4."""
    last = int(getattr(p, "LVL", 1) or 1) >= bullet.LAST_FLOOR
    return hollow.heal_visit(ROSTER.index(GUNNER) if last else None, last)


# --- a turn --------------------------------------------------------------

def own_turn(gear_start=None, gear_end=None) -> bool:
    """Yi Sang leads in every fight, so every turn is this run's own."""
    if p.HOLLOW_TURN == 0:
        p.IDEAL_FIGHTS += 1
    if gear_start is None or len(p.SELECTED) > SQUAD:
        bullet.boss_turn(guards=None, turns=(
            KNIGHT_TURNS if p.FLOOR_PACK == KNIGHT_PACK else bullet.MAX_TURNS))
    else:
        chain_turn(gear_start, gear_end)
    return True


def chain_turn(gear_start, gear_end):
    """A turn chained by hand, one drag through a card of every column. With
    Fell Bullet in Yi Sang's slot nothing may hit before it, or Sharp Needle &
    Thread is spent on that: whoever is faster stands on guard, and so does
    his own second skill, which would win a clash. The weak ones who are
    slower win none. They play what the next shot costs, and a counter among
    them stays out of it."""
    p.HOLLOW_TURN += 1
    hollow.check_attack_position()
    collecting = p.IDEAL_COLLECT
    slots = hollow._slot_xs(gear_start, gear_end)
    his, state = bullet._his_slot(slots)
    looks = 0
    # A turn begins with the counters dimmed, and what has changed in colour.
    while not _keep(stock.in_a_fight) and collecting and looks < 15:
        looks += 1
        time.sleep(0.1)
    logging.info("IDEAL: fight %d, turn %d, Yi Sang %s, %s Wrath and %s Pride.", p.IDEAL_FIGHTS,
                 p.HOLLOW_TURN, state or "not seen", *(p.IDEAL_STOCK.get(s, "?") for s in _PAYS))
    sins = aim.card_sins([x + bullet._PORTRAIT_DX for x in slots])
    logging.info("IDEAL: the cards are %s.", ", ".join("/".join(s or "?" for s in two) for two in sins))
    if collecting and _poor_hand(sins):
        logging.info("IDEAL: these cards bring too little Wrath or Pride; the fight starts over.")
        if hollow._retry_stage():
            return
    # The E.G.O menu dims everybody but him.
    plays = [his is not None and x > his and bullet._somebody(x) for x in slots]
    waits, much = _plan(collecting)
    loaded = (state == "corroded" or state == "free" and not waits
              and bullet._load(his, overclocked=much))
    if loaded:
        _keep(p.IDEAL_STOCK.get, OVERCLOCKED if much else PLAIN)
        aim.lay_defences(x + bullet._PORTRAIT_DX for x, later in zip(slots, plays)
                         if x != his and not later)
        sins = [two if later else () for two, later in zip(sins, plays)]
    top = _to_collect(sins)
    if (loaded or collecting) and hollow._drag_in_the_ego(gear_start, gear_end, top):
        hollow.execute_and_hold(enter=False)
        return
    hollow.win_rate()
    hollow.execute_and_hold()


def _poor_hand(sins) -> bool:
    """Whether the cards of the run's first turn bring too little, that is less
    than the plain shot costs. One that did not read may bring what is missing."""
    if not sins or p.IDEAL_WON or p.HOLLOW_TURN > 1 or p.HOLLOW_RETRIES >= MAX_HANDS:
        return False
    top = _to_collect(sins, PLAIN)
    taken = [two[0 if col in top else 1] for col, two in enumerate(sins)]
    short = sum(max(0, need - p.IDEAL_STOCK.get(sin, need) - taken.count(sin))
                for sin, need in PLAIN.items())
    return short > sum(not sin for sin in taken)


def _to_collect(sins, cost=None) -> set:
    """The columns whose upper card brings what the next shot costs. Where one
    card is Wrath and the other Pride it is the one the shot still lacks,
    Wrath before Pride, which every fight brings some of by itself."""
    cost = cost or {**OVERCLOCKED, "wrath": ENOUGH if p.IDEAL_WON else OVERCLOCKED["wrath"]}
    use = [[sin for sin in _PAYS if sin in two] for two in sins]
    have = {sin: p.IDEAL_STOCK.get(sin, 0) + use.count([sin]) for sin in _PAYS}
    top = set()
    for col, wanted in enumerate(use):
        if len(wanted) == 2:
            enough = have["wrath"] >= cost["wrath"] and have["pride"] < cost["pride"]
            wanted = ["pride" if enough else "wrath"]
            have[wanted[0]] += 1
        if wanted and sins[col][1] != wanted[0]:
            top.add(col)
    return top
