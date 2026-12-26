# SPDX-License-Identifier: GPL-3.0-or-later
"""HOLLOW: Faust alone, with the Hollow E.G.O (Le Trou).

Floors 1 to 4 run on Normal, floor 5 on Hard. On floors 1 to 3 every fight
is one turn: open Faust's E.G.O menu from her portrait, hold on Le Trou until
it overclocks, slot it, chain the turn by one drag through the bottom cards
(win rate when the drag does not take), and keep the mouse held so the
animation runs fast. At -45 SP she corrodes and the E.G.O is already in the
slot, so the menu step is skipped and the turn is win rated. The floor 4
and 5 bosses are focused
fights: Le Trou is slotted without the overclock and aimed at an enemy skill
slot on turn 1, then win rate from turn 2. SP resets with every floor, so
a corroded reading holds for its floor only and the overclock loop starts
over on the next. The floor 1 shop upties Torn Bandolier before anything
else. Shops heal first after that (a chosen sinner once on floor 1, since
they never fight and the 45 SP keeps for the skill checks; Faust herself on
floors 4 and 5, a second time while her badge does not read 45 SP) and
then follow the floor plan of the market tags, except that
Clear Mirror, Calm Water and Artistic Sense are not uptied before the
floor 3 shop. Every shop uses its free shelf refresh; cost is spent on
further ones for the Poise Rock on any floor and for the rest of the plan
from floor 4. The starter gift is Torn Bandolier from the Pierce list
(unless BUILD > Starting gifts picks another, which then skips its uptie);
Grand Welcome and Sharp Needle & Thread come from the E.G.O Gift Search,
and Grand Welcome stays out of the fuel pool until the floor 3 shop.

Every step is gated by run_script == HOLLOW_SCRIPT and called from the
generic fight/shop/move loops."""

import logging
import sys
import time
from typing import NamedTuple

import cv2
import numpy as np

from .utils.utils import *               # noqa: F401,F403 (bot module style)
from .utils import params as p
from .teams import TEAMS as _TEAM_TABLE

HOLLOW_SCRIPT = "hollow"
FAUST = "FAUST"
KEY = (FAUST,)                           # the run is lost without them
STARTING_GIFT = "Torn Bandolier"
STARTING_KEYWORD = "PIERCE"              # the starter screen keyword it is under
FIRST_UPTIE = (STARTING_GIFT, 2)         # floor 1 shop, before the heal and the plan
# Upties the owner wants left alone until this floor's shop.
ENHANCE_FROM_FLOOR = {"Clear Mirror, Calm Water": 3, "Artistic Sense": 3}
# The market plan (owner's summary, 2026-10-07, priority of 2026-10-08):
# the gifts kept out of the fuel pool per floor (floor 3 stands for every
# later one), the fuse targets and the upties (from the floor 3 shop, see
# ENHANCE_FROM_FLOOR). Grand Welcome is fuel from floor 3; a gift of the
# plan never is (floor 2 once left Clear Mirror and Artistic Sense out,
# and one already crafted was fused away again).
_CONCEIT = "Fragment of Conceit"
_DECAY = "Fragment of Decay"
_WELCOME = "Grand Welcome"
_THREAD = "Sharp Needle & Thread"
_MIRROR = "Clear Mirror, Calm Water"
_SENSE = "Artistic Sense"
MARKET_PROTECTED = {
    1: (_CONCEIT, _DECAY, _WELCOME, STARTING_GIFT, _THREAD, _MIRROR, _SENSE),
    2: (_CONCEIT, _DECAY, _WELCOME, STARTING_GIFT, _THREAD, _MIRROR, _SENSE),
    3: (_CONCEIT, _DECAY, STARTING_GIFT, _THREAD, _MIRROR, _SENSE),
}
# The guide sheet's ranking, Poise Rock > Clear Mirror > Sinking Rock >
# Artistic Sense; fuel is bought for all four.
MARKET_FUSE = (_CONCEIT, _MIRROR, _DECAY, _SENSE)
MARKET_ENHANCE_TWICE = (_MIRROR, _SENSE)
ENHANCE_ALL_BY_FLOOR = 4          # upties wait for every craft until this floor
SELL_FROM_FLOOR = 4               # gifts are sold for cost from this shop: tier 1s
                                  # when it is short, the unprotected with every craft done
# Shelf refreshes the cost is spent on (owner, 2026-11-12): the Poise
# Rock's fuel on every floor, so that the run has it, and the rest of the
# plan from floor 4, with more cost and more gifts in hand. The free
# refresh is used on every floor. Tier 1 gifts are sold for that cost by
# the same rule.
MARKET_REFRESH_FLOOR = 4
MARKET_ROCK_FLOOR = 1

# --- geometry (FHD) ----------------------------------------------------
_PORTRAIT_Y = 990                 # the sinner badge under the chain bar
_SOLO_SLOT_X = 902                # Faust's single skill slot, both modes
_SLOT_Y = 845
_SLOT_DX, _CARD_PITCH = -5, 122  # the row of slots against the middle of the two gears
# The ring: 0.80 and more in a focused fight, any other wheel 0.68 at most. The
# gear's picture, which the row was measured by, fits it that far to the left.
_RING_BAND, _RING_MIN, _RING_DX = (0, 780, 900, 170), 0.74, 13
_PORTRAIT_BAND = (560, 940, 820, 110)
_EGO_MENU_REGION = (0, 150, 1920, 420)
_HUD_AIM_REGION = (1700, 15, 130, 90)
_HUD_AIM_CLICK = (1766, 58)
_ENEMY_BAND = (300, 150, 1320, 500)
# The middle of an enemy slot is this far under its icon, by the icon cut that
# sees it. The camera's zoom scales both alike.
_ICON_TO_SLOT_DY = {"hollow_ribcage": 96, "hollow_skull": 96, "hollow_ribcage2": 61,
                    "hollow_hand": 96, "hollow_hand2": 96}
_BODY_ICONS = ("hollow_ribcage", "hollow_skull", "hollow_ribcage2")
_HANDS = ("hollow_hand", "hollow_hand2")            # all the Wayward Passenger has
_ICON_SCALES = (1.0, 0.85, 0.75, 0.66, 0.58, 1.15)  # the Siltcurrent stands far back
_FULL_SIZE = ("hollow_ribcage2", *_HANDS)           # any smaller, they pass for anything
_CORNER = (1888, 901)             # nothing of a fight is ever there
_SHOP_HEAL_BUTTON = (293, 705)
_SHOP_HEAL_SINGLE = (1530, 320)
_SHOP_PORTRAIT_Y = 970
_SHOP_PORTRAIT_X = (148, 263, 379, 494, 609, 724, 840, 955, 1070, 1185,
                    1301, 1416)   # hex frames 115.3 px apart
_SHOP_CONFIRM = (1705, 967)       # Select, then Leave, same place
_HEAL_BUTTON_REGION = (1500, 900, 400, 140)   # Select, Leave or Return
_SP_BADGE_BOX = (-2, 20, 50, 36)   # SP number box, relative to a portrait

_X_BIAS = 4                       # the cursor lands a touch left of the mark

class Card(NamedTuple):
    """An E.G.O card to slot: the pictures of its name plates in the menu,
    of the overclock warning on it and of the sign in the slot, and where
    that sign is looked for."""
    plates: tuple
    warning: str
    sign: str
    where: tuple


LE_TROU = Card(("hollow_letrou", "hollow_boucher"),     # the card's two names
               "hollow_overclock", "hollow_overclock_slot", (600, 760, 720, 200))
# The digits in the pictures of the two 45 badges, the map's -45 and the
# shop's: rows, columns, and the score each takes at full size and in a small
# window. On the dark red of the map a 0 or an 8 comes near the 5.
_MAP_45 = ((slice(9, 35), slice(17, 31), (0.8, 0.8)),
           (slice(9, 35), slice(28, 42), (0.92, 0.885)))
_SHOP_45 = ((slice(7, 32), slice(13, 26), (0.9, 0.9)),
            (slice(7, 32), slice(26, 39), (0.9, 0.9)))
_MAP_SP_REGION = (425, 1005, 80, 60)   # Faust's SP badge in the map strip
_MAP_PORTRAIT = (389, 940, 100, 71)    # her portrait there, frame and all
_MAP_PITCH = 115.5                     # from one sinner of the strip to the next
_FACE = (23, 71, 23, 77)               # the picture inside it: rows, columns
_FACE_MIN = 0.85                       # hers reads 0.94 and up, the others' 0.79
_FACE_AT = (range(31, 48, 2), range(31, 38, 2))   # where a slot's cut holds it: x, y
_UNCOVERED = 0.6                       # of a portrait, at the least
_COVERED_MIN = 0.94                    # over those: 0.94 and up, the others' 0.92
_RETRY_COG = (1850, 60)
_RETRY_STAGE = (960, 557)
_SQUAD_CARD_Y = 986 - 118         # a sinner's skill card above the hex row
_SQUAD_SLOT_XS = (548, 670, 792, 914, 1036, 1158, 1280)
_OVERCLOCK_MAX = 4.5
_MENU_OPEN_MAX = 2.5

# The portrait row in the shop and in the deploy screen is the roster order.
ROSTER = ("YISANG", "FAUST", "DONQUIXOTE", "RYOSHU", "MEURSAULT", "HONGLU",
          "HEATHCLIFF", "ISHMAEL", "RODION", "SINCLAIR", "OUTIS", "GREGOR")


def active() -> bool:
    return getattr(p, "RUN_SCRIPT", "") == HOLLOW_SCRIPT


def hollow_run():
    """The module of a run that is played like this one, with one E.G.O that
    clears the way and a floor plan for the shops: this one, Bullet Hell's,
    Ideal's, or None in any other run."""
    script = getattr(p, "RUN_SCRIPT", "")
    if script == "bullet":
        from . import bullet
        return bullet
    if script == "ideal":
        from . import ideal
        return ideal
    return sys.modules[__name__] if script == HOLLOW_SCRIPT else None


def own_turn(gear_start=None, gear_end=None) -> bool:
    """Whether the run's own module has played this turn. Hollow's turns are
    the fight loop's."""
    return False


# --- squad ---------------------------------------------------------------

# The focused floor bosses Faust fights alone (owner). Floor 1 has none, and
# the one of floor 3 is hers in every pack.
SOLO_BOSSES = ("HellsChicken", "HatredandDespair", "Line2")
SOLO_FLOORS = (1, 3)


def squad_for(node: str) -> list:
    """Who to deploy: Faust alone, plus the fallback sinners on a miniboss
    and, on floors 2, 4 and 5, at the boss of a pack that is not in the
    plan. Risky nodes are plain fights and hers alone."""
    squad = [FAUST]
    pack = str(getattr(p, "FLOOR_PACK", "") or "")
    boss = (str(node) == "Boss" and pack != "" and pack not in SOLO_BOSSES
            and int(getattr(p, "LVL", 1) or 1) not in SOLO_FLOORS)
    if str(node) == "Miniboss" or boss:
        for name in getattr(p, "HOLLOW_FALLBACK", None) or []:
            if name in ROSTER and name not in squad:
                squad.append(name)
    return squad


def down_in(dead_boxes, strip) -> set:
    """Whose columns of the map's sinner strip show a 0."""
    x0, _y, w, _h = strip
    col = w / len(ROSTER)
    return {ROSTER[min(int((x + bw / 2 - x0) // col), len(ROSTER) - 1)]
            for x, _y, bw, _bh in dead_boxes}


def forfeit_threshold(dead_boxes, strip) -> int:
    """How many dead sinners end the run: one when Faust herself is among
    them, otherwise the whole squad she can field, so a fallback sinner lost
    in a miniboss does not end it."""
    if down_in(dead_boxes, strip).intersection(KEY):
        logging.info("HOLLOW: Faust is down; the run cannot go on.")
        return 1
    return 1 + len(getattr(p, "HOLLOW_FALLBACK", None) or [])


# --- the starting gift ---------------------------------------------------

def starting_team() -> dict:
    """The team-table entry whose keyword is clicked on the starter screen:
    always Pierce, where Torn Bandolier is listed."""
    return _TEAM_TABLE[STARTING_KEYWORD]


def starting_gift_row():
    """Which row of the Pierce starter gifts shows Torn Bandolier, found by
    its art (the rows reorder in game now and then). None when the art is
    not on screen."""
    from . import starter_gifts
    row = starter_gifts.find_row(STARTING_GIFT)
    if row is None:
        usual = starting_team()["checks"][5] + 1
        logging.warning("HOLLOW: %s not seen among the %s starter gifts; "
                        "taking row %d, that keyword's usual pick, which is "
                        "probably not it. Check the gift on the first shop "
                        "screen.", STARTING_GIFT, STARTING_KEYWORD.title(),
                        usual)
    return row


def pack_for(floor: int, name):
    """The pack to look for on a floor: the one that is set for it."""
    return name


def paid_refreshes(name: str, floor=None) -> bool:
    """Whether the shop may pay for shelf refreshes (and sell tier 1 gifts
    for the cost) while this craft's fuel is short."""
    floor = int(floor or getattr(p, "LVL", 1) or 1)
    if floor >= MARKET_REFRESH_FLOOR:
        return True
    return name == _CONCEIT and floor >= MARKET_ROCK_FLOOR


def all_crafted(crafted, targets=None) -> bool:
    """Whether every fuse target of the plan is owned."""
    names = MARKET_FUSE if targets is None else targets
    return all(n in (crafted or ()) for n in names)


def enhance_ready(crafted, floor=None, targets=None) -> bool:
    """Whether the upties may start: every fuse target of the plan crafted,
    or floor 4 reached with some still missing."""
    floor = int(floor or getattr(p, "LVL", 1) or 1)
    if floor >= ENHANCE_ALL_BY_FLOOR:
        return True
    return all_crafted(crafted, targets)


def sell_ready(crafted, floor=None, targets=None) -> bool:
    """Whether the shop may sell the gifts the plan does not protect for
    the upties' cost: the floor 4 shop on, every fuse target crafted."""
    floor = int(floor or getattr(p, "LVL", 1) or 1)
    return floor >= SELL_FROM_FLOOR and all_crafted(crafted, targets)


def market_plan(floor=None, crafted=(), tags=None) -> dict:
    """The shop plan for a floor: protected gifts, the fuse targets still
    owed and the upties allowed on that floor, each in its order. `tags`
    are the run's market tags for the floor, the sheet's plan as the preset
    writes it or whatever the user made of it, order included; without them
    the sheet's plan stands."""
    floor = int(floor or getattr(p, "LVL", 1) or 1)
    key = min(max(floor, 1), 3)
    crafted = set(crafted or ())
    if tags is None:
        protected = list(MARKET_PROTECTED[key])
        targets = list(MARKET_FUSE)
        once, twice = [], list(MARKET_ENHANCE_TWICE)
    else:
        protected = [n for n in (tags.get("keep_fuse") or []) if n]
        targets = list(dict.fromkeys(n for n in tags.get("fuse") or [] if n))
        # The starting gift's uptie is the first shop's own step.
        once = [n for n in (tags.get("enhance1") or [])
                if n and n != STARTING_GIFT]
        twice = [n for n in (tags.get("enhance2") or [])
                 if n and n != STARTING_GIFT]
    return {"protected": protected, "targets": targets,
            "fuse": [n for n in targets if n not in crafted],
            "enhance1": [n for n in once if floor >= ENHANCE_FROM_FLOOR.get(n, 1)],
            "enhance2": [n for n in twice if floor >= ENHANCE_FROM_FLOOR.get(n, 1)]}


def _with_fallback() -> bool:
    """True when the fallback sinners are on the field with Faust: those
    fights (minibosses) are plain win rate, not the E.G.O loop."""
    return len(getattr(p, "SELECTED", None) or []) > 1


def _digits_read(name: str, digits, region) -> bool:
    """Whether a badge shows the number in the picture `name`, each digit read
    by itself: as a whole a 45 looks almost like a 43 or a 35, and the portrait
    beside the badge differs from one identity to the next."""
    badge, small = cv2.imread(PTH[name]), p.WINDOW[2] < 1920
    return all(LocateRGB.check(badge[rows, columns], region=region, wait=False,
                               conf=conf[small])
               for rows, columns, conf in digits)


def read_map_sp() -> bool:
    """On the map: does Faust's badge in the sinner strip read -45? That
    decides the next fight (corroded: the E.G.O is already chosen, plain win
    rate; otherwise the full menu and overclock loop)."""
    if "hollow_map_sp45" not in PTH:
        return False
    _remember_face()
    corroded = _digits_read("hollow_map_sp45", _MAP_45, _MAP_SP_REGION)
    if corroded != p.HOLLOW_CORRODED:
        logging.info("HOLLOW: map reads Faust %s.",
                     "at -45 SP (corroded)" if corroded else "not at -45 SP")
    p.HOLLOW_CORRODED = corroded
    return corroded


def read_map():
    read_map_sp()


def begin_run():
    p.HOLLOW_FIRST_UPTIE_DONE = False
    p.HOLLOW_AIM_CHECKED = False
    p.HOLLOW_CORRODED = False
    p.HOLLOW_NODE = ""
    p.FACES = {}
    p.SELECTED = [FAUST]


def begin_battle():
    p.HOLLOW_TURN = 0
    p.HOLLOW_EGO_IN = False
    p.HOLLOW_RETRIES = 0
    p.HOLLOW_MENU_DUMPED = False


def _tpl(name) -> bool:
    if name in PTH:
        return True
    logging.warning("HOLLOW: template %s missing (ImageAssets/UI/hollow).", name)
    return False


def _frame(region, grow=cv2.INTER_CUBIC):
    """The region as an FHD-sized BGR frame, whatever the window size, so
    pixel arithmetic on it is in the same units as the regions. `grow` is
    how a smaller window's picture gets there; with None it stays as it is."""
    x, y, w, h = region
    img = screenshot(region=region)
    small = img.shape[1] < w or img.shape[0] < h
    if img.shape[:2] != (h, w) and not (small and grow is None):
        img = cv2.resize(img, (w, h), interpolation=grow if small else cv2.INTER_LINEAR)
    return img


# --- the attack position setting ----------------------------------------

def check_attack_position():
    """First battle of the run: the HUD's attack position must show the white
    arrows (the document's correct state). The yellow spread arrows are the
    wrong state and look alike to the matcher, so both are scored and the
    higher wins. Clicking the icon cycles the setting."""
    if getattr(p, "HOLLOW_AIM_CHECKED", False):
        return
    p.HOLLOW_AIM_CHECKED = True
    if not _tpl("hollow_aim_ok"):
        return
    for attempt in range(4):
        ok = _hud_conf("hollow_aim_ok")
        bad = _hud_conf("hollow_aim_wrong") if "hollow_aim_wrong" in PTH else 0.0
        if ok >= 0.82 and ok > bad:
            logging.info("HOLLOW: attack position is set correctly%s "
                         "(%.2f vs %.2f).",
                         " after %d click(s)" % attempt if attempt else "",
                         ok, bad)
            return
        win_click(_HUD_AIM_CLICK, tsize=(10, 10))
        time.sleep(0.6)
    logging.warning("HOLLOW: could not set the attack position to the "
                    "white arrows; the E.G.O may miss targets.")


def _hud_conf(name) -> float:
    try:
        return float(LocateRGB.get_conf(PTH[name], region=_HUD_AIM_REGION))
    except Exception as exc:
        logging.debug("HOLLOW: %s score failed: %s", name, exc)
        return 0.0


# --- finding Faust -------------------------------------------------------

def _portrait_xs() -> list:
    """X of each sinner badge under the chain bar, found by the orange hex
    frame (the art inside differs per identity): the columns the frame
    fills, then any sizeable warm blob as a further candidate, since a low
    HP frame goes half red and shows up as a narrower shape."""
    x0, y0, w, h = _PORTRAIT_BAND
    img = _frame(_PORTRAIT_BAND)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([5, 150, 150]), np.array([22, 255, 255]))
    cols = (mask.sum(axis=0) // 255)
    xs, run = [], []
    for i, v in enumerate(cols):
        if v >= 12:
            run.append(i)
        elif run:
            if len(run) >= 30:
                xs.append(x0 + (run[0] + run[-1]) // 2)
            run = []
    if run and len(run) >= 30:
        xs.append(x0 + (run[0] + run[-1]) // 2)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    warm = (((hue <= 25) | (hue >= 172)) & (sat >= 120) & (val >= 120))
    closed = cv2.morphologyEx(warm.astype(np.uint8) * 255, cv2.MORPH_CLOSE,
                              np.ones((7, 7), np.uint8))
    _n, _lab, stats, _cent = cv2.connectedComponentsWithStats(closed)
    # The hex is about 92 px wide and over 100 tall; the bar's decorations
    # are shorter. A blob under 85 px wide is the orange half of a low HP
    # hex, whose centre sits a half hex in from its left edge.
    blobs = []
    for sx, _sy, sw, sh, _area in sorted(stats[1:], key=lambda s: s[0]):
        if sw >= 60 and sh >= 100:
            blobs.append(x0 + sx + (sw // 2 if sw >= 85 else 46))
    return _spaced(blobs + xs, gap=20)


def _colour(view) -> float:
    """How much colour a portrait holds. Drawn in grey, for a sinner who
    cannot act, it holds next to none."""
    hsv = cv2.cvtColor(view, cv2.COLOR_BGR2HSV).astype(np.float32)
    return float(np.percentile(hsv[..., 1] * hsv[..., 2] / 255, 95))


def _remember_face(who=FAUST):
    """Keep a sinner's portrait from the map strip. The slots of a fight
    stand in the order of speed, and only the portrait tells one from the
    others."""
    if who in p.FACES:
        return
    x, y, w, h = _MAP_PORTRAIT
    aside = (ROSTER.index(who) - ROSTER.index(FAUST)) * _MAP_PITCH
    view = _frame((int(round(x + aside)), y, w, h))
    top = cv2.cvtColor(view[:24], cv2.COLOR_BGR2HSV)
    frame = cv2.inRange(top, np.array([0, 150, 150]), np.array([22, 255, 255]))
    if cv2.countNonZero(frame) < 350:
        return                            # the strip is not up
    r0, r1, c0, c1 = _FACE
    face = view[r0:r1, c0:c1]
    p.FACES[who] = (cv2.cvtColor(face, cv2.COLOR_BGR2GRAY), _colour(face))


def _uncovered_fit(views, face) -> tuple:
    """(score, index) of the one of `views` that fits a portrait best, going by
    the part of its pixels that fits best. The rest may lie under the banner of
    a substitute, the words of a boss or the pointer. A view with another
    contrast does not count, nor one that fits in the dark parts only."""
    t = face.ravel().astype(np.float32)
    v = np.stack([view.ravel() for view in views]).astype(np.float32)
    keep = int(t.size * _UNCOVERED)
    gain, lift = np.ones((len(v), 1), np.float32), np.zeros((len(v), 1), np.float32)
    for _ in range(6):
        off = np.abs(v - gain * t - lift)
        near = off <= np.partition(off, keep, axis=1)[:, keep:keep + 1]
        count = near.sum(axis=1, keepdims=True)
        mean_t = (near * t).sum(axis=1, keepdims=True) / count
        mean_v = (near * v).sum(axis=1, keepdims=True) / count
        dt, dv = near * (t - mean_t), near * (v - mean_v)
        both = (dt * dv).sum(axis=1, keepdims=True)
        own = (dt * dt).sum(axis=1, keepdims=True) + 1e-3
        gain = both / own
        lift = mean_v - gain * mean_t
    score = both / np.sqrt(own * ((dv * dv).sum(axis=1, keepdims=True) + 1e-3))
    fits = (gain >= 0.7) & (gain <= 1.15) & (own / count >= 0.72 * t.var())
    score = np.where(fits, score, 0)[:, 0]
    i = int(score.argmax())
    return float(score[i]), i


def _covered_face(zones, face) -> tuple:
    """(score, x, view) of the slot whose portrait fits where nothing covers
    it. `zones` are the cuts around the slots, by x."""
    best = (0.0, None, None)
    for x, zone in zones.items():
        gray = cv2.cvtColor(zone, cv2.COLOR_BGR2GRAY)
        for scale in (1.03, 1.06):
            tpl = cv2.resize(face, None, fx=scale, fy=scale,
                             interpolation=cv2.INTER_LINEAR)
            h, w = tpl.shape
            at = [(left, top) for top in _FACE_AT[1] for left in _FACE_AT[0]]
            for _ in range(2):                # every other pixel, then around the best
                score, i = _uncovered_fit([gray[b:b + h, a:a + w] for a, b in at], tpl)
                a, b = at[i]
                at = [(a + dx, b + dy) for dy in (0, -1, 1) for dx in (0, -1, 1)]
            if score > best[0]:
                best = (score, x, zone[b:b + h, a:a + w])
    return best


def _face_slot(slots, who=FAUST):
    """The one of `slots` that shows the sinner's portrait, and whether they
    can act this turn. (None, False) when none does."""
    kept = p.FACES.get(who)
    if kept is None:
        return None, False
    face, colour = kept
    best, at, view, zones = 0.0, None, None, {}
    for x in slots:
        zone = zones[int(x)] = _frame((int(x) - 50, 925, 134, 140))
        gray = cv2.cvtColor(zone, cv2.COLOR_BGR2GRAY)
        for scale in (1.0, 1.03, 1.06):
            tpl = cv2.resize(face, None, fx=scale, fy=scale,
                             interpolation=cv2.INTER_LINEAR)
            _lo, score, _l, (mx, my) = cv2.minMaxLoc(
                cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED))
            if score > best:
                th, tw = tpl.shape
                best, at, view = score, int(x), zone[my:my + th, mx:mx + tw]
    covered = best < _FACE_MIN and _covered_face(zones, face)
    if covered and covered[0] >= _COVERED_MIN:
        best, at, view = covered
    elif covered:
        logging.info("HOLLOW: %s's portrait is in none of the slots %s "
                     "(best %.2f).", who.title(), list(slots), best)
        return None, False
    free = _colour(view) >= (0.3 if covered else 0.5) * colour
    logging.info("HOLLOW: %s is at x=%d (%.2f%s)%s.", who.title(), at, best,
                 ", partly covered" if covered else "",
                 "" if free else " and cannot act this turn")
    return at, free


def _spaced(xs, gap=30) -> list:
    """The candidates in order, without near duplicates."""
    out = []
    for x in xs:
        x = int(x)
        if all(abs(x - o) > gap for o in out):
            out.append(x)
    return out


def _gear_slots() -> list:
    """Slot x positions from what stands at both ends of the sinners' row,
    found with a softer match than the fight loop uses (busy boss arenas hide
    the gears from it). A focused fight has a plain ring on the left."""
    try:
        ring = LocateGray.locate(PTH["gear_ring"], region=_RING_BAND, conf=_RING_MIN)
        g1 = ((ring[0] - _RING_DX, *ring[1:]) if ring else
              LocateEdges.locate(PTH["gear"], region=(0, 761, 900, 179), conf=0.55))
        g2 = LocateEdges.locate(PTH["gear2"], region=(350, 730, 1570, 232),
                                conf=0.55)
    except Exception as exc:
        logging.debug("HOLLOW: soft gear match failed: %s", exc)
        return []
    if not g1 or not g2:
        return []
    gs, ge = gui.center(g1), gui.center(g2)
    if ge[0] - gs[0] < 250:
        return []
    return _slot_xs(gs, ge)


def gear_slots() -> list:
    """The same once two readings agree. A single one now and then misses the
    gears as a turn begins, or meets them on their way in."""
    seen = []
    for _ in range(20):
        slots = _gear_slots()
        if slots and len(slots) == len(seen) and abs(slots[0] - seen[0]) <= 4:
            return slots
        seen = slots or seen
        time.sleep(0.03)
    return seen


def _slot_xs(gear_start=None, gear_end=None) -> list:
    """Skill slot centres: from the gears in a chain battle, otherwise the
    one place a solo slot sits."""
    if gear_start is not None and gear_end is not None:
        n = max(1, int(round((gear_end[0] - gear_start[0] - 140) / 115)))
        first = (gear_start[0] + gear_end[0] - (n - 1) * _CARD_PITCH) / 2 + _SLOT_DX
        return [int(first + i * _CARD_PITCH) for i in range(n)]
    return [_SOLO_SLOT_X]


def _close_menu():
    win_click(*_CORNER)
    time.sleep(0.3)


def _menu_open() -> bool:
    """The E.G.O menu covers the chain bar, so its buttons disappear."""
    return not now.button("winrate")


def _find_plate(conf=0.86, card=LE_TROU):
    """The card's name plate in the open menu: Le Trou, or Boucher un trou
    once an Ashen Bullet is up (turn 2 on)."""
    for name in card.plates:
        if name in PTH:
            box = LocateRGB.locate(PTH[name], region=_EGO_MENU_REGION, conf=conf)
            if box:
                return box
    return None


def open_ego_menu(x: int, alone: bool = True, card=LE_TROU):
    """Hold the badge at `x` until the E.G.O menu shows the card. Returns
    its name plate box, or None (no menu, or not the right one). A menu that
    opens without a readable plate is matched again at a softer floor when
    Faust is `alone` (it can only be hers) and captured once per battle for
    the log."""
    if not _tpl(card.plates[0]):
        return None
    win_moveTo(x, _PORTRAIT_Y)
    time.sleep(0.03)
    gui.mouseDown()
    box = None
    start = time.time()
    try:
        while time.time() - start < _MENU_OPEN_MAX:
            time.sleep(0.05)
            box = _find_plate(card=card)
            if box:
                break
    finally:
        gui.mouseUp()
    if not box:
        time.sleep(0.3)
        box = _find_plate(card=card)
    if not box and _menu_open():
        best = 0.0
        for name in card.plates:
            if name in PTH:
                try:
                    best = max(best, float(LocateRGB.get_conf(
                        PTH[name], region=_EGO_MENU_REGION)))
                except Exception:
                    pass
        logging.info("HOLLOW: a menu opened at x=%d but the card's plate did "
                     "not match (best %.2f).", x, best)
        if not getattr(p, "HOLLOW_MENU_DUMPED", False):
            p.HOLLOW_MENU_DUMPED = True
            dump_template_diag("hollow_menu", *card.plates)
        if alone and best >= 0.72:
            box = _find_plate(conf=0.72, card=card)
    elif not box:
        logging.info("HOLLOW: no menu opened from x=%d.", x)
    if box:
        logging.info("HOLLOW: the card found at %s.", tuple(box))
    return box


def find_faust(gear_start=None, gear_end=None):
    """Open Faust's E.G.O menu with ONE hold, at the best guess for her
    badge: her first slot column (from the gears the fight loop saw, or a
    softer gear match), else the orange frame, else the solo position. No
    menu means win rate, as the owner asked. Returns (slot_x, plate_box) or
    (None, None)."""
    if gear_start is not None and gear_end is not None:
        slots = _slot_xs(gear_start, gear_end)
    else:
        slots = _gear_slots()
    candidates = _spaced(list(slots) + _portrait_xs() + [_SOLO_SLOT_X])
    x = candidates[0]
    logging.info("HOLLOW: holding the badge at x=%d (slots %s).", x, slots)
    box = open_ego_menu(x)
    if box:
        slot = min(slots, key=lambda sx: abs(sx - x)) if slots else _SOLO_SLOT_X
        return slot, box
    if _menu_open():
        _close_menu()
    return None, None


def _card_centre(name_box):
    x, y, w, h = name_box
    return (int(x + w // 2), int(y - 110))      # art sits above the plate


def overclock(name_box, card=LE_TROU) -> bool:
    """Hold on the card until it shows the overclock warning."""
    if not _tpl(card.warning):
        return False
    cx, cy = _card_centre(name_box)
    win_moveTo(cx, cy)
    time.sleep(0.03)
    gui.mouseDown()
    seen = False
    start = time.time()
    try:
        while time.time() - start < _OVERCLOCK_MAX:
            time.sleep(0.05)
            if LocateRGB.locate(PTH[card.warning],
                                region=(cx - 170, cy - 170, 340, 340),
                                conf=0.8):
                seen = True
                break
    finally:
        gui.mouseUp()
    logging.info("HOLLOW: overclock %s after %.1fs.",
                 "shown" if seen else "NOT shown", time.time() - start)
    time.sleep(0.1)
    return seen


def _slotted(card=LE_TROU, conf=0.8) -> bool:
    """The overclocked E.G.O is in the slot. After an overclock the game puts
    it there by itself on the turns that follow, and it cannot be taken out."""
    return (card.sign in PTH
            and bool(LocateRGB.locate(PTH[card.sign], region=card.where, conf=conf)))


def _affordable(name_box, timer: float = 0.3) -> bool:
    """Whether the card can be used. One that lacks its resources stays dark."""
    start = time.time()
    while np.percentile(_frame(name_box).max(axis=2), 97) < 150:
        if time.time() - start > timer:
            return False
        time.sleep(0.03)
    return True


def slot_card(name_box, overclocked: bool, card=LE_TROU) -> bool:
    """Put the card into the skill slot. After an overclock hold one click
    does it; a card that was not held needs a double click. The menu closing
    is the proof it slotted."""
    cx, cy = _card_centre(name_box)
    for attempt in range(2):
        win_click(cx, cy, tsize=(20, 20))
        if not overclocked:
            time.sleep(0.08)
            win_click(cx, cy, tsize=(20, 20), delay=0)
        if wait_while_condition(lambda: not now.button("winrate"),
                                interval=0.05, timer=2):
            time.sleep(0.1)
            break
        logging.info("HOLLOW: the E.G.O menu is still open after click %d; "
                     "clicking the card again.", attempt + 1)
    else:
        logging.warning("HOLLOW: the card would not slot; closing the menu.")
        _close_menu()
        return False
    if overclocked and card.sign in PTH:
        ok = wait_while_condition(lambda: not _slotted(card), interval=0.05, timer=0.4)
        logging.info("HOLLOW: overclocked E.G.O %s in the slot.",
                     "is" if ok else "not seen")
        return ok
    return True


# --- executing a turn ----------------------------------------------------

_BY_WIN_RATE, _BY_DAMAGE = "winrate_on", "damage_on"


def _choosing() -> str:
    """The lit one of the two buttons that have the game choose the skills."""
    for sign in (_BY_WIN_RATE, _BY_DAMAGE):
        if now.button(sign, "winrate", method=cv2.TM_SQDIFF_NORMED):
            return sign
    return ""


def _put_down():
    """A card in hand keeps the dashboard down, and no key works then. A click
    on nothing puts it back. Beside the gears the camera may have put a sinner,
    and a click on an icon of theirs opens a window."""
    for _ in range(3):
        if wait_while_condition(lambda: not now.button("winrate"), interval=0.03, timer=0.4):
            return
        logging.info("%s: a card is still in hand; a click into the empty "
                     "corner puts it back.", p.RUN_SCRIPT.upper())
        win_click(*_CORNER, tsize=(12, 12), delay=0)


def choose_by(sign: str) -> bool:
    """P goes round win rate, damage and neither. It is pressed until `sign`
    is lit, and a key that did nothing makes way for the mouse. A boss with
    an event has it announced as the turn begins, over and over, and until a
    click ends that no key works."""
    _put_down()
    lit, by_mouse = _choosing(), False
    for _ in range(8):
        if lit == sign:
            return True
        before = lit
        box = by_mouse and LocateGray.locate(PTH["winrate"], region=REG["winrate"])
        if box:
            x, y = gui.center(box)          # the Damage button, win rate above it
            win_click(x, y - (59 if sign == _BY_WIN_RATE else 0), tsize=(30, 10))
            win_moveTo(*_CORNER)            # under the pointer either button is lit
        else:
            gui.press("p", 1, 0.1)
        changed = wait_while_condition(lambda: _choosing() == before,
                                       interval=0.05, timer=1.2)
        if not changed and _start_shown(0.2):
            return True                     # chosen, the lit button just looks different
        by_mouse = not changed and not by_mouse
        lit = _choosing()
    return lit == sign


def win_rate() -> bool:
    return choose_by(_BY_WIN_RATE)


def _ordinary_taken(timer: float = 0.25) -> bool:
    """A focused fight of hers alone, first turn: whether the game took the
    ordinary skill and left the overclocked E.G.O below it. A bright word
    ("Favored" and the like) stands beside the card that was taken."""
    sign = "hollow_overclock_slot" in PTH and LocateRGB.locate(
        PTH["hollow_overclock_slot"], region=(600, 760, 720, 200), conf=0.8)
    if not sign:
        return False
    box = (int(sign[0]) + 66, int(sign[1]) + 8, 24, 66)
    start = time.time()
    while True:
        bright = _frame(box).max(axis=2) > 170
        upper, lower = bright[:20].mean(), bright[46:].mean()
        if upper > 0.14 or lower > 0.3 or time.time() - start > timer:
            return bool(upper > 0.14 and upper > lower)
        time.sleep(0.03)


def _choose_her_ego(slot_x: int):
    """Win rate now and then takes the ordinary skill although the E.G.O lies
    in her slot. Damage is asked next, and the hand aims it at last."""
    for sign in (_BY_WIN_RATE, _BY_DAMAGE):
        if choose_by(sign) and not _ordinary_taken():
            return
        logging.info("HOLLOW: the game took the ordinary skill over the E.G.O "
                     "(%s).", "win rate" if sign == _BY_WIN_RATE else "damage")
    choose_by("")
    for attempt in range(3):
        if _aim(slot_x, attempt) and _start_shown(1):
            logging.info("HOLLOW: the E.G.O aimed by hand instead.")
            return
    win_rate()


def execute_and_hold(enter=True) -> bool:
    """Start the turn with Enter (unless the chain drag already did), press
    it once more if nothing started, then keep the mouse held so the E.G.O
    animation runs at full speed, until the next turn or the end of the
    battle. A turn that still waits has a sinner without a skill, whom win
    rate gives one. True when it had to."""
    from .battle import hold_through_turn, turn_started
    given = False
    if enter:
        gui.press("enter", 1, 0.1)
    for key in ("Enter", "P and Enter"):
        if turn_started(1.5):
            break
        logging.info("%s: the turn did not start; pressing %s.",
                     p.RUN_SCRIPT.upper(), key)
        if key != "Enter" and now.button("winrate"):
            choose_by(_BY_DAMAGE)
            given = win_rate()
        gui.press("enter", 1, 0.1)
    else:
        turn_started(1.5)
    hold_through_turn()
    return given


# --- the two kinds of turn -------------------------------------------------

def _swap_in_the_ego(gear_start, gear_end, slot_x):
    """After win rate: the E.G.O sits in the bottom card of Faust's column
    and win rate sometimes chains the Skill 3 on top instead. When the
    project's own Skill 3 detection sees an S3 chained on her column, one
    click on her bottom card swaps the E.G.O in. The chain's start gear is
    never touched: a drag from it resets the whole chain."""
    if gear_start is None or gear_end is None:
        return False                      # no gears seen: nothing to read
    from .battle import (skill3_columns, _skill_count, _slot_to_column,
                         _SAIKAI_S3_BOTTOM_OFF)
    width = int(round(gear_end[0] - gear_start[0] - 200))
    if width < 33:
        return False
    columns = max(1, _skill_count(gear_start, gear_end))
    column = _slot_to_column(slot_x, gear_start, columns) if columns > 1 else 0

    def s3_on_top():
        try:
            band = screenshot(region=(int(round(gear_start[0] + 100)), 775,
                                      width, 10))
            return column in skill3_columns(band, gear_start, columns)
        except Exception as exc:
            logging.debug("HOLLOW: skill 3 read failed: %s", exc)
            return False

    if not s3_on_top():
        return False
    bottom_y = int(gear_start[1] - 46 + _SAIKAI_S3_BOTTOM_OFF)
    win_click(slot_x, bottom_y, tsize=(20, 20))
    time.sleep(0.6)
    still = s3_on_top()
    logging.info("HOLLOW: Skill 3 was chained on Faust's column; clicked her "
                 "bottom card (%d, %d) for the E.G.O%s.", slot_x, bottom_y,
                 " but the Skill 3 still shows" if still else "")
    return True


def _drag_in_the_ego(gear_start, gear_end, top=()) -> bool:
    """Chain the turn the way SAIKAI picks a skill: one drag from the start
    gear through every column, each taken at its BOTTOM card (where the
    E.G.O always sits) and those in `top` at the one above it, out past the
    end gear, which starts the turn. True when the turn started."""
    from .battle import (chain, chain_started, _skill_count,
                         _SAIKAI_S3_BOTTOM_OFF, _SAIKAI_S3_UPPER_OFF)
    columns = max(1, _skill_count(gear_start, gear_end))
    width = max(1, int(round(gear_end[0] - gear_start[0] - 200)))
    band = screenshot(region=(int(round(gear_start[0] + 100)), 775, width, 10))
    chain(gear_start, gear_end, band, execute=True,
          force_offsets={col: _SAIKAI_S3_UPPER_OFF if col in top else
                         _SAIKAI_S3_BOTTOM_OFF for col in range(columns)})
    started = chain_started()
    logging.info("HOLLOW: chained %d column%s, %s through the bottom card; the "
                 "turn %s.", columns, "" if columns == 1 else "s",
                 "all but %s" % [col + 1 for col in sorted(top)] if top else "all",
                 "started" if started else "did not start, win rate then")
    return started


def chain_turn(gear_start, gear_end):
    """A non-focused turn: overclock Le Trou, slot it, then chain the turn by
    the bottom-card drag, with win rate (and the swap click if a Skill 3 was
    chained instead) as the fallback. A corroded Faust has the E.G.O chosen
    already and is win rated. A focused fight has no gears to drag from
    (None, None) and goes by win rate alone."""
    p.HOLLOW_TURN = int(getattr(p, "HOLLOW_TURN", 0) or 0) + 1
    check_attack_position()
    if _retry_if_due():
        return
    if _with_fallback():
        logging.info("HOLLOW: the fallback squad is fielded; win rate.")
        win_rate()
        execute_and_hold()
        return
    slot, menu, poor = None, False, False
    # A corroded Faust is so for the first turn: the E.G.O brings her SP back.
    if p.HOLLOW_TURN == 1 and p.HOLLOW_CORRODED:
        logging.info("HOLLOW: Faust corroded (the map read -45 SP); E.G.O is "
                     "already chosen.")
    elif p.HOLLOW_TURN > 1 and _slotted():
        logging.info("HOLLOW: turn %d, the E.G.O is in the slot already.",
                     p.HOLLOW_TURN)
    else:
        slot, box = find_faust(gear_start, gear_end)
        if box is None:
            logging.info("HOLLOW: no E.G.O menu for Faust; taking her as "
                         "corroded with the E.G.O already chosen.")
        elif not _affordable(box):
            logging.info("HOLLOW: the E.G.O lacks its resources; win rate.")
            _close_menu()
            poor = True
        else:
            menu = True
            if p.HOLLOW_EGO_IN:
                slot_card(box, overclocked=False)
            else:
                overclock(box)
                p.HOLLOW_EGO_IN = slot_card(box, overclocked=True)
    if (menu and gear_start is not None and gear_end is not None
            and _drag_in_the_ego(gear_start, gear_end)):
        execute_and_hold(enter=False)
        return
    if gear_start is None and p.HOLLOW_TURN == 1:
        _choose_her_ego(slot or _SOLO_SLOT_X)
    else:
        win_rate()
        if not poor:
            _swap_in_the_ego(gear_start, gear_end, slot or _SOLO_SLOT_X)
    execute_and_hold()


def _enemy_slots():
    """Centres of the enemy skill slots."""
    return _read_slots()[0] or _read_slots(_HANDS)[0]


def _read_slots(kinds=_BODY_ICONS, band=_ENEMY_BAND):
    """The enemy skill slots, found by the icon above each at a few camera
    zooms, and how far below its icon a slot is; the icon cut that sees the
    most icons decides. A boss of several parts has another icon on each."""
    best, best_name, best_scale = [], None, 1.0
    for name in kinds:
        if name not in PTH:
            continue
        for scale in (1.0,) if name in _FULL_SIZE else _ICON_SCALES:
            try:
                boxes = LocateGray.locate_all(PTH[name], region=band,
                                              conf=0.84, comp=scale)
            except Exception as exc:
                logging.debug("HOLLOW: %s @%.2f failed: %s", name, scale, exc)
                continue
            icons = []
            for x, y, w, h in boxes:
                cx, cy = int(x + w / 2), int(y + h / 2)
                if all(abs(cx - fx) > 25 or abs(cy - fy) > 25
                       for fx, fy in icons):
                    icons.append((cx, cy))
            if len(icons) > len(best):
                best, best_name, best_scale = icons, name, scale
            if icons:
                break
    drop = _ICON_TO_SLOT_DY.get(best_name, 0) * best_scale
    found = sorted((cx, int(cy + drop)) for cx, cy in best)
    if found:
        logging.info("HOLLOW: %d enemy slot(s) by %s at %.2f: %s",
                     len(found), best_name, best_scale, found)
    return found, drop


def _boss_row(slots) -> list:
    """The enemy slots that make up the main body's row: the largest group
    at one height (the Skin Prophet's two candles sit lower, on their own,
    and have endless HP). Ties go to the higher row."""
    if not slots:
        return []
    rows = []
    for x, y in sorted(slots, key=lambda s: s[1]):
        for row in rows:
            if abs(row[0][1] - y) <= 60:        # the row may be a shallow arc
                row.append((x, y))
                break
        else:
            rows.append([(x, y)])
    best = max(rows, key=lambda row: (len(row), -row[0][1]))
    return sorted(best)


def _body_slot(row):
    """The slot to aim at: the one nearest the row's middle. A candle's
    slot sits at the row's end (the Skin Prophet's upper candles share the
    boss's height), the body's slots in between."""
    if not row:
        return None
    mid = (row[0][0] + row[-1][0]) / 2
    return min(row, key=lambda s: abs(s[0] - mid))


def _stable_slots(timeout=4.0, tick=0.2) -> list:
    """Scan for the enemy slots every tick until two readings in a row
    agree (the camera has stopped), then return the boss row. On timeout
    the last reading that found anything."""
    start = time.time()
    prev, last = None, []
    while time.time() - start < timeout:
        cur = _enemy_slots()
        if cur:
            last = cur
            if prev and len(prev) == len(cur) and all(
                    abs(a[0] - b[0]) <= 6 and abs(a[1] - b[1]) <= 6
                    for a, b in zip(sorted(prev), sorted(cur))):
                return _boss_row(cur)
        prev = cur
        time.sleep(tick)
    return _boss_row(last)


def _aim(slot_x: int, attempt: int):
    """Pick the E.G.O up from Faust's slot, wait for the enemy slots to
    hold still, and put it on one of the main body's slots: click then
    click, as the document has it, with a drag as the last resort. Returns
    the target, or None when no slot icon was found."""
    win_click(slot_x + _X_BIAS, _SLOT_Y, tsize=(16, 16), delay=0)
    targets = _stable_slots()
    if not targets:
        logging.warning("HOLLOW: no enemy slot icons found (try %d).",
                        attempt + 1)
        return None
    tx, ty = targets[attempt % len(targets)]
    if attempt == 2:
        win_moveTo(slot_x + _X_BIAS, _SLOT_Y)
        time.sleep(0.15)
        win_dragTo((tx, ty), duration=0.45)
    else:
        win_click(tx, ty, tsize=(16, 16), delay=0)
    time.sleep(0.6)
    return (tx, ty)


def _start_shown(wait=2) -> bool:
    if "hollow_start" not in PTH:
        return True
    return bool(loc.button("hollow_start", (960, 680, 920, 190), wait=wait))


def _retry_stage() -> bool:
    """Floor 4 and 5 bosses must fall by turn 2: open the pause menu from
    the cog, take Retry Stage, confirm, and start the fight over."""
    if "hollow_retry" not in PTH:
        return False
    time.sleep(0.35)        # the menu takes a second longer while the turn comes in
    win_click(*_RETRY_COG, tsize=(20, 20))

    def retry():
        return LocateRGB.locate(PTH["hollow_retry"], region=(700, 480, 520, 110),
                                conf=0.85)

    def asked():
        return now.button("Confirm_retry", method=cv2.TM_SQDIFF_NORMED)
    if not wait_while_condition(lambda: not retry(), interval=0.05, timer=3):
        logging.warning("HOLLOW: the pause menu did not show Retry Stage.")
        gui.press("esc")
        return False
    wait_still((700, 480, 520, 110), timer=0.6, looks=1)
    wait_while_condition(lambda: not asked(),
                         lambda: win_click(*_RETRY_STAGE, tsize=(120, 20)),
                         interval=1, timer=4)
    wait_while_condition(asked, lambda: gui.press("space"), interval=0.4, timer=4)
    loading_halt()
    p.HOLLOW_RETRIES = int(getattr(p, "HOLLOW_RETRIES", 0) or 0) + 1
    logging.info("HOLLOW: stage started over on turn %d (%d).", p.HOLLOW_TURN, p.HOLLOW_RETRIES)
    p.HOLLOW_TURN, p.HOLLOW_EGO_IN = 0, False
    return True


def _retry_if_due() -> bool:
    """A floor 4 or 5 boss still standing at turn 3 is retried (three
    times at most per fight)."""
    floor = int(getattr(p, "LVL", 1) or 1)
    if (floor >= 4 and getattr(p, "HOLLOW_NODE", "") == "Boss"
            and int(getattr(p, "HOLLOW_TURN", 0) or 0) >= 3
            and int(getattr(p, "HOLLOW_RETRIES", 0) or 0) < 3):
        return _retry_stage()
    return False


def squad_focused_turn():
    """The fallback squad in a miniboss fight with per-skill targeting,
    where win rate may hit parts with endless HP. Each sinner's
    skill card is picked up and put on the main body's middle slot; all of
    them on one part is fine. The first pick moves the camera, so the slots
    are scanned once, after it, and that body part serves every card."""
    p.HOLLOW_TURN = int(getattr(p, "HOLLOW_TURN", 0) or 0) + 1
    check_attack_position()
    count = min(len(getattr(p, "SELECTED", None) or []), len(_SQUAD_SLOT_XS))
    placed = 0
    target = None
    for i in range(count):
        x = _SQUAD_SLOT_XS[i]
        win_click(x + _X_BIAS, _SQUAD_CARD_Y, tsize=(16, 16), delay=0)
        if target is None:
            target = _body_slot(_stable_slots(timeout=4.0))
            if target is None:
                logging.warning("HOLLOW: no body part found for sinner %d.",
                                i + 1)
                continue
        else:
            time.sleep(0.15)
        win_click(target[0], target[1], tsize=(16, 16), delay=0)
        placed += 1
        time.sleep(0.15)
    if placed and _start_shown():
        logging.info("HOLLOW: %d skill(s) aimed at the body part %s.",
                     placed, target)
    else:
        logging.warning("HOLLOW: could not aim the squad's skills; win rate.")
        win_rate()
    execute_and_hold()


def squad_boss_turn():
    """A focused floor boss with the fallback squad beside Faust: her E.G.O
    on the first turn she can act, as when she is alone, and win rate for
    the others."""
    p.HOLLOW_TURN = int(getattr(p, "HOLLOW_TURN", 0) or 0) + 1
    check_attack_position()
    if not getattr(p, "HOLLOW_EGO_IN", False):
        slot, free = _face_slot(gear_slots() or _SQUAD_SLOT_XS)
        box = open_ego_menu(slot, alone=False) if free else None
        if box is not None and _affordable(box):
            overclock(box)
            p.HOLLOW_EGO_IN = slot_card(box, overclocked=True)
        elif free and _menu_open():
            _close_menu()
    win_rate()
    execute_and_hold()


def focused_turn():
    """A focused boss turn. Turn 1: Le Trou into the slot (no overclock) and
    aimed at an enemy slot until START shows. Later turns: win rate. On
    floors 4 and 5 a boss still up at turn 3 is retried."""
    p.HOLLOW_TURN = int(getattr(p, "HOLLOW_TURN", 0) or 0) + 1
    check_attack_position()
    if _retry_if_due():
        return
    turn = p.HOLLOW_TURN
    if turn > 2 or _with_fallback():
        win_rate()
        execute_and_hold()
        return
    if turn > 1 and _slotted():
        logging.info("HOLLOW: turn %d, the E.G.O is in the slot already.", turn)
        win_rate()
        execute_and_hold()
        return
    slot, box = find_faust()
    if box is None and turn >= 2:
        logging.info("HOLLOW: no E.G.O menu on focused turn %d; win rate.",
                     turn)
        win_rate()
        execute_and_hold()
        return
    if box is not None and not _affordable(box):
        logging.info("HOLLOW: the E.G.O lacks its resources; win rate.")
        _close_menu()
        win_rate()
        execute_and_hold()
        return
    if box is None:
        # Corroded: the E.G.O is already in her slot, and in a focused
        # fight it still has to be aimed by hand.
        logging.info("HOLLOW: no E.G.O menu on focused turn 1; aiming the "
                     "slot as it is.")
    else:
        slot_card(box, overclocked=False)
        if turn >= 2:
            win_rate()
            execute_and_hold()
            return
    placed = False
    for attempt in range(3):
        target = _aim(slot or _SOLO_SLOT_X, attempt)
        if target is None:
            time.sleep(0.8)
            continue
        if _start_shown():
            placed = True
            logging.info("HOLLOW: E.G.O aimed at enemy slot %s.", target)
            break
        logging.info("HOLLOW: START not shown after try %d; again.",
                     attempt + 1)
    if not placed:
        logging.warning("HOLLOW: could not aim the E.G.O; win rate instead.")
        win_rate()
    execute_and_hold()


# --- shop ----------------------------------------------------------------

# Heals of Faust per floor 4 or 5 shop: one gives 45 SP and she can come in
# below 0, so she is healed again while her badge does not read 45.
FAUST_HEALS = 2


def _heal_target_index():
    """Roster position of the sinner to heal on this floor, or None for no
    heal: Faust on floors 4 and 5, the chosen sinner on floor 1 only."""
    floor = int(getattr(p, "LVL", 1) or 1)
    if floor >= 4:
        return ROSTER.index(FAUST)
    if floor != 1:
        return None
    name = str(getattr(p, "HOLLOW_HEAL", "") or "")
    if name in ROSTER and name != FAUST:
        return ROSTER.index(name)
    return ROSTER.index("YISANG")


def _sp_badge(portrait_index: int, name: str) -> bool:
    x = _SHOP_PORTRAIT_X[portrait_index]
    dx, dy, w, h = _SP_BADGE_BOX
    return _digits_read(name, _SHOP_45, (x + dx, _SHOP_PORTRAIT_Y + dy, w, h))


def _at_shop() -> bool:
    return bool(now.button("shop") or now.button("supershop"))


def _heal_row_lit(index: int) -> bool:
    """Whether the sinner's portrait on the heal screen is lit (orange
    frame, can be healed) rather than greyed out (full already). The frame
    ring reads about 190 saturation lit and under 20 greyed."""
    x, y = _SHOP_PORTRAIT_X[index], _SHOP_PORTRAIT_Y
    try:
        patch = _frame((x - 52, y - 52, 104, 92))
    except Exception as exc:
        logging.debug("HOLLOW: heal row read failed: %s", exc)
        return True
    hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
    yy, xx = np.mgrid[0:patch.shape[0], 0:patch.shape[1]]
    dist = np.hypot(xx - 52, yy - 52)
    ring = (dist > 38) & (dist < 50) & (hsv[..., 2] > 70)
    if not ring.any():
        return True
    return int(np.median(hsv[..., 1][ring])) >= 100


def _heal_button(name: str):
    """Select, Leave or Return at the heal screen's bottom right."""
    if name not in PTH:
        return None
    return LocateGray.locate(PTH[name], region=_HEAL_BUTTON_REGION, conf=0.9)


def _badge_reads(index: int, name: str) -> bool:
    """A badge read once the strip stands still, and again after a miss."""
    dx, dy, w, h = _SP_BADGE_BOX
    box = (_SHOP_PORTRAIT_X[index] + dx, _SHOP_PORTRAIT_Y + dy, w, h)
    for _ in range(2):
        wait_still(box, timer=0.6, looks=2)
        if _sp_badge(index, name):
            return True
    return False


def _leave_heal_menu() -> bool:
    """From the heal screen back to the shop: Return on the type list,
    Leave after a heal. The sinner stage offers no way back at all, so
    there, as the last resort, a sinner who can be healed is picked (100
    cost) to bring Select and then Leave up. True when the shop shows."""
    for _ in range(5):
        if _at_shop():
            return True
        if now.button("ConfirmInvert"):
            gui.press("esc")               # the shop's own Leave was pressed
        elif _heal_button("hollow_heal_leave") or _heal_button("hollow_heal_select"):
            win_click(*_SHOP_CONFIRM, tsize=(80, 20))
        elif now_click.button("return"):
            pass
        else:
            lit = next((i for i in range(len(_SHOP_PORTRAIT_X)) if _heal_row_lit(i)), None)
            if lit is None:
                break
            logging.warning("HOLLOW: the heal screen has no way back; healing "
                            "%s (100 cost) to get out of it.", ROSTER[lit])
            win_click(_SHOP_PORTRAIT_X[lit], _SHOP_PORTRAIT_Y, tsize=(20, 20))
        # The shop's own Leave sits where this one did: no second click
        # before the shop had its time to come up.
        wait_while_condition(lambda: not _at_shop(), interval=0.05, timer=1.5)
    return _at_shop()


def shop_visit() -> bool:
    """The heal part of the shop for this run: heal one sinner when the
    floor calls for it (Faust a second time while her badge does not read
    45 SP), and come back to the shop screen for the market plan. True when
    handled."""
    target = _heal_target_index()
    return heal_visit(target, target == ROSTER.index(FAUST))


def heal_visit(target, full: bool) -> bool:
    """Heal the sinner at roster position `target`, None for nobody. With
    `full` it is their 45 SP that counts: the badge is read after the heal,
    and one more follows while it does not read that."""
    floor = int(getattr(p, "LVL", 1) or 1)
    if getattr(p, "SKIP_SINNER_HEALING", False):
        logging.info("HOLLOW: no heal (Behaviour: Skip sinner healing).")
        return True
    if target is None:
        logging.info("HOLLOW: no heal on floor %d.", floor)
        return True
    from .shop import balance
    try:
        funds = balance()
    except RuntimeError:
        logging.warning("HOLLOW: could not read the cost; no heal this shop.")
        return True
    for done in range(FAUST_HEALS if full else 1):
        owed, funds = _heal(target, floor, funds, again=done > 0, full=full)
        if not owed:
            break
    return True


def _sane_again(target: int):
    if target == ROSTER.index(FAUST):
        p.HOLLOW_CORRODED = False


def _heal(target: int, floor: int, funds: int, again: bool = False, full: bool = True):
    """One heal of the sinner at roster position `target`, with `funds`
    cost in hand; `again` for a second one in the same shop. The heal is
    judged by the cost dropping. Returns (owed, funds): whether another
    heal may still be owed (this one was bought, the badge does not read
    45 SP and the shop screen is back), and the cost left, reckoned at
    100 a heal since the screen is still settling when the next one
    starts."""
    if funds < 100:
        logging.info("HOLLOW: under 100 cost, no %sheal this shop.",
                     "second " if again else "")
        return False, funds
    if "hollow_sp45" in PTH and _sp_badge(target, "hollow_sp45"):
        logging.info("HOLLOW: %s already reads 45 SP; no %sheal needed.",
                     ROSTER[target], "second " if again else "")
        _sane_again(target)
        return False, funds
    ClickAction(_SHOP_HEAL_BUTTON, ver="return").execute(click)
    # The type list still has Return and shows every badge; the sinner
    # stage past it cannot be left without healing someone, so the 45 SP
    # question is settled here.
    if "hollow_sp45" in PTH and _badge_reads(target, "hollow_sp45"):
        logging.info("HOLLOW: %s reads 45 SP on the heal screen; nothing to "
                     "heal, Return.", ROSTER[target])
        _sane_again(target)
        _leave_heal_menu()
        return False, funds
    logging.info("HOLLOW: healing %s%s (floor %d).", ROSTER[target],
                 " once more, not at 45 SP yet" if again else "", floor)
    win_click(*_SHOP_HEAL_SINGLE, tsize=(60, 20))
    wait_while_condition(lambda: now.button("return"), interval=0.05, timer=1.2)
    wait_still((_SHOP_PORTRAIT_X[target] - 52, _SHOP_PORTRAIT_Y - 52, 104, 92),
               timer=0.8, looks=2)
    if not _heal_row_lit(target):
        # Greyed out: full already, so no Select would ever come for the
        # pick, and this stage has no way back.
        logging.warning("HOLLOW: %s is greyed out on the heal screen (nothing "
                        "to heal).", ROSTER[target])
        _sane_again(target)
        _leave_heal_menu()
        return False, funds
    win_click(_SHOP_PORTRAIT_X[target], _SHOP_PORTRAIT_Y, tsize=(20, 20))
    wait_while_condition(lambda: not _heal_button("hollow_heal_select"),
                         interval=0.05, timer=2.5)
    if not _heal_button("hollow_heal_select"):
        logging.warning("HOLLOW: Select did not come up for %s; leaving the "
                        "heal screen.", ROSTER[target])
        _leave_heal_menu()
        return False, funds
    # One Select. Clicking that spot again would press Leave on the result
    # screen and then the shop's own Leave.
    win_click(*_SHOP_CONFIRM, tsize=(80, 20))
    healed = wait_while_condition(
        lambda: not _heal_button("hollow_heal_leave") and not _at_shop(),
        interval=0.05, timer=4)
    back = bool(_leave_heal_menu())
    _sane_again(target)
    if full and "hollow_sp45" in PTH and back:
        # Reading 45 is proof enough; not reading it is not proof of failure
        # (an event may have cost SP).
        who = ROSTER[target].title()
        if _badge_reads(target, "hollow_sp45"):
            logging.info("HOLLOW: %s's badge reads 45 SP after the heal.", who)
            return False, funds - 100
        logging.info("HOLLOW: %s's badge does not read 45 SP after the heal.", who)
    if healed:
        return back, funds - 100
    from .shop import balance
    try:
        after = balance()
    except RuntimeError:
        after = None
    if after is not None and after < funds:
        logging.info("HOLLOW: the heal went through (cost %d to %d).", funds, after)
        return back, funds - 100
    logging.warning("HOLLOW: the heal may not have gone through (cost %s, "
                    "was %d).", after, funds)
    return back, funds
