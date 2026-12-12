# SPDX-License-Identifier: GPL-3.0-or-later
"""Each run's own log: collected from Start to each run's result, kept
compressed with its record, read back from Statistics, dropped with its
record, and for runs recorded before that, taken once from what game.log
still holds."""
import json
import logging
import time
from datetime import datetime

import pytest

from gui_v2 import runlog, stats


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "v2_stats.json"
    monkeypatch.setattr(stats, "_STATS_PATH", str(path))
    return path


@pytest.fixture
def capture():
    log = runlog.RunLog()
    log.setFormatter(logging.Formatter("%(levelname)s | %(message)s"))
    logger = logging.getLogger("runlog_test")
    logger.setLevel(logging.INFO)
    logger.addHandler(log)
    yield log, logger
    logger.removeHandler(log)


def _line(t, text, level="INFO"):
    return "%s | root | %s | f:1 | %s" % (
        time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(t)), level, text)


def _app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_a_run_keeps_its_lines_from_start_to_its_result(capture):
    log, logger = capture
    logger.info("before Start")
    log.begin()
    logger.info("the first run")
    first = log.cut()
    logger.warning("the second run")
    second = log.cut()
    log.end()
    logger.info("after Stop")
    assert first == "INFO | the first run"
    assert second == "WARNING | the second run"
    assert log.cut() == ""


def test_the_run_log_writes_as_game_log_does_and_is_added_once():
    root = logging.getLogger()
    for h in [h for h in root.handlers if isinstance(h, runlog.RunLog)]:
        root.removeHandler(h)
    game_log = logging.NullHandler()
    game_log._workerbee_v2 = True
    game_log.setFormatter(logging.Formatter("%(message)s"))
    root.addHandler(game_log)
    log = None
    try:
        log = runlog.attach()
        assert runlog.attach() is log
        assert log.formatter is game_log.formatter
    finally:
        root.removeHandler(game_log)
        if log is not None:
            root.removeHandler(log)


def test_the_log_is_kept_with_its_record_and_read_back(store):
    stats.record_run(True, 60, team="rupture", log="a line\nanother")
    run = stats.load_runs()[-1]
    assert (store.parent / "run_logs" / run["log"]).is_file()
    assert stats.run_log(run) == "a line\nanother"
    stats.record_run(False, 5)
    assert "log" not in stats.load_runs()[-1]
    assert stats.run_log(stats.load_runs()[-1]) == ""


def test_logs_go_with_their_records(store, monkeypatch):
    monkeypatch.setattr(stats, "_MAX_RUNS", 2)
    for i in range(3):
        stats.record_run(True, i, log="run %d" % i)
    assert [stats.run_log(r) for r in stats.load_runs()] == ["run 1", "run 2"]
    folder = store.parent / "run_logs"
    assert len(list(folder.glob("*.log.gz"))) == 2
    stats.clear()
    assert list(folder.glob("*.log.gz")) == []


def test_earlier_runs_take_what_game_log_still_holds_once(store, tmp_path):
    t0 = time.mktime((2026, 12, 1, 12, 0, 0, 0, 0, -1))
    game = tmp_path / "game.log"
    game.write_text("\n".join([
        _line(t0, "Automation started"),
        _line(t0 + 10, "Iteration 0"),
        _line(t0 + 600, "the first run ends"),
        "  a traceback line with no time",
        _line(t0 + 700, "Iteration 1"),
        _line(t0 + 1200, "the second run ends"),
    ]) + "\n", encoding="utf-8")
    store.write_text(json.dumps({"runs": [
        {"ts": t0 - 86400, "duration": 500, "completed": True},
        {"ts": t0 + 601, "duration": 580, "completed": True},
        {"ts": t0 + 1201, "duration": 480, "completed": False},
    ]}), encoding="utf-8")
    lines = runlog.game_log_lines([str(tmp_path / "game.log.1"), str(game)])
    assert stats.keep_old_logs(lines) == 2
    gone, first, second = stats.load_runs()
    assert "log" not in gone
    words = lambda run: [ln.split(" | ")[-1]
                         for ln in stats.run_log(run).splitlines()]
    assert words(first) == ["Automation started", "Iteration 0",
                            "the first run ends",
                            "  a traceback line with no time"]
    assert words(second) == ["Iteration 1", "the second run ends"]
    assert stats.keep_old_logs(lines) == 0


def test_a_run_with_a_log_offers_it_in_a_window_of_its_own(store):
    _app()
    from PySide6.QtWidgets import QToolButton
    from tests.conftest import destroy
    from gui_v2.stats_page import _HistoryRow
    now = time.time()
    stats.record_run(True, 90, team="rupture", run="HOLLOW", log="\n".join([
        _line(now, "Bought Poise Rock"),
        _line(now, "Fuse menu did not reopen", "WARNING")]))
    stats.record_run(False, 5, team="burn")
    with_log, without = stats.load_runs()
    row, bare = _HistoryRow(with_log), _HistoryRow(without)
    logs = lambda r: [b for b in r.findChildren(QToolButton)
                      if b.text() == "log"]
    assert len(logs(row)) == 1 and logs(bare) == []
    dlg = row._log_dialog()
    assert dlg.lede.text().startswith("HOLLOW (Rupture)  ·  Completed")
    shown = dlg.view.toPlainText()
    assert "Bought Poise Rock" in shown and "Fuse menu did not reopen" in shown
    dlg._show("WARNING")
    shown = dlg.view.toPlainText()
    assert "Bought Poise Rock" not in shown and "Fuse menu did not reopen" in shown
    dlg._show("ERROR")
    assert dlg.view.toPlainText() == "Nothing at this level in this run."
    destroy(dlg, row, bare)


def test_a_log_that_cannot_be_read_says_so():
    _app()
    from tests.conftest import destroy
    from gui_v2.logs_page import RunLogDialog
    dlg = RunLogDialog("Burn  ·  Failed", "")
    assert dlg.view.toPlainText() == "This run's log could not be read."
    assert not dlg.save.isEnabled()
    destroy(dlg)


def test_the_logs_page_and_the_run_window_draw_a_line_alike():
    from gui_v2.logs_page import _lines_html, _parse
    line = _parse(_line(time.time(), "Iteration 3"))
    assert "Iteration 3" in _lines_html([line])
    assert "just now" in _lines_html([line], datetime.now())
    assert "just now" not in _lines_html([line])
