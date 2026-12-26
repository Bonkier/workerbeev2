# SPDX-License-Identifier: GPL-3.0-or-later
"""Aiming by hand, in the fights where every skill has a target of its own.

Win rate or damage rate chooses a card and a target for everybody. A drag
from a card to an enemy slot aims it there, chosen before or not. A click on a
chosen card takes the choice back, and one on any other picks it up. A click
on a portrait turns the lower card into the sinner's defence; where the upper
card is the chosen one, the defence has to be aimed as well."""

import logging
import time

from .utils.utils import *               # noqa: F401,F403 (bot module style)
from .utils import game_window, params as p
from . import hollow

# --- the sinners' row (FHD) ----------------------------------------------
PORTRAIT_Y = 990
_SEVEN = (544, 666, 788, 910, 1032, 1154, 1276)
_DX = 13                          # from a slot's x by the gears to its portrait
# The cards lean towards the middle of the screen, the upper ones more so.
# Dead sinners at its end move the row to the left, and the middle stays.
_MIDDLE, _LOWER, _UPPER = 910, (0.06, 866), (0.17, 816)
# Both cards of a column overlap, and the chosen one takes the clicks there.
# This high up only the card itself is hit.
_FREE = {_LOWER: 884, _UPPER: 794}
# What of each the other one leaves free. The chosen card has contrast, fine
# lines and black there, 99 and up together. The ground shining through any
# other makes 67 at most, snow as well. An overclocked one is all flames,
# 0.7 of it, the yellow frames of others are 0.34 at most.
# On the soft picture of a phone it is 57 and up, the other half 50 at most.
_HALF, _FLAMES = ((878, 26, 34), (786, 30, 34)), 0.5
_INKED, _INKED_PHONE = 80, 53

# The hue of a card's frame by its sin (0 to 179), and what of each card no
# other one covers: how far it reaches to the sides, from where, how high.
_HUES = {"wrath": 0, "lust": 11, "sloth": 24, "gluttony": 41, "gloom": 96,
         "pride": 109, "envy": 139}
_FRAMES = (_UPPER, 36, -44, 40), (_LOWER, 38, -6, 48)
# Pixels: the palest frame has 80, 74 in a small window, a red one 340. Brown
# ground shines through the cards and counts as Lust, and under a purple one
# as Wrath too, up to 216.
_INK, _INK_SMALL, _RED_INK = 80, 72, 260
# On red ground, like the casino's carpet, everything counts as Wrath. Only a
# Wrath card has reds this full there. The first of these with enough pixels
# it is: hues, least saturation, how many.
_ON_RED = (("wrath", -4, 4, 215, 100), ("gluttony", 31, 60, 110, 80), ("envy", 147, 160, 110, 200),
           ("gloom", 88, 102, 110, 80), ("pride", 103, 146, 110, 80), ("lust", 8, 20, 170, 250))
# The strip above the cards that shows the ground, y and height.
_GROUND = (728, 34)

# --- the enemy's -----------------------------------------------------------
_CAMERA = 0.9                     # it moves in with the first card clicked
# A card held for less than 0.4 s counts as clicked and stays in hand.
_REST = 0.25                      # on its target before the button comes up
_PITCH = 56                       # between two slots of one enemy, moved in
_STILL = 4
# The Sign of Roses: the icon over the slots of its signpost, and the one over
# those of its flesh. Its roses wear the signpost's as well.
SIGNPOST, FLESH = ("hollow_ribcage", "hollow_ribcage2"), ("hollow_skull",)
# With all its roses up the sign stands far back, the icons at y 113 to 134.
_SIGN_BAND = (300, 60, 1320, 590)
ROSES = "Line2"                   # the pack whose boss it is
_PITCH_BY_DROP = 0.9              # the same from a slot's distance to its icon


def portraits() -> list:
    """X of every sinner in the row, the fastest first."""
    return [x + _DX for x in hollow.gear_slots()] or list(_SEVEN)


def _card(x, which):
    lean, y = which
    return round(x + (_MIDDLE - x) * lean), y


def _shows(spot, half) -> tuple:
    """How much of a chosen card a half shows, and whether it is in flames."""
    y, h, side = half
    view = hollow._frame((spot[0] - side, y, 2 * side, h), grow=None)
    light = view.max(axis=2).astype(float)
    lines = np.abs(np.diff(light, axis=1)).mean()
    hue, sat, val = cv2.split(cv2.cvtColor(view, cv2.COLOR_BGR2HSV))
    fire = ((hue >= 3) & (hue <= 30) & (sat >= 120) & (val >= 170)).mean()
    return float(light.std() + 2 * lines - np.percentile(light, 10)), bool(fire >= _FLAMES)


def card(x, lower: bool):
    """Where to take the lower or the upper card of the column at `x`,
    whichever of them is chosen."""
    which = _LOWER if lower else _UPPER
    return _card(x, which)[0], _FREE[which]


def chosen_card(x):
    """The chosen card of the column at `x`: its spot and whether it is the
    lower one. None for a sinner who cannot act."""
    spots = [_card(x, which) for which in (_LOWER, _UPPER)]
    (low, low_fire), (up, up_fire) = map(_shows, spots, _HALF)
    least = _INKED_PHONE if game_window.on_a_phone() else _INKED
    if not (low_fire or up_fire) and max(low, up) < least:
        return None
    lower = low_fire or (low >= up and not up_fire)
    return spots[0 if lower else 1], lower


def _red_ground(row) -> bool:
    x, (y, h) = max(0, row[0] - 40), _GROUND
    hue, sat, val = cv2.split(cv2.cvtColor(hollow._frame((x, y, row[-1] + 40 - x, h)), cv2.COLOR_BGR2HSV))
    return float((((hue <= 4) | (hue >= 176)) & (sat >= 110) & (val >= 60)).mean()) >= 0.5


def _sin(view, on_red=False, least=_INK) -> str:
    """The sin a piece of a card is coloured in, "" when none is seen."""
    hue, sat, val = cv2.split(cv2.cvtColor(view, cv2.COLOR_BGR2HSV))
    if on_red:
        for sin, first, last, full, enough in _ON_RED:
            span = (hue.astype(int) - first) % 180 <= last - first
            if np.count_nonzero(span & (sat >= full) & (val >= 60)) >= enough:
                return sin
        return ""
    ink = hue[(sat >= 110) & (val >= 60)].astype(int)
    off = {sin: np.abs(ink - at) for sin, at in _HUES.items()}
    seen = {sin: int((np.minimum(d, 180 - d) <= 4).sum()) for sin, d in off.items()}
    best = max((sin for sin in seen if sin not in ("wrath", "lust")), key=seen.get)
    if seen["wrath"] >= max(_RED_INK, seen[best]):
        return "wrath"
    return next((sin for sin in (best, "lust") if seen[sin] >= least), "")


def card_sins(row) -> list:
    """The sins of the two cards every column has on offer, the upper one's
    and the lower one's."""
    out, on_red = [], bool(row) and _red_ground(row)
    least = _INK if p.WINDOW[2] >= 1920 else _INK_SMALL
    for x in row:
        spots = [(_card(x, which), side, top, h) for which, side, top, h in _FRAMES]
        # A small window's own pixels, or their colours run into each other.
        out.append(tuple(_sin(hollow._frame((cx - side, cy + top, 2 * side, h),
                                            grow=cv2.INTER_NEAREST), on_red, least)
                         for (cx, cy), side, top, h in spots))
    return out


def boss_row(slots) -> list:
    """The boss's own slots, which stand side by side at one height and make
    the longest row. One of them may have been missed."""
    slots = sorted(slots)
    pitch = min((b[0] - a[0] for a in slots for b in slots
                 if 40 <= b[0] - a[0] <= 100 and abs(b[1] - a[1]) <= _STILL), default=_PITCH)
    rows = []
    for x, y in slots:
        for row in rows:
            n = (x - row[-1][0]) / pitch
            if round(n) in (1, 2) and abs(n - round(n)) <= 0.15 and abs(y - row[-1][1]) <= _STILL:
                row.append((x, y))
                break
        else:
            rows.append([(x, y)])
    return max(rows, key=lambda r: (r[-1][0] - r[0][0], len(r)), default=[])


def slots_of(part) -> list:
    """The slots of one part of the Sign of Roses. Those of the signpost stand
    in line with the flesh's, a slot or a few further on, a rose's do not."""
    flesh = hollow._read_slots(FLESH, _SIGN_BAND)[0]
    if part is FLESH:
        return flesh
    slots, drop = hollow._read_slots(part, _SIGN_BAND)
    if not flesh:
        row = boss_row(slots)
        return row if len(row) > 1 else []
    pitch = max(1.0, _PITCH_BY_DROP * drop)

    def in_line(slot, other):
        n = abs(slot[0] - other[0]) / pitch
        return (1 <= round(n) <= 5 and abs(n - round(n)) <= 0.2
                and abs(slot[1] - other[1]) <= 30)
    return [s for s in slots if any(in_line(s, o) for o in flesh)]


def rose_slots() -> list:
    """The slots of the roses themselves, the leftmost first."""
    sign = slots_of(SIGNPOST)
    return [s for s in hollow._read_slots(SIGNPOST, _SIGN_BAND)[0]
            if all(max(abs(s[0] - x), abs(s[1] - y)) > 2 * _STILL for x, y in sign)]


def _together(one, two):
    """Two readings of the same slots as one, or None when they moved."""
    few, many = sorted((one, two), key=len)
    if not few or not all(any(abs(x - a) <= _STILL for a, _b in many) for x, _y in few):
        return None
    return many


def target(card, parts=(), timeout=3.0, pick=hollow._body_slot):
    """The middle one of the boss's slots, or of those of the first of its
    `parts` that has any, read with the camera moved in and at rest. The click
    on `card` is what moves it."""
    win_click(*card, tsize=(12, 12), delay=0)
    time.sleep(_CAMERA)
    end, last, same = time.time() + timeout, [], 0
    while time.time() < end:
        slots = (next(filter(None, map(slots_of, parts)), []) if parts
                 else hollow._enemy_slots())
        both = _together(slots, last)
        same = same + 1 if both else 0
        last = both or slots or last
        if same >= 2:
            break
        time.sleep(0.05)
    row = last if parts else boss_row(last)
    if not row:
        dump_template_diag("aim", *SIGNPOST, *FLESH, *hollow._HANDS, gate=0.84)
    return pick(row) if row else None


def _aimed(spot) -> bool:
    """The dashboard sinks while a card is in hand and is back up 0.15 s
    after it took a target. One let go too early is still in hand, and a click
    puts it down."""
    for _ in range(3):
        time.sleep(0.17)
        if wait_while_condition(lambda: not now.button("winrate"), interval=0.03, timer=0.45):
            return True
        win_click(*spot, tsize=(12, 12), delay=0)
    return False


def drag(card, spot) -> bool:
    """A card onto an enemy slot."""
    win_moveTo(card, duration=0.12, tsize=(14, 14))
    time.sleep(0.03)
    gui.mouseDown(delay=0.04, jitter=0.02)
    try:
        win_moveTo(spot, duration=0.12, tsize=(12, 12))
        time.sleep(_REST)
    finally:
        gui.mouseUp(delay=0.06, jitter=0.02)
    return _aimed(spot)


def everybody_on_the_boss(parts=()) -> bool:
    """Every chosen card onto the boss, or onto the first of its `parts` that
    is there, whatever the game aimed it at. True when the turn can start like
    that."""
    row = portraits()
    cards = [card for card in (chosen_card(x) for x in row) if card]
    logging.info("AIM: chosen are %s.", ["lower" if low else "upper" for _card, low in cards])
    spot = target(cards[0][0], parts) if cards else None
    if spot is None:
        logging.warning("AIM: none of the boss's slots was found.")
        return False
    for card, _low in cards:
        drag(card, spot)
    logging.info("AIM: %d skill(s) on the boss's slot %s.", len(cards), spot)
    return hollow._start_shown(1.5)


def past_the_roses() -> bool:
    """The Wrath-Drenched Rose gives back the damage it dies of, so no attack
    may reach a rose. All of them go into one slot of the sign, the leftmost,
    and the slowest of the row evades a rose instead."""
    row = portraits()
    others = row[:-1] or row
    cards = [card for card in (chosen_card(x) for x in others) if card]
    spot = target(cards[0][0], (FLESH, SIGNPOST), pick=min) if cards else None
    if spot is None:
        logging.warning("AIM: no slot of the sign was found.")
        return False
    roses = rose_slots()
    logging.info("AIM: %d skill(s) on the sign's slot %s, roses at %s.",
                 len(cards), spot, roses)
    for skill, _low in cards:
        drag(skill, spot)
    if len(row) > 1:
        win_click(int(row[-1]), PORTRAIT_Y, tsize=(16, 16), delay=0)
        time.sleep(0.05)
        if roses:
            drag(card(row[-1], True), roses[0])
    return hollow._start_shown(1.5)


def onto_the_boss(cards) -> bool:
    """Cards onto the boss. The click that moves the camera takes the first
    one in hand unless it is a chosen one, so it only needs its target. True
    when every sinner has something to do."""
    if not cards:
        return True
    spot = target(cards[0], (FLESH, SIGNPOST) if p.FLOOR_PACK == ROSES else ())
    if spot is None:
        logging.warning("AIM: no enemy slot for %d card(s).", len(cards))
        return False
    if now.button("winrate"):               # it is not in hand
        done = drag(cards[0], spot)
    else:
        win_click(*spot, tsize=(12, 12), delay=0)
        done = _aimed(spot)
    done = done and all(drag(card, spot) for card in cards[1:]) and hollow._start_shown(1)
    logging.info("AIM: %d card(s) onto the slot %s%s.", len(cards), spot, "" if done else ", not all of them took")
    return done


def lay_defences(columns):
    """A click on a portrait turns the lower card of its column into the
    sinner's defence."""
    pace = {}
    for x in columns:
        win_click(int(x), PORTRAIT_Y, tsize=(40, 30), delay=0, **pace)
        pace = {"duration": 0.1}           # any quicker and some clicks get lost


def defend(columns, more=(), laid=False) -> bool:
    """The sinners at these x on defence, and the cards of `more` onto the
    boss. Read before the portraits are clicked, since the click changes the
    lower card. With the defences still `laid` from the turn before it would
    take them back, and only a lower card win rate has chosen is none."""
    cards = [(x, chosen_card(x)) for x in columns]
    lay_defences([x for x, chosen in cards if not laid or (chosen and chosen[1])])
    return onto_the_boss([*more, *(card(x, True) for x, chosen in cards if chosen and not chosen[1])])
