# SPDX-License-Identifier: GPL-3.0-or-later
"""The team screen of a run start: the team already set is seen at once, and
the 0-energy IDs are swapped for +5 ones by what the screen shows."""
import os

import cv2
import numpy as np
import pytest

from wbcore import battle as BT
from wbcore.utils import params as p


class _Squad:
    """The team screen and the ID list a slot opens. `cards` are the +5
    badges a slot's list holds, shown once the list has slid in; the card
    whose badge is at `pair` is Wedge Office Fixer."""

    pair = None

    def __init__(self, badges, cards, slides=1):
        self.badges, self.cards, self.slides = dict(badges), cards, slides
        self.open, self.looks, self.log = None, 0, []
        self.drops = set()

    def spot(self, slot):
        return BT._SQUAD_X[slot % 6] + 13, BT._SQUAD_Y[slot // 6] + 39

    def tile(self, slot):
        return BT._TILE_X[slot % 2], BT._TILE_Y[slot // 2]

    def peaks(self, kind, region, _thr):
        x, y, w, h = region
        inside = lambda pt: x <= pt[0] < x + w and y <= pt[1] < y + h
        if kind == "wedgeoffice":
            name = self.pair and (self.pair[0] - 65, self.pair[1] + 155)
            return [name + (0.9,)] if name and inside(name) else []
        found = []
        if self.open is None or self.looks == 0:      # the list has not covered it yet
            found += [self.spot(s) for s, b in self.badges.items() if b == kind]
        if self.open is not None:
            if w > 1000:
                self.looks += 1
            if kind == "maxenergy" and w > 1000:
                off = 40 * max(0, self.slides - self.looks + 1)
                found += [(cx + off, cy) for cx, cy in self.cards.get(self.open, ())]
            if w <= 1000:
                self.looks = max(1, self.looks)
        return [(px, py, 0.9) for px, py in found if inside((px, py))]

    def click(self, x, y, *a, **k):
        self.log.append((x, y))
        if len(self.log) in self.drops:
            return
        if self.open is None:
            slot = next(s for s in range(12) if self.spot(s) == (x, y))
            self.open, self.looks = slot, 0
            return
        for slot in range(12):
            if (x, y) == self.tile(slot):
                self.open, self.looks = slot, 0
                return
        for cx, cy in self.cards.get(self.open, ()):
            if (x, y) == (cx + BT._SWAP_CARD_DX, cy + BT._SWAP_CARD_DY):
                self.badges[self.open] = "maxenergy"
                return
        raise AssertionError("clicked beside the cards: %r" % ((x, y),))

    def press(self, key):
        assert key == "esc"
        self.open = None


@pytest.fixture
def squad(monkeypatch):
    def make(*a, **k):
        s = _Squad(*a, **k)
        monkeypatch.setattr(BT, "_gold_peaks", s.peaks)
        monkeypatch.setattr(BT, "win_click", s.click)
        monkeypatch.setattr(BT, "_list_of", lambda slot: s.open == slot)
        monkeypatch.setattr(BT.gui, "press", s.press)
        return s
    clock = {"t": 0.0}
    monkeypatch.setattr(BT.time, "time", lambda: clock["t"])
    monkeypatch.setattr(BT.time, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))
    monkeypatch.setattr(p, "SWAP_MAX_ENERGY", True)
    monkeypatch.setattr(p, "SWAP_EXCLUDE", [1, 3])
    make.clock = clock
    return make


ZERO = {i: "zeroenergy" for i in (0, 1, 2, 7)}


def test_every_zero_that_is_not_excluded_is_swapped(squad):
    s = squad({**ZERO, 4: "maxenergy", 5: "plus3"},
              {0: [(860, 523)], 2: [(1478, 235)], 7: [(448, 811), (654, 811)]})
    BT.squad_swap()
    assert s.badges == {0: "maxenergy", 1: "zeroenergy", 2: "maxenergy", 4: "maxenergy",
                        5: "plus3", 7: "maxenergy"}
    assert len(s.log) == 6 and s.open is None
    # From one list to the next by its tile, the team screen only seen again at the end.
    assert [s.log[0], s.log[2], s.log[4]] == [s.spot(0), s.tile(2), s.tile(7)]
    assert squad.clock["t"] < 3 * 1.0                    # it took 3.7 s a sinner once


def test_a_five_on_the_team_screen_is_not_a_card(squad):
    # The list is slow to come up: only the sinners behind it show +5.
    s = squad({0: "zeroenergy", 4: "maxenergy", 6: "maxenergy"}, {0: [(1066, 523)]}, slides=3)
    BT.squad_swap()
    assert s.log == [s.spot(0), (1066 + BT._SWAP_CARD_DX, 523 + BT._SWAP_CARD_DY)]
    # Nothing to swap in: the slot is left alone.
    s = squad({0: "zeroenergy", 4: "maxenergy"}, {})
    BT.squad_swap()
    assert s.log == [s.spot(0)] and s.badges[0] == "zeroenergy" and s.open is None


def test_wedge_office_fixer_is_never_picked(squad, caplog):
    # It is a pair: picked for Don Quixote, it goes on Sinclair as well.
    s = squad({2: "zeroenergy"}, {2: [(448, 235), (654, 235), (654, 523)]})
    s.pair = (448, 235)
    with caplog.at_level("INFO"):
        BT.squad_swap()
    assert s.log == [s.spot(2), (654 + BT._SWAP_CARD_DX, 235 + BT._SWAP_CARD_DY)]
    assert caplog.text.count("Wedge Office Fixer passed over") == 1
    # Nothing else is charged: the slot is left alone.
    s = squad({2: "zeroenergy"}, {2: [(448, 235)]})
    s.pair = (448, 235)
    BT.squad_swap()
    assert s.log == [s.spot(2)] and s.badges[2] == "zeroenergy" and s.open is None


@pytest.mark.parametrize("scale", [1.0, 0.7114, 0.6667])
def test_the_name_is_read_off_its_card(monkeypatch, scale):
    name = cv2.imread(BT.PTH["wedgeoffice"], cv2.IMREAD_GRAYSCALE)
    assert set(np.unique(name)) <= {0, 255}
    frame = np.full((1080, 1920, 3), 25, np.uint8)
    h, w = name.shape
    for (x, y), ink in (((448, 235), name), ((860, 523), name[:, ::-1])):
        frame[y + 173 - h:y + 173, x + 3 - w:x + 3][ink > 0] = (10, 190, 240)
    if scale != 1.0:
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    def shot(region):
        x, y, w, h = [int(round(v * scale)) for v in region]
        return frame[y:y + h, x:x + w]

    monkeypatch.setattr(BT, "screenshot", shot)
    assert BT._never_picked(448, 235) == "Wedge Office Fixer"
    assert BT._never_picked(860, 523) is None               # another name
    assert BT._never_picked(1272, 811) is None              # no card


def test_the_other_half_of_the_pair_is_passed_over_too(monkeypatch):
    # Sinclair's card has another picture, but the same name.
    card = cv2.imread(os.path.join(os.path.dirname(__file__), "data", "wedge_sinclair.png"))
    monkeypatch.setattr(BT, "screenshot", lambda region: card)
    assert BT._never_picked(448, 235) == "Wedge Office Fixer"
    monkeypatch.setattr(BT, "screenshot", lambda region: card[:, ::-1])
    assert BT._never_picked(448, 235) is None


@pytest.mark.parametrize("scale", [1.0, 0.7114, 1.3333])
def test_the_open_list_is_told_by_the_frame_of_its_tile(monkeypatch, scale):
    frame = np.full((1080, 1920, 3), 30, np.uint8)
    for slot in range(12):
        x, y = BT._TILE_X[slot % 2], BT._TILE_Y[slot // 2]
        frame[y - 36:y + 36, x - 40:x + 40] = (60 + 5 * slot, 90, 120)       # a portrait
    x, y = BT._TILE_X[1], BT._TILE_Y[3]
    cv2.rectangle(frame, (x - 44, y - 39), (x + 43, y + 38), (20, 150, 255), 4)
    if scale != 1.0:
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    def shot(region):
        a, b, w, h = [int(round(v * scale)) for v in region]
        return frame[b:b + h, a:a + w]

    monkeypatch.setattr(BT, "screenshot", shot)
    assert [slot for slot in range(12) if BT._list_of(slot)] == [7]


def test_a_list_that_does_not_open_is_passed_by_and_tried_again(squad, caplog):
    s = squad({0: "zeroenergy", 2: "zeroenergy"}, {0: [(860, 523)], 2: [(1478, 235)]})
    s.drops = {1, 2}
    with caplog.at_level("INFO"):
        BT.squad_swap()
    assert "the ID list of slot 0 did not open" in caplog.text
    assert s.badges == {0: "maxenergy", 2: "maxenergy"} and s.open is None
    assert "2 sinner(s) swapped" in caplog.text


def test_a_dropped_pick_is_made_once_more_from_the_team_screen(squad, caplog):
    s = squad({0: "zeroenergy"}, {0: [(860, 523)]})
    s.drops = {2}
    with caplog.at_level("INFO"):
        BT.squad_swap()
    assert s.badges[0] == "maxenergy" and len(s.log) == 4
    assert "slots [0] still show +0; once more" in caplog.text
    assert "1 sinner(s) swapped" in caplog.text
    s = squad({0: "zeroenergy"}, {0: [(860, 523)]})
    s.drops = {2, 4}
    BT.squad_swap()
    assert s.badges[0] == "zeroenergy" and len(s.log) == 4        # twice, then left


def test_the_swap_is_off_unless_asked_for(squad, monkeypatch):
    s = squad(ZERO, {})
    monkeypatch.setattr(p, "SWAP_MAX_ENERGY", False)
    BT.squad_swap()
    assert s.log == []


def test_a_team_already_set_is_seen_at_once(squad, monkeypatch):
    looks = []
    monkeypatch.setattr(BT.LocateGray, "check",
                        lambda *a, **k: looks.append(1) or len(looks) >= 3)
    monkeypatch.setattr(BT, "_says", lambda *a: True)
    monkeypatch.setattr(BT, "win_moveTo", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("the team list was gone through")))
    monkeypatch.setattr(p, "TEAM", ["RUPTURE"])
    monkeypatch.setattr(p, "DUPLICATES", False)
    BT.select_team()
    assert len(looks) == 3 and squad.clock["t"] < 0.3
    # Another team, or duplicates to choose from: the list, after its second.
    monkeypatch.setattr(BT, "win_moveTo", lambda *a, **k: (_ for _ in ()).throw(KeyError("list")))
    monkeypatch.setattr(BT.LocateGray, "check", lambda *a, **k: False)
    with pytest.raises(KeyError):
        BT.select_team()
    monkeypatch.setattr(BT.LocateGray, "check", lambda *a, **k: True)
    monkeypatch.setattr(p, "DUPLICATES", True)
    with pytest.raises(KeyError):
        BT.select_team()
