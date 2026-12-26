# SPDX-License-Identifier: GPL-3.0-or-later
"""The team page before a fight: a click on a sinner who already stands takes
them out, and the marks that say so fade in after the page's button."""
import types

import pytest

from wbcore import battle as B

TEAM = list(B.SINNERS)[:6]


class _Page:
    def __init__(self, stands=(), late=0, loses=(), blind=False):
        self.stands, self.late, self.loses, self.blind = set(stands), late, set(loses), blind
        self.clicks, self.keys, self.cleared = [], 0, 0

    def marks(self, template, **_k):
        if "selected" not in template or self.blind or self.late > 0:
            return []
        return [B.SINNERS[name] for name in self.stands]

    def sleep(self, _seconds):
        self.late -= 1

    def click(self, spot, *_a, **_k):
        name = next(n for n in B.SINNERS if B.gui.center(B.SINNERS[n]) == tuple(spot))
        self.clicks.append(name)
        if len(self.clicks) in self.loses:
            return
        self.stands ^= {name}

    def clear(self):
        self.cleared += 1
        self.stands.clear()

    def key(self, *_a, **_k):
        self.keys += 1


@pytest.fixture
def page(monkeypatch):
    def make(**how):
        g = _Page(**how)
        monkeypatch.setattr(B.LocateGray, "locate_all", g.marks)
        monkeypatch.setattr(B, "is_grayscale", lambda _picture: False)
        monkeypatch.setattr(B, "win_click", g.click)
        monkeypatch.setattr(B, "ClickAction", lambda *_a, **_k: types.SimpleNamespace(
            execute=lambda _click: g.clear()))
        monkeypatch.setattr(B, "click", types.SimpleNamespace(button=lambda _name: None))
        monkeypatch.setattr(B, "input_with_fallback", g.key)
        for name in ("loading_halt", "win_moveTo"):
            monkeypatch.setattr(B, name, lambda *_a, **_k: None)
        monkeypatch.setattr(B, "time", types.SimpleNamespace(sleep=g.sleep))
        B.select(TEAM)
        assert g.keys == 1
        return g
    return make


@pytest.mark.parametrize("late", [0, 1])
def test_a_team_that_stands_is_left_alone(page, late):
    g = page(stands=TEAM, late=late)
    assert not g.clicks and g.stands == set(TEAM)


def test_the_first_fight_gets_everybody_with_one_click_each(page):
    g = page()
    assert g.clicks == TEAM and g.stands == set(TEAM) and not g.cleared


def test_a_lost_click_is_made_again(page):
    g = page(loses={3})
    assert g.clicks == TEAM + [TEAM[2]] and g.stands == set(TEAM)


def test_somebody_who_should_not_stand_goes_first(page):
    g = page(stands=[*TEAM[:5], list(B.SINNERS)[9]])
    assert g.cleared == 1 and g.clicks == TEAM and g.stands == set(TEAM)


def test_marks_that_cannot_be_read_get_one_round_only(page):
    assert page(blind=True).clicks == TEAM
