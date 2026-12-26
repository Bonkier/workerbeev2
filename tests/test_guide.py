# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's guide: a black page that lies over another one the first time that
is opened on a device. Its back button is on other pages as well."""
import types

import cv2
import numpy as np
import pytest

from wbcore import bot as B
from wbcore import runtime
from wbcore.utils import os_windows_backend as backend
from wbcore.utils import params as p
from wbcore.utils import utils as U
from wbcore.utils.paths import PTH, REG


class _Game:
    """Drive, whose button opens the Mirror Dungeons menu, the guide over it."""

    def __init__(self, wide):
        self.wide, self.at, self.did = wide, "drive", []

    def frame(self):
        shown, ground = {"drive": (["MD"], 30), "guide": (["guide"], 0),
                         "menu": (["guide", "Start"], 12)}[self.at]
        screen = np.full((1080, 1920, 3), ground, np.uint8)
        for name in shown:
            art = cv2.imread(PTH[name])
            x, y, w, h = REG[name]
            x, y = x + (w - art.shape[1]) // 2, y + (h - art.shape[0]) // 2
            screen[y:y + art.shape[0], x:x + art.shape[1]] = art
        return screen if self.wide == 1920 else cv2.resize(
            screen, (self.wide, self.wide * 9 // 16), interpolation=cv2.INTER_AREA)

    def shot(self, imageFilename=None, region=None, allScreens=False):
        x, y, w, h = (int(v) for v in region)
        return self.frame()[y:y + h, x:x + w].copy()

    def click(self, x=None, y=None, *_a, **_k):
        self.did.append("click")
        self.at = "guide" if self.at == "drive" else self.at

    def press(self, key, *_a, **_k):
        self.did.append(key)
        self.at = "menu" if self.at == "guide" else "drive"


@pytest.fixture
def game(monkeypatch):
    def make(wide=1920, at="drive"):
        g, clock = _Game(wide), [100.0]
        g.at = at

        def sleep(seconds):
            clock[0] += seconds
        for name, value in (("screenshot", g.shot), ("click", g.click), ("press", g.press),
                            ("moveTo", lambda *a, **k: None),
                            ("getActiveWindowTitle", lambda: p.LIMBUS_NAME),
                            ("title_at", lambda x, y: p.LIMBUS_NAME)):
            monkeypatch.setattr(backend, name, value)
        monkeypatch.setattr(U, "time", types.SimpleNamespace(time=lambda: clock[0], sleep=sleep))
        monkeypatch.setattr(p, "WINDOW", (0, 0, wide, wide * 9 // 16))
        U._reset_pipeline_cache()
        runtime.ops.reset()
        return g
    yield make
    U._reset_pipeline_cache()
    runtime.ops.reset()


@pytest.mark.parametrize("wide", [1920, 1280])
def test_the_guide_is_told_from_a_page_with_the_same_button(game, wide):
    g = game(wide, at="menu")
    assert U.now.button("guide") and U.close_guide() is False and not g.did
    g.at = "guide"
    assert U.close_guide() is True
    assert g.did == ["esc"] and g.at == "menu"


def test_a_click_gets_to_its_page_past_the_guide(game):
    g = game()
    assert U.try_click.button("MD", ver="Start")
    assert g.did == ["click", "esc"] and g.at == "menu"


def test_a_start_under_the_guide_closes_it_first(game, monkeypatch):
    g = game(at="guide")
    monkeypatch.setattr(B, "chain_actions", lambda _preset, _actions: setattr(g, "at", "drive"))
    monkeypatch.setattr(B, "start_locations", {"Start": 2})
    monkeypatch.setattr(B, "_nothing_known", lambda: False)
    assert B.dungeon_start() is True
    assert g.did == ["esc"]
