# SPDX-License-Identifier: GPL-3.0-or-later
"""Catalog of market gift templates.

Two template sets, both kept out of the global PTH (which only walks
ImageAssets/UI):
- ImageAssets/egogifts: less-cropped 89x88 thumbnails. Used for the config UI
  and for sell/fuse identification in the fuse/sell menus.
- ImageAssets/markettemplates: tight 48x48 crops. Used for buy identification
  on the shop's buy shelf.

Indexed by display name, with keyword and tier (I-V). The two sets are unioned;
the egogifts thumbnail is preferred for display where present.
"""
from __future__ import annotations

import os

from .utils.paths import BASE_PATH

_TIERS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}
_EX_TIER = 6   # the EX (extreme) gift folder, shown above the numbered tiers
_CATALOG = None


def _egogifts_dir() -> str:
    return os.path.join(BASE_PATH, "ImageAssets", "egogifts")


def _market_dir() -> str:
    return os.path.join(BASE_PATH, "ImageAssets", "markettemplates")


def _scan(base: str) -> dict:
    """{name: {keyword, tier, path}} from <base>/<keyword>/<I..V>/<name>.png."""
    out: dict = {}
    if not os.path.isdir(base):
        return out
    for keyword in sorted(os.listdir(base)):
        kw_dir = os.path.join(base, keyword)
        if not os.path.isdir(kw_dir):
            continue
        if keyword == "EX":
            # Extreme gift(s) sit directly in EX/ (no tier subdir); surface them
            # under keywordless at the top "EX" tier.
            for file in sorted(os.listdir(kw_dir)):
                if file.lower().endswith(".png"):
                    name = os.path.splitext(file)[0]
                    out[name] = {
                        "keyword": "keywordless", "tier": _EX_TIER,
                        "path": os.path.join(kw_dir, file).replace("\\", "/"),
                    }
            continue
        for roman, tier in _TIERS.items():
            tier_dir = os.path.join(kw_dir, roman)
            if not os.path.isdir(tier_dir):
                continue
            for file in sorted(os.listdir(tier_dir)):
                if not file.lower().endswith(".png"):
                    continue
                name = os.path.splitext(file)[0]
                out[name] = {
                    "keyword": keyword,
                    "tier": tier,
                    "path": os.path.join(tier_dir, file).replace("\\", "/"),
                }
    return out


def load_market_catalog(refresh: bool = False) -> dict:
    """{name: {keyword, tier, path, sell_path, buy_path}}.

    `path` is the display thumbnail (egogifts where present, else markettemplate).
    `sell_path` is the egogifts template (sell/fuse identification) or None.
    `buy_path` is the markettemplate (buy identification) or None.
    """
    global _CATALOG
    if _CATALOG is not None and not refresh:
        return _CATALOG
    ego = _scan(_egogifts_dir())
    mkt = _scan(_market_dir())
    cat: dict = {}
    for name, info in ego.items():
        cat[name] = {
            "keyword": info["keyword"], "tier": info["tier"],
            "path": info["path"], "sell_path": info["path"],
            "buy_path": (mkt.get(name) or {}).get("path"),
        }
    for name, info in mkt.items():
        if name in cat:
            cat[name]["buy_path"] = info["path"]
        else:
            cat[name] = {
                "keyword": info["keyword"], "tier": info["tier"],
                "path": info["path"], "sell_path": None,
                "buy_path": info["path"],
            }
    _CATALOG = cat
    return cat


def market_gift_info(name: str):
    """{keyword, tier, path, sell_path, buy_path} for one gift, or None."""
    return load_market_catalog().get(name)


# Gifts that only their own recipe gives: no shelf, no reward and no other
# fusion has one. What each is fused from, by display name.
RECIPES = {
    "Secret Cookbook": ("Decamillennial Stewpot", "Melted Paraffin"),
    "Soothe the Dead": ("Secret Cookbook", "Dust to Dust", "Ashes to Ashes"),
    "Purloined Flame": ("Charred Disk", "Decamillennial Hearthflame",
                        "Burning Intellect"),
    "Uniform - Liu Assoc.": ("Red Necktie", "Lowest Star", "Polarization"),
    "Devotion": ("Millarca", "Arrested Hymn"),
    "Bloody Mist": ("Devotion", "Smokes and Wires", "Rusted Muzzle"),
    "Hemorrhagic Shock": ("Ruptured Blood Sac", "Rusted Cutting Knife",
                          "Grimy Iron Stake"),
    "Epicenter": ("Wobbling Keg", "Gemstone Oscillator"),
    "Omnivibro-octovecti-bell": ("Epicenter", "Clockwork Spring",
                                 "Venomous Skin"),
    "Coupled Oscillation": ("Bell of Truth", "Interlocked Cogs",
                            "Nixie Divergence"),
    "Eerie Effigy": ("Shard of Apocalypse", "Bone Stake"),
    "Ruin": ("Eerie Effigy", "Thunderbranch", "Broken Revolver"),
    "Enrapturing Trance": ("Standard-duty Battery", "Thorny Rope Cuffs",
                           "Talisman Bundle"),
    "Surging Globe": ("Faded Overcoat", "Cantabile"),
    "Impending Wave": ("Surging Globe", "Distant Star", "Thorny Path"),
    "Black Sheet Music": ("Midwinter Nightmare", "Tangled Bones",
                          "Headless Portrait"),
    "Reminiscence": ("Recollection of a Certain Day", "Pendant of Nostalgia"),
    "Lucky Pouch": ("Reminiscence", "Four-leaf Clover", "Ornamental Horseshoe"),
    "Cask Spirits": ("Endorphin Kit", "Angel's Cut", "Devil's Share"),
    "Insulator": ("Miniature Telepole", "UPS System"),
    "T-5 Perpetual Motion Machine": ("Insulator", "Lightning Rod",
                                     "Curriculum Vitae"),
    "T-1 Perpetual Motion Machine": ("Material Interference Force Field",
                                     "T-1B Octagonal Bolt", "Wrist Guards"),
}
# The same for the gifts of single theme packs. Their parts come from those
# packs, so no fusion is spent on looking for one.
PACK_RECIPES = {
    "Hoarfrost Footprint": ("Haunted Shoes", "Frozen Cries"),
    "Unmailed Letter": ("Ragged Umbrella", "Broken Glasses"),
    "Guiding Gas Lamp": ("Nebulizer", "Harpoon Prosthetic Leg"),
    "Handheld Mirror": ("Chief Butler's Secret Arts",
                        "Mirror Tactile Synaesthesia"),
    "Shadow Monster": ("Snuffed Lantern", "Snuffed Candlestick"),
    "Gift": ("Packaging Box", "Packaging Ribbon"),
    "Jolly Plushie": ("Pom-pom Hat", "Huge Gift Sack", "Sad Plushie"),
    "Glyph of Glass Shards": ("Strange Glyph Talisman",
                              "Strange Glyph Inscriptions"),
    "Everlasting Chains of Bond": ("Enh. Tattoos - The Middle",
                                   "Chains of Loyalty"),
    "Cultivation Cut, File, Carve, Polish": (
        "Virtue - Zhi (智)", "Virtue - Yong (勇)", "Virtue - Ren (仁)"),
}


def made_of(name) -> tuple:
    """The gifts `name` is fused from; none for a gift without a recipe."""
    return RECIPES.get(name) or PACK_RECIPES.get(name) or ()


def recipe_parts(names) -> list:
    """Every gift that goes into the recipe gifts `names`: what they are
    fused from, and what those are fused from in turn."""
    parts = []
    for name in names:
        for part in made_of(name):
            parts += [part] + recipe_parts([part])
    return list(dict.fromkeys(parts))


# What a shop visit can do, in the order it goes by itself, and the runs
# that start from an order of their own, by market slot. SAIKAI heals no one:
# it counts on the sinners who fell staying down.
MARKET_ACTIONS = ("swap", "heal", "buy", "fuse", "sell", "enhance")
RUN_ACTIONS = {"mao": ("swap", "heal", "buy", "enhance", "fuse", "enhance"),
               "mao_normal": ("swap", "heal", "buy", "enhance", "fuse", "enhance"),
               "thrill": ("fuse", "enhance", "heal", "buy", "enhance"),
               "saikai": ("swap", "buy", "fuse", "sell", "enhance")}


# Starter tags by team keyword (display names): what an ordinary run buys,
# fuses and upties until its tags are changed. Fuse is the tier 4 a plain
# fusion of the keyword gives, then the two its recipes give, whose parts are
# all bought; the upties go to the plain one first, then to the gifts a run
# starts with. A team of one attack type buys every gift of it.
STARTER_TAGS = {
    "burn": {
        "buy": ["Glimpse of Flames", "Hot ‘n Juicy Drumstick", "Dust to Dust",
                "Decamillennial Stewpot", "Melted Paraffin", "Ashes to Ashes",
                "Charred Disk", "Decamillennial Hearthflame",
                "Burning Intellect", "Hellterfly’s Dream", "Fiery Down"],
        "fuse": ["Glimpse of Flames", "Soothe the Dead", "Purloined Flame"],
        "enhance2": ["Glimpse of Flames", "Hellterfly’s Dream", "Fiery Down"],
    },
    "bleed": {
        "buy": ["Red-stained Gossypium", "White Gossypium", "Smokes and Wires",
                "Millarca", "Rusted Muzzle", "Arrested Hymn",
                "Ruptured Blood Sac", "Rusted Cutting Knife",
                "Grimy Iron Stake", "Contaminated Needle & Thread",
                "Fractured Blade", "Nagel und Hammer Scriptures",
                "Wound Clerid"],
        "fuse": ["Red-stained Gossypium", "Bloody Mist", "Hemorrhagic Shock"],
        "enhance2": ["Red-stained Gossypium", "Wound Clerid",
                     "White Gossypium", "Rusted Muzzle"],
    },
    "tremor": {
        "buy": ["Downpour", "Bell of Truth", "Interlocked Cogs",
                "Nixie Divergence", "Clockwork Spring", "Wobbling Keg",
                "Gemstone Oscillator", "Venomous Skin",
                "Mirror Tactile Synaesthesia", "Oil-gunked Spanner",
                "Bio-venom Vial", "Melted Eyeball", "Oscillating Bracelet",
                "Reverberation"],
        "fuse": ["Downpour", "Coupled Oscillation", "Omnivibro-octovecti-bell"],
        "enhance2": ["Downpour", "Oscillating Bracelet", "Reverberation",
                     "Bell of Truth"],
    },
    "rupture": {
        "buy": ["Thrill", "Dry-to-the-Bone Breast", "Thunderbranch",
                "Standard-duty Battery", "Thorny Rope Cuffs",
                "Shard of Apocalypse", "Talisman Bundle", "Bone Stake",
                "Broken Revolver", "Ragged Umbrella", "Fluorescent Lamp"],
        "fuse": ["Thrill", "Enrapturing Trance", "Ruin"],
        "enhance2": ["Thrill", "Fluorescent Lamp", "Thunderbranch",
                     "Talisman Bundle"],
    },
    "sinking": {
        "buy": ["Artistic Sense", "Midwinter Nightmare", "Tangled Bones",
                "Headless Portrait", "Distant Star", "Faded Overcoat",
                "Cantabile", "Thorny Path", "Broken Compass",
                "Skeletal Crumbs", "Melted Spring", "Red Order"],
        "fuse": ["Artistic Sense", "Black Sheet Music", "Impending Wave"],
        "enhance2": ["Artistic Sense", "Red Order"],
    },
    "poise": {
        "buy": ["Clear Mirror, Calm Water", "Nebulizer", "Four-leaf Clover",
                "Recollection of a Certain Day", "Pendant of Nostalgia",
                "Ornamental Horseshoe", "Endorphin Kit", "Angel's Cut",
                "Devil's Share", "Ragged Bamboo Hat", "Broken Blade",
                "Finifugality"],
        "fuse": ["Clear Mirror, Calm Water", "Lucky Pouch", "Cask Spirits"],
        "enhance2": ["Clear Mirror, Calm Water", "Stone Tomb", "Nebulizer",
                     "Devil's Share"],
    },
    "charge": {
        "buy": ["Charge-type Gloves", "Material Interference Force Field",
                "T-1B Octagonal Bolt", "Wrist Guards", "Miniature Telepole",
                "Lightning Rod", "Curriculum Vitae", "UPS System",
                "Imitative Generator", "Employee Card",
                "Portable Battery Socket"],
        "fuse": ["Charge-type Gloves", "T-1 Perpetual Motion Machine",
                 "T-5 Perpetual Motion Machine"],
        "enhance2": ["Charge-type Gloves", "Employee Card",
                     "Portable Battery Socket", "Wrist Guards",
                     "Curriculum Vitae"],
    },
    "slash": {"fuse": ["Sundered Memory"],
              "enhance2": ["Sundered Memory", "Short Cane Sword"]},
    "pierce": {"fuse": ["Punctured Memory"],
               "enhance2": ["Punctured Memory", "Plume of Proof"]},
    "blunt": {"fuse": ["Crushed Memory"], "enhance2": ["Crushed Memory"]},
}


def _every_gift(keyword, first) -> list:
    """Every gift of a keyword, `first` ahead of the rest by tier."""
    cat = load_market_catalog()
    rest = [n for n, e in cat.items() if e["keyword"] == keyword and n not in first]
    return first + sorted(rest, key=lambda n: (-cat[n]["tier"], n))


def starter_tags(keywords) -> dict:
    """The starter tags of these team keywords, one keyword's after the
    other's."""
    out = {"buy": [], "fuse": [], "enhance2": []}
    for keyword in dict.fromkeys(str(k).lower() for k in keywords):
        own = STARTER_TAGS.get(keyword)
        if own is not None:
            out["buy"] += own.get("buy") or _every_gift(keyword, own["fuse"])
            out["fuse"] += own["fuse"]
            out["enhance2"] += own["enhance2"]
    return {mode: names for mode, names in out.items() if names}


def tags_without(tags, keywords) -> dict:
    """`tags` with no gift of these keywords left to buy, fuse or uptie."""
    cat = load_market_catalog()
    return {mode: [n for n in names
                   if mode not in ("buy", "fuse", "enhance1", "enhance2")
                   or (cat.get(n) or {}).get("keyword") not in keywords]
            for mode, names in tags.items()}


# SAIKAI market starter tags (display names), as the guide sheet lays the
# shops out. Seeds the editable per-run market config the first time SAIKAI
# is selected in the UI; the user is free to change it from there.
SAIKAI_MARKET_KEEP = [
    "Spiderweb Entangled in Red", "Clear Mirror, Calm Water", "Sundered Memory",
    "Artistic Sense", "Stone Tomb", "Emerald Elytra", "Nebulizer",
    "Endorphin Kit", "Contaminated Needle & Thread",
]
# Buy priority: Clear Mirror off any shelf, the Poise gifts as the sheet
# ranks them, then the floor 2 and floor 4 gifts.
SAIKAI_MARKET_BUY = [
    "Clear Mirror, Calm Water", "Emerald Elytra", "Nebulizer", "Endorphin Kit",
    "Contaminated Needle & Thread", "Sundered Memory",
]
# A target's fuel is not spent on the ones after it, so the sheet's optional
# Artistic Sense only comes up once the other two are covered.
SAIKAI_MARKET_FUSE = [
    "Clear Mirror, Calm Water", "Sundered Memory", "Artistic Sense",
]
SAIKAI_MARKET_ENH2 = [
    "Clear Mirror, Calm Water", "Stone Tomb", "Emerald Elytra", "Nebulizer",
    "Artistic Sense",
]
SAIKAI_MARKET_TAGS = {
    "keep_fuse": list(SAIKAI_MARKET_KEEP),
    "keep_sell": list(SAIKAI_MARKET_KEEP),
    "fuse": list(SAIKAI_MARKET_FUSE),
    "buy": list(SAIKAI_MARKET_BUY),
    "enhance2": list(SAIKAI_MARKET_ENH2),
}
