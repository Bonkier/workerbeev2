from .utils.utils import *
from .utils.utils import _on_known_screen
import cv2
from itertools import cycle

from .battle import fight, select_team, squad_swap
from .event import event
from .pack import pack
from .move import move
from .grab import grab_card, grab_EGO, confirm, get_adversity
from .hollow import hollow_run
from .shop import (shop, finish_gift_scan, late_gift_scan, snapshot_runwide,
                   start_skill_swaps, take_run_tags)
from .lux import grind_lux, check_enkephalin
from .teams import TEAMS, HARD
from . import starter_gifts
from .utils import params as p
from .utils import doctor, envcheck, reopen
from .utils import telemetry as tele


# Action          -> next action is verifier
# Action with ver -> no next-action verifier needed
# default ver     -> button-image verification in corresponding region
# if ver has !    -> screenshot region change (image correlation) verification

start_locations = {
    "Drive": 0, 
    "MD": 1, 
    "Start": 2, 
    "enterInvert": 5, 
    "ConfirmTeam": 8, 
    "enterBonus": 14, 
    "Confirm.0": 17, 
    "refuse": 19,
    "Confirm": 21
}

# The grace screen's cost strip, "-cost > remaining", right of the Starlight
# icon. REG["money!"] is the 80 px spot the start chain has always watched;
# the strip's layout moves with the digit count, so the whole of it counts.
_GRACE_COST_STRIP = (1450, 45, 270, 45)


def _region_changed(before, region):
    frame = screenshot(region=region)
    if frame.shape[0] < before.shape[0] or frame.shape[1] < before.shape[1]:
        return True                    # window resized mid-verify
    return not LocateGray.check(before, image=frame, wait=False, conf=0.98,
                                method=1, window=None)


def _click_grace(x, y, what):
    """Click a grace, or its level arrow, and wait for the cost strip to
    change. Three clicks; after that a match report of the screen and the
    RuntimeError the start chain retries on."""
    spots = (REG["money!"], _GRACE_COST_STRIP)
    for attempt in range(3):
        if p.LIMBUS_NAME not in (win := gui.getActiveWindowTitle()):
            pause(win)
        before = [screenshot(region=r) for r in spots]
        win_click(x, y)
        if wait_while_condition(
                lambda: not any(_region_changed(b0, r) for b0, r in zip(before, spots)),
                interval=0.1, timer=3):
            return True
        logging.warning("grace %s at (%d, %d): the cost strip did not change "
                        "(click %d/3).", what, x, y, attempt + 1)
    _diag_once("grace_" + what.replace(" ", "_"),
               extra=[("enterBonus", PTH["enterBonus"], REG["enterBonus"])],
               region=_GRACE_COST_STRIP,
               note="grace %s at (%d, %d): no change at %s or %s" % (
                   what, x, y, REG["money!"], _GRACE_COST_STRIP))
    raise RuntimeError("grace %s at (%d, %d): the cost strip did not change "
                       "after 3 clicks" % (what, x, y))


def select_grace():
    for i in range(len(p.BUFF)):
        if p.BUFF[i]:
            x = int(335 + 297*(i % 5))
            y = int(375 + 357*(i // 5))
            _click_grace(x, y, "%d" % i)
            if p.BUFF[i] > 1:
                _click_grace(x + 60*(1 - 2*(p.BUFF[i] < 3)), y + 155, "%d level" % i)

# Gift thumbnails are detailed art that matches ~0.86 (vs ~0.95 for buttons)
# when captured below FHD and upscaled; gift-icon lookups pass this lower floor
# so the default 0.9 gate stays strict everywhere else (matching FHD behaviour).
_GIFT_CONF = 0.80


def ensure_gift_search_on():
    """Ensure the in-game 'Activate Gift Search' toggle is ON.
    If giftSearch is showing the toggle is already on; clicking would turn it off."""
    cx = REG["giftSearch"][0] + REG["giftSearch"][2] // 2
    cy = REG["giftSearch"][1] + REG["giftSearch"][3] // 2
    for _ in range(3):
        if loc.button("giftSearch", wait=1):
            return True
        win_click(cx, cy)
        time.sleep(0.4)
    return bool(loc.button("giftSearch", wait=1))


# General start-of-run EGO gift search (up to 3 user-picked gifts). Regions in
# FHD: the keyword filter-tab row sits at y~287, the thumbnail grid below it.
_GIFT_TAB_REGION = (110, 250, 1060, 80)    # spans all 11 keyword tabs incl. Keywordless
_GIFT_TAB_Y = 286
# Fixed FHD x-centres of the keyword tabs (the Mirror of Sisyphe layout, 93 px
# apart) - the fallback when the template match can't confirm a tab.
_GIFT_TAB_X = {
    "burn": 170, "bleed": 263, "tremor": 355, "rupture": 448,
    "sinking": 541, "poise": 634, "charge": 727, "slash": 820,
    "pierce": 912, "blunt": 1005, "keywordless": 1098,
}
_GIFT_GRID_REGION = (140, 350, 1000, 585)  # down to the panel border, so a
                                           # clipped bottom row still fits
_GIFT_GRID_HOOK = (600, 620)        # cursor point for wheel-scrolling the grid


def _diag_once(tag, advise=None, **kw):
    """One match-report dump per run for a tag (dump_template_diag kwargs),
    raised to the user as a Detection check advisory with `advise`."""
    done = getattr(p, "DIAG_DONE", None)
    if done is None:
        done = p.DIAG_DONE = set()
    if tag in done:
        return None
    done.add(tag)
    path = dump_template_diag(tag, **kw)
    if advise and callable(getattr(p, "WARNING", None)):
        try:
            report = envcheck.last_report() or envcheck.collect()
            found = envcheck.issues(report)
            text = envcheck.advisory_text(found, report, lead=advise)
            if path:
                text += "\nThis one: %s" % os.path.basename(path)
            p.WARNING(text)
        except Exception as exc:
            logging.warning("Detection check: advisory failed: %s", exc)
    return path


def _gift_menu_up():
    """The EGO Gift Search menu is on screen: its title, or the Selected
    E.G.O Gift header upstream keys on."""
    return bool(now.button("startGift")
                or ("giftsearch" in PTH and now.button("giftsearch", _FULL_SCREEN)))


def _wait_gift_menu(timer=8.0):
    """Wait for the EGO Gift Search menu, clearing what can sit in front of
    it on the way (the starter GET dialogs and the Starlight question, as
    upstream clears them). False once the run has moved on without the menu
    (loading, or the pack screen) or after `timer` seconds."""
    start = time.time()
    pressed = 0.0
    while time.time() - start < timer:
        if _gift_menu_up():
            return True
        if now.button("loading") or now.button("PackChoice"):
            return False
        if time.time() - pressed >= 0.3:
            if now_click.button("starlightConfirm"):
                pressed = time.time()
            elif now.button("Confirm") or now.button("packconfirm", _FULL_SCREEN):
                gui.press("enter")
                pressed = time.time()
        time.sleep(0.1)
    logging.info("gift search: the EGO Gift Search menu did not show within "
                 "%.0fs.", timer)
    return False


def _click_tab_fixed(kw, why):
    """A keyword tab the way Charge-Grinder does it: wait for the header,
    click the tab's fixed spot, give the grid a second to follow."""
    x = _GIFT_TAB_X.get(kw)
    if x is None:
        return False
    _wait_gift_menu()
    logging.info("gift search: tab '%s' at its fixed spot (%d, %d), %s.",
                 kw, x, _GIFT_TAB_Y, why)
    win_click(x, _GIFT_TAB_Y, tsize=(16, 16))
    time.sleep(1.0)
    return True


def _click_keyword_tab(kw, fixed=False):
    """Click a keyword filter tab: the catalog tab template when it reads,
    else (or with `fixed`) its fixed FHD spot the upstream way. Either way
    the log says which, and a template that does not read leaves a match
    report of the whole row."""
    from . import gift_catalog
    if fixed:
        return _click_tab_fixed(kw, "the upstream way")
    tab = gift_catalog.tab_path(kw)
    box = None
    if tab:
        for _ in range(10):
            box = LocateRGB.locate(tab, region=_GIFT_TAB_REGION, conf=0.85)
            if box:
                break
            time.sleep(0.2)
    if box:
        cx, cy = gui.center(box)
        win_click(cx, cy, tsize=(24, 24))
        logging.info("gift search: tab '%s' by template at (%d, %d).", kw, cx, cy)
        return True
    if kw not in _GIFT_TAB_X:
        return False
    x = _GIFT_TAB_X[kw]
    best = None
    if tab:
        try:
            best = float(LocateRGB.get_conf(tab, region=_GIFT_TAB_REGION))
        except Exception as exc:
            logging.debug("gift search: tab '%s' confidence read failed: %s", kw, exc)
    shown = "%.2f" % best if best is not None else "unreadable"
    logging.warning("gift search: tab '%s' template best %s (gate 0.85).", kw, shown)
    _diag_once("gifttab_" + kw,
               advise="The '%s' tab in the gift search wasn't recognised (best %s, "
                      "needed 0.85), so the click went where it should be (%d, %d)." % (
                          kw, shown, x, _GIFT_TAB_Y),
               extra=[(k, gift_catalog.tab_path(k)) for k in _GIFT_TAB_X
                      if gift_catalog.tab_path(k)],
               region=_GIFT_TAB_REGION, gate=0.85,
               note="tab '%s' fell back to (%d, %d)" % (kw, x, _GIFT_TAB_Y))
    return _click_tab_fixed(kw, "template best %s" % shown)


def _gift_scroll(clicks):
    """Wheel-scroll the grid (+up / -down) with the cursor over it."""
    win_moveTo(*_GIFT_GRID_HOOK, tsize=(1, 1))
    gui.scroll(clicks)
    time.sleep(0.4)


_GIFT_THUMBS = {}


def _hit_is_gift(box, path) -> bool:
    """Every gift of a tier shares the same frame, so a thumbnail can pass
    the gate on a neighbour's cell while its own is clipped or off screen.
    The cell is the gift only when its thumbnail beats every other
    thumbnail of that keyword on the cell itself."""
    from . import gift_catalog
    cat = gift_catalog.load_catalog()
    info = next((i for i in cat.values() if i["path"] == path), None)
    if info is None:
        return True
    x, y, w, h = [int(round(v)) for v in box]
    cell = screenshot(region=(x, y, w, h))
    if cell is None or cell.size == 0:
        return True

    def score(tpl_path):
        tpl = _GIFT_THUMBS.get(tpl_path)
        if tpl is None:
            tpl = _GIFT_THUMBS[tpl_path] = cv2.imread(tpl_path)
        if tpl is None:
            return -1.0
        frame = cell if cell.shape[:2] == tpl.shape[:2] else cv2.resize(
            cell, (tpl.shape[1], tpl.shape[0]), interpolation=cv2.INTER_AREA)
        return float(cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED).max())

    own = score(path)
    rival = max((score(i["path"]) for i in cat.values()
                 if i["keyword"] == info["keyword"] and i["path"] != path),
                default=-1.0)
    if own >= rival:
        return True
    logging.info("gift search: the cell at (%d, %d) reads as another %s gift "
                 "(%.2f against %.2f); looking on.", x, y, info["keyword"],
                 rival, own)
    return False


def _gift_ringed(box) -> bool:
    """Whether the cell of a gift wears the gold ring of a picked one."""
    x, y, w, h = [int(round(v)) for v in box]
    cell = screenshot(region=(x - 16, y - 16, w + 32, h + 32))
    if cell.shape[:2] != (h + 32, w + 32):
        cell = cv2.resize(cell, (w + 32, h + 32))
    gold = cv2.inRange(cv2.cvtColor(cell, cv2.COLOR_BGR2HSV),
                       (8, 150, 170), (30, 255, 255))
    gold[12:-12, 12:-12] = 0
    # 0.03 of the band is gold on a gift not picked, 0.16 on a picked one.
    return np.count_nonzero(gold) >= 0.09 * (gold.size - (w + 8) * (h + 8))


def _pick_gift(box) -> bool:
    """Click a gift of the grid until it wears its ring. False when it will
    not: the game takes no gift the Starlight does not cover."""
    for _ in range(3):
        if _gift_ringed(box):
            return True
        win_click(*gui.center(box), tsize=(34, 34))
        if wait_while_condition(lambda: not _gift_ringed(box), interval=0.1,
                                timer=1.2):
            return True
    logging.warning("gift search: the gift at (%d, %d) was not taken; too "
                    "little Starlight for it?", *gui.center(box))
    return False


def _find_and_click_gift(path, max_scrolls=6, wait=0.0):
    """Match the gift thumbnail in the grid, `wait` seconds long as it is,
    then scrolling down until found. None when it is there but not taken."""
    start = time.time()
    attempt = 0
    while attempt <= max_scrolls:
        box = LocateRGB.locate(path, region=_GIFT_GRID_REGION, conf=_GIFT_CONF)
        if box and _hit_is_gift(box, path):
            return True if _pick_gift(box) else None
        if time.time() - start < wait:
            time.sleep(0.1)
            continue
        if attempt < max_scrolls:
            _gift_scroll(-3)
        attempt += 1
    return False


def gift_search(targets):
    """Select up to 3 EGO gifts in the in-game gift-search overlay: click each
    gift's keyword tab, reset the grid to the top, match + click the thumbnail,
    then Select. Returns how many were selected."""
    from . import gift_catalog
    picks, seen = [], set()
    for name in (targets or []):
        info = gift_catalog.gift_info(name)
        if info and name not in seen:
            picks.append((name, info)); seen.add(name)
    picks = picks[:3]
    if not picks:
        return 0
    # Starting gifts are picked first; the EGO Gift Search menu then appears
    # (the toggle is already ensured on), behind the GET dialogs until they
    # are cleared. Nothing is touched before it is recognised.
    if not _wait_gift_menu(timer=12.0):
        logging.warning("gift search: EGO Gift Search menu not detected; skipping.")
        _diag_once("giftmenu",
                   advise="The E.G.O Gift Search didn't show up after the starter "
                          "gifts, so the run goes on without the searched gifts.",
                   extra=[(n, PTH[n], r) for n, r in (
                       ("giftsearch", _FULL_SCREEN), ("startGift", REG.get("startGift")),
                       ("Confirm", REG.get("Confirm")), ("packconfirm", _FULL_SCREEN))
                       if n in PTH],
                   region=_FULL_SCREEN, note="EGO Gift Search menu not detected")
        return 0
    time.sleep(0.2)
    # Group by keyword so same-keyword picks share one tab click; order kept.
    picks.sort(key=lambda x: x[1]["keyword"])
    selected = 0
    taken = []
    current_kw = None
    for name, info in picks:
        kw = info["keyword"]
        if kw != current_kw:
            if not _click_keyword_tab(kw):
                logging.warning("gift search: keyword tab '%s' not found; skipping '%s'.", kw, name)
                continue
            current_kw = kw
        # Straight to the gift once its tab shows it; the scroll reset and
        # the top-down scan only when it does not.
        found = _find_and_click_gift(info["path"], max_scrolls=0, wait=1.0)
        if found is False:
            _gift_scroll(12)
            found = _find_and_click_gift(info["path"])
        if found is False:
            # Upstream never reads the tab: it clicks the spot once the
            # header shows. The same here when the template click gave a
            # grid without the gift.
            logging.info("gift search: '%s' not on the '%s' tab; selecting the "
                         "tab the upstream way and looking again.", name, kw)
            found = (_click_keyword_tab(kw, fixed=True)
                     and (_gift_scroll(12) or _find_and_click_gift(info["path"])))
        if found:
            selected += 1
            taken.append(name)
            logging.info("gift search: selected '%s' (%s).", name, kw)
        elif found is False:
            logging.warning("gift search: '%s' not found in the '%s' grid.", name, kw)
            _diag_once("gift_" + "".join(c for c in name if c.isalnum())[:24],
                       advise="The gift '%s' wasn't found on the '%s' tab." % (name, kw),
                       extra=[(name, info["path"])], region=_GIFT_GRID_REGION,
                       gate=_GIFT_CONF,
                       note="gift '%s' not found on the '%s' tab" % (name, kw))
    if selected:
        tap_center("searchselect", tsize=(46, 18), wait=3)
        if _leave_gift_menu() or not _gift_menu_up():
            p.RUN_HELD = set(getattr(p, "RUN_HELD", None) or ()) | set(taken)
        else:
            logging.warning("gift search: Select did not take the picks.")
            selected = 0
    logging.info("gift search: %d/%d gift(s) selected.", selected, len(picks))
    if not selected:
        _skip_gift_search()
    return selected


def _skip_gift_search():
    """Leave the EGO Gift Search with nothing taken. Its arrow leads back to
    the starter screen, where the gift chosen there still stands; the start
    goes on from it with the search switched off. Refuse Gift is for a menu
    the arrow does not close."""
    p.GIFT_SEARCH_OVER = True
    logging.warning("gift search: nothing taken; the run starts without it.")
    win_click(145, 68, tsize=(20, 20))
    if wait_while_condition(_gift_menu_up, interval=0.1, timer=2):
        return
    if now_click.button("refuse"):
        _leave_gift_menu()


def _starter_pick():
    """The gift picked under BUILD > Starting gifts: (the team table entry
    of its keyword, its name), or (None, None) when nothing is picked."""
    name = str(getattr(p, "STARTER_GIFT", "") or "")
    if not name:
        return None, None
    if getattr(p, "RUN_SCRIPT", "") == "hollow":
        from .hollow import STARTING_GIFT
        if name == STARTING_GIFT:
            return None, None           # the run's own gift, found its own way
    team = TEAMS.get(starter_gifts.keyword_of(name).upper())
    if team is None:
        logging.warning("Starter gift: %s is not on the archetype screen; "
                        "the team keyword's usual pick is taken.", name)
        return None, None
    return team, name


def _list_keyword(team):
    """The team keyword's gifts listed on the archetype screen. A start begun
    over finds them there, and a click on the chosen keyword changes nothing
    then, so what the screen lists decides and not a change of it."""
    keyword, spot = team["checks"][0], team["checks"][2]
    for _ in range(3):
        if starter_gifts.keyword_listed() == keyword:
            return
        ClickAction(spot).execute(try_click)
        if wait_while_condition(lambda: starter_gifts.keyword_listed() != keyword,
                                interval=0.1, timer=3):
            return
    shown = starter_gifts.keyword_listed()
    if shown:
        raise RuntimeError("the archetype screen lists the %s gifts, not the "
                           "%s ones" % (shown, keyword))
    logging.warning("Starter gift: the %s gifts do not read; going by their "
                    "usual rows.", keyword)


def _take_row(row):
    """One of the listed gifts chosen, unless it already is."""
    for _ in range(3):
        if starter_gifts.row_taken(row):
            return
        before = screenshot(region=REG["selected!"])
        ClickAction((1239, starter_gifts.ROWS_Y[row])).execute(try_click)
        if wait_while_condition(
                lambda: not (starter_gifts.row_taken(row)
                             or _region_changed(before, REG["selected!"])),
                interval=0.1, timer=2):
            return
    logging.warning("Starter gift: row %d did not take; going on with what is "
                    "chosen.", row + 1)


def _confirm_starter():
    """Select, until the game has it: it connects, shows the gift over the
    screen or is on the gift search. The next steps cannot tell a Select the
    game dropped from one still on its way."""
    for n in range(4):
        ClickAction((1624, 882)).execute(try_click)
        if wait_while_condition(
                lambda: (now.button("refuse") and not now.button("connecting")
                         and not _gift_menu_up()),
                interval=0.1, timer=3):
            return
        logging.info("Starter gift: Select did not take (click %d/4).", n + 1)
    raise RuntimeError("the archetype screen stayed up after Select")


def _select_archetype_gifts(team=None, row=None):
    """Starter-gift selection on the archetype screen. A pick made under
    BUILD > Starting gifts has its own keyword listed, whatever the team,
    and is taken from the row its art is on. Without one, `team` (the run's
    own by default) has its keyword listed and `row`, an index or a
    callable run once that keyword's gifts show, or else the team's usual
    row, is taken. Star Shower adds a second gift, Perfected Possibility a
    third."""
    picked, pick = _starter_pick()
    if picked is not None:
        team, row = picked, None
    team = team or p.GIFTS[0]
    _list_keyword(team)
    if pick:
        row = starter_gifts.find_row(pick)
        if row is None:
            logging.warning("Starter gift: %s not seen among the %s gifts; "
                            "taking row %d, the usual pick.", pick,
                            team["checks"][0], team["checks"][5] + 1)
    elif callable(row):
        row = row()
    if row is None:
        row = team["checks"][5]
    for i in sorted(set(starter_gifts.rows_taken(row, p.BUFF[3], p.BUFF[9]))):
        _take_row(i)
    _confirm_starter()


_FULL_SCREEN = (0, 0, 1920, 1080)


def _leave_gift_menu(timer=8.0) -> bool:
    """After Select in the gift menu: confirm each dialog as it shows (the
    Starlight question by its own button, the GET dialogs with Enter) and
    return as soon as the dungeon is loading or the pack screen is up
    (False after `timer` seconds of neither)."""
    start = time.time()
    pressed = 0.0
    while time.time() - start < timer:
        if now.button("loading") or now.button("PackChoice"):
            return True
        if now.button("connecting"):
            start = time.time()
        if time.time() - pressed >= 0.3:
            if now_click.button("starlightConfirm"):
                pressed = time.time()
            elif now.button("Confirm") or now.button("packconfirm", _FULL_SCREEN):
                gui.press("enter")
                pressed = time.time()
        if pressed and time.time() - pressed >= 1.2:
            win_moveTo(960, 480)            # a button under the pointer looks different
            pressed = 0.0
        time.sleep(0.05)
    return False


def _starter_get_dialog(timer=3.0) -> bool:
    """True while a starter-gift GET dialog is up; False once the EGO Gift
    Search menu has shown on three polls in a row with no dialog over it,
    or after `timer` seconds of neither."""
    start = time.time()
    menu = 0
    while True:
        if now.button("packconfirm", _FULL_SCREEN):
            return True
        menu = menu + 1 if "giftsearch" in PTH and now.button("giftsearch", _FULL_SCREEN) else 0
        if menu >= 3 or time.time() - start >= timer:
            return False
        time.sleep(0.1)


def _starting_gift_targets():
    """The gifts the EGO Gift Search looks for on this run, up to three:
    the picks as the picker holds them, whatever the run. A scripted run's
    own gifts are put there when the run is picked, and are the user's.
    None once a search of this attempt took nothing."""
    if p.GIFT_SEARCH_OVER:
        return []
    targets = [str(n) for n in (getattr(p, "GIFT_SEARCH", None) or [])]
    if p.RUN_SCRIPT == "hollow":
        from .hollow import STARTING_GIFT
        targets = [t for t in targets if t != STARTING_GIFT]   # the starter screen's
    return targets[:3]


def select_starting_gift():
    """Run-start gift selection: archetype picks, then (if any are chosen) the
    EGO Gift Search for the picked gifts, whatever the run. HOLLOW takes
    Torn Bandolier from the Pierce starter list unless another gift is
    picked."""
    if p.RUN_SCRIPT == "hollow":
        from .hollow import starting_gift_row, starting_team
        _select_archetype_gifts(starting_team(), starting_gift_row)
    else:
        _select_archetype_gifts()

    targets = _starting_gift_targets()
    if not targets:
        return

    # Confirm each starter-gift "E.G.O Gift GET!" dialog (Enter), one per gift
    # selected; the EGO Gift Search menu opens once they're cleared, and the
    # moment it shows there is nothing left to confirm.
    for _ in range(4):
        if "packconfirm" in PTH:
            if not _starter_get_dialog():
                break
            gui.press("enter")
            wait_while_condition(lambda: now.button("packconfirm", _FULL_SCREEN),
                                 interval=0.1, timer=1.5)
            time.sleep(0.2)
        else:
            time.sleep(1.2)
            gui.press("enter")
            time.sleep(1.0)
    gift_search(targets)


def _nothing_known(timer=4.0) -> bool:
    """The game is in front, and no screen that belongs to a run comes up
    within `timer` seconds."""
    if p.LIMBUS_NAME not in gui.getActiveWindowTitle():
        return False
    marks = ("loading", "connecting", *start_locations, *end_locations)
    return not wait_while_condition(
        lambda: not (_on_known_screen() or any(now.button(k) for k in marks)),
        interval=0.2, timer=timer)


def _goes_past_floor_5() -> bool:
    """The game asks about the floors after the fifth with its Parallel
    Superposition switch on, and only a run that was Hard on every floor."""
    return bool(p.EXTREME or p.LAST_CARD and p.HARD_TARGET and p.HARD_FROM_FLOOR <= 1)


def _floor_6_answered() -> bool:
    """That question, answered; False when it isn't up. With Card after floor 5
    the run goes on for one more reward card, then floor 6 is given up."""
    if not now.button("suicide"):
        return False
    p.PAST_FLOOR_5 = p.LAST_CARD and not p.EXTREME
    logging.info("Floor 5 is done; going on: %s.",
                 "yes" if p.EXTREME else "for one more card" if p.LAST_CARD else "no")
    win_click(1117 if p.EXTREME or p.LAST_CARD else 815, 700)
    connection()
    return True


def dungeon_start() -> bool:
    """Walk the start sequence. True on entering the MD, False on permanent
    failure (so main_loop can count it and exit instead of spinning)."""
    ACTIONS = [
        Action("Drive"),
        Action("MD", ver="Start"),
        lambda: wait_still(REG["Start"], REG["infinite_off"], timer=1.4),
        lambda: win_click(1588, 567) if _goes_past_floor_5() and now_rgb.button("infinite_off") else None,
        Action("Start", retries=0),
        Action("enterInvert", ver="connecting"),
        # The dungeon connects before the team screen comes up.
        lambda: wait_while_condition(lambda: now.button("connecting"), interval=0.2, timer=20),
        # A click ends the scene of its door; on a new device the guide lies
        # over the page behind it.
        lambda: wait_while_condition(lambda: not now.button("ConfirmTeam"),
                                     lambda: close_guide() or win_click(700, 1010),
                                     interval=0.3, timer=10),
        select_team,
        squad_swap,   # swap 0-energy IDs for +5 before confirming (opt-in)
        lambda: try_click.button("ConfirmTeam"),
        lambda: wait_while_condition(
            lambda: not (now.button("ConfirmInvert") or now.button("enterBonus")),
            interval=0.1, timer=1),
        # ConfirmInvert in a retry loop; a one-shot click missed if the dialog
        # was mid-render (especially after squad_swap's animation lag).
        lambda: wait_while_condition(
            lambda: not now.button("enterBonus"),
            action=lambda: now_click.button("ConfirmInvert"),
            timer=15,
        ),
        lambda: time.sleep(0.2),

        select_grace,

        Action("enterBonus", ver="Confirm.0"),
        lambda: now_click.button("starlight"),
        Action("Confirm.0", ver="refuse"),

        lambda: time.sleep(0.2),
        lambda: (ensure_gift_search_on() if _starting_gift_targets()
                 else now_click.button("giftSearch")),
        select_starting_gift,

        # Any confirm left over is cleared as it shows; the moment the
        # dungeon is loading or the pack screen is up, the main loop takes
        # over (no blind wait for a loading screen that may have passed).
        lambda: _leave_gift_menu(timer=5),
        lambda: wait_while_condition(lambda: now.button("loading"), interval=0.1),
    ]
    
    failed = covers = 0
    last_failed_key = None
    last_failed_exc = ""
    missed = ""
    while True:
        try:
            if now.button("ServerError"):
                if not reopen.server_error():
                    return False
                continue
            if close_guide():
                continue
            if now_click.button("resume"):
                wait_while_condition(lambda: now.button("Start"), timer=5)
            if _claim_earlier_reward():
                continue
            matched_key = None
            if _gift_menu_up():
                # The menu is up without the chain having come through its
                # search step (a dialog hid it when it was looked for): search
                # from here, then the chain's tail. Scanning the other markers
                # with the menu open only finds look-alikes.
                matched_key, i = "startGift", len(ACTIONS) - 2
                failed += 1
                logging.info("dungeon_start: the EGO Gift Search menu is open; "
                             "searching from it (%d/5).", failed)
                if not gift_search(_starting_gift_targets()) and _gift_menu_up():
                    _skip_gift_search()
            else:
                for key in start_locations.keys():
                    if now.button(key):
                        matched_key = key
                        i = start_locations[key]
                        break
                else: break
                if key in ("Drive", "MD"):
                    p.FROM_LOBBY = True
                    if covers < 3 and clear_lobby():
                        covers += 1
                        continue
            try:
                chain_actions(try_click, ACTIONS[i:])
            except RuntimeError as exc:
                failed += 1
                last_failed_key = matched_key
                last_failed_exc = str(exc)
                missed = getattr(exc, "button", "")
                logging.warning(
                    "dungeon_start: chain failed (retry %d/5) entry=%r "
                    "starting at action index %d: %s",
                    failed, matched_key, i, last_failed_exc)
                _diag_once("start_" + str(matched_key).replace(".", "_"),
                           extra=[(k, PTH[template_key(k)], REG.get(k))
                                  for k in start_locations if template_key(k) in PTH],
                           region=_FULL_SCREEN,
                           note="start chain failed at %r (action %d): %s" % (
                               matched_key, i, last_failed_exc))
                if (matched_key, missed) == ("Drive", "MD"):
                    uncover_lobby()
                win_moveTo(1509, 978)
        except gui.PauseException as e:
            pause(e.window)
        if failed > 5:
            logging.error(
                "Initialization error: 5 retries exhausted; last entry "
                "key=%r, last error=%s. Macro cannot start a run from the "
                "current screen.",
                last_failed_key or "?", last_failed_exc or "?")
            doctor.raise_once("start", missed)
            return False
    if missed and _nothing_known():
        doctor.raise_once("start", missed)
    logging.info("dungeon_start: entered Mirror Dungeon")
    return True


# END RUN
def _in_the_menu():
    """The Mirror Dungeons menu, where a claim that began there ends. It can be
    read behind the windows of what was claimed too."""
    return not now.button("Confirm.0") and (now.button("Start") or now.button("enterInvert"))


def collect_rewards():
    """What was claimed, confirmed until the lobby loads. A claim that began in
    the menu is over once that has been bare for a second: it also shows for a
    moment between two windows."""
    bare = 0.0

    def over():
        nonlocal bare
        bare = (bare or time.time()) if _in_the_menu() else 0.0
        return (now.button("loading") or now.button("Drive")
                or bare and time.time() - bare > 1)

    wait_while_condition(
        condition=lambda: not over(),
        action=lambda: gui.press("space") if now.button("Confirm.0") else None,
        interval=0.1
    )

# The reward screen's three weekly bonus toggles. Switching one off takes
# the ones after it along; one the week has no charge left for is greyed out.
_BONUS_TOGGLES = ("bonus", "bonus2", "bonus3")
_BONUS_ROW = (680, 330, 560, 100)
_BONUS_TOTAL = (704, 352, 34, 56)       # the "/3" of the count beside them


def _bonus_spent(key) -> bool:
    """Whether a toggle that reads OFF is greyed out: its word is a quarter
    as bright as the count's "/3", one only switched off is as bright as it."""
    x, y, w, h = REG[key]
    word, total = (float(np.percentile(screenshot(region=box)[:, :, 2], 95))
                   for box in ((x + 45, y + 14, w - 90, h - 28), _BONUS_TOTAL))
    return word < total / 2


def _bonus_state(key):
    """'on', 'off', 'none left', or None when the toggle cannot be read."""
    if now_rgb.button("bonus", key):
        return "on"
    if now_rgb.button("bonus_off", key, conf=0.7):
        return "none left" if _bonus_spent(key) else "off"
    return None


def _set_bonus(key, want) -> bool:
    """Click the toggle until it reads `want`; False when it will not take
    (no charge left to switch on)."""
    for _ in range(2):
        state = _bonus_state(key)
        if state == "none left":
            return want == "off"
        if state == want:
            return True
        now_rgb.button("bonus_off" if want == "on" else "bonus", key,
                       click=True, conf=0.7 if want == "on" else 0.9)
        win_moveTo(random.randint(770, 1080), random.randint(428, 500))
        if wait_while_condition(lambda: _bonus_state(key) != want,
                                interval=0.2, timer=1.5):
            return True
    return False


def handle_bonus(count=None):
    """The first `count` toggles on and the others off, p.BONUS of them when
    nothing is said. With fewer charges left this week, those."""
    count = p.BONUS if count is None else count
    time.sleep(0.5)
    wait_while_condition(lambda: _bonus_state("bonus") is None, interval=0.2,
                         timer=2)
    wait_still(_BONUS_ROW, timer=1)
    states = [_bonus_state(key) for key in _BONUS_TOGGLES]
    if states[0] is None:
        logging.warning("Weekly bonus toggles not readable; claiming as is.")
        return
    if not count:
        if states[0] == "on":
            _set_bonus("bonus", "off")
    else:
        if states[0] == "none left":
            logging.info("Weekly bonuses: none left this week.")
            return
        # Three OFF with charges left is last run's choice, kept by the game.
        if all(s != "on" for s in states) and not _set_bonus("bonus", "on"):
            logging.info("Weekly bonuses: used up for the week.")
            return
        for key in _BONUS_TOGGLES[:count]:
            if not _set_bonus(key, "on"):
                break
        else:
            for key in _BONUS_TOGGLES[count:count + 1]:
                _set_bonus(key, "off")
    logging.info("Weekly bonuses: %s.", ", ".join(
        _bonus_state(key) or "?" for key in _BONUS_TOGGLES))

def _claim_over():
    if not _in_the_menu():
        loading_halt()
        try_loc.button("Drive")


TERMIN = [
    Action("victory", click=(1693, 841)),
    lambda: win_moveTo(1710, 982),
    Action("Claim", ver="ClaimInvert"),
    handle_bonus,
    Action("ClaimInvert"),
    Action("ConfirmInvert", ver="Confirm.0"),
    collect_rewards,
    _claim_over,
]

end_locations = {
    "victory": 0,
    "Claim": 2,
    "ClaimInvert": 3,            # the toggles first, then the button
    "ConfirmInvert": 5,
    "Confirm.0": 6,
}


def _to_window():
    """The reward window left through To Window, its reward unclaimed, up to
    the lobby. What the game asks on the way is confirmed."""
    left = said = 0.0

    def press():
        nonlocal left, said
        at = time.time()
        if left and at - said > 1 and now_click.button("ConfirmInvert"):
            said = at
        elif at - max(left, said) > 3 and tap_center(
                "ToWindow", REG["ToWindow"], tsize=(60, 16), wait=0):
            left = at

    if wait_while_condition(lambda: not now.button("Drive"), action=press,
                            interval=0.2, timer=40):
        logging.info("Left through To Window; the reward is still there to claim.")
        return
    dump_template_diag("bank", "ToWindow", "ConfirmInvert", "Drive",
                       note="the lobby did not show after To Window")
    if now.button("ToWindow"):
        raise RuntimeError("To Window did not take")
    logging.warning("To Window was clicked, but the lobby was not recognised "
                    "after it.")


BANK = [
    Action("victory", click=(1693, 841)),
    lambda: win_moveTo(1710, 982),
    Action("Claim", ver="ToWindow"),
    _to_window,
]

# The window's own button first: Claim Rewards still reads behind it.
bank_locations = {
    "ToWindow": 3,
    "victory": 0,
    "Claim": 2,
}


def _to_list():
    """The reward window of the Mirror Dungeons menu only goes back there (To
    List). Esc closes the menu, and the lobby is one of the buttons below."""
    win_click(960, 817)
    if wait_while_condition(lambda: not _in_the_menu(), interval=0.2, timer=8):
        # While the window is still fading out Esc does nothing.
        wait_while_condition(_in_the_menu, lambda: gui.press("esc"), interval=1, timer=6)
    try:
        Action("Window", ver="Settings").execute(try_click)
    except RuntimeError:
        logging.warning("The reward is left in the game, but the lobby was not "
                        "recognised after it.")
    else:
        logging.info("Left through To List; the reward is still there to claim.")


def _leave_unclaimed():
    """The claim takes more modules than there are, and the game asks for
    enkephalin over it: that is put away and the reward left where it is. The
    game shows it again on the Mirror Dungeons menu."""
    p.NO_MODULES = True
    logging.error("There are not enough modules to claim the reward. It is "
                  "left in the game, to be claimed later.")
    for put_away in (lambda: win_click(780, 801), lambda: gui.press("esc")):
        put_away()
        if wait_while_condition(lambda: now.button("out_of_fuel"),
                                interval=0.1, timer=3):
            break
    if now.button("ClaimInvert") and not now.button("ToWindow"):
        _to_list()
    else:
        _walk_end(BANK, bank_locations)


def _out_of_modules():
    """The end of the series: another run could not be claimed either."""
    doctor.raise_trouble("fuel", dump=False)
    if p.ALTF4: close_limbus()
    if p.APP: QMetaObject.invokeMethod(p.APP, "stop_execution", Qt.ConnectionType.QueuedConnection)
    raise StopExecution


def _claim_earlier_reward() -> bool:
    """A reward window met before anything of this run was played is an
    earlier run's, banked or left behind: it is claimed and this run goes
    on. With Bank last run off, one already on screen at Start still counts
    as the run itself."""
    played = (p.RUN_FLOORS_ENTERED or p.RUN_BATTLES_WON or p.RUN_SHOP_VISITS
              or p.RUN_EVENTS_HANDLED)
    if (played or p.EARLIER_CLAIMS >= 2 or not (p.FROM_LOBBY or p.BANK_RUN)
            or not (now.button("ClaimInvert") or now.button("Claim"))):
        return False
    p.EARLIER_CLAIMS += 1
    logging.info("An earlier run's reward is waiting; claiming it before this "
                 "run starts.")
    _walk_end(TERMIN, end_locations)
    if p.NO_MODULES:
        _out_of_modules()
    return True


def dungeon_end():
    chain, locations = (BANK, bank_locations) if p.BANK_RUN else (TERMIN, end_locations)
    if now.button("defeat"):
        chain, locations = [FAIL[0]] + chain[1:], {"defeat": 0, **locations}
    _walk_end(chain, locations)
    _log_run_summary()


def _walk_end(chain, locations):
    """`chain` from whichever of its screens is up, until none is."""
    failed = 0
    while True:
        try:
            if now.button("ServerError"):
                if not reopen.server_error():
                    break
                continue
            key = next((k for k in locations if now.button(k)), None)
            if key in (None, "Confirm.0"):
                # A message over the lobby reads like the claim's own.
                if clear_lobby():
                    continue
                if key is None or now.button("Drive"):
                    break
            i = locations[key]
            try:
                chain_actions(try_click, chain[i:])
            except RuntimeError:
                failed += 1
                win_moveTo(1710, 982)
            if chain is not BANK and now.button("out_of_fuel"):
                _leave_unclaimed()
                return
        except gui.PauseException as e:
            pause(e.window)
        if failed > 5:
            logging.error("Termination error")
            break


def _log_run_summary():
    """One-line recap of the just-finished run from p.RUN_* counters."""
    try:
        start = float(getattr(p, "RUN_START_TIME", 0.0) or 0.0)
        dur = time.time() - start if start > 0 else 0.0
        mins, secs = divmod(int(dur), 60)
        logging.info(
            "RUN DONE: %d floor(s), %d shop(s), %d skill-replace(s), "
            "%dW/%dL battles, %d event(s), total %dm%02ds",
            int(getattr(p, "RUN_FLOORS_ENTERED", 0) or 0),
            int(getattr(p, "RUN_SHOP_VISITS", 0) or 0),
            int(getattr(p, "RUN_SKILL_REPLACES", 0) or 0),
            int(getattr(p, "RUN_BATTLES_WON", 0) or 0),
            int(getattr(p, "RUN_BATTLES_LOST", 0) or 0),
            int(getattr(p, "RUN_EVENTS_HANDLED", 0) or 0),
            mins, secs)
    except Exception:
        pass

# FAIL RUN
FAIL = [
    Action("defeat", click=(1693, 841)),
    lambda: win_moveTo(1710, 982),
    Action("Claim"),
    Action("GiveUp"),
    Action("ConfirmInvert", ver="loading"),
    loading_halt,
    lambda: try_loc.button("Drive")
]

fail_locations = {
    "defeat": 0,
    "Claim": 2,
    "GiveUp": 3,
    "ConfirmInvert": 4,
    "loading": 5,
}

# A lost run claimed: the same window as a finished run's, and its own Claim.
# The game pays a lost run by the floors it cleared, so the weekly bonuses are
# kept for a finished one.
LOST = [
    Action("defeat", click=(1693, 841)),
    lambda: win_moveTo(1710, 982),
    Action("Claim", ver="ClaimInvert"),
    lambda: handle_bonus(0),
    Action("ClaimInvert"),
    Action("ConfirmInvert", ver="Confirm.0"),
    collect_rewards,
    loading_halt,
    lambda: try_loc.button("Drive")
]

lost_locations = {
    "defeat": 0,
    "Claim": 2,
    "ClaimInvert": 3,
    "ConfirmInvert": 5,
    "Confirm.0": 6,
}

def _forfeit_stuck_run():
    """Give up a run whose battle cannot be won. fight() backs out after three
    lost attempts, but that only returns to the map, where the same node is
    the only way on, so the bot walked back into an unwinnable boss for hours.
    Forfeiting lands on the defeat screen, which main_loop already handles
    (claim or discard per the Behaviour toggles, then a fresh run)."""
    logging.warning("Battle lost 3 times in a row - forfeiting the run "
                    "instead of walking back into it.")
    if now.button("defeat"):
        return
    time.sleep(0.6)
    # ESC closes an open node panel before it opens the pause menu, so
    # reaching the forfeit button can take a second press.
    for _ in range(3):
        gui.press("esc")
        time.sleep(0.9)
        if now.button("forfeit"):
            break
    try:
        chain_actions(try_click, [
            Action("forfeit"),
            Action("ConfirmInvert", ver="connecting"),
        ])
        connection()
    except gui.PauseException:
        raise
    except Exception as exc:
        logging.warning("Stuck-run forfeit: confirm sequence failed: %s", exc)
    time.sleep(1.2)


def dungeon_fail():
    """A lost run's reward: claimed with Claim rewards on defeat on, given up
    otherwise, or when it cannot be claimed (the next run could not start
    over its window)."""
    if getattr(p, "CLAIM_ON_DEFEAT", False):
        logging.info("Claim rewards on defeat: claiming what the lost run "
                     "earned; the weekly bonuses are kept.")
        _walk_end(LOST, lost_locations)
        if p.NO_MODULES or not (now.button("GiveUp") or now.button("Claim")):
            return
        dump_template_diag("defeat_claim", "ClaimInvert", "Claim", "GiveUp",
                           "ConfirmInvert", note="the lost run's reward could "
                           "not be claimed")
        logging.warning("Claim rewards on defeat: the reward could not be "
                        "claimed and is given up.")
    _walk_end(FAIL, fail_locations)


def _play() -> bool:
    """main_loop(), entered again when the focus or the connection was lost at
    a step that has no pause of its own: an open run goes on from where it is."""
    while True:
        try:
            return main_loop()
        except gui.PauseException as e:
            pause(e.window)
        except Interrupted as e:
            logging.warning("main_loop: %s (floor %d).", e, p.LVL)


def main_loop():
    dungeon_start()
    error = 0
    last_error = 0
    stuck_dumped = False
    forfeited = False
    ck = False
    p.MOVE_ANIMATION = False
    while True:
        if getattr(p, "STUCK_FORFEIT", False):
            p.STUCK_FORFEIT = False
            _forfeit_stuck_run()
            forfeited = True
            continue

        wait_while_condition(lambda: now.button("connecting"), timer=60)

        if now.button("ServerError"):
            reopen.server_error()

        if now.button("EventEffect"):
            win_click(773, 521)
            time.sleep(0.2)
            win_click(967, 774)

        if p.LIMBUS_NAME not in (win := gui.getActiveWindowTitle()): pause(win)

        if p.HARD:
            _floor_6_answered()

        # Whatever happened after it, the five floors before pay in full.
        if now.button("victory") or p.PAST_FLOOR_5 and now.button("defeat"):
            if p.PAST_FLOOR_5:
                p.FORFEITED, p.LVL = 0, 5
            logging.info('Run Completed')
            dungeon_end()
            return True

        if now.button("defeat"):
            if p.FORFEITED:
                logging.info("Run forfeited on floor %d, as set.", p.FORFEITED)
                dungeon_fail()
                _log_run_summary()
                return True
            if not forfeited:       # fight() counted the defeats behind it
                p.RUN_BATTLES_LOST = int(
                    getattr(p, "RUN_BATTLES_LOST", 0) or 0) + 1
            logging.info('Run Failed (run battles lost: %d)',
                         p.RUN_BATTLES_LOST)
            dungeon_fail()
            return False

        try:
            phase = "pack";      ck  = pack()
            phase = "move";      ck += move()
            phase = "fight";     ck += fight()
            phase = "event";     ck += event()
            phase = "grab_EGO";  ck += grab_EGO()
            phase = "confirm";   ck += confirm()
            if p.EXTREME:
                phase = "adversity"; ck += get_adversity()
            phase = "grab_card"; ck += grab_card()
            phase = "shop";      ck += shop()
            # Per-tick trace; silent at INFO and above.
            logging.debug(
                "main_loop tick: floor=%d, ck=%s, error=%d, last_phase=%s",
                p.LVL, ck, error, phase)
        except Interrupted as e:
            logging.warning("main_loop: %s (floor %d).", e, p.LVL)
            continue
        except RuntimeError:
            if now.button("ServerError"):
                continue
            logging.warning(
                "main_loop tick: RuntimeError during phase=%s (floor %d, "
                "error=%d). Calling handle_fuckup.",
                phase if "phase" in locals() else "?",
                p.LVL, error)
            handle_fuckup()
            error += 1
        except gui.PauseException as e:
            pause(e.window)

        if ck == False:
            # Its Confirm reads like one of the start's.
            if _floor_6_answered() or close_guide():
                continue
            # check if start
            for key in start_locations.keys():
                if now.button(key):
                    # Only reset error counters when dungeon_start actually
                    # enters the MD. A failing start used to reset error=0 and
                    # spin forever; counting it as an error funnels into the
                    # `error > 20` exit path.
                    if dungeon_start():
                        error = 0
                        last_error = 0
                        # The map's title tells the floor of one resumed.
                        p.LVL, p.FLOOR_PACK = 1, ""
                    else:
                        error += 1
                        last_error = time.time()
                    break
            else: 
                # check if end
                if _claim_earlier_reward():
                    continue
                for key in end_locations.keys():
                    if now.button(key):
                        logging.info('Run Completed')
                        dungeon_end()
                        return True
                
                if last_error != 0:
                    if time.time() - last_error > 3 and reopen.lost():
                        reopen.bring_back()
                        last_error = 0
                        continue
                    if time.time() - last_error > 30:
                        # Stuck >30s, no phase claimed the screen. Log which
                        # known markers are visible so the cause is traceable.
                        missed = recent_misses()
                        seen = []
                        for k in ("EGObin", "trials", "encounterreward",
                                  "PackChoice", "Move", "shop", "supershop",
                                  "Confirm", "loading"):
                            try:
                                if now.button(k):
                                    seen.append(k)
                            except Exception:
                                # Diagnostic only; never break the loop.
                                pass
                        logging.warning(
                            "main_loop: stuck >30s on floor %d (error=%d), "
                            "no phase handled the screen. Visible markers: "
                            "%s. Running handle_fuckup.",
                            p.LVL, error, seen or "none")
                        if not stuck_dumped:
                            # The screen as it was BEFORE recovery touches it.
                            stuck_dumped = True
                            dump_template_diag(
                                "stuck", "PackChoice", "packconfirm", "forfeit",
                                extra=missed, note="stuck >30s on floor %d" % p.LVL)
                        else:
                            doctor.raise_once(
                                "loading" if seen == ["loading"] else "stuck")
                        handle_fuckup()
                        error += 1
                        # Restart the clock: without this the window stays
                        # expired and every 0.2s pass fires another attempt,
                        # spending all 20 retries in under a minute.
                        last_error = time.time()
                else:
                    last_error = time.time()
        else:
            last_error = 0
            stuck_dumped = False
            doctor.over()

        if error > 20:
            logging.error('We are stuck')
            dump_template_diag(
                "stuck_final", "PackChoice", "packconfirm", "forfeit",
                extra=recent_misses(), note="stuck, giving up on floor %d" % p.LVL)
            doctor.raise_trouble("gave_up")
            if p.ALTF4: close_limbus()
            if p.APP: QMetaObject.invokeMethod(p.APP, "stop_execution", Qt.ConnectionType.QueuedConnection)
            raise StopExecution

        if not ck:
            time.sleep(0.05)


def set_team(team, teams, keywordless):
    if p.HARD: team_list = HARD
    else: team_list = TEAMS

    p.TEAM = [list(team_list.keys())[aff] for aff in list(teams[team]["affinity"])]
    p.TEAM_NAME = teams[team].get("name", "")
    p.NAME_ORDER = teams[team]["affinity_idx"]
    p.DUPLICATES = teams[team]["duplicates"]
    p.GIFTS = [team_list[keyword] for keyword in p.TEAM]

    p.SELECTED = [list(SINNERS.keys())[i] for i in list(teams[team]["sinners"])]
    p.SWAP_EXCLUDE = list(teams[team].get("swap_exclude", []) or [])
    # Keep raw inputs so pack() can rebuild tables on a mid-run difficulty switch.
    p.PRIORITY_INPUT = teams[team]["priority"]
    p.AVOID_INPUT = teams[team]["avoid"]
    p.PICK = generate_packs_pr(p.PRIORITY_INPUT)
    p.IGNORE = generate_packs_av(p.AVOID_INPUT)
    p.PICK_ALL = generate_packs_all(p.PRIORITY_INPUT)

    logging.info(f'Team: {p.TEAM[0]}')
    if "market_gifts" in teams[team]:
        # Skip other teams' gifts: the rotation's tags without theirs.
        take_run_tags(teams[team]["market_gifts"], teams[team]["market_floors"])
        logging.info("Market: %d gift(s) tagged to buy, fuse or uptie for this team.",
                     len({n for tag in ("buy", "fuse", "enhance1", "enhance2")
                          for n in p.MARKET_GIFTS.get(tag) or []}))
    
    difficulty = "HARD" if p.HARD else "NORMAL"
    if p.EXTREME: 
        difficulty = "EXTREME"
        lunar_comp = list(set(["slashmemory", "piercememory", "bluntmemory"]) - set([f"{name.lower()}memory" for name in p.TEAM]))
        stones = [f"stone{i}" for i in range(7)] + lunar_comp
        p.KEYWORDLESS = keywordless | {"lunarmemory": 2} | {gift: 2 for gift in stones}
    else:
        p.KEYWORDLESS = keywordless
    logging.info(f'Difficulty: {difficulty}')


def _logout_windows() -> None:
    """`shutdown /l` to log the user out. Only on clean run-queue finish."""
    try:
        import subprocess
        # DETACHED_PROCESS so we can exit before lsass tears us down;
        # CREATE_NO_WINDOW hides the brief shutdown console.
        flags = 0
        for attr in ("DETACHED_PROCESS", "CREATE_NO_WINDOW"):
            flags |= getattr(subprocess, attr, 0)
        subprocess.Popen(["shutdown", "/l"], creationflags=flags)
        logging.info("Behaviour: log out after completion -> "
                     "shutdown /l dispatched")
    except Exception as exc:
        logging.warning("Logout request failed: %s", exc)


def execute_me(count, count_exp, count_thd, teams, settings, hard, app, warning):
    # `hard` is the run's ultimate difficulty; HARD_FROM_FLOOR is the floor
    # the flip kicks in (1 for plain runs). pack() flips p.HARD at that floor.
    p.HARD_TARGET = bool(hard)
    p.HARD_FROM_FLOOR = int(settings.get('hard_from_floor', 1) or 1)
    p.RUN_SCRIPT = settings.get('run_script', '') or ''
    p.SAIKAI_BATTLE = 0
    p.SAIKAI_S3_ONLY = bool(settings.get('saikai_s3_only', False))
    # Full pick-order count (grid allows up to 12): the kill phase runs until
    # DEPLOYED - 1 allies are down. NOT clamped to a per-battle cap - benched
    # spiders deploy into later battles as earlier ones die, and every one of
    # them has to go.
    p.SAIKAI_DEPLOYED = min(len((teams.get(0) or {}).get("sinners") or []) or 7, 12)
    p.HOLLOW_HEAL = str(settings.get('hollow_heal', '') or '')
    p.HOLLOW_FALLBACK = [str(n) for n in (settings.get('hollow_fallback') or [])]
    p.BOSS_DAMAGE_FLOORS = {int(f) for f in (settings.get('boss_damage_floors') or ())}
    p.STARTER_GIFT = str(settings.get('starter_gift') or '')
    p.SWAP_MAX_ENERGY = bool(settings.get('swap_max_energy', False))
    p.STUCK_FORFEIT = False
    p.FORFEIT_FLOORS = {int(f) for f in (settings.get('forfeit_floors') or ())}

    p.BONUS = int(settings['bonus'])
    p.BANK_LAST = bool(settings.get('bank_last', False))
    p.BANK_RUN = p.NO_MODULES = False
    p.LAST_CARD = bool(settings.get('last_card', False))
    p.RESTART = settings['restart']
    p.ALTF4, p.ALTF4_lux = settings['altf4']
    p.NETZACH = settings['enkephalin']
    p.SKIP = settings['skip']
    p.BUFF = settings['buff']
    p.CARD = settings['card']
    p.WISHMAKING = settings['wishmaking']
    p.WINRATE = settings['winrate']
    p.EXTREME = settings['infinity']
    # Skip flags from the UI Behaviour section; default off.
    p.SKIP_RESTSHOP       = bool(settings.get('skip_restshop', False))
    p.SKIP_GIFT_LIST      = bool(settings.get('skip_ego_check', False))
    p.SKIP_EGO_FUSION     = bool(settings.get('skip_ego_fusion', False))
    p.SKIP_EGO_ENHANCING  = bool(settings.get('skip_ego_enhancing', False))
    p.SKIP_EGO_BUYING     = bool(settings.get('skip_ego_buying', False))
    p.SKIP_EGO_BATTLE     = bool(settings.get('skip_ego_battle', False))
    # Confidence tracing. Also flip the pure detection layer's own flag (it
    # takes no config imports by design) so both matcher paths trace.
    p.DEBUG_MATCH_CONF    = bool(settings.get('debug_matches', False))
    try:
        from .detection import matcher as _matcher
        _matcher.DEBUG_CONF = p.DEBUG_MATCH_CONF
    except Exception:
        pass
    if p.DEBUG_MATCH_CONF:
        logging.info("Debug image matches ON - every template match logs its "
                     "confidence vs threshold (misses included).")
    p.SKIP_SINNER_HEALING = bool(settings.get('skip_sinner_healing', False))
    p.CLAIM_ON_DEFEAT     = bool(settings.get('claim_on_defeat', False))
    # Market: the visit's actions in order (None: the usual ones) and the
    # shelf refreshes of its Buy.
    acts = settings.get('market_actions')
    p.MARKET_ACTIONS = ([str(a) for a in acts]
                        if isinstance(acts, (list, tuple)) else None)
    p.MARKET_REFRESH_COUNT      = int(settings.get('market_refresh_count', 0) or 0)
    p.MARKET_REFRESH_UNTIL_COST = bool(settings.get('market_refresh_until_cost', False))
    p.BUY_EGO_FUEL              = bool(settings.get('buy_ego_fuel', False))
    p.LOGOUT_ON_FINISH    = bool(settings.get('logout_on_finish', False))
    # Pack search: when False, pack() takes a single non-refreshing pick.
    p.PACK_SEARCH         = bool(settings.get('pack_search', True))
    # General-tab numeric inputs.
    p.RETRY_COUNT         = int(settings.get('retry_count', 0) or 0)
    _pr = settings.get('pack_refreshes', 7)
    p.PACK_REFRESHES      = int(_pr) if _pr is not None else 7
    # Pack Search fallback: per-floor pack to hunt in the search window
    # when it is not on offer.
    p.PACK_SEARCH_FLOORS = {
        int(k): str(v)
        for k, v in (settings.get('pack_search_floors') or {}).items() if v
    }

    # Skill Replacement. REPEATS holds each swap's count for one run, and
    # every run spends its own copy (start_skill_swaps); per-visit counters
    # reset so nothing leaks across runs.
    sr_cfg = settings.get('skill_replace', {}) or {}
    p.SKILL_REPLACE_ACTIVE = {n for n in (sr_cfg.get('active') or [])}
    p.SKILL_REPLACE_ORDER = {
        n: list(order)
        for n, order in (sr_cfg.get('order') or {}).items()
    }
    p.SKILL_REPLACE_REPEATS = {
        n: dict(caps)
        for n, caps in (sr_cfg.get('repeats') or {}).items()
    }
    start_skill_swaps()
    p.SKILL_REPLACE_SKIP_FLOORS = {int(f) for f in (sr_cfg.get('skip_floors') or [])}
    p.SKILL_REPLACE_USED_THIS_SHOP = 0
    p.SKILL_REPLACE_SINNERS_THIS_SHOP = set()

    # Luxcavation difficulty / stage; defaults match the UI defaults.
    try:
        p.LUX_THD_DIFFICULTY = int(settings.get("lux_thd_difficulty", 40) or 40)
    except (TypeError, ValueError):
        p.LUX_THD_DIFFICULTY = 40
    try:
        p.LUX_EXP_STAGE = int(settings.get("lux_exp_stage", 6) or 6)
    except (TypeError, ValueError):
        p.LUX_EXP_STAGE = 6
    p.LUX_SKIP_EXP = bool(settings.get("lux_skip_exp", False))
    p.LUX_SKIP_THD = bool(settings.get("lux_skip_thd", False))
    # Global input settings (Settings page), injected by the run coordinator.
    p.MOUSE_SPEED = int(settings.get('mouse_speed', 100) or 100)
    p.MACRO_PROFILE = str(settings.get('macro_profile', 'SAFE') or 'SAFE').upper()
    p.MACRO_RHYTHM = bool(settings.get('rhythm', True))
    p.GIFT_SEARCH = [str(n) for n in (settings.get('gift_search') or [])][:3]
    p.MARKET_GIFTS = dict(settings.get('market_gifts') or {})
    p.MARKET_FLOORS = {int(k): dict(v) for k, v in
                       (settings.get('market_floors') or {}).items()}
    if p.RUN_SCRIPT == "saikai_ryoshu":
        p.BUY_EGO_FUEL = True           # its tier 4 crafts need it
    snapshot_runwide()
    p.APP = app
    p.WARNING = warning

    if count == -1: count = 9999
    logging.info('Script started')
    tele.reset()
    tele.phase("Starting")
    try:
        # A new run measures the window afresh, so a size that is still
        # wrong is reported again instead of only once per session.
        gui._advised_window_size = None
        gui.set_window()
        doctor.begin_run()
        envcheck.run_start_check()
        lux_keys = [key for key in teams.keys() if key >= 7]
        team_keys = [key for key in teams.keys() if key < 7]

        if lux_keys:
            tele.phase("Luxcavation")
            grind_lux(count_exp, count_thd, teams)
            if team_keys and p.APP: QMetaObject.invokeMethod(p.APP, "lux_hide", Qt.ConnectionType.QueuedConnection)
            elif p.ALTF4_lux:
                close_limbus()
            
        if team_keys:
            rotator = cycle(team_keys)
            keywordless = settings['keywordless']

            for i in range(count):
                team = next(rotator)

                logging.info(f'Iteration {i}')
                tele.run(i + 1, count)
                tele.phase("Mirror Dungeon")
                # Reset per-run counters so the dungeon_end recap reflects THIS run.
                p.RUN_START_TIME = time.time()
                p.RUN_FLOORS_ENTERED = 0
                p.RUN_SHOP_VISITS = 0
                p.RUN_SKILL_REPLACES = 0
                p.RUN_BATTLES_WON = 0
                p.RUN_BATTLES_LOST = 0
                p.RUN_EVENTS_HANDLED = 0
                p.BANK_RUN = p.BANK_LAST and i == count - 1
                completed = False
                defeats = 0
                while not completed:
                    # Fresh per-attempt counters: a defeat retry is a brand
                    # new dungeon, so the SAIKAI evade phase, battle
                    # numbering, and the end-of-run gift scan all start
                    # over with it.
                    p.SAIKAI_BATTLE = 0
                    # Stale from the LAST run otherwise; the SAIKAI solo gate
                    # reads it before the first move screen refreshes it.
                    p.DEAD = 0
                    p.RUN_GIFTS_SCANNED = False
                    p.FROM_LOBBY = False
                    p.EARLIER_CLAIMS = 0
                    p.CUSTOM_ENHANCE_DONE = {}
                    p.UPTIE_SHORT = {}
                    p.CUSTOM_FUSE_DONE = set()
                    p.RUN_BOUGHT = set()
                    p.RUN_SPENT = set()
                    p.GIFT_SEARCH_OVER = False
                    p.FORFEITED = p.FORFEIT_MAP_TRIES = 0
                    p.PAST_FLOOR_5 = False
                    p.HARD = p.HARD_TARGET and p.HARD_FROM_FLOOR <= 1
                    start_skill_swaps()
                    p.RUN_HELD = set()
                    p.LVL, p.NODE_KIND, p.FLOOR_PACK = 1, "", ""
                    p.PACK_STUCK = {"level": None, "fails": 0}
                    try:
                        set_team(team, teams, keywordless)
                        if hollow_run():
                            hollow_run().begin_run()
                        elif p.RUN_SCRIPT == "mao":
                            from .mao import begin_run
                            begin_run()
                        elif p.RUN_SCRIPT == "thrill":
                            from .thrill import begin_run
                            begin_run()
                        # Convert/bank enkephalin at the lobby BEFORE the run starts.
                        if p.NETZACH: check_enkephalin()
                    except gui.PauseException as e:
                        # Stop/focus-loss during pre-run lobby steps lands here
                        # (set_team/check_enkephalin run outside main_loop's
                        # own pause handling).
                        pause(e.window)
                        continue
                    run_t0 = time.time()
                    completed = _play()
                    finish_gift_scan()      # the last shop's shelf, named off the shop
                    tele.run_result(completed, duration=time.time() - run_t0,
                                    team=(p.TEAM[0] if p.TEAM else ""),
                                    mode="mirror", forfeited=p.FORFEITED)
                    late_gift_scan()        # still being named: they follow the record
                    if p.NO_MODULES:
                        _out_of_modules()
                    if not completed:
                        # "Retry count on defeat" (General tab): 0 keeps the
                        # historical retry-forever; N gives up after N retries
                        # and moves to the next iteration.
                        defeats += 1
                        cap = int(getattr(p, "RETRY_COUNT", 0) or 0)
                        if cap and defeats > cap:
                            logging.warning(
                                "Defeated %d time(s) - retry cap (%d) "
                                "reached, moving to the next run.",
                                defeats, cap)
                            break

            if p.ALTF4:
                close_limbus()
            if getattr(p, "LOGOUT_ON_FINISH", False):
                _logout_windows()
    except (StopExecution, gui.PauseException):
        # PauseException leaking here means a Stop/focus-loss from a spot
        # without its own handler; treat as a clean stop, not an error.
        return
    except ZeroDivisionError: # game not launched
        raise RuntimeError("Launch Limbus Company!")

    QMetaObject.invokeMethod(p.APP, "stop_execution", Qt.ConnectionType.QueuedConnection)
    return


def convert_enkephalin_only(app=None, warning=None):
    """Single-shot Convert Enkephalin task for the scheduler."""
    p.APP = app
    p.WARNING = warning
    logging.info("Convert Enkephalin task started")
    tele.reset()
    tele.phase("Converting")
    try:
        gui._advised_window_size = None
        gui.set_window()
        check_enkephalin()
    except (StopExecution, gui.PauseException):
        return
    except Exception as exc:
        logging.warning("Convert Enkephalin failed: %s", exc)
        if callable(warning):
            try:
                warning(f"Convert Enkephalin: {exc}")
            except Exception:
                pass
    finally:
        if p.APP is not None:
            QMetaObject.invokeMethod(
                p.APP, "stop_execution",
                Qt.ConnectionType.QueuedConnection)

