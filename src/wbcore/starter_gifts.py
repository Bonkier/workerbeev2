# SPDX-License-Identifier: GPL-3.0-or-later
"""The starter E.G.O gifts the archetype screen offers: three per keyword,
the one the bot takes when nothing is picked, and reading the screen: which
gifts it lists (the rows reorder in game now and then) and which are chosen."""
import logging
import time

import cv2

from .teams import TEAMS
from .utils.utils import screenshot

STARTER_GIFTS = {
    "Burn": ("Hellterfly's Dream", "Fiery Down", "Pain of Stifled Rage"),
    "Bleed": ("Wound Clerid", "Little and To-be-Naughty Plushie", "Awe"),
    "Tremor": ("Oscillating Bracelet", "Reverberation", "Sour Liquor Aroma"),
    "Rupture": ("Barbed Lasso", "Fluorescent Lamp", "Smoking Gunpowder"),
    "Sinking": ("Red Order", "Melted Spring", "Grandeur"),
    "Poise": ("Cigarette Holder", "Stone Tomb", "Old Wooden Doll"),
    "Charge": ("Employee Card", "Portable Battery Socket",
               "Patrolling Flashlight"),
    "Slash": ("Dreaming Electric Sheep", "Short Cane Sword", "Resolution"),
    "Pierce": ("Gathering Skulls", "Plume of Proof", "Torn Bandolier"),
    "Blunt": ("Today\u2019s Expression", "Pocket Flashcards", "Temporal Bridle"),
}

# The archetype screen: the chosen keyword's three gifts, one per row.
ROWS_Y = (395, 549, 703)
# Where each row shows its gift, and how large against the catalogue's art.
_CELLS = tuple((1165, y, 145, 160) for y in (318, 477, 636))
_ART_SCALE = 1.155
_ART_CONF = 0.80        # the right art reads 0.95 or more, an empty row 0.71
# A chosen row wears a gold frame: where its left and right sides run.
_FRAME_X = (1158, 1745)
_GOLD = ((10, 150, 180), (28, 255, 255))

_ART = {}


def usual_row(keyword: str) -> int:
    """The row the team table takes for a keyword when nothing is picked."""
    team = TEAMS.get(str(keyword).upper())
    return int(team["checks"][5]) if team else 0


def usual_pick(keyword: str) -> str:
    names = STARTER_GIFTS.get(keyword) or ()
    row = usual_row(keyword)
    return names[row] if row < len(names) else ""


def keyword_of(name: str) -> str:
    """The keyword whose starter list holds `name`, or ""."""
    for keyword, names in STARTER_GIFTS.items():
        if name in names:
            return keyword
    return ""


def rows_taken(row: int, star_shower=False, perfected=False) -> list:
    """The rows the archetype screen takes: the pick's, one more of the
    first two with Star Shower, a third with Perfected Possibility."""
    rows = [row]
    if star_shower:
        rows += [i for i in (0, 1) if i not in rows][:1]
    if perfected:
        rows += [i for i in (2, 0, 1) if i not in rows][:1]
    return rows


def taken(pick: str, star_shower=False, perfected=False) -> list:
    """The gifts a run that picks `pick` starts with, the pick first, going
    by the rows as this table lists them."""
    names = STARTER_GIFTS.get(keyword_of(pick)) or ()
    if pick not in names:
        return []
    return [names[i] for i in rows_taken(names.index(pick), star_shower, perfected)]


def _arts() -> dict:
    if not _ART:
        from . import gift_catalog
        for name in (n for names in STARTER_GIFTS.values() for n in names):
            info = gift_catalog.gift_info(name)
            art = cv2.imread(info["path"]) if info else None
            if art is not None:
                _ART[name] = cv2.resize(art, None, fx=_ART_SCALE, fy=_ART_SCALE)
    return _ART


def listed() -> list:
    """The gifts the screen lists, top to bottom: for each row the starter
    gift whose art fits it best, None where none does."""
    rows = []
    for cell in _CELLS:
        img = screenshot(region=cell)
        if img.shape[:2] != (cell[3], cell[2]):
            img = cv2.resize(img, cell[2:], interpolation=cv2.INTER_AREA
                             if img.shape[0] > cell[3] else cv2.INTER_CUBIC)
        conf, name = max(
            ((float(cv2.matchTemplate(img, art, cv2.TM_CCOEFF_NORMED).max()) + 1) / 2, name)
            for name, art in _arts().items())
        rows.append(name if conf >= _ART_CONF else None)
    return rows


def keyword_listed() -> str:
    """The keyword whose gifts are listed, or "" while they do not read."""
    names = [n for n in listed() if n]
    keywords = {keyword_of(n) for n in names}
    return keywords.pop() if len(names) >= 2 and len(keywords) == 1 else ""


def row_taken(row: int) -> bool:
    """Whether a row is chosen: gold down both of its sides."""
    for x in _FRAME_X:
        side = screenshot(region=(x, ROWS_Y[row] - 45, 18, 90))
        gold = cv2.inRange(cv2.cvtColor(side, cv2.COLOR_BGR2HSV), *_GOLD)
        if float(gold.mean()) < 255 * 0.2:
            return False
    return True


def find_row(name: str, tries: int = 10):
    """Which row lists `name`, by its art or by the other two gifts of its
    keyword around it. None when it is not on screen. The list is still
    drawing in when the keyword click returns, so a few looks are taken."""
    others = [n for n in STARTER_GIFTS.get(keyword_of(name), ()) if n != name]
    for _ in range(tries):
        rows = listed()
        if name in rows:
            row = rows.index(name)
        elif others and all(n in rows for n in others):
            row = next(i for i, n in enumerate(rows) if n not in others)
        else:
            time.sleep(0.15)
            continue
        logging.info("Starter gift: %s is row %d.", name, row + 1)
        return row
    return None
