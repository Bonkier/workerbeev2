# SPDX-License-Identifier: GPL-3.0-or-later
"""Bullet Hell: Faust's Hollow on the way, Yi Sang's Fell Bullet at the boss.

The fights before a boss are Hollow's own (hollow.py): Faust alone, one
overclocked turn each. From floor 3 on all twelve go to the boss, Yi Sang
first. On floors 3 and 4 he overclocks Fell Bullet: from 0 SP or less that
takes him to -45, the shot goes through friend and foe alike, and on the
turns after it the game chooses the E.G.O by itself. Floor 5's shop brings
him to 45 SP, and there the card is used as it is, every turn. The first hit
of the turn has to be his (Sharp Needle & Thread adds half of its damage),
so whoever is faster stands on guard. Three Pride skills in one turn load the
shot in full: his own, the guards of Sinclair and Hong Lu, and what Pride
cards the others have, who hit after him."""

import logging
import time

import cv2
import numpy as np

from .utils.utils import *               # noqa: F401,F403 (bot module style)
from .utils import params as p
from . import aim, hollow, stock
from .hollow import (FAUST, ROSTER, Card, _CONCEIT, _MIRROR, _THREAD, _WELCOME,  # noqa: F401
                     pack_for)

BULLET_SCRIPT = "bullet"
GUNNER = "YISANG"
KEY = (FAUST, GUNNER)             # the run is lost without them
PRIDE_GUARDS = ("SINCLAIR", "HONGLU")
RESONANCE = 3                     # Pride skills in a turn that load it in full
FELL_BULLET = Card(("bullet_plate",), "bullet_overclock", "bullet_slot",
                   (-70, 864, 180, 64))      # from his own slot: a corroded one's sign looks alike
# What the shot costs, as it is and overclocked.
PLAIN, OVERCLOCKED = {"wrath": 2, "pride": 6}, {"wrath": 3, "pride": 9}
# The badge with the sanity at the foot of a sinner's portrait, from the slot:
# blue above 0, grey at 0, red below. It reads 48 and up; a sinner's second
# slot has none, 18 at most.
_SANITY, _BADGE = (41, 1052, 16, 6), 35
BOSS_FROM_FLOOR = 3
LAST_FLOOR = 5

# --- the shop's plan (guide sheet) ---------------------------------------
_TOMB = "Stone Tomb"
_ALLUREMENT = "Fragment of Allurement"
FIRST_UPTIE = (_TOMB, 2)          # floor 1 shop, before the heal and the plan
MARKET_FUSE = (_CONCEIT, _MIRROR, _ALLUREMENT)
MARKET_ENHANCE_TWICE = (_MIRROR,)
# They bring Wrath, which runs short on the later floors.
MARKET_WRATH = ("Child within a Flask", "Oracle", "Blue Zippo Lighter")
# Grand Welcome is never fuel here: the shot lives on its Pride.
MARKET_PROTECTED = MARKET_FUSE + (
    _WELCOME, _THREAD, _TOMB, "Devil's Share", "Value Disposal", *MARKET_WRATH)
# Floors 1 and 2 only collect; floor 3's boss wants both Poise gifts, so its
# shop pays for more shelves, sells and upties.
MARKET_FROM_FLOOR = SELL_FROM_FLOOR = BOSS_FROM_FLOOR

# --- geometry (FHD) ------------------------------------------------------
_SLOTS = tuple(531 + 122 * i for i in range(7))    # as _slot_xs has them
_PORTRAIT_DX = 13                 # from there to the portrait's middle
# On floors 3 and 4. A turn takes half a minute and two of them over again more
# than one, so a boss gets the time to fall on the third.
MAX_TURNS, MAX_RETRIES = 4, 3
_RED = 0.4                        # of a corroded sinner's portrait: 0.52 and
                                  # up, the others' 0.21 at most


def active() -> bool:
    return getattr(p, "RUN_SCRIPT", "") == BULLET_SCRIPT


# --- squad ---------------------------------------------------------------

def begin_run():
    others = [n for n in getattr(p, "SELECTED", None) or [] if n not in (GUNNER, FAUST)]
    hollow.begin_run()
    # Faust comes in last: the next floor needs her alive, and as a guard she
    # would hit before him.
    p.BULLET_SQUAD = [GUNNER] + others + [FAUST]


def squad_for(node: str) -> list:
    """Everybody, Yi Sang first, at the bosses from floor 3 on and in a
    miniboss there; Hollow's own choice in every other fight."""
    if (int(getattr(p, "LVL", 1) or 1) >= BOSS_FROM_FLOOR
            and str(node) in ("Boss", "Miniboss")):
        return list(p.BULLET_SQUAD)
    return hollow.squad_for("" if str(node) == "Boss" else node)


def leads() -> bool:
    """Whether Yi Sang leads the squad on the field."""
    return (getattr(p, "SELECTED", None) or [""])[0] == GUNNER


def forfeit_threshold(dead_boxes, strip) -> int:
    """The run ends with Faust, who clears the way, or with Yi Sang; the
    others die for the shot and do not count."""
    down = hollow.down_in(dead_boxes, strip)
    for name in KEY:
        if name in down:
            logging.info("BULLET: %s is down; the run cannot go on.", name.title())
            return 1
    return len(ROSTER) + 1


def read_map():
    """What the map's strip of sinners tells: whether Faust is corroded, and
    how the two look."""
    hollow.read_map_sp()
    for name in (GUNNER,) + PRIDE_GUARDS:
        hollow._remember_face(name)


# --- the shop ------------------------------------------------------------

def paid_refreshes(name: str, floor=None) -> bool:
    return int(floor or getattr(p, "LVL", 1) or 1) >= MARKET_FROM_FLOOR


def enhance_ready(crafted, floor=None, targets=None) -> bool:
    return int(floor or getattr(p, "LVL", 1) or 1) >= MARKET_FROM_FLOOR


def sell_ready(crafted, floor=None, targets=None) -> bool:
    return (int(floor or getattr(p, "LVL", 1) or 1) >= SELL_FROM_FLOOR
            and hollow.all_crafted(crafted, MARKET_FUSE if targets is None else targets))


def market_plan(floor=None, crafted=(), tags=None) -> dict:
    """The shop plan, the same on every floor: from the run's market tags as
    the preset writes them or the user made of them, else the sheet's."""
    crafted = set(crafted or ())
    tags = tags or {"keep_fuse": MARKET_PROTECTED, "fuse": MARKET_FUSE,
                    "enhance2": MARKET_ENHANCE_TWICE}

    def tagged(key):
        return list(dict.fromkeys(n for n in tags.get(key) or [] if n))
    targets = tagged("fuse")
    # The starting gift's uptie is the first shop's own step.
    return {"protected": tagged("keep_fuse"), "targets": targets,
            "fuse": [n for n in targets if n not in crafted],
            "enhance1": [n for n in tagged("enhance1") if n != FIRST_UPTIE[0]],
            "enhance2": [n for n in tagged("enhance2") if n != FIRST_UPTIE[0]]}


def shop_visit() -> bool:
    """The heal of this visit: on floor 1 the sinner who takes the events'
    checks, on floor 5 Yi Sang, until his badge reads 45 SP."""
    floor = int(getattr(p, "LVL", 1) or 1)
    if floor >= LAST_FLOOR:
        return hollow.heal_visit(ROSTER.index(GUNNER), True)
    name = str(getattr(p, "HOLLOW_HEAL", "") or "")
    checks = floor == 1 and name in ROSTER and name not in (FAUST, GUNNER)
    return hollow.heal_visit(ROSTER.index(name) if checks else None, False)


# --- a turn --------------------------------------------------------------

def _reddest(slots):
    """The slot whose portrait is the red one of a corroded sinner, or None."""
    share = {}
    for x in slots:
        hsv = cv2.cvtColor(hollow._frame((int(x) - 18, 950, 62, 60)), cv2.COLOR_BGR2HSV)
        hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        share[x] = float((((hue <= 6) | (hue >= 174)) & (sat > 150) & (val > 90)).mean())
    x = max(share, key=share.get) if share else None
    return x if x is not None and share[x] >= _RED else None


def _his_slot(slots):
    """(x, how he is): "free", "out" for a turn he cannot act on, "corroded",
    or (None, "")."""
    x, free = hollow._face_slot(slots, GUNNER)
    if x is not None:
        return x, "free" if free else "out"
    x = _reddest(slots)
    if x is not None:
        return x, "corroded"
    x = _search_him(slots) if GUNNER not in p.FACES else None
    return x, "free" if x is not None else ""


def _search_him(slots):
    """A run that starts in the middle of a fight has not seen his face on the
    map. Only his E.G.O menu shows Fell Bullet, and then his portrait is kept."""
    views = [hollow._frame((int(x) - 5, 958, 57, 51)).copy() for x in slots]
    for x, view in zip(slots, views):
        box = hollow.open_ego_menu(x, alone=False, card=FELL_BULLET)
        if hollow._menu_open():
            hollow._close_menu()
        if box:
            face = cv2.resize(view, (54, 48), interpolation=cv2.INTER_AREA)
            p.FACES[GUNNER] = (cv2.cvtColor(face, cv2.COLOR_BGR2GRAY), hollow._colour(face))
            logging.info("BULLET: Yi Sang is the one with Fell Bullet, at x=%d.", x)
            return x
    return None


def _load(x, overclocked: bool) -> bool:
    """Fell Bullet into his slot, overclocked when that is asked for and the
    resources allow it. One he did not get to in the turn before is there, and
    on turn 1 one from before an interruption. Another click takes it out."""
    dx, *rest = FELL_BULLET.where
    card = FELL_BULLET._replace(where=(int(x) + dx, *rest))
    if hollow._slotted(card, 0.8 if p.HOLLOW_TURN > 1 else 0.87):
        logging.info("BULLET: the overclocked Fell Bullet is in the slot already.")
        return True
    box = hollow.open_ego_menu(x, alone=False, card=card)
    if box is None or not hollow._affordable(box):
        if box is not None:
            logging.info("BULLET: Fell Bullet lacks its resources.")
        if hollow._menu_open():
            hollow._close_menu()
        return False
    if overclocked and hollow.overclock(box, card):
        return hollow.slot_card(box, True, card)
    return hollow.slot_card(box, False, card)


def _badge(x):
    """The colour where the sanity badge sits, blue first."""
    dx, *rest = _SANITY
    return hollow._frame((int(x) + dx, *rest)).reshape(-1, 3).mean(axis=0)


def _sane(x) -> bool:
    """Whether his sanity is above 0. The overclocked shot then no longer goes
    through all friends and takes no more than the plain one. It also kills
    the red rose of floor 4 by itself, which gives all of that back to him."""
    blue, _green, red = _badge(x)
    return bool(red < 0.78 * blue)


def _defend(slots, more=()):
    if not aim.defend([x + _PORTRAIT_DX for x in slots], more):
        hollow.win_rate()                 # it takes back a card still in hand


def _on_guard(slots, his, names) -> list:
    """Whoever is faster than he is, and those of `names`, who have a Pride
    guard. The slots of these."""
    pride = [x for x in (hollow._face_slot(slots, name)[0] for name in names) if x is not None]
    _defend([x for x in slots if x < his or x in pride])
    return pride


def _more_pride(slots, his, sins, guards):
    """What his shot and the guards leave open of the three Pride skills comes
    from those who act after him and have a Pride card. Where win rate chose
    the other one, theirs goes onto the boss instead."""
    have, left = 1 + len(guards), []
    for x, (upper, lower) in zip(slots, sins):
        chosen = (x > his and x not in guards and "pride" in (upper, lower)
                  and aim.chosen_card(x + _PORTRAIT_DX))
        if chosen and (lower if chosen[1] else upper) == "pride":
            have += 1
        elif chosen:
            left.append(aim.card(x + _PORTRAIT_DX, lower == "pride"))
    more = left[:max(0, RESONANCE - have)]
    logging.info("BULLET: %d Pride skill(s) in the turn, %d of them by hand.", have + len(more), len(more))
    if not aim.onto_the_boss(more):
        hollow.win_rate()


def _somebody(x) -> bool:
    """A sinner's own slot, not the second one of somebody."""
    return bool(_badge(x).max() >= _BADGE)


def _first_to_hit(slots, his, sins, lacks=0):
    """Everybody on guard, his own second skill too, so that nothing hits
    before his shot. That second skill evades with Pride. Cards of the slowest,
    who come after him, are played onto the boss: first the Wrath the next
    shot `lacks`, then what is missing of three Pride skills."""
    later = [(x, two) for x, two in zip(slots, sins) if x > his]
    have = 1 + bool(later and not _somebody(later[0][0]))
    later = [(x, two) for x, two in reversed(later) if _somebody(x)]
    more = {x: two[1] == "wrath" for x, two in [c for c in later if "wrath" in c[1]][:lacks]}
    wrath = len(more)
    pride = [c for c in later if "pride" in c[1] and c[0] not in more][:RESONANCE - have]
    more.update({x: two[1] == "pride" for x, two in pride})
    logging.info("BULLET: %d Pride skill(s) in the turn, %d of them by hand, and %d Wrath.",
                 have + len(pride), len(pride), wrath)
    _defend([x for x in slots if x != his and x not in more],
            [aim.card(x + _PORTRAIT_DX, lower) for x, lower in more.items()])


def _in_stock() -> dict:
    """What there is of the shot's resources. A turn begins with the counters
    dimmed."""
    for _ in range(10):
        held = {sin: stock.in_a_fight(sin) for sin in OVERCLOCKED}
        if None not in held.values():
            break
        time.sleep(0.1)
    return held


def _pays(held) -> bool:
    """Whether there is enough for one more shot."""
    return all((held.get(sin) or 0) >= need for sin, need in PLAIN.items())


def _lacks(held, shots) -> int:
    """How much Wrath the next shot lacks once so many plain ones are paid.
    With none the overclocked one is on its way, and that goes through
    everybody who could bring it."""
    if held.get("wrath") is None or not shots:
        return 0
    return max(0, OVERCLOCKED["wrath"] - held["wrath"] + shots * PLAIN["wrath"])


def _for_the_next(slots, his, sins, held):
    """A turn he cannot pay for. He evades, and whoever has a card of what is
    missing plays it onto the boss: an enemy who falls before their turn takes
    the resource with him."""
    short = [sin for sin, need in OVERCLOCKED.items() if (held[sin] or 0) < need]
    cards = [(x, next((sin for sin in short if sin in two), None), two) for x, two in zip(slots, sins)]
    cards = [aim.card(x + _PORTRAIT_DX, two[1] == sin) for x, sin, two in cards if sin and x != his]
    logging.info("BULLET: %d card(s) of %s for the next shot.", len(cards), " and ".join(short))
    _defend([his], cards)


def own_turn(gear_start=None, gear_end=None) -> bool:
    """A turn he leads. Any other is Hollow's."""
    if leads():
        boss_turn()
    return leads()


def boss_turn(guards=PRIDE_GUARDS, turns=MAX_TURNS):
    """One turn of a fight all twelve take part in. `guards` are those whose
    guard is Pride. With None nobody else hits before his shot, and a turn he
    cannot pay for brings the resources. A boss who stands after `turns` is
    fought anew unless there is enough for one more shot, and after MAX_TURNS
    in any case. Unpaid ones do not count: the stage gives no more back."""
    last = int(getattr(p, "LVL", 1) or 1) >= LAST_FLOOR
    if p.HOLLOW_TURN == 0:
        p.BULLET_UNPAID = 0
    paid = p.HOLLOW_TURN - p.BULLET_UNPAID
    anew = not last and p.HOLLOW_NODE == "Boss" and p.HOLLOW_RETRIES < MAX_RETRIES
    if anew and paid >= MAX_TURNS and hollow._retry_stage():
        return
    hollow.check_attack_position()
    slots = hollow.gear_slots() or list(_SLOTS)
    his, state = _his_slot(slots)
    held = _in_stock() if guards is None and state and not last else {}
    if anew and turns <= paid < MAX_TURNS and not _pays(held) and hollow._retry_stage():
        return
    p.HOLLOW_TURN += 1
    logging.info("BULLET: turn %d, Yi Sang %s.", p.HOLLOW_TURN,
                 {"free": "takes aim", "out": "cannot act",
                  "corroded": "is corroded, the E.G.O is chosen"}.get(state, "not seen"))
    plain = state == "free" and (last or _sane(his))
    loaded = state == "corroded" or state == "free" and _load(his, overclocked=not plain)
    unpaid = state == "free" and not loaded
    p.BULLET_UNPAID += unpaid
    by_hand = not last and (loaded or unpaid and guards is None)
    # Win rate dims what it does not choose, so the cards are read before it.
    sins = aim.card_sins([x + _PORTRAIT_DX for x in slots]) if by_hand else []
    hollow.win_rate()
    if by_hand and unpaid:
        _for_the_next(slots, his, sins, held)
    elif by_hand and guards is None:
        # Corroded he shoots from both his slots.
        shots = 2 if state == "corroded" else plain or (held.get("wrath") or 0) < OVERCLOCKED["wrath"]
        _first_to_hit(slots, his, sins, _lacks(held, shots))
    elif by_hand:
        _more_pride(slots, his, sins, _on_guard(slots, his, guards))
    hollow.execute_and_hold()
