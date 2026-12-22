# Burn
TEAMS = {
    "BURN": {
        "checks" : ["Burn", "smallBurn", (315, 370), "reBurn", "bigBurn", 0],
        "floors" : ["TheOutcast", "HellsChicken", "LCBRegularCheckup"],
        "buy"    : ["glimpse", "wing", "dust", "stew", "paraffin", "ash", "disk", "hellterfly", "fiery"], # order is important
        "all"    : ["glimpse", "dust", "stew", "paraffin", "ash", "book", "hellterfly", "fiery", "wing", "soothe", "disk"],
        "sin"    : True
    },

    # Bleed
    "BLEED": {
        "checks" : ["Bleed", "smallBleed", (535, 370), "reBleed", "bigBleed", 0],
        "floors" : ["FaithErosion", "TheOutcast", "HellsChicken"],
        "buy"    : ["redstained", "gossypium", "smokeswires", "millarca", "muzzle", "hymn", "contaminatedneedle", "fracturedblade", "scripture", "rustedknife", "clerid"],
        "all"    : ["clerid", "wolf", "devotion", "redmist", "redstained", "gossypium", "smokeswires", "millarca", "muzzle", "hymn", "contaminatedneedle", "fracturedblade", "scripture", "rustedknife"],
        "sin"    : True
    },

    # Tremor
    "TREMOR": {
        "checks" : ["Tremor", "smallTremor", (755, 370), "reTremor", "bigTremor", 0],
        "floors" : ["SEA", "ACertainWorld"],
        "buy"    : ["downpour", "truthbell", "cogs", "nixie", "synaesthesia", "spanner", "clockwork", "biovial", "eyeball", "bracelet", "reverberation"],
        "all"    : ["oscillation", "bracelet", "reverberation", "downpour", "truthbell", "cogs", "nixie", "synaesthesia", "spanner", "clockwork", "biovial", "eyeball"],
        "sin"    : True
    },

    # Rupture
    "RUPTURE": {
        "checks" : ["Rupture", "smallRupture", (975, 370), "reRupture", "bigRupture", 1],
        "floors" : ["TheOutcast", "HellsChicken", "LCBRegularCheckup"],
        "buy"    : ["thrill", "breast", "thunderbranch", "battery", "rope", "bundle", "umbrella", "lamp"],
        "all"    : ["thrill", "lasso", "lamp", "breast", "battery", "rope", "thunderbranch", "brooch", "bundle", "trance", "umbrella"],
        "sin"    : True
    },

    # Sinking
    "SINKING": {
        "checks" : ["Sinking", "smallSinking", (315, 665), "reSinking", "bigSinking", 0],
        "floors" : ["DregsoftheManor", "ACertainWorld"],
        "buy"    : ["musicsheet", "midwinter", "tangledbones", "headlessportrait", "compass", "crumbs", "meltedspring", "redorder"],
        "all"    : ["redorder", "meltedspring", "artisticsense", "musicsheet", "midwinter", "tangledbones", "headlessportrait", "compass", "crumbs"],
        "sin"    : True
    },

    # Poise
    "POISE": {
        "checks" : ["Poise", "smallPoise", (535, 665), "rePoise", "bigPoise", 1],
        "floors" : [],
        "buy"    : ["clearmirror", "nebulizer", "clover", "recollection", "pendant", "horseshoe", "bamboohat", "brokenblade", "finifugality", "devil"],
        "all"    : ["luckypouch", "stonetomb", "holder", "reminiscence", "clearmirror", "nebulizer", "clover", "recollection", "pendant", "horseshoe", "bamboohat", "brokenblade", "finifugality", "devil"],
        "sin"    : True
    },

    # Charge
    "CHARGE": {
        "checks" : ["Charge", "smallCharge", (755, 665), "reCharge", "bigCharge", 0],
        "floors" : ["HellsChicken"],
        "buy"    : ["gloves", "forcefield", "bolt", "wristguards", "imitativegenerator", "vitae", "employeecard", "batterysocket"],
        "all"    : ["employeecard", "batterysocket", "T-1", "gloves", "forcefield", "bolt", "wristguards", "imitativegenerator", "vitae"],
        "sin"    : True
    },

    "SLASH": {
        "checks" : ["Slash", "smallSlash", (975, 665), "reSlash", "bigSlash", 1],
        "floors" : [],
        "buy"    : ["slashmemory"],
        "all"    : ["shortcane", "slashmemory"],
        "sin"    : False
    },

    "PIERCE": {
        "checks" : ["Pierce", "smallPierce", (315, 840), "rePierce", "bigPierce", 1],
        "floors" : [],
        "buy"    : ["piercememory"],
        "all"    : ["plumeproof", "piercememory"],
        "sin"    : False
    },

    "BLUNT": {
        "checks" : ["Blunt", "smallBlunt", (535, 840), "reBlunt", "bigBlunt", 0],
        "floors" : [],
        "buy"    : ["bluntmemory"],
        "all"    : ["bluntmemory"],
        "sin"    : False
    },
}

# HARDMODE
HARD = {
    "BURN": {
        "checks" : ["Burn", "smallBurn", (315, 370), "reBurn", "bigBurn", 0],
        "floors" : ["TheOutcast", "HellsChicken", "LCBRegularCheckup"],
        "buy"    : ["glimpse", "wing", "dust", "stew", "paraffin", "ash", "disk", "hearthflame", "intellect", "hellterfly", "fiery"], # order is important
        "all"    : ["glimpse", "dust", "stew", "paraffin", "ash", "book", "hellterfly", "fiery", "wing", "soothe",
                    "purloinedflame", "disk", "hearthflame", "intellect"],
        "sin"    : True
    },

    # Bleed
    "BLEED": {
        "checks" : ["Bleed", "smallBleed", (535, 370), "reBleed", "bigBleed", 0],
        "floors" : ["FaithErosion", "TheOutcast", "HellsChicken"],
        "buy"    : ["redstained", "gossypium", "smokeswires", "millarca", "muzzle", "hymn", "bloodsack", "rustedknife", "ironstake", "contaminatedneedle", "fracturedblade", "scripture", "clerid"],
        "all"    : ["clerid", "wolf", "devotion", "redmist", "redstained", "gossypium", "smokeswires", "millarca", "muzzle", "hymn", "contaminatedneedle",
                    "fracturedblade", "scripture", "hemorrhagicshock", "rustedknife", "bloodsack", "ironstake"],
        "sin"    : True
    },

    # Tremor
    "TREMOR": {
        "checks" : ["Tremor", "smallTremor", (755, 370), "reTremor", "bigTremor", 0],
        "floors" : ["SEA", "ACertainWorld"],
        "buy"    : ["downpour", "truthbell", "cogs", "nixie", "clockwork", "wobblingkeg", "gemstone", "venomousskin", "synaesthesia", "spanner", "biovial", "eyeball", "bracelet", "reverberation"],
        "all"    : ["oscillation", "bracelet", "reverberation", "downpour", "truthbell", "cogs", "nixie", "synaesthesia", "spanner",
                    "clockwork", "biovial", "eyeball", "vibrobell", "epicenter", "venomousskin", "wobblingkeg", "gemstone"],
        "sin"    : True
    },

    # Rupture
    "RUPTURE": {
        "checks" : ["Rupture", "smallRupture", (975, 370), "reRupture", "bigRupture", 1],
        "floors" : ["TheOutcast", "HellsChicken", "LCBRegularCheckup"],
        "buy"    : ["thrill", "breast", "thunderbranch", "battery", "rope", "apocalypse", "bundle", "bonestake", "gun", "umbrella", "lamp"],
        "all"    : ["thrill", "lasso", "lamp", "breast", "battery", "rope", "thunderbranch", "brooch", "bundle", "trance", "umbrella",
                    "ruin", "effigy", "gun", "apocalypse", "bonestake"],
        "sin"    : True
    },

    # Sinking
    "SINKING": {
        "checks" : ["Sinking", "smallSinking", (315, 665), "reSinking", "bigSinking", 0],
        "floors" : ["DregsoftheManor", "ACertainWorld"],
        "buy"    : ["musicsheet", "midwinter", "tangledbones", "headlessportrait", "distantstar", "overcoat", "cantabile", "thornypath", "compass", "crumbs", "redorder"],
        "all"    : ["redorder", "meltedspring", "artisticsense", "musicsheet", "midwinter", "tangledbones", "headlessportrait", "compass", "crumbs",
                    "wave", "globe", "distantstar", "thornypath", "overcoat", "cantabile"],
        "sin"    : True
    },

    # Poise
    "POISE": {
        "checks" : ["Poise", "smallPoise", (535, 665), "rePoise", "bigPoise", 1],
        "floors" : [],
        "buy"    : ["clearmirror", "nebulizer", "clover", "recollection", "pendant", "horseshoe", "endorphinkit", "angel", "devil", "bamboohat", "brokenblade", "finifugality"],
        "all"    : ["luckypouch", "stonetomb", "holder", "reminiscence", "clearmirror", "nebulizer", "clover", "recollection", "pendant",
                    "horseshoe", "bamboohat", "brokenblade", "finifugality", "spirits", "endorphinkit", "angel", "devil"],
        "sin"    : True
    },

    # Charge
    "CHARGE": {
        "checks" : ["Charge", "smallCharge", (755, 665), "reCharge", "bigCharge", 0],
        "floors" : ["HellsChicken"],
        "buy"    : ["gloves", "forcefield", "bolt", "wristguards", "minitelepole", "rod", "vitae", "UPS", "imitativegenerator", "employeecard", "batterysocket"],
        "all"    : ["employeecard", "batterysocket", "T-1", "gloves", "forcefield", "bolt", "wristguards", "imitativegenerator",
                    "T-5", "insulator", "rod", "vitae", "minitelepole", "UPS"],
        "sin"    : True
    },

    "SLASH": {
        "checks" : ["Slash", "smallSlash", (975, 665), "reSlash", "bigSlash", 1],
        "floors" : [],
        "buy"    : ["slashmemory"],
        "all"    : ["shortcane", "slashmemory"],
        "sin"    : False
    },

    "PIERCE": {
        "checks" : ["Pierce", "smallPierce", (315, 840), "rePierce", "bigPierce", 1],
        "floors" : [],
        "buy"    : ["piercememory"],
        "all"    : ["plumeproof", "piercememory"],
        "sin"    : False
    },

    "BLUNT": {
        "checks" : ["Blunt", "smallBlunt", (535, 840), "reBlunt", "bigBlunt", 0],
        "floors" : [],
        "buy"    : ["bluntmemory"],
        "all"    : ["bluntmemory"],
        "sin"    : False
    },
}
