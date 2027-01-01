# SPDX-License-Identifier: GPL-3.0-or-later
"""The weekly bonuses: how many a run claims, set on the reward screen's three
ON/OFF toggles, and how the number gets from the pages to the bot."""
import types

import cv2
import numpy as np
import pytest

from wbcore import bot as B
from wbcore.utils import params as p


class _Screen:
    """Three toggles with the game's chaining: switching one off also
    switches off the ones after it, switching one on the ones before it.
    `available` charges cap how many can be on; the others are greyed out."""

    def __init__(self, states, available=3, greyed=True):
        self.states = list(states)
        self.available = available
        self.greyed = greyed
        self.clicks = []

    def spent(self, key):
        i = ("bonus", "bonus2", "bonus3").index(key)
        return self.greyed and self.states[i] == "off" and i >= self.available

    def button(self, name, key, click=False, conf=0.9, **_k):
        i = ("bonus", "bonus2", "bonus3").index(key)
        state = self.states[i]
        hit = ((name == "bonus" and state == "on")
               or (name == "bonus_off" and state == "off"))
        if hit and click:
            self.clicks.append(key)
            if state == "on":
                for j in range(i, 3):
                    self.states[j] = "off"
            elif i < self.available:
                for j in range(i + 1):
                    self.states[j] = "on"
        return hit


@pytest.fixture
def screen(monkeypatch):
    def make(states, available=3, greyed=True):
        scr = _Screen(states, available, greyed)
        monkeypatch.setattr(B, "now_rgb", types.SimpleNamespace(button=scr.button))
        monkeypatch.setattr(B, "_bonus_spent", scr.spent)
        monkeypatch.setattr(B, "wait_still", lambda *a, **k: True)
        monkeypatch.setattr(B, "wait_while_condition", lambda cond, *a, **k: not cond())
        monkeypatch.setattr(B, "win_moveTo", lambda *a, **k: None)
        monkeypatch.setattr(B.time, "sleep", lambda s: None)
        return scr
    return make


def test_every_charge_is_switched_back_on(screen, monkeypatch):
    monkeypatch.setattr(p, "BONUS", 3)
    scr = screen(["on", "off", "off"])              # last run took one
    B.handle_bonus()
    assert scr.states == ["on", "on", "on"] and scr.clicks == ["bonus2", "bonus3"]
    scr = screen(["on", "off", "off"], available=2)
    B.handle_bonus()
    assert scr.states == ["on", "on", "off"] and scr.clicks == ["bonus2"]
    scr = screen(["on", "off", "off"], available=2, greyed=False)
    B.handle_bonus()
    assert scr.states == ["on", "on", "off"]
    assert scr.clicks == ["bonus2", "bonus3", "bonus3"]   # the third would not take
    scr = screen(["on", "on", "on"])
    B.handle_bonus()
    assert scr.clicks == []


def test_one_charge_per_run(screen, monkeypatch):
    monkeypatch.setattr(p, "BONUS", 1)
    scr = screen(["on", "on", "on"])
    B.handle_bonus()
    assert scr.states == ["on", "off", "off"] and scr.clicks == ["bonus2"]
    scr = screen(["on", "off", "off"])              # the game kept last run's choice
    B.handle_bonus()
    assert scr.clicks == []
    scr = screen(["on", "off", "off"], available=1)       # the last one of the week
    B.handle_bonus()
    assert scr.states == ["on", "off", "off"] and scr.clicks == []


def test_two_take_the_last_one_when_only_one_is_left(screen, monkeypatch, caplog):
    monkeypatch.setattr(p, "BONUS", 2)
    scr = screen(["on", "on", "on"])
    B.handle_bonus()
    assert scr.states == ["on", "on", "off"] and scr.clicks == ["bonus3"]
    for greyed in (True, False):                    # the next run of that week
        scr = screen(["on", "off", "off"], available=1, greyed=greyed)
        B.handle_bonus()
        assert scr.states == ["on", "off", "off"]
    scr = screen(["off", "off", "off"], available=0)        # and the one after it
    with caplog.at_level("INFO"):
        B.handle_bonus()
    assert scr.clicks == [] and "none left" in caplog.text
    scr = screen(["on", "off", "off"])              # a new week, last run's choice kept
    B.handle_bonus()
    assert scr.states == ["on", "on", "off"] and scr.clicks == ["bonus2"]


def test_no_bonus_switches_the_first_off(screen, monkeypatch):
    monkeypatch.setattr(p, "BONUS", 0)
    scr = screen(["on", "on", "on"])
    B.handle_bonus()
    assert scr.states == ["off", "off", "off"] and scr.clicks == ["bonus"]


@pytest.mark.parametrize("wanted", [1, 2, 3])
@pytest.mark.parametrize("count", [None, 0])
def test_nothing_is_clicked_once_none_is_left(screen, monkeypatch, caplog, wanted, count):
    monkeypatch.setattr(p, "BONUS", wanted)
    scr = screen(["off", "off", "off"], available=0)
    with caplog.at_level("INFO"):
        B.handle_bonus(count)
    assert scr.clicks == [] and "none left" in caplog.text


def _row(words, light=1.0, scale=1.0):
    """The count and the three toggles as the window draws them: the brown
    "/3", and the words with the red of `words`, all dimmed to `light`."""
    row = np.full((1080, 1920, 3), 12, np.uint8)
    cv2.putText(row, "/3", (706, 392), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (60, 100, 157), 3)
    for x, red in zip((763, 916, 1069), words):
        cv2.putText(row, "ON", (x + 50, 390), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                    (red // 3, red // 2, red), 3)
    row = cv2.resize((row * light).astype(np.uint8), None, fx=scale, fy=scale,
                     interpolation=cv2.INTER_AREA)
    return lambda region: row[int(region[1] * scale):int((region[1] + region[3]) * scale),
                              int(region[0] * scale):int((region[0] + region[2]) * scale)]


@pytest.mark.parametrize("scale", [1.0, 0.71, 0.5])
@pytest.mark.parametrize("light", [1.0, 0.4])
def test_a_spent_toggle_is_told_from_one_switched_off(monkeypatch, light, scale):
    monkeypatch.setattr(B, "screenshot", _row((255, 161, 40), light, scale))
    assert [B._bonus_spent(key) for key in B._BONUS_TOGGLES] == [False, False, True]


def test_three_off_is_the_week_used_up_only_when_a_charge_will_not_take(screen, monkeypatch, caplog):
    monkeypatch.setattr(p, "BONUS", 3)
    scr = screen(["off", "off", "off"], available=0, greyed=False)    # nothing takes
    with caplog.at_level("INFO"):
        B.handle_bonus()
    assert scr.clicks == ["bonus", "bonus"] and "used up" in caplog.text
    scr = screen(["off", "off", "off"], available=1)      # one left, last run claimed none
    B.handle_bonus()
    assert scr.states == ["on", "off", "off"] and scr.clicks == ["bonus"]
    scr = screen(["off", "off", "off"])                   # last run claimed none
    B.handle_bonus()
    assert scr.states == ["on", "on", "on"]
    monkeypatch.setattr(p, "BONUS", 1)
    scr = screen(["off", "off", "off"])
    B.handle_bonus()
    assert scr.states == ["on", "off", "off"]
    monkeypatch.setattr(p, "BONUS", 0)
    scr = screen(["off", "off", "off"])
    B.handle_bonus()
    assert scr.clicks == []


@pytest.mark.parametrize("md, count", [
    ({}, 1), ({"bonuses": 2}, 2), ({"bonuses": 0}, 0), ({"bonuses": 9}, 3), ({"bonuses": "x"}, 1),
    ({"behaviour": {"bonus": False, "bonus_one": True}}, 0),       # the two switches of before
    ({"behaviour": {"bonus": True, "bonus_one": True}}, 1),
    ({"behaviour": {"bonus": True}}, 3),
    ({"bonuses": 2, "behaviour": {"bonus": True}}, 2)])
def test_the_count_reaches_the_bot_and_the_summary(md, count):
    from gui_v2 import run_config as RC, run_summary as RS
    assert RC.bonus_count(md) == count and RC.build_settings(md)["bonus"] == count
    rows = dict(sum((rows for _cap, rows in RS.md_summary(md)), []))
    said = [x for x in rows["Switched on"].split(", ") if "bonus" in x]
    assert said == [[], ["1 bonus per run"], ["2 bonuses per run"], ["3 bonuses per run"]][count]


def test_unreadable_toggles_claim_as_they_are(screen, monkeypatch, caplog):
    monkeypatch.setattr(p, "BONUS", 0)
    scr = screen(["on", "on", "on"])
    monkeypatch.setattr(B, "now_rgb", types.SimpleNamespace(button=lambda *a, **k: False))
    with caplog.at_level("WARNING"):
        B.handle_bonus()
    assert scr.clicks == [] and "not readable" in caplog.text


def test_the_squares_fill_up_and_give_back():
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    from gui_v2.widgets import Squares
    _app = QApplication.instance() or QApplication([])
    squares, said = Squares(3, 1), []
    squares.valueChanged.connect(said.append)

    def click(n):
        at = QPointF((n - 1) * 24 + 9, 9)
        squares.mousePressEvent(QMouseEvent(
            QEvent.Type.MouseButtonPress, at, at, Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        return squares.value()
    assert [click(n) for n in (3, 3, 1, 1, 2)] == [3, 2, 1, 0, 2] and said == [3, 2, 1, 0, 2]
    squares.setValue(7)
    assert squares.value() == 3
