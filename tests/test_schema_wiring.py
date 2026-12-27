# SPDX-License-Identifier: GPL-3.0-or-later
"""Schema mode in the window: the coordinator's methods on a stand-in, with
and without a page, and the controller with a session that plays nothing."""
import logging
import sys
import threading
import types

import pytest
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

from gui_v2 import automation_controller as AC
from gui_v2 import run_coordinator as RC
from gui_v2 import schema_stats, settings
from gui_v2.schema_model import SchemaModel
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])


class _Controller:
    def __init__(self):
        self.on, self.started = False, []

    def is_running(self):
        return self.on

    def start_schema(self, options, settings):
        self.started.append((options, settings))

    def stop(self):
        self.on = False


class _Coord(QObject):
    """RunCoordinator's methods on a bare object: building the real one would
    register global hotkeys and start the Discord bot."""
    _hk_schema = Signal()
    state_changed = Signal()

    def __init__(self):
        super().__init__()
        self._ui = QWidget()
        self._controller = _Controller()
        self._settings = self._scheduler = self._overlay = self._start_overlay = None
        self._md = self._lux = None
        self._schema = SchemaModel(self)
        self._countdown_timer = QTimer(self)
        self._countdown_remaining = 0
        self._countdown_action = self._countdown_page = None
        self._BUTTON_START_DELAY_S = 10
        self._wait_timer = QTimer(self)
        self._sched_queue, self._sched_idx, self._sched_active = [], 0, False
        self._runlog = types.SimpleNamespace(cut=lambda: "11:00 a line\n",
                                             begin=lambda: None, end=lambda: None)
        self.notes, self.stuck, self.shown, self.troubles = [], [], [], []
        self._reset_live_state()

    def _open_start_overlay(self, summary):
        self.shown.append(summary)

    def _discord_notify(self, title, text, colour=0):
        self.notes.append((title, text, colour))

    def _discord_stuck(self, reason):
        self.stuck.append(reason)

    def _play_alert(self, name):
        pass

    def _overlay_run(self, active):
        pass

    def _refresh_stats(self):
        pass

    def _close_popup(self, *kinds):
        pass

    def _show_trouble(self, trouble, running=False):
        self.troubles.append(trouble)


for _name in ("_start_schema", "_toggle_schema", "_start_key_again", "_stop", "_arm_button_start",
              "_pending_summary", "_settle", "_apply_arming", "_on_countdown_tick",
              "_fire_pending_start", "_cancel_countdown", "_inject_global_settings",
              "_scheduler_start", "_scheduler_done", "_scheduler_stop",
              "_sched_run_current", "_sched_advance", "_sched_advance_when_free",
              "_SCHED_LABELS", "_reset_live_state", "run_state", "_on_started", "_on_stopped",
              "_on_warning", "_on_tele_for_stats", "_on_schema_result",
              "_discord_stats", "_disc_start"):
    setattr(_Coord, _name, getattr(RC.RunCoordinator, _name))


@pytest.fixture
def coord():
    c = _Coord()
    yield c
    c._countdown_timer.stop()
    c._wait_timer.stop()
    c._countdown_action = None
    destroy(c._ui, c)


# --- start, countdown, stop --------------------------------------------

def test_a_start_counts_down_and_then_plays_the_saved_options(coord):
    settings.save_section("schema", {"runs": 3, "route": "Bold"})
    settings.save_section("app_settings", {"mouse_speed": 150, "macro_profile": "Fast"})
    coord._toggle_schema()
    assert coord._schema.arming == 10 and coord._controller.started == []
    summary, = coord.shown
    assert summary["kind"] == "schema"
    for _ in range(10):
        coord._on_countdown_tick()
    (options, common), = coord._controller.started
    assert options["runs"] == 3 and options["route"] == "Bold" and options["upto"] == 5
    assert common["mouse_speed"] == 150 and common["macro_profile"] == "Fast"
    assert coord._schema.arming == 0


def test_the_hotkey_cancels_the_countdown_and_stops_a_run(coord):
    coord._toggle_schema()
    coord._toggle_schema()
    assert coord._schema.arming == 0 and not coord._countdown_timer.isActive()
    assert coord._controller.started == []
    coord._controller.on = True
    coord._toggle_schema()
    assert not coord._controller.on and not coord._countdown_timer.isActive()


def test_the_hotkey_leaves_a_run_in_the_background_alone(coord, monkeypatch):
    """Ctrl+T is a new tab in the browser in front."""
    from wbcore.utils import background
    monkeypatch.setitem(background._NOW, "hand", object())
    coord._controller.on = True
    coord._toggle_schema()
    assert coord._controller.on and not coord._countdown_timer.isActive()


def test_no_start_while_a_run_is_on(coord):
    coord._controller.on = True
    coord._start_schema()
    assert coord._controller.started == []


def test_the_page_sees_its_run_begin_and_end(coord):
    settings.save_section("schema", {"runs": 2})
    coord._start_schema()
    coord._on_started()
    assert coord._schema.running and coord._schema.live()["of"] == 2
    coord._on_stopped()
    assert not coord._schema.running and coord._schema.live() is None


def test_both_windows_have_what_the_coordinator_asks_for():
    from gui_v2.schema_page import SchemaPage
    page = SchemaPage()
    for part in (SchemaModel(), page):
        for name in ("state", "expect", "on_event", "set_running", "set_arming",
                     "changed", "start_requested", "stop_requested"):
            assert hasattr(part, name)
    destroy(page)


# --- the scheduler -----------------------------------------------------

def test_the_scheduler_plays_its_own_number_of_runs(coord):
    settings.save_section("schema", {"runs": 9, "loop": True, "upto": 3})
    coord._scheduler_start([{"type": "schema", "runs": 2, "enabled": True},
                            {"type": "schema", "runs": 1, "enabled": False}])
    (options, _), = coord._controller.started
    assert options["runs"] == 2 and options["loop"] is False and options["upto"] == 3
    assert coord._SCHED_LABELS["schema"] == "Schemacraft"
    assert settings.load_section("schema")["runs"] == 9          # the page keeps its own
    coord._on_stopped()
    assert not coord._sched_active


# --- what a run reports ------------------------------------------------

RESULT = {"kind": "schema_result", "ok": True, "s": 5, "fights": 28, "sec": 4140, "exp": 363,
          "power": 1911, "level": 71, "lost": 0, "path": ["ffffffrb", "fqferfb"]}


def test_a_finished_run_goes_into_the_record_and_to_discord(coord):
    coord._schema.heard = []
    coord._schema.changed.connect(lambda: coord._schema.heard.append(1))
    coord._on_tele_for_stats(dict(RESULT))
    run, = schema_stats.record()["runs"]
    assert run["ok"] and run["path"] == ["ffffffrb", "fqferfb"]
    assert schema_stats.run_log(run) == "11:00 a line\n"
    assert coord.notes == [("Schemacraft run: won", "28 fights - 69:00, 363 pass EXP", 0x2ECC71)]
    assert coord._schema.heard
    coord._on_tele_for_stats({**RESULT, "ok": False, "s": 4, "exp": None})
    assert coord.notes[-1] == ("Schemacraft run: lost in Schema 4", "28 fights - 69:00", 0xE74C3C)


def test_mirror_statistics_know_nothing_of_a_schema_run(coord):
    from gui_v2 import stats
    before = stats.aggregate()["total_time"]
    coord._on_tele_for_stats(dict(RESULT))
    assert stats.aggregate()["total_time"] == before


def test_the_pass_is_kept_when_the_lobby_shows_it(coord):
    coord._on_tele_for_stats({"kind": "schema_pass", "lv": 11, "have": 95, "need": 100,
                              "week": 195, "of": 1000})
    r = schema_stats.record()
    assert r["pass"] == {"lv": 11, "have": 95, "need": 100} and r["week"]["have"] == 195


def test_discord_says_how_the_run_stands(coord):
    assert "Schemacraft runs" not in coord._discord_stats()
    coord._controller.on = True
    coord._on_started()
    for event in ({"kind": "phase", "name": "Fighting"}, {"kind": "run", "i": 2, "total": 5},
                  {"kind": "schema", "s": 3, "of": 5, "power": 994}):
        coord._on_tele_for_stats(event)
    said = coord._discord_stats()
    assert said["Status"] == "Running" and said["Phase"] == "Fighting"
    assert said["Schema"] == "3 of 5, Craftpower 994" and said["Run"] == "2 / 5"
    coord._on_tele_for_stats(dict(RESULT))
    coord._on_tele_for_stats({**RESULT, "ok": False})
    assert coord._discord_stats()["Schemacraft runs"] == "2, 1 won"
    assert "Schema" not in coord._discord_stats()


# --- notices -----------------------------------------------------------

def test_why_no_new_run_starts_is_said_without_a_box_or_a_stuck_ping(coord, monkeypatch):
    soft, hard = [], []
    monkeypatch.setattr(RC, "show_advisory", lambda parent, text, **k: soft.append((text, k)))
    monkeypatch.setattr(RC, "show_notice", lambda parent, text, **k: hard.append(text))
    coord._on_warning("Schemacraft: No new run is started, it is past 01:30.")
    text = "No new run is started, it is past 01:30."
    assert soft == [(text, {"title": "Schemacraft"})] and hard == [] and coord.stuck == []
    assert coord.notes[0][:2] == ("Schemacraft", text)


def test_a_run_that_got_stuck_is_a_failure_like_any_other(coord):
    coord._on_warning("Schemacraft stopped: nothing led on from the screen the game was on.")
    assert [row["kind"] for row in coord.troubles] == ["schema"] and len(coord.stuck) == 1


def test_the_overlay_does_not_see_the_technical_lines():
    seen = []
    who = types.SimpleNamespace(_tele=types.SimpleNamespace(action=seen.append))
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    RC.RunCoordinator._attach_log_feed(who)
    feed, = [h for h in root.handlers if h not in before]
    try:
        root.setLevel(logging.INFO)
        logging.info("Fight 3: an Elite")
        logging.info("Schema: %s", "dice 3", extra={"detail": True})
    finally:
        root.removeHandler(feed)
        root.setLevel(level)
    assert seen == ["Fight 3: an Elite"]


# --- the hotkey --------------------------------------------------------

@pytest.mark.parametrize("bound", ["", "Ctrl+Shift+F22"])
def test_the_hotkey_is_only_registered_when_the_player_sets_one(monkeypatch, bound):
    added = {}
    fake = types.ModuleType("keyboard")
    fake.unhook_all = lambda: None
    fake.add_hotkey = lambda combo, do: added.__setitem__(combo, do)
    monkeypatch.setitem(sys.modules, "keyboard", fake)
    monkeypatch.setattr(RC, "_remember_hook_handle", lambda: None)
    settings.save_section("app_settings", {"shortcuts": {"start_schema": bound}})
    emit = types.SimpleNamespace(emit=lambda: None)
    who = types.SimpleNamespace(_hk_md=emit, _hk_exp=emit, _hk_thread=emit,
                                _hk_pause=emit, _hk_stop=emit, _hk_schema=emit)
    RC.RunCoordinator._install_hotkeys(who)
    assert ("ctrl+shift+f22" in added) is bool(bound)
    assert {"ctrl+q", "ctrl+e", "ctrl+r", "f9", "f2"} <= set(added)


# --- the controller ----------------------------------------------------

def _until(done, seconds=5):
    """Lets the event loop run until the worker thread is through."""
    import time
    end = time.monotonic() + seconds
    while time.monotonic() < end and not done():
        _app.processEvents()
        time.sleep(.005)
    return done()


@pytest.fixture
def controller(monkeypatch):
    from wbcore.schema import session
    from wbcore.utils import params as p
    monkeypatch.setattr(p, "stop_event", threading.Event(), raising=False)
    monkeypatch.setattr(p, "pause_event", threading.Event(), raising=False)
    c = AC.AutomationController()
    c.heard = []
    c.bot_started.connect(lambda: c.heard.append("started"))
    c.bot_stopped.connect(lambda: c.heard.append("stopped"))
    c.bot_warning.connect(lambda text: c.heard.append(text))
    yield c, session, monkeypatch
    c.stop()
    _until(lambda: not c.is_running())
    destroy(c)


def test_the_controller_plays_a_session_in_its_own_thread(controller):
    c, session, monkeypatch = controller
    seen = {}

    def play(options, common, app, warning):
        seen.update(options=options, common=common, app=app,
                    main=threading.current_thread() is threading.main_thread())
        warning("Schemacraft: the week is full")
    monkeypatch.setattr(session, "play_schema", play)
    c.start_schema({"runs": 2}, {"mouse_speed": 90})
    assert c.is_running()
    with pytest.raises(RuntimeError):
        c.start_schema({}, {})
    assert _until(lambda: not c.is_running())
    assert seen == {"options": {"runs": 2}, "common": {"mouse_speed": 90}, "app": c, "main": False}
    assert c.heard == ["started", "Schemacraft: the week is full", "stopped"]


def test_an_error_in_the_session_is_reported_and_ends_the_run(controller):
    c, session, monkeypatch = controller

    def play(*a, **k):
        raise ValueError("nothing there")
    monkeypatch.setattr(session, "play_schema", play)
    c.start_schema({}, {})
    assert _until(lambda: not c.is_running())
    assert any("ValueError: nothing there" in h for h in c.heard)


def test_the_pause_hotkey_holds_a_schema_run_and_stop_ends_it(controller):
    """The watchdog that lets a run go on once the game is in front again
    leaves a held Schema run alone."""
    c, session, monkeypatch = controller
    from wbcore.utils import params as p
    gone = threading.Event()

    def play(*a, **k):
        p.stop_event.wait(5)
        gone.set()
    monkeypatch.setattr(session, "play_schema", play)
    monkeypatch.setattr(c, "_active_window_title", lambda: "LimbusCompany")
    c.start_schema({}, {})
    c.toggle_pause()
    c._resume_if_focused()
    assert not p.pause_event.is_set()
    c.toggle_pause()
    assert p.pause_event.is_set()
    c.toggle_pause()
    c.stop()
    assert gone.wait(2) and _until(lambda: not c.is_running())
