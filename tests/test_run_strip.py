# SPDX-License-Identifier: GPL-3.0-or-later
"""A run drawn as its floors. Every run row carries a bar with one block per
floor, as long as the floor took, on the scale its list shares, red where a
lost run ended. The Stats history reaches every run a page at a time, and a
row builds its packs and gifts only once it is opened."""
import time

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from tests.conftest import destroy
from gui_v2 import dashboard_page, stats, stats_page, themes
from gui_v2.stats_page import (
    StatsPage, _HistoryRow, _RunStrip, _mark_tone, run_scale,
)
from gui_v2.theme import Colors
from gui_v2.widgets import humanize_pack


@pytest.fixture(autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def _run(times, completed=True, ts=None, pack="FlatbrokeGamblers"):
    return {"ts": time.time() - 3600 if ts is None else ts,
            "completed": completed, "duration": sum(times) + 40,
            "team": "RUPTURE", "run": "",
            "floors": [{"floor": i + 1, "pack": pack, "duration": t}
                       for i, t in enumerate(times)],
            "gifts": [{"name": "Hellterfly's Dream", "level": 1}]}


def _end(strip):
    x, w = strip.spans()[-1]
    return x + w


def test_each_block_is_as_long_as_its_floor_took():
    strip = _RunStrip(_run([100, 200, 300, 100, 300]), scale=1000)
    spans = strip.spans()
    assert [w for _x, w in spans] == [19, 39, 57, 19, 58]
    assert spans[0][0] == 0 and _end(strip) == _RunStrip.WIDTH
    assert [b[0] - (a[0] + a[1]) for a, b in zip(spans, spans[1:])] == [2, 2, 2, 2]
    destroy(strip)


def test_a_list_shares_one_scale():
    runs = [_run([200] * 5), _run([100] * 5)]
    assert run_scale(runs) == 1000
    long, short = (_RunStrip(r, run_scale(runs)) for r in runs)
    assert _end(long) == _RunStrip.WIDTH
    # Half the time is half the length, the four gaps aside.
    assert _end(short) == (_RunStrip.WIDTH - 8) // 2 + 8
    destroy(long, short)


def test_a_lost_run_ends_in_red_where_it_ended():
    lost = _RunStrip(_run([300, 250, 280, 49], completed=False), scale=1500)
    won = _RunStrip(_run([300, 250, 280, 200, 260]), scale=1500)
    red = Colors.ERROR.lower()
    assert lost.colour(3).name() == red
    assert lost.colour(0).name() == _mark_tone().lower()
    assert all(won.colour(i).name() != red for i in range(5))
    assert lost.floor_text(3).startswith("Floor 4")
    assert "The run ended here." in lost.floor_text(3)
    assert "ended here" not in won.floor_text(4)
    destroy(lost, won)


def test_pointing_at_a_block_names_the_floor_pack_and_time():
    strip = _RunStrip(_run([100, 200, 300], pack="HellsChicken"), scale=600)
    x, w = strip.spans()[1]
    assert strip.index_at(x + w / 2) == 1
    assert strip.index_at(_RunStrip.WIDTH - 1) == -1       # past the run's end
    text = strip.floor_text(1)
    assert text.startswith("Floor 2") and "3m 20s" in text
    assert humanize_pack("HellsChicken") in text
    destroy(strip)


def test_a_restart_from_an_older_build_is_drawn_dim():
    run = _run([100, 200])
    run["floors"].insert(1, {"floor": 0, "pack": "Restart", "duration": 50})
    strip = _RunStrip(run, scale=350)
    assert len(strip.spans()) == 3
    assert strip.colour(1).name() == Colors.TEXT_DISABLED.lower()
    assert strip.floor_text(1).startswith("Restarted")
    destroy(strip)


def test_the_bars_are_quieter_than_the_captions_but_still_read():
    tone = _mark_tone()
    assert themes.contrast(tone, Colors.BG_OVERLAY) >= 3.0
    assert (themes.contrast(tone, Colors.BG_OVERLAY)
            < themes.contrast(Colors.TEXT_TERTIARY, Colors.BG_OVERLAY))


def test_rows_line_their_bars_up_whatever_their_numbers():
    host = QWidget()
    col = QVBoxLayout(host)
    now = time.time()
    runs = [_run([60] * 5, ts=now - 30), _run([700] * 5, ts=now - 86400 * 120),
            {"ts": now - 7200, "completed": False, "duration": 5, "team": "burn"}]
    rows = [_HistoryRow(r, host, scale=run_scale(runs)) for r in runs]
    for row in rows:
        col.addWidget(row)
    host.resize(900, 200)
    host.show()
    QApplication.processEvents()
    assert len({row.strip.mapTo(host, QPoint(0, 0)).x() for row in rows}) == 1
    assert rows[2].strip.spans() == []      # no floors recorded: an empty column
    destroy(host)


def test_a_rows_packs_and_gifts_are_built_when_it_is_opened():
    row = _HistoryRow(_run([100, 200, 300, 100, 300]), scale=1000)
    assert row._details is None
    row._toggle.setChecked(True)
    assert row._details is not None and row._details.isVisibleTo(row)
    assert len(row._details.findChildren(stats_page._FloorCell)) == 5
    row._toggle.setChecked(False)
    assert not row._details.isVisibleTo(row)
    destroy(row)


@pytest.fixture
def stats_with(monkeypatch):
    pages = []

    def make(n):
        now = time.time()
        # The oldest run is the longest one.
        runs = [_run([400] * 5 if i == 0 else [200] * 5, ts=now - 600 * (n - i))
                for i in range(n)]
        monkeypatch.setattr(stats, "load_runs", lambda: list(runs))
        monkeypatch.setattr(stats, "aggregate", lambda: {
            "total": n, "completed": n, "failed": 0, "success_rate": 100.0,
            "avg_duration": 1040.0, "total_time": 1040.0 * n,
            "mirrors_cleared": n})
        monkeypatch.setattr(stats, "aggregate_packs", lambda: {})
        page = StatsPage()
        pages.append(page)
        return page

    yield make
    destroy(*pages)


def test_view_all_reaches_every_run_a_page_at_a_time(stats_with):
    page = stats_with(60)
    rows = page._history_rows()
    assert len(rows) == 25 and {r.strip._scale for r in rows} == {1000}
    assert page._more.isVisibleTo(page) and page._more.text() == "Show 25 more"
    page._more.click()
    assert len(page._history_rows()) == 50 and page._more.text() == "Show 10 more"
    page._more.click()
    rows = page._history_rows()
    assert len(rows) == 60 and not page._more.isVisibleTo(page)
    # Once the longest run is listed, every bar is drawn against it.
    assert {r.strip._scale for r in rows} == {2000}
    page.refresh_stats()
    assert len(page._history_rows()) == 60


def test_an_empty_history_says_what_will_show_up(stats_with):
    page = stats_with(0)
    assert page._history_rows() == [] and not page._more.isVisibleTo(page)
    hints = [w.text() for w in page.findChildren(QLabel)
             if w.objectName() == "inlineHint"]
    assert any("bar of its floors" in t for t in hints)


def test_no_figure_on_the_overview_wears_the_accent(stats_with):
    page = stats_with(3)
    assert page.findChildren(QLabel, "statTileValueAccent") == []


def test_the_dashboard_draws_its_runs_on_one_scale(monkeypatch):
    runs = [_run([100 + 30 * i] * 5) for i in range(12)]
    monkeypatch.setattr(stats, "load_runs", lambda: list(runs))
    monkeypatch.setattr(stats, "aggregate", lambda: {
        "total": 12, "completed": 12, "failed": 0, "success_rate": 100.0,
        "avg_duration": 900.0, "total_time": 10800.0, "mirrors_cleared": 12})
    monkeypatch.setattr(dashboard_page.app_settings, "load_section",
                        lambda name: {})
    page = dashboard_page.DashboardPage()
    rows = page.findChildren(_HistoryRow)
    newest = list(reversed(runs))[:dashboard_page._MAX_ACTIVITY_ROWS]
    assert len(rows) == 10
    assert {r.strip._scale for r in rows} == {run_scale(newest)}
    destroy(page)
