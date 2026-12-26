# SPDX-License-Identifier: GPL-3.0-or-later
"""THRILLVADE: six plain sinners who only dodge while two gifts do the damage.

Thrill gives every enemy Rupture as a turn starts and turns it into damage as
it ends. A hit would use the Rupture up, so once the run has the gift every
sinner takes their defence on every turn. Until then the fights go by win rate.

The shop spends everything on Thrill first: the fuel, then its two upties,
with the gifts no craft needs any more sold for them. The other gifts to uptie
come after it, and what is tagged Buy last.

Every step is gated by run_script == THRILL_SCRIPT and called from the generic
fight, reward and shop loops."""

import logging
import time

from .utils.utils import *               # noqa: F401,F403 (bot module style)
from .utils import params as p
from . import aim, hollow
from . import grab as G
from . import mao as M

THRILL_SCRIPT = "thrill"

# --- the plan ------------------------------------------------------------
THRILL = "Thrill"
LASSO = "Barbed Lasso"
VIAL, NIXIE, DOWNPOUR = "Bio-venom Vial", "Nixie Divergence", "Downpour"
FODDER = "Standard-duty Battery"  # the best of the tier 3s a run can open with
# The market tags the run starts from, in the order the cost is spent. They
# are written into its slot on the page, where they are the user's to change.
MARKET_KEEP = (LASSO, THRILL, VIAL, NIXIE, DOWNPOUR)
MARKET_FUSE = (THRILL,)
MARKET_ENHANCE_TWICE = (THRILL, LASSO, VIAL, NIXIE, DOWNPOUR)
MARKET_BUY = {2: (VIAL, NIXIE), 3: (VIAL, NIXIE), 4: (VIAL, NIXIE, DOWNPOUR)}

HUNT_REFRESHES = 4                # Keyword Refreshes for Nixie, which the Vial needs
HEAL_FROM_FLOOR = 3               # from here on every shop heals, not only the fallen


def _has_it() -> bool:
    return THRILL in M._owned()


# --- fights ----------------------------------------------------------------

def begin_run():
    p.MAO_OWNED = set()
    begin_battle()


def begin_battle():
    p.THRILL_TURN = 0
    p.THRILL_LEFT = False                # dodges laid last turn, but not used


def own_turn(gear_start=None, gear_end=None):
    """One turn of a chain battle, or of a focused one without the gears."""
    p.THRILL_TURN = int(getattr(p, "THRILL_TURN", 0) or 0) + 1
    if not _has_it():
        hollow.win_rate()
        hollow.execute_and_hold()
    elif gear_start is None:
        _dodge_by_hand()
    else:
        _dodge_in_the_chain(gear_start, gear_end)


def _dodge_in_the_chain(gear_start, gear_end):
    """A click on every portrait lays the defence into the lower row, which
    the chain then takes from end to end."""
    from .battle import chain, chain_started, hold_through_turn
    row = aim.portraits()
    if not p.THRILL_LEFT:
        aim.lay_defences(row)
    p.THRILL_LEFT = False
    chain(gear_start, gear_end, None, lower_row=True)
    if chain_started():
        logging.info("THRILL: turn %d, all %d dodge.", p.THRILL_TURN, len(row))
        hold_through_turn()
        return
    logging.info("THRILL: the chain did not start turn %d.", p.THRILL_TURN)
    p.THRILL_LEFT = hollow.execute_and_hold()


def _dodge_by_hand():
    """Here a defence needs a target as well, and win rate has given one to
    whoever had their lower card chosen."""
    hollow.win_rate()
    row = aim.portraits()
    done = aim.defend(row, laid=p.THRILL_LEFT)
    left = _still_attack(row) if done else []
    if left:
        done = aim.onto_the_boss([aim.card(x, True) for x in left])
    logging.info("THRILL: turn %d, %d dodge%s.", p.THRILL_TURN, len(row),
                 ", %d of them on a second try" % len(left) if left else "")
    if not done:
        logging.info("THRILL: not everybody has a card; win rate takes the turn.")
        hollow.win_rate()
    p.THRILL_LEFT = hollow.execute_and_hold() or not done


def _still_attack(row) -> list:
    """Whose upper card is still the chosen one."""
    cards = [(x, aim.chosen_card(x)) for x in row]
    return [x for x, chosen in cards if chosen and not chosen[1]]


# --- gift rewards --------------------------------------------------------------

def free_pick(image, owned_x, taken):
    """A gift without a trial beside it: what the plan misses, then the fodder
    a tier 4 takes, then the usual pick. Returns the image for the next one."""
    x = M._plan_gift_x(image, owned_x)
    if x is None and not _has_it():
        at = M._reward_at(FODDER, image)
        if at and G.far_from_owned(at, owned_x) and not G._same_card(at[0], taken):
            win_click(at, tsize=(150, 160))
            x = int(at[0])
            logging.info("THRILL: %s is on offer; taken.", FODDER)
    if x is None:
        return G._take(image, owned_x, taken)
    taken.append(x)
    return G._blank_card(image, x)


# --- the shop --------------------------------------------------------------------

def market(actions=("fuse", "enhance", "heal", "buy", "enhance")):
    """One shop visit, action by action."""
    from . import shop as S
    actions = list(actions)
    tags = dict(getattr(p, "MARKET_GIFTS", None) or {})
    if "fuse" not in actions:
        tags["fuse"] = []
    plan = M.market_plan(tags)
    if "enhance" not in actions:
        plan["levels"] = {}
    if plan["keep"]:
        M._step(S, "the owned shelf", lambda: M._note_owned(S, plan))
    logging.info("THRILL: floor %d shop: has %s; still owed %s.", M._floor(),
                 ", ".join(n for n in plan["keep"] if n in M._owned())
                 or "nothing of the plan",
                 ", ".join(M._missing(plan["fuse"] + plan["hunt"] + plan["extra"]))
                 or "nothing")
    turns = {"swap": lambda: S._swap_turn(), "sell": lambda: S._sell_tagged(),
             "heal": heal, "fuse": lambda: _craft(S, plan),
             "enhance": lambda: _uptie(S, plan), "buy": lambda: _buy(S, plan)}
    for action in actions:
        M._step(S, action, turns[action])


def heal():
    """Whoever is down is brought back. Dodging costs health all the same, so
    the later shops heal everybody."""
    from . import shop as S
    down = int(getattr(p, "DEAD", 0) or 0) > 0
    if down:
        S.revive_idiots()
    if down or M._floor() >= HEAL_FROM_FLOOR:
        S.heal_all()


def _craft(S, plan):
    """The fuse session with nothing kept back. Tier 1 gifts, which no craft
    uses, are sold when the cost runs short of the fuel."""
    if getattr(p, "SKIP_EGO_FUSION", False) or not M._missing(plan["fuse"]):
        return
    M._fuse(S, plan, not getattr(p, "SKIP_EGO_BUYING", False), 0,
            raise_cost=lambda need, limit: _raise(S, plan, need, (1,), limit))


def _raise(S, plan, need, tiers=(1, 2, 3, 4), limit=None) -> bool:
    """Sell gifts the plan does not keep until the cost comes to `need`."""
    p.CUSTOM_SELL_ACTIVE = True
    try:
        with S._keeping("keep_sell", plan["keep"]):
            return bool(S.sell({"need": need}, tiers=tiers, limit=limit))
    finally:
        p.CUSTOM_SELL_ACTIVE = False


def _uptie(S, plan):
    """The upties in their order, none before the crafts are done, and none
    after one the cost does not cover."""
    if M._missing(plan["fuse"]):
        logging.info("THRILL: no uptie yet, the cost is for %s.",
                     ", ".join(M._missing(plan["fuse"])))
        return
    for name in plan["levels"]:
        need = M._bill(S, plan, [name]) if name in M._owned() else 0
        if not need:
            continue
        _raise(S, plan, need)
        M._uptie(S, plan, [name])
        if M._bill(S, plan, [name]):
            return


def _buy(S, plan):
    """The gifts tagged Buy, once nothing is owed on those in hand, as far as
    the shelf shows them. A Keyword Refresh shows a tier 3 like the Vial one
    time in sixty, too seldom to pay for. With it in hand Nixie is worth paying
    for: it lays the Tremor the Vial needs, and shows up one time in five."""
    wanted = M._missing(plan["hunt"] + plan["extra"])
    if (getattr(p, "SKIP_EGO_BUYING", False) or not wanted
            or M._missing(plan["fuse"]) or M._owned_bill(S, plan)):
        return
    most = 0
    if VIAL in M._owned() and NIXIE in plan["hunt"] and NIXIE in wanted:
        most = HUNT_REFRESHES
        _raise(S, plan, M._bill(S, plan, [NIXIE]) + S._SHELF_PRICE[1] + S._PRICE_MARGIN
               + most * S._keyword_fee())
    M._hunt(S, plan, most)
    M._buy_named(S, M._missing(plan["extra"]), 0)
