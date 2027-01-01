from .utils.utils import *
from .battle import fight
from .utils import reopen

def is_full(shift):
    # Green-pixel count in the convertible-enkephalin bar (bottom-left).
    # The old single-pixel probe at (530,1003) sat in a dark gap and always read dark.
    region = (460 - shift, 1004, 28, 16)
    image = screenshot(region=region)
    b = image[:, :, 0].astype(int)
    g = image[:, :, 1].astype(int)
    r = image[:, :, 2].astype(int)
    green = (r <= 60) & (g >= 150) & (b <= 160) & (g > r + 80) & (g > b + 40)
    count = int(green.sum())
    result = count >= 20
    logging.debug("enkephalin is_full(shift=%d): green_px=%d in region %s -> %s",
                  shift, count, region, result)
    return result

def _module_to_be_had():
    """Whether the convert window's Confirm is lit. With too little enkephalin
    for a module it is grey, beside a Cancel that never is."""
    face = lambda x: float(np.percentile(screenshot(region=(x - 92, 784, 184, 34)), 80))
    return face(1144) > 0.8 * face(778)

def check_enkephalin(shift=0):
    # If enkephalin is convertible, click through the convert-to-modules dialog.
    logging.debug("check_enkephalin(shift=%d) running", shift)
    clear_lobby()
    if not is_full(shift=shift):
        logging.debug("enkephalin not detected as convertible -> skip")
        return

    logging.info("Converting enkephalin to modules")
    try:
        ClickAction((601 - shift, 1004), ver="ConfirmInvert.1").execute(click)
        wait_still((700, 440, 520, 380), timer=1, looks=2)
        if _module_to_be_had():
            win_click(1208, 496)
            Action("ConfirmInvert.1", ver="connecting").execute(click)
            connection()
            wait_while_condition(_module_to_be_had, interval=0.05, timer=1)
        else:
            logging.info("Not enough enkephalin for a module.")
        gui.press("esc")
        wait_while_condition(lambda: now.button("ConfirmInvert.1"), interval=0.05, timer=1)
        time.sleep(0.45)                # the menu takes no click before the window is out
    except RuntimeError as exc:
        # Back out instead of killing the run, with a picture of where the
        # convert stopped.
        logging.warning("Enkephalin convert failed: %s; backing out.", exc)
        dump_template_diag("enkephalin", "ConfirmInvert.1", "connecting",
                           note="enkephalin convert: %s" % exc)
        try:
            gui.press("esc")
        except Exception:
            pass

# Difficulty (20/30/40/50/60) -> PTH stem for the Thread Lux level card.
_THD_LEVEL_TEMPLATES = {
    20: "lux_lv20",
    30: "lux_lv30",
    40: "lux_lv40",
    50: "lux_lv50",
    60: "lux_lv60",
}

# Stage (1..10) -> PTH stem for the EXP Lux stage card.
_EXP_STAGE_TEMPLATES = {n: f"lux_stage{n}" for n in range(1, 11)}


def _setup_lux_consecutive_batch(remaining: int, chevron_box=None) -> int:
    """Configure the consecutive-battle popup; returns the batch size (1..10).

    Popup starts at 1. Cheapest path: add (T-1) times for small T, or add10
    then reduce (10-T) for large T. Break-even at T=6. EXP passes the target
    card's `chevron_box` so the popup opens on exactly that card; Thread omits
    it and the first on-screen chevron is used.
    """
    if remaining <= 1:
        return 1
    batch = min(10, remaining)

    if chevron_box is not None:
        # EXP: open the popup on the card we already located.
        # lux_consecutive2 matches the "Consecutive Battle xN" text; the
        # expand arrow sits just RIGHT of that text. Clicking the text centre
        # does nothing - we must click the arrow to open the count popup.
        ccx = chevron_box[0] + chevron_box[2] + 18
        ccy = chevron_box[1] + chevron_box[3] // 2
        logging.info("Lux: opening popup - click arrow at (%d,%d) box=%s.",
                     ccx, ccy, tuple(chevron_box))
        win_click(ccx, ccy)
        time.sleep(0.6)
    else:
        # Thread: only one card, first match is fine. EXP and Thread use
        # different chevron art, so probe both variants.
        candidates = [name for name in ("lux_consecutive", "lux_consecutive2")
                      if name in PTH]
        if not candidates:
            logging.warning("Lux: no consecutive-battle template registered - "
                            "cannot batch; running 1 at a time.")
            return 1
        matched = _tap_first_match(candidates, conf=0.85, wait=3.0)
        if matched is None:
            logging.warning("Lux: consecutive-battle button not found via any "
                            "registered template (%s); running 1 at a time.",
                            ", ".join(candidates))
            return 1
        logging.info("Lux: consecutive-battle popup opened via %s.", matched)
    time.sleep(0.5)

    # Bound the +/- search to this card's control row (EXP); Thread has one
    # card, so the whole frame is fine. We click the single best match in the
    # region, so the expand arrow can't beat the real green +.
    if chevron_box is not None:
        ccx = gui.center(chevron_box)[0]
        ctop, ch = chevron_box[1], chevron_box[3]
        left = max(0, ccx - _BADGE_DX)
        region = (left, max(0, ctop - 25), _EXP_CARD_WIDTH, ch + 80)
    else:
        region = (0, 0, 1920, 1080)

    cost_add = batch - 1                  # path A
    cost_jump = 1 + (10 - batch)          # path B (add10 + reduce)

    if cost_jump < cost_add and "lux_add10" in PTH:
        # Path B: jump to 10, then trim down.
        if not _tap_best_in_region("lux_add10", region, 0.80):
            logging.warning("Lux: add10 missed; falling back to add path.")
            cost_jump = 999
        else:
            time.sleep(0.2)
            for _ in range(10 - batch):
                if not _tap_best_in_region("lux_reduce", region, 0.80):
                    logging.warning("Lux: reduce missed mid-set; batch may "
                                    "run fewer than %d.", batch)
                    break
                time.sleep(0.15)
            logging.info("Lux: consecutive batch set to %d via add10+reduce.",
                         batch)
            return batch

    # Path A: add (batch - 1) times.
    for _ in range(cost_add):
        if not _tap_best_in_region("lux_add", region, 0.80):
            logging.warning("Lux: add missed mid-set; batch may run fewer "
                            "than %d.", batch)
            return batch
        time.sleep(0.15)
    logging.info("Lux: consecutive batch set to %d via add x%d.",
                 batch, cost_add)
    return batch


# Confidence floor for the 40px popup chevrons (add / add10 / reduce); they
# score ~0.73, below the 0.85 default.
_LUX_BUTTON_CONF = 0.70


def _tap_lux_button(name: str, conf: float = 0.85, wait: float = 2.0,
                    region=None) -> bool:
    """Locate `name` (RGB) at `conf` and click its centre. `region` bounds the
    search so the lax conf needed for the 40px +/- chevrons can't false-match
    far-off UI (e.g. the sidebar)."""
    if name not in PTH:
        return False
    deadline = max(1, int(wait * 5))
    box = None
    for _ in range(deadline):
        box = LocateRGB.locate(PTH[name], region=region, conf=conf)
        if box:
            break
        time.sleep(0.2)
    if not box:
        return False
    cx, cy = gui.center(box)
    logging.info("Lux: tapped %s at (%d,%d) box=%s.", name, cx, cy, tuple(box))
    win_click(cx, cy)
    return True


def _tap_best_in_region(name: str, region, min_conf: float,
                        wait: float = 2.0) -> bool:
    """Click the SINGLE best match of `name` inside `region` (highest
    correlation, not first-above-threshold), so a weak look-alike like the
    expand arrow can't win over the real, high-scoring button (e.g. green +)."""
    if name not in PTH:
        return False
    tmpl = cv2.imread(PTH[name])
    if tmpl is None:
        return False
    comp = p.WINDOW[2] / 1920
    if comp != 1:
        tmpl = cv2.resize(tmpl, None, fx=comp, fy=comp,
                          interpolation=cv2.INTER_AREA)
    inv = 1920 / p.WINDOW[2]
    th, tw = tmpl.shape[:2]
    for _ in range(max(1, int(wait * 5))):
        crop = screenshot(region=region)
        if (crop is not None and crop.ndim == 3
                and crop.shape[0] >= th and crop.shape[1] >= tw):
            crop = crop[:, :, :3]
            _, raw, _, loc = cv2.minMaxLoc(
                cv2.matchTemplate(crop, tmpl, cv2.TM_CCOEFF_NORMED))
            conf = (raw + 1) / 2          # match the codebase's conf scale
            if conf >= min_conf:
                cx = int(region[0] + (loc[0] + tw / 2) * inv)
                cy = int(region[1] + (loc[1] + th / 2) * inv)
                logging.info("Lux: tapped %s at (%d,%d) conf=%.3f.",
                             name, cx, cy, conf)
                win_click(cx, cy)
                return True
        time.sleep(0.2)
    return False


def _tap_first_match(names: list, conf: float, wait: float):
    """Probe every template each tick; click whichever matches first.
    Avoids the flat per-variant wait of a sequential loop."""
    candidates = [n for n in names if n in PTH]
    if not candidates:
        return None
    deadline = max(1, int(wait * 5))
    for _ in range(deadline):
        for name in candidates:
            box = LocateRGB.locate(PTH[name], conf=conf)
            if box:
                win_click(*gui.center(box))
                return name
        time.sleep(0.2)
    return None


# EXP stage badges read "STAGE 0N". The "STAGE" word and leading "0" are
# identical across cards, so matching the whole badge (or even the "0N" row)
# barely separates 5 from 9 or 6 from 8. We match only the UNITS digit - the
# sole discriminator - and anchor the crop to the card's consecutive chevron,
# a digit-independent landmark a fixed distance right of the badge, so the read
# is never biased toward the stage we happen to be looking for.
_BADGE_DX = 181          # chevron centre_x - this = badge crop left
_BADGE_CROP_W = 130
_BADGE_TOP = 255
_BADGE_CROP_H = 110
# Units-digit sub-rectangle of each STAGE template, as fractions (tuned to
# maximise the worst-case margin between confusable digits across captures).
_DIGIT_Y0, _DIGIT_Y1 = 0.50, 0.97
_DIGIT_X0, _DIGIT_X1 = 0.55, 0.97
# A two-digit badge ("STAGE 10") has no leading zero: its whole digits row
# is the discriminator and is read first, since its "0" alone reads as an 8.
_TWO_DIGIT_STAGES = {10}
_TWO_DIGIT_X0 = 0.03
_TWO_DIGIT_CONF = 0.88
_BADGE_IN_CROP = 26      # the badge's left edge sits this far into the crop
# A units digit counts only when it is clear: FHD captures read 0.99 with
# the runner-up at 0.91 or less, a 1366 window about 0.95 against 0.91. A
# scaled or shifted window puts the digits elsewhere in the crop, and a
# guess there enters the wrong stage.
_DIGIT_CONF = 0.85
_DIGIT_MARGIN = 0.02

_STAGE_DIGIT_CACHE: dict[str, object] = {}
_STAGE_WORD_CACHE: dict = {}
_LAST_READ: dict = {"best": None, "next": None}


def _stage_units_digit(name: str, two_digit: bool = False):
    if name not in _STAGE_DIGIT_CACHE:
        sub = None
        if name in PTH:
            t = cv2.imread(PTH[name])
            if t is not None:
                h, w = t.shape[:2]
                x0 = _TWO_DIGIT_X0 if two_digit else _DIGIT_X0
                sub = t[int(h * _DIGIT_Y0):int(h * _DIGIT_Y1),
                        int(w * x0):int(w * _DIGIT_X1)]
        _STAGE_DIGIT_CACHE[name] = sub
    return _STAGE_DIGIT_CACHE[name]


def _read_stage_crop(crop):
    """The stage a badge crop shows: a two-digit row when it is there, else
    the best-scoring units digit (1..9) when it is clear; None when nothing
    reads well enough to act on."""
    _LAST_READ.update(best=None, next=None)
    if crop is None or getattr(crop, "ndim", 0) != 3:
        return None
    crop = crop[:, :, :3]
    if crop.shape[:2] != (_BADGE_CROP_H, _BADGE_CROP_W):
        # The capture is at window scale; the templates are FHD cuts.
        crop = cv2.resize(crop, (_BADGE_CROP_W, _BADGE_CROP_H),
                          interpolation=cv2.INTER_CUBIC)
    scores = {}
    for n, name in _EXP_STAGE_TEMPLATES.items():
        two = n in _TWO_DIGIT_STAGES
        sub = _stage_units_digit(name, two)
        if sub is None or crop.shape[0] < sub.shape[0] or crop.shape[1] < sub.shape[1]:
            continue
        c = float(cv2.matchTemplate(crop, sub, cv2.TM_CCOEFF_NORMED).max())
        if c != c:
            c = -1.0                      # a flat crop: no correlation at all
        if two:
            if c >= _TWO_DIGIT_CONF:
                _LAST_READ.update(best=(n, c))
                return n
            continue
        scores[n] = c
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    best_n, best_c = ranked[0]
    runner = ranked[1] if len(ranked) > 1 else None
    _LAST_READ.update(best=ranked[0], next=runner)
    if best_c < _DIGIT_CONF or (runner and best_c - runner[1] < _DIGIT_MARGIN):
        return None
    return best_n


def _read_note() -> str:
    """The scores behind the last read, for the log."""
    best, runner = _LAST_READ.get("best"), _LAST_READ.get("next")
    if not best:
        return ""
    note = " (%d at %.2f" % best
    if runner:
        note += ", next %d at %.2f" % runner
    return note + ")"


def _badge_crop(x0: int):
    try:
        return screenshot(region=(max(0, int(x0)), _BADGE_TOP, _BADGE_CROP_W,
                                  _BADGE_CROP_H))
    except Exception:
        return None


def _read_card_stage(chevron_cx: int):
    """Read the STAGE digit of the card whose chevron centre is at chevron_cx:
    the badge templates slide inside a chevron-anchored crop."""
    return _read_stage_crop(_badge_crop(chevron_cx - _BADGE_DX))


def _stage_word():
    """The STAGE word, the top of any badge template: the anchor for a card
    that has no consecutive bar yet (a stage before its first clear)."""
    if "tpl" not in _STAGE_WORD_CACHE:
        t = cv2.imread(PTH["lux_stage8"]) if "lux_stage8" in PTH else None
        _STAGE_WORD_CACHE["tpl"] = None if t is None else t[:int(t.shape[0] * 0.46), :]
    return _STAGE_WORD_CACHE["tpl"]


# Drag gestures to pull an off-screen EXP stage card into view.
_EXP_DRAG_Y = 540
_EXP_DRAG_LEFT = 400
_EXP_DRAG_RIGHT = 1400
# A fast flick reads as an inertial swipe past multiple stages; ~1.2s reads as a deliberate drag.
_EXP_DRAG_DURATION = 1.2
_EXP_DRAG_POST_SETTLE = 0.3
_EXP_DRAG_INTER_GAP = 0.1


def _scroll_exp(direction: str) -> None:
    """Drag the EXP stage carousel left or right."""
    if direction == "left_to_right":
        x_start, x_end = _EXP_DRAG_LEFT, _EXP_DRAG_RIGHT
    elif direction == "right_to_left":
        x_start, x_end = _EXP_DRAG_RIGHT, _EXP_DRAG_LEFT
    else:
        raise ValueError(f"unknown drag direction: {direction!r}")
    win_moveTo(x_start, _EXP_DRAG_Y)
    time.sleep(0.2)
    win_dragTo(x_end, _EXP_DRAG_Y, duration=_EXP_DRAG_DURATION)
    time.sleep(_EXP_DRAG_POST_SETTLE)


# Phase 1 swipes LEFT; phase 2 swipes RIGHT twice as many times (undo + push past).
_EXP_SCROLL_LEFT_ATTEMPTS = 5
_EXP_SCROLL_RIGHT_ATTEMPTS = _EXP_SCROLL_LEFT_ATTEMPTS * 2


# EXP stage card width (~480px). The badge sits flush left, so
# [badge_left, badge_left + width] brackets THIS card's Enter button.
_EXP_CARD_WIDTH = 480


def _click_enterdoor_for_stage(stage_box) -> bool:
    """Click the EnterDoor under this stage card (not just the nearest by
    centre; the badge sits LEFT of the door, so nearest-by-centre can pick
    the next stage's door)."""
    doors = LocateRGB.locate_all(PTH["EnterDoor"], region=REG["pick!"])
    if not doors:
        logging.warning(
            "EXP Luxcavation: stage card found but no EnterDoor visible "
            "in the entry strip - cannot enter the stage.")
        return False

    # PyAutoGUI Box: (left, top, width, height).
    badge_left, _, _, _ = stage_box
    band_left = badge_left
    band_right = badge_left + _EXP_CARD_WIDTH
    badge_cx = gui.center(stage_box)[0]

    under_stage = [
        d for d in doors
        if band_left <= gui.center(d)[0] <= band_right
    ]
    if under_stage:
        # Centre tiebreaker safety net (multiple in-band only if width drifted).
        nearest = min(
            under_stage,
            key=lambda box: abs(gui.center(box)[0] - badge_cx),
        )
    else:
        # No door in-band; fall back to nearest-by-centre so we still try.
        logging.warning(
            "EXP Luxcavation: no EnterDoor centre falls inside the "
            "projected card x-band [%d, %d]; falling back to nearest "
            "by centre. _EXP_CARD_WIDTH may need retuning.",
            band_left, band_right)
        nearest = min(
            doors,
            key=lambda box: abs(gui.center(box)[0] - badge_cx),
        )

    door_x, door_y = gui.center(nearest)
    win_click(door_x, door_y)
    time.sleep(0.5)
    return True


def _carousel_chevrons():
    return sorted(gui.center(b)[0]
                  for b in LocateRGB.locate_all(PTH["lux_consecutive2"],
                                                conf=0.85))


def _wait_carousel_settled(max_wait: float = 2.5) -> None:
    """Block until the stage carousel stops gliding - the chevron x-positions
    are stable across two probes - so reads never fire mid-animation. The
    drag is inertial, so a fixed sleep can't bound the glide; polling can."""
    prev = None
    for _ in range(max(1, int(max_wait / 0.2))):
        xs = _carousel_chevrons()
        if (prev is not None and xs and len(xs) == len(prev)
                and all(abs(a - b) <= 6 for a, b in zip(xs, prev))):
            return
        prev = xs
        time.sleep(0.2)


def _scan_for_stage(stage: int):
    """Read every visible card's STAGE digit (chevron-anchored) and return the
    consecutive chevron box of the card that reads as `stage`, or None."""
    _wait_carousel_settled()
    for chev in LocateRGB.locate_all(PTH["lux_consecutive2"], conf=0.85):
        cx = gui.center(chev)[0]
        read = _read_card_stage(cx)
        logging.info("EXP Luxcavation: card at chevron x=%d reads stage %s%s.",
                     cx, read, _read_note())
        if read == stage:
            return chev
    return None


def _scan_for_badge(stage: int):
    """The badge box of a visible card reading `stage`, found by its STAGE
    word instead of the consecutive bar (a stage not cleared yet has no
    bar), or None."""
    word = _stage_word()
    if word is None:
        return None
    for box in LocateRGB.locate_all(word, region=(0, _BADGE_TOP - 15, 1920,
                                                  _BADGE_CROP_H + 30), conf=0.85):
        left = int(box[0])
        read = _read_stage_crop(_badge_crop(left - _BADGE_IN_CROP))
        logging.info("EXP Luxcavation: badge at x=%d reads stage %s%s.", left,
                     read, _read_note())
        if read == stage:
            return (left, _BADGE_TOP, 75, 64)
    return None


def _look_for_stage(stage: int):
    """(chevron box, None) for a visible card with a consecutive bar that
    reads `stage`, (None, badge box) for one without the bar, else None."""
    chev = _scan_for_stage(stage)
    if chev:
        return chev, None
    badge = _scan_for_badge(stage)
    return (None, badge) if badge else None


def _find_exp_stage(stage: int):
    """Scroll until the requested stage card is visible; return (chevron box,
    badge box), one of them None.

    Anchors on the consecutive chevron (a digit-independent landmark) and reads
    the badge digit per card, so it can never accept a look-alike sibling; a
    card with no bar yet is found by its STAGE word.
    """
    found = _look_for_stage(stage)
    if found:
        return found

    for i in range(_EXP_SCROLL_LEFT_ATTEMPTS):
        logging.info(
            "EXP Luxcavation: stage %d not visible, scrolling left (%d/%d).",
            stage, i + 1, _EXP_SCROLL_LEFT_ATTEMPTS)
        _scroll_exp("left_to_right")
        time.sleep(_EXP_DRAG_INTER_GAP)
        found = _look_for_stage(stage)
        if found:
            return found

    # Rightward sweep: first 5 undo the leftward shift, next 5 push past start.
    for i in range(_EXP_SCROLL_RIGHT_ATTEMPTS):
        logging.info(
            "EXP Luxcavation: scrolling right (%d/%d).",
            i + 1, _EXP_SCROLL_RIGHT_ATTEMPTS)
        _scroll_exp("right_to_left")
        time.sleep(_EXP_DRAG_INTER_GAP)
        found = _look_for_stage(stage)
        if found:
            return found

    raise RuntimeError(
        f"EXP Luxcavation: stage {stage} card not found after scrolling left "
        f"{_EXP_SCROLL_LEFT_ATTEMPTS} and right {_EXP_SCROLL_RIGHT_ATTEMPTS} "
        f"times; it may not be unlocked, or the stage badges could not be "
        f"read (a scaled or fullscreen window: try windowed mode).")


def select_exp_stage(remaining: int) -> int:
    """Drive the full EXP stage entry sequence: scroll to the user's stage
    card, open its consecutive-battle popup, dial the count, click the
    EnterDoor. Returns the batch size that will fire (1..10); the caller
    decrements its remaining counter by this on victory.
    """
    stage = int(getattr(p, "LUX_EXP_STAGE", 6) or 6)

    chevron, badge = _find_exp_stage(stage)
    if chevron is not None:
        logging.info("EXP Luxcavation: stage %d card located.", stage)
        # Open the consecutive-battle popup on THIS card and dial the count.
        batch = _setup_lux_consecutive_batch(remaining, chevron_box=chevron)
        # The EnterDoor sits under the same card; project a badge x-band from
        # the chevron (badge is _BADGE_DX left of it) to pick the right door.
        badge_box = (gui.center(chevron)[0] - _BADGE_DX, _BADGE_TOP, 75, 64)
    else:
        # No consecutive bar yet: the stage's first clear, entered once.
        logging.info("EXP Luxcavation: stage %d card located without a "
                     "consecutive bar (first clear); entering once.", stage)
        batch = 1
        badge_box = badge

    # Either skip the battle (scheduler task with Skip on) or enter it.
    if getattr(p, "LUX_SKIP_EXP", False):
        if not _tap_lux_button("lux_xpskip", conf=_LUX_BUTTON_CONF, wait=3.0):
            raise RuntimeError(
                f"EXP Luxcavation: templateerror - skip enabled but "
                f"lux_xpskip button not located after consecutive setup.")
        logging.info("EXP Luxcavation: stage %d skipped (batch %d).",
                     stage, batch)
        return batch

    if not _click_enterdoor_for_stage(badge_box):
        raise RuntimeError(
            f"EXP Luxcavation: templateerror - stage {stage} card visible "
            f"but its EnterDoor could not be located.")
    logging.info("EXP Luxcavation: stage %d entered (batch %d).", stage, batch)
    return batch


def select_thd_level():
    """Click the Thread Luxcavation level card matching p.LUX_THD_DIFFICULTY,
    scrolling up once and retrying if not visible. Raises RuntimeError when the
    template is unknown or stays out of view (the level is likely locked).
    """
    diff = int(getattr(p, "LUX_THD_DIFFICULTY", 40) or 40)
    tpl = _THD_LEVEL_TEMPLATES.get(diff)
    if not tpl or tpl not in PTH:
        raise RuntimeError(
            f"Thread Luxcavation: no level template for difficulty {diff}.")

    # Two passes: probe at current scroll, then scroll up and retry, since the
    # list shows only 3-4 cards. Search fullscreen, not REG["thd!"] - that
    # region is 163px wide (sized for EnterSmall) but the ~230px level-card
    # templates exceed it, and cv2.matchTemplate refuses a search area smaller
    # than the template.
    for attempt in range(2):
        box = LocateRGB.locate(PTH[tpl])
        if box:
            x, y = gui.center(box)
            win_click(x, y)
            time.sleep(0.5)
            logging.info("Thread Luxcavation: difficulty %d selected.", diff)
            return
        if attempt == 0:
            # Drag-scroll downward to reveal earlier (higher-difficulty) cards.
            win_moveTo(950, 540)
            win_dragTo(950, 720)
            time.sleep(0.5)

    raise RuntimeError(
        f"Thread Luxcavation: level {diff} not visible - it may not be "
        f"unlocked yet on this account.")
    

def start_lux():
    try:
        if now.button("Drive"):
            Action("Drive", ver="Lux").execute(click)
        if now.button("Lux"):
            Action("Lux", ver="Exp").execute(click)
    except RuntimeError as exc:
        logging.warning("Lux init failed")
        if getattr(exc, "button", "") == "Lux":
            uncover_lobby()


def team_setup(teams, index):
    lux_list = ["SLASH", "PIERCE", "BLUNT", "WRATH", "LUST", "SLOTH", "GLUTTONY", "GLOOM", "PRIDE", "ENVY"]
    team_idx = [i for i in teams.keys() if i >= 7]
    if index < len(team_idx):
        p.TEAM = [lux_list[team_idx[index] - 7]]
        p.TEAM_NAME = teams[team_idx[index]].get("name", "")
        p.SELECTED = [list(SINNERS.keys())[i] for i in list(teams[team_idx[index]]["sinners"])]


def _connected():
    """Past the game's error window, or back in from its title screen."""
    if now.button("ServerError"):
        if not reopen.server_error():
            raise RuntimeError("The game lost its connection.")
    elif reopen.lost():
        reopen.bring_back()


def grind_lux(count_exp, count_thd, teams):
    team_setup(teams, index=0)

    while count_exp:
        try:
            _connected()
            clear_lobby()
            if not now.button("winrate") and not now.button("Exp"): start_lux()
            if p.LIMBUS_NAME not in (win := gui.getActiveWindowTitle()) and pause(win):
                continue
            time.sleep(0.5)

            # EnterDoor buttons mean we're on the stage-pick screen; if absent
            # we're already inside a battle (macro reattached mid-run), so skip
            # to fight() and let the loop catch the next victory.
            choices = LocateRGB.locate_all(PTH["EnterDoor"], region=REG["pick!"])
            batch = 1
            if len(choices) != 0:
                if p.NETZACH: check_enkephalin(shift=227)

                # Full sequence; returns the batch that runs inside the fight() below.
                batch = select_exp_stage(count_exp)

                logging.info("Exp Luxcavation")
            fight(lux=True)

            if now.button("victory"):
                time.sleep(0.5)
                gui.press("esc")
                if loc.button("Exp"):
                    count_exp -= batch
            elif now.button("defeat"):
                time.sleep(0.5)
                if not p.RESTART:
                    raise RuntimeError("Luxcavation failed!")
                gui.press("enter")
        except Interrupted as e:
            logging.warning("Luxcavation: %s.", e)
        except gui.PauseException as e:
            pause(e.window)

    team_setup(teams, index=1)
    while count_thd:
        try:
            _connected()
            clear_lobby()
            if not now.button("winrate") and not now.button("Exp"): start_lux()
            if p.LIMBUS_NAME not in (win := gui.getActiveWindowTitle()) and pause(win):
                continue

            if now.button("Exp") and not now.button("EnterSmall", "thd!"):
                if p.NETZACH: check_enkephalin(shift=227)

                win_click(225, 492)
                time.sleep(1)
                win_click(553, 721)

                wait_while_condition(lambda: not now.button("EnterSmall", "thd!"))
                time.sleep(0.5)

            # Set the consecutive-battle multiplier so one fight() consumes up
            # to 10 runs; the game plays the batch internally and shows victory
            # ONCE at the end, which is when we decrement count_thd by batch.
            batch = _setup_lux_consecutive_batch(count_thd)
            if getattr(p, "LUX_SKIP_THD", False):
                if not _tap_lux_button("lux_threadskip",
                                       conf=_LUX_BUTTON_CONF, wait=3.0):
                    raise RuntimeError(
                        "Thread Luxcavation: templateerror - skip enabled "
                        "but lux_threadskip button not located after "
                        "consecutive setup.")
                logging.info("Thread Luxcavation: batch %d skipped.", batch)
            else:
                select_thd_level()
            fight(lux=True)

            if now.button("victory"):
                time.sleep(0.5)
                gui.press("esc")
                if loc.button("Exp"):
                    count_thd -= batch
            elif now.button("defeat"):
                time.sleep(0.5)
                if not p.RESTART:
                    raise RuntimeError("Luxcavation failed!")
                gui.press("enter")
        except Interrupted as e:
            logging.warning("Luxcavation: %s.", e)
        except gui.PauseException as e:
            pause(e.window)

    wait_while_condition(lambda: not now.button("Exp"))
    clear_lobby()
    time.sleep(1)
    gui.press("esc")
    if p.BONUS:
        try:
            collect_dailies()
        except Interrupted as e:
            logging.warning("Luxcavation: %s.", e)
            _connected()
    logging.info("Done with Luxcavation!")


def collect_dailies():
    Action("Window", ver="Settings").execute(click)
    ClickAction((1621, 352), ver="PassMissions").execute(click)
    Action("PassMissions", ver="Daily").execute(click)
    wait_while_condition( 
        lambda: 0 < len(LocateRGB.locate_all(PTH["collect"], region=REG["collect"], threshold=50)),
        click_collect
    )
    gui.press("esc")

def click_collect():
    now_click.button("collect")
    connection()
    time.sleep(1)