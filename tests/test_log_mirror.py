# SPDX-License-Identifier: GPL-3.0-or-later
"""The log mirror and its watcher. A log_mirror.txt beside the app names a
folder that gets a copy of game.log, the screen dumps and, on request, a
picture of the screen, so a run in a test VM can be followed from the host;
tools/watch_log.py follows such a log and stops once a run looks stuck."""
import atexit
import importlib.util
import logging
import os
from pathlib import Path

import cv2
import numpy as np
import pytest

from wbcore.utils import datadir, logmirror
from wbcore.utils import utils as U

_REPO = Path(__file__).resolve().parents[1]


def _load_watch():
    spec = importlib.util.spec_from_file_location(
        "watch_log", _REPO / "tools" / "watch_log.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


W = _load_watch()


@pytest.fixture
def app_folder(tmp_path, monkeypatch):
    app = tmp_path / "WorkerBee_v2"
    app.mkdir()
    monkeypatch.setattr(datadir, "app_dir", lambda: str(app))
    return app


def _quiet(logger, listeners):
    for listener in listeners:
        listener.stop()
        for handler in listener.handlers:
            handler.close()
    for handler in list(logger.handlers):
        logger.removeHandler(handler)


def test_without_the_marker_there_is_no_mirror(app_folder):
    assert datadir.mirror_dir() is None


def test_the_marker_names_the_folder(app_folder, tmp_path):
    marker = app_folder / datadir.MIRROR_MARKER
    marker.write_text("# where the host reads\n\n../vmlog\n", encoding="utf-8")
    assert datadir.mirror_dir() == os.path.normpath(str(tmp_path / "vmlog"))
    assert (tmp_path / "vmlog").is_dir()
    marker.write_text(str(tmp_path / "elsewhere"), encoding="utf-8")
    assert datadir.mirror_dir() == os.path.normpath(str(tmp_path / "elsewhere"))


def test_a_folder_that_cannot_be_made_turns_the_mirror_off(app_folder, tmp_path):
    marker = app_folder / datadir.MIRROR_MARKER
    blocker = tmp_path / "a_file"
    blocker.write_text("x")
    marker.write_text(str(blocker / "sub"), encoding="utf-8")
    assert datadir.mirror_dir() is None
    marker.write_text("\n# nothing named\n", encoding="utf-8")
    assert datadir.mirror_dir() is None


def test_the_log_is_copied_and_the_last_session_kept(tmp_path):
    folder = tmp_path / "vmlog"
    folder.mkdir()
    (folder / "game.log").write_text("the last session\n", encoding="utf-8")
    logger = logging.getLogger("test_log_mirror_copy")
    logger.propagate = False
    logger.setLevel(logging.INFO)
    listener = logmirror.attach(
        logger, logging.Formatter("%(levelname)s | %(message)s"), str(folder))
    try:
        logger.info("floor %d cleared", 3)
        logger.warning("a warning")
    finally:
        _quiet(logger, [listener])
    assert (folder / "game.log").read_text(encoding="utf-8").splitlines() == [
        "INFO | floor 3 cleared", "WARNING | a warning"]
    assert (folder / "game.prev.log").read_text(encoding="utf-8") == "the last session\n"


def test_the_launcher_mirrors_when_the_marker_is_there(app_folder, tmp_path,
                                                       monkeypatch):
    import v2_launcher
    stops = []
    monkeypatch.setattr(atexit, "register", stops.append)
    logger = logging.getLogger("test_log_mirror_launcher")
    logger.propagate = False
    fmt = logging.Formatter("%(message)s")
    assert v2_launcher._mirror_log(logger, fmt) is None and stops == []
    (app_folder / datadir.MIRROR_MARKER).write_text("../vmlog", encoding="utf-8")
    folder = v2_launcher._mirror_log(logger, fmt)
    try:
        assert folder == os.path.normpath(str(tmp_path / "vmlog"))
        assert len(stops) == 1
        logger.warning("mirrored")
    finally:
        _quiet(logger, [stop.__self__ for stop in stops])
    assert "mirrored" in (tmp_path / "vmlog" / "game.log").read_text(encoding="utf-8")


def test_the_screen_dumps_follow_the_mirror(app_folder, tmp_path):
    (app_folder / datadir.MIRROR_MARKER).write_text("../vmlog", encoding="utf-8")
    expected = os.path.join(os.path.normpath(str(tmp_path / "vmlog")), "debug")
    assert U.debug_dir() == expected and os.path.isdir(expected)


def test_a_picture_is_taken_only_on_request(tmp_path):
    frame = np.full((40, 60, 3), 90, np.uint8)
    grabs = []

    def grab():
        grabs.append(1)
        return frame

    assert logmirror.answer_snapshot(str(tmp_path), grab) is False and grabs == []
    (tmp_path / "snap.request").write_text("")
    assert logmirror.answer_snapshot(str(tmp_path), grab) is True
    assert not (tmp_path / "snap.request").exists()
    assert cv2.imread(str(tmp_path / "snap.png")).shape == (40, 60, 3)


def test_a_failed_picture_is_logged_and_not_raised(tmp_path, caplog):
    (tmp_path / "snap.request").write_text("")

    def broken():
        raise RuntimeError("no screen")

    with caplog.at_level("WARNING"):
        assert logmirror.answer_snapshot(str(tmp_path), broken) is False
    assert "no screen" in caplog.text and not (tmp_path / "snap.png").exists()


def _line(msg, func="main_loop:1", level="INFO"):
    return "01/12/2026 18:00:00 | root | %s | %s | %s" % (level, func, msg)


START = _line("Mirror Dungeon run requested (1 run(s), hard)", "_start_md:170")


def test_a_silent_run_is_stuck_and_an_idle_app_is_not():
    w = W.Watch(stall=240, now=0)
    assert w.feed(START, 10) is None
    assert w.check(200) is None
    assert "no new log line for 240 s" in w.check(250)
    w.feed(_line("Automation stopped", "_on_stopped:529"), 260)
    assert w.check(10_000) is None


def test_a_paused_run_is_not_judged():
    w = W.Watch(stall=240, now=0)
    w.feed(START, 0)
    w.feed(_line("Execution paused", "pause:590"), 5)
    assert w.check(5_000) is None
    w.feed(_line("Execution resumed", "pause:600"), 5_000)
    assert w.check(5_300) is not None


def test_the_stuck_screen_recovery_three_times_in_five_minutes():
    rec = _line("handle_fuckup: recovery firing - clicking corner (1888,901) "
                "+ ESC x2 to break out of a stuck screen.", "handle_fuckup:1422",
                "WARNING")
    w = W.Watch()
    w.feed(START, 0)
    assert w.feed(rec, 0) is None and w.feed(rec, 100) is None
    assert "3 times" in w.feed(rec, 200)
    spread = W.Watch()
    assert all(spread.feed(rec, t) is None for t in (0, 200, 400, 600))


def test_the_main_loop_stuck_twice_the_start_giving_up_and_a_traceback():
    stuck = _line("main_loop: stuck >60s on floor 3 (error=4), no phase "
                  "handled the screen. Visible markers: none. Running "
                  "handle_fuckup.", "main_loop:700", "WARNING")
    w = W.Watch()
    assert w.feed(stuck, 0) is None
    assert "twice" in w.feed(stuck, 500)
    gave_up = _line("Initialization error: 5 retries exhausted; last entry "
                    "key='Drive', last error=?. Macro cannot start a run from "
                    "the current screen.", "dungeon_start:590", "ERROR")
    assert "retries" in W.Watch().feed(gave_up, 0)
    assert "traceback" in W.Watch().feed("Traceback (most recent call last):", 0)


def test_the_same_lines_coming_round_and_round():
    w = W.Watch()
    w.feed(START, 0)
    reasons = [w.feed(_line("Pack Search button not located on screen "
                            "(try %d)." % i), 1 + i * 3) for i in range(70)]
    assert any(r and "5 minutes" in r for r in reasons)
    busy = W.Watch()
    busy.feed(START, 0)
    assert all(busy.feed(_line("step %s" % chr(65 + i % 20)), 1 + i * 3) is None
               for i in range(70))


def test_priming_picks_up_a_run_already_going():
    w = W.Watch(now=0)
    w.prime([_line("WorkerBee v2 started", "_setup_logging:57"), START], 100)
    assert w.running and w.check(100 + 240) is not None


def test_reading_only_what_was_added_and_noticing_a_new_session(tmp_path):
    log = tmp_path / "game.log"
    log.write_bytes(b"one\ntwo\n")
    data, off, restarted = W.read_new(str(log), 0)
    assert data == b"one\ntwo\n" and off == 8 and not restarted
    with open(log, "ab") as fh:
        fh.write(b"three\n")
    data, off, restarted = W.read_new(str(log), off)
    assert data == b"three\n" and off == 14 and not restarted
    log.write_bytes(b"new\n")
    data, off, restarted = W.read_new(str(log), off)
    assert restarted and data == b"new\n" and off == 4
    assert W.read_new(str(tmp_path / "missing.log"), 5) == (b"", 5, False)
