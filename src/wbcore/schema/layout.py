# SPDX-License-Identifier: GPL-3.0-or-later
"""Screens whose parts an update of the game has moved. A picture of one is put
back into the order the readers know, and a click goes the other way.
layout.json: {screen: {"mark": [x, y, w, h] on the new picture, "blocks":
[[x, y, w, h, new x, new y, size now against before], ...]}}"""

import cv2
import numpy as np

from .assets import picture, table

MOVED = table("layout.json")
MARK = {n: picture(f"layout_{n}.png", 0) for n in MOVED}
OLD = {n: picture(f"marks_{m.get('is', n)}.png", 0) for n, m in MOVED.items()}
AT = table("places.json")["marks"]


def which(img):
    """The moved screen on this picture, or None. Under a popup the mark is dimmed and does not count."""
    for n, m in MOVED.items():
        x, y, w, h = m["mark"]
        a = cv2.cvtColor(img[max(0, y - 3):y + h + 3, max(0, x - 3):x + w + 3], cv2.COLOR_BGR2GRAY)
        if a.std() > .6 * MARK[n].std() and float(np.nan_to_num(cv2.matchTemplate(a, MARK[n], cv2.TM_CCOEFF_NORMED)).max()) > .88:
            return n
    return None


def old(img, n=None):
    """(the picture in the old order, the moved screen) or (the same picture, None)."""
    n = n or which(img)
    if n is None:
        return img, None
    out = np.zeros_like(img)
    for x, y, w, h, nx, ny, s in MOVED[n]["blocks"]:
        part = img[ny:ny + round(h * s), nx:nx + round(w * s)]
        if s != 1:
            part = cv2.resize(part, (w, h), interpolation=cv2.INTER_AREA if s > 1 else cv2.INTER_CUBIC)
        out[y:y + part.shape[0], x:x + part.shape[1]] = part
    if MOVED[n].get("stamp"):                            # another title: the readers get the one they know
        x, y, w, h = AT[MOVED[n].get("is", n)][:4]
        out[y:y + h, x:x + w] = OLD[n][:, :, None]
    return out, n


def now(n, x, y):
    """Where a place of the old order is on the moved screen."""
    for bx, by, w, h, nx, ny, s in MOVED[n]["blocks"] if n else ():
        if bx <= x < bx + w and by <= y < by + h:
            return round(nx + (x - bx) * s), round(ny + (y - by) * s)
    return x, y
