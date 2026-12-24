# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's windows swing in and take no key before they hang still, and
the main menu takes no click before one is out again. What was lost shows by
what did not change, and is done again."""
import types

import numpy as np
import pytest

from wbcore import bot as B
from wbcore import lux as L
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


@pytest.fixture
def clock(monkeypatch):
    c = _Clock()
    for module in (S, U, B, L):
        monkeypatch.setattr(module, "time", c)
    monkeypatch.setattr(p, "KEY_ERRORS", 0)
    return c


@pytest.fixture
def gifts(monkeypatch, clock):
    """The "E.G.O Gift GET!" window: up from `up` on, it takes a Space once
    it has hung there for `swings` seconds."""
    game = types.SimpleNamespace(up=0.3, swings=0.2, left=1, keys=[], clicks=[])

    def shows(name, *a, **k):
        return name == "Confirm" and game.left > 0 and clock.now >= game.up

    def close():
        if shows("Confirm") and clock.now >= game.up + game.swings - 1e-6:
            game.left -= 1

    def wait(name, wait=0, **k):
        end = clock.now + wait
        while not shows(name) and clock.now < end:
            clock.sleep(0.05)
        return shows(name)
    keys = types.SimpleNamespace(press=lambda key, *a: game.keys.append((key, clock.now)) or close())
    monkeypatch.setattr(S, "now", types.SimpleNamespace(button=shows))
    monkeypatch.setattr(S, "loc", types.SimpleNamespace(button=wait))
    monkeypatch.setattr(S, "now_click", types.SimpleNamespace(
        button=lambda name: game.clicks.append(name) or close()))
    monkeypatch.setattr(S, "gui", keys)
    monkeypatch.setattr(U, "gui", keys)
    return game


def test_one_key_takes_a_gift_once_its_window_hangs_still(gifts):
    assert S._close_gift_window() is True
    assert gifts.left == 0 and [k for k, _t in gifts.keys] == ["space"] and not gifts.clicks
    assert gifts.keys[0][1] >= 0.5 - 1e-6


def test_a_key_the_window_did_not_take_is_pressed_again(gifts):
    gifts.swings = 0.4                             # a slower PC
    assert S._close_gift_window() is True
    assert gifts.left == 0 and len(gifts.keys) == 2 and not gifts.clicks


def test_no_gift_window_no_key(gifts):
    gifts.left = 0
    assert S._close_gift_window() is False and not gifts.keys


@pytest.mark.parametrize("lost, clicks", [(0, 1), (1, 2), (9, 2)])
def test_a_lost_click_on_refresh_is_made_again(clock, monkeypatch, lost, clicks):
    game = {"shelf": 40, "clicks": []}

    def click(*at, **k):
        game["clicks"].append(at)
        if len(game["clicks"]) > lost:
            game["shelf"] += 60
    monkeypatch.setattr(S, "win_click", click)
    monkeypatch.setattr(S, "connection", lambda: clock.sleep(0.5))
    monkeypatch.setattr(S, "screenshot", lambda region: np.full(
        (region[3], region[2], 3), game["shelf"], np.uint8))
    monkeypatch.setattr(p, "SHELF_REFRESHES", 2)
    S._refresh_shelf()
    assert game["clicks"] == [(1489, 177)] * clicks and p.SHELF_REFRESHES == 3


def test_a_click_ends_the_scene_of_the_dungeons_door(clock, monkeypatch):
    scan, clicks = [], []
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "enterInvert" and not scan))
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(B, "chain_actions", lambda _preset, actions: scan.append(list(actions)))
    assert B.dungeon_start() is True
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "ConfirmTeam" and len(clicks) >= 2))
    monkeypatch.setattr(B, "win_click", lambda *at, **k: clicks.append(at))
    scan[0][2]()                                   # waits for the team screen
    assert clicks == [(700, 1010)] * 2


def test_the_menu_is_clicked_once_the_enkephalin_window_is_out(clock, monkeypatch):
    closed = []
    monkeypatch.setattr(L, "is_full", lambda shift=0: True)
    monkeypatch.setattr(L, "ClickAction", lambda *a, **k: types.SimpleNamespace(execute=lambda _c: None))
    monkeypatch.setattr(L, "wait_still", lambda *a, **k: True)
    monkeypatch.setattr(L, "_module_to_be_had", lambda: False)
    monkeypatch.setattr(L, "gui", types.SimpleNamespace(press=lambda key: closed.append(clock.now + 0.1)))
    monkeypatch.setattr(L, "now", types.SimpleNamespace(
        button=lambda name: clock.now < closed[0]))
    L.check_enkephalin()
    assert clock.now >= closed[0] + 0.45


@pytest.fixture
def sale(monkeypatch, clock):
    """The sell menu with a gift chosen: its question comes up after a tenth
    of a second, takes no key for the `swings` seconds it swings in, and the
    menu none before the question has swung out."""
    game = types.SimpleNamespace(step="menu", since=-9.0, swings=0.15, keys=[])

    def phase():
        t = clock.now - game.since
        if game.step == "asked":
            return "dark" if t < 0.1 else "in" if t < 0.1 + game.swings - 1e-6 else "hangs"
        if game.step == "paid":
            return "connecting" if t < 0.3 else "out" if t < 0.5 else "free" if t > 0.6 else "dark"
        return "free" if game.step == "menu" else game.step

    def shows(name, *a, **k):
        if name == "Confirm_retry.0":
            return phase() in ("in", "hangs", "connecting", "out")
        return phase() == ("shop" if name == "the shop" else name)

    def press(key, *a):
        game.keys.append(key)
        now = phase()
        if key == "space" and game.step == "menu":
            game.step, game.since = "asked", clock.now
        elif key == "space" and now == "hangs":
            game.step, game.since = "paid", clock.now
        elif key == "esc" and now == "free":
            game.step = "shop"

    def connection():
        while shows("connecting"):
            clock.sleep(0.05)
    game.phase = phase
    keys = types.SimpleNamespace(press=press)
    monkeypatch.setattr(S, "gui", keys)
    monkeypatch.setattr(U, "gui", keys)
    monkeypatch.setattr(S, "now", types.SimpleNamespace(button=shows))
    monkeypatch.setattr(S, "connection", connection)
    monkeypatch.setattr(S, "win_get_position", lambda: (600, 585))
    monkeypatch.setattr(p, "SUPER", "the shop")
    return game


def test_a_sale_takes_two_keys_and_one_that_closes_the_menu(sale):
    S._sell_chosen()
    assert sale.keys == ["space", "space", "esc"] and sale.step == "shop"


def test_a_question_that_swings_longer_gets_its_key_again(sale):
    sale.swings = 0.5
    S._sell_chosen()
    assert sale.keys == ["space"] * 3 + ["esc"] and sale.step == "shop"


def test_the_menu_stays_open_for_the_next_gift(sale):
    S._sell_chosen(close=False)
    assert sale.keys == ["space", "space"] and sale.phase() in ("dark", "free")
