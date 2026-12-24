# SPDX-License-Identifier: GPL-3.0-or-later
"""Event choices: a choice that reads "Win the battle" is passed over on
every path while another is left, the team keyword never pulls the bot
into a fight, and a choice that ends in one leaves its frame behind. The
choices panel is stood in for by the lines the matcher would report."""
import logging
import os

import numpy as np
import pytest

from wbcore import event as E


class _Panel:
    """The matcher over a choices panel: template stem -> boxes (FHD)."""

    def __init__(self, lines):
        self.lines = lines

    def locate_all(self, path, region=None, conf=None, **_kw):
        return list(self.lines.get(os.path.splitext(os.path.basename(path))[0], []))

    def get_conf(self, path, region=None, **_kw):
        return 0.93 if self.lines.get("textWIN") else 0.31


class _NoFavourite:
    def button(self, *_a, **_kw):
        return False


@pytest.fixture
def panel(monkeypatch):
    """Set the panel's lines; clicks are recorded and the first click that
    `takes` accepts makes the choice (every click by default)."""
    clicks = []
    state = {"takes": lambda point: True}

    def show(lines, takes=None):
        monkeypatch.setattr(E, "LocateGray", _Panel(lines))
        if takes is not None:
            state["takes"] = takes
        return clicks

    monkeypatch.setattr(E, "win_click", lambda point, **_kw: clicks.append(tuple(point)))
    monkeypatch.setattr(E, "is_choice_made", lambda: state["takes"](clicks[-1]))
    monkeypatch.setattr(E, "now_click", _NoFavourite())
    monkeypatch.setattr(E, "screenshot", lambda *_a, **_kw: np.zeros((4, 4, 3), np.uint8))
    monkeypatch.setattr(E.p, "TEAM", ["RUPTURE"])
    return show


# Drifting Fox (Line 2): "Pull out the umbrellas." on row 1, "Pet the fox."
# (a check for a Keywordless E.G.O Gift) on row 2, and on row 3 "Take the
# gathered umbrellas." with "Win the battle to earn a Keywordless E.G.O Gift
# and a Rupture E.G.O Gift" under it.
_PET = (1500, 548, 61, 27)
_FIGHT = {"textWIN": [(1050, 712, 151, 38)],
          "textEGO": [(1500, 717, 61, 27), (1250, 740, 61, 27)],
          "rupture_choice": [(1100, 735, 160, 46)]}


def _end(box):
    """A choice is clicked at the right end of the row its line stands in."""
    return (E._CHOICE_END, box[1] + box[3] // 2)


def test_the_drifting_fox_fight_is_passed_over_for_a_rupture_team(panel, caplog):
    clicks = panel({"textEGO": [_PET] + _FIGHT["textEGO"],
                    "textWIN": _FIGHT["textWIN"],
                    "rupture_choice": _FIGHT["rupture_choice"]})
    with caplog.at_level(logging.INFO):
        assert E._choose()
    assert clicks == [_end(_PET)]
    assert "the top E.G.O gift at y 561" in caplog.text
    assert "Win the battle at y 731 (best 0.93)" in caplog.text


def test_a_lone_e_g_o_fight_falls_to_the_first_other_row(panel):
    """The old fallback clicked the middle of the panel when every E.G.O
    line was a fight; now the rows go top down, the fight's last."""
    fight_row_2 = {"textWIN": [(1050, 548, 151, 38)],
                   "textEGO": [(1500, 552, 61, 27)],
                   "rupture_choice": [(1100, 580, 160, 46)]}
    clicks = panel(fight_row_2)
    assert E._choose()
    assert clicks == [(1690, 316)]


def test_the_fight_is_taken_last_when_nothing_else_takes(panel, caplog):
    clicks = panel(_FIGHT, takes=lambda point: point == (E._CHOICE_END, 730))
    with caplog.at_level(logging.INFO):
        assert E._choose()
    assert clicks == [(1690, 316), (1690, 520), (1690, 730)]
    assert "row 3, a battle" in caplog.text
    assert "the battle stands" in caplog.text


def test_every_fight_line_counts_not_only_the_best(panel):
    two = {"textWIN": [(1050, 300, 151, 38), (1050, 712, 151, 38)],
           "textEGO": [(1500, 305, 61, 27), (1500, 717, 61, 27), _PET]}
    clicks = panel(two)
    assert E._choose()
    assert clicks == [_end(_PET)]


def test_a_new_gift_under_a_fight_is_passed_over(panel):
    clicks = panel({"textNew": [(1300, 335, 41, 30), (1300, 540, 41, 30)],
                    "textWIN": [(1050, 330, 151, 38)]})
    assert E._choose()
    assert clicks == [(1690, 555)]


def test_the_team_keyword_still_leads_among_safe_choices(panel):
    clicks = panel({"textEGO": [(1500, 330, 61, 27), _PET],
                    "rupture_choice": [(1100, 552, 160, 46)]})
    assert E._choose()
    assert clicks == [_end(_PET)]


def test_no_choice_taking_reports_failure(panel):
    clicks = panel({}, takes=lambda point: False)
    assert E._choose() is False
    assert clicks == [(1690, 316), (1690, 520), (1690, 730)]


def test_the_rows_split_halfway_between_them():
    assert [E._row(y) for y in (250, 417, 419, 624, 626, 800)] == [0, 0, 1, 1, 2, 2]


def test_a_fight_from_a_choice_leaves_its_frame_once(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(E, "debug_dir", lambda: str(tmp_path))
    monkeypatch.setattr(E, "_choice_frame", np.full((8, 8, 3), 200, np.uint8))
    with caplog.at_level(logging.WARNING):
        E._battle_started()
        E._battle_started()
    dumps = [f for f in os.listdir(tmp_path) if f.startswith("diag_event_battle_")]
    assert len(dumps) == 1
    assert caplog.text.count("the choice led to a battle") == 1
