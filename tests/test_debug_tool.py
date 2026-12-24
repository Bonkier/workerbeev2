# SPDX-License-Identifier: GPL-3.0-or-later
"""The debug popup and the debug tool: what they show in both looks, that no
answer from a worker thread touches a window from that thread, that a fix is
only offered where it can work, and how WorkerBee restarts as administrator."""
import os
import sys
import threading
import time
import types

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Signal
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from gui_v2 import debug_tool as T
from gui_v2 import pixel_look as px
from gui_v2 import run_coordinator as RC
from gui_v2 import skins
from tests.conftest import destroy
from tests.test_doctor import HOST, fine
from wbcore.utils import doctor as D
from wbcore.utils import repairs as R
from wbcore.utils.paths import PTH, REG

_app = QApplication.instance() or QApplication([])


@pytest.fixture(params=["voxel", "legacy"])
def skin(request):
    skins._apply(request.param)
    yield request.param
    skins._apply(skins.VOXEL)


@pytest.fixture(autouse=True)
def _no_look_at_this_pc(monkeypatch):
    """Nothing here reads the PC the tests run on, or changes it."""
    monkeypatch.setattr(D, "gather", lambda running=False, **given: {**fine(), **given})
    monkeypatch.setattr(T, "_newer", lambda: None)
    monkeypatch.setattr(T, "time", types.SimpleNamespace(sleep=lambda s: None))
    monkeypatch.setattr(R, "to_front", lambda hwnd: True)
    monkeypatch.setattr(D, "_read_game", lambda facts: fine()["game"])
    monkeypatch.setattr(R, "plan_size", lambda facts: facts.get("plan"))
    from gui_v2 import lghub_help
    monkeypatch.setattr(lghub_help, "diagnose", lambda: None)
    D.TROUBLE.clear()
    yield
    D.TROUBLE.clear()


def words(window) -> str:
    return "\n".join(w.text() for w in window.findChildren(QWidget)
                     if isinstance(w, (px.Words, QLabel, QPushButton)))


def button(window, text):
    found = [b for b in window.findChildren(QPushButton) if b.text() == text and not b.isHidden()]
    return found[0] if found else None


def wait_for(what, seconds=5.0):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "nothing came"
        QCoreApplication.processEvents()
        time.sleep(0.005)


def trouble(kind="start", **more) -> dict:
    return {"kind": kind, "looked_for": "", "text": "", "items": [], "hits": {}, "raw": None,
            "report": None, "floor": 2, "time": 0.0, **more}


# --- the popup --------------------------------------------------------------------

def test_the_popup_shows_the_button_and_what_is_there_instead(skin):
    frame = np.full((1080, 1920, 3), 60, np.uint8)
    row = {"label": "Start", "box": (1601, 712, 117, 53), "score": 0.69, "region": REG["Start"],
           "path": PTH["Start"]}
    facts = dict(fine(capture=None, letters=None), _frame=frame)
    popup = T.DebugPopup(trouble(looked_for="Start", items=[row], hits={"Drive": 1.0, "MD": 0.7},
                                 raw="C:/x/diag.png"), facts, None, lambda t: None)
    said = words(popup)
    assert "The run can't start" in said
    assert "the Enter button in the Mirror Dungeon lobby" in said
    assert "What WorkerBee looks for" in said and "What the game shows" in said
    assert "The letters in the game look different" in said
    assert len(popup.findChildren(T._Shot)) == 2 and button(popup, "Show picture file")
    assert popup.kind == "start" and not popup.isModal()
    destroy(popup)


@pytest.mark.parametrize("kind", sorted(D._HEADS))
def test_every_trouble_opens_a_popup(skin, kind):
    text = {"exp_stage": "RuntimeError: EXP Luxcavation: stage 9 card not found",
            "thread_level": "RuntimeError: Thread Luxcavation: level 60 not visible"}.get(kind, "x")
    popup = T.DebugPopup(trouble(kind, text=text), fine(), None, lambda t: None)
    assert D.head(popup._trouble)[0] in words(popup)
    assert button(popup, "Run debug tool") and not button(popup, "Show picture file")
    destroy(popup)


def test_the_popup_leads_to_the_tool_with_its_trouble():
    opened = []
    popup = T.DebugPopup(trouble("stuck"), fine(), None, opened.append)
    popup.show()
    button(popup, "Run debug tool").click()
    assert [t["kind"] for t in opened] == ["stuck"] and not popup.isVisible()
    destroy(popup)


def test_the_popup_is_made_on_the_windows_thread(monkeypatch):
    looked, made = [], []
    facts = dict(fine())
    monkeypatch.setattr(T, "_facts", lambda running, **m: looked.append(threading.get_ident()) or facts)
    was = T.DebugPopup.__init__

    def init(self, *args):
        made.append(threading.get_ident())
        was(self, *args)
    monkeypatch.setattr(T.DebugPopup, "__init__", init)
    parent, got = QWidget(), []
    T.show_popup(parent, trouble("stuck"), True, lambda t: None, got.append)
    wait_for(lambda: got)
    assert made == [threading.get_ident()] and looked[0] != made[0]
    popup = got[0]
    assert popup.testAttribute(T.Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert popup.windowFlags() & T.Qt.WindowType.WindowDoesNotAcceptFocus
    destroy(popup, parent)


def test_a_popup_that_was_called_off_does_not_open(monkeypatch):
    parent, got = QWidget(), []
    opener = T.show_popup(parent, trouble("stuck"), True, lambda t: None, got.append)
    opener.called_off = True
    time.sleep(0.05)
    for _ in range(5):
        QCoreApplication.processEvents()
    assert got == [] and parent.findChildren(T.DebugPopup) == []
    destroy(parent)


def test_a_popup_that_fails_still_says_what_happened(monkeypatch):
    told, parent = [], QWidget()
    monkeypatch.setattr(T, "show_notice", lambda parent, text, **k: told.append(text))

    def broken(running, **more):
        raise OSError("no")
    monkeypatch.setattr(T, "_facts", broken)
    T.show_popup(parent, trouble("error", text="KeyError: 'x'"), False, lambda t: None, None)
    wait_for(lambda: told)
    T.show_popup(parent, trouble("gave_up"), False, lambda t: None, None)
    wait_for(lambda: len(told) == 2)
    assert told[0] == "KeyError: 'x'" and told[1].startswith("The run had to stop. ")
    destroy(parent)


# --- the tool -----------------------------------------------------------------------

class Coordinator(QObject):
    def __init__(self):
        super().__init__()
        self._window, self.running, self.calls = QWidget(), False, []

    def window(self):
        return self._window

    def busy(self):
        return self.running

    def stop_everything(self):
        self.calls.append("stop")
        self.running = False

    def set_dxgi(self, on):
        self.calls.append(("dxgi", on))

    def update_now(self):
        self.calls.append("update")


@pytest.fixture
def coord():
    made = Coordinator()
    yield made
    destroy(made._window, made)


@pytest.fixture
def as_admin(monkeypatch):
    monkeypatch.setattr(D, "is_admin", lambda: True)


def tool_with(coord, facts, monkeypatch, trouble=None):
    """The tool after its first look, which found these facts."""
    state = {"facts": facts}
    monkeypatch.setattr(D, "gather", lambda running=False, **given: dict(state["facts"]))
    tool = T.DebugTool(coord, coord.window(), trouble)
    tool.show()
    wait_for(lambda: tool._all.get("app"))
    return tool, state


def test_a_good_pc_gets_a_short_answer(skin, coord, monkeypatch):
    tool, _ = tool_with(coord, fine(), monkeypatch)
    said = words(tool)
    assert "Everything looks fine" in said and "%d of %d" % (D.PICTURES, D.PICTURES) in said
    assert not button(tool, "Restart as administrator") and not button(tool, "Start fixing")
    assert button(tool, "Check again").isEnabled()
    destroy(tool)


def test_without_the_rights_the_steps_are_shown_and_no_fix(skin, coord, monkeypatch):
    monkeypatch.setattr(D, "is_admin", lambda: False)
    tool, _ = tool_with(coord, fine(input={"swapped": True}), monkeypatch)
    said = words(tool)
    assert "Set the primary button to Left." in said
    assert not button(tool, "Swap them back") and button(tool, "Restart as administrator")
    destroy(tool)


def test_a_fix_runs_then_everything_is_looked_at_again(skin, coord, as_admin, monkeypatch):
    done = []
    tool, state = tool_with(coord, fine(input={"swapped": True, "slow_keys": True}), monkeypatch)
    assert "Set the primary button to Left." not in words(tool)      # its button does it

    def fix(name):
        def call(facts):
            done.append((name, threading.get_ident() != threading.main_thread().ident))
            hands = dict(state["facts"]["input"], **{name: False})
            state["facts"] = dict(state["facts"], input=hands)
        return call
    monkeypatch.setitem(R.FIXES, "mouse_buttons", ("Swap them back", fix("swapped"), "Buttons fine."))
    monkeypatch.setitem(R.FIXES, "filter_keys", ("Turn them off", fix("slow_keys"), "Keys fine."))
    button(tool, "Start fixing").click()
    assert not button(tool, "Check again") or not button(tool, "Check again").isEnabled()
    wait_for(lambda: "Everything looks fine" in words(tool))
    assert done == [("swapped", True), ("slow_keys", True)]
    assert "Buttons fine. Keys fine. Everything looks fine." in words(tool)
    destroy(tool)


def test_a_fix_that_did_not_help_brings_out_the_steps(coord, as_admin, monkeypatch):
    tool, _ = tool_with(coord, fine(input={"swapped": True}), monkeypatch)
    monkeypatch.setitem(R.FIXES, "mouse_buttons",
                        ("Swap them back", lambda facts: 1 / 0, "Buttons fine."))
    button(tool, "Swap them back").click()
    wait_for(lambda: "Set the primary button to Left." in words(tool))
    assert "That didn't work." in words(tool) and "Buttons fine." not in words(tool)
    destroy(tool)


def test_starting_the_game_leaves_the_next_look_to_the_user(coord, as_admin, monkeypatch):
    started = []
    tool, _ = tool_with(coord, fine(game={"running": False, "window": None}), monkeypatch)
    monkeypatch.setitem(R.FIXES, "start_game", ("Start the game", started.append, "It is starting."))
    button(tool, "Start the game").click()
    wait_for(lambda: "It is starting." in words(tool))
    assert len(started) == 1 and button(tool, "Check again").isEnabled()
    destroy(tool)


def test_the_windows_own_fixes(coord, as_admin, monkeypatch):
    monkeypatch.setattr(D.envcheck, "_win_build", lambda: 19045)
    tool, state = tool_with(coord, fine(dxgi=False), monkeypatch)
    state["facts"] = fine()
    button(tool, "Turn it on").click()
    wait_for(lambda: "Everything looks fine" in words(tool))
    assert coord.calls == [("dxgi", True)]
    destroy(tool)
    tool, _ = tool_with(coord, fine(newer="v2.8.0"), monkeypatch)
    monkeypatch.setattr(T, "_newer", lambda: "v2.8.0")
    tool._all["newer"] = "v2.8.0"
    tool._found = T.findings(tool._all)
    tool._show("x")
    button(tool, "Update now").click()
    assert coord.calls[-1] == "update" and not tool.isVisible()
    destroy(tool)


@pytest.fixture
def display(monkeypatch):
    asked = []
    monkeypatch.setattr(R, "set_display", lambda name, size, keep=False: asked.append(
        ("set", size, keep)) or True)
    monkeypatch.setattr(R, "old_display", lambda name: asked.append("old"))
    singleshot = T.QTimer.singleShot
    monkeypatch.setattr(T, "QTimer", types.SimpleNamespace(
        singleShot=lambda ms, *rest: singleshot(min(ms, 40), *rest)))
    return asked


LAPTOP = dict(HOST, width=2560, height=1600, work=(0, 0, 2560, 1552))


@pytest.mark.parametrize("answer, asked", [
    ("primary", [("set", (1920, 1080), False), ("set", (1920, 1080), True)]),
    ("secondary", [("set", (1920, 1080), False), "old"])])
def test_a_new_resolution_has_to_be_kept(coord, as_admin, display, monkeypatch, answer, asked):
    facts = fine(game={"window": (0, 0, 2560, 1600)}, host=LAPTOP, displays=[LAPTOP],
                 plan=("display", (1920, 1080)))
    monkeypatch.setattr(T._KeepDialog, "exec", lambda self: self._pick(answer) or self.result())
    tool, state = tool_with(coord, facts, monkeypatch)
    assert "isn't 16:9: 2560 x 1600" in words(tool)
    if answer == "primary":
        state["facts"] = fine()
    button(tool, "Fix the size").click()
    wait_for(lambda: len(display) == 2 and not tool._busy)
    assert display == asked
    assert ("The game has a good size now." if answer == "primary"
            else "The old resolution is back.") in words(tool)
    destroy(tool)


def test_closing_the_tool_brings_the_old_resolution_back(coord, as_admin, display, monkeypatch):
    facts = fine(game={"window": (0, 0, 2560, 1600)}, host=LAPTOP, displays=[LAPTOP],
                 plan=("display", (1920, 1080)))
    tool, _ = tool_with(coord, facts, monkeypatch)
    monkeypatch.setattr(tool, "_ask_keep", lambda *a: None)
    button(tool, "Fix the size").click()
    tool.close()
    assert display == [("set", (1920, 1080), False), "old"]
    destroy(tool)


# --- as administrator ----------------------------------------------------------------

@pytest.mark.parametrize("answer, closed", [(42, True), (5, False), (None, False)])
def test_restarting_as_administrator(answer, closed, monkeypatch):
    asked, window = [], QWidget()
    window.show()
    monkeypatch.setattr(sys, "argv", ["C:/x/v2_launcher.py"])
    ok = T.restart_as_admin(window, shell=lambda *args: asked.append(args) or answer)
    QCoreApplication.processEvents()
    assert ok is closed and window.isVisible() is not closed
    (_none, verb, exe, flags, folder, _show), = asked
    assert verb == "runas" and exe == sys.executable and T.FLAG in flags and "v2_launcher.py" in flags
    assert os.path.normpath(folder) == os.path.normpath("C:/x")
    destroy(window)


@pytest.fixture
def asking(monkeypatch):
    """Answers for the questions, and the tool that opens after them."""
    state = types.SimpleNamespace(answers=[], asked=[], opened=[], restarts=[], restart=True)

    def ask(parent, text, title, primary, secondary):
        state.asked.append(title)
        return state.answers.pop(0)
    monkeypatch.setattr(T, "ask_choice", ask)
    monkeypatch.setattr(T, "restart_as_admin",
                        lambda window: state.restarts.append(1) or state.restart)
    monkeypatch.setattr(T, "DebugTool", lambda c, w, t: types.SimpleNamespace(
        open=lambda: state.opened.append(t)))
    monkeypatch.setattr(D, "is_admin", lambda: False)
    return state


@pytest.mark.parametrize("answer, restart, opens, restarts", [
    ("secondary", True, 1, 0), ("primary", True, 0, 1), ("primary", False, 1, 1), (None, True, 0, 0)])
def test_the_tool_asks_for_the_rights_first(coord, asking, answer, restart, opens, restarts):
    asking.answers, asking.restart = [answer], restart
    T.open_tool(coord)
    assert asking.asked == ["Run as administrator?"]
    assert (len(asking.opened), len(asking.restarts)) == (opens, restarts)


def test_with_the_rights_nothing_is_asked(coord, asking, monkeypatch):
    monkeypatch.setattr(D, "is_admin", lambda: True)
    T.open_tool(coord, trouble("stuck"))
    assert asking.asked == [] and asking.opened[0]["kind"] == "stuck"


def test_a_run_is_only_stopped_when_the_user_says_so(coord, asking, monkeypatch):
    monkeypatch.setattr(D, "is_admin", lambda: True)
    coord.running, asking.answers = True, ["secondary"]
    T.open_tool(coord)
    assert coord.calls == [] and asking.opened == []
    asking.answers = ["primary"]
    T.open_tool(coord)
    assert coord.calls == ["stop"]
    wait_for(lambda: asking.opened)


# --- what the window does with a run's messages -----------------------------------------

class Run(QObject):
    """The coordinator's part for messages, on a bare object."""
    state_changed = Signal()

    def __init__(self):
        super().__init__()
        self._ui, self._sched_active, self.pinged = QWidget(), False, []

    def _discord_stuck(self, reason):
        self.pinged.append(reason)


for _name in ("window", "debug_tool", "_on_trouble", "_show_trouble", "_popup_open", "_close_popup",
              "_on_warning"):
    setattr(Run, _name, getattr(RC.RunCoordinator, _name))


@pytest.fixture
def run():
    made = Run()
    yield made
    destroy(getattr(made, "_popup", None), made._ui, made)


def _said(run, message):
    run._popup = None
    run._on_warning(message)
    wait_for(lambda: run._popup is not None)
    return run._popup


def test_a_run_that_hangs_gets_a_quiet_popup_until_it_goes_on(run):
    D.note("start", "Start")
    popup = _said(run, "Trouble: start")
    assert popup.kind == "start" and not popup.isModal() and popup.isVisible()
    assert popup.windowFlags() & T.Qt.WindowType.WindowDoesNotAcceptFocus
    assert run.pinged == ["The run can't start. WorkerBee was looking for the Enter button in "
                          "the Mirror Dungeon lobby and didn't find it."]
    run._on_warning("Trouble: over")
    assert run._popup is None
    D.note("stuck")
    _said(run, "Trouble: stuck")
    assert len(run.pinged) == 1             # the end of the run will be told
    run._on_warning("Trouble: over")
    D.note("gave_up")
    popup = _said(run, "Trouble: gave_up")
    assert not popup.windowFlags() & T.Qt.WindowType.WindowDoesNotAcceptFocus
    run._on_warning("Trouble: over")
    assert run._popup is popup              # that run is over for good


def test_in_a_queue_no_popup_takes_the_focus(run):
    run._sched_active = True
    popup = _said(run, "RuntimeError: Luxcavation failed!\nTraceback")
    assert popup.kind == "lux_lost"
    assert popup.windowFlags() & T.Qt.WindowType.WindowDoesNotAcceptFocus


def test_an_error_opens_the_popup_and_not_a_traceback(run):
    popup = _said(run, "KeyError: 'ps_S'\nTraceback (most recent call last):\n  x")
    assert "Something broke in WorkerBee" in words(popup) and "Traceback" not in words(popup)
    assert "Traceback" in D.report(popup._all, popup._found, popup._trouble)
    assert run.pinged == ["KeyError: 'ps_S'"]


def test_a_g_hub_error_keeps_its_own_window(run, monkeypatch):
    from gui_v2 import lghub_help
    shown = []
    monkeypatch.setattr(lghub_help, "show_lghub_help", lambda parent, text: shown.append(text))
    monkeypatch.setattr(lghub_help, "is_bridge_failure", lambda text: True)
    run._on_warning("BridgeError: x")
    assert len(shown) == 1 and getattr(run, "_popup", None) is None


# --- the pages and the start ---------------------------------------------------------------

def test_the_older_settings_page_has_the_section():
    from gui_v2.settings_page import SettingsPage
    page, asked = SettingsPage(), []
    page.debug_requested.connect(lambda: asked.append(1))
    [b for b in page.findChildren(QPushButton) if b.text() == "Run debug tool"][0].click()
    assert asked == [1] and "debug_matches" in page._advanced
    destroy(page)


def test_an_administrator_gets_a_browser_folder_of_its_own(monkeypatch, tmp_path):
    from gui_v2 import web_window as W
    from wbcore.utils import datadir
    monkeypatch.setattr(datadir, "wb_data_dir", lambda: str(tmp_path))
    source = open(W.__file__, encoding="utf-8").read()
    assert '"WebView2_admin" if _is_admin() else "WebView2"' in source
    assert "if not _is_admin():\n                save_section" in source


def test_the_restart_goes_straight_to_the_tool(monkeypatch):
    from gui_v2.main_window import MainWindow
    opened = []
    me = QObject()
    me._coordinator = types.SimpleNamespace(debug_tool=lambda: opened.append(1))
    monkeypatch.setattr(sys, "argv", ["x", T.FLAG])
    monkeypatch.setattr("gui_v2.main_window.QTimer", types.SimpleNamespace(
        singleShot=lambda ms, *rest: rest[-1]()))
    MainWindow._opened(me)
    MainWindow._opened(me)
    assert opened == [1] and T.FLAG not in sys.argv
    destroy(me)


def test_without_the_rights_the_tool_counts_what_it_could_fix(skin, coord, monkeypatch):
    monkeypatch.setattr(D, "is_admin", lambda: False)
    hands = {"swapped": True, "slow_keys": True}
    tool, _ = tool_with(coord, fine(input=hands), monkeypatch)
    assert "2 things to look at. After a restart as administrator, WorkerBee can fix all of them." in words(tool)
    destroy(tool)
    tool, _ = tool_with(coord, fine(input=hands, pictures=D.PICTURES - 1), monkeypatch)
    assert "3 things to look at. After a restart as administrator, WorkerBee can fix 2 of them." in words(tool)
    destroy(tool)
