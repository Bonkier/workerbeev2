# SPDX-License-Identifier: GPL-3.0-or-later
"""Schema mode beside the game: its options, the start summary, the page's
model, and the record of finished runs."""
import gzip
import json
import os
from datetime import datetime, timezone

import pytest
from PySide6.QtWidgets import QApplication

from gui_v2 import run_summary, schema_stats, settings
from gui_v2.schema_model import SchemaModel
from wbcore.schema import options as O

_app = QApplication.instance() or QApplication([])

WON = {"ok": True, "s": 5, "fights": 28, "sec": 4140.4, "exp": 363, "power": 1911,
       "level": 71, "lost": 0, "path": ["ffffffrb", "fqferfb", "etfefrb", "ffeffrb", "fefftrb"]}
LOST = {"ok": False, "s": 4, "fights": 21, "sec": 3011, "exp": 180, "power": 1203,
        "level": 60, "lost": 1, "path": ["fffffrb", "fferfffb", "feteffrfb", "ffffte-"]}


# --- options -----------------------------------------------------------

def test_a_fresh_install_has_the_options_of_the_tab():
    assert O.clean(None) == O.clean({}) == {
        "runs": 1, "loop": False, "week": True, "until": "", "upto": 5,
        "retries": 2, "route": "Normal"}


@pytest.mark.parametrize("key, value, kept", [
    ("runs", 0, 1), ("runs", "7", 7), ("runs", 5000, 99), ("runs", "many", 1),
    ("upto", 0, 1), ("upto", 9, 5), ("upto", None, 5),
    ("retries", -1, 0), ("retries", 3, 2), ("retries", "x", 2),
    ("until", "1:5", "01:05"), ("until", "24:00", ""), ("until", "late", ""),
    ("until", None, ""), ("until", 5, ""), ("until", "23:59", "23:59"),
    ("route", "bold", "Bold"), ("route", "Reckless", "Normal"), ("route", None, "Normal"),
    ("loop", 1, True), ("week", 0, False),
])
def test_a_value_out_of_its_range_is_brought_back(key, value, kept):
    assert O.clean({key: value})[key] == kept


def test_a_time_of_day_counts_for_four_hours():
    at = lambda h, m=0: datetime(2026, 12, 24, h, m)
    assert not O.late("", at(3))
    assert not O.late("01:00", at(22))          # started in the evening
    assert not O.late("01:00", at(0, 59))
    assert O.late("01:00", at(1)) and O.late("01:00", at(4, 59))
    assert not O.late("01:00", at(5, 1))
    assert O.late("23:30", at(0, 10))


def test_the_routes_move_the_bar_for_a_harder_fight():
    assert set(O.ROUTES) == {"Careful", "Normal", "Bold"}
    assert O.ROUTES["Careful"] < O.ROUTES["Normal"] == 1.0 < O.ROUTES["Bold"]


# --- the start summary -------------------------------------------------

def _rows(summary):
    return {k: v for _cap, rows in summary["sections"] for k, v in rows}


def test_the_start_summary_says_what_is_about_to_happen():
    s = run_summary.schema_start({}, {"mouse_speed": 170, "macro_profile": "Fast"})
    assert s["kind"] == "schema" and s["title"] == "Schemacraft (Beta)"
    assert s["gifts"] == [] and [cap for cap, _ in s["sections"]] == ["RUN", "LIMITS", "INPUT"]
    assert _rows(s) == {
        "Runs": "1", "Plays up to": "The end", "Retries": "2 of 2", "Route": "Normal",
        "Weekly limit": "No new run once it's full", "No new run after": "Not set",
        "Mouse": "170% speed, Fast profile"}


def test_the_start_summary_of_other_options():
    s = run_summary.schema_start({"loop": True, "runs": 4, "upto": 3, "retries": 0,
                                  "route": "Bold", "week": False, "until": "01:30"})
    assert _rows(s) == {
        "Runs": "Loop forever", "Plays up to": "Schema 3, then the run is given up",
        "Retries": "None, a lost fight ends the run", "Route": "Bold",
        "Weekly limit": "Keeps playing past it", "No new run after": "01:30"}


# --- the page's model --------------------------------------------------

@pytest.fixture
def model():
    m = SchemaModel()
    m.heard = []
    m.changed.connect(lambda: m.heard.append(1))
    return m


def test_the_model_reads_without_writing_and_saves_what_is_set(model):
    assert model.state()["runs"] == 1
    model._restore_state()
    model.record()
    assert not os.path.exists(settings._CONFIG_PATH)
    assert os.listdir(settings._CONFIG_DIR) == []
    model.heard.clear()

    assert model.set_state({"runs": 3, "route": "careful", "colour": "red"})["runs"] == 3
    assert model.heard == [1]
    assert settings.load_section("schema") == {
        "runs": 3, "loop": False, "week": True, "until": "", "upto": 5,
        "retries": 2, "route": "Careful"}
    model.set_state({"runs": 3})                 # nothing new: nothing written
    assert model.heard == [1]
    assert SchemaModel().state()["route"] == "Careful"


def test_the_model_follows_a_run(model, monkeypatch):
    now = [100.0]
    monkeypatch.setattr("gui_v2.schema_model.time.monotonic", lambda: now[0])
    assert model.live() is None
    model.expect(3, False)
    model.set_running(True)
    live = model.live()
    assert live["run"] == 1 and live["of"] == 3 and live["doing"] == "Starting"
    assert live["s"] is None and live["path"] == [] and live["team"] is None

    model.on_event({"kind": "run", "i": 2, "total": 3})
    team = [[2, "f"], None, [4, "b"]] + [None] * 9
    model.on_event({"kind": "schema", "s": 3, "of": 5, "fights": 14, "lost": 1,
                    "power": 994, "need": 595, "level": 55, "rolls": "3+1", "retries": 1,
                    "sec": 1800, "doing": "Boss fight", "team": team,
                    "path": ["ffffrb", "fff-frb", "fe"]})
    live = model.live()
    assert (live["run"], live["of"], live["s"], live["fights"], live["lost"]) == (2, 3, 3, 14, 1)
    assert (live["power"], live["need"], live["level"], live["retries"]) == (994, 595, 55, 1)
    assert live["rolls"] == 4 and live["dice"] == "3+1"
    assert live["doing"] == "Boss fight" and live["team"] == team
    assert live["path"] == ["ffffrb", "fff-frb", "fe"]

    now[0] += 30
    assert model.live()["sec"] == 1830           # the clock runs on between events
    model.on_event({"kind": "phase", "name": "Paused"})
    now[0] += 500
    assert model.live()["paused"] and model.live()["sec"] == 1830
    model.on_event({"kind": "phase", "name": "Fighting"})
    now[0] += 5
    assert model.live()["sec"] == 1835 and not model.live()["paused"]
    # what an event does not carry stays out: the next one has all of it
    model.on_event({"kind": "schema", "s": 3, "of": 5, "sec": 1840})
    assert model.live()["doing"] == "Boss fight"

    model.set_running(False)
    assert model.live() is None


def test_the_model_shows_nothing_of_another_modes_run(model):
    model.set_running(True)                      # a Mirror Dungeon run
    model.on_event({"kind": "run", "i": 1, "total": 5})
    model.on_event({"kind": "phase", "name": "Fighting"})
    assert model.live() is None and model.running


def test_an_endless_start_counts_its_runs_without_an_end(model):
    model.expect(1, True)
    model.set_running(True)
    model.on_event({"kind": "run", "i": 4, "total": 9999})
    assert model.live()["run"] == 4 and model.live()["of"] == 0


def test_the_countdown_reaches_the_page(model):
    model.set_arming(10)
    assert model.arming == 10 and model.heard
    model.set_arming(0)
    assert model.arming == 0


# --- the record --------------------------------------------------------

def test_a_finished_run_is_kept_with_its_way_and_its_log():
    first = schema_stats.add_run(LOST, "10:00 one\n10:01 two\n")
    second = schema_stats.add_run(WON)
    runs = schema_stats.record()["runs"]
    assert [r["ok"] for r in runs] == [True, False]          # newest first
    newest, older = runs
    assert {k: newest[k] for k in ("s", "fights", "sec", "exp", "power", "level", "lost")} == {
        "s": 5, "fights": 28, "sec": 4140, "exp": 363, "power": 1911, "level": 71, "lost": 0}
    assert newest["path"] == WON["path"] and older["path"] == LOST["path"]
    assert newest["at"] >= older["at"]
    assert schema_stats.run_log(older) == "10:00 one\n10:01 two\n"
    assert "log" not in newest and schema_stats.run_log(newest) == ""
    assert first["log"] and "log" not in second


def test_a_way_holds_only_its_letters():
    assert schema_stats.route(["ff<b>rb", 7, None, "q-t", "e", "f"]) == ["ffbrb", "", "", "q-t", "e"]
    assert schema_stats.route("ffrb") == [] and schema_stats.route(None) == []


def test_how_a_run_ended_in_words():
    text = schema_stats.result_text
    assert text({"ok": True, "s": 5}) == "won"
    assert text({"ok": True, "s": 4, "upto": 3}) == "played up to Schema 3, as set"
    assert text({"ok": False, "s": 4}) == "lost in Schema 4"
    assert text({"ok": False, "s": 2, "given_up": True}) == "given up in Schema 2"
    assert text({"ok": False, "s": 3, "reset": True}) == "ended by the weekly reset in Schema 3"


def test_reading_the_record_never_writes():
    schema_stats.record()
    schema_stats.run_log({"log": "gone.log.gz"})
    assert os.listdir(settings._CONFIG_DIR) == []


def test_a_broken_record_starts_empty_and_can_be_written_again():
    path = os.path.join(settings._CONFIG_DIR, "schema_runs.json")
    for text in ("{", "[]", '{"runs": 5, "pass": []}'):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        assert schema_stats.record()["runs"] == []
    schema_stats.add_run(WON)
    assert len(schema_stats.record()["runs"]) == 1


def test_the_week_starts_again_after_its_reset(monkeypatch):
    utc = lambda *a: datetime(*a, tzinfo=timezone.utc).timestamp()
    before, after = utc(2026, 12, 23, 20, 59), utc(2026, 12, 23, 21, 1)
    assert schema_stats.last_reset(before) == utc(2026, 12, 16, 21)
    assert schema_stats.last_reset(after) == utc(2026, 12, 23, 21)

    monkeypatch.setattr(schema_stats.time, "time", lambda: before)
    seen = {"lv": 10, "have": 95, "need": 100, "week": 1000, "of": 1000}
    assert schema_stats.add_pass(seen) and not schema_stats.add_pass(seen)
    full = schema_stats.record(before)
    assert full["pass"] == {"lv": 10, "have": 95, "need": 100}
    assert full["week"]["have"] == 1000 and full["week"]["of"] == 1000
    assert schema_stats.record(after)["week"]["have"] == 0
    assert schema_stats.record(after)["pass"]["lv"] == 10
    assert schema_stats.record()["week"]["reset"].split()[0] in ("Wednesday", "Thursday")

    monkeypatch.setattr(schema_stats.time, "time", lambda: after)
    assert schema_stats.add_pass(seen)           # the same numbers, but of a new week
    assert schema_stats.record(after)["week"]["have"] == 1000


def test_a_pass_nobody_has_seen_yet_is_unknown_and_not_zero():
    r = schema_stats.record()
    assert r["pass"] == {"lv": None, "have": None, "need": None}
    assert r["week"]["have"] is None and r["week"]["of"] == 1000
    assert not schema_stats.add_pass({"kind": "schema_pass"})


def test_an_unreadable_exp_is_no_zero():
    assert schema_stats.add_run({**WON, "exp": None})["exp"] is None
    assert schema_stats.add_run({**WON, "exp": 0})["exp"] == 0


def test_clearing_forgets_the_runs_and_their_logs_but_not_the_pass():
    schema_stats.add_pass({"lv": 11, "have": 1, "need": 100, "week": 5, "of": 1000})
    schema_stats.add_run(WON, "a line\n")
    folder = os.path.join(settings._CONFIG_DIR, "schema_logs")
    name, = os.listdir(folder)
    with gzip.open(os.path.join(folder, name), "rt", encoding="utf-8") as f:
        assert f.read() == "a line\n"
    schema_stats.clear()
    assert schema_stats.record()["runs"] == [] and os.listdir(folder) == []
    assert schema_stats.record()["pass"]["lv"] == 11


def test_the_oldest_runs_go_when_there_are_too_many(monkeypatch):
    monkeypatch.setattr(schema_stats, "_MAX_RUNS", 3)
    for n in range(5):
        schema_stats.add_run({**WON, "fights": n}, f"run {n}\n")
    runs = schema_stats.record()["runs"]
    assert [r["fights"] for r in runs] == [4, 3, 2]
    assert [schema_stats.run_log(r) for r in runs] == ["run 4\n", "run 3\n", "run 2\n"]
    assert len(os.listdir(os.path.join(settings._CONFIG_DIR, "schema_logs"))) == 3


def test_the_record_is_plain_json_beside_the_settings():
    schema_stats.add_run(WON)
    with open(os.path.join(settings._CONFIG_DIR, "schema_runs.json"), encoding="utf-8") as f:
        data = json.load(f)
    assert set(data) == {"runs", "pass"} and data["runs"][0]["path"] == WON["path"]
