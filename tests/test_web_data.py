# SPDX-License-Identifier: GPL-3.0-or-later
"""The finished runs, the figures over them and the log as the page reads
them."""

import time

import pytest

from gui_v2 import stats
from gui_v2 import web_data as D

RUN = {"ts": 1_766_500_000.0, "completed": True, "duration": 1251.4,
       "team": "RUPTURE", "run": "Hard Mao",
       "floors": [{"floor": 1, "pack": "FlatbrokeGamblers", "duration": 212},
                  {"floor": 2, "pack": "HellsChicken", "duration": 320.2}],
       "gifts": [{"name": "clearmirror", "tier": 2}, {"name": "Golden Urn"}]}


def test_a_run():
    run = D.run_to_page(RUN)
    assert (run["name"], run["kw"], run["scripted"], run["ok"]) == (
        "Hard Mao", "Rupture", True, True)
    assert run["sec"] == 1251 and run["dur"] == stats.fmt_duration(1251.4)
    assert [f["p"] for f in run["floors"]] == ["FlatbrokeGamblers", "HellsChicken"]
    assert "gave" not in run


def test_a_gift_goes_by_its_full_name():
    names = [g["n"] for g in D.run_to_page(RUN)["gifts"]]
    assert names[0].startswith("Clear Mirror")
    assert names[1] == "Golden Urn"
    assert D.gift_name("a gift nobody drew") == "a gift nobody drew"


def test_a_run_given_up_on_a_floor_is_not_a_success():
    run = D.run_to_page({**RUN, "forfeited": 3})
    assert run["gave"] == 3 and run["ok"] is False


def test_a_record_with_holes_does_not_stop_the_page():
    run = D.run_to_page({"floors": [None, {}], "gifts": ["x", {}]})
    assert run["name"] == "Mirror Dungeon" and run["sec"] == 0
    assert run["floors"][0]["f"] == 0


def test_newest_first(monkeypatch):
    runs = [{**RUN, "ts": i} for i in range(D.RUNS + 5)]
    monkeypatch.setattr(stats, "load_runs", lambda: list(runs))
    shown = D.newest()
    assert len(shown) == D.RUNS and shown[0]["ts"] == D.RUNS + 4


def test_luxcavation_names_the_whole_week():
    lux = D.lux()
    for now, left, week in lux.values():
        assert len(week) == 7 and left.endswith("m") and now
    assert week and all(" " in day for day in week)


def test_schema_live_never_lacks_what_the_page_draws():
    assert D.schema_live(None) is None
    live = D.schema_live({"run": 1, "of": 0, "s": 0, "team": None, "paused": True})
    assert live["s"] == 1 and live["team"] == [None] * 12
    assert live["doing"] == "Paused"


LINE = "24/12/2026 07:%02d:00 | root | INFO | battle:12 | line %d\n"


def test_lines_and_what_belongs_to_them():
    rows = D.lines(LINE % (1, 1) + "Traceback\n  more\n" + LINE % (2, 2))
    assert rows[0] == ["24/12/2026", "07:01:00", "root", "INFO", "battle:12", "line 1"]
    assert [r[5] for r in rows] == ["line 1", "Traceback", "  more", "line 2"]
    assert rows[1][3] == "INFO"


@pytest.fixture
def log(tmp_path):
    path = tmp_path / "game.log"
    path.write_text("".join(LINE % (i % 60, i) for i in range(3)), encoding="utf-8")
    return path


def test_the_log_is_followed_from_its_end(log):
    tail = D.LogTail(str(log))
    assert [r[5] for r in tail.all()] == ["line 0", "line 1", "line 2"]
    assert tail.new() == (False, [])
    with open(log, "a", encoding="utf-8") as f:
        f.write(LINE % (4, 3) + "24/12/2026 07:05")
    assert [r[5] for r in tail.new()[1]] == ["line 3"]
    # The half line comes once it is whole.
    with open(log, "a", encoding="utf-8") as f:
        f.write(":00 | root | INFO | a:1 | line 4\n")
    assert [r[5] for r in tail.new()[1]] == ["line 4"]


def test_a_log_that_began_anew(log):
    tail = D.LogTail(str(log))
    tail.all()
    log.write_text(LINE % (9, 9), encoding="utf-8")
    anew, rows = tail.new()
    assert anew and [r[5] for r in rows] == ["line 9"]


def test_an_emptied_view_shows_later_lines_only(log):
    tail = D.LogTail(str(log))
    tail.skip()
    assert tail.new() == (False, [])
    with open(log, "a", encoding="utf-8") as f:
        f.write(LINE % (7, 7))
    assert [r[5] for r in tail.new()[1]] == ["line 7"]


def test_no_log_is_no_fault(tmp_path):
    tail = D.LogTail(str(tmp_path / "none.log"))
    assert tail.all() == [] and tail.new() == (False, [])
    tail.skip()


def test_a_long_log_is_cut_to_whole_lines(tmp_path):
    path = tmp_path / "game.log"
    path.write_text("".join(LINE % (i % 60, i) for i in range(9000)), encoding="utf-8")
    began = time.perf_counter()
    rows = D.LogTail(str(path)).all()
    assert len(rows) == D.LOG_LINES and rows[-1][5] == "line 8999"
    assert time.perf_counter() - began < 1
