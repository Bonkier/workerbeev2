# SPDX-License-Identifier: GPL-3.0-or-later
"""After the daily reset the game lays the attendance of an event over the
lobby, and a second later a message with the reward over that. The pictures
are cut from the real thing (26 December 2026)."""
import os
import types

import cv2
import numpy as np
import pytest

from wbcore import bot as B
from wbcore import lux as L
from wbcore import runtime
from wbcore.schema import menus as M
from wbcore.schema import vision as V
from wbcore.utils import os_windows_backend as backend
from wbcore.utils import params as p
from wbcore.utils import utils as U
from wbcore.utils.paths import REG

DATA = cv2.imread(os.path.join(os.path.dirname(__file__), "data", "attendance.png"))
MENU, SAID = REG["Drive"], REG["message!"]
ROWS = {"message": 0, "window": 1, "bare": 2, "drive": 3}


def parts(row):
    """The menu and the middle of one picture."""
    cut = DATA[230 * ROWS[row]:230 * (ROWS[row] + 1)]
    return cut[:MENU[3], :MENU[2]], cut[:, MENU[2]:]


def screen(row, light=1.0):
    im = np.zeros((1080, 1920, 3), np.uint8)
    for (x, y, w, h), cut in zip((MENU, SAID), parts(row)):
        im[y:y + h, x:x + w] = cut
    return (im * light).astype(np.uint8)


class _Game:
    """The lobby with what lies over it, the uppermost last."""

    def __init__(self, wide, *over, later=(), light=1.0):
        self.wide, self.over, self.later = wide, list(over), list(later)
        self.light, self.t, self.did, self.drawn = light, 100.0, [], {}

    def frame(self):
        shows = tuple(self.over)
        if shows not in self.drawn:
            self.drawn[shows] = self.draw()
        return self.drawn[shows]

    def draw(self):
        top = self.over[-1] if self.over else "bare"
        if top == "elsewhere":
            return np.zeros((self.wide * 9 // 16, self.wide, 3), np.uint8)
        im = screen("bare", .46) if top == "settings" else screen(top)
        if top == "message" and "window" not in self.over:
            x, y, w, h = MENU
            im[y:y + h, x:x + w] = parts("bare")[0] * .46
        im = (im * self.light).astype(np.uint8)
        return im if self.wide == 1920 else cv2.resize(
            im, (self.wide, self.wide * 9 // 16), interpolation=cv2.INTER_AREA)

    def sleep(self, seconds):
        self.t += seconds
        assert self.t < 300, "no end: %s" % self.did[-6:]
        while self.later and self.t - 100 >= self.later[0][0]:
            self.over.append(self.later.pop(0)[1])

    def shot(self, imageFilename=None, region=None, allScreens=False):
        x, y, w, h = (int(v) for v in region)
        return self.frame()[y:y + h, x:x + w].copy()

    def move(self, x, y=None, *_a, **_k):
        self.at = (x, y) if y is not None else x

    def click(self, x=None, y=None, *_a, **_k):
        if x is not None:
            self.move(x, y)
        x, y = (v * 1920 / self.wide for v in self.at)
        if self.over[-1:] == ["message"] and abs(x - 960) < 75 and abs(y - 708) < 25:
            self.did.append("confirm")
            self.over.pop()
        else:
            self.did.append((round(x), round(y)))

    def press(self, key, *_a, **_k):
        self.did.append(key)
        if key != "esc" or self.over[-1:] == ["message"]:
            return
        if self.over:
            self.over.pop()
        else:
            self.over.append("settings")


@pytest.fixture
def game(monkeypatch):
    def make(*over, wide=1920, **more):
        g = _Game(wide, *over, **more)
        for name, value in (("screenshot", g.shot), ("click", g.click), ("press", g.press),
                            ("moveTo", g.move),
                            ("getActiveWindowTitle", lambda: p.LIMBUS_NAME),
                            ("title_at", lambda x, y: p.LIMBUS_NAME)):
            monkeypatch.setattr(backend, name, value)
        clock = types.SimpleNamespace(time=lambda: g.t, sleep=g.sleep)
        for module in (U, B, L):
            monkeypatch.setattr(module, "time", clock)
        monkeypatch.setattr(U, "_lobby_lit", U._lobby_lit)
        monkeypatch.setattr(p, "WINDOW", (0, 0, wide, wide * 9 // 16))
        U._reset_pipeline_cache()
        runtime.ops.reset()
        return g
    yield make
    U._reset_pipeline_cache()
    runtime.ops.reset()


@pytest.mark.parametrize("wide", [1920, 1760, 1600, 1366, 1280])
def test_the_reward_is_confirmed_and_the_window_closed(game, wide):
    g = game("window", "message", wide=wide)
    assert U.clear_lobby() is True
    assert g.did == ["confirm", "esc"] and not g.over
    assert U.clear_lobby() is False and len(g.did) == 2


@pytest.mark.parametrize("wide", [1920, 1280])
def test_the_message_is_waited_for(game, wide):
    """It came 1.2 seconds after its window."""
    g = game("window", later=[(1.2, "message")], wide=wide)
    assert U.clear_lobby() is True
    assert g.did == ["confirm", "esc"] and not g.over


def test_two_rewards_one_after_the_other(game):
    g = game("window", "message", "message")
    assert U.clear_lobby() is True
    assert g.did == ["confirm", "confirm", "esc"] and not g.over


def test_a_message_without_a_window(game):
    g = game("message")
    assert U.clear_lobby() is True
    assert g.did == ["confirm"] and not g.over


@pytest.mark.parametrize("over", [(), ("elsewhere",)])
def test_a_bare_lobby_and_other_pages_are_left_alone(game, over):
    g = game(*over)
    assert U.clear_lobby() is False and not g.did


def test_a_darker_display_is_noticed_once(game):
    """There the bare lobby is as dark as a covered one elsewhere. Escape opens
    the game's settings, and what it did is taken back."""
    g = game(light=.5)
    assert U.clear_lobby() is False
    assert g.did == ["esc", "esc"] and not g.over
    assert U.clear_lobby() is False and len(g.did) == 2
    g.over[:] = ["window", "message"]
    assert U.clear_lobby() is True
    assert g.did[2:] == ["confirm", "esc"] and not g.over


def test_a_window_that_stays_is_given_up(game, monkeypatch):
    g = game("window")
    monkeypatch.setattr(backend, "press", lambda key, *_a, **_k: g.did.append(key))
    assert U.clear_lobby() is False and g.did == ["esc"]


@pytest.mark.parametrize("wide", [1920, 1280])
def test_the_message_is_told_over_a_lit_menu(game, wide):
    """On the Drive page the button is lit, and a window of WorkerBee's own way
    leaves it bright enough to be let alone."""
    g = game(wide=wide)
    im = screen("message")
    x, y, w, h = MENU
    im[y:y + h, x:x + w] = parts("drive")[0] * .46
    g.frame = lambda: cv2.resize(im, (wide, wide * 9 // 16), interpolation=cv2.INTER_AREA)
    assert U._over_the_lobby() == "message"
    im[:900, :1200] = 0
    assert U._over_the_lobby() is None


def test_the_end_of_a_run_gets_past_it(game):
    """The message reads like one of the claim's own, and the lobby behind it
    like the end of the claim: this went round without an end."""
    g = game("window", "message")
    B._walk_end(B.TERMIN, B.end_locations)
    assert g.did == ["confirm", "esc"] and not g.over


def test_a_message_that_stays_does_not_hold_the_end_up(game, monkeypatch):
    g = game("window", "message")
    monkeypatch.setattr(backend, "click", lambda *_a, **_k: g.did.append("click"))
    B._walk_end(B.TERMIN, B.end_locations)
    assert set(g.did) == {"click"} and g.t < 120


def test_the_start_clears_the_lobby_before_its_first_click(game, monkeypatch):
    g = game("window", later=[(1.2, "message")])
    monkeypatch.setattr(p, "FROM_LOBBY", False, raising=False)

    def chain(_preset, _actions):
        g.did.append("start")
        g.over.append("elsewhere")
    monkeypatch.setattr(B, "chain_actions", chain)
    assert B.dungeon_start() is True
    assert g.did == ["confirm", "esc", "start"]


def test_the_lobby_is_cleared_before_the_enkephalin_is_read(monkeypatch):
    order = []
    monkeypatch.setattr(L, "clear_lobby", lambda: order.append("clear"))
    monkeypatch.setattr(L, "is_full", lambda shift: order.append("read"))
    L.check_enkephalin()
    assert order == ["clear", "read"]


@pytest.mark.parametrize("exp, thread", [(2, 0), (0, 1)])
def test_luxcavation_looks_before_each_stage_and_before_it_leaves(monkeypatch, exp, thread):
    at, order = ["page"], []
    shown = {"page": ("Exp", "EnterSmall"), "won": ("victory",), "left": ()}
    see = lambda name, *_a, **_k: name in shown[at[0]]

    def fight(lux):
        order.append("fight")
        at[0] = "won"

    def press(key):
        order.append(key)
        at[0] = "page" if at[0] == "won" else "left"
    for name, value in (("now", types.SimpleNamespace(button=see)),
                        ("loc", types.SimpleNamespace(button=see)),
                        ("clear_lobby", lambda: order.append("clear")),
                        ("team_setup", lambda *_a, **_k: None), ("fight", fight),
                        ("select_thd_level", lambda: None),
                        ("_setup_lux_consecutive_batch", lambda n: 1),
                        ("time", types.SimpleNamespace(sleep=lambda s: None)),
                        ("wait_while_condition", lambda *_a, **_k: True)):
        monkeypatch.setattr(L, name, value)
    monkeypatch.setattr(L.LocateRGB, "locate_all", lambda *_a, **_k: [])
    monkeypatch.setattr(L.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(L.gui, "press", press)
    monkeypatch.setattr(p, "BONUS", False)
    monkeypatch.setattr(p, "NETZACH", False)
    monkeypatch.setattr(p, "LUX_SKIP_THD", False, raising=False)
    L.grind_lux(exp, thread, {})
    assert order == ["clear", "fight", "esc"] * (exp + thread) + ["clear", "esc"]


def test_schemacraft_tells_them_over_the_menu_and_over_its_own_lobby():
    from tests.test_schema_screens import picture
    said, (x, y, w, h) = parts("message")[1], SAID
    for name in ("menu", "lobby"):
        under = picture(name)
        window = (under * .2).astype(np.uint8)
        assert V.screen(window) is None and M.screen(window) == (None, None)
        assert M.covered(window) and not M.covered(under), name
        window = (under * .1).astype(np.uint8)
        window[y:y + h, x:x + w] = said
        assert V.screen(window) == "notice", name
    assert V.screen((picture("lobby") * .8).astype(np.uint8)) == "lobby"
