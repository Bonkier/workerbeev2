# SPDX-License-Identifier: GPL-3.0-or-later
"""The main window as a page in Windows' own web view (Edge WebView2).

Splash, update check and resizing are the older window's. What follows the
splash is gui_v2/web/index.html instead of the Qt pages, with web_host.Pages
behind it. Where the web view is missing or does not show the page, the older
window opens instead. A page that dies later is opened again."""

import ctypes
import logging
import os
import sys
import time
from ctypes import wintypes

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QStackedWidget, QVBoxLayout, QWidget

from . import lang, pixel_look
from .main_window import _QWIDGETSIZE_MAX, MainWindow
from .settings import layout, load_section, save_section
from .splash import SplashWidget
from .theme import Sizing

_PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "index.html")
_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

_EDGE = 5               # px of the window around the page, to resize it by
_RAIL, _DOCK = 56, 44   # of the closed column of tabs, and of their row at the bottom
_HEAD_START_MS = 700    # for the browser, before the pages are built here
_PATIENCE_MS = 8000     # for the page to report once they are
_DRAWN_MS = 1500        # for it to draw itself after that
_FAREWELL_MS = 400      # for its last messages when the window closes
_LOOK_MS = 250          # between two looks for the browser's process
_ASK_MS = 1000          # and between two questions to the page
_SILENCE = 10           # questions without an answer until it counts as gone
_LOSSES = 5             # pages lost within a minute before the next one waits
_PAUSE_MS = 30000


def runtime() -> str:
    """Version of the installed WebView2 runtime, "" without one."""
    import winreg
    for root, base in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\"),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\"),
                       (winreg.HKEY_CURRENT_USER, "Software\\")):
        try:
            with winreg.OpenKey(root, base + _CLIENT) as key:
                version = str(winreg.QueryValueEx(key, "pv")[0])
        except OSError:
            continue
        if version and version != "0.0.0.0":
            return version
    return ""


def _shift_held() -> bool:
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x10) & 0x8000)


def _is_admin() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def usable() -> bool:
    """False for the legacy look, with Shift held at the start, without the
    runtime, and while the runtime is the one that failed last time."""
    from .skins import LEGACY, current_skin
    version = runtime()
    if (not version or current_skin() == LEGACY or _shift_held()
            or load_section("ui").get("web_failed") == version
            or not os.path.isfile(_PAGE)):
        return False
    try:
        from PySide6 import QtWebView  # noqa: F401
    except ImportError:
        return False
    return True


def prepare():
    """Before the QApplication is made."""
    os.environ["QT_WEBVIEW_PLUGIN"] = "webview2"
    # ClearType puts coloured fringes on pixel letters.
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--disable-lcd-text"
    if getattr(sys, "frozen", False):
        from wbcore.utils.datadir import wb_data_dir
        # Two browsers with different rights cannot share one folder.
        os.environ["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(
            wb_data_dir(), "WebView2_admin" if _is_admin() else "WebView2")


class _Browser:
    """The process behind the page. Overlays such as RivaTuner's hook into it,
    and now and then that takes it down, mostly two seconds after its start:
    it looks for a video decoder then and lets go of dxgi.dll again while the
    overlay is still busy with it."""

    def __init__(self):
        self._user = ctypes.WinDLL("user32")
        self._kernel = ctypes.WinDLL("kernel32")
        self._kernel.OpenProcess.restype = wintypes.HANDLE
        self._kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        self._kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self._handle = None

    def _find(self, window: int):
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def child(hwnd, _):
            pid = wintypes.DWORD()
            self._user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            if pid.value not in (0, os.getpid()):
                found.append(pid.value)
            return not found
        self._user.EnumChildWindows(wintypes.HWND(window), child, 0)
        if found:
            self._handle = self._kernel.OpenProcess(0x00100000, False, found[0])

    def gone(self, window: int) -> bool:
        if not self._handle:
            self._find(window)
            return False
        return self._kernel.WaitForSingleObject(self._handle, 0) == 0

    def forget(self):
        if self._handle:
            self._kernel.CloseHandle(self._handle)
        self._handle = None


class WebWindow(MainWindow):
    def _build_ui(self):
        root = QWidget(self)
        root.setObjectName("root")
        self.setCentralWidget(root)
        self._root = root
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self._stack = QStackedWidget(root)
        v.addWidget(self._stack, stretch=1)
        self._splash = SplashWidget(self._stack)
        self._splash.close_clicked.connect(self.close)
        self._stack.addWidget(self._splash)

        self._web = self._main = self._coordinator = None
        self._rung = self._begun = self._leaving = False
        self._waiting.add("web")
        self._patience = QTimer(self)
        self._patience.setSingleShot(True)
        self._patience.timeout.connect(self._unseen)
        self._browser, self._unanswered = _Browser(), 0
        self._lost, self._waited = [], False
        self._watch, self._asking = QTimer(self), QTimer(self)
        self._watch.setInterval(_LOOK_MS)
        self._watch.timeout.connect(self._look_after)
        self._asking.setInterval(_ASK_MS)
        self._asking.timeout.connect(self._ask)

    # --- the page ---------------------------------------------------------
    def _open_page(self):
        from PySide6.QtWebView import QWebView, QWebViewSettings
        # Until the page draws, the view shows this instead of white.
        os.environ["WEBVIEW2_DEFAULT_BACKGROUND_COLOR"] = (
            "FF" + pixel_look.look().k.lstrip("#").upper())
        self._web = web = QWebView()
        may = QWebViewSettings.WebAttribute
        for a in (may.JavaScriptEnabled, may.AllowFileAccess,
                  may.LocalContentCanAccessFileUrls):
            web.settings().setAttribute(a, True)
        web.urlChanged.connect(self._visited)
        web.loadingChanged.connect(lambda _i: self._begin())
        page = QUrl.fromLocalFile(_PAGE)
        if self._main is not None:
            page.setFragment(self._main.view())
        web.setUrl(page)
        # Straight into the window: a window container would first create one
        # more ordinary window (see main_window._make_native).
        web.setParent(self.windowHandle())
        w, h = self._page_size()
        # At its full size, but to the right of all the splash shows.
        web.setGeometry(w, 0, w, h)
        web.show()
        self._position_titlebar()
        self._watch.start()
        self._asking.start()

    def _page_size(self) -> tuple[int, int]:
        w, h = self._clamp_to_screen(Sizing.MAIN_W + 2 * _EDGE,
                                     Sizing.MAIN_H + 2 * _EDGE)
        return w - 2 * _EDGE, h - 2 * _EDGE

    def _run_js(self, script: str, back=None):
        """An answer is handled after the browser's own call: until that one
        is over it sends nothing else, however long a dialog stays open."""
        if self._web is not None:
            self._web.runJavaScript(script, lambda answer: back
                                    and QTimer.singleShot(0, lambda: back(answer)))

    def _visited(self, url: QUrl):
        if url.scheme() != "wb":
            return
        if self._main is None:
            self._rung = True
        else:
            self._main.ring()

    # --- a page that dies ---------------------------------------------------
    def _look_after(self):
        if not self._leaving and self._browser.gone(int(self.winId())):
            self._lose("its browser has ended")

    def _ask(self):
        if self._leaving or self._coordinator is None or self.isMinimized():
            return
        if self._unanswered >= _SILENCE * (1 + len(self._lost)):
            self._lose("it does not answer")
        else:
            self._unanswered += 1
            self._run_js("1", self._heard)

    def _heard(self, answer):
        if answer:
            self._unanswered = 0

    def _lose(self, why: str):
        """What is set is kept by the app, so a new page shows all of it. A
        run goes on meanwhile: the macro is not in the page."""
        logging.warning("window: the page is gone (%s) and opens again", why)
        self._watch.stop()
        self._asking.stop()
        self._browser.forget()
        self._unanswered = 0
        old, self._web = self._web, None
        if old is not None:
            old.hide()
            old.deleteLater()
        if self._main is not None:
            self._main.lost()
        now = time.monotonic()
        self._lost = [t for t in self._lost if now - t < 60] + [now]
        many = len(self._lost) >= _LOSSES
        if many and self._coordinator is None:
            self._give_up()
        else:
            QTimer.singleShot(_PAUSE_MS if many else 0, self._open_again)

    def _open_again(self):
        if self._leaving:
            return
        try:
            self._open_page()
        except Exception:
            logging.exception("window: no web view")
            QTimer.singleShot(_PAUSE_MS, self._open_again)
            return
        if self._begun and self._coordinator is None:
            self._patience.start(_PATIENCE_MS)

    def _unseen(self):
        """Nothing came from the page since the start."""
        if "update" in self._waiting:
            self._patience.start(500)       # it is being asked about
        elif not self._waited:
            self._waited = True
            self._lose("it did not report")
        else:
            version = runtime()
            logging.error("window: WebView2 %s does not show the page", version)
            if not _is_admin():
                save_section("ui", {**load_section("ui"), "web_failed": version})
            self._give_up()

    # --- starting ----------------------------------------------------------
    def _build_main(self):
        """The page starts loading first: the browser works on it in
        processes of its own while the settings are read here."""
        if not self._updating:
            self._splash.set_status("Loading pages", 30)
        try:
            self._open_page()
        except Exception:
            logging.exception("window: no web view")
            self._give_up()
            return
        QTimer.singleShot(_HEAD_START_MS, self._begin)

    def _begin(self):
        if not self._begun:
            self._begun = True
            super()._build_main()
            self._patience.start(_PATIENCE_MS)

    def _build_main_ui(self):
        from .web_host import Pages
        pages = Pages(self._run_js, self._root)
        pages.reported.connect(self._on_reported)
        pages.shown.connect(lambda: self._ready("web"))
        pages.window_asked.connect(self._on_asked)
        pages.dressed.connect(self._tint)
        pages.laid_out.connect(self._keep_room)
        self._main = pages
        self._tint()
        if self._rung:
            pages.ring()

    def _on_reported(self):
        """The page is there, so this window stays: now the part that runs
        the macro, with its hotkeys."""
        self._patience.stop()
        if not self._on_splash:
            self._focus_page()
        if self._coordinator is None:
            from .run_coordinator import RunCoordinator
            self._coordinator = RunCoordinator(self._main, self)
            self._main.bind(self._coordinator)
            QTimer.singleShot(_DRAWN_MS, lambda: self._ready("web"))

    def _give_up(self):
        """No page: the older window takes over. After a page that never
        showed it also does so at every start, until Windows has brought
        another version of the web view (see usable)."""
        if "update" in self._waiting:
            QTimer.singleShot(500, self._give_up)
            return
        logging.error("window: no page, the older window opens")
        lang.speak("en")                # the older window has no other
        older = MainWindow(mode="init")
        QApplication.instance()._wb_window = older
        older.show()
        self._leaving = True
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.close()

    def _tint(self):
        self._root.setStyleSheet(
            "#root { background: %s; }" % pixel_look.look().k)

    def _morph_to_main(self):
        self.setMinimumSize(0, 0)
        self.setMaximumSize(_QWIDGETSIZE_MAX, _QWIDGETSIZE_MAX)
        self._splash.stop_spinner()
        self._on_splash = False
        self._stack.hide()
        w, h = self._page_size()
        self.setGeometry(self._centered_rect(w + 2 * _EDGE, h + 2 * _EDGE))
        self._keep_room()
        self._position_titlebar()
        self._splash.deleteLater()
        self._focus_page()
        self._opened()

    # --- the window --------------------------------------------------------
    def _keep_room(self):
        """No smaller than a page and its tabs need."""
        tabs = layout()["tabs"]
        w = 960 + (_RAIL if tabs in ("Left", "Right") else 0)
        h = 600 + (_DOCK if tabs == "Bottom" else 0)
        self.setMinimumSize(w + 2 * _EDGE, h + 2 * _EDGE)

    def _position_titlebar(self):
        """The page has a title bar of its own; it fills the window."""
        if self._web is not None and not self._on_splash:
            m = 0 if self.isMaximized() else _EDGE
            self._web.setGeometry(self._root.rect().adjusted(m, m, -m, -m))

    def _focus_page(self):
        if self._web is not None and self.isActiveWindow():
            self._web.requestActivate()

    def _on_asked(self, what: str):
        if what == "drag":
            if self.isMaximized():
                self.pull_down(QCursor.pos())
            self.windowHandle().startSystemMove()
        elif what == "wmin":
            self.showMinimized()
        elif what == "wmax":
            if self.isMaximized():
                self.showNormal()
            else:
                self.showMaximized()
        elif what == "wclose":
            self.close()

    def event(self, event):
        kind = event.type()
        if kind in (QEvent.Type.WindowBlocked, QEvent.Type.WindowUnblocked):
            if getattr(self, "_main", None) is not None:
                self._main.block(kind == QEvent.Type.WindowBlocked)
        elif kind == QEvent.Type.WindowActivate and not self._on_splash:
            self._focus_page()
        return super().event(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._position_titlebar()
            if self._main is not None:
                self._main.rest(self.isMinimized())
                self._main.fills(self.isMaximized())

    def closeEvent(self, event):
        """What was typed last may still be in the page: it is asked for that
        before the window goes."""
        if (self._leaving or self._coordinator is None
                or QApplication.instance().isSavingSession()):
            super().closeEvent(event)
            return
        event.ignore()
        self._leaving = True
        self._run_js("HOST.flush()", self._farewell)
        QTimer.singleShot(_FAREWELL_MS, self._leave)

    def _farewell(self, text):
        self._main.flush(text)
        QTimer.singleShot(0, self._leave)

    def _leave(self):
        self.close()
        # A quit() that led here was refused by the first close.
        QApplication.instance().quit()
