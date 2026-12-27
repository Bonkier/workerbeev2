# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's Dark UI: buttons it draws anew have a second picture in
ImageAssets/UI_dark, and every search tries both without being told which look
the game has."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.wbcore.regionspec import Region, WindowGeometry
from src.wbcore.utils.paths import DARK, PTH, REG
from src.wbcore.vision import Finder, TemplateLoader, finder

_DARK = Path(__file__).resolve().parents[1] / "ImageAssets" / "UI_dark"
_DATA = Path(__file__).resolve().parent / "data"


def _button(ground, ink):
    """A button with a tick and two strokes, the way both looks draw theirs."""
    img = np.full((40, 120, 3), ground, np.uint8)
    cv2.line(img, (12, 20), (22, 30), ink, 4)
    cv2.line(img, (22, 30), (40, 10), ink, 4)
    cv2.rectangle(img, (56, 10), (64, 30), ink, -1)
    cv2.rectangle(img, (80, 14), (106, 22), ink, -1)
    return img


_USUAL = _button((150, 190, 215), (10, 10, 10))
_TWIN = _button((29, 30, 31), (163, 204, 235))


class _Screen:
    def __init__(self, picture, at, size=(1920, 1080)):
        self.frame = np.full((1080, 1920, 3), 12, np.uint8)
        x, y = at
        self.frame[y:y + 40, x:x + 120] = picture
        if size != (1920, 1080):
            self.frame = cv2.resize(self.frame, size, interpolation=cv2.INTER_AREA)
        self.looks = 0

    def __call__(self, rect):
        self.looks += 1
        return self.frame[rect.y:rect.y + rect.h, rect.x:rect.x + rect.w]


@pytest.fixture
def pair(monkeypatch):
    monkeypatch.setitem(DARK, "usual.png", "twin.png")
    monkeypatch.setitem(finder.LOOK, "dark", False)

    def make(screen, window=WindowGeometry.identity()):
        return Finder(window, screen, TemplateLoader(
            prefilled={"usual.png": _USUAL, "twin.png": _TWIN, "other.png": _USUAL}))
    return make


def test_every_dark_picture_belongs_to_a_usual_one():
    files = sorted(_DARK.glob("*.png"))
    assert files and len(files) == len(DARK)
    for file in files:
        assert file.stem in PTH, file.stem
        dark, usual = cv2.imread(str(file)), cv2.imread(PTH[file.stem])
        assert dark is not None and usual is not None, file.stem
        assert Path(DARK[PTH[file.stem]]) == file


@pytest.mark.parametrize("picture, dark", [(_USUAL, False), (_TWIN, True)])
def test_a_button_is_found_in_either_look(pair, picture, dark):
    find = pair(_Screen(picture, (700, 400)))
    hit = find.find("usual.png", Region(600, 300, 500, 300))
    assert hit is not None and hit.box == (700, 400, 120, 40)
    assert finder.LOOK["dark"] is dark
    assert [h.box for h in find.find_all("usual.png", Region(600, 300, 500, 300))] \
        == [(700, 400, 120, 40)]


def test_the_window_of_a_server_error_is_seen_in_the_dark_look(monkeypatch):
    """Without it a run waited beside its Retry button until it gave up."""
    from src.wbcore.utils import doctor
    frame = np.full((1080, 1920, 3), 12, np.uint8)
    window = cv2.imread(str(_DATA / "server_error_dark.png"))
    frame[440:440 + window.shape[0], 520:520 + window.shape[1]] = window
    for dark in (False, True):
        monkeypatch.setitem(finder.LOOK, "dark", dark)
        find = Finder(WindowGeometry.identity(),
                      lambda r: frame[r.y:r.y + r.h, r.x:r.x + r.w])
        assert find.find(PTH["ServerError"], Region(*REG["ServerError"])) is not None
    assert doctor._read_dropped({"_frame": frame})
    assert not doctor._read_dropped({"_frame": np.full_like(frame, 12)})


def test_the_question_of_a_sale_is_seen_in_the_dark_look(monkeypatch):
    """Without it every sale waited three seconds for nothing."""
    monkeypatch.setitem(finder.LOOK, "dark", True)
    frame = np.zeros((1080, 1920, 3), np.uint8)
    x, y, w, h = REG["Confirm_retry.0"]
    find = Finder(WindowGeometry.identity(),
                  lambda r: frame[r.y:r.y + r.h, r.x:r.x + r.w], TemplateLoader())
    assert find.find(PTH["Confirm_retry"], Region(x, y, w, h)) is None
    frame[y:y + h, x:x + w] = cv2.imread(str(_DATA / "sell_question_dark.png"))
    assert find.find(PTH["Confirm_retry"], Region(x, y, w, h)).confidence > 0.99


def test_the_look_seen_last_is_tried_first(pair):
    find = pair(_Screen(_TWIN, (700, 400)))
    assert find._looks("usual.png") == ("usual.png", "twin.png")
    assert find.find("usual.png") is not None
    assert find._looks("usual.png") == ("twin.png", "usual.png")
    assert find._looks("other.png") == ("other.png",)
    picture = np.zeros((4, 4, 3), np.uint8)
    assert find._looks(picture)[0] is picture


def test_a_picture_without_a_twin_says_nothing_about_the_look(pair):
    find = pair(_Screen(_USUAL, (700, 400)))
    finder.LOOK["dark"] = True
    assert find.find("other.png") is not None and finder.LOOK["dark"] is True


def test_the_better_look_counts_when_a_score_is_asked_for(pair):
    find = pair(_Screen(_TWIN, (700, 400)))
    hit = find.find("usual.png", Region(600, 300, 500, 300), conf=0.0)
    assert hit.confidence > 0.99 and hit.box == (700, 400, 120, 40)
    assert finder.LOOK["dark"] is False


def test_one_picture_of_the_screen_serves_both_looks(pair):
    screen = _Screen(_TWIN, (700, 400))
    pair(screen).find("usual.png")
    assert screen.looks == 1


def test_a_miss_is_named_once(pair):
    find = pair(_Screen(_TWIN, (700, 400)))
    finder.RECENT_MISSES.clear()
    assert find.find("usual.png", Region(0, 0, 400, 300)) is None
    assert [name for name, _path, _region in finder.RECENT_MISSES] == ["usual"]


def test_a_smaller_game_window_works_the_same(pair):
    screen = _Screen(_TWIN, (700, 400), (1280, 720))
    hit = pair(screen, WindowGeometry(0, 0, 1280, 720)).find("usual.png", conf=0.85)
    assert hit is not None and abs(hit.x - 700) <= 2 and abs(hit.y - 400) <= 2
