# SPDX-License-Identifier: GPL-3.0-or-later
"""The steps between two fights wait for the screen to be ready instead of a
fixed time, and never longer than they used to."""
import os
import sys
import types

import cv2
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
def odds(monkeypatch, clock):
    """The labels under the twelve sinners: nothing, then the row sliding up,
    which reads wrong here and there, then `row` from `at` on."""
    state = types.SimpleNamespace(row=["Low"] * 11 + ["VeryHigh"], at=0.9)

    def scores(x, _y, half_w=50):
        slot = round((x - E.REG["probs"][0] - 75) / 103.7)
        if clock.now() < state.at:                        # no label is sure yet
            return {tier: 0.6 if tier == "High" else 0.4 for tier in E.PROBS}
        if clock.now() < state.at + 0.02 and slot == 11:  # the last one is still on its way
            return {tier: 0.75 if tier == "Low" else 0.4 for tier in E.PROBS}
        return {tier: 0.95 if tier == state.row[slot] else 0.4 for tier in E.PROBS}
    monkeypatch.setattr(E, "_label_scores", scores)
    return state


def test_the_check_row_is_read_once_two_looks_agree(clock, odds):
    slots = E._read_check_row()
    assert [tier for _x, _y, tier, _score in slots] == odds.row
    assert 0.95 <= clock.now() <= 1.05                    # right after it came to rest
    assert [x for x, *_ in slots] == sorted(x for x, *_ in slots) and len(slots) == 12


def test_a_row_without_labels_is_given_up_in_time(clock, odds, caplog):
    odds.at = 99
    with caplog.at_level("INFO"):
        slots = E._read_check_row()
    assert not any(score >= E._SLOT_LABEL_SURE for *_, score in slots)
    assert E._ROW_TIMEOUT <= clock.now() <= E._ROW_TIMEOUT + 0.1
    assert "no row of labels" in caplog.text


def test_a_label_that_does_not_read_leaves_the_others(clock, odds):
    odds.row[3] = "Boss"                                  # none of the five
    slots = E._read_check_row()
    assert slots[3][2] is None and slots[2][2] == "Low" and slots[11][2] == "VeryHigh"
    assert clock.now() <= 1.05


@pytest.fixture
def an_event(monkeypatch, clock):
    """An event with a check: text, choices, text, the check, its outcome. The
    page is `step`; `did` holds what was clicked or pressed, `row` the odds."""
    state = types.SimpleNamespace(step="text", did=[], row=["Low"] * 12, takes=lambda slot: True,
                                  picked=None, hidden=False, after="gone")
    pages = {"text": "choices", "text2": "check"}

    def button(name, *_a, **_k):
        clock.add(0.01)
        if name == "event":
            return state.step != "gone" and not state.hidden
        return name == {"choices": "choices", "check": "check", "outcome": "Continue"}.get(state.step)

    def click(name, *_a, **_k):
        if not button(name) and not (name == "skip" and state.step in pages):
            return False
        state.did.append(name)
        if name == "Continue":
            state.step = "gone"
        return True

    def press(key):
        state.did.append(key)
        state.step = pages.get(state.step, state.step)

    def choose():
        state.did.append("choice")
        state.step = "text2"
        return True

    def select(x, _y, tries=3):
        slot = round((x - E.REG["probs"][0] - 75) / 103.7)
        state.did.append((slot, tries))
        if state.takes(slot):
            state.picked = slot
            return 272
        return None
    monkeypatch.setattr(E, "now", types.SimpleNamespace(button=button))
    monkeypatch.setattr(E, "now_click", types.SimpleNamespace(button=click))
    monkeypatch.setattr(E, "click", types.SimpleNamespace(button=lambda name: state.did.append(name) or
                                                          setattr(state, "step", "outcome")))
    monkeypatch.setattr(E, "gui", types.SimpleNamespace(press=press, getActiveWindowTitle=lambda: p.LIMBUS_NAME))
    monkeypatch.setattr(E, "_choose", choose)
    monkeypatch.setattr(E, "_click_select", select)
    monkeypatch.setattr(E, "_read_check_row", lambda: [(int(E.REG["probs"][0] + 75 + i * 103.7), 988, tier, 0.9)
                                                       for i, tier in enumerate(state.row)])
    monkeypatch.setattr(E, "win_click", lambda at, **_k: state.did.append(("blind", at)))
    monkeypatch.setattr(E, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(E, "win_get_position", lambda: (1800, 520))
    monkeypatch.setattr(E, "connection", lambda: None)
    monkeypatch.setattr(p, "RUN_SCRIPT", "")
    monkeypatch.setattr(p, "SELECTED", [])
    return state


def test_of_equal_odds_the_sinner_nearest_to_commence_is_sent(an_event):
    an_event.row = ["VeryLow", "VeryHigh", "Low", "VeryHigh", "High"] + ["Low"] * 7
    assert E.event() is True
    assert an_event.did == ["space", "choice", "space", (3, 2), "Commence", "Continue"]


@pytest.mark.parametrize("script, row, sent", [
    ("bullet", ["High", "VeryHigh"] + ["VeryLow"] * 9 + ["Low"], 11),
    ("ideal", ["Low"] + ["VeryLow"] * 11, 11),            # as it was when he was lost
    ("ideal", ["Low", "High"] + ["VeryLow"] * 10, 1),     # Faust is nobody special there
    ("hollow", ["Low", "High"] + ["VeryLow"] * 10, 0),
    ("saikai_ryoshu", ["Low"] * 3 + ["VeryHigh"] + ["VeryLow"] * 8, 2),
    ("mao", ["Low", "VeryHigh"] + ["High"] * 10, 1),
])
def test_the_sinner_a_run_is_lost_without_stays_out_of_a_check(an_event, monkeypatch, script, row, sent):
    monkeypatch.setattr(p, "RUN_SCRIPT", script)
    an_event.row = row
    assert E.event() is True and an_event.picked == sent


def test_they_go_when_nobody_else_can(an_event, monkeypatch):
    monkeypatch.setattr(p, "RUN_SCRIPT", "ideal")
    an_event.takes = lambda slot: slot == 0
    assert E.event() is True and an_event.picked == 0


def test_of_equal_odds_somebody_who_does_not_fight_is_sent(an_event, monkeypatch):
    monkeypatch.setattr(p, "SELECTED", list(E.ROSTER[5:]))
    an_event.row = ["High"] * 4 + ["Low"] + ["High"] * 7
    assert E.event() is True and an_event.picked == 3


def test_a_sinner_who_cannot_be_sent_leaves_it_to_the_next(an_event):
    an_event.row = ["VeryLow", "VeryHigh", "Low", "VeryHigh", "High"] + ["Low"] * 7
    an_event.takes = lambda slot: slot == 4
    assert E.event() is True
    assert [d for d in an_event.did if isinstance(d, tuple)] == [(3, 2), (1, 2), (4, 2)]


def test_an_event_that_closes_by_itself_is_left_after_its_banner_stays_away(an_event, clock):
    an_event.step = "outcome"
    an_event.hidden = False
    pages = iter([True, True])                            # the banner shows twice, then never again
    ask = E.now.button
    E.now.button = lambda name, *a, **k: next(pages, False) if name == "event" else name != "Continue" and ask(name)
    E.now_click.button = lambda *a, **k: False
    assert E.event() is True
    assert E._GONE_FOR <= clock.now() <= E._GONE_FOR + 0.3
    assert an_event.did == ["space", "space"]             # no key once it is gone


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
    monkeypatch.setattr(M, "wait_still", lambda *r, timer, looks=3:
                        log.still.append((clock.now(), r, timer)) or clock.add(0.1 * looks))
    monkeypatch.setattr(M, "rest_pointer", lambda: None)
    monkeypatch.setattr(M, "LocateRGB", types.SimpleNamespace(locate_all=lambda *a, **k: []))
    monkeypatch.setattr(M, "screenshot", lambda region=None: np.zeros((region[3], region[2], 3), np.uint8))
    monkeypatch.setattr(M, "get_node_name", lambda *a, **k: "Normal")
    monkeypatch.setattr(M, "_entering_node", lambda name: None)
    monkeypatch.setattr(M, "_pick", lambda key, *_a: log.keys.append((clock.now(), key)) or True)
    monkeypatch.setattr(M, "move_fallback", lambda: log.keys.append((clock.now(), "fallback")) or True)
    for name, value in (("HARD", False), ("MOVE_ANIMATION", False), ("RUN_SCRIPT", ""),
                        ("NODE_KIND", "Event"), ("FOUGHT", False), ("SELECTED", ["A"] * 6)):
        monkeypatch.setattr(p, name, value, raising=False)
    return log


def test_a_gift_window_over_the_map_stops_the_step(the_map, clock):
    the_map.shows = lambda name: name == "Move" or (name == "Confirm" and clock.now() >= 0.1)
    assert M.move() is False
    assert the_map.keys == []


def test_the_one_way_on_is_taken_at_once_on_a_normal_floor(the_map):
    assert M.move() is True
    assert the_map.keys == [(0.1, "d")]                   # once the map stands: a key is lost before
    assert the_map.still == [(0.0, (M._AHEAD,), 0.8)]


def test_after_a_plain_fight_no_gift_window_is_waited_for(the_map, monkeypatch):
    monkeypatch.setattr(p, "NODE_KIND", "Normal")
    monkeypatch.setattr(p, "FOUGHT", True)
    assert M.move() is True
    assert the_map.keys == [(0.25, "d")]                  # a key right after it would be lost


@pytest.mark.parametrize("unread, name", [(2, "Boss"), (9, "Unknown")])
def test_a_node_that_does_not_read_gets_a_few_more_looks(the_map, monkeypatch, unread, name):
    looks, entered = [], []
    monkeypatch.setattr(M, "get_node_name",
                        lambda *a, **k: looks.append(1) or ("Unknown" if len(looks) <= unread else "Boss"))
    monkeypatch.setattr(M, "_entering_node", entered.append)
    assert M.move() is True
    assert entered == [name] and len(looks) <= 5


@pytest.mark.parametrize("fought, ready", [(False, 1.2), (True, 1.4)])
def test_a_single_way_on_is_taken_as_soon_as_a_hard_map_takes_keys(the_map, monkeypatch, fought, ready):
    monkeypatch.setattr(p, "HARD", True)
    monkeypatch.setattr(p, "FOUGHT", fought)
    assert M.move() is True
    assert the_map.still == []
    assert ready <= the_map.keys[0][0] <= ready + 0.05


def test_the_first_way_of_a_hard_floor_takes_its_key_later(the_map, monkeypatch, clock):
    monkeypatch.setattr(p, "HARD", True)
    monkeypatch.setattr(p, "MOVE_ANIMATION", True)
    the_map.shows = lambda name: name == "Move" and not 0.3 <= clock.now() < 0.4      # the walk down
    assert M.move() is True
    assert 0.3 + 0.2 + 1.4 <= the_map.keys[0][0] <= 0.3 + 0.2 + 1.4 + 0.15
    assert p.MOVE_ANIMATION is False


@pytest.fixture
def node_keys(monkeypatch, clock):
    """A node on the map that opens on the `takes`-th try; `did` is what was tried."""
    state = types.SimpleNamespace(did=[], takes=1, window=False)
    monkeypatch.setattr(M, "gui", types.SimpleNamespace(
        press=lambda key: state.did.append(key), center=lambda region: region))
    monkeypatch.setattr(M, "win_click", lambda at: state.did.append("click"))
    monkeypatch.setattr(M, "enter", lambda wait=1.2: len(state.did) >= state.takes or bool(clock.add(wait)))
    monkeypatch.setattr(M, "now", types.SimpleNamespace(button=lambda name: state.window))
    monkeypatch.setattr(p, "KEY_ERRORS", 0)
    return state


@pytest.mark.parametrize("takes, name, did, errors, lost", [
    (1, "Normal", ["d"], 0, 0.0), (2, "Normal", ["d", "click"], 1, 0.6), (2, "Boss", ["d", "click"], 1, 1.2)])
def test_a_lost_node_key_is_left_to_the_mouse(node_keys, clock, takes, name, did, errors, lost):
    node_keys.takes = takes
    assert M._pick("d", (0, 0), name) is True
    assert node_keys.did == did and p.KEY_ERRORS == errors and clock.now() == pytest.approx(lost)


def test_a_key_that_works_forgets_the_lost_ones(node_keys, monkeypatch):
    monkeypatch.setattr(p, "KEY_ERRORS", 2)
    assert M._pick("w", (0, 0), "Boss") is True and p.KEY_ERRORS == 0
    monkeypatch.setattr(p, "KEY_ERRORS", 3)               # keys that never work: the mouse from then on
    del node_keys.did[:]
    assert M._pick("w", (0, 0), "Boss") is True and node_keys.did == ["click"]


def test_a_window_over_the_map_ends_the_pick(node_keys):
    node_keys.takes, node_keys.window = 9, True
    assert M._pick("d", (0, 0), "Event") is False
    assert node_keys.did == ["d"] and p.KEY_ERRORS == 0


@pytest.mark.parametrize("fought, ready", [(False, 1.7), (True, 1.9)])
def test_on_hard_a_fork_is_looked_at_once_the_fog_is_gone_and_still(a_fork, monkeypatch, clock, fought, ready):
    monkeypatch.setattr(p, "HARD", True)
    monkeypatch.setattr(p, "FOUGHT", fought)
    looks = []
    monkeypatch.setattr(M, "_way_ahead", lambda ways: looks.append((clock.now(), set(ways))))
    assert M.move() is True
    assert looks == [(1.35, {1, 2})]
    assert ready - 0.01 <= a_fork.drags[0][0] - 0.35 <= ready + 0.05     # a busy map would drop it


@pytest.mark.parametrize("hard, fought, at", [(False, False, 0.1), (False, True, 0.25), (True, False, 1.35), (True, True, 1.4)])
def test_a_fork_that_reads_as_it_came_up_needs_no_drag(a_fork, monkeypatch, hard, fought, at):
    monkeypatch.setattr(p, "HARD", hard)
    monkeypatch.setattr(p, "FOUGHT", fought)
    monkeypatch.setattr(M, "_way_ahead", lambda ways: (2, "Event"))
    assert M.move() is True
    assert a_fork.drags == [] and a_fork.log.keys == [(at, "s")]


_MAPS = os.path.join(os.path.dirname(__file__), "data", "map")


@pytest.fixture
def a_map(monkeypatch):
    """A map of the game as it came up, seen by everything that looks at the screen."""
    def show(name, hard, script=""):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        frame[60:900, 740:1920] = cv2.imread(os.path.join(_MAPS, name + ".webp"))

        def shot(region=None, **_k):
            x, y, w, h = map(int, region or (0, 0, 1920, 1080))
            return frame[y:y + h, x:x + w].copy()
        for key, module in list(sys.modules.items()):
            if key.startswith("wbcore") and hasattr(module, "screenshot"):
                monkeypatch.setattr(module, "screenshot", shot)
        for key, value in (("HARD", hard), ("EXTREME", False), ("RUN_SCRIPT", script), ("LVL", 2)):
            monkeypatch.setattr(p, key, value, raising=False)
        return sorted(M.directions(is_aligned=False))
    return show


@pytest.mark.parametrize("name, hard, first, second, way", [
    ("hard_three_ways", True, ["Event", "Event", "Risky"], ["Unknown", "Normal", "Event"], (1, "Event")),
    ("hard_two_ways", True, [None, "Normal", "Focused"], ["Unknown", "Unknown", "Event"], (1, "Normal")),
    ("normal_two_ways", False, [None, "Normal", "Normal"], ["Normal", "Normal", "Event"], (2, "Normal")),
    # The bars along the top hide half of a node with the orange WARNING ring.
    ("normal_warning_above", False, ["Focused", "Normal", None], ["Risky", "Unknown", "Normal"], (1, "Normal"))])
def test_a_fork_reads_off_the_map_as_it_came_up(a_map, name, hard, first, second, way):
    ways = a_map(name, hard)
    assert ways == [i for i, node in enumerate(first) if node]
    assert [M._node_ahead(0, i) if i in ways else None for i in range(3)] == first
    assert [M._node_ahead(1, i) for i in range(3)] == second
    assert M._way_ahead(ways) == way


def test_a_node_beside_the_party_that_does_not_read_leaves_it_to_the_drag(a_map, monkeypatch):
    ways = a_map("hard_three_ways", True)
    read = M._node_ahead
    monkeypatch.setattr(M, "_node_ahead", lambda column, i: "Unknown" if (column, i) == (0, 1) else read(column, i))
    assert M._way_ahead(ways) is None


def test_a_way_whose_end_does_not_show_is_no_shortcut(monkeypatch):
    # Two nodes ahead against one that shows and one that does not: what is
    # hidden counts for something.
    monkeypatch.setattr(p, "RUN_SCRIPT", "")
    ahead = [[None, "Normal", "Normal"], [None, "Event", "?"]]
    assert M.next_step(ahead, []) == (1, "Normal")
    # Ways that cost the same: the one that leaves more ways on, then the
    # floor's middle row, where the shop is.
    ahead = [["Normal", "Normal", None], ["Normal", "Normal", None]]
    assert M.next_step(ahead, [((0, 0), (1, 1))]) == (0, "Normal")
    assert M.next_step([["Normal", "Normal", None]], [], middle=0) == (0, "Normal")
    assert M.next_step([["Normal", "Normal", None]], [], middle=1) == (1, "Normal")


def test_hollow_passes_what_faust_alone_is_slow_at(monkeypatch):
    monkeypatch.setattr(p, "RUN_SCRIPT", "hollow")
    monkeypatch.setattr(p, "LVL", 2)
    assert M.next_step([["Risky", "Focused", "Miniboss"]], [])[1] == "Focused"
    assert M.next_step([["Risky", None, "Miniboss"]], [])[1] == "Risky"
    monkeypatch.setattr(p, "LVL", 4)                      # focused fights are hard from here on
    assert M.next_step([["Normal", "Focused", None]], [])[1] == "Normal"


def test_the_question_about_the_floors_after_it_is_seen(the_map, monkeypatch, clock):
    monkeypatch.setattr(p, "HARD", True)
    the_map.ways = {}
    the_map.shows = lambda name: name == "Move" or (name == "suicide" and clock.now() >= 1.0)
    assert M.move() is False
    assert the_map.keys == []


def test_the_step_ends_once_the_map_is_gone(monkeypatch, clock):
    monkeypatch.setattr(M, "now", types.SimpleNamespace(button=lambda name: clock.now() < 0.7))
    monkeypatch.setattr(p, "RUN_SCRIPT", "", raising=False)
    monkeypatch.setattr(p, "NODE_KIND", "")
    M._entering_node("Shop")
    assert p.NODE_KIND == "Shop" and 0.65 <= clock.now() <= 0.8


@pytest.fixture
def a_fork(the_map, monkeypatch, clock):
    """A fork: a fight ahead, an event below it. The map takes a drag from
    `free` on, gets `share` of the way and `glide` seconds later than the
    pointer; its nodes show from `drawn` on."""
    fork = types.SimpleNamespace(log=the_map, was=[704, 380], to=[704, 380], since=-9.0,
                                 free=0.0, share=1.0, glide=0.0, drawn=0.0, marker=True,
                                 drags=[], pictures=[], shift=0, start=(1633, 336))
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
    monkeypatch.setattr(M, "_way_ahead", lambda ways: None)     # does not read as it came up
    monkeypatch.setattr(M, "is_event", shows(2))
    monkeypatch.setattr(M, "now_rgb", types.SimpleNamespace(button=lambda name, region=None, **k:
                        name == "Danteh" or (name == "coin" and shows(1)(None, region))))
    monkeypatch.setattr(M, "get_connections", lambda region=None: [])
    monkeypatch.setattr(M, "check_connections", lambda links: fork.shift)
    monkeypatch.setattr(M, "win_get_position", lambda: fork.start)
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


@pytest.fixture
def cards(monkeypatch, clock):
    """The window of the reward cards: `there` maps a card to when it is dealt
    out, all of them lie still at `still` and take clicks from `takes` on.
    `did` holds what was done and when."""
    state = types.SimpleNamespace(there={"card1": 0.1, "card2": 0.5}, still=0.9, takes=0.7,
                                  did=[], picked=None, gift=False, open=True)

    def button(name, *_a, **_k):
        if name in state.there:
            return state.open and clock.now() >= state.there[name]
        return {"encounterreward": state.open, "Confirm": state.gift}.get(name, False)

    def click(name, *_a, **_k):
        clock.add(0.1)
        if name in state.there and button(name):
            state.did.append((clock.now(), name))
            if clock.now() >= state.takes:
                state.picked = name
            return True
        return False

    def count(region=None):                               # "0/1", then "1/1"; it fades in
        img = np.full((region[3], region[2], 3), 20, np.uint8)
        light = 60 + int(150 * min(1.0, clock.now() / 0.3))
        img[8:34, 4:8 if state.picked else 18] = light
        return img

    def outside(x, y, *_a, **_k):
        state.did.append((clock.now(), "beside"))
        state.gift = state.open = False

    def confirm(_preset, actions):
        assert [a.key for a in actions] == ["Confirm.1"]
        state.did.append((clock.now(), "confirm"))
        state.gift = True
    monkeypatch.setattr(G, "now", types.SimpleNamespace(button=button))
    monkeypatch.setattr(G, "now_click", types.SimpleNamespace(button=click))
    monkeypatch.setattr(G, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(G, "win_click", outside)
    monkeypatch.setattr(G, "chain_actions", confirm)
    monkeypatch.setattr(G, "screenshot", count)
    monkeypatch.setattr(G, "wait_still", lambda *_r, timer: bool(clock.add(min(timer, 0.1))) or clock.now() >= state.still)
    monkeypatch.setattr(p, "CARD", [1, 2, 3])
    return state


def test_the_first_card_on_the_list_is_taken_while_the_others_are_dealt(cards):
    cards.takes = 0.0
    assert G.grab_card() is True
    assert [what for _t, what in cards.did] == ["card1", "confirm", "beside"]
    assert cards.did[0][0] <= 0.4 and cards.picked == "card1"


def test_another_card_waits_until_all_of_them_lie_still(cards):
    del cards.there["card1"]
    assert G.grab_card() is True
    assert [what for _t, what in cards.did] == ["card2", "confirm", "beside"]
    assert 0.9 <= cards.did[0][0] <= 1.3


def test_a_card_that_takes_no_click_yet_is_clicked_again(cards):
    # It went on to Confirm with no card picked, which asks a question back.
    assert G.grab_card() is True
    assert cards.picked == "card1"
    names = [what for _t, what in cards.did]
    assert names[-2:] == ["confirm", "beside"] and names[:-2] == ["card1"] * (len(names) - 2)
    assert 2 <= len(names) - 2 <= 4 and cards.did[-3][0] >= cards.takes


def test_cards_that_never_lie_still_are_not_waited_for_long(cards, clock):
    del cards.there["card1"]
    cards.still, cards.takes = 99, 0.0
    assert G.grab_card() is True
    assert cards.did[0][1] == "card2" and cards.did[0][0] <= 1.8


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
    assert ticks == [0.0, 0.0, 0.05]


def test_a_focus_lost_at_any_step_pauses_the_run_and_does_not_end_it(monkeypatch, clock):
    clicks, told = [], []

    def click(*at, **_k):                                 # an event's effect, on floor 4
        clicks.append(at)
        if len(clicks) < 3:
            raise B.gui.PauseException("Some notice")
    monkeypatch.setattr(B, "win_click", click)
    monkeypatch.setattr(B, "pause", told.append)
    monkeypatch.setattr(B, "dungeon_start", lambda: True)
    monkeypatch.setattr(B, "dungeon_end", lambda: None)
    monkeypatch.setattr(B, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(B.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == ("EventEffect" if len(clicks) < 4 else "victory")))
    for name, value in (("HARD", False), ("EXTREME", False), ("LVL", 4), ("STUCK_FORFEIT", False)):
        monkeypatch.setattr(p, name, value, raising=False)
    assert B._play() is True
    assert told == ["Some notice", "Some notice"] and len(clicks) == 4
    assert p.LVL == 4


def test_a_run_resumed_off_the_lobby_reads_its_floor_again(monkeypatch, clock):
    starts = []
    for phase in ("pack", "move", "fight", "event", "grab_EGO", "confirm", "grab_card", "shop"):
        monkeypatch.setattr(B, phase, lambda: False)
    monkeypatch.setattr(B, "dungeon_start", lambda: not starts.append(p.LVL))
    monkeypatch.setattr(B, "dungeon_end", lambda: None)
    monkeypatch.setattr(B, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(B.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == ("Drive" if len(starts) < 2 else "victory")))
    for name, value in (("HARD", False), ("EXTREME", False), ("LVL", 4), ("FLOOR_PACK", "Line2"),
                        ("STUCK_FORFEIT", False)):
        monkeypatch.setattr(p, name, value, raising=False)
    assert B.main_loop() is True
    assert starts == [4, 4] and (p.LVL, p.FLOOR_PACK) == (1, "")


@pytest.mark.parametrize("seen, kind", [
    ({"loading"}, "loading"), (set(), "stuck"), ({"loading", "Move"}, "stuck")])
def test_a_screen_that_stays_is_told_after_a_minute(monkeypatch, clock, seen, kind):
    told = []
    for phase in ("pack", "move", "fight", "event", "grab_EGO", "confirm", "grab_card", "shop"):
        monkeypatch.setattr(B, phase, lambda: False)
    monkeypatch.setattr(B, "dungeon_start", lambda: True)
    monkeypatch.setattr(B, "dungeon_end", lambda: None)
    monkeypatch.setattr(B, "_claim_earlier_reward", lambda: False)
    monkeypatch.setattr(B, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(B, "dump_template_diag", lambda *a, **k: None)
    monkeypatch.setattr(B, "handle_fuckup", lambda: None)
    monkeypatch.setattr(B.doctor, "raise_once", lambda what, *a, **k: told.append((what, clock.now())))
    monkeypatch.setattr(B.doctor, "over", lambda: None)
    monkeypatch.setattr(B.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name in seen or (name == "victory" and bool(told))))
    for name, value in (("HARD", False), ("EXTREME", False), ("LVL", 1), ("MOVE_ANIMATION", False),
                        ("STUCK_FORFEIT", False)):
        monkeypatch.setattr(p, name, value, raising=False)
    assert B.main_loop() is True
    (what, at), = told
    assert what == kind and 60 <= at <= 62
