import threading

LIMBUS_NAME = "LimbusCompany"

SELECTED = ["YISANG", "DONQUIXOTE" , "ISHMAEL", "RODION", "SINCLAIR", "GREGOR"]
GIFTS = []
TEAM = ["BURN"]
# What the run's team is called in the game (team_names.py); "" is its keyword.
TEAM_NAME = ""
NAME_ORDER = 0
DUPLICATES = False

# "Debug image matches" (Settings > Advanced): trace every template match's
# confidence against its threshold, misses included, into game.log.
DEBUG_MATCH_CONF = False
# Auto open LC (Settings > Advanced), set by the window before each run:
# after a server error the game is opened again. WAIT_ONLINE waits for the
# internet first, SERVER_ERROR is when the game last showed its error window,
# AUTO_OPEN_OVER is on once half an hour of trying brought nothing.
AUTO_OPEN = False
WAIT_ONLINE = True
SERVER_ERROR = 0.0
AUTO_OPEN_OVER = False
BONUS = 0                       # weekly bonuses a finished run claims
# "Bank last run": the last run's reward is left unclaimed through To Window.
# BANK_RUN is on while that run plays. A reward met before anything of a run
# was played is an earlier one's: FROM_LOBBY says the start came through the
# lobby, EARLIER_CLAIMS how often one was claimed on this attempt.
BANK_LAST = False
BANK_RUN = False
# Card after floor 5 (Behaviour): a run that is Hard on every floor goes on
# past floor 5 for one more reward card and is given up on floor 6.
# PAST_FLOOR_5 is on from the answer to the game's question on.
LAST_CARD = False
PAST_FLOOR_5 = False
NO_MODULES = False              # a claim wanted more modules than there are
FROM_LOBBY = False
EARLIER_CLAIMS = 0
RESTART = True
ALTF4 = False
ALTF4_lux = False
NETZACH = False
SKIP = True
WINRATE = False
WISHMAKING = False
BUFF = [1, 1, 1, 1, 0, 0, 0, 0, 0, 0]
CARD = [1, 0, 2, 3, 4]
# % of baseline cursor speed; scales movement timing.
MOUSE_SPEED = 100
# Read the screen through DXGI duplication (what the display shows) rather
# than the compositor's copy, which Windows 10 stops refreshing for a game
# covering the screen. Off only for troubleshooting.
CAPTURE_DXGI = True
BACKGROUND = False
KEYWORDLESS = {}
# Up to 3 EGO gift display names to auto-select at MD start (gift_catalog).
# GIFT_SEARCH_OVER is on once a search of this attempt took none of them: the
# start goes on without it. Reset per attempt in execute_me.
GIFT_SEARCH = []
GIFT_SEARCH_OVER = False
# Market per-gift tags (market_catalog display names): dict with keys
# keep_fuse / keep_sell / sell / buy -> lists of names ("buy" is click order).
# Consumed by the shop sell/fuse/buy flows.
MARKET_GIFTS = {}
# Floor Packs/Market: {floor: {"market_gifts": tags, "skip_...": bool}} laid
# over the run-wide values at that floor's shop; SHOP_RUNWIDE keeps those.
MARKET_FLOORS = {}
SHOP_RUNWIDE = {}
# Pack selection: True = refresh the floor offering to hunt priority packs;
# False = take a random available pack (or configured priorities), no refresh.
PACK_SEARCH = True
# "Retry count on defeat": 0 = retry forever (historical), N = give up after N.
RETRY_COUNT = 0
# Cap on per-floor pack refreshes (the grace-derived budget is the floor).
PACK_REFRESHES = 7
# Pack Search fallback: {floor: pack display name} (see pack_search_catalog)
# to hunt in the in-game Pack Search window when it is not on offer.
PACK_SEARCH_FLOORS = {}
# pack() calls in a row that ended with the floor screen still up.
PACK_STUCK = {"level": None, "fails": 0}
HARD = False        # current effective difficulty (may change mid-run)
EXTREME = False
# A floor's Hard switch: starts Normal, switches to HARD_TARGET at
# HARD_FROM_FLOOR.
# Ordinary runs use HARD_FROM_FLOOR=1 so HARD == HARD_TARGET.
HARD_TARGET = False
HARD_FROM_FLOOR = 1
# Scripted preset run id (e.g. "saikai_ryoshu"); "" = ordinary run.
RUN_SCRIPT = ""
# SAIKAI: 1-indexed battle number within the run. Battle 1 turns 1-2 evade
# everything (no S3), then her S3s cut down the House of Spiders allies.
SAIKAI_BATTLE = 0
SAIKAI_BOSS_TURN = 0
# HoS battle style. Default: the kill phase (forced S3s + evades) runs while
# any ally is still up (p.DEAD, refreshed on each move screen); once solo,
# plain winrate. SAIKAI_S3_ONLY keeps forcing S3 for the whole run.
SAIKAI_S3_ONLY = False
# Sinners deployed by the scripted team (allies dead == DEPLOYED - 1 -> solo).
SAIKAI_DEPLOYED = 7
# Set once the end-of-run gift scan has run for the current attempt.
RUN_GIFTS_SCANNED = False
DIAG_DONE = set()      # diagnostic dump tags already written this run
# Squad max-energy swap (Behaviour: "Swap for max energy"). When True, the bot
# swaps each non-excluded 0-energy sinner for a +5 ID at the squad screen.
SWAP_MAX_ENERGY = False
# Current team's SINNERS indices to leave alone during that swap (set per team).
SWAP_EXCLUDE = []
# v1-parity behaviour gates (default off). When True the matching
# shop/heal/dungeon_fail function early-returns.
SKIP_RESTSHOP = False
SKIP_GIFT_LIST = False
SKIP_EGO_FUSION = False
SKIP_EGO_ENHANCING = False
SKIP_EGO_BUYING = False
SKIP_EGO_BATTLE = False
SKIP_SINNER_HEALING = False
# What a shop visit does, in order (market_catalog names the actions): None
# for the run's own start, an empty list to heal and leave.
MARKET_ACTIONS = None
# Shelf refreshes for the Buy tags: this many, or until the cost runs low.
MARKET_REFRESH_COUNT = 0
MARKET_REFRESH_UNTIL_COST = False
# Buy missing fuse-fuel gifts from the shop shelf when crafting a fuse target.
BUY_EGO_FUEL = False
# Off from the start of a shop visit until its Swap has had its turn: the
# skill offers on the shelves until then are left alone.
SWAPS_OPEN = True
# Gifts bought for a Buy or Fuse tag this attempt. Reset in execute_me.
RUN_BOUGHT = set()
# Gifts a recipe used up this attempt: not bought again, and not looked for on
# the owned shelf. Reset in execute_me.
RUN_SPENT = set()
# Uptie tracking: {display name: uptie levels applied} for the
# current attempt, so "enhance once/twice" caps across ALL shop floors instead
# of re-uptying every visit. Reset per attempt in execute_me.
CUSTOM_ENHANCE_DONE = {}
UPTIE_SHORT = {}
# Fuse targets confirmed crafted this attempt, so later shops skip the whole
# open-menu/verify dance for them. Reset per attempt in execute_me.
CUSTOM_FUSE_DONE = set()
# Gifts the E.G.O Gift Search took this attempt: a floor plan that protects
# one fuses nothing while the owned shelf scan cannot find it.
RUN_HELD = set()
# Shelf refreshes clicked in the current shop visit (the first ones are free
# with Star of the Beginning, the paid ones cost 15 more each time).
SHELF_REFRESHES = 0
# On while a floor plan's own fuse session or sell pass reads the owned
# shelf (inventory_check): that read protects what the plan keeps, and
# nothing else, and marks every kept gift it finds.
CUSTOM_FUSE_ACTIVE = False
CUSTOM_SELL_ACTIVE = False
CLAIM_ON_DEFEAT = False
# Run `shutdown /l` after the run queue finishes (unattended runs).
LOGOUT_ON_FINISH = False
# Set by fight() when a battle is lost three times over; main_loop then
# forfeits the run rather than walking back into the same node.
STUCK_FORFEIT = False
# Forfeit run on this floor (wbcore/forfeit.py): the floors it is on for, the
# floor this run was given up on, and the tries left on the floor's map.
FORFEIT_FLOORS = set()
FORFEITED = 0
FORFEIT_MAP_TRIES = 0
# HOLLOW run (see wbcore/hollow.py)
HOLLOW_HEAL = ""
HOLLOW_FALLBACK = []
HOLLOW_CORRODED = False
HOLLOW_AIM_CHECKED = False
HOLLOW_TURN = 0
HOLLOW_EGO_IN = False
FACES = {}                  # portraits kept from the map strip, by sinner
HOLLOW_MENU_DUMPED = False
HOLLOW_RETRIES = 0
HOLLOW_NODE = ""
# Bullet Hell (see wbcore/bullet.py): who goes to its bosses, in order.
BULLET_SQUAD = []
BULLET_UNPAID = 0
# IDEAL: who is down on this floor and who survived the shot, how many fights
# the run has had, the Wrath and Pride read off the map, and whether the squad
# of the node collects some.
IDEAL_DOWN = set()
IDEAL_TOUGH = set()
IDEAL_FIGHTS = 0
IDEAL_STOCK = {}
IDEAL_COLLECT = False
# What the run scripts go by: the kind of node just entered (move.py) and
# the pack of the current floor (pack.py), "" when it was not read.
NODE_KIND = ""
FLOOR_PACK = ""
# MAO run (see wbcore/mao.py): the turn in this battle, whether its Lasso is
# thrown or given up, and the gifts of the plan the run is known to have.
MAO_TURN = 0
MAO_LASSO_OVER = False
MAO_OWNED = set()
# THRILLVADE (see wbcore/thrill.py): the turn in this battle.
THRILL_TURN = 0
THRILL_LEFT = False
# The floors whose boss node is fought by damage rate instead of win rate.
BOSS_DAMAGE_FLOORS = set()

# SHOP: Skill Replacement (all 12 sinners).
# ACTIVE            - sinner names to accept offers for.
# ORDER             - sinner -> priority list of swap keys ("1>2"|"1>3"|"2>3").
# REPEATS           - sinner -> {swap: count} for one run, from the settings.
# REMAINING         - this run's copy of REPEATS; decremented per swap, skipped at 0.
# USED_THIS_SHOP    - swaps this visit. Capped at 1 (regular) / 2 (supershop).
# SINNERS_THIS_SHOP - sinners already swapped this visit, so a refresh can't
#                     retrigger the same sinner.
SKILL_REPLACE_ACTIVE = set()
SKILL_REPLACE_ORDER = {}
SKILL_REPLACE_REPEATS = {}
SKILL_REPLACE_REMAINING = {}
SKILL_REPLACE_SKIP_FLOORS = set()    # floors whose shops take no skill offer
SKILL_REPLACE_USED_THIS_SHOP = 0
SKILL_REPLACE_SINNERS_THIS_SHOP = set()
SKILL_REPLACE_SCAN_LOGGED = False
SKILL_REPLACE_REFUSED = set()        # (sinner, swap) the game refused this run

# LUXCAVATION.
# THD_DIFFICULTY - level 20/30/40/50/60; maps to lux_lv{N} template.
# EXP_STAGE      - EXP luxcavation stage 1..9.
# SKIP_EXP/THD   - scheduler "skip" task: clicks skip after setting the
#                  consecutive-battle count so rewards fire without battles.
LUX_THD_DIFFICULTY = 40
LUX_EXP_STAGE = 6
LUX_SKIP_EXP = False
LUX_SKIP_THD = False

# Per-run counters for dungeon_end summary. Reset at run start; bumped by
# pack/shop/skill-replace/battle. Kept here (not tele) so bot files can mutate
# directly without threading a stats object through everything.
RUN_START_TIME = 0.0
RUN_FLOORS_ENTERED = 0
RUN_SHOP_VISITS = 0
RUN_SKILL_REPLACES = 0
RUN_BATTLES_WON = 0
RUN_BATTLES_LOST = 0
RUN_EVENTS_HANDLED = 0
APP = None

PICK = {}
IGNORE = {}
PICK_ALL = {}
# Priority/avoid tuples from set_team; kept so pack tables can be recomputed
# when a custom run switches difficulty mid-run (Hard pool != Normal).
PRIORITY_INPUT = ([], {})
AVOID_INPUT = ([], {}, {})

WARNING = None
WINDOW = (0, 0, 1920, 1080)
SCREEN = None

pause_event = threading.Event()
stop_event = threading.Event()

LVL = 1
SUPER = "shop"  # Hard MD
DEAD = 0
MOVE_ANIMATION = False
# A fight was played since the last step on the map (battle.py, move.py).
FOUGHT = False

MACRO_PROFILE = "SAFE"
MACRO_RHYTHM = True
KEY_ERRORS = 0