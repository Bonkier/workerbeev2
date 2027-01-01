from .utils.utils import *
from .event import event
from .hollow import hollow_run
from .utils import game_window, params as p, reopen
from . import saikai, team_names
from functools import lru_cache
from itertools import product


exit_if = ["loading", "Move", "EGObin", "encounterreward", "victory", "defeat", "PackChoice"]

sins = { # bgr values
    "wrath"   : (  0,   0, 254),
    "gloom"   : (239, 197,  26),
    "sloth"   : ( 49, 205, 251),
    "lust"    : (  0, 108, 254),
    "pride"   : (213,  75,   1),
    "gluttony": (  1, 228, 146),
    "envy"    : (222,   1, 150),
}

# HARD MD
comps = [0.71, 0.77, 0.89, 1]
low = {"struggle": (0, 199, 252), "hopeless": (2, 245, 214)}
ego = ["zayin", "teth", "he", "waw"]
best1 = ["FluidSac"]
best2 = [
    "DimensionShredder", "Sunshower", "MagicBullet", "Holiday", "EffervescentCorrosion", "EbonyStem", "Binds", "YaSunyataTadRupam", 
    "GardenofThorns", "AEDD", "Lantern", "CavernousWailing", "Capote", "Pursuance", "Regret", "RimeShank", "WishingCairn", 
    "ElectricScreaming", "4thMatchFlame", "RedEyesOpen", "ArdorBlossomStar", "BlindObsession", "FluidSac", "HexNail"
]

def get_lowskill():
    image = screenshot(region=(0, 820, 1920, 100))
    boxes = []
    for name in low.keys():
        target_color = low[name]
        mask = create_mask(image, target_color, 20)
        for comp in comps:
            boxes += LocateGray.locate_all(PTH[name], image=mask, region=(0, 820, 1920, 100), threshold=20, comp=comp, conf=0.8)
    coords_x = []
    for box in boxes:
        x, y = gui.center(box)
        if y > 870:
            x += int(0.061*x - 93)
        else:
            x += int(0.206*x - 224)
        if any(abs(x - px) <= 20 for px in coords_x): continue
        coords_x.append(int(x))
    return sorted(coords_x)

def ego_click(best_ego):
    gui.mouseDown()
    time.sleep(1.5)
    gui.mouseUp()
    image_all = screenshot(region=(0, 200, 1920, 50))
    _, image_best = cv2.threshold(cv2.cvtColor(screenshot(region=(0, 495, 1920, 50)), cv2.COLOR_BGR2GRAY), 100, 255, cv2.THRESH_TOZERO)
    for i, h_comp in product(best_ego, [0.95, 0.98, 1, 1.02, 1.05]):
        box = LocateGray.locate(PTH[i], image=image_best, region=(0, 495, 1920, 50), method=1, h_comp=h_comp, conf=0.6)
        if box:
            res = gui.center(box)
            win_click(res)
            win_click(res)
            break
    else:
        for i in ego:
            res = LocateRGB.locate(PTH[i], image=image_all, region=(0, 200, 1920, 50), method=1, conf=0.8)
            if res:
                c0, c1 = gui.center(res)
                win_click(c0, int(c1 + 200))
                win_click(c0, int(c1 + 200))
                break
        else:
            win_click(1850, 1000)
    if not loc.button("winrate", wait=2):
        win_click(1888, 901)
    time.sleep(0.2)


def check_selection(button="winrate_on", st_clicks=3):
    gui.press("p", st_clicks, 0.5)
    time.sleep(0.5)
    wait_while_condition(lambda: not loc.button(button, "winrate", wait=0.5, method=cv2.TM_SQDIFF_NORMED), lambda: gui.press("p"))

def select_ego():
    loc.button("winrate_on", "winrate", wait=1, method=cv2.TM_SQDIFF_NORMED)
    coords_x = get_lowskill()
    if not coords_x: return

    # try zayin
    for x in coords_x:
        win_moveTo(x, 990)
        ego_click(best1)
    check_selection()
    coords_x = get_lowskill()
    if len(coords_x) < 3:
        for x in coords_x: win_click(x, 990)
        return

    for x in coords_x: # fall back to something more deadly
        win_click(x, 990, clicks=2)
        time.sleep(0.1)
        ego_click(best2)
    check_selection()
    coords_x = get_lowskill()
    if len(coords_x) < 3:
        for x in coords_x: win_click(x, 990)
        return

    # last resort: go for damage
    check_selection("damage_on", st_clicks=1)
    coords_x = get_lowskill()
    for x in coords_x: win_click(x, 990)


def is_ego():
    threshold=60
    background = screenshot(region=REG["ego_usage"])
    for color in sins.values():
        color = np.array(color).astype(int)
        lower_bound = np.clip(color - threshold, 0, 255)
        upper_bound = np.clip(color + threshold, 0, 255)
        mask = cv2.inRange(background, lower_bound, upper_bound)
        if now.button("ego_usage", image=mask, conf=0.8):
            return background
    return None


def find_skill3(background, known_rgb, threshold=40, min_pixels=10, max_pixels=100, sin="envy"):
    median_rgb = np.median(background, axis=(0, 1)).astype(int)
    blended_rgb = (median_rgb * 0.45 + np.array(known_rgb) * 0.55).astype(int)

    comp = p.WINDOW[2] / 1920

    lower_bound = np.clip(blended_rgb - threshold, 0, 255)
    upper_bound = np.clip(blended_rgb + threshold, 0, 255)
    mask = cv2.inRange(background, lower_bound, upper_bound)

    # collect directly-connected clusters
    num_labels, _, stats, centroids = cv2.connectedComponentsWithStats(mask)

    cluster_centers = []

    # pixel checks (clusters can be disconnected)
    for i in range(1, num_labels):
        area = stats[i, cv2.CC_STAT_AREA]
        center = centroids[i]
        
        if min_pixels*comp <= area <= max_pixels*comp:
            x = int(center[0])
            x1, x2 = round(max(0, x-25*comp)), round(min(background.shape[1], x+25*comp))
            y1, y2 = 0, round(10*comp)
            
            region_mask = mask[y1:y2, x1:x2]
            similar_pixels = np.count_nonzero(region_mask)

            if 150*comp >= similar_pixels >= 20*comp:
                cluster_centers.append(center)

    # merge neighbouring clusters
    merged = []
    while cluster_centers:
        current = cluster_centers.pop()
        group = [c for c in cluster_centers if np.linalg.norm(current - c) <= 50*comp]
        cluster_centers = [c for c in cluster_centers if np.linalg.norm(current - c) > 50*comp]
        merged.append(np.mean([current] + group, axis=0))
    
    # filter by color patterns
    filtered = []
    while merged:
        center = merged.pop()
        x = int(center[0])
        x1, x2 = round(max(0, x-30*comp)), round(min(background.shape[1], x+30*comp))
        y1, y2 = 0, round(min(mask.shape[0], 10*comp))

        region_mask = mask[y1:y2, x1:x2]
        pattern = np.zeros((y2-y1, x2-x1), dtype=np.uint8)
        pattern = np.maximum(pattern, region_mask)
        try:
            if pattern.shape[1] < 33*comp : raise gui.ImageNotFoundException
            LocateGray.try_locate(PTH[str(sin)], pattern, region=(0, 0, pattern.shape[1], round(10*comp)), conf=0.74, method=cv2.TM_CCORR_NORMED)
            filtered.append(int(center[0]*1920/p.WINDOW[2]))
        except gui.ImageNotFoundException:
            continue

    return filtered

@lru_cache(maxsize=None)
def _name_pictures(kind):
    return {name: cv2.imread(PTH[f"{team_names.key(name)}_{kind}"], cv2.IMREAD_GRAYSCALE)
            for name in team_names.NAMES}


def _says(name, kind, region):
    """Whether this part of the screen says `name` and nothing that fits its
    place better: SHI is found in SLASH too, and N Corp. looks like H Corp."""
    strip = cv2.cvtColor(screenshot(region=region), cv2.COLOR_BGR2GRAY)
    if strip.shape[1] != region[2]:
        strip = cv2.resize(strip, region[2:], interpolation=cv2.INTER_CUBIC)
    fits = {}
    for other, picture in _name_pictures(kind).items():
        found = cv2.matchTemplate(strip, picture, cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, _) = cv2.minMaxLoc(found)
        fits[other] = score, x, x + picture.shape[1]
    own, left, right = fits.pop(name)
    return not any(score > own and min(right, end) - max(left, x) > min(right - left, end - x) / 2
                   for score, x, end in fits.values())


def _team_is_set(name):
    """Whether the headline above the squad says `name`."""
    return LocateGray.check(
        PTH[f"{team_names.key(name)}_current"], region=REG["current_team"], conf=0.92,
        method=cv2.TM_SQDIFF_NORMED, wait=False) and _says(name, "current", REG["current_team"])


def _team_tiles(name):
    """Where the list shows teams called `name`, from the top."""
    left, _, width, _ = REG["teams"]
    tiles = LocateGray.locate_all(PTH[f"{team_names.key(name)}_team"], region=REG["teams"],
                                  threshold=15, conf=0.85)
    return sorted((gui.center(tile) for tile in tiles
                   if _says(name, "team", (left, tile[1] + tile[3] // 2 - 16, width, 32))),
                  key=lambda at: at[1])


def select_team():
    """Pick the run's team by its name in the game, its keyword unless the
    settings say otherwise."""
    name = p.TEAM_NAME or p.TEAM[0].capitalize()
    idx = p.NAME_ORDER
    current = lambda: not p.DUPLICATES and _team_is_set(name)
    if wait_while_condition(lambda: not current(), interval=0.1, timer=1):
        return

    win_moveTo(196, 480)
    for _ in range(3):
        if now_rgb.button("arrow", conf=0.7):
            gui.scroll(20)
            time.sleep(0.1)
        else:
            break
    wait_still(REG["teams"], timer=1, looks=2)

    for i in range(7):
        coords = _team_tiles(name)

        if len(coords) > idx:
            win_click(coords[idx])
            break
        elif i != 6:
            idx -= len(coords)
            gui.scroll(-10)
            time.sleep(0.3)
    else:
        logging.warning(f'No team called "{name}" in the list, so the one that is set plays.')
        return
    logging.info(f"Selected {name}")
    wait_while_condition(lambda: not current(), interval=0.05, timer=0.8)
    wait_still((330, 210, 1250, 610), timer=1, looks=2)


# --- Squad max-energy swap ---------------------------------------------------
# Squad screen is a 6x2 grid in canonical sinner order; slot index == SINNERS
# index (Yi Sang=0 .. Gregor=11). Badge top-left (logical 1920x1080) per slot:
_SQUAD_X = [503, 701, 900, 1098, 1297, 1495]   # column -> x
_SQUAD_Y = [271, 569]                          # row (top/bottom) -> y
_GOLD_LO = np.array([15, 90, 130], np.uint8)
_GOLD_HI = np.array([38, 255, 255], np.uint8)


def _gold_peaks(tpl_key, region, thr):
    """Gold-mask `region` and template-match `tpl_key`. Returns peaks
    [(cx, cy, conf), ...] best first; keys on gold so card art behind the badge is ignored."""
    x0, y0, w, h = region
    try:
        img = screenshot(region=region)
    except Exception:
        return []
    if img is None or getattr(img, "size", 0) == 0:
        return []
    if img.shape[1] != w or img.shape[0] != h:        # normalise to logical px
        img = cv2.resize(img, (w, h))
    mask = cv2.inRange(cv2.cvtColor(img, cv2.COLOR_BGR2HSV),
                       _GOLD_LO, _GOLD_HI)
    tpl = cv2.imread(PTH[tpl_key], cv2.IMREAD_GRAYSCALE)
    if tpl is None or mask.shape[0] < tpl.shape[0] or mask.shape[1] < tpl.shape[1]:
        return []
    res = cv2.matchTemplate(mask, tpl, cv2.TM_CCOEFF_NORMED)
    th, tw = tpl.shape
    peaks, work = [], res.copy()
    while True:
        _, mx, _, loc = cv2.minMaxLoc(work)
        if mx < thr:
            break
        peaks.append((x0 + loc[0] + tw // 2, y0 + loc[1] + th // 2,
                      round(float(mx), 3)))
        work[max(0, loc[1] - 30):loc[1] + 30, max(0, loc[0] - 30):loc[0] + 30] = 0
    return peaks


# +5 ID select: the maxenergy badge sits at each card's top-right corner, but the
# clickable identity is the card body, so shift the click from the badge to the
# portrait centre (offset measured from a captured ID-list frame).
_SWAP_CARD_DX = -80
_SWAP_CARD_DY = 90

# IDs the swap never picks, by the name on their card. Wedge Office Fixer is
# a pair: picked for Don Quixote or Sinclair, it goes on both.
_SWAP_NEVER = {"wedgeoffice": "Wedge Office Fixer"}


def _slot_region(slot):
    return (_SQUAD_X[slot % 6] - 12, _SQUAD_Y[slot // 6] - 12, 64, 84)


def _slot_badge(slot, *kinds):
    """The energy badge a team slot shows, (kind, x, y, conf) of the first of
    `kinds` that reads; None while the ID list covers the team screen."""
    for kind in kinds or ("maxenergy", "zeroenergy"):
        peaks = _gold_peaks(kind, _slot_region(slot), 0.60)
        if peaks:
            return (kind,) + peaks[0]
    return None


def _never_picked(x, y):
    """The name of _SWAP_NEVER on the card with its energy badge at (x, y)."""
    for key, name in _SWAP_NEVER.items():
        if _gold_peaks(key, (x - 150, y + 125, 170, 60), 0.70):
            return name
    return None


def _listed_five(timer):
    """The best +5 card of the open ID list, once two looks in a row have it
    at the same place. The badges of the team screen behind the list, where a
    swapped sinner wears +5 too, lie in its slots and are left out."""
    slots = [_slot_region(i) for i in range(12)]
    last, passed = [], set()
    deadline = time.time() + timer
    while True:
        peaks = [pk for pk in _gold_peaks("maxenergy", (250, 150, 1450, 760), 0.65)
                 if not any(x <= pk[0] < x + w and y <= pk[1] < y + h
                            for x, y, w, h in slots)]
        for pk in peaks:
            if not any(abs(pk[0] - q[0]) <= 3 and abs(pk[1] - q[1]) <= 3 for q in last):
                continue
            name = _never_picked(pk[0], pk[1])
            if not name:
                return pk
            if name not in passed:
                passed.add(name)
                logging.info("Squad swap: %s passed over, it would change a "
                             "second sinner.", name)
        if time.time() >= deadline:
            return None
        last = peaks
        time.sleep(0.05)


# Beside an open ID list stand small tiles of all twelve sinners, the one the
# list belongs to in an orange frame. They lead from one list to the next.
_TILE_X = (103, 206)
_TILE_Y = (289, 381, 472, 564, 656, 747)


def _list_of(slot) -> bool:
    """Whether the ID list that is open is this slot's."""
    tile = screenshot(region=(_TILE_X[slot % 2] - 47, _TILE_Y[slot // 2] - 42, 94, 84))
    if tile.shape[:2] != (84, 94):
        tile = cv2.resize(tile, (94, 84))
    frame = cv2.inRange(cv2.cvtColor(tile, cv2.COLOR_BGR2HSV), (8, 150, 150), (28, 255, 255))
    frame[8:-8, 8:-8] = 0
    return cv2.countNonZero(frame) >= 770       # 930 and more, other tiles have 110


def _open_list(slot, x, y) -> bool:
    for _ in range(2):
        win_click(x, y, tsize=(20, 20))
        if wait_while_condition(lambda: not _list_of(slot), interval=0.05, timer=1.2):
            return True
    logging.warning("Squad swap: the ID list of slot %d did not open.", slot)
    return False


def _swap_slots(zeros) -> set:
    """Pick a +5 ID for each slot of `zeros`, {slot: its badge}, in one visit
    to their lists. Returns the slots whose list has none."""
    none, listed = set(), None
    for slot, (_kind, x, y, conf) in zeros.items():
        logging.info("Squad swap: slot %d shows +0 (%.2f) at (%d,%d) - opening its ID list.",
                     slot, conf, x, y)
        if listed is not None:
            x, y = _TILE_X[slot % 2], _TILE_Y[slot // 2]
        if not _open_list(slot, x, y):
            continue
        listed = slot
        five = _listed_five(1.8)
        if not five:
            logging.info("Squad swap: slot %d - no +5 found in its ID list, leaving it.", slot)
            none.add(slot)
            continue
        fx, fy, fc = five
        cx, cy = fx + _SWAP_CARD_DX, fy + _SWAP_CARD_DY
        logging.info("Squad swap: slot %d -> +5 (%.2f) badge(%d,%d) card(%d,%d) - equipping.",
                     slot, fc, fx, fy, cx, cy)
        win_click(cx, cy)
    if listed is not None:
        time.sleep(0.15)
        gui.press("esc")
        # The list has gone once the slot shows a badge again.
        wait_while_condition(lambda: not _slot_badge(listed), interval=0.05, timer=1.2)
    return none


def squad_swap():
    """At the squad screen, swap every non-excluded 0-energy ID for a +5 one.
    Runs when the user enabled the 'Swap for max energy' Behaviour toggle
    (p.SWAP_MAX_ENERGY)."""
    if not getattr(p, "SWAP_MAX_ENERGY", False):
        return
    if "zeroenergy" not in PTH or "maxenergy" not in PTH:
        logging.warning("Squad swap: energy templates missing from PTH - skipping.")
        return
    excluded = set(getattr(p, "SWAP_EXCLUDE", []) or [])
    slots = [i for i in range(12) if i not in excluded]
    logging.info("Squad swap start (excluding sinner slots %s)",
                 sorted(excluded))
    # The sinners to swap, off the whole team screen: two reads that agree.
    zeros, seen = {}, None
    deadline = time.time() + 1.5
    while time.time() < deadline:
        badges = {i: _slot_badge(i, "zeroenergy") for i in slots}
        zeros = {i: badge for i, badge in badges.items() if badge}
        if list(zeros) == seen:
            break
        seen = list(zeros)
        time.sleep(0.1)
    # What still shows +0 on the team screen afterwards is tried once more.
    swapped, none = 0, set()
    for again in (False, True):
        if not zeros:
            break
        if again:
            logging.info("Squad swap: slots %s still show +0; once more.", sorted(zeros))
        none |= _swap_slots(zeros)
        left = {i: badge for i in zeros if i not in none
                and (badge := _slot_badge(i)) and badge[0] == "zeroenergy"}
        swapped += len(set(zeros) - none - set(left))
        zeros = left
    logging.info("Squad swap done - %d sinner(s) swapped.", swapped)


def _still_to_click(regions):
    """The sinners of the team who have no mark yet, or None when somebody has
    one who should not."""
    selected = [gui.center(box) for box in LocateGray.locate_all(PTH["selected"])]
    backup = [gui.center(box) for box in LocateGray.locate_all(PTH["backup"])]
    correct = 0
    correct_back = 0
    to_click = []
    death_offset = 0
    for i, region in enumerate(regions):
        if any(
            region[0] < point[0] < region[0]+region[2] and  
            region[1] < point[1] < region[1]+region[3] 
            for point in selected) and i < 7 + death_offset:
            correct += 1
            continue
        if i > 5 + death_offset and any(
            region[0] < point[0] < region[0]+region[2] and  
            region[1] < point[1] < region[1]+region[3] 
            for point in backup):
            correct_back += 1
            continue
        if is_grayscale(screenshot(region=region)): # dead sinner
            death_offset += 1
            continue
        to_click.append(gui.center(region))
    if len(selected) > correct or len(backup) > correct_back:
        return None
    return to_click


def _settled(regions):
    """The same answer twice: the marks fade in after the page's button, and a
    click on a sinner who has one takes them out."""
    missing = _still_to_click(regions)
    for _ in range(4):
        if missing == []: break
        time.sleep(0.3)
        before, missing = missing, _still_to_click(regions)
        if missing == before: break
    return missing


def select(sinners):
    regions = [SINNERS[name] for name in sinners]
    before = []
    for _ in range(2):
        missing = _settled(regions)
        if missing in ([], before): break
        if missing is None:
            ClickAction((1713, 712), ver="Confirm_alt").execute(click)
            time.sleep(0.21)
            click.button("Confirm_alt")
            time.sleep(0.5)
        for spot in [gui.center(region) for region in regions] if missing is None else missing:
            win_click(spot)
            time.sleep(0.1)
        before = missing

    input_with_fallback(
        "space", 
        lambda: win_click(1728, 884, tsize=(200,  50)), 
        lambda: loc.button("loading", wait=5)
    )
    win_moveTo(_BY_THE_GEAR, tsize=(30, 30))
    loading_halt()


# Where the pointer waits during a fight: beside the start gear, so that the
# next chain starts at once, and clear of everything that lights up.
_BY_THE_GEAR = (225, 870)
_TURN_MAX = 90.0
_TURN_MIN = 1.0                    # an emulator shows the old dashboard that long
_START_SIGN = (960, 680, 920, 190)


def _turn_over(look):
    """The next turn's dashboard, a window of the fight or the way out of it."""
    if now.button("winrate"):
        return True
    return look % 3 == 0 and (now_rgb.button("event") or now.button("RetryStage")
                              or now.button("ServerError")
                              or any(now.button(i) for i in exit_if))


def turn_started(timer=1.2):
    """Whether the dashboard goes, which it does as soon as a turn starts."""
    return wait_while_condition(lambda: now.button("winrate"), interval=0.05, timer=timer)


def chain_started() -> bool:
    """Whether the drag started the turn. A chain that stands complete, with
    START above the end gear, gets Enter."""
    if turn_started(0.5):
        return True
    if "hollow_start" in PTH and loc.button("hollow_start", _START_SIGN, wait=0.6):
        logging.info("The chain is complete but waits; pressing Enter.")
        gui.press("enter", 1, 0.1)
    return turn_started(1.2)


def hold_through_turn():
    """Keep the button down until the turn is over: it runs E.G.O scenes at
    the game's fast speed from their first moment."""
    start = time.time()
    win_moveTo(_BY_THE_GEAR, tsize=(30, 30))
    gui.mouseDown()
    look = 0
    try:
        while (held := time.time() - start) < _TURN_MAX and (
                held < _TURN_MIN or not _turn_over(look)):
            if p.LIMBUS_NAME not in gui.getActiveWindowTitle() or p.stop_event.is_set():
                break
            look += 1
            time.sleep(0.05)
    finally:
        gui.mouseUp()
    logging.info("Turn over after %.1f s.", time.time() - start)
    reopen.get_past()


def _find_gears():
    """Centres of the chain's two gears, once two looks agree: the dashboard
    slides in. With the gears there the left one gets .66 or more, .73 at full
    size; a focused fight, which has only the right one, stays below .58."""
    before = None
    for i in range(10):
        try:
            now_at = (gui.center(LocateEdges.try_locate(PTH["gear"], region=(0, 761, 900, 179), conf=0.62)),
                      gui.center(LocateEdges.try_locate(PTH["gear2"], region=(350, 730, 1570, 232), conf=0.62)))
        except gui.ImageNotFoundException:
            if before is None and i >= 2: raise
            now_at = None
        if now_at and before and all(abs(a - b) <= 3 for one, two in zip(now_at, before) for a, b in zip(one, two)):
            return now_at
        before = now_at or before
        time.sleep(0.04)
    if before is None: raise gui.ImageNotFoundException
    return before


def _skill_count(gear_start, gear_end):
    """Number of skill columns in the chain."""
    return int(round((gear_end[0] - gear_start[0] - 140) / 115))


def _slot_to_column(x, gear_start, skill_num):
    """Map a slot's absolute X to its skill-chain column index."""
    return int(min(max(round((x - gear_start[0] - 143) / 115), 0), skill_num - 1))


def skill3_columns(background, gear_start, skill_num):
    """Columns with an S3 skill, via sin-colour detection."""
    cols = set()
    for sin in sins.keys():
        for coord in find_skill3(background, sins[sin], sin=sin):
            col = int(min(max((coord - 14 + 80*(2*((coord + gear_start[0] + 100)/1920) - 1)) // 115,
                              0), skill_num - 1))
            cols.add(col)
    return cols


# Drag y-offsets, calibrated empirically: +80 selects TOP, +190 selects BOTTOM.
_SAIKAI_S3_UPPER_OFF = 80    # Ryoshu S3 on TOP -> drag to top gem
_SAIKAI_S3_BOTTOM_OFF = 190  # plain bottom skill -> used for every evade slot


def _ryoshu_top_s3_columns(background, gear_start, skill_num):
    """Columns whose TOP skill is Ryoshu's wrath S3, via the wrath-chip strip.

    Raw red sampling can't tell her S3 flame from affinity (the flame bleeds
    across both skill bodies); the chip strip above the gems stays clean."""
    cols = set()
    for coord in find_skill3(background, sins["wrath"], sin="wrath"):
        col = int(min(max((coord - 14 + 80*(2*((coord + gear_start[0] + 100)/1920) - 1)) // 115,
                          0), skill_num - 1))
        cols.add(col)
    if cols:
        logging.info("SAIKAI: wrath S3 (top) detected in column(s) %s.", sorted(cols))
    else:
        logging.info("SAIKAI: no top wrath S3 chip - checking bottoms.")
    return cols


# Bottom S3 has no chip; detect it by template-matching the gem art AFTER the
# bottom skill is selected. Bias confidence up - a false attack is worse than a
# missed S3 (a safe evade).
_SAIKAI_S3_TEMPLATE_CONF = 0.72
# Search box around the selected gem; generous so per-frame drift can't clip.
_SAIKAI_S3_GEM_BOX = (-44, -196, 88, 122)


def _ryoshu_bottom_s3_columns(ryoshu_cols, skip):
    """Her columns whose now-SELECTED bottom skill is wrath S3. Call after
    chain() has set non-top columns to their bottom skill. Matches against every
    ryoshus3* template; drop another into ImageAssets/UI/saikai/ to cover a new form."""
    templates = sorted(k for k in PTH if k.lower().startswith("ryoshus3"))
    if not templates:
        logging.warning("SAIKAI: no ryoshus3* templates in PTH - bottom S3 detection "
                        "skipped (add one to ImageAssets/UI/saikai/ and relaunch).")
        return set()
    dx, dy, w, h = _SAIKAI_S3_GEM_BOX
    cols = set()
    for col, c in ryoshu_cols.items():
        if col in skip:
            continue
        cx, cy = c
        reg = (cx + dx, cy + dy, w, h)
        best, which = 0.0, None
        for t in templates:
            conf = max(LocateRGB.get_conf(PTH[t], region=reg),
                       LocateGray.get_conf(PTH[t], region=reg))
            if conf > best:
                best, which = conf, t
        is_s3 = best >= _SAIKAI_S3_TEMPLATE_CONF
        logging.info("SAIKAI: col %d bottom S3 best=%.3f via %s (need %.2f) -> %s.",
                     col, best, which, _SAIKAI_S3_TEMPLATE_CONF, "S3" if is_s3 else "no")
        if is_s3:
            cols.add(col)
    return cols


# A chain is never dragged faster than this: the game has to see the pointer
# on the end gear before the button comes up, or the turn does not start.
_CHAIN_SPEED = 170.0


# An emulator hands the pointer on a little late: let go at once, the chain ends
# before its last skill, without START, and Enter does nothing.
_TOUCH_LAG = 0.15


def chain(gear_start, gear_end, background, execute=True, force_low_x=None,
          force_low_xs=None, force_top_xs=None, force_offsets=None,
          lower_row=False):
    x, y = gear_start
    length = gear_end[0] - gear_start[0]
    skill_num = int(round((length - 140)/115))
    moves = [lower_row]*skill_num
    for col in () if lower_row else skill3_columns(background, gear_start, skill_num):
        moves[col] = True
    # SAIKAI: force each of Ryoshu's columns (located by X) to its bottom skill.
    force_xs = list(force_low_xs) if force_low_xs else []
    if force_low_x is not None:
        force_xs.append(force_low_x)
    for fx in force_xs:
        col = _slot_to_column(fx, gear_start, skill_num)
        moves[col] = True
        logging.info("SAIKAI: forcing bottom skill at column %d (x=%d)", col, int(fx))
    for fx in (force_top_xs or []):
        col = _slot_to_column(fx, gear_start, skill_num)
        moves[col] = False
    # SAIKAI: explicit per-column drag y-offset (overrides moves), to land on
    # Ryoshu's S3 wherever it is (upper vs lower skill row).
    offsets = dict(force_offsets or {})
    pace = max(1.0, float(p.MOUSE_SPEED or 100) / _CHAIN_SPEED)

    win_moveTo(gear_start)
    gui.mouseDown()
    x += 75
    y -= 46
    # SAIKAI per-column heights: on a row change, first slide across at the OLD
    # height (locking the previous skill), then move up/down within the new column.
    # Inertia off so the cursor lands square instead of curving left.
    careful = bool(offsets)
    prev_yoff = None
    for i in range(skill_num):
        yoff = offsets.get(i, 190 if moves[i] else 80)
        if careful and prev_yoff is not None and yoff != prev_yoff:
            win_moveTo(x + 68, y + prev_yoff, duration=0.12 * pace, tsize=(30, 30), inertia=False)
        win_moveTo(x + 68, y + yoff,
                   duration=(0.2 if careful else 0.11) * pace, tsize=(60, 60),
                   inertia=not careful)
        prev_yoff = yoff
        x += 115
    # Dragging past the end executes the turn. SAIKAI stops at the last skill
    # (execute=False) to set the evade first, then the caller presses Enter.
    if execute:
        win_moveTo(x + 91, y + 131, duration=0.12 * pace, tsize=(25, 25), inertia=True)
    if game_window.on_a_phone():
        time.sleep(_TOUCH_LAG)
    gui.mouseUp()


# Band holding Ryoshu's clickable skill slots (bottom slot row ONLY). Must NOT
# reach into the skill-chain icon row above, where her selected-skill icon also
# shows her face - including it makes the evade loop click a phantom slot.
_SAIKAI_EVADE_BAND = (235, 940, 1115, 140)   # x 235-1350, y 940-1080

# Centre-to-centre distance between adjacent slots; her slots are consecutive.
_SAIKAI_SLOT_PITCH = 125

# Portrait confidence: real ~0.998, highest false slot ~0.74.
_SAIKAI_PORTRAIT_CONF = 0.85

# Evade swirl confidence: real ~0.998, every other slot <=0.69.
_SAIKAI_EVADE_ICON_CONF = 0.85


def _find2(template, region, conf):
    """Locate `template` in `region` (colour first, then grayscale)."""
    for matcher in (LocateRGB, LocateGray):
        box = matcher.locate(template, region=region, conf=conf)
        if box:
            return box
    return None


def _find_ryoshu(region, conf):
    return _find2(PTH["ryoshu"], region, conf) if "ryoshu" in PTH else None


def _ryoshu_slot_centers(max_extra=6):
    """Ryoshu's slot centres: portrait (leftmost) plus each consecutive evade
    swirl to its right, stopping at the first non-swirl."""
    if "ryoshu" not in PTH:
        return []
    portrait = _find_ryoshu(_SAIKAI_EVADE_BAND, _SAIKAI_PORTRAIT_CONF)
    if not portrait:
        logging.warning("SAIKAI: Ryoshu portrait not found in %s.", _SAIKAI_EVADE_BAND)
        return []
    bx, by, bw, bh = _SAIKAI_EVADE_BAND
    pitch = _SAIKAI_SLOT_PITCH
    half = pitch // 2
    px, py = gui.center(portrait)
    centers = [(px, py)]
    if "evade" in PTH:
        x = px + pitch
        while x <= bx + bw and len(centers) <= max_extra:
            left = max(bx, x - half)
            reg = (left, by, min(pitch, bx + bw - left), bh)
            ec = max(LocateRGB.get_conf(PTH["evade"], region=reg),
                     LocateGray.get_conf(PTH["evade"], region=reg))
            logging.info("SAIKAI: extra-slot probe x~%d evade.png conf=%.3f (need %.2f).",
                         x, ec, _SAIKAI_EVADE_ICON_CONF)
            if ec < _SAIKAI_EVADE_ICON_CONF:
                break                                   # end of her block
            swirl = _find2(PTH["evade"], reg, _SAIKAI_EVADE_ICON_CONF)
            sx, sy = gui.center(swirl) if swirl else (x, py)
            centers.append((sx, sy))
            x = sx + pitch
    logging.info("SAIKAI: found %d Ryoshu slot(s) (portrait + %d extra) at %s.",
                 len(centers), len(centers) - 1, centers)
    return centers


def evade_all_ryoshu_slots(slots=None, settle=0.35):
    """Click each Ryoshu slot exactly once (twice cycles the evade back off)."""
    if slots is None:
        slots = _ryoshu_slot_centers()
    if not slots:
        logging.warning("SAIKAI: no Ryoshu slots found - evade skipped.")
        return 0
    for i, (x, y) in enumerate(slots, 1):
        win_click(x, y, tsize=(16, 16))
        kind = "portrait" if i == 1 else "extra slot"
        logging.info("SAIKAI: evaded Ryoshu %s %d/%d at (%d, %d).", kind, i, len(slots), x, y)
        time.sleep(settle)
    return len(slots)


def fight(lux=False):
    is_tobattle = now.button("TOBATTLE")
    is_battle   = now_rgb.button("winrate") or now.button("pause")
    if not is_tobattle and not is_battle: return False
    if is_tobattle:
        if lux:
            win_moveTo(880, 880)
            select_team()
        else:
            x, y = win_get_position()
            if x < 1560 and y < 820:
                win_moveTo(random.randint(1560, 1730), random.randint(250, 620))
                time.sleep(0.1)
        select(p.SELECTED)

        # lux caps at 6 sinners
        if lux and now.button("TOBATTLE"):
            select(p.SELECTED[:6])

    last_error = 0
    attempts = 0
    saikai_turn = 0   # turn number within THIS battle
    if p.RUN_SCRIPT == "saikai_ryoshu":
        from .saikai import begin_battle
        p.SAIKAI_BATTLE += 1
        logging.info("SAIKAI: entering battle #%d.", p.SAIKAI_BATTLE)
        begin_battle()
    elif hollow_run():
        from .hollow import begin_battle
        begin_battle()
    elif p.RUN_SCRIPT == "mao":
        from .mao import begin_battle, chains_by_hand, win_rate_turn
        begin_battle()
    elif p.RUN_SCRIPT == "thrill":
        from .thrill import begin_battle, own_turn
        begin_battle()
    while True:
        ck = False
        if loc.button("winrate", wait=1):
            time.sleep(0.1)
            ck = True
            is_focused = True
            try:
                gear_start, gear_end = _find_gears()
                is_focused = False
                logging.info("Encounter type: NON-FOCUSED (skill chain)")
                if lux or p.WINRATE: raise gui.ImageNotFoundException
                if p.RUN_SCRIPT == "mao" and not chains_by_hand():
                    raise gui.ImageNotFoundException
                background = screenshot(region=(round(gear_start[0] + 100), 775, round(gear_end[0] - gear_start[0] - 200), 10))

                if p.RUN_SCRIPT == "saikai_ryoshu":
                    saikai_turn += 1
                    s3_only = bool(getattr(p, "SAIKAI_S3_ONLY", False))
                    deployed = int(getattr(p, "SAIKAI_DEPLOYED", 7) or 7)
                    if (not s3_only and
                            int(getattr(p, "DEAD", 0) or 0) >= max(1, deployed - 1)):
                        # Solo: every House of Spiders ally is down (p.DEAD,
                        # refreshed on the move screen before this battle), so
                        # the kill phase is over - plain winrate from here.
                        logging.info("SAIKAI: solo (%d/%d allies down) - "
                                     "plain winrate.", p.DEAD, deployed - 1)
                        raise gui.ImageNotFoundException
                    # Park the mouse off the slot row (cursor tooltips break detection).
                    win_moveTo(960, 160)
                    time.sleep(0.2)
                    slots = _ryoshu_slot_centers()
                    # Re-read the chip strip post-park; the earlier capture could
                    # have been masked by a cursor on a skill (missing the top S3).
                    background = screenshot(region=(round(gear_start[0] + 100), 775,
                                                    round(gear_end[0] - gear_start[0] - 200), 10))
                    # Kill phase (allies still up): battle 1 turns 1-2 evade
                    # EVERY slot (no S3), then force S3 on her columns (top
                    # chip / bottom gem) and evade the rest, so her AoE cuts
                    # the House of Spiders allies down (+10 sanity each). An
                    # evaded column MUST have its BOTTOM skill selected in the
                    # chain - the card click puts the evade on the bottom
                    # slot, so a top-selected column would attack instead.
                    evade_all_now = (p.SAIKAI_BATTLE <= 1 and saikai_turn <= 2)
                    evade_slots = slots
                    force_offsets = {}
                    if slots:
                        skill_num = _skill_count(gear_start, gear_end)
                        ryoshu_cols = {}
                        for c in slots:
                            ryoshu_cols[_slot_to_column(c[0], gear_start, skill_num)] = c
                        top_s3 = set()
                        if not evade_all_now:
                            top_s3 = {col for col in
                                      _ryoshu_top_s3_columns(background, gear_start, skill_num)
                                      if col in ryoshu_cols}
                        for col in ryoshu_cols:
                            force_offsets[col] = (_SAIKAI_S3_UPPER_OFF if col in top_s3
                                                  else _SAIKAI_S3_BOTTOM_OFF)
                        chain(gear_start, gear_end, background, execute=False,
                              force_offsets=force_offsets)
                        time.sleep(0.35)
                        # No park: cursor sits below the gem read band post-chain.
                        bottom_s3 = set()
                        if not evade_all_now:
                            bottom_s3 = _ryoshu_bottom_s3_columns(ryoshu_cols, top_s3)
                        attack_cols = top_s3 | bottom_s3
                        evade_slots = [ryoshu_cols[col] for col in sorted(ryoshu_cols)
                                       if col not in attack_cols]
                        for col in sorted(ryoshu_cols):
                            kind = ("top S3" if col in top_s3 else
                                    "bottom S3" if col in bottom_s3 else "evade")
                            logging.info("SAIKAI: col %d -> %s.", col, kind)
                    else:
                        chain(gear_start, gear_end, background, execute=False,
                              force_offsets=force_offsets)
                    time.sleep(0.3)
                    if evade_slots:
                        evaded = evade_all_ryoshu_slots(evade_slots)
                        if not evaded:
                            logging.warning("SAIKAI: Ryoshu evade failed.")
                    else:
                        logging.info("SAIKAI: every one of her slots has S3 - all attacking.")
                    logging.info("SAIKAI: turn %d done - pressing Enter to execute.", saikai_turn)
                    gui.press("enter", 1, 0.1)
                    turn_started()
                    hold_through_turn()
                elif hollow_run():
                    if not hollow_run().own_turn(gear_start, gear_end):
                        from .hollow import chain_turn
                        chain_turn(gear_start, gear_end)
                elif p.RUN_SCRIPT == "thrill":
                    own_turn(gear_start, gear_end)
                else:
                    chain(gear_start, gear_end, background)
                    if not chain_started():
                        logging.info("The chain did not start the turn; win rate.")
                        gui.press("p", 1, 0.1)
                        time.sleep(0.5)
                        gui.press("enter", 1, 0.1)
                        turn_started()
                    hold_through_turn()
            except gui.ImageNotFoundException:
                if is_focused:
                    logging.info("Encounter type: FOCUSED (per-skill targeting)")

                if is_focused and hollow_run():
                    from .hollow import (chain_turn, focused_turn, squad_boss_turn,
                                         squad_focused_turn, _with_fallback)
                    if hollow_run().own_turn():
                        pass
                    elif _with_fallback() and getattr(p, "HOLLOW_NODE", "") == "Boss":
                        squad_boss_turn()
                    elif _with_fallback():
                        # The fallback squad in a per-skill miniboss
                        # fight: aim every skill by hand.
                        squad_focused_turn()
                    elif int(getattr(p, "LVL", 1) or 1) < 4:
                        # Floors 1 to 3 are never aimed by hand: with no
                        # chain gears seen, run the chain turn without them.
                        logging.info("HOLLOW: no chain gears seen on floor %d; "
                                     "chain turn anyway (hand aiming starts "
                                     "on floor 4).", p.LVL)
                        chain_turn(None, None)
                    else:
                        focused_turn()
                elif p.RUN_SCRIPT == "mao":
                    win_rate_turn(is_focused)
                elif is_focused and p.RUN_SCRIPT == "thrill":
                    own_turn()
                elif is_focused and saikai.has_a_plan():
                    saikai.boss_turn()
                else:
                    gui.press("p", 1, 0.1)
                    time.sleep(0.5)

                    if is_focused and not loc.button("winrate_on", "winrate", wait=2, method=cv2.TM_SQDIFF_NORMED):
                        win_click(1385, 930)

                    if not lux and not p.SKIP_EGO_BATTLE: select_ego()
                    gui.press("enter", 1, 0.1)
                    turn_started()
                    hold_through_turn()

        if now_rgb.button("event"):
            ck = True
            event()
            # Re-evaluate from the top: an event's reward/transition frame can
            # match a post-battle proxy in exit_if (Move/encounterreward/...),
            # which would end the fight while the battle is still going. Looping
            # back lets the battle resume (or reach a real victory) first.
            continue

        if now.button("ego_warning"): # skip corrosion
            ck = True
            gui.mouseDown()
            wait_while_condition(lambda: loc.button("ego_warning", wait=1), interval=0)
            gui.mouseUp()

        if (ego_image := is_ego()) is not None: # skip EGO animation
            ck = True
            gui.mouseDown()
            wait_while_condition(lambda: LocateRGB.check(ego_image, region=REG["ego_usage"], wait=1), interval=0)
            gui.mouseUp()

        if now.button("RetryStage"):
            attempts += 1
            p.RUN_BATTLES_LOST = int(getattr(p, "RUN_BATTLES_LOST", 0) or 0) + 1
            if attempts >= 3:
                logging.info("Got stuck in hard battle (run battles lost: %d)",
                             p.RUN_BATTLES_LOST)
                if not p.RESTART:
                    wait_while_condition(lambda: not now.button("Confirm_retry", method=cv2.TM_SQDIFF_NORMED), lambda: win_click(1200, 400), interval=1, timer=3)
                    gui.press("space")
                    loading_halt()
                    logging.info("Run stopped")
                    err = StopIteration("Dante, we failed... The same fight was lost three times")
                    if p.ALTF4: close_limbus(error=err)
                    raise err
                else:
                    wait_while_condition(lambda: not now.button("Confirm_retry", method=cv2.TM_SQDIFF_NORMED), lambda: win_click(1200, 670), interval=1, timer=3)
                    gui.press("space")
                    loading_halt()
                    logging.info("Battle is over")
                    # Backing out only returns to the map, and the node is
                    # still the way forward: have main_loop end the run.
                    p.STUCK_FORFEIT = True
                    return True
            else:
                other = hollow_run() and getattr(hollow_run(), "another_friend", bool)()
                y = 400 if other else 530             # back to the map, or the stage again
                wait_while_condition(lambda: not now.button("Confirm_retry", method=cv2.TM_SQDIFF_NORMED), lambda: win_click(1200, y), interval=1, timer=3)
                gui.press("space")
                loading_halt()
                if other:
                    return True
                logging.info("Re-attempting the battle (attempt %d, run "
                             "battles lost: %d)", attempts + 1, p.RUN_BATTLES_LOST)
                if hollow_run():
                    p.HOLLOW_TURN, p.HOLLOW_EGO_IN = 0, False
                elif p.RUN_SCRIPT in ("mao", "saikai_ryoshu", "thrill"):
                    begin_battle()

        for i in exit_if:
            if now.button(i):
                if i == "loading":
                    # Meanwhile the pointer goes where the next screen wants
                    # it: the map, or the reward card that follows a boss.
                    if p.NODE_KIND == "Boss": win_moveTo(1000, 900)
                    else: rest_pointer()
                    loading_halt()
                p.FOUGHT = True
                p.RUN_BATTLES_WON = int(getattr(p, "RUN_BATTLES_WON", 0) or 0) + 1
                logging.info("Battle is over (run battles won: %d)",
                             p.RUN_BATTLES_WON)
                return True

        if p.LIMBUS_NAME not in (win := gui.getActiveWindowTitle()):
            ck = True
            if pause(win):
                raise Interrupted("Limbus was opened again")
        
        if now.button("pause"):
            ck = True
            wait_while_condition(lambda: now.button("pause"), interval=0.1, timer=1)
        else:
            time.sleep(0.05)
        
        # stuck check
        if ck == False:
            if last_error != 0:
                if time.time() - last_error > 3:
                    if now.button("ServerError"):
                        reopen.get_past()
                        last_error = 0
                        continue
                    if reopen.lost():
                        raise Interrupted("The connection broke in battle")
                if time.time() - last_error > 50:
                    raise RuntimeError('Stuck in battle')
            else:
                last_error = time.time()
        else:
            last_error = 0