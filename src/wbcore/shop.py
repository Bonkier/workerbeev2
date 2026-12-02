from .utils.utils import *
from itertools import combinations_with_replacement
from .utils import params as p
from .teams import TEAMS
from .cache import CACHE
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


# Raised to mean "nothing left to fuse, close up and leave". Its own type
# rather than NotImplementedError, which subclasses RuntimeError and so was
# indistinguishable from a genuine failure raised under fuse().
class ShopClear(Exception): pass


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
_MARKET_CONF = 0.85
# An uptied gift wears a + or ++ badge over the top of its shelf cell, on
# top of the tier bars; a match that fails whole is tried again with that
# band masked out.
_BADGE_BAND = 0.40
# The badge itself sits above and to the right of the gift's centre; the
# + plate marks one enhancement and the ++ plate two.
_BADGE_CROP = (-70, -14, -16, 58)      # dy0, dy1, dx0, dx1 from the centre
_BADGE_CONF = 0.80
_BADGE_TPL_CACHE = {}
# Safety net: cap fuse_loop passes so a stuck shop (e.g. buy() reporting success
# without obtaining the needed fuel) leaves instead of looping forever.
_FUSE_LOOP_CAP = 12
# Safety net: cap the "refresh until cost" reroll loop so a stuck reroll (a
# missed or blocked click that never spends) bails instead of looping forever.
_MARKET_REFRESH_CAP = 30


def _stem_name(stem, names):
    """The catalog display name (Clear Mirror, Calm Water; Cigarette Holder)
    a team template stem (clearmirror, holder) stands for, or None."""
    key = "".join(c for c in str(stem).lower() if c.isalnum())
    if not key:
        return None
    return next((n for n in names or ()
                 if key in "".join(c for c in str(n).lower() if c.isalnum())),
                None)


def _ccoeff_best(image, tpl, mask=None):
    """Best normalised correlation of `tpl` over `image` (0..1 like the
    finder's) and where it is."""
    if image.shape[0] < tpl.shape[0] or image.shape[1] < tpl.shape[1]:
        return 0.0, (0, 0)
    if mask is None:
        res = cv2.matchTemplate(image, tpl, cv2.TM_CCOEFF_NORMED)
    else:
        res = cv2.matchTemplate(image, tpl, cv2.TM_CCOEFF_NORMED, mask=mask)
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


def _catalog_hit(image, reg, tpl):
    """FHD centre of catalogue template `tpl` on the shelf `image` (the
    capture of `reg`, at window scale), or None. Whole first; an uptied
    gift's badge band masked out when the whole does not reach the gate."""
    comp = p.WINDOW[2] / 1920.0
    if abs(comp - 1.0) > 1e-3:
        tpl = cv2.resize(tpl, None, fx=comp, fy=comp,
                         interpolation=cv2.INTER_AREA if comp < 1 else cv2.INTER_CUBIC)
    th, tw = tpl.shape[:2]
    conf, loc = _ccoeff_best(image, tpl)
    if conf < _MARKET_CONF:
        mask = np.full((th, tw), 255, np.uint8)
        mask[: int(th * _BADGE_BAND), :] = 0
        conf, loc = _ccoeff_best(image, tpl, mask)
        if conf < _MARKET_CONF:
            return None
    return (int(reg[0] + (loc[0] + tw / 2.0) / comp),
            int(reg[1] + (loc[1] + th / 2.0) / comp))


def _market_scan(image, reg, names, path_key="path"):
    """Locate market-tagged gifts (market_catalog display names) on the
    amplified shelf `image` via their catalog template, at native scale.
    `path_key` picks the template: "path" (egogifts, fuse/sell shelf) or
    "buy_path" (markettemplate, buy shelf). Returns {name: (x, y)}. These are
    catalog gifts the team PTH templates don't cover, so this is how the
    per-gift tags find them on the shelf."""
    if not names:
        return {}
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    out = {}
    for name in names:
        entry = cat.get(name)
        path = entry.get(path_key) if entry else None
        if not path:
            continue
        try:
            ck = (name, path_key)
            tpl = _MARKET_TPL_CACHE.get(ck)
            if tpl is None:
                raw = cv2.imread(path)
                if raw is None:
                    continue
                tpl = amplify(raw)
                _MARKET_TPL_CACHE[ck] = tpl
            hit = _catalog_hit(image, reg, tpl)
            if hit is not None:
                out[name] = hit
        except Exception as exc:
            logging.debug("Market scan: '%s' failed: %s", name, exc)
    return out


def inventory_check(reg, h, uptie_det=True, market_mode=None):
    coords_agg = {1: [], 2: [], 3: [], 4: []}
    coords     = {1: [], 2: [], 3: [], 4: []}
    have = {}
    uptie = {}
    comp = p.WINDOW[2] / 1920

    fuse_shelf = screenshot(region=reg)
    image = amplify(fuse_shelf)
    # A scripted fuse or sell session protects exactly what its floor plan
    # names; the team gifts it leaves out are fuel like any other.
    session = {"fuse": p.CUSTOM_FUSE_ACTIVE, "sell": p.CUSTOM_SELL_ACTIVE}
    custom = p.RUN_SCRIPT == "hollow" and bool(session.get(market_mode))
    kept = ((getattr(p, "MARKET_GIFTS", None) or {}).get(
        "keep_%s" % market_mode) or []) if custom else []

    for i in range(len(p.GIFTS)):
        if p.GIFTS[i]["sin"]:
            uptie_ego = p.GIFTS[i]["uptie1"] | p.GIFTS[i]["uptie2"] | (p.GIFTS[i]["uptie3"] if i != 0 else {})
        else:
            uptie_ego = {}

        for gift in p.GIFTS[i]["all"]:
            try:
                if gift in CACHE: template = CACHE[gift]
                else: template = amplify(cv2.imread(PTH[gift]))
                x, y = gui.center(LocateRGB.try_locate(template, image=image, region=reg, conf=0.87))
                have[gift] = (x, y, h)

                if uptie_det and gift in uptie_ego.keys():
                    try:
                        if not _badge_level(_badge_crop(fuse_shelf, x, y, reg, comp), comp):
                            uptie[gift] = uptie_cost(uptie_ego[gift], 2)
                    except cv2.error:
                        pass

                kept_as = _stem_name(gift, kept) if custom else None
                if not custom or kept_as:
                    fuse_shelf = rectangle(fuse_shelf, (int(x - 62 - reg[0]), int(y - 72 - reg[1])), (int(x + 60 - reg[0]), int(y + 60 - reg[1])), (0, 0, 0), -1)
                    image = rectangle(image, (int(x - 62 - reg[0]), int(y - 72 - reg[1])), (int(x + 60 - reg[0]), int(y + 60 - reg[1])), (0, 0, 0), -1)
                    if kept_as:
                        have["kept:" + kept_as] = (x, y, h)
            except gui.ImageNotFoundException:
                continue

    for gift in list(p.KEYWORDLESS.keys()):
        try:
            if gift in CACHE: template = CACHE[gift]
            else: template = amplify(cv2.imread(PTH[gift]))
            x, y = gui.center(LocateRGB.try_locate(template, image=image, region=reg, conf=0.86))
            have[gift] = (x, y, h)

            if uptie_det and p.KEYWORDLESS[gift] > 2:
                try:
                    if not _badge_level(_badge_crop(fuse_shelf, x, y, reg, comp), comp):
                        uptie[gift] = uptie_cost(WORDLESS_MAP[gift], 2)
                except cv2.error:
                    pass

            kept_as = _stem_name(gift, kept) if custom else None
            if not custom or kept_as:
                fuse_shelf = rectangle(fuse_shelf, (int(x - 62 - reg[0]), int(y - 72 - reg[1])), (int(x + 60 - reg[0]), int(y + 60 - reg[1])), (0, 0, 0), -1)
                image = rectangle(image, (int(x - 62 - reg[0]), int(y - 72 - reg[1])), (int(x + 60 - reg[0]), int(y + 60 - reg[1])), (0, 0, 0), -1)
                if kept_as:
                    have["kept:" + kept_as] = (x, y, h)
        except gui.ImageNotFoundException:
            continue

    # SAIKAI: never let Spiderweb Entangled become fusion fuel. Not in any
    # team's "all" list, so black it out manually. Total miss is caught by the
    # fuse session's guard, which skips fusion to stay safe.
    if p.RUN_SCRIPT == "saikai_ryoshu":
        for swt in sorted(k for k in PTH if k.lower().startswith("spider")):
            try:
                sweb = CACHE[swt] if swt in CACHE else amplify(cv2.imread(PTH[swt]))
                sx, sy = gui.center(LocateRGB.try_locate(sweb, image=image, region=reg, conf=0.80))
            except gui.ImageNotFoundException:
                continue
            have["spiderwebego"] = (sx, sy, h)
            fuse_shelf = rectangle(fuse_shelf, (int(sx - 62 - reg[0]), int(sy - 72 - reg[1])), (int(sx + 60 - reg[0]), int(sy + 60 - reg[1])), (0, 0, 0), -1)
            image = rectangle(image, (int(sx - 62 - reg[0]), int(sy - 72 - reg[1])), (int(sx + 60 - reg[0]), int(sy + 60 - reg[1])), (0, 0, 0), -1)
            logging.info("SAIKAI: Spiderweb located via %s at (%d, %d) - locked out of fusion fuel.", swt, sx, sy)
            break

    # SAIKAI: Emerald Elytra is build-critical but absent from the team lists,
    # so the scans above never see it. Locate it and black it out of the
    # fusion/sell pool (its enhance is driven by the auto "enhance twice" tag).
    if p.RUN_SCRIPT == "saikai_ryoshu" and "emeraldelytra" in PTH:
        try:
            if "emeraldelytra" in CACHE:
                ely = CACHE["emeraldelytra"]
            else:
                ely = amplify(cv2.imread(PTH["emeraldelytra"]))
                CACHE["emeraldelytra"] = ely   # once per session, not per pass
            ex, ey = gui.center(LocateRGB.try_locate(ely, image=image,
                                                     region=reg, conf=0.85))
            have["emeraldelytra"] = (ex, ey, h)
            fuse_shelf = rectangle(fuse_shelf, (int(ex - 62 - reg[0]), int(ey - 72 - reg[1])), (int(ex + 60 - reg[0]), int(ey + 60 - reg[1])), (0, 0, 0), -1)
            image = rectangle(image, (int(ex - 62 - reg[0]), int(ey - 72 - reg[1])), (int(ex + 60 - reg[0]), int(ey + 60 - reg[1])), (0, 0, 0), -1)
        except gui.ImageNotFoundException:
            pass

    # Market tags: protect the user's tagged gifts for THIS pass (keep_fuse on a
    # fuse pass, keep_sell on a sell pass). Located via egogifts (the team PTH
    # set doesn't cover them) and blacked out before the tier scan, so they never
    # enter the fusion/sell pool.
    if market_mode in ("fuse", "sell"):
        _mkey = "keep_fuse" if market_mode == "fuse" else "keep_sell"
        _mnames = list(p.MARKET_GIFTS.get(_mkey) or [])
        _mfound = _market_scan(image, reg, _mnames)
        for _mn, (_mx, _my) in _mfound.items():
            fuse_shelf = rectangle(fuse_shelf,
                (int(_mx - 62 - reg[0]), int(_my - 72 - reg[1])),
                (int(_mx + 60 - reg[0]), int(_my + 60 - reg[1])), (0, 0, 0), -1)
            logging.info("Market: %s '%s' at (%d,%d) - excluded from this pass.",
                         _mkey, _mn, _mx, _my)
            if custom:
                have["kept:" + _mn] = (_mx, _my, h)
        if custom and _mnames:
            # The plan's protected gifts that are not on this shelf page: an
            # owned one missing here is the first thing to check when a
            # gift went as fuel.
            _missing = [n for n in _mnames if n not in _mfound]
            if _missing:
                logging.info("Market: %s not on this shelf page: %s.",
                             _mkey, ", ".join(_missing))

    found_aff = []
    for aff in p.GIFTS:
        found_aff += [gui.center(box) for box in LocateRGB.locate_all(PTH[aff["checks"][4]], region=reg, image=fuse_shelf, threshold=50, method=cv2.TM_SQDIFF_NORMED)]

    for i in range(4, 0, -1):
        found = [gui.center(box) for box in LocateRGB.locate_all(PTH[str(i)], region=reg, image=fuse_shelf, threshold=50, method=cv2.TM_SQDIFF_NORMED)]

        for res in found:
            fuse_shelf = rectangle(fuse_shelf, (int(res[0] - 20 - reg[0]), int(res[1] - 22 - reg[1])), (int(res[0] + 102 - reg[0]), int(res[1] + 100 - reg[1])), (0, 0, 0), -1)
            x, y = res
            coords_agg[i].append((x, y, h))
            coords[i].append((x, y, h))

    for res in found_aff:
        for i in range(1, 5):
            match = next((coord for coord in coords[i] if is_in_range(res, coord)), None)
            if match:
                coords[i].remove(match)
                break

    return coords, coords_agg, have, uptie


def browse(hook_x, step=140, adj=0, dur=0.3):
    win_moveTo(hook_x, 480, tsize=(1, 1))
    win_dragTo(hook_x, 480 - step + adj, duration=dur, hook=True, tsize=(1, 1))

def browse_fast(hook_x, up=False):
    dy = -300 if not up else 300
    x_noise = random.randint(-50, 50)
    win_moveTo(hook_x + x_noise, 480)
    win_dragTo(hook_x, 480 + dy, duration=0.1)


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

def get_inventory():
    if getattr(p, "SKIP_EGO_CHECK", False):
        # Return empty dicts so callers' `in have` checks become no-ops.
        logging.info("Skipping get_inventory (Behaviour: Skip EGO check).")
        p.TO_UPTIE = {}
        return {}, {}, {}
    uptie = None
    hook_x = random.choice([1083, 1228, 1370, 1515])
    while not now_rgb.button("scroll.0") and now_rgb.button("scroll", "scroll_full"):
        browse_fast(hook_x)
        time.sleep(0.5)

    if now_rgb.button("scroll.0"):
        h = 0
        adj = 0
        hook_x = random.choice([1083, 1228, 1370, 1515])
        while not now_rgb.button("scroll") and now_rgb.button("scroll", "scroll_full"):
            if h == 0:
                box = LocateGray.locate(PTH["gifts_owned"], region=REG["fuse_shelf"])
                region = REG["fuse_shelf"]
                if box:
                    _, y = gui.center(box)
                    y = max(295, min(777, y))
                    region = (920, y, 790, 777 - y)
                
                coords, coords_agg, have, uptie = inventory_check(region, 0, market_mode="fuse")
                if box:
                    break
            else:
                browse(hook_x, step=-140, adj=adj)

                if LocateGray.check(PTH["gifts_owned"], region=REG["fuse_shelf"], wait=False):
                    break
                
                new_coords, new_coords_agg, new_have, new_uptie = inventory_check(REG["fuse_shelf_peak"], h, market_mode="fuse")
                coords = concat(coords, new_coords)
                coords_agg = concat(coords_agg, new_coords_agg)
                have.update(new_have)
                uptie.update(new_uptie)

                ck = LocateRGB.locate(PTH["height_ck"], region=(920, 585, 790, 165), method=1)
                adj = 625 - gui.center(ck)[1] if ck else 0
            h += 1
    else:
        box = LocateGray.locate(PTH["gifts_owned"], region=REG["fuse_shelf"])
        region = REG["fuse_shelf"]
        if box:
            _, y = gui.center(box)
            y = max(295, min(777, y))
            region = (920, y, 790, 777 - y)
        
        coords, coords_agg, have, uptie = inventory_check(region, 0, market_mode="fuse")
    
    if uptie is None:
        raise RuntimeError
    
    p.TO_UPTIE = uptie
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

def fuse_selected():
    wait_while_condition(lambda: not now.button("Confirm.2"), lambda: win_click(1197, 876) if now.button("fuse") else None, timer=1.5)
    wait_while_condition(lambda: not now.button("Confirm"), lambda: gui.press("space") if now.button("Confirm.2") else None, timer=1.5)
    connection()
    wait_while_condition(
        lambda: loc.button("Confirm", wait=0.5), 
        lambda: gui.press("space"), 
        interval=0.2
    )

def perform_clicks(to_click):
    if p.WISHMAKING and not now_rgb.button("wishmaking"):
        time.sleep(0.1)
        wait_while_condition(lambda: not now.button("Confirm.0"), lambda: win_click(410, 755), interval=0.2, timer=0.2)
        wait_while_condition(lambda: now_click.button("Confirm.0"))
        win_moveTo(1194, 841)
        time.sleep(0.2)

    hook_x = random.choice([1083, 1228, 1370, 1515])
    while not now_rgb.button("scroll.0") and now_rgb.button("scroll", "scroll_full"):
        browse_fast(hook_x)
        time.sleep(0.5)

    to_click = sorted(to_click, key=lambda x: x[2])
    h = 0
    adj = 0
    for pos in to_click:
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

    hook_x = random.choice([1083, 1228, 1370, 1515])
    while not now_rgb.button("scroll") and now_rgb.button("scroll", "scroll_full"):
        browse_fast(hook_x, up=True)
        time.sleep(0.5)


def set_affinity(i, teams=None):
    if teams is None: teams = p.GIFTS
    if p.IDX == i: return
    p.IDX = i
    ClickAction((469, 602), ver="keywordSel").execute(shop_click)
    win_moveTo(605, 612)
    confirm_affinity(teams=teams)
    time.sleep(0.2)

def search_have(have, fuse_type, idx):
    missing = 0
    iterations = 0
    names = []
    if name := next((key for key, value in p.GIFTS[idx][f"fuse{fuse_type + 1}"].items() if value is None), None):
        if name in have:
            iterations += 2
        else:
            names += list(p.GIFTS[idx][f"fuse{fuse_type}"].keys())

    names += [key for key, value in p.GIFTS[idx][f"fuse{fuse_type + 1}"].items() if value is not None]
    for name in names:
        if name not in have.keys():
                missing += 1
        iterations += 1
    return missing/iterations

def fuse_search(have):
    advanced_fusing = []
    if p.GIFTS[0]["sin"] and not p.GIFTS[0]["goal"][0] in have.keys():
        advanced_fusing.append((0, search_have(have, 1, 0), 1))
    if p.HARD and p.GIFTS[0]["sin"] and len(p.GIFTS[0]["goal"]) > 1 \
       and not p.GIFTS[0]["goal"][1] in have.keys():
        advanced_fusing.append((0, search_have(have, 3, 0), 3))
    advanced_fusing.sort(key=lambda item: (item[1], item[0]))
    return advanced_fusing


# fusion_available = (928, 304, 300, 82)
def get_gifts(gifts, reg, is_fuse=False):
    if not is_fuse:
        fuse_shelf = screenshot(region=reg)
        image = amplify(fuse_shelf)

    for gift in gifts:
        if is_fuse:
            fuse_shelf = screenshot(region=reg)
            image = amplify(fuse_shelf)
        try:
            if gift in CACHE: template = CACHE[gift]
            else: template = amplify(cv2.imread(PTH[gift]))
            x, y = gui.center(LocateRGB.try_locate(template, image=image, region=reg, conf=0.88))
            yield (x, y)
        except gui.ImageNotFoundException:
            continue

def click_gifts(gifts, reg, chain=None, is_fuse=False):
    if is_fuse and LocateGray.check(PTH["gifts_owned"], region=REG["gifts_owned"], wait=False):
        return True
    
    gift_searcher = get_gifts(gifts, reg, is_fuse=is_fuse)
    for coord in gift_searcher:
        ignore = LocateRGB.locate_all(PTH["cannot_fuse"], region=reg, threshold=80)
        if any(abs(gui.center(res)[0] - coord[0]) < 50 for res in ignore):
            continue

        win_click(coord)
        if chain is not None and callable(chain):
            chain()
        time.sleep(0.2)
        if is_fuse and LocateGray.check(PTH["gifts_owned"], region=REG["gifts_owned"], wait=False):
            return True
    return False

def get_fuse_list():
    gift_list = p.GIFTS[0]["goal"]

    for i in range(2, 5, 2):
        if not p.GIFTS[0].get(f"fuse{i}", False):
            continue
        gift_list += [name for name, tier in p.GIFTS[0][f"fuse{i}"].items() if tier is None]
    return gift_list    

def handle_available_fusion():
    hook_x = random.choice([1083, 1228, 1370, 1515])
    while not now_rgb.button("scroll") and now_rgb.button("scroll", "scroll_full"):
        browse_fast(hook_x, up=True)
        time.sleep(0.5)

    if not now_rgb.button("fusion_available"):
        return now_rgb.button("scroll", "scroll_full")
    
    gift_list = get_fuse_list()
    if not gift_list: return now_rgb.button("scroll", "scroll_full")
    
    if click_gifts(gift_list, REG["fuse_shelf_top"], chain=fuse_selected, is_fuse=True):
        return now_rgb.button("scroll", "scroll_full")
    
    if now_rgb.button("scroll", "scroll_full"):
        adj = 0
        hook_x = random.choice([1083, 1228, 1370, 1515])
        while not now_rgb.button("scroll.0") and now_rgb.button("scroll", "scroll_full"):
            browse(hook_x, adj=adj)
            if click_gifts(gift_list, REG["fuse_shelf_top"], chain=fuse_selected, is_fuse=True):
                return now_rgb.button("scroll", "scroll_full")
            ck = LocateRGB.locate(PTH["height_ck"], region=REG["fuse_shelf_top"])
            adj = 625 - gui.center(ck)[1] if ck else 0
    return False


def fuse():
    time.sleep(0.2)

    if handle_available_fusion():
        hook_x = random.choice([1083, 1228, 1370, 1515])
        while not now_rgb.button("scroll.0") and now_rgb.button("scroll", "scroll_full"):
            browse_fast(hook_x)
            time.sleep(0.5)
    
    coords, coords_agg, have = get_inventory()
    to_click = []
    fuse_type = 0
    got_all = False
    advanced_fusing = fuse_search(have)

    if p.EXTREME: coords_agg = coords

    # get powerful ego gift
    for i in range(len(p.GIFTS)):
        if not list(p.GIFTS[i]["uptie2"].keys())[0] in have.keys():
            _, missing = decide_fusion(4, coords_agg)
            if missing: 
                if i == 0 or not advanced_fusing:
                    return missing
                else:
                    break
            else:
                set_affinity(i)
                actual_fuse(4, coords_agg)
                return None
    else:
        got_all = True

    # get recipe ego gifts
    if advanced_fusing:
        i, _, fuse_type = advanced_fusing[0]
        set_affinity(i)
    elif got_all:
        for i in range(len(p.GIFTS)):
            for name, tier in p.GIFTS[i]["fuse_ex"].items():
                if not name in have.keys():
                    set_affinity(i)
                    missing = actual_fuse(tier, coords)
                    return missing

        # lunar memory
        if p.EXTREME and not "lunarmemory" in have.keys():
            teams = list(TEAMS.values())
            for i in range(7, 10):
                if not list(teams[i]["uptie2"].keys())[0] in have.keys():
                    set_affinity(i, teams=teams)
                    missing = actual_fuse(4, coords)
                    return missing
                to_click.append(have[list(teams[i]["uptie2"].keys())[0]])
            stones_have = list(set([f"stone{i}" for i in range(7)]) & set(have.keys()))
            if len(stones_have) < 2:
                for i in range(7):
                    if not f"stone{i}" in have.keys():
                        set_affinity(i, teams=teams)
                        missing = actual_fuse(4, coords)
                        return missing
            for i in range(2):
                to_click.append(have[stones_have[i]])
            if p.SUPER == "supershop":
                perform_clicks(to_click)
            return None
        raise ShopClear
    else:
        return None

    if fuse_type:
        for name, tier in p.GIFTS[p.IDX][f"fuse{fuse_type+1}"].items():
            if not name in have.keys():
                if tier != None:
                    missing = actual_fuse(tier, coords)
                    return missing
                else: # fuse the predecessor first
                    for name, tier in p.GIFTS[p.IDX][f"fuse{fuse_type}"].items():
                        if not name in have.keys():
                            missing = actual_fuse(tier, coords)
                            return missing
                        to_click.append(have[name])
                    perform_clicks(to_click)
                    return None
            to_click.append(have[name])
        perform_clicks(to_click)

    return None


def confirm_affinity(teams=None):
    if teams is None: teams = p.GIFTS
    if not (0 <= p.IDX < len(teams)): p.IDX = 0
    is_not_seleted = True
    while is_not_seleted:
        click_rgb.button(teams[p.IDX]["checks"][3], "affinity!")
        win_click(1194, 841, tsize=(100, 30))
        time.sleep(0.1)
        if not now.button("notSelected"):
            is_not_seleted = False
        else:
            ClickAction((469, 602), ver="keywordSel").execute(shop_click)

def scan_run_gifts(wait=False):
    """End-of-run gift inventory (last-shop floor): open the fuse menu,
    capture every page of the owned shelf, close it, and name every team +
    catalog gift with its uptie state in the background. finish_gift_scan
    hands the result to telemetry before the run record is written; with
    `wait` it is returned right here."""
    if getattr(p, "SKIP_EGO_CHECK", False):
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
        hook_x = random.choice([1083, 1228, 1370, 1515])
        # Scroll to the top only when actually scrolled: no scrollbar means a
        # single-page shelf, and "scroll" showing means already at the top.
        guard = 0
        while (not now_rgb.button("scroll")
               and now_rgb.button("scroll", "scroll_full")
               and guard < 8):
            browse_fast(hook_x, up=True)
            _shelf_frame()
            guard += 1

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
        frames = _capture_shelf(hook_x)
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


def _capture_shelf(hook_x, max_pages=8) -> list:
    """Every page of the owned shelf as raw frames, top to bottom. The
    naming happens off the shop, so the visit only pays for the drags."""
    frames = []
    for _ in range(max_pages):
        frame = _shelf_frame()
        if frames and np.array_equal(frame, frames[-1]):
            break                              # the drag moved nothing: the end
        frames.append(frame)
        if (not now_rgb.button("scroll", "scroll_full")
                or now_rgb.button("scroll.0")):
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
            try:
                tpl = CACHE[gift] if gift in CACHE else amplify(cv2.imread(PTH[gift]))
                x, y = gui.center(LocateRGB.try_locate(tpl, image=image,
                                                       region=reg, conf=0.87))
            except gui.ImageNotFoundException:
                continue
            if gift not in found:
                found[gift] = _badge(x, y)
            _blackout(x, y)
        for name, (x, y) in _market_scan(image, reg, cat_names).items():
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


def init_fuse():
    chain_actions(shop_click, [
        Action(p.SUPER, click=(410, 580), ver="fuse"),
        lambda: time.sleep(0.1),
        ClickAction((469, 602), ver="keywordSel")
    ])
    win_moveTo(605, 612)
    confirm_affinity()

def fuse_loop():
    if getattr(p, "SKIP_EGO_FUSION", False):
        logging.info("Skipping fuse_loop (Behaviour: Skip EGO fusion).")
        return
    init_fuse()
    ehnance_flag = True
    ref_count = 1 + (p.BUFF[5] > 2)
    loops = 0
    try:
        while True:
            loops += 1
            if loops > _FUSE_LOOP_CAP:
                logging.warning("fuse_loop: %d passes without finishing - "
                                "leaving the shop to avoid a stuck loop.", loops - 1)
                raise ShopClear   # clean done -> close_panel + leave
            try:
                missing = fuse()
            except RuntimeError:
                close_panel()
                continue

            if missing:
                close_panel()

                if ehnance_flag and p.TO_UPTIE:
                    enhance(p.TO_UPTIE)
                    ehnance_flag = False

                if len(LocateRGB.locate_all(PTH["purchased"], region=REG["buy_shelf"], threshold=100)) == 8: return

                result = buy_loop(missing, keyword_ref=ref_count > 0)
                ref_count -= 1
                if not result:
                    return
                init_fuse()
    except ShopClear:
        close_panel()

        if p.TO_UPTIE:
            enhance(p.TO_UPTIE)

        buy_some(2 + 2*(p.LVL < 11))


def power_up():
    for _ in range(2):
        wait_while_condition(lambda: not now.button("Confirm.2"), lambda: gui.press("space"), timer=1.5)
        wait_while_condition(lambda: not now.button("power"), lambda: gui.press("space"), timer=1.5)

def get_uptie_inventory(gift_list):
    click_gifts(gift_list, REG["fuse_shelf"], chain=power_up)
    if now_rgb.button("scroll", "scroll_full"):
        adj = 0
        hook_x = random.choice([1083, 1228, 1370, 1515])
        while not now_rgb.button("scroll.0") and now_rgb.button("scroll", "scroll_full"):
            browse(hook_x, adj=adj)
            click_gifts(gift_list, REG["fuse_shelf_low"], chain=power_up)
            ck = LocateRGB.locate(PTH["height_ck"], region=REG["fuse_shelf_low"])
            adj = 625 - gui.center(ck)[1] if ck else 0

def search_sell(reg, tiers=(2, 1, 3, 4)):
    coords, _, _, _ = inventory_check(reg, 0, uptie_det=True, market_mode="sell")
    # T4 last: it is premium fusion fuel (15 points). T2 leads so each sell
    # pass (a full shelf rescan) recovers decent value without burning the
    # cheap T1 fusion fuel or the mid fuel first.
    for i in tiers:
        if coords[i] != []:
            win_click(coords[i][0][:2])
            time.sleep(0.2)
            wait_while_condition(lambda: not now.button("Confirm_retry.0"), lambda: gui.press("space"), timer=1.5)
            wait_while_condition(lambda: not now.button("connecting"), lambda: gui.press("space"), timer=1.5)
            connection()
            close_panel()
            return True
    return False

def sell(gifts, tiers=(2, 1, 3, 4), limit=None):
    """Sell a gift per pass until the cost reaches the sum of `gifts`:
    of `tiers` only, in that order, and `limit` gifts at most. True when
    the cost got there."""
    money = None
    sold = 0
    while True:
        update_money = balance()
        if money is not None and update_money == money:
            return False
        money = update_money

        if money < sum(gifts.values()):
            if limit is not None and sold >= limit:
                return False
            Action(p.SUPER, click=(600, 585), ver="sell").execute(click)
            time.sleep(0.2)
            found_flag = False
            if search_sell((920, 295, 790, 345), tiers):
                found_flag = True
            elif now_rgb.button("scroll", "scroll_full"):
                hook_x = random.choice([1088, 1226, 1364, 1501])
                while not now_rgb.button("scroll.0") and now_rgb.button("scroll", "scroll_full"):
                    browse_fast(hook_x)
                    time.sleep(0.5)
                adj = 0
                hook_x = random.choice([1088, 1226, 1364, 1501])
                while not now_rgb.button("scroll") and now_rgb.button("scroll", "scroll_full"):
                    if search_sell((920, 585, 790, 165), tiers):
                        found_flag = True
                        break
                    browse(hook_x, step=-165, adj=adj)
                    ck = LocateRGB.locate(PTH["height_ck"], region=(920, 585, 790, 165))
                    adj = 618 - gui.center(ck)[1] if ck else 0
            
            if found_flag:
                sold += 1
                continue

            close_panel()
            return False
        else:
            return True

def check_ehance_cost(gifts):
    if not sell(gifts):
        cost = balance()
        uptie = []
        for k, v in gifts.items():
            cost -= v
            if cost > 0:
                uptie.append(k)
            else:
                break
    else:
        uptie = list(gifts.keys())
    return uptie


def enhance(gifts, floor1=False):
    if getattr(p, "SKIP_EGO_ENHANCING", False):
        logging.info("Skipping enhance (Behaviour: Skip EGO enhancing).")
        return
    if not floor1:
        gift_list = check_ehance_cost(gifts)
        if not gift_list: return

        ClickAction((250, 581), ver="power").execute(click)
    else:
        gift_list = [k for k in gifts.keys()]

    get_uptie_inventory(gift_list)
    close_panel()
    time.sleep(0.3)


_COST_INK_MASKS = None
_INK_FALLBACK_LOGGED = False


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


def _read_money_ink(region):
    """Brightness-invariant money read, used only when the normal RGB read finds
    nothing. The cost templates are a tan glyph; some setups (HDR, raised
    brightness/gamma) render the money near-white, so RGB can't colour-match and
    balance() reads nothing. Matching on the glyph ink-mask drops fill colour
    out while the shape still matches, so tan and white digits both read. The
    capture is normalised to the FHD reference size first so this holds at any
    window scale. Returns the balance, or -1 when no digits are found."""
    global _INK_FALLBACK_LOGGED
    reg = screenshot(region=region)
    if reg is None or getattr(reg, "size", 0) == 0:
        return -1
    if reg.shape[0] != region[3] or reg.shape[1] != region[2]:
        reg = cv2.resize(reg, (region[2], region[3]), interpolation=cv2.INTER_LINEAR)
    g = cv2.cvtColor(reg, cv2.COLOR_BGR2GRAY)
    _, rmask = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    cands = []
    for i, tmask in _cost_ink_masks().items():
        if tmask.shape[0] > rmask.shape[0] or tmask.shape[1] > rmask.shape[1]:
            continue
        res = cv2.matchTemplate(rmask, tmask, cv2.TM_SQDIFF_NORMED)
        ys, xs = np.where(res <= 0.15)  # conf >= 0.85 on the ink-mask
        for y, x in zip(ys, xs):
            cands.append((int(x), i, float(res[y, x])))
    cands.sort(key=lambda c: c[2])  # strongest match wins its position
    chosen = []
    for x, i, _ in cands:
        if all(abs(x - cx) > 7 for cx, _ in chosen):
            chosen.append((x, i))
    chosen.sort()
    num = "".join(str(i) for _, i in chosen)
    if not num:
        return -1
    if not _INK_FALLBACK_LOGGED:
        logging.info("balance: money read via brightness-invariant fallback (over-bright/HDR capture).")
        _INK_FALLBACK_LOGGED = True
    return int(num)


def balance():
    answer_me = True
    bal = -1
    start_time = time.time()
    while bal == -1:
        if time.time() - start_time > 20: raise RuntimeError("Infinite loop exited")
        digits = []
        for i in range(9, -1, -1):
            pos = [gui.center(box) for box in LocateRGB.locate_all(PTH[f"cost{i}"], region=(857, 175, 99, 57), threshold=7, conf=0.9, method=cv2.TM_SQDIFF_NORMED)]
            for coord in pos:
                if all(abs(coord[0] - existing_coord) > 7 for _, existing_coord in digits):
                    digits.append((i, coord[0]))
        digits = sorted(digits, key=lambda x: x[1])

        bal = ""
        for i in digits: bal += str(i[0])
        bal = int(bal or -1)
        if bal == -1:
            bal = _read_money_ink((857, 175, 99, 57))  # over-bright/HDR fallback
        if bal != -1 and bal < 300 and answer_me:
            time.sleep(0.2)
            answer_me = False # low reading may be mid-update; re-read
            bal = -1
    if p.LVL > 10:
        bal = apply_inflation(bal)
    return bal

def apply_inflation(value):
    if 13 > p.LVL > 10:
        value = value // 2
    elif p.LVL >= 13:
        value = value // 3
    return value

def conf_gift():
    try:
        Action("purchase", ver="connecting").execute(click)
        connection()
    except RuntimeError:
        pass
    
    input_with_fallback(
        "space", 
        lambda: now_click.button("Confirm"),
        lambda: wait_while_condition(
            lambda: loc.button("Confirm", wait=0.5),
            timer=2
        )
    )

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


def buy_known(aff):
    shop_shelf = update_shelf()
    output = False
    for gift in aff["buy"]:
        try:
            res = gui.center(LocateRGB.try_locate(PTH[gift], image=shop_shelf, region=REG["buy_shelf"], comp=0.75, conf=0.83))
            win_click(res, tsize=(90, 90))
            conf_gift()
            time.sleep(0.1)
            shop_shelf = update_shelf()
            output = True
        except gui.ImageNotFoundException:
            continue
    return shop_shelf, output

def buy_affinity(aff):
    box = True
    while box:
        shop_shelf = update_shelf()
        box = LocateRGB.locate(PTH[aff["checks"][0]], region=REG["buy_shelf"], image=shop_shelf, method=cv2.TM_SQDIFF_NORMED, comp=0.88, conf=0.8)
        if box: 
            res = gui.center(box)
            win_click(res)
            conf_gift()
            time.sleep(0.1)
    return shop_shelf, False

def _buy_configured(names):
    """Buy each configured 'buy'-tagged catalog gift on the buy shelf, located
    via its markettemplate (buy_path). Returns True if any were bought."""
    shop_shelf = amplify(update_shelf())
    output = False
    for name, (x, y) in _market_scan(shop_shelf, REG["buy_shelf"], names,
                                     path_key="buy_path").items():
        win_click((x, y), tsize=(90, 90))
        conf_gift()
        time.sleep(0.1)
        output = True
    return output

def buy_configured_only():
    # Once per shop visit. Later calls come from fuse_loop hunting fusion
    # fuel; returning False there ends the fuse pass instead of re-running
    # the whole buy + reroll cycle 12 times (the _FUSE_LOOP_CAP bail).
    if getattr(p, "MARKET_CONFIGURED_DONE", False):
        return False
    p.MARKET_CONFIGURED_DONE = True
    names = p.MARKET_GIFTS.get("buy") or []
    if not names:
        return True
    do_skill_replace()
    _buy_configured(names)
    if getattr(p, "MARKET_REFRESH_UNTIL_COST", False):
        loops = 0
        while balance() >= 200 and loops < _MARKET_REFRESH_CAP:
            loops += 1
            _refresh_shelf()
            time.sleep(0.1)
            do_skill_replace()
            _buy_configured(names)
    else:
        for _ in range(int(getattr(p, "MARKET_REFRESH_COUNT", 0) or 0)):
            if balance() < 200:
                break
            _refresh_shelf()
            time.sleep(0.1)
            do_skill_replace()
            _buy_configured(names)
    return True

def buy_some(rerolls=1, priority=False):
    if getattr(p, "SKIP_EGO_BUYING", False):
        logging.info("Skipping buy_some (Behaviour: Skip EGO buying).")
        return
    if not getattr(p, "DEFAULT_MARKET_WORKFLOW", True):
        buy_configured_only()
        return
    time.sleep(0.2)
    do_skill_replace()
    iterations = rerolls + 1
    keywordless = [{"buy": [name for name, state in p.KEYWORDLESS.items() if state > 1], "sin": True}]
    sold_all = False
    for _ in range(iterations):
        if not priority and not sold_all and balance() < 200:
            sold_all = not sell({"all": 300})
        if p.EXTREME:
            for _ in range(1 + int(p.SUPER == "supershop")):
                buy_skill3()
        for aff in keywordless + p.GIFTS:
            if not priority or not aff["sin"]:
                if "checks" in aff:
                    buy_affinity(aff)
                else:
                    buy_known(aff)
            else: # priority pass: only necessary gifts
                buy_known(aff)
        if len(LocateRGB.locate_all(PTH["purchased"], region=REG["buy_shelf"], threshold=100)) == 8: break
        if rerolls and balance() >= 200:
            rerolls -= 1
            _refresh_shelf()
            time.sleep(0.1)
            do_skill_replace()
        elif balance() < 120: return

def buy(missing):
    output = False
    keywordless = [{"buy": [name for name, state in p.KEYWORDLESS.items() if state > 1], "sin": True}]
    for aff in keywordless + p.GIFTS:
        if aff["sin"]:
            shop_shelf, out = buy_known(aff)
        else:
            shop_shelf, out = buy_affinity(aff)
        if out: output = True

    if output: return True, missing # got the build

    gained = {1: 0, 2: 0, 3: 0}
    for tier in sorted(missing.keys(), reverse=True):
        for _ in range(missing[tier]):
            have = get_shop(shop_shelf)
            if have[tier]:
                win_click(have[tier][0])
                conf_gift()
                shop_shelf = update_shelf()
                gained[tier] += 1
            else:
                return output, {key: missing[key] - gained[key] for key in missing}
    return True, {}

def buy_loop(missing, floor1=False, keyword_ref=True):
    if getattr(p, "SKIP_EGO_BUYING", False):
        logging.info("Skipping buy_loop (Behaviour: Skip EGO buying).")
        return
    if not getattr(p, "DEFAULT_MARKET_WORKFLOW", True):
        return buy_configured_only()
    result, missing = buy(missing)
    if not result or floor1:
        try: 
            if keyword_ref and ((bal:= balance()) >= 300 or bal >= 200 and p.BUFF[5] > 0):
                Action(p.SUPER, click=(1715, 176), ver="keywordRef").execute(shop_click)
                wait_while_condition(
                    condition=lambda: now.button("keywordRef") and not now.button("connecting"), 
                    action=confirm_affinity
                )
                connection()
                do_skill_replace()
                if p.EXTREME:
                    time.sleep(0.2)
                    for _ in range(1 + int(p.SUPER == "supershop")):
                        buy_skill3()

                result, missing = buy(missing)

            if (not result or floor1) and balance() >= 200:
                _refresh_shelf()
                time.sleep(0.1)
                do_skill_replace()
                if p.EXTREME:
                    time.sleep(0.2)
                    for _ in range(1 + int(p.SUPER == "supershop")):
                        buy_skill3()

                new_result, _ = buy(missing)
                result = result or new_result
        except RuntimeError:
            pass
    return result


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
    ClickAction((1705, 967), ver="ConfirmInvert").execute(click)
    wait_while_condition(lambda: loc.button("ConfirmInvert", wait=0.5), lambda: gui.press("space"), interval=1, timer=5)
    wait_while_condition(lambda: now.button(p.SUPER), timer=5)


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

# Offer artwork is the LABEL strip below the clickable button (~this many px above the template centre).
_SKILL_REPLACE_BUTTON_Y_OFFSET = 110

# The menu's Cancel (the grab dialog's Cancel art) in the row it shares
# with Confirm. Esc does not close the menu: it opens the pause menu.
_SKILL_REPLACE_BUTTONS = (560, 770, 420, 90)
_SKILL_REPLACE_CANCEL = (784, 813)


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


def _scan_active_sinner_offer():
    """Probe for the first ACTIVE sinner whose offer is on screen and not yet
    swapped this visit. Returns (sinner_name, template_stem, box) or all-None."""
    active = getattr(p, "SKILL_REPLACE_ACTIVE", None) or set()
    done = getattr(p, "SKILL_REPLACE_SINNERS_THIS_SHOP", None) or set()
    # Deterministic order so retries probe the same sinner first.
    pending = sorted(s for s in active if s not in done)
    skipped_already_done = sorted(s for s in active if s in done)
    skipped_no_template = []
    for sinner_name in pending:
        tpl = _SKILL_REPLACE_OFFERS.get(sinner_name)
        if not tpl or tpl not in PTH:
            skipped_no_template.append(sinner_name)
            continue
        # Fullscreen probe (gray then RGB) at 0.80. The offer banner can render
        # outside REG["buy_shelf"]; the slack lets tinted cards through.
        box = LocateGray.locate(PTH[tpl], conf=0.80)
        if box is None:
            box = LocateRGB.locate(PTH[tpl], conf=0.80)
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


def _pick_swap_with_quota(sinner_name: str):
    """Return the first swap-key in this sinner's priority list whose run quota
    is still > 0, or None when every priority entry is exhausted."""
    order = (getattr(p, "SKILL_REPLACE_ORDER", None) or {}).get(sinner_name, [])
    remaining = (getattr(p, "SKILL_REPLACE_REMAINING", None) or {}).get(sinner_name, {})
    refused = getattr(p, "SKILL_REPLACE_REFUSED", None) or set()
    for key in order:
        if (sinner_name, key) in refused:
            continue
        try:
            if int(remaining.get(key, 0) or 0) > 0:
                return key
        except (TypeError, ValueError):
            continue
    return None


def _wait_for_skill_replace_menu(timeout_s: float = 5.0) -> bool:
    """Block until the swap menu is visible or `timeout_s` elapses. Tries gray
    then RGB at the same conf since a tinted overlay can drop gray below 0.9."""
    if _SKILL_REPLACE_MENU not in PTH:
        return False
    deadline = max(1, int(timeout_s / 0.2))
    tpl = PTH[_SKILL_REPLACE_MENU]
    for _ in range(deadline):
        if LocateGray.check(tpl, wait=False, conf=0.85):
            return True
        if LocateRGB.check(tpl, wait=False, conf=0.85):
            return True
        time.sleep(0.2)
    return False


def _skill_replace_menu_up() -> bool:
    tpl = PTH[_SKILL_REPLACE_MENU]
    return bool(LocateGray.check(tpl, wait=False, conf=0.85)
                or LocateRGB.check(tpl, wait=False, conf=0.85))


def _skill_replace_menu_closed(timeout_s: float) -> bool:
    for _ in range(max(1, int(timeout_s / 0.2))):
        if not _skill_replace_menu_up():
            return True
        time.sleep(0.2)
    return False


def _cancel_refused_swap(sinner_name, chosen, swap_tpl):
    """The menu is still up after the retries, so Confirm never took: the
    game will not make this swap (Ryōshū's 1>3 on some IDs). Keep a
    picture of the menu, close it with Cancel, and leave the swap alone
    for the rest of the run."""
    p.SKILL_REPLACE_REFUSED.add((sinner_name, chosen))
    logging.warning(
        "Skill replace: Confirm stays grey for %s %s, so the game refuses it; "
        "cancelling, and it is not tried again this run.", sinner_name, chosen)
    dump_template_diag("skill_swap", "packconfirm", "Cancel",
                       _SKILL_REPLACE_MENU, swap_tpl,
                       note="%s %s: Confirm never lit" % (sinner_name, chosen))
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


def do_skill_replace():
    """Take a skill-swap offer for an active sinner on the shop shelf.
    Returns the swap count taken (0..2). Per-shop cap: 1 for shop, 2 for supershop."""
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

        # Quota gate FIRST. An ESC-to-back-out after opening the menu would
        # leak onto the dungeon overlay and break dungeon_start with an
        # infinite Initialization-error loop.
        chosen = _pick_swap_with_quota(sinner_name)
        if chosen is None:
            logging.info(
                "Skill replace: %s priority list exhausted for this run; "
                "skipping (menu NOT opened).", sinner_name)
            p.SKILL_REPLACE_SINNERS_THIS_SHOP.add(sinner_name)
            continue

        # Detected template is the LABEL strip; the button sits ~110px above.
        center_x, center_y = gui.center(box)
        click_x = center_x
        click_y = center_y - _SKILL_REPLACE_BUTTON_Y_OFFSET
        logging.info(
            "Skill replace: opening %s offer for %s (template center "
            "(%d, %d), click target (%d, %d)).",
            sinner_name, chosen, center_x, center_y, click_x, click_y)
        win_click(click_x, click_y, tsize=(10, 10))
        time.sleep(0.6)

        if not _wait_for_skill_replace_menu(timeout_s=3.0):
            logging.warning(
                "Skill replace: opened %s offer but the swap menu did not appear.",
                sinner_name)
            p.SKILL_REPLACE_SINNERS_THIS_SHOP.add(sinner_name)
            continue

        swap_tpl = _SKILL_REPLACE_SWAPS_PTH.get(chosen)
        if not swap_tpl or swap_tpl not in PTH:
            logging.warning(
                "Skill replace: missing template for swap %r; closing menu.",
                chosen)
            gui.press("escape")
            time.sleep(0.4)
            p.SKILL_REPLACE_SINNERS_THIS_SHOP.add(sinner_name)
            continue

        if not tap_center(swap_tpl, tsize=(46, 22), wait=3):
            logging.warning(
                "Skill replace: %s %s button not visible inside the menu.",
                sinner_name, chosen)
            gui.press("escape")
            time.sleep(0.4)
            p.SKILL_REPLACE_SINNERS_THIS_SHOP.add(sinner_name)
            continue

        # Two-stage confirm dialog: the game shows it twice (preview then commit).
        time.sleep(0.5)
        confirms = 0
        for n in range(2):
            if not tap_center("packconfirm", tsize=(60, 22), wait=3):
                logging.warning(
                    "Skill replace: confirm %d/2 not found after %s %s.",
                    n + 1, sinner_name, chosen)
                break
            confirms += 1
            time.sleep(0.6)

        # If srep_menu is still on screen the swap-button click missed
        # (chevron templates score low). Retry up to twice.
        for retry in range(2):
            time.sleep(0.6)
            if not _skill_replace_menu_up():
                break
            logging.info(
                "Skill replace: %s %s menu still visible; retry %d/2.",
                sinner_name, chosen, retry + 1)
            if not tap_center(swap_tpl, tsize=(46, 22), wait=2):
                logging.warning(
                    "Skill replace: swap button gone on retry %d.",
                    retry + 1)
                break
            time.sleep(0.5)
            extra_confirms = 0
            for n in range(2):
                if not tap_center("packconfirm", tsize=(60, 22), wait=3):
                    break
                extra_confirms += 1
                time.sleep(0.6)
            confirms += extra_confirms

        if not _skill_replace_menu_closed(1.0):
            p.SKILL_REPLACE_SINNERS_THIS_SHOP.add(sinner_name)
            _cancel_refused_swap(sinner_name, chosen, swap_tpl)
            continue

        if confirms == 0:
            # No confirm appeared; treat as no-op (don't decrement quota).
            p.SKILL_REPLACE_SINNERS_THIS_SHOP.add(sinner_name)
            continue

        # Commit the swap.
        caps_for_sinner = p.SKILL_REPLACE_REMAINING.setdefault(sinner_name, {})
        caps_for_sinner[chosen] = max(
            0, int(caps_for_sinner.get(chosen, 0) or 0) - 1)
        p.SKILL_REPLACE_SINNERS_THIS_SHOP.add(sinner_name)
        swaps_taken += 1
        p.RUN_SKILL_REPLACES = int(getattr(p, "RUN_SKILL_REPLACES", 0) or 0) + 1
        logging.info(
            "Skill replace: %s %s applied (confirms %d/2). "
            "Run total: %d skill-replace(s).",
            sinner_name, chosen, confirms, p.RUN_SKILL_REPLACES)

    p.SKILL_REPLACE_USED_THIS_SHOP = (
        getattr(p, "SKILL_REPLACE_USED_THIS_SHOP", 0) + swaps_taken
    )
    return swaps_taken


# --- Custom market (Default market workflow OFF) ----------------------------
# Buys only the user's tagged gifts, fuses the tagged fuse targets (any keyword,
# protected fuel pool), then upties the enhance targets. See custom_market().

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
    """Open the fuse menu from the shop screen. A fresh menu pops its
    keyword dialog over the title, so either counts as open; the keyword
    step copes with both."""
    chain_actions(shop_click, [
        Action(p.SUPER, click=(410, 580), ver="fuse"),
        lambda: time.sleep(0.1),
    ])
    return bool(now.button("fuse") or now.button("keywordSel"))


def _reopen_fuse_menu() -> bool:
    """The fuse menu again after a buying trip, tried a second time once
    whatever the trip left over the shop is closed, and pictured when that
    fails too."""
    for attempt in (1, 2):
        try:
            if _open_fuse_menu():
                if attempt == 2:
                    logging.info("Custom market: the fuse menu opened at the "
                                 "second try.")
                return True
        except RuntimeError as exc:
            logging.info("Custom market: the fuse menu click failed: %s", exc)
        if attempt == 1:
            close_panel()
    dump_template_diag("fuse_reopen", p.SUPER, "fuse", "keywordSel",
                       note="the fuse menu would not reopen after buying")
    return False


def _select_fuse_keyword(checks) -> bool:
    """Inside the open fuse menu: pick the `checks` keyword through the
    selector in the middle (confirm_affinity pattern, bounded). True only
    once the dialog has gone and the shelf shows a keyword."""
    if not now.button("keywordSel"):
        ClickAction((469, 602), ver="keywordSel").execute(shop_click)
    win_moveTo(605, 612)
    for _ in range(8):
        click_rgb.button(checks[3], "affinity!")
        win_click(1194, 841, tsize=(100, 30))
        wait_while_condition(lambda: now.button("keywordSel"), timer=1.5)
        if not now.button("keywordSel") and not now.button("notSelected"):
            return True
        if not now.button("keywordSel"):
            ClickAction((469, 602), ver="keywordSel").execute(shop_click)
    return False


def _open_fuse_keyword(checks):
    """Open the fuse menu and select the `checks` keyword. True on select."""
    return _open_fuse_menu() and _select_fuse_keyword(checks)


def _shelf_has_catalog(name):
    """Scan the currently-open owned shelf (fuse or enhance menu) for catalog
    gift `name`, paging from the top. Returns the first hit (x, y) or None."""
    from .market_catalog import load_market_catalog
    entry = load_market_catalog().get(name) or {}
    if not entry.get("path"):
        return None
    reg = REG["fuse_shelf"]
    hook_x = random.choice([1083, 1228, 1370, 1515])
    while not now_rgb.button("scroll") and now_rgb.button("scroll", "scroll_full"):
        browse_fast(hook_x, up=True)
        time.sleep(0.3)
    for _page in range(8):
        hit = _market_scan(amplify(screenshot(region=reg)), reg, [name])
        if hit:
            return hit[name]
        if now_rgb.button("scroll.0") or not now_rgb.button("scroll", "scroll_full"):
            break
        browse_fast(hook_x)
        time.sleep(0.3)
    return None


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
    """What the next shelf refresh costs: nothing while a free one is
    left, then 15 and 15 more with each one paid for in this visit."""
    paid = int(getattr(p, "SHELF_REFRESHES", 0) or 0) - _free_refreshes()
    return 0 if paid < 0 else 15 * (paid + 1)


def _search_fee() -> int:
    """What looking for a tier 3 is expected to cost in refresh fees from
    here in the visit."""
    done = int(getattr(p, "SHELF_REFRESHES", 0) or 0)
    free = _free_refreshes()
    return sum(15 * (done + i - free + 1) for i in range(_TIER3_SHELVES)
               if done + i >= free)


def _refresh_shelf():
    """Click the shelf refresh and count it for the visit."""
    win_click(1489, 177, tsize=(180, 53))
    connection()
    p.SHELF_REFRESHES = int(getattr(p, "SHELF_REFRESHES", 0) or 0) + 1


def _shelf_gifts(shelf, names) -> dict:
    """The catalogue gifts `names` on sale on the buy shelf capture,
    {name: (x, y)}."""
    if not names:
        return {}
    return _market_scan(amplify(shelf), REG["buy_shelf"], names,
                        path_key="buy_path")


def _settled_cost(tries=4, pause=0.25) -> int:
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
    conf_gift()
    for _ in range(2):
        try:
            left = _settled_cost()
        except RuntimeError:
            break
        if left < funds:
            return left
        time.sleep(0.5)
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
              raise_cost=None):
    """One buying trip on the shop screen for the crafts still owed, in
    their order. A gift of the plan the shelf sells outright is bought,
    once the cost also covers the fuel of the crafts ranked before it.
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
            logging.info("Custom market: %d cost, the fuel still owed comes "
                         "to about %d; selling up to %d tier 1 gift(s) no "
                         "craft uses.", funds, target, spare)
            raise_cost(target, spare)
            have[1] = int(have.get(1, 0) or 0) - spare
    got, dud, fails, refreshes, dry, blind = [], [], 0, 0, 0, 0
    late_sale = raise_cost is not None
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
            funds = _settled_cost()
        except RuntimeError:
            return short, got
        shelf = update_shelf()
        shown = get_shop(shelf)
        on_sale = {t: [pos for pos in found if not _near(pos, dud)]
                   for t, found in shown.items()}
        blind = 0 if any(shown.values()) else blind + 1
        named = _shelf_gifts(shelf, owed)
        pos = tier = name = None
        for i, gift in enumerate(owed):
            spot = named.get(gift)
            if spot is None or _near(spot, dud):
                continue
            ahead = _fuel_cost(plan_fuel(have, tiers[:i])[1])
            price = _SHELF_PRICE.get(tier_of[gift], _SHELF_PRICE[4])
            if funds - kept(gift) - ahead >= price + _PRICE_MARGIN:
                pos, name = spot, gift
                break
        if name is not None:
            left = _buy_shelf_gift(pos, funds, tsize=(90, 90))
            if left is None:
                dud.append(pos)
                fails += 1
                logging.info("Custom market: '%s' on the shelf would not "
                             "sell.", name)
            else:
                got.append(name)
                dry = 0
                logging.info("Custom market: bought '%s' off the shelf "
                             "(%d cost left).", name, left)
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
                logging.info("Custom market: a tier %d on the shelf would "
                             "not sell.", tier)
            else:
                have[tier] = int(have.get(tier, 0) or 0) + 1
                dry = 0
                logging.info("Custom market: bought a tier %d %s (%d cost "
                             "left).", tier, why, left)
            continue
        # Nothing on this shelf for the craft: another shelf, when one is
        # free or the cost may be spent on it.
        deficit = short[1]
        fee = _refresh_fee()
        need = 3 if deficit.get(3) else min(t for t, n in deficit.items() if n)
        if fee and not pays:
            logging.info("Custom market: '%s' is short %s; no cost is spent "
                         "on refreshes for it on this floor.", short[0], deficit)
            return short, got
        if blind >= _BLIND_SHELVES_CAP:
            logging.warning("Custom market: %d shelves in a row show no gift "
                            "at all; the shelf is not being read, no more "
                            "refreshes this trip.", blind)
            return short, got
        if dry >= _DRY_SHELVES_CAP or refreshes >= _MARKET_REFRESH_CAP:
            logging.warning("Custom market: nothing for '%s' on %d shelves in "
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
                logging.info("Custom market: '%s' is short %s with %d cost "
                             "left (%d kept back); selling up to %d tier 1 "
                             "gift(s) no craft uses first.", short[0], deficit,
                             funds, kept(short[0]), spare)
                raise_cost(kept(short[0]) + _fuel_cost(deficit) + _search_fee()
                           + _PRICE_MARGIN, spare)
                have[1] = int(have.get(1, 0) or 0) - spare
                continue
            logging.info("Custom market: '%s' is short %s with %d cost left "
                         "(%d kept back); no more fuel.", short[0], deficit,
                         funds, kept(short[0]))
            return short, got
        refreshes += 1
        dry += 1
        dud = []
        logging.info("Custom market: nothing for '%s' on the shelf (short "
                     "%s); refresh %d%s.", short[0], deficit, refreshes,
                     " for %d cost" % fee if fee else ", free")
        _refresh_shelf()
        time.sleep(0.2)


def _unseen_kept(seen) -> list:
    """Gifts the gift search took for this run that the floor's plan keeps
    out of the fuel pool and the owned shelf scan did not find. With one
    unseen the scan cannot tell it from fuel."""
    if p.RUN_SCRIPT != "hollow":
        return []
    held = getattr(p, "RUN_HELD", None) or ()
    kept = (getattr(p, "MARKET_GIFTS", None) or {}).get("keep_fuse") or []
    return [n for n in kept if n in held and "kept:" + n not in seen]


def _report_unseen(names):
    """Once per run: the Detection check advisory and a match report for
    the gifts the owned shelf scan did not recognise."""
    try:
        from .bot import _diag_once
        from .market_catalog import load_market_catalog
        cat = load_market_catalog()
        _diag_once("kept_unseen",
                   advise="%s was not recognised on the owned gifts shelf, so "
                          "nothing was fused: it could have gone as fusion "
                          "fuel." % ", ".join(names),
                   extra=[(n, (cat.get(n) or {}).get("path"), REG["fuse_shelf"])
                          for n in names],
                   region=REG["fuse_shelf"], gate=_MARKET_CONF,
                   note="protected gift not found on the owned shelf")
    except Exception as exc:
        logging.debug("Custom market: unseen gift report failed: %s", exc)


def _fuse_session(names, done_fuse, buy_allowed=True, sequential=False,
                  must=(), **trip):
    """One open fuse menu for every pending target: the keyword with the
    most targets first (the plan's own first target ahead of all), each
    target crafted in turn, a tier 3 made from spare tier 2s first when
    that is what the pool allows, the fuel bought on the shop screen only
    when the target cannot be crafted from the pool as it is (again later
    in the visit, unless the last trip stopped short at this target or one
    before it), and every craft confirmed on the owned shelf without
    leaving the menu. The tab's order is `sequential` (a short target
    holds the later ones for the next shop). With `must`, those targets go
    first in their own order (the keyword switched as needed); the rest
    follow, fuel bought for them as well. `trip` is the buying trip's own
    options (_buy_fuel: keep, paid_for, stock, raise_cost)."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    pending, tier_of, kw_of = [], {}, {}
    for name in names:
        if name in done_fuse or name in pending:
            continue
        entry = cat.get(name) or {}
        tier = int(entry.get("tier") or 0)
        checks = _keyword_checks(entry.get("keyword"))
        if tier not in fusion_ranges or checks is None or not entry.get("sell_path"):
            logging.info("Custom market: '%s' not fuseable (tier %s, keyword %s, "
                         "owned template %s) - skipping.", name, tier,
                         entry.get("keyword"), bool(entry.get("sell_path")))
            continue
        pending.append(name)
        tier_of[name] = tier
        kw_of[name] = entry.get("keyword")
    if not pending:
        return
    must_names = [n for n in (must or ()) if n in pending]
    rest = [n for n in pending if n not in must_names]
    groups = {}
    for name in rest:
        groups.setdefault(kw_of[name], []).append(name)
    first = kw_of[rest[0]] if rest else None
    order = sorted(groups, key=lambda k: (k != first, -len(groups[k]),
                                          rest.index(groups[k][0])))
    sequence = must_names + [n for kw in order for n in groups[kw]]
    logging.info("Custom market: fuse session for %s (must %s; keywords %s).",
                 ", ".join(sequence), ", ".join(must_names) or "none",
                 ", ".join(dict.fromkeys(kw_of[n] for n in sequence)))
    if not _open_fuse_menu():
        logging.warning("Custom market: the fuse menu did not open.")
        return
    # `stuck`: where in the sequence the last buying trip stopped short.
    current, trips, stuck = None, 0, len(sequence)
    bought, rescans, landed = [], 0, False
    p.CUSTOM_FUSE_ACTIVE = True
    short_tier, skipped = 5, []
    try:
        for name in sequence:
            if name in done_fuse:
                continue
            kw = kw_of[name]
            tier = tier_of[name]
            if tier >= short_tier and name not in bought:
                # The pool that could not craft one tier 4 cannot craft
                # another; no point switching keywords to find that out.
                skipped.append(name)
                continue
            checks = _keyword_checks(kw)
            for attempt in range(_CUSTOM_FUSE_CAP):
                if current != kw or now.button("keywordSel"):
                    if not _select_fuse_keyword(checks):
                        logging.warning("Custom market: keyword %s would not "
                                        "select; giving up this visit.", kw)
                        return
                    current = kw
                if _shelf_has_catalog(name):
                    done_fuse.add(name)
                    logging.info("Custom market: %s '%s'.",
                                 "bought" if name in bought else "crafted", name)
                    break
                if landed:
                    # The fusion gave another gift: the keyword's other
                    # target, as likely as this one while both are owed.
                    landed = False
                    for other in sequence:
                        if (other != name and other not in done_fuse
                                and kw_of[other] == kw
                                and _shelf_has_catalog(other)):
                            done_fuse.add(other)
                            logging.info("Custom market: the craft landed "
                                         "on '%s'.", other)
                try:
                    coords, coords_agg, _have = get_inventory()
                except gui.PauseException:
                    raise
                except Exception as exc:
                    logging.warning("Custom market: '%s' inventory scan "
                                    "failed: %s", name, exc)
                    break
                # SAIKAI: if the Spiderweb the run searched for was not
                # located (and so not blacked out of the fuel pool), stop
                # rather than risk burning it.
                if (p.RUN_SCRIPT == "saikai_ryoshu" and "spiderwebego" not in _have
                        and "Spiderweb Entangled in Red"
                        in (getattr(p, "GIFT_SEARCH", None) or [])):
                    logging.warning("SAIKAI: Spiderweb NOT found in fuse "
                                    "inventory - skipping fusion so it can "
                                    "never be used as fuel (check the "
                                    "template if this keeps firing).")
                    return
                unseen = _unseen_kept(_have)
                if unseen and not rescans:
                    rescans += 1
                    time.sleep(0.5)
                    continue                # one more look before giving up
                if unseen:
                    logging.warning("HOLLOW: %s not recognised on the owned "
                                    "shelf; nothing is fused this visit, so "
                                    "it cannot go as fuel.", ", ".join(unseen))
                    _report_unseen(unseen)
                    return
                pool = coords if p.EXTREME else coords_agg
                if not pool:
                    logging.warning("Custom market: the owned shelf was not "
                                    "scanned (Skip EGO check is on); nothing "
                                    "can be crafted this visit.")
                    return
                counts = {t: len(v) for t, v in pool.items()}
                owed = [n for n in sequence if n not in done_fuse]
                _crafts, deficit = plan_fuel(counts, [tier_of[n] for n in owed])
                _combo, now_missing = decide_fusion(tier, pool)
                if (now_missing and any(deficit.values()) and buy_allowed
                        and trips < _FUEL_TRIPS_CAP
                        and sequence.index(name) < stuck):
                    logging.info("Custom market: pool %s is short %s for "
                                 "%d target(s); buying fuel.", counts,
                                 deficit, len(owed))
                    close_panel()
                    trips += 1
                    short, got = _buy_fuel(counts, owed, tier_of, **trip)
                    bought += got
                    # A trip that stopped short has spent what the cost and
                    # the floor allow on that craft and the ones after it.
                    stuck = sequence.index(short[0]) if short else len(sequence)
                    if not _reopen_fuse_menu():
                        logging.warning("Custom market: the fuse menu did "
                                        "not reopen after buying.")
                        return
                    current = None
                    continue
                if _tier3_first(tier, pool, now_missing):
                    logging.info("Custom market: a tier 3 from spare "
                                 "tier 2s first.")
                    if actual_fuse(3, pool) is None:
                        continue           # rescan, then the target
                missing = actual_fuse(tier, pool)
                if missing:
                    logging.info("Custom market: cannot craft '%s' yet "
                                 "(short %s).", name, missing)
                    if sequential:
                        logging.info("Custom market: the later targets "
                                     "wait for it; next shop.")
                        return
                    short_tier = min(short_tier, tier)
                    break
                landed = True       # the next pass confirms it on the shelf
            else:
                if _shelf_has_catalog(name):
                    done_fuse.add(name)
                    logging.info("Custom market: crafted '%s'.", name)
                else:
                    logging.info("Custom market: '%s' fuse hit the attempt "
                                 "cap.", name)
        if skipped:
            logging.info("Custom market: no fuel for a tier %d; %s left for "
                         "the next shop.", short_tier, ", ".join(skipped))
    finally:
        p.CUSTOM_FUSE_ACTIVE = False
        close_panel()


def _hollow_plan():
    """The Hollow run's market plan for this floor, from its market tags
    (the sheet's plan as the preset writes it, or what the user made of
    it; the sheet's plan again when every plan tag is cleared), or None
    outside a Hollow run."""
    if p.RUN_SCRIPT != "hollow":
        return None
    from .hollow import market_plan
    tags = getattr(p, "MARKET_GIFTS", None)
    if not (isinstance(tags, dict)
            and any(tags.get(m) for m in ("keep_fuse", "fuse", "enhance2"))):
        tags = None
    plan = market_plan(crafted=getattr(p, "CUSTOM_FUSE_DONE", None) or set(),
                       tags=tags)
    logging.info("HOLLOW: floor %d market plan: must get %s; then %s; keep %s; "
                 "uptie %s.", int(getattr(p, "LVL", 1) or 1),
                 ", ".join(n for n in plan["must"] if n in plan["fuse"]) or "nothing more",
                 ", ".join(n for n in plan["fuse"] if n not in plan["must"]) or "nothing",
                 ", ".join(plan["protected"]),
                 ", ".join(plan["enhance2"]) or "none yet")
    return plan


def _scripted_order(names):
    """A scripted run's preferred order for the market plan's names."""
    names = list(names or [])
    if p.RUN_SCRIPT != "hollow" or not names:
        return names
    from .hollow import market_order
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    ordered = market_order(names, lambda n: (cat.get(n) or {}).get("keyword"))
    if ordered != names:
        logging.info("HOLLOW: market order %s.", ", ".join(ordered))
    return ordered


def _plan_kept(plan) -> list:
    """What a floor plan keeps out of the fuel pool and the sell pass: its
    protected gifts, and its fuse targets and uptie gifts, which are never
    spent once owned."""
    return list(dict.fromkeys(
        list(plan.get("protected") or [])
        + list(plan.get("targets") or plan.get("fuse") or [])
        + list(plan.get("enhance1") or []) + list(plan.get("enhance2") or [])))


def _upties_wait(plan, done_fuse) -> bool:
    """A scripted run upties only once every gift of its plan is crafted,
    or from floor 4 whatever is still missing."""
    if not plan:
        return False
    from .hollow import enhance_ready
    return not enhance_ready(done_fuse, targets=plan.get("targets"))


def _held_back(targets):
    """Upties a scripted run keeps for a later floor are left out for now."""
    if p.RUN_SCRIPT != "hollow":
        return targets
    from .hollow import enhance_allowed
    kept = [n for n, _lv in targets if not enhance_allowed(n)]
    if kept:
        logging.info("HOLLOW: not uptying %s before the floor 3 shop.",
                     ", ".join(kept))
    return [(n, lv) for n, lv in targets if enhance_allowed(n)]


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


def _plan_sale(plan, gifts, tiers=(2, 1, 3, 4), limit=None) -> bool:
    """A sell pass for a floor plan: what the plan keeps (and the tab's
    Keep sell tags) stays, the rest is sold as sell() has it. True when
    the cost got to the target."""
    tags = p.MARKET_GIFTS
    saved = tags.get("keep_sell")
    tags["keep_sell"] = list(dict.fromkeys(_plan_kept(plan) + list(saved or [])))
    p.CUSTOM_SELL_ACTIVE = True
    try:
        if tuple(tiers) == (2, 1, 3, 4) and limit is None:
            return bool(sell(gifts))
        return bool(sell(gifts, tiers=tiers, limit=limit))
    except gui.PauseException:
        raise
    except Exception as exc:
        logging.warning("HOLLOW: the sell pass errored: %s", exc)
        try:
            close_panel()
        except Exception:
            pass
        return False
    finally:
        p.CUSTOM_SELL_ACTIVE = False
        if saved is None:
            tags.pop("keep_sell", None)
        else:
            tags["keep_sell"] = saved


def _hollow_sell(plan, done_fuse, targets):
    """The floor 4 shop on: gifts are sold until the cost covers the upties
    still owed. With every gift of the plan crafted, whatever the plan
    does not protect (nor the tab's Keep sell tags); before that only
    tier 1 gifts, which no craft uses, for the upties of the gifts
    already crafted."""
    if not plan or not targets:
        return
    from .hollow import sell_ready, SELL_FROM_FLOOR
    if int(getattr(p, "LVL", 1) or 1) < SELL_FROM_FLOOR:
        return
    everything = sell_ready(done_fuse, targets=plan.get("targets"))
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


def _enhance_dialog(levels) -> int:
    """With a gift chosen in the enhance menu: open its dialog, take ++
    when two levels are owed (or + when ++ is greyed) and confirm when the
    cost allows. One owed level clicks + itself, so a remembered ++ is
    never bought by accident; a gift already at + offers only ++, which is
    then its one level. Returns the levels bought: 2, 1 or 0."""
    opened = wait_while_condition(lambda: not now.button("Confirm.2"),
                                  lambda: gui.press("space"), timer=1.5)
    if not opened:
        return 0
    time.sleep(0.3)
    want = 2 if int(levels) >= 2 else 1
    if want == 2:
        win_click(1546, 766, tsize=(40, 16))
        time.sleep(0.3)
        if not (_tier_glyph_chosen(True) and _confirm_lit()):
            logging.info("Custom market: ++ is greyed; one level then.")
            want = 1
    if want == 1:
        for _ in range(2):
            win_click(1361, 766, tsize=(40, 16))
            time.sleep(0.3)
            if _tier_glyph_chosen(False) or not _tier_glyph_available(False):
                break
        if not _tier_glyph_chosen(False) and not _tier_glyph_available(False):
            win_click(1546, 766, tsize=(40, 16))
            time.sleep(0.3)
            if _tier_glyph_chosen(True):
                logging.info("Custom market: + is not offered; ++ is the one "
                             "level left.")
    chosen = _tier_glyph_chosen(want == 2) or (want == 1 and _tier_glyph_chosen(True))
    if not (chosen and _confirm_lit()):
        logging.info("Custom market: the uptie is greyed (cost); cancelling.")
        win_click(733, 876, tsize=(80, 20))
        wait_while_condition(lambda: not now.button("power"),
                             lambda: gui.press("esc"), interval=0.4, timer=2)
        return 0
    win_click(1183, 876, tsize=(80, 20))
    back = wait_while_condition(lambda: not now.button("power"),
                                lambda: gui.press("space") if now.button("Confirm.2") else None,
                                interval=0.3, timer=3)
    return want if back else 0


def _enhance_catalog(targets):
    """Uptie each (name, levels) catalog gift on the enhance shelf, `levels`
    times PER ATTEMPT (tracked in p.CUSTOM_ENHANCE_DONE, so later shop floors
    only apply what is still owed). Two owed levels go through one ++
    dialog; the dialog's greyed buttons decide what the cost allows."""
    from .market_catalog import load_market_catalog
    cat = load_market_catalog()
    done = getattr(p, "CUSTOM_ENHANCE_DONE", None)
    if done is None:
        done = p.CUSTOM_ENHANCE_DONE = {}
    if not any(int(lv) - int(done.get(n, 0)) > 0 for n, lv in targets):
        return
    ClickAction((250, 581), ver="power").execute(click)
    try:
        for name, levels in targets:
            owed = int(levels) - int(done.get(name, 0))
            if owed <= 0:
                continue
            entry = cat.get(name) or {}
            if not entry.get("sell_path"):
                # No egogifts owned-shelf template: cannot locate it to uptie.
                logging.info("Custom market: '%s' has no owned template - cannot enhance.", name)
                continue
            for _ in range(2):
                pos = _shelf_has_catalog(name)
                if not pos:
                    logging.info("Custom market: '%s' not on the enhance shelf.", name)
                    break
                win_click(pos)
                got = _enhance_dialog(owed)
                if not got:
                    logging.info("Custom market: '%s' uptie did not go through - "
                                 "will retry at the next shop.", name)
                    break
                done[name] = int(done.get(name, 0)) + got
                owed -= got
                logging.info("Custom market: uptied '%s' by %d (level %d of %d).",
                             name, got, done[name], int(levels))
                time.sleep(0.2)
                if owed <= 0:
                    break
    finally:
        close_panel()


def _hollow_first_uptie():
    """The Hollow floor 1 shop begins with Torn Bandolier uptied to ++,
    before the heal and the plan touch the cost. Once per run."""
    from .hollow import FIRST_UPTIE
    if getattr(p, "HOLLOW_FIRST_UPTIE_DONE", False):
        return
    p.HOLLOW_FIRST_UPTIE_DONE = True
    name, levels = FIRST_UPTIE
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
        _enhance_catalog([(name, levels)])
    except gui.PauseException:
        raise
    except Exception as exc:
        logging.warning("HOLLOW: the %s uptie errored: %s", name, exc)


def custom_market():
    """Market behaviour when Default market workflow is OFF: buy only the
    tagged 'buy' gifts (with the configured reroll), fuse the 'fuse'-tagged
    targets (buying deficit fuel when Buy EGO fuel is on), then uptie the
    'enhance once'/'enhance twice' targets. Leaves at once when nothing is
    tagged. Runs once per shop visit; shop() performs the final leave()."""
    # Once per visit: the floor-1 block and the market block can both fire on
    # floor 1 when Skip is off, which would double the buy/reroll/enhance.
    if getattr(p, "CUSTOM_MARKET_DONE", False):
        return
    p.CUSTOM_MARKET_DONE = True
    if not isinstance(p.MARKET_GIFTS, dict):
        p.MARKET_GIFTS = {}
    gifts = p.MARKET_GIFTS
    plan = _hollow_plan()
    buy_names = _scripted_order(gifts.get("buy"))
    must = []
    if plan:
        fuse_names = list(plan["fuse"])
        enh1, enh2 = list(plan.get("enhance1") or []), list(plan["enhance2"])
        must = list(plan.get("must") or [])
    else:
        fuse_names = _scripted_order(gifts.get("fuse"))
        enh1 = _scripted_order(gifts.get("enhance1"))
        enh2 = _scripted_order(gifts.get("enhance2"))
    if not (buy_names or fuse_names or enh1 or enh2):
        logging.info("Custom market: nothing configured - leaving shop.")
        return

    done_fuse = getattr(p, "CUSTOM_FUSE_DONE", None)
    if done_fuse is None:
        done_fuse = p.CUSTOM_FUSE_DONE = set()
    done_enh = getattr(p, "CUSTOM_ENHANCE_DONE", None) or {}

    # Cost the still-owed upties of the owned gifts need; the fuel buy
    # leaves it untouched.
    _enh_targets = _held_back([(n, 1) for n in enh1] + [(n, 2) for n in enh2])
    enh_reserve = 0
    if _enh_targets and not getattr(p, "SKIP_EGO_ENHANCING", False):
        if plan:
            # Kept back even while the upties wait for the last crafts:
            # the floor 3 shop spent what Clear Mirror's ++ needed at the
            # floor 4 one on the gifts ranked after it.
            enh_reserve = _ranked_reserve(plan, _enh_targets, done_enh, done_fuse)
            if any(enh_reserve.values()):
                logging.info("HOLLOW: cost kept back while buying fuel: %s.",
                             ", ".join("%s %d" % kv for kv in enh_reserve.items()))
        else:
            enh_reserve = _uptie_reserve(
                _enh_targets, done_enh,
                [n for n in fuse_names if n not in done_fuse])
            if enh_reserve:
                logging.info("Custom market: reserving %d cost for the "
                             "configured upties.", enh_reserve)
    buy_allowed = (not getattr(p, "SKIP_EGO_BUYING", False)
                   and (bool(plan) or getattr(p, "BUY_EGO_FUEL", False)))
    # A floor plan spends cost on shelf refreshes by its own floor rule,
    # sells tier 1 gifts when that cost is short, and stocks tier 3s down
    # to the cost of its upties once every craft is covered.
    trip = {"keep": enh_reserve}
    if plan:
        from .hollow import paid_refreshes
        trip.update(paid_for=paid_refreshes,
                    stock=_uptie_reserve(_enh_targets, done_enh),
                    raise_cost=lambda target, limit: _plan_sale(
                        plan, {"fuel": target}, tiers=(1,), limit=limit))

    # Step 1: the tagged buys, refreshing per the tab's count / until-cost
    # toggle. Fuel is not bought here: the fuse session plans it from what
    # is really owned.
    if buy_names and not getattr(p, "SKIP_EGO_BUYING", False):
        do_skill_replace()
        _buy_configured(buy_names)
        if getattr(p, "MARKET_REFRESH_UNTIL_COST", False):
            loops = 0
            while balance() >= 200 and loops < _MARKET_REFRESH_CAP:
                loops += 1
                _refresh_shelf()
                time.sleep(0.1)
                do_skill_replace()
                _buy_configured(buy_names)
        else:
            for _ in range(int(getattr(p, "MARKET_REFRESH_COUNT", 0) or 0)):
                if balance() < 200:
                    break
                _refresh_shelf()
                time.sleep(0.1)
                do_skill_replace()
                _buy_configured(buy_names)

    # Protect the fuse targets (once crafted) and the enhance targets from being
    # spent as fusion fuel: inventory_check blacks out keep_fuse gifts, so extend
    # it for the duration and restore it after.
    protect = list(dict.fromkeys(list(fuse_names) + list(enh1) + list(enh2)))
    saved_keep = gifts.get("keep_fuse")
    if plan:
        # The Hollow plan says what the fuel pool may not touch on this
        # floor (the tab's own keep list is set aside for the visit); its
        # own targets and uptie gifts are kept whatever the tags say.
        protect = _plan_kept(plan)
        gifts["keep_fuse"] = list(protect)
    elif protect:
        gifts["keep_fuse"] = list(dict.fromkeys((saved_keep or []) + protect))
    try:
        # Steps 2-3: one fuse session for every pending target.
        if fuse_names and not getattr(p, "SKIP_EGO_FUSION", False):
            try:
                _fuse_session(fuse_names, done_fuse, buy_allowed=buy_allowed,
                              sequential=plan is None, must=must, **trip)
            except gui.PauseException:
                raise
            except Exception as exc:
                logging.warning("Custom market: fuse session errored: %s", exc)
                try:
                    close_panel()
                except Exception:
                    pass

        # Step 4: uptie the enhance targets (once = 1 level, twice = 2 levels).
        targets = _enh_targets
        if targets and _upties_wait(plan, done_fuse):
            logging.info("HOLLOW: upties wait until every gift of the plan is "
                         "crafted (floor 4 at the latest).")
            targets = []
        if targets and not getattr(p, "SKIP_EGO_ENHANCING", False):
            _hollow_sell(plan, done_fuse, targets)
            try:
                _enhance_catalog(targets)
            except gui.PauseException:
                raise
            except Exception as exc:
                logging.warning("Custom market: enhance errored: %s", exc)
                try:
                    close_panel()
                except Exception:
                    pass
    finally:
        if protect:
            if saved_keep is None:
                gifts.pop("keep_fuse", None)
            else:
                gifts["keep_fuse"] = saved_keep


# Floor Packs/Market: the run-wide values a floor can replace for its own
# shop visit, and the step keys as the page stores them.
FLOOR_SHOP_FIELDS = ("MARKET_GIFTS", "SKIP_RESTSHOP", "SKIP_EGO_CHECK",
                     "SKIP_EGO_FUSION", "SKIP_EGO_ENHANCING",
                     "SKIP_EGO_BUYING", "SKIP_SINNER_HEALING")
_FLOOR_STEPS = {
    "skip_restshop": ("SKIP_RESTSHOP", "rest shop"),
    "skip_ego_check": ("SKIP_EGO_CHECK", "gift check"),
    "skip_ego_fusion": ("SKIP_EGO_FUSION", "fusion"),
    "skip_ego_enhancing": ("SKIP_EGO_ENHANCING", "upties"),
    "skip_ego_buying": ("SKIP_EGO_BUYING", "buying"),
    "skip_sinner_healing": ("SKIP_SINNER_HEALING", "healing"),
}


def snapshot_runwide():
    """Keep the run-wide shop values for apply_floor_config to restore."""
    p.SHOP_RUNWIDE = {name: getattr(p, name) for name in FLOOR_SHOP_FIELDS}
    p.FLOOR_CONFIG_LOGGED = None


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
    p.MARKET_CONFIGURED_DONE = False
    p.CUSTOM_MARKET_DONE = False
    p.SHELF_REFRESHES = 0
    p.RUN_SHOP_VISITS = int(getattr(p, "RUN_SHOP_VISITS", 0) or 0) + 1
    logging.info("shop: entry (%s, run shop-count now %d)",
                 p.SUPER, p.RUN_SHOP_VISITS)
    # Skill replacement follows the MD-tab config for every run type
    # (SAIKAI included): nothing is bought unless the user configured it.
    do_skill_replace()

    if now.button("Confirm"):
        if not input_with_fallback(
            "space", 
            lambda: now_click.button("Confirm"),
            lambda: wait_while_condition(
                lambda: now.button("Confirm"),
                timer=2
            )
        ): return False

    # HOLLOW upties its starter gift first on floor 1, heals its own way
    # (one sinner on floor 1, Faust on floors 4 and 5) and then shops from
    # its own floor plan.
    if p.RUN_SCRIPT == "hollow":
        from .hollow import shop_visit
        if p.LVL == 1:
            _hollow_first_uptie()
        shop_visit()
    # Revive/heal on any difficulty - a dead sinner costs every later battle.
    elif p.DEAD > 0:
        # SAIKAI runs solo Ryoshu and depends on the other six being down;
        # both revive and heal are banned.
        if p.RUN_SCRIPT == "saikai_ryoshu":
            logging.info("SAIKAI: %d sinner(s) down - skipping revive AND heal "
                         "(both banned for this run).", p.DEAD)
        else:
            revive_idiots()
            heal_all()

    # High-floor extra heals: skip for SAIKAI for the same reason.
    if p.LVL > 11 and p.RUN_SCRIPT != "saikai_ryoshu":
        for _ in range(min(p.LVL - 11, 3)):
            heal_all()

    if p.EXTREME:
        for _ in range(1 + int(p.SUPER == "supershop")):
            buy_skill3()

    if p.LVL == 1 and p.RUN_SCRIPT == "hollow":
        # No midway probe: the floor comes from the pack screen, and the
        # plan opens the menus it needs itself.
        try:
            custom_market()
        except RuntimeError:
            handle_fuckup()
    elif p.LVL == 1:
        ClickAction((250, 581), ver="power").execute(click)
        if not loc_shop.button("+", "fuse_shelf", conf=0.95):
            # genuinely on the first floor
            try:
                if not getattr(p, "DEFAULT_MARKET_WORKFLOW", True):
                    close_panel()
                    custom_market()
                else:
                    enhance(p.GIFTS[0]["uptie1"], floor1=True)
                    buy_loop({3: 2}, floor1=True)
            except RuntimeError:
                handle_fuckup()
        else:
            # bot was started midway; not the first floor
            p.LVL = 2
            close_panel()
    # Range includes the boss-prep floor (F5 Normal, F16 Extreme). Using `>`
    # excluded those, so SKIP=on would waste the last gear-up chance.
    if 5 + p.EXTREME*11 >= p.LVL > 1 or not p.SKIP:
        if not getattr(p, "DEFAULT_MARKET_WORKFLOW", True):
            custom_market()
        else:
            buy_some(rerolls=0, priority=True)
            fuse_loop()
    
    if p.EXTREME:
        _refresh_shelf()
        time.sleep(0.1)
        for _ in range(1 + int(p.SUPER == "supershop")):
            buy_skill3()

    # End-of-run gift inventory: scan at the run's LAST shop floor (5, 16 on
    # Extreme), once per attempt.
    _last_shop = 5 + p.EXTREME * 11
    if p.LVL == _last_shop and not getattr(p, "RUN_GIFTS_SCANNED", False):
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