# SPDX-License-Identifier: GPL-3.0-or-later
"""Floor pack selection.

Drives the per-floor "which pack do we pick" loop:

1. Detect the pack-pick screen ("PackChoice").
2. Read the current floor number from the floor banner.
3. Re-compute the effective difficulty (Normal -> Hard cutover for
   custom runs that start Normal and flip on a chosen floor).
4. Scan the visible pack offerings, score them against the configured
   priority and avoid lists, and drag-pick the winner.

For SAIKAI: the run requires a specific mandatory pack on every floor;
if it doesn't appear after the allowed refreshes, fall through to the
Pack Search UI and find it there.
"""
from __future__ import annotations

import logging
import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import lru_cache
from typing import Iterable, Optional

import cv2
import numpy as np

from .forfeit import forfeit_due, forfeit_on_pack_screen
from .hollow import hollow_run
from .pack_search_catalog import PACK_SEARCH_KEYS
from .runtime import ops, state
from .teams import HARD as HARD_TEAMS, TEAMS
from .utils import telemetry as tele
from .utils.paths import (FLOORS, HARD_FLOORS, PACK_SECTIONS, PACK_TWINS, PTH,
                          REG)
from .utils.utils import (
    LocateGray,
    SIFTMatcher,
    dump_template_diag,
    floor_limit,
    format_lvl,
    generate_packs_all,
    generate_packs_av,
    generate_packs_pr,
    screenshot,
    tap_center,
    wait_while_condition,
)


# Pack Search fallback geometry (FHD), tunable from screenshots.
_SAIKAI_PACK_GRID = (835, 240, 960, 552)     # the cards the search window shows
_SAIKAI_PACK_CONFIRM = (1182, 871)            # black "Confirm" fallback coords
_SAIKAI_PACK_CANCEL = (765, 871)              # cancel coords

# Floor-banner animation timing: F5/F10 changeovers run a transition
# longer than the usual frame, so let it settle before we read.
_LONG_TRANSITION_LEVELS = {6, 11}
_LONG_TRANSITION_DELAY = 2.0
# The "Select a Pack and Pull" arrows show beside the cards, and the cards then
# swing for another two seconds. Reads made a moment after they hang in their
# slots name the right one, and what one misses the next one sees.
_ARROWS_WAIT = 4.0
_ARROWS_SETTLE = 0.1
_READ_LIMIT = 1.2
# The arrows can be up to 0.9 s early, while the cards still slide in from the
# left: a card is seen a slot too far left then, and the one beside it gets
# pulled. The clip a card swings on tells: it stands still in the middle of the
# slot, 37 and more brighter than what is beside it.
_CLIP_ROW = (0, 256, 1920, 12)
_CLIP_PITCH = 316
_CLIP_OVER = 20
_CLIP_WAIT = 1.0
# When the arrows cannot be used: this long, then until the cards are still.
_PACK_SETTLE_DELAY = 1.0
# After a refresh click the old cards leave within half a second.
_LEAVE_WAITS = (2.5, 1.5)
# How well a cut of an old card still fits near its place: 0.53 or more while
# the old cards hang there, 0.31 or less right after they left.
_LEFT_BELOW = 0.45
# The floor screen goes within 0.6 s of a pull that took.
_PULL_WAITS = (1.5, 2.5, 20)

# Floor-bar geometry used by both the floor-number OCR and the move
# step that follows the pack pick.
_FLOOR_BAR_POINT = (1617, 62)
_FLOOR_BAR_SIZE = (240, 60)


# ---------------------------------------------------------- region scan

def _region_index_for_x(x: int,
                       regions: Iterable[tuple[int, int, int, int]]) -> Optional[int]:
    """Find which of `regions` horizontally contains `x` (None if none).

    `regions` are `(x, y, w, h)` rectangles in FHD coords; we only care
    about the horizontal extent here because the pack columns are
    side-by-side and all start at the same y.
    """
    for i, (x1, _, w, _) in enumerate(regions):
        if x1 < x < x1 + w:
            return i
    return None


def _report_floor(level: int, name: str) -> None:
    """The floor's pack is chosen: for the run scripts and the Stats page."""
    state.FLOOR_PACK = str(name or "")
    tele.floor(level, name)


def _drop_pack_from_future_floors(level: int, name: str) -> None:
    """Once a pack has been picked, remove it from every later floor's
    priority list so we don't try to pick it again. Matches the
    historical behaviour of `remove_pack`."""
    names = {name, _SECTION_BASE.get(name)} | set(_PACK_SECTIONS.get(name, ()))
    for upper in range(level, floor_limit()):
        bucket = state.PICK[f"floor{upper}"]
        for nm in names:
            if nm and nm in bucket:
                bucket.remove(nm)


# ------------------------------------------------------- pack sections
# Some packs ship two card arts that differ ONLY in a trailing section
# number and give different fights (Masquerade Line 4 - Section #3 vs #4).
# Each section is its OWN pack in the picker; the key below is not a pack,
# just the shared banner template used to find the cards. Their banners are
# ~95% identical, so SIFT matches either art on either card and the section
# is resolved by pixel-matching the digit crop immediately right of the
# banner's match box.
_PACK_SECTIONS = PACK_SECTIONS
_SECTION_BASE = {v: base for base, vs in _PACK_SECTIONS.items() for v in vs}
# The winning digit must beat the other by this much, and clear this floor,
# or the card stays generic (behaviour then matches the pre-section builds).
_SECTION_MIN_MARGIN = 0.03
_SECTION_MIN_CONF = 0.45


def _classify_section(base: str, box, image=None) -> Optional[str]:
    """Resolve `base`'s section variant from the card located at `box`
    (the base template's match). Returns the variant key, or None when the
    digits cannot be told apart."""
    variants = [v for v in _PACK_SECTIONS.get(base, ()) if v in PTH]
    if len(variants) < 2:
        return None
    x, y, w, h = box
    # Window just right of the base match, padded for the per-slot scale
    # and perspective drift the pack cards have along the floor bar.
    pad = max(6, h // 4)
    reg = (int(x + w - pad), int(y - pad), int(2 * pad + 40), int(h + 2 * pad))
    win = None
    if image is not None:
        # Locate's _prepare_image only honours `region` when it screenshots,
        # so an offline image has to be cropped here to match live behaviour.
        win = image[reg[1]:reg[1] + reg[3], reg[0]:reg[0] + reg[2]]
        if win.size == 0:
            return None
    scores = {}
    for key in variants:
        try:
            scores[key] = LocateGray.get_conf(PTH[key], image=win, region=reg)
        except (cv2.error, ValueError) as exc:
            # Only matcher-level failures degrade to "generic"; anything else
            # is a real bug and must not hide as an ambiguous read.
            logging.warning("Pack sections: %s scoring failed: %s", key, exc)
    if len(scores) < 2:
        return None
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, best_c), (_second, second_c) = ranked[0], ranked[1]
    if best_c < _SECTION_MIN_CONF or best_c - second_c < _SECTION_MIN_MARGIN:
        logging.info("Pack sections: %s ambiguous (%s) - staying generic.",
                     base, {k: round(v, 3) for k, v in scores.items()})
        return None
    logging.info("Pack sections: %s -> %s (%s).", base, best,
                 {k: round(v, 3) for k, v in scores.items()})
    return best


def _pack_hit(pref: str, packs: dict) -> Optional[str]:
    """The detected pack key that satisfies preference `pref`: itself, or
    one of its section variants (asking for the base accepts either)."""
    if pref in packs:
        return pref
    for variant in _PACK_SECTIONS.get(pref, ()):
        if variant in packs:
            return variant
    return None


def _pack_banned(pack: str, banned) -> bool:
    """A banned base bans its section variants too."""
    return pack in banned or _SECTION_BASE.get(pack) in banned


# Pack Search: the section cards share one art, so the wanted section is
# told by the digit printed at the bottom of the card. Its own digit fits
# with 0.97 and more, the other one still with 0.90.
_PS_SECTION_DIGIT = {"Line4Sec3": "ps_line4digit3", "Line4Sec4": "ps_line4digit4"}
# Digit box relative to the card's top-left (card art is 157x296).
_PS_DIGIT_BOX = (134, 229, 14, 23)
_PS_DIGIT_HIT = 0.80


def _find_section_card(stem: str, wanted: str):
    """Find the Pack Search card for section `wanted`. All sections match
    `stem` (shared art), so every hit belongs to the section whose digit
    fits it best. Returns a Match, or None."""
    dx, dy, dw, dh = _PS_DIGIT_BOX
    found = []
    for h in _search_cards(stem):
        fits = {}
        for key in _PACK_SECTIONS[_SECTION_BASE[wanted]]:
            try:
                fits[key] = LocateGray.get_conf(PTH[_PS_SECTION_DIGIT[key]],
                                                region=(h.x + dx, h.y + dy, dw, dh))
            except (cv2.error, ValueError):
                fits[key] = 0.0
        logging.info("PackSearch: section card at (%d, %d), digits %s (want %s).",
                     h.x, h.y, {k: round(c, 2) for k, c in fits.items()}, wanted)
        if fits[wanted] >= max(_PS_DIGIT_HIT, *fits.values()):
            found.append((fits[wanted], h))
    return max(found, key=lambda t: t[0])[1] if found else None


# After the Pack Search window closes the secured pack IS on the floor bar,
# but the bar animates in. A single early scan used to miss it and settle for
# an unrelated pack, so insist on the secured pack for a few passes first.
_POST_SEARCH_TRIES = 4
_POST_SEARCH_WAIT = 1.0


def _nameless_slot(level, regions, want) -> Optional[int]:
    """The slot of `want`, which is on the floor bar but was not read there:
    the one card without a name, or of several the one its art fits best."""
    pool = HARD_FLOORS[format_lvl(level)] if state.HARD else FLOORS[format_lvl(level)]
    packs = _read_cards(pool, regions, want, only=True)
    hit = _pack_hit(want, packs)
    left = [i for i in range(len(regions)) if i not in packs.values()]
    if hit is not None:
        left = [packs[hit]]
    elif len(left) > 1:
        fits = {i: fit for i in left for _key, fit in _art_fits([want], regions[i])}
        left = [i for i in left if fits.get(i, 0.0) == max(fits.values(), default=1.0)
                and fits[i] >= 0.80]
    if len(left) != 1:
        return None
    logging.info("Pack: %s is the card in slot %d%s.", want, left[0],
                 "" if hit else ", the one no look could name")
    _report_floor(level, want)
    _drop_pack_from_future_floors(level, want)
    return left[0]


def _pick_after_search(level, regions, want, searched_ok):
    """Slot for the pack secured by Pack Search, retried while the floor bar
    settles. Falls back to a normal (non-strict) pick only when the secured
    pack really never shows up, or when the search itself failed.

    The search was right about the pack being there, so when the looks for it
    fail it is the card without a name."""
    if searched_ok and want:
        for attempt in range(_POST_SEARCH_TRIES):
            slot = _evaluate_packs(level, regions, 0, 0, strict=True, only=want)
            if slot is None and attempt and _floor_screen_back(0.0):
                slot = _nameless_slot(level, regions, want)
            if slot is not None:
                return slot
            if attempt < _POST_SEARCH_TRIES - 1:
                time.sleep(_POST_SEARCH_WAIT)
        logging.warning("PackSearch: secured %s but it never appeared on the "
                        "floor bar after %.0fs - taking a normal pick.",
                        want, _POST_SEARCH_TRIES * _POST_SEARCH_WAIT)
    if not _floor_screen_back():
        # Something still covers the floor: a pick here drags on whatever
        # that is. Leave it to the stuck recovery instead.
        logging.warning("PackSearch: the floor screen is not showing after "
                        "Pack Search - no pick made.")
        return None
    return _evaluate_packs(level, regions, 0, 0, strict=False)


def _in_pool(key: str, pool) -> bool:
    """Is `key` offered on this floor? A section base counts as present
    when either of its sections is (the base is not a pack itself)."""
    return key in pool or any(v in pool for v in _PACK_SECTIONS.get(key, ()))


# ------------------------------------------------------- the cards

def _card_band():
    return cv2.cvtColor(screenshot(region=_CARD_BAND), cv2.COLOR_BGR2GRAY)


def _card_count(arrows) -> int:
    """The arrows beside the cards show how many there are: up to five, and
    fewer start further right."""
    return 5 - min(max(arrows.center[0] - 21, 1) // 157, 2)


def _in_slots(count: int) -> bool:
    """Do the cards hang in their slots? The last one is left out: it comes
    0.2 s after the one before it at most, and the notices in the corner of
    the screen can cover its clip."""
    line = _at_1080p(_CLIP_ROW).mean(axis=(0, 2))
    for i in range(count - 1):
        x = round(960 + (i - (count - 1) / 2) * _CLIP_PITCH)
        beside = max(line[x - 26:x - 15].mean(), line[x + 16:x + 27].mean())
        if line[x - 7:x + 8].mean() < beside + _CLIP_OVER:
            return False
    return True


def _cards_in(timeout: float = _ARROWS_WAIT):
    """Wait for the arrows beside the cards and for the cards to hang in their
    slots. Returns the arrows' match, or None when they never showed."""
    deadline = time.time() + timeout
    while True:
        box = ops.find("PackPull", region=REG["PackPull"], mode="gray")
        if box is not None:
            deadline = time.time() + _CLIP_WAIT
            while not _in_slots(_card_count(box)) and time.time() < deadline:
                time.sleep(0.03)
            time.sleep(_ARROWS_SETTLE)
            return box
        if time.time() >= deadline:
            return None
        time.sleep(0.05)


def _cards_in_or_still() -> None:
    if _cards_in() is None:
        _wait_cards_still()


def _find_on(sift, keys) -> dict:
    """{key: box or None} of `keys` on the look `sift` holds, a few at a
    time side by side."""
    with ThreadPoolExecutor(4) as looks:
        return dict(zip(keys, looks.map(lambda k: sift.locate(PTH[k]), keys)))


def _scan_cards(pool, regions, packs: dict[str, int], first=None,
                at_rest: bool = True) -> set[int]:
    """One look at the cards. Every pack of `pool` read on one goes into
    `packs` as {key: slot}; what is known already is not looked for again,
    and nothing else is once `first` is found.

    The section of a two-part pack is a digit that only reads on a card at
    rest. Without `at_rest` such a card stays out of `packs` and its slot is
    returned instead."""
    def place(key, box) -> None:
        slot = (None if box is None
                else _region_index_for_x(box[0] + box[2] // 2, regions))
        if slot is not None and slot not in packs.values():
            packs[_twin_told(key, pool, regions[slot])] = slot

    sift = SIFTMatcher(region=_CARD_BAND, nfeatures=3000,
                       contrastThreshold=0.00)
    if first in PTH and first not in _PACK_SECTIONS and first not in _SECTION_BASE:
        place(first, sift.locate(PTH[first]))
        if first in packs:
            return set()
    plain = [k for k in pool if k not in _SECTION_BASE and k not in packs]
    for key, box in _find_on(sift, plain).items():
        if len(packs) >= len(regions):
            return set()
        place(key, box)

    # Section packs are found through their SHARED banner, once per base:
    # both sections can hang there at the same time, so keep locating and
    # masking until every such card is seen.
    unnamed: set[int] = set()
    for base in dict.fromkeys(_SECTION_BASE[k] for k in pool if k in _SECTION_BASE):
        if base not in PTH:
            continue
        for _dup in range(len(regions)):
            if len(packs) + len(unnamed) >= len(regions):
                break
            box = sift.locate(PTH[base])
            if box is None:
                break
            slot = _region_index_for_x(box[0] + box[2] // 2, regions)
            # Classify BEFORE masking: the digit sits just outside the
            # matched box, but only just.
            name = (_classify_section(base, box) or base) if at_rest else None
            sift.mask(box)
            if slot is None or slot in packs.values():
                continue
            if name is None:
                unnamed.add(slot)
            else:
                packs[name] = slot
    return unnamed


# A card on the bar shows the art it has in the search window, at one of two
# sizes. The part between the sign and the name tells the packs apart: the
# right one fits at 0.90 and up, another at 0.88 at most.
_ART_BOX = (14, 60, 128, 144)            # x, y, w, h in the search window's card
_ART_ZOOMS = (1.54, 1.58, 1.85)
_ART_GATE = 0.90
_ART_LEAD = 0.03
_ART_STEMS = {key: "ps_" + name for name, key in PACK_SEARCH_KEYS.items()
              if "ps_" + name in PTH and key not in _SECTION_BASE
              and key not in _PACK_SECTIONS}


@lru_cache(maxsize=None)
def _bar_art(key):
    """`key`'s art at half the search window's size, or None without one."""
    if key not in _ART_STEMS:
        return None
    x, y, w, h = [v // 2 for v in _ART_BOX]
    card = cv2.imread(PTH[_ART_STEMS[key]], cv2.IMREAD_GRAYSCALE)
    half = cv2.resize(cv2.GaussianBlur(card, (0, 0), 1.0), None, fx=0.5, fy=0.5,
                      interpolation=cv2.INTER_AREA)
    return half[y:y + h, x:x + w]


def _art_fits(keys, region) -> list:
    """[(key, how well its art fits the bar card in `region`)], best first."""
    x, y, w, _h = region
    card = cv2.cvtColor(_at_1080p((x - 15, y - 20, w + 30, 620)),
                        cv2.COLOR_BGR2GRAY)
    card = cv2.GaussianBlur(card, (0, 0), 1.6)
    fits: dict[str, float] = {}
    for zoom in _ART_ZOOMS:
        small = cv2.resize(card, None, fx=0.5 / zoom, fy=0.5 / zoom,
                           interpolation=cv2.INTER_AREA)
        for key in keys:
            art = _bar_art(key)
            if art is not None:
                fits[key] = max(fits.get(key, 0.0), _fit(small, art))
    return sorted(fits.items(), key=lambda fit: -fit[1])


def _twin_told(key, pool, region) -> str:
    """`key`, or its BokGak twin when the card in `region` shows that one's
    art and the floor has both."""
    twin = PACK_TWINS.get(key)
    if twin is None or twin not in pool:
        return key
    fits = _art_fits((key, twin), region)
    if len(fits) == 2 and fits[0][1] >= fits[1][1] + _ART_LEAD:
        return fits[0][0]
    return key


def _name_by_art(pool, regions, packs: dict[str, int], skip=()) -> None:
    """Put the cards without a name into `packs`, told by their art."""
    for slot, region in enumerate(regions):
        if slot in skip or slot in packs.values():
            continue
        try:
            fits = _art_fits([k for k in pool if k not in packs], region)
        except (cv2.error, ValueError) as exc:
            logging.debug("Pack: reading a card's art failed: %s", exc)
            return
        rival = fits[1][1] if len(fits) > 1 else 0.0
        if fits and fits[0][1] >= max(_ART_GATE, rival + _ART_LEAD):
            packs[fits[0][0]] = slot


def _read_cards(pool, regions, first=None, only: bool = False) -> dict[str, int]:
    """The packs on offer as {key: slot}. The looks are added up while the
    cards still swing, until every card is known or `first`, the pack wanted
    most, is among them; a card the keypoints do not name is told by its art.
    One that stays unknown gets one more look with the cards at rest. With
    `only`, nothing but `first` matters: a second look that names nothing more
    ends it."""
    packs: dict[str, int] = {}
    unnamed: set[int] = set()
    wants_section = first in _SECTION_BASE or first in _PACK_SECTIONS
    deadline = time.time() + _READ_LIMIT
    known = -1
    while True:
        unnamed |= _scan_cards(pool, regions, packs, first, at_rest=False)
        unnamed -= set(packs.values())
        if not (first and _pack_hit(first, packs)):
            _name_by_art(pool, regions, packs, unnamed)
        if first and _pack_hit(first, packs):
            return packs
        if len(packs) + len(unnamed) >= len(regions):
            if not unnamed or (only and not wants_section):
                return packs
            break
        if only and not wants_section and len(packs) + len(unnamed) == known:
            return packs
        known = len(packs) + len(unnamed)
        if time.time() >= deadline:
            break
        time.sleep(0.05)
    _wait_cards_still()
    _scan_cards(pool, regions, packs, first)
    if not (first and _pack_hit(first, packs)):
        _name_by_art(pool, regions, packs)
    return packs


def _slot_again(pack: str, slot: int, regions) -> int:
    """One more look at the chosen pack alone right before it is pulled: a
    read made while the cards still moved could name the slot beside it."""
    if pack in _SECTION_BASE or pack not in PTH:
        return slot
    box = SIFTMatcher(region=_CARD_BAND, nfeatures=3000,
                      contrastThreshold=0.00).locate(PTH[pack])
    seen = (None if box is None
            else _region_index_for_x(box[0] + box[2] // 2, regions))
    if (seen is None or seen == slot
            or _twin_told(pack, PACK_TWINS, regions[seen]) != pack):
        return slot
    logging.info("Pack: %s hangs in slot %d, not %d.", pack, seen, slot)
    return seen


def _card_cuts(regions) -> list:
    """[(x in the band, cut)] of every card on the floor screen."""
    band = _card_band()
    scale = band.shape[1] / _CARD_BAND[2]
    cuts = []
    for x, _y, w, _h in regions:
        cx = x + w // 2 - _CARD_BAND[0]
        left, right = int((cx - 70) * scale), int((cx + 70) * scale)
        cuts.append((cx, band[int(20 * scale):int(120 * scale),
                              max(0, left):right]))
    return cuts


def _cards_left(cuts, timeout: float) -> bool:
    """Wait until the cards of `cuts` are gone from their places. The second
    best fit decides, so one pack dealt again into its old slot does not
    pass for the whole old hand."""
    deadline = time.time() + timeout
    while True:
        band = _card_band()
        scale = band.shape[1] / _CARD_BAND[2]
        fits = []
        for cx, cut in cuts:
            near = band[:, max(0, int((cx - 160) * scale)):int((cx + 160) * scale)]
            fits.append(float(cv2.minMaxLoc(cv2.matchTemplate(
                near, cut, cv2.TM_CCOEFF_NORMED))[1]))
        fits.sort(reverse=True)
        if fits[min(1, len(fits) - 1)] < _LEFT_BELOW:
            return True
        if time.time() >= deadline:
            return False
        time.sleep(0.05)


def _refresh_cards(regions) -> bool:
    """Click the floor bar's refresh and wait until the new cards hang in
    their slots. False when the old ones stayed: no refresh was left.

    The arrows alone cannot tell the two hands apart: on a Hard floor they
    blink off and on again while the old cards still hang there."""
    try:
        cuts = _card_cuts(regions)
    except Exception as exc:
        logging.debug("Pack: card cuts failed: %s", exc)
        cuts = []
    if not cuts:
        ops.click_at(_FLOOR_BAR_POINT, tsize=_FLOOR_BAR_SIZE)
        time.sleep(_PACK_SETTLE_DELAY)
        _wait_cards_still()
        return True
    for wait in _LEAVE_WAITS:
        ops.click_at(_FLOOR_BAR_POINT, tsize=_FLOOR_BAR_SIZE)
        if _cards_left(cuts, wait):
            _cards_in_or_still()
            return True
    return False


# ---------------------------------------------------------- pack eval

_NAMELESS_SHOWN: set = set()             # floors a picture was kept of


def _evaluate_packs(level: int,
                   regions: list[tuple[int, int, int, int]],
                   skip: int, skips: int,
                   strict: bool = False,
                   only: Optional[str] = None) -> Optional[int]:
    """Score the packs visible on the floor screen and return the index
    of the chosen one (or None to mean "refresh and try again").

    SIFT is used for the per-pack detection because the pack cards are
    scale-variant under the floor bar's slight perspective skew and
    OpenCV's template-match struggles with that; SIFT's keypoint
    descriptors are robust to scale / rotation enough to find the
    pack art reliably across the card width.
    """
    level = min(level, floor_limit() - 1)       # past the last one as on it
    priority = state.PICK[f"floor{level}"]
    banned   = state.IGNORE[f"floor{level}"]
    logging.debug("Pick: %s | Ignore: %s", priority, banned)

    pool = HARD_FLOORS[format_lvl(level)] if state.HARD else FLOORS[format_lvl(level)]
    packs = _read_cards(pool, regions,
                        only or (priority[0] if priority else None),
                        only=bool(only))
    logging.info("Packs on offer: %s%s",
                 ", ".join(sorted(packs, key=packs.get)) or "none read",
                 "" if len(packs) >= len(regions)
                 else " (%d of %d read)" % (len(packs), len(regions)))
    if (only and len(packs) < len(regions) and _pack_hit(only, packs) is None
            and level not in _NAMELESS_SHOWN):
        # The wanted pack could be the card without a name: keep a picture.
        _NAMELESS_SHOWN.add(level)
        dump_template_diag("pack_unread", "PackChoice")

    # Two-pass priority match: first pass = floor-specific pinned
    # picks; on miss in pass 1 (and we still have refreshes left),
    # widen to the global pick-all list and try again.
    # `only` (this floor's configured Pack Search pack) outranks the lot:
    # nothing else may be accepted while we still have refreshes and the
    # search window left, or a merely-prioritised pack that happens to be
    # on offer wins and the configured pack is never hunted.
    candidates = [only] if only else priority
    for pass_idx in (0, 1):
        if not candidates:
            break
        for pref in candidates:
            # A base preference (e.g. Line4) accepts either section variant.
            hit = _pack_hit(pref, packs)
            if hit is not None:
                logging.info("Pack: %s", hit)
                _report_floor(level, hit)
                _drop_pack_from_future_floors(level, hit)
                return _slot_again(hit, packs[hit], regions)
        if only:
            break
        if pass_idx == 0 and skip == skips:
            candidates = state.PICK_ALL[f"floor{level}"]
        else:
            break

    if strict or (skip != skips and priority):
        # SAIKAI strict mode: never settle for a fallback. Signal the
        # caller to fall through to Pack Search.
        return None

    # Filter out the explicitly-banned packs (banning a base bans its sections).
    filtered = {pack: i for pack, i in packs.items()
                if not _pack_banned(pack, banned)}

    if not filtered and skip != skips:
        # All visible packs are banned but we have refreshes left.
        return None

    if not filtered:
        # All visible packs are banned and we've burned every refresh:
        # take whatever is offered, leaving slot 0 alone if a banned
        # pack happens to sit there (historical "May Ayin save us" path).
        if not packs:
            return 0
        ordered = sorted(packs, key=packs.get)
        default_idx = 1 if len(packs) > 1 and 0 in packs.values() else 0
        choice = ordered[default_idx]
        _drop_pack_from_future_floors(level, choice)
        logging.info("Pack: %s", choice)
        _report_floor(level, choice)
        return packs[choice]

    # Best case: score the surviving packs by how many on-screen EGO
    # gift icons each column already has (we want columns LIGHT on
    # gifts, since each pack-pick floor rewards more, and we'd rather
    # take rewards from a column we haven't drained).
    # ops.find_all takes a STEM and resolves it via PTH internally.
    _wait_cards_still()
    gift_hits = ops.find_all(state.GIFTS[0]["checks"][1])
    owned_xs  = [m.x + m.w for m in ops.find_all("OwnedSmall")]
    fresh_gift_centres = [
        m.center for m in gift_hits
        if all(abs(m.center[0] - ox) >= 25 for ox in owned_xs)
    ]

    slots = sorted(filtered.values())
    slot_regions = [regions[i] for i in slots]
    weight = {i: 0 for i in slots}
    for cx, _ in fresh_gift_centres:
        idx = _region_index_for_x(cx, slot_regions)
        if idx is not None:
            weight[slots[idx]] += 1

    # Pick the lightest column (fewest gifts already there, per the note
    # above); break ties randomly so an all-zero floor (no gifts detected yet)
    # doesn't collapse to slot 0 - and the same pack - every single run.
    min_w = min(weight.values())
    winning_slot = random.choice([s for s, w in weight.items() if w == min_w])
    winning_pack = next(
        (pname for pname, i in filtered.items() if i == winning_slot), None,
    )
    if winning_pack is None:
        return winning_slot

    _drop_pack_from_future_floors(level, winning_pack)
    # Per-pack scoring trace at DEBUG. Shows which slot won and the
    # gift-lightness weight that drove the choice. Quiet at INFO; flip the
    # Logs page to DEBUG to see it.
    if logging.getLogger().isEnabledFor(logging.DEBUG):
        scoreboard = sorted(
            ((p_name, p_slot, weight.get(p_slot, 0))
             for p_name, p_slot in filtered.items()),
            key=lambda t: t[2], reverse=True,
        )
        logging.debug(
            "Pack scoring: %s",
            ", ".join(f"{n}=slot{s}(w{w})" for n, s, w in scoreboard))
    logging.info("Pack: %s (slot %d)", winning_pack, winning_slot)
    _report_floor(level, winning_pack)
    return _slot_again(winning_pack, winning_slot, regions)


# ---------------------------------------------------- floor-number OCR

def _read_floor_number(prev_level: int) -> int:
    """Read the floor-bar digits and return the current floor (1..15).

    Normal and Hard runs stop at floor 5; Extreme goes 1..15 so it
    needs the two-digit OCR path. On ambiguity we fall back to
    `prev_level + 1` (next floor of the same run), then to `prev_level`
    if even that lies outside the run's range.
    """
    digits = list(range(1, 10)) + ([0] if state.EXTREME else [])

    assumed = 0
    best_conf = 0.0
    for digit in digits:
        # ops.find_all takes a template STEM and resolves it via PTH
        # internally; passing the already-resolved path made it KeyError
        # at the template resolver (it tried PTH[full_path]).
        hits = ops.find_all(
            f"lvl{digit}", region=REG["lvl"],
            mode="gray", conf=0.95, nms_threshold=5,
        )
        if len(hits) == 1:
            # The digit appeared once. For non-1 digits we tie-break
            # against the previous best by confidence so the highest-
            # confidence reading wins.
            if digit != 1:
                conf = hits[0].confidence
                if conf < best_conf:
                    continue
                best_conf = conf
                if assumed != 1:
                    assumed //= 10
            assumed = assumed * 10 + digit
        elif len(hits) == 2:
            # Same digit twice => 11 (Extreme-only).
            assumed = 11
            break

    limit = floor_limit()  # 6 Normal, 11 Hard, 16 Extreme
    if assumed in range(1, limit):
        return assumed
    if prev_level + 1 in range(1, limit):
        return prev_level + 1
    return prev_level


def _floor_certain(level: int) -> bool:
    """The floor bar itself reads `level`, with no help from the count."""
    for _ in range(4):
        if _read_floor_number(-1) == level:
            return True
        time.sleep(0.2)
    logging.warning("Pack: the floor number does not read as %d for certain; "
                    "the run is not forfeited on it.", level)
    return False


# ----------------------------------------------- difficulty cut-over

def _maybe_switch_difficulty(level: int) -> None:
    """Custom runs (e.g. F3-Hard) start Normal and flip to Hard at a
    chosen floor. When we cross that floor, rebuild every per-pack /
    per-team table so the rest of the run reads from the Hard data.
    """
    want_hard = (
        bool(getattr(state, "HARD_TARGET", state.HARD))
        and level >= int(getattr(state, "HARD_FROM_FLOOR", 1))
    )
    if want_hard == state.HARD:
        return

    state.HARD = want_hard
    table = HARD_TEAMS if want_hard else TEAMS
    state.GIFTS = [table[k] for k in state.TEAM]
    logging.info(
        "Difficulty switched to %s on floor %d",
        "HARD" if want_hard else "NORMAL", level,
    )

    # Pack tables differ between Normal and Hard for the remaining
    # floors; rebuild the priority / avoid / pick-all maps.
    state.PICK = generate_packs_pr(state.PRIORITY_INPUT)
    state.IGNORE = generate_packs_av(state.AVOID_INPUT)
    state.PICK_ALL = generate_packs_all(state.PRIORITY_INPUT)


# ----------------------------------------------------- pack search window

# The Pack Search window covers the floor screen, so the floor's PackChoice
# marker coming back is the proof a confirm went through. A confirm that did
# not land used to be logged as "secured" with the window still open; the
# pick that followed dragged on the window and the run stalled there.
_SEARCH_CLOSE_WAIT = 3.0
_SEARCH_CONFIRM_TRIES = 3
_ON_FLOOR = "onfloor"                 # the wanted pack is on the floor bar already
_AVAILABLE_NOTE = (1400, 40, 360, 110)   # "This Theme Pack is already available."
_CARD_BAND = (161, 630, 1632, 140)       # the SIFT band across the five cards
_SEARCH_TAB = (1100, 150, 360, 95)       # the window's NORMAL or HARD tab
_SEARCH_OPEN_WAIT = 3.0
_SEARCH_TAB_WAIT = 1.5
# Pack Search only arms the search: the red refresh logo it puts above the
# packs is what opens the window.
_SEARCH_ARM_SETTLE = 0.3
_SEARCH_LOGO_WAIT = 3.0
_SEARCH_DIALOG = (960, 440, 360, 400)    # its starlight prompt drops in here
_SEARCH_DIALOG_WAIT = 1.5
# A card in the window is told by its lower part, art and name. What is above
# can be covered: by the red label of a pack that is on offer already, or by
# the window's edge. That part shows for 368 px of the list's way.
_CARD_SIZE = (157, 296)
_CARD_PART = (8, 104, 141, 184)          # x, y, w, h in the card
_CARD_GATE = 0.87                        # a wrong place gets 0.85, a card 0.98
_CARD_LEAD = 0.03                        # over every other pack's art
# The window lists its cards in rows of five, 320 px apart, and one wheel
# notch moves the list 32 px. Half a row at a time, a turn the game makes
# twice still leaves no card out.
_LIST_SHOT = (860, 300, 910, 490)
_LIST_STEP = 5                           # notches
_LIST_LOOKS = 60                         # at most, each way
_LIST_REACH = 360
_LIST_PATIENCE = 0.5
# The card under the pointer turns orange, and half of the arts are past
# telling then. So it rests between two columns, on the way back between two
# others, and goes on a card only when the wheel does nothing there.
_LIST_SPOTS = {-1: ((1230, 582), (1318, 582), (1318, 642)),
               1: ((1582, 582), (1670, 582), (1670, 642))}
_DIFF = {True: "HARD", False: "NORMAL"}
# The floor screen's Normal/Hard switch, top right: its label reads on the
# left for NORMAL and on the right for HARD.
_PILL = (1230, 28, 265, 84)
_PILL_POINT = (1349, 64)
_PILL_TRIES = 3
_PILL_SETTLE = 0.8


def _wait_cards_still(timeout: float = 4.0, tick: float = 0.25) -> bool:
    """Wait until the pack cards stop moving: two reads of the card band a
    tick apart that agree. True when they did, False at the timeout."""
    deadline = time.time() + timeout
    last = None
    while True:
        try:
            band = cv2.cvtColor(screenshot(region=_CARD_BAND), cv2.COLOR_BGR2GRAY)
        except Exception as exc:
            logging.debug("Pack: card band read failed: %s", exc)
            return False
        if (last is not None and last.shape == band.shape
                and float(cv2.absdiff(last, band).mean()) < 1.5):
            return True
        if time.time() >= deadline:
            return False
        last = band
        time.sleep(tick)


def _cancel_search() -> bool:
    """Close the Pack Search window; True when the floor screen is back.
    With the floor screen showing there is no window to close, and the
    spot of its Cancel button is a gift under a pack there."""
    if _floor_screen_back(0.0):
        return True
    ops.click_at(_SAIKAI_PACK_CANCEL)
    if _floor_screen_back(2.0):
        return True
    ops.press("esc")
    return _floor_screen_back(2.0)


def _search_tab(timeout: float = 0.0) -> Optional[bool]:
    """The difficulty the open search window lists, by its tab: True for
    HARD, False for NORMAL, None when no tab is read within `timeout`."""
    deadline = time.time() + timeout
    while True:
        for name, hard in (("hardpackUI", True), ("normalpackUI", False)):
            if name in PTH and ops.find(name, region=_SEARCH_TAB) is not None:
                return hard
        if time.time() >= deadline:
            return None
        time.sleep(0.2)


def _tab_scores() -> str:
    """How close each tab template comes in the tab's spot, for the log."""
    parts = []
    for name in ("hardpackUI", "normalpackUI"):
        hit = (ops.find(name, region=_SEARCH_TAB, conf=0.0)
               if name in PTH else None)
        score = getattr(hit, "confidence", None)
        parts.append("%s %s" % (name, "n/a" if score is None else "%.2f" % score))
    return ", ".join(parts)


def _search_window_open(timeout: float = 0.0) -> bool:
    """The Pack Search window is up: its Confirm button or its tab shows."""
    deadline = time.time() + timeout
    while True:
        if ("packconfirm" in PTH
                and ops.find("packconfirm", region=(0, 0, 1920, 1080),
                             mode="gray") is not None):
            return True
        if _search_tab() is not None:
            return True
        if time.time() >= deadline:
            return False
        time.sleep(0.2)


def _refresh_logo(wait: float = 0.0) -> bool:
    """Click the red refresh logo above the packs; False when none shows."""
    return tap_center("packrefresh", tsize=(24, 24), wait=wait)


def _open_search_window(tag) -> bool:
    """Open the Pack Search window and see it open: the Pack Search
    button, then the refresh logo that click puts above the packs. The
    button alone opens nothing.

    The button is a switch, so a logo already showing is clicked without
    it. A try that leaves the floor screen up is made once more. A screen
    that is neither the floor nor a window the bot knows is searched as it
    is."""
    for attempt in (1, 2):
        logo = _refresh_logo()
        if not logo:
            # tap_center uses a tight jitter so the click can't slide off a
            # small button onto the surrounding chrome.
            if not tap_center("packsearch", tsize=(60, 24),
                              wait=5 if attempt == 1 else 2):
                logging.error("%s: Pack Search button not located on screen.", tag)
                dump_template_diag("packsearch", "packsearch")
                return False
            time.sleep(_SEARCH_ARM_SETTLE)
            deadline = time.time() + _SEARCH_LOGO_WAIT
            while True:
                logo = _refresh_logo()
                if logo or _search_window_open() or time.time() >= deadline:
                    break
                time.sleep(0.2)
        if _search_window_open(_SEARCH_OPEN_WAIT if logo else 0.0):
            return True
        if not _floor_screen_back(0.0):
            logging.warning("%s: after Pack Search neither its window nor the "
                            "floor screen is recognised; searching the screen "
                            "as it is.", tag)
            dump_template_diag("packsearch_unknown", "packconfirm", "PackChoice")
            return True
        if attempt == 1:
            logging.info("%s: the Pack Search window did not open (%s); "
                         "trying once more.", tag,
                         "its refresh logo was clicked" if logo
                         else "no refresh logo showed")
    logging.warning("%s: the Pack Search window did not open; nothing is "
                    "searched.", tag)
    dump_template_diag("packsearch_closed", "packsearch", "packrefresh",
                       "packconfirm")
    return False


def _red_letters(shot):
    """The dark red of the Unselectable label, as a mask."""
    blue, green, red = cv2.split(shot)
    mask = ((red > 70) & (green < 45) & (blue < 45)).astype(np.uint8) * 255
    return cv2.GaussianBlur(mask, (3, 3), 0)


def _marked_unselectable(hit) -> bool:
    """The grid card at `hit` wears the red Unselectable label: the floor
    bar already offers that pack. The label is told by the shape of its
    letters; what shows around them is another card's art every time."""
    if "unselectable" not in PTH:
        return False
    cx, cy = hit.center
    label = _red_letters(cv2.imread(PTH["unselectable"]))
    return _fit(_red_letters(_at_1080p((cx - 110, cy - 125, 220, 70))), label) >= 0.90


def _already_available() -> bool:
    """The game's note that the clicked pack is already on the floor bar."""
    return ("packavailable" in PTH
            and ops.find("packavailable", region=_AVAILABLE_NOTE,
                         mode="gray") is not None)


def _floor_screen_back(timeout: float = _SEARCH_CLOSE_WAIT) -> bool:
    deadline = time.time() + timeout
    while True:
        if ops.find("PackChoice"):
            return True
        if time.time() >= deadline:
            return False
        time.sleep(0.05)


def _at_1080p(region):
    """A picture of `region` at its 1080p size, whatever the window's is."""
    shot, size = screenshot(region=region), (int(region[2]), int(region[3]))
    if shot.shape[1::-1] != size:
        shot = cv2.resize(shot, size, interpolation=cv2.INTER_CUBIC)
    return shot


def _fit(picture, part) -> float:
    """The best match of `part` in `picture`, on the finder's 0 to 1 scale."""
    fits = cv2.matchTemplate(picture, part, cv2.TM_CCOEFF_NORMED)
    return (float(cv2.minMaxLoc(fits)[1]) + 1) / 2


@lru_cache(maxsize=None)
def _card_part(stem):
    x, y, w, h = _CARD_PART
    return cv2.imread(PTH[stem], cv2.IMREAD_GRAYSCALE)[y:y + h, x:x + w]


def _search_cards(stem) -> list:
    """The cards in the search window that show `stem`'s art, as matches of
    the whole card, the best one first."""
    dx, dy, w, h = _CARD_PART
    seen, cards = [], []
    for part in ops.find_all(_card_part(stem), region=_SAIKAI_PACK_GRID,
                             conf=_CARD_GATE, mode="gray"):
        if any(abs(part.x - s.x) < w and abs(part.y - s.y) < h for s in seen):
            continue
        seen.append(part)
        card = replace(part, x=part.x - dx, y=part.y - dy,
                       w=_CARD_SIZE[0], h=_CARD_SIZE[1])
        other = _closer_card(card, stem)
        if other is None:
            cards.append(card)
        else:
            logging.debug("PackSearch: a card like %s is %s.",
                          stem[3:], other[3:])
    return cards


def _find_search_card(stem, key):
    if key in _SECTION_BASE:
        return _find_section_card(stem, key)
    return next(iter(_search_cards(stem)), None)


def _closer_card(hit, stem) -> Optional[str]:
    """The pack whose art fits the card at `hit` better than `stem`'s does,
    or nearly as well, else None. A dozen arts are alike enough to pass for
    each other, so a match alone does not make it the wanted card."""
    dx, dy, w, h = _CARD_PART
    try:
        crop = cv2.cvtColor(_at_1080p((hit.x + dx - 6, hit.y + dy - 6,
                                       w + 12, h + 12)), cv2.COLOR_BGR2GRAY)
        fits = {name: _fit(crop, _card_part(name)) for name in PTH
                if name.startswith("ps_")
                and name not in _PS_SECTION_DIGIT.values()}
    except (cv2.error, ValueError) as exc:
        logging.debug("PackSearch: comparing the card failed: %s", exc)
        return None
    own = fits.pop(stem, None)
    if own is None or not fits:
        return None
    best = max(fits, key=fits.get)
    return best if fits[best] > own - _CARD_LEAD else None


def _list_shot():
    return cv2.cvtColor(screenshot(region=_LIST_SHOT), cv2.COLOR_BGR2GRAY)


def _list_still(timeout: float = 1.5):
    """The search list's picture once it has stopped moving."""
    deadline = time.time() + timeout
    last = _list_shot()
    while True:
        time.sleep(0.06)
        shot = _list_shot()
        if (float(cv2.absdiff(last, shot).mean()) < 1.0
                or time.time() >= deadline):
            return shot
        last = shot


def _list_way(before, after) -> Optional[int]:
    """How far the search list went between two pictures of it, in pixels:
    0 when it stayed, None when the two have nothing in common."""
    if float(cv2.absdiff(before, after).mean()) < 1.0:
        return 0
    tall, wide = before.shape
    cut = tall // 4
    fit, way = 0.80, None
    for top in (tall - cut, 0):
        _, score, _, (_x, y) = cv2.minMaxLoc(cv2.matchTemplate(
            after, before[top:top + cut], cv2.TM_CCOEFF_NORMED))
        if score > fit:
            fit, way = score, abs(y - top)
    return None if way is None else round(way * _LIST_SHOT[2] / wide)


def _scroll_list(notches: int, spots: list, before):
    """Turn the wheel over the search list: (its picture, how far it went).
    A list that stays is given a moment and then a turn at the next of
    `spots`, so a slow frame or a missed turn does not pass for the end of
    the list. The spot that worked is the first one next time."""
    after = before
    for spot in tuple(spots):
        ops.scroll(notches, *spot)
        deadline = time.time() + _LIST_PATIENCE
        while True:
            after = _list_still()
            way = _list_way(before, after)
            if way != 0:
                spots.remove(spot)
                spots.insert(0, spot)
                return after, way
            if time.time() >= deadline:
                break
    return after, 0


def _settled_card(stem, key, hit, spot):
    """The card found at `hit` once it was seen twice in one place with its
    top in view, or None: a click must not land beside it, and the red label
    is on its top."""
    for _ in range(4):
        cut_off = hit.y < _SAIKAI_PACK_GRID[1]
        if cut_off:
            ops.scroll(4, *spot)
            _list_still()
        else:
            time.sleep(0.05)
        again = _find_search_card(stem, key)
        if again is None:
            return None
        if (not cut_off and abs(again.x - hit.x) <= 2
                and abs(again.y - hit.y) <= 2):
            return again
        hit = again
    return None


def _hunt_search_list(candidates, tag):
    """Look through the whole search list for one of `candidates`: down to
    its end, then back up. Returns (stem, key, hit) or None."""
    shot = _list_still()
    looks, step, fit, ways = 0, _LIST_STEP, 0.0, []
    for direction, spots in _LIST_SPOTS.items():
        spots = list(spots)
        ways.append(0)
        for _ in range(_LIST_LOOKS):
            looks += 1
            for stem, key in candidates:
                near = ops.find(_card_part(stem), region=_SAIKAI_PACK_GRID,
                                conf=0.0, mode="gray")
                fit = max(fit, near.confidence if near else 0.0)
                hit = (_find_search_card(stem, key)
                       if near and near.confidence >= _CARD_GATE else None)
                hit = hit and _settled_card(stem, key, hit, spots[0])
                if hit is not None:
                    logging.info("%s: %s found on look %d of the list, %d px "
                                 "on its way (fit %.2f).", tag, key, looks,
                                 ways[-1], hit.confidence)
                    return stem, key, hit
            shot, way = _scroll_list(direction * step, spots, shot)
            if way == 0:
                break
            ways[-1] += way or 0
            if way is None or way > _LIST_REACH:
                step = max(1, step // 2)
                logging.info("%s: the list went %s on one turn of the wheel; "
                             "taking %d notch(es) a turn.", tag,
                             "too far to tell" if way is None
                             else "%d px" % way, step)
    logging.warning("%s: %d looks at the list, %s px; the best fit was %.2f.",
                    tag, looks, " and back ".join(map(str, ways)), fit)
    return None


def _confirm_search_card(hit):
    ops.click_at(hit.center, tsize=(48, 70))
    time.sleep(0.4)
    if not tap_center("packconfirm", tsize=(60, 22), wait=2):
        ops.click_at(_SAIKAI_PACK_CONFIRM)
    # The starlight prompt drops in and takes Enter once it hangs still.
    def asked():
        return ops.find("ConfirmInvert", region=_SEARCH_DIALOG) is not None

    deadline = time.time() + _SEARCH_DIALOG_WAIT
    while not asked():
        if _already_available():
            return
        if time.time() >= deadline:
            ops.press("enter")              # not recognised: answered blind
            return
        time.sleep(0.05)
    if not wait_while_condition(asked, lambda: ops.press("enter"),
                                interval=0.35, timer=2.5):
        ops.press("enter")


def _secure_search_pick(stem, key, hit, tag):
    """Select the card at `hit`, confirm, and make sure the window closed.
    True: the floor screen is back. _ON_FLOOR: the game said the pack is on
    the floor bar already, so the window was cancelled to take it there.
    False: the pick would not go through and the window was cancelled.
    None: neither the floor nor the window could be recognised (the caller
    carries on as before)."""
    _confirm_search_card(hit)
    if _already_available():
        logging.info("%s: the game says %s is already available on the floor "
                     "bar; cancelling Pack Search to take it there.", tag, key)
        _cancel_search()
        return _ON_FLOOR
    if _floor_screen_back():
        return True
    # A second prompt can come up after the Enter above was already sent.
    ops.press("enter")
    if _floor_screen_back(2.0):
        return True

    window_open = False
    for attempt in range(2, _SEARCH_CONFIRM_TRIES + 1):
        ops.move_to(_LIST_SPOTS[-1][0])
        time.sleep(0.25)
        hit = _find_search_card(stem, key)
        if hit is None:
            break
        window_open = True
        logging.warning("%s: Pack Search still open after confirming %s - "
                        "selecting it again (attempt %d of %d).",
                        tag, key, attempt, _SEARCH_CONFIRM_TRIES)
        _confirm_search_card(hit)
        if _floor_screen_back():
            return True

    if not window_open and "packconfirm" in PTH:
        window_open = ops.find("packconfirm", region=(0, 0, 1920, 1080),
                               mode="gray") is not None
    dump_template_diag("packsearch_open", "PackChoice", "packconfirm")
    if not window_open:
        logging.warning("%s: the floor screen did not come back after "
                        "confirming %s, and the search window is not "
                        "recognised either.", tag, key)
        return None

    logging.warning("%s: %s could not be confirmed - cancelling Pack Search.",
                    tag, key)
    _cancel_search()
    return False


def _pack_search_window(level, candidates, tag):
    """Open Pack Search and hunt `candidates` [(template_stem, pack_key)]
    in the grid; click + confirm + enter the first hit. Returns the
    secured pack_key, or None. Shared by the SAIKAI script and the
    user-configured pack-search fallback."""
    if not candidates:
        return None
    if "packsearch" not in PTH:
        logging.warning(
            "%s: packsearch.png missing; add it to "
            "ImageAssets/UI/saikai/ and relaunch.", tag,
        )
        return None

    logging.info(
        "%s: opening Pack Search on floor %d (want one of %s)",
        tag, level, [key for _stem, key in candidates],
    )

    # 1. Open Pack Search (its button, then its refresh logo) and see it open.
    if not _open_search_window(tag):
        return None

    # 2. The window's tab names the difficulty it lists. The other one
    #    means the floor's switch is wrong: close, set it, open again.
    want_hard = bool(state.HARD)
    tab = _search_tab(_SEARCH_TAB_WAIT)
    if tab is not None and tab != want_hard:
        logging.warning("%s: the search window lists %s packs on a %s "
                        "floor; setting the floor's difficulty and opening "
                        "it again.", tag, _DIFF[tab], _DIFF[want_hard])
        _cancel_search()
        _set_difficulty(want_hard)
        if not _open_search_window(tag):
            return None
        tab = _search_tab(_SEARCH_TAB_WAIT)
        if tab is not None and tab != want_hard:
            logging.warning("%s: it still lists %s packs; no search on "
                            "floor %d.", tag, _DIFF[tab], level)
            _cancel_search()
            return None
    if tab is None:
        logging.warning("%s: the search window's difficulty tab was not "
                        "read (%s); searching it as it is.", tag, _tab_scores())

    # 3. Hunt for a wanted pack through the whole list.
    found = _hunt_search_list(candidates, tag)
    if found is None:
        logging.error(
            "%s: no wanted pack for floor %d in the whole Pack Search list. "
            "Cancelling out.", tag, level,
        )
        dump_template_diag("packsearch_missing",
                           *[stem for stem, _key in candidates])
        _cancel_search()
        return None
    stem, key, hit = found
    if _marked_unselectable(hit):
        logging.info("%s: %s is marked Unselectable in Pack Search: the "
                     "floor bar already offers it. Cancelling the "
                     "window to take it there.", tag, key)
        _cancel_search()
        return key
    closed = _secure_search_pick(stem, key, hit, tag)
    if closed is False:
        return None
    if closed is True:
        logging.info("%s: secured %s via Pack Search.", tag, key)
    return key


def _configured_search_candidates(level):
    """[(template_stem, pack_key)] for the user's configured Pack Search
    pick on this floor (one pack per floor), if it belongs to the current
    difficulty's pool."""
    name = (getattr(state, "PACK_SEARCH_FLOORS", None) or {}).get(level)
    run = hollow_run()
    if run:
        name = run.pack_for(level, name)
    if not name or name not in PACK_SEARCH_KEYS:
        return []
    key = PACK_SEARCH_KEYS[name]
    pool = HARD_FLOORS[format_lvl(level)] if state.HARD else FLOORS[format_lvl(level)]
    if not _in_pool(key, pool):
        return []
    stem = _ps_stem(name, key)
    return [(stem, key)] if stem else []


def _ps_stem(name: str, key: str):
    """Pack Search card template for a configured pick. Sections share the
    base's card art (they differ only by the printed section number), so they
    borrow its template and are separated later by the digit."""
    own = "ps_" + name
    if own in PTH:
        return own
    base = _SECTION_BASE.get(key)
    if base:
        for base_name, base_key in PACK_SEARCH_KEYS.items():
            if base_key == base and ("ps_" + base_name) in PTH:
                return "ps_" + base_name
    return None


def _configured_pack_search(level: int) -> bool:
    """User-configured fallback: hunt the Packs-tab picks via Pack Search.
    On success the secured pack is pushed to the front of this floor's
    priority so the follow-up non-strict evaluate lands on it."""
    key = _pack_search_window(
        level, _configured_search_candidates(level), "PackSearch")
    if key is None:
        return False
    pick_list = state.PICK.setdefault(f"floor{level}", [])
    if key in pick_list:
        pick_list.remove(key)
    pick_list.insert(0, key)
    return True


# ------------------------------------------------- the difficulty switch

def _difficulty_shown() -> Optional[bool]:
    """What the floor screen's Normal/Hard switch reads: True for HARD,
    False for NORMAL, None when it reads as neither or as both."""
    hard = "pillHard" in PTH and ops.find("pillHard", region=_PILL) is not None
    normal = ("pillNormal" in PTH
              and ops.find("pillNormal", region=_PILL) is not None)
    return None if hard == normal else hard


def _set_difficulty(want_hard: bool) -> bool:
    """Put the floor screen's Normal/Hard switch where the run wants it.
    True when it was clicked, which deals new cards. The switch is read
    before and after each click, so a click the game took twice, or not at
    all, is made again. When the switch cannot be read the HARD banner under
    the title decides, with one click."""
    for attempt in range(_PILL_TRIES):
        shown = _difficulty_shown()
        if shown is None:
            if bool(ops.find("hardDifficulty")) != want_hard:
                ops.click_at(_PILL_POINT)
                return True
            return attempt > 0
        if shown == want_hard:
            return attempt > 0
        logging.info("Pack: the floor is set to %s; switching it to %s.",
                     _DIFF[shown], _DIFF[want_hard])
        ops.click_at(_PILL_POINT)
        wait_while_condition(lambda: _difficulty_shown() != want_hard,
                             interval=0.05, timer=_PILL_SETTLE)
    logging.warning("Pack: the difficulty switch still does not read %s.",
                    _DIFF[want_hard])
    return True


# ---------------------------------------------------- main entry point

def _pull_card(region) -> bool:
    """Drag the card in `region` down into the centre lane. A pull the game
    missed is made again. True when the floor screen went."""
    x_min, y_min, w, h = region
    for i, timer in enumerate(_PULL_WAITS):
        if i:
            logging.info("Pack: the pull did not take; pulling again.")
        x = x_min + w // 2 + random.randint(-40, 40)
        y = y_min + h // 2 + random.randint(-175, 175)
        ops.move_to((x, y))
        ops.drag_to((x, y + 300), duration=0.31)
        if wait_while_condition(
                lambda: ops.find("PackChoice") or ops.find("connecting"),
                interval=0.1, timer=timer):
            return True
    return False


def pack() -> bool:
    """Pick a pack on the current floor. Returns True if a pack was
    selected (we landed on the pack-pull screen), False if there was no
    pack-pick to do this loop tick (e.g. we're on a fight or event node).
    """
    if not ops.find("PackChoice"):
        return False

    state.LVL = 6 if state.PAST_FLOOR_5 else _read_floor_number(state.LVL)
    state.FORFEIT_MAP_TRIES = 0
    if forfeit_due(state.LVL):
        _cards_in_or_still()
        if (state.PAST_FLOOR_5 or _floor_certain(state.LVL)) and forfeit_on_pack_screen():
            return True
    _maybe_switch_difficulty(state.LVL)
    stuck = state.PACK_STUCK
    if stuck["level"] != state.LVL:
        stuck.update(level=state.LVL, fails=0)

    if state.LVL in _LONG_TRANSITION_LEVELS:
        # F5 -> F6 / F10 -> F11 plays a longer transition animation; if
        # we read the floor digits too eagerly the banner is mid-flip
        # and the count comes back wrong.
        time.sleep(_LONG_TRANSITION_DELAY)

    # Up to F5 the pack screen has a Normal/Hard switch: it is put where
    # the run's difficulty for this floor wants it.
    dealt_again = state.LVL <= 5 and _set_difficulty(bool(state.HARD))

    # Per-run tally for the dungeon_end recap. Bumped once per
    # pack-choice screen, not per detection, so a re-probe on the same
    # floor doesn't double-count.
    state.RUN_FLOORS_ENTERED = int(
        getattr(state, "RUN_FLOORS_ENTERED", 0) or 0) + 1
    logging.info("Floor %d (run floor-count now %d, %s difficulty)",
                 state.LVL, state.RUN_FLOORS_ENTERED,
                 "HARD" if state.HARD else "NORMAL")

    # Park the cursor over the floor bar: a card under it turns orange.
    ops.move_to(_FLOOR_BAR_POINT, tsize=_FLOOR_BAR_SIZE)
    if dealt_again:
        # The switch dealt new cards and the arrows cannot tell the hands
        # apart: the new ones hang in their slots within a second.
        time.sleep(0.7)

    card_count = 5
    box = _cards_in()
    if box is not None:
        card_count = _card_count(box)
    else:
        _wait_cards_still()

    offset = (5 - card_count) * 161
    regions = [
        (182 + offset + 322 * i, 280, 291, 624)
        for i in range(card_count)
    ]
    refresh_budget = 1 + state.BUFF[2] + int(state.BUFF[2] > 0)
    # "Pack refreshes" (General tab) caps the grace-derived budget; the
    # default 7 sits above any derivable value, so untouched configs keep
    # the historical behaviour.
    refresh_budget = min(refresh_budget,
                         int(getattr(state, "PACK_REFRESHES", 7)))

    logging.info("%d packs", card_count)

    # User-configured Pack Search fallback (Floor Packs/Market tab). SAIKAI honours it
    # like ordinary runs - the script's priorities still steer the pick and
    # the refresh hunt, but the search window opens only when the user
    # configured this floor.
    _cands = _configured_search_candidates(state.LVL)
    if stuck["fails"]:
        # The last pick on this floor did not take: no second round of
        # refreshes and searching, only the pick.
        logging.warning("Pack: the floor screen stayed up after the last "
                        "pick (%d in a row); picking again as it is.",
                        stuck["fails"])
        _cands = []
        refresh_budget = 0
    if state.FORFEIT_MAP_TRIES:
        _cands = []             # the floor is only entered to be given up
        refresh_budget = 0
    custom_search = bool(_cands)
    strict = custom_search
    # The configured pack itself: while hunting it (refreshes + the search
    # window) it is the ONLY acceptable pick on this floor.
    want = _cands[0][1] if _cands else None
    # THRILLVADE takes any pack its sheet names for the floor.
    only = None if state.RUN_SCRIPT == "thrill" else want
    if want:
        logging.info("PackSearch: floor %d wants %s - refreshing for it, "
                     "then Pack Search.", state.LVL, want)

    do_search = bool(getattr(state, "PACK_SEARCH", True))

    slot: Optional[int] = None
    if not do_search:
        # Pack search off: one non-refreshing pass. Lands on a configured
        # priority pack if it is on offer, else a ban-filtered fallback;
        # never refreshes. The configured Pack Search fallback still
        # applies: a strict pass first, then the search window on a miss.
        slot = _evaluate_packs(state.LVL, regions, 0, 0, strict=custom_search,
                               only=only)
    else:
        skip = 0
        while True:
            slot = _evaluate_packs(state.LVL, regions, skip, refresh_budget,
                                  strict=strict, only=only)
            if slot is not None or skip >= refresh_budget:
                break
            if _refresh_cards(regions):
                skip += 1
                continue
            logging.info("Pack: the cards stayed after the refresh click; no "
                         "refresh is left on this floor.")
            if strict:
                break
            skip = refresh_budget

    # The configured pack didn't appear: open Pack Search, then evaluate
    # again so the pick lands on the now-secured pack; a failed search
    # degrades to a normal pick.
    if slot is None and custom_search:
        searched = _configured_pack_search(state.LVL)
        ops.move_to(_FLOOR_BAR_POINT, tsize=_FLOOR_BAR_SIZE)
        _cards_in_or_still()
        slot = _pick_after_search(state.LVL, regions, want, searched)

    if (_pull_card(regions[slot]) if slot is not None else
            wait_while_condition(lambda: ops.find("PackChoice"), interval=0.1)):
        stuck.update(level=None, fails=0)
    else:
        stuck["fails"] += 1
        logging.warning("Pack: the floor screen is still up after the pick "
                        "(%d in a row).", stuck["fails"])
        if stuck["fails"] == 2:
            dump_template_diag("pack_pick_stuck", "PackChoice")
    if state.LVL != 1:
        state.MOVE_ANIMATION = True
    else:
        time.sleep(0.5)
    return True


__all__ = ["pack"]
