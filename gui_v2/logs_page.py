# SPDX-License-Identifier: GPL-3.0-or-later
"""Logs page - tails the backend's game.log with a level filter.

Rich pipe-separated format (module, level, location, message) with a
time-ago annotation, smart-scroll tail, and auto-refresh while visible.
Lines are color-coded per level. Only the file's tail is read, and the
view is filled in one pass, so showing the page costs no visible pause.
"""

import html
import logging
import os
import re
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QTextOption
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget,
)

from .dialogs import FramelessDialog
from .file_windows import save_as
from .theme import Colors, Fonts, Sizing
from .widgets import ElidedLabel, GhostButton, PageHeader, Segmented


# Canonical level names; "ALL" shows everything.
_LEVELS = ("ALL", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


# Per-level hex color from the global palette.
_LEVEL_COLOR = {
    "DEBUG":    Colors.TEXT_TERTIARY,    # dim
    "INFO":     Colors.TEXT_SECONDARY,   # base body color
    "WARNING":  Colors.WARNING,
    "ERROR":    Colors.ERROR,
    "CRITICAL": Colors.ERROR,            # same red, bold below
}

# Highlight color for the timestamp + module + location columns.
_TIMESTAMP_COLOR = Colors.TEXT_TERTIARY
_MODULE_COLOR    = Colors.INFO          # subtle blue tint for the source
_LOC_COLOR       = Colors.TEXT_TERTIARY


# Pipe format: ts | name | LEVEL | funcName:lineno | message
# Legacy:      ts - LEVEL - message   (kept for pre-update lines)
_PIPE_RE = re.compile(
    r"^(?P<ts>\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})"
    r" \| (?P<name>[^|]*?) \| (?P<level>[A-Z]+) \| "
    r"(?P<loc>[^|]*?) \| (?P<msg>.*)$",
    re.DOTALL,
)
_LEGACY_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:,\d+)?)"
    r" - (?P<level>[A-Z]+) - (?P<msg>.*)$",
    re.DOTALL,
)


# How much of the file's end is read; 4000 lines fit in it many times over.
_TAIL_BYTES = 1 << 20


def _read_tail(path: str) -> list[str]:
    """The last lines of the file, read from its tail only."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - _TAIL_BYTES))
        data = f.read()
    lines = data.decode("utf-8", errors="replace").splitlines()
    if size > _TAIL_BYTES and lines:
        del lines[0]                    # cut by the seek
    return lines


def _span(text: str, color: str, bold: bool = False) -> str:
    style = "color:%s;" % color + ("font-weight:bold;" if bold else "")
    return '<span style="%s">%s</span>' % (style, html.escape(text, quote=False))


def _candidate_log_paths() -> list[str]:
    from wbcore.utils.datadir import wb_data_dir
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [
        os.path.join(wb_data_dir(), "game.log"),   # current location (survives updates)
        os.path.join(base, "game.log"),            # legacy / dev fallback
    ]


def _module_label(name: str) -> str:
    """The last dotted segment of a logger name."""
    if not name:
        return ""
    tail = name.rsplit(".", 1)[-1]
    return tail or name


def _parse_pipe_ts(ts: str) -> datetime | None:
    try:
        return datetime.strptime(ts, "%d/%m/%Y %H:%M:%S")
    except ValueError:
        return None


def _parse_legacy_ts(ts: str) -> datetime | None:
    head = ts.split(",", 1)[0]
    try:
        return datetime.strptime(head, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _time_ago(when: datetime, now: datetime) -> str:
    diff = (now - when).total_seconds()
    if diff < 0:
        return "now"
    if diff < 60:
        return "just now"
    if diff < 3600:
        return f"{int(diff // 60)}m ago"
    if diff < 86400:
        return f"{int(diff // 3600)}h ago"
    return f"{int(diff // 86400)}d ago"


class _ParsedLine:
    """Parsed log line; plain attrs so the renderer can colour each
    field without re-parsing."""

    __slots__ = ("ts", "level", "module", "loc", "message", "raw")

    def __init__(self, ts, level, module, loc, message, raw):
        self.ts = ts
        self.level = level
        self.module = module
        self.loc = loc
        self.message = message
        self.raw = raw


def _parse(line: str) -> _ParsedLine | None:
    """Try pipe format, then legacy ' - ' format, then a raw line."""
    line = line.rstrip("\n")
    if not line:
        return None
    m = _PIPE_RE.match(line)
    if m:
        return _ParsedLine(
            ts=_parse_pipe_ts(m.group("ts")),
            level=m.group("level"),
            module=_module_label(m.group("name").strip()),
            loc=m.group("loc").strip(),
            message=m.group("msg"),
            raw=line,
        )
    m = _LEGACY_RE.match(line)
    if m:
        return _ParsedLine(
            ts=_parse_legacy_ts(m.group("ts")),
            level=m.group("level"),
            module="",
            loc="",
            message=m.group("msg"),
            raw=line,
        )
    # Unparseable - treat as a raw continuation line at INFO color.
    return _ParsedLine(ts=None, level="INFO", module="",
                       loc="", message=line, raw=line)


def _keep(level: str) -> set:
    """The levels a filter pick shows. ALL is everything but DEBUG (DEBUG is
    opt-in via its own pick, and shows DEBUG and above); any other pick
    shows its level only."""
    if level == "ALL":
        return {"INFO", "WARNING", "ERROR", "CRITICAL"}
    if level == "DEBUG":
        return {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    return {level}


def _lines_html(parsed: list, now: datetime | None = None) -> str:
    """A block per line, each field its own coloured span; with `now`, each
    time is followed by how long ago it was."""
    blocks = []
    for p in parsed:
        parts = []
        if p.ts is not None:
            parts.append(_span(p.ts.strftime("%d/%m/%Y %H:%M:%S"),
                               _TIMESTAMP_COLOR))
            if now is not None:
                parts.append(_span("  (%s)" % _time_ago(p.ts, now),
                                   Colors.TEXT_DISABLED))
            parts.append("  ")
        color = _LEVEL_COLOR.get(p.level, Colors.TEXT_SECONDARY)
        parts.append(_span("%-8s" % p.level, color, bold=True))
        if p.module:
            parts.append("  " + _span(p.module, _MODULE_COLOR))
        if p.loc:
            parts.append("  " + _span(p.loc, _LOC_COLOR))
        parts.append("  " + _span(p.message, color,
                                  bold=p.level == "CRITICAL"))
        blocks.append("<div>%s</div>" % "".join(parts))
    return "".join(blocks)


def _log_view(parent) -> QPlainTextEdit:
    """The read-only mono view the lines are drawn into."""
    view = QPlainTextEdit(parent)
    view.setObjectName("logView")
    view.setReadOnly(True)
    view.setFont(QFont(Fonts.FAMILY_MONO.split(",")[0].strip(),
                       Fonts.SIZE_SM))
    # Wrap: NoWrap put over half of every line off-screen behind a
    # scrollbar, and the message payload is the point of the page.
    view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
    view.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    # The lines land as rich-text blocks; keep their column padding.
    view.document().setDefaultStyleSheet("div { white-space: pre-wrap; }")
    return view


class LogsPage(QWidget):

    # The log view scrolls internally; don't let the shell wrap us.
    manages_scroll = True

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("root")
        # Default to DEBUG so verbose dev lines are visible out of the box.
        # Applied to the root logger at construction so DEBUG lines land in
        # game.log immediately, not just after the user touches the filter.
        self._level = "DEBUG"
        self._last_text = None
        self._build()
        self._apply_log_level()

        self._timer = QTimer(self)
        self._timer.setInterval(1500)
        self._timer.timeout.connect(self._reload)

    # --- layout ----------------------------------------------------------

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(
            Sizing.SPACE_XXL, Sizing.SPACE_XL,
            Sizing.SPACE_XXL, Sizing.SPACE_XL,
        )
        outer.setSpacing(Sizing.SPACE_MD)

        header = PageHeader("Logs", self)
        reload_btn = GhostButton("Reload", self)
        reload_btn.clicked.connect(self._reload)
        header.add_action(reload_btn)
        clear_btn = GhostButton("Clear view", self)
        clear_btn.clicked.connect(self._clear_view)
        header.add_action(clear_btn)
        clear_file_btn = GhostButton("Clear file", self)
        clear_file_btn.setProperty("danger", "true")
        clear_file_btn.clicked.connect(self._clear_file)
        header.add_action(clear_file_btn)
        outer.addWidget(header)

        filt = QHBoxLayout()
        filt.setSpacing(Sizing.SPACE_SM)
        self._filter = Segmented(list(_LEVELS), default="DEBUG", parent=self)
        self._filter.selection_changed.connect(self._on_level)
        filt.addWidget(self._filter)
        self._path_lbl = ElidedLabel(
            "", self, mode=Qt.TextElideMode.ElideLeft,
            objectName="inlineHint")
        self._path_lbl.setAlignment(Qt.AlignmentFlag.AlignRight
                                    | Qt.AlignmentFlag.AlignVCenter)
        self._path_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        self._path_lbl.mouseReleaseEvent = lambda _e: self._show_file()
        # The label elides, so it needs real stretch: with stretch 0 an
        # Ignored-policy label collapses to nothing.
        filt.addWidget(self._path_lbl, 1)
        outer.addLayout(filt)

        self._view = _log_view(self)
        outer.addWidget(self._view, stretch=1)

    # --- event handlers --------------------------------------------------

    def _on_level(self, level: str):
        self._level = level
        self._apply_log_level()
        # Force a rebuild even if file content is unchanged: the filter
        # changed, so the displayed subset must too.
        self._last_text = None
        self._reload()

    def _apply_log_level(self):
        """DEBUG flips the root logger to DEBUG so verbose backend
        diagnostics get written; other views stay at INFO to keep
        game.log clean."""
        logging.getLogger().setLevel(
            logging.DEBUG if self._level == "DEBUG" else logging.INFO)

    def _clear_view(self):
        self._view.clear()
        self._last_text = None

    def _clear_file(self):
        path = self._current_path()
        if path is None:
            return
        try:
            with open(path, "w", encoding="utf-8"):
                pass
        except OSError as exc:
            self._view.setPlainText(f"The log couldn't be cleared: {exc}")
            return
        self._view.clear()
        self._last_text = None
        self._reload()

    def _show_file(self):
        from .settings_page import show_file
        show_file(self._current_path() or _candidate_log_paths()[0])

    def _current_path(self) -> str | None:
        for path in _candidate_log_paths():
            if os.path.isfile(path):
                return path
        return None

    # --- render ----------------------------------------------------------

    def _reload(self):
        path = self._current_path()
        if path is None:
            self._path_lbl.setText("no game.log yet")
            self._view.setPlainText(
                "Nothing here yet. The log starts with the next run."
            )
            self._last_text = None
            return
        self._path_lbl.setText(path)
        self._path_lbl.setToolTip(path + "\nClick to open its folder.")
        try:
            lines = _read_tail(path)
        except OSError as exc:
            self._view.setPlainText(f"The log can't be read: {exc}")
            self._last_text = None
            return

        keep = _keep(self._level)
        parsed = []
        for ln in lines[-4000:]:    # tail-only; 4000 lines is plenty
            p = _parse(ln)
            if p is None:
                continue
            if p.level in keep:
                parsed.append(p)
        # Keep the visible tail tight enough for QPlainTextEdit.
        parsed = parsed[-2000:]

        # Hash for change detection (avoid repainting if nothing moved).
        key = (self._level, len(parsed),
               parsed[-1].raw if parsed else "")
        if key == self._last_text:
            return
        self._last_text = key

        sb = self._view.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 4
        prev = sb.value()

        self._render(parsed)

        sb.setValue(sb.maximum() if at_bottom else min(prev, sb.maximum()))

    def _render(self, parsed: list[_ParsedLine]):
        """Paint the visible tail in one pass."""
        self._view.clear()
        self._view.document().setHtml(_lines_html(parsed, datetime.now()))

    # --- visibility-aware refresh ---------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_log_level()   # re-arm DEBUG verbosity if it's selected
        QTimer.singleShot(0, self._reload)   # once the page is on screen
        self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()
        # Drop back to INFO when the page isn't visible so DEBUG never
        # floods game.log in the background.
        logging.getLogger().setLevel(logging.INFO)


_MOST_SHOWN = 20000     # lines the run log window draws; Save as keeps all


class RunLogDialog(FramelessDialog):
    """One run's own log (stats.run_log) in a window of its own, with the
    Logs page's level filter and colours, and Save as for a bug report."""

    def __init__(self, caption: str, text: str, stem: str = "workerbee_run",
                 parent: QWidget | None = None):
        super().__init__("Run log", parent)
        self.setMinimumWidth(640)
        self.resize(980, 700)
        self._text = text
        self._stem = stem
        self._parsed = [p for p in map(_parse, text.splitlines())
                        if p is not None]

        self.lede = QLabel(caption, self, objectName="ledeText")
        self.lede.setWordWrap(True)
        self.body.addWidget(self.lede)

        bar = QHBoxLayout()
        bar.setSpacing(Sizing.SPACE_SM)
        self.filter = Segmented(list(_LEVELS), default="ALL", parent=self)
        self.filter.selection_changed.connect(self._show)
        bar.addWidget(self.filter)
        bar.addStretch(1)
        self.save = GhostButton("Save as", self)
        self.save.setEnabled(bool(text))
        self.save.clicked.connect(self._save)
        bar.addWidget(self.save)
        self.body.addLayout(bar)

        self.view = _log_view(self)
        self.body.addWidget(self.view, 1)
        self._show("ALL")

    def _show(self, level: str):
        if not self._text:
            self.view.setPlainText("This run's log can't be read.")
            return
        keep = _keep(level)
        shown = [p for p in self._parsed if p.level in keep]
        if not shown:
            self.view.setPlainText("Nothing at this level in this run.")
            return
        left = len(shown) - _MOST_SHOWN
        head = "<div>%s</div>" % _span(
            "%d earlier lines are left out here; Save as keeps them all."
            % left, Colors.TEXT_DISABLED) if left > 0 else ""
        self.view.clear()
        self.view.document().setHtml(head + _lines_html(shown[-_MOST_SHOWN:]))

    def _save(self):
        path = save_as(self, "Save run log", self._stem + ".log",
                       "Log files (*.log);;Text files (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self._text + "\n")
        except OSError:
            pass
