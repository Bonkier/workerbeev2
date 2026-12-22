# SPDX-License-Identifier: GPL-3.0-or-later
"""The steps between two fights wait for the screen to be ready instead of a
fixed time, and never longer than they used to."""
import types

import numpy as np
import pytest

from wbcore import bot as B
from wbcore import event as E
from wbcore import grab as G
from wbcore import move as M
from wbcore.utils import params as p
from wbcore.utils import utils as U


@pytest.fixture
def clock(monkeypatch):
    t = {"t": 100.0}
    monkeypatch.setattr(U.time, "time", lambda: t["t"])
    monkeypatch.setattr(U.time, "sleep", lambda s: t.__setitem__("t", t["t"] + s))
    return types.SimpleNamespace(now=lambda: round(t["t"] - 100.0, 2),
                                 add=lambda s: t.__setitem__("t", t["t"] + s))


def _screen(level, at=None):
    def shot(region=None):
        img = np.full((region[3], region[2], 3), int(level()), np.uint8)
        if at is not None:
            img[60:120, 60:120] = int(at())
        return img
    return shot


def test_a_still_screen_ends_the_wait(monkeypatch, clock):
    monkeypatch.setattr(U, "screenshot", _screen(lambda: max(0, 200 - 400 * clock.now())))
    assert U.wait_still((0, 0, 300, 240), timer=2) is True
    assert 0.5 <= clock.now() <= 1.0                      # half a second of fading, then three looks


def test_a_small_thing_that_moves_keeps_it_waiting(monkeypatch, clock):
    blink = _screen(lambda: 40, at=lambda: 40 + 20 * (int(clock.now() * 10) % 2))
    monkeypatch.setattr(U, "screenshot", blink)
    assert U.wait_still((0, 0, 900, 900), timer=1.2) is False
    assert 1.2 <= clock.now() <= 1.35                     # its time and no longer


@pytest.fixture
def band(monkeypatch, clock):
    """The odds band: empty and still, the row slides in, the row stands."""
    def shot(region=None):
        t = clock.now()
        level = 10 if t < 0.5 else 10 + 200 * (t - 0.5) if t < 0.9 else 90
        return np.full((region[3], region[2], 3), int(level), np.uint8)
    monkeypatch.setattr(E, "screenshot", shot)
    seen = []

    def scan(labels=True):
        seen.append(clock.now())
        return {"High": [(300, 927)] if labels and clock.now() >= 0.9 else [], "Low": []}
    return seen, scan


def test_the_check_row_is_waited_for_by_its_labels(clock, band):
    seen, scan = band
    assert E._read_check_row(scan)["High"] == [(300, 927)]
    assert clock.now() <= 1.4                             # right after it came to rest
    assert not any(0.5 < t < 0.9 for t in seen)           # never read while it slides


def test_a_row_without_labels_is_given_up_in_time(clock, band):
    _seen, scan = band
    assert not any(E._read_check_row(lambda: scan(labels=False)).values())
    assert E._ROW_SETTLE_TIMEOUT <= clock.now() <= E._ROW_SETTLE_TIMEOUT + 0.2


@pytest.fixture
def the_map(monkeypatch, clock):
    """The map with one way on; `log` holds what the step did."""
    log = types.SimpleNamespace(keys=[], still=[], ways={1: (914, 310, 282, 275)},
                                shows=lambda name: name == "Move")
    monkeypatch.setattr(M, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: bool(log.shows(name))))
    monkeypatch.setattr(M, "now_rgb", types.SimpleNamespace(button=lambda *a, **k: True))
    monkeypatch.setattr(M, "loc", types.SimpleNamespace(button=lambda *a, **k: True))
    monkeypatch.setattr(M, "enter", lambda *a, **k: False)
    monkeypatch.setattr(M, "directions", lambda is_aligned=True: dict(log.ways))
    monkeypatch.setattr(M, "wait_still", lambda *r, timer: log.still.append((clock.now(), r, timer)))
    monkeypatch.setattr(M, "LocateRGB", types.SimpleNamespace(locate_all=lambda *a, **k: []))
    monkeypatch.setattr(M, "screenshot", lambda region=None: np.zeros((region[3], region[2], 3), np.uint8))
    monkeypatch.setattr(M, "get_node_name", lambda *a, **k: "Normal")
    monkeypatch.setattr(M, "_entering_node", lambda name: None)
    monkeypatch.setattr(M, "input_with_fallback",
                        lambda key, *a, **k: log.keys.append((clock.now(), key)) or True)
    monkeypatch.setattr(M, "move_fallback", lambda: log.keys.append((clock.now(), "fallback")) or True)
    for name, value in (("HARD", False), ("MOVE_ANIMATION", False), ("RUN_SCRIPT", ""),
                        ("SELECTED", ["A"] * 6)):
        monkeypatch.setattr(p, name, value, raising=False)
    return log


def test_a_gift_window_over_the_map_stops_the_step(the_map, clock):
    the_map.shows = lambda name: name == "Move" or (name == "Confirm" and clock.now() >= 0.1)
    assert M.move() is False
    assert the_map.keys == []


def test_the_one_way_on_is_taken_at_once_on_a_normal_floor(the_map):
    assert M.move() is True
    assert the_map.keys == [(0.2, "d")] and the_map.still == []


def test_on_hard_the_fog_gets_its_time_and_then_has_to_be_still(the_map, monkeypatch):
    monkeypatch.setattr(p, "HARD", True)
    assert M.move() is True
    assert the_map.still == [(1.1, (M._AHEAD,), 1)]
    assert the_map.keys == [(1.1, "d")]


def test_the_question_about_the_floors_after_it_is_seen(the_map, monkeypatch, clock):
    monkeypatch.setattr(p, "HARD", True)
    the_map.ways = {}
    the_map.shows = lambda name: name == "Move" or (name == "suicide" and clock.now() >= 1.0)
    assert M.move() is False
    assert the_map.keys == []


def test_a_new_hard_floor_waits_longer_still(the_map, monkeypatch, clock):
    monkeypatch.setattr(p, "HARD", True)
    monkeypatch.setattr(p, "MOVE_ANIMATION", True)
    monkeypatch.setattr(M, "wait_while_condition", lambda *a, **k: True)
    assert M.move() is True
    assert the_map.keys[0][0] >= 1.6


@pytest.fixture
def a_fork(the_map, monkeypatch, clock):
    """A fork: a fight ahead, an event below it. The map takes a drag from
    `free` on, gets `share` of the way and `glide` seconds later than the
    pointer; its nodes show from `drawn` on."""
    fork = types.SimpleNamespace(log=the_map, was=[704, 380], to=[704, 380], since=-9.0,
                                 free=0.0, share=1.0, glide=0.0, drawn=0.0, marker=True,
                                 drags=[], pictures=[], shift=0, start=None)
    cell = lambda i: (634, 80 + i * 310, 282, 275)

    def at():
        part = 1.0 if not fork.glide else min(1.0, max(0.0, (clock.now() - fork.since) / fork.glide))
        return [round(a + (b - a) * part) for a, b in zip(fork.was, fork.to)]
    fork.at = at
    lined_up = lambda: abs(at()[0] - 409) <= 40 and abs(at()[1] - 480 - 320 * fork.shift) <= 40

    def directions(is_aligned=True):
        if is_aligned:
            return {i - fork.shift: cell(i - fork.shift) for i in (1, 2)} if lined_up() else {}
        return {i: (914, i * 310, 282, 275) for i in (1, 2)} if at() == [704, 380] else {}

    def shows(kind):
        return lambda _l, region: lined_up() and clock.now() >= fork.drawn and region == cell(kind)

    def drag(x, y, duration, **_k):
        clock.add(duration)
        dx, dy = x - fork.start[0], y - fork.start[1]
        assert 0 < x < 1920 and 0 < y < 1080
        fork.drags.append((clock.now(), dx, dy))
        if clock.now() - duration >= fork.free:
            fork.was, fork.since = at(), clock.now()
            fork.to = [fork.was[0] + round(dx * fork.share), fork.was[1] + round(dy * fork.share)]
            fork.share = 1.0

    monkeypatch.setattr(M, "directions", directions)
    monkeypatch.setattr(M, "is_event", shows(2))
    monkeypatch.setattr(M, "now_rgb", types.SimpleNamespace(button=lambda name, region=None, **k:
                        name == "Danteh" or (name == "coin" and shows(1)(None, region))))
    monkeypatch.setattr(M, "get_connections", lambda region=None: [])
    monkeypatch.setattr(M, "check_connections", lambda links: fork.shift)
    monkeypatch.setattr(M, "win_moveTo", lambda x, y, **k: setattr(fork, "start", (x, y)))
    monkeypatch.setattr(M, "win_dragTo", drag)
    monkeypatch.setattr(M, "LocateRGB", types.SimpleNamespace(
        locate_all=lambda *a, **k: [],
        locate=lambda *a, **k: (at()[0] - 27, at()[1] - 23, 54, 46) if fork.marker else None))
    monkeypatch.setattr(M, "dump_template_diag", lambda tag, *a, **k: fork.pictures.append(tag))
    return fork


@pytest.mark.parametrize("hard", [False, True])
def test_a_drag_that_lands_is_made_once(a_fork, monkeypatch, hard):
    monkeypatch.setattr(p, "HARD", hard)
    assert M.move() is True
    assert [d[1:] for d in a_fork.drags] == [(-295, 100)]
    assert [k for _t, k in a_fork.log.keys] == ["s"]      # the event, not the fight ahead
    assert a_fork.log.still[-1][1] == (M._AHEAD,)         # never dragged while it fades in


@pytest.mark.parametrize("glide", [0.1, 0.3, 0.5])
def test_a_map_that_comes_after_the_pointer_is_waited_for(a_fork, clock, glide):
    a_fork.glide = glide
    assert M.move() is True
    assert len(a_fork.drags) == 1                         # late is not lost
    assert [k for _t, k in a_fork.log.keys] == ["s"]


@pytest.mark.parametrize("shift", [0, 1, -1])
def test_a_dropped_drag_is_made_again(a_fork, monkeypatch, shift):
    monkeypatch.setattr(p, "HARD", True)
    a_fork.free, a_fork.shift = 1.8, shift
    if shift:                                             # the rows move along, only the fight is told apart
        monkeypatch.setattr(M, "next_step", lambda nodes, links: (1, "Normal") if nodes[0][1] else (2, "Event"))
        monkeypatch.setattr(M, "_read_fork", lambda s: ({1: 0, 2: 0}, [], [[None, "Normal", "Event"]])
                            if s == shift and abs(a_fork.at()[1] - 480 - 320 * shift) <= 40 else ({}, [], [[None] * 3]))
    assert M.move() is True
    assert [d[1:] for d in a_fork.drags] == [(-295, 100 + 320 * shift)] * 2
    assert "fallback" not in [k for _t, k in a_fork.log.keys] and a_fork.pictures == []


def test_a_drag_that_falls_short_is_finished(a_fork, monkeypatch):
    monkeypatch.setattr(p, "HARD", True)
    a_fork.share = 0.5
    assert M.move() is True
    assert len(a_fork.drags) == 2 and a_fork.drags[1][1:] in ((-147, 50), (-148, 50), (-147, 49))
    assert [k for _t, k in a_fork.log.keys] == ["s"]


def test_a_map_that_went_too_far_is_brought_back(a_fork):
    a_fork.share = 1.4
    assert M.move() is True
    assert a_fork.drags[1][1] > 0 and a_fork.drags[1][2] < 0
    assert [k for _t, k in a_fork.log.keys] == ["s"]


def test_nodes_that_come_late_get_a_second_look(a_fork):
    a_fork.drawn = 1.1
    assert M.move() is True
    assert [k for _t, k in a_fork.log.keys] == ["s"] and a_fork.pictures == []


def test_a_fork_that_never_reads_is_entered_blind_and_leaves_a_picture(a_fork, clock):
    a_fork.drawn = 99
    assert M.move() is True
    assert [k for _t, k in a_fork.log.keys] == ["fallback"]
    assert a_fork.pictures == ["map_unread"] and clock.now() <= 2.0


def test_without_the_marker_the_drag_is_left_at_that(a_fork):
    a_fork.marker = False
    assert M.move() is True
    assert len(a_fork.drags) == 1 and [k for _t, k in a_fork.log.keys] == ["s"]


def test_the_reward_cards_are_picked_once_dealt(monkeypatch, clock):
    done = []
    monkeypatch.setattr(G, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "card2" or (name == "encounterreward" and not done)))
    monkeypatch.setattr(G, "now_click", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(G, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(G, "wait_still", lambda *r, timer: done or clock.add(0.4) or
                        monkeypatch.setattr(G, "_seen", (r, timer), raising=False))
    monkeypatch.setattr(G, "get_card", lambda card: done.append((clock.now(), card)))
    monkeypatch.setattr(p, "CARD", [1, 2, 3])
    assert G.grab_card() is True
    assert done == [(0.4, "card2")]
    assert G._seen == ((U.REG["Card"],), 1.4)             # the old wait is the longest one


def test_the_main_loop_only_rests_when_nothing_was_there(monkeypatch, clock):
    left = [True, False, True]                            # what the map step says, tick after tick
    ticks = []

    def step():
        ticks.append(clock.now())
        return left.pop(0)
    for phase in ("pack", "fight", "event", "grab_EGO", "confirm", "grab_card", "shop"):
        monkeypatch.setattr(B, phase, lambda: False)
    monkeypatch.setattr(B, "move", step)
    monkeypatch.setattr(B, "dungeon_start", lambda: True)
    monkeypatch.setattr(B, "dungeon_end", lambda: None)
    monkeypatch.setattr(B, "_claim_earlier_reward", lambda: False)
    monkeypatch.setattr(B, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(B.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "victory" and not left))
    for name, value in (("HARD", False), ("EXTREME", False), ("LVL", 1), ("MOVE_ANIMATION", False),
                        ("STUCK_FORFEIT", False)):
        monkeypatch.setattr(p, name, value, raising=False)
    assert B.main_loop() is True
    assert ticks == [0.0, 0.0, 0.2]
