# SPDX-License-Identifier: GPL-3.0-or-later
"""Bank last run: the last run's reward is left through To Window, and the
next start claims it before it plays its own runs."""
import types

import numpy as np
import pytest

from wbcore import bot as B
from wbcore.utils import params as p

# What each screen shows; Claim Rewards still reads behind the reward window.
_SHOWS = {
    "victory": {"victory"},
    "defeat": {"defeat"},
    "complete": {"Claim"},
    "window": {"Claim", "ClaimInvert", "GiveUp", "ToWindow"},
    "question": {"ConfirmInvert"},
    "claimed": {"Confirm.0"},
    "lobby": {"Drive"},
    "mirror": {"Start"},
    "dungeon": set(),
}


class _Game:
    def __init__(self, at, asks=False, banked=False):
        self.at, self.asks, self.banked = at, asks, banked
        self.clicks, self.claimed, self.moves = [], 0, {}

    def shows(self, key):
        return key in _SHOWS[self.at]

    def press(self, key):
        if not self.shows(key):
            return False
        self.clicks.append(key)
        self.at = {
            ("victory", "victory"): "complete",
            ("defeat", "defeat"): "complete",
            ("complete", "Claim"): "window",
            ("window", "Claim"): "window",
            ("window", "ToWindow"): "question" if self.asks else "lobby",
            ("window", "ClaimInvert"): "question",
            ("window", "GiveUp"): "lobby",
            ("lobby", "Drive"): "complete" if self.banked else "mirror",
            ("mirror", "Start"): "dungeon",
        }.get((self.at, key), self.at)
        if key == "ConfirmInvert":
            if "ClaimInvert" in self.clicks:
                self.at, self.claimed, self.banked = "claimed", self.claimed + 1, False
            else:
                self.at = "lobby"
        return True

    def preset(self, click=False, error=False):
        def button(*args, ver=False, **_kw):
            hit = self.press(args[0]) if click else self.shows(args[0])
            if error and not hit:
                raise RuntimeError("not on screen: %s" % args[0])
            if click and hit and isinstance(ver, str) and not self.shows(ver):
                raise RuntimeError("Verification failed: %s" % ver)
            return hit
        return types.SimpleNamespace(button=button, params={"click": click})


@pytest.fixture
def game(monkeypatch):
    def make(at, bank=True, **kw):
        g = _Game(at, **kw)
        clock = [100.0]

        def tick(seconds=0.1):
            clock[0] += seconds

        def wait(cond, action=None, interval=0.5, timer=20):
            start = clock[0]
            while cond():
                if clock[0] - start > timer:
                    return False
                if action:
                    action()
                tick(interval)
            return True

        def collect():
            if g.at == "claimed":
                g.at = "lobby"
        monkeypatch.setattr(B, "now", g.preset())
        monkeypatch.setattr(B, "now_click", g.preset(click=True))
        monkeypatch.setattr(B, "try_click", g.preset(click=True, error=True))
        monkeypatch.setattr(B, "try_loc", g.preset(error=True))
        monkeypatch.setattr(B, "tap_center", lambda name, *_a, **_k: g.press(name))
        monkeypatch.setattr(B, "wait_while_condition", wait)
        monkeypatch.setattr(B, "time", types.SimpleNamespace(
            time=lambda: clock[0], sleep=tick))
        for name, stub in (("win_moveTo", lambda *a, **k: None),
                           ("win_click", lambda *a, **k: None),
                           ("handle_fuckup", lambda: None),
                           ("dump_template_diag",
                            lambda tag, *_a, **_k: g.moves.setdefault("pictures", []).append(tag))):
            monkeypatch.setattr(B, name, stub)
        steps = {B.handle_bonus: lambda: g.moves.setdefault("bonus", True),
                 B.collect_rewards: collect, B.loading_halt: lambda: None}
        for chain in ("TERMIN", "LOST", "FAIL"):
            monkeypatch.setattr(B, chain, [steps.get(s, s) if callable(s) and
                                           not isinstance(s, B.Action) else s
                                           for s in getattr(B, chain)])
        for name in ("RUN_FLOORS_ENTERED", "RUN_BATTLES_WON", "RUN_SHOP_VISITS",
                     "RUN_EVENTS_HANDLED", "EARLIER_CLAIMS"):
            monkeypatch.setattr(p, name, 0)
        monkeypatch.setattr(p, "BANK_RUN", bank)
        monkeypatch.setattr(p, "FROM_LOBBY", False)
        return g
    return make


@pytest.mark.parametrize("at", ["victory", "complete", "window"])
@pytest.mark.parametrize("asks", [False, True])
def test_the_banked_run_goes_to_the_window_and_claims_nothing(game, at, asks):
    g = game(at, asks=asks)
    B.dungeon_end()
    assert g.at == "lobby" and not g.claimed
    assert "ToWindow" in g.clicks and "bonus" not in g.moves
    assert not {"ClaimInvert", "GiveUp"} & set(g.clicks)
    assert "pictures" not in g.moves


def test_every_other_run_claims_as_before(game):
    g = game("victory", bank=False)
    B.dungeon_end()
    assert g.at == "lobby" and g.claimed == 1 and g.moves["bonus"]
    assert "ToWindow" not in g.clicks


def test_a_lobby_that_never_shows_leaves_a_picture_and_the_reward(game, monkeypatch, caplog):
    g = game("window")
    monkeypatch.setitem(_SHOWS, "lobby", set())
    with caplog.at_level("WARNING"):
        B.dungeon_end()
    assert g.moves["pictures"] == ["bank"] and not g.claimed
    assert "the lobby was not recognised" in caplog.text


def _enter(g, monkeypatch):
    """dungeon_start against the fake lobby, its long middle cut out."""
    monkeypatch.setattr(B, "_gift_menu_up", lambda: False)
    monkeypatch.setattr(B, "_diag_once", lambda *a, **k: None)
    real = B.chain_actions

    def chain(preset, actions):
        if g.at in ("lobby", "mirror") and actions is not B.TERMIN[len(B.TERMIN) - len(actions):]:
            head = actions[0]
            if getattr(head, "key", "") in ("Drive", "Start"):
                g.press(head.key)
                if g.at not in ("mirror", "dungeon"):
                    raise RuntimeError("Click retry failed")
                g.press("Start")
                return None
        return real(preset, actions)
    monkeypatch.setattr(B, "chain_actions", chain)
    return B.dungeon_start()


@pytest.mark.parametrize("bank", [True, False])
def test_the_next_start_claims_the_banked_reward_and_plays_on(game, monkeypatch, caplog, bank):
    g = game("lobby", bank=bank, banked=True)
    with caplog.at_level("INFO"):
        assert _enter(g, monkeypatch) is True
    assert g.claimed == 1 and g.at == "dungeon" and not g.banked
    assert "claiming it before this run starts" in caplog.text
    assert "RUN DONE" not in caplog.text                 # not a run of this start


def test_a_reward_of_this_run_is_not_taken_for_an_earlier_one(game, monkeypatch):
    game("window")
    monkeypatch.setattr(p, "FROM_LOBBY", True)
    monkeypatch.setattr(p, "RUN_BATTLES_WON", 11)
    assert B._claim_earlier_reward() is False


def test_a_reward_on_screen_at_start_counts_as_the_run_without_the_switch(game):
    g = game("window", bank=False)
    assert B._claim_earlier_reward() is False and not g.clicks


def test_a_reward_that_cannot_be_claimed_is_not_tried_for_ever(game, monkeypatch):
    g = game("window")
    monkeypatch.setattr(B, "TERMIN", [B.Action("GiveUp", ver="nothing")] * 6)
    monkeypatch.setattr(g, "press", lambda key: False)
    assert [B._claim_earlier_reward() for _ in range(4)] == [True, True, False, False]


@pytest.fixture
def params_kept():
    """execute_me writes the whole run state; put it back afterwards."""
    before = {k: v for k, v in vars(p).items() if k.isupper()}
    yield
    for key in [k for k in vars(p) if k.isupper() and k not in before]:
        delattr(p, key)
    for key, value in before.items():
        setattr(p, key, value)


def test_only_the_last_run_is_banked(params_kept, monkeypatch):
    from gui_v2 import run_config as RC
    seen = []
    monkeypatch.setattr(B, "main_loop", lambda: seen.append(p.BANK_RUN) or True)
    for name in ("set_team", "check_enkephalin", "finish_gift_scan",
                 "late_gift_scan", "snapshot_runwide"):
        monkeypatch.setattr(B, name, lambda *a, **k: None)
    monkeypatch.setattr(B.gui, "set_window", lambda: None)
    monkeypatch.setattr(B.envcheck, "run_start_check", lambda: None)
    monkeypatch.setattr(B.tele, "run_result", lambda *a, **k: None)
    monkeypatch.setattr(B.QMetaObject, "invokeMethod", lambda *a, **k: None,
                        raising=False)
    monkeypatch.setattr(p, "TEAM", ["RUPTURE"])
    for on in (True, False):
        settings = RC.build_settings({"behaviour": {"bank_last": on}})
        assert settings["bank_last"] is on
        B.execute_me(3, 0, 0, {0: {"sinners": [1]}}, settings, True, object(), None)
    assert seen == [False, False, True, False, False, False]
    assert RC.build_settings({"behaviour": {}})["bank_last"] is False


def test_the_switch_sits_with_what_happens_at_the_end():
    from gui_v2 import run_summary as RS

    def switched_on(md):
        rows = dict(sum((rows for _cap, rows in RS.md_summary(md)), []))
        return rows["Switched on"]
    md = {"behaviour": {"bank_last": True}, "run_count": 3}
    assert "Bank last run" in switched_on(md)
    assert "Bank last run" not in switched_on({**md, "run_count": 9999})   # no last run


def test_to_window_reads_where_the_window_draws_it(monkeypatch):
    import cv2
    from wbcore.utils import utils as U
    art = cv2.imread(B.PTH["ToWindow"])[..., :3]
    frame = np.full((1080, 1920, 3), (120, 150, 170), np.uint8)
    frame[798:798 + art.shape[0], 872:872 + art.shape[1]] = art

    def shot(region=(0, 0, 1920, 1080), **_k):
        x, y, w, h = region
        return frame[y:y + h, x:x + w].copy()
    monkeypatch.setattr(U, "screenshot", shot)
    assert U.LocateGray.locate(B.PTH["ToWindow"], image=shot(B.REG["ToWindow"]))
    for other in ("ClaimInvert", "GiveUp"):
        assert not U.LocateGray.locate(B.PTH[other], image=shot(B.REG["ToWindow"]))
