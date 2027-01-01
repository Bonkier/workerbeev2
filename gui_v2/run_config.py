# SPDX-License-Identifier: GPL-3.0-or-later
"""Maps the v2 UI's configuration into the structures the bot expects.

The bot wants:
  settings: dict with bonus/restart/altf4/enkephalin/skip/buff/card/
            wishmaking/winrate/infinity/keywordless
  teams:    int-keyed dict. Keys < 7 are Mirror Dungeon teams; keys >= 7
            are Luxcavation teams (key 7+i selects lux affinity i). Each
            entry: affinity (indices into the 10 status types), affinity_idx,
            duplicates, sinners (indices into the bot's SINNERS order),
            priority/avoid (raw pack-key lists).

Mapping rules:
  - affinity  = the team's status/damage chips (sins are labels only);
                all selected status chips are passed, first = primary.
  - sinners   = the per-team-type sinner selection from Settings, matched
                by the team's primary status; fallback = default six.
  - packs     = per-floor picks flattened and applied to every team.
"""

from copy import deepcopy
from functools import partial

# Bot status-type order (= teams.py / stats.py key order). Index into this
# is what the bot's `affinity` field stores.
_STATUS_ORDER = (
    "Burn", "Bleed", "Tremor", "Rupture", "Sinking",
    "Poise", "Charge", "Slash", "Pierce", "Blunt",
)
_STATUS_INDEX = {name: i for i, name in enumerate(_STATUS_ORDER)}

# UI sinner display name -> bot SINNERS index. Canonical in-game order:
# YISANG..SINCLAIR, OUTIS, GREGOR (Outis = 10, Gregor = 11). The Settings
# sinner grids follow this order. Map by name, never by position, so a UI
# reorder cannot drift the click target.
_SINNER_INDEX = {
    "Yi Sang": 0, "Faust": 1, "Don Quixote": 2, "Ryōshū": 3,
    "Meursault": 4, "Hong Lu": 5, "Heathcliff": 6, "Ishmael": 7,
    "Rodion": 8, "Sinclair": 9, "Outis": 10, "Gregor": 11,
}
_DEFAULT_SINNERS = [0, 1, 2, 3, 4, 5]

# Reward-card display order = the bot's canonical index order.
_CARD_ORDER = ("Cost + Gift", "Cost", "Gift", "Resource", "Starlight")
_DEFAULT_CARD = [1, 0, 2, 3, 4]

# Starting-grace order = BUFF index order.
_GRACE_ORDER = (
    "Star of the Beginning", "Cumulating Starcloud", "Interstellar Travel",
    "Star Shower", "Binary Star Shop", "Moon Star Shop",
    "Favor of the Nebula", "Starlight Guidance", "Chance Comet",
    "Perfected Possibility",
)

# What the page starts with on a fresh install: the team rotation, and how
# the shop buys (MARKET BUYING).
DEFAULT_TEAMS = (
    {"name": "Burn", "affinities": ["Burn", "Wrath"]},
    {"name": "Rupture", "affinities": ["Rupture", "Envy"]},
    {"name": "Slash", "affinities": ["Slash"]},
)
MARKET_CONTROLS = {
    "refresh_count": 2, "refresh_until_cost": False, "buy_ego_fuel": True,
    "own_keywords": True,
}

# Lux affinity order (lux.py's lux_list). Lux team key = 7 + index here.
_LUX_ORDER = (
    "Slash", "Pierce", "Blunt", "Wrath", "Lust",
    "Sloth", "Gluttony", "Gloom", "Pride", "Envy",
)


# --- SAIKAI [Ryoshu] scripted preset ---------------------------------------
# Hand-scripted Ryoshu run. As a custom-run strategy it ignores the page's
# team / difficulty / grace / pack inputs and pins the build below; the
# backend recognises it via settings["run_script"].
SAIKAI_LABEL = "SAIKAI [Ryoshu]"
SAIKAI_SCRIPT = "saikai_ryoshu"
# Graces: Star of the Beginning (0), Interstellar Travel (2), Star Shower (3).
_SAIKAI_BUFF = [1, 0, 1, 1, 0, 0, 0, 0, 0, 0]
# Sinner order (indices into the bot's SINNERS): Ryoshu, Sinclair, Hong Lu,
# Faust, Ishmael, Don Quixote, Yi Sang.
_SAIKAI_SINNERS = [3, 9, 5, 1, 7, 2, 0]

_SAIKAI_FLOOR_PACKS = {
    1: ("FlatbrokeGamblers", "Flat-broke gamblers"),
    2: ("HellsChicken", "Hell's Chicken"),
    3: ("HatredandDespair", "Hatred and Despair"),
    4: ("Line2", "Line 2"),
    5: ("Line1", "MADNESS Line 1"),
}


# --- HOLLOW scripted preset ---------------------------------------------
# Faust alone with the Hollow E.G.O. The fights, the shop and the squad
# are scripted in wbcore/hollow.py, gated by settings["run_script"].
HOLLOW_LABEL = "Hollow"
HOLLOW_SCRIPT = "hollow"
# Graces: Star of the Beginning (0), Interstellar Travel (2).
_HOLLOW_BUFF = [1, 0, 1, 0, 0, 0, 0, 0, 0, 0]
_HOLLOW_FAUST = 1
# One pack per floor, pinned to it, and hunted through Pack Search; the
# sheet's alternative for floor 3 is taken when the first is not offered.
_HOLLOW_FLOOR_PACKS = {
    1: ("FlatbrokeGamblers", "Flat-broke gamblers"),
    2: ("HellsChicken", "Hell's Chicken"),
    3: ("EmotionalSeduction", "Emotional Seduction"),
    4: ("HatredandDespair", "Hatred and Despair"),
    5: ("Line2", "Line 2"),
}
HOLLOW_SEARCH_GIFTS = ("Grand Welcome", "Sharp Needle & Thread")


# --- the MAO scripted presets --------------------------------------------
# Rupture around the three Mao Branch identities, once Hard on every floor and
# once Normal up to floor 4. The fights, the reward picks and the shop of both
# are scripted in wbcore/mao.py, gated by settings["run_script"].
MAO_LABEL = "Hard Mao"
MAO_NORMAL_LABEL = "Mao Normal"
MAO_RUNS = (MAO_NORMAL_LABEL, MAO_LABEL)
MAO_SCRIPT = "mao"
# Graces: Star of the Beginning (0), Interstellar Travel (2), Star Shower (3).
_MAO_BUFF = [1, 0, 1, 1, 0, 0, 0, 0, 0, 0]
# Hong Lu, Outis, Meursault, Ryoshu, Faust, Sinclair, Heathcliff.
_MAO_SINNERS = [5, 10, 4, 3, 1, 9, 6]
# Star Shower adds Barbed Lasso to it, which goes as fuel.
MAO_STARTER_GIFT = "Smoking Gunpowder"
_MAO_FLOOR_PACKS = {
    1: ("FlatbrokeGamblers", "Flat-broke gamblers"),
    2: ("HellsChicken", "Hell's Chicken"),
    3: ("SEA", "S.E.A."),
    4: ("HatredandDespair", "Hatred and Despair"),
    5: ("Line2", "Line 2"),
}
# Meursault first, who opens the turn with the least waiting; no Hong Lu.
_MAO_NORMAL_SINNERS = [4, 10, 3, 1, 9, 6]
_MAO_NORMAL_FLOOR_PACKS = {**_MAO_FLOOR_PACKS, 3: ("TobeCleaved", "To be Cleaved")}
# The floors whose boss the Normal run fights by damage rate.
_MAO_NORMAL_DAMAGE_FLOORS = (3, 4, 5)


# --- Bullet Hell ----------------------------------------------------------
# Faust's Hollow up to floor 2, then Yi Sang's Fell Bullet at the bosses with
# everybody else for the shot to go through. Scripted in wbcore/bullet.py,
# gated by settings["run_script"]; its graces and gifts are Hollow's.
BULLET_LABEL = "Bullet Hell"
BULLET_SCRIPT = "bullet"
BULLET_STARTER_GIFT = "Stone Tomb"
# Yi Sang opens the turn, Faust comes in last.
_BULLET_SINNERS = [0, 9, 5, 6, 8, 10, 4, 3, 2, 7, 11, 1]
_BULLET_FLOOR_PACKS = {
    1: ("FlatbrokeGamblers", "Flat-broke gamblers"),
    2: ("HellsChicken", "Hell's Chicken"),
    3: ("HatredandDespair", "Hatred and Despair"),
    4: ("Line2", "Line 2"),
    5: ("MiracleinDistrict20BokGak", "Miracle in District 20 BokGak"),
}


# --- Ideal ----------------------------------------------------------------
# Yi Sang's Fell Bullet in every fight, on Hard from floor 1, where a weak
# sinner stays weak and dies for the shot. Scripted in wbcore/ideal.py, gated
# by settings["run_script"]; packs, graces and gifts are Bullet Hell's.
IDEAL_LABEL = "Ideal"
IDEAL_SCRIPT = "ideal"
# Yi Sang opens the turn, then come those whom Pierce hits hardest: a boss
# meets the first seven.
_IDEAL_SINNERS = [0, 9, 10, 5, 8, 4, 6, 7, 3, 2, 11, 1]


# --- Thrillvade -----------------------------------------------------------
# Six plain sinners on Normal who dodge every turn once the shop has made
# Thrill. Scripted in wbcore/thrill.py, gated by settings["run_script"].
THRILL_LABEL = "Thrillvade"
THRILL_SCRIPT = "thrill"
# Star Shower adds the other two of its row to it, which go as fuel.
THRILL_STARTER_GIFT = "Barbed Lasso"
# Graces: Star of the Beginning (0), Interstellar Travel (2), Star Shower (3),
# Perfected Possibility (9).
_THRILL_BUFF = [1, 0, 1, 1, 0, 0, 0, 0, 0, 1]
# Outis, Ryoshu, Yi Sang, Hong Lu, Faust, Don Quixote.
_THRILL_SINNERS = [10, 3, 0, 5, 1, 2]
_THRILL_FLOOR_PACKS = {
    1: ("FlatbrokeGamblers", "Flat-broke gamblers"),
    2: ("HellsChicken", "Hell's Chicken"),
    3: ("EmotionalCraving", "Emotional Craving"),
    4: ("AddictingLust", "Addicting Lust"),
    5: ("DegradedGloom", "Degraded Gloom"),
}


# --- what the page and Settings call each scripted run ------------------
# Its market slot, its card under Custom run teams, the floor its sheet turns
# Hard on (0 for none) and the sinner whose emblem it wears.
RUN_SLOTS = {SAIKAI_LABEL: "saikai", HOLLOW_LABEL: "hollow",
             BULLET_LABEL: "bullet", IDEAL_LABEL: "ideal",
             MAO_NORMAL_LABEL: "mao_normal", MAO_LABEL: "mao",
             THRILL_LABEL: "thrill"}
RUN_TEAMS = {label: "SAIKAI" if label == SAIKAI_LABEL else label
             for label in RUN_SLOTS}
RUN_FLIPS = {SAIKAI_LABEL: 4, HOLLOW_LABEL: 5, BULLET_LABEL: 4, IDEAL_LABEL: 1,
             MAO_NORMAL_LABEL: 5, MAO_LABEL: 1, THRILL_LABEL: 0}
RUN_KEYWORDS = {SAIKAI_LABEL: "Poise", HOLLOW_LABEL: "Poise", BULLET_LABEL: "Poise",
                IDEAL_LABEL: "Poise", MAO_NORMAL_LABEL: "Rupture", MAO_LABEL: "Rupture",
                THRILL_LABEL: "Rupture"}
RUN_EMBLEMS = {SAIKAI_LABEL: "Ryōshū", HOLLOW_LABEL: "Faust", BULLET_LABEL: "Yi Sang",
               IDEAL_LABEL: "Sinclair", MAO_NORMAL_LABEL: "Meursault", MAO_LABEL: "Outis",
               THRILL_LABEL: "Don Quixote"}
# The runs with a sinner to pick for the shops' heal: who may be picked, and
# who it is until then.
RUN_HEALS = {
    HOLLOW_LABEL: ([n for n in _SINNER_INDEX if n != "Faust"], "Yi Sang"),
    BULLET_LABEL: ([n for n in _SINNER_INDEX if n not in ("Faust", "Yi Sang")],
                   "Meursault")}
# How a run's script fights, for the window that opens at the start.
RUN_FIGHTS = {
    BULLET_LABEL: (
        "Faust fights alone, with Hollow. From floor 3 on all twelve go to the "
        "bosses, where Yi Sang opens every turn with Fell Bullet. On floors 3 "
        "and 4 it gets overclocked, and a boss who is still up after four turns "
        "gets tried again."),
    IDEAL_LABEL: (
        "Yi Sang overclocks Fell Bullet in every fight, with one other sinner "
        "in the line of fire. When Wrath or Pride run low, seven of them "
        "collect more. From floor 3 on everybody goes to the bosses, and a "
        "boss who doesn't fall in time gets tried again. As long as Fragment "
        "of Conceit or Clear Mirror is missing, floor 3 goes to S.E.A. and "
        "floor 4 to Hatred and Despair."),
    MAO_NORMAL_LABEL: (
        "Skills get chained one by one on floors 1 to 3, and Win Rate takes "
        "over from floor 4 on. The boss of floor 2 goes by Win Rate as well, "
        "those of floors 3 to 5 by Damage Rate. Hell's Chicken gets Lasso, if "
        "Faust has it."),
    MAO_LABEL: (
        "Skills get chained one by one on floors 1 to 3. The bosses of floors 2 "
        "and 3, and all fights from floor 4 on, use Win Rate. Hell's Chicken "
        "gets Lasso."),
    THRILL_LABEL: (
        "Win Rate takes every turn until the shop has made Thrill. From then on "
        "nobody attacks any more: the team only uses its defense skills, and "
        "Thrill and Barbed Lasso do the damage."),
}
# Each run's own graces, taken when the BUILD panel picks none.
PRESET_GRACES = {
    label: [name for name, v in zip(_GRACE_ORDER, buff) if v]
    for label, buff in ((SAIKAI_LABEL, _SAIKAI_BUFF), (HOLLOW_LABEL, _HOLLOW_BUFF),
                        (BULLET_LABEL, _HOLLOW_BUFF), (IDEAL_LABEL, _HOLLOW_BUFF),
                        (MAO_NORMAL_LABEL, _MAO_BUFF), (MAO_LABEL, _MAO_BUFF),
                        (THRILL_LABEL, _THRILL_BUFF))}
# The slots that keep graces or skill swaps of their own, and what each
# starts from; every other run shares the normal ones. The Mao runs turn Skill
# 2 into Skill 3 on the Mao identities, both copies of it, from floor 3 on;
# SAIKAI turns Ryoshu's Skill 1 into Skill 3, twice.
RUN_GRACE_SEEDS = {RUN_SLOTS[label]: dict.fromkeys(PRESET_GRACES[label], 1)
                   for label in (HOLLOW_LABEL, BULLET_LABEL, IDEAL_LABEL, *MAO_RUNS,
                                 THRILL_LABEL)}
RUN_SWAP_SEEDS = {RUN_SLOTS[label]: {
    "sinners": ("Faust", "Outis", "Ryōshū"), "order": ("2>3", "1>3", "1>2"),
    "repeats": {"2>3": 2}, "skip_floors": (1, 2)} for label in MAO_RUNS}
RUN_SWAP_SEEDS[RUN_SLOTS[SAIKAI_LABEL]] = {
    "sinners": ("Ryōshū",), "order": ("1>3", "2>3", "1>2"), "repeats": {"1>3": 2}}
# A sinner's skill swaps in the order they are tried, before anyone moves one.
SWAP_ORDER = ("1>3", "2>3", "1>2")
# The gifts each run's sheet searches for. Picking the run or applying its
# preset puts them in the picker, where they are the user's.
RUN_SEARCH_GIFTS = {SAIKAI_LABEL: ("Spiderweb Entangled in Red",),
                    HOLLOW_LABEL: HOLLOW_SEARCH_GIFTS,
                    BULLET_LABEL: HOLLOW_SEARCH_GIFTS,
                    IDEAL_LABEL: HOLLOW_SEARCH_GIFTS,
                    **dict.fromkeys(MAO_RUNS, ("Heishou Bolus - Mao",))}
_RUN_FLOOR_PACKS = {SAIKAI_LABEL: _SAIKAI_FLOOR_PACKS,
                    HOLLOW_LABEL: _HOLLOW_FLOOR_PACKS,
                    BULLET_LABEL: _BULLET_FLOOR_PACKS,
                    IDEAL_LABEL: _BULLET_FLOOR_PACKS,
                    MAO_NORMAL_LABEL: _MAO_NORMAL_FLOOR_PACKS,
                    MAO_LABEL: _MAO_FLOOR_PACKS,
                    THRILL_LABEL: _THRILL_FLOOR_PACKS}
# What a sheet names as good enough on a floor, best first, taken when its
# first pick is not found there.
_RUN_ALT_PACKS = {
    SAIKAI_LABEL: {3: ("TobeCleaved",),
                   5: ("Line4Sec3", "Line4Sec4", "MiracleinDistrict20BokGak",
                       "Line3")},
    HOLLOW_LABEL: {3: ("EmotionalCraving",)}, BULLET_LABEL: {5: ("Line3",)},
    IDEAL_LABEL: {3: ("SEA",), 5: ("Line3",)},
    THRILL_LABEL: {1: ("TheForgotten", "NagelundHammer", "NestWorkshopandTechnology"),
                   2: ("NestWorkshopandTechnology", "SEA", "FlatbrokeGamblers",
                       "TobePierced"),
                   3: ("EmotionalSeduction", "TobePierced"),
                   4: ("TreadwheelSloth", "DegradedGloom"),
                   5: ("TreadwheelSloth", "AddictingLust")}}
# Where a run's own packs stand on a floor: behind every pick of the page.
_BEHIND_THE_PAGE = 100
# The runs _build_floor_run makes: the starter gift each takes when none is
# picked, its sinners, and what its script is told besides the page's settings.
RUN_STARTERS = {**dict.fromkeys((BULLET_LABEL, IDEAL_LABEL), BULLET_STARTER_GIFT),
                **dict.fromkeys(MAO_RUNS, MAO_STARTER_GIFT),
                THRILL_LABEL: THRILL_STARTER_GIFT}
_RUN_SINNERS = {BULLET_LABEL: _BULLET_SINNERS, IDEAL_LABEL: _IDEAL_SINNERS,
                MAO_NORMAL_LABEL: _MAO_NORMAL_SINNERS, MAO_LABEL: _MAO_SINNERS,
                THRILL_LABEL: _THRILL_SINNERS}
_RUN_OWN = {BULLET_LABEL: {"run_script": BULLET_SCRIPT},
            IDEAL_LABEL: {"run_script": IDEAL_SCRIPT},
            MAO_NORMAL_LABEL: {"run_script": MAO_SCRIPT,
                               "boss_damage_floors": list(_MAO_NORMAL_DAMAGE_FLOORS)},
            MAO_LABEL: {"run_script": MAO_SCRIPT},
            THRILL_LABEL: {"run_script": THRILL_SCRIPT}}


def swap_seed(slot: str) -> dict:
    """What a slot's skill replacement starts from, every sinner spelled out
    the way the page saves it."""
    own = RUN_SWAP_SEEDS.get(slot) or {}
    sinners, repeats = own.get("sinners") or (), own.get("repeats") or {}
    return {
        "active": sorted(sinners),
        "order": {n: list(own["order"] if n in sinners else SWAP_ORDER)
                  for n in _SINNER_INDEX},
        "repeats": {n: {k: repeats.get(k, 0) if n in sinners else 0
                        for k in SWAP_ORDER} for n in _SINNER_INDEX},
        "skip_floors": sorted(own.get("skip_floors") or ()),
    }


def scripted_run(md_state) -> str:
    """The label of the scripted run the state has picked, or ""."""
    md = md_state or {}
    label = str(md.get("custom_strategy") or "")
    return label if md.get("custom_run") and label in RUN_SLOTS else ""


def _page_pack_search(md_state):
    """(floor, pack display name, switched on) for every floor the page's
    Pack Search names a known pack on."""
    from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
    floors = ((md_state or {}).get("pack_search_cfg") or {}).get("floors") or {}
    for k, ent in floors.items():
        try:
            floor = int(k)
        except (TypeError, ValueError):
            continue
        name = str(ent.get("pack") or "") if isinstance(ent, dict) else ""
        if name in PACK_SEARCH_KEYS:
            yield floor, name, bool(ent.get("enabled"))


def run_floor_packs(label: str, md_state: dict) -> dict:
    """{floor: (pack key, display name)} for a run with a pack per floor:
    the sheet's on every floor, except where the Mirror Dungeon page's Pack
    Search has that floor switched on with a pack of the user's."""
    from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
    packs = dict(_RUN_FLOOR_PACKS[label])
    for floor, name, on in _page_pack_search(md_state):
        if on and floor in packs:
            packs[floor] = (PACK_SEARCH_KEYS[name], name)
    return packs


def run_pack_names(label: str, md_state: dict) -> tuple:
    return tuple(name for _key, name in run_floor_packs(label, md_state).values())


def searched_floors(label: str, md_state: dict) -> dict:
    """{floor: pack display name} a run hunts through Pack Search by itself:
    every floor's pack, but not on a floor whose named pack is switched off."""
    off = {floor for floor, _name, on in _page_pack_search(md_state) if not on}
    return {floor: name for floor, (_key, name)
            in run_floor_packs(label, md_state).items() if floor not in off}


def _run_pack_lists(label: str, packs: dict):
    """(priority, avoid seed) in generate_packs_* shape: every floor's pack
    pinned to its floor, the sheet's alternatives behind its own pick."""
    pins = {}
    for floor, own in packs.items():
        good = [own[0]]
        if own == _RUN_FLOOR_PACKS[label][floor]:
            good += _RUN_ALT_PACKS.get(label, {}).get(floor, ())
        for place, pack in enumerate(good, _BEHIND_THE_PAGE):
            pins.setdefault(pack, {})[floor] = place
    return (list(pins), pins), ([], dict(pins), {})


_ROSTER_KEYS = ("YISANG", "FAUST", "DONQUIXOTE", "RYOSHU", "MEURSAULT",
                "HONGLU", "HEATHCLIFF", "ISHMAEL", "RODION", "SINCLAIR",
                "OUTIS", "GREGOR")


def _build_hollow_run(md_state: dict):
    """Fixed (count, teams, settings, hard) for the HOLLOW run: Normal to
    floor 4 then Hard, the floor packs above, Torn Bandolier taken from
    the Pierce starter list, Grand Welcome and Sharp Needle & Thread from the
    gift search, and the shop run from the floor plan after its heal."""
    settings = build_settings(md_state)
    if not any(settings["buff"]):           # the BUILD panel's graces, else the sheet's
        settings["buff"] = list(_HOLLOW_BUFF)
    settings["infinity"] = False
    settings["winrate"] = False             # the battle script decides
    flip = _page_flip(md_state)             # the sheet converts after floor 4
    settings["hard_from_floor"] = 5 if flip is None else (flip or 99)
    floor_packs = run_floor_packs(HOLLOW_LABEL, md_state)
    settings["pack_search_floors"] = {     # hunted when Pack search is on
        floor: name for floor, (_key, name) in floor_packs.items()}
    priority, avoid = _run_pack_lists(HOLLOW_LABEL, floor_packs)
    settings["run_script"] = HOLLOW_SCRIPT

    heal = md_state.get("hollow_heal")
    heal_idx = _SINNER_INDEX.get(heal, 0)
    if heal_idx == _HOLLOW_FAUST:
        heal_idx = 0
    settings["hollow_heal"] = _ROSTER_KEYS[heal_idx]
    settings["hollow_fallback"] = [
        _ROSTER_KEYS[_SINNER_INDEX[n]]
        for n in (md_state.get("hollow_order") or [])
        if n in _SINNER_INDEX and _SINNER_INDEX[n] != _HOLLOW_FAUST]

    status, name = own_team(HOLLOW_LABEL, md_state)
    teams = {0: {
        "affinity": [_STATUS_INDEX[status]],
        "name": name,
        "affinity_idx": 0,
        "duplicates": False,
        "sinners": [_HOLLOW_FAUST],
        # Swap exclusion (Settings > Custom run teams): sinners the
        # max-energy swap leaves alone, Faust herself by default.
        "swap_exclude": [_SINNER_INDEX[n]
                         for n in (md_state.get("hollow_exclude") or [])
                         if n in _SINNER_INDEX],
        "priority": _scripted_priority_with_user(priority, md_state),
        "avoid": _scripted_avoid_with_user(avoid, priority, md_state),
    }}
    count = int(md_state.get("run_count", 1) or 1)
    return count, teams, settings, True


def game_name(name, keyword: str) -> str:
    """What a team is called in the game: the name picked for it, else its
    keyword."""
    from wbcore.team_names import NAMES
    return name if name in NAMES else keyword


def own_team(run: str, md_state: dict) -> tuple:
    """(keyword, name in the game) of a custom run's team. One of the seven
    keywords is both. Any other name only says which team to pick, and the
    run keeps the keyword it was made for."""
    own = RUN_KEYWORDS[run]
    name = game_name(md_state.get(RUN_SLOTS[run] + "_status"), own)
    return (name if name in _STATUS_ORDER[:7] else own), name


def _build_saikai_run(md_state: dict):
    """Fixed (count, teams, settings, hard) for the SAIKAI [Ryoshu] run.

    Pins graces, sinner order, the Normal->Hard-at-F4 difficulty and the
    run_script flag. Squad order is the user's SAIKAI picker order minus
    exclusions, falling back to the scripted _SAIKAI_SINNERS default."""
    settings = build_settings(md_state)
    # Graces: respect the user's BUILD-panel pick (already in settings["buff"]),
    # falling back to the scripted default only when every grace is 0.
    if not any(settings["buff"]):
        settings["buff"] = list(_SAIKAI_BUFF)
    settings["infinity"] = False            # the normal 5-floor MD
    settings["winrate"] = False             # the battle script decides winrate
    # Legacy battle style: force S3 picks + evade elsewhere (HoS turn order off).
    settings["saikai_s3_only"] = bool(md_state.get("saikai_s3_only"))
    # Normal to floor 3, Hard from floor 4 by the sheet; the Floor Packs/Market tab's
    # Hard switch moves the flip, none at all stays Normal throughout.
    flip = _page_flip(md_state)
    settings["hard_from_floor"] = 4 if flip is None else (flip or 99)
    settings["pack_search_floors"] = searched_floors(SAIKAI_LABEL, md_state)
    priority, avoid = _run_pack_lists(SAIKAI_LABEL,
                                      run_floor_packs(SAIKAI_LABEL, md_state))
    settings["run_script"] = SAIKAI_SCRIPT

    order_names = list(md_state.get("saikai_order") or [])
    user_order_idx = [_SINNER_INDEX[n] for n in order_names
                      if n in _SINNER_INDEX]
    sinners = user_order_idx or list(_SAIKAI_SINNERS)
    # SAIKAI "Swap exclusion": sinners to keep OUT of the max-energy squad swap
    # (only acts when the "Swap for max energy" toggle is on).
    swap_exclude = [_SINNER_INDEX[n] for n in (md_state.get("saikai_exclude")
                    or []) if n in _SINNER_INDEX]

    status, name = own_team(SAIKAI_LABEL, md_state)
    teams = {0: {
        # The keyword drives the early gifts, Slash second so the market fuses
        # a Tier-4 gift of its own and then a Tier-4 Slash gift.
        "affinity": [_STATUS_INDEX[status], _STATUS_INDEX["Slash"]],
        "name": name,
        "affinity_idx": 0,
        "duplicates": False,
        "sinners": sinners,
        "swap_exclude": swap_exclude,
        "priority": _scripted_priority_with_user(priority, md_state),
        "avoid": _scripted_avoid_with_user(avoid, priority, md_state),
    }}
    count = int(md_state.get("run_count", 1) or 1)
    hard = settings["hard_from_floor"] != 99
    return count, teams, settings, hard


def _build_floor_run(md_state: dict, label: str):
    """(count, teams, settings, hard) for the runs in _RUN_OWN: Hard from the
    page's flip, the run's own floor unless it says otherwise, the floor packs
    above, the run's starter gift when no other is picked, and the
    shop run from the market tags after its heal."""
    slot = RUN_SLOTS[label]
    settings = build_settings(md_state)
    if not any(settings["buff"]):           # the BUILD panel's graces, else the sheet's
        settings["buff"] = [int(n in PRESET_GRACES[label]) for n in _GRACE_ORDER]
    settings["starter_gift"] = settings["starter_gift"] or RUN_STARTERS[label]
    settings["infinity"] = False
    settings["winrate"] = False             # the battle script decides
    flip = _page_flip(md_state)
    settings["hard_from_floor"] = (RUN_FLIPS[label] if flip is None else flip) or 99
    settings["pack_search_floors"] = searched_floors(label, md_state)
    priority, avoid = _run_pack_lists(label, run_floor_packs(label, md_state))
    settings.update(deepcopy(_RUN_OWN[label]))
    if label in RUN_HEALS:
        names, usual = RUN_HEALS[label]
        heal = md_state.get(slot + "_heal")
        settings["hollow_heal"] = _ROSTER_KEYS[
            _SINNER_INDEX[heal if heal in names else usual]]

    status, name = own_team(label, md_state)
    order = [_SINNER_INDEX[n] for n in (md_state.get(slot + "_order") or [])
             if n in _SINNER_INDEX]
    teams = {0: {
        "affinity": [_STATUS_INDEX[status]],
        "name": name,
        "affinity_idx": 0,
        "duplicates": False,
        "sinners": order or list(_RUN_SINNERS[label]),
        "swap_exclude": [_SINNER_INDEX[n]
                         for n in (md_state.get(slot + "_exclude") or [])
                         if n in _SINNER_INDEX],
        "priority": _scripted_priority_with_user(priority, md_state),
        "avoid": _scripted_avoid_with_user(avoid, priority, md_state),
    }}
    count = int(md_state.get("run_count", 1) or 1)
    return count, teams, settings, settings["hard_from_floor"] != 99


def _page_flip(md_state):
    """The Floor Packs/Market tab's Hard flip: the floor (1..5), 0 for Normal throughout,
    or None when the state carries none (an older save: the run's own)."""
    try:
        flip = int((md_state or {}).get("hard_from_floor"))
    except (TypeError, ValueError):
        return None
    return flip if 0 <= flip <= 5 else None


def _scripted_priority_with_user(scripted_priority, md_state):
    """The user's Packs-tab priority picks ahead of the script's own: a
    per-floor pick is pinned to its floors and comes first there, in the
    floor's order, a Global pick joins unpinned; the script's packs follow
    as before."""
    user_pri, _avoid = _build_packs(md_state.get("packs", {}),
                                    md_state.get("global_packs", {}))
    packs = list(user_pri[0])
    pins = {pk: dict(fl) for pk, fl in user_pri[1].items()}
    for pk in scripted_priority[0]:
        if pk not in packs:
            packs.append(pk)
    for pk, fl in scripted_priority[1].items():
        if pk not in pins:
            pins[pk] = fl
    return (packs, pins)


def _scripted_avoid_with_user(scripted_avoid, scripted_priority, md_state):
    """Scripted avoid + the user's Packs-tab exclusions, so 'avoid' picks
    keep working on scripted runs. The script's own priority packs stay
    un-bannable (mandatory picks win over exclusions); user priorities are
    ignored (scripted runs pin their own)."""
    _pri, user_avoid = _build_packs(md_state.get("packs", {}),
                                    md_state.get("global_packs", {}))
    mandatory = set(scripted_priority[0])
    packs = list(scripted_avoid[0])
    for pk in user_avoid[0]:
        if pk not in mandatory and pk not in packs:
            packs.append(pk)
    avo_floor = dict(scripted_avoid[2])
    for pk, fl in user_avoid[2].items():
        if pk in packs and pk not in avo_floor:
            avo_floor[pk] = fl
    return (packs, dict(scripted_avoid[1]), avo_floor)


def _build_packs(packs: dict, global_packs: dict | None = None):
    """Convert the UI's per-floor + Global pack picks into generate_packs_* shapes:
        priority -> (priority_packs, {pack: {floor: place in the floor's order}})
        avoid    -> (avoid_packs, the same places, {pack: [floors]} (avoid))

    Per-floor picks pin to their floor; Global picks carry no floor entry, so
    the bot applies them on every eligible floor. A per-floor pick overrides
    the Global default for that floor."""
    pri_packs, avo_packs = [], []
    pri_floor, avo_floor = {}, {}

    # Per-floor explicit picks, pinned to their floor. Floor key 0 is not real.
    for floor_key, floor_packs in (packs or {}).items():
        try:
            floor = int(floor_key)
        except (TypeError, ValueError):
            continue
        if floor <= 0 or not isinstance(floor_packs, dict):
            continue
        for place, (pack, state) in enumerate(floor_packs.items()):
            if state == "priority":
                if pack not in pri_packs:
                    pri_packs.append(pack)
                # Every floor it is set on: a plain pack -> floor map kept
                # only the last, so a pack avoided on floors 4 and 5 was
                # still offered (and taken) on floor 4.
                pri_floor.setdefault(pack, {})[floor] = place
            elif state == "avoid":
                if pack not in avo_packs:
                    avo_packs.append(pack)
                avo_floor.setdefault(pack, []).append(floor)

    # Global picks: no floor entry. A pack already pinned per-floor keeps its pin.
    for pack, state in (global_packs or {}).items():
        if state == "priority":
            if pack not in pri_packs:
                pri_packs.append(pack)
        elif state == "avoid":
            if pack not in avo_packs:
                avo_packs.append(pack)

    priority = (pri_packs, pri_floor)
    avoid = (avo_packs, pri_floor, avo_floor)
    return priority, avoid


def _sinners_for(team_status: str, sinner_sel: dict) -> list:
    names = (sinner_sel or {}).get(team_status)
    if not names:
        return list(_DEFAULT_SINNERS)
    idx = [_SINNER_INDEX[n] for n in names if n in _SINNER_INDEX]
    return idx or list(_DEFAULT_SINNERS)


def _swap_exclude_for(team_status: str, sinner_excl: dict) -> list:
    """SINNERS indices to leave alone during the squad max-energy swap, from
    the team's 'Sinner swap exclusion' names."""
    names = (sinner_excl or {}).get(team_status) or []
    return [_SINNER_INDEX[n] for n in names if n in _SINNER_INDEX]


_PLAN_MODES = ("keep_fuse", "fuse", "enhance2")


def hollow_market_seed() -> tuple:
    """The Hollow sheet's shop plan as market tags: run-wide, what every
    floor keeps, the fuse targets and the double upties; per floor (keyed
    as the saved file writes them), what that floor keeps on top, from
    selling too once the floor 4 sell applies. The preset writes them into
    Hollow's slot and a first pick of Hollow seeds it the same way; the run
    follows the slot, so every tag is the user's to change."""
    from wbcore import hollow as H
    floors = {fl: list(names) for fl, names in H.MARKET_PROTECTED.items()}
    common = set.intersection(*(set(v) for v in floors.values()))
    keep = [n for n in floors[min(floors)] if n in common]
    tags = {mode: [] for mode in _MARKET_MODES}
    tags.update({"keep_fuse": keep, "keep_sell": list(keep),
                 "fuse": list(H.MARKET_FUSE),
                 "enhance2": [H.STARTING_GIFT] + list(H.MARKET_ENHANCE_TWICE)})
    per_floor = {}
    for fl in range(1, 6):
        extra = [n for n in floors[min(max(fl, min(floors)), max(floors))]
                 if n not in common]
        if not extra:
            continue
        own = {"keep_fuse": extra}
        if fl >= H.SELL_FROM_FLOOR:
            own["keep_sell"] = list(extra)
        per_floor[str(fl)] = {"tags": own}
    return tags, per_floor


def mao_market_seed(normal: bool = False) -> tuple:
    """The same for the Mao runs: their gifts kept from the crafts and the
    sale, the Talisman Bundle bought, the three crafts and the four double
    upties. Hard Mao also takes the two optional gifts. The first floors only
    stock up for the crafts."""
    from wbcore import mao as M
    left = M.MARKET_OPTIONAL if normal else ()
    keep = [n for n in M.MARKET_KEEP if n not in left]
    tags = {mode: [] for mode in _MARKET_MODES}
    tags.update({"keep_fuse": keep, "keep_sell": list(keep),
                 "buy": [n for n in M.MARKET_BUY if n not in left],
                 "fuse": list(M.MARKET_FUSE),
                 "enhance2": list(M.MARKET_ENHANCE_TWICE)})
    return tags, {str(fl): {"steps": {"skip_ego_fusion": True}} for fl in
                  (M.NO_CRAFT_FLOORS_NORMAL if normal else M.NO_CRAFT_FLOORS)}


def bullet_market_seed() -> tuple:
    """The same for Bullet Hell and Ideal: what no craft and no sale may take,
    the three crafts and the double upties. The first shop also buys a gift
    that brings Wrath."""
    from wbcore import bullet as B
    tags = {mode: [] for mode in _MARKET_MODES}
    tags.update({"keep_fuse": list(B.MARKET_PROTECTED),
                 "keep_sell": list(B.MARKET_PROTECTED),
                 "fuse": list(B.MARKET_FUSE),
                 "enhance2": [B.FIRST_UPTIE[0], *B.MARKET_ENHANCE_TWICE]})
    return tags, {"1": {"tags": {"buy": list(B.MARKET_WRATH)}}}


def thrill_market_seed() -> tuple:
    """The same for Thrillvade: Thrill to craft, and the double upties in the
    order the cost goes to them. What is worth buying depends on the floor, and
    the last one buys nothing."""
    from wbcore import thrill as T
    tags = {mode: [] for mode in _MARKET_MODES}
    tags.update({"keep_fuse": list(T.MARKET_KEEP),
                 "keep_sell": list(T.MARKET_KEEP),
                 "fuse": list(T.MARKET_FUSE),
                 "enhance2": list(T.MARKET_ENHANCE_TWICE)})
    return tags, {str(fl): {"tags": {"buy": list(names)}}
                  for fl, names in T.MARKET_BUY.items()}


# The slots whose run shops from its sheet's plan.
PLANNED_SLOTS = {"hollow": hollow_market_seed,
                 "bullet": bullet_market_seed,
                 "ideal": bullet_market_seed,
                 "mao_normal": partial(mao_market_seed, True),
                 "mao": mao_market_seed,
                 "thrill": thrill_market_seed}


def plan_seeded(tags) -> bool:
    """Whether a planned slot holds a fuse, keep or uptie tag of its own."""
    return isinstance(tags, dict) and any(tags.get(m) for m in _PLAN_MODES)


def planned_tags(slot, tags) -> dict:
    """A planned slot's run-wide tags as the run reads them: the saved ones,
    or the sheet's plan laid under a slot that holds no fuse, keep or uptie
    tag (one from before the plan was editable, or one cleared)."""
    if plan_seeded(tags):
        return tags
    out, _floors = PLANNED_SLOTS[slot]()
    for mode, names in (tags.items() if isinstance(tags, dict) else ()):
        if mode in out and names:
            out[mode] = list(dict.fromkeys(
                list(out[mode]) + [n for n in names if isinstance(n, str)]))
    return out


def planned_floor_tags(slot, tags, floors) -> dict:
    """A planned slot's per-floor entries as the run reads them (floors as
    strings): the saved ones, with the sheet's own floors laid under them
    while the slot is unseeded."""
    floors = {str(k): dict(v) for k, v in (floors or {}).items()
              if isinstance(v, dict)}
    if plan_seeded(tags):
        return floors
    _tags, seed = PLANNED_SLOTS[slot]()
    for fl, ent in seed.items():
        own = floors.setdefault(fl, {})
        if ent.get("steps"):
            own["steps"] = {**ent["steps"], **(own.get("steps") or {})}
        if not ent.get("tags"):
            continue
        laid = {mode: list(names) for mode, names in ent["tags"].items()}
        for mode, names in (own.get("tags") or {}).items():
            if names:
                laid[mode] = list(dict.fromkeys(
                    [n for n in names if isinstance(n, str)] + laid.get(mode, [])))
        own["tags"] = laid
    return floors


def slot_start_tags(slot: str, teams=()) -> dict:
    """The tags a run's market slot starts with; an ordinary run's go by the
    keywords of its teams."""
    if slot in PLANNED_SLOTS:
        return PLANNED_SLOTS[slot]()[0]
    from wbcore.market_catalog import SAIKAI_MARKET_TAGS, starter_tags
    if slot == "normal":
        return starter_tags(a for t in teams or () if isinstance(t, dict)
                            for a in t.get("affinities") or ())
    return {k: list(v) for k, v in SAIKAI_MARKET_TAGS.items()}


def normal_tags(own, teams) -> dict:
    """An ordinary run's tags: the starter tags of its teams, with the lists
    that were changed (`own`) in their place. Of a pair that rules each
    other out, a changed list has its gifts to itself."""
    own = {m: list(v) for m, v in _dict(own).items() if isinstance(v, list)}
    tags = slot_start_tags("normal", teams)
    for pair in _MARKET_EXCLUSIVE:
        for mode, other in (pair, pair[::-1]):
            if mode in tags:
                tags[mode] = [n for n in tags[mode] if n not in own.get(other, ())]
    return {**tags, **own}


def own_tags(tags, teams) -> dict:
    """The lists of an ordinary run's tags that are not its teams' starter
    tags, an emptied one included: what is saved of them."""
    start = slot_start_tags("normal", teams)
    held = {m: list(tags.get(m) or []) for m in _MARKET_MODES}
    return {m: v for m, v in held.items() if v != start.get(m, [])}


def market_gifts_for(md_state: dict) -> dict:
    """The market tag dict for this run: the SAIKAI slot for SAIKAI runs
    (preset-seeded when never saved), the slots of the runs with a plan
    (the sheet's under one that holds no plan tag), otherwise the normal
    slot, over its teams' starter tags."""
    slot = _market_slot_name(md_state)
    if slot == "normal":
        return normal_tags(md_state.get("market_gifts"), md_state.get("teams"))
    tags = md_state.get("market_gifts_" + slot)
    if slot in PLANNED_SLOTS:
        return planned_tags(slot, tags)
    return slot_start_tags(slot) if tags is None else tags


_MARKET_MODES = ("keep_fuse", "keep_sell", "sell", "buy", "fuse",
                 "enhance1", "enhance2")
_MARKET_EXCLUSIVE = (("keep_sell", "sell"), ("enhance1", "enhance2"))
# The shop steps a floor can set for itself. The gift list, skip_ego_check in
# the settings, is made once per run and belongs to no floor.
SHOP_STEP_KEYS = ("skip_restshop", "skip_ego_fusion", "skip_ego_enhancing",
                  "skip_ego_buying", "skip_sinner_healing")


def _market_slot_name(md_state: dict) -> str:
    return RUN_SLOTS.get(scripted_run(md_state), "normal")


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


# The shelf refreshes a run of SAIKAI starts with when it is picked by hand.
SAIKAI_REFRESHES = 2


def clean_actions(raw) -> list:
    """The shop actions a saved list names, in its order; junk dropped."""
    from wbcore.market_catalog import MARKET_ACTIONS
    return [a for a in raw if a in MARKET_ACTIONS]


def slot_start_actions(slot: str) -> list:
    """The order a run's shops start with."""
    from wbcore.market_catalog import MARKET_ACTIONS, RUN_ACTIONS
    return list(RUN_ACTIONS.get(slot, MARKET_ACTIONS))


def market_actions(md_state: dict) -> list:
    """What this run's shops do, in order: its slot's own list, or the one
    it starts with while that was never changed. An empty one just leaves
    the shop."""
    slot = _market_slot_name(md_state)
    saved = _dict(md_state.get("market_actions")).get(slot)
    return clean_actions(saved) if isinstance(saved, list) else slot_start_actions(slot)


def _with_heals(saved: dict) -> dict:
    """Action lists from when every shop healed by itself, after the swaps at
    the head of the list: Heal goes in there. SAIKAI never healed."""
    lists = saved.get("market_actions")
    if saved.get("heal_in_actions") or not isinstance(lists, dict) or not lists:
        return saved
    own = {}
    for slot, actions in lists.items():
        if slot != "saikai" and isinstance(actions, list) and "heal" not in actions:
            at = next((i for i, a in enumerate(actions) if a != "swap"), len(actions))
            actions = [*actions[:at], "heal", *actions[at:]]
        own[slot] = actions
    return {**saved, "market_actions": own, "heal_in_actions": True}


def upgraded_market(saved: dict) -> dict:
    """Page settings saved before the market had starter tags, as they are
    kept now. An ordinary run without a tag of its own gets the starter
    tags. Under the default workflow, on unless it was switched off, a team
    got its keyword's gifts and no tag but Keep counted: the starter tags
    take that over, behind the tags the user had put on, with a fresh
    install's way of buying. With it off the tags were all that counted and
    stay as they are, an empty list too. Every tag but Buy was saved by the
    alphabet and a run with a sheet worked them in the sheet's order, which
    its slot now holds itself."""
    saved = _with_heals(saved)
    was = _dict(saved.get("market_controls"))
    if "own_keywords" in was:
        return saved
    out = deepcopy(saved)
    released = not was or "default_market_workflow" in was
    by_flow = bool(was.get("default_market_workflow", True))
    controls = {k: v for k, v in was.items() if k != "default_market_workflow"}
    tags = _dict(out.get("market_gifts"))
    tags = {m: [n for n in tags[m] if isinstance(n, str)]
            if isinstance(tags.get(m), list) else [] for m in _MARKET_MODES}
    if released and by_flow:
        controls = {**MARKET_CONTROLS, "refresh_count": max(
            int(controls.get("refresh_count") or 0), MARKET_CONTROLS["refresh_count"])}
        start = normal_tags({"enhance1": tags["enhance1"]},
                            out.get("teams") or DEFAULT_TEAMS)
        for mode in ("buy", "fuse", "enhance2"):
            if tags[mode]:
                tags[mode] += [n for n in start.get(mode, []) if n not in tags[mode]]
    if by_flow or not any(tags.values()):
        tags = {m: v for m, v in tags.items() if v}
        controls["own_keywords"] = True
    else:
        controls["own_keywords"] = False
    out["market_gifts"], out["market_controls"] = tags, controls
    if not released:
        return out
    floors = _dict(out.get("market_floors"))
    for slot in RUN_SLOTS.values():
        held = [_dict(out.get("market_gifts_" + slot))]
        held += [_dict(_dict(ent).get("tags"))
                 for ent in _dict(floors.get(slot)).values()]
        start = slot_start_tags(slot) if any(held) else {}
        for tags in held:
            for mode, sheet in start.items():
                if mode != "buy" and isinstance(tags.get(mode), list):
                    tags[mode].sort(key=lambda n: sheet.index(n) if n in sheet
                                    else len(sheet))
    return out


def merge_market_tags(base: dict, floor: dict) -> dict:
    """A floor's tags over the run-wide ones: the floor's names come first
    in every list, and a gift the floor tags in one of an exclusive pair
    (keep or sell, one or two upties) loses its run-wide tag there."""
    base, floor = base or {}, floor or {}
    out = {}
    for mode in _MARKET_MODES:
        names = [n for n in (floor.get(mode) or []) if n]
        drop = set(names)
        for pair in _MARKET_EXCLUSIVE:
            if mode in pair:
                for other in pair:
                    drop |= {n for n in (floor.get(other) or []) if n}
        names += [n for n in (base.get(mode) or []) if n and n not in drop]
        out[mode] = list(dict.fromkeys(names))
    return out


def bonus_count(md) -> int:
    """How many weekly bonuses a finished run claims, 0 to 3. Settings from
    before the count hold two switches: Claim bonus and One per run."""
    md = md if isinstance(md, dict) else {}
    beh = md.get("behaviour") or {}
    if "bonuses" in md:
        try:
            return max(0, min(3, int(md["bonuses"])))
        except (TypeError, ValueError):
            return 1
    if "bonus" not in beh:
        return 1
    return 0 if not beh["bonus"] else 1 if beh.get("bonus_one") else 3


def skip_floor_set(value) -> set:
    """The floors a saved skip list names, as ints 1 to 5; junk dropped."""
    out = set()
    for f in value if isinstance(value, (list, tuple, set)) else []:
        if isinstance(f, bool):
            continue
        try:
            fi = int(f)
        except (TypeError, ValueError):
            continue
        if 1 <= fi <= 5:
            out.add(fi)
    return out


def floors_phrase(floors) -> str:
    """"floor 3", "floors 1, 3 and 5" or "no floor"."""
    names = [str(f) for f in sorted(floors)]
    if not names:
        return "no floor"
    if len(names) == 1:
        return "floor %s" % names[0]
    return "floors %s and %s" % (", ".join(names[:-1]), names[-1])


def _market_floors_for(md_state: dict, base: dict) -> dict:
    """Floor Packs/Market: what this run's slot sets per floor, resolved for
    shop(): {floor: {"market_gifts": merged tags, "skip_...": bool}}, only
    the floors that set anything."""
    slot = _market_slot_name(md_state)
    floors = (md_state.get("market_floors") or {}).get(slot)
    if slot in PLANNED_SLOTS:
        floors = planned_floor_tags(slot, md_state.get("market_gifts_" + slot),
                                    floors)
    out = {}
    for key, ent in (floors.items() if isinstance(floors, dict) else ()):
        try:
            fl = int(key)
        except (TypeError, ValueError):
            continue
        if not 1 <= fl <= 5 or not isinstance(ent, dict):
            continue
        own = {}
        tags = ent.get("tags")
        if isinstance(tags, dict) and any(tags.get(m) for m in _MARKET_MODES):
            own["market_gifts"] = merge_market_tags(base, tags)
        steps = ent.get("steps")
        for k, v in (steps.items() if isinstance(steps, dict) else ()):
            if k in SHOP_STEP_KEYS and isinstance(v, bool):
                own[k] = v
        if own:
            out[fl] = own
    return out


def build_settings(md_state: dict) -> dict:
    """Build the bot's `settings` dict from the Mirror Dungeon UI state."""
    beh = md_state.get("behaviour", {}) or {}
    grace = md_state.get("grace", {}) or {}
    difficulty = md_state.get("difficulty", "Hard")

    card_order = md_state.get("card") or list(_CARD_ORDER)
    card = [_CARD_ORDER.index(n) for n in card_order if n in _CARD_ORDER]
    if len(card) != 5:
        card = list(_DEFAULT_CARD)

    # Keywordless EGO gift collection was removed from the UI. Empty map so
    # the backend's p.KEYWORDLESS consumers still get the key and iterate nothing.
    keywordless = {}

    # Skill Replacement (per-sinner shop swap), stored by the MD page as
    #   {"active": [...], "order": {name: [swap_key, ...]},
    #    "repeats": {name: {swap_key: cap_per_run}},
    #    "skip_floors": [floor, ...] whose shops take no offer}
    # Passed through unchanged; bot.execute_me deep-copies repeats into
    # SKILL_REPLACE_REMAINING so the in-run counter decrements from the cap.
    skill_replace_raw = md_state.get("skill_replace") or {}
    skill_replace = {
        "active":  list(skill_replace_raw.get("active") or []),
        "order":   dict(skill_replace_raw.get("order")  or {}),
        "repeats": dict(skill_replace_raw.get("repeats") or {}),
        "skip_floors": sorted(skip_floor_set(skill_replace_raw.get("skip_floors"))),
    }

    mkt_ctrl = md_state.get("market_controls") or {}
    # Pack Search fallback (Floor Packs/Market tab): {floor: pack display name} for the
    # floors whose toggle is on and a pack is configured.
    ps_floors = {}
    ps_raw = (md_state.get("pack_search_cfg") or {}).get("floors") or {}
    for k, ent in ps_raw.items():
        try:
            fl = int(k)
        except (TypeError, ValueError):
            continue
        if isinstance(ent, dict) and ent.get("enabled") and ent.get("pack"):
            ps_floors[fl] = str(ent["pack"])
    market_gifts = dict(market_gifts_for(md_state) or {})

    return {
        "bonus": bonus_count(md_state),
        "bank_last": bool(beh.get("bank_last", False)),
        "last_card": bool(beh.get("last_card", False)),
        "restart": bool(beh.get("restart", True)),
        "altf4": (bool(beh.get("altf4", False)), bool(beh.get("altf4", False))),
        "enkephalin": bool(beh.get("enkephalin", True)),
        "skip": bool(beh.get("skip", True)),
        # The Floor Packs/Market tab's per-floor switches decide where Pack Search runs.
        "pack_search": True,
        "pack_search_floors": ps_floors,
        # General-tab numeric inputs (previously saved but never consumed).
        "retry_count": int(md_state.get("retry_count", 0) or 0),
        "pack_refreshes": int(md_state.get("pack_refreshes", 7) if
                              md_state.get("pack_refreshes") is not None else 7),
        "swap_max_energy": bool(beh.get("swap_max_energy", False)),
        "buff": [int(grace.get(name, 0)) for name in _GRACE_ORDER],
        "card": card,
        "wishmaking": bool(beh.get("wishmaking", False)),
        "winrate": bool(beh.get("winrate", False)),
        "infinity": difficulty == "Extreme",
        "keywordless": keywordless,
        # Floor at which Hard becomes active (1 = whole run). build_md_run
        # sets it from a floor's Hard switch.
        "hard_from_floor": 1,
        # Shop / EGO / heal skip flags -> p.SKIP_* in bot.py, gated in shop.py.
        # All default off so the Behaviour panel stays opt-in.
        "skip_restshop":       bool(beh.get("skip_restshop", False)),
        "skip_ego_check":      bool(beh.get("skip_ego_check", False)),
        "skip_ego_fusion":     bool(beh.get("skip_ego_fusion", False)),
        "skip_ego_enhancing":  bool(beh.get("skip_ego_enhancing", False)),
        "skip_ego_buying":     bool(beh.get("skip_ego_buying", False)),
        "skip_sinner_healing": bool(beh.get("skip_sinner_healing", False)),
        "claim_on_defeat":     bool(beh.get("claim_on_defeat", False)),
        # Forfeit run on this floor (Floor Packs/Market): the floors it is on for.
        "forfeit_floors":      sorted(skip_floor_set(md_state.get("forfeit_floors"))),
        "logout_on_finish":    bool(beh.get("logout_on_finish", False)),
        "skill_replace":       skill_replace,
        # Up to 3 EGO gifts to auto-select at run start (gift_catalog names).
        "gift_search":         list(md_state.get("gift_search") or [])[:3],
        # The starter gift picked under BUILD (a catalog name from any
        # keyword's list); empty takes the team keyword's usual row.
        "starter_gift":        str(md_state.get("starter_gift") or ""),
        # Market per-gift tags (keep_fuse/keep_sell/sell/buy, catalog names).
        # Each scripted run has an editable tag slot of its own.
        "market_gifts":        market_gifts,
        # Floor Packs/Market: a floor's own tags and shop steps, laid over
        # the run-wide values by shop() at that floor's visit.
        "market_floors":       _market_floors_for(md_state, market_gifts),
        # What a shop visit does, in order, and how it buys.
        "market_actions":            market_actions(md_state),
        "market_refresh_count":      int(mkt_ctrl.get("refresh_count", 0) or 0),
        "market_refresh_until_cost": bool(mkt_ctrl.get("refresh_until_cost", False)),
        "buy_ego_fuel":              bool(mkt_ctrl.get("buy_ego_fuel", False)),
    }


def shares_tags(md_state: dict) -> bool:
    """Whether every run of the rotation goes for its own team's gifts only:
    the switch is on and the teams' keywords differ."""
    words = {frozenset(a for a in _dict(t).get("affinities") or ()
                       if a in _STATUS_INDEX)
             for t in md_state.get("teams") or ()} - {frozenset()}
    return len(words) > 1 and bool(
        _dict(md_state.get("market_controls")).get("own_keywords"))


def _share_tags(teams: dict, settings: dict):
    """Skip other teams' gifts: every team of the rotation gets the market
    tags without the gifts of a keyword only another team has."""
    from wbcore.market_catalog import tags_without
    words = {key: {_STATUS_ORDER[i].lower() for i in team["affinity"]}
             for key, team in teams.items()}
    every = set().union(*words.values())
    for key, team in teams.items():
        others = every - words[key]
        team["market_gifts"] = tags_without(settings["market_gifts"], others)
        team["market_floors"] = {
            fl: {**own, "market_gifts": tags_without(own["market_gifts"], others)}
            if "market_gifts" in own else own
            for fl, own in settings["market_floors"].items()}


def build_md_run(md_state: dict, sinner_sel: dict, sinner_excl: dict = None):
    """Return (count, teams, settings, hard) for a Mirror Dungeon run, or
    raise ValueError with a user-facing message if config is unusable."""
    # A scripted run ignores the page inputs below.
    build = {SAIKAI_LABEL: _build_saikai_run, HOLLOW_LABEL: _build_hollow_run,
             **{label: partial(_build_floor_run, label=label) for label in _RUN_OWN},
             }.get(scripted_run(md_state))
    if build is not None:
        return build(md_state)

    settings = build_settings(md_state)
    hard = md_state.get("difficulty", "Hard") in ("Hard", "Extreme")
    # A Hard switch on a floor (Floor Packs/Market tab): Normal until then, Hard from it.
    try:
        flip = int(md_state.get("hard_from_floor") or 0)
    except (TypeError, ValueError):
        flip = 0
    if not hard and 1 <= flip <= 5:
        hard = True
        settings["hard_from_floor"] = flip

    priority, avoid = _build_packs(md_state.get("packs", {}),
                                   md_state.get("global_packs", {}))

    teams = {}
    key = 0
    for team in md_state.get("teams", []) or []:
        status = [a for a in team.get("affinities", []) if a in _STATUS_INDEX]
        if not status:
            continue  # a team with no status affinity can't drive gifts
        teams[key] = {
            "affinity": [_STATUS_INDEX[a] for a in status],
            "name": game_name(team.get("ingame"), status[0]),
            "affinity_idx": 0,
            "duplicates": False,
            "sinners": _sinners_for(status[0], sinner_sel),
            "swap_exclude": _swap_exclude_for(status[0], sinner_excl),
            "priority": priority,
            "avoid": avoid,
        }
        key += 1

    if not teams:
        raise ValueError(
            "No runnable team. Add a team with a status type "
            "(Burn, Rupture, Slash, ...) in Mirror Dungeon."
        )
    if shares_tags(md_state):
        _share_tags(teams, settings)

    count = int(md_state.get("run_count", 1) or 1)
    return count, teams, settings, hard


def build_lux_run(mode: str, lux_state: dict, md_state: dict, sinner_sel: dict):
    """Return (count_exp, count_thd, teams, settings, hard) for a Lux run.
    `mode` is 'exp' or 'thread'. Settings come from the MD state (shared)."""
    settings = build_settings(md_state)
    # Thread difficulty is 20/30/40/50/60 (lv{N}.png); EXP stage is 1..9
    # (stage{N}.png). lux.py reads p.LUX_THD_DIFFICULTY / p.LUX_EXP_STAGE.
    try:
        settings["lux_thd_difficulty"] = int(lux_state.get("thd_diff", 40) or 40)
    except (TypeError, ValueError):
        settings["lux_thd_difficulty"] = 40
    try:
        settings["lux_exp_stage"] = int(lux_state.get("exp_stage", 6) or 6)
    except (TypeError, ValueError):
        settings["lux_exp_stage"] = 6

    if mode == "exp":
        affinity, name = lux_state.get("exp_team", "Slash"), lux_state.get("exp_name")
        runs = int(lux_state.get("exp_runs", 1) or 1)
        count_exp, count_thd = runs, 0
    else:
        affinity, name = lux_state.get("thd_team", "Slash"), lux_state.get("thd_name")
        runs = int(lux_state.get("thd_runs", 1) or 1)
        count_exp, count_thd = 0, runs

    aff_idx = _LUX_ORDER.index(affinity) if affinity in _LUX_ORDER else 0
    # Lux team key encodes the affinity (7 + index); team_setup reads the
    # thread team at the second lux key, so a thread run seeds a placeholder
    # EXP key below it.
    #
    # Look the sinner order up by Lux affinity name. Unconditional, since
    # _sinners_for falls back to defaults when there's no entry - this also
    # covers the seven sin affinities an earlier _STATUS_INDEX gate excluded.
    sinners = _sinners_for(affinity, sinner_sel)
    entry = {
        "affinity": [], "affinity_idx": 0, "duplicates": False,
        "name": game_name(name, _LUX_ORDER[aff_idx]),
        "sinners": sinners, "priority": ([], {}), "avoid": ([], {}, {}),
    }
    if mode == "exp":
        teams = {7 + aff_idx: entry}
    else:
        # Two keys so team_setup(index=1) picks the thread team.
        thd_key = 7 + aff_idx if aff_idx > 0 else 8
        teams = {7: dict(entry), thd_key: entry} if thd_key != 7 \
            else {7: entry, 8: dict(entry)}

    hard = False
    return count_exp, count_thd, teams, settings, hard
