# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads the game's screens. Everything works on a 1920x1080 BGR picture."""

import cv2
import numpy as np

from .assets import picture, table

PLACES = table("places.json")
MARK = {n: picture(f"marks_{n}.png", 0) for n in PLACES["marks"]}
KIND = {n: picture(f"kinds_{n}.png", 0) for n in PLACES["kinds"]}
# a popup lies on its screen, so popups are looked for first
ORDER = ["popup_ended", "popup_closed", "popup_again", "popup_order", "popup_unclaimed", "popup_menu", "popup_forfeit", "popup_ask", "popup_pick", "popup_replace", "popup_replace_ego", "popup_exchange", "popup_pass", "popup_full", "success", "report", "pack_choice", "cards", "node_panel", "panel_unreachable", "panel_retry", "panel_deploy", "map", "team",
         "elite_reward", "elite_replace", "upgrade", "respite", "respite_upgrade", "universal", "threadspin", "temptation", "sinner_packs", "boss_reward", "boss_reward4",
         "result", "start_team", "lobby", "fight", "details"]


# How much of its contrast a mark must keep, .6 if not named: the scenes of a
# fight darken theirs, and the text of the lobby flickers.
LEAST = {"fight": 0, "success": 0, "lobby": .35}
WORD = {n: picture(f"word_{n}.png", 0) for n in ("decline", "consequence", "nochange", "acquire", "confirm", "notice", "notice2")}


def ncc(area, tpl):
    if area.shape[0] < tpl.shape[0] or area.shape[1] < tpl.shape[1] or area.std() < 1.5:
        return 0.0, (0, 0)
    r = np.nan_to_num(cv2.matchTemplate(area, tpl, cv2.TM_CCOEFF_NORMED), nan=0.0, posinf=0.0, neginf=0.0)
    _, v, _, at = cv2.minMaxLoc(r)
    return float(v), at


def around(g, x, y, w, h, pad):
    return g[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad]


def score(g, name, pad=10):
    x, y, w, h = PLACES["marks"][name][:4]
    return ncc(around(g, x, y, w, h, pad), MARK[name])[0]


def bright(g, name):
    """Contrast of the mark against the cut one: well under 1 when a popup dims the screen or it still fades in."""
    x, y, w, h = PLACES["marks"][name][:4]
    return float(g[y:y + h, x:x + w].std() / max(1.0, MARK[name].std()))


def notice(g):
    """Height of the only button of a message, a "Confirm" in the middle, or None."""
    for word in (WORD["notice"], WORD["notice2"]):
        v, at = ncc(g[540:900, 862:1062], word)
        if v > .85:
            return 540 + at[1] + word.shape[0] // 2
    return None


def event(g):
    """Middle of the event's "Decline", which shifts to the left while its option is chosen; None on every other screen."""
    v, at = ncc(g[60:900, 1190:1440], WORD["decline"])
    if v < .8 or max(ncc(g[60:900, x:x + 130], WORD["consequence"])[0] for x in (1110, 1185)) < .8:
        return None
    h, w = WORD["decline"].shape
    return 1190 + at[0] + w // 2, 60 + at[1] + h // 2


def unchanged(g):
    """Middle of the lowest "No change to the boss" on the page about the final boss. It shifts to the left as well."""
    r = cv2.matchTemplate(g[60:900, 1200:1560], WORD["nochange"], cv2.TM_CCOEFF_NORMED)
    at = np.argwhere(r > .8)
    if not len(at):
        return None
    y = int(at[:, 0].max())
    h, w = WORD["nochange"].shape
    return 1200 + int(r[max(0, y - 3):y + 1].max(0).argmax()) + w // 2, 60 + y + h // 2


def offers(g):
    """Is this a list of offers like the one of an event?"""
    return ncc(g[40:920, 1140:1320], WORD["acquire"])[0] > .85


def confirm(g):
    """Middle of the tick below "Confirm" in the chosen entry."""
    v, at = ncc(g[40:920, 1680:1790], WORD["confirm"])
    return (1733, 40 + at[1] + WORD["confirm"].shape[0] // 2 + 48) if v > .8 else None


def screen(img):
    """Name of the screen, or None. A dimmed one is None too, unless what lies on it has a single button: something unknown lies on it."""
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    for n in ORDER:
        if score(g, n) >= PLACES["marks"][n][4]:
            if bright(g, n) > LEAST.get(n, .6) and not (n == "lobby" and notice(g)):
                return n
            return "notice" if notice(g) else None
    if score(g, "tutorial") >= PLACES["marks"]["tutorial"][4] and np.median(g[120:1000]) < 14:
        return "tutorial"
    return "event" if event(g) or offers(g) else "notice" if notice(g) else None


def node_kind(img):
    """What the open node panel is about."""
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    best = {}
    for n, tpl in KIND.items():
        x, y, w, h = PLACES["kinds"][n]
        best[n] = ncc(around(g, x, y, w, h, 8), tpl)[0]
    if best["final"] >= .85:
        return "final"
    n = max(best, key=best.get)
    return n if best[n] >= .85 else None
