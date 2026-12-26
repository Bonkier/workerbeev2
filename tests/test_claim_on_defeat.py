# SPDX-License-Identifier: GPL-3.0-or-later
"""Claim rewards on defeat: a lost run's reward is claimed in its own window,
without the weekly bonuses, and given up when the switch is off or it cannot
be claimed."""
import pytest

from wbcore import bot as B
from wbcore.utils import params as p
from tests.test_bank_last_run import _SHOWS, game          # noqa: F401 (fixture)


@pytest.fixture
def lost(game, monkeypatch):                               # noqa: F811
    def make(at="defeat", claim=True, **kw):
        g = game(at, bank=False, **kw)
        monkeypatch.setattr(p, "CLAIM_ON_DEFEAT", claim)
        monkeypatch.setattr(B, "handle_bonus",
                            lambda use=None: g.moves.setdefault("bonus", []).append(use))
        return g
    return make


@pytest.mark.parametrize("at", ["defeat", "complete", "window"])
def test_a_lost_run_is_claimed_without_the_weekly_bonuses(lost, at, caplog):
    g = lost(at)
    with caplog.at_level("WARNING"):
        B.dungeon_fail()
    assert g.at == "lobby" and g.claimed == 1
    assert g.moves["bonus"] == [False] and "pictures" not in g.moves
    assert "ClaimInvert" in g.clicks and not {"GiveUp", "ToWindow"} & set(g.clicks)
    assert not caplog.records


def test_with_the_switch_off_it_is_given_up(lost):
    g = lost(claim=False)
    B.dungeon_fail()
    assert g.at == "lobby" and not g.claimed and "bonus" not in g.moves
    assert "GiveUp" in g.clicks and "ClaimInvert" not in g.clicks


def test_a_reward_that_cannot_be_claimed_is_given_up_with_a_picture(lost, monkeypatch, caplog):
    g = lost()
    monkeypatch.setitem(_SHOWS, "window", {"Claim", "GiveUp", "ToWindow"})
    with caplog.at_level("WARNING"):
        B.dungeon_fail()
    assert g.at == "lobby" and not g.claimed
    assert g.moves["pictures"] == ["defeat_claim"]
    assert "could not be claimed and is given up" in caplog.text


def test_a_lost_run_there_are_no_modules_for_keeps_its_reward(lost, monkeypatch):
    g = lost(asks=True)
    g.modules = False
    monkeypatch.setattr(B, "win_click", lambda *_xy: setattr(g, "at", "window"))
    B.dungeon_fail()
    assert g.at == "lobby" and p.NO_MODULES and not g.claimed
    assert "GiveUp" not in g.clicks and "pictures" not in g.moves


def test_the_bonuses_can_be_kept_whatever_the_setting(monkeypatch):
    from tests.test_weekly_bonus import _Screen
    import types
    monkeypatch.setattr(p, "BONUS", True)
    monkeypatch.setattr(p, "BONUS_ONE", False)
    monkeypatch.setattr(B, "wait_while_condition", lambda cond, *a, **k: not cond())
    monkeypatch.setattr(B, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    scr = _Screen(["on", "on", "on"])
    monkeypatch.setattr(B, "now_rgb", types.SimpleNamespace(button=scr.button))
    B.handle_bonus(False)
    assert scr.states == ["off", "off", "off"] and scr.clicks == ["bonus"]


def test_every_screen_of_the_claim_starts_at_its_own_step():
    for key, i in B.lost_locations.items():
        step = B.LOST[i]
        if isinstance(step, B.Action):
            assert step.key == key
    assert B.LOST[B.lost_locations["ClaimInvert"] + 1].key == "ClaimInvert"
    assert B.LOST[B.lost_locations["Confirm.0"]] is B.collect_rewards
    assert not [s for s in B.LOST if getattr(s, "key", "") in ("GiveUp", "ToWindow", "victory")]
