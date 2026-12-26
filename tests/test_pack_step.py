# SPDX-License-Identifier: GPL-3.0-or-later
"""The pack step. Two reports on it: "it seems to have taken a pack that
wasn't in priority" and "it doesn't scroll down all the way and unfortunately
misses the pack on the last row". The search list is walked to its real end
and only the wanted card is taken; the floor's cards are read while they still
swing, a refresh is seen to deal new ones, and a dropped pull is made again."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from wbcore import ops, pack
from wbcore.detection import ColorMode
from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
from wbcore.regionspec import WindowGeometry
from wbcore.utils import params as p
from wbcore.utils import utils as U
from wbcore.utils.paths import FLOORS, HARD_FLOORS, PACK_TWINS, PACKS, PTH
from wbcore.vision.finder import Finder


class _Clock:
    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _Hit:
    def __init__(self, center=(1000, 500)):
        self.center = center


# --- the search window's list ------------------------------------------------

_NAMES = {}
for _name, _key in PACK_SEARCH_KEYS.items():
    if "ps_" + _name in PTH and _key not in pack._SECTION_BASE:
        _NAMES.setdefault(_key, _name)


def _lit(card):
    """A card with the pointer on it: orange all over, in a bright frame."""
    card = card * (0.74, 0.80, 0.69) + (1, 18, 62)
    card = np.clip(card, 0, 255).astype(np.uint8)
    cv2.rectangle(card, (2, 18), (154, 290), (60, 150, 255), 5)
    return card


class SearchList:
    """The search window's list, drawn from the card art itself: five cards
    to a row, 320 px from row to row, 32 px a wheel notch, seen through the
    window's frame, the card under the pointer lit up. `wheel(turn, notches)`
    is what the game makes of a turn, as [(seconds until it moves, notches)];
    with `on_cards` it does nothing while the pointer is between two cards.
    `labelled` cards wear the red Unselectable label."""

    TOP, BOTTOM = 240, 790
    LEFT = (888, 1064, 1240, 1416, 1592)

    def __init__(self, names, wheel=None, on_cards=False, labelled=()):
        self.names = list(names)
        self.wheel = wheel or (lambda turn, notches: [(0, notches)])
        self.on_cards, self.labelled = on_cards, labelled
        rows = -(-len(self.names) // 5)
        self.end = max(87 + 320 * rows - (self.BOTTOM - self.TOP), 0)
        self.offset, self.turns, self.pointer = 0, 0, (700, 180)
        self.coming, self.drawn, self.clock = [], {}, _Clock()

    def top(self, i):
        return 313 + 320 * (i // 5) - self.offset

    def under(self):
        """The card the pointer is on, or None."""
        x, y = self.pointer
        for i in range(len(self.names)):
            if (8 <= x - self.LEFT[i % 5] <= 149 and 17 <= y - self.top(i) <= 290
                    and self.TOP <= y <= self.BOTTOM):
                return i
        return None

    def scroll(self, notches, x=None, y=None):
        self.turns += 1
        self.pointer = (x, y)
        if not self.on_cards or self.under() is not None:
            self.coming += [(self.clock.now + wait, n)
                            for wait, n in self.wheel(self.turns, notches)]

    def card(self, i, lit):
        if (i, lit) not in self.drawn:
            card = cv2.imread(PTH["ps_" + self.names[i]])
            card = _lit(card) if lit else card
            if self.names[i] in self.labelled:
                card[36:76] = cv2.imread(PTH["unselectable"])[:, 3:160]
            self.drawn[i, lit] = card
        return self.drawn[i, lit]

    def shot(self, region=(0, 0, 1920, 1080)):
        for turn in [t for t in self.coming if t[0] <= self.clock.now]:
            self.coming.remove(turn)
            self.offset = min(max(self.offset - 32 * turn[1], 0), self.end)
        frame, lit = np.full((1080, 1920, 3), 14, np.uint8), self.under()
        for i in range(len(self.names)):
            y, x = self.top(i), self.LEFT[i % 5]
            first, last = max(y, self.TOP), min(y + 296, self.BOTTOM)
            if first < last:
                frame[first:last, x:x + 157] = self.card(i, i == lit)[first - y:last - y]
        x, y, w, h = [int(v) for v in region]
        return frame[y:y + h, x:x + w]

    def name_at(self, hit):
        col = min(range(5), key=lambda i: abs(self.LEFT[i] + 78 - hit.center[0]))
        row = round((hit.center[1] + self.offset - 313 - 148) / 320)
        return self.names[row * 5 + col]

    def show(self, monkeypatch):
        rgb, gray = (Finder(window=WindowGeometry.identity(), color_mode=mode,
                            backend=lambda r: self.shot((r.x, r.y, r.w, r.h)))
                     for mode in (ColorMode.RGB, ColorMode.GRAY))
        bot = ops.Ops(rgb, None, None, default_conf=0.9, finder_gray=gray)
        bot.scroll = self.scroll
        monkeypatch.setattr(pack, "ops", bot)
        monkeypatch.setattr(pack, "screenshot", self.shot)
        monkeypatch.setattr(pack, "time", self.clock)
        return self


def floor_names(level, hard):
    """The packs a floor's search window lists, in its order, two-part packs
    aside."""
    return [_NAMES[key] for key in (HARD_FLOORS if hard else FLOORS)[level]
            if key in _NAMES]


def card_of(name):
    return pack._find_search_card("ps_" + name, PACK_SEARCH_KEYS[name])


def hunt(name):
    found = pack._hunt_search_list([("ps_" + name, PACK_SEARCH_KEYS[name])], "T")
    return found and found[2]


@pytest.mark.parametrize("level", (1, 4, 5))
@pytest.mark.parametrize("hard", (False, True))
def test_the_last_card_of_a_floors_list_is_reached(monkeypatch, level, hard):
    names = floor_names(level, hard)
    shown = SearchList(names).show(monkeypatch)
    hit = hunt(names[-1])
    assert hit is not None and shown.name_at(hit) == names[-1]


def test_a_card_on_the_first_screen_is_taken_without_scrolling(monkeypatch):
    names = floor_names(4, True)
    shown = SearchList(names).show(monkeypatch)
    assert shown.name_at(hunt(names[2])) == names[2]
    assert shown.turns == 0


def test_a_list_without_the_pack_is_read_to_its_end_and_given_up(monkeypatch):
    names = [n for n in floor_names(4, True) if n != "Hatred and Despair"]
    shown = SearchList(names).show(monkeypatch)
    ways, turn = [], shown.scroll

    def scroll(*args):
        turn(*args)
        shown.shot()
        ways.append(shown.offset)
    pack.ops.scroll = scroll
    assert hunt("Hatred and Despair") is None
    assert max(ways) == shown.end and ways[-1] == 0        # down, and up again


# One report: "pack search simply failed because it scrolled over line 2
# twice". The bot's own pointer rested on its column, and a card with the
# pointer on it is too orange for its picture.
@pytest.mark.parametrize("wanted", (
    "Line 2", "A Certain World", "Nocturnal Sweeping", "The Forgotten"))
def test_the_pointer_does_not_hide_the_card_it_would_rest_on(monkeypatch, wanted):
    rest = [name for name in floor_names(5, True) if name != wanted]
    shown = SearchList(rest[:17] + [wanted] + rest[17:]).show(monkeypatch)
    shown.offset, shown.pointer = 960, (1315, 582)
    assert shown.names[shown.under()] == wanted
    assert pack.ops.find("ps_" + wanted, region=pack._SAIKAI_PACK_GRID,
                         mode="gray") is None
    shown.offset, shown.pointer = 0, (700, 180)
    assert shown.name_at(hunt(wanted)) == wanted
    assert shown.under() is None


_WHEELS = {
    "twice": lambda turn, n: [(0, 2 * n)],
    "three times": lambda turn, n: [(0, 3 * n)],
    "late": lambda turn, n: [(0.4, n)],
    "in two halves": lambda turn, n: [(0, n // 2), (0.12, n - n // 2)],
    "not always": lambda turn, n: [] if turn in (1, 4, 9) else [(0, n)],
    "after a freeze": lambda turn, n: [(1.3 if turn == 3 else 0, n)],
}


@pytest.mark.parametrize("made", _WHEELS)
def test_no_card_is_left_out_whatever_the_game_makes_of_a_turn(monkeypatch, made):
    names = floor_names(5, True)
    for wanted in (names[7], "Line 2", names[-1]):
        shown = SearchList(names, wheel=_WHEELS[made]).show(monkeypatch)
        hit = hunt(wanted)
        assert hit is not None and shown.name_at(hit) == wanted


def test_a_wheel_that_is_dead_between_the_cards_is_turned_on_one(monkeypatch):
    names = floor_names(5, True)
    shown = SearchList(names, on_cards=True).show(monkeypatch)
    assert shown.name_at(hunt(names[-1])) == names[-1]


def test_how_far_the_list_went_is_measured(monkeypatch):
    shown = SearchList(floor_names(5, True)).show(monkeypatch)
    before = pack._list_shot()
    for way in (0, 32, 160, 320):
        shown.offset = way
        assert abs(pack._list_way(before, pack._list_shot()) - way) <= 1
    shown.offset = 960
    assert pack._list_way(before, pack._list_shot()) is None


def test_the_red_label_hides_no_card_and_is_read_on_its_own_only(monkeypatch):
    names = floor_names(5, True)
    i = names.index("Line 2")
    beside = names[i - 1 if i % 5 else i + 1]
    shown = SearchList(names, labelled=("Line 2",)).show(monkeypatch)
    hit = hunt("Line 2")
    assert shown.name_at(hit) == "Line 2" and pack._marked_unselectable(hit)
    assert not pack._marked_unselectable(card_of(beside))
    shown.pointer = card_of(beside).center                  # orange, not red
    assert not pack._marked_unselectable(card_of(beside))


def test_a_card_whose_label_is_out_of_view_is_brought_down_first(monkeypatch):
    # Met on the way back up, a card comes in lower part first.
    names = floor_names(5, True)
    shown = SearchList(names, labelled=(names[7],)).show(monkeypatch)
    shown.offset = shown.end
    hit = hunt(names[7])
    assert shown.name_at(hit) == names[7] and hit.y >= shown.TOP
    assert pack._marked_unselectable(hit)


@pytest.mark.parametrize("wanted, like", (
    ("The Heartbreaking", "The Unconfronting"),
    ("The Unconfronting", "The Heartbreaking"),
    ("The Unconfronting", "The Dream Ending"),
    ("Repressed Wrath", "Unbound Wrath"),
))
def test_a_card_that_only_looks_like_it_is_passed_over(monkeypatch, wanted, like):
    # The look-alike hangs on the first screen, the wanted card four rows on.
    rest = [n for n in floor_names(4, True) if n not in (wanted, like)
            and not n.startswith("The ")][:18]
    shown = SearchList([like] + rest + [wanted]).show(monkeypatch)
    near = pack.ops.find(pack._card_part("ps_" + wanted), mode="gray",
                         region=pack._SAIKAI_PACK_GRID, conf=pack._CARD_GATE)
    assert abs(near.x - 8 - shown.LEFT[0]) <= 2         # it does pass for it
    assert card_of(wanted) is None
    assert shown.name_at(hunt(wanted)) == wanted
    SearchList([like] + rest).show(monkeypatch)
    assert hunt(wanted) is None


def test_the_two_sections_of_line_4_are_told_apart_by_their_number(monkeypatch):
    # They share one card art; the 3 in its corner is a 4 on the other one, and
    # the 3's picture fits that well enough to pass for it.
    art = "Masquerade Line 4"
    x, y, w, h = pack._PS_DIGIT_BOX
    sec3 = cv2.imread(PTH["ps_" + art])
    sec4 = sec3.copy()
    sec4[y:y + h, x:x + w] = cv2.imread(PTH["ps_line4digit4"])

    class Gray:
        @staticmethod
        def get_conf(path, region):
            return pack.ops.find(cv2.imread(path, 0), mode="gray", region=region,
                                 conf=0.0).confidence
    monkeypatch.setattr(pack, "LocateGray", Gray)
    rest = [n for n in floor_names(5, True) if n != art][:12]
    for held in ((3, 4), (4, 3), (3,), (4,)):
        for wanted in (3, 4):
            names = rest[:7] + ["section %d" % n for n in held] + rest[7:]
            shown = SearchList(names).show(monkeypatch)
            for i, card in enumerate(names):
                if card.startswith("section"):
                    face = {"section 3": sec3, "section 4": sec4}[card]
                    shown.drawn[i, False], shown.drawn[i, True] = face, _lit(face)
            found = pack._hunt_search_list([("ps_" + art, "Line4Sec%d" % wanted)], "T")
            got = found and shown.name_at(found[2])
            assert got == ("section %d" % wanted if wanted in held else None), (held, wanted)


# --- the cards on the floor screen ----------------------------------------------

_SLOTS = [(182 + 322 * i, 280, 291, 624) for i in range(5)]


def _art(key):
    rng = np.random.default_rng(sum(ord(c) * (i + 1) for i, c in enumerate(key)))
    return cv2.resize(rng.integers(0, 90, (14, 29, 3), dtype=np.uint8), (291, 140))


def _card(key):
    """A 291 px wide cut of a pack's card: art of its own, its banner on it."""
    art, banner = _art(key), cv2.imread(PTH[key])
    h, w = banner.shape[:2]
    art[50:50 + h, 145 - w // 2:145 - w // 2 + w] = banner
    return art


class Floor:
    """The floor screen by the clock. `hands` is [(time, five pack keys)]: a
    hand hangs from its time on; `gap` seconds before that the old one has
    left and nothing is in place. `arrows_off` are more stretches in which the
    arrows are dark, and `blur` is {slot: until} for the cards no look can
    read before then. A hand needs `slide` seconds to its slots: it comes from
    the left with the cards pushed together. `clips` are the cards whose clip
    can be seen."""

    def __init__(self, hands, gap=1.0, arrows_off=(), blur=None, slide=0.0,
                 clips=range(5)):
        self.hands, self.gap = hands, gap
        self.arrows_off = arrows_off
        self.blur = blur or {}
        self.slide, self.clips = slide, clips
        self.clock = _Clock()
        self.clicks = []
        rng = np.random.default_rng(3)
        self.cards = {key: _card(key) for _at, keys in hands for key in keys}
        self.moving = [cv2.resize(rng.integers(0, 160, (14, 160, 3), dtype=np.uint8),
                                  (1632, 140)) for _ in range(4)]

    def hand(self):
        now, current = self.clock.now, None
        for at, keys in self.hands:
            if now >= at:
                current = keys
            elif now >= at - self.gap:
                return None
        return current

    def way(self, slot):
        """How far the card is from its slot."""
        since = self.clock.now - max(at for at, _keys in self.hands
                                     if at <= self.clock.now)
        return round(75 * slot * max(0.0, 1 - since / self.slide)) if self.slide else 0

    def band(self):
        keys = self.hand()
        if keys is None:
            return self.moving[int(self.clock.now * 20) % 4]
        image = np.full((140, 1632, 3), 9, np.uint8)
        for slot, key in enumerate(keys):
            x = 21 + 322 * slot - self.way(slot)
            if self.clock.now >= self.blur.get(slot, 0):
                image[:, x:x + 291] = self.cards[key]
        return image

    def clip_row(self):
        image = np.full((12, 1920, 3), 9, np.uint8)
        for slot in self.clips if self.hand() else ():
            x = 328 + 316 * slot - self.way(slot)
            image[:, x - 11:x + 11] = 57
        return image

    def find(self, name, region=None, **kw):
        if name == "PackChoice":
            return _Hit()
        if name == "PackPull":
            dark = any(a <= self.clock.now < b for a, b in self.arrows_off)
            return None if self.hand() is None or dark else _Hit((100, 500))
        return None

    def click_at(self, point=None, **kw):
        assert point == pack._FLOOR_BAR_POINT
        self.clicks.append(round(self.clock.now, 2))
        self.on_click()

    def on_click(self):
        pass

    def show(self, monkeypatch):
        monkeypatch.setattr(pack, "ops", self)
        monkeypatch.setattr(pack, "time", self.clock)
        for module in (pack, U):
            monkeypatch.setattr(module, "screenshot", lambda region=None: (
                self.clip_row() if region == pack._CLIP_ROW else self.band()))
        return self


_OLD = ("HatredandDespair", "TimekillingTime", "CrawlingAbyss", "VainPride",
        "InsignificantEnvy")
_NEW = ("RepressedWrath", "TearfulThings", "HatredandDespair",
        "MurderontheWARPExpress", "TheNoonofViolet")


def _pool():
    return HARD_FLOORS[4] if set(_OLD + _NEW) <= set(HARD_FLOORS[4]) else FLOORS[4]


def test_every_card_is_named_with_its_slot(monkeypatch):
    Floor([(0.0, _OLD)]).show(monkeypatch)
    assert pack._read_cards(_pool(), _SLOTS) == {k: i for i, k in enumerate(_OLD)}


def test_looks_are_added_up_until_every_card_is_known(monkeypatch):
    floor = Floor([(0.0, _OLD)], blur={1: 0.12, 3: 0.3}).show(monkeypatch)
    assert pack._read_cards(_pool(), _SLOTS) == {k: i for i, k in enumerate(_OLD)}
    assert 0.3 <= floor.clock.now < pack._READ_LIMIT


def test_the_wanted_card_ends_the_reading_at_once(monkeypatch):
    floor = Floor([(0.0, _OLD)], blur={1: 9.0}).show(monkeypatch)
    packs = pack._read_cards(_pool(), _SLOTS, "CrawlingAbyss", only=True)
    assert packs["CrawlingAbyss"] == 2 and floor.clock.now == 0.0


def test_a_card_nobody_can_read_gets_one_more_look_at_rest(monkeypatch):
    floor = Floor([(0.0, _OLD)], blur={1: 99.0}).show(monkeypatch)
    rests = []
    monkeypatch.setattr(pack, "_wait_cards_still",
                        lambda *a, **k: rests.append(floor.clock.now) or True)
    packs = pack._read_cards(_pool(), _SLOTS)
    assert len(rests) == 1 and rests[0] >= pack._READ_LIMIT
    assert packs == {k: i for i, k in enumerate(_OLD) if i != 1}


def test_while_a_pack_is_hunted_a_card_without_a_name_holds_nothing_up(monkeypatch):
    floor = Floor([(0.0, _OLD)], blur={1: 99.0}).show(monkeypatch)
    monkeypatch.setattr(pack, "_wait_cards_still", lambda *a, **k: pytest.fail("no need to"))
    packs = pack._read_cards(_pool(), _SLOTS, "RepressedWrath", only=True)
    assert packs == {k: i for i, k in enumerate(_OLD) if i != 1}
    assert floor.clock.now <= 0.2


@pytest.mark.parametrize("first, only, rests", (
    (None, False, 1), ("Line2", True, 0), ("Line4Sec3", True, 1)))
def test_a_two_part_pack_is_named_only_at_rest(monkeypatch, first, only, rests):
    calls = []

    def scan(pool, regions, packs, first=None, at_rest=True):
        packs.update({"A": 0, "B": 1, "C": 2, "D": 3})
        if at_rest:
            packs["Line4Sec4"] = 4
        calls.append(at_rest)
        return set() if at_rest else {4}
    monkeypatch.setattr(pack, "_scan_cards", scan)
    monkeypatch.setattr(pack, "_wait_cards_still", lambda *a, **k: True)
    monkeypatch.setattr(pack, "time", _Clock())
    packs = pack._read_cards([], _SLOTS, first, only=only)
    assert calls.count(True) == rests and calls.count(False) == 1
    assert ("Line4Sec4" in packs) is bool(rests)


def test_a_card_read_beside_its_slot_is_pulled_where_it_hangs(monkeypatch):
    Floor([(0.0, _OLD)]).show(monkeypatch)
    assert pack._slot_again("CrawlingAbyss", 1, _SLOTS) == 2
    assert pack._slot_again("CrawlingAbyss", 2, _SLOTS) == 2
    assert pack._slot_again("Line2", 3, _SLOTS) == 3          # not there: kept


def test_cards_that_still_slide_in_are_waited_for(monkeypatch):
    # The arrows came 0.55 s early: the last card was read at 1347 instead of
    # 1589, and the one before it was pulled.
    floor = Floor([(0.0, _OLD)], slide=0.55).show(monkeypatch)
    floor.clock.now = 0.1
    early = pack._read_cards(_pool(), _SLOTS, _OLD[4], only=True)
    assert early[_OLD[4]] == 3
    assert pack._slot_again(_OLD[4], 3, _SLOTS) == 3
    floor.clock.now = 0.0
    assert pack._cards_in() is not None
    assert 0.5 <= floor.clock.now < 0.8
    assert pack._read_cards(_pool(), _SLOTS) == {k: i for i, k in enumerate(_OLD)}


@pytest.mark.parametrize("clips, wait", (
    (range(5), 0.0), (range(4), 0.0),                # a notice covers the last one
    ((), pack._CLIP_WAIT)))                          # a look with other clips
def test_cards_in_their_slots_hold_nothing_up(monkeypatch, clips, wait):
    floor = Floor([(0.0, _OLD)], clips=clips).show(monkeypatch)
    assert pack._cards_in() is not None
    assert floor.clock.now == pytest.approx(wait + pack._ARROWS_SETTLE, abs=0.05)


def test_the_clips_of_the_real_screen(monkeypatch):
    # The usual look, the dark one, and the notices of floor 1 over the last clip.
    rows = cv2.imread(str(Path(__file__).parent / "data" / "pack_clips.png"))
    for top in (0, 12, 24):
        for way, there in ((0, True), (4, True), (30, False), (120, False)):
            row = np.roll(rows[top:top + 12], -way, axis=1)
            monkeypatch.setattr(pack, "screenshot", lambda region: row)
            assert pack._in_slots(5) is there, (top, way)


@pytest.mark.parametrize("x, count", ((100, 5), (177, 5), (257, 4), (414, 3), (600, 3)))
def test_the_arrows_tell_how_many_cards_there_are(x, count):
    assert pack._card_count(_Hit((x, 500))) == count


def test_a_templates_features_are_worked_out_once(monkeypatch):
    sift = U.SIFTMatcher(image=np.zeros((1080, 1920, 3), np.uint8),
                         region=(0, 0, 400, 100), nfeatures=3000,
                         contrastThreshold=0.0)
    path = PTH["HatredandDespair"]
    first = sift._template_features(path)
    monkeypatch.setattr(U.SIFTMatcher, "_load_template",
                        staticmethod(lambda t: pytest.fail("read again")))
    assert sift._template_features(path) is first


# --- a card told by its art ------------------------------------------------------

_BAR = ("Line 2", "Nocturnal Sweeping", "The Dusk of Amber", "Spring Cultivation",
        "Four Houses and Greed")


@pytest.fixture
def bar(monkeypatch):
    """The floor bar's cards at rest, drawn from their art in the search
    window; the keypoint looks name none of them."""
    def show(names, zoom=1.85):
        frame = np.full((1080, 1920, 3), 12, np.uint8)
        for (x, _y, w, _h), name in zip(_SLOTS, names):
            card = cv2.resize(cv2.imread(PTH["ps_" + name]), None, fx=zoom, fy=zoom)
            left = x + (w - card.shape[1]) // 2
            frame[300:300 + card.shape[0], left:left + card.shape[1]] = card
        monkeypatch.setattr(pack, "screenshot", lambda region: frame[
            region[1]:region[1] + region[3], region[0]:region[0] + region[2]])
    monkeypatch.setattr(pack, "_scan_cards", lambda *a, **k: set())
    monkeypatch.setattr(pack, "_wait_cards_still", lambda *a, **k: True)
    monkeypatch.setattr(pack, "time", _Clock())
    return show


@pytest.mark.parametrize("zoom", (1.56, 1.85))
def test_a_card_the_looks_cannot_name_is_told_by_its_art(bar, zoom):
    bar(_BAR, zoom)
    assert pack._read_cards(HARD_FLOORS[5], _SLOTS) == {
        PACK_SEARCH_KEYS[name]: i for i, name in enumerate(_BAR)}


def test_a_card_that_fits_no_art_stays_without_a_name(bar):
    bar(_BAR)
    pool = [key for key in HARD_FLOORS[5] if key != "Line2"]
    assert sorted(pack._read_cards(pool, _SLOTS).values()) == [1, 2, 3, 4]


@pytest.fixture
def after_search(monkeypatch):
    """_pick_after_search with a pick that never sees the secured pack."""
    picked = []
    for name, value in (
            ("time", _Clock()), ("_evaluate_packs", lambda *a, **k: None),
            ("_floor_screen_back", lambda *a: True),
            ("_report_floor", lambda level, key: picked.append(key)),
            ("_drop_pack_from_future_floors", lambda *a: None)):
        monkeypatch.setattr(pack, name, value)
    monkeypatch.setattr(p, "HARD", True)

    def read(packs):
        monkeypatch.setattr(pack, "_read_cards", lambda *a, **k: dict(packs))
    read.picked = picked
    return read


def test_a_secured_pack_no_look_can_name_is_the_card_without_a_name(after_search):
    after_search({"VainPride": 0, "TearfulThings": 1, "Line1": 2, "Line3": 4})
    assert pack._pick_after_search(5, _SLOTS, "Line2", True) == 3
    assert after_search.picked == ["Line2"]


def test_a_failed_search_makes_nothing_of_a_card_without_a_name(after_search):
    after_search({"VainPride": 0, "TearfulThings": 1, "Line1": 2, "Line3": 4})
    assert pack._pick_after_search(5, _SLOTS, "Line2", False) is None
    assert after_search.picked == []


def test_of_more_nameless_cards_the_one_its_art_fits_is_the_secured_pack(
        bar, after_search):
    bar(_BAR)
    after_search({"NocturnalSweeping": 1, "SpringCultivation": 3})
    assert pack._pick_after_search(5, _SLOTS, "Line2", True) == 0
    after_search({"Line2": 0, "SpringCultivation": 3})
    assert pack._pick_after_search(5, _SLOTS, "Line2", True) == 0
    after_search({"NocturnalSweeping": 1, "SpringCultivation": 3})
    assert pack._pick_after_search(5, _SLOTS, "TheBE", True) is None


@pytest.fixture
def twins(monkeypatch):
    """Five real cards side by side: the names of a pack and its BokGak version
    read alike."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[240:920] = cv2.imread(str(Path(__file__).parent / "data" / "pack_twins.jpg"))
    for module in (pack, U):
        monkeypatch.setattr(module, "screenshot", lambda region: frame[
            region[1]:region[1] + region[3], region[0]:region[0] + region[2]])


_TWINS = {"SpringCultivationBokGak": 0, "NocturnalSweepingBokGak": 1,
          "MurderontheWARPExpress": 2, "NocturnalSweeping": 3, "SpringCultivation": 4}


def test_a_pack_and_its_bokgak_version_are_told_apart_by_their_art(twins):
    packs = {}
    pack._scan_cards(HARD_FLOORS[5], _SLOTS, packs)
    assert packs == _TWINS
    # A floor without the BokGak version has nothing to tell apart.
    assert pack._twin_told("NocturnalSweeping", FLOORS[5], _SLOTS[1]) == "NocturnalSweeping"


def test_the_last_look_does_not_walk_over_to_the_twin(twins):
    for key, slot in _TWINS.items():
        assert pack._slot_again(key, slot, _SLOTS) == slot, key


def test_every_pack_that_can_be_kept_out_has_its_twin_beside_it():
    assert all(PACK_TWINS[twin] == key for key, twin in PACK_TWINS.items())
    assert PACK_TWINS["MurderontheWARPExpress"] == "WARPExpressBokGak"
    assert len(PACK_TWINS) == 2 * (1 + sum(key.endswith("BokGak") and key[:-6] in PACKS
                                           for key in PACKS))


@pytest.mark.parametrize("key, normal, hard", (
    ("SpringCultivationBokGak", [], [5]), ("SpringCultivation", [5], [5]),
    ("NocturnalSweeping", [5], [4, 5]), ("LCBRegularCheckup", [5], [4, 5])))
def test_the_floors_a_pack_hangs_on(key, normal, hard):
    assert [f for f in range(1, 6) if key in FLOORS[f]] == normal
    assert [f for f in range(1, 6) if key in HARD_FLOORS[f]] == hard


# --- a refresh ---------------------------------------------------------------------

def test_a_refresh_waits_for_the_new_hand(monkeypatch):
    floor = Floor([(-9.0, _OLD), (1.5, _NEW)]).show(monkeypatch)
    assert pack._refresh_cards(_SLOTS) is True
    assert len(floor.clicks) == 1
    assert 1.5 + pack._ARROWS_SETTLE <= floor.clock.now < 2.2
    assert floor.hand() == _NEW


def test_arrows_that_blink_over_the_old_hand_are_not_the_new_one(monkeypatch):
    # Hard floor 5: dark for a moment and back while the old cards still hang.
    floor = Floor([(-9.0, _OLD), (2.0, _NEW)], arrows_off=[(0.1, 0.3)]).show(monkeypatch)
    assert pack._refresh_cards(_SLOTS) is True
    assert floor.hand() == _NEW


def test_one_card_dealt_again_does_not_hide_the_new_hand(monkeypatch):
    again = (_OLD[0],) + _NEW[1:]
    floor = Floor([(-9.0, _OLD), (0.4, again)], gap=0.0).show(monkeypatch)
    floor.cards = {key: _art(key) for key in _OLD + again}
    assert pack._refresh_cards(_SLOTS) is True
    assert floor.clock.now < 1.0


def test_a_refresh_click_the_game_missed_is_made_again(monkeypatch):
    floor = Floor([(-9.0, _OLD)]).show(monkeypatch)

    def on_click():
        if len(floor.clicks) == 2:
            floor.cards.update({key: _card(key) for key in _NEW})
            floor.hands.append((floor.clock.now + 1.5, _NEW))
    floor.on_click = on_click
    assert pack._refresh_cards(_SLOTS) is True
    assert len(floor.clicks) == 2 and floor.hand() == _NEW


def test_cards_that_stay_mean_no_refresh_is_left(monkeypatch):
    floor = Floor([(-9.0, _OLD)]).show(monkeypatch)
    assert pack._refresh_cards(_SLOTS) is False
    assert floor.clock.now < sum(pack._LEAVE_WAITS) + 0.5


# --- the whole step ------------------------------------------------------------------

@pytest.fixture
def step(monkeypatch):
    """pack() with its parts stood in for; what it did is in `log`."""
    log = []

    class Ops:
        def find(self, name, region=None, **kw):
            return _Hit((100, 500)) if name in ("PackChoice", "PackPull") else None

        def click_at(self, point=None, **kw):
            log.append("click")

        def move_to(self, *a, **k):
            pass

        def drag_to(self, *a, **k):
            log.append("pull")

    waits = iter([True] * 9)
    for name, value in (
            ("ops", Ops()), ("time", _Clock()),
            ("_read_floor_number", lambda prev: 3),
            ("_maybe_switch_difficulty", lambda level: None),
            ("_set_difficulty", lambda want_hard: False),
            ("_wait_cards_still", lambda *a, **k: True),
            ("_configured_search_candidates", lambda level: []),
            ("_configured_pack_search",
             lambda level: log.append("search") or True),
            ("_refresh_cards", lambda regions: log.append("refresh") or True),
            ("wait_while_condition",
             lambda *a, timer=20, **k: log.append(timer) or next(waits)),
            ("dump_template_diag", lambda *a, **k: None)):
        monkeypatch.setattr(pack, name, value)
    monkeypatch.setattr(p, "PACK_STUCK", {"level": None, "fails": 0})
    monkeypatch.setattr(p, "LVL", 2)
    monkeypatch.setattr(p, "HARD", False)
    monkeypatch.setattr(p, "BUFF", [0, 0, 1, 0])
    monkeypatch.setattr(p, "PACK_REFRESHES", 7)
    monkeypatch.setattr(p, "PACK_SEARCH", True)
    return log


def test_a_refresh_nothing_answers_goes_straight_to_the_search(step, monkeypatch):
    monkeypatch.setattr(pack, "_configured_search_candidates",
                        lambda level: [("ps_Line 2", "Line2")])
    monkeypatch.setattr(pack, "_refresh_cards",
                        lambda regions: step.append("refresh") or False)
    monkeypatch.setattr(pack, "_evaluate_packs",
                        lambda *a, **k: step.append("read") or None)
    monkeypatch.setattr(pack, "_pick_after_search", lambda *a: 2)
    assert pack.pack() is True
    assert step == ["read", "refresh", "search", "pull", pack._PULL_WAITS[0]]


def test_without_a_search_the_cards_that_stayed_are_picked_from(step, monkeypatch):
    asked = []
    monkeypatch.setattr(pack, "_refresh_cards", lambda regions: False)
    monkeypatch.setattr(pack, "_evaluate_packs",
                        lambda level, regions, skip, skips, **k:
                        asked.append((skip, skips)) or (1 if skip == skips else None))
    assert pack.pack() is True
    assert asked == [(0, 3), (3, 3)] and "pull" in step


def test_every_refresh_is_used_before_the_search(step, monkeypatch):
    monkeypatch.setattr(pack, "_configured_search_candidates",
                        lambda level: [("ps_Line 2", "Line2")])
    monkeypatch.setattr(pack, "_evaluate_packs", lambda *a, **k: None)
    monkeypatch.setattr(pack, "_pick_after_search", lambda *a: 2)
    pack.pack()
    assert step[:4] == ["refresh"] * 3 + ["search"]


def test_a_pull_the_game_missed_is_made_again(step, monkeypatch):
    answers = iter([False, True])
    monkeypatch.setattr(pack, "wait_while_condition",
                        lambda *a, timer=20, **k: step.append(timer) or next(answers))
    monkeypatch.setattr(pack, "_evaluate_packs", lambda *a, **k: 0)
    assert pack.pack() is True
    assert step == ["pull", 1.5, "pull", 2.5]
    assert p.PACK_STUCK["fails"] == 0


def test_new_cards_after_the_switch_are_waited_for(step, monkeypatch):
    read = []
    monkeypatch.setattr(pack, "_set_difficulty", lambda want_hard: True)
    monkeypatch.setattr(pack, "_evaluate_packs",
                        lambda *a, **k: read.append(pack.time.now) or 0)
    pack.pack()
    assert read and read[0] >= 0.7
