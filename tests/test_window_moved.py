# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's window moves or changes size while WorkerBee stays open: from the
next measurement on, every picture and every click follows it."""
import cv2
import numpy as np
import pytest

from wbcore import runtime
from wbcore.utils import os_windows_backend as backend
from wbcore.utils import params as p
from wbcore.utils import utils as U
from wbcore.utils.paths import PTH, REG


@pytest.fixture
def desk(monkeypatch):
    """A display with the gift screen's icon on it, at the game's place."""
    screen = np.full((1300, 2400, 3), 20, np.uint8)
    clicks = []
    icon = cv2.imread(PTH["EGObin"])

    def show(left, top, wide=1920):
        screen[:] = 20
        scale = wide / 1920
        art = icon if wide == 1920 else cv2.resize(
            icon, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        x, y = left + round((REG["EGObin"][0] + 3) * scale), top + round((REG["EGObin"][1] + 3) * scale)
        screen[y:y + art.shape[0], x:x + art.shape[1]] = art
        return left, top, wide, wide * 9 // 16

    def shot(imageFilename=None, region=None, allScreens=False):
        x, y, w, h = (int(v) for v in region)
        return screen[y:y + h, x:x + w].copy()

    monkeypatch.setattr(backend, "screenshot", shot)
    for name in ("click", "moveTo", "dragTo"):
        monkeypatch.setattr(backend, name, lambda x=None, y=None, *a, **k: clicks.append((x, y)))
    monkeypatch.setattr(backend, "press", lambda *a, **k: None)
    monkeypatch.setattr(backend, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(backend, "title_at", lambda x, y: p.LIMBUS_NAME)
    monkeypatch.setattr(U.time, "sleep", lambda _s: None)
    U._reset_pipeline_cache()
    runtime.ops.reset()
    monkeypatch.setattr(p, "WINDOW", show(0, 74))
    yield show, clicks
    U._reset_pipeline_cache()
    runtime.ops.reset()


WAYS = {"the phases": lambda: U.now.button("EGObin"),
        "the packs": lambda: runtime.ops.find("EGObin") is not None}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("to", [(0, 0, 1920), (300, 120, 1920), (0, 0, 1280)])
def test_the_picture_follows(desk, way, to):
    show, _clicks = desk
    seen = WAYS[way]
    assert seen()
    place = show(*to)
    assert not seen()                       # not measured yet
    p.WINDOW = place
    assert seen()


@pytest.mark.parametrize("click", [lambda: U.win_click(960, 540),
                                   lambda: runtime.ops.click_at((960, 540))])
def test_the_clicks_follow(desk, click):
    show, clicks = desk
    click()
    assert clicks[-1] == (960, 614)
    p.WINDOW = show(0, 0)
    click()
    assert clicks[-1] == (960, 540)
    p.WINDOW = show(0, 0, 1280)
    click()
    assert clicks[-1] == (640, 360)


def test_a_stuck_run_finds_the_game_again(desk, monkeypatch):
    show, clicks = desk
    assert U.now.button("EGObin")
    place = show(0, 0)
    monkeypatch.setattr(backend, "set_window", lambda: setattr(p, "WINDOW", place))
    U.handle_fuckup()
    assert clicks[-1] == (1888, 901)
    assert U.now.button("EGObin")


def test_nothing_is_built_twice_while_it_stays(desk):
    show, _clicks = desk
    first, ops = U._pipeline(), runtime.ops._resolve()
    p.WINDOW = tuple(p.WINDOW)
    assert U._pipeline() is first and runtime.ops._resolve() is ops
    p.WINDOW = show(0, 0)
    second = U._pipeline()
    assert second is not first and second.loader is first.loader
    assert runtime.ops._resolve() is not ops
