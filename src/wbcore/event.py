from .utils.utils import *
from .utils.utils import _prune_diag_dumps, _write_png
from .hollow import ROSTER, hollow_run

PROBS = ["VeryHigh", "High", "Normal", "Low", "VeryLow"]

# Choice titles taken over the E.G.O text rule: the "I've failed to protect
# others, too." option of the Sinking-check event (owner, 2026-10-19), and
# "Move on without resting." to the fairy on its branch, whose first choice
# leads to a fight or to 20 HP and SP lost for no gift (owner, 2026-12-25).
favorites = ["chicken", "factory", "failedprotect", "moveon"]

# Titles of answers that heal everybody's SP: "I know we'll do fine. Like we
# always do." in the storage room by 10, and "We don't live in a binary world
# defined only by good and evil." to the magical girl by 20 once its check is
# passed. The gunner of these runs goes to a boss with no SP, so there the
# answer below is taken, which gives a gift as well.
_HEAL_SP = ("choice_dofine", "choice_binary")
_NO_SP_RUNS = ("bullet", "ideal")

# A choice whose outcome reads "Win the battle" starts a fight and is taken
# only when no other choice takes. Its bar sits under the E.G.O lines': a
# false hit only passes a choice over, a miss sent a solo Faust into the
# Drifting Fox fight on Line 2.
_WIN_CONF = 0.8
_SAME_CHOICE = 80              # px between two lines of one choice
_CHOICE_ROWS = (316, 520, 730)
_CHOICE_END = 1690             # x at their right end, where they are clicked
_BESIDE = (1800, 520)          # where the pointer waits for them, on none
_UNDER_ROW = (1250, 1062)      # and for the row of sinners
_GONE_FOR = 1.5                # s without the event's banner that mean its end
_choice_frame = None

# Sinner-check selection frame detection. The selected portrait wears a bright
# orange frame; a colour mask over the slot box PERIMETER band (portrait art
# inside the hex is excluded) counts its pixels. Thresholds bias bright: the
# bronze frame every slot wears is darker and less saturated than the glow.
_CHECK_RING_HALF = 52     # half-size of the sampled slot box
_CHECK_RING_BAND = 12     # perimeter band thickness
_CHECK_RING_HSV_LO = (8, 140, 190)
_CHECK_RING_HSV_HI = (30, 255, 255)
_CHECK_RING_MIN = 120     # orange band pixels that count as "selected"


def _label_scores(cx, cy, half_w=50):
    """Every tier's confidence on the label strip centred at (cx, cy). It is
    narrow enough to keep the neighbour's label out."""
    reg = (max(0, int(cx - half_w)), max(0, int(cy - 18)), 2 * half_w, 36)
    out = {}
    for pr in PROBS:
        try:
            out[pr] = LocateGray.get_conf(PTH[pr], region=reg)
        except Exception:
            out[pr] = 0.0
    return out


# Sinner slots along the portrait row: 12 evenly spaced, first centre at
# x0+75 and last at x0+w-55 (measured from live picks: 117..1258 at FHD).
_SLOT_COUNT = 12
# Below this, a per-slot label read is treated as unknown (tried last).
_SLOT_LABEL_MIN = 0.55
# A label this sure means the row is there. On the empty band, and while the
# row slides up, every slot reads 0.6 at most.
_SLOT_LABEL_SURE = 0.7
_ROW_TIMEOUT = 3.0


def _slot_tiers():
    """[(x, portrait_y, tier|None, score)] for each sinner slot, left to
    right, read from the slot's own label strip."""
    x0, y0, w, hb = REG["probs"]
    step = (w - 130) / (_SLOT_COUNT - 1)
    ly = y0 + hb // 2
    out = []
    for i in range(_SLOT_COUNT):
        x = int(x0 + 75 + i * step)
        scores = _label_scores(x, ly)
        tier = max(scores, key=scores.get)
        best = scores[tier]
        out.append((x, ly + 62, tier if best >= _SLOT_LABEL_MIN else None, best))
    return out


def _read_check_row():
    """The sinner slots with their odds as soon as the row stands: two looks
    that read the same. What there is after _ROW_TIMEOUT otherwise."""
    start, last = time.time(), None
    while True:
        slots = _slot_tiers()
        read = [tier if score >= _SLOT_LABEL_SURE else None for _x, _y, tier, score in slots]
        if any(read) and read == last:
            return slots
        if time.time() - start > _ROW_TIMEOUT:
            logging.info("Event check: no row of labels within %.0f s - going by "
                         "what is there.", _ROW_TIMEOUT)
            return slots
        last = read
        time.sleep(0.03)


def _in_order(slots):
    """The slots as they are tried: the best odds first, of equals somebody
    who stays out of the fights, then the nearest to Commence. The sinner a
    run is lost without comes last, because a failed check can cost all of
    their HP (a gift event on Miracle in District 20 BokGak, 2026-12-26)."""
    if p.RUN_SCRIPT == "saikai_ryoshu":
        from .saikai import KEY as key
    else:
        key = getattr(hollow_run(), "KEY", ())
    who = dict(zip(sorted(x for x, *_rest in slots), ROSTER))
    return sorted(slots, key=lambda slot: (
        who.get(slot[0]) in key,
        PROBS.index(slot[2]) if slot[2] in PROBS else len(PROBS),
        who.get(slot[0]) in p.SELECTED[:7], -slot[0]))


def _check_ring_count(cx, cy):
    """Orange selection-frame pixels in the perimeter band of the slot box
    centred at (cx, cy); -1 when the capture fails."""
    r = _CHECK_RING_HALF
    try:
        img = screenshot(region=(int(cx - r), int(cy - r), 2 * r, 2 * r))
        if img is None or getattr(img, "size", 0) == 0:
            return -1
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, _CHECK_RING_HSV_LO, _CHECK_RING_HSV_HI)
        b = _CHECK_RING_BAND
        inner = mask[b:-b, b:-b]
        return int(mask.sum() // 255) - int(inner.sum() // 255)
    except Exception:
        return -1

# Extra orange the selection glow adds over a slot's resting state. A static
# red portrait border reads ~160 whether or not it is selected, so an absolute
# threshold false-fires "already selected"; the glow instead makes the ring
# JUMP by this much after a real click.
_CHECK_RING_JUMP = 70


def _click_select(px, py, tries=3):
    """Click a sinner slot and confirm the selection glow actually appeared.
    Requires the ring to clear the floor AND jump from its pre-click value, so
    a red border (flat ~160) never passes while a real selection (jumps to
    250+) does. Handles the toggle case: clicking an already-selected sinner
    de-selects it, and the next click re-selects. Returns the ring on success,
    else None."""
    before = _check_ring_count(px, py)
    for _ in range(tries):
        win_click((px, py), delay=0)
        until = time.time() + 0.4
        while True:
            time.sleep(0.05)
            after = _check_ring_count(px, py)
            if after >= _CHECK_RING_MIN and after - before >= _CHECK_RING_JUMP:
                return after
            if time.time() >= until:
                break
        before = after
    return None


def is_choice_made():
    connection()
    return wait_while_condition(lambda: now.button("choices"), interval=0.1, timer=1.5)


def _lines(stem, conf):
    """Centres of every match of `stem` among the choices, top first."""
    boxes = LocateGray.locate_all(PTH[stem], region=REG["textEGO"], conf=conf)
    return sorted(((x + w // 2, y + h // 2) for x, y, w, h in boxes),
                  key=lambda c: c[1])


def _near(y, ys):
    return any(abs(y - other) < _SAME_CHOICE for other in ys)


def _row(y):
    """The choice row a line at height `y` belongs to."""
    return min(range(len(_CHOICE_ROWS)), key=lambda i: abs(_CHOICE_ROWS[i] - y))


def _take(y, what, seen):
    win_click((_CHOICE_END, y), delay=0)
    if not is_choice_made():
        return False
    logging.info("Event choice: %s at y %d. %s", what, y, seen)
    return True


def _choose():
    """Take a choice; True once one took. In order: a new gift, a gift level
    up, a favourite title, an E.G.O gift (the team keyword's first), then
    the rows top down. A choice that reads "Win the battle" is passed over
    while any other is left."""
    global _choice_frame
    try:
        _choice_frame = screenshot((0, 0, 1920, 1080))
    except Exception:
        _choice_frame = None
    battles = [y for _x, y in _lines("textWIN", _WIN_CONF)]
    every = _lines("textEGO", 0.85)
    egos = [pt for pt in every if not _near(pt[1], battles)]
    keyword = [y for aff in p.TEAM for _x, y in _lines(f"{aff.lower()}_choice", 0.85)]
    ys = lambda points: "/".join(str(y) for y in points) or "none"
    seen = "Seen E.G.O at y %s, %s at y %s, Win the battle at y %s (best %.2f)." % (
        ys([y for _x, y in every]), "/".join(p.TEAM), ys(keyword), ys(battles),
        LocateGray.get_conf(PTH["textWIN"], region=REG["textEGO"]))
    for stem, what in (("textNew", "a new gift"), ("textLvl", "a gift level up")):
        for _x, y in _lines(stem, 0.9):
            if not _near(y, battles) and _take(y, what, seen):
                return True
    if p.RUN_SCRIPT in _NO_SP_RUNS:
        for _x, y in (line for title in _HEAL_SP for line in _lines(title, 0.9)):
            below = _CHOICE_ROWS[_row(y) + 1:]
            if below and _take(below[0], "the answer without SP", seen):
                return True
    if any(now_click.button(f"choice_{favorite}", "textEGO") for favorite in favorites) and is_choice_made():
        logging.info("Event choice: a favourite title. %s", seen)
        return True
    keyed = [pt for pt in egos if _near(pt[1], keyword)]
    if keyed and _take(keyed[0][1], "the E.G.O gift with the team keyword", seen):
        return True
    if egos and _take(egos[0][1], "the top E.G.O gift", seen):
        return True
    fights = {_row(y) for y in battles}
    for i, y in sorted(enumerate(_CHOICE_ROWS), key=lambda row: row[0] in fights):
        fight = i in fights
        if _take(y, "row %d%s" % (i + 1, ", a battle" if fight else ""), seen):
            if fight:
                logging.warning("Event choice: no other choice took; the battle stands.")
            return True
    return False


def _battle_started():
    """A choice that ended in a fight: say so once, and keep the frame it
    was taken from beside the other screen dumps."""
    global _choice_frame
    frame, _choice_frame = _choice_frame, None
    if frame is None:
        return
    logging.warning("Event: the choice led to a battle.")
    folder = debug_dir()
    path = os.path.join(folder, "diag_event_battle_%s.png" % time.strftime("%Y%m%d_%H%M%S"))
    if _write_png(path, frame):
        logging.warning("Event: the choices it was taken from are in %s.", path)
        _prune_diag_dumps(folder)


def event():
    global _choice_frame
    if not now.button("event"): return False
    _choice_frame = None
    p.RUN_EVENTS_HANDLED = int(getattr(p, "RUN_EVENTS_HANDLED", 0) or 0) + 1
    logging.info("event: entered (run event-count now %d)",
                 p.RUN_EVENTS_HANDLED)
    start_time = time.time()
    gone = None        # since when the banner has not been there
    check_stalls = 0   # consecutive check passes with no verified selection
    # Space passes the text as SKIP does. The pointer waits beside the choices
    # until one is taken, then where SKIP, Proceed and Continue come up.
    waiting = True
    while True:
        if time.time() - start_time > 100: return False
        if p.LIMBUS_NAME not in (win := gui.getActiveWindowTitle()) and pause(win):
            raise Interrupted("Limbus was opened again")

        if gone is None: gui.press("space")
        if now.button("choices"):
            if _choose():
                waiting = False
                continue
            raise RuntimeError
        if not waiting or time.time() - start_time > 4:
            now_click.button("skip")
        elif gone is None and win_get_position()[0] < _BESIDE[0] - 60:
            win_moveTo(*_BESIDE, tsize=(20, 60))

        now_click.button("Proceed")
        if now_click.button("CommenceBattle"):
            _battle_started()
        now_click.button("Commence")

        if now.button("check"):
            # Each click is verified against the orange selection frame: an
            # unselectable sinner never lights up, and an ignored click leaves
            # the game's default pick in place.
            win_moveTo(*_UNDER_ROW, tsize=(40, 10))
            slots = _in_order(_read_check_row())
            logging.info("Event check: the odds are %s.",
                         ", ".join(tier or "?" for _x, _y, tier, _score in sorted(slots)))
            picked = False
            for px, py, tier, score in slots:
                ring = _click_select(px, py, tries=2 if score >= _SLOT_LABEL_SURE else 1)
                if ring is not None:
                    picked = True
                    logging.info("Event check: picked the %s-odds sinner at (%d, %d) "
                                 "(ring %d).", tier or "unlabelled", px, py, ring)
                    break
            if picked:
                check_stalls = 0
            else:
                # Nothing verified anywhere. Usually a transition/outcome
                # frame that still matched the check template: do NOT click
                # blind on it, let the outer loop take a fresh look. Only
                # after repeated whole-pass failures fall back to the old
                # unverified behaviour so the event can never brick.
                check_stalls += 1
                if check_stalls < 2:
                    logging.warning("Event check: nothing verified - waiting "
                                    "for a cleaner frame.")
                else:
                    px, py, tier, _score = slots[0]
                    logging.warning("Event check: selection never verified - "
                                    "blind click on the %s slot at (%d, %d).",
                                    tier or "unlabelled", px, py)
                    win_click((px, py), delay=0)
                    picked = True
            if picked:
                win_moveTo(1698, 972, tsize=(30, 10))       # it is about to come up there
                click.button("Commence")
                wait_while_condition(lambda: now.button("check"),
                                     interval=0.1, timer=2.5)
                # Belt-and-suspenders: if Commence did not clear the check
                # screen, the "selection" never took (a stale ring reading),
                # so DON'T call it done - count it as a stall so the next pass
                # escalates instead of pressing Commence forever.
                if now.button("check"):
                    check_stalls += 1
                    logging.warning("Event check: Commence did not advance "
                                    "(stall %d) - retrying.", check_stalls)
        
        if now_click.button("Continue"):
            connection()
            return True

        # The banner is hidden for a moment between two pages of an event. Gone
        # for longer, the event has closed without a Continue that reads.
        if now.button("event"):
            gone = None
        elif gone is None:
            gone = time.time()
        elif time.time() - gone > _GONE_FOR:
            return True
        else:
            time.sleep(0.05)