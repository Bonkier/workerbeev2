# SPDX-License-Identifier: GPL-3.0-or-later
"""Seasonal dress for the UI.

Halloween runs for the whole of October: WorkerBee becomes EvilBee, the bee
grows bat wings, the palette goes darker and red, page titles turn EVIL and
the loading screen gets a graveyard.

JollyBee runs from 1 to 26 December: page titles turn Jolly, its letters
candy red and white in turn, snow falls behind the pages and builds up along
the window's edges (snow.py), the bee wears a santa hat and carries a candy
cane, the background turns to a winter night and the loading screen is
snowed in. It can be switched off in Settings; the switch is kept, per
season, in the ui section.

Only names shown as TITLES change (the brand, page and nav titles, the run
names); the names of individual settings and of EGO gifts are left alone.

The season comes from the date, so when it ends the app is itself again.
WORKERBEE_SEASON=halloween or jollybee forces a season on outside its dates
(for looking at it), and WORKERBEE_SEASON=off forces it off."""

import datetime
import html
import os
import re

HALLOWEEN = "halloween"
JOLLYBEE = "jollybee"
# Each season's first and last day, as (month, day).
_DATES = ((HALLOWEEN, (10, 1), (10, 31)),
          (JOLLYBEE, (12, 1), (12, 26)))

# The two fixed colours of the season. The accent swaps to RED; BONE is the
# white the "Bee" half of the wordmark keeps.
RED = "#e01e2f"
BONE = "#f2f2f4"
BACKGROUND = "#050406"

# December: candy-cane red and snow white for the wordmark, the cane and the
# snow, over a winter night. The accent is left as the user set it.
CANDY = "#e8323f"
SNOW = "#f4f7fb"
WINTER = "#0a1020"

_forced = None      # tests / previews: a season, "off", or None for the date
_switches = None    # {season: on}, read from the ui section when first needed


def force(value):
    """Pin the season regardless of date (None returns to the calendar).
    Pinning also sets the saved switches aside, so a test or a preview never
    depends on the settings file."""
    global _forced, _switches
    _forced = value
    _switches = {}


def season() -> str:
    """The season on the calendar (or forced), switched on or not."""
    if _forced is not None:
        return "" if _forced == "off" else str(_forced)
    env = os.environ.get("WORKERBEE_SEASON", "").strip().lower()
    if env in ("off", "none"):
        return ""
    if env in (HALLOWEEN, JOLLYBEE):
        return env
    today = datetime.date.today()
    for key, first, last in _DATES:
        if first <= (today.month, today.day) <= last:
            return key
    return ""


def _saved() -> dict:
    global _switches
    if _switches is None:
        try:
            from .settings import load_settings
            saved = (load_settings().get("ui") or {}).get("seasons")
            _switches = dict(saved) if isinstance(saved, dict) else {}
        except Exception:
            _switches = {}
    return _switches


def enabled(key: str = "") -> bool:
    """Whether a season (by default the current one) is switched on."""
    return bool(_saved().get(key or season(), True))


def set_enabled(on: bool, key: str = "") -> None:
    """Switch a season (by default the current one) on or off, and keep it."""
    key = key or season()
    if not key:
        return
    _saved()[key] = bool(on)
    try:
        from .settings import load_settings, save_settings
        ui = dict(load_settings().get("ui") or {})
        seasons = ui.get("seasons")
        seasons = dict(seasons) if isinstance(seasons, dict) else {}
        seasons[key] = bool(on)
        ui["seasons"] = seasons
        save_settings({"ui": ui})
    except Exception:
        pass


def active() -> str:
    """The season in effect: the calendar's, unless it is switched off."""
    key = season()
    return key if key and enabled(key) else ""


def is_halloween() -> bool:
    return active() == HALLOWEEN


def is_jollybee() -> bool:
    return active() == JOLLYBEE


def brand() -> tuple:
    """The wordmark as (first half, second half)."""
    return {HALLOWEEN: ("Evil", "Bee"),
            JOLLYBEE: ("Jolly", "Bee")}.get(active(), ("Worker", "Bee"))


def brand_name() -> str:
    return "".join(brand())


# Longest names first, so "Statistics" is not half-matched as "Stats".
_EVIL = (
    ("Mirror Dungeon", "EVIL Dungeon"),
    ("Luxcavation", "EVILuxcavation"),
    ("Statistics", "EVIL Statistics"),
    ("Dashboard", "EVIL Dashboard"),
    ("Scheduler", "EVIL Scheduler"),
    ("Stats", "EVIL Statistics"),
    ("Logs", "EVIL Logs"),
)
_JOLLY = (
    ("Mirror Dungeon", "Jolly Dungeon"),
    ("Luxcavation", "Jolluxcavation"),
    ("Statistics", "Jolly Statistics"),
    ("Scheduler", "Jolly Scheduler"),
    ("Stats", "Jolly Statistics"),
    ("Ready to grind", "Ready to jolly"),
)
_NAMES = {HALLOWEEN: _EVIL, JOLLYBEE: _JOLLY}


def title(text):
    """A title in its seasonal form: "Mirror Dungeon" -> "EVIL Dungeon" or
    "Jolly Dungeon", "Start Mirror Dungeon" -> "Start EVIL Dungeon". Text
    with none of the renamed words in it, and everything out of season, is
    returned unchanged. An all-caps title stays all caps."""
    if not text:
        return text
    out = str(text)
    for name, shown in _NAMES.get(active(), ()):
        match = re.search(r"\b%s\b" % re.escape(name), out, re.IGNORECASE)
        if match is None:
            continue
        swap = shown.upper() if match.group(0).isupper() else shown
        return out[:match.start()] + swap + out[match.end():]
    return out


def plain(text):
    """title() undone: "Start EVIL Dungeon" -> "Start Mirror Dungeon". The
    search bar uses it so a feature is found under its everyday name too."""
    if not text:
        return text
    out = str(text)
    for name, shown in _NAMES.get(active(), ()):
        match = re.search(re.escape(shown), out, re.IGNORECASE)
        if match is None:
            continue
        swap = name.upper() if match.group(0).isupper() else name
        return out[:match.start()] + swap + out[match.end():]
    return out


def letters(text) -> dict:
    """{position: colour} for the "Jolly" in a title, candy red and snow
    white in turn ("Jolluxcavation" has four letters of it). Empty for any
    other text and outside December."""
    if not text or not is_jollybee():
        return {}
    out = {}
    for word in re.finditer(r"joll(?:y|(?=uxcavation))", str(text),
                            re.IGNORECASE):
        for i in range(word.start(), word.end()):
            out[i] = SNOW if (i - word.start()) % 2 else CANDY
    return out


def markup(text) -> str:
    """A title as rich text with those letters coloured, for a QLabel. ""
    when there are none."""
    marks = letters(text)
    if not marks:
        return ""
    return "".join(
        "<span style='color:%s'>%s</span>" % (marks[i], ch) if i in marks
        else html.escape(ch) for i, ch in enumerate(str(text)))


# Shown in place of the bee facts on the loading screen. Each is true, and
# short enough for the subtitle slot (about 32 characters).
SPOOKY_TIPS = (
    "Vulture bees feed on dead flesh",
    "Zombie flies hijack bee brains",
    "Intruders are entombed in wax",
    "Undertaker bees haul out corpses",
    "Honey once embalmed the dead",
    "Queens are born killing rivals",
    "Hornets behead bees one by one",
    "Bees cook hornets alive",
    "Mad honey brings hallucinations",
    "A torn-out sting keeps pumping",
    "Drones are thrown out to die",
    "Robber bees loot dying hives",
    "Death's-head moths raid hives",
    "New queens pipe a war cry",
    "Starving hives eat their young",
    "The hive never sleeps",
)

# December's lines: how a hive gets through the winter. As true and as short
# as the spooky ones.
JOLLY_TIPS = (
    "Bees huddle in a winter cluster",
    "Bees shiver their muscles for heat",
    "Bees take turns at the cold edge",
    "The queen rests in the warm core",
    "The cluster tightens in the cold",
    "Honey is the hive's winter fuel",
    "Winter bees live for months",
    "Summer bees live about six weeks",
    "Winter bees store extra body fat",
    "Drones are evicted before winter",
    "Snow on a hive keeps it insulated",
    "Laying restarts after midwinter",
    "Bees wait for warm days to fly",
)


def tips(default):
    """The loading screen's lines for the season in effect."""
    return {HALLOWEEN: SPOOKY_TIPS, JOLLYBEE: JOLLY_TIPS}.get(active(),
                                                             default)
