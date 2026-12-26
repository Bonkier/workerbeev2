# SPDX-License-Identifier: GPL-3.0-or-later
"""Every choice of a run, without any input or capture, so it can be tried on recorded pictures."""
from functools import lru_cache

# what one more stop is worth: 1 is about 5% more strength in the last fight (a level is 3%, for good, the rest are the cards)
WORTH = {"sword": 1.0, "elite": 2.0, "plus": 1.1, "eye": .8, "event": 0.0, "choice": 0.0, "blank": .4, "unknown": .75}
ELITE = {1: 1.5, 2: 1.7, 3: 2.1, 4: 2.2, 5: 3.0}
EXTRA = {1: (.10, 1.15), 2: (.16, 1.3), 3: (.24, 1.5), 4: (.8, 2.0), 5: (2.6, 1.6)}
# an extra roll raises the enemies of this Schema by 1 to 5 levels: what the first one costs, and how much dearer each further one is
KEPT = {1: .35, 2: .4, 3: .5, 4: .7, 5: 0}                # a bonus roll that is left over goes on to the next Schema, a normal one is lost
HIDDEN = .6                                               # what a spare roll is worth while the way to the boss is not on the map yet
GIFT = {1: .7, 2: .7, 3: .7, 4: .5, 5: .5}                # the free Uptie of a Respite, which can be a roll instead
BOSS = 6.0
WALK = True                                               # a cleared place can be entered again, which only moves the train
STOPS = ("sword", "elite", "plus", "eye", "event", "choice", "boss", "final", "blank", "unknown")      # an event is declined, that costs nothing
SIDES = ((1, 0), (-1, 0), (0, 1), (0, -1))


def steps(edges, start, far=99):
    """Distance from one cell to every other along the lines."""
    seen, ring = {start: 0}, [start]
    while ring:
        nxt = []
        for c in ring:
            if seen[c] == far:
                continue
            for n in edges.get(c, ()):
                if n not in seen:
                    seen[n] = seen[c] + 1
                    nxt.append(n)
        ring = nxt
    return seen


def graph(nodes, joins, doors=()):
    """Neighbours of every cell. Behind a door lies an unknown node with one more behind it."""
    e = {c: set() for c in nodes}
    for a, b in joins:
        if a in nodes and b in nodes:
            e[a].add(b)
            e[b].add(a)
    kinds = dict(nodes)
    for a, side in doors:
        prev = a
        for k in (1, 2):
            c = (a[0] + side[0] * k, a[1] + side[1] * k)
            if c in nodes:
                break
            kinds.setdefault(c, "unknown")
            e.setdefault(c, set()).add(prev)
            e[prev].add(c)
            prev = c
    return kinds, e


def link(kinds, edges, here, tips=()):
    """Joins a boss that is in sight but whose line is not drawn yet to the nearest node the train can get to, a Respite first. Only behind a tip can the map go on."""
    boss = next((c for c, k in kinds.items() if k in ("boss", "final")), None)
    reach = steps(edges, here)
    if not boss or boss in reach:
        return kinds, edges
    far = lambda c: abs(c[0] - boss[0]) + abs(c[1] - boss[1])
    kinds, edges = dict(kinds), {c: set(n) for c, n in edges.items()}
    c = min([c for c in reach if c in tips] or reach, key=lambda c: (far(c), kinds.get(c) != "plus", reach[c]))
    while c != boss:
        dx, dy = boss[0] - c[0], boss[1] - c[1]
        ways = [(c[0] + (dx > 0) - (dx < 0), c[1])] * (dx != 0) + [(c[0], c[1] + (dy > 0) - (dy < 0))] * (dy != 0)
        n = next((w for w in ways if w == boss), None) or next((w for w in ways if w not in kinds), ways[0])
        kinds.setdefault(n, "unknown")
        edges.setdefault(c, set()).add(n)
        edges.setdefault(n, set()).add(c)
        c = n
    return kinds, edges


def spend(schema, uni):
    """What a Respite is worth: the free Uptie and what the universal Slivers in hand buy there."""
    return GIFT[schema] + (.5 * min(3, (uni or 0) // 4) if schema < 4 else .4 * min(4, (uni or 0) / 5.5))


def ease(health, risk, schema):
    """How much an extra roll really costs, from the health left after the last fight."""
    if health is None:
        return 1.0
    f = 1.0 if health >= .82 else 1.5 if health >= .7 else 2.5 if health >= .5 else 4.0
    return f * 1.3 if risk == "hard" else f


def ends(kinds, edges, rolled, here):
    """Open places the map may go on behind: a roll of n shows what is within n steps, so of a place n steps away the neighbours are still unknown."""
    known = set()
    for c, n in rolled.items():
        known |= set(steps(edges, c, n - 1))
    return {c for c, k in kinds.items() if (k in STOPS or c == here) and k not in ("boss", "final") and c not in known}


def plan(kinds, edges, here, moves, schema, die=None, open_cells=None, elite_ok=True, spend=1.1, limit=6, ease=1.0, bonus=9, used=0, rolled=None):
    """Best stop for this roll, or the value of rolling when die is None: (value, cell or None to roll again, [(value, cell)...]).
    used: the extra rolls this Schema has seen so far, rolled: {cell: highest roll thrown there}."""
    dist = {}
    tips = ends(kinds, edges, rolled, here) if rolled else set()
    kinds, edges = link(kinds, edges, here, tips)
    boss = next((c for c, k in kinds.items() if k in ("boss", "final")), None)
    worth = dict(WORTH, elite=ELITE.get(schema, 2.0), plus=spend, eye=WORTH["eye"] if schema < 4 else .3)      # its offers cost rolls, and a full team has little use for them
    if not elite_ok:
        worth["elite"] = .2
    first, grow = EXTRA.get(schema, (.5, 2.0))
    price, kept = lambda n: first * grow ** (used + n) * ease, KEPT.get(schema, .35)      # of the extra roll after n more of them
    toll = lambda n, ext: price(ext) * (grow ** n - 1) / (grow - 1) if n > 0 else 0.0      # of n in a row

    def near(c):
        if c not in dist:
            dist[c] = steps(edges, c, 3)
        return dist[c]

    to_boss = steps(edges, boss) if boss else {}
    hidden = here not in to_boss
    goals = {c: steps(edges, c) for c, k in kinds.items() if c in tips or k in STOPS and worth.get(k, 1) > 0}      # the open places that are worth a walk
    back = {c: min((goals[u][c] for u in tips if c in goals[u]), default=0) for c in kinds}      # a dead end costs the way back to where the map may go on

    def rest(c, left, ext, gone=0):
        """What the way to the boss still costs when the search stops looking, some steps of it gone already."""
        need = max(0, (to_boss[c] if c in to_boss else (abs(c[0] - boss[0]) + abs(c[1] - boss[1]) if boss else 4) + back.get(c, 0)) / 2.0 - gone / 2)
        spare = max(0.0, left - need)
        return BOSS * .9 - toll(need - left, ext) + (spare * HIDDEN if hidden else min(spare, bonus) * kept)

    @lru_cache(maxsize=None)
    def rolling(c, done, left, depth, ext=0):
        """Expected value of standing on c with `left` rolls, after `ext` extra ones."""
        if depth == 0 or (hidden and not any(worth[kinds[t]] > 0 for t in options(c, done, 3))):      # what lies further on shows itself there
            return rest(c, left, ext)
        cost, l2, e2 = (0.0, left - 1, ext) if left > 0 else (price(ext), 0, ext + 1)
        return sum(best(c, done, l2, depth, d, e2)[0] for d in (1, 2, 3)) / 3 - cost

    def options(c, done, d):
        return [t for t, k in near(c).items() if 0 < k <= d and t not in done and kinds.get(t) in STOPS]

    @lru_cache(maxsize=None)
    def walks(c, done, d):
        """Cleared places in reach that lie on the way to an open one that is not: stopping there costs nothing but the roll."""
        out = set()
        for u, f in goals.items():
            if u not in done and f.get(c, 0) > d:
                t = min((t for t, k in near(c).items() if 0 < k <= d and t in done), key=lambda t: (f[t], t), default=None)
                if t is not None and f[t] < f[c]:
                    out.add(t)
        return sorted(out)

    @lru_cache(maxsize=None)
    def best(c, done, left, depth, d, ext):
        top = (-1e9, None)
        for t in options(c, done, d):
            v = after(c, done, left, depth, t, ext)
            if v > top[0]:
                top = (v, t)
        for t in walks(c, done, d) if WALK else ():
            v = rolling(t, done, left, depth - 1, ext)
            if v > top[0]:
                top = (v, t)
        if hidden and c in tips:                          # the train can also go on into what this roll uncovers
            top = max(top, (rest(c, left, ext, d), c))
        if not options(c, done, 3) and top[1] is None:
            return (rest(c, left, ext) - .8, None)
        again = rolling(c, done, left, depth - 1, ext)    # nowhere to stop, or nowhere good: the roll is given up and the train stays
        return top if top[0] >= again else (again, None)

    def after(c, done, left, depth, t, ext=0):
        k = kinds[t]
        if k in ("boss", "final"):
            return BOSS + min(left, bonus) * kept
        v = rolling(t, done | {t}, left, depth - 1, ext)
        if k == "plus":
            v = max(v, rolling(t, done | {t}, left + 1, depth - 1, ext) - GIFT.get(schema, .5))
        return worth[k] + v

    clear = frozenset(c for c, k in kinds.items() if k in ("clear", "train"))
    if die is None:
        return rolling(here, clear, moves, limit), None, []
    cells = open_cells if open_cells is not None else options(here, clear, die)
    out = [(after(here, clear, moves, limit, t) + .02 * worth.get(kinds[t], 1), t) for t in cells if kinds.get(t) in STOPS and t not in clear]      # of two equal ways the one that pays at once
    out = sorted(out + ([(rolling(t, clear, moves, limit - 1), t) for t in walks(here, clear, die)] if WALK else []), reverse=True)
    if not out:
        return -1e9, None, []
    again = rolling(here, clear, moves, limit - 1)
    return (out[0][0], out[0][1], out) if out[0][0] >= again - .2 else (again, None, out)


# ---------------------------------------------------------------- the fight

SAVE = True                                               # E.G.O only when a regular fight goes badly: their animations take 60% of the time


def lazy(schema, stop, risk, health):
    return SAVE and stop == "sword" and (1 if health is None else health) >= {"easy": .5, "fair": .7 if schema < 5 else .8}.get(risk, 2)


def trouble(mine, his):
    """(now, full) of both sides: is the own side losing health too fast? Only winning counts, health is full again at the next fight."""
    a, b = 1 - mine[0] / mine[1], 1 - his[0] / his[1]
    return (a > .2 and a > .65 * b) or (a > .12 and a > 1.2 * b)


def hopeless(stop, foe, spared, lost):
    """After a lost fight: is the run better given up than the fight repeated? The rewards are the same.
    foe: the health the enemies had left, spared: E.G.O was held back, lost: times in a row."""
    return foe is not None and not spared and stop != "final" and foe > (.5 if lost < 2 else .35)


def calm(mine, his, stop):
    """An Elite or boss that goes down this well needs no E.G.O for the moment: at this pace three quarters of the own health would be left. Not on the final boss, it heals."""
    a, b = 1 - mine[0] / mine[1], 1 - his[0] / his[1]
    return SAVE and b > .15 and a < {"elite": .25, "boss": .2}.get(stop, 0) * b


# ---------------------------------------------------------------- packs and cards

# Craftpower one pick brings on average, by Schema and tier of the pack (65 packs of the coached run and the bot's)
ID = {1: (5.5, 7, 9, 12, 20, 30), 2: (6, 9, 12, 16, 25, 35), 3: (8, 12, 17, 22, 35, 50), 4: (7, 10, 14, 22, 45, 75), 5: (5, 8, 11, 19, 45, 80)}
EGO = {1: (11, 14, 15, 17, 18, 20), 2: (9, 12, 12, 15, 17, 20), 3: (5, 6, 7, 10, 14, 20), 4: (7, 10, 13, 20, 22, 25), 5: (8, 10, 13, 22, 25, 28)}
ROOM = {1: 17, 2: 17, 3: 13, 4: 13, 5: 8}                 # more for an identity while the team has a free place


def pack_value(k, free, schema):
    """What a pack on offer is worth."""
    t = min(6, max(1, k["tier"] or 1)) - 1
    return k["ids"] * ID[schema][t] + k["egos"] * EGO[schema][t] + min(k["mine"], 3) + min(k["ids"], max(free, 0)) * ROOM[schema]


SHUFFLE = {1: 2.5, 2: 2.5, 3: 2, 4: 2, 5: 1}              # what a shuffle has to bring, in the same points


def pack_choice(ks, free, schema, shuffles, room):
    """('take', index) or ('shuffle', index), the value of every pack, and what the shuffles promise.
    A shuffle swaps a pack for a random one of the list below, so the weakest one goes and the best one stays."""
    v = [pack_value(k, free, schema) for k in ks]
    more = tuple(sorted(pack_value(k, free, schema) for k in room))
    price = SHUFFLE.get(schema, 3)

    @lru_cache(maxsize=None)
    def ahead(top, rest, n):
        if not rest or n <= 0:
            return top
        go = sum(ahead(max(top, x), rest[:i] + rest[i + 1:], n - 1) for i, x in enumerate(rest)) / len(rest) - price
        return max(top, go)

    top = max(range(len(v)), key=v.__getitem__)
    low = min(range(len(v)), key=v.__getitem__)
    gain = ahead(v[top], more, shuffles or 0) - v[top]
    return ("shuffle", low, v, gain) if gain > .01 else ("take", top, v, gain)


UNIVERSAL, EGO_SLIVER = {1: 8.0, 2: 8.0, 3: 7.0, 4: 5.0, 5: 2.5}, 3.0      # late in a run they only bring IVs (+9 each), and most identities are at their limit
ABSENT = 4.0                                             # a Sliver of a Sinner who is not in the team


def sliver_value(card, schema=3, uni=0):
    """What the Slivers behind the switch of a card are worth in Craftpower. uni: the universal ones in hand."""
    s = card.get("sw")
    if not s:
        return 0.0
    if card["ego"]:
        return s["n"] * EGO_SLIVER
    if not s["own"]:
        return s["n"] * (UNIVERSAL.get(schema, 7.0) if schema < 5 or (uni or 0) < 18 else .8)
    if s["left"] == "team":
        return s["n"] * ABSENT
    step = min(10.0, max(2.0, 5 - (card["gain"] or 0) / 10)) * (1 if schema < 5 else .5)      # the more a swap would lose, the stronger the one he has: Uptie III gave +40 on a cost of 5, +21 on 4
    return max(card.get("uptie") or 0, s["n"] * step)


def asked(cards):
    """What a pack of these cards asks for when its counters cannot be read: one of 2 or 3, two of 4 or 5, three of 6 or 7."""
    n = sum(c["ego"] for c in cards)
    return {kind: (0, max(k // 2, min(k, 1))) for kind, k in (("id", len(cards) - n), ("ego", n))}


def card_choice(cards, need, free=0, loss=12, schema=3, uni=0):
    """cards: [{ego, sw, gain (Craftpower of taking it, None when unread)}], need: {'id': n, 'ego': m}, free: open places in the team,
    loss: what the weakest member is worth. Returns ([(index, 'left' | 'right')], margin): margin is how much a recruit that pushes
    somebody out is ahead of the next best option (None when nobody has to leave), and the value of every pick."""
    out, margin, worth, pushed = [], None, [], 0         # the second one who has to leave is worth more than the first
    for kind, n in (("id", need["id"]), ("ego", need["ego"])):
        rest = [i for i, c in enumerate(cards) if c["ego"] == (kind == "ego")]
        for _ in range(n):
            rows = []
            for i in rest:
                c = cards[i]
                new = kind == "id" and (not c["sw"] or c["sw"]["left"] == "team")
                push = new and free <= 0
                rows.append(((c["gain"] or 0) - (max(loss, 0) + 12 * pushed if push else 0), i, "left", new, push))
                if c["sw"]:
                    rows.append((sliver_value(c, schema, uni), i, "right", False, False))
            if not rows:
                break
            rows.sort(key=lambda r: -r[0])
            v, i, side, new, push = rows[0]
            if push:
                m = v - max([r[0] for r in rows[1:] if not r[4]] or [-99])
                margin = m if margin is None else min(margin, m)
                pushed += 1
            free -= new
            rest.remove(i)
            out.append((i, side))
            worth.append((v, kind))
    return out, margin, worth


GOOD = {"id": {1: 16, 2: 26, 3: 34, 4: 40, 5: 50}, "ego": {1: 10, 2: 12, 3: 14, 4: 16, 5: 16}}
KEEP = {1: 2, 2: 3, 3: 3, 4: 2, 5: 0}                    # reshuffles kept for the packs


def card_to_swap(cards, pick, worth, schema, loss, uni=0):
    """Index of the card to reshuffle, or None (every card can be reshuffled once): the poorest one of the kind whose worst pick is furthest below what the Schema should give."""
    short = {}
    for v, kind in worth:
        gap = (GOOD[kind].get(schema, 40) - v) * (.4 if kind == "ego" else 1)      # E.G.O bring little either way
        if gap > 2:
            short[kind] = max(gap, short.get(kind, 0))
    taken = {i for i, _ in pick}
    for kind in sorted(short, key=lambda k: -short[k]):
        rest = [i for i, c in enumerate(cards) if c["ego"] == (kind == "ego") and i not in taken and not c.get("swapped") and (kind == "id" or c["gain"])]
        if rest:
            value = lambda c: max((c["gain"] or 0) - (loss if c.get("full") else 0), sliver_value(c, schema, uni))
            return min(rest, key=lambda i: value(cards[i]))
    return None


ROLL = {1: 12, 2: 16, 3: 24, 4: 40, 5: 70}               # what a roll is worth in Craftpower


def temptation(offers, rolls, free, loss, schema):
    """(index of the offer to take or None, margin over the next best, value of every offer)."""
    rows = []
    for i, o in enumerate(offers):
        if o["gain"] is not None and o["rolls"] <= (rolls or 0):
            rows.append((o["gain"] - (loss if o["new"] and free <= 0 else 0) - o["rolls"] * ROLL.get(schema, 40), i))
    rows.sort(reverse=True)
    if not rows or rows[0][0] < 8:
        return None, None, rows
    return rows[0][1], rows[0][0] - max(0, rows[1][0] if len(rows) > 1 else 0), rows
