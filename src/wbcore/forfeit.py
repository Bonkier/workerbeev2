# SPDX-License-Identifier: GPL-3.0-or-later
"""Forfeit run on this floor (Floor Packs/Market): a run that reaches a floor
it is set for is given up there, through the game's settings button. The pack
screen comes first; when the window does not open there, the floor's map."""
from .utils.utils import *

# Where the window's Forfeit button is looked for: the middle of the screen.
_WINDOW = (480, 440, 960, 380)
_MAP_TRIES = 3


def forfeit_due(floor) -> bool:
    return (p.PAST_FLOOR_5 or floor in p.FORFEIT_FLOORS) and not p.FORFEITED


def forfeit_on_pack_screen() -> bool:
    """True once the run is given up. When it could not be, the floor is
    entered with whatever pack is there and its map tries again."""
    if _give_up("PackMenu"):
        return True
    p.FORFEIT_MAP_TRIES = _MAP_TRIES
    return False


def forfeit_on_map() -> bool:
    if p.FORFEITED or not p.FORFEIT_MAP_TRIES:
        return False
    p.FORFEIT_MAP_TRIES -= 1
    if _give_up("MapMenu"):
        return True
    if not p.FORFEIT_MAP_TRIES:
        logging.error("Forfeit: the run could not be forfeited on floor %d "
                      "and is played on.", p.LVL)
    return False


def _give_up(button) -> bool:
    """`button` is the settings button of the screen that is up; Forfeit and
    its Confirm follow."""
    logging.info("Floor %d: forfeiting the run, as set for this floor."
                 if not p.PAST_FLOOR_5 else
                 "Floor %d: giving the run up here, with its card taken.", p.LVL)
    if not _open_window(button):
        logging.warning("Forfeit: the settings window did not open.")
        return False
    try:
        chain_actions(try_click, [
            Action("forfeit", _WINDOW, ver="ConfirmInvert"),
            Action("ConfirmInvert", ver="connecting"),
        ])
    except (RuntimeError, gui.ImageNotFoundException) as exc:
        # A connection too short to be seen still ends on the defeat screen.
        if not wait_while_condition(
                lambda: not (now.button("defeat") or now.button("loading")),
                interval=0.1, timer=3):
            logging.warning("Forfeit: it was not confirmed (%s).", exc)
            dump_template_diag("forfeit", "forfeit", "ConfirmInvert",
                               note="forfeit run on this floor: not confirmed")
            _close_window()
            return False
    p.FORFEITED = p.LVL
    connection()
    return True


def _open_window(button) -> bool:
    """The button gets three clicks: a banner on its way out takes the first."""
    for press in [lambda: now_click.button(button)] * 3 + [lambda: gui.press("esc")]:
        press()
        if loc.button("forfeit", _WINDOW, wait=1.5):
            return True
        win_moveTo(1710, 982)           # the pointer lights the button up
    dump_template_diag("forfeit", "forfeit", button,
                       note="forfeit run on this floor: no window")
    return False


def _close_window():
    for _ in range(2):
        if not (now.button("forfeit", _WINDOW) or now.button("ConfirmInvert")):
            return
        gui.press("esc")
        time.sleep(0.5)
