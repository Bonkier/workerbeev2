# SPDX-License-Identifier: GPL-3.0-or-later
"""The owned shelf is read once it is drawn. A run crafted Thrill and then
found "nothing to fuse with" on a shelf full of gifts: the window over it had
just closed, and the shelf fades in from dark."""
import types

import numpy as np
import pytest

from wbcore import shop as S
from wbcore.utils import params as p
from wbcore.utils import utils as U


class _Clock:
    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Shelf:
    """The owned shelf by the clock: a window over it closes at 0, it is
    dark, and fades in between 0.05 s and `drawn`. `glow` is what a new
    gift's shine changes in a tenth of a second."""

    def __init__(self, drawn=0.25, glow=0.0):
        self.drawn, self.glow, self.clock = drawn, glow, _Clock()
        self.looks = 0
        self.picture = np.random.default_rng(5).integers(40, 220, (8, 13, 3))

    def light(self):
        return min(max((self.clock.now - 0.05) / (self.drawn - 0.05), 0.0), 1.0)

    def shot(self, region=None):
        self.looks += 1
        shelf = np.kron(self.picture * self.light(), np.ones((60, 60, 1)))
        shelf[60:120, 60:120] += self.glow * self.clock.now * 10
        return np.clip(shelf, 0, 255).astype(np.uint8)

    def show(self, monkeypatch):
        monkeypatch.setattr(S, "screenshot", self.shot)
        monkeypatch.setattr(S, "time", self.clock)
        return self


@pytest.mark.parametrize("drawn, glow", ((0.25, 0), (0.25, 4), (0.6, 0)))
def test_a_shelf_that_fades_in_is_waited_for(monkeypatch, drawn, glow):
    shelf = Shelf(drawn, glow).show(monkeypatch)
    S._shelf_ready()
    assert shelf.light() == 1.0
    assert shelf.clock.now <= drawn + 0.25


def test_a_shelf_that_hangs_there_costs_one_look(monkeypatch):
    shelf = Shelf().show(monkeypatch)
    shelf.clock.now = 5.0
    frame = S._shelf_ready()
    assert shelf.looks == 2 and shelf.clock.now == pytest.approx(5.1)
    assert np.array_equal(frame, shelf.shot())


def test_a_shelf_that_never_rests_is_read_all_the_same(monkeypatch):
    shelf = Shelf(glow=9).show(monkeypatch)
    assert S._shelf_ready() is not None
    assert 1.5 <= shelf.clock.now < 1.8


@pytest.fixture
def long_shelf(monkeypatch):
    """An owned shelf of two pages. Its scroll bar shows once it is drawn."""
    log = types.SimpleNamespace(drawn=False, page=0, order=[])

    def ready(timeout=1.5):
        log.order.append("ready")
        log.drawn = True
        return "drawn"

    def bar(name, region=None, *a, **k):
        if not log.drawn:
            log.order.append("read too early")
            return False
        return {"scroll": log.page == 0, "scroll.0": log.page == 1}.get(name) \
            if region is None else True

    def scroll(up=False):
        log.page = 0 if up else 1
        return True

    monkeypatch.setattr(S, "_shelf_ready", ready)
    monkeypatch.setattr(S, "now_rgb", types.SimpleNamespace(button=bar))
    monkeypatch.setattr(S, "browse_fast", lambda *a, **k: scroll())
    monkeypatch.setattr(S, "_shelf_frame", lambda *a, **k: "page %d" % log.page)
    monkeypatch.setattr(S, "_shelf_view", lambda shelf=None: shelf or "page %d" % log.page)
    log.scroll = scroll
    return log


def test_every_page_is_read_although_the_shelf_was_dark_at_first(long_shelf):
    assert list(S._owned_pages()) == ["drawn", "page 1"]
    assert long_shelf.order == ["ready"]


def test_the_view_a_menu_opens_on_is_read_before_the_top(long_shelf, monkeypatch):
    long_shelf.page = 1
    monkeypatch.setattr(S, "_scroll_shelf", long_shelf.scroll)
    assert list(S._owned_pages()) == ["drawn", "page 0", "page 1"]


def test_the_fuse_menus_shelf_is_waited_for(long_shelf, monkeypatch):
    seen = []
    monkeypatch.setattr(p, "SKIP_GIFT_LIST", True)          # nothing to do with this shelf
    monkeypatch.setattr(S.LocateGray, "locate", lambda *a, **k: (920, 400, 100, 30))
    monkeypatch.setattr(S, "inventory_check", lambda *a, **k: (
        seen.append((long_shelf.drawn, long_shelf.page))
        or ({1: [], 2: [], 3: [], 4: []},) * 2 + ({},)))
    S.get_inventory()
    assert seen == [(True, 1)]                             # drawn, at its end


@pytest.fixture
def reads(monkeypatch):
    """What the owned shelf shows look after look, as its tier 2 counts."""
    looks = []

    def inventory():
        pool = {1: [], 2: [(1, 1, 0)] * looks.pop(0), 3: [], 4: []}
        return pool, pool, {}
    monkeypatch.setattr(S, "get_inventory", inventory)
    monkeypatch.setattr(S, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(S, "time", _Clock())
    monkeypatch.setattr(p, "EXTREME", False)
    monkeypatch.setattr(p, "RUN_SCRIPT", "")
    monkeypatch.setattr(p, "RUN_BOUGHT", set())
    monkeypatch.setattr(p, "RUN_SPENT", set())
    monkeypatch.setattr(p, "MARKET_GIFTS", {})
    return looks


@pytest.mark.parametrize("shown, count, left", (
    ([3, 9], 3, 1), ([0, 4], 4, 0), ([0, 0], 0, 0)))
def test_an_empty_shelf_is_believed_at_the_second_look(reads, shown, count, left):
    reads += shown
    pool, _spare, _owned = S._fuel_pool()
    assert len(pool[2]) == count and len(reads) == left


def test_the_block_that_changed_the_most_counts():
    a = np.zeros((482, 790, 3), np.uint8)
    b = a.copy()
    b[70:110, 70:110] = 40
    assert U.block_change(a, a) == 0
    assert 8 <= U.block_change(a, b) <= 40
    assert U.block_change(a, a[:100]) == 255
