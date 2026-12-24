# SPDX-License-Identifier: GPL-3.0-or-later
"""The window that opens when a run gets into trouble, and the debug tool
under Settings > Debug. What they know is in wbcore/utils/doctor.py, what the
tool can change in wbcore/utils/repairs.py."""
import ctypes
import logging
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import pixel_look as px
from .dialogs import ChoiceDialog, ask_choice, keep_behind_game, show_notice
from .lghub_help import SheetDialog
from .theme import Colors

_TAIL = "Still stuck? Press Copy report and paste it in the WorkerBee Discord."
FLAG = "--debug-tool"

_ORDER = {"fail": 0, "warn": 1, "info": 2, "ok": 3}


def _doctor():
    from wbcore.utils import doctor
    return doctor


def _repairs():
    from wbcore.utils import repairs
    return repairs


def _facts(running: bool, **more) -> dict:
    from .settings import load_section
    from .settings_page import discord_bot
    from .splash import _read_version
    app = load_section("app_settings") or {}
    return _doctor().gather(
        running=running, version="v" + _read_version().lstrip("v"),
        dxgi=bool(app.get("dxgi_capture", True)),
        discord=getattr(discord_bot(), "state", None), **more)


def _newer():
    """The version of a newer release, or None."""
    from . import updater
    from .splash import _read_version
    try:
        found = updater.check_latest_release()["version"]
        return "v" + found if updater.is_newer(found, _read_version().lstrip("v")) else None
    except Exception as exc:
        logging.debug("Debug tool: no answer about updates: %s", exc)
        return None


def _shape(facts: dict):
    """The finding about a game window that is not 16:9, or None."""
    from . import resolution_help as size
    window, host = facts["game"].get("window"), facts.get("host")
    if not window or size.is_16_9(*window[2:]):
        return None
    shown = [{"index": i, "width": d["width"], "height": d["height"], "primary": d["primary"]}
             for i, d in enumerate(facts["displays"] or [], 1)]
    found = size.findings(size.collect(window[2], window[3], shown))
    steps = [s for s in found["steps"] if not s.startswith("Stop the run")]
    return _doctor().finding(
        "shape", "warn", "The game's window isn't 16:9: %d x %d" % window[2:], found["detail"],
        steps, "resolution" if facts.get("plan") else None)


def findings(facts: dict, trouble: dict | None = None) -> list:
    """Everything that is wrong, the worst first. With a run's trouble at
    hand, what was off about the button it was looking for as well."""
    doctor = _doctor()
    found = doctor.review(facts)
    shape = _shape(facts)
    if shape:
        found.append(shape)
    if trouble:
        known = {row["key"] for row in found}
        found += [row for row in doctor.explain(trouble, facts)
                  if row["key"] not in known and row["key"] != trouble["kind"]]
    return sorted(found, key=lambda row: _ORDER.get(row["level"], 1))


# --- pictures --------------------------------------------------------------------

def _image(bgr) -> QImage:
    high, wide = bgr.shape[:2]
    return QImage(bgr.tobytes(), wide, high, 3 * wide, QImage.Format.Format_BGR888).copy()


class _Shot(QWidget):
    """A piece of a picture in a frame."""

    def __init__(self, image: QImage, size: QSize, frame: str, ground: str, parent=None):
        super().__init__(parent)
        self._image, self._frame, self._ground = image, QColor(frame), QColor(ground)
        self.setFixedSize(size)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), self._frame)
        inside = self.rect().adjusted(2, 2, -2, -2)
        p.fillRect(inside, self._ground)
        size = self._image.size()
        if size.width() > inside.width() or size.height() > inside.height():
            size.scale(inside.size(), Qt.AspectRatioMode.KeepAspectRatio)
        at = QRect(0, 0, size.width(), size.height())
        at.moveCenter(inside.center())
        p.drawImage(at, self._image)
        p.end()


def _pictures(trouble: dict, frame) -> list:
    """[(caption, picture)]: the button a run was looking for and what the
    game shows in its place, or just the screen it got stuck on."""
    doctor = _doctor()
    row = doctor.the_button(trouble)
    wanted = doctor.picture(row["path"]) if row and row.get("path") else None
    if frame is None:
        return []
    if wanted is None:
        return [("What's on the screen", _image(frame))]
    high, wide = wanted.shape[:2]
    if row.get("box") and (row.get("score") or 0) >= 0.6:
        x, y, w, h = row["box"]
        x, y, w, h = x - 16, y - 10, w + 32, h + 20
    else:
        x, y, w, h = row.get("region") or (0, 0, 1920, 1080)
    x, y = max(0, int(x)), max(0, int(y))
    there = frame[y:y + int(h), x:x + int(w)]
    return [("What WorkerBee looks for", _image(wanted)),
            ("What the game shows", _image(there))]


def _picture_row(trouble: dict, frame, lk, host) -> QWidget | None:
    shots = _pictures(trouble, frame)
    if not shots:
        return None
    size = QSize(264, 104) if len(shots) > 1 else QSize(300, 170)
    ink, ground = (lk.m, lk.d) if lk else (Colors.ACCENT_MUTED, Colors.BG_BASE)
    box = QWidget(host)
    line = QHBoxLayout(box)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(16)
    for caption, image in shots:
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(px.Words(caption, box, tone="m", lk=lk, single=True) if lk
                      else QLabel(caption, box, objectName="inlineHint"))
        col.addWidget(_Shot(image, size, ink, ground, box))
        line.addLayout(col)
    line.addStretch(1)
    return box


# --- the windows ------------------------------------------------------------------

class _Window(SheetDialog):
    """What the two have in common: findings and the report."""

    def _keep(self, facts: dict, found: list, trouble: dict | None):
        self._all, self._found, self._trouble = facts, found, trouble

    def _on_copy(self):
        QGuiApplication.clipboard().setText(
            _doctor().report(self._all, self._found, self._trouble))
        self._copy.setText("Copied")
        QTimer.singleShot(1500, self, lambda: self._copy.setText("Copy report"))


class DebugPopup(_Window):
    """Why a run got stuck or ended, with what the user can do about it."""

    def __init__(self, trouble: dict, facts: dict, parent: QWidget | None, open_tool):
        doctor = _doctor()
        title, text = doctor.head(trouble)
        super().__init__(title, parent)
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.kind = trouble["kind"]
        self._keep(facts, doctor.explain(trouble, facts), trouble)
        self._open_tool = open_tool
        buttons = [("Run debug tool", self._on_tool, True), ("Copy report", self._on_copy, False)]
        if trouble.get("raw"):
            buttons.append(("Show picture file", self._on_file, False))
        made = self._build_sheet(text, _TAIL, *buttons, ("Close", self.accept, False))
        self._copy = made[1]
        self._hold(self._copy, "Copied")
        self._sheet.set_findings(
            self._found, doctor.rows(facts), above=lambda host: _picture_row(
                trouble, facts.get("_frame"), self._look, host))
        self._fit_sheet()

    def _on_tool(self):
        self.accept()
        self._open_tool(self._trouble)

    def _on_file(self):
        import subprocess
        subprocess.Popen('explorer.exe /select,"%s"' % os.path.normpath(self._trouble["raw"]))


def _on_thread(job, tell, name: str):
    """Run `job` on a thread of its own; the signal `tell` brings back what it
    returned, or the error it ended in. Connect it to a method of a QObject:
    only those are called on the window's thread."""
    def go():
        try:
            out = job()
        except Exception as exc:
            logging.exception("%s", name)
            out = exc
        try:
            tell.emit(out)
        except RuntimeError:
            pass                            # closed meanwhile
    threading.Thread(target=go, name=name, daemon=True).start()


class _Opener(QObject):
    """Looks into a run's trouble, then opens the popup."""

    ready = Signal(object)

    def __init__(self, parent, trouble, running, open_tool, done):
        super().__init__(parent)
        self._window, self._trouble, self._running = parent, trouble, running
        self._open_tool, self._done = open_tool, done
        self.kind, self.called_off = trouble["kind"], False
        self.ready.connect(self._show)
        _on_thread(self._look, self.ready, "debug-popup")

    def _look(self) -> dict:
        doctor, facts = _doctor(), _facts(running=True)
        raw = self._trouble.get("raw")
        shot = doctor.picture(raw) if raw else None
        facts["_frame"] = None if shot is None else doctor.as_full_hd(shot)
        facts["custom"] = facts.get("custom") or doctor.marked(facts)
        return facts

    def _show(self, facts):
        self.deleteLater()
        if self.called_off:
            return
        try:
            if not isinstance(facts, dict):
                raise facts
            popup = DebugPopup(self._trouble, facts, self._window, self._open_tool)
        except Exception:
            logging.exception("Debug popup")
            if not self._running:
                show_notice(self._window, self._trouble.get("text")
                            or ". ".join(_doctor().head(self._trouble)))
            return
        if self._running:
            popup.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            popup.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
        popup.show()
        if self._running:
            keep_behind_game(popup)
        self._done(popup)


def show_popup(parent, trouble: dict, running: bool, open_tool, done) -> QObject:
    """Look into it, then open the popup and give it to `done`. While a run
    plays, it takes no focus and stays under the game."""
    return _Opener(parent, trouble, running, open_tool, done)


class _KeepDialog(ChoiceDialog):
    """"Keep this resolution?", answered by itself after 15 seconds."""

    def __init__(self, parent):
        super().__init__("Keep this resolution?",
                         "Without an answer, it changes back in a few seconds.",
                         "Keep it", "Change it back", parent)
        QTimer.singleShot(15000, self, self.reject)


class DebugTool(_Window):
    """Looks for everything that is known to break runs, and fixes it when
    WorkerBee runs as administrator."""

    seen = Signal()                         # the picture is taken
    looked = Signal(object)
    worked = Signal(object)

    def __init__(self, coordinator, parent: QWidget | None, trouble: dict | None = None):
        super().__init__("Debug tool", parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._coord = coordinator
        self._can = _doctor().is_admin()
        self._keep({"game": {}, "displays": []}, [], trouble)
        self._todo, self._said, self._busy = [], [], False
        self._row = self._undo = None
        self._tried, self._failed = set(), set()    # by its button: at all, in vain
        self._main_button, self._again, self._copy, _close = self._build_sheet(
            "", _TAIL,
            ("Start fixing" if self._can else "Restart as administrator", self._on_main, True),
            ("Check again", self.check, False), ("Copy report", self._on_copy, False),
            ("Close", self.accept, False))
        self._hold(self._copy, "Copied")
        self._hold(self._again, "Checking...")
        self.looked.connect(self._on_looked)
        self.worked.connect(self._on_worked)
        self.seen.connect(self._to_front)
        self._show("One moment, the game and the PC are being checked.")
        QTimer.singleShot(250, self, self.check)

    # --- looking
    def _show(self, lead: str):
        self._sheet.set_lead(lead)
        # A button says it all; the steps by hand come out when it failed.
        shown = [dict(row, steps=[]) if self._fix_button(row) and row["key"] not in self._failed
                 else row for row in self._found]
        self._sheet.set_findings(
            shown, _doctor().rows(self._all) if "app" in self._all else None,
            button=self._fix_button)
        self._main_button.setVisible(any(self._fixes(row) for row in self._found))
        for b in (self._main_button, self._again, self._copy):
            b.setEnabled(not self._busy)
        self._fit_sheet()

    def check(self):
        if self._busy:
            return
        self._busy = True
        self._again.setText("Checking...")
        self._again.setEnabled(False)
        _on_thread(self._look_at_all, self.looked, "debug-tool")

    def _look_at_all(self):
        """On the thread: the game comes to the front while its picture is
        read, so that nothing of this program is in it."""
        doctor, repairs = _doctor(), _repairs()
        game = doctor._read_game({})
        if game.get("window"):
            repairs.to_front(game["hwnd"])
            time.sleep(0.9)
        facts = _facts(running=False)
        self.seen.emit()
        from .lghub_help import diagnose
        facts["bridge"], facts["newer"] = diagnose() or None, _newer()
        try:
            facts["plan"] = repairs.plan_size(facts)
        except Exception as exc:
            logging.debug("Debug tool: no plan for the size: %s", exc)
        return facts

    def _to_front(self):
        self.raise_()
        self.activateWindow()
        _repairs().to_front(int(self.winId()))

    def _on_looked(self, out):
        self._busy = False
        self._again.setText("Check again")
        if isinstance(out, dict):
            self._all, self._found = out, findings(out, self._trouble)
            for name in self._tried:
                if name in {row["key"] for row in self._found}:
                    self._failed.add(name)
            self._tried = set()
            for line in _doctor().report(out, self._found).splitlines():
                if line:
                    logging.info("Debug tool: %s", line)
            self._show(self._sum_up())
        else:
            self._show("The check didn't finish. Press Check again, or Copy report and paste "
                       "it in the WorkerBee Discord.")

    def _sum_up(self) -> str:
        said, self._said = " ".join(self._said), []
        bad = [row for row in self._found if row["level"] in ("fail", "warn")]
        if not bad:
            text = ("Nothing serious, but have a look at this:" if self._found else
                    "Everything looks fine. If a run still gets stuck, a window opens that "
                    "shows why.")
        else:
            text = "One thing to look at." if len(bad) == 1 else "%d things to look at." % len(bad)
            fixable = sum(self._fixes(row) for row in bad)
            if fixable and not self._can:
                text += " After a restart as administrator, WorkerBee can fix %s." % (
                    "it" if len(bad) == 1 else "all of them" if fixable == len(bad)
                    else "%d of them" % fixable)
            elif fixable:
                text += (" Press the button to fix it." if len(bad) == 1 else
                         " The ones with a button can be fixed right here.")
        return (said + " " + text).strip()

    # --- fixing
    def _fixes(self, row: dict) -> bool:
        return row.get("fix") in _repairs().FIXES and row["fix"] not in _repairs().BY_HAND

    def _fix_button(self, row: dict):
        fix = _repairs().FIXES.get(row.get("fix"))
        if not fix or not (self._can or row["fix"] in ("as_admin", "update")):
            return None
        return fix[0], lambda: self._fix([row])

    def _on_main(self):
        if self._can:
            self._fix([row for row in self._found if self._fixes(row)])
        else:
            self._as_admin()

    def _as_admin(self):
        if restart_as_admin(self._coord.window()):
            self.accept()
        else:
            self._show("The restart as administrator didn't work. The steps below still fix "
                       "things by hand.")

    def _fix(self, rows: list):
        if self._busy or not rows:
            return
        special = {"as_admin": self._as_admin, "update": self._update}
        if len(rows) == 1 and rows[0]["fix"] in special:
            special[rows[0]["fix"]]()
            return
        self._todo = list(rows)
        self._next()

    def _update(self):
        self.accept()
        self._coord.update_now()

    def _next(self):
        """One fix after the other, then a new look at everything."""
        if not self._todo:
            self._busy = False
            self.check()
            return
        row = self._todo.pop(0)
        name = row["fix"]
        label, call, said = _repairs().FIXES[name]
        logging.info("Debug tool: %s (%s)", label, row["title"])
        self._busy = True
        self._tried.add(row["key"])
        for b in (self._main_button, self._again, self._copy):
            b.setEnabled(False)
        if name == "dxgi_on":
            self._coord.set_dxgi(True)
            self._fixed(row, None)
        elif name == "resolution":
            self._resize(row)
        else:
            self._work_on(row, lambda: call(self._all))

    def _work_on(self, row: dict, job):
        self._row = row
        _on_thread(job, self.worked, "debug-tool")

    def _on_worked(self, out):
        self._fixed(self._row, out)

    def _fixed(self, row: dict, problem):
        _label, _call, said = _repairs().FIXES[row["fix"]]
        if problem:
            text = problem if isinstance(problem, str) else ""
            self._said.append(text or "That didn't work. The steps below do it by hand.")
        else:
            self._said.append(said)
        if row["fix"] in _repairs().SLOW:
            self._busy, self._todo = False, []
            self._found = [r for r in self._found if r is not row]
            self._show(self._said.pop())
            return
        self._next()

    def _resize(self, row: dict):
        kind, size = self._all["plan"]
        repairs = _repairs()
        if kind == "window":
            self._work_on(row, lambda: repairs.resize_game(self._all, size))
            return
        name = self._all["host"]["name"]
        if not repairs.set_display(name, size):
            self._fixed(row, "The display didn't take the new resolution.")
            return
        self._undo = lambda: repairs.old_display(name)
        QTimer.singleShot(800, self, lambda: self._ask_keep(row, name, size))

    def _ask_keep(self, row: dict, name: str, size):
        kept = _KeepDialog(self).exec()
        undo, self._undo = self._undo, None
        if kept:
            _repairs().set_display(name, size, keep=True)
            self._fixed(row, None)
        elif undo:
            undo()
            self._fixed(row, "The old resolution is back.")

    def done(self, code: int):
        """Closed before the answer: the old resolution comes back."""
        undo, self._undo = self._undo, None
        if undo:
            undo()
        super().done(code)


# --- as administrator ----------------------------------------------------------------

def restart_as_admin(window, shell=None) -> bool:
    """Start WorkerBee again with those rights, straight into the debug tool,
    and close this one. False when Windows or the user said no."""
    if getattr(sys, "frozen", False):
        exe, rest = sys.executable, []
    else:
        exe = sys.executable
        rest = ['"%s"' % os.path.abspath(sys.argv[0])]
    folder = os.path.dirname(os.path.abspath(exe if not rest else sys.argv[0]))
    shell = shell or ctypes.windll.shell32.ShellExecuteW
    answer = shell(None, "runas", exe, " ".join(rest + [FLAG, "--no-update-check"]), folder, 1)
    if int(answer or 0) <= 32:
        logging.info("Debug tool: no restart as administrator (%s)", answer)
        return False
    logging.info("Debug tool: WorkerBee restarts as administrator")
    QTimer.singleShot(0, window, window.close)
    return True


def ask_admin(parent) -> str | None:
    """"primary" to restart, "secondary" to only check, None to leave it."""
    return ask_choice(
        parent, "Checking works like this. But to fix things, Windows wants WorkerBee to run "
        "as administrator.\n\nRestart that way? All settings stay as they are.", "Run as administrator?", "Restart as administrator", "Just check")


def open_tool(coordinator, trouble: dict | None = None, tries: int = 0):
    """The debug tool, once no run is in its way and the user has said
    whether it may fix things."""
    window = coordinator.window()
    if coordinator.busy():
        if tries == 0:
            if ask_choice(window, "The debug tool needs the game for itself, and a run is on.",
                          "Stop the run?", "Stop the run", "Not now") != "primary":
                return None
            coordinator.stop_everything()
        if tries < 60:
            QTimer.singleShot(250, window, lambda: open_tool(coordinator, trouble, tries + 1))
        return None
    if not _doctor().is_admin():
        answer = ask_admin(window)
        if answer is None or answer == "primary" and restart_as_admin(window):
            return None
    tool = DebugTool(coordinator, window, trouble)
    tool.open()
    return tool
