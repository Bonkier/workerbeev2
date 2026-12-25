# SPDX-License-Identifier: GPL-3.0-or-later
"""The names a team can have in the game, in the groups of its Edit Team Name
window. Each has two pictures in ImageAssets/UI/teamnames, teams or lux: its
tile in the TEAMS list (_team) and the headline above the squad (_current).

A name that is too long for its tile stands there from its beginning, and only
moves while its team is the one that is set. "Mirror Dun." has the team's
number behind it, which its pictures leave out. Technology Liberation Alliance
moves in the headline, so that picture is the piece that is always in sight."""
import re
import unicodedata

GROUPS = (
    ("Type", ("Slash", "Pierce", "Blunt")),
    ("Affinity", ("Wrath", "Lust", "Sloth", "Gluttony", "Gloom", "Pride", "Envy")),
    ("Keyword", ("Burn", "Bleed", "Tremor", "Rupture", "Sinking", "Poise", "Charge")),
    ("Contents", ("Story", "Mirror Dun.", "Railway", "EXP Lux.", "Thread Lux.",
                  "Reflectrial", "Walp. Night", "Event", "Testing")),
    ("Other", ("Limbus Company", "Lobotomy Corp. HQ", "H Corp.", "N Corp.",
               "R Corp.", "T Corp.", "W Corp.", "Zwei", "Shi", "Cinq", "Liu",
               "Seven", "Devyat'", "Dieci", "Öufi", "Blade Lineage",
               "Kurokumo Clan", "Technology Liberation Alliance",
               "Wuthering Heights", "The Pequod", "Bloodfiend", "Heishou",
               "The Fingers", "The Thumb", "The Index", "The Middle",
               "The Ring", "The Pinky", "The House of Spiders", "LCE",
               "E.G.O Gear", "Ammo", "Discard", "Sisyphe", "Le Rouge",
               "Le Noir")),
)
NAMES = tuple(name for _, names in GROUPS for name in names)


def key(name: str) -> str:
    """What the pictures of a name are called: Öufi is oufi, "Walp. Night"
    walp_night."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")
