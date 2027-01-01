# SPDX-License-Identifier: GPL-3.0-or-later
"""Schema mode plays a made-up game: pictures instead of a screen, a clock that
only moves when somebody waits, and clicks that lead from picture to picture."""
import json
import logging
import os
import threading
import types

import cv2
import numpy as np
import pytest

from tests.test_schema_screens import offering, picture, through
from wbcore.schema import hands as H
from wbcore.schema import memory, session
from wbcore.schema import player as P
from wbcore.utils import params as p
from wbcore.utils import telemetry as tele
from wbcore.utils.paths import REG

# state: (picture, [(x, y, how near, next state), ...], (seconds, next state) or None)
WON = {
    "menu": ("menu", [(1472, 975, 60, "drive")], None),
    "drive": ("drive", [(662, 475, 60, "lobby")], None),
    "lobby": ("lobby", [(1631, 913, 60, "start")], None),
    "start": ("start_team", [(1713, 984, 60, "map1")], None),
    "map1": ("map1", [(1700, 815, 60, "map1 die")], None),
    "map1 die": ("map1_die", [(1206, 540, 60, "panel"), (960, 294, 60, "panel")], None),
    "panel": ("panel", [(1686, 965, 60, "team")], None),
    "team": ("team", [(1715, 967, 60, "fight")], None),
    "fight": ("fight", [], (20, "success")),
    "success": ("success", [], (3, "report")),
    "report": ("report", [(1713, 987, 60, "packs")], None),
    "packs": ("pack_choice", [(1749, 991, 60, "cards")], None),
    "cards": ("cards", [(1745, 985, 60, "map2")], None),
    "map2": ("map2", [(1700, 815, 60, "map2 die")], None),
    "map2 die": ("map2_die", [(x, y, 60, "boss") for x in (796, 1042)
                              for y in (331, 578)], None),
    "boss": ("panel_boss", [(1686, 965, 60, "team 2")], None),
    "team 2": ("team", [(1715, 967, 60, "fight 2")], None),
    "fight 2": ("fight", [], (20, "lost")),
    "lost": ("report_failed", [(1713, 987, 60, "map after")], None),
    "map after": ("map2", [(960, 540, 60, "retry"), (1832, 74, 40, "gear")], None),
    "retry": ("panel_retry", [(1690, 965, 60, "team 3")], None),
    "team 3": ("team", [(1715, 967, 60, "fight 3")], None),
    "fight 3": ("fight", [], (20, "success 3")),
    "success 3": ("success", [], (3, "report 3")),
    "report 3": ("report", [(1713, 987, 60, "map schema 2")], None),
    "map schema 2": ("map_schema2", [(1832, 74, 40, "gear"), (1700, 815, 60, "result")], None),
    "gear": ("popup_menu", [(960, 588, 60, "give up")], None),
    "give up": ("popup_forfeit", [(1106, 689, 60, "result")], None),
    "result": ("result_forfeited", [(1676, 989, 60, "lobby")], None),
}
_PICTURES = {}


def shot(name, width=1920):
    if name not in _PICTURES:
        _PICTURES[name] = picture(name)
    if width != 1920 and (name, width) not in _PICTURES:
        _PICTURES[name, width] = through(_PICTURES[name], width)
    return _PICTURES[name if width == 1920 else (name, width)]


def once(read, kept={}):
    """The pictures stand still, so each is read once and not a hundred times."""
    def cached(im, *more):
        key = (read, id(im), more)
        if key not in kept:
            kept[key] = (read(im, *more), im)
        return kept[key][0]
    return cached


STILL = [(m, n, once(getattr(m, n))) for m, n in (
    (H, "full"), (H.L, "old"), (P.V, "screen"), (P.M, "screen"), (P.M, "standing"),
    (P.F, "board"), (P.F, "schema"), (P.F, "cards"), (P.F, "picks"), (P.F, "craft"),
    (P.F, "craft_state"), (P.B, "read"), (P.B, "origin"), (P.F, "start"))]


class Over(BaseException):
    """The trial's time is up. No handler may catch it."""


class Game:
    """Stands in for the backend module of hands.py."""
    PauseException = H.gui.PauseException
    WindowError = H.gui.WindowError

    def __init__(self, states, at, window=(0, 0, 1920, 1080), limit=900):
        self.states, self.state, self.window = states, at, window
        self.t, self.since, self.limit = 0.0, 0.0, limit
        self.at, self.title, self.down = (960, 540), "LimbusCompany", False
        self.way, self.clicks, self.on_time = [at], [], []

    def go(self, state):
        self.state, self.since = state, self.t
        self.way.append(state)

    # the clock of hands.py
    def clock(self):
        return self.t

    def rest(self, seconds):
        if p.stop_event.is_set():
            raise H.Stopped
        self.t += max(0.0, seconds)
        for when, do in list(self.on_time):
            if self.t >= when:
                self.on_time.remove((when, do))
                do()
        after = self.states[self.state][2]
        if after and self.t - self.since >= after[0]:
            self.go(after[1])
        if self.t > self.limit:
            raise Over(self.state)

    # the backend
    def _safe(self):
        if p.stop_event.is_set() or "LimbusCompany" not in self.title:
            self.down = False
            raise self.PauseException(self.title)

    def set_window(self):
        p.WINDOW = self.window

    def getActiveWindowTitle(self):
        return self.title

    def get_position(self):
        return self.at

    def screenshot(self, region=None):
        assert region == self.window
        self.t += .02
        return shot(self.states[self.state][0], region[2])

    def moveTo(self, x, y, duration=0, **_):
        self._safe()
        self.t += duration or .1
        self.at = (round(x), round(y))

    def click(self, x, y, **_):
        self.moveTo(x, y)
        left, top, w, h = self.window
        x, y = (x - left) * 1920 / w, (y - top) * 1080 / h
        self.clicks.append((self.state, round(x), round(y)))
        for a, b, near, then in self.states[self.state][1]:
            if abs(x - a) <= near and abs(y - b) <= near:
                self.go(then)
                return

    def mouseDown(self, **_):
        self._safe()
        self.down = True

    def mouseUp(self, **_):
        self.down = False
        self._safe()

    def scroll(self, n, x=None, y=None):
        self.moveTo(x, y)

    def press(self, key):
        self._safe()
        self.way.append(key)
        if self.state.startswith("covered"):
            self.go(self.states[self.state][1][0][3])

    def _release_held(self):
        self.down = False

    def restore_mouse_settings(self):
        pass


@pytest.fixture
def play(monkeypatch, tmp_path):
    """play(game, options, memory) runs a session and returns what came of it."""
    real_rest = H.rest
    monkeypatch.setattr(p, "stop_event", threading.Event(), raising=False)
    monkeypatch.setattr(p, "pause_event", threading.Event(), raising=False)
    for name in ("WINDOW", "MOUSE_SPEED", "MACRO_PROFILE", "MACRO_RHYTHM", "APP",
                 "WARNING"):
        monkeypatch.setattr(p, name, getattr(p, name, None), raising=False)
    p.pause_event.set()
    for name, value in (("_left", [None]), ("_held", [False]), ("_moved", [None]),
                        ("_raw", [])):
        monkeypatch.setattr(H, name, value)
    monkeypatch.setattr(memory, "file", lambda: str(tmp_path / "memory.json"))
    monkeypatch.setattr(P, "debug_dir", lambda: str(tmp_path))
    monkeypatch.setattr(session.envcheck, "run_start_check", lambda: None)
    # the pictures stand still: a fight ends with a fifth of the enemies' health left
    monkeypatch.setattr(P.F, "health", lambda im: ((650, 718), (100, 528)))
    for module, name, read in STILL:
        monkeypatch.setattr(module, name, read)
    events, notices = [], []
    monkeypatch.setattr(tele, "_sink", events.append)

    def run(game, options=None, known=None):
        monkeypatch.setattr(H, "gui", game)
        monkeypatch.setattr(H, "clock", game.clock)
        monkeypatch.setattr(H, "rest", game.rest)
        if known:
            memory.save(known)
        try:
            session.play_schema(options or {}, {}, None, notices.append)
            over = False
        except Over:
            over = True
        return types.SimpleNamespace(
            over=over, events=events, notices=notices, memory=memory.load(),
            results=[e for e in events if e["kind"] == "schema_result"],
            runs=[(e["i"], e["total"]) for e in events if e["kind"] == "run"],
            doing=[e["name"] for e in events if e["kind"] == "phase"],
            pictures=sorted(f.name for f in tmp_path.glob("diag_schema_*.png")))
    run.real_rest = real_rest
    return run


def _lines(caplog, plain=True):
    return [r.getMessage() for r in caplog.records
            if not plain or not getattr(r, "detail", False)]


def test_a_run_from_the_main_menu_to_the_lobby(play, caplog):
    """One fight, a boss lost once and beaten, and given up after Schema 1 as
    set. The game ends in the lobby and no second run is started."""
    caplog.set_level(logging.INFO)
    game = Game(WON, "menu")
    out = play(game, {"upto": 1})
    assert not out.over, (game.way, _lines(caplog, False)[-12:])
    assert game.way == [
        "menu", "drive", "lobby", "start", "map1", "map1 die", "panel", "team",
        "fight", "success", "report", "packs", "cards", "map2", "map2 die",
        "boss", "team 2", "fight 2", "lost", "map after", "retry", "team 3",
        "fight 3", "success 3", "report 3", "map schema 2", "gear", "give up",
        "result", "lobby"]
    assert out.notices == [] and out.pictures == []
    run, = out.results
    assert run["ok"] and run["upto"] == 1 and not run["given_up"]
    assert run["path"] == ["fb-b"] and run["lost"] == 1
    assert (run["s"], run["fights"], run["exp"]) == (4, 24, 0)     # as the last picture says
    assert run["sec"] > 60
    assert out.runs == [(1, 1)]
    assert not out.memory["playing"]
    said = _lines(caplog)
    for line in ("Starting Schemacraft run 1 of 1",
                 "Next: a regular fight, 80 Craftpower recommended",
                 "Fight 1: a regular fight", "Next: the boss, 1120 Craftpower recommended",
                 "The fight is lost, trying it again", "Schema 2",
                 "Schema 1 is done, giving the run up as set",
                 "All Schemacraft runs are done"):
        assert line in said, line
    assert all(s.isascii() for s in said)


def test_a_window_over_the_menu_is_closed_first(play, monkeypatch):
    """The game lays one there after the daily reset."""
    shot("menu")
    monkeypatch.setitem(_PICTURES, "covered", (_PICTURES["menu"] * .3).astype("uint8"))
    states = {**WON, "covered": ("covered", [(0, 0, 0, "menu")], None),
              "lobby": ("lobby", [], (1, "over")), "over": ("lobby", [], None)}
    game = Game(states, "covered", limit=30)
    play(game, {"upto": 1})
    assert game.way[:5] == ["covered", "esc", "menu", "drive", "lobby"]


class _Sliding(Game):
    """The tiles of the Drive screen come in from above: Schemacraft's passes the
    place of the one over it on the way, as measured on 2026-12-27."""

    def __init__(self, late, **more):
        states = {**WON, "drive": ("drive", [(662, 475, 60, "lobby"), (664, 324, 60, "wrong")], None),
                  "wrong": ("wrong", [], None), "lobby": ("lobby", [], (1, "over")), "over": ("lobby", [], None)}
        super().__init__(states, "menu", **more)
        self.late = late

    def screenshot(self, region=None):
        im, since = super().screenshot(region), self.t - self.since - self.late
        if self.state != "drive" or since >= .21:
            return im
        return shot("menu" if since < 0 else "drive -143" if since < .04 else "drive -86" if since < .06
                    else "drive -41" if since < .1 else "drive +19" if since < .17 else "drive +6", region[2])


@pytest.mark.parametrize("late", [.1, .15, .2, .25, .3, .35, .4, .45, .54, .6])
def test_the_tile_is_clicked_once_it_stands_still(play, monkeypatch, late):
    for by in (-143, -86, -41, 19, 6):
        im = shot("drive").copy()
        im[100:800, 520:810] = np.roll(im[100:800, 520:810], by, axis=0)
        monkeypatch.setitem(_PICTURES, f"drive {by:+d}", im)
    monkeypatch.setitem(_PICTURES, "wrong", np.zeros((1080, 1920, 3), np.uint8))
    game = _Sliding(late, limit=30)
    play(game, {"upto": 1})
    assert game.way[:3] == ["menu", "drive", "lobby"]
    assert abs(next(y for at, _, y in game.clicks if at == "drive") - 475) < 25


@pytest.mark.parametrize("phone", [False, True])
def test_the_board_is_zoomed_out_with_a_wheel_alone(play, monkeypatch, phone):
    """On a phone the wheel is a pull with the finger, which drags the board away."""
    game, turned = Game(WON, "lobby"), []
    monkeypatch.setattr(H, "phone", lambda: phone)
    monkeypatch.setattr(game, "scroll", lambda n, x=None, y=None: turned.append((game.state, n)))
    out = play(game, {"upto": 1})
    assert not out.over and out.results[0]["ok"]
    assert bool(turned) is not phone and {n for _, n in turned} <= {-3}


def test_a_phone_is_told_by_the_window_in_play(monkeypatch):
    for name, phone in (("LimbusCompany", False), ("BlueStacks App Player", True)):
        monkeypatch.setattr(p, "LIMBUS_NAME", name)
        assert H.phone() is phone


def _with_the_reward(name):
    """The game's message with the reward over `name`, darker as it is then."""
    im = (shot(name) * .1).astype("uint8")
    x, y, w, h = REG["message!"]
    im[y:y + h, x:x + w] = cv2.imread(os.path.join(
        os.path.dirname(__file__), "data", "attendance.png"))[:h, -w:]
    return im


@pytest.mark.parametrize("at", ["menu", "lobby"])
def test_the_reward_over_that_window_is_confirmed(play, monkeypatch, at):
    """At the start over the menu, after a run over the mode's own lobby."""
    monkeypatch.setitem(_PICTURES, "reward", _with_the_reward(at))
    monkeypatch.setitem(_PICTURES, "covered", (shot(at) * .2).astype("uint8"))
    states = {**WON, "reward": ("reward", [(960, 708, 60, "covered")], None),
              "covered": ("covered", [(0, 0, 0, at)], None)}
    if at == "lobby":
        states["result"] = ("result_forfeited", [(1676, 989, 60, "reward")], None)
    game = Game(states, "reward" if at == "menu" else at)
    out = play(game, {"upto": 1})
    assert not out.over and out.notices == [] and out.results[0]["ok"]
    if at == "menu":
        assert game.way[:6] == ["reward", "covered", "esc", "menu", "drive", "lobby"]
    else:
        assert game.way[-5:] == ["result", "reward", "covered", "esc", "lobby"]


def test_the_same_run_in_a_small_window_elsewhere(play):
    game = Game(WON, "menu", window=(320, 180, 1280, 720))
    out = play(game, {"upto": 1})
    assert not out.over and game.way[-1] == "lobby"
    assert out.results[0]["path"] == ["fb-b"]


def test_what_the_overlay_and_the_page_hear(play):
    out = play(Game(WON, "lobby"), {"upto": 1})
    seen = [e for e in out.events if e["kind"] == "schema"]
    first = next(e for e in seen if e.get("s") == 1)
    assert first["of"] == 5 and first["power"] == 110 and first["level"] == 35
    assert first["rolls"] == "5+0" and first["retries"] == 2
    assert any(e.get("need") == 80 for e in seen)
    team = next(e["team"] for e in seen if e.get("team"))
    assert len(team) == 12 and team[1] == [5, "f"] and team[0] is None
    assert seen[-1].get("path", ["fb-b"]) == ["fb-b"]
    assert any(e.get("doing") == "Boss fight" for e in seen)
    assert "Fighting" in out.doing and "Battle Report" in out.doing
    passes = [e for e in out.events if e["kind"] == "schema_pass"]
    assert passes and passes[0]["of"] == 1000


def test_no_retry_gives_the_run_up_after_the_first_lost_fight(play):
    game = Game(WON, "lobby")
    out = play(game, {"retries": 0})
    assert "retry" not in game.way and game.way[-1] == "lobby"
    run, = out.results
    assert not run["ok"] and run["given_up"] and run["path"] == ["fb-"]


def test_a_fight_lost_by_far_is_not_tried_again(play, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    game = Game(WON, "lobby")
    monkeypatch.setattr(P.F, "health", lambda im: ((90, 718), (500, 528)))
    out = play(game)
    assert "retry" not in game.way and out.results[0]["given_up"]
    assert "The fight is lost with no chance to win it, giving the run up" in _lines(caplog)


def test_two_runs_are_played_and_counted(play):
    game = Game(WON, "lobby", limit=2000)
    out = play(game, {"runs": 2, "retries": 0})
    assert game.way.count("result") == 2
    assert out.runs == [(1, 2), (2, 2)]
    assert len(out.results) == 2 and out.results[1]["path"] == ["fb-"]


# --- an open run -------------------------------------------------------

OPEN = {**WON, "open": ("lobby_open", [(1631, 913, 60, "map2 die")], None)}


def test_an_open_run_goes_on_and_counts_as_one(play, caplog):
    caplog.set_level(logging.INFO)
    known = {"playing": True, "began": 5.0, "schema": 1, "roster": 4, "fights": 1,
             "pos": [0, 0], "nodes": {}, "joins": [], "doors": [], "going": None,
             "level": 36, "sec": 300, "path": ["f"], "noted": [1, 1, 0]}
    game = Game(OPEN, "open")
    out = play(game, {"upto": 1}, known)
    assert "Going on with the open run" in _lines(caplog)
    assert "Taking over an open run" not in _lines(caplog)
    assert "start" not in game.way and game.way[-1] == "lobby"
    run, = out.results
    assert run["path"] == ["fb-b"] and run["sec"] > 300
    assert out.runs == [(1, 1)]


def test_an_open_run_that_was_played_by_hand_is_taken_over(play, caplog):
    caplog.set_level(logging.INFO)
    known = {"playing": True, "began": 5.0, "schema": 4, "roster": 12, "fights": 20,
             "pos": [3, 0], "nodes": {}, "joins": [], "doors": [], "going": None,
             "level": 60, "sec": 3000, "path": ["f", "f", "f", "f"]}
    game = Game(OPEN, "open")
    out = play(game, {"upto": 1}, known)
    assert _lines(caplog).count("Taking over an open run") == 1
    run, = out.results
    assert run["path"] == ["b-b"] and run["sec"] < 1000
    assert not any("Fresh" in s for s in _lines(caplog))


REWARD = {
    **WON, "wrong": ("boss_reward4_chosen", [], None),
    "chosen": ("boss_reward4_chosen", [(1720, 989, 60, "map schema 2")], None),
    "both": ("boss_reward4", [(741, 567, 60, "chosen"), (282, 567, 60, "wrong")], None),
    "alone": ("boss_reward4_alone", [(282, 567, 60, "chosen")], None),
    "respite": ("respite", [(1099, 447, 60, "gift")], None),
    "nobody to uptie": ("respite", [(1597, 447, 60, "gift")], None),
    "gift": ("respite_chosen", [(1673, 905, 60, "map schema 2")], None)}
PLAYED = {"playing": True, "began": 5.0, "schema": 1, "roster": 4, "fights": 1,
          "pos": [0, 0], "nodes": {}, "joins": [], "doors": [], "going": None,
          "level": 36, "sec": 300, "path": ["f"], "noted": [1, 1, 0]}


@pytest.mark.parametrize("window", [(0, 0, 1920, 1080), (320, 180, 1280, 720)])
@pytest.mark.parametrize("at, then", [
    ("both", "chosen"),             # the Slivers on the right, as usual
    ("alone", "chosen"),            # with everybody at Uptie 4 they stand on the left
    ("respite", "gift"), ("nobody to uptie", "gift")])
def test_a_reward_is_taken_wherever_it_stands(play, at, then, window):
    game = Game(REWARD, at, window=window)
    out = play(game, {"upto": 1}, PLAYED)
    assert game.way == [at, then, "map schema 2", "gear", "give up", "result", "lobby"]
    assert not out.over and out.pictures == [] and out.notices == []


def _with_confirm(im):
    """The same screen once something is chosen: Confirm is lit."""
    im = im.copy()
    im[960:1070, 1560:1830] = shot("elite_reward")[960:1070, 1560:1830]
    return im


@pytest.mark.parametrize("n", [1, 2, 3])
def test_an_identity_is_chosen_however_many_are_on_offer(play, monkeypatch, n):
    monkeypatch.setitem(_PICTURES, "offer", offering(n))
    monkeypatch.setitem(_PICTURES, "chosen", _with_confirm(offering(n)))
    card = [(round(1183 + 333 * (i - (n - 1) / 2)), 560, 120, "chosen") for i in range(n)]
    states = {**WON, "offer": ("offer", card, None),
              "chosen": ("chosen", card + [(1687, 1021, 60, "map schema 2")], None)}
    game = Game(states, "offer")
    out = play(game, {"upto": 1}, PLAYED)
    assert game.way[-5:] == ["map schema 2", "gear", "give up", "result", "lobby"]
    assert not out.over and out.pictures == [] and out.notices == []


def test_a_reward_that_leads_nowhere_gives_way_to_another(play):
    """Nothing can be chosen there: back to the rewards, and not that one again."""
    states = {**WON, "offer": ("elite_replace", [(147, 70, 60, "rewards")], None),
              "rewards": ("elite_reward", [(268, 450, 150, "offer"),
                                           (1687, 1021, 60, "map schema 2")], None)}
    game = Game(states, "offer")
    out = play(game, {"upto": 1}, PLAYED)
    assert game.way == ["offer", "rewards", "map schema 2", "gear", "give up",
                        "result", "lobby"]
    assert not out.over and out.pictures == [] and out.notices == []


def test_slivers_go_before_an_identity_that_brings_nothing(play):
    states = {**WON, "rewards": ("elite_reward", [(1687, 1021, 60, "map schema 2")], None)}
    game = Game(states, "rewards")
    play(game, {"upto": 1}, PLAYED)
    x = [x for s, x, y in game.clicks if s == "rewards" and y < 900]
    near = [min((268, 737, 1207), key=lambda a: abs(a - b)) for b in x]
    assert near == [268, 737, 1207, 1207]


EGO = {**WON, "ego": ("pack_ego_only", [(1745, 985, 60, "map schema 2")], None),
       "level up": ("level_up", [(960, 769, 45, "result")], None),
       "message": ("message", [(960, 769, 45, "result")], None)}


@pytest.mark.parametrize("read", [True, False])
def test_a_pack_with_ego_only_is_taken(play, monkeypatch, caplog, read):
    """Its counter stands alone in the middle, in small letters. When it cannot
    be read, the number of cards says how many there are to take."""
    caplog.set_level(logging.INFO)
    if not read:
        monkeypatch.setattr(P.F, "picks", lambda im: {"id": (0, 0), "ego": (0, 0)})
    game = Game(EGO, "ego")
    out = play(game, {"upto": 1}, PLAYED)
    assert game.way == ["ego", "map schema 2", "gear", "give up", "result", "lobby"]
    assert not out.over and out.pictures == [] and out.notices == []
    chosen = [s for s in _lines(caplog, False) if "cards E.G.O" in s]
    assert len(chosen) == 1 and chosen[0].count("'left'") == 2


@pytest.mark.parametrize("over", ["level up", "message"])
def test_a_window_over_the_result_is_confirmed(play, monkeypatch, over):
    """A level of the Schemacraft Pass, or a message never seen before: with a
    single button there is nothing to choose."""
    untitled = shot("level_up").copy()
    untitled[400:440, 860:1060] = untitled[460, 960]
    monkeypatch.setitem(_PICTURES, "message", untitled)
    game = Game({**EGO, "give up": (*WON["give up"][:1], [(1106, 689, 60, over)], None)}, "ego")
    out = play(game, {"upto": 1}, PLAYED)
    assert game.way == ["ego", "map schema 2", "gear", "give up", over, "result", "lobby"]
    assert not out.over and out.pictures == [] and out.notices == []


def test_what_a_pack_asks_for_follows_from_its_cards():
    for ids, egos, want in ((5, 0, (2, 0)), (3, 2, (1, 1)), (5, 2, (2, 1)), (7, 0, (3, 0)),
                            (2, 5, (1, 2)), (0, 5, (0, 2)), (0, 7, (0, 3)), (4, 0, (2, 0)), (1, 0, (1, 0))):
        got = P.R.asked([{"ego": False}] * ids + [{"ego": True}] * egos)
        assert (got["id"], got["ego"]) == ((0, want[0]), (0, want[1]))


def test_fresh_start_is_never_clicked(play):
    """It stands where a click would throw the open run away."""
    game = Game(OPEN, "open")
    play(game, {"upto": 1}, {"playing": True, "began": 1.0, "schema": 1,
                             "roster": 4, "fights": 1, "pos": [0, 0], "nodes": {},
                             "joins": [], "doors": [], "going": None, "level": 36})
    assert [c for c in game.clicks if c[0] == "open"] == [("open", 1631, 913)]


# --- not starting a new run --------------------------------------------

def test_a_full_week_starts_no_run_and_says_so(play):
    full = {**WON, "result": ("result_forfeited", [(1676, 989, 60, "lobby full")], None),
            "lobby full": ("lobby", [(1631, 913, 60, "start")], None)}
    game = Game(full, "lobby full")
    monkey = P.M.standing
    P.M.standing = lambda im: {"lv": 10, "have": 0, "need": 100, "week": 1000, "of": 1000}
    try:
        out = play(game, {"runs": 3})
    finally:
        P.M.standing = monkey
    assert game.clicks == []
    assert out.notices == ["Schemacraft: No new run is started, the weekly pass EXP is full."]


def test_past_the_time_of_day_no_run_is_started(play, monkeypatch):
    monkeypatch.setattr(P, "late", lambda until: until == "01:30")
    game = Game(WON, "lobby")
    out = play(game, {"until": "01:30"})
    assert game.clicks == []
    assert out.notices == ["Schemacraft: No new run is started, it is past 01:30."]


def test_a_closed_mode_ends_the_session_with_a_plain_notice(play):
    shut = {**WON, "start": ("start_team", [(1713, 984, 60, "closed")], None),
            "closed": ("popup_closed", [(807, 700, 60, "start")], None)}
    out = play(Game(shut, "lobby"))
    assert out.notices == ["Schemacraft: The game has closed Schemacraft for maintenance."]
    assert out.results == [] and not out.memory.get("playing")


# --- stop, pause, stuck ------------------------------------------------

@pytest.mark.parametrize("state", ["menu", "lobby", "map1", "cards", "fight", "team"])
def test_a_stop_ends_the_run_within_a_second_or_two(play, state):
    still = {k: (v[0], v[1], None) for k, v in WON.items()}
    game = Game(still, state)
    game.on_time.append((3.0, p.stop_event.set))
    out = play(game)
    assert not out.over and out.notices == []
    assert game.t < 5.0
    assert not game.down


def test_a_wait_ends_at_once_when_the_run_is_stopped(play):
    threading.Timer(.15, p.stop_event.set).start()
    import time
    t = time.monotonic()
    with pytest.raises(H.Stopped):
        play.real_rest(30)
    assert time.monotonic() - t < 2


def test_a_moved_mouse_holds_the_run_and_calm_lets_it_go_on(play, caplog):
    caplog.set_level(logging.INFO)
    game = Game(WON, "lobby")

    def shove():
        game.at = (200, 900)
        game.on_time.append((game.t + 3, lambda: setattr(game, "at", (300, 800))))
    game.on_time.append((30.0, shove))
    out = play(game, {"upto": 1})
    assert not out.over and game.way[-1] == "lobby"
    said = _lines(caplog)
    assert "Paused: the mouse was moved" in said and "Going on" in said
    assert "Paused" in out.doing
    assert out.results[0]["path"] == ["fb-b"]


def test_another_window_in_front_holds_the_run(play, caplog):
    caplog.set_level(logging.INFO)
    game = Game(WON, "lobby")
    game.on_time.append((30.0, lambda: setattr(game, "title", "Browser")))
    game.on_time.append((90.0, lambda: setattr(game, "title", "LimbusCompany")))
    out = play(game, {"upto": 1})
    before = [c for c in game.clicks]
    assert not out.over and before and game.way[-1] == "lobby"
    assert "Paused: another window is in front" in _lines(caplog)
    assert out.results[0]["sec"] < game.t - 55          # the pause is no playing time


def test_the_hotkey_holds_the_run_until_it_is_pressed_again(play, caplog):
    caplog.set_level(logging.INFO)
    game = Game(WON, "lobby")
    game.on_time.append((30.0, p.pause_event.clear))
    game.on_time.append((60.0, p.pause_event.set))
    out = play(game, {"upto": 1})
    assert not out.over and game.way[-1] == "lobby"
    assert "Paused: by you" in _lines(caplog)


def test_a_run_that_cannot_go_on_ends_with_one_picture_and_a_plain_notice(play):
    dead = {**WON, "panel": ("panel", [], None)}
    game = Game(dead, "lobby", limit=3000)
    out = play(game)
    assert not out.over
    assert len(out.pictures) == 1
    note, = out.notices
    assert note == session.STUCK and "Traceback" not in note
    assert out.memory["playing"]                    # the open run is kept
    assert out.results == []


def test_a_screen_nobody_can_start_from_is_said_and_not_photographed(play):
    nowhere = {"x": ("success", [], None)}
    game = Game(nowhere, "x")
    game.states["x"] = ("black", [], None)
    _PICTURES["black"] = picture("team") * 0
    out = play(game)
    note, = out.notices
    assert note.startswith("Schemacraft cannot be started from this screen.")
    assert out.pictures == [] and game.clicks == []


def test_a_held_button_is_let_go_whatever_happens(play):
    """An E.G.O scene holds the button down; a stop in the middle of it must
    not leave it pressed."""
    scene = {**WON, "fight": ("fight", [], (6, "scene")), "scene": ("dark", [], None)}
    _PICTURES["dark"] = picture("fight") * 0
    game = Game(scene, "team")
    held = []
    game.on_time.append((18.0, lambda: (held.append(game.down), p.stop_event.set())))
    out = play(game, known={"playing": True, "began": 1.0, "schema": 1, "roster": 4,
                            "fights": 0, "pos": [0, 0], "nodes": {}, "joins": [],
                            "doors": [], "going": [1, 0], "stop": "sword", "level": 35})
    assert held == [True] and not game.down
    assert not out.over


# --- the route ---------------------------------------------------------

@pytest.mark.parametrize("route, own, elite, word", [
    ("Normal", 400, True, "fair"),       # the game's own word, whatever the numbers say
    ("Careful", 400, False, "hard"),
    ("Careful", 600, True, "fair"),
    ("Bold", 400, True, "fair"),
    ("Bold", 500, True, "easy"),
])
def test_how_the_route_judges_a_fight(monkeypatch, tmp_path, route, own, elite, word):
    monkeypatch.setattr(memory, "file", lambda: str(tmp_path / "m.json"))
    memory.save({"playing": True, "risk": "fair", "rec": 450, "power": own})
    player = P.Player({"route": route})
    assert player.elites(3) is elite and player.word() == word


# --- memory ------------------------------------------------------------

def test_the_memory_survives_and_a_broken_one_starts_empty(monkeypatch, tmp_path):
    to = tmp_path / "schema_memory.json"
    monkeypatch.setattr(memory, "file", lambda: str(to))
    assert memory.load() == {}
    memory.save({"playing": True, "path": ["ff"]})
    assert memory.load() == {"playing": True, "path": ["ff"]}
    assert json.loads(to.read_text(encoding="utf-8"))["path"] == ["ff"]
    to.write_text("{", encoding="utf-8")
    assert memory.load() == {}


def test_the_memory_lies_in_the_data_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "wb_data_dir", lambda: str(tmp_path))
    assert memory.file() == str(tmp_path / "schema_memory.json")


def test_a_run_given_up_as_set_goes_on_when_the_setting_has_changed(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "file", lambda: str(tmp_path / "m.json"))
    memory.save({"playing": True, "forfeit": "set"})
    assert "forfeit" not in P.Player({"upto": 5}).m
    memory.save({"playing": True, "forfeit": "retries", "losses": 1})
    assert "forfeit" not in P.Player({"retries": 1}).m
    assert P.Player({"retries": 0}).m["forfeit"] == "retries"
    memory.save({"playing": True, "forfeit": "hopeless", "losses": 1})
    assert P.Player({}).m["forfeit"] == "hopeless"
