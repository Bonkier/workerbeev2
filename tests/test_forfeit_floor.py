# SPDX-License-Identifier: GPL-3.0-or-later
"""Forfeit run on this floor: the switch on each floor of Floor Packs/Market,
the way out through the game's settings button (the pack screen first, then
the floor's map), and how such a run is counted, recorded and shown."""
import types

import numpy as np
import pytest

from gui_v2 import run_config as RC
from gui_v2 import run_summary as RS
from gui_v2 import stats
from tests.conftest import destroy
from wbcore import bot as B
from wbcore import forfeit as F
from wbcore import grab as G
from wbcore import move as M
from wbcore import pack as P
from wbcore.utils import params as p
from wbcore.utils import utils as U


# --- the way out -------------------------------------------------------

_SHOWS = {
    "pack": {"PackMenu", "PackChoice"},
    "map": {"MapMenu", "Move"},
    "menu": {"forfeit"},
    "question": {"ConfirmInvert"},
    "leaving": {"connecting"},
    "over": {"defeat"},
}


class _Game:
    """The game's screens. `gear` and `esc` are the ways that open the
    settings window, `lost` the clicks a banner takes before; `leaves` is the
    screen the Confirm leads to."""

    def __init__(self, at, gear=True, esc=True, leaves="leaving", lost=0):
        self.at = self.under = at
        self.gear, self.esc, self.leaves, self.lost = gear, esc, leaves, lost
        self.did, self.pictures = [], 0

    def shows(self, key):
        return key in _SHOWS[self.at]

    def click(self, key):
        if not self.shows(key):
            return False
        self.did.append(key)
        if key in ("PackMenu", "MapMenu"):
            if self.lost:
                self.lost -= 1
            elif self.gear:
                self.at = "menu"
        elif key == "forfeit":
            self.at = "question"
        elif key == "ConfirmInvert":
            self.at = self.leaves
        return True

    def press(self, key):
        self.did.append(key)
        if self.at in ("menu", "question"):
            self.at = self.under
        elif self.esc:
            self.at = "menu"

    def preset(self, click=False, error=False):
        def button(key, region=None, ver=False, **_kw):
            hit = self.click(key) if click else self.shows(key)
            if error and not hit:
                raise U.gui.ImageNotFoundException
            if click and hit and ver and not self.shows(ver):
                raise RuntimeError("Verification failed after 3 retries.")
            return hit
        return types.SimpleNamespace(button=button, params={"click": click})


@pytest.fixture
def game(monkeypatch):
    def make(at, **kw):
        g = _Game(at, **kw)

        def arrive():
            if g.at == "leaving":
                g.at = "over"
        for name, value in (
                ("now", g.preset()), ("loc", g.preset()),
                ("now_click", g.preset(click=True)),
                ("try_click", g.preset(click=True, error=True)),
                ("wait_while_condition", lambda cond, **k: not cond()),
                ("connection", arrive), ("win_moveTo", lambda x, y: None),
                ("gui", types.SimpleNamespace(
                    press=g.press,
                    ImageNotFoundException=U.gui.ImageNotFoundException)),
                ("time", types.SimpleNamespace(sleep=lambda s: None)),
                ("dump_template_diag",
                 lambda *a, **k: setattr(g, "pictures", g.pictures + 1))):
            monkeypatch.setattr(F, name, value)
        monkeypatch.setattr(p, "LVL", 4)
        monkeypatch.setattr(p, "FORFEIT_FLOORS", {4})
        monkeypatch.setattr(p, "FORFEITED", 0)
        monkeypatch.setattr(p, "FORFEIT_MAP_TRIES", 0)
        return g
    return make


def test_the_run_is_given_up_on_the_pack_screen(game):
    g = game("pack")
    assert F.forfeit_due(4) and not F.forfeit_due(3)
    assert F.forfeit_on_pack_screen() is True
    assert g.did == ["PackMenu", "forfeit", "ConfirmInvert"] and g.at == "over"
    assert p.FORFEITED == 4 and p.FORFEIT_MAP_TRIES == 0 and not g.pictures
    assert not F.forfeit_due(4)                  # once in a run


def test_escape_opens_the_window_when_the_button_does_not(game):
    g = game("pack", gear=False)
    assert F.forfeit_on_pack_screen() is True
    assert g.did == ["PackMenu"] * 3 + ["esc", "forfeit", "ConfirmInvert"]


def test_a_click_that_a_banner_took_is_made_again(game):
    g = game("pack", esc=False, lost=1)
    assert F.forfeit_on_pack_screen() is True
    assert g.did == ["PackMenu"] * 2 + ["forfeit", "ConfirmInvert"] and not g.pictures


def test_the_floors_map_is_next_when_the_pack_screen_has_no_way_out(game):
    g = game("pack", gear=False, esc=False)
    assert F.forfeit_on_pack_screen() is False and g.pictures == 1
    assert not p.FORFEITED and p.FORFEIT_MAP_TRIES == F._MAP_TRIES
    g.at = g.under = "map"
    g.gear = True
    assert F.forfeit_on_map() is True
    assert g.did[-3:] == ["MapMenu", "forfeit", "ConfirmInvert"] and p.FORFEITED == 4


def test_a_map_with_no_way_out_is_played_on_and_says_so(game, caplog):
    g = game("map", gear=False, esc=False)
    p.FORFEIT_MAP_TRIES = F._MAP_TRIES
    with caplog.at_level("ERROR"):
        assert [F.forfeit_on_map() for _ in range(3)] == [False] * 3
    assert "could not be forfeited on floor 4" in caplog.text
    did = list(g.did)
    assert F.forfeit_on_map() is False and g.did == did      # left alone from here on


def test_a_confirm_that_does_not_take_closes_the_windows_again(game):
    g = game("map", leaves="question")
    p.FORFEIT_MAP_TRIES = 2
    assert F.forfeit_on_map() is False
    assert g.at == "map" and not p.FORFEITED and p.FORFEIT_MAP_TRIES == 1


def test_a_connection_too_short_to_be_seen_still_counts(game):
    g = game("pack", leaves="over")
    assert F.forfeit_on_pack_screen() is True
    assert p.FORFEITED == 4 and not g.pictures


def test_the_map_step_forfeits_before_it_moves(monkeypatch):
    monkeypatch.setattr(M, "enter", lambda *a, **k: False)
    monkeypatch.setattr(M, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "Move"))
    monkeypatch.setattr(M, "time", types.SimpleNamespace(sleep=lambda s: None, time=lambda: 0.0))
    monkeypatch.setattr(M, "forfeit_on_map", lambda: True)
    monkeypatch.setattr(p, "HARD", False)
    monkeypatch.setattr(p, "MOVE_ANIMATION", False)
    assert M.move() is True                      # and no arrow was looked for


def test_the_settings_buttons_are_told_apart():
    """The button is bigger on the pack screen than on every other one."""
    import cv2
    for name, other, at in (("PackMenu", "MapMenu", (1785, 41)),
                            ("MapMenu", "PackMenu", (1826, 48))):
        art = cv2.imread(U.PTH[name])
        frame = np.full((1080, 1920, 3), (12, 10, 14), np.uint8)
        frame[at[1]:at[1] + art.shape[0], at[0]:at[0] + art.shape[1]] = art

        def crop(key):
            x, y, w, h = U.REG[key]
            return frame[y:y + h, x:x + w].copy()
        assert U.LocateGray.locate(U.PTH[name], image=crop(name))
        assert not U.LocateGray.locate(U.PTH[other], image=crop(other))


# --- the pack step -----------------------------------------------------

@pytest.fixture
def floor(monkeypatch):
    """pack() on floor 4's screen, with its parts stood in for."""
    log = []

    class Ops:
        def find(self, name, region=None, **kw):
            hit = types.SimpleNamespace(center=(100, 500), box=(60, 470, 80, 60))
            return hit if name in ("PackChoice", "PackPull") else None

        def move_to(self, *a, **k):
            pass

        def drag_to(self, *a, **k):
            log.append("pull")

    for name, value in (
            ("ops", Ops()),
            ("time", types.SimpleNamespace(sleep=lambda s: None, time=lambda: 0.0)),
            ("_read_floor_number", lambda prev: 4),
            ("_cards_in_or_still", lambda *a, **k: None),
            ("_in_slots", lambda count: True),
            ("_maybe_switch_difficulty", lambda level: None),
            ("_set_difficulty", lambda want_hard: False),
            ("_wait_cards_still", lambda *a, **k: True),
            ("_configured_search_candidates", lambda level: [("ps_Line 2", "Line2")]),
            ("_configured_pack_search", lambda level: log.append("search") or True),
            ("_refresh_cards", lambda regions: log.append("refresh") or True),
            ("_evaluate_packs", lambda level, regions, skip, skips, **k:
             1 if skip == skips else None),
            ("_pick_after_search", lambda *a: 2),
            ("wait_while_condition", lambda *a, **k: True),
            ("dump_template_diag", lambda *a, **k: None),
            ("forfeit_on_pack_screen", lambda: log.append("forfeit") or True)):
        monkeypatch.setattr(P, name, value)
    for name, value in (("PACK_STUCK", {"level": None, "fails": 0}), ("LVL", 3),
                        ("HARD", False), ("BUFF", [0, 0, 1, 0]),
                        ("PACK_REFRESHES", 7), ("PACK_SEARCH", True),
                        ("FORFEIT_FLOORS", {4}), ("FORFEITED", 0),
                        ("FORFEIT_MAP_TRIES", 0), ("RUN_FLOORS_ENTERED", 3)):
        monkeypatch.setattr(p, name, value)
    return log


def test_a_forfeited_floor_costs_no_refresh_and_no_search(floor):
    assert P.pack() is True
    assert floor == ["forfeit"] and p.RUN_FLOORS_ENTERED == 3   # it was never entered


def test_a_floor_that_is_not_set_is_played(floor):
    p.FORFEIT_FLOORS = {5}
    assert P.pack() is True
    assert "forfeit" not in floor and floor[0] == "refresh" and "pull" in floor


def test_a_floor_entered_to_be_given_up_takes_the_pack_at_hand(floor, monkeypatch):
    def not_here():
        p.FORFEIT_MAP_TRIES = 3
        return False
    monkeypatch.setattr(P, "forfeit_on_pack_screen", not_here)
    assert P.pack() is True
    assert floor == ["pull"] and p.FORFEIT_MAP_TRIES == 3


@pytest.mark.parametrize("read", [-1, 5])
def test_a_floor_number_only_counted_never_forfeits(floor, monkeypatch, read):
    """The first reading may be a guess (one more than the last floor)."""
    monkeypatch.setattr(P, "_read_floor_number", lambda prev: 4 if prev == 3 else read)
    assert P.pack() is True
    assert "forfeit" not in floor and "pull" in floor


def test_the_unread_floor_number_is_no_floor(monkeypatch):
    monkeypatch.setattr(P, "ops", types.SimpleNamespace(find_all=lambda *a, **k: []))
    monkeypatch.setattr(p, "EXTREME", False)
    assert P._read_floor_number(3) == 4          # the count's guess
    assert P._read_floor_number(-1) == -1


# --- how the run counts ------------------------------------------------

def test_a_forfeited_run_is_done_and_no_battle_was_lost(monkeypatch):
    ended = []
    monkeypatch.setattr(B, "dungeon_start", lambda: None)
    monkeypatch.setattr(B, "dungeon_fail", lambda: ended.append("reward"))
    monkeypatch.setattr(B, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "defeat"))
    monkeypatch.setattr(B.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    for name, value in (("HARD", False), ("LVL", 1), ("MOVE_ANIMATION", False),
                        ("STUCK_FORFEIT", False), ("RUN_BATTLES_LOST", 0),
                        ("FORFEITED", 4)):
        monkeypatch.setattr(p, name, value)
    assert B.main_loop() is True
    assert ended == ["reward"] and p.RUN_BATTLES_LOST == 0
    p.FORFEITED = 0
    assert B.main_loop() is False and p.RUN_BATTLES_LOST == 1


@pytest.fixture
def params_kept():
    """execute_me writes the whole run state; put it back afterwards."""
    before = dict(vars(p))
    yield
    for name in [n for n in vars(p) if n not in before]:
        delattr(p, name)
    for name, value in before.items():
        setattr(p, name, value)


def test_every_run_is_given_up_once_and_not_retried(params_kept, monkeypatch):
    results = []

    def run():
        assert p.FORFEITED == 0 and p.FORFEIT_FLOORS == {2, 4}
        p.FORFEITED = 2
        return True
    monkeypatch.setattr(B, "main_loop", run)
    for name in ("set_team", "check_enkephalin", "finish_gift_scan",
                 "late_gift_scan", "snapshot_runwide"):
        monkeypatch.setattr(B, name, lambda *a, **k: None)
    monkeypatch.setattr(B.gui, "set_window", lambda: None)
    monkeypatch.setattr(B.envcheck, "run_start_check", lambda: None)
    monkeypatch.setattr(B.tele, "run_result",
                        lambda completed, **k: results.append((completed, k["forfeited"])))
    monkeypatch.setattr(B.QMetaObject, "invokeMethod", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(p, "TEAM", ["RUPTURE"])
    settings = RC.build_settings({"forfeit_floors": [4, 2]})
    B.execute_me(2, 0, 0, {0: {"sinners": [1]}}, settings, True, object(), None)
    assert results == [(True, 2), (True, 2)]


@pytest.mark.parametrize("first_hard, begins", [(4, False), (1, True)])
def test_every_attempt_begins_with_the_difficulty_of_floor_1(params_kept, monkeypatch, first_hard, begins):
    began = []

    def run():
        p.HARD = True                                     # it turned Hard on the way
        return len(began) != 1                            # and the first one was lost
    monkeypatch.setattr(B, "main_loop", run)
    monkeypatch.setattr(B, "set_team", lambda *a: began.append(p.HARD))
    for name in ("check_enkephalin", "finish_gift_scan", "late_gift_scan", "snapshot_runwide"):
        monkeypatch.setattr(B, name, lambda *a, **k: None)
    monkeypatch.setattr(B.gui, "set_window", lambda: None)
    monkeypatch.setattr(B.envcheck, "run_start_check", lambda: None)
    monkeypatch.setattr(B.tele, "run_result", lambda *a, **k: None)
    monkeypatch.setattr(B.QMetaObject, "invokeMethod", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(p, "TEAM", ["RUPTURE"])
    settings = dict(RC.build_settings({}), hard_from_floor=first_hard)
    B.execute_me(2, 0, 0, {0: {"sinners": [1]}}, settings, True, object(), None)
    assert began == [begins] * 3


# --- the switch --------------------------------------------------------

@pytest.fixture
def page(monkeypatch):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    import gui_v2.mirror_dungeon_page as MD
    monkeypatch.setattr(MD, "save_section", lambda *a, **k: None)
    pg = MD.MirrorDungeonPage()
    yield pg
    destroy(pg)


def test_each_floor_has_its_own_switch_and_it_is_saved(page, monkeypatch):
    import gui_v2.mirror_dungeon_page as MD
    assert sorted(page._forfeit_rows) == [1, 2, 3, 4, 5]
    assert page.state()["forfeit_floors"] == []
    saved = []
    monkeypatch.setattr(MD, "save_section", lambda name, state: saved.append(state))
    page._forfeit_rows[4].setChecked(True)
    assert saved[-1]["forfeit_floors"] == [4]
    page._forfeit_rows[2].setChecked(True)
    state = page.state()
    assert state["forfeit_floors"] == [2, 4]
    # It comes back from a save, junk dropped, and is off when a save has none.
    monkeypatch.setattr(MD, "load_section",
                        lambda name: dict(state, forfeit_floors=["3", 9, True, "x"])
                        if name == "mirror" else {})
    page._restore_md_state()
    assert page.state()["forfeit_floors"] == [3]
    del state["forfeit_floors"]
    monkeypatch.setattr(MD, "load_section",
                        lambda name: state if name == "mirror" else {})
    page._restore_md_state()
    assert page.state()["forfeit_floors"] == []


def test_a_preset_with_a_forfeit_is_a_config_of_its_own(page):
    from gui_v2 import presets
    state = dict(page._defaults)
    for name, value in presets.get("saikai")["mirror"].items():
        value = value() if callable(value) else value
        if name == "packs":
            value = page._floor_packs.offered(value)
        state[name] = {**(state.get(name) or {}), **value} if isinstance(value, dict) else value
    assert page._preset_matches("saikai", state)
    assert not page._preset_matches("saikai", dict(state, forfeit_floors=[4]))


@pytest.mark.parametrize("label", ["", RC.SAIKAI_LABEL, RC.HOLLOW_LABEL, RC.MAO_LABEL])
def test_the_floors_reach_every_kind_of_run(label):
    md = {"custom_run": bool(label), "custom_strategy": label, "forfeit_floors": [5, "3", 0],
          "teams": [{"name": "T", "affinities": ["Rupture"]}]}
    build = RC.build_md_run(md, {0: ["Faust"]}, {})
    assert build[2]["forfeit_floors"] == [3, 5]


def test_the_start_summary_says_where_the_run_ends():
    def line(md):
        return dict(sum((rows for _cap, rows in RS.md_summary(md)), [])).get("Give up on")
    assert line({}) is None and line({"forfeit_floors": []}) is None
    assert line({"forfeit_floors": [5, 4]}) == "Floor 4, without its rewards"
    assert line({"forfeit_floors": [4], "behaviour": {"claim_on_defeat": True}}) == \
        "Floor 4, with its rewards"


# --- the record --------------------------------------------------------

def test_the_record_says_where_the_run_was_given_up(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QLabel
    QApplication.instance() or QApplication([])
    from gui_v2.stats_page import _HistoryRow
    monkeypatch.setattr(stats, "_STATS_PATH", str(tmp_path / "v2_stats.json"))
    floors = [{"floor": f, "pack": "Line2", "duration": 200} for f in (1, 2, 3)]
    stats.record_run(True, 700, team="rupture", floors=floors, forfeited=4)
    stats.record_run(True, 900, team="rupture", floors=floors)
    stats.record_run(False, 300, team="rupture", floors=floors)
    runs = stats.load_runs()
    assert [stats.result_text(r) for r in runs] == ["Forfeited on floor 4", "Completed", "Failed"]
    assert "forfeited" not in runs[1]
    agg = stats.aggregate()
    assert (agg["completed"], agg["failed"], agg["mirrors_cleared"]) == (2, 1, 1)
    row = _HistoryRow(runs[0])
    assert any("Forfeited on floor 4" in lbl.text() for lbl in row.findChildren(QLabel))
    assert row.lamp.ok and not row.strip.lost    # nothing in it was lost
    destroy(row)


def test_discord_and_the_stats_hear_of_the_forfeit(monkeypatch):
    from gui_v2.run_coordinator import RunCoordinator
    sent, kept = [], []
    monkeypatch.setattr(stats, "record_run", lambda **k: kept.append(k["forfeited"]))
    who = types.SimpleNamespace(
        _cur_gifts=[], _run_label="", _runlog=types.SimpleNamespace(cut=lambda: ""),
        _finalize_floors=lambda: [], _refresh_stats=lambda: None,
        _discord_notify=lambda title, desc, colour: sent.append(title))
    for forfeited, completed in ((4, True), (0, True), (0, False)):
        RunCoordinator._on_tele_for_stats(who, {
            "kind": "run_result", "completed": completed, "duration": 700,
            "team": "RUPTURE", "mode": "mirror", "forfeited": forfeited})
    assert sent == ["Run forfeited on floor 4", "Run completed", "Run failed"]
    assert kept == [4, 0, 0]


# --- the gift screen's near miss ---------------------------------------

def test_only_a_near_miss_that_lasts_takes_a_picture(monkeypatch):
    now, conf, shots = [1000.0], [0.85], []
    monkeypatch.setattr(U.time, "time", lambda: now[0])
    monkeypatch.setattr(G, "LocateGray", types.SimpleNamespace(
        get_conf=lambda *a, **k: conf[0]))
    monkeypatch.setattr(G, "dump_template_diag", lambda *a, **k: shots.append(now[0]))
    monkeypatch.setattr(G, "_LAST_EGOBIN_DIAG", 0.0)
    monkeypatch.setattr(G, "_EGOBIN_NEAR", [0.0, 0.0])

    def look(seconds, value):
        end = now[0] + seconds
        while now[0] < end:
            conf[0] = value
            G._maybe_diag_egobin()
            now[0] += 0.3
    look(0.9, 0.85)                              # the screen fading in
    now[0] += 200                                # it was read, picked and left
    look(0.9, 0.85)                              # the next floor's
    look(0.6, 0.55)
    look(1.2, 0.85)
    assert not shots
    look(3.0, 0.85)
    assert len(shots) == 1                       # and at most one every 20 seconds
