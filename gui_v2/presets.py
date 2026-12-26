# SPDX-License-Identifier: GPL-3.0-or-later
"""Ready-made Mirror Dungeon setups for the Basic view: what each needs in
game, and the settings it writes when picked. Applying one puts every
Mirror Dungeon setting back to its default first, so nothing from an
earlier setup carries over, and keeps only the run count."""

from copy import deepcopy

from .run_config import (
    _BULLET_FLOOR_PACKS, _GRACE_ORDER, _MAO_FLOOR_PACKS, _MAO_NORMAL_FLOOR_PACKS,
    _RUN_ALT_PACKS, _SAIKAI_FLOOR_PACKS, _THRILL_FLOOR_PACKS,
    BULLET_LABEL, BULLET_STARTER_GIFT, HOLLOW_LABEL, IDEAL_LABEL, MAO_LABEL,
    MAO_NORMAL_LABEL,
    MAO_STARTER_GIFT, RUN_GRACE_SEEDS, RUN_SEARCH_GIFTS, SAIKAI_LABEL,
    THRILL_LABEL, THRILL_STARTER_GIFT,
    bullet_market_seed, hollow_market_seed, mao_market_seed, swap_seed,
    thrill_market_seed,
)
from .settings import load_section, save_section

_MIRROR = "mirror"
_APP = "app_settings"
_TEAMS = "custom_teams"

# The toggles a run depends on; the others stay at their defaults.
_PLAY = {
    "enkephalin": True, "skip": True, "winrate": True, "wishmaking": False,
    "skip_restshop": False, "skip_ego_check": False, "skip_ego_fusion": False,
    "skip_ego_enhancing": False, "skip_ego_buying": False,
    "skip_sinner_healing": False,
}
_MARKET_CONTROLS = {
    "refresh_count": 1, "refresh_until_cost": False, "buy_ego_fuel": True,
}
_CARD_ORDER = ["Starlight", "Cost", "Cost + Gift", "Gift", "Resource"]

# The owner's pack preferences: the sheet's picks first, the risky packs
# and minibosses kept out, and every Hard pack Farmwatch bosses.
_PACKS_HOLLOW = {
    '1': {"FlatbrokeGamblers": "priority", "AutomatedFactory": "avoid", "TheUnloving": "avoid", "FaithErosion": "avoid"},
    '2': {"AutomatedFactory": "avoid", "TheUnloving": "avoid", "FaithErosion": "avoid", "HellsChicken": "priority", "TobeCrushed": "avoid"},
    '3': {"TobeCrushed": "avoid"},
    '4': {"CrawlingAbyss": "avoid", "CharmWanderDoubt": "avoid", "toClaimTheirBones": "avoid", "TimekillingTime": "avoid", "MurderontheWARPExpress": "avoid", "TheNoonofViolet": "avoid", "FullStoppedbyaBullet": "avoid", "TheDuskofAmber": "avoid", "TreadwheelSloth": "avoid", "VainPride": "avoid"},
    '5': {"TheEvilDefining": "avoid", "TheSurrenderedWitnessing": "avoid", "Textbook": "avoid", "BladeandArtwork": "avoid", "TheUnsevering": "avoid", "TimekillingTime": "avoid", "MurderontheWARPExpress": "avoid", "Line3": "avoid", "Line4Sec3": "avoid", "Line4Sec4": "avoid", "toClaimTheirBonesBokGak": "avoid", "NocturnalSweeping": "avoid", "Line5": "avoid", "TheDuskofAmber": "avoid", "InertSloth": "avoid", "TyrannicalPride": "avoid", "PitifulEnvy": "avoid", "UnrelentingMight": "avoid", "SinkingDeluge": "avoid", "PoisedBreathing": "avoid", "TheUnchanging": "avoid", "ExcessiveGluttony": "avoid"},
}

# SAIKAI's own packs come from its table; only the avoids are here.
_PACKS_SAIKAI = {
    '1': {"AutomatedFactory": "avoid", "FaithErosion": "avoid", "TheUnloving": "avoid"},
    '2': {"AutomatedFactory": "avoid", "EmotionalFlood": "avoid", "FaithErosion": "avoid", "TheUnloving": "avoid", "TobeCrushed": "avoid"},
    '3': {"CharmWanderDoubt": "avoid", "CrawlingAbyss": "avoid", "FullStoppedbyaBullet": "avoid", "TheNoonofViolet": "avoid", "TobeCrushed": "avoid", "TreadwheelSloth": "avoid", "VainPride": "avoid"},
    '4': {"CharmWanderDoubt": "avoid", "CrawlingAbyss": "avoid", "FullStoppedbyaBullet": "avoid", "MurderontheWARPExpress": "avoid", "NocturnalSweeping": "avoid", "PoisedBreathing": "avoid", "SinkingDeluge": "avoid", "TheDuskofAmber": "avoid", "TheEvilDefining": "avoid", "TheNoonofViolet": "avoid", "TheUnchanging": "avoid", "TimekillingTime": "avoid", "TreadwheelSloth": "avoid", "UnrelentingMight": "avoid", "VainPride": "avoid", "toClaimTheirBones": "avoid", "toClaimTheirBonesBokGak": "avoid"},
    '5': {"BladeandArtwork": "avoid", "ExcessiveGluttony": "avoid", "InertSloth": "avoid", "Line4": "avoid", "Line5": "avoid", "MurderontheWARPExpress": "avoid", "NocturnalSweeping": "avoid", "PitifulEnvy": "avoid", "PoisedBreathing": "avoid", "SinkingDeluge": "avoid", "Textbook": "avoid", "TheDuskofAmber": "avoid", "TheEvilDefining": "avoid", "TheSurrenderedWitnessing": "avoid", "TheUnchanging": "avoid", "TheUnsevering": "avoid", "TimekillingTime": "avoid", "TyrannicalPride": "avoid", "UnrelentingMight": "avoid", "toClaimTheirBonesBokGak": "avoid"},
}


def _packs_for(floor_packs: dict, like: dict, leave=(), also=None) -> dict:
    """Each floor's own pack first, then the ones `also` names for it, and the
    packs another run's list avoids there, those in `leave` aside."""
    out = {}
    for floor, (key, _name) in floor_packs.items():
        good = (key, *(also or {}).get(floor, ()))
        out[str(floor)] = {
            **dict.fromkeys(good, "priority"),
            **{pack: state for pack, state in like[str(floor)].items()
               if state == "avoid" and pack not in (*good, *leave)}}
    return out


# Normal up to floor 4 like Hollow, so the same packs are avoided.
_PACKS_MAO_NORMAL = _packs_for(_MAO_NORMAL_FLOOR_PACKS, _PACKS_HOLLOW)

# Hard Mao's packs, and the two lists' avoids on floors that are all Hard.
_PACKS_MAO = {
    '1': {"FlatbrokeGamblers": "priority", "AutomatedFactory": "avoid", "TheUnloving": "avoid", "FaithErosion": "avoid", "TobeCrushed": "avoid"},
    '2': {"HellsChicken": "priority", "AutomatedFactory": "avoid", "TheUnloving": "avoid", "TobeCrushed": "avoid", "EmotionalFlood": "avoid"},
    '3': {"SEA": "priority", "CrawlingAbyss": "avoid", "CharmWanderDoubt": "avoid", "toClaimTheirBones": "avoid", "TheNoonofViolet": "avoid", "FullStoppedbyaBullet": "avoid", "TreadwheelSloth": "avoid", "VainPride": "avoid"},
    '4': {"HatredandDespair": "priority", "TheUnchanging": "avoid", "CrawlingAbyss": "avoid", "TheEvilDefining": "avoid", "CharmWanderDoubt": "avoid", "toClaimTheirBones": "avoid", "TimekillingTime": "avoid", "MurderontheWARPExpress": "avoid", "NocturnalSweeping": "avoid", "TheNoonofViolet": "avoid", "FullStoppedbyaBullet": "avoid", "toClaimTheirBonesBokGak": "avoid", "TheDuskofAmber": "avoid", "TreadwheelSloth": "avoid", "VainPride": "avoid", "UnrelentingMight": "avoid", "SinkingDeluge": "avoid", "PoisedBreathing": "avoid"},
    '5': {"Line2": "priority", "TheUnchanging": "avoid", "TheEvilDefining": "avoid", "TheSurrenderedWitnessing": "avoid", "Textbook": "avoid", "BladeandArtwork": "avoid", "TheUnsevering": "avoid", "TimekillingTime": "avoid", "MurderontheWARPExpress": "avoid", "Line3": "avoid", "Line4Sec3": "avoid", "Line4Sec4": "avoid", "toClaimTheirBonesBokGak": "avoid", "NocturnalSweeping": "avoid", "Line5": "avoid", "TheDuskofAmber": "avoid", "InertSloth": "avoid", "ExcessiveGluttony": "avoid", "TyrannicalPride": "avoid", "PitifulEnvy": "avoid", "UnrelentingMight": "avoid", "SinkingDeluge": "avoid", "PoisedBreathing": "avoid"},
}

# Hard from floor 4 on. Line 3 is the sheet's other pick for floor 5.
_PACKS_BULLET = _packs_for(_BULLET_FLOOR_PACKS, {**_PACKS_HOLLOW, "4": _PACKS_MAO["4"]},
                           leave=("Line3",))
# Hard from floor 1, with S.E.A. as the sheet's other pick for floor 3.
_PACKS_IDEAL = _packs_for(_BULLET_FLOOR_PACKS, _PACKS_MAO, leave=("SEA", "Line3"))
# Normal throughout, and every pack the sheet names for a floor is as good.
_PACKS_THRILL = _packs_for(
    _THRILL_FLOOR_PACKS,
    {**_PACKS_HOLLOW, "5": dict.fromkeys(
        ("CrawlingAbyss", "CharmWanderDoubt", "toClaimTheirBones", "TimekillingTime",
         "MurderontheWARPExpress", "NocturnalSweeping", "TheDuskofAmber", "VainPride"),
        "avoid")},
    also=_RUN_ALT_PACKS[THRILL_LABEL])


MD_FLOORS = 5


def floor_code(mirror: dict) -> str:
    """The floors as players write them: 4N1H is four Normal floors, then
    one Hard; 5N and 5H are all of one kind."""
    difficulty = str(mirror.get("difficulty") or "Normal")
    try:
        flip = int(mirror.get("hard_from_floor") or 0)
    except (TypeError, ValueError):
        flip = 0
    if difficulty != "Normal":
        normal = 0
    elif 1 <= flip <= MD_FLOORS:
        normal = flip - 1
    else:
        normal = MD_FLOORS
    hard = MD_FLOORS - normal
    return ("%dN" % normal if normal else "") + ("%dH" % hard if hard else "")


def _grace(picks: dict) -> dict:
    """Every grace named, so the ones left out switch off."""
    return {name: int(picks.get(name, 0)) for name in _GRACE_ORDER}


def _hollow_tags() -> dict:
    return hollow_market_seed()[0]


def _hollow_floors() -> dict:
    return {"hollow": hollow_market_seed()[1]}


def _bullet_tags() -> dict:
    return bullet_market_seed()[0]


def _bullet_floors() -> dict:
    return {"bullet": bullet_market_seed()[1]}


def _ideal_floors() -> dict:
    return {"ideal": bullet_market_seed()[1]}


def _mao_tags() -> dict:
    return mao_market_seed()[0]


def _mao_floors() -> dict:
    return {"mao": mao_market_seed()[1]}


def _mao_normal_tags() -> dict:
    return mao_market_seed(normal=True)[0]


def _mao_normal_floors() -> dict:
    return {"mao_normal": mao_market_seed(normal=True)[1]}


def _thrill_tags() -> dict:
    return thrill_market_seed()[0]


def _thrill_floors() -> dict:
    return {"thrill": thrill_market_seed()[1]}


def _hunts(floor_packs: dict) -> dict:
    """Pack Search on every floor, for the pack a run wants there."""
    return {"floors": {str(floor): {"enabled": True, "pack": name}
                       for floor, (_key, name) in floor_packs.items()}}


def _saikai_tags() -> dict:
    from wbcore.market_catalog import SAIKAI_MARKET_TAGS
    return {mode: list(names) for mode, names in SAIKAI_MARKET_TAGS.items()}


_SAIKAI_TEAM = ["Ryōshū", "Sinclair", "Hong Lu", "Outis", "Yi Sang",
                "Don Quixote", "Rodion"]
_MAO_TEAM = ["Hong Lu", "Outis", "Meursault", "Ryōshū", "Faust", "Sinclair",
             "Heathcliff"]
_MAO_NORMAL_TEAM = ["Meursault", "Outis", "Ryōshū", "Faust", "Sinclair",
                    "Heathcliff"]
_BULLET_TEAM = ["Yi Sang", "Sinclair", "Hong Lu", "Heathcliff", "Rodion", "Outis",
                "Meursault", "Ryōshū", "Don Quixote", "Ishmael", "Gregor", "Faust"]
_IDEAL_TEAM = ["Yi Sang", "Sinclair", "Outis", "Hong Lu", "Rodion", "Meursault",
               "Heathcliff", "Ishmael", "Ryōshū", "Don Quixote", "Gregor", "Faust"]
_THRILL_TEAM = ["Outis", "Ryōshū", "Yi Sang", "Hong Lu", "Faust", "Don Quixote"]


def _pic(stem, name, req="", notes=""):
    """A unit as the owner's sheet shows it: the card under
    ImageAssets/presets, its name, and the sheet's requirement and notes
    for it."""
    return {"stem": stem, "name": name, "req": req, "notes": notes}


_UT3 = "Lv. 65+ \u00b7 UT 3+"
_HOS_REQ = "Lv. 1+ \u00b7 UT 1+"
_MAO_FAUST = _pic(
    "mao_faust", "Heishou Pack - Mao Branch Adept Faust", _UT3,
    "- UT3+ IS RECOMMENDED for 4-7 Speed Range\n- Stagger at 50% HP\n"
    "- Pierce Neutral")
_ZWEI_FAUST = _pic(
    "zwei_s4_faust", "Zwei Assoc. South Section 4 Faust", _UT3,
    "- UT3+ IS RECOMMENDED for 4-6 Speed Range\n- Stagger at 55% HP\n"
    "- Pierce Neutral")
_RING_FAUST = _pic(
    "ring_apprentice_faust", "The Ring Apprentice Faust", _UT3,
    "- UT3+ IS RECOMMENDED for 3-6 Speed Range\n- Stagger at 50% HP\n"
    "- Pierce Neutral")
_HOLLOW_EGO = _pic(
    "hollow_faust_ego", "Hollow Faust", "UT 3+",
    "- UT4 HIGHLY PREFERRED\n- Make sure to ONLY EQUIP THIS EGO")
_BLADE_RYOSHU = _pic(
    "blade_ryoshu", "Blade of the House of Spiders Ryoshu",
    "Lv. 65+ \u00b7 UT 4+", "- Will be solo-ing the entire dungeon")
_HOS_TEAM = (
    _pic("pinky_apprentice_sinclair", "The Pinky Apprentice Sinclair",
         _HOS_REQ, "- Gives poise count and crit damage up when slimed"),
    _pic("ring_nursefather_hong_lu", "The Ring Nursefather Hong Lu",
         _HOS_REQ, "- Give min/max speed and 10% damage on top of NF buffs"),
    _pic("middle_nursefather_outis", "The Middle Nursefather Outis",
         _HOS_REQ, "- 1 OL when get hit is kinda useless but she's a NF"),
    _pic("index_nursefather_yi_sang", "The Index Nursefather Yi Sang",
         _HOS_REQ,
         "- Make Ryoshu's coin into Unbreakable Coins and +10% damage."),
    _pic("index_apprentice_don_quixote", "The Index Apprentice Don Quixote",
         _HOS_REQ,
         "- Gain 2 Poise when not crit seems useful enough now I guess"),
    _pic("thumb_nursefather_rodion", "The Thumb Nursefather Rodion",
         _HOS_REQ, "- First NF to be slimed so Ryoshu can slime 2 next turn"),
)
_HOS_SUBS = (
    _pic("middle_apprentice_ishmael", "The Middle Apprentice Ishmael",
         _HOS_REQ,
         "- 2 DL and more burn just doesnt cut it compared to others\n"
         "- Counter is annoying"),
    _pic("ring_apprentice_faust", "The Ring Apprentice Faust", _HOS_REQ,
         "- Gives shield (not important anymore)\n"
         "- Clashable guard is annoying"),
    _pic("thumb_apprentice_heathcliff", "The Thumb Apprentice Heathcliff",
         _HOS_REQ,
         "- Tremor Burst on Clash win (kinda good) but requires you to get "
         "that particular gift (kinda bad)"),
)

_MAO_NOTES = (
    "- Great 3/2/4 coinage on Turn 1, easily staggering/one-shotting enemies "
    "on early floors\n"
    "- Deathrite [Haste] stacks enough Rupture Count without Dry-to-the-Bone "
    "Breast")
_MAO_IDS = (
    _pic("hongyuan_hong_lu", "The Lord of Hongyuan Hong Lu",
         "Lv. 1+ \u00b7 UT 2+",
         "- Recommended in MDH for his big S3 damage on bosses\n"
         "- S3 cheats out an extra Mao S3; helps with consistency\n"
         "- LONG ANIMATIONS that make fights take longer"),
    _pic("mao_outis", "Heishou Pack - Mao Branch Outis",
         "Lv. 1+ \u00b7 UT 3+", _MAO_NOTES + "\n"
         "- Gloom S3, which applies the most Rupture with Thunderbranch\n"
         "- The fastest animations out of the 3 Mao IDs"),
    _pic("si_adept_meursault", "Heishou Pack - Si Branch Adept Meursault",
         "Lv. 1+ \u00b7 UT 1+",
         "- Great 2/3/4 coinage\n- Good Rupture infliction\n"
         "- Great Slash generalist"),
    _pic("mao_ryoshu", "Heishou Pack - Mao Branch Ryoshu",
         "Lv. 1+ \u00b7 UT 3+", _MAO_NOTES),
    _pic("mao_faust", "Heishou Pack - Mao Branch Adept Faust",
         "Lv. 1+ \u00b7 UT 3+", _MAO_NOTES),
    _pic("drunken_palm_sinclair", "Night Drifter of the Drunken Palm Sinclair",
         "Lv. 1+ \u00b7 UT 2+",
         "- Combat Passive provides REALLY strong buffs for the entire team\n"
         "- Chance for 4-coin S2!\n- Amazing Slash generalist"),
    _pic("you_adept_heathcliff", "Heishou Pack - You Branch Adept Heathcliff",
         "Lv. 1+ \u00b7 UT 1+",
         "- Amazing 3/3 coinage to proc Rupture a lot\n"
         "- Great Slash generalist"),
)
_MAO_SUBS = (
    _pic("you_branch_sinclair", "Heishou Pack - You Branch Sinclair",
         "Lv. 1+ \u00b7 UT 1+",
         "- Amazing 3/3 coinage to proc Rupture a lot\n"
         "- Great Slash generalist"),
    _pic("thumb_nursefather_rodion", "The Thumb Nursefather Rodion",
         "Lv. 1+ \u00b7 UT 3+",
         "- A perfect example of Rupture infliction being optional!\n"
         "- Insane 4/5/6 coinage on RR2 versus Sign of Roses\n"
         "- Great Slash generalist"),
    _pic("thumb_apprentice_heathcliff", "The Thumb Apprentice Heathcliff",
         "Lv. 1+ \u00b7 UT 3+",
         "- Very high 4/5/5 coinage with Thumb Rodion\n"
         "- Good Slash generalist"),
    _pic("si_branch_gregor", "Heishou Pack - Si Branch Gregor",
         "Lv. 1+ \u00b7 UT 1+",
         "- Great Slash generalist\n- Good 2/3 coinage\n"
         "- S3 is very convenient for Event Node Skill Checks"),
    _pic("devyat_s3_rodion", "Devyat' Assoc. North Section 3 Rodion",
         "Lv. 1+ \u00b7 UT 1+",
         "- Great Slash generalist\n"
         "- S3 will reuse on a 15/3 stack; very easy to setup!\n"
         "- Great 2/3/4 coinage"),
)
_LASSO_EGO = _pic(
    "lasso_faust_ego", "Lasso Faust", "(OPTIONAL) \u00b7 TS 1+",
    "- 3 Atk Weight at TS4, which is a great Chicken Killer\n"
    "- Great Rupture infliction!")
_MAO_EGO = (
    "E.G.O",
    "Everything listed here is OPTIONAL! The strat STILL WORKS "
    "without these egos!\n\nEquip 2+ TS4 Tears of the Tarnished "
    "Blood EGOs (Hong Lu, Sinclair, Ishmael) for powerful Synergy "
    "buffs for TWA/G IDs!", (_LASSO_EGO,))
_MAO_SWAPS_IN = (
    "NOT ORDERED. NOT EXHAUSTIVE. Pick ANY \"Viable Substitute\" "
    "from your own IDs!\n- Slash for early floors and Talisman "
    "Bundle\n- High coinage to proc Rupture many times\n- Rupture "
    "is optional!")
_MAO_NORMAL_IDS = (
    _pic("si_adept_meursault", "Heishou Pack - Si Branch Adept Meursault",
         "Lv. 1+ \u00b7 UT 1+",
         "- Slotted first for less multi-slot delay\n"
         "- Great 2/3/4 coinage\n- Good Rupture infliction\n"
         "- Great Slash generalist"),
    *(unit for unit in _MAO_IDS
      if unit["stem"] not in ("hongyuan_hong_lu", "si_adept_meursault")))
_MAO_NORMAL_SUBS = (
    _pic("hongyuan_hong_lu", "The Lord of Hongyuan Hong Lu",
         "Lv. 1+ \u00b7 UT 2+",
         "- If using this ID, order Outis FIRST to give her Exalted Command\n"
         "- S3 cheats out an extra Mao S3; helps with consistency\n"
         "- LONG ANIMATIONS that make fights take longer"),
    *_MAO_SUBS)

_LV1, _LV65 = "Lv. 1+ \u00b7 UT 1+", "Lv. 65+ \u00b7 UT 3+"
_LCB_SINCLAIR = _pic(
    "lcb_sinclair", "LCB Sinner Sinclair", _LV1,
    "- Pride Fatal with Branch of Knowledge (ZAYIN EGO)\n- Pierce Fatal\n"
    "- Pride S1, Wrath S2\n- Pride Def")
_SEVEN_YI_SANG = _pic(
    "seven_s6_yi_sang", "Seven Assoc. South Section 6 Yi Sang", _LV65,
    "- UT3 PREFERRED (5~8 spd)\n- Alternatives: ANY 4 min. speed IDs preferred!\n"
    "- DO NOT use IDs w/ Clashable Def. Skills")
_BULLET_IDS = (
    _pic("lcb_yi_sang", "LCB Sinner Yi Sang", _LV65,
         "- Great 4~8 Speed!\n- Remember to Only Equip Fell Bullet EGO\n"
         "- See UPGRADES for other viable Yi Sang IDs!"),
    _pic("lcb_faust", "Any Faust", _LV1,
         "- ONLY EQUIP Hollow EGO\n- 4 min. speed is OPTIONAL but helps with "
         "consistency!"),
    _LCB_SINCLAIR,
    _pic("lcb_meursault", "LCB Sinner Meursault", _LV1,
         "- Pierce Fatal\n- Unfortunately Pride Resist\n- Valid \"Skill Checker\"\n"
         "- You can also use LCB Rodion (less consistent)"),
)
_BULLET_UPGRADES = (
    _pic("dawn_faust", "Dawn Office Fixer Faust", _LV1,
         "- Pierce Fatal, doubling as a great Fell Bullet sac!\n- Pride S1, Wrath S3\n"
         "- Alternatives: Mao, Seven, Grip, Zwei, Ring, etc."),
    _SEVEN_YI_SANG,
    _pic("s_corp_hong_lu", "S Corp. Ch'unokkun Hong Lu", _LV1,
         "- Pride Fatal with Repudiation (ZAYIN EGO)\n- Pierce Fatal.\n"
         "- Pride Def. at UT1\n- Alternatives: Liu, Dieci, R"),
    _pic("blade_lineage_outis", "Blade Lineage Salsu Outis", "Lv. 1+ \u00b7 UT 4",
         "- Pride Neutral with Scissors (ZAYIN EGO)\n- Pierce Fatal\n"
         "- Wrath S1, Pride Def. @UT4\n- Alternatives: Wcorp, Butler"),
    _pic("oufi_s3_heathcliff", "\u00d6ufi Assoc. South Section 3 Heathcliff",
         "Lv. 1+ \u00b7 UT 4",
         "- Pride Neutral\n- Pierce Fatal\n- Pride Def. at UT4\n"
         "- Alternatives: Shi, MCrack"),
)
_ZAYINS = (
    "Remember to equip the ZAYIN EGOs that increase Pride damage taken! (it's okay "
    "if you don't have them!)\n\nBranch of Knowledge Sinclair, Repudiation Hong Lu, "
    "Scissors Outis, Into the Sunset Rodion")
_BULLET_EGO = (
    "E.G.O", _ZAYINS, (
        _pic("hollow_faust_ego", "Hollow Faust", "TS 1+",
             "- For this strat, this EGO is functional at TS1\n"
             "- Used on Early Floors to help farm Wrath for Fell Bullet"),
        _pic("fell_bullet_yi_sang_ego", "Fell Bullet Yi Sang", "TS 4",
             "- Yes, TS4 is mandatory.\n- Much faster animation than Hollow Faust\n"
             "- Can be spammed multiple times in multi-wave fights")))
_IDEAL_IDS = (
    _pic("pequod_yi_sang", "The Pequod First Mate Yi Sang", "Lv. 65+ \u00b7 UT 4",
         "- Has Pride Evade and decent (4-7) speed.\n"
         "- Remember to Only Equip Fell Bullet EGO."),
    _pic("blade_lineage_sinclair", "Blade Lineage Salsu Sinclair", "Lv. 16- \u00b7 UT 1+",
         "- Needs to be level 16 or lower to be a sac.\n- Can guarantee getting "
         "Wrath for early game but will struggle for Pride res."),
    _pic("blade_lineage_outis", "Blade Lineage Salsu Outis", "Lv. 23- \u00b7 UT 4",
         "- Needs to be under level 23 (20 without Scissors) to be a sac.\n"
         "- Has Wrath S1 and Pride Evade for torn memory."),
    _pic("dieci_s4_hong_lu", "Dieci Assoc. South Section 4 Hong Lu",
         "Lv. 21- \u00b7 UT 1+",
         "- Really wants Repudiation.\n- Needs to be level 21 or lower to be a "
         "sac.\n- Only has Wrath S1 so it's a gamble to get them."),
)
_IDEAL_SUBS = (
    _pic("lcb_sinclair", "LCB Sinner Sinclair", "Lv. 61- \u00b7 UT 1+",
         "- Sinclair is mandatory.\n- Literal Twink (low HP)\n- Helps with Pride "
         "res but can't guarantee Wrath.\n- FREE ID."),
    _pic("liu_s4_ryoshu", "Liu Assoc. South Section 4 Ryoshu", "UT 4",
         "- Has a wrath S2 & Guard\n- Doesn't generate Pride."),
    _pic("reindeer_hong_lu", "R Corp. 4th Pack Reindeer Hong Lu", "UT 1+",
         "- Repudiation is needed.\n- Doesn't help with resources, but increases "
         "damage on bosses as a Sac.\n- Alternative: Liu"),
    _pic("seven_s6_yi_sang", "Seven Assoc. South Section 6 Yi Sang", _LV65,
         "- The fastest Yi Sang.\n- Can't help generate Wrath or Pride at all.\n"
         "- Alternative: LCB, 4 minimum speed Yi Sangs."),
    _pic("w_corp_outis", "W Corp. L3 Cleanup Captain Outis", "UT 4",
         "- Doesn't generate wrath.\n- Has Pride Guard.\n"
         "- Helps with Torn Memory without using EGO."),
    _pic("oufi_s3_heathcliff", "\u00d6ufi Assoc. South Section 3 Heathcliff", "UT 4",
         "- Doesn't generate wrath.\n- Has Pride Guard.\n"
         "- Helps with Torn Memory without using EGO."),
)
_IDEAL_EGO = (
    "E.G.O", _ZAYINS, (
        _pic("fell_bullet_yi_sang_ego", "Fell Bullet Yi Sang", "TS 4",
             "- Yes, TS4 is mandatory.\n- Only equip this EGO on Yi Sang.\n"
             "- Deal a lot of damage on Turn 1 when Overclocked."),))

_FREE = "Lv. 1+ \u00b7 UT 3+"
_THRILL_IDS = (
    _pic("lcb_outis", "LCB Sinner Outis", _FREE,
         "- Has Evade\n- Usually most damage among the LCB IDs\n"
         "- S3 rolls high for consistent Event Node Skill Checks"),
    _pic("lcb_ryoshu", "LCB Sinner Ryoshu", _FREE,
         "- Has Evade\n- Usually 2nd most damage among the LCB IDs\n"
         "- S3 does incredible damage"),
    _pic("lcb_yi_sang", "LCB Sinner Yi Sang", _FREE,
         "- Has Guard\n- Decent damage among the LCB IDs\n- S3 does solid damage"),
    _pic("lcb_hong_lu", "LCB Sinner Hong Lu", _FREE,
         "- Has Evade\n- Decent damage among the LCB IDs"),
    _pic("lcb_faust", "LCB Sinner Faust", _FREE,
         "- Has Evade (we ran out of good LCB IDs)\n"
         "- Decent clashing among the LCB IDs\n- Mediocre damage..."),
    _pic("lcb_don_quixote", "LCB Sinner Don Quixote", _FREE,
         "- Has Evade (we ran out of good LCB IDs)\n- Mediocre damage..."),
)
_THRILL_UPGRADES = (
    _pic("evade_skill", "ANY ID with an Evade", _LV1,
         "- Evades provide the most SURVIVABILITY later on!\n"
         "- You can use any modern ID that does decent damage."),
    _pic("guard_skill", "ANY ID with a Guard", _LV1,
         "- Guards are servicable for this, but may stagger or die!\n"
         "- You can use any modern ID that does decent damage"),
)
_THRILL_NOT = (
    _pic("counter_skill", "IDs with Counters of any kind", "",
         "- Counters don't provide defensive benefits\n"
         "- The attack wastes time and reduces Thrill's damage output."),
    _pic("clashable_guard_skill", "IDs with Clashable Guards", "",
         "- Clashable Guards don't provide defensive benefits\n"
         "- The clash wastes time and doesn't do anything useful."),
)

PRESETS = (
    {
        "key": "hollow",
        "title": "Hollow",
        "starlight": "-22.81",
        "tagline": (
            "This new farming strategy has very cheap investment requirements, "
            "and competitively fast as well! The caveat is that this strategy "
            "is Starlight Negative.\n\nThis strat can be slightly Starlight "
            "Positive when ran in full MDH!"),
        "needs": (
            ("Identities",
             "Yes, you just need a single Faust. Only field her solo, and "
             "rotate all other Sinners for Rest Bonus.", (_MAO_FAUST,)),
            ("Substitutes",
             "We want a fast & tanky Faust ID that has:\n- High speed ranges "
             "help us attack first and not lose time tanking unopposed "
             "attacks from the enemy.\n- Good Defense, including a high HP "
             "pool, a low stagger bar, and being Pierce Normal/Ineff.\n\n"
             "These above is so that we have a Faust that is durable enough "
             "to not get staggered on the Floor 4 Boss versus KoD.",
             (_ZWEI_FAUST, _RING_FAUST)),
            ("E.G.O", "", (_HOLLOW_EGO,)),
        ),
        "mirror": {
            "difficulty": "Normal",
            "hard_from_floor": 5,
            "custom_run": True,
            "custom_strategy": HOLLOW_LABEL,
            "starter_gift": "Torn Bandolier",
            "gift_search": ["Sharp Needle & Thread", "Grand Welcome"],
            "market_gifts_hollow": _hollow_tags,
            "market_floors": _hollow_floors,
            "market_controls": _MARKET_CONTROLS,
            "behaviour": {**_PLAY, "swap_max_energy": True},
            "grace_slots": {"hollow": _grace(RUN_GRACE_SEEDS["hollow"])},
            "grace": _grace(RUN_GRACE_SEEDS["hollow"]),
            "card": _CARD_ORDER,
            "packs": _PACKS_HOLLOW,
            "global_packs": {},
            "pack_search_cfg": {"floors": {
                "1": {"enabled": False, "pack": ""},
                "2": {"enabled": False, "pack": ""},
                "3": {"enabled": True, "pack": 'To be Cleaved'},
                "4": {"enabled": True, "pack": 'Hatred and Despair'},
                "5": {"enabled": True, "pack": 'Line 2'},
            }},
        },
        "teams": {
            "Hollow": {
                "order": ["Hong Lu", "Yi Sang", "Rodion", "Heathcliff", "Sinclair", "Ryōshū", "Don Quixote"],
                "exclude": ["Faust"],
                "exclude_set": True,
                "keyword": "Rupture",
                "heal": "Hong Lu",
            },
        },
    },
    {
        "key": "saikai",
        "title": "SAIKAI",
        "starlight": "+33",
        "tagline": (
            "Abusing House of Spider Ryoshu with her new ego gift, we can "
            "achieve crazy times with minimum effort with her technically the "
            "only one on the field. The team need at least 3 House of Spiders "
            "allies to be slimed off but the recommended amount is 6."),
        "needs": (
            ("Identities", "", (_BLADE_RYOSHU,) + _HOS_TEAM),
            ("Substitutes",
             "YOU CAN USE ANY OF THE 6 HOS ID + RYOSHU FOR THE TEAM. ALTHOUGH "
             "AT LEAST YOU NEED 1 NURSEFATHER ID SO YOU CAN SLIME 2 UNITS EACH "
             "TURN INSTEAD OF 1 AFTER SLIMING SAID NF ID.\n\nNursefathers are "
             "preferred due to them giving more bonus.", _HOS_SUBS),
        ),
        "mirror": {
            "difficulty": "Normal",
            "hard_from_floor": 4,
            "custom_run": True,
            "custom_strategy": SAIKAI_LABEL,
            "starter_gift": "Stone Tomb",
            "gift_search": ["Spiderweb Entangled in Red"],
            "market_gifts_saikai": _saikai_tags,
            "market_floors": {"saikai": {}},
            "market_controls": _MARKET_CONTROLS,
            "behaviour": {**_PLAY, "swap_max_energy": False},
            "grace_slots": {"normal": _grace({
                "Star of the Beginning": 1, "Interstellar Travel": 1,
                "Star Shower": 1})},
            "grace": _grace({
                "Star of the Beginning": 1, "Interstellar Travel": 1,
                "Star Shower": 1}),
            "card": _CARD_ORDER,
            "packs": _packs_for(_SAIKAI_FLOOR_PACKS, _PACKS_SAIKAI),
            "global_packs": {},
            "skill_replace": swap_seed("saikai"),
            "pack_search_cfg": _hunts(_SAIKAI_FLOOR_PACKS),
        },
        "teams": {
            "SAIKAI": {
                "order": _SAIKAI_TEAM,
                "exclude": _SAIKAI_TEAM,
                "keyword": "Poise",
                "s3_only": True,
            },
        },
    },
    {
        "key": "bullet",
        "title": "Bullet Hell",
        "starlight": "+8.28 to +18.28",
        "tagline": (
            "THE fastest MD 5F strategy; BULLET HELL is a combination of RABBIT "
            "HOLE and IDEAL, combining the best of both worlds! Hollow Faust is "
            "self-sufficient on early floors, removing the finnicky beginning of "
            "IDEAL that required Wrath generators and low level sacs. Fell Bullet "
            "Yi Sang enables an alternative routing starting from Floor 3 that "
            "results in faster Boss kills with lower gift requirements than RABBIT "
            "HOLE's later floors.\n\nIt's even... STARLIGHT POSITIVE?!"),
        "needs": (
            ("Identities",
             "Faust does floors 1 and 2 alone. From floor 3 on all 12 Sinners go to "
             "the bosses, so these belong in the team from the start.\n\nThe IDs "
             "chosen here are not OPTIMAL, but they are the most ACCESSIBLE. You can "
             "upgrade them by looking at the UPGRADES below!", _BULLET_IDS),
            ("Upgrades",
             "THE BEST 3 ARE: Seven Yi Sang, LCB Sinclair, Scorp Hong Lu (with "
             "Repudiation). If you plan on running this strat long term, it's worth "
             "it to shard Seven Yi Sang! His 5~8 speed at UT3+ helps A LOT with "
             "consistency!\n\n- DO NOT BRING ANY IDs WITH CLASHABLE DEF. SKILLS "
             "(except S Corp. Hong Lu)\n- DO NOT BRING ANY IDs THAT CANNOT BE KILLED "
             "(aka. Unrelenting)", _BULLET_UPGRADES),
            _BULLET_EGO,
        ),
        "mirror": {
            "difficulty": "Normal",
            "hard_from_floor": 4,
            "custom_run": True,
            "custom_strategy": BULLET_LABEL,
            "starter_gift": BULLET_STARTER_GIFT,
            "gift_search": list(RUN_SEARCH_GIFTS[BULLET_LABEL]),
            "market_gifts_bullet": _bullet_tags,
            "market_floors": _bullet_floors,
            "market_controls": _MARKET_CONTROLS,
            "behaviour": {**_PLAY, "winrate": False, "swap_max_energy": True},
            "grace_slots": {"bullet": _grace(RUN_GRACE_SEEDS["bullet"])},
            "grace": _grace(RUN_GRACE_SEEDS["bullet"]),
            "card": _CARD_ORDER,
            "packs": _PACKS_BULLET,
            "global_packs": {},
            "pack_search_cfg": _hunts(_BULLET_FLOOR_PACKS),
        },
        "teams": {
            "Bullet Hell": {
                "order": _BULLET_TEAM,
                "exclude": ["Yi Sang", "Faust", "Sinclair", "Hong Lu", "Meursault",
                            "Outis", "Heathcliff", "Rodion"],
                "keyword": "E.G.O Gear",
                "heal": "Meursault",
            },
        },
    },
    {
        "key": "ideal",
        "title": "Ideal",
        "starlight": "-5.07 to +23.93",
        "tagline": (
            "The Grandfather of the EGO Spam strategy. Ideal is still doable, and "
            "still one of the fastest strat you can do because of Grand Welcome and "
            "Sharp Needle & Thread.\n\nWith the addition of Repudiation Hong Lu, it "
            "has now been fixed to have a specific team (BiS Team) and you can "
            "adjust accordingly from there. It is still sadly MDH only strat so you "
            "still need your IDs to be low leveled (but not that low, i promise!)."),
        "needs": (
            ("Identities",
             "These 4 are the \"Permanent BIS IDs\" for the strat and you still need "
             "(rotating) at least 7 IDs for this team.\n\nThese are some of the "
             "MANDATORY REQUIREMENTS:\n- Need at least 2 Wrath and 1 Pride "
             "generating IDs for Floor 1 Node 1.\n- Have at least (total) 6 Pierce "
             "Fatal IDs.\n- ONLY Need 3 IDs with HP under certain Threshold.\n- NO "
             "CLASHABLE DEFENSIVE SKILL IDs.\n\n- For Sinclair and Hong Lu (with "
             "Repudiation) with x2 Pierce, you want them to be under 134 HP.\n- For "
             "IDs with Pride Defensive skills and x1 Pride x2 Pierce, you want them "
             "to be under 148 HP, with x0.75 Pride under 141 HP.\n- For IDs with x1 "
             "Pride x2 Pierce, you want them to be under 99 HP, with x0.75 Pride "
             "under 94 HP.", _IDEAL_IDS),
            ("Substitutes",
             "NOT ORDERED. NOT EXHAUSTIVE. (There are more viable substitutes than "
             "shown here!)\n\n- Pierce fatal preferred.\n- MAX LEVEL are based on "
             "the requirement above!\n- No Clashable Defensive Skills AT ALL.",
             _IDEAL_SUBS),
            _IDEAL_EGO,
        ),
        "mirror": {
            "difficulty": "Hard",
            "hard_from_floor": 1,
            "custom_run": True,
            "custom_strategy": IDEAL_LABEL,
            "starter_gift": BULLET_STARTER_GIFT,
            "gift_search": list(RUN_SEARCH_GIFTS[IDEAL_LABEL]),
            "market_gifts_ideal": _bullet_tags,
            "market_floors": _ideal_floors,
            "market_controls": _MARKET_CONTROLS,
            "behaviour": {**_PLAY, "winrate": False, "swap_max_energy": True},
            "grace_slots": {"ideal": _grace(RUN_GRACE_SEEDS["ideal"])},
            "grace": _grace(RUN_GRACE_SEEDS["ideal"]),
            "card": _CARD_ORDER,
            "packs": _PACKS_IDEAL,
            "global_packs": {},
            "pack_search_cfg": _hunts(_BULLET_FLOOR_PACKS),
        },
        "teams": {
            "Ideal": {
                "order": _IDEAL_TEAM,
                "exclude": ["Yi Sang", "Sinclair", "Outis", "Hong Lu", "Rodion",
                            "Meursault", "Heathcliff", "Ryōshū", "Ishmael"],
                "keyword": "Ammo",
            },
        },
    },
    {
        "key": "mao_normal",
        "title": "Mao Normal",
        "starlight": "-0.96 to +7.04",
        "tagline": (
            "NO EGO. NO CHICKEN BREAST.\nIf you're sick of holding down your "
            "mouse button playing Rabbit Hole, this team can offer similarly "
            "competitive times while being noticeably more comfortable to "
            "play~\n\nThe Mao Bolus EGO Gift allows us to use the Mao "
            "Branch's powerful coin reuses on Turn 1.\nAll of the Heishou are "
            "strong mono-slash units, capable of quickly clearing the early "
            "floors.\nOn Bosses, Rupture Count is upkept with Deathrite - "
            "Haste, and the lackluster Rupture infliction from the Heishou IDs "
            "is made up from the various Rupture EGO Gifts."),
        "needs": (
            ("Identities",
             "Driftclair's buffs are so powerful that we only need 6 IDs! This "
             "helps with Starlight as well!\n\nIf you don't have Driftclair, "
             "consider slotting a 7th ID. Pick ANYONE from the substitutes!",
             _MAO_NORMAL_IDS),
            ("Substitutes", _MAO_SWAPS_IN, _MAO_NORMAL_SUBS),
            _MAO_EGO,
        ),
        "mirror": {
            "difficulty": "Normal",
            "hard_from_floor": 5,
            "custom_run": True,
            "custom_strategy": MAO_NORMAL_LABEL,
            "starter_gift": MAO_STARTER_GIFT,
            "gift_search": list(RUN_SEARCH_GIFTS[MAO_NORMAL_LABEL]),
            "market_gifts_mao_normal": _mao_normal_tags,
            "market_floors": _mao_normal_floors,
            "market_controls": _MARKET_CONTROLS,
            "behaviour": {**_PLAY, "winrate": False, "swap_max_energy": True},
            "skill_replace": swap_seed("mao_normal"),
            "grace_slots": {"mao_normal": _grace(RUN_GRACE_SEEDS["mao_normal"])},
            "grace": _grace(RUN_GRACE_SEEDS["mao_normal"]),
            "card": _CARD_ORDER,
            "packs": _PACKS_MAO_NORMAL,
            "global_packs": {},
            "pack_search_cfg": _hunts(_MAO_NORMAL_FLOOR_PACKS),
        },
        "teams": {
            "Mao Normal": {
                "order": _MAO_NORMAL_TEAM,
                "exclude": _MAO_TEAM,
                "keyword": "Rupture",
            },
        },
    },
    {
        "key": "mao",
        "title": "Hard Mao",
        "starlight": "+27.78",
        "tagline": (
            "NO EGO. NO CHICKEN BREAST.\nIf you're sick of holding down your "
            "mouse button playing Rabbit Hole, this team can offer similarly "
            "competitive times while being noticeably more comfortable to "
            "play~\n\nThe Mao Bolus EGO Gift allows us to use the Mao "
            "Branch's powerful coin reuses on Turn 1.\n\nPLEASE ONLY DO THIS "
            "FOR YOUR WEEKLY BONUS, NOT FARMING. Full MDH is possible with "
            "this team, but the route is a lot slower!"),
        "needs": (
            ("Identities",
             "Bring a 7th ID on MDH so that you're more likely to kill bosses "
             "on Turn 1. It'll also help a bit with clearing early floors.",
             _MAO_IDS),
            ("Substitutes", _MAO_SWAPS_IN, _MAO_SUBS),
            _MAO_EGO,
        ),
        "mirror": {
            "difficulty": "Hard",
            "hard_from_floor": 1,
            "custom_run": True,
            "custom_strategy": MAO_LABEL,
            "starter_gift": MAO_STARTER_GIFT,
            "gift_search": list(RUN_SEARCH_GIFTS[MAO_LABEL]),
            "market_gifts_mao": _mao_tags,
            "market_floors": _mao_floors,
            "market_controls": _MARKET_CONTROLS,
            "behaviour": {**_PLAY, "winrate": False, "swap_max_energy": True},
            "skill_replace": swap_seed("mao"),
            "grace_slots": {"mao": _grace(RUN_GRACE_SEEDS["mao"])},
            "grace": _grace(RUN_GRACE_SEEDS["mao"]),
            "card": _CARD_ORDER,
            "packs": _PACKS_MAO,
            "global_packs": {},
            "pack_search_cfg": _hunts(_MAO_FLOOR_PACKS),
        },
        "teams": {
            "Hard Mao": {
                "order": _MAO_TEAM,
                "exclude": _MAO_TEAM,
                "keyword": "Rupture",
            },
        },
    },
    {
        "key": "thrill",
        "title": "Thrillvade",
        "starlight": "+15.24",
        "tagline": (
            "If you do not have MDH unlocked, this will be your fastest farming "
            "strategy. This strat is the bare minimum speedrun strategy that "
            "requires ZERO investment on IDs and EGOs. ANYONE can use this team "
            "and start farming crates immediately.\n\nHowever, it is in your best "
            "interest to \"graduate\" from this strategy ASAP by clearing Canto 9 "
            "to unlock MDH!"),
        "needs": (
            ("Identities",
             "The IDs here are the bare minimum. Check the UPGRADES below for some "
             "IDs that can make your runs faster!\n\nOnly 6 IDs are fielded because "
             "most fights only have 6 enemies. Fielding a 7th ID will just slow you "
             "down, and has worse Starlight economy.", _THRILL_IDS),
            ("Upgrades",
             "IDs that improve speed/consistency!\n\n- Avoid IDs that have a Counter "
             "or a Clashable Guard!\n- Otherwise, you can use ANY ID with decent "
             "damage.\n\n- Match attack types & enemy weaknesses if possible! This "
             "will help speed up Floor 1! For example, fielding mostly Slash IDs and "
             "picking Flat-broke Gamblers Floor 1, a pack with primarily Slash Fatal "
             "enemies.", _THRILL_UPGRADES),
            ("DO NOT use", "", _THRILL_NOT),
        ),
        "mirror": {
            "difficulty": "Normal",
            "hard_from_floor": 0,
            "custom_run": True,
            "custom_strategy": THRILL_LABEL,
            "starter_gift": THRILL_STARTER_GIFT,
            "gift_search": [],
            "market_gifts_thrill": _thrill_tags,
            "market_floors": _thrill_floors,
            "market_controls": _MARKET_CONTROLS,
            "behaviour": {**_PLAY, "winrate": False, "swap_max_energy": True},
            "grace_slots": {"thrill": _grace(RUN_GRACE_SEEDS["thrill"])},
            "grace": _grace(RUN_GRACE_SEEDS["thrill"]),
            "card": _CARD_ORDER,
            "packs": _PACKS_THRILL,
            "global_packs": {},
            "pack_search_cfg": _hunts(_THRILL_FLOOR_PACKS),
        },
        "teams": {
            "Thrillvade": {
                "order": _THRILL_TEAM,
                "exclude": _THRILL_TEAM,
                "keyword": "Limbus Company",
            },
        },
    },
)


def get(key: str):
    for preset in PRESETS:
        if preset["key"] == key:
            return preset
    return None


def active(custom_run: bool, strategy: str):
    """The preset whose run the custom run controls have selected."""
    if not custom_run:
        return None
    for preset in PRESETS:
        if preset["mirror"]["custom_strategy"] == strategy:
            return preset["key"]
    return None


def default_team(run: str) -> dict:
    """The owner's team for a scripted run: what an order left empty on the
    Settings card falls back to."""
    for preset in PRESETS:
        team = preset["teams"].get(run)
        if team is not None:
            return deepcopy(team)
    return {}


def mirror_of(preset: dict, defaults: dict) -> dict:
    """The Mirror Dungeon settings of a preset, written over `defaults`, those
    of a fresh install."""
    mirror = deepcopy(defaults)
    for name, value in preset["mirror"].items():
        value = deepcopy(value() if callable(value) else value)
        current = mirror.get(name)
        if isinstance(value, dict) and isinstance(current, dict):
            value = {**current, **value}
        mirror[name] = value
    return mirror


def apply(key: str, defaults: dict) -> bool:
    """Write the preset into the saved settings over `defaults`, the
    Mirror Dungeon settings of a fresh install, keeping the run count, and
    replace its run's team card. The pages re-read them afterwards (the
    shell does that on the page's config_loaded)."""
    preset = get(key)
    if preset is None:
        return False
    mirror = mirror_of(preset, defaults)
    saved = load_section(_MIRROR) or {}
    if "run_count" in saved and "run_count" not in preset["mirror"]:
        mirror["run_count"] = saved["run_count"]
    save_section(_MIRROR, mirror)
    app = dict(load_section(_APP) or {})
    teams = dict(app.get(_TEAMS) or app.get("saikai_thrill") or {})
    for run, team in preset["teams"].items():
        teams[run] = {**deepcopy(team), "configured": False}
    app[_TEAMS] = teams
    save_section(_APP, app)
    return True
