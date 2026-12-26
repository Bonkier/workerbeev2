# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads numbers: glyphs are cut out by colour, brought to one height and compared with sample digits."""

import cv2
import numpy as np

from .assets import path

H, W = 28, 24


def soft(img, how):
    """How much a point belongs to the figures, 0 to 1."""
    b, g, r = [c.astype(np.float32) for c in cv2.split(img)]
    if how == "blue":        # blue figures on anything dark or gray
        v = np.minimum((b - 60) / 150, (b - r) / 90)
    elif how == "white":
        v = (np.minimum(np.minimum(b, g), r) - 60) / 150
    elif how == "bright":    # any light or coloured figure on a dark ground
        v = (np.maximum(np.maximum(b, g), r) - 60) / 150
    elif how == "onblue":    # white or red figures on the blue roll button
        v = (r - 120) / 90
    elif how == "gold":
        v = np.minimum((r - 60) / 160, (r - b) / 100)
    elif how == "green":
        v = np.minimum((g - 60) / 150, (g - r) / 60)
    elif how == "red":
        v = np.minimum((r - 60) / 150, (r - g) / 80)
    else:
        raise ValueError(how)
    return np.clip(v, 0, 1)


def glyphs(v, lo, hi):
    """Connected figures from left to right as (x, y, w, h, soft picture). lo and hi bound the height."""
    n, lab, st, _ = cv2.connectedComponentsWithStats((v > .5).astype(np.uint8), connectivity=4)
    out = []
    for i in range(1, n):
        x, y, w, h, a = [int(k) for k in st[i]]
        if lo <= h <= hi and a >= 8:
            other = (lab[y:y + h, x:x + w] != i) & (lab[y:y + h, x:x + w] != 0)
            p = v[y:y + h, x:x + w].copy()
            p[other] = 0
            out.append((x, y, w, h, p))
    return sorted(out, key=lambda t: t[0])


def norm(p):
    """The figure at the standard height, its own width kept, in the middle of the frame."""
    h, w = p.shape
    nw = max(3, min(W, round(w * H / h)))
    q = cv2.resize(p.astype(np.float32), (nw, H), interpolation=cv2.INTER_AREA if h > H else cv2.INTER_LINEAR)
    out = np.zeros((H, W), np.float32)
    x = (W - nw) // 2
    out[:, x:x + nw] = q
    return out


_SETS = {}


def samples(font):
    if font not in _SETS:
        z = np.load(path(f"digits_{font}.npz"))
        _SETS[font] = ({k: z[k] for k in z.files if len(k) == 1}, dict(zip(z["order"], z["width"])))
    return _SETS[font]


def bar(p):
    """How solid the most solid row around the middle is: about 0 for a 0, .4 and more for an 8."""
    h, w = p.shape
    a = int(w * .25)
    return float(p[int(h * .35):int(h * .65) + 1, a:max(a + 1, int(np.ceil(w * .75)))].min(1).max())


def match(p, font, only=None):
    q = norm(p)
    q = q - q.mean()
    nq = np.linalg.norm(q) + 1e-6
    best = []
    for d, t in samples(font)[0].items():
        if only and d not in only:
            continue
        u = t - t.mean()
        best.append((float((q * u).sum() / (nq * (np.linalg.norm(u) + 1e-6))), d))
    best.sort(reverse=True)
    v, d = best[0]
    if d == "0" and (not only or "8" in only) and bar(p) > .3:
        d = "8"
    return d, v


def line(text, font, h):
    """A picture of these figures side by side, h high. A slash reaches a little over them."""
    set_, wid = samples(font)
    parts, over, gap = [], round(h * .1), round(h * .13)
    for d in text:
        w = max(3, round(wid[d] * h))
        e = round(w * H / h)                             # its own width within the frame of the samples
        p = set_[d][:, max(0, (W - e) // 2):(W - e) // 2 + e]
        t = h + 2 * over if d == "/" else h
        q = np.zeros((h + 2 * over, w + gap), np.float32)
        q[(h + 2 * over - t) // 2:][:t, :w] = cv2.resize(p, (w, t), interpolation=cv2.INTER_AREA)
        parts.append(q)
    return np.pad(np.hstack(parts)[:, :-gap], 2)


def split(p, font):
    """Figures that touch: the best chain of digits of their usual widths."""
    h, w = p.shape
    wid = {d: max(2, round(k * h)) for d, k in samples(font)[1].items()}
    best, ends = {0: (0.0, "")}, []
    for x in range(w):
        if x not in best:
            continue
        s0, t0 = best[x]
        for d, k in wid.items():
            for e in {min(w, x + k - 1), min(w, x + k), min(w, x + k + 1)}:
                if e - x < 3:
                    continue
                c, v = match(p[:, x:e], font)
                if c != d or v < .6:
                    continue
                s = (s0 * len(t0) + v) / (len(t0) + 1)
                if e >= w - 2:                           # the last one reaches the end itself, or a thin 1 behind it is lost
                    ends.append((s, t0 + d))
                for nx in {e, min(w, e + 1), min(w, e + 2)}:
                    if nx not in best or s > best[nx][0] + 1e-6:
                        best[nx] = (s, t0 + d)
    ends = ends or [best[k] for k in best if k >= w - 2 and k]
    return max(ends)[::-1] if ends else ("", 0.0)


def read(img, box, how, font="narrow", lo=14, hi=60, need=.75):
    """The figures in a box as text ("" when nothing was found), with the weakest score."""
    x, y, w, h = [int(v) for v in box]
    s, worst = "", 1.0
    top = max(samples(font)[1].values())
    for _, _, gw, gh, p in glyphs(soft(img[y:y + h, x:x + w], how), lo, hi):
        d, v = match(p, font) if gw <= gh * top * 1.25 else split(p, font)
        if v < need:                                     # two ones that touch are hardly wider than one other figure
            d, v = max((d, v), split(p, font), key=lambda a: a[1])
        if v < need or not d:
            continue
        s += d
        worst = min(worst, v)
    return s, (worst if s else 0.0)


def chars(v, lo=8, cut=.2):
    """Thin text cut at its empty columns: (x, w, h, soft picture) for each character."""
    ink = v.max(0) > cut
    out, x = [], 0
    while x < v.shape[1]:
        if not ink[x]:
            x += 1
            continue
        e = x
        while e < v.shape[1] and ink[e]:
            e += 1
        rows = np.flatnonzero(v[:, x:e].max(1) > .2)
        h = int(rows[-1] - rows[0] + 1)
        if h >= lo:
            out.append((x, e - x, h, v[rows[0]:rows[-1] + 1, x:e]))
        x = e
    return out


def first(img, box, how, font="plain", need=.6):
    """The number a line of thin text starts with, or None."""
    x, y, w, h = [int(k) for k in box]
    c = chars(soft(img[y:y + h, x:x + w], how))
    if not c or c[0][0] > w // 2:
        return None
    d, v = match(c[0][3], font)
    return int(d) if v >= need else None
