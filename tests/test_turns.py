# SPDX-License-Identifier: GPL-3.0-or-later
"""What makes a run shorter: the button held through a turn, waits that end
with what they wait for, and clicks on what has come to rest."""
import types
from pathlib import Path

import cv2
import numpy as np
import pytest

from wbcore import battle as BT
from wbcore import grab as G
from wbcore import lux as L
from wbcore.utils import params as p
from wbcore.utils import utils as U
from wbcore.verifier.verifier import Verifier


@pytest.fixture
def clock(monkeypatch):
    t = {"t": 100.0}
    monkeypatch.setattr(U.time, "time", lambda: t["t"])
    monkeypatch.setattr(U.time, "sleep", lambda s: t.__setitem__("t", t["t"] + s))
    return lambda: round(t["t"] - 100.0, 2)


# --- the turn ----------------------------------------------------------------

@pytest.fixture
def fight(monkeypatch, clock):
    """A turn on the screen: `shows` maps a mark to when it comes up."""
    f = types.SimpleNamespace(shows={"winrate": 9.0}, front=p.LIMBUS_NAME, did=[])
    up = lambda name, *a, **k: clock() >= f.shows.get(name, 1e9)
    monkeypatch.setattr(BT, "now", types.SimpleNamespace(button=up))
    monkeypatch.setattr(BT, "now_rgb", types.SimpleNamespace(button=up))
    monkeypatch.setattr(BT, "win_moveTo", lambda *a, **k: f.did.append("aside"))
    monkeypatch.setattr(BT, "gui", types.SimpleNamespace(
        mouseDown=lambda: f.did.append(("down", clock())),
        mouseUp=lambda: f.did.append(("up", clock())),
        getActiveWindowTitle=lambda: f.front))
    monkeypatch.setattr(BT.reopen, "get_past", lambda: f.did.append("looked"))
    monkeypatch.setattr(p, "stop_event", types.SimpleNamespace(is_set=lambda: False))
    f.clock = clock
    return f


@pytest.mark.parametrize("mark", ["winrate", "RetryStage", "event", "loading", "ServerError"])
def test_the_button_is_held_until_the_turn_is_over(fight, mark):
    fight.shows = {mark: 9.0}
    BT.hold_through_turn()
    kinds = [d if isinstance(d, str) else d[0] for d in fight.did]
    assert kinds == ["aside", "down", "up", "looked"]       # the button is let go first
    assert 9.0 <= fight.did[-2][1] <= 9.3


def test_the_old_dashboard_does_not_end_the_hold(fight, monkeypatch):
    # In an emulator it shows for half a second after Enter; sparks hide it for
    # a moment, which passes for the start of the turn.
    up = lambda name, *a, **k: name == "winrate" and (0.1 <= fight.clock() < 0.6
                                                       or fight.clock() >= 9.0)
    monkeypatch.setattr(BT, "now", types.SimpleNamespace(button=up))
    BT.hold_through_turn()
    assert 9.0 <= fight.did[-2][1] <= 9.3


def test_another_window_in_front_ends_the_hold(fight):
    fight.front = "Notepad"
    BT.hold_through_turn()
    assert fight.did[-2] == ("up", 0.0)


def test_the_button_comes_up_when_a_look_fails(fight, monkeypatch):
    def broken(look):
        raise RuntimeError("no screen")
    monkeypatch.setattr(BT, "_turn_over", broken)
    with pytest.raises(RuntimeError):
        BT.hold_through_turn()
    assert fight.did[-1][0] == "up"


def test_a_turn_that_never_ends_is_let_go(fight):
    fight.shows = {}
    BT.hold_through_turn()
    assert BT._TURN_MAX <= fight.did[-2][1] <= BT._TURN_MAX + 0.2


def test_a_turn_has_started_once_the_dashboard_is_gone(monkeypatch, clock):
    gone = {"at": 0.6}
    monkeypatch.setattr(BT, "now", types.SimpleNamespace(button=lambda name: clock() < gone["at"]))
    assert BT.turn_started() is True and clock() <= 0.75
    gone["at"] = 99
    assert BT.turn_started(1.0) is False


def _gears(monkeypatch, places):
    """The two gears as each look finds them; None is a look without them."""
    looks = iter(places)
    at = {}

    def find(path, region, conf):
        if region[2] == 900:
            at["x"] = next(looks, places[-1])
        if at["x"] is None:
            raise BT.gui.ImageNotFoundException
        return (at["x"] if region[2] == 900 else at["x"] + 600, 800, 40, 40)
    monkeypatch.setattr(BT.LocateEdges, "try_locate", find)
    monkeypatch.setattr(BT.time, "sleep", lambda s: None)


def test_the_gears_are_taken_once_they_stand(monkeypatch):
    _gears(monkeypatch, [300, 360, 400, 418, 419])
    start, end = BT._find_gears()
    assert start[0] == 439 and end[0] == 1039


def test_a_look_without_the_gears_is_no_focused_fight_yet(monkeypatch):
    _gears(monkeypatch, [None, None, 418, 418])
    assert BT._find_gears()[0][0] == 438


def test_no_gears_is_said_soon(monkeypatch):
    seen = []
    _gears(monkeypatch, [None] * 9)
    monkeypatch.setattr(BT.time, "sleep", seen.append)
    with pytest.raises(BT.gui.ImageNotFoundException):
        BT._find_gears()
    assert len(seen) == 2


@pytest.mark.parametrize("wide", [1920, 1280])
@pytest.mark.parametrize("kind", ["chain", "focused"])
def test_the_gears_of_a_real_dashboard(in_a_window, monkeypatch, kind, wide):
    """In a window of 1280 pixels the left gear is at its weakest; a focused
    fight has a small wheel in its place."""
    screen = np.zeros((1080, 1920, 3), np.uint8)
    screen[729:963] = cv2.imread(str(Path(__file__).parent / "data" / f"dashboard_{kind}.jpg"))
    in_a_window(screen, wide)
    monkeypatch.setattr(BT.time, "sleep", lambda s: None)
    if kind == "focused":
        with pytest.raises(BT.gui.ImageNotFoundException):
            BT._find_gears()
    else:
        assert BT._skill_count(*BT._find_gears()) == 7


@pytest.mark.parametrize("wide", [1920, 1600, 1366, 1280])
def test_the_row_of_a_focused_fight_is_read_off_its_ring(in_a_window, wide):
    from wbcore import hollow
    screen = np.zeros((1080, 1920, 3), np.uint8)
    for kind, first in (("focused", 522), ("chain", 530)):
        screen[729:963] = cv2.imread(str(Path(__file__).parent / "data" / f"dashboard_{kind}.jpg"))
        in_a_window(screen, wide)
        slots = hollow._gear_slots()
        assert len(slots) == 7 and abs(slots[0] - first) <= 3, (kind, slots)


# --- the gift window ---------------------------------------------------------

def _cards(seed, height=110):
    rng = np.random.default_rng(seed)
    small = rng.integers(20, 200, (height // 10, 192, 3), np.uint8)
    return np.kron(small, np.ones((10, 10, 1), np.uint8))


@pytest.mark.parametrize("change, other", [("none", False), ("pick", False), ("next", True)])
def test_a_second_gift_window_is_told_from_the_same_one(monkeypatch, change, other):
    look = _cards(1)
    shown = {"none": look, "next": _cards(2)}
    picked = look.copy()
    picked[:, 700:1150] = 230                              # the card taken lights up
    shown["pick"] = picked
    monkeypatch.setattr(G, "screenshot", lambda region=None: shown[change])
    monkeypatch.setattr(G, "now", types.SimpleNamespace(button=lambda name: False))
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    assert G._other_cards(look) is other


def test_cards_on_their_way_in_are_not_read_yet(monkeypatch):
    look = _cards(1)
    shots = iter([_cards(2), _cards(3)])
    monkeypatch.setattr(G, "screenshot", lambda region=None: next(shots))
    monkeypatch.setattr(G, "now", types.SimpleNamespace(button=lambda name: False))
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    assert G._other_cards(look) is False


# --- enkephalin --------------------------------------------------------------

@pytest.mark.parametrize("confirm, lit", [(200, True), (90, False)])
def test_a_grey_confirm_means_no_module_to_be_had(monkeypatch, confirm, lit):
    def shot(region):
        level = confirm if region[0] > 960 else 205
        return np.full((region[3], region[2], 3), level, np.uint8)
    monkeypatch.setattr(L, "screenshot", shot)
    assert L._module_to_be_had() is lit


# --- a button that slides in -------------------------------------------------

def _verifier(places):
    looks, clicks = iter(places), []

    class Finder:
        def find(self, template, **k):
            x = next(looks, places[-1])
            return None if x is None else types.SimpleNamespace(center=(x, 500))
    mouse = types.SimpleNamespace(click=lambda at, **k: clicks.append(at))
    v = Verifier.__new__(Verifier)
    v.finder, v.mouse, v.sleep = Finder(), mouse, lambda s: None
    v.wait_for = lambda template, **k: v.finder.find(template)
    return v, clicks


def test_a_button_is_clicked_where_it_comes_to_rest():
    v, clicks = _verifier([900, 1100, 1250, 1300, 1300])
    assert v.click_when_found("Enter", still=True)
    assert clicks[0][0] == 1300


def test_without_that_wish_the_first_sight_is_clicked():
    v, clicks = _verifier([900, 1100, 1250, 1300, 1300])
    assert v.click_when_found("Enter")
    assert clicks[0][0] == 900


# --- the pointer's resting place ---------------------------------------------

def test_the_pointer_rests_where_the_map_is_dragged_from(monkeypatch):
    at, moves = [(300, 300)], []
    monkeypatch.setattr(U, "win_get_position", lambda: at[-1])
    monkeypatch.setattr(U, "win_moveTo", lambda x, y, **k: moves.append((x, y)) or at.append((x, y)))
    U.rest_pointer()
    U.rest_pointer()
    assert len(moves) == 1 and U.at_rest()
    x, y = moves[0]
    assert 0 < x - 295 and x < 1920 and 0 < y - 220 and y + 420 < 1080   # room for every drag
