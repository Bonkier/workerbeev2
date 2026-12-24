# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads the board: which node sits in which cell, what it is, whether it can be reached, and how the cells are joined."""

import cv2
import numpy as np

from .assets import picture
from .vision import ncc

PITCH = 246.5
ZOOM = {1.0: 246.5, .7: 171.5, .585: 148.0}      # size of the icons: distance of the nodes, for each step of the wheel
NAMES = ["sword", "sword2", "plus", "plus2", "event", "eye", "elite", "boss", "final", "train", "clear"]
SAME = {"sword2": "sword", "plus2": "plus"}
TOP, BOTTOM = 40, 925                      # the board is hidden above and below
TOAST = (720, 55, 1200, 255)               # a notice covers this part for some seconds after a fight
RISE = (90, 730, 430, 900)                 # and "LEVEL UP" this one


def light(img):
    """White outlines keep their look on blue, gray and black this way."""
    return img.min(axis=2)


ICON = {n: picture(f"icon_{n}.png") for n in NAMES}
WHITE = {n: light(ICON[n]) for n in NAMES}
GRAY = {n: cv2.cvtColor(ICON[n], cv2.COLOR_BGR2GRAY) for n in NAMES}


def patch(img, x, y, r, k):
    """A square around a point, brought to the size of the unzoomed board."""
    q = round(r * k)
    x, y = round(x), round(y)
    if x - q < 0 or y - q < 0 or x + q > img.shape[1] or y + q > img.shape[0]:
        img = cv2.copyMakeBorder(img, q, q, q, q, cv2.BORDER_CONSTANT)
        x, y = x + q, y + q
    p = img[y - q:y + q, x - q:x + q]
    return p if k == 1 else cv2.resize(p, (2 * r, 2 * r), interpolation=cv2.INTER_CUBIC)


def sharp(img):
    """Only the fine white outlines: the splat behind them pulses and shows the ground through."""
    w = light(img).astype(np.float32)
    return np.clip(w - cv2.GaussianBlur(w, (0, 0), 5), 0, 255)


def warm(img):
    """Only what is orange or red: an Elite looks the same this way on blue, gray and ground."""
    return np.clip(img[:, :, 2].astype(np.float32) - img[:, :, 0], 0, 255)


def soft(img):
    """The outlines a little blurred, so that a pixel of shift does no harm."""
    return cv2.GaussianBlur(sharp(img), (0, 0), 1.6)


FINE = {n: sharp(ICON[n]) for n in NAMES}
CHOICE = soft(picture("icon_choice.png"))[10:106, 26:90]
WARM = warm(ICON["elite"])
GROWN = [(n, cv2.resize(GRAY[n], None, fx=z / 20, fy=z / 20, interpolation=cv2.INTER_AREA if z < 20 else cv2.INTER_CUBIC)) for n in ("boss", "final") for z in range(11, 34)]
yy, xx = np.mgrid[-58:58, -58:58]
RAD = np.hypot(xx, yy)
RING, DISC = (RAD > 36) & (RAD < 46), RAD < 40
WALK = ("sword", "sword2", "plus", "plus2", "event", "eye")


def red_node(img, x, y, k):
    """A boss with an icon of another size than the known one: (kind, score). The sign at the border that points to the last boss is not on a node and does not count."""
    p = patch(img, x, y, 90, k)
    a = p[::3, ::3].astype(int)
    if ((a[:, :, 2] > 150) & (a[:, :, 1] < 45) & (a[:, :, 0] < 45)).mean() < .05:
        return None
    g, best = cv2.cvtColor(p, cv2.COLOR_BGR2GRAY), (.57, None)
    for n, t in GROWN:
        if t.shape[0] <= g.shape[0]:
            v, (u, w) = ncc(g, t)
            if v > best[0] and abs(u + t.shape[1] / 2 - 90) < 10 and abs(w + t.shape[0] / 2 - 90) < 10:
                best = (v, n)
    return best[::-1] if best[1] else None


def cell(img, x, y, k=1.0):
    """(kind, state, score) of the node at a point, or None. States: open, far, done, here, pointer."""
    p = patch(img, x, y, 58, k)
    ring = p[RING].astype(int)
    b, g, r = np.median(ring, 0)
    lo, hi = np.percentile(ring, 10, 0), np.percentile(ring, 90, 0)
    w, fine, gray = light(p), sharp(p), cv2.cvtColor(p, cv2.COLOR_BGR2GRAY)
    v = {n: ncc(fine, FINE[n])[0] for n in NAMES if n not in ("elite", "boss", "final")}
    v.update({n: ncc(gray, GRAY[n])[0] for n in ("elite", "boss", "final")})
    v["clear"] = max(v["clear"], ncc(w, WHITE["clear"])[0])
    best = max(v, key=v.get)
    if v["train"] > .5:
        return "train", "here", v["train"]
    if max(b, g) < 30 and r > b:                                                             # a red question mark on black or dark red: the choice of the last boss
        q = cv2.minMaxLoc(cv2.matchTemplate(soft(p)[5:111, 21:95], CHOICE, cv2.TM_CCOEFF_NORMED))[1]
        if q > .5:
            return "choice", "open" if r > 45 else "far", float(q)
    walk = max(WALK, key=v.get)
    kind = SAME.get(walk, walk)
    o = warm(p)
    if v["elite"] > .6 or (o[DISC].mean() > 30 and ncc(o, WARM)[0] > .85):      # its wings reach into the ring: look between them
        eb, eg, er = np.median(np.concatenate([p[12:20, 50:66].reshape(-1, 3), p[102:108, 50:66].reshape(-1, 3), p[78:92, 14:24].reshape(-1, 3)]).astype(int), 0)
        if v["clear"] < .5 or eb > 60:
            return "elite", "open" if eb - er > 45 and eb > 130 else "far" if abs(eb - 84) < 8 and abs(er - 76) < 8 else "pointer", v["elite"]
    if abs(b - 84) < 4 and abs(g - 76) < 4 and abs(r - 76) < 4 and (hi - lo).max() < 6:      # flat gray splat
        if v[walk] > .3:
            return kind, "far", v[walk]
        return ("blank", "far", 1.0) if p[DISC].astype(int).std(0).max() < 4 else None
    if b - r > 55 and b > 140 and (hi - lo).max() < 60:                                      # blue splat
        return (kind, "open", v[walk]) if v[walk] > .22 else ("blank", "open", v[walk])
    if max(v["boss"], v["final"]) > .55:
        return ("boss", "open" if r > 45 else "far", v["boss"]) if v["boss"] > v["final"] else ("final", "far", v["final"])
    if v["clear"] > .5:
        return "clear", "done", v["clear"]
    if b - r > 20 and b > 60 and v[walk] > .3:                                               # the diamond under the pointer
        return kind, "pointer", v[walk]
    q = red_node(img, x, y, k)
    return (q[0], "far", q[1]) if q else None


SURE = .67                                                # the train itself scores .69 and more, what looks like it .64 at most


def origin(img, scales=tuple(ZOOM)):
    """Where the train stands and how far the board is zoomed: (x, y, scale, score)."""
    w = light(img)
    best = (0, 0, 1.0, 0.0)
    for k in scales:
        t = cv2.resize(WHITE["train"], None, fx=k * .5, fy=k * .5, interpolation=cv2.INTER_AREA)
        a = cv2.resize(w[0:BOTTOM + 60], None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
        v, (x, y) = ncc(a, t)
        if v > best[3]:
            best = (x * 2 + t.shape[1], y * 2 + t.shape[0], k, v)
    return best


def line(img, x0, y0, x1, y1, k):
    """'blue', 'gray' or '' for what joins two neighbouring nodes."""
    if y0 == y1:
        x0, x1 = sorted((x0, x1))
        p = img[round(y0 - 24 * k):round(y0 + 24 * k), round(x0 + 84 * k):round(x1 - 84 * k)]
    else:
        y0, y1 = sorted((y0, y1))
        p = img[round(y0 + 84 * k):round(y1 - 84 * k), round(x0 - 24 * k):round(x0 + 24 * k)]
        p = p.transpose(1, 0, 2)
    if p.shape[0] < 20 or p.shape[1] < 20:
        return ""
    p = cv2.resize(p, (78, 48), interpolation=cv2.INTER_AREA).astype(np.float32)
    mid, side = p[20:28], np.concatenate([p[6:15], p[33:42]])
    blue = (mid[:, :, 0] - mid[:, :, 2]).mean() - (side[:, :, 0] - side[:, :, 2]).mean()
    if blue > 22:                                         # it pulses: 29 to 140, everything else stays below 14
        return "blue"
    g = p.mean(2)
    m = g[21:27].mean(0)
    s = (g[7:15].mean(0) + g[33:41].mean(0)) / 2
    ahead = float(np.mean(m - s > 8))
    return "gray" if ahead > .8 and m.std() < 28 and (m - s).mean() > 14 and m.mean() > 95 else ""


def clear_view(x, y):
    """Whether a node standing there can be read: not off the screen, behind the team bar, the roll button or the icons."""
    return 45 < x < 1875 and TOP < y < BOTTOM and not (x > 1500 and y > 730) and not (x > 1520 and y < 110)


LEVELUP = picture("word_levelup.png").max(2)


def toast(img):
    """What is covered for the moment: by the notice about the last reward, by the new level."""
    on = [TOAST] if float(np.percentile(img[96:112, 780:1140].astype(int).mean(2), 60)) < 103 else []
    if cv2.minMaxLoc(cv2.matchTemplate(img[801:835, 214:292].max(2), LEVELUP, cv2.TM_CCOEFF_NORMED))[1] > .7:
        on.append(RISE)
    return on


def covered(x, y, on):
    return any(a < x < c and b < y < d for a, b, c, d in on)


def viewed(o, on=(), reach=(9, 6)):
    """The cells around the train that a picture shows clearly, whether there is a node or not."""
    p = ZOOM[o[2]]
    at = {(i, j): (o[0] + i * p, o[1] + j * p) for i in range(-reach[0], reach[0] + 1) for j in range(-reach[1], reach[1] + 1)}
    return {c for c, (x, y) in at.items() if clear_view(x, y) and y < 905 and not covered(x, y, on)}


def read(img, reach=(9, 6)):
    """The visible board around the train: (origin, {(i, j): (kind, state, score)}, {((i, j), (i, j)): line})."""
    ox, oy, k, v = origin(img)
    if v < SURE:
        return None, {}, {}
    cells, pitch, on = {(0, 0): ("train", "here", v)}, ZOOM[k], toast(img)
    for i in range(-reach[0], reach[0] + 1):
        for j in range(-reach[1], reach[1] + 1):
            x, y = ox + i * pitch, oy + j * pitch
            if (i, j) == (0, 0) or not clear_view(x, y) or covered(x, y, on):
                continue
            c = cell(img, x, y, k)
            if c and c[0] != "train":
                cells[i, j] = c
    joins = {}
    for (i, j) in cells:
        for n in ((i + 1, j), (i, j + 1)):
            if n in cells:
                how = line(img, ox + i * pitch, oy + j * pitch, ox + n[0] * pitch, oy + n[1] * pitch, k)
                if how:
                    joins[(i, j), n] = how
    for c, (kind, state, q) in cells.items():             # the red ones fade to black while they are lit, the line to them stays blue
        if kind in ("boss", "final", "choice") and any(how == "blue" and c in pair for pair, how in joins.items()):
            cells[c] = (kind, "open", q)
    return (ox, oy, k, v), cells, joins
