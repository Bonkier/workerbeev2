# SPDX-License-Identifier: GPL-3.0-or-later
"""Event choices taken over the E.G.O text rule each have their title
template, and the Sinking-check event's second option is among them."""
import os

import cv2

from wbcore import event as E
from wbcore.utils.paths import PTH


def test_every_favourite_choice_has_its_title_template():
    for fav in E.favorites:
        assert "choice_" + fav in PTH, fav
        img = cv2.imread(PTH["choice_" + fav])
        assert img is not None and img.shape[1] > 150 and 20 < img.shape[0] < 80
    assert "failedprotect" in E.favorites and "moveon" in E.favorites


def test_the_fairy_is_left_without_a_rest(monkeypatch):
    """Three choices that all name a gift: the second one's title decides."""
    lines = {"textEGO": [(1500, 332, 61, 27), (1500, 542, 61, 27), (1500, 738, 61, 27)]}
    picked = []

    class Lines:
        def locate_all(self, path, region=None, conf=None, **_kw):
            return list(lines.get(os.path.splitext(os.path.basename(path))[0], []))

        def get_conf(self, path, region=None, **_kw):
            return 0.3

    class Titles:
        def button(self, name, *_a, **_kw):
            return name == "choice_moveon" and not picked.append(name)

    monkeypatch.setattr(E, "LocateGray", Lines())
    monkeypatch.setattr(E, "now_click", Titles())
    monkeypatch.setattr(E, "is_choice_made", lambda: True)
    monkeypatch.setattr(E, "win_click", lambda *_a, **_kw: picked.append("a row"))
    monkeypatch.setattr(E, "screenshot", lambda *_a, **_kw: None)
    monkeypatch.setattr(E.p, "TEAM", ["POISE"])
    assert E._choose() and picked == ["choice_moveon"]
