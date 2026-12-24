# SPDX-License-Identifier: GPL-3.0-or-later
"""The strip at the bottom of a fight: who stands there, their mood, and which E.G.O can be paid."""

import cv2
import numpy as np

from .assets import picture

AUTO = {k: picture(f"word_auto{k}.png") for k in (6, 7, 8)}

# team size: first block x, distance, slot offset, slot distance, slot width, slot top, slot bottom, circle offset, circle y
LAYOUT = {
    4: (331, 319.3, 73, 54.5, 46, 885, 1008, 265, 1018), 5: (171, 319.3, 73, 54.5, 46, 885, 1008, 265, 1018), 6: (30, 313.3, 71, 54, 46, 893, 1010, 260, 1018),
    7: (30, 268.0, 61, 46.0, 39, 916, 1016, 221, 1026), 8: (30, 234.7, 52, 40.6, 34, 937, 1024, 193, 1032),
}
for k in (1, 2, 3):
    LAYOUT[k] = (960 - round(319.3 * k / 2) + 10,) + LAYOUT[4][1:]


def slots(n):
    x0, d, so, sd, sw, y0, y1, co, cy = LAYOUT[n]
    for i in range(n):
        x = x0 + i * d
        yield i, (x + co, cy), [(round(x + so + j * sd), y0, sw, y1 - y0) for j in range(4)]


def disc(img, x, y):
    """The round mood mark: (there, blue minus red)."""
    x, y = round(x), round(y)
    p = img[y - 13:y + 14, x - 13:x + 14].astype(int)
    yy, xx = np.mgrid[-13:14, -13:14]
    r = np.hypot(xx, yy)
    inner = p[(r > 7) & (r < 11)]
    side = np.concatenate([img[y - 4:y + 5, x - 21:x - 17].reshape(-1, 3), img[y - 4:y + 5, x + 18:x + 22].reshape(-1, 3)]).astype(int)
    return inner.mean() - side.mean() > 28 and inner.mean() > 60, float((inner[:, 0] - inner[:, 2]).mean())


def size(img, first=None):
    """How many stand on the field, 0 while the strip is hidden."""
    best = (0, 0.0)
    for n in ([first] if first else []) + [8, 7, 6, 5, 4, 3, 2, 1]:
        ok = [disc(img, *c)[0] for _, c, _ in slots(n)]
        v = sum(ok) / n
        if v == 1 or (n >= 5 and v >= (.6 if n == first else .74)):
            if v > best[1]:
                best = (n, v)
    return best[0]


def frame(img, box):
    """How colourful the frame of an E.G.O slot is: gray while it cannot be paid."""
    x, y, w, h = box
    p = img[y + 26:y + h - 30, x - 5:x + w + 6].astype(int)
    sat = p.max(2) - p.min(2)
    return float(min(np.median(sat[:, :9].max(1)), np.median(sat[:, -9:].max(1))))


def used(img, box):
    """A slot that is queued or being used is tinted all over: its picture no longer fades to black at the bottom."""
    x, y, w, h = box
    band = lambda a, b: float(np.percentile(img[y - 4 + int((h + 8) * a):y - 4 + int((h + 8) * b), x + 8:x + w - 8].max(2), 15))
    foot = band(.70, .84)
    return foot >= 51 and band(.60, .70) >= 51 and band(.84, .90) >= .82 * foot


def auto(img, box, n):
    """The label 'Auto' over a slot that is already queued."""
    x, y, w, h = box
    t = AUTO[max(6, n)]
    a = img[y - 16:y + 18, max(0, x - 6):x + w + 6]
    return float(cv2.matchTemplate(a, t, cv2.TM_CCOEFF_NORMED).max())


def read(img, first=None):
    """(team size, [(sinner, mood, [slot state])]). Slot states: 'ready', 'queued', 'short' (cannot be paid), 'none'."""
    n = size(img, first)
    out = []
    for i, c, boxes in slots(n) if n else ():
        there, mood = disc(img, *c)
        st = []
        for b in boxes:
            x, y, w, h = b
            q = img[y + 20:y + h - 25, x + 6:x + w - 6].astype(int)
            if np.percentile(q.max(2), 95) < 70 and frame(img, b) < 30:
                st.append("none")
            elif frame(img, b) <= 30:
                st.append("short")
            else:
                st.append("queued" if used(img, b) or auto(img, b, n) > .6 else "ready")
        out.append((i, mood if there else None, st))
    return n, out
