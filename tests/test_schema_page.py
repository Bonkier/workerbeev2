# SPDX-License-Identifier: GPL-3.0-or-later
"""The older window's Schemacraft page: the options as saved, Start and Stop,
the run that is on and the finished ones."""
import pytest
from PySide6.QtWidgets import QApplication, QLabel

from gui_v2 import schema_page as SP
from gui_v2 import schema_stats, seasonal, settings
from gui_v2.widgets import SettingRow
from tests.conftest import destroy
from wbcore.schema import options

_app = QApplication.instance() or QApplication([])


@pytest.fixture
def page():
    made = []

    def make(**saved):
        if saved:
            settings.save_section("schema", saved)
        made.append(SP.SchemaPage())
        made[-1].resize(1000, 800)
        made[-1].show()
        _app.processEvents()
        return made[-1]
    yield make
    destroy(*made)


def test_every_option_shows_as_saved_and_loading_writes_nothing(page, monkeypatch):
    from gui_v2 import schema_model
    settings.save_section("schema", {"runs": 7, "loop": True, "week": False, "until": "23:40",
                                     "upto": 3, "retries": 1, "route": "Bold"})
    monkeypatch.setattr(schema_model, "save_section", lambda *a: pytest.fail("written while loading"))
    it = page()
    assert it._runs.value() == 7 and it._loop.isChecked() and not it._week.isChecked()
    assert not it._runs.isEnabled()                      # an endless series has no number
    assert it._until.currentText() == "23:40" and it._upto.currentText() == "Schema 3"
    assert it._retries.value() == 1 and it._route.selected() == "Bold"


def test_a_change_is_saved_at_once(page):
    it = page()
    assert it.state() == options.DEFAULTS
    it._runs.setValue(4)
    it._week.setChecked(False)
    it._until.setCurrentText("01:30")
    it._upto.setCurrentIndex(1)
    it._retries.setValue(0)
    it._route._buttons["Careful"].click()
    want = {"runs": 4, "loop": False, "week": False, "until": "01:30", "upto": 2,
            "retries": 0, "route": "Careful"}
    assert it.state() == want == options.clean(settings.load_section("schema"))
    it._until.setCurrentText("Off")
    assert it.state()["until"] == ""


def test_every_option_of_the_mode_has_a_row_with_a_tooltip(page):
    it = page()
    rows = {r.title_text: r.toolTip() for r in it.findChildren(SettingRow)}
    assert len(rows) == len(options.DEFAULTS) and all(rows.values())


def test_start_stop_and_the_countdown(page):
    it, asked = page(), []
    it.start_requested.connect(lambda: asked.append("start"))
    it.stop_requested.connect(lambda: asked.append("stop"))
    it._start_btn.click()
    it.set_arming(9)
    assert "9s" in it._start_btn.text() and not it._start_btn.isEnabled()
    it._stop_btn.click()
    it.set_arming(0)
    assert it._start_btn.isEnabled() and it._start_btn.text() == seasonal.title("Start Schemacraft")
    it.set_running(True)
    assert not it._start_btn.isEnabled() and it._stop_btn.isEnabled()
    it.set_running(False)
    assert it._start_btn.isEnabled() and not it._stop_btn.isEnabled()
    assert asked == ["start", "stop"]


def test_the_run_that_is_on_is_shown_and_only_this_modes(page):
    it = page()
    it.set_running(True)                                 # a Mirror Dungeon run
    assert not it._live_card.isVisible()
    it.expect(3, False)
    it.set_running(True)
    it.on_event({"kind": "schema", "s": 2, "power": 5120, "need": 4800, "fights": 6,
                 "retries": 2, "sec": 754, "doing": "In a fight"})
    said = {k: v.text() for k, v in it._live._values.items()}
    assert it._live_card.isVisible() and said["Schema"] == "2 of 5"
    assert said["Craftpower"] == "5,120" and said["Recommended"] == "4,800"
    assert it._doing.text().startswith("In a fight  ·  run 1 of 3  ·  12m 3")
    assert it._tick.isActive()
    it.set_running(False)
    assert not it._live_card.isVisible() and not it._tick.isActive()


def _cells(it):
    return [w.text() for w in it._table.findChildren(QLabel) if w.parent() is it._table]


def test_the_finished_runs_and_the_week(page):
    it = page()
    assert it._none.isVisible() and not it._table.isVisible()
    schema_stats.add_pass({"lv": 41, "have": 120, "need": 500, "week": 640, "of": 1000})
    for n in range(12):
        schema_stats.add_run({"ok": n % 2 == 0, "s": 5 if n % 2 == 0 else 3, "fights": n,
                              "sec": 3600, "exp": None if n == 11 else 320, "power": 5000 + n,
                              "level": 40, "lost": 0})
    it.changed.emit()                                    # as the coordinator does
    cells = _cells(it)
    assert cells[:7] == list(SP._HEAD) and len(cells) == 7 * 11
    assert cells[7:13] == ["Lost", "Schema 3 of 5", "11", "5,011", cells[11], "?"]
    said = {k: v.text() for k, v in it._tiles._values.items()}
    assert said["EXP this week"] == "640 / 1,000" and said["Pass level"] == "41"
    assert said["To the next level"] == "120 / 500"
    assert it._more.isVisible() and it._more.text() == "Show 2 more"
    it._more.click()
    assert len(_cells(it)) == 7 * 13 and not it._more.isVisible()


@pytest.mark.parametrize("run, word", [
    ({"ok": True}, "Won"), ({"ok": True, "upto": 3}, "Done"), ({"ok": False}, "Lost"),
    ({"ok": False, "given_up": True}, "Stopped"), ({"ok": False, "reset": True}, "Closed")])
def test_how_a_run_ended_in_a_word(run, word):
    assert SP._ended(run) == word


def test_a_config_loaded_elsewhere_is_taken_over(page):
    it = page(runs=2)
    settings.save_section("schema", {"runs": 5, "route": "Careful"})
    it._restore_state()
    assert it._runs.value() == 5 and it._route.selected() == "Careful"


def test_the_older_window_lists_the_page():
    from gui_v2 import main_ui
    keys = [key for key, _label in main_ui._NAV_ITEMS]
    assert keys.index("schema") == keys.index("luxcavation") + 1
    assert len(set(main_ui._TAGS.values())) == len(keys)
