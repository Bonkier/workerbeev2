# SPDX-License-Identifier: GPL-3.0-or-later
"""Values on the menu screens, each at its fixed place (1920x1080)."""

import cv2
import numpy as np

from .assets import picture
from .digits import chars, first, glyphs, line, match, read, soft, split


def num(t):
    return int(t[0]) if t[0] else None


ASK = picture("word_ask.png").min(2)


def asks(img):
    """The question mark on the die: nothing has been rolled yet."""
    return bool(cv2.minMaxLoc(cv2.matchTemplate(img[776:848, 1582:1627].min(2), ASK, cv2.TM_CCOEFF_NORMED))[1] > .8)


def board(img):
    die = num(read(img, (1574, 772, 58, 82), "blue", lo=44, hi=76, need=.7))
    return {"die": die if die in (1, 2, 3) else None,
            "rolls": num(read(img, (1758, 788, 44, 50), "onblue", lo=26, hi=46)),
            "bonus": num(read(img, (1804, 848, 30, 32), "blue", lo=17, hi=30, need=.65)) or 0,
            "level": num(read(img, (164, 888, 32, 34), "white", lo=20, hi=32)) or num(read(img, (164, 888, 32, 34), "gold", lo=20, hi=32)),      # yellow right after it went up
            "power": num(read(img, (322, 886, 88, 38), "blue", lo=16, hi=40))}


ADVICE = picture("word_advice.png").min(2)


def advice(img):
    """What the panel says of a fight: ('easy', 'fair', 'hard' or '', the Craftpower it recommends or None)."""
    for y in (614, 547, 276):                            # Elite, regular fight, boss
        if cv2.minMaxLoc(cv2.matchTemplate(img[y - 16:y + 18, 1420:1560].min(2), ADVICE, cv2.TM_CCOEFF_NORMED))[1] < .8:
            continue
        p = img[y - 14:y + 14, 1570:1640].astype(int)
        b, g, r = p[:, :, 0], p[:, :, 1], p[:, :, 2]
        n = {"easy": ((g - r > 50) & (g > 130)).sum(), "fair": ((r - b > 90) & (g - b > 50) & (r > 150)).sum(), "hard": ((r - g > 90) & (r > 150)).sum()}
        word = max(n, key=n.get)
        c = img[y - 10:y + 12, 1553:1642].astype(int)
        lo, hi = c.min(2), c.max(2)
        v = np.clip((lo - 50) / 130, 0, 1).astype(np.float32)
        v[hi - lo > 40] = 0
        for cut in (.2, .35, .5, .65):                   # two digits that touch come apart at a higher one
            s, end, torn = "", None, False
            for x, w, _, q in chars(v, 11, cut):
                d, k = match(q, "plain")
                if w < 3 or k < .6 or d not in "0123456789":
                    torn = end is not None and x - end < 5
                    break
                s, end = s + d, x + w
            if s and not torn:
                break
        return word if n[word] > 60 else "", int(s) if s and not torn else None
    return "", None


def enemy(img):
    """The level of the enemies on the panel of a fight, or None."""
    for y in (614, 547, 276):
        if cv2.minMaxLoc(cv2.matchTemplate(img[y - 16:y + 18, 1420:1560].min(2), ADVICE, cv2.TM_CCOEFF_NORMED))[1] >= .8:
            v = np.clip((img[y - 13:y + 15, 1808:1850].astype(int).min(2) - 60) / 130, 0, 1).astype(np.float32)
            got = [match(g[4], "level") for g in glyphs(v, 12, 26) if g[0] > 10]
            return int("".join(d for d, _ in got)) if got and min(k for _, k in got) > .7 and len(got) < 4 else None
    return None


PACKS = (473, 951, 1427)


def tier(img, cx, cy=273):
    """The number in the diamond of a pack. Its colour goes from dark blue to white with the tier."""
    p = img[cy - 24:cy + 25, cx - 154:cx - 110].astype(np.float32).mean(2)
    lo, hi = np.percentile(p, 20), np.percentile(p, 98)
    if hi - lo < 25:
        return None
    g = [a for a in glyphs(np.clip((p - lo) / (hi - lo) * 1.1 - .05, 0, 1), 26, 46) if a[2] < 30]
    if not g:
        return None
    d, v = match(max(g, key=lambda a: a[2] * a[3])[4], "narrow")
    return int(d) if v > .7 and d.isdigit() else None


def words(img, y0, y1, name, need=.7):
    """Middles of a word along a row."""
    t = picture(f"word_{name}.png")
    a = cv2.matchTemplate(img[y0:y1], t, cv2.TM_CCOEFF_NORMED).max(0)
    out = []
    while a.max() > need:
        x = int(a.argmax())
        out.append((x + t.shape[1] // 2, round(float(a[x]), 2)))
        a[max(0, x - t.shape[1] // 2):x + t.shape[1] // 2 + 1] = 0
    return sorted(out)


def packs(img):
    """The three packs on offer: tier, identities, E.G.O, and how many of that kind are in the team."""
    ego = [x for x, _ in words(img, 565, 612, "ego")]
    out = []
    for cx in PACKS:
        def count(dx):
            return num(read(img, (cx + dx - 18, 610, 36, 54), "white", lo=36, hi=50))
        one, left, right = count(31), count(-61), count(111)
        mine = first(img, (cx - 78, 304, 34, 22), "blue")
        if one is not None:
            pair = (0, one) if any(abs(x - cx) < 60 for x in ego) else (one, 0)
        else:
            pair = (left or 0, right or 0)
        out.append({"tier": tier(img, cx), "ids": pair[0], "egos": pair[1], "mine": mine or 0})
    return out


def room(img):
    """"Packs in This Room": what a shuffle can still bring, one of them at random."""
    out = []
    for k in range(7):
        x = 115 + 169 * k
        ids, egos = [num(read(img, (x + dx - 13, 856, 26, 28), "white", lo=15, hi=25, need=.5)) for dx in (43, 86)]
        if ids is None and egos is None:
            break
        p = img[812:844, x - 11:x + 12].astype(np.float32).mean(2)
        lo, hi = np.percentile(p, 20), np.percentile(p, 98)
        g = [a for a in glyphs(np.clip((p - lo) / max(hi - lo, 1) * 1.1 - .05, 0, 1), 16, 26) if a[2] < 18] if hi - lo >= 25 else []
        d = match(max(g, key=lambda a: a[2] * a[3])[4], "narrow")[0] if g else ""
        out.append({"tier": int(d) if d.isdigit() else 1, "ids": ids or 0, "egos": egos or 0, "mine": 1})
    return out


def ink(p):
    """Light text of any strength on dark ground, brought to 0..1."""
    g = p.astype(np.float32).min(2)
    lo, hi = np.percentile(g, 40), g.max()
    return np.clip((g - lo) / max(hi - lo, 1) * 1.15 - .1, 0, 1) if hi - lo > 40 else np.zeros(g.shape, np.float32)


def span(v, h=6):
    """(x0, x1, y0, y1) of the letters in a line of text."""
    g = glyphs(v, h, 40)
    return (min(a[0] for a in g), max(a[0] + a[2] for a in g), min(a[1] for a in g), max(a[1] + a[3] for a in g), g) if g else None


OWN = 14


def switch(img, cx, y=288):
    """The switch above a card: what its left side does, what the right side gives, and which side is on."""
    left, right = img[y - 14:y + 14, cx - 106:cx - 2], img[y - 14:y + 14, cx + 8:cx + 106]
    a, b = span(ink(left)), span(ink(right))
    if not a or not b or b[1] - b[0] < 50:
        return None
    big = [g for g in b[4] if g[3] >= 9]
    n = match(max(big, key=lambda g: g[0])[4], "slab", "1234")[0] if big else ""
    blue = [float((p[:, :, 0].astype(int) - p[:, :, 2]).mean()) for p in (left, right)]
    own = b[3] - b[2] >= OWN
    return {"left": "replace" if a[1] - a[0] > 66 else "team", "own": own, "n": int(n) if n.isdigit() else 1, "on": "left" if blue[0] > blue[1] else "right"}


def craft_state(img, dx=0):
    """Craftpower on the choice screens: ('idle', n, n) while nothing is chosen, ('chosen', now, with the choice), or None.
    On the Elite reward and the Upgrade screen everything sits 46 further left."""
    one = num(read(img, (956 + dx, 144, 112, 44), "blue", lo=25, hi=32))
    if one is not None:
        return ("idle", one, one)
    old = num(read(img, (962 + dx, 150, 62, 38), "white", lo=18, hi=24))
    new = num(read(img, (1026 + dx, 150, 66, 38), "blue", lo=18, hi=24))
    return ("chosen", old, new) if old is not None and new is not None and old * .5 < new < old * 2.2 else None


def craft(img, dx=0):
    """Craftpower on the choice screens: (now, with the choice). Both are the same while nothing is chosen."""
    s = craft_state(img, dx)
    return s[1:] if s else (None, None)


def cards(img):
    """The cards of an opened pack, left to right."""
    out = []
    for x, v in words(img, 662, 700, "uptie"):
        out.append({"x": x + 20, "ego": False, "sw": switch(img, x + 20)})
    for x, v in words(img, 706, 744, "spin"):
        out.append({"x": x + 43, "ego": True, "sw": switch(img, x + 43)})
    return sorted(out, key=lambda c: c["x"])


def uptie_now(img, x):
    """Whether the Slivers of this card, its switch on the right side, complete an Uptie ("Select to Uptie")."""
    return any(abs(w + 35 - x) < 14 for w, _ in words(img, 585, 634, "select", .68))


def blurred(p):
    """A display that sharpens the picture breaks the figures into outlines; a blur puts them together again."""
    return cv2.GaussianBlur(p, (0, 0), 1)


COUNTS = {h: {(n, m): blurred(line(f"{n}/{m}", "count", h)) for m in (1, 2, 3) for n in range(m + 1)} for h in (20, 28)}


def picks(img):
    """What is chosen and what has to be: {'id': (n, m), 'ego': (n, m)}. A kind that is not in the pack is (0, 0).
    Each "n/m" is compared as a whole: the "Activate Windows" of a Windows without a key lies across them."""
    def row(x, y, w, h, size):
        v = blurred(ink(img[y:y + h, x:x + w]))
        s, r = max((float(cv2.matchTemplate(v, t, cv2.TM_CCOEFF_NORMED).max()), k) for k, t in COUNTS[size].items())
        return (s, r) if s > .6 else (0, (0, 0))
    one = max(row(1794, 962, 82, 50, 28), row(1814, 970, 62, 38, 20))      # one kind only, in the middle: "ID 0/2" is written larger, "E.G.O 0/2" is not
    id_, ego = row(1798, 954, 72, 36, 20), row(1814, 984, 62, 38, 20)
    if one[0] > max(id_[0], ego[0]):
        with_ego = any(c["ego"] for c in cards(img))
        return {"id": (0, 0) if with_ego else one[1], "ego": one[1] if with_ego else (0, 0)}
    return {"id": id_[1], "ego": ego[1]}


def visited(img):
    """"Already Visited" at the end of the title of a panel: the train only moves there."""
    t = picture("word_visited.png")
    return float(cv2.matchTemplate(img[36:124, 1736:1874], t, cv2.TM_CCOEFF_NORMED).max()) > .8


def paused(img):
    """The level of the run that lies paused in the lobby ("Continue" in the place of "Enter"), 0 if it cannot be read, None without one."""
    t = picture("word_goon.png")
    if cv2.matchTemplate(img[880:946, 1536:1728], t, cv2.TM_CCOEFF_NORMED).max() < .75:
        return None
    return num(read(img, (1618, 676, 40, 28), "bright", "slab", lo=9, hi=24, need=.6)) or 0


def double(img):
    """'You have selected 2 HE E.G.O for ...': only one of them can be equipped. A longer text above it pushes it down to the edge."""
    return bool(words(img[:, 190:360], 880, 946, "double", .7))


def thin(img):
    """Thin light text on any ground."""
    g = img.min(2).astype(np.float32)
    return np.clip(g - cv2.GaussianBlur(g, (0, 0), 4), -10, 60)


REMOVE = thin(picture("word_remove.png"))[16:36, 16:236]


def full(img, cx):
    """'Must remove 1 ID from Team to recruit' across a card. The 'Team Full' above it comes and goes."""
    x = max(0, round(cx) - 146)
    a = thin(img[450:518, x:x + 292])[16:52, 16:-16]
    return max(float(cv2.matchTemplate(a, REMOVE[:, u:u + 110], cv2.TM_CCOEFF_NORMED).max()) for u in (0, 110)) > .4


STARTERS = (500, 895, 1291, 1687)


def cost(img, x):
    """The cost of a starter: dark blue for 1 up to white for 5 and 6, on a black and blue diamond."""
    p = img[201:252, x - 15:x + 17].astype(np.float32).mean(2)
    lo, hi = np.percentile(p, 25), np.percentile(p, 98)
    if hi - lo < 40:
        return None
    g = [a for a in glyphs(np.clip((p - lo) / (hi - lo) * 1.1 - .08, 0, 1), 26, 46) if a[2] < 26]
    d, v = match(max(g, key=lambda a: a[2] * a[3])[4], "narrow", "0123456") if g else (None, 0)
    return int(d) if v > .75 else None


def start(img):
    """Costs of the four starters, and how many rolls for teams and for E.G.O are left."""
    return {"costs": [cost(img, x) for x in STARTERS],
            "teams": num(read(img, (1330, 960, 52, 48), "blue", lo=18, hi=36, need=.6)),
            "egos": num(read(img, (1601, 809, 52, 48), "blue", lo=18, hi=36, need=.6)),
            "spare": len(words(img, 836, 890, "recruit", .7))}


SEATS = [(x, y) for y in (360, 657) for x in (445, 649, 855, 1059, 1264, 1468)]
SINNERS = ["Yi Sang", "Faust", "Don Quixote", "Ryoshu", "Meursault", "Hong Lu", "Heathcliff", "Ishmael", "Rodion", "Sinclair", "Outis", "Gregor"]


def ribbon(img, x, y):
    """'field' under the gold ribbon, 'backup' under the cyan one, else 'out'."""
    for dx in (-86, 72):
        q = img[y + 4:y + 30, x + dx:x + dx + 14].astype(int).reshape(-1, 3)
        m, d = q.mean(0), q.std(0).max()
        if d < 22 and m[0] < 25 and 85 < m[1] < 170 and m[2] > m[1] + 12:
            return "field"
        if d < 22 and m[2] < 25 and 70 < m[1] < 150 and m[0] > 70:
            return "backup"
    return "out"


def roster(img):
    """The team screen: for each seat (cost, 'field' | 'backup' | 'out'), or None where nobody is."""
    out = []
    for x, y in SEATS:
        state = ribbon(img, x, y)
        p = img[y - 84:y - 50, x - 74:x - 42].astype(np.float32)
        v = np.minimum((p[:, :, 0] - p[:, :, 0].min()) / max(np.ptp(p[:, :, 0]), 1), (p[:, :, 1] - np.percentile(p[:, :, 1], 40)) / max(np.percentile(p[:, :, 1], 98) - np.percentile(p[:, :, 1], 40), 1))
        q = [a for a in glyphs(np.clip(v * 1.25 - .2, 0, 1), 15, 27) if 4 < a[2] < 18]
        best = max((match(a[4], "narrow", "0123456")[::-1] for a in q), default=(0, None))
        c = int(best[1]) if best[0] > .55 else None
        there = state != "out" or img[y + 40:y + 100, x - 70:x + 70].max(2).mean() > 30
        out.append((c, state) if there else None)
    return out


def respite(img):
    """Universal E.G.O and identity Slivers at a Respite, and which of its buttons can be used."""
    return {"ego": num(read(img, (270, 688, 58, 54), "green", lo=34, hi=50, need=.6)), "uni": num(read(img, (270, 762, 58, 54), "gold", lo=34, hi=50, need=.6)),
            "exchange": lit(img, (120, 565, 170, 50)), "threadspin": lit(img, (390, 690, 170, 34)), "spend": lit(img, (370, 764, 210, 34))}


def slivers(img):
    """Universal identity Slivers in hand, from the card screen."""
    return num(read(img, (1784, 200, 62, 50), "blue", lo=28, hi=46, need=.6))


def craft_elite(img):
    """The Craftpower line of the Elite reward and Upgrade screens: the number at its end ('278 > 278~299' gives 299)."""
    box = (852, 144, 180, 46)
    v = soft(img[box[1]:box[1] + box[3], box[0]:box[0] + box[2]], "blue")
    wave = [g for g in glyphs(v, 5, 13) if g[2] > 9]
    x = box[0] + (wave[-1][0] + wave[-1][2] if wave else 0)
    if not wave:                                         # one number: large while nothing is chosen, small after the arrow
        g = glyphs(v, 18, 34)
        if not g:
            return None
    return num(read(img, (x, box[1], box[0] + box[2] - x, box[3]), "blue", lo=18, hi=34, need=.6))


def craft_old(img):
    """The white number left of the arrow on the same line: the Craftpower without the choice."""
    g = [a for a in glyphs(soft(img[144:190, 872:985], "white"), 18, 30)]
    if not 2 <= len(g) <= 4 or g[0][0] < 2 or any(a[2] > 11 for a in g) or max(b[0] - a[0] - a[2] for a, b in zip(g, g[1:])) > 5:
        return None                                      # with a long range behind it the number touches the word before it
    s = "".join(match(a[4], "narrow")[0] for a in g)
    return int(s) if s.isdigit() else None


def incoming(img):
    """Where the identities on offer stand after an Elite: three around the middle, or two or one when the Sinner has no more left."""
    art = [img[480:600, x - 25:x + 25].std() > 12 for x in (850, 1017, 1183, 1350, 1515)]
    n = 2 if art[1] or art[3] else 3 if art[0] or art[4] else 1
    return [round(1183 + 333 * (i - (n - 1) / 2)) for i in range(n)]


TEMPTATION = (417, 787, 1158)


def signed(img, box):
    """'+54' in blue or '-44' in red, in thin text."""
    x, y, w, h = box
    p = img[y:y + h, x:x + w]
    for how, sign in (("blue", 1), ("red", -1)):
        c = [a for a in chars(soft(p, how), 13) if a[1] >= 3]
        d = [match(a[3], "plain") for a in c]
        d = [b if b[1] > .6 else split(a[3], "plain") for a, b in zip(c, d)]      # figures that touch
        if d and all(v > .6 for _, v in d):
            return sign * int("".join(k for k, _ in d))
    return None


def temptation(img):
    """The three offers: what each costs in rolls and brings in Craftpower, whether it is a Sinner the team does not have, and the rolls that are left."""
    out = []
    for x in TEMPTATION:
        out.append({"x": x, "new": float(img[565:572, x - 5:x + 6].min(2).mean()) < 90, "rolls": num(read(img, (x + 14, 228, 50, 46), "red", lo=24, hi=42, need=.6)) or 0, "gain": signed(img, (x - 40, 758, 170, 50))})
    return out, num(read(img, (1606, 182, 60, 60), "blue", lo=30, hi=50, need=.6))


SCHEMAS = [picture(f"word_schema{k}.png") for k in range(1, 6)]


def edges(p):
    w = p.min(axis=2).astype(np.float32)
    return w - cv2.GaussianBlur(w, (0, 0), 6)


def schema(img):
    """Which Schema the map belongs to, from the label at the top left: (number, score)."""
    a = edges(img[44:120, 292:356])
    v = [float(cv2.matchTemplate(a, edges(t)[4:-4, 4:-4], cv2.TM_CCOEFF_NORMED).max()) for t in SCHEMAS]
    k = int(np.argmax(v))
    return k + 1, round(v[k], 2)


PACK_SEATS = [(x, y) for y in (331, 600) for x in (267, 539, 811, 1083, 1355, 1627)]


def in_team(img):
    """Which of the twelve Sinners the label 'In Team' stands under on the Sinner pack screen."""
    out = []
    for x, y in PACK_SEATS:
        q = img[y - 12:y + 12, x - 18:x + 60].astype(int)
        out.append(int(((q[:, :, 0] - q[:, :, 2] > 60) & (q[:, :, 0] > 150)).sum()) > 150)
    return out


UPTIE_SEATS = [(x, y) for y in (0, 275) for x in (296, 563, 831, 1099, 1368, 1637)]


def upties(img):
    """The twelve cards on the Uptie screens: the level it has now (1 to 3), 0 when it cannot be raised, None when nobody is there."""
    out = []
    for x, y in UPTIE_SEATS:
        red = img[y + 302:y + 334, x - 40:x + 40].astype(int)
        if ((red[:, :, 2] - red[:, :, 1] > 70) & (red[:, :, 2] > 110)).mean() > .3:
            out.append(0)
            continue
        v = soft(img[y + 392:y + 420, x - 14:x + 26], "gold")
        bars = sum(1 if g[2] <= 7 else 2 for g in glyphs(v, 11, 24) if g[2] <= 7 or 10 <= g[2] <= 13 and g[3] >= 19)      # a scaled window can join two strokes
        out.append(bars if 1 <= bars <= 3 else None)
    return out


def popup_gain(img):
    """'Craftpower 342 +35' on the removal popup: what is left of the gain once the marked card is gone."""
    g = glyphs(soft(img[112:152, 1484:1570], "white"), 5, 34)
    d = "".join(match(a[4], "narrow", "0123456789")[0] for a in g if a[3] >= 21)
    sign = [a for a in g if a[3] < 21 and a[2] >= 9]
    return (int(d) if sign and sign[0][3] > 11 else -int(d)) if d else None


def failed(img):
    """The retries left when the Battle Report is about a lost fight (a red FAILED in the background), None after a won one."""
    p = img[800:940, 600:1340].astype(int)
    if ((p[:, :, 2] - p[:, :, 1] > 35) & (p[:, :, 2] - p[:, :, 0] > 35)).sum() < 2000:
        return None
    if not words(img, 962, 1014, "retry", .8):
        return 0
    n = num(read(img, (1484, 966, 40, 42), "blue", lo=12, hi=30, font="plain", need=.5))
    return 0 if n is None else n


def popup_count(img):
    """'Select 2 Identity(ies) to remove': how many have to go."""
    c = [match(a[3], "plain") for a in chars(soft(img[124:150, 876:908], "blue"), 14) if a[1] >= 5]
    return next((int(d) for d, v in c if v > .7 and d in "123456"), None)


def chosen(img, cards, need):
    """The chosen cards: as many of each kind as the counter says, the ones with the strongest blue frame (the pointer lights one up too, weaker)."""
    out = []
    for kind in (False, True):
        c = sorted((k for k in cards if k["ego"] == kind), key=lambda k: -blue_frame(img, k["x"]))
        out += c[:need["ego" if kind else "id"][0]]
    return out


def blue_frame(img, cx):
    x = round(cx)
    r = []
    for side in (range(x - 126, x - 109), range(x + 110, x + 127)):
        col = img[560:760, side.start:side.stop].astype(int)
        r.append(float(np.median(col[:, :, 0] - np.maximum(col[:, :, 1], col[:, :, 2]), 0).max()))
    return min(r)


def lit(img, box):
    """Whether a button is lit blue."""
    x, y, w, h = box
    p = img[y:y + h, x:x + w].astype(int)
    return float((p[:, :, 0] - p[:, :, 2]).mean()) > 40


def rewards(img):
    """The middles of the reward cards that can be taken after a Schema's boss, by their bright titles.
    One that cannot be taken is grey and stands behind the others."""
    p = img[330:400].astype(int)
    out = []
    for x in np.flatnonzero(((p[:, :, 0] > 200) & (p[:, :, 0] - p[:, :, 2] > 60)).any(0)):
        if out and x - out[-1][1] < 60:
            out[-1][1] = x
        else:
            out.append([x, x])
    return [int(a + b) // 2 for a, b in out if b - a > 40]


def health(img):
    """What is left of both sides in a fight: ((now, full), (now, full)), None for a side that cannot be read.
    The numbers stand higher while there are only up to six fighters."""
    out = []
    for x0, x1, how in ((86, 330, "green"), (1560, 1850, "red")):
        got = None
        for y in (808, 775):
            words, end = [], -99
            for x, _, w, h, p in glyphs(soft(img[y:y + 31, x0:x1], how), 3, 31):
                if x - end > 6:
                    words.append("")
                end = x + w
                if h >= 17:
                    d, v = match(p, "narrow")
                    words[-1] += d if v > .6 else "?"
            k = next((i for i, t in enumerate(words) if t == "/"), 0)
            m, n = (words[k - 1], words[k + 1]) if 0 < k < len(words) - 1 else ("", "")
            if m.isdigit() and n.isdigit() and int(m) <= int(n) and (m[0] != "0" or m == "0"):      # '4,079' can lose its first digit in the effects
                got = (int(m), int(n))
                break
        out.append(got)
    return tuple(out)


def result(img):
    """The page at the end of a run: won or not, the Schema reached, fights won, pass EXP and the week's EXP."""
    return {"won": bool(words(img, 104, 146, "won", .8)), "progress": ratio(img, (1296, 48, 80, 50), "blue", 18, 40), "fights": num(read(img, (1520, 50, 50, 46), "blue", lo=18, hi=40, need=.6)),
            "exp": num(read(img, (493, 60, 62, 36), "blue", "exp", 12, 30, .5)), "week": num(read(img, (1105, 96, 46, 30), "blue", lo=12, hi=26, need=.5))}


def ratio(img, box, how, lo, hi, font="narrow", need=.6):
    """'2/3' as (2, 3)."""
    s = read(img, box, how, font, lo, hi, need)[0]
    a, _, b = s.partition("/")
    return (int(a), int(b)) if a.isdigit() and b.isdigit() else None
