from .utils.utils import *
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import combinations_with_replacement
from .utils import params as p
from .teams import TEAMS
from .cache import CACHE
from .gift_cells import in_dark, on_sale_in_dark
from .hollow import hollow_run
from .market_catalog import (MARKET_ACTIONS, RECIPES, RUN_ACTIONS, made_of,
                             recipe_parts)
from .vision.finder import LOOK
import os
import threading

loc_shop = loc_rgb(conf=0.83, wait=False, method=cv2.TM_SQDIFF_NORMED)
shop_click = loc_shop(click=True, wait=5)

item_points = {1: 3, 2: 6, 3: 10, 4: 15}
COMBOS = list(combinations_with_replacement(range(1, 5), 3))
get_tier3 = [((1, 1, 4), 21), ((1, 2, 3), 19), ((1, 2, 4), 24), ((1, 3, 3), 23), ((2, 2, 2), 18), ((2, 2, 3), 22)]

EXTRA = []
for i in range(3, 6):
    EXTRA += list(combinations_with_replacement(range(1, 5), i))

TWO_ITEM_COMBOS = list(combinations_with_replacement(range(1, 5), 2))


# What the enhance dialog charges for the first level (a tier IV shows
# 100 for + and 300 for ++, a tier I 50 for +); the second level costs
# twice the first. Tier II and III are scaled from those two readings.
enhance_cost = {
    1: 50,
    2: 60,
    3: 75,
    4: 100,
}


def uptie_cost(tier, levels=1) -> int:
    """Cost of uptying a gift once, or both levels in one dialog."""
    base = enhance_cost.get(int(tier or 0), 100)
    return base if int(levels) <= 1 else base * 3


def uptie_owed(tier, done, levels) -> int:
    """Cost of the levels a gift still owes, `done` of `levels` bought: the
    first costs the base, the second twice that."""
    base = enhance_cost.get(int(tier or 0), 100)
    return sum(base * level for level in range(int(done or 0) + 1, int(levels) + 1))

fusion_ranges = {
    1: (9, 10),
    2: (11, 16),
    3: (17, 24),
    4: (25, 45)
}

super_ranges = {
    1: (9, 9),
    2: (10, 14),
    3: (15, 21),
    4: (22, 75)
}


def combo_counter(combo):
    counter = {}
    for tier in combo:
        if tier in counter:
            counter[tier] += 1
        else:
            counter[tier] = 1
    return counter


def decide_fusion(target_tier, inventory, depth=0):
    if target_tier not in fusion_ranges: raise ValueError("Invalid target fusion tier")

    if p.SUPER == "shop":
        combos = COMBOS
        ranges = fusion_ranges
    else:
        combos = EXTRA
        ranges = super_ranges

    if p.WISHMAKING:
        # Concat, never +=: combos aliases the module-level COMBOS/EXTRA and
        # += would append into them permanently, again on every call.
        combos = combos + TWO_ITEM_COMBOS

    low, high = ranges[target_tier]
    valid_combos = [
        (combo, sum(item_points[t] for t in combo))
        for combo in combos
        if low <= sum(item_points[t] for t in combo) <= high
    ]
    
    best_choice = None
    best_missing = None
    best_missing_cost = None
    best_total_cost = None

    for combo, total in valid_combos:
        needed = combo_counter(combo)
        missing = {}
        missing_cost = 0
        for tier, count_needed in needed.items():
            have = len(inventory[tier])
            if have < count_needed:
                deficit = count_needed - have
                missing[tier] = deficit
                missing_cost += deficit * item_points[tier]
        
        if missing.get(4, 0) > 0: # never buy T4 for fusion
            continue

        if p.SUPER == "shop" and not depth and missing.get(3, 0) == 1 and \
           sum([missing.get(i, 0) for i in range(1, 3)]) == 0:
            new_have = {tier: len(items) for tier, items in inventory.items()}
            skip_missing = True
            for i in range(1, 5):
                if i in needed.keys():
                    for _ in range(needed[i]):
                        if i == 3 and skip_missing:
                            skip_missing = False
                            continue
                        if new_have[i] > 0:
                            new_have[i] -= 1
            new_combo = None
            best_price = None
            for tier3_combo, price in get_tier3: # avoid recursion
                need = combo_counter(tier3_combo)
                for tier, count_needed in need.items():
                    if new_have[tier] < count_needed:
                        break
                else:
                    if best_price is None or price < best_price:
                        new_combo = tier3_combo
                        best_price = price
            if new_combo:
                combo = new_combo
                missing = {}
                missing_cost = 0
                total = total - item_points[3] + best_price

        if best_missing_cost is None        or \
           missing_cost < best_missing_cost or \
          (missing_cost == best_missing_cost and 
           total < best_total_cost):

            best_choice = combo
            best_missing = missing
            best_missing_cost = missing_cost
            best_total_cost = total

    return best_choice, best_missing


def is_in_range(res, coord):
    return res[0] - 103 < coord[0] < res[0] + 19 and res[1] - 105 < coord[1] < res[1] + 17

_MARKET_TPL_CACHE = {}
# A keyword's icon in a gift's corner: .87 and up on either look's cell, any
# other icon at most .78.
_ICON_CONF = 0.83
_MARKET_CONF = 0.85
# An uptied gift wears a + or ++ badge over the top of its shelf cell, on
# top of the tier bars; a match that fails whole is tried again without
# that band.
_BADGE_BAND = 0.40
# The badge itself sits above and to the right of the gift's centre; the
# + plate marks one enhancement and the ++ plate two.
_BADGE_CROP = (-70, -14, -16, 58)      # dy0, dy1, dx0, dx1 from the centre
_BADGE_CONF = 0.80
_BADGE_TPL_CACHE = {}
# Gifts whose pictures pass for each other: what reads as one of a pair is
# held against the other as well (test_shelf_tiles.py keeps the list whole).
_TWINS = (("Sharp Needle & Thread", "Contaminated Needle & Thread"),
          ("Thunderbranch", "Sword Sharpened with Tears"),
          ("Thunderbranch", "Finifugality"),
          ("Thunderbranch", "Standard-duty Battery"),
          ("Finifugality", "Sword Sharpened with Tears"),
          ("Finifugality", "Twigs"),
          ("Devotion", "Rusted Cutting Knife"),
          ("Universal Instinct", "Universal Skeleton"),
          ("Virtue - Yong (勇)", "Virtue - Zhi (智)"),
          ("Employee Card", "Someone's Dropped Employee Card"),
          ("Cetacean Heart", "Sorrowful Exhale"),
          ("Cetacean Heart", "Pure-white Canvas"),
          ("Sorrowful Exhale", "Pure-white Canvas"),
          # These only on the darker cells of the game's Dark UI mode.
          ("Fragment of Allurement", "Fragment of Hellfire"),
          ("Virtue - Ren (仁)", "Virtue - Yong (勇)"),
          ("Virtue - Ren (仁)", "Virtue - Zhi (智)"),
          ("Keenbranch", "Thunderbranch"),
          ("Nebulizer", "Strange Glyph Talisman"),
          ("White Gossypium", "Red-stained Gossypium"),
          ("Handheld Mirror", "Cetacean Heart"),
          ("Handheld Mirror", "Sorrowful Exhale"),
          ("Handheld Mirror", "Dimensional Perception Modifier"),
          ("Handheld Mirror", "Special Contract"),
          ("Handheld Mirror", "Pure-white Canvas"),
          ("Handheld Mirror", "Artistic Sense"),
          ("Cetacean Heart", "Today’s Expression"),
          ("Hardwood Liquor Cup", "Fragment of Hellfire"),
          ("Scalpel", "The Measure of Frost"),
          ("Economy Class Discount Voucher", "Homeward"),
          ("Economy Class Discount Voucher", "Universal Instinct"),
          ("Economy Class Discount Voucher", "Universal Skeleton"),
          ("Economy Class Discount Voucher", "Pre-order Discount"))
# In the Dark UI mode half of a cell is black, so without its upper part many
# a picture on sale fits another. Nothing on sale wears a badge, so there it is
# held against the whole picture alone, which a thin one fits a little worse.
_DARK_SALE_CONF = 0.84
# Where the gifts hang on the buy shelf, by the centres of their icons, and
# how far around one they are looked for. The frames and shadows between
# them pass for a few gifts' pictures.
_SHELF_TILES = [(x, y) for y in (395, 625) for x in (937, 1167, 1398, 1628)]
_TILE_REACH = 44
# Safety net: cap the "refresh until cost" loop so a stuck refresh (a missed
# or blocked click that never spends) ends instead of looping forever.
_MARKET_REFRESH_CAP = 30


def _planned_run() -> bool:
    """A scripted run that shops from its own plan: its fuse and sell
    sessions protect exactly what that names, the team's gifts included."""
    return bool(hollow_run()) or p.RUN_SCRIPT in ("mao", "thrill")


def _stem_name(stem, names):
    """The catalog display name (Clear Mirror, Calm Water; Cigarette Holder)
    a team template stem (clearmirror, holder) stands for, or None."""
    key = "".join(c for c in str(stem).lower() if c.isalnum())
    if not key:
        return None
    return next((n for n in names or ()
                 if key in "".join(c for c in str(n).lower() if c.isalnum())),
                None)


_SCAN_POOL = None


def _side_by_side(call, items, together=True) -> list:
    """[call(item) for item in items], the searches of one picture spread
    over a few threads: the matching leaves the interpreter free."""
    global _SCAN_POOL
    items = list(items)
    if not together or len(items) < 2:
        return [call(item) for item in items]
    if _SCAN_POOL is None:
        _SCAN_POOL = ThreadPoolExecutor(
            max(1, min(6, (os.cpu_count() or 2) // 2)), thread_name_prefix="shelf")
    return list(_SCAN_POOL.map(call, items))


def _ccoeff_best(image, tpl):
    """Best normalised correlation of `tpl` over `image` (0..1 like the
    finder's) and where it is."""
    if image.shape[0] < tpl.shape[0] or image.shape[1] < tpl.shape[1]:
        return 0.0, (0, 0)
    res = cv2.matchTemplate(image, tpl, cv2.TM_CCOEFF_NORMED)
    res = np.nan_to_num(res, nan=-1.0, posinf=-1.0, neginf=-1.0)
    _min, best, _at, loc = cv2.minMaxLoc(res)
    return (float(best) + 1.0) / 2.0, loc


def _badge_crop(shelf, x, y, reg, comp):
    """The badge band of the gift centred at FHD (x, y) on the shelf
    capture of `reg`, at window scale."""
    dy0, dy1, dx0, dx1 = _BADGE_CROP
    y0, y1 = (max(0, int((y + d - reg[1]) * comp)) for d in (dy0, dy1))
    x0, x1 = (max(0, int((x + d - reg[0]) * comp)) for d in (dx0, dx1))
    return shelf[y0:y1, x0:x1]


def _badge_tpl(key, comp):
    ck = (key, round(comp, 3))
    tpl = _BADGE_TPL_CACHE.get(ck)
    if tpl is None:
        tpl = cv2.imread(PTH[key])
        if abs(comp - 1.0) > 1e-3:
            tpl = cv2.resize(tpl, None, fx=comp, fy=comp,
                             interpolation=cv2.INTER_AREA if comp < 1 else cv2.INTER_CUBIC)
        _BADGE_TPL_CACHE[ck] = tpl
    return tpl


def _badge_level(crop, comp=1.0) -> int:
    """How far the gift under `crop` has been enhanced: 2 for the ++ plate,
    1 for a single +, 0 for none."""
    if crop is None or crop.size == 0:
        return 0

    def score(key):
        tpl = _badge_tpl(key, comp)
        if crop.shape[0] < tpl.shape[0] or crop.shape[1] < tpl.shape[1]:
            return 0.0
        res = cv2.matchTemplate(crop, tpl, cv2.TM_CCOEFF_NORMED)
        return float(np.nan_to_num(res, nan=-1.0).max())

    if score("++") >= _BADGE_CONF:
        return 2
    if max(score("plus"), score("+")) >= _BADGE_CONF:
        return 1
    return 0


def _catalog_fit(image, tpl, gate=_MARKET_CONF, badge=True):
    """How well the template of a gift fits the shelf `image` (at window
    scale) at its best place: (confidence, place, size). Whole first, then
    with `badge` without the band an uptied gift's badge covers. A gift of the
    Dark UI mode comes as two, itself and itself uptied."""
    comp = p.WINDOW[2] / 1920.0
    looks = tpl if isinstance(tpl, tuple) else (tpl,)
    if abs(comp - 1.0) > 1e-3:
        looks = [cv2.resize(look, None, fx=comp, fy=comp,
                            interpolation=cv2.INTER_AREA if comp < 1 else cv2.INTER_CUBIC)
                 for look in looks]
    th, tw = looks[0].shape[:2]
    conf, loc = _ccoeff_best(image, looks[0])
    if badge and conf < gate:
        cut = int(th * _BADGE_BAND)
        conf, loc = _ccoeff_best(image[cut:], looks[-1][cut:])
    elif conf < gate and len(looks) > 1:
        conf, loc = max((conf, loc), _ccoeff_best(image, looks[-1]))
    return conf, loc, (tw, th)


def _catalog_hit(image, reg, tpl, gate=_MARKET_CONF, badge=True):
    """FHD centre of the gift template `tpl` on the shelf `image` (the
    capture of `reg`, at window scale), or None."""
    conf, loc, (tw, th) = _catalog_fit(image, tpl, gate, badge)
    if conf < gate:
        return None
    comp = p.WINDOW[2] / 1920.0
    return (int(reg[0] + (loc[0] + tw / 2.0) / comp),
            int(reg[1] + (loc[1] + th / 2.0) / comp))


def _market_tpl(name, path_key="path"):
    """The catalogue template of a gift, brightened like the shelf it is
    looked for on: "path" on the owned shelf, "buy_path" on the buy shelf.
    None without one."""
    dark = LOOK["dark"]
    ck = (name, path_key, dark)
    tpl = _MARKET_TPL_CACHE.get(ck)
    if tpl is None:
        from .market_catalog import load_market_catalog
        paths = load_market_catalog().get(name) or {}
        sale = None
        if dark and path_key == "buy_path" and paths.get("path"):
            sale = on_sale_in_dark(cv2.imread(paths["path"]))
        raw = cv2.imread(paths[path_key]) if paths.get(path_key) else None
        if sale is not None:
            tpl = _MARKET_TPL_CACHE[ck] = amplify(sale)
        elif raw is not None:
            tpl = _MARKET_TPL_CACHE[ck] = _bright(raw, dark and path_key == "path")
    return tpl


def _bright(raw, dark):
    return tuple(map(amplify, in_dark(raw))) if dark else amplify(raw)


def _team_tpl(stem):
    """The same for a gift the teams name, on the owned shelf."""
    ck = (stem, LOOK["dark"])
    if ck not in CACHE:
        CACHE[ck] = _bright(cv2.imread(PTH[stem]), LOOK["dark"])
    return CACHE[ck]


def _twins_of(name) -> list:
    return [b if a == name else a for a, b in _TWINS if name in (a, b)]


def _twin_fits_better(image, reg, name, pos) -> bool:
    """Whether the gift read as `name` at `pos` on the amplified shelf
    `image` is its look-alike."""
    twins = _twins_of(name)
    if not twins:
        return False
    comp = p.WINDOW[2] / 1920.0
    x, y, half = (pos[0] - reg[0]) * comp, (pos[1] - reg[1]) * comp, 52 * comp
    tile = image[max(0, int(y - half)):int(y + half),
                 max(0, int(x - half)):int(x + half)]
    own, *others = (_catalog_fit(tile, tpl)[0] for tpl in
                    map(_market_tpl, [name] + twins) if tpl is not None)
    return any(other > own for other in others)


def _market_scan(image, reg, names, together=True):
    """Where the catalogue gifts `names` are on the amplified owned shelf
    `image`, {name: (x, y)}. `together` spreads the search over the scan
    threads."""
    if not names:
        return {}
    from .market_catalog import load_market_catalog
    load_market_catalog()                   # once, before the threads ask

    def look(name):
        try:
            tpl = _market_tpl(name)
            hit = None if tpl is None else _catalog_hit(image, reg, tpl)
            return None if hit and _twin_fits_better(image, reg, name, hit) else hit
        except Exception as exc:
            logging.debug("Market scan: '%s' failed: %s", name, exc)
            return None
    names = list(names)
    return {name: hit for name, hit
            in zip(names, _side_by_side(look, names, together)) if hit is not None}


def _team_stems(kept, planned) -> dict:
    """The gifts the run's teams build on, {template: gate}: no fuel, and
    never sold. A planned run keeps exactly what its plan names, so there
    only the templates that stand for a kept gift count."""
    stems = {gift: 0.87 for aff in p.GIFTS for gift in aff["all"]}
    stems.update((gift, 0.86) for gift in p.KEYWORDLESS)
    if p.RUN_SCRIPT == "saikai_ryoshu":
        # Both are what the build stands on and in no team's list. A
        # Spiderweb the shelf does not show stops the fusing (_fuse_session).
        stems["emeraldelytra"] = 0.85
        stems.update((stem, 0.80) for stem in PTH if stem.lower().startswith("spider"))
    return {stem: gate for stem, gate in stems.items()
            if stem in PTH and (not planned or _stem_name(stem, kept))}


def _team_hit(image, reg, stem, gate):
    try:
        return _catalog_hit(image, reg, _team_tpl(stem), gate, badge=False)
    except Exception as exc:
        logging.debug("Market scan: '%s' failed: %s", stem, exc)
        return None


def inventory_check(reg, h, market_mode=None, top=0):
    """One look at the owned shelf, `h` rows up from its end: the gifts in
    `reg` by tier as (x, y, h), first without the run's own keywords, then
    all of them, and the gifts to keep that were recognised ("kept:" and
    the name for a tagged one, while its session is on). Those are looked
    for on the whole shelf in view, not only in `reg`, and left out of the
    count. What lies above `top` is not owned: the fuse menu lists the
    fusions on offer there."""
    view = REG["fuse_shelf"]
    comp = p.WINDOW[2] / 1920
    shelf = screenshot(region=view)
    image = amplify(shelf)
    session = {"fuse": p.CUSTOM_FUSE_ACTIVE, "sell": p.CUSTOM_SELL_ACTIVE}.get(market_mode)
    tags = getattr(p, "MARKET_GIFTS", None) or {}
    names = list(tags.get("keep_%s" % market_mode) or []) if market_mode else []
    planned = bool(session) and _planned_run()

    have, spots = {}, []
    for name, (x, y) in _market_scan(image, view, names).items():
        if y >= top:
            spots.append((x, y))
            if session:
                have["kept:" + name] = (x, y, h)
    stems = _team_stems(names, planned)
    hits = _side_by_side(lambda stem: _team_hit(image, view, stem, stems[stem]), stems)
    for stem, hit in zip(stems, hits):
        if hit is None or hit[1] < top:
            continue
        spots.append(hit)
        have["spiderwebego" if stem.lower().startswith("spider") else stem] = hit + (h,)
        name = _stem_name(stem, names) if planned else None
        if name:
            have.setdefault("kept:" + name, hit + (h,))
    for x, y in spots:
        shelf = rectangle(shelf, (int(x - 62 - view[0]), int(y - 72 - view[1])),
                          (int(x + 60 - view[0]), int(y + 60 - view[1])), (0, 0, 0), -1)

    y0 = max(0, int(round((reg[1] - view[1]) * comp)))
    shelf = shelf[y0:y0 + int(round(reg[3] * comp))].copy()
    coords_agg = {1: [], 2: [], 3: [], 4: []}
    coords = {1: [], 2: [], 3: [], 4: []}
    found_aff = []
    for aff in p.GIFTS:
        found_aff += [gui.center(box) for box in LocateRGB.locate_all(PTH[aff["checks"][4]], region=reg, image=shelf, threshold=50, conf=_ICON_CONF, method=cv2.TM_SQDIFF_NORMED)]

    for i in range(4, 0, -1):
        found = [gui.center(box) for box in LocateRGB.locate_all(PTH[str(i)], region=reg, image=shelf, threshold=50, method=cv2.TM_SQDIFF_NORMED)]

        for res in found:
            shelf = rectangle(shelf, (int(res[0] - 20 - reg[0]), int(res[1] - 22 - reg[1])), (int(res[0] + 102 - reg[0]), int(res[1] + 100 - reg[1])), (0, 0, 0), -1)
            x, y = res
            coords_agg[i].append((x, y, h))
            coords[i].append((x, y, h))

    for res in found_aff:
        for i in range(1, 5):
            match = next((coord for coord in coords[i] if is_in_range(res, coord)), None)
            if match:
                coords[i].remove(match)
                break

    return coords, coords_agg, have


def browse(hook_x, step=140, adj=0, dur=0.3):
    win_moveTo(hook_x, 480, tsize=(1, 1))
    win_dragTo(hook_x, 480 - step + adj, duration=dur, hook=True, tsize=(1, 1))

def browse_fast(hook_x, up=False):
    dy = -300 if not up else 300
    x_noise = random.randint(-50, 50)
    reg = REG["fuse_shelf"]
    before = screenshot(region=reg)
    win_moveTo(hook_x + x_noise, 480)
    win_dragTo(hook_x, 480 + dy, duration=0.1)
    # An emulator shows the pull up to 0.2 s after it: until then the shelf
    # looks like one that has come to rest.
    wait_while_condition(lambda: np.array_equal(screenshot(region=reg), before), timer=0.5)


def close_panel():
    if now.button(p.SUPER): return
    gui.press("esc")
    if not wait_while_condition(lambda: not now.button(p.SUPER), timer=1.5):
        gui.press("esc")
    time.sleep(0.1)
    x, y = win_get_position()
    if x > 750 and y < 830:
        win_moveTo(x, 841)

def concat(dict1, dict2):
    for key in dict2:
        if key in dict1:
            dict1[key].extend(dict2[key])
        else:
            dict1[key] = dict2[key]
    return dict1

_SHELF_HOOKS = (1083, 1228, 1370, 1515)     # between the gifts, to drag by
_SHELF_ROW = 137                            # what a drag by one row moves
_SHELF_GLOW = 6                             # what a new gift's glow changes in 0.1 s
_SHELF_ROWS_CAP = 12


def _bar(*part) -> bool:
    """Whether the shelf's scroll bar shows, or stands at its top ("scroll") or
    end ("scroll.0"). A small window blurs its lines: .88 instead of .99,
    against .66 without a bar."""
    return bool(now_rgb.button(*(part or ("scroll", "scroll_full")), conf=0.8))


def _scroll_shelf(up=False) -> bool:
    """Drag the owned shelf to its end, or to its top with `up`. True once
    it is there, at once when the shelf fits on one page."""
    hook_x = random.choice(_SHELF_HOOKS)
    for turn in range(9):
        if _bar("scroll" if up else "scroll.0") or not _bar():
            return True
        if turn < 8:
            browse_fast(hook_x, up=up)
            _shelf_frame()
    return False


def _unpool(pools, x, y, h):
    """A gift to keep that only this look recognised, centred at (x, y) in
    the view `h` rows up: whatever an earlier look counted there is no fuel."""
    for pool in pools:
        for spots in pool.values():
            spots[:] = [s for s in spots if not (
                x - 62 <= s[0] <= x + 60
                and y - 72 <= s[1] + (h - s[2]) * _SHELF_ROW <= y + 60)]


def get_inventory():
    """The owned shelf of the fuse menu, read from its end up row by row.
    Returns inventory_check's three for the whole of it."""
    _shelf_ready()
    if not _scroll_shelf():
        raise RuntimeError("the owned shelf would not scroll to its end")
    view = REG["fuse_shelf"]
    box = LocateGray.locate(PTH["gifts_owned"], region=view)
    top, reg = 0, view
    if box:
        top = max(295, min(777, gui.center(box)[1]))
        reg = (920, top, 790, 777 - top)
    coords, coords_agg, have = inventory_check(reg, 0, market_mode="fuse", top=top)
    if not box and _bar("scroll.0"):
        hook_x, adj = random.choice(_SHELF_HOOKS), 0
        for h in range(1, _SHELF_ROWS_CAP):
            if _bar("scroll") or not _bar():
                break
            browse(hook_x, step=-140, adj=adj)
            if LocateGray.check(PTH["gifts_owned"], region=view, wait=False):
                break
            more, more_agg, seen = inventory_check(
                REG["fuse_shelf_peak"], h, market_mode="fuse")
            concat(coords, more)
            concat(coords_agg, more_agg)
            for key in [k for k in seen if k not in have]:
                have[key] = seen[key]
                _unpool((coords, coords_agg), *seen[key])
            ck = LocateRGB.locate(PTH["height_ck"], region=(920, 585, 790, 165), method=1)
            adj = 625 - gui.center(ck)[1] if ck else 0
    kept = [k[5:] for k in have if k.startswith("kept:")]
    away = [n for n in (p.MARKET_GIFTS or {}).get("keep_fuse") or [] if n not in kept]
    logging.info("Market: %s to fuse with; kept %s%s.",
                 ", ".join("%d of tier %d" % (len(v), t)
                           for t, v in sorted(coords_agg.items()) if v) or "nothing",
                 ", ".join(kept) or "nothing",
                 "; not on the shelf: %s" % ", ".join(away) if away else "")
    return coords, coords_agg, have


def actual_fuse(tier, coords):
    to_click = []
    combo, missing = decide_fusion(tier, coords)
    if not missing:
        for tier in combo:
            to_click.append(coords[tier][-1])
            coords[tier].pop(-1)
        perform_clicks(to_click)
        return None
    else: return missing

def _close_gift_window() -> bool:
    """Take the gift a purchase or a fusion gives. False when its window
    did not come up."""
    if not loc.button("Confirm", wait=1.0):
        return False
    time.sleep(0.2)                         # it takes no key while it swings in

    def gone():
        if wait_while_condition(lambda: now.button("Confirm"), interval=0.1, timer=0.25):
            return True
        gui.press("space")
        return wait_while_condition(lambda: now.button("Confirm"), interval=0.1, timer=1.5)
    input_with_fallback("space", lambda: now_click.button("Confirm"), gone)
    return True


def fuse_selected():
    """Fuse the gifts chosen in the menu and take what they become. By the
    button and not by its key: the info box of a gift that is fused away
    under the pointer stays up and covers others."""
    wait_while_condition(lambda: not now.button("Confirm.2"), lambda: win_click(1197, 876) if now.button("fuse") else None, timer=1.5)
    time.sleep(0.1)                         # the question takes no key at once
    wait_while_condition(lambda: now.button("Confirm.2") and not now.button("connecting"),
                         lambda: gui.press("space"), interval=0.4, timer=3)
    connection()
    _close_gift_window()

def perform_clicks(to_click):
    if p.WISHMAKING and not now_rgb.button("wishmaking"):
        time.sleep(0.1)
        wait_while_condition(lambda: not now.button("Confirm.0"), lambda: win_click(410, 755), interval=0.2, timer=0.2)
        wait_while_condition(lambda: now.button("Confirm.0"), lambda: now_click.button("Confirm.0"))
        win_moveTo(1194, 841)
        _shelf_ready()

    if not _scroll_shelf():
        raise RuntimeError("the owned shelf would not scroll to its end")
    hook_x = random.choice(_SHELF_HOOKS)
    h = 0
    adj = 0
    for pos in sorted(to_click, key=lambda x: x[2]):
        if pos[2] - h > 0:
            for _ in range(pos[2] - h):
                browse(hook_x, step=-135, adj=adj)
                ck = LocateRGB.locate(PTH["height_ck"], region=REG["fuse_shelf_low"])
                adj = 625 - gui.center(ck)[1] if ck else 0
            h = pos[2]
            time.sleep(0.2)
        ClickAction(pos[:2], ver="forecast!").execute(click_rgb)

    fuse_selected()
    to_click.clear()


def scan_run_gifts(wait=False):
    """End-of-run gift inventory (last-shop floor): open the fuse menu,
    capture every page of the owned shelf, close it, and name every team +
    catalog gift with its uptie state in the background. finish_gift_scan
    hands the result to telemetry before the run record is written; with
    `wait` it is returned right here."""
    if p.SKIP_GIFT_LIST:
        return []
    # Open the menu THROUGH the keyword flow, exactly like the fuse targets
    # do: a fresh fuse menu pops the keyword-selection dialog over the shelf,
    # and template detection of that dialog is unreliable (the affinity tiles
    # read 0.99 selected but only ~0.74 neutral). _open_fuse_keyword's
    # (469, 602) click + confirm handles selected, neutral, and absent dialog
    # states alike and is the one path proven to work live.
    checks = (p.GIFTS[0].get("checks") if p.GIFTS else None)
    if checks:
        if not _open_fuse_keyword(checks):
            logging.warning("Gift scan: keyword confirm did not land - skipping.")
            close_panel()
            return []
        logging.info("Gift scan: fuse menu open, keyword confirmed.")
    else:
        try:
            chain_actions(shop_click, [Action(p.SUPER, click=(410, 580), ver="fuse")])
        except RuntimeError:
            logging.warning("Gift scan: fuse menu did not open - skipping.")
            return []
    started = time.time()
    frames = []
    try:
        comp = p.WINDOW[2] / 1920
        reg = REG["fuse_shelf"]
        _shelf_ready()
        _scroll_shelf(up=True)

        team_names = set((p.KEYWORDLESS or {}).keys())
        for aff in p.GIFTS:
            team_names |= set(aff.get("all") or [])
        team_names = {g for g in team_names if g in PTH}
        # Full sell_path catalog: fuel gifts can carry ANY keyword, so
        # trimming to the run's keywords silently drops them from the report.
        # Run keywords lead so their blackouts land before the long tail;
        # buy-crop-only entries stay excluded (false positives).
        from .market_catalog import load_market_catalog
        kw_run = {str(t).lower() for t in (p.TEAM or [])} | {"keywordless"}
        _cat = load_market_catalog()
        cat_names = sorted(
            (n for n, e in _cat.items() if e.get("sell_path")),
            key=lambda n: _cat[n].get("keyword") not in kw_run)
        frames = _capture_shelf(random.choice(_SHELF_HOOKS))
    finally:
        # Never leave the fuse menu open: leave() cannot cope with it.
        close_panel()
    logging.info("Gift scan: %d shelf page(s) captured in %.1fs; naming them "
                 "off the shop.", len(frames), time.time() - started)
    _GIFT_SCAN["job"] = None
    if not frames:
        return []
    job = {"items": None, "late": False, "at": time.time()}
    job["thread"] = threading.Thread(
        target=_name_shelf_later, name="gift-scan", daemon=True,
        args=(frames, reg, comp, team_names, cat_names, job))
    _GIFT_SCAN["job"] = job
    job["thread"].start()
    if wait:
        return finish_gift_scan(timeout=120.0)
    return []


# The naming under way ("job") and one the run record went out without
# ("late"); the lock settles which side hands a late one over.
_GIFT_SCAN = {"job": None, "late": None}
_GIFT_LOCK = threading.Lock()


def _shelf_frame(timeout=0.6):
    """The owned shelf once it stops moving after a drag (two reads 0.1 s
    apart the same), or the last read at the timeout."""
    reg = REG["fuse_shelf"]
    last = screenshot(region=reg)
    start = time.time()
    while time.time() - start < timeout:
        time.sleep(0.1)
        cur = screenshot(region=reg)
        if cur.shape == last.shape and not np.any(cv2.absdiff(cur, last)):
            return cur
        last = cur
    return last


def _shelf_ready(timeout=1.5):
    """The owned shelf once it is drawn. A window that closes over it, and
    its own menu opening, leave it dark for a quarter of a second, and
    nothing on it reads before that. The glow of a new gift goes on for
    longer and is let through."""
    reg = REG["fuse_shelf"]
    last = screenshot(region=reg)
    start = time.time()
    while time.time() - start < timeout:
        time.sleep(0.1)
        cur = screenshot(region=reg)
        if block_change(cur, last) < _SHELF_GLOW:
            return cur
        last = cur
    return last


def _capture_shelf(hook_x, max_pages=8) -> list:
    """Every page of the owned shelf as raw frames, top to bottom. The
    naming happens off the shop, so the visit only pays for the drags."""
    frames = []
    for _ in range(max_pages):
        frame = _shelf_frame()
        if frames and np.array_equal(frame, frames[-1]):
            break                              # the drag moved nothing: the end
        frames.append(frame)
        if not _bar() or _bar("scroll.0"):
            break                              # one page, or the bottom reached
        browse_fast(hook_x)
    return frames


def _name_shelf(frames, reg, comp, team_names, cat_names) -> list:
    """[(name, level)] for every team and catalogue gift on the frames;
    the level is 0, 1 (+) or 2 (++)."""
    found = {}
    for shelf in frames:
        shelf = shelf.copy()
        image = amplify(shelf)

        def _badge(x, y):
            try:
                return _badge_level(_badge_crop(shelf, x, y, reg, comp), comp)
            except cv2.error:
                return 0

        def _blackout(x, y):
            # Remove the hit so the catalog pass cannot re-report the same
            # gift under its display name (inventory_check pattern).
            nonlocal image, shelf
            shelf = rectangle(shelf, (int(x - 62 - reg[0]), int(y - 72 - reg[1])),
                              (int(x + 60 - reg[0]), int(y + 60 - reg[1])), (0, 0, 0), -1)
            image = rectangle(image, (int(x - 62 - reg[0]), int(y - 72 - reg[1])),
                              (int(x + 60 - reg[0]), int(y + 60 - reg[1])), (0, 0, 0), -1)

        for gift in team_names:
            # Already-found gifts are re-located on every page PURELY to
            # black out their tile, or the catalog pass re-reports the same
            # tile under its display name (13 gifts scanned as 15).
            hit = _team_hit(image, reg, gift, 0.87)
            if hit is None:
                continue
            x, y = hit
            if gift not in found:
                found[gift] = _badge(x, y)
            _blackout(x, y)
        # One after the other: the run is playing on meanwhile.
        for name, (x, y) in _market_scan(image, reg, cat_names,
                                         together=False).items():
            if name not in found:
                found[name] = _badge(x, y)
            _blackout(x, y)
    return sorted(found.items())


def _name_shelf_later(frames, reg, comp, team_names, cat_names, job):
    try:
        items = _name_shelf(frames, reg, comp, team_names, cat_names)
    except Exception as exc:
        logging.warning("Gift scan: naming the shelf failed: %s", exc)
        items = []
    with _GIFT_LOCK:
        job["items"] = items
        late = job["late"]
    logging.info("Run gifts (%d): %s", len(items),
                 ", ".join(n + (" [%s]" % ("+" * int(u)) if u else "")
                           for n, u in items)
                 or "none detected")
    if late:
        tele.late_gifts(items, job["at"])


def finish_gift_scan(timeout=20.0) -> list:
    """Wait for the shelf naming started at the last shop and hand the run
    record its gifts; [] when no scan ran or it is still going, which
    late_gift_scan then sees to."""
    job, _GIFT_SCAN["job"] = _GIFT_SCAN.get("job"), None
    if job is None:
        return []
    job["thread"].join(timeout)
    with _GIFT_LOCK:
        items = job["items"]
    if items is None:
        _GIFT_SCAN["late"] = job
        logging.info("Gift scan: still naming the shelf after %.0fs; the run "
                     "record gets the gifts once they are named.", timeout)
        return []
    tele.gifts(items)
    return items


def late_gift_scan():
    """Once the run record has gone out: the gifts still being named at
    finish_gift_scan follow it when named, or at once if that happened
    in between."""
    job, _GIFT_SCAN["late"] = _GIFT_SCAN.get("late"), None
    if job is None:
        return
    with _GIFT_LOCK:
        items = job["items"]
        job["late"] = items is None
    if items is not None:
        tele.late_gifts(items, job["at"])


def _sell_chosen(close=True):
    """Sell the gift just clicked in the sell menu and close the menu. The
    question takes no key while it swings in, the menu none before it has
    swung out."""
    time.sleep(0.2)
    if wait_while_condition(lambda: not now.button("Confirm_retry.0"), lambda: gui.press("space"), timer=1.5):
        time.sleep(0.2)
    wait_while_condition(lambda: not now.button("connecting"), lambda: gui.press("space"),
                         interval=0.35, timer=1.5)
    connection()
    wait_while_condition(lambda: now.button("Confirm_retry.0"), timer=0.6)
    if close:
        time.sleep(0.2)
        close_panel()


# What a gift brings at most when it is sold, by tier (80 to 136 seen).
_SALE_MOST = {1: 110, 2: 140, 3: 180, 4: 260}


def search_sell(reg, tiers=(2, 1, 3, 4), more=None):
    """Sell the first gift of `tiers` in `reg` and close the menu. While
    more(tier) holds for the gift just taken, the next one goes in the same
    visit. How many went, and whether the menu is still open: nothing (more)
    to sell in `reg`."""
    sold = 0
    while True:
        coords = inventory_check(reg, 0, market_mode="sell")[0]
        # T4 last: it is premium fusion fuel (15 points). T2 leads so each sell
        # pass (a full shelf rescan) recovers decent value without burning the
        # cheap T1 fusion fuel or the mid fuel first.
        tier = next((i for i in tiers if coords[i] != []), None)
        if tier is None:
            return sold, True
        sold += 1
        again = more is not None and more(tier)
        win_click(coords[tier][0][:2])
        _sell_chosen(close=not again)
        if not again:
            return sold, False
        _shelf_ready()

def sell(gifts, tiers=(2, 1, 3, 4), limit=None):
    """Sell gifts until the cost reaches the sum of `gifts`: of `tiers`
    only, in that order, and `limit` gifts at most. True when the cost got
    there. A visit of the menu goes on while the cost cannot be there yet."""
    money = None
    sold = 0
    most = {}

    def more(tier):
        most["cost"] += _SALE_MOST[tier]
        most["sold"] += 1
        return most["cost"] < sum(gifts.values()) and (limit is None or most["sold"] < limit)

    while True:
        update_money = balance()
        if money is not None and update_money == money:
            return False
        money = update_money

        if money < sum(gifts.values()):
            if limit is not None and sold >= limit:
                return False
            Action(p.SUPER, click=(600, 585), ver="sell").execute(click)
            _shelf_ready()
            most.update(cost=money, sold=sold)
            found, still_open = search_sell((920, 295, 790, 345), tiers, more)
            if still_open and _bar():
                _scroll_shelf()
                adj = 0
                hook_x = random.choice([1088, 1226, 1364, 1501])
                while not _bar("scroll") and _bar():
                    more_found, still_open = search_sell((920, 585, 790, 165), tiers)
                    if not still_open:
                        found += more_found
                        break
                    browse(hook_x, step=-165, adj=adj)
                    ck = LocateRGB.locate(PTH["height_ck"], region=(920, 585, 790, 165))
                    adj = 618 - gui.center(ck)[1] if ck else 0

            if not still_open:
                sold += found
                continue

            close_panel()
            return False
        else:
            return True

_COST_BOX = (857, 175, 99, 57)
_COST_EDGE = (39, 86)           # the panel's edge begins at this row and column of it
_COST_HOLD = 0.3                # s an unclear number has to stay the same
_COST_DIGITS = {}
_COST_INK_MASKS = None
_INK_COST = False               # the colours of the cost do not read here


def _cost_ink_masks():
    """Otsu ink-masks of the cost digit templates (native FHD size), cached.
    Used by the brightness-invariant money fallback."""
    global _COST_INK_MASKS
    if _COST_INK_MASKS is None:
        masks = {}
        for i in range(10):
            t = cv2.imread(PTH[f"cost{i}"])
            if t is None:
                continue
            g = cv2.cvtColor(t, cv2.COLOR_BGR2GRAY)
            _, m = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
            masks[i] = m
        _COST_INK_MASKS = masks
    return _COST_INK_MASKS


def _full_size(region):
    """A part of the screen at its FHD size, whatever the window's."""
    view = screenshot(region=region)
    w, h = region[2:]
    if view.shape[:2] != (h, w):
        view = cv2.resize(view, (w, h), interpolation=(
            cv2.INTER_AREA if view.shape[0] > h else cv2.INTER_CUBIC))
    return view


def _cost_number(marks) -> tuple:
    """The number a set of (score, x, digit) matches spells, the best one
    winning its place, and those winners. (None, []) without any."""
    chosen = []
    for score, x, digit in sorted(marks):
        if all(abs(x - at) > 7 for at, _d, _s in chosen):
            chosen.append((x, digit, score))
    chosen.sort()
    return (int("".join(str(d) for _x, d, _s in chosen)) if chosen else None), chosen


def _read_cost(view):
    """The cost off one look, and whether that look is clear: every digit
    fits closely and nothing bright is left beside them. A 0 also fits the
    8, so the best score decides each place."""
    if not _COST_DIGITS:
        for digit in range(10):
            _COST_DIGITS[digit] = cv2.imread(PTH["cost%d" % digit])
    marks = []
    for digit, tpl in _COST_DIGITS.items():
        res = cv2.matchTemplate(view, tpl, cv2.TM_SQDIFF_NORMED)
        for y, x in zip(*np.where(res <= 0.10)):
            marks.append((float(res[y, x]), int(x) + tpl.shape[1] // 2, digit))
    number, chosen = _cost_number(marks)
    if number is None:
        return None, False
    rest = cv2.cvtColor(view, cv2.COLOR_BGR2GRAY)
    rest[_COST_EDGE[0]:, _COST_EDGE[1]:] = 0      # bright in the game's dark look
    for x, _digit, _score in chosen:
        rest[:, max(0, x - 11):x + 13] = 0
    return number, max(c[2] for c in chosen) <= 0.05 and int(rest.max()) < 120


def _read_money_ink(view):
    """The cost by the shape of its digits alone, for a display that shows
    them near white (HDR, raised brightness) where the tan templates do not
    match. None when no digits are found."""
    g = cv2.cvtColor(view, cv2.COLOR_BGR2GRAY)
    _, shape = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    marks = []
    for digit, mask in _cost_ink_masks().items():
        if mask.shape[0] > shape.shape[0] or mask.shape[1] > shape.shape[1]:
            continue
        res = cv2.matchTemplate(shape, mask, cv2.TM_SQDIFF_NORMED)
        for y, x in zip(*np.where(res <= 0.15)):  # conf >= 0.85 on the ink-mask
            marks.append((float(res[y, x]), int(x), digit))
    return _cost_number(marks)[0]


def balance():
    """The cost on the shop screen. A clear look counts at once, any other
    when the number stays: the screen may still fade in with only some of the
    digits to be read, and right after a purchase the number is red and larger
    for half a second. Raises when it does not read for 20 s."""
    global _INK_COST
    start, last, since, cleared = time.time(), None, 0.0, False
    while True:
        view = _full_size(_COST_BOX)
        number, clear = _read_cost(view)
        if number is not None:
            _INK_COST = False
        elif _INK_COST or time.time() - start > 1:
            number = _read_money_ink(view)
            if number is not None and not _INK_COST:
                logging.info("balance: the cost is read by the shape of its digits "
                             "(over-bright or HDR capture).")
                _INK_COST = True
        if number != last:
            last, since = number, time.time()
        if number is not None and (clear or time.time() - since >= _COST_HOLD):
            return apply_inflation(number) if p.LVL > 10 else number
        if getattr(p, "stop_event", None) is not None and p.stop_event.is_set():
            raise StopExecution
        if time.time() - start > 20:
            raise RuntimeError("the cost does not read")
        if number is None and not cleared and time.time() - start > 2:
            cleared = True
            if now.button("Confirm"):      # a gift's window came up late
                _close_gift_window()
        time.sleep(0.05)

def apply_inflation(value):
    if 13 > p.LVL > 10:
        value = value // 2
    elif p.LVL >= 13:
        value = value // 3
    return value

def conf_gift() -> bool:
    """Buy the gift just clicked on the buy shelf and take it. False when
    no purchase window came up."""
    try:
        # By the button: Space closes this window without buying.
        if not Action("purchase", ver="connecting").execute(click(wait=3)):
            return False
        connection()
    except Interrupted:
        raise
    except RuntimeError:
        pass
    _close_gift_window()
    return True

def update_shelf():
    shop_shelf = screenshot(region=REG["buy_shelf"])
    shop_shelf = rectangle(shop_shelf, (52, 33), (224, 195), (0, 0, 0), -1)
    for ignore in ["purchased", "cost"]:
        found = [gui.center(box) for box in LocateRGB.locate_all(PTH[str(ignore)], region=REG["buy_shelf"], image=shop_shelf, threshold=20)]
        for res in found:
            shop_shelf = rectangle(shop_shelf, (int(res[0] - 70 - 809), int(res[1] - 25 - 300)), (int(res[0] + 70 - 809), int(res[1] + 150 - 300)), (0, 0, 0), -1)
    return shop_shelf

def filter_x_distance(points, x_tol=2, y_tol=25):
    points = sorted(points, key=lambda p: p[0])
    result = []
    for p in points:
        if all(abs(p[0] - q[0]) >= x_tol or abs(p[1] - q[1]) > y_tol for q in result):
            result.append(p)
    return result

def get_shop(shop_shelf):
    tier1 = [gui.center(box) for box in LocateRGB.locate_all(PTH["buy1"], region=REG["buy_shelf"], image=shop_shelf, threshold=3.5, conf=0.92, method=cv2.TM_SQDIFF_NORMED)]
    tier4 = [gui.center(box) for box in LocateRGB.locate_all(PTH["buy4"], region=REG["buy_shelf"], image=shop_shelf, threshold=10, conf=0.92, method=cv2.TM_SQDIFF_NORMED)]
    tier1 = filter_x_distance(tier1)
    have = {1: [], 2: [], 3: []}
    visited = set()
    for i, pt_i in enumerate(tier1):
        if i in visited: continue
        count = 1
        for j in range(i + 1, len(tier1)):
            pt_j = tier1[j]
            if all(abs(pt_i[k] - pt_j[k]) <= 25 for k in range(2)):
                visited.add(j)
                count += 1
        have[min(count, 3)].append(pt_i)
    have[1] = [
        (fx, fy) for (fx, fy) in have[1]
        if not any(abs(fx - x) <= 25 and abs(fy - y) <= 25 for (x, y) in tier4)
    ]
    return have


def buy_skill3():
    if balance() <= 120: 
        return
    
    if (p.SUPER == "shop" and 
       (now.button("purchased") or 
        now.button("cost", "purchased"))): 
        return
    
    sold = []
    if p.SUPER == "supershop":
        sold = LocateGray.locate_all(PTH["purchased"], region=REG["purchased_sup!"])
        if now.button("cost", "purchased_sup!") or len(sold) >= 2:
            return

    coord = None
    for sinner in p.SELECTED[:7]:
        box = LocateGray.locate(PTH[f"{sinner.lower()}_s3"], region=REG["buy_s3"], conf=0.85)
        if box:
            coord = gui.center(box)
            if len(sold) > 0:
                sold_coord = gui.center(sold[0])
                if abs(coord[0] - sold_coord[0]) < 100:
                    continue
            break
    else:
        return
    
    if coord == None or coord[1] - 120 < 0:
        return

    ClickAction((coord[0], coord[1] - 120), ver="replace").execute(click)
    win_click(1442, 497)
    win_click(1187, 798)
    if not wait_while_condition(lambda: not loc.button("connecting", wait=0.5), lambda: win_click(1187, 798), timer=1):
        win_click(953, 497)
        win_click(1187, 798)
        if not wait_while_condition(lambda: not loc.button("connecting", wait=0.5), lambda: win_click(1187, 798), timer=2):
            win_click(772, 800)
            return
    connection()


def revive_idiots():
    if getattr(p, "SKIP_SINNER_HEALING", False):
        logging.info("Skipping revive_idiots (Behaviour: Skip sinner healing).")
        return
    revivals = min(p.DEAD, balance()//100)
    if revivals < 1: return
    
    ClickAction((293, 705), ver="return").execute(click)
    for _ in range(revivals):
        if not wait_while_condition(lambda: now.button("return"), lambda: win_click(1545, 690), timer=3):
            Action("return", ver=p.SUPER).execute(click)
            return
        Action("no_hp", ver="select").execute(click_rgb)
        Action("select", ver="connecting").execute(click)
        connection()
        p.DEAD -= 1
        ClickAction((1545, 500), ver="return").execute(click)
        time.sleep(0.2)
    Action("return", ver=p.SUPER).execute(click)
    time.sleep(0.2)

def heal_all():
    if getattr(p, "SKIP_SINNER_HEALING", False):
        logging.info("Skipping heal_all (Behaviour: Skip sinner healing).")
        return
    if balance() < 100: return

    ClickAction((293, 705), ver="return").execute(click)
    try:
        ClickAction((1545, 500), ver="connecting").execute(click)
        connection()
        time.sleep(0.2)
    finally:
        ClickAction((1545, 500), ver="return").execute(click)
        Action("return", ver=p.SUPER).execute(click)
        time.sleep(0.2)

def leave():
    """Out of the shop through its Leave window."""
    ClickAction((1705, 967), ver="ConfirmInvert").execute(click)
    wait_still(REG["ConfirmInvert"], timer=0.7, looks=1)    # it takes no key while it swings in
    for _ in range(3):
        wait_while_condition(lambda: now.button("ConfirmInvert"),
                             lambda: gui.press("space"), interval=0.5, timer=5)
        if wait_while_condition(lambda: now.button(p.SUPER), interval=0.05, timer=2):
            return


# --- Generic Skill Replacement (all 12 sinners) ----------------------------
# Driven by p.SKILL_REPLACE_* (active set, priority, run quota, per-shop counters).
# shop() resets the per-shop counters; start_skill_swaps() gives each run its quota.

# UI label -> PTH stem for the shop offer card template.
_SKILL_REPLACE_OFFERS = {
    "Yi Sang":     "srep_yisang",
    "Faust":       "srep_faust",
    "Don Quixote": "srep_donquixote",
    "Ryōshū":      "srep_ryoshu",
    "Meursault":   "srep_meursault",
    "Hong Lu":     "srep_honglu",
    "Heathcliff":  "srep_heathcliff",
    "Ishmael":     "srep_ishmael",
    "Rodion":      "srep_rodion",
    "Sinclair":    "srep_sinclair",
    "Outis":       "srep_outis",
    "Gregor":      "srep_gregor",
}

# Swap-key (UI stored value) -> PTH stem for the in-menu button.
_SKILL_REPLACE_SWAPS_PTH = {
    "1>2": "srep_swap12",
    "1>3": "srep_swap13",
    "2>3": "srep_swap23",
}

_SKILL_REPLACE_MENU = "srep_menu"

# The shelf row the offers hang in: their labels are centred near y 513 to
# 526, the first tile's in a shop, the second and third in a Super Shop.
_SKILL_REPLACE_ROW = (780, 420, 980, 200)

# Offer artwork is the LABEL strip below the clickable button (~this many px above the template centre).
_SKILL_REPLACE_BUTTON_Y_OFFSET = 110

# The menu's Cancel (the grab dialog's Cancel art) in the row it shares
# with Confirm. Esc does not close the menu: it opens the pause menu.
_SKILL_REPLACE_BUTTONS = (560, 770, 420, 90)
_SKILL_REPLACE_CANCEL = (784, 813)

# What each swap costs, and where the menu draws the arrow between its two
# skills.
_SKILL_REPLACE_COST = {"1>2": 45, "2>3": 75, "1>3": 120}
_SKILL_REPLACE_HEADS = (250, 255, 1400, 95)
_SKILL_REPLACE_ARROWS = {"1>2": (447, 520, 40, 30),
                         "2>3": (937, 520, 40, 30),
                         "1>3": (1425, 520, 40, 30)}


def _skill_replace_cap_for_super(super_kind: str) -> int:
    """Distinct sinners that may be swapped during one shop visit (1 normal, 2 super)."""
    return 2 if super_kind == "supershop" else 1


def _offer_conf(stem, region):
    """Best gray/RGB confidence for one offer label template in `region`."""
    try:
        return max(LocateGray.get_conf(PTH[stem], region=region),
                   LocateRGB.get_conf(PTH[stem], region=region))
    except Exception:
        return 0.0


def _swap_sinner_order(names) -> list:
    """The sinners in the run's deploy order, those outside the squad after
    them: with the cost for one offer only, the first one gets it."""
    squad = [str(n).upper() for n in (getattr(p, "SELECTED", None) or [])]
    roster = list(_SKILL_REPLACE_OFFERS)

    def rank(name):
        key = _SKILL_REPLACE_OFFERS.get(name, "").rpartition("_")[2].upper()
        return (squad.index(key) if key in squad else len(squad),
                roster.index(name) if name in roster else len(roster))

    return sorted(names, key=rank)


def _scan_active_sinner_offer():
    """Probe for the first ACTIVE sinner whose offer is on screen and not yet
    swapped this visit. Returns (sinner_name, template_stem, box) or all-None."""
    active = getattr(p, "SKILL_REPLACE_ACTIVE", None) or set()
    done = getattr(p, "SKILL_REPLACE_SINNERS_THIS_SHOP", None) or set()
    pending = _swap_sinner_order(s for s in active if s not in done)
    skipped_already_done = sorted(s for s in active if s in done)
    skipped_no_template = []
    for sinner_name in pending:
        tpl = _SKILL_REPLACE_OFFERS.get(sinner_name)
        if not tpl or tpl not in PTH:
            skipped_no_template.append(sinner_name)
            continue
        # Gray, then RGB at 0.80: the slack lets tinted cards through.
        box = LocateGray.locate(PTH[tpl], region=_SKILL_REPLACE_ROW, conf=0.80)
        if box is None:
            box = LocateRGB.locate(PTH[tpl], region=_SKILL_REPLACE_ROW, conf=0.80)
        if box:
            # The label strips share glyph runs ("Replace R...'s Skill"), so a
            # near-name card can cross the 0.80 bar (Rodion's card matched
            # srep_ryoshu). Accept only when the claimed sinner's template is
            # the BEST match among all 12 at that spot; the true sinner's own
            # label always outscores a lookalike there.
            left, top, w, h = box
            reg = (max(0, int(left) - 12), max(0, int(top) - 12),
                   int(w) + 24, int(h) + 24)
            claimed = _offer_conf(tpl, reg)
            best_stem, best_conf = tpl, claimed
            for other_stem in _SKILL_REPLACE_OFFERS.values():
                if other_stem == tpl or other_stem not in PTH:
                    continue
                c = _offer_conf(other_stem, reg)
                if c > best_conf:
                    best_stem, best_conf = other_stem, c
            if best_stem != tpl:
                logging.info(
                    "Skill replace scan: %s matched at %.2f but the card reads "
                    "as %s (%.2f) - not %s's offer, skipping.",
                    sinner_name, claimed, best_stem, best_conf, sinner_name)
                continue
            return sinner_name, tpl, box
    _log = (logging.info if not getattr(p, "SKILL_REPLACE_SCAN_LOGGED", False)
            else logging.debug)
    p.SKILL_REPLACE_SCAN_LOGGED = True
    _log(
        "Skill replace scan: nothing matched. active=%d, pending=%s, "
        "already-this-shop=%s, missing-template=%s",
        len(active), pending, skipped_already_done, skipped_no_template)
    return None, None, None


def start_skill_swaps():
    """A new run's swaps: every count afresh, nothing refused yet."""
    p.SKILL_REPLACE_REMAINING = {
        n: dict(caps)
        for n, caps in (getattr(p, "SKILL_REPLACE_REPEATS", None) or {}).items()
    }
    p.SKILL_REPLACE_REFUSED = set()


def _swap_candidates(sinner_name: str) -> list:
    """The swaps of this sinner's priority list the run may still take, in
    the list's order: a count left for it, and not refused by the game."""
    order = (getattr(p, "SKILL_REPLACE_ORDER", None) or {}).get(sinner_name, [])
    remaining = (getattr(p, "SKILL_REPLACE_REMAINING", None) or {}).get(sinner_name, {})
    refused = getattr(p, "SKILL_REPLACE_REFUSED", None) or set()
    keys = []
    for key in order:
        if (sinner_name, key) in refused or key not in _SKILL_REPLACE_SWAPS_PTH:
            continue
        try:
            if int(remaining.get(key, 0) or 0) > 0:
                keys.append(key)
        except (TypeError, ValueError):
            continue
    return keys


def open_swaps() -> list:
    """What the skill swaps this visit may still take come to, one price for
    each: the first pick of every active sinner whose offer has not been
    looked at yet, no more than the visit's cap has left. Nothing before
    the visit's Swap has had its turn."""
    if (not p.SWAPS_OPEN or not getattr(p, "SKILL_REPLACE_ACTIVE", None)
            or int(getattr(p, "LVL", 1) or 1)
            in (getattr(p, "SKILL_REPLACE_SKIP_FLOORS", None) or ())):
        return []
    seen = getattr(p, "SKILL_REPLACE_SINNERS_THIS_SHOP", None) or ()
    picks = [_swap_candidates(name) for name in p.SKILL_REPLACE_ACTIVE
             if name not in seen]
    left = (_skill_replace_cap_for_super(p.SUPER)
            - int(getattr(p, "SKILL_REPLACE_USED_THIS_SHOP", 0) or 0))
    prices = sorted((_SKILL_REPLACE_COST[keys[0]] for keys in picks if keys),
                    reverse=True)
    return prices[:max(0, left)]


def _wait_for_skill_replace_menu(timeout_s: float = 5.0) -> bool:
    """Block until the swap menu is visible or `timeout_s` elapses."""
    if _SKILL_REPLACE_MENU not in PTH:
        return False
    return wait_while_condition(lambda: not _skill_replace_menu_up(), interval=0.05,
                                timer=timeout_s)


def _skill_replace_menu_up() -> bool:
    """Gray, then RGB at the same conf: a tinted overlay can drop gray."""
    tpl = PTH[_SKILL_REPLACE_MENU]
    return bool(LocateGray.check(tpl, wait=False, conf=0.85)
                or LocateRGB.check(tpl, wait=False, conf=0.85))


def _skill_replace_menu_closed(timeout_s: float) -> bool:
    return wait_while_condition(_skill_replace_menu_up, interval=0.05, timer=timeout_s)


def _swap_lit(key: str) -> bool:
    """Whether the open menu offers this swap: the arrow between its two
    skills is bright yellow (value about 250) when it does, dark (about
    100) when the cost or the identity does not allow it."""
    hsv = cv2.cvtColor(screenshot(region=_SKILL_REPLACE_ARROWS[key]),
                       cv2.COLOR_BGR2HSV)
    coloured = hsv[..., 1] >= 120
    return bool(coloured.any() and int(hsv[..., 2][coloured].max()) >= 170)


def _swaps_offered() -> set:
    """The swaps the menu offers, once two looks in a row agree on some;
    the menu is still fading in when its title matches. Empty when none
    ever lights."""
    last = set()
    for turn in range(15):
        if turn:
            time.sleep(0.08)
        seen = {key for key in _SKILL_REPLACE_ARROWS if _swap_lit(key)}
        if seen and seen == last:
            break
        last = seen
    return last


def _swap_priced(swap_tpl) -> bool:
    """Whether the menu shows its first page, a price above every swap."""
    return bool(LocateGray.check(PTH[swap_tpl], region=_SKILL_REPLACE_HEADS, wait=False))


def _press_swap(sinner_name, key):
    """Pick the swap in the open menu and confirm it; the game asks twice
    (preview, then commit). A missed click is repeated up to twice while
    the menu stays up. True once the swap is made, False when the menu
    never took it, None when the menu went away without a confirm."""
    swap_tpl = _SKILL_REPLACE_SWAPS_PTH[key]
    confirms = 0
    for attempt in range(3):
        if attempt:
            if _skill_replace_menu_closed(1.2):
                break
            logging.info("Skill replace: %s %s menu still visible; retry %d/2.",
                         sinner_name, key, attempt)
        # The second question has no price headings any more.
        asked = bool(confirms) and not _swap_priced(swap_tpl)
        if not asked and (swap_tpl not in PTH or not tap_center(
                swap_tpl, tsize=(46, 22), wait=2 if attempt else 3)):
            logging.warning("Skill replace: %s %s button not visible inside "
                            "the menu.", sinner_name, key)
            break
        for n in range(int(asked), 2):
            if n and not asked:
                wait_while_condition(lambda: _swap_priced(swap_tpl), interval=0.05,
                                     timer=0.6)
            if not tap_center("packconfirm", tsize=(60, 22), wait=3):
                if not attempt:
                    logging.warning("Skill replace: confirm %d/2 not found "
                                    "after %s %s.", n + 1, sinner_name, key)
                break
            confirms += 1
    if not _skill_replace_menu_closed(1.2):
        return False
    return True if confirms else None


def _swap_not_made(sinner_name, key, funds):
    """A swap on the list the game would not make. With its price in hand
    it is the identity (no Skill 3 yet, or no copy of the skill left): it
    is not tried again until another swap changes the skills. Short of the
    price it stays on the list for the next shop."""
    price = _SKILL_REPLACE_COST[key]
    if funds is None or funds < price:
        logging.info("Skill replace: %s %s is not on offer with %s cost (it "
                     "takes %d); it stays on the list for the next shop.",
                     sinner_name, key, "unknown" if funds is None else funds, price)
    else:
        p.SKILL_REPLACE_REFUSED.add((sinner_name, key))
        logging.warning("Skill replace: Confirm stays grey for %s %s with %d "
                        "cost, so the game refuses it for this identity; not "
                        "tried again this run.", sinner_name, key, funds)


def _cancel_swap_menu(sinner_name) -> bool:
    """Close the swap menu with its Cancel, so the visit does not go on
    behind it."""
    for _ in range(2):
        if not tap_center("Cancel", region=_SKILL_REPLACE_BUTTONS,
                          tsize=(40, 12), wait=1):
            if not _skill_replace_menu_up():
                return True
            win_click(*_SKILL_REPLACE_CANCEL, tsize=(40, 12))
        if _skill_replace_menu_closed(2.0):
            return True
    logging.error("Skill replace: the %s menu would not close.", sinner_name)
    return False


def _swap_from_menu(sinner_name, keys):
    """With the menu open: make the first swap of the list the game offers,
    and close the menu when it offers none of them. Returns the swap made,
    or None, and the ones before it the game would not make."""
    offered, refused = _swaps_offered(), []
    if not offered:
        # Nothing reads as lit: the cost covers none, or the colours are
        # off on this display. The first pick is put to the test.
        keys = keys[:1]
    for i, key in enumerate(keys):
        if offered and key not in offered:
            refused.append(key)
            continue
        if i:
            logging.info("Skill replace: %s takes %s, the next on the list.",
                         sinner_name, key)
        made = _press_swap(sinner_name, key)
        if made:
            return key, refused
        if made is None:
            return None, refused
        refused.append(key)
        dump_template_diag("skill_swap", "packconfirm", "Cancel",
                           _SKILL_REPLACE_MENU, _SKILL_REPLACE_SWAPS_PTH[key],
                           note="%s %s: Confirm never took" % (sinner_name, key))
    _cancel_swap_menu(sinner_name)
    return None, refused


def do_skill_replace():
    """Take the skill swap offers of the active sinners on the shop shelf,
    each by its own priority list. Returns the swap count taken (0..2).
    Per-shop cap: 1 for shop, 2 for supershop."""
    if not getattr(p, "SKILL_REPLACE_ACTIVE", None):
        logging.info("Skill replace: no sinners enabled - nothing to do.")
        return 0
    floor = int(getattr(p, "LVL", 1) or 1)
    if floor in (getattr(p, "SKILL_REPLACE_SKIP_FLOORS", None) or ()):
        logging.info("Skill replace: floor %d takes no offer (Floor Packs/"
                     "Market) - nothing to do.", floor)
        return 0
    if _SKILL_REPLACE_MENU not in PTH:
        # Without the menu detector, no way to confirm we opened the swap UI.
        logging.warning("Skill replace: %s template missing - disabled for "
                        "this run.", _SKILL_REPLACE_MENU)
        return 0

    cap = _skill_replace_cap_for_super(p.SUPER)
    if getattr(p, "SKILL_REPLACE_USED_THIS_SHOP", 0) >= cap:
        return 0

    swaps_taken = 0
    # Re-probe each iteration: a successful swap may expose a 2nd offer.
    while (getattr(p, "SKILL_REPLACE_USED_THIS_SHOP", 0) + swaps_taken) < cap:
        sinner_name, tpl, box = _scan_active_sinner_offer()
        if sinner_name is None:
            break

        # One look per sinner and visit, whatever comes of it.
        p.SKILL_REPLACE_SINNERS_THIS_SHOP.add(sinner_name)
        keys = _swap_candidates(sinner_name)
        if not keys:
            logging.info(
                "Skill replace: nothing left on %s's list this run (counts "
                "used up, 0 or refused); the offer is not opened.", sinner_name)
            continue

        # Detected template is the LABEL strip; the button sits ~110px above.
        center_x, center_y = gui.center(box)
        click_x = center_x
        click_y = center_y - _SKILL_REPLACE_BUTTON_Y_OFFSET
        logging.info(
            "Skill replace: opening %s offer for %s (template center "
            "(%d, %d), click target (%d, %d)).",
            sinner_name, ", then ".join(keys), center_x, center_y, click_x, click_y)
        win_click(click_x, click_y, tsize=(10, 10))
        if not _wait_for_skill_replace_menu(timeout_s=3.6):
            logging.warning(
                "Skill replace: opened %s offer but the swap menu did not appear.",
                sinner_name)
            continue

        chosen, refused = _swap_from_menu(sinner_name, keys)
        if chosen is None:
            if refused:
                try:
                    funds = _settled_cost()
                except RuntimeError:
                    funds = None
                for key in refused:
                    _swap_not_made(sinner_name, key, funds)
            continue
        if refused:
            logging.info("Skill replace: %s %s is not on offer.", sinner_name,
                         ", ".join(refused))
        wait_still(REG["buy_shelf"], timer=0.6, looks=1)    # dark behind the menu

        # Commit the swap. It changed the identity's skills, so what the
        # game refused before may be on offer the next time.
        caps_for_sinner = p.SKILL_REPLACE_REMAINING.setdefault(sinner_name, {})
        caps_for_sinner[chosen] = max(
            0, int(caps_for_sinner.get(chosen, 0) or 0) - 1)
        p.SKILL_REPLACE_REFUSED = {
            r for r in p.SKILL_REPLACE_REFUSED if r[0] != sinner_name}
        swaps_taken += 1
        p.RUN_SKILL_REPLACES = int(getattr(p, "RUN_SKILL_REPLACES", 0) or 0) + 1
        logging.info("Skill replace: %s %s applied. Run total: %d "
                     "skill-replace(s).", sinner_name, chosen,
                     p.RUN_SKILL_REPLACES)

    p.SKILL_REPLACE_USED_THIS_SHOP = (
        getattr(p, "SKILL_REPLACE_USED_THIS_SHOP", 0) + swaps_taken
    )
    return swaps_taken


# --- The market ---------------------------------------------------------------
# A visit takes its actions in the order they were set (run_market): the skill
# swaps, the gifts tagged Buy, the Fuse targets, the ones tagged Sell and the
# upties.

# Safety net on per-target fusion attempts: fusion is random, so a wrong result
# re-fuses from the remaining pool; the cap bounds that if verify keeps missing.
_CUSTOM_FUSE_CAP = 6
# Buying trips one fuse session may make: a craft can land on another gift
# and leave the pool short again.
_FUEL_TRIPS_CAP = 3


def _keyword_checks(keyword):
    """The TEAMS 'checks' entry whose affinity tab matches a catalog gift's
    keyword, used to pick the fuse keyword tab. None for keywordless/unknown."""
    team = TEAMS.get(str(keyword or "").upper())
    return team.get("checks") if team else None


def _open_fuse_menu() -> bool:
    """Open the fuse menu from the shop screen."""
    up = lambda: now.button("keywordSel") or now.button("fuse")
    for _ in range(3):
        if loc.button(p.SUPER, wait=1):
            win_click(410, 580)
            wait_while_condition(lambda: not up(), interval=0.05, timer=2.5)
        if up():
            return True
    return False


def _reopen_fuse_menu() -> bool:
    """The fuse menu again after a buying trip, tried a second time once
    whatever the trip left over the shop is closed, and pictured when that
    fails too."""
    for attempt in (1, 2):
        try:
            if _open_fuse_menu():
                if attempt == 2:
                    logging.info("Market: the fuse menu opened at the "
                                 "second try.")
                return True
        except RuntimeError as exc:
            logging.info("Market: the fuse menu click failed: %s", exc)
        if attempt == 1:
            close_panel()
    dump_template_diag("fuse_reopen", p.SUPER, "fuse", "keywordSel",
                       note="the fuse menu would not reopen after buying")
    return False


def _select_fuse_keyword(checks) -> bool:
    """Inside the open fuse menu: pick the `checks` keyword through the
    selector in the middle (confirm_affinity pattern, bounded). True only
    once the dialog has gone and the shelf shows a keyword."""
    _open_keyword_window()
    if not wait_while_condition(lambda: not now_rgb.button(checks[3], "affinity!"),
                                interval=0.05, timer=0.3):
        win_moveTo(605, 612)        # it lights up the keyword it lies on
    for _ in range(8):
        click_rgb.button(checks[3], "affinity!", wait=1.5)
        win_click(1194, 841, tsize=(100, 30))
        wait_while_condition(lambda: now.button("keywordSel"), interval=0.1, timer=1.5)
        if not now.button("keywordSel") and not now.button("notSelected"):
            return True
        _open_keyword_window()
    return False


def _open_keyword_window() -> None:
    """The fuse menu's keyword button. A menu still coming up drops the click,
    so it is made again after a second."""
    shut = lambda: not now.button("keywordSel")
    if shut() and not wait_while_condition(shut, lambda: win_click(469, 602), interval=1, timer=3):
        ClickAction((469, 602), ver="keywordSel").execute(shop_click)


def _open_fuse_keyword(checks):
    """Open the fuse menu and select the `checks` keyword. True on select."""
    return _open_fuse_menu() and _select_fuse_keyword(checks)


def _shelf_view(shelf=None):
    """The owned shelf in view at rest, or the capture `shelf` of it,
    brightened for the catalogue scan. Above the "E.G.O Gifts Owned" header
    the fuse menu lists the fusions on offer, which are not owned: that part
    is black."""
    reg = REG["fuse_shelf"]
    image = amplify(_shelf_frame() if shelf is None else shelf)
    box = LocateGray.locate(PTH["gifts_owned"], region=reg)
    if box:
        image = rectangle(image, (0, 0), (reg[2], int(gui.center(box)[1] - reg[1])),
                          (0, 0, 0), -1)
    return image


def _owned_pages():
    """The currently-open owned shelf (fuse, enhance or sell menu): the view
    as it stands, then page by page from the top."""
    shelf = _shelf_ready()
    if not _bar("scroll") and _bar():
        yield _shelf_view(shelf)
        _scroll_shelf(up=True)
        shelf = None
    hook_x = random.choice(_SHELF_HOOKS)
    for _page in range(8):
        yield _shelf_view(shelf)
        shelf = None
        if _bar("scroll.0") or not _bar():
            return
        browse_fast(hook_x)


def _shelf_has_catalog(name):
    """Scan the currently-open owned shelf for catalog gift `name`. Returns
    the first hit (x, y), with its page still showing, or None."""
    from .market_catalog import load_market_catalog
    entry = load_market_catalog().get(name) or {}
    if not entry.get("path"):
        return None
    for page in _owned_pages():
        hit = _market_scan(page, REG["fuse_shelf"], [name])
        if hit:
            return hit[name]
    return None


def owned_catalog(names) -> set:
    """Which of the catalog gifts `names` the currently-open owned shelf
    shows."""
    left, seen = list(names), set()
    for page in _owned_pages():
        seen.update(_market_scan(page, REG["fuse_shelf"], left))
        left = [n for n in left if n not in seen]
        if not left:
            break
    return seen


# Typical shelf prices by tier (the wiki's gift table: medians 148, 200,
# 250 and 400, nearly every gift within 40 of them). A purchase is weighed
# against them and tried only with the price and that margin above what
# is kept back; the game itself hides what the cost cannot cover.
_SHELF_PRICE = {1: 150, 2: 200, 3: 250, 4: 400}
_PRICE_MARGIN = 40
# Purchases that may fail in one buying trip before it is given up.
_BUY_FAILS_CAP = 2
# A tier 3 shows on about one shelf in three (the owner's run logs: 28
# bought against 51 shelves without one), so finding one is reckoned at
# the next three refreshes' fees.
_TIER3_SHELVES = 3
# Shelves in a row with nothing bought before the trip is given up, and
# shelves in a row showing no gift at all (the shelf is not being read).
_DRY_SHELVES_CAP = 12
_BLIND_SHELVES_CAP = 3


def _free_refreshes() -> int:
    """Free shelf refreshes per shop visit (Star of the Beginning: one,
    two at ++)."""
    level = int((getattr(p, "BUFF", None) or [0])[0] or 0)
    return 2 if level >= 3 else 1 if level else 0


def _refresh_fee() -> int:
    """What the next shelf refresh costs: nothing while a free one is left,
    else 15 for it and 15 more for every refresh made in this visit, the
    free ones included."""
    done = int(getattr(p, "SHELF_REFRESHES", 0) or 0)
    return 0 if done < _free_refreshes() else 15 * (done + 1)


def _search_fee() -> int:
    """What looking for a tier 3 is expected to cost in refresh fees from
    here in the visit."""
    done = int(getattr(p, "SHELF_REFRESHES", 0) or 0)
    return sum(15 * (n + 1) for n in range(done, done + _TIER3_SHELVES)
               if n >= _free_refreshes())


def _refresh_shelf():
    """Click the shelf refresh and count it for the visit. The new shelf is
    there as soon as the game has answered; one that looks the same means the
    click was lost."""
    for _ in range(2):
        old = screenshot(region=REG["buy_shelf"])
        win_click(1489, 177, tsize=(180, 53))
        connection()
        if wait_while_condition(lambda: block_change(
                screenshot(region=REG["buy_shelf"]), old) < 3, interval=0.05, timer=0.6):
            break
    p.SHELF_REFRESHES = int(getattr(p, "SHELF_REFRESHES", 0) or 0) + 1


def _keyword_fee() -> int:
    """What the next Keyword Refresh costs: 90, and 15 more for every
    refresh made in this visit, the free ones included."""
    return 90 + 15 * int(getattr(p, "SHELF_REFRESHES", 0) or 0)


def _keyword_refresh(keyword) -> bool:
    """A Keyword Refresh of the shelf set to `keyword`, counted for the
    visit like a plain one, whose fee it raises. True once another shelf
    hangs there."""
    checks = _keyword_checks(keyword)
    if checks is None:
        return False
    old, fee = screenshot(region=REG["buy_shelf"]), _keyword_fee()
    try:
        Action(p.SUPER, click=(1715, 176), ver="keywordRef").execute(shop_click)
    except RuntimeError as exc:
        logging.warning("Keyword Refresh: its window did not open (%s).", exc)
        return False
    for _ in range(4):
        click_rgb.button(checks[3], "affinity!", wait=1.5)
        win_click(1194, 841, tsize=(100, 30))
        if wait_while_condition(
                lambda: now.button("keywordRef") and not now.button("connecting"),
                interval=0.1, timer=1.5):
            break
    else:
        logging.warning("Keyword Refresh: %s would not confirm.", keyword)
        close_panel()
        return False
    connection()
    wait_still(REG["buy_shelf"], timer=1, looks=1)
    if block_change(screenshot(region=REG["buy_shelf"]), old) < 3:
        logging.warning("Keyword Refresh: the shelf is still the same.")
        return False
    p.SHELF_REFRESHES = int(getattr(p, "SHELF_REFRESHES", 0) or 0) + 1
    logging.info("Keyword Refresh: %s for %d cost.", keyword, fee)
    return True


def new_shelf(keyword=None) -> bool:
    """Another shelf: a plain refresh, or a Keyword Refresh set to `keyword`.
    A skill swap it offers is taken once the visit's Swap has had its turn.
    False when the refresh did not go through."""
    if keyword is None:
        _refresh_shelf()
    elif not _keyword_refresh(keyword):
        return False
    time.sleep(0.05)
    if p.SWAPS_OPEN and getattr(p, "SKILL_REPLACE_ACTIVE", None):
        do_skill_replace()
    return True


def _new_shelf_only() -> bool:
    """A plain refresh. Whether its fee is all that was spent: a skill swap
    may have been taken from the new shelf."""
    swaps = int(getattr(p, "RUN_SKILL_REPLACES", 0) or 0)
    return new_shelf() and int(getattr(p, "RUN_SKILL_REPLACES", 0) or 0) == swaps


def _shelf_gifts(shelf, names) -> dict:
    """The catalogue gifts `names` on sale on the buy shelf capture,
    {name: (x, y)}. Each tile goes to the gift that fits it best, the
    look-alikes of `names` included."""
    if not names:
        return {}
    looked = list(dict.fromkeys(list(names) + [t for n in names for t in _twins_of(n)]))
    tpls = {n: _market_tpl(n, "buy_path") for n in looked}
    image, reg, comp = amplify(shelf), REG["buy_shelf"], p.WINDOW[2] / 1920.0
    side, fits = int(2 * _TILE_REACH * comp), []
    dark = LOOK["dark"]
    gate = _DARK_SALE_CONF if dark else _MARKET_CONF
    for tile in _SHELF_TILES:
        x0, y0 = (int((at - _TILE_REACH - lo) * comp) for at, lo in zip(tile, reg))
        view = image[y0:y0 + side, x0:x0 + side]
        for name, tpl in tpls.items():
            if tpl is None:
                continue
            conf, (x, y), (w, h) = _catalog_fit(view, tpl, gate, badge=not dark)
            if conf >= gate:
                fits.append((conf, name, tile, (int(reg[0] + (x0 + x + w / 2.0) / comp),
                                                int(reg[1] + (y0 + y + h / 2.0) / comp))))
    found, taken = {}, set()
    for _conf, name, tile, pos in sorted(fits, reverse=True):
        if name not in found and tile not in taken:
            found[name] = pos
            taken.add(tile)
    return {n: pos for n, pos in found.items() if n in names}


def _settled_cost(tries=4, pause=0.1) -> int:
    """The cost once two readings in a row agree: the number can be caught
    mid-change right after a purchase or a paid refresh."""
    last = balance()
    for _ in range(tries):
        time.sleep(pause)
        seen = balance()
        if seen == last:
            break
        last = seen
    return last


def _buy_shelf_gift(pos, funds, **click):
    """Buy the gift at `pos` on the buy shelf. The purchase counts once the
    cost has dropped: returns the cost left, or None when it did not go
    through (a dialog left open is closed)."""
    win_click(pos, **click)
    if conf_gift() is not False:
        for _ in range(5):
            try:
                left = _settled_cost()
            except RuntimeError:
                break
            if left < funds:
                return left
            time.sleep(0.2)
    close_panel()
    return None


def _tier3_first(tier, pool, missing) -> bool:
    """Whether a tier 4 short of its tier 3s gets one made from spare
    tier 2s first (three for it, one left for the craft)."""
    return bool(missing and int(tier) == 4 and p.SUPER == "shop"
                and len(pool[3]) < 2 and len(pool[2]) >= 4)


def plan_fuel(have, tiers):
    """What the crafts still owed take from the fuel pool, found by
    replaying the session's own fusing on the counts. `have` is {tier:
    count} of the pool, `tiers` the targets in order. A tier 4 takes two
    tier 3 and a tier 2 (a third tier 3 does as well; with a spare tier 4,
    one tier 3 and any other gift), spare tier 2s are turned into a tier 3
    first, and a Super Shop's cheaper fusions count as they are. Returns
    (crafts, deficit): the tier 3s crafted on the way, and {tier: count}
    still to buy."""
    pool = {t: [0] * max(0, int(have.get(t, 0) or 0)) for t in (1, 2, 3, 4)}
    ranges = fusion_ranges if p.SUPER == "shop" else super_ranges
    deficit = {3: 0, 2: 0}
    crafts = 0
    for tier in tiers:
        tier = int(tier)
        for _ in range(4):                 # a tier 3 or two on the way, then the craft
            combo, missing = decide_fusion(tier, pool)
            if combo is None:
                break
            if _tier3_first(tier, pool, missing):
                combo, missing = (2, 2, 2), None
            for t, n in (missing or {}).items():
                deficit[t] = deficit.get(t, 0) + n
                pool[t] += [0] * n
            for t in combo:
                pool[t].pop()
            if sum(item_points[t] for t in combo) >= ranges[tier][0]:
                break
            pool[3].append(0)
            crafts += 1
    return crafts, deficit


def _fuel_cost(deficit) -> int:
    """What a deficit comes to at typical shelf prices."""
    return sum(_SHELF_PRICE[t] * n for t, n in deficit.items())


def _fuel_pick(have, tiers, on_sale, room, search_fee=0):
    """The shelf tier worth buying towards these crafts, or None: a tier 2
    that turns spare tier 2s into a missing tier 3, a tier 3 while one is
    short, and with the tier 3s in hand the cheapest gift that finishes a
    craft. With no tier 3 on the shelf, tier 2s towards one are bought
    once they come cheaper than a tier 3 and the `search_fee` of looking
    for it. Only what `room` covers is considered."""
    deficit = plan_fuel(have, tiers)[1]
    owed = _fuel_cost(deficit)

    def saved(tier, count=1):
        if not on_sale.get(tier) or room < _SHELF_PRICE[tier] + _PRICE_MARGIN:
            return 0
        trial = dict(have)
        trial[tier] = int(trial.get(tier, 0) or 0) + count
        return owed - _fuel_cost(plan_fuel(trial, tiers)[1])

    if saved(2) > _SHELF_PRICE[2]:
        return 2
    if deficit.get(3):
        if saved(3) > 0:
            return 3
        more = next((n for n in (2, 3) if saved(2, n) >= _SHELF_PRICE[3]), None)
        if (more and more * _SHELF_PRICE[2] <= _SHELF_PRICE[3] + search_fee
                and room >= more * _SHELF_PRICE[2] + _PRICE_MARGIN):
            return 2
        return None
    return next((tier for tier in (1, 2, 3) if saved(tier) > 0), None)


def _spare_tier1(have, tiers) -> int:
    """How many tier 1 gifts of the pool no craft still owed would use: all
    of them in a regular shop without a spare tier 4."""
    ones = int(have.get(1, 0) or 0)
    base = _fuel_cost(plan_fuel(have, tiers)[1])
    spare = ones
    while spare:
        trial = dict(have)
        trial[1] = ones - spare
        if _fuel_cost(plan_fuel(trial, tiers)[1]) <= base:
            break
        spare -= 1
    return spare


def _near(pos, others, tol=40) -> bool:
    return any(abs(pos[0] - o[0]) <= tol and abs(pos[1] - o[1]) <= tol
               for o in others)


def _buy_fuel(have, names, tier_of, keep=0, paid_for=None, stock=None,
              raise_cost=None, outright=False, aside=(), parts=None):
    """One buying trip on the shop screen for the crafts still owed, in
    their order. A gift of the plan the shelf sells outright is bought,
    once the cost also covers the fuel of the crafts ranked before it (at
    once with `outright`: a gift on the shelf is cheaper than fusing for
    it). The gifts named in `aside` are never bought as fuel; those of them
    in `parts` go into a recipe and are bought when the cost also covers all
    of that fuel, and leave the list then.
    Otherwise fuel for the first craft that is short: what _fuel_pick
    finds on the shelf, down to what that craft keeps back (`keep`, one
    figure or {name: cost}). With nothing to buy the shelf is refreshed:
    the free refreshes first, paid ones while `paid_for(name)` allows
    (always, without it) and the cost still covers a gift after the fee.
    Every purchase is confirmed by the cost dropping, and `have` follows.
    With every craft covered, tier 3s still on the shelf are bought down
    to `stock` (not at all when None). `raise_cost(target, limit)`, when
    given, sells up to `limit` tier 1 gifts no craft uses: first if the
    cost is short of what the crafts that may have cost spent on them
    need, and once more before the trip gives up on such a craft for want
    of cost. Returns (short, got): the first craft still short as (name,
    deficit), or None, and the plan's gifts bought outright."""
    def kept(name):
        return int((keep.get(name, 0) if isinstance(keep, dict) else keep) or 0)

    if raise_cost is not None:
        every = [tier_of[n] for n in names]
        costs = [_fuel_cost(plan_fuel(have, every[:i + 1])[1])
                 for i in range(len(names))]
        target = max([kept(n) + c for n, c in zip(names, costs)
                      if c and (paid_for is None or paid_for(n))] or [0])
        spare = _spare_tier1(have, every)
        try:
            funds = balance() if target and spare else target
        except RuntimeError:
            funds = target
        if funds < target:
            logging.info("Market: %d cost, the fuel still owed comes "
                         "to about %d; selling up to %d tier 1 gift(s) no "
                         "craft uses.", funds, target, spare)
            raise_cost(target, spare)
            have[1] = int(have.get(1, 0) or 0) - spare
    got, dud, fails, refreshes, dry, blind = [], [], 0, 0, 0, 0
    late_sale = raise_cost is not None
    funds = None                    # the cost, while this trip knows it
    while True:
        owed = [n for n in names if n not in got]
        tiers = [tier_of[n] for n in owed]
        at = next((i for i in range(len(owed))
                   if any(plan_fuel(have, tiers[:i + 1])[1].values())), None)
        short = None
        if at is not None:
            short = (owed[at], plan_fuel(have, tiers[:at + 1])[1])
        if fails >= _BUY_FAILS_CAP:
            return short, got
        try:
            funds = _settled_cost() if funds is None else funds
        except RuntimeError:
            return short, got
        shelf = update_shelf()
        shown = get_shop(shelf)
        named = _shelf_gifts(shelf, list(dict.fromkeys(owed + list(aside))))
        spared = [named[n] for n in aside if n in named]
        on_sale = {t: [pos for pos in found if not _near(pos, dud)
                       and not _near(pos, spared, tol=70)]
                   for t, found in shown.items()}
        blind = 0 if any(shown.values()) else blind + 1
        pos = tier = name = None
        for i, gift in enumerate(owed):
            spot = named.get(gift)
            if spot is None or _near(spot, dud):
                continue
            ahead = 0 if outright else _fuel_cost(plan_fuel(have, tiers[:i])[1])
            price = _SHELF_PRICE.get(tier_of[gift], _SHELF_PRICE[4])
            if funds - kept(gift) - ahead >= price + _PRICE_MARGIN:
                pos, name = spot, gift
                break
        if name is None and parts:
            beyond = (funds - max([kept(n) for n in owed] or [kept(None)])
                      - _fuel_cost(plan_fuel(have, tiers)[1]))
            name = next((n for n in parts if n in named and not _near(named[n], dud)
                         and beyond >= _SHELF_PRICE[tier_of[n]] + _PRICE_MARGIN), None)
            pos = named.get(name)
        if name is not None:
            left = _buy_shelf_gift(pos, funds, tsize=(90, 90))
            if left is None:
                dud.append(pos)
                fails += 1
                logging.info("Market: '%s' on the shelf would not "
                             "sell.", name)
            else:
                if name in owed:
                    got.append(name)
                else:
                    parts.remove(name)
                    p.RUN_BOUGHT.add(name)
                dry = 0
                logging.info("Market: bought '%s' off the shelf "
                             "(%d cost left).", name, left)
            funds = left
            continue
        if short is None:
            if (stock is None or not on_sale.get(3)
                    or funds - int(stock) < _SHELF_PRICE[3] + _PRICE_MARGIN):
                return None, got
            tier, why = 3, "for later crafts"
        else:
            room = funds - kept(short[0])
            pays = paid_for is None or paid_for(short[0])
            tier = _fuel_pick(have, tiers[:at + 1], on_sale, room,
                              _search_fee() if pays else 0)
            why = "for '%s'" % short[0]
        if tier is not None:
            pos = on_sale[tier][0]
            left = _buy_shelf_gift(pos, funds)
            if left is None:
                dud.append(pos)
                fails += 1
                logging.info("Market: a tier %d on the shelf would "
                             "not sell.", tier)
            else:
                have[tier] = int(have.get(tier, 0) or 0) + 1
                dry = 0
                logging.info("Market: bought a tier %d %s (%d cost "
                             "left).", tier, why, left)
            funds = left
            continue
        # Nothing on this shelf for the craft: another shelf, when one is
        # free or the cost may be spent on it.
        deficit = short[1]
        fee = _refresh_fee()
        need = 3 if deficit.get(3) else min(t for t, n in deficit.items() if n)
        if fee and not pays:
            logging.info("Market: '%s' is short %s; no cost is spent "
                         "on refreshes for it on this floor.", short[0], deficit)
            return short, got
        if blind >= _BLIND_SHELVES_CAP:
            logging.warning("Market: %d shelves in a row show no gift "
                            "at all; the shelf is not being read, no more "
                            "refreshes this trip.", blind)
            return short, got
        if dry >= _DRY_SHELVES_CAP or refreshes >= _MARKET_REFRESH_CAP:
            logging.warning("Market: nothing for '%s' on %d shelves in "
                            "a row (short %s); no more refreshes this trip.",
                            short[0], dry, deficit)
            return short, got
        if room - fee < _SHELF_PRICE[need] + _PRICE_MARGIN:
            spare = _spare_tier1(have, tiers) if late_sale and pays else 0
            if spare:
                # The shelf's prices and the refreshes took what the start
                # of the trip reckoned on: the spare tier 1s go before the
                # craft is given up, once a trip.
                late_sale = False
                logging.info("Market: '%s' is short %s with %d cost "
                             "left (%d kept back); selling up to %d tier 1 "
                             "gift(s) no craft uses first.", short[0], deficit,
                             funds, kept(short[0]), spare)
                raise_cost(kept(short[0]) + _fuel_cost(deficit) + _search_fee()
                           + _PRICE_MARGIN, spare)
                have[1] = int(have.get(1, 0) or 0) - spare
                funds = None
                continue
            logging.info("Market: '%s' is short %s with %d cost left "
                         "(%d kept back); no more fuel.", short[0], deficit,
                         funds, kept(short[0]))
            return short, got
        refreshes += 1
        dry += 1
        dud = []
        logging.info("Market: nothing for '%s' on the shelf (short "
                     "%s); refresh %d%s.", short[0], deficit, refreshes,
                     " for %d cost" % fee if fee else ", free")
        funds = funds - fee if _new_shelf_only() else None


def _unseen_kept(seen, loose=()) -> list:
    """Kept gifts the run is known to have (bought, or on a floor plan taken
    by the gift search) that the owned shelf scan did not find. With one
    unseen the scan cannot tell it from fuel. The gifts `loose` are kept for
    a recipe alone and may go."""
    held = set(p.RUN_BOUGHT)
    if _planned_run():
        held |= set(getattr(p, "RUN_HELD", None) or ())
    held -= p.RUN_SPENT | set(loose)
    kept = (getattr(p, "MARKET_GIFTS", None) or {}).get("keep_fuse") or []
    unseen = [n for n in kept if n in held and "kept:" + n not in seen]
    web = "Spiderweb Entangled in Red"
    if (p.RUN_SCRIPT == "saikai_ryoshu" and web in (getattr(p, "GIFT_SEARCH", None) or [])
            and "spiderwebego" not in seen and "kept:" + web not in seen
            and web not in unseen):
        unseen.append(web)
    return unseen


def _fuel_pool(loose=()):
    """What the owned shelf has to fuse with, {tier: spots}, what of it is of
    other keywords than the run's, and the kept gifts it shows, {name: spot}.
    An empty pool is believed at the second look. No pool (None) when nothing
    may be fused this visit: the shelf does not read, or a kept gift the run
    is known to have was not recognised on it in two looks (one of `loose`
    aside)."""
    unseen = []
    for look in range(2):
        if look:
            win_moveTo(605, 612)            # an info box may cover the shelf
            time.sleep(0.5)
        try:
            coords, coords_agg, have = get_inventory()
        except (gui.PauseException, StopExecution, Interrupted):
            raise
        except Exception as exc:
            logging.warning("Market: the owned shelf did not read: %s", exc)
            continue
        pool = coords if p.EXTREME else coords_agg
        if not look and not any(coords_agg.values()):
            logging.info("Market: looking at the owned shelf once more.")
            continue
        unseen = _unseen_kept(have, loose)
        if not unseen:
            owned = {key[5:]: spot for key, spot in have.items()
                     if key.startswith("kept:")}
            p.RUN_SPENT.difference_update(owned)
            return pool, coords, owned
    if unseen:
        logging.warning("Market: %s not recognised on the owned shelf; nothing "
                        "is fused this visit, so it cannot go as fuel.",
                        ", ".join(unseen))
        _report_unseen(unseen)
    return None, None, {}


def _takes_fuel(counts, tier, ahead) -> bool:
    """Whether a tier `tier` craft now would leave the crafts `ahead` of it
    (their tiers) shorter of fuel than they are."""
    return bool(ahead) and (_fuel_cost(plan_fuel(counts, [tier] + ahead)[1])
                            > _fuel_cost(plan_fuel(counts, ahead)[1]))


def _report_unseen(names):
    """Once per run: the Detection check advisory and a match report for
    the gifts the owned shelf scan did not recognise."""
    try:
        from .bot import _diag_once
        from .market_catalog import load_market_catalog
        cat = load_market_catalog()
        _diag_once("kept_unseen",
                   advise="%s wasn't recognised among the owned gifts, so "
                          "nothing was fused. It could have been used up by "
                          "mistake." % ", ".join(names),
                   extra=[(n, (cat.get(n) or {}).get("path"), REG["fuse_shelf"])
                          for n in names],
                   region=REG["fuse_shelf"], gate=_MARKET_CONF,
                   note="protected gift not found on the owned shelf")
    except Exception as exc:
        logging.debug("Market: unseen gift report failed: %s", exc)


def _final_shop() -> bool:
    """Whether the run has no shop after this floor's: the last floor, or the
    one before a floor it is given up on."""
    return (int(p.LVL) >= 5 + p.EXTREME * 11
            or int(p.LVL) + 1 in p.FORFEIT_FLOORS)


def _fuse_targets(plan=None) -> list:
    """The Fuse targets of this floor still to be crafted: a floor plan's, or
    the tagged ones."""
    names = plan["fuse"] if plan else p.MARKET_GIFTS.get("fuse") or []
    return [n for n in names if n and n not in p.CUSTOM_FUSE_DONE]


def _recipe_open(name, locked=()) -> bool:
    """Whether the recipe of `name` can be worked on: the shelf scan knows
    every gift in it, and none of them is in `locked`."""
    from .market_catalog import load_market_catalog
    cat, parts = load_market_catalog(), recipe_parts([name])
    return (all((cat.get(n) or {}).get("sell_path") for n in [name] + parts)
            and not any(n in locked for n in parts))


def _recipes_owed() -> list:
    """The Fuse targets of this floor that only a recipe gives and that the
    run can still craft."""
    if p.SKIP_EGO_FUSION or "fuse" not in visit_actions():
        return []
    locked = p.MARKET_GIFTS.get("keep_fuse") or []
    return [n for n in _fuse_targets(_hollow_plan())
            if made_of(n) and _recipe_open(n, locked)]


def _parts_wanted() -> list:
    """The gifts to buy for the recipes still owed. What a shelf shows the
    run does not own."""
    if p.SKIP_EGO_BUYING or not (p.BUY_EGO_FUEL or _hollow_plan()):
        return []
    return [n for n in recipe_parts(_recipes_owed())
            if not made_of(n) and n not in p.RUN_BOUGHT | p.RUN_SPENT]


def _recipe_step(name, owned):
    """How far the recipe of `name` is with the gifts `owned`: (the gift to
    fuse now, []), which can be one that goes into `name`, or (None, the
    gifts still missing)."""
    missing = []
    for part in made_of(name):
        if part in owned:
            continue
        ready, lacking = _recipe_step(part, owned) if made_of(part) else (None, [part])
        if ready:
            return ready, []
        missing += lacking
    return (None, missing) if missing else (name, [])


def _spare_fusion(tier, spare, counts, ahead) -> bool:
    """Whether the gifts `spare` make a tier `tier` fusion that leaves the
    crafts `ahead` (their tiers) no shorter of fuel than they are with the
    `counts` of the whole pool."""
    combo, missing = decide_fusion(tier, spare)
    if not combo or missing:
        return False
    left = dict(counts)
    for t in combo:
        left[t] -= 1
    return not ahead or (_fuel_cost(plan_fuel(left, ahead)[1])
                         <= _fuel_cost(plan_fuel(counts, ahead)[1]))


def _craft_recipe(name, owned):
    """Fuse `name` from the gifts of its recipe, `owned` at these spots. The
    next look at the shelf tells whether it worked: they count as used up
    until it shows one again."""
    parts = made_of(name)
    logging.info("Market: '%s' is fused from %s.", name, ", ".join(parts))
    p.RUN_SPENT.update(parts)
    try:
        perform_clicks([owned[part] for part in parts])
    except (gui.PauseException, StopExecution, Interrupted):
        raise
    except Exception as exc:
        logging.warning("Market: the recipe errored: %s", exc)


def _menu_keyword(keyword) -> str:
    """What the fuse menu is set to for a gift of `keyword`: the run's own
    when that has no place in the menu."""
    if _keyword_checks(keyword) is None:
        return next((t.lower() for t in p.TEAM if _keyword_checks(t)), "slash")
    return keyword


@contextmanager
def _fusing(parts):
    """The fuse menu in use: the shelf scan keeps the gifts `parts` out of
    the fuel as well, and the menu is closed behind it."""
    p.CUSTOM_FUSE_ACTIVE = True
    try:
        with _keeping("keep_fuse", parts):
            yield
    finally:
        p.CUSTOM_FUSE_ACTIVE = False
        close_panel()


def _fuse_session(names, done_fuse, buy_allowed=True, hold=False, locked=(), **trip):
    """One open fuse menu for every pending target, in the order given. One
    read of the owned shelf tells which targets are owned and what there is
    to fuse with, and serves until a craft, a buying trip or another keyword
    changes it. A target short of fuel gets it bought on the shop screen, not
    again once a trip stopped short at it or before it, and is otherwise left
    for a later shop while the ones after it go on; with `hold` those wait as
    well when their craft would take fuel from it.
    What only a recipe gives comes after them, or as soon as a read shows all
    it takes. A gift that goes into it is no fuel; a missing one is bought
    when a trip sees it, and fused for with gifts of other keywords than the
    run's that no target needs. A recipe that takes a gift of `locked` is
    left alone.
    `trip` is the buying trip's own options (_buy_fuel); its `keep` may be a
    function of the kept gifts owned."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    tier_of, kw_of, recipes = {}, {}, []
    for name in dict.fromkeys(names):
        if name in done_fuse:
            continue
        entry = cat.get(name) or {}
        tier = int(entry.get("tier") or 0)
        if made_of(name):
            if _recipe_open(name, locked):
                recipes.append(name)
                kw_of[name] = _menu_keyword(entry.get("keyword"))
                continue
            held = [n for n in recipe_parts([name]) if n in locked]
            logging.info("Market: '%s' is not crafted, %s.", name,
                         "%s is tagged Keep" % ", ".join(held) if held
                         else "a gift of its recipe has no picture")
            continue
        if (tier not in fusion_ranges or not entry.get("sell_path")
                or _keyword_checks(entry.get("keyword")) is None):
            logging.info("Market: '%s' not fuseable (tier %s, keyword %s, "
                         "owned template %s) - skipping.", name, tier,
                         entry.get("keyword"), bool(entry.get("sell_path")))
            continue
        tier_of[name], kw_of[name] = tier, entry.get("keyword")
    if not kw_of:
        return
    sequence, parts = list(tier_of), recipe_parts(recipes)
    tiers = {**{n: int(cat[n]["tier"]) for n in parts}, **tier_of}
    loose = set(parts).difference((p.MARKET_GIFTS or {}).get("keep_fuse") or ())
    logging.info("Market: fuse targets %s.", ", ".join(
        "%s (%s)" % (n, kw_of[n]) for n in sequence + recipes))

    def short_of(counts, name):
        return {t: n for t, n in plan_fuel(counts, [tier_of[name]])[1].items() if n}

    def next_part(name, have, counts):
        """The missing gift of a recipe the spare gifts can be fused for.
        One of another keyword does not come of a fusion for the recipe's."""
        ahead = [] if _final_shop() else [tier_of[n] for n in sequence if n not in done_fuse]
        return next((n for n in _recipe_step(name, have)[1]
                     if name in RECIPES and n not in p.RUN_SPENT
                     and cat[n]["keyword"] == cat[name]["keyword"]
                     and _spare_fusion(tiers[n], spare, counts, ahead)), None)

    if not _open_fuse_menu():
        logging.warning("Market: the fuse menu did not open.")
        return
    ranges = fusion_ranges if p.SUPER == "shop" else super_ranges
    keyword, pool, spare, owned = None, None, None, {}
    # `stuck`: where in the sequence the last buying trip stopped short.
    trips, stuck, fused = 0, len(sequence), False
    # What was fused from a recipe this visit, and the one whose outcome the
    # next read of the shelf tells.
    tried, trying = set(), None
    with _fusing(recipes + parts):
        for at, name in enumerate(sequence + recipes):
            tier, crafts = tier_of.get(name), 0
            while name not in done_fuse:
                if keyword is None or now.button("keywordSel"):
                    keyword, pool = kw_of[name], None
                    if not _select_fuse_keyword(_keyword_checks(keyword)):
                        logging.warning("Market: keyword %s would not select; "
                                        "giving up this visit.", keyword)
                        return
                if pool is None:
                    pool, spare, owned = _fuel_pool(loose)
                    if pool is None:
                        return
                    made, trying = trying, None
                    left = [n for n in made_of(made) if n in owned]
                    for n in sequence + recipes:
                        if n not in done_fuse and (n in owned or n == made and not left):
                            done_fuse.add(n)
                            logging.info("Market: %s '%s'.",
                                         "crafted" if fused else "has", n)
                    if left and made not in owned:
                        logging.warning("Market: '%s' did not come of its recipe; the "
                                        "next shop tries again.", made)
                        dump_template_diag("recipe", "fuse", "Confirm.2",
                                           note="the gifts of '%s' did not fuse" % made)
                        close_panel()           # nothing stays chosen in a new menu
                        if not _reopen_fuse_menu():
                            return
                        keyword = None
                        continue
                    ready = [_recipe_step(r, owned)[0] for r in recipes
                             if r not in done_fuse and kw_of[r] == keyword]
                    trying = next((n for n in ready if n and n not in tried), None)
                    if trying:
                        tried.add(trying)
                        fused, pool = True, None
                        _craft_recipe(trying, owned)
                    continue
                counts = {t: len(spots) for t, spots in pool.items()}
                if name in recipes:
                    ready, lacking = _recipe_step(name, owned)
                    part = next_part(name, owned, counts)
                    # One that is ready waits for its keyword only: under that
                    # the read above has just tried it.
                    if (crafts >= _CUSTOM_FUSE_CAP or not part
                            and (not ready or ready in tried or keyword == kw_of[name])):
                        logging.info("Market: '%s' still takes %s.", name,
                                     ", ".join(lacking) or "another try")
                        break
                    if keyword != kw_of[name]:
                        keyword = None
                        continue
                    crafts += 1
                    logging.info("Market: fusing for '%s', which goes into '%s'.", part, name)
                    actual_fuse(tiers[part], spare)
                    fused, pool = True, None
                    continue
                short = short_of(counts, name)
                if short and not (buy_allowed and trips < _FUEL_TRIPS_CAP
                                  and at < stuck):
                    logging.info("Market: cannot craft '%s' yet (short %s).",
                                 name, short)
                    break
                if short:
                    owed = [n for n in sequence if n not in done_fuse]
                    logging.info("Market: '%s' is short %s of %s; buying fuel "
                                 "for %d target(s).", name, short, counts, len(owed))
                    close_panel()
                    trips += 1
                    open_recipes = [r for r in recipes if r not in done_fuse]
                    lacking = [n for n in dict.fromkeys(
                        n for r in open_recipes for n in _recipe_step(r, owned)[1])
                        if n not in p.RUN_SPENT]
                    wanted, keep = list(lacking), trip.get("keep", 0)
                    stopped, got = _buy_fuel(counts, owed, tiers, **dict(
                        trip, keep=keep(owned) if callable(keep) else keep,
                        aside=[*trip.get("aside", ()), *parts], parts=wanted))
                    done_fuse.update(got)
                    p.RUN_BOUGHT.update(got)
                    stuck = sequence.index(stopped[0]) if stopped else len(sequence)
                    left = [n for n in sequence if n not in done_fuse]
                    have = set(owned).union(got, set(lacking).difference(wanted))
                    if (not left or stopped and all(short_of(counts, n) for n in left)) and not any(
                            next_part(r, have, counts) or _recipe_step(r, have)[0] not in tried | {None}
                            for r in open_recipes):
                        return                  # nothing in there to craft yet
                    if not _reopen_fuse_menu():
                        logging.warning("Market: the fuse menu did not reopen "
                                        "after buying.")
                        return
                    keyword = None
                    continue
                if hold and _takes_fuel(counts, tier, [
                        tier_of[n] for n in sequence[:at] if n not in done_fuse]):
                    logging.info("Market: '%s' waits, its fuel is owed to the "
                                 "targets before it.", name)
                    break
                if crafts >= _CUSTOM_FUSE_CAP:
                    logging.info("Market: %d fusions did not give '%s'; left "
                                 "for the next shop.", crafts, name)
                    break
                if keyword != kw_of[name]:
                    keyword = None              # its own keyword, and a fresh read
                    continue
                crafts += 1
                combo, missing = decide_fusion(tier, pool)
                if _tier3_first(tier, pool, missing):
                    logging.info("Market: a tier 3 from spare tier 2s first.")
                    tier_now, combo = 3, ()
                else:
                    tier_now = tier
                last = (sum(item_points[t] for t in combo or ()) >= ranges[tier][0]
                        and all(n in done_fuse for n in sequence + recipes if n != name))
                actual_fuse(tier_now, pool)
                fused, pool = True, None
                if last and _shelf_has_catalog(name):
                    done_fuse.add(name)
                    logging.info("Market: crafted '%s'.", name)


def _hollow_plan(quiet=True):
    """The market plan for this floor of a run that has one, Hollow and
    Bullet Hell, from its market tags (the sheet's plan as the preset writes
    it, or what the user made of it; the sheet's plan again when every plan
    tag is cleared), or None in any other run."""
    if not hollow_run():
        return None
    tags = getattr(p, "MARKET_GIFTS", None)
    if not (isinstance(tags, dict)
            and any(tags.get(m) for m in ("keep_fuse", "fuse", "enhance2"))):
        tags = None
    plan = hollow_run().market_plan(
        crafted=getattr(p, "CUSTOM_FUSE_DONE", None) or set(), tags=tags)
    if not quiet:
        logging.info("%s: floor %d market plan: craft %s; keep %s; uptie %s.",
                     p.RUN_SCRIPT.upper(), int(getattr(p, "LVL", 1) or 1),
                     ", ".join(plan["fuse"]) or "nothing more",
                     ", ".join(plan["protected"]),
                     ", ".join(plan["enhance2"]) or "none yet")
    return plan


def _plan_kept(plan) -> list:
    """What a floor plan keeps out of the fuel pool and the sell pass: its
    protected gifts, and its fuse targets and uptie gifts, which are never
    spent once owned."""
    return list(dict.fromkeys(
        list(plan.get("protected") or [])
        + list(plan.get("targets") or plan.get("fuse") or [])
        + list(plan.get("enhance1") or []) + list(plan.get("enhance2") or [])))


def _upties_wait(plan, done_fuse) -> bool:
    """Hollow upties only once every gift of its plan is crafted, or from
    floor 4 whatever is still missing, Bullet Hell from floor 3."""
    if not plan:
        return False
    return not hollow_run().enhance_ready(done_fuse, targets=plan.get("targets"))


def _uptie_targets(plan=None) -> list:
    """The upties tagged for this floor, [(gift, levels)]: a floor plan's in
    its order, else the single ones and the double ones as they were put in."""
    tags = plan or p.MARKET_GIFTS
    return ([(n, 1) for n in tags.get("enhance1") or [] if n]
            + [(n, 2) for n in tags.get("enhance2") or [] if n])


def recipe_saved(later=()) -> list:
    """The gifts not to uptie yet: they go into a recipe still owed, here
    (a Fuse is among the actions `later`) or at a later shop."""
    if _final_shop() and "fuse" not in later:
        return []
    return recipe_parts(_recipes_owed())


def _upties_due(plan, later=()) -> list:
    """The upties tagged for this floor, less those of recipe_saved."""
    saved = recipe_saved(later)
    return [(n, lv) for n, lv in _uptie_targets(plan) if n not in saved]


def _uptie_reserve(targets, done_enh, pending_fuse=()) -> int:
    """Cost the still-owed upties of the gifts already owned need. A target
    the fuse session has yet to craft reserves nothing, or the reserve
    would block the very fuel buy that crafts it."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    total = 0
    for name, levels in targets:
        if name in pending_fuse:
            continue
        total += uptie_owed((cat.get(name) or {}).get("tier"),
                            (done_enh or {}).get(name, 0), levels)
    return total


def _ranked_reserve(plan, targets, done_enh, done_fuse) -> dict:
    """What a floor plan keeps back while fuel is bought for each craft
    still owed, {craft: cost}. The plan ranks its gifts, so only the upties
    of the gifts ranked before a craft come ahead of its fuel (an earlier
    craft's own, still owed, included); an uptie tagged on any other gift
    is kept throughout."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    order = list(plan.get("targets") or [])
    owed = {}
    for name, levels in targets:
        cost = uptie_owed((cat.get(name) or {}).get("tier"),
                          (done_enh or {}).get(name, 0), levels)
        if cost:
            owed[name] = cost
    base = sum(cost for name, cost in owed.items() if name not in order)
    return {name: base + sum(owed.get(n, 0) for n in order[:i])
            for i, name in enumerate(order) if name not in (done_fuse or ())}


@contextmanager
def _keeping(key, names):
    """The market tag list `key` with `names` on it for a while."""
    tags = p.MARKET_GIFTS
    saved = tags.get(key)
    tags[key] = list(dict.fromkeys(list(names) + list(saved or [])))
    try:
        yield
    finally:
        if saved is None:
            tags.pop(key, None)
        else:
            tags[key] = saved


def _plan_sale(plan, gifts, tiers=(2, 1, 3, 4), limit=None) -> bool:
    """A sell pass for a floor plan: what the plan keeps (and the tab's
    Keep sell tags) stays, the rest is sold as sell() has it. True when
    the cost got to the target."""
    p.CUSTOM_SELL_ACTIVE = True
    try:
        with _keeping("keep_sell", _plan_kept(plan) + recipe_parts(_fuse_targets(plan))):
            if tuple(tiers) == (2, 1, 3, 4) and limit is None:
                return bool(sell(gifts))
            return bool(sell(gifts, tiers=tiers, limit=limit))
    except (gui.PauseException, StopExecution, Interrupted):
        raise
    except Exception as exc:
        logging.warning("HOLLOW: the sell pass errored: %s", exc)
        close_panel()
        return False
    finally:
        p.CUSTOM_SELL_ACTIVE = False


def _hollow_sell(plan, done_fuse, targets):
    """The floor 4 shop on: gifts are sold until the cost covers the upties
    still owed. With every gift of the plan crafted, whatever the plan
    does not protect (nor the tab's Keep sell tags); before that only
    tier 1 gifts, which no craft uses, for the upties of the gifts
    already crafted."""
    if not plan or not targets:
        return
    if int(getattr(p, "LVL", 1) or 1) < hollow_run().SELL_FROM_FLOOR:
        return
    everything = hollow_run().sell_ready(done_fuse, targets=plan.get("targets"))
    owed = [] if everything else [n for n in (plan.get("targets") or plan.get("fuse") or [])
                                  if n not in done_fuse]
    need = _uptie_reserve(targets, getattr(p, "CUSTOM_ENHANCE_DONE", None) or {}, owed)
    if not need:
        return
    have = balance()
    if have >= need:
        logging.info("HOLLOW: %d cost covers the %d the upties need; nothing sold.",
                     have, need)
        return
    logging.info("HOLLOW: %d cost, the upties need %d; selling %s.", have, need,
                 "the gifts the plan does not protect" if everything
                 else "tier 1 gifts")
    if _plan_sale(plan, {"upties": need}, tiers=(2, 1, 3, 4) if everything else (1,)):
        logging.info("HOLLOW: the upties' cost is covered.")
    else:
        logging.info("HOLLOW: nothing more to sell; the upties take what "
                     "the cost allows.")


def _confirm_lit() -> bool:
    """The enhance dialog's Confirm is cream when the cost allows and dark
    grey when it does not."""
    gray = cv2.cvtColor(screenshot(region=(998, 841, 370, 62)), cv2.COLOR_BGR2GRAY)
    return int(gray.max()) >= 150


def _tier_glyph(double: bool) -> int:
    """The + or ++ glyph's red over blue: orange when chosen (about 255),
    cream when it can be chosen (about 80), grey when it cannot (under
    10). Negative when nothing bright is there at all."""
    import numpy as np
    x, y, w, h = (1518, 753, 55, 26) if double else (1340, 750, 42, 32)
    img = screenshot(region=(x, y, w, h)).astype(int)
    gray = cv2.cvtColor(img.astype(np.uint8), cv2.COLOR_BGR2GRAY)
    bright = gray >= 120
    if not bright.any():
        return -1
    return int((img[..., 2] - img[..., 0])[bright].max())


def _tier_glyph_available(double: bool) -> bool:
    return _tier_glyph(double) >= 40


def _tier_glyph_chosen(double: bool) -> bool:
    return _tier_glyph(double) >= 150


def _until(check, looks=12) -> bool:
    """Whether `check` comes true within a few quick looks."""
    for turn in range(looks):
        if turn:
            time.sleep(0.03)
        if check():
            return True
    return False


def _choose_level(double) -> bool:
    """Click + or ++ in the enhance dialog until it is chosen. False when it
    is greyed."""
    for _ in range(2):
        win_click(1546 if double else 1361, 766, tsize=(40, 16))
        if _until(lambda: _tier_glyph_chosen(double) or not _tier_glyph_available(double)):
            return _tier_glyph_chosen(double)
    return False


def _level_shown() -> int:
    """How far the gift chosen in the enhance menu is uptied: the orange plus
    signs on its card, a single one on the right."""
    view = _full_size((320, 267, 94, 48)).astype(int)
    lit = (view[..., 2] > 235) & (view[..., 1] > 130) & (view[..., 0] < 70)
    return sum(int(half.sum()) >= 400 for half in (lit[:, :47], lit[:, 47:]))


def _enhance_menu_back(key) -> bool:
    """Whether the enhance dialog gives way to its menu; `key` helps while
    the dialog stays up."""
    if wait_while_condition(lambda: not now.button("power"), interval=0.1, timer=0.9):
        return True
    return wait_while_condition(
        lambda: not now.button("power"),
        lambda: gui.press(key) if now.button("Confirm.2") and not now.button("connecting") else None,
        interval=0.5, timer=3)


def _enhance_dialog(levels):
    """With a gift chosen in the enhance menu: open its dialog, take ++
    when two levels are owed (or + when ++ is greyed) and confirm when the
    cost allows. One owed level clicks + itself, so a remembered ++ is
    never bought by accident; a gift already at + offers only ++, which is
    then its one level. Returns the levels bought, 0 when the cost does not
    allow one, None when the dialog did not open."""
    if not wait_while_condition(lambda: not now.button("Confirm.2"),
                                lambda: gui.press("space"), timer=1.5):
        return None
    _until(lambda: _tier_glyph_available(False) or _tier_glyph_available(True))
    want = 2 if int(levels) >= 2 else 1
    chosen = _choose_level(want == 2) and _until(_confirm_lit, looks=4)
    if not chosen and want == 2:
        logging.info("Market: ++ is greyed; one level then.")
        chosen = _choose_level(False)
        want = 1
    elif not chosen and not _tier_glyph_available(False) and _choose_level(True):
        logging.info("Market: + is not offered; ++ is the one level left.")
        chosen = True
    if not (chosen and _until(_confirm_lit, looks=4)):
        logging.info("Market: the uptie is greyed (cost); cancelling.")
        win_click(733, 876, tsize=(80, 20))
        _enhance_menu_back("esc")
        return 0
    gui.press("space")
    if not wait_while_condition(lambda: now.button("Confirm.2") and not now.button("connecting"), timer=0.4):
        win_click(1183, 876, tsize=(80, 20))
    return want if _enhance_menu_back("space") else 0


def _uptie_short(name, tier, level, cost) -> bool:
    """Whether the cost cannot allow the next uptie of a gift at `level`: it
    is far under the price (a shop's buffs may take some off), or no more
    than it was when the button was greyed."""
    if cost is None:
        return False
    short = (getattr(p, "UPTIE_SHORT", None) or {}).get((name, level), -1)
    return cost <= short or cost < 0.8 * uptie_owed(tier, level, level + 1)


def _enhance_catalog(targets, sure=False):
    """Uptie each (name, levels) gift on the enhance shelf in turn, counted
    in p.CUSTOM_ENHANCE_DONE so a later shop only buys what is still owed.
    Two owed levels go through one ++ dialog; the dialog's greyed buttons
    decide what the cost allows, and a level at the price that was greyed
    is not tried again. Unless the caller is `sure` the gifts are owned,
    one pass over the shelf first tells which of them are."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    done = getattr(p, "CUSTOM_ENHANCE_DONE", None)
    if done is None:
        done = p.CUSTOM_ENHANCE_DONE = {}
    due = [(n, int(lv)) for n, lv in targets if int(lv) > int(done.get(n, 0))]
    blind = [n for n, _lv in due if not (cat.get(n) or {}).get("sell_path")]
    if blind:
        logging.info("Market: no owned template for %s; cannot uptie.", ", ".join(blind))
        due = [(n, lv) for n, lv in due if n not in blind]
    if not due:
        return
    try:
        cost = _settled_cost()
    except RuntimeError:
        cost = None
    short = [n for n, _lv in due if _uptie_short(
        n, (cat.get(n) or {}).get("tier"), int(done.get(n, 0)), cost)]
    if short:
        logging.info("Market: %d cost is not enough to uptie %s; next shop.",
                     cost, ", ".join(short))
        due = [(n, lv) for n, lv in due if n not in short]
    if not due:
        return
    ClickAction((250, 581), ver="power").execute(click)
    greyed = None
    try:
        if len(due) > 1 and not sure:
            owned = owned_catalog([n for n, _lv in due])
            away = [n for n, _lv in due if n not in owned]
            if away:
                logging.info("Market: not owned, so not uptied: %s.", ", ".join(away))
            due = [(n, lv) for n, lv in due if n in owned]
        for name, levels in due:
            for _ in range(2):
                level = int(done.get(name, 0))
                if level >= levels:
                    break
                tier = (cat.get(name) or {}).get("tier")
                price = uptie_owed(tier, level, level + 1)
                if greyed is not None and price >= greyed or _uptie_short(name, tier, level, cost):
                    logging.info("Market: '%s' waits for the next shop, its uptie "
                                 "takes %d.", name, price)
                    break
                pos = _shelf_has_catalog(name)
                if not pos:
                    logging.info("Market: '%s' not on the enhance shelf.", name)
                    break
                win_click(pos)
                want = levels - level
                if cost is not None and cost < 0.8 * uptie_owed(tier, level, levels):
                    want = 1
                got = _enhance_dialog(want)
                if got is None and (shown := _level_shown()) > level:
                    done[name] = shown              # from before this start
                    logging.info("Market: '%s' is at level %d already.", name, done[name])
                    continue
                if not got:
                    if got == 0:
                        greyed = price
                        if cost is not None:
                            p.UPTIE_SHORT[name, level] = cost
                    logging.info("Market: '%s' uptie did not go through - will "
                                 "retry at the next shop.", name)
                    break
                done[name] = level + got
                if cost is not None:
                    cost -= uptie_owed(tier, level, level + got)
                logging.info("Market: uptied '%s' by %d (level %d of %d).",
                             name, got, done[name], levels)
                time.sleep(0.1)
    finally:
        close_panel()


def _hollow_first_uptie():
    """The floor 1 shop begins with the run's starting gift uptied to ++
    (Torn Bandolier, or Stone Tomb in Bullet Hell), before the heal and the
    plan touch the cost. Once per run."""
    if getattr(p, "HOLLOW_FIRST_UPTIE_DONE", False):
        return
    p.HOLLOW_FIRST_UPTIE_DONE = True
    name, levels = hollow_run().FIRST_UPTIE
    pick = str(getattr(p, "STARTER_GIFT", "") or "")
    if pick and pick != name:
        logging.info("HOLLOW: %s not taken (starter gift %s), so not uptied "
                     "first.", name, pick)
        return
    if getattr(p, "SKIP_EGO_ENHANCING", False):
        logging.info("HOLLOW: %s not uptied first (Behaviour: Skip EGO enhancing).", name)
        return
    tags = getattr(p, "MARKET_GIFTS", None)
    if isinstance(tags, dict) and name in (tags.get("enhance1") or []):
        levels = 1                         # tagged for one uptie, not two
    logging.info("HOLLOW: floor 1 shop, %s first (%d levels).", name, levels)
    try:
        _enhance_catalog([(name, levels)], sure=True)
    except (gui.PauseException, StopExecution, Interrupted):
        raise
    except Exception as exc:
        logging.warning("HOLLOW: the %s uptie errored: %s", name, exc)


def _buy_tagged(names):
    """Buy the gifts `names` this shelf sells, in their order. The shelf
    moves up with every purchase and is read again then; a gift that will
    not sell, or that the cost does not cover, is passed over."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    left = list(names)
    while left:
        shown = _shelf_gifts(update_shelf(), left)
        if not shown:
            return
        funds = _settled_cost()
        for name in [n for n in left if n in shown]:
            left.remove(name)
            price = _SHELF_PRICE.get(int((cat.get(name) or {}).get("tier") or 0), 0)
            if funds < price - 2 * _PRICE_MARGIN:
                logging.info("Market: '%s' is on the shelf, but %d cost does not "
                             "cover it.", name, funds)
                continue
            cost = _buy_shelf_gift(shown[name], funds, tsize=(90, 90))
            if cost is None:
                logging.info("Market: '%s' on the shelf would not sell (%d cost).",
                             name, funds)
                continue
            p.RUN_BOUGHT.add(name)
            logging.info("Market: bought '%s' (%d cost left).", name, cost)
            break
        else:
            return


def _buy_turn(_actions, _later):
    """The gifts tagged Buy, then those the recipes on the Fuse list take, on
    the shelf as it is and on those of the refreshes set for it, until every
    one is bought and no skill swap is left to look for."""
    names = [n for n in p.MARKET_GIFTS.get("buy") or [] if n and n not in p.RUN_SPENT]
    names = list(dict.fromkeys(names + _parts_wanted()))
    if not names:
        return
    if p.SKIP_EGO_BUYING:
        logging.info("Market: nothing is bought (Skip EGO buying).")
        return
    looks = (_MARKET_REFRESH_CAP if p.MARKET_REFRESH_UNTIL_COST
             else int(p.MARKET_REFRESH_COUNT or 0))
    for look in range(looks + 1):
        if look:
            if balance() < 200:
                return
            new_shelf()
        _buy_tagged(names)
        if p.RUN_BOUGHT.issuperset(names) and not open_swaps():
            return


def _fuse_turn(actions, later):
    """The Fuse targets, a floor plan's or the tagged ones, in their order.
    Their fuel is bought when that is on, down to what the upties still to
    come take. What is kept, crafted or to be uptied is no fuel. The gifts a
    recipe takes are bought off this shelf when no Buy came before."""
    tags = p.MARKET_GIFTS
    done = p.CUSTOM_FUSE_DONE
    plan = _hollow_plan()
    names = _fuse_targets(plan)
    if not names:
        return
    if p.SKIP_EGO_FUSION:
        logging.info("Market: nothing is fused (Fuse gifts is off).")
        return
    locked = list(tags.get("keep_fuse") or [])
    if "buy" not in actions[:len(actions) - len(later)]:
        _buy_tagged(_parts_wanted())
    upties = _uptie_targets(plan)
    owed = (_upties_due(plan, later)
            if "enhance" in later and not p.SKIP_EGO_ENHANCING else [])
    levels = p.CUSTOM_ENHANCE_DONE
    if plan:
        # A floor plan spends cost on shelf refreshes by its own floor rule,
        # sells tier 1 gifts when that cost is short, and stocks tier 3s down
        # to the cost of its upties once every craft is covered. That cost is
        # kept back even while the upties wait for the last crafts.
        kept = _plan_kept(plan)
        keep = _ranked_reserve(plan, owed, levels, done)
        if any(keep.values()):
            logging.info("HOLLOW: cost kept back while buying fuel: %s.",
                         ", ".join("%s %d" % kv for kv in keep.items()))
        trip = dict(keep=keep, paid_for=hollow_run().paid_refreshes,
                    stock=_uptie_reserve(owed, levels))
        if "sell" in actions:
            trip["raise_cost"] = lambda target, limit: _plan_sale(
                plan, {"fuel": target}, tiers=(1,), limit=limit)
    else:
        kept = [n for n in tags.get("fuse") or [] if n] + [n for n, _lv in upties]
        trip = dict(outright=True, hold=not _final_shop(),
                    keep=lambda owned: _uptie_reserve(
                        [(n, lv) for n, lv in owed if n in owned], levels))
    with _keeping("keep_fuse", kept):
        _fuse_session(names, done, locked=locked, aside=list(tags["keep_fuse"]),
                      buy_allowed=(not p.SKIP_EGO_BUYING
                                   and (bool(plan) or p.BUY_EGO_FUEL)), **trip)


def _sell_tagged():
    """Sell the owned gifts tagged Sell, one after the other. What another
    tag keeps, crafts or upties stays, and so does what a recipe still owed
    takes."""
    tags = p.MARKET_GIFTS
    stay = {n for key in ("keep_sell", "fuse", "enhance1", "enhance2")
            for n in tags.get(key) or []}.union(recipe_parts(_recipes_owed()))
    left = [n for n in tags.get("sell") or [] if n and n not in stay]
    if not left:
        return
    reg, funds = REG["fuse_shelf"], _settled_cost()
    while left:
        Action(p.SUPER, click=(600, 585), ver="sell").execute(click)
        found = None
        for page in _owned_pages():
            hits = _market_scan(page, reg, left)
            found = next(((n, hits[n]) for n in left if n in hits), None)
            if found:
                break
        if not found:
            logging.info("Market: nothing (more) to sell; not owned: %s.",
                         ", ".join(left))
            close_panel()
            return
        name, pos = found
        left.remove(name)
        win_click(pos)
        _sell_chosen()
        cost = _settled_cost()
        if cost > funds:
            logging.info("Market: sold '%s' (%d cost now).", name, cost)
        else:
            logging.info("Market: '%s' would not sell.", name)
        funds = cost


def _sell_turn(_actions, later):
    """The gifts tagged Sell; for a floor plan then what the upties still to
    come are short of."""
    _sell_tagged()
    plan = _hollow_plan()
    if plan and "enhance" in later and not p.SKIP_EGO_ENHANCING:
        targets = _upties_due(plan, later)
        if targets and not _upties_wait(plan, p.CUSTOM_FUSE_DONE):
            _hollow_sell(plan, p.CUSTOM_FUSE_DONE, targets)


def _enhance_turn(_actions, later):
    """The upties tagged for this floor."""
    plan = _hollow_plan()
    targets = _upties_due(plan, later)
    waits = [n for n, _lv in _uptie_targets(plan) if n not in dict(targets)]
    if waits:
        logging.info("Market: not uptied yet, a recipe takes them: %s.",
                     ", ".join(waits))
    if not targets:
        return
    if p.SKIP_EGO_ENHANCING:
        logging.info("Market: nothing is uptied (Skip EGO enhancing).")
    elif _upties_wait(plan, p.CUSTOM_FUSE_DONE):
        logging.info("HOLLOW: upties wait until every gift of the plan is "
                     "crafted (floor 4 at the latest).")
    else:
        _enhance_catalog(targets)


def _swap_turn(_actions=(), _later=()):
    """The skill swaps: the offer on the shelf now, and from here on those
    of every shelf after it."""
    p.SWAPS_OPEN = True
    do_skill_replace()


def _heal_turn(_actions=(), _later=()):
    """Hollow heals its one sinner of the floor. Any other run revives who is
    down and heals everybody then; above floor 11 it heals up to three times
    more."""
    if hollow_run():
        hollow_run().shop_visit()
        return
    if p.RUN_SCRIPT == "thrill":
        from .thrill import heal
        heal()
        return
    if p.DEAD > 0:
        revive_idiots()
        heal_all()
    for _ in range(max(0, min(p.LVL - 11, 3))):
        heal_all()


_TURNS = {"swap": _swap_turn, "heal": _heal_turn, "buy": _buy_turn,
          "fuse": _fuse_turn, "sell": _sell_turn, "enhance": _enhance_turn}


def _take_turn(action, actions, later):
    """One action of the visit; an error in it leaves the others standing."""
    try:
        _TURNS[action](actions, later)
    except (gui.PauseException, StopExecution, Interrupted):
        raise
    except Exception as exc:
        logging.warning("Market: %s errored: %s", action, exc)
        close_panel()


def visit_actions() -> list:
    """What a shop visit does, in order: the actions set for the run, the
    ones it starts from when none were ever set."""
    actions = p.MARKET_ACTIONS
    if actions is None:
        run = str(p.RUN_SCRIPT or "").partition("_")[0]
        actions = RUN_ACTIONS.get(run, MARKET_ACTIONS)
    return [a for a in actions if a in _TURNS]


def run_market(actions=None):
    """The market of a shop visit, one action after the other; the gifts'
    tags say what each of them does."""
    actions = visit_actions() if actions is None else list(actions)
    if not isinstance(p.MARKET_GIFTS, dict):
        p.MARKET_GIFTS = {}
    logging.info("Market: %s.", ", ".join(actions) or "no action set")
    if p.RUN_SCRIPT in ("mao", "thrill"):
        if p.RUN_SCRIPT == "mao":
            from .mao import market
        else:
            from .thrill import market
        market(actions)
        return
    if not _hollow_plan(quiet=False) and not any(
            p.MARKET_GIFTS.get(tag) for tag in ("buy", "fuse", "sell",
                                                "enhance1", "enhance2")):
        logging.info("Market: no gift is tagged to buy, fuse, sell or uptie on "
                     "this floor.")
    for at, action in enumerate(actions):
        _take_turn(action, actions, actions[at + 1:])


# Floor Packs/Market: the run-wide values a floor can replace for its own
# shop visit, and the step keys as the page stores them.
FLOOR_SHOP_FIELDS = ("MARKET_GIFTS", "SKIP_RESTSHOP", "SKIP_EGO_FUSION",
                     "SKIP_EGO_ENHANCING", "SKIP_EGO_BUYING", "SKIP_SINNER_HEALING")
_FLOOR_STEPS = {
    "skip_restshop": ("SKIP_RESTSHOP", "rest shop"),
    "skip_ego_fusion": ("SKIP_EGO_FUSION", "fusion"),
    "skip_ego_enhancing": ("SKIP_EGO_ENHANCING", "upties"),
    "skip_ego_buying": ("SKIP_EGO_BUYING", "buying"),
    "skip_sinner_healing": ("SKIP_SINNER_HEALING", "healing"),
}


def snapshot_runwide():
    """Keep the run-wide shop values for apply_floor_config to restore."""
    p.SHOP_RUNWIDE = {name: getattr(p, name) for name in FLOOR_SHOP_FIELDS}
    p.FLOOR_CONFIG_LOGGED = None


def take_run_tags(tags, floors):
    """The market tags of the run about to start, in place of the last
    one's: run-wide and by floor."""
    p.MARKET_GIFTS = dict(tags)
    p.MARKET_FLOORS = {int(fl): dict(own) for fl, own in floors.items()}
    if p.SHOP_RUNWIDE:
        p.SHOP_RUNWIDE["MARKET_GIFTS"] = dict(tags)


def apply_floor_config(floor=None):
    """Lay the floor's own market tags and shop steps over the run-wide
    ones for this visit; a floor that sets nothing gets the run-wide
    values back."""
    base = getattr(p, "SHOP_RUNWIDE", None)
    if not base:
        return
    floor = int(floor if floor is not None else getattr(p, "LVL", 1) or 1)
    own = (getattr(p, "MARKET_FLOORS", None) or {}).get(floor) or {}
    for name, value in base.items():
        setattr(p, name, dict(value) if isinstance(value, dict) else value)
    if isinstance(own.get("market_gifts"), dict):
        p.MARKET_GIFTS = dict(own["market_gifts"])
    for key, (name, _word) in _FLOOR_STEPS.items():
        if key in own:
            setattr(p, name, bool(own[key]))
    if own and getattr(p, "FLOOR_CONFIG_LOGGED", None) != floor:
        p.FLOOR_CONFIG_LOGGED = floor
        steps = ["%s %s" % (word, "off" if own[key] else "on")
                 for key, (_name, word) in _FLOOR_STEPS.items() if key in own]
        logging.info("Floor %d shop: %s.", floor, ", ".join(
            (["its own market tags"] if "market_gifts" in own else []) + steps))


def shop():
    apply_floor_config()
    if getattr(p, "SKIP_RESTSHOP", False):
        # Two cases: (1) called on a non-shop screen -> return False so caller
        # moves on; (2) actually on a shop screen -> leave() to exit cleanly
        # (returning False here would spin forever since the screen never goes away).
        if now_click.button("return"):
            time.sleep(0.5)
        if now.button("shop") or now.button("supershop"):
            logging.info(
                "Skipping rest shop (Behaviour: Skip rest shop) - "
                "leaving shop screen.")
            p.SUPER = "shop" if now.button("shop") else "supershop"
            try:
                leave()
            except Exception as exc:
                logging.warning(
                    "Skip rest shop: leave() failed (%s); will retry.", exc)
            return True
        return False

    if now_click.button("return"): time.sleep(0.5)

    if now.button("shop"): p.SUPER = "shop"
    elif now.button("supershop"):
        # Super shop exists only on Hard, so its button means we ARE on Hard
        # even if the Normal->Hard flip lagged. Gated to HARD_TARGET.
        p.SUPER = "supershop"
        if p.HARD_TARGET:
            p.HARD = True
    else: return False
    time.sleep(0.2)
    # Per-visit reset (cap applies across refreshes within one visit).
    p.SKILL_REPLACE_USED_THIS_SHOP = 0
    p.SKILL_REPLACE_SINNERS_THIS_SHOP = set()
    p.SKILL_REPLACE_SCAN_LOGGED = False
    p.SWAPS_OPEN = False
    p.SHELF_REFRESHES = 0
    p.RUN_SHOP_VISITS = int(getattr(p, "RUN_SHOP_VISITS", 0) or 0) + 1
    logging.info("shop: entry (%s, run shop-count now %d)",
                 p.SUPER, p.RUN_SHOP_VISITS)
    actions = visit_actions()
    if not actions:
        logging.info("Market: no action is set; leaving the shop.")
    # The swaps and the heal at the head of the list come before the rest.
    swaps = next((i for i, a in enumerate(actions) if a != "swap"), len(actions))
    if swaps:
        _take_turn("swap", actions, actions[swaps:])

    if now.button("Confirm"):
        if not input_with_fallback(
            "space", 
            lambda: now_click.button("Confirm"),
            lambda: wait_while_condition(
                lambda: now.button("Confirm"),
                timer=2
            )
        ): return False

    # HOLLOW upties its starter gift on floor 1 before anything else costs.
    if hollow_run() and p.LVL == 1 and "enhance" in actions:
        _hollow_first_uptie()
    left = actions[swaps:]
    # A floor whose market is skipped still heals.
    market = p.LVL <= 5 + p.EXTREME*11 or not p.SKIP
    if left[:1] == ["heal"] or (not market and "heal" in left):
        _take_turn("heal", actions, left[1:])
        left = left[1:] if left[0] == "heal" else left

    if p.EXTREME and actions:
        for _ in range(1 + int(p.SUPER == "supershop")):
            buy_skill3()

    # Range includes the boss-prep floor (F5 Normal, F16 Extreme). Using `>`
    # excluded those, so SKIP=on would waste the last gear-up chance.
    if market and left:
        run_market(left)

    if p.EXTREME and actions:
        _refresh_shelf()
        time.sleep(0.1)
        for _ in range(1 + int(p.SUPER == "supershop")):
            buy_skill3()

    # End-of-run gift inventory: scan at the run's LAST shop floor (5, 16 on
    # Extreme), once per attempt.
    _last_shop = 5 + p.EXTREME * 11
    if (actions and p.LVL == _last_shop
            and not getattr(p, "RUN_GIFTS_SCANNED", False)):
        p.RUN_GIFTS_SCANNED = True
        try:
            scan_run_gifts()
        except gui.PauseException:
            raise
        except Exception as exc:
            logging.warning("Gift scan failed: %s", exc)

    time.sleep(0.1)
    leave()
    return True