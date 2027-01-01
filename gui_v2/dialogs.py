# SPDX-License-Identifier: GPL-3.0-or-later
"""Dialogs drawn in the app's own chrome.

The main window is frameless, so a dialog wearing the operating system's
title bar reads as a different program popping up over it. FramelessDialog
gives error and notice popups the same edge, title face and close button as
the window they belong to."""

import logging

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from . import pixel_look as px
from .lang import tr
from .theme import Colors, Sizing
from .widgets import GhostButton, PrimaryButton


def _voxel() -> bool:
    try:
        from .skins import is_voxel
        return is_voxel()
    except Exception:
        return False


class FramelessDialog(QDialog):
    """A modal dialog with no OS title bar: a panel with its own edge, a
    header that carries the title and a close button, and dragging by that
    header. Subclasses add their content to `self.body`."""

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("WorkerBee")            # taskbar / alt-tab only
        self.setWindowFlags(Qt.WindowType.Dialog
                            | Qt.WindowType.FramelessWindowHint)
        # Translucent so the corners the edge leaves open (or, in the legacy
        # skin, rounds off) are not squared off by an opaque window behind.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self._look = px.look(fresh=True) if _voxel() else None
        if self._look:
            self._build_pixel(title)
        else:
            self._build_legacy(title)

    # --- the look of the pages
    def _build_pixel(self, title: str):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._frame = px.PixelPanel(self, self._look)
        outer.addWidget(self._frame)
        n = px.PixelPanel.EDGE
        col = QVBoxLayout(self._frame)
        col.setContentsMargins(n + 48, n + 22, n + 36, n + 24)
        col.setSpacing(10)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 14, 0)    # clear of the cross
        self._header = px.Words(title, self._frame, size=40, bold=True,
                                line=44, lk=self._look)
        self._frame.set_title(self._header)
        head.addWidget(self._header, 1)
        col.addLayout(head)
        self._cross = px.CloseButton(self._frame, self._look)
        self._cross.setObjectName("titleBarBtnClose")
        self._cross.setToolTip(tr("Close"))
        self._cross.clicked.connect(self.reject)
        self._main = None
        self.body = col

    def _foot(self, *buttons, note: str | None = None) -> list:
        """The last row: the buttons (text, what a click calls, whether it
        is the main one), at the right with a note before them, or at the
        left without one. Where long words leave it hardly any room, the
        note goes above them."""
        self.body.addSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(10)
        out = []
        for text, call, main in buttons:
            b = px.Button(text, self._frame, main, self._look)
            b.clicked.connect(call)
            if main:
                self._main = b
            out.append(b)
        if note:
            words = px.Words(note, self._frame, tone="m", lk=self._look)
            room = 828 - sum(b.sizeHint().width() + 10 for b in out)
            if room < 60 or len(words.lines(room)) > 4:
                self.body.addWidget(words)
                note = ""
            else:
                row.addWidget(words, 1, Qt.AlignmentFlag.AlignVCenter)
        if note == "":
            row.addStretch(1)
        for b in out:
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        if note is None:
            row.addStretch(1)
        self.body.addLayout(row)
        return out

    def _room(self) -> QSize:
        """What of the screen the dialog may take."""
        parent = self.parentWidget()
        screen = (parent.screen() if parent is not None else None
                  ) or self.screen() or QGuiApplication.primaryScreen()
        size = screen.availableGeometry().size()
        return QSize(max(320, size.width() - 32), max(240, size.height() - 32))

    def _needs(self, width: int) -> int:
        """The height the text needs at that width, frame included."""
        for part in (self._frame, self):
            part.layout().invalidate()
            part.layout().activate()
        return self.layout().totalHeightForWidth(width)

    def _fit(self, width: int):
        """That width, frame included, and the height the text needs."""
        room = self._room()
        width = min(width, room.width())
        self.setFixedWidth(width)
        self.setFixedHeight(min(self._needs(width), room.height()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._look:
            n = px.PixelPanel.EDGE
            self._cross.move(self.width() - n - self._cross.width(), n)
            self._cross.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        if self._look and self._main is not None:
            self._main.setFocus()

    # --- the legacy skin
    def _build_legacy(self, title: str):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._frame = QFrame(self)
        self._frame.setObjectName("dialogFrame")
        self._frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer.addWidget(self._frame)

        self._frame.setStyleSheet(
            "QFrame#dialogFrame { background-color: %s; border: 1px solid %s;"
            " border-radius: %dpx; }" % (
                Colors.BG_RAISED, Colors.ACCENT_MUTED, Sizing.RADIUS_LG))

        col = QVBoxLayout(self._frame)
        col.setContentsMargins(Sizing.SPACE_XL, Sizing.SPACE_MD,
                               Sizing.SPACE_XL, Sizing.SPACE_LG)
        col.setSpacing(Sizing.SPACE_MD)

        self._header = QWidget(self._frame)
        head = QHBoxLayout(self._header)
        head.setContentsMargins(0, Sizing.SPACE_SM, 0, 0)
        head.setSpacing(Sizing.SPACE_MD)
        head.addWidget(QLabel(title, self._header, objectName="dialogTitle"))
        head.addStretch(1)
        from .main_window import _WinButton
        close = _WinButton("close", chr(0x2715), self._header)
        close.setObjectName("titleBarBtnClose")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setToolTip("Close")
        close.clicked.connect(self.reject)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        col.addWidget(self._header)

        self.body = col

    # The header is the drag handle, as a title bar would be.
    def _on_header(self, point) -> bool:
        point = self._frame.mapFrom(self, point)
        if self._look:
            return 0 <= point.y() <= self._header.geometry().bottom()
        return self._header.geometry().contains(point)

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self._on_header(event.position().toPoint())):
            handle = self.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)


class NoticeDialog(FramelessDialog):
    """A message with an OK button: the frameless stand-in for a message box.
    Long text (a traceback) scrolls instead of stretching the dialog."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None):
        super().__init__(title, parent)
        self._text = str(text or "")
        if self._look:
            self._build_notice()
        else:
            self._build_legacy_notice()

    def _build_notice(self):
        wide = min(648, self._room().width())
        n = px.PixelPanel.EDGE
        inside = wide - 2 * n - 48 - 36
        box = px.Scroll(self._frame, self._look, fill=self._look.d)
        host = QWidget()
        col = QVBoxLayout(host)
        col.setContentsMargins(14, 12, 14, 12)
        col.setSpacing(0)
        col.addWidget(px.Words(self._text, host, lk=self._look, pick=True))
        col.addStretch(1)
        box.set_body(host)
        # As high as the text, up to twenty lines or the screen's end.
        most = min(24 * 20 + 24, self._room().height() - 180)
        high = box.body_height(inside)
        box.set_bar(high > most)
        box.setFixedHeight(min(high, most))
        self.body.addWidget(box)
        self._copy, _ = self._foot(("Copy", self._on_copy, False),
                                   ("OK", self.accept, True), note="")
        self._fit(wide)

    def _build_legacy_notice(self):
        self.setMinimumWidth(460)
        label = QLabel(self._text, self._frame)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setStyleSheet(f"color: {Colors.TEXT_PRIMARY};"
                            " background: transparent;")
        label.setAlignment(Qt.AlignmentFlag.AlignLeft
                           | Qt.AlignmentFlag.AlignTop)

        scroll = QScrollArea(self._frame)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        host = QWidget(scroll)
        host.setStyleSheet("background: transparent;")
        host_col = QVBoxLayout(host)
        host_col.setContentsMargins(0, 0, Sizing.SPACE_SM, 0)
        host_col.addWidget(label)
        host_col.addStretch(1)
        scroll.setWidget(host)
        # Grow with the message up to a point, then scroll.
        lines = self._text.count("\n") + 1 + len(self._text) // 70
        scroll.setMinimumHeight(min(320, max(60, lines * 18)))
        self.body.addWidget(scroll, stretch=1)

        row = QHBoxLayout()
        row.setSpacing(Sizing.SPACE_SM)
        self._copy = GhostButton("Copy", self._frame)
        self._copy.clicked.connect(self._on_copy)
        row.addWidget(self._copy)
        row.addStretch(1)
        ok = PrimaryButton("OK", self._frame)
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(ok)
        self.body.addLayout(row)

    def _on_copy(self):
        QGuiApplication.clipboard().setText(self._text)
        self._copy.setText("Copied")
        QTimer.singleShot(1500, self, lambda: self._copy.setText("Copy"))


class ChoiceDialog(FramelessDialog):
    """A question with two answers: the primary one accepts, the other
    rejects. Closing the dialog is neither."""

    def __init__(self, title: str, text: str, primary: str, secondary: str,
                 parent: QWidget | None = None):
        super().__init__(title, parent)
        self.choice = None
        if self._look:
            for part in tr(str(text or "")).split("\n\n"):
                self.body.addWidget(px.Words(part, self._frame,
                                             lk=self._look))
            self._foot((primary, self._primary, True),
                       (secondary, self._secondary, False))
            self._fit(648)
            return
        self.setMinimumWidth(460)
        label = QLabel(str(text or ""), self._frame)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setStyleSheet(f"color: {Colors.TEXT_PRIMARY};"
                            " background: transparent;")
        self.body.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(Sizing.SPACE_SM)
        other = GhostButton(secondary, self._frame)
        other.clicked.connect(self._secondary)
        row.addWidget(other)
        row.addStretch(1)
        main = PrimaryButton(primary, self._frame)
        main.setDefault(True)
        main.clicked.connect(self._primary)
        row.addWidget(main)
        self.body.addLayout(row)

    def _primary(self):
        self._pick("primary")

    def _secondary(self):
        self._pick("secondary")

    def _pick(self, which):
        self.choice = which
        self.accept() if which == "primary" else self.reject()


def ask_choice(parent, text: str, title: str, primary: str, secondary: str):
    """Blocking question. Returns "primary", "secondary", or None when the
    dialog was closed instead."""
    dlg = ChoiceDialog(title, text, primary, secondary, parent)
    dlg.exec()
    return dlg.choice


def show_notice(parent, text: str, title: str = "Something went wrong"):
    """Blocking notice, for a failure the user has to see."""
    NoticeDialog(title, text, parent).exec()


def keep_behind_game(dlg, user32=None) -> bool:
    """Slide a notice shown while the bot is driving the game right under
    the game window. A window shown without taking focus still lands on
    top of every other: over the game it hides part of the screen from the
    bot's reads and takes the clicks meant for it. Only when the game is
    the window in front, and not for one played in the background; True when
    the notice was moved."""
    if user32 is None:
        import ctypes
        user32 = ctypes.windll.user32
    try:
        from wbcore.utils import background, params as p
        game = user32.FindWindowW(None, p.LIMBUS_NAME)
        if not game or background.on() or user32.GetForegroundWindow() != game:
            return False
        # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        return bool(user32.SetWindowPos(int(dlg.winId()), game, 0, 0, 0, 0,
                                        0x0001 | 0x0002 | 0x0010))
    except Exception as exc:
        logging.debug("notice: not placed under the game: %s", exc)
        return False


def show_advisory(parent, text: str, title: str = "Heads up"):
    """Non-blocking notice that never takes focus and never covers the
    game: for advice raised while the bot may be driving it, where a focus
    change pauses the run and a window over the game blinds it."""
    dlg = NoticeDialog(title, text, parent)
    dlg.setModal(False)
    dlg.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    dlg.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
    dlg.show()
    keep_behind_game(dlg)
    return dlg
