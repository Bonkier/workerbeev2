# SPDX-License-Identifier: GPL-3.0-or-later
"""G Hub troubleshooting UI: the findings list shown in Settings, and the
dialog raised when a run cannot reach G Hub. Both render what
bridge.lghub_check.findings() concluded, as steps the user can follow."""

import logging
import os
import sys
import threading

from PySide6.QtCore import QObject, QThread, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSpacerItem,
    QVBoxLayout, QWidget,
)

from . import pixel_look as px
from .dialogs import FramelessDialog
from .theme import Colors, Sizing
from .widgets import GhostButton, PrimaryButton

_LEVEL_COLOR = {"fail": "ERROR", "warn": "WARNING", "ok": "SUCCESS",
                "info": "TEXT_PRIMARY"}

RUN_INTRO = (
    "Clicks and key presses go through G HUB. The connection to it failed, "
    "so the run didn't start.")
STARTUP_INTRO = "G HUB open but not detected. Follow debug steps below."
_TAIL = ("Still stuck? Press Copy report and paste it in the WorkerBee "
         "Discord.")

# One notification per session is enough: the launch check and a failed run
# would otherwise both raise it for the same cause.
_shown = False


def notification_shown() -> bool:
    return _shown


def _lghub_check():
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (base, os.path.join(base, "src")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from bridge import lghub_check
    return lghub_check


def level_color(level: str) -> str:
    return getattr(Colors, _LEVEL_COLOR.get(level, "WARNING"))


def headline(found: list) -> dict | None:
    """The finding that names the state: the first failure, else the first
    warning, else whatever is left."""
    for level in ("fail", "warn"):
        for f in found:
            if f["level"] == level:
                return f
    return found[0] if found else None


def is_bridge_failure(msg: str) -> bool:
    text = str(msg or "")
    return "Bridge initialization failed" in text or "BridgeError" in text


def bridge_error_line(msg: str) -> str:
    """The one line of a run warning that carries the bridge's own error and
    diagnose() string; the rest is traceback."""
    lines = [ln.strip() for ln in str(msg or "").splitlines() if ln.strip()]
    for ln in lines:
        if "Bridge initialization failed" in ln:
            return ln
    return lines[0] if lines else ""


def copy_report(report: dict) -> str:
    text = _lghub_check().format_report(report)
    QGuiApplication.clipboard().setText(text)
    return text


def diagnose() -> dict:
    """Open the bridge and report everything lghub_check can read. Blocks for
    as long as open() does, so never call it on the GUI thread."""
    check = _lghub_check()
    error, diag, b = "", "", None
    try:
        from bridge.bridge import Bridge
        b = Bridge(auto_open=False)
        b.open()
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    try:
        diag = b.diagnose() if b is not None else ""
    except Exception:
        diag = ""
    try:
        return check.collect(error, diag)
    except Exception as exc:
        logging.warning("LGHub diagnosis failed: %s", exc)
        return {}


class DiagnoseWorker(QObject):
    """diagnose() on a QThread, for the Check connection buttons."""

    done = Signal(dict)

    @Slot()
    def run(self):
        self.done.emit(diagnose())


class StartupCheck(QObject):
    """One look shortly after launch. G Hub open but refusing the bridge is
    the one state the user cannot see for themselves until a run fails on
    it, so it is raised straight away. G Hub simply not running is left
    alone: it may be started later, and open() can block without it."""

    problem = Signal(dict)

    def start(self):
        # A daemon thread, not a QThread: if open() hangs it must not hold
        # the app open at exit.
        threading.Thread(target=self._run, name="lghub-startup-check",
                         daemon=True).start()

    def _run(self):
        try:
            check = _lghub_check()
            if not check.lghub_running():
                return
            report = diagnose()
            if not report:
                return
            if report["bridge"].get("is_open") == "true":
                # One line in every log: what was connected to, and proof
                # that the versions can be read on this machine.
                logging.info(
                    "LGHub: connected. G HUB %s, driver %s.",
                    report.get("version") or "version unreadable",
                    ", ".join(check.driver_versions(report))
                    or "version unreadable")
                return
            for line in check.format_report(report).splitlines():
                logging.warning("LGHub: %s", line)
            self.problem.emit(report)
        except Exception as exc:
            logging.warning("LGHub startup check failed: %s", exc)


class FindingsView(QWidget):
    """Each finding as a coloured title, a line of why, and numbered steps."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._lead = ""
        self._col = QVBoxLayout(self)
        self._col.setContentsMargins(0, 0, 0, 0)
        self._col.setSpacing(Sizing.SPACE_LG)
        self.setVisible(False)

    def set_lead(self, text: str):
        self._lead = text

    def set_findings(self, found: list, rows: list | None = None,
                     above=None, button=None):
        while self._col.count():
            item = self._col.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        if self._lead:
            lead = QLabel(self._lead, self)
            lead.setWordWrap(True)
            self._col.addWidget(lead)
        extra = above(self) if above else None
        if extra is not None:
            self._col.addWidget(extra)
        for f in found:
            self._col.addWidget(self._block(f, button and button(f)))
        if rows and (found or self._lead):
            self._col.addWidget(self._checks(rows))
        self.setVisible(bool(found or self._lead))

    def _checks(self, rows: list) -> QWidget:
        """The facts behind the findings: each thing looked at and what it
        read, green when fine, red when it is part of the problem."""
        box = QWidget(self)
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(Sizing.SPACE_XS)
        col.addWidget(QLabel("WHAT WAS CHECKED", box,
                             objectName="sectionLabel"))
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(Sizing.SPACE_LG)
        grid.setVerticalSpacing(Sizing.SPACE_XXS)
        grid.setColumnStretch(1, 1)
        tone = {True: Colors.SUCCESS, False: Colors.ERROR,
                None: Colors.TEXT_SECONDARY}
        for i, (label, value, ok) in enumerate(rows):
            name = QLabel(label, box, objectName="inlineHint")
            grid.addWidget(name, i, 0)
            val = QLabel(str(value), box)
            val.setWordWrap(True)
            val.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            val.setStyleSheet(f"color: {tone[ok]};")
            grid.addWidget(val, i, 1)
        col.addLayout(grid)
        return box

    def _block(self, f: dict, fix=None) -> QWidget:
        box = QWidget(self)
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(Sizing.SPACE_XS)

        title = QLabel(f["title"], box, objectName="settingTitle")
        title.setWordWrap(True)
        title.setStyleSheet(f"color: {level_color(f['level'])};")
        col.addWidget(title)

        if f.get("detail"):
            detail = QLabel(f["detail"], box, objectName="inlineHint")
            detail.setWordWrap(True)
            col.addWidget(detail)

        for i, step in enumerate(f.get("steps") or [], 1):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(Sizing.SPACE_SM)
            num = QLabel(f"{i}.", box)
            num.setFixedWidth(20)
            num.setAlignment(Qt.AlignmentFlag.AlignRight
                             | Qt.AlignmentFlag.AlignTop)
            num.setStyleSheet(f"color: {Colors.ACCENT};")
            row.addWidget(num)
            text = QLabel(step, box)
            text.setWordWrap(True)
            text.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            text.setStyleSheet(f"color: {Colors.TEXT_PRIMARY};")
            row.addWidget(text, stretch=1)
            col.addLayout(row)
        if fix:
            b = GhostButton(fix[0], box)
            b.clicked.connect(fix[1])
            col.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        return box


class FindingsSheet(QWidget):
    """The same in two columns, as the pages have it: what is wrong and the
    steps on the left, what was checked on the right."""

    _TONES = {"fail": "r", "warn": "a", "ok": "w", "info": "w"}

    def __init__(self, lk, parent: QWidget | None = None, lead: str = ""):
        super().__init__(parent)
        self._look, self._lead = lk, lead
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(32)
        self._parts, self._names, self._pad = [], [], None
        for _ in range(2):
            part = px.Scroll(self, lk)
            row.addWidget(part)
            self._parts.append(part)

    def _column(self):
        host = QWidget()
        col = QVBoxLayout(host)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        return host, col

    def set_lead(self, text: str):
        self._lead = text

    def set_findings(self, found: list, rows: list | None = None,
                     above=None, button=None):
        """`above` makes a widget for the place under the lead, `button`
        gives a finding's own button as (its text, what a click calls).
        With nothing found, both columns hold what was checked."""
        host, col = self._column()
        lk = self._look
        self._names, self._pad = [], None
        rows = list(rows or [])
        lead = px.Words(self._lead, host, lk=lk) if self._lead else None
        if lead is not None:
            col.addWidget(lead)
            col.addSpacing(10)
        extra = above(host) if above else None
        if extra is not None:
            col.addWidget(extra)
            col.addSpacing(12)
        for n, f in enumerate(found):
            if n:
                col.addSpacing(14)
            col.addWidget(px.Words(f["title"], host, lk=lk, bold=True,
                                   tone=self._TONES.get(f["level"], "a")))
            if f.get("detail"):
                col.addSpacing(4)
                col.addWidget(px.Words(f["detail"], host, lk=lk))
            col.addSpacing(10)
            for i, step in enumerate(f.get("steps") or [], 1):
                line = QHBoxLayout()
                line.setSpacing(0)
                number = px.Words(str(i), host, lk=lk, bold=True, single=True)
                number.setFixedWidth(22)
                line.addWidget(number, 0, Qt.AlignmentFlag.AlignTop)
                line.addWidget(px.Words(step, host, lk=lk, pick=True), 1)
                col.addLayout(line)
                col.addSpacing(8)
            fix = button(f) if button else None
            if fix:
                b = px.Button(fix[0], host, False, lk)
                b.clicked.connect(fix[1])
                col.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        both = bool(rows and lead is not None and not found and extra is None)
        half = (len(rows) + 1) // 2 if both else 0
        if both:
            self._add_checks(host, col, rows[:half], True)
        col.addStretch(1)
        self._parts[0].set_body(host)

        host, col = self._column()
        if both:                            # level with the left column
            self._pad = (lead, QSpacerItem(0, 0))
            col.addSpacerItem(self._pad[1])
        self._add_checks(host, col, rows[half:], not both)
        col.addStretch(1)
        self._parts[1].set_body(host)

    def _add_checks(self, host, col, rows: list, headed: bool):
        lk = self._look
        if rows and headed:
            col.addWidget(px.Words("What was checked", host, tone="m",
                                   lk=lk, line=32, single=True))
        for label, value, ok in rows:
            bad = ok is False
            line = QHBoxLayout()
            line.setSpacing(0)
            name = px.Words(label, host, tone="m", lk=lk)
            self._names.append(name)
            line.addWidget(name, 0, Qt.AlignmentFlag.AlignTop)
            line.addWidget(px.Sign(
                "cross" if bad else "check" if ok else "eye", host,
                "r" if bad else "m", lk), 0, Qt.AlignmentFlag.AlignTop)
            line.addWidget(px.Words(str(value), host, "r" if bad else "w",
                                    lk=lk, pick=True), 1)
            col.addSpacing(2)
            col.addLayout(line)
            col.addSpacing(2)

    def fit(self, wide: int, most: int):
        """Take that width, and the height of the longer column up to
        `most`."""
        self.setFixedWidth(wide)
        for name in self._names:
            name.setFixedWidth(172 if wide >= 996 else 166)
        left = 560 if wide >= 996 else wide * 470 // 828
        if self._pad:
            left = (wide - 32) // 2
            lead, pad = self._pad
            pad.changeSize(0, lead.heightForWidth(left) + 10 + 32)
        widths = (left, wide - 32 - left)
        high = 0
        for part, w in zip(self._parts, widths):
            part.setFixedWidth(w)
            col = part.widget().layout()
            col.setContentsMargins(0, 0, 0, 0)
            need = part.body_height(w)
            part.set_bar(need > most)
            if need > most:                     # clear of the bar
                col.setContentsMargins(0, 0, 8, 0)
            high = max(high, need)
        self.setFixedHeight(max(24, min(high, most)))


class SheetDialog(FramelessDialog):
    """A dialog around such a sheet, with its buttons (text, what a click
    calls, whether it is the main one) at the foot."""

    def _build_sheet(self, lead: str, note: str, *buttons) -> list:
        if not self._look:
            return self._build_list(lead, note, *buttons)
        self._sheet = FindingsSheet(self._look, self._frame, lead)
        self.body.addWidget(self._sheet)
        return self._foot(*buttons, note=note)

    def _build_list(self, lead: str, note: str, *buttons) -> list:
        """The same in the legacy skin."""
        self.resize(660, 660)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        host = QWidget(scroll)
        host.setStyleSheet("background: transparent;")
        host_col = QVBoxLayout(host)
        host_col.setContentsMargins(0, 0, Sizing.SPACE_SM, 0)
        self._sheet = FindingsView(host)
        self._sheet.set_lead(lead)
        host_col.addWidget(self._sheet)
        host_col.addStretch(1)
        scroll.setWidget(host)
        self.body.addWidget(scroll, stretch=1)

        tail = QLabel(note, self, objectName="inlineHint")
        tail.setWordWrap(True)
        self.body.addWidget(tail)

        row = QHBoxLayout()
        row.setSpacing(Sizing.SPACE_SM)
        made = []
        for text, call, main in buttons:
            b = (PrimaryButton if main else GhostButton)(text, self)
            b.clicked.connect(call)
            made.append(b)
        for b in made:
            if not isinstance(b, PrimaryButton):
                row.addWidget(b)
        row.addStretch(1)
        for b in made:
            if isinstance(b, PrimaryButton):
                row.addWidget(b)
        self.body.addLayout(row)
        return made

    def _hold(self, button, other: str):
        """Keep room in `button` for the text it will show for a moment."""
        if self._look:
            button.hold(other)

    def _fit_sheet(self):
        """1080 wide where the screen has that, 912 below."""
        if not self._look:
            return
        edge = 2 * px.PixelPanel.EDGE
        room = self._room()
        wide = min(1080 if room.width() >= 1080 + edge else 912,
                   room.width() - edge)
        self._sheet.setFixedSize(wide - 84, 24)
        rest = self._needs(wide + edge) - 24
        self._sheet.fit(wide - 84, room.height() - rest)
        was = self.frameGeometry().center()
        self._fit(wide + edge)
        if self.isVisible():
            self._stay(was)

    def _stay(self, middle):
        """Another size, the same middle, as far as the screen allows."""
        box, room = self.frameGeometry(), self.screen().availableGeometry()
        box.moveCenter(middle)
        self.move(max(room.left(), min(box.left(), room.right() + 1 - box.width())),
                  max(room.top(), min(box.top(), room.bottom() + 1 - box.height())))


class LghubHelpDialog(SheetDialog):
    """Raised when a run cannot reach G Hub: what is wrong, the steps that
    fix it, and a report to paste into Discord if they do not."""

    def __init__(self, report: dict, parent: QWidget | None = None,
                 intro: str = RUN_INTRO):
        super().__init__("Logitech G HUB can't be reached", parent)
        self._report = report
        self._thread = None
        self._worker = None
        self._copy, self._again, _ = self._build_sheet(
            intro, _TAIL, ("Copy report", self._on_copy, False),
            ("Check again", self._check_again, False),
            ("Close", self.accept, True))
        self._hold(self._copy, "Copied")
        self._hold(self._again, "Checking...")
        self._render()

    def _render(self):
        check = _lghub_check()
        found = check.findings(self._report) if self._report else []
        found = [f for f in found if f["level"] != "ok"] or found
        if not found:
            found = [{
                "level": "fail", "title": "The connection to G HUB failed",
                "detail": "",
                "steps": ["Quit G HUB next to the clock and start it "
                          "again.", "Restart the PC."],
            }]
        rows = check.checks(self._report) if self._report else []
        self._sheet.set_findings(found, rows)
        self._fit_sheet()

    def _on_copy(self):
        if not self._report:
            return
        copy_report(self._report)
        self._copy.setText("Copied")
        QTimer.singleShot(1500, self,
                          lambda: self._copy.setText("Copy report"))

    def _check_again(self):
        if self._thread is not None:
            return
        self._again.setEnabled(False)
        self._again.setText("Checking...")
        self._thread = QThread(self)
        self._worker = DiagnoseWorker()
        self._worker.moveToThread(self._thread)
        self._worker.done.connect(self._on_checked)
        self._thread.started.connect(self._worker.run)
        self._thread.start()

    def _on_checked(self, report: dict):
        self._stop_thread()
        if report:
            self._report = report
            self._render()
        self._again.setEnabled(True)
        self._again.setText("Check again")

    def _stop_thread(self):
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait()
            self._thread.deleteLater()
        self._thread = None
        self._worker = None

    def done(self, result):
        self._stop_thread()
        super().done(result)


def show_lghub_help(parent, bridge_error: str = "", report: dict | None = None,
                    intro: str = RUN_INTRO):
    """Raise the notification. Pass the report when one is in hand; otherwise
    it is built from the error a failed run reported, without reopening the
    bridge (the error already carries its state)."""
    global _shown
    if report is None:
        try:
            report = _lghub_check().collect(bridge_error_line(bridge_error))
        except Exception as exc:
            logging.warning("LGHub diagnosis failed: %s", exc)
            report = {}
    _shown = True
    dlg = LghubHelpDialog(report, parent, intro)
    dlg.exec()
