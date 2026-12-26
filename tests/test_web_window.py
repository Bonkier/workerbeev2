# SPDX-License-Identifier: GPL-3.0-or-later
"""The window around the page: when the web view is used, how the start goes
on, and what happens when no page comes. No web view is made here."""

import json
import os
import time

import pytest
from PySide6.QtCore import QEventLoop, QObject, QRect, QUrl, Signal
from PySide6.QtWidgets import QApplication

from gui_v2 import main_window, run_coordinator, settings, skins, stats
from gui_v2 import web_data, web_window
from gui_v2.web_window import WebWindow
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])


def wait(until, ms=5000):
    end = time.monotonic() + ms / 1000
    while not until() and time.monotonic() < end:
        _app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
    return until()


# --- when it is used -----------------------------------------------------
@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr(web_window, "runtime", lambda: "159.0.1")
    monkeypatch.setattr(web_window, "_shift_held", lambda: False)
    monkeypatch.setattr(skins, "current_skin", lambda: "voxel")


def test_the_page_is_used(ready):
    assert web_window.usable()


def test_not_without_the_runtime(ready, monkeypatch):
    monkeypatch.setattr(web_window, "runtime", lambda: "")
    assert not web_window.usable()


def test_not_with_shift_held(ready, monkeypatch):
    monkeypatch.setattr(web_window, "_shift_held", lambda: True)
    assert not web_window.usable()


def test_not_in_the_legacy_look(ready, monkeypatch):
    monkeypatch.setattr(skins, "current_skin", lambda: skins.LEGACY)
    assert not web_window.usable()


def test_not_without_the_page(ready, monkeypatch):
    monkeypatch.setattr(web_window, "_PAGE", "nowhere.html")
    assert not web_window.usable()


def test_a_runtime_that_failed_is_tried_again_once_it_is_another(ready, monkeypatch):
    settings.save_section("ui", {"web_failed": "159.0.1"})
    assert not web_window.usable()
    monkeypatch.setattr(web_window, "runtime", lambda: "160.0.0")
    assert web_window.usable()


def test_prepare(monkeypatch):
    for name in ("QT_WEBVIEW_PLUGIN", "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"):
        monkeypatch.setenv(name, "")
    web_window.prepare()
    assert os.environ["QT_WEBVIEW_PLUGIN"] == "webview2"
    assert "--disable-lcd-text" in os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]


# --- the window ----------------------------------------------------------
class View:
    """Stands in for the web view and the page in it."""

    def __init__(self):
        self.box, self.got, self.rects = [], [], []

    def runJavaScript(self, script, back):
        if script == "HOST.take()":
            box, self.box = self.box, []
            back(json.dumps(box))
        elif script == "HOST.flush()":
            back(json.dumps(self.last))
        else:
            self.got.append(json.loads(script[len("HOST.push("):-1]))

    last = ()

    def hide(self):
        self.gone = True

    def deleteLater(self):
        pass

    def setGeometry(self, *a):
        self.rects.append(QRect(*a) if len(a) > 1 else a[0])

    def requestActivate(self):
        pass


class Coordinator(QObject):
    state_changed = Signal()

    def __init__(self, pages, parent):
        super().__init__(parent)

    def run_state(self):
        return {"running": "", "scheduler": False, "run": 0, "of": 0,
                "floor": 0, "pack": "", "phase": ""}

    def mute_hotkeys(self, on):
        pass


@pytest.fixture
def make(monkeypatch, tmp_path):
    monkeypatch.setattr(web_data, "log_path", lambda: str(tmp_path / "game.log"))
    monkeypatch.setattr(stats, "_STATS_PATH", str(tmp_path / "v2_stats.json"))
    monkeypatch.setattr(main_window, "_make_native", lambda win: None)
    monkeypatch.setattr(run_coordinator, "RunCoordinator", Coordinator)
    monkeypatch.setattr(WebWindow, "_real_open_page", WebWindow._open_page,
                        raising=False)
    monkeypatch.setattr(WebWindow, "_open_page",
                        lambda self: setattr(self, "_web", View()))
    quits = []
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: quits.append(1)))
    made = []

    def new():
        win = WebWindow(mode="init")
        win.quits = quits
        made.append(win)
        return win
    yield new
    for win in made:
        win._leaving = True
        destroy(win)


def report(win):
    win._web.box.append(["hello", ""])
    win._visited(QUrl("wb:1"))
    _app.processEvents()


def test_a_start(make):
    win = make()
    assert wait(lambda: win._main is not None)
    assert win._coordinator is None             # no hotkeys before the page
    report(win)
    assert win._coordinator is not None and not win._patience.isActive()
    assert win._on_splash
    win._web.box.append(["act", [1, "shown", ""]])
    win._visited(QUrl("wb:2"))
    assert wait(lambda: not win._on_splash)
    assert win.minimumWidth() == 960 + 2 * web_window._EDGE
    # The page fills the window up to the edge it is resized by.
    assert win._web.rects[-1].left() == web_window._EDGE


def test_a_page_that_reports_before_the_pages_are_built(make):
    win = make()
    assert wait(lambda: win._web is not None)
    win._web.box.append(["hello", ""])
    win._visited(QUrl("wb:1"))
    assert wait(lambda: win._coordinator is not None)


def test_other_addresses_are_no_messages(make):
    win = make()
    assert wait(lambda: win._main is not None)
    win._web.box.append(["hello", ""])
    win._visited(QUrl("file:///page.html"))
    assert win._coordinator is None


def test_no_page_opens_the_older_window(make, monkeypatch):
    opened = []

    class Older:
        def __init__(self, mode):
            opened.append(mode)

        def show(self):
            opened.append("shown")
    monkeypatch.setattr(web_window, "MainWindow", Older)
    monkeypatch.setattr(web_window, "runtime", lambda: "159.0.1")
    monkeypatch.setattr(web_window, "_PATIENCE_MS", 50)
    win = make()
    assert wait(lambda: opened == ["init", "shown"])
    assert settings.load_section("ui")["web_failed"] == "159.0.1"
    assert win._coordinator is None


def test_a_page_that_cannot_even_be_made_opens_the_older_window(make, monkeypatch):
    opened = []

    class Older:
        def __init__(self, mode):
            opened.append(mode)

        def show(self):
            opened.append("shown")
    monkeypatch.setattr(web_window, "MainWindow", Older)

    def broken(self):
        raise RuntimeError("no web view")
    monkeypatch.setattr(WebWindow, "_open_page", broken)
    make()
    assert wait(lambda: opened == ["init", "shown"])
    assert "web_failed" not in settings.load_section("ui")


# --- a page that dies ----------------------------------------------------
@pytest.fixture
def open_window(make):
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    win._on_splash = False
    return win


def test_the_page_keeps_its_room_beside_the_tabs(make):
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    assert wait(lambda: not win._on_splash)
    w, h = win.minimumWidth(), win.minimumHeight()
    rail, dock = web_window._RAIL, web_window._DOCK
    for tabs, least in (("Left", (w + rail, h)), ("Bottom", (w, h + dock)),
                        ("Right", (w + rail, h)), ("Top", (w, h))):
        settings.set_layout({"tabs": tabs})
        win._main.laid_out.emit()
        assert (win.minimumWidth(), win.minimumHeight()) == least


def test_a_page_whose_browser_ends_is_opened_again(open_window, monkeypatch):
    win, main, coordinator = open_window, open_window._main, open_window._coordinator
    main._on_view("stats-overall")
    was = win._web
    monkeypatch.setattr(win._browser, "gone", lambda window: True)
    win._look_after()
    assert was.gone and not main._live
    main.push(d={})                             # nothing goes to nobody
    assert wait(lambda: win._web is not None) and win._web is not was
    report(win)
    assert win._main is main and win._coordinator is coordinator
    assert {"mirror", "set", "lux", "schema", "queue"} <= set(win._web.got[0]["part"])
    assert main.view() == "stats-overall"


def test_a_page_that_does_not_answer_is_opened_again(open_window, monkeypatch):
    win, was, asked = open_window, open_window._web, []
    was.runJavaScript = lambda script, back: asked.append(script) or back("")
    for _ in range(web_window._SILENCE):
        win._ask()
        assert win._web is was
    win._ask()
    assert asked == ["1"] * web_window._SILENCE and win._web is None
    # The next one gets more time: the PC may just be slow.
    assert wait(lambda: win._web is not None)
    report(win)
    second = win._web
    second.runJavaScript = was.runJavaScript
    for _ in range(2 * web_window._SILENCE):
        win._ask()
    assert win._web is second


def test_a_page_that_answers_stays(open_window):
    win, was = open_window, open_window._web
    was.runJavaScript = lambda script, back: back(1.0)
    for _ in range(5 * web_window._SILENCE):
        win._ask()
        _app.processEvents()
    assert win._web is was and not win._lost


def test_a_page_stays_while_a_dialog_it_asked_for_is_open(open_window, monkeypatch):
    """The browser sends no further answer until its call for the last one
    is over. A dialog opened within that call would keep it from ending."""
    win, was, calls = open_window, open_window._web, []
    real = View.runJavaScript

    def run(self, script, back):
        if not calls:
            calls.append(script)
            try:
                back(1.0) if script == "1" else real(self, script, back)
            finally:
                calls.pop()
    monkeypatch.setattr(View, "runJavaScript", run)

    def dialog(_x):
        asked.append(list(calls))
        for _ in range(3 * web_window._SILENCE):
            win._ask()
            _app.processEvents()
    asked = []
    monkeypatch.setattr(win._main, "_on_dialog", dialog, raising=False)
    was.box.append(["dialog", ""])
    win._visited(QUrl("wb:3"))
    assert wait(lambda: asked)
    assert asked == [[]] and win._web is was and not win._lost


def test_a_minimised_page_is_not_asked(open_window, monkeypatch):
    win, asked = open_window, []
    win._web.runJavaScript = lambda script, back: asked.append(script)
    monkeypatch.setattr(win, "isMinimized", lambda: True)
    for _ in range(3 * web_window._SILENCE):
        win._ask()
    assert not asked and win._web is not None


def test_pages_that_keep_dying_get_a_pause(open_window, monkeypatch):
    win, pauses = open_window, []
    real = web_window.QTimer.singleShot
    monkeypatch.setattr(web_window.QTimer, "singleShot",
                        staticmethod(lambda ms, what: pauses.append(ms) or real(0, what)))
    monkeypatch.setattr(win._browser, "gone", lambda window: True)
    for _ in range(web_window._LOSSES):
        assert wait(lambda: win._web is not None)
        win._look_after()
    assert pauses[-web_window._LOSSES:] == [0] * (web_window._LOSSES - 1) + [web_window._PAUSE_MS]


def test_a_browser_that_dies_during_the_start(make, monkeypatch):
    """A few more tries first, then the older window, but not for good."""
    opened = []

    class Older:
        def __init__(self, mode):
            opened.append(mode)

        def show(self):
            opened.append("shown")
    monkeypatch.setattr(web_window, "MainWindow", Older)
    win = make()
    assert wait(lambda: win._main is not None)
    monkeypatch.setattr(win._browser, "gone", lambda window: True)
    for n in range(web_window._LOSSES):
        assert not opened and wait(lambda: win._web is not None)
        win._look_after()
    assert opened == ["init", "shown"]
    assert "web_failed" not in settings.load_section("ui")


def test_a_browser_that_dies_once_during_the_start(make, monkeypatch):
    win = make()
    assert wait(lambda: win._main is not None)
    monkeypatch.setattr(win._browser, "gone", lambda window: True)
    win._look_after()
    assert wait(lambda: win._web is not None) and win._patience.isActive()
    report(win)
    assert win._coordinator is not None and not win._patience.isActive()


def test_the_page_opens_at_the_place_it_was_at(open_window, monkeypatch):
    from PySide6 import QtWebView
    made = []

    class Settings:
        def setAttribute(self, *a):
            pass

    class Fake(QObject):
        urlChanged, loadingChanged = Signal(QUrl), Signal(object)

        def __init__(self):
            super().__init__()
            self.rects = []
            made.append(self)

        def settings(self):
            return Settings()

        def setUrl(self, url):
            self.url = url

        def setParent(self, _window):
            pass

        def setGeometry(self, *a):
            self.rects.append(QRect(*a) if len(a) > 1 else a[0])

        def show(self):
            pass

        def runJavaScript(self, script, back):
            pass
    monkeypatch.setattr(QtWebView, "QWebView", Fake)
    open_window._main._on_view("lux")
    open_window._real_open_page()
    assert made[0].url.fragment() == "lux" and made[0].url.fileName() == "index.html"
    assert made[0].rects[-1].left() == web_window._EDGE
    assert open_window._watch.isActive() and open_window._asking.isActive()


def test_the_process_behind_a_window_is_looked_up_once(monkeypatch):
    browser = web_window._Browser()
    assert not browser.gone(0) or browser._handle is None
    import subprocess
    import sys
    child = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    browser._handle = browser._kernel.OpenProcess(0x00100000, False, child.pid)
    monkeypatch.setattr(browser, "_find", lambda window: pytest.fail("known already"))
    assert not browser.gone(0)
    child.communicate(b"\n")
    assert browser.gone(0)
    browser.forget()
    assert browser._handle is None


def test_closing_saves_what_was_typed_last(make):
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    mirror = json.loads(json.dumps(win._main._shown))
    mirror["runs"] = 21
    win._web.last = [["state", [5, "mirror", mirror]]]
    win.close()
    assert wait(lambda: win.quits)
    assert settings.load_section("mirror")["run_count"] == 21


def test_closing_does_not_wait_for_a_page_that_hangs(make, monkeypatch):
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    monkeypatch.setattr(View, "runJavaScript", lambda self, script, back: None)
    monkeypatch.setattr(web_window, "_FAREWELL_MS", 30)
    win.close()
    assert wait(lambda: win.quits, 2000)


def test_a_dialog_blocks_the_page(make):
    from PySide6.QtCore import QEvent
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    win._web.got.clear()
    win.event(QEvent(QEvent.Type.WindowBlocked))
    win.event(QEvent(QEvent.Type.WindowUnblocked))
    assert [m["block"] for m in win._web.got if "block" in m] == [True, False]


def test_dragged_down_from_a_full_screen(make, monkeypatch):
    """The window gets its own size back, with the pointer where it was in
    the title bar, and then moves with it."""
    from PySide6.QtCore import QPoint
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    moves = []
    monkeypatch.setattr(WebWindow, "windowHandle", lambda self: type("H", (), {
        "startSystemMove": lambda _s: moves.append(win.isMaximized())})())
    own = win.size()
    win.showMaximized()
    assert wait(lambda: win.isMaximized())
    full = win.geometry()
    at = QPoint(full.x() + full.width() // 2, full.y() + 10)
    monkeypatch.setattr(web_window.QCursor, "pos", staticmethod(lambda: at))
    win._on_asked("drag")
    assert moves == [False] and win.size() == own
    assert abs(win.geometry().center().x() - at.x()) <= 1 and win.y() == full.y()
    # One that has its own size already only moves.
    was = win.geometry()
    win._on_asked("drag")
    assert moves == [False, False] and win.geometry() == was


def test_dragged_down_by_the_foot_of_the_tabs(make, monkeypatch):
    """The column on the left reaches lower than the window will."""
    from PySide6.QtCore import QPoint
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    assert wait(lambda: not win._on_splash)
    win.resize(win.minimumWidth(), 620)
    own = win.size()
    win.showMaximized()
    assert wait(lambda: win.isMaximized())
    at = QPoint(30, 1020)
    with monkeypatch.context() as m:
        m.setattr(WebWindow, "geometry", lambda self: QRect(0, 0, 1920, 1032))
        win.pull_down(at)
    assert win.size() == own and win.geometry().contains(at)


def test_its_size_may_come_back_later(make, monkeypatch):
    """As on Windows, where showNormal is not done when it returns."""
    from PySide6.QtCore import QPoint
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    own = win.size()
    win.showMaximized()
    assert wait(lambda: win.isMaximized())
    full = win.geometry()
    monkeypatch.setattr(WebWindow, "showNormal", lambda self: None)
    win.pull_down(QPoint(full.x() + full.width() // 4, full.y() + 10))
    assert win.size() == own
    assert win.x() == full.x() + full.width() // 4 - round(own.width() / 4)


def test_the_page_knows_when_the_window_fills_the_screen(make):
    win = make()
    assert wait(lambda: win._main is not None)
    report(win)
    win._web.got.clear()
    win.showMaximized()
    assert wait(lambda: win.isMaximized())
    win.showNormal()
    assert wait(lambda: not win.isMaximized())
    assert [m["full"] for m in win._web.got if "full" in m] == [True, False]
