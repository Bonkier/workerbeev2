# SPDX-License-Identifier: GPL-3.0-or-later
"""MAO: the Mao Branch Rupture team.

Fights are the generic ones with two rules. On floors 1 to 3 they are chained
by hand so that no Skill 3 goes in (its animations are what makes this team
slow), except the boss nodes of floors 2 and 3; those, and every fight from
floor 4, are win rate and Enter. The floor 2 boss in Hell's Chicken opens
with Faust's Lasso on the big chicken.

A gift reward is picked by its Mounting Trial, the lowest Max HP % first.

The shop follows the market tags: the gifts to buy that are also uptied are
looked for with Keyword Refresh, the crafts are fused for from the spare
gifts, and a floor whose fusion is switched off stocks tier 3 and tier 2
gifts for them instead. What is left goes to the skill swaps still open.

Every step is gated by run_script == MAO_SCRIPT and called from the generic
fight, reward and shop loops."""

import logging
import time

import cv2
import numpy as np

from .utils.utils import *               # noqa: F401,F403 (bot module style)
from .utils import game_window, params as p
from . import aim
from . import grab as G
from .market_catalog import made_of, recipe_parts
from .hollow import (choose_by, execute_and_hold, _BY_DAMAGE, _BY_WIN_RATE,
                     _card_centre, _close_menu, _enemy_slots, _frame,
                     _menu_open, _start_shown)

MAO_SCRIPT = "mao"

# --- the plan ------------------------------------------------------------
_BOLUS = "Heishou Bolus - Mao"
_TALISMAN = "Talisman Bundle"
_POWDER = "Smoking Gunpowder"
_THRILL = "Thrill"
_BRANCH = "Thunderbranch"
_BATTERY = "Standard-duty Battery"
_WINE = "Trash Crab Brain Wine"
_SEEKER = "Deathseeker"
# The market tags the run starts from, each list in the order the cost is
# spent. They are written into its slot on the page, where they and their
# order are the user's to change; the shop reads the slot.
MARKET_KEEP = (_BOLUS, _TALISMAN, _POWDER, _THRILL, _BRANCH, _BATTERY, _WINE,
               _SEEKER)
MARKET_BUY = (_TALISMAN, _WINE, _SEEKER)
MARKET_FUSE = (_THRILL, _BRANCH, _BATTERY)
MARKET_ENHANCE_TWICE = (_TALISMAN, _POWDER, _THRILL, _BRANCH)
MARKET_OPTIONAL = (_WINE, _SEEKER)        # only the run that's Hard throughout
# Stock up there, craft from the next shop on: Hard throughout, and Normal up
# to floor 4.
NO_CRAFT_FLOORS = (1,)
NO_CRAFT_FLOORS_NORMAL = (1, 2)

# --- the fights ----------------------------------------------------------
CHAIN_FLOORS = (1, 2, 3)          # chained by hand; win rate on the others
BOSS_WIN_RATE = (2, 3)            # and on the boss nodes of these
LASSO_FLOOR = 2
LASSO_PACK = "HellsChicken"
LASSO_TURNS = 2                   # turn 1, or turn 2 when turn 1 could not
AIM_TRIES = 3                     # a turn, each on another of the boss's slots
# On these turns every skill goes onto the boss by hand, and onto which part
# of it: with the first turn survived, both rates send them to the Knight of
# Despair's sword, or to the roses around the Sign of Roses.
BY_HAND = {"HatredandDespair": ((2,), ()),
           "Line2": ((2,), (aim.SIGNPOST, aim.FLESH))}

# --- geometry (FHD) ------------------------------------------------------
_BADGE_ROW = (470, 940, 880, 110)
_BADGE_Y = 990
_TILE_ROW = (470, 770, 880, 160)
_EGO_SLOT_YS = (885, 876, 896)    # a column's bottom card, clear of the upper
_PARK = (960, 160)                # nothing to point at there
_CLASH_NAME = (800, 140, 142, 86)  # the skill's name while a slot is pointed at
_AIM_SETTLE = 2.0                 # the camera moves this long after a pick-up
_CARD_BAND = (0, 150, 1920, 420)
_SLOT_BAND = (560, 180, 1140, 480)
_SLOT_SIZES = (60, 66, 72, 78, 84)
_SLOT_CONF = 0.5
_BIG_CHICKEN = (1248, 411)        # its middle slot while a skill is aimed
_HOLD_MAX = 2.5
_WRONG_MENU = 0.7                 # an open menu without the card this long

_UNKNOWN_NODES = ("", "Unknown")


def _floor() -> int:
    return int(getattr(p, "LVL", 1) or 1)


def _log(text, *args, level=logging.INFO):
    """A line under the name of the run on: Thrillvade shops with parts of this."""
    logging.log(level, "%s: " + text, (p.RUN_SCRIPT or MAO_SCRIPT).upper(), *args)


def begin_run():
    p.MAO_OWNED = set()
    begin_battle()


def begin_battle():
    p.MAO_TURN = 0
    p.MAO_LASSO_OVER = False


# --- fights ----------------------------------------------------------------

def chains_by_hand() -> bool:
    """Whether this fight is chained card by card instead of win rated."""
    floor = _floor()
    if floor not in CHAIN_FLOORS:
        return False
    return not (floor in BOSS_WIN_RATE
                and getattr(p, "NODE_KIND", "") == "Boss")


def win_rate_turn(focused: bool):
    """A turn that is not chained by hand: win rate and Enter. The Hell's
    Chicken boss opens with Lasso in Faust's slot, aimed at the big
    chicken."""
    p.MAO_TURN = int(getattr(p, "MAO_TURN", 0) or 0) + 1
    due = _lasso_due(focused)
    if due:
        column = _lasso_ready()
        if column and _aim_lasso(column):
            p.MAO_LASSO_OVER = True
            execute_and_hold()
            return
    _set_win_rate()
    if due:
        win_moveTo(_PARK)                 # a card pointed at lights up as well
        if _lasso_tile(0.6):
            logging.info("MAO: Lasso goes where win rate put it.")
            p.MAO_LASSO_OVER = True
            execute_and_hold()
            return
        logging.info("MAO: turn %d goes without Lasso.", p.MAO_TURN)
    turns, parts = BY_HAND.get(getattr(p, "FLOOR_PACK", "") or "", ((), ()))
    if (getattr(p, "NODE_KIND", "") == "Boss" and p.MAO_TURN in turns
            and not aim.everybody_on_the_boss(parts)):
        _set_win_rate()
    execute_and_hold()


def _lasso_due(focused: bool) -> bool:
    if (p.SKIP_EGO_BATTLE or getattr(p, "MAO_LASSO_OVER", False)
            or p.MAO_TURN > LASSO_TURNS):
        return False
    pack = getattr(p, "FLOOR_PACK", "") or ""
    if pack != LASSO_PACK and (pack or _floor() != LASSO_FLOOR):
        return False
    node = getattr(p, "NODE_KIND", "") or ""
    return node == "Boss" or (focused and node in _UNKNOWN_NODES)


def _set_win_rate():
    """Win rate on, or damage rate at a boss the run fights by it. P switches
    either off again, so it is read first."""
    by_damage = (getattr(p, "NODE_KIND", "") == "Boss"
                 and _floor() in (getattr(p, "BOSS_DAMAGE_FLOORS", None) or ()))
    sign = _BY_DAMAGE if by_damage else _BY_WIN_RATE
    if not now.button(sign, "winrate", method=cv2.TM_SQDIFF_NORMED):
        choose_by(sign)


def _lasso_ready():
    """Lasso chosen and win rate on. The x of Faust's column, or None when
    Lasso cannot be had."""
    column = _choose_lasso()
    if column is None:
        logging.warning("MAO: no E.G.O menu showed the Lasso card; the boss "
                        "is fought without it.")
        p.MAO_LASSO_OVER = True
    if not column:
        return None
    _set_win_rate()
    return column


def _lasso_picture(note):
    """The screen as it stands when the Lasso opening did not go to plan."""
    dump_template_diag("mao_lasso", "mao_lasso_tile", "mao_faust",
                       "winrate_on", "hollow_start", note=note)


def _badge_columns() -> list:
    """X of every sinner badge under the bar, by its orange frame."""
    hsv = cv2.cvtColor(_frame(_BADGE_ROW), cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([5, 150, 150]), np.array([22, 255, 255]))
    xs, run = [], []
    for i, count in enumerate(list(mask.sum(axis=0) // 255) + [0]):
        if count >= 12:
            run.append(i)
            continue
        if len(run) >= 30:
            x = _BADGE_ROW[0] + (run[0] + run[-1]) // 2
            if not xs or x - xs[-1] > 60:
                xs.append(int(x))
        run = []
    return xs[:7]


def _choose_lasso():
    """Open Faust's E.G.O menu and have Lasso chosen. The x of her column
    when it is, 0 when the card would not take, None when no menu showed the
    card."""
    badge = LocateRGB.locate(PTH["mao_faust"], region=_BADGE_ROW, conf=0.8)
    if badge:
        columns = [int(gui.center(badge)[0])] * 2
    else:
        columns = _badge_columns()
        logging.info("MAO: Faust's badge was not recognised; trying the "
                     "badges at %s.", columns)
    for x in columns:
        plate = _hold_badge(x)
        if plate is not None:
            return x if _choose_card(plate) else 0
    return None


def _lasso_plate():
    return LocateRGB.locate(PTH["mao_lasso"], region=_CARD_BAND, conf=0.86)


def _hold_badge(x: int):
    """Hold the badge at `x` until its E.G.O menu shows Lasso's name plate.
    Returns the plate's box, or None (no menu, or another sinner's, which
    is closed again)."""
    win_moveTo(x, _BADGE_Y)
    time.sleep(0.1)
    plate, opened = None, None
    gui.mouseDown()
    start = time.time()
    try:
        while time.time() - start < _HOLD_MAX:
            time.sleep(0.15)
            plate = _lasso_plate()
            if plate:
                break
            if opened is None:
                opened = time.time() if _menu_open() else None
            elif time.time() - opened > _WRONG_MENU:
                break
    finally:
        gui.mouseUp()
    time.sleep(0.3)
    plate = plate or _lasso_plate()
    if plate:
        return plate
    if _menu_open():
        logging.info("MAO: the menu from x=%d has no Lasso card.", x)
        _close_menu()
    return None


def _card_chosen(plate) -> bool:
    """A chosen card has a bright yellow border: along both sides and the
    bottom of the card around its name plate."""
    cx, cy = plate[0] + plate[2] // 2, plate[1] + plate[3] // 2
    left, top = max(0, cx - 146), max(0, cy - 330)
    right, bottom = min(1920, cx + 184), min(1080, cy + 242)
    hsv = cv2.cvtColor(_frame((left, top, right - left, bottom - top)),
                       cv2.COLOR_BGR2HSV)
    yellow = ((hsv[..., 0] >= 10) & (hsv[..., 0] <= 25)
              & (hsv[..., 1] >= 200) & (hsv[..., 2] >= 200))
    sides = (yellow[60:-40, :14].any(axis=1), yellow[60:-40, -14:].any(axis=1),
             yellow[-14:, 30:-30].any(axis=0))
    return all(float(side.mean()) >= 0.6 for side in sides)


def _choose_card(plate) -> bool:
    """Lasso into the slot by a double click on its card; the menu closing
    is the proof. A card with the chosen border is left as it is."""
    if _card_chosen(plate):
        logging.info("MAO: Lasso is chosen already.")
        _close_menu()
        return True
    cx, cy = _card_centre(plate)
    for _ in range(2):
        win_click(cx, cy, tsize=(20, 20))
        time.sleep(0.08)
        win_click(cx, cy, tsize=(20, 20), delay=0)
        if loc.button("winrate", wait=2.1):
            time.sleep(0.15)
            logging.info("MAO: Lasso chosen for Faust.")
            return True
    logging.info("MAO: the Lasso card would not take; closing the menu.")
    _close_menu()
    return False


def _lasso_tile(timeout=1.5):
    """Centre of the Lasso card in the skill row, or None."""
    start = time.time()
    while True:
        box = LocateRGB.locate(PTH["mao_lasso_tile"], region=_TILE_ROW, conf=0.8)
        if box:
            x, y = gui.center(box)
            return int(x), int(y)
        if time.time() - start >= timeout:
            return None
        time.sleep(0.2)


def _light_lasso(column: int):
    """Point at the bottom slot of Faust's column, where the E.G.O always
    sits, until Lasso lights up there. The spot to click, which is the slot
    itself when nothing lit."""
    x = round(909 + (column - 909) * 0.942)       # the columns lean inwards
    if game_window.on_a_phone():
        logging.info("MAO: win rate took the skill above Lasso; clicking "
                     "Faust's bottom slot.")
        return x, _EGO_SLOT_YS[0]
    for y in _EGO_SLOT_YS:
        win_moveTo((x, y), tsize=(6, 6))
        if _lasso_tile(0.6):
            logging.info("MAO: win rate took the skill above Lasso; clicking "
                         "Lasso in Faust's bottom slot at %s.", (x, y))
            return x, y
    logging.info("MAO: Lasso did not light up in Faust's bottom slot; "
                 "clicking the slot all the same.")
    _lasso_picture("Faust's bottom slot pointed at; Lasso did not light up")
    return x, _EGO_SLOT_YS[0]


def _pick_up_lasso(spot) -> bool:
    """Click Lasso in Faust's column, which opens the aiming view."""
    for _ in range(2):
        win_click(spot, tsize=(14, 14), delay=0)
        if wait_while_condition(lambda: now.button("winrate"),
                                interval=0.15, timer=1.5):
            return True
    logging.info("MAO: Lasso could not be picked up from Faust's column.")
    _lasso_picture("Lasso clicked twice; the aiming view did not open")
    return False


def _on_the_boss() -> bool:
    """Whether win rate has aimed Lasso at the boss already: a slot that is
    pointed at names the skill that meets it. The middle one goes first."""
    row = [] if game_window.on_a_phone() else _boss_slots(_slot_frames())
    if len(row) < 2:
        return False
    middle = (row[0][0] + row[-1][0]) / 2
    for slot in sorted(row, key=lambda s: abs(s[0] - middle))[:3]:
        win_moveTo(slot, tsize=(8, 8))
        start = time.time()
        while time.time() - start < 0.4:
            if LocateGray.check(PTH["mao_lasso_name"], region=_CLASH_NAME,
                                wait=False, conf=0.9):
                win_moveTo(_PARK)
                logging.info("MAO: win rate has Lasso on the boss's slot at %s "
                             "already.", slot)
                return True
            time.sleep(0.04)
    win_moveTo(_PARK)
    time.sleep(0.2)
    return False


def _aim_lasso(column: int) -> bool:
    """Put Lasso on the big chicken. START hides while a sinner is left
    without a skill, so it tells an aim that took from one the game dropped;
    a dropped one is made again on another of the boss's slots."""
    # Win rate aims Lasso at the middle slot when it takes it by itself, and
    # a click there takes it off again: another slot of the boss goes first.
    first = 1 if _lasso_tile(0.7) else 0
    if first and _on_the_boss():
        return True
    for attempt in range(AIM_TRIES):
        if not _pick_up_lasso(_lasso_tile(0.3) or _light_lasso(column)):
            return False
        targets = _boss_targets()
        turn = attempt + first
        for target in targets[turn:] + targets[:turn]:
            win_moveTo(target, tsize=(16, 16))
            time.sleep(0.4)               # the game has to see it there first
            win_click()
            if loc.button("winrate", wait=1.5):
                break
        else:
            _drop_lasso()
            return False
        win_moveTo(_PARK)                 # the boss's info box covers START
        if _start_shown(1.2):
            logging.info("MAO: Lasso aimed at %s (try %d).", target,
                         attempt + 1)
            return True
        logging.info("MAO: the aim at %s did not take (try %d).", target,
                     attempt + 1)
    _lasso_picture("Lasso aimed %d times; START does not show" % AIM_TRIES)
    return False


def _drop_lasso():
    """Out of the aiming view with no target taken: the fight loop reads it
    as a turn being played and would wait on it for good."""
    for way in (lambda: win_click(960, 160, button="right"),
                lambda: gui.press("p", 1, 0.1),
                lambda: win_click(*_BIG_CHICKEN)):
        way()
        if loc.button("winrate", wait=1.5):
            return
    logging.warning("MAO: the aiming view would not close.")
    dump_template_diag("mao_aim", "winrate", "mao_lasso_tile", "hollow_start",
                       note="Lasso picked up, no target taken")


# --- the enemies' skill slots ------------------------------------------------

_SLOT_TEMPLATES = {}


def _slot_template(size: int):
    """The slot's frame as the game draws it: a seven-sided ring, point
    down."""
    if size not in _SLOT_TEMPLATES:
        centre = size / 2.0
        angles = np.pi / 2 + np.arange(7) * 2 * np.pi / 7
        ring = np.zeros((size, size), np.uint8)
        for radius, ink in ((centre, 255), (centre * 0.76, 0)):
            points = np.stack([centre + radius * np.cos(angles),
                               centre + radius * np.sin(angles)], 1)
            cv2.fillPoly(ring, [np.round(points * 16).astype(np.int32)], ink,
                         lineType=cv2.LINE_AA, shift=4)
        _SLOT_TEMPLATES[size] = ring
    return _SLOT_TEMPLATES[size]


def _slot_frames() -> list:
    """Centres of the enemies' skill slots, by the red frame around each."""
    x0, y0, _w, _h = _SLOT_BAND
    hsv = cv2.cvtColor(_frame(_SLOT_BAND), cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    red = (((hue <= 9) | (hue >= 175)) & (sat >= 140) & (sat <= 225)
           & (val >= 90) & (val <= 215)).astype(np.uint8) * 255
    hits = []
    for size in _SLOT_SIZES:
        score = cv2.matchTemplate(red, _slot_template(size), cv2.TM_CCOEFF_NORMED)
        while True:
            _lo, best, _at, (x, y) = cv2.minMaxLoc(score)
            if not best >= _SLOT_CONF:
                break
            hits.append((best, x0 + x + size // 2, y0 + y + size // 2))
            cv2.rectangle(score, (x - 25, y - 25), (x + 25, y + 25), -1, -1)
    slots = []
    for _score, x, y in sorted(hits, reverse=True):
        if all(abs(x - sx) > 35 or abs(y - sy) > 35 for sx, sy in slots):
            slots.append((x, y))
    return sorted(slots)


def _boss_slots(slots) -> list:
    """The slots side by side at one height that make the longest group, the
    one further right when two are as long: the boss stands on the right
    with three, its chicks have one each."""
    groups = []
    for x, y in sorted(slots):
        for group in groups:
            if x - group[-1][0] <= 130 and abs(group[-1][1] - y) <= 25:
                group.append((x, y))
                break
        else:
            groups.append([(x, y)])
    return max(groups, key=lambda g: (len(g), g[-1][0])) if groups else []


def _boss_targets(timeout=5.0) -> list:
    """Where to put the card, best first: the boss's middle slot, then its
    others, read once the camera has stopped: not before _AIM_SETTLE, and
    when two looks in a row agree. A click made while it moves is dropped."""
    last, start = [], time.time()
    while time.time() - start < timeout:
        slots = _slot_frames() or sorted(_enemy_slots())
        if (time.time() - start >= _AIM_SETTLE and slots
                and len(slots) == len(last) and all(
                    abs(a[0] - b[0]) <= 3 and abs(a[1] - b[1]) <= 3
                    for a, b in zip(slots, last))):
            break
        last = slots or last
        time.sleep(0.2)
    row = _boss_slots(last)
    if row:
        middle = (row[0][0] + row[-1][0]) / 2
        row = sorted(row, key=lambda s: abs(s[0] - middle))
    row = row[:3] + [_BIG_CHICKEN]
    logging.info("MAO: boss slots to aim at: %s.", row)
    return row


# --- gift rewards --------------------------------------------------------------

# How much a Mounting Trial raises the enemies' Max HP, in %, by floor and
# by the numeral after its name (0 where the name carries none).
TRIAL_HP = {
    1: {"Resilient": {1: 2.5}, "Growth": {1: 5}},
    2: {"BodyUp": {1: 2.5}, "Keen": {1: 5}, "Resilient": {2: 7.5, 3: 5},
        "Growth": {2: 10}},
    3: {"Keen": {2: 7.5, 3: 5}, "Resilient": {4: 7.5, 5: 5}, "Growth": {3: 15},
        "ClashPower": {0: 7.5}, "FinalPower": {0: 5}, "BasePower": {0: 2.5}},
    4: {"Keen": {4: 15}, "BodyUp": {2: 10, 3: 10}, "Growth": {4: 30},
        "ClashPower": {0: 15}, "FinalPower": {0: 12.5}, "BasePower": {0: 10}},
    5: {"Keen": {5: 10}, "BodyUp": {4: 7.5, 5: 5}, "Growth": {5: 25},
        "ClashPower": {0: 10}, "FinalPower": {0: 7.5}, "BasePower": {0: 5}},
}
# Pen strokes met near the top and near the foot of each numeral.
_NUMERALS = {(1, 1): 1, (2, 2): 2, (3, 3): 3, (3, 2): 4, (2, 1): 5}


def trial_hp(name: str, numeral: int, floor: int) -> float:
    """The Max HP % of a trial: its floor and name settle it but for three
    pairs, which the numeral tells apart. An unread numeral counts as the
    higher of the pair, and a trial the floor's list does not have is
    looked up on the others."""
    if name not in G.HP_TRIALS:
        return 0.0
    here = TRIAL_HP.get(int(floor), {}).get(name)
    if here:
        return float(here.get(numeral, max(here.values())))
    others = [t[name] for t in TRIAL_HP.values() if name in t]
    exact = [t[numeral] for t in others if numeral in t]
    return float(max(exact or [v for t in others for v in t.values()]))


def _strokes(row) -> int:
    ink = np.concatenate(([False], row))
    return int(np.count_nonzero(ink[1:] & ~ink[:-1]))


def read_numeral(strip, box) -> int:
    """The Roman numeral (1 to 5) after a trial's name on the trial row, or
    0: told by the strokes crossing its top and its foot. `strip` is the
    row at 1920 wide."""
    x, y, w, h = (int(v) for v in box)
    part = strip[y:y + h, x + w:x + w + 60]
    if not part.size:
        return 0
    ink = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY) >= 120
    rows = np.flatnonzero(ink.any(axis=1))
    if not len(rows) or rows[-1] - rows[0] < 8:
        return 0
    first, last = int(rows[0]), int(rows[-1])

    def usual(at):
        counts = [_strokes(ink[r]) for r in at]
        return max(set(counts), key=counts.count)

    return _NUMERALS.get((usual(range(first + 2, first + 6)),
                          usual(range(last - 3, last))), 0)


def get_gift_low_hp(image, owned_x, trials_image, taken=None):
    """One gift reward by its Mounting Trial: the cards that raise the
    enemies' Max HP more than the lowest one left are set aside, and the
    rest is chosen from by the plan's missing gifts, then as usual. A gift
    marked Owned comes last among equals (a second copy is fuel), and a
    card whose trial cannot be read stays in. `taken` holds the cards
    picked on this screen already. Returns the image for the next pick."""
    taken = [] if taken is None else taken
    strip = trials_image
    if strip.shape[1] != REG["buffs"][2]:
        strip = cv2.resize(strip, tuple(REG["buffs"][2:]),
                           interpolation=cv2.INTER_CUBIC)
    left = {}
    for x, name, box in G.trial_boxes(trials_image):
        if not G._same_card(x, taken):
            left[x] = (trial_hp(name, read_numeral(strip, box), _floor()), name)
    _log("trials on offer: %s; %d taken.",
         ", ".join("%s +%g%% Max HP at x %d" % (left[x][1], left[x][0], x)
                   for x in sorted(left)) or "none read", len(taken))
    view = image.copy()
    doubles = _second_copies(image, owned_x) if owned_x else []
    fair = {x: hp for x, (hp, _name) in left.items()
            if not G._same_card(x, doubles)}
    fair = fair or {x: hp for x, (hp, _name) in left.items()}
    for x in left:
        if fair.get(x, 100.0) > min(fair.values()):
            view = G._blank_card(view, x)
    x = _plan_gift_x(view, owned_x)
    if x is None:
        before = view.copy()
        x = G._picked_x(before, G.get_gift(view, owned_x))
    if x is None and fair:
        x = min(fair, key=lambda at: (fair[at],
                                      not G.far_from_owned((at, 0), owned_x), at))
        win_click(x, 600, tsize=(150, 170))
        _log("took the gift at x %d for its trial.", x)
    if x is None:
        return image
    taken.append(x)
    return G._blank_card(image, x)


def _reward_at(name, view):
    """Centre of the catalogue gift `name` among the cards of `view`, or
    None."""
    from .market_catalog import load_market_catalog
    path = (load_market_catalog().get(name) or {}).get("path")
    if not path:
        return None
    box = LocateRGB.locate(cv2.imread(path), image=view, region=REG["EGO"],
                           conf=0.84, comp=0.94)
    return gui.center(box) if box else None


def _second_copies(image, owned_x) -> list:
    """X of the cards marked Owned that show a gift the plan keeps. With two
    of one on the owned shelf the crafts could spend the uptied one."""
    spots = [_reward_at(name, image)
             for name in market_plan(getattr(p, "MARKET_GIFTS", None))["keep"]]
    return [int(at[0]) for at in spots if at and not G.far_from_owned(at, owned_x)]


def _plan_gift_x(view, owned_x):
    """Click the first gift of the plan the run is still missing among the
    cards of `view`. Returns its x, or None."""
    plan = market_plan(getattr(p, "MARKET_GIFTS", None))
    have = _owned() | _crafted()
    for name in plan["hunt"] + plan["fuse"] + plan["extra"]:
        at = None if name in have else _reward_at(name, view)
        if at and G.far_from_owned(at, owned_x):
            win_click(at, tsize=(150, 160))
            _log("%s is among the rewards; taken.", name)
            return int(at[0])
    return None


# --- the shop --------------------------------------------------------------------

LAST_SHOP = 5
EXTRAS_FROM_FLOOR = 4             # sooner once nothing else is owed
HUNT_REFRESHES = {1: 6}           # Keyword Refreshes for a gift, by floor
_HUNT_REFRESHES_LATER = 2
_CHEAP_FEE = 45                   # shelf refreshes for swaps while gifts are owed
_LOOKS_CAP = 12
_LAST_LOOKS = 4                   # for swaps alone in the last shop: one fight is left


def _owned() -> set:
    owned = getattr(p, "MAO_OWNED", None)
    if owned is None:
        owned = p.MAO_OWNED = set()
    return owned


def _crafted() -> set:
    done = getattr(p, "CUSTOM_FUSE_DONE", None)
    if done is None:
        done = p.CUSTOM_FUSE_DONE = set()
    return done


def _missing(names) -> list:
    have = _owned() | p.RUN_SPENT
    return [n for n in names if n not in have]


def market_plan(tags) -> dict:
    """The floor's market tags as the shop works them, each list in the
    order the page holds it: `hunt` the gifts to buy that are also uptied,
    `fuse` the crafts, `extra` the gifts bought when seen, those a recipe
    on the Fuse list takes last, `levels` the upties by gift, the double ones
    first, `keep` everything no craft may spend."""
    tags = tags if isinstance(tags, dict) else {}

    def listed(mode):
        return list(dict.fromkeys(n for n in tags.get(mode) or () if n))

    levels = dict.fromkeys(listed("enhance2"), 2)
    for name in listed("enhance1"):
        levels.setdefault(name, 1)
    fuse = listed("fuse")
    buy = [n for n in listed("buy") if n not in fuse]
    locked = listed("keep_fuse")
    parts = recipe_parts(n for n in fuse if not set(locked).intersection(recipe_parts([n])))
    return {"hunt": [n for n in buy if n in levels],
            "fuse": fuse,
            "extra": [n for n in buy if n not in levels]
                     + [n for n in parts if not made_of(n) and n not in fuse + buy],
            "levels": levels,
            "keep": list(dict.fromkeys(locked + fuse + buy + list(levels) + parts))}


def market(actions=("buy", "enhance", "fuse", "enhance")):
    """One shop visit, action by action: Buy hunts the gifts to uptie,
    Enhance takes the upties ranked ahead of the crafts when a Fuse is
    still to come and all of them otherwise, Fuse makes the crafts or
    stocks up for them. Then the rest of the cost."""
    from . import shop as S
    actions = list(actions)
    tags = dict(getattr(p, "MARKET_GIFTS", None) or {})
    if "fuse" not in actions:
        tags["fuse"] = []               # and nothing is bought for a craft
    plan = market_plan(tags)
    tagged = bool(plan["hunt"] or plan["fuse"] or plan["extra"] or plan["levels"])
    if "enhance" not in actions:
        plan["levels"] = {}             # no cost is kept back for them
    levels, saved = plan["levels"], S.recipe_saved(actions)
    plan["levels"] = {n: lv for n, lv in levels.items() if n not in saved}
    may_buy = not getattr(p, "SKIP_EGO_BUYING", False)
    buying = tagged and may_buy and "buy" in actions
    if tagged:
        _step(S, "the owned shelf", lambda: _note_owned(S, plan))
        logging.info("MAO: floor %d shop: has %s; still owed %s.", _floor(),
                     ", ".join(n for n in plan["keep"] if n in _owned())
                     or "nothing of the plan",
                     ", ".join(_missing(plan["hunt"] + plan["fuse"])) or "nothing")
    else:
        logging.info("MAO: no market tags on this floor.")
    for at, action in enumerate(actions):
        if action == "swap":
            _step(S, "the swaps", S._swap_turn)
        elif action == "heal":
            _step(S, "the heal", S._heal_turn)
        elif action == "sell":
            _step(S, "the sale", S._sell_tagged)
        elif action == "enhance":
            names = (_before_crafts(plan) if "fuse" in actions[at:]
                     else plan["levels"])
            _step(S, "the upties", lambda: _uptie(S, plan, names))
        elif action == "buy" and buying and plan["hunt"]:
            _step(S, "the hunt", lambda: _hunt(S, plan))
        elif action == "fuse" and _missing(plan["fuse"]):
            if not getattr(p, "SKIP_EGO_FUSION", False):
                _step(S, "the crafts", lambda: _craft(S, plan, may_buy))
            elif may_buy:
                _step(S, "the stock", lambda: _stock_for_later(S, plan))
    if buying or S.open_swaps():
        _step(S, "the rest", lambda: _spend_the_rest(S, plan, buying))
        saved = S.recipe_saved()
        plan["levels"] = {n: lv for n, lv in levels.items() if n not in saved}
        _step(S, "the upties", lambda: _uptie(S, plan, plan["levels"]))


def _step(S, what, call):
    """One part of the visit; an error in it leaves the others standing."""
    try:
        call()
    except (gui.PauseException, StopExecution, Interrupted):
        raise
    except Exception as exc:
        _log("%s errored: %s", what, exc, level=logging.WARNING)
        try:
            S.close_panel()
        except Exception:
            pass


def _note_owned(S, plan):
    """Learn which gifts of the plan the run has: what it bought, crafted or
    saw before stays known, the rest is looked for on the owned shelf."""
    owned = _owned()
    owned |= _crafted() - p.RUN_SPENT
    names = list(dict.fromkeys(_missing(
        plan["hunt"] + plan["fuse"] + plan["extra"] + list(plan["levels"]))))
    if names:
        ClickAction((250, 581), ver="power").execute(click)
        try:
            owned |= S.owned_catalog(names)
        finally:
            S.close_panel()
    p.CUSTOM_FUSE_DONE = _crafted() | {n for n in plan["fuse"] if n in owned}


def _before_crafts(plan) -> list:
    """The upties ranked ahead of the first craft still owed."""
    names = list(plan["levels"])
    first = next((n for n in _missing(plan["fuse"]) if n in names), None)
    return names[:names.index(first)] if first else names


def _bill(S, plan, names) -> int:
    """Cost of the upties `names` still owe."""
    if getattr(p, "SKIP_EGO_ENHANCING", False):
        return 0
    return S._uptie_reserve([(n, plan["levels"][n]) for n in names
                             if n in plan["levels"]],
                            getattr(p, "CUSTOM_ENHANCE_DONE", None) or {})


def _owned_bill(S, plan) -> int:
    return _bill(S, plan, [n for n in plan["levels"] if n in _owned()])


def _uptie(S, plan, names):
    """Uptie the owned gifts among `names`, in their order."""
    due = [n for n in names if n in _owned() and _bill(S, plan, [n])]
    if due:
        S._enhance_catalog([(n, plan["levels"][n]) for n in due], sure=True)


def _covers(S, room, tier, kept) -> bool:
    """Whether the cost beyond what is kept covers a gift of this tier. With
    nothing kept the shelf answers: a gift the cost does not cover is not
    read there."""
    return not kept or room >= S._SHELF_PRICE.get(tier, 250) + S._PRICE_MARGIN


def _buy_named(S, names, kept) -> int:
    """Buy the gifts `names` the shelf shows, down to `kept`. Returns how
    many gifts the shelf shows at all."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    dud = []
    while True:
        shelf = S.update_shelf()
        shown = sum(len(v) for v in S.get_shop(shelf).values())
        seen = S._shelf_gifts(shelf, _missing(names))
        funds = S._settled_cost() if seen else 0
        name = next((n for n in names if n in seen and n not in dud
                     and _covers(S, funds - kept, (cat.get(n) or {}).get("tier"),
                                 kept)), None)
        if name is None:
            return shown + len(seen)
        left = S._buy_shelf_gift(seen[name], funds, tsize=(90, 90))
        if left is None:
            dud.append(name)
            _log("%s on the shelf would not sell.", name)
            continue
        _owned().add(name)
        p.RUN_BOUGHT.add(name)
        _log("bought %s (%d cost left).", name, left)


def _buy_fodder(S, plan, kept):
    """Buy the tier 3s, then the tier 2s, the shelf shows, down to `kept`:
    fuel for the crafts. Gifts the plan keeps are no fuel and stay."""
    dud = []
    while len(dud) < S._BUY_FAILS_CAP:
        shelf = S.update_shelf()
        shown = S.get_shop(shelf)
        keeps = list(S._shelf_gifts(shelf, plan["keep"]).values())
        spots = [(tier, pos) for tier in (3, 2) for pos in shown.get(tier) or []
                 if not S._near(pos, dud) and not S._near(pos, keeps, tol=70)]
        if not spots:
            return
        funds = S._settled_cost()
        pick = next(((t, pos) for t, pos in spots
                     if _covers(S, funds - kept, t, kept)), None)
        if pick is None:
            return
        left = S._buy_shelf_gift(pick[1], funds)
        if left is None:
            dud.append(pick[1])
            continue
        logging.info("MAO: bought a tier %d for the crafts (%d cost left).",
                     pick[0], left)


def _hunt(S, plan, most=None):
    """The gifts to buy and uptie, on the shelf as it is, after the free
    refresh, then by Keyword Refresh while the cost also covers the gift
    and the upties owed on what is in hand. Fuel on a shelf that is about
    to go is bought with what the hunt does not need."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    paid, blind = 0, 0
    if most is None:
        most = HUNT_REFRESHES.get(_floor(), _HUNT_REFRESHES_LATER)
    while _missing(plan["hunt"]):
        kept = _owned_bill(S, plan)
        shown = _buy_named(S, plan["hunt"], 0)
        _buy_named(S, _missing(plan["fuse"]), kept)
        left = _missing(plan["hunt"])
        if not left:
            return
        entry = cat.get(left[0]) or {}
        need = (kept + S._SHELF_PRICE.get(entry.get("tier"), 250)
                + S._PRICE_MARGIN)
        if _missing(plan["fuse"]):
            _buy_fodder(S, plan, need + _bill(S, plan, left[:1])
                        + 2 * S._keyword_fee())
        blind = 0 if shown else blind + 1
        if blind >= S._BLIND_SHELVES_CAP:
            _log("%d shelves in a row show no gift at all; no more refreshes.",
                 blind, level=logging.WARNING)
            return
        if not S._refresh_fee():
            S.new_shelf()
            continue
        fee, funds = S._keyword_fee(), S._settled_cost()
        if paid >= most or funds - fee < need:
            _log("%s not found after %d Keyword Refresh(es); %d cost left, %d "
                 "kept for upties.", left[0], paid, funds, kept)
            return
        if not S.new_shelf(entry.get("keyword")):
            return
        paid += 1
        _log("Keyword Refresh %d for %s (%d cost before it).", paid, left[0], funds)


def _stock_for_later(S, plan):
    """A floor that does not craft: tier 3s and tier 2s for the next shop's
    crafts, on this shelf and, while a refresh is free, on the next."""
    while True:
        kept = _owned_bill(S, plan)
        _buy_named(S, _missing(plan["fuse"]), kept)
        _buy_fodder(S, plan, kept)
        if S._refresh_fee():
            return
        S.new_shelf()


def _craft(S, plan, buying):
    """The fuse session for the gifts still owed. Ahead of each craft's fuel
    come the upties of what is ranked before it and the swaps this visit
    may still take."""
    swaps = sum(S.open_swaps())
    keep = {n: swaps for n in _missing(plan["fuse"])}
    if not getattr(p, "SKIP_EGO_ENHANCING", False):
        upties = S._ranked_reserve(
            {"targets": plan["fuse"]},
            [(n, lv) for n, lv in plan["levels"].items()
             if n in _owned() or n in plan["fuse"]],
            getattr(p, "CUSTOM_ENHANCE_DONE", None) or {}, _crafted())
        keep = {n: swaps + upties.get(n, 0) for n in keep}
    logging.info("MAO: cost kept back while buying fuel: %s.",
                 ", ".join("%s %d" % kv for kv in keep.items()))
    _fuse(S, plan, buying, keep, stock=_bill(S, plan, plan["levels"]) + swaps)


def _fuse(S, plan, buying, keep, **trip):
    """The session itself: `keep` stays in hand while fuel is bought, and no
    gift of the plan goes as fuel."""
    p.RUN_HELD = set(getattr(p, "RUN_HELD", None) or ()) | _owned()
    locked = list((p.MARKET_GIFTS or {}).get("keep_fuse") or [])
    try:
        with S._keeping("keep_fuse", plan["keep"]):
            S._fuse_session(plan["fuse"], _crafted(), buy_allowed=buying, keep=keep,
                            outright=True, aside=plan["keep"], locked=locked, **trip)
    finally:
        _owned().update(_crafted())
        _owned().difference_update(p.RUN_SPENT)


def _spend_the_rest(S, plan, buying):
    """What the visit has left: the plan's gifts on the shelf, and more
    shelves for the skill swaps still open, cheap ones only while gifts are
    owed that a later shop can still pay for."""
    floor, looks = _floor(), 0
    funds = None                    # the cost, while it is known without a look
    for _ in range(_LOOKS_CAP):
        swaps = S.open_swaps()
        owed = _missing(plan["hunt"] + plan["fuse"])
        bill = _owned_bill(S, plan)
        wanted = owed
        if floor >= EXTRAS_FROM_FLOOR or not (owed or bill):
            wanted = owed + _missing(plan["extra"])
        if buying and wanted:
            missing = len(_missing(wanted))
            _buy_named(S, wanted, bill + sum(swaps))
            if len(_missing(wanted)) != missing:
                funds = None
        fee = S._refresh_fee()
        if not swaps and (fee or not (buying and _missing(wanted))):
            return
        if fee > _CHEAP_FEE and (owed or bill) and floor < LAST_SHOP:
            return
        if fee and (funds is None or funds - fee < min(swaps)):
            funds = S._settled_cost()
            if funds - fee < min(swaps):
                return
        if floor >= LAST_SHOP and not (buying and _missing(wanted)):
            looks += 1
            if looks > _LAST_LOOKS:
                return
        funds = funds - fee if S._new_shelf_only() and funds is not None else None
