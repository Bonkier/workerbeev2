# SPDX-License-Identifier: GPL-3.0-or-later
"""The overlay shown between pressing Start and the run beginning: what is
about to run, and a countdown the user can cancel or skip.

It covers the WorkerBee window (the click that raised it happened there) and
owns no timing of its own: the run coordinator ticks it, so the button text,
the Stop button, the hotkeys and this overlay always agree on what is
pending. The run overlay draws the same summary over the game."""

import re

from PySide6.QtCore import QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from . import pixel_look as px
from . import seasonal
from .lang import tr
from .theme import Colors, Sizing
from .widgets import GhostButton, PrimaryButton

_PANEL_W = 780
# One label width for every section, so the values in a column line up
# from one section to the next.
_LABEL_W = 128
# Gift art: named tiles for the gifts searched for, bare thumbnails for the
# (longer) list of market targets.
GIFT_TILE, GIFT_THUMB, GIFT_TILE_W = 56, 40, 104

_IMAGES: dict = {}


def _what_now(summary: dict) -> str:
    return ("Limbus Company can stay in the background." if summary.get("background")
            else "Switch to Limbus Company now!") + " The run starts when the countdown ends."


def gift_image(name: str, size: int):
    """The gift's illustration scaled to `size`, or None when there is no
    art for it. Cached, because the in-game overlay repaints many times a
    second, and cached as QImage rather than QPixmap: a pixmap that outlives
    the application object crashes the interpreter on the way out, and a
    module-level cache always outlives it."""
    key = (name, int(size))
    if key not in _IMAGES:
        img = None
        try:
            from .giftart import art_path
            path = art_path(name)
            if path:
                src = QImage(path)
                if not src.isNull():
                    img = src.scaled(
                        size, size, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)
        except Exception:
            img = None
        _IMAGES[key] = img
    return _IMAGES[key]


def gift_pixmap(name: str, size: int):
    """gift_image as a pixmap for a label. Not cached, for the reason above."""
    img = gift_image(name, size)
    return QPixmap.fromImage(img) if img is not None else None


def pixel_safe(text: str) -> str:
    """Text for the 5x7 face, which has round brackets but no square ones."""
    return str(text or "").replace("[", "(").replace("]", ")")


def _voxel() -> bool:
    try:
        from .skins import is_voxel
        return is_voxel()
    except Exception:
        return False


# --- the new look ----------------------------------------------------------
_CAPTIONS = {"STARTER GIFT": "Starting gift", "GIFT SEARCH": "Gift search",
             "MARKET TARGETS": "Market gifts"}
_LABELS = {"Skill replacement": "Skill swaps", "Pack search": "Pack Search"}
_NAMED_ROWS = {"Sinner order", "Swap exclusion", "Skill replacement",
               "Fallback (miniboss)"}


def _spoken(caption) -> str:
    """"SHOP AND PACKS" as a line of text."""
    caption = str(caption or "")
    return _CAPTIONS.get(caption) or (
        caption.capitalize() if caption.isupper() else caption)


class StartSheet:
    """The summary of a pending start: laid out once for a width, painted
    over the game and in the WorkerBee window."""

    HEAD = 144

    def __init__(self, summary: dict, lk, width: int, hint: str,
                 dpr: float = 1.0, window: bool = False):
        self._look, self._dpr, self._window = lk, dpr, window
        self._pad = (48, 22, 36, 24) if window else (32, 18, 32, 20)
        self.summary = summary = summary or {}
        self.gifts = [g for g in summary.get("gifts") or []]
        drop = any(g.get("caption") == "STARTER GIFT" for g in self.gifts)
        self.sections = [(cap, [(str(k), str(v)) for k, v in rows
                                if not (drop and k == "Starter gift")])
                         for cap, rows in summary.get("sections") or []]
        # A short summary (Luxcavation) takes one column.
        self._single = not self.gifts and len(self.sections) < 3
        self.width = max(320, min(width, 700 if self._single else 1160))
        self._hint = hint
        self._head, self._body = [], []
        self._title()
        self.body_height = max(self._columns())
        self.height = (self._pad[1] + self.head_height + self.body_height
                       + self._pad[3])

    def rows(self) -> list:
        """Every row as (label, value)."""
        return [row for _cap, rows in self.sections for row in rows]

    # --- layout
    @property
    def inner(self) -> int:
        return self.width - self._pad[0] - self._pad[2]

    def _title(self):
        lk, ops, y = self._look, self._head, 0
        room = self.inner - 128 - 24
        if not self._window:
            ops.append((0, 0, tr("Starting in"), lk.font(20), "m", 24, None))
            y = 24
        title = str(self.summary.get("title") or "")
        for line in px.wrap(tr(title), lk.font(50, True), room):
            ops.append((0, y, line, lk.font(50, True), "w", 52,
                        px.season_marks(line, lk)))
            y += 52
        subtitle = str(self.summary.get("subtitle") or "")
        if subtitle:
            for line in px.wrap(tr(subtitle), lk.font(30, True), room):
                ops.append((0, y, line, lk.font(30, True), "w", 36, None))
                y += 36
            y += 8 if self._window else 6
        elif self._window:
            y += 6
        for line in px.wrap(tr(self._hint), lk.font(20), room):
            ops.append((0, y, line, lk.font(20), "w", 24, None))
            y += 24
        self.head_height = max(self.HEAD, y) + (12 if self._window else 8)

    def _columns(self) -> list:
        """The gifts and the sections below the head; returns how far down
        the two columns reach."""
        gap = 40
        self._col = self.inner if self._single else (self.inner - gap) // 2
        right = self._col + gap
        if self._window:
            return self._flat(right)
        y = 0
        for i, group in enumerate(self.gifts[:2]):
            self._gift_group(group, i * right, y)
        if self.gifts:
            y += 28 + 60 + 6
        half = len(self.sections) if self._single else max(
            1, (len(self.sections) + 1) // 2)
        ends = [y, y]
        labels = [self._label_width([r for _cap, rows in part for r in rows], w)
                  for part, w in ((self.sections[:half], 170),
                                  (self.sections[half:], 130))]
        for i, (caption, rows) in enumerate(self.sections):
            c = int(i >= half)
            x, at = c * right, ends[c]
            self._text(x, at, tr(_spoken(caption)), 28, bold=True)
            at += 28
            for label, value in rows:
                at += self._row(x, at, label, value, labels[c], 28)
            ends[c] = at + 6
        return ends

    def _flat(self, right: int) -> list:
        """In the window: no captions, the gifts as rows of their own."""
        half = max(1, (len(self.sections) + 1) // 2)
        columns = [[], []]
        for i, (_cap, rows) in enumerate(self.sections):
            columns[int(i >= half and not self._single)] += rows
        for group in self.gifts:
            named = bool(group.get("named"))
            columns[0 if named else 1].append(
                (_spoken(group.get("caption")), group))
        ends = []
        for c, rows in enumerate(columns):
            y = 0
            label_w = self._label_width(rows, 182)
            for label, value in rows:
                y += self._row(c * right, y, label, value, label_w, 36)
            ends.append(y)
        return ends

    def _label_width(self, rows, least: int) -> int:
        font = self._look.font(20)
        return max([least] + [round(px.width(font, tr(_LABELS.get(k, k)))) + 12
                              for k, _v in rows])

    def _text(self, x, y, text, line, tone="w", bold=False):
        self._body.append((x, y, text, self._look.font(20, bold), tone, line,
                           None))

    def _picture(self, x, y, w, h, img):
        """An image in the middle of its place, whole pixels."""
        if img is None or img.isNull():
            self._body.append((x, y, w, h))
            return
        iw = img.width() / img.devicePixelRatio()
        ih = img.height() / img.devicePixelRatio()
        self._body.append((x + round((w - iw) / 2), y + round((h - ih) / 2),
                           img))

    def _row(self, x, y, label, value, label_w, line) -> int:
        """One row; returns how much it moves the next one down."""
        self._text(x, y + (line - 24) // 2 - 2, tr(_LABELS.get(label, label)), 28,
                   "m")
        room = self._col - label_w
        at = x + label_w
        if isinstance(value, dict):
            return self._gifts(at, y - 4, room, value, 44)
        chips = self._chips(label, value)
        if chips:
            return max(line, self._flow(at, y, room, chips, line))
        lines = px.wrap(tr(value), self._look.font(20), room)
        for i, text in enumerate(lines):
            self._text(at, y + (line - 24) // 2 + 24 * i, text, 24)
        return 24 * len(lines) + line - 24

    # --- values with pictures
    def _icon(self, kind: str, name: str):
        from . import giftart
        path = getattr(giftart, kind + "_icon")(name)
        return px.picture(path, 24, 24, self._dpr) if path else None

    def _chips(self, label: str, value: str) -> list:
        """The parts of a value that has pictures: [(icons, words), ...], or
        nothing when it is plain text."""
        try:
            if label == "Team name":
                icon = self._icon("keyword", value)
                return [((icon,), value)] if icon else []
            if label in ("Team", "Team rotation"):
                teams = re.findall(r"([^,()][^()]*?) \(([^()]*)\)", value)
                left = re.sub(r"([^,()][^()]*?) \(([^()]*)\)", "", value)
                if not teams or left.strip(" ,"):
                    return []
                out = []
                for name, words in teams:
                    icons = [self._icon("keyword", w)
                             for w in words.split(", ")]
                    out.append((tuple(i for i in icons if i), name))
                return out
            if label == "Packs":
                return self._packs(value)
            if label in _NAMED_ROWS:
                return self._sinners(value, label == "Skill replacement")
        except Exception:
            pass
        return []

    def _sinners(self, value: str, named: bool) -> list:
        """Names of sinners as their emblems; text after the last one stays
        text."""
        m = re.match(r"(.*?)( on .*| \+\d+)?$", value)
        icons = [self._icon("sinner", n) for n in m.group(1).split(", ")]
        if not all(icons):
            return []
        names = m.group(1).split(", ")
        out = [((icon,), name if named else "")
               for icon, name in zip(icons, names)]
        if m.group(2):
            out.append(((), tr(m.group(2).strip())))
        return out

    def _packs(self, value: str) -> list:
        """The packs by floor: handed over as [(floor, [keys]), ...], or the
        names of a run that has one for each of its floors."""
        given = self.summary.get("packs")
        text = [((), tr(value))]
        if not given:
            keys = [px.pack_key(n) for n in value.split(", ")]
            if len(keys) != 5 or not all(keys):
                return []
            given, text = [(i + 1, [k]) for i, k in enumerate(keys)], []
        out = []
        for floor, keys in given:
            cards = tuple(img for img in (
                px.pack_art(k, 28, 52, self._dpr) for k in keys)
                if not img.isNull())
            if cards:
                out.append((cards, tr("F%s" % floor if floor else "All")))
        return text + out if out else []

    def _flow(self, x, y, room, chips, line) -> int:
        """Pictures with their words side by side, on as many lines as they
        need."""
        plain, bold = self._look.font(20), self._look.font(20, True)
        at, down, high = 0, 0, 0
        # A letter for "floor" wider than the F: closer, not on two lines.
        row = [round(px.width(bold, words)) + 34 * len(icons)
               for icons, words in chips if icons and words
               and icons[0].height() > 24 * self._dpr + 1]
        lead, gap = 6, 14
        if row and len(row) == len(chips):
            lead, gap = next(
                ((a, b) for a, b in ((6, 14), (6, 6), (4, 5))
                 if sum(row) + a * len(row) + b * (len(row) - 1) <= room),
                (6, 14))
        for icons, words in chips:
            cards = bool(icons) and icons[0].height() > 24 * self._dpr + 1
            wide = px.width(bold if cards else plain, words) if words else 0
            step = 34 if cards else 32
            w = round(wide) + step * len(icons) + (
                (lead if cards else 6) if words and icons else 0)
            tall = 60 if cards else max(line, 32) if icons else line
            if at and at + w > room:
                at, down, high = 0, down + high, 0
            if not icons and wide > room:
                w = room
                words = px.elide(words, plain, room)
            cx, cy, high = x + at, y + down, max(high, tall)
            if cards and words:
                # F1 and its card, the number first.
                self._text(cx, cy + (tall - 24) // 2, words, 24, bold=True)
                cx += round(wide) + lead
            for icon in icons:
                if cards:
                    self._picture(cx, cy + 4, 32, 52, icon)
                else:
                    self._picture(cx, cy + (tall - 24) // 2, 24, 24, icon)
                cx += step
            if words and not cards:
                self._text(cx if icons else x + at, cy + (tall - 24) // 2,
                           words, 24)
            at += w + (gap if words else 6)
        return down + high

    def _gift_group(self, group: dict, x: int, y: int):
        self._text(x, y, tr(_spoken(group.get("caption"))), 28, bold=True)
        self._gifts(x, y + 28, self._col, group, 60)

    def _gifts(self, x, y, room, group, line) -> int:
        """Gift art in a row: with its name for the few searched for, alone
        for the many of the market."""
        lk, names = self._look, list(group.get("names") or [])
        if not names:
            self._text(x, y + (line - 24) // 2, tr("None"), 24)
            return 36 if self._window else line
        if not group.get("named"):
            per = max(1, (room + 4) // 44 if self._window
                      else (room - 60) // 52)
            limit = min(16, per * 2) if self._window else min(8, per)
            step = 44 if self._window else 52
            for i, name in enumerate(names[:limit]):
                self._picture(x + i % per * step,
                              y + (line - 40) // 2 + i // per * 44, 40, 40,
                              self._gift(name, 40))
            lines = (min(len(names), limit) + per - 1) // per
            if len(names) > limit:
                last = limit - (lines - 1) * per
                self._text(x + last * step + 4,
                           y + (line - 24) // 2 + (lines - 1) * 44,
                           "+%d" % (len(names) - limit), 24, "m")
            return line + (lines - 1) * 44
        at, down, size = 0, 0, 40 if self._window else 56
        for i, name in enumerate(names[:3]):
            most = (room if room < 400 or len(names) == 1
                    else (room - 24) // 2)
            most -= size + 8
            words = px.wrap(name, lk.font(20), most, even=True)[:2]
            w = size + 8 + round(max(px.width(lk.font(20), t) for t in words))
            if at and at + w > room:
                if not self._window:
                    self._text(x + at, y + (line - 24) // 2,
                               "+%d" % (len(names) - i), 24, "m")
                    return line
                at, down = 0, down + line
            self._picture(x + at, y + down + (line - size) // 2, size, size,
                          self._gift(name, size))
            top = y + down + (line - 24 * len(words)) // 2
            for j, text in enumerate(words):
                self._text(x + at + size + 8, top + 24 * j, text, 24)
            at += w + 16
        if len(names) > 3:
            self._text(x + at, y + down + (line - 24) // 2,
                       "+%d" % (len(names) - 3), 24, "m")
        return line + down

    def _gift(self, name: str, size: int):
        from .giftart import art_path
        path = art_path(name)
        return px.picture(path, size, size, self._dpr) if path else None

    # --- painting
    def _ops(self, p: QPainter, x: int, y: int, ops: list):
        lk = self._look
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for op in ops:
            if len(op) == 7:
                dx, dy, text, font, tone, line, marks = op
                px.draw_text(p, x + dx, y + dy, text, font, lk.colour(tone),
                             line, marks)
            elif len(op) == 3:
                p.drawImage(QPointF(x + op[0], y + op[1]), op[2])
            else:           # no art for it: an empty place
                px.rim(p, x + op[0], y + op[1], op[2], op[3], lk.colour("e"))

    def paint_head(self, p: QPainter, x: int, y: int):
        self._ops(p, x, y, self._head)

    def paint_body(self, p: QPainter, x: int, y: int):
        self._ops(p, x, y, self._body)

    def paint(self, p: QPainter, x: int, y: int, seconds: int):
        """All of it in its frame, whose ground begins at x, y."""
        lk, (left, top, right, _low) = self._look, self._pad
        p.save()
        p.fillRect(x, y, self.width, self.height, lk.colour("k"))
        px.edge(p, x, y, self.width, self.height, lk.colour("w"))
        p.setClipRect(QRect(x, y, self.width, self.height),
                      Qt.ClipOperation.IntersectClip)
        self.paint_head(p, x + left, y + top)
        draw_count(p, lk, x + self.width - right - 128, y + top, seconds,
                   self._dpr)
        self.paint_body(p, x + left, y + top + self.head_height)
        p.restore()

    def shrunk(self, share: float, seconds: int) -> QImage:
        """The same in its frame at that share of its size, for a small game:
        everything is on it. Painted twice as large first, which keeps the
        letters even."""
        edge = px.PixelPanel.EDGE
        w, h = self.width + 2 * edge, self.height + 2 * edge
        img = QImage(2 * w, 2 * h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.scale(2, 2)
        self.paint(p, edge, edge, seconds)
        p.end()
        img = img.scaled(round(w * share * self._dpr),
                         round(h * share * self._dpr),
                         Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
        img.setDevicePixelRatio(self._dpr)
        return img


def draw_count(p: QPainter, lk, x: int, y: int, seconds: int,
               dpr: float = 1.0):
    """The cell the countdown empties, two seconds to a part of its honey."""
    seconds = max(0, int(seconds))
    p.drawImage(QPointF(x, y), px.honey((seconds + 1) // 2, 64, dpr=dpr))
    font, text = lk.font(60, True), str(seconds)
    px.draw_text(p, x + round((128 - px.width(font, text)) / 2), y + 42, text,
                 font, lk.colour("w" if seconds < 6 else "k"), 60)


class _Count(QWidget):
    """The countdown's cell in the window."""

    def __init__(self, parent, lk):
        super().__init__(parent)
        self._look, self._text = lk, "10"
        self.setFixedSize(128, 144)

    def text(self) -> str:
        return self._text

    def setText(self, text: str):
        if text != self._text:
            self._text = text
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        draw_count(p, self._look, 0, 0, int(self._text or 0))
        p.end()


class _Part(QWidget):
    """The head or the body of a StartSheet as a widget."""

    def __init__(self, parent, sheet: StartSheet, head: bool):
        super().__init__(parent)
        self._sheet, self._head = sheet, head
        size = QSize(sheet.inner, sheet.head_height if head
                     else sheet.body_height)
        self.setMinimumSize(size)
        self.resize(size)

    def paintEvent(self, _event):
        p = QPainter(self)
        (self._sheet.paint_head if self._head
         else self._sheet.paint_body)(p, 0, 0)
        p.end()


class StartOverlay(QWidget):
    """Scrim over `host` with a centred summary panel and a countdown."""

    start_now = Signal()
    cancelled = Signal()

    def __init__(self, host: QWidget):
        super().__init__(host)
        self._host = host
        self._count = None
        self._summary = {}
        self._sheet = self._frame = self._body = None   # the new look's
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hide()
        # Follows the host's size by polling while it is up (at most the
        # length of a countdown). An event filter on the host would do it
        # without a timer, but this widget is the host's child: as the
        # host is destroyed it still delivers events to a filter that is
        # itself half torn down, which crashed the interpreter on exit.
        self._fit = QTimer(self)
        self._fit.setInterval(100)
        self._fit.timeout.connect(self._fit_host)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(Sizing.SPACE_XL, Sizing.SPACE_XL,
                                 Sizing.SPACE_XL, Sizing.SPACE_XL)
        outer.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self._panel = QFrame(self)
        self._panel.setObjectName("startPanel")
        self._panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._panel.setMaximumWidth(_PANEL_W)
        self._panel_col = QVBoxLayout(self._panel)
        self._panel_col.setContentsMargins(
            Sizing.SPACE_XL, Sizing.SPACE_XL, Sizing.SPACE_XL, Sizing.SPACE_LG)
        self._panel_col.setSpacing(Sizing.SPACE_MD)
        row.addWidget(self._panel, 10)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

    # --- public -----------------------------------------------------
    def open(self, summary: dict, seconds: int):
        """Show the overlay for a pending start. `summary` comes from
        run_summary.md_start / lux_start."""
        self._summary = summary or {}
        self.setGeometry(self._host.rect())
        self._panel.setVisible(not _voxel())
        if _voxel():
            self._build_sheet()
        else:
            self._drop_sheet()
            self._build(summary)
        self.set_remaining(seconds)
        self.show()
        self.raise_()
        self.setFocus()
        self._fit.start()

    def set_remaining(self, seconds: int):
        if self._count is not None:
            self._count.setText(str(max(0, int(seconds))))

    def close_overlay(self):
        self._fit.stop()
        self.hide()

    def _fit_host(self):
        if self.geometry() != self._host.rect():
            self.setGeometry(self._host.rect())
            if self._frame is not None:
                left = self._count.text() if self._count is not None else "0"
                self._build_sheet()
                self._count.setText(left)

    # --- the new look -----------------------------------------------
    def _drop_sheet(self):
        if self._frame is not None:
            self._frame.setParent(None)
            self._frame.deleteLater()
        self._sheet = self._frame = self._body = None

    def _build_sheet(self):
        """The summary as the pages have it: head and buttons stay, what is
        between them scrolls where the window is too low for it."""
        self._drop_sheet()
        lk = px.look(fresh=True)
        room = max(320, self.height() - 40)
        sheet = self._sheet = StartSheet(
            self._summary, lk, self.width() - 48,
            _what_now(self._summary), self.devicePixelRatioF(), window=True)
        left, top, right, low = sheet._pad
        foot = 16 + 34
        high = min(room, sheet.height + foot)
        edge = px.PixelPanel.EDGE
        frame = self._frame = px.PixelPanel(self, lk)
        frame.setGeometry((self.width() - sheet.width) // 2 // 2 * 2 - edge,
                          (self.height() - high) // 2 // 2 * 2 - edge,
                          sheet.width + 2 * edge, high + 2 * edge)
        _Part(frame, sheet, True).move(left + edge, top + edge)
        self._count = _Count(frame, lk)
        self._count.move(edge + sheet.width - right - 128, top + edge)
        y = top + sheet.head_height
        self._body = scroll = px.Scroll(frame, lk)
        scroll.set_body(_Part(None, sheet, False))
        scroll.setGeometry(left + edge, y + edge, sheet.inner + 12,
                           high - y - foot - low)
        y = high - low - 34 + edge
        px.Words("Press Esc to cancel, or Enter to start right away", frame, "m", lk=lk,
                 single=True).setGeometry(left + edge, y + 5,
                                          sheet.inner // 2, 24)
        go = px.Button("Start now", frame, main=True, lk=lk)
        go.clicked.connect(self.start_now)
        cancel = px.Button("Cancel", frame, lk=lk)
        # Signal to signal, for the reason given below.
        cancel.clicked.connect(self.cancelled)
        x = edge + sheet.width - right
        for button in (go, cancel):
            button.resize(button.sizeHint())
            x -= button.width()
            button.move(x, y + (34 - button.height()) // 2)
            x -= 10
        frame.show()

    # --- build ------------------------------------------------------
    def _clear(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear(item.layout())

    def _build(self, summary: dict):
        col = self._panel_col
        self._clear(col)
        # Solid, not the translucent card tint: it sits on a scrim, and a
        # see-through panel would show the page text through the summary.
        self._panel.setStyleSheet(
            "QFrame#startPanel { background-color: %s; border: 1px solid %s;"
            " border-radius: %dpx; }" % (
                Colors.BG_RAISED, Colors.ACCENT_MUTED, Sizing.RADIUS_LG))

        # The kind of run is the largest thing on the panel; the countdown
        # sits beside it, a size down.
        head = QHBoxLayout()
        head.setSpacing(Sizing.SPACE_LG)
        names = QVBoxLayout()
        names.setSpacing(Sizing.SPACE_SM)
        names.addWidget(QLabel("STARTING IN", self._panel,
                               objectName="sectionLabel"),
                        0, Qt.AlignmentFlag.AlignLeft)
        names.addWidget(self._headline(summary.get("title", "")))
        subtitle = summary.get("subtitle")
        if subtitle:
            names.addWidget(self._subline(subtitle))
        head.addLayout(names)
        head.addStretch(1)
        head.addWidget(self._make_count(), 0, Qt.AlignmentFlag.AlignTop)
        col.addLayout(head)

        hint = QLabel(_what_now(summary), self._panel)
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {Colors.TEXT_SECONDARY};")
        col.addWidget(hint)

        gifts = summary.get("gifts") or []
        if gifts:
            strip = QGridLayout()
            strip.setContentsMargins(0, Sizing.SPACE_SM, 0, 0)
            strip.setHorizontalSpacing(Sizing.SPACE_XL)
            strip.setColumnStretch(0, 1)
            strip.setColumnStretch(1, 1)
            for i, group in enumerate(gifts[:2]):
                strip.addWidget(self._gift_group(group), 0, i,
                                Qt.AlignmentFlag.AlignTop)
            col.addLayout(strip)

        # Sections fill two columns, top to bottom then across.
        sections = summary.get("sections") or []
        grid = QGridLayout()
        grid.setContentsMargins(0, Sizing.SPACE_SM, 0, Sizing.SPACE_SM)
        grid.setHorizontalSpacing(Sizing.SPACE_XL)
        grid.setVerticalSpacing(Sizing.SPACE_LG)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        per_col = max(1, (len(sections) + 1) // 2)
        for i, (caption, rows) in enumerate(sections):
            grid.addWidget(self._section(caption, rows), i % per_col,
                           i // per_col, Qt.AlignmentFlag.AlignTop)
        col.addLayout(grid)

        buttons = QHBoxLayout()
        buttons.setSpacing(Sizing.SPACE_SM)
        keys = QLabel("Press Esc to cancel, or Enter to start right away", self._panel)
        keys.setStyleSheet(f"color: {Colors.TEXT_TERTIARY};")
        buttons.addWidget(keys)
        buttons.addStretch(1)
        cancel = GhostButton("Cancel", self._panel)
        # Signal to signal, not to `.emit`: a bound emit held by the
        # connection ties the button and this widget into a cycle that
        # crashes the interpreter when the garbage collector unpicks it.
        cancel.clicked.connect(self.cancelled)
        buttons.addWidget(cancel)
        go = PrimaryButton("Start now", self._panel)
        go.clicked.connect(self.start_now)
        buttons.addWidget(go)
        col.addLayout(buttons)

    def _headline(self, title: str) -> QWidget:
        lbl = QLabel(seasonal.markup(title) or title, self._panel)
        lbl.setStyleSheet(
            f"color: {Colors.TEXT_PRIMARY}; font-size: 30pt; font-weight: 700;")
        return lbl

    def _subline(self, text: str) -> QWidget:
        lbl = QLabel(text, self._panel)
        lbl.setStyleSheet(
            f"color: {Colors.ACCENT}; font-size: 13pt; font-weight: 700;")
        return lbl

    def _make_count(self) -> QWidget:
        self._count = QLabel("10", self._panel)
        self._count.setStyleSheet(
            f"color: {Colors.ACCENT}; font-size: 24pt; font-weight: 700;")
        return self._count

    def _gift_group(self, group: dict) -> QWidget:
        """One captioned run of gift art: tiles with names, or thumbnails."""
        box = QWidget(self._panel)
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(Sizing.SPACE_XS)
        col.addWidget(QLabel(group.get("caption", ""), box,
                             objectName="sectionLabel"),
                      0, Qt.AlignmentFlag.AlignLeft)
        names = list(group.get("names") or [])
        if not names:
            none = QLabel("None", box)
            none.setStyleSheet(f"color: {Colors.TEXT_SECONDARY};")
            col.addWidget(none)
            return box

        named = bool(group.get("named"))
        size = GIFT_TILE if named else GIFT_THUMB
        limit = 3 if named else 8
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Sizing.SPACE_SM)
        for name in names[:limit]:
            row.addWidget(self._gift(name, size, named, box), 0,
                          Qt.AlignmentFlag.AlignTop)
        if len(names) > limit:
            more = QLabel("+%d" % (len(names) - limit), box)
            more.setStyleSheet(f"color: {Colors.TEXT_SECONDARY};")
            row.addWidget(more, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        col.addLayout(row)
        return box

    def _gift(self, name: str, size: int, named: bool, parent) -> QWidget:
        art = QLabel(parent)
        art.setFixedSize(size, size)
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        art.setToolTip(name)
        pm = gift_pixmap(name, size)
        if pm is not None:
            art.setPixmap(pm)
        else:
            # No art for this gift: an empty framed slot, not a broken image.
            art.setStyleSheet(
                f"border: 1px solid {Colors.BORDER_STRONG};"
                f" color: {Colors.TEXT_TERTIARY};")
            art.setText("?")
        if not named:
            return art
        tile = QWidget(parent)
        tile.setFixedWidth(GIFT_TILE_W)
        col = QVBoxLayout(tile)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(Sizing.SPACE_XXS)
        col.addWidget(art, 0, Qt.AlignmentFlag.AlignHCenter)
        label = QLabel(name, tile)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignHCenter
                           | Qt.AlignmentFlag.AlignTop)
        label.setStyleSheet(f"color: {Colors.TEXT_PRIMARY};")
        col.addWidget(label)
        return tile

    def _section(self, caption: str, rows: list) -> QWidget:
        box = QWidget(self._panel)
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(Sizing.SPACE_XS)
        col.addWidget(QLabel(caption, box, objectName="sectionLabel"),
                      0, Qt.AlignmentFlag.AlignLeft)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(Sizing.SPACE_MD)
        grid.setVerticalSpacing(Sizing.SPACE_XXS)
        grid.setColumnMinimumWidth(0, _LABEL_W)
        grid.setColumnStretch(1, 1)
        for r, (label, value) in enumerate(rows):
            name = QLabel(label, box)
            name.setStyleSheet(f"color: {Colors.TEXT_SECONDARY};")
            grid.addWidget(name, r, 0, Qt.AlignmentFlag.AlignTop)
            val = QLabel(str(value), box)
            val.setWordWrap(True)
            val.setStyleSheet(f"color: {Colors.TEXT_PRIMARY};")
            grid.addWidget(val, r, 1)
        col.addLayout(grid)
        return box

    # --- events -----------------------------------------------------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(4, 6, 8, 210) if self._frame is None
                   else QColor(10, 8, 6, 194))
        p.end()

    def mousePressEvent(self, event):
        event.accept()          # the scrim swallows clicks meant for the page

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.start_now.emit()
        else:
            super().keyPressEvent(event)
