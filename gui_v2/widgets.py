# SPDX-License-Identifier: GPL-3.0-or-later
"""Reusable building blocks for the v2 main UI."""

import math
import random

from PySide6.QtCore import (
    Property, QEasingCurve, QEvent, QParallelAnimationGroup, QPoint,
    QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QIcon, QKeySequence, QPainter, QPen,
    QPixmap, QRegion,
)
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel, QLayout,
    QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QStackedWidget, QStyle, QStyledItemDelegate,
    QVBoxLayout, QWidget,
)

from .theme import Colors, Fonts, Motion, Sizing


def _lerp_color(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def ui_font(size: int = Fonts.SIZE_SM, weight=QFont.Weight.Medium) -> QFont:
    """The UI face at a size. A widget that sizes itself by text metrics
    in __init__ still has the platform default font: the stylesheet sets
    its own only once the widget is polished, and widths taken from the
    default come out short."""
    f = QFont()
    f.setFamilies([fam.strip() for fam in Fonts.FAMILY.split(",")])
    f.setPointSize(int(size))
    f.setWeight(weight)
    return f


class FlowLayout(QLayout):
    """Wrapping left-to-right layout used for chip flows."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size + QSize(2, 2)

    def _do_layout(self, rect, test_only):
        x, y = rect.x(), rect.y()
        line_height = 0
        spacing = self.spacing()
        for item in self._items:
            w = item.widget()
            if w is not None and w.isHidden():
                continue        # filtered-out items don't reserve space (pack left)
            hint = item.sizeHint()
            next_x = x + hint.width() + spacing
            if next_x - spacing > rect.right() and line_height > 0:
                x = rect.x()
                y = y + line_height + spacing
                next_x = x + hint.width() + spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y()


# Opaque page backdrop for the slide transition (matches the themed window).
def _page_gradient_qss() -> str:
    return ("background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 {Colors.BG_WINDOW_TOP}, stop:0.45 {Colors.BG_WINDOW_MID}, "
            f"stop:1 {Colors.BG_WINDOW_BOT});")


def page_fill_qss() -> str:
    """Backdrop for a tab page inside an AnimatedStack. On voxel the page is
    left CLEAR so PageBackdrop's pixel grid reads through it - an opaque fill
    here is a solid slab over the whole tab. The slide snapshot gets its
    opacity from AnimatedStack.set_surface instead, which is what the fill was
    guarding against in the first place."""
    from .skins import is_voxel
    if is_voxel():
        return "background: transparent;"
    return _page_gradient_qss()


class AnimatedStack(QStackedWidget):
    """QStackedWidget with a horizontal slide between pages. Animates two
    snapshot overlays so the layout is never fought and text stays sharp."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._group: QParallelAnimationGroup | None = None
        self._overlays: list = []
        self._hidden = None
        # Backdrop QSS for the slide snapshots. None = themed page gradient;
        # override via set_surface when the stack lives inside a Card.
        self._surface_qss = None

    def set_surface(self, qss: str):
        """Override the snapshot backdrop QSS."""
        self._surface_qss = qss

    # setCurrentWidget calls setCurrentIndex in C++ - reroute it.
    def setCurrentWidget(self, widget):
        self.setCurrentIndex(self.indexOf(widget))

    def setCurrentIndex(self, index: int):
        if (index < 0 or index == self.currentIndex()
                or not self.isVisible() or self.currentWidget() is None):
            self._cleanup()
            return super().setCurrentIndex(index)
        self._push(index)

    def _push(self, index: int):
        self._cleanup()
        cur = self.currentWidget()
        old_idx = self.currentIndex()
        direction = 1 if index > old_idx else -1
        w, h = self.width(), self.height()

        old_pix = self._snapshot(cur)
        super().setCurrentIndex(index)
        nxt = self.currentWidget()
        new_pix = self._snapshot(nxt)

        old_lbl = self._make_overlay(old_pix, 0, w, h)
        new_lbl = self._make_overlay(new_pix, direction * w, w, h)
        self._overlays = [old_lbl, new_lbl]
        # The incoming page is already current and sitting at its final
        # position. The overlays no longer hide it (they are transparent so the
        # backdrop reads through), so leaving it visible shows the page twice
        # mid-slide - once live, once in the sliding snapshot. Park it until
        # the animation is done.
        nxt.hide()
        self._hidden = nxt

        a_old = QPropertyAnimation(old_lbl, b"pos", self)
        a_old.setDuration(Motion.NORMAL)
        a_old.setStartValue(QPoint(0, 0))
        a_old.setEndValue(QPoint(-direction * w, 0))
        a_old.setEasingCurve(QEasingCurve.Type.OutCubic)

        a_new = QPropertyAnimation(new_lbl, b"pos", self)
        a_new.setDuration(Motion.NORMAL)
        a_new.setStartValue(QPoint(direction * w, 0))
        a_new.setEndValue(QPoint(0, 0))
        a_new.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._group = QParallelAnimationGroup(self)
        self._group.addAnimation(a_old)
        self._group.addAnimation(a_new)
        self._group.finished.connect(self._cleanup)
        self._group.start()

    def _snapshot(self, widget) -> QPixmap:
        """Slide snapshot. On voxel the page itself is transparent so the
        PageBackdrop grid can read through it, so the snapshot is taken WITHOUT
        the window background: it keeps its alpha and the live backdrop (grid
        and twinkle included) shows through the sliding page. grab() would bake
        an opaque fill in and the background would go blank for the length of
        the animation."""
        from .skins import is_voxel
        if self._surface_qss is not None or not is_voxel():
            return widget.grab()
        pix = QPixmap(widget.size())
        pix.fill(Qt.GlobalColor.transparent)
        widget.render(pix, QPoint(0, 0), QRegion(),
                      QWidget.RenderFlag.DrawChildren)
        return pix

    def _surface(self) -> str:
        if self._surface_qss is not None:
            return self._surface_qss
        from .skins import is_voxel
        return ("background: transparent;" if is_voxel()
                else _page_gradient_qss())

    def _make_overlay(self, pix, x: int, w: int, h: int) -> QLabel:
        lbl = QLabel(self)
        lbl.setStyleSheet(self._surface())
        lbl.setPixmap(pix)
        lbl.setGeometry(x, 0, w, h)
        lbl.show()
        lbl.raise_()
        return lbl

    def _cleanup(self):
        if self._group is not None:
            self._group.stop()
            self._group = None
        if self._hidden is not None:
            if self._hidden is self.currentWidget():
                self._hidden.show()
            self._hidden = None
        for lbl in self._overlays:
            lbl.hide()
            lbl.setParent(None)
            lbl.deleteLater()
        self._overlays = []

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # A resize mid-slide would leave stale overlays; finish now.
        if self._overlays:
            self._cleanup()


def _rad(value: float) -> float:
    """Corner radius for CUSTOM-PAINTED widgets. These draw themselves and so
    never see the stylesheet, which is why toggles, tabs, segmented controls
    and chips stayed rounded pills on the voxel skin. Square them there.

    Deliberately not wrapped in try/except: a swallowed failure here restores
    rounded pills across the whole app, which is the exact defect this exists
    to prevent."""
    from .skins import is_voxel
    return 0.0 if is_voxel() else value


def _title_label(text: str, parent, pixel: int = 2, section: bool = True):
    """Panel/page title. On the voxel skin these are drawn in the 5x7 pixel
    face (that is what makes the UI read as pixel art); on the legacy skin
    they stay ordinary QLabels with their original object names."""
    try:
        from .skins import is_voxel
        if is_voxel():
            from .voxel import PixelLabel
            col = Colors.TEXT_SECONDARY if section else Colors.TEXT_PRIMARY
            # Section titles reserve room for the filled band the voxel sheet
            # paints behind them (#sectionLabel).
            inset = (7, 5, 8, 5) if section else (0, 0, 0, 0)
            lbl = PixelLabel(text, pixel=pixel, color=col, parent=parent,
                             inset=inset)
            lbl.setObjectName("sectionLabel" if section else "pageTitle")
            return lbl
    except Exception:
        pass
    lbl = QLabel(parent)
    lbl.setObjectName("sectionLabel" if section else "pageTitle")
    set_title(lbl, text)
    return lbl


def set_title(label, text: str):
    """Put a title on its label. December colours some of the letters: the
    pixel face does that by itself, a QLabel needs the markup."""
    if isinstance(label, QLabel):
        from . import seasonal
        text = seasonal.markup(text) or text
    label.setText(text)


class _Folder:
    """Height fold shared by CollapsibleSection and a collapsible Card, so the
    two cannot drift apart."""

    _UNCAPPED = 16777215

    def __init__(self, host: QWidget, owner: QWidget, expanded: bool = True):
        self.host = host
        self._expanded = expanded
        self.anim = QPropertyAnimation(host, b"maximumHeight", owner)
        self.anim.setDuration(Motion.QUICK)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.finished.connect(self._settle)
        if not expanded:
            host.setMaximumHeight(0)

    def set(self, expand: bool):
        self._expanded = expand
        self.anim.stop()
        start = self.host.maximumHeight()
        if start >= self._UNCAPPED:
            start = self.host.height()
        self.anim.setStartValue(start)
        self.anim.setEndValue(self.host.sizeHint().height() if expand else 0)
        self.anim.start()

    def _settle(self):
        # Release the cap once open, or a later change to the contents would
        # be clipped at whatever height the animation happened to end on.
        if self._expanded:
            self.host.setMaximumHeight(self._UNCAPPED)


class _SectionHeader(QAbstractButton):
    """Clickable band for a CollapsibleSection: the section title on the left,
    a stepped chevron on the right. Paints its own band in the same colour the
    voxel sheet gives #sectionLabel, so the two read as one continuous strip
    rather than a chip sitting inside a bar."""

    _UNIT = 2
    _DOWN = ("#####",
             " ### ",
             "  #  ")
    _UP = ("  #  ",
           " ### ",
           "#####")

    def __init__(self, title: str, parent: QWidget | None = None,
                 trailing: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("sectionHeader")
        self.setCheckable(True)
        self.setChecked(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, Sizing.SPACE_SM, 0)
        row.setSpacing(Sizing.SPACE_SM)
        self._label = _title_label(title, self, pixel=2, section=True)
        row.addWidget(self._label)
        row.addStretch(1)
        if trailing is not None:
            # A child widget gets its own mouse events, so the card's action
            # still works while the rest of the band toggles the fold.
            trailing.setParent(self)
            row.addWidget(trailing)
        # Chevron gutter: its own width plus a gap, so a trailing control
        # cannot end up flush against it.
        row.addSpacing(len(self._DOWN[0]) * self._UNIT + Sizing.SPACE_SM)

    def sizeHint(self) -> QSize:
        return QSize(self._label.sizeHint().width() + 40,
                     max(self._label.sizeHint().height(), 20))

    def refresh_theme(self):
        self.update()

    def paintEvent(self, _event):
        from .skins import is_voxel
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        if is_voxel():
            # Read the sheet's own value, not the theme token: they differ,
            # and any difference shows as a seam where the title chip ends.
            from .style import voxel_band_color
            p.fillRect(self.rect(), QColor(*voxel_band_color()))
        rows = self._UP if self.isChecked() else self._DOWN
        u = self._UNIT
        w = len(rows[0]) * u
        h = len(rows) * u
        x0 = self.width() - w - Sizing.SPACE_SM
        y0 = (self.height() - h) // 2
        col = QColor(Colors.TEXT_PRIMARY if self.underMouse()
                     else Colors.TEXT_SECONDARY)
        for ry, row in enumerate(rows):
            for rx, cell in enumerate(row):
                if cell == "#":
                    p.fillRect(x0 + rx * u, y0 + ry * u, u, u, col)
        p.end()


class CollapsibleSection(QWidget):
    """A titled group that folds away. Add content to `self.body`.

    The whole header is the hit target, so there is no small chevron to aim
    at, and the fold is animated rather than a snap so it is obvious which
    section moved."""

    toggled = Signal(bool)

    def __init__(self, title: str, parent: QWidget | None = None,
                 expanded: bool = True):
        super().__init__(parent)
        self.plain_title = self.shown_title = title
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        self.header = _SectionHeader(title, self)
        self.header.setChecked(expanded)
        self.header.toggled.connect(self._on_toggled)
        col.addWidget(self.header)

        self._body_host = QWidget(self)
        self.body = QVBoxLayout(self._body_host)
        self.body.setContentsMargins(0, Sizing.SPACE_XXS, 0, 0)
        self.body.setSpacing(0)
        col.addWidget(self._body_host)

        self._folder = _Folder(self._body_host, self, expanded)

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def set_expanded(self, on: bool):
        self.header.setChecked(bool(on))

    def _on_toggled(self, on: bool):
        self._folder.set(on)
        self.header.update()
        self.toggled.emit(on)


class Card(QFrame):
    """Elevated surface panel: lighter background, soft border, rounded
    corners, drop shadow. Add content to `self.body`."""

    def __init__(self, title: str | None = None,
                 parent: QWidget | None = None,
                 trailing: QWidget | None = None,
                 padding: int | None = None,
                 fill: bool = False,
                 collapsible: bool = False):
        super().__init__(parent)
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        pad = Sizing.SPACE_LG if padding is None else padding
        outer = QVBoxLayout(self)
        outer.setContentsMargins(pad, pad, pad, pad)
        outer.setSpacing(Sizing.SPACE_MD)
        self.header = None
        self._folder = None
        # The name as written and as shown (a season can restyle it).
        self.plain_title = title
        if title is not None:
            from . import seasonal
            title = seasonal.title(title)
        self.shown_title = title
        self._title_lbl = None

        if title is not None and collapsible:
            self.header = _SectionHeader(title, self, trailing=trailing)
            self._title_lbl = self.header._label
            self.header.toggled.connect(self._on_collapse)
            outer.addWidget(self.header)
        elif title is not None:
            head = QHBoxLayout()
            head.setContentsMargins(0, 0, 0, 0)
            head.setSpacing(Sizing.SPACE_SM)
            self._title_lbl = _title_label(title, self, pixel=2, section=True)
            head.addWidget(self._title_lbl)
            head.addStretch(1)
            if trailing is not None:
                head.addWidget(trailing)
            outer.addLayout(head)

        if collapsible:
            # The body has to live in a widget, not a bare layout, for its
            # height to be animatable.
            self._body_host = QWidget(self)
            self.body = QVBoxLayout(self._body_host)
            self.body.setContentsMargins(0, 0, 0, 0)
            self.body.setSpacing(Sizing.SPACE_SM)
            outer.addWidget(self._body_host, 1 if fill else 0)
            self._folder = _Folder(self._body_host, self)
        else:
            self.body = QVBoxLayout()
            self.body.setContentsMargins(0, 0, 0, 0)
            self.body.setSpacing(Sizing.SPACE_SM)
            # fill=True lets the body soak the card's extra height.
            outer.addLayout(self.body, 1 if fill else 0)
        # Keep content pinned to the top when the card stretches taller.
        if not fill:
            outer.addStretch(1)

        # A graphics effect routes the whole card through an offscreen cache,
        # and the voxel skin's transparent pixel titles then composite over
        # stale cached pixels (doubled, border-sliced headers). Square panels
        # get their separation from the border instead.
        from .skins import is_voxel
        if not is_voxel():
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(26)
            shadow.setXOffset(0)
            shadow.setYOffset(6)
            shadow.setColor(QColor(0, 0, 0, 120))
            self.setGraphicsEffect(shadow)

    def rebuild_brand(self):
        """The season was switched (skins._rebrand_running_app)."""
        if self._title_lbl is not None:
            from . import seasonal
            self.shown_title = seasonal.title(self.plain_title)
            set_title(self._title_lbl, self.shown_title)

    def is_expanded(self) -> bool:
        return self.header is None or self.header.isChecked()

    def set_expanded(self, on: bool):
        if self.header is not None:
            self.header.setChecked(bool(on))

    def _on_collapse(self, on: bool):
        if self._folder is not None:
            self._folder.set(on)
        self.header.update()


class PageBackdrop(QWidget):
    """Container that tiles a faint pixel grid over its stylesheet background
    on the voxel skin. Large flat areas otherwise read as a dead black void;
    the grid gives them the graph-paper texture the skin is built around.
    In December the snow falls here as well (snow.Snowfall), on either skin."""

    _STEP = 8          # px between dots
    _MAJOR = 4         # every Nth dot is brighter
    _SPARKS = 30       # dots lit at any one time
    _TICK = 60         # ms between frames

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._tile = None
        self._sparks = []
        self._snow = None
        self._covered = []          # what the snow falls behind
        self._frames = 0
        self._timer = QTimer(self)
        self._timer.setInterval(self._TICK)
        self._timer.timeout.connect(self._advance)
        self.refresh_theme()

    # --- twinkle ----------------------------------------------------
    def _spawn(self):
        """A dot on the grid, with a phase that runs 0..1 and dies."""
        cols = max(1, self.width() // self._STEP)
        rows = max(1, self.height() // self._STEP)
        return [random.randrange(cols) * self._STEP,
                random.randrange(rows) * self._STEP,
                0.0,
                random.uniform(0.015, 0.05)]

    def _dirty(self, spark):
        return QRect(spark[0] - 1, spark[1] - 1, 4, 4)

    def _advance(self):
        # Nothing repaints while the user is in the game: the bot runs for
        # hours with this window in the background, and a idling animation
        # has no business taking frames from it.
        if not self.isVisible() or not self.window().isActiveWindow():
            return
        for sp in self._sparks:
            self.update(self._dirty(sp))
            sp[2] += sp[3]
            if sp[2] >= 1.0:
                sp[:] = self._spawn()
            self.update(self._dirty(sp))
        if self._snow is not None:
            for rect in self._snow.step(self._TICK / 1000.0, self._covers()):
                self.update(rect)

    def _covers(self) -> list:
        """Where the cards and the log view are: the snow falls behind
        them. They are looked up about once a second and placed every
        frame, as a page scrolls under them."""
        self._frames += 1
        if self._frames % 16 == 1:
            self._covered = [w for kind in (Card, QPlainTextEdit)
                             for w in self.findChildren(kind)]
        out = []
        for w in self._covered:
            try:
                if not w.isVisible():
                    continue
                at = w.mapTo(self, QPoint(0, 0))
            except RuntimeError:            # deleted since the last look
                self._frames = 0
                continue
            out.append((at.x(), at.y(), at.x() + w.width(),
                        at.y() + w.height()))
        return out

    def _animate(self):
        if self.isVisible() and (self._tile is not None
                                 or self._snow is not None):
            self._timer.start()
        else:
            self._timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        self._animate()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._snow is not None:
            self._snow.resize(self.width(), self.height())

    def refresh_theme(self):
        from . import seasonal
        from .skins import is_voxel
        if seasonal.is_jollybee():
            if self._snow is None:
                from .snow import Snowfall
                self._snow = Snowfall()
                self._snow.resize(self.width(), self.height())
        else:
            self._snow = None
        if not is_voxel():
            self._tile = None
            self._sparks = []
            self._animate()
            self.update()
            return
        span = self._STEP * self._MAJOR
        tile = QPixmap(span, span)
        tile.fill(Qt.GlobalColor.transparent)
        p = QPainter(tile)
        for y in range(0, span, self._STEP):
            for x in range(0, span, self._STEP):
                major = (x == 0 and y == 0)
                size = 2 if major else 1
                p.fillRect(x, y, size, size,
                           QColor(255, 255, 255, 34 if major else 13))
        p.end()
        self._tile = tile
        self._sparks = [self._spawn() for _ in range(self._SPARKS)]
        self._animate()
        self.update()

    def paintEvent(self, event):
        # The stylesheet background is already painted by the time we get
        # here (WA_StyledBackground); this only lays the grid and the snow
        # over it.
        super().paintEvent(event)
        if self._tile is None and self._snow is None:
            return
        area = event.rect()
        p = QPainter(self)
        if self._tile is not None:
            p.drawTiledPixmap(area, self._tile, QPoint(area.x(), area.y()))
            # Sparks are drawn per-frame, but each one only ever dirties a
            # 4x4 rect, so a frame repaints ~300px total rather than the
            # whole page.
            for x, y, phase, _speed in self._sparks:
                if not area.intersects(QRect(x - 1, y - 1, 4, 4)):
                    continue
                glow = math.sin(math.pi * phase)
                p.fillRect(x, y, 2, 2,
                           QColor(255, 255, 255, int(130 * glow)))
        if self._snow is not None:
            self._snow.paint(p, area)


class ElidedLabel(QLabel):
    """Single-line label that shortens with an ellipsis when the space runs
    out. A plain QLabel does not: it clips, slicing the last glyph in half,
    and its full text width becomes a hard layout minimum that can push a
    whole page wider than the window."""

    def __init__(self, text: str = "", parent: QWidget | None = None,
                 mode=Qt.TextElideMode.ElideRight, **kwargs):
        super().__init__(parent, **kwargs)
        self._full = ""
        self._mode = mode
        self.setText(text)

    def setText(self, text: str):
        self._full = text or ""
        self.setToolTip(self._full)
        self.updateGeometry()
        self._elide()

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(fm.horizontalAdvance(self._full), fm.height())

    def minimumSizeHint(self) -> QSize:
        # Small but non-zero, and the size POLICY stays Preferred. A policy of
        # Ignored also makes the layout place the next widget as if this label
        # were zero-wide, so the label then overpaints its neighbour.
        fm = QFontMetrics(self.font())
        return QSize(fm.horizontalAdvance("..."), fm.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        fm = QFontMetrics(self.font())
        QLabel.setText(self, fm.elidedText(
            self._full, self._mode, max(0, self.width())))


class HRule(QFrame):
    """Thin horizontal divider."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("hrule")
        self.setFixedHeight(1)


def _stat_label(text: str, parent) -> QWidget:
    """A tile's caption: the pixel face on voxel, small tracked capitals
    on legacy."""
    try:
        from .skins import is_voxel
        if is_voxel():
            from .voxel import PixelLabel
            lbl = PixelLabel(text, pixel=2, color=Colors.TEXT_TERTIARY,
                             parent=parent)
            lbl.setObjectName("statTileLabel")
            return lbl
    except Exception:
        pass
    lbl = QLabel(text.upper(), parent)
    lbl.setObjectName("statTileLabel")
    return lbl


class StatTiles(QWidget):
    """Horizontal stat strip: each cell is a value over an uppercase label,
    separated by thin dividers. Pass (label, value) or (label, value, accent)."""

    def __init__(self, stats, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("statTiles")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._values: dict[str, QLabel] = {}

        for i, spec in enumerate(stats):
            label, value = spec[0], spec[1]
            accent = spec[2] if len(spec) > 2 else False
            if i > 0:
                div = QFrame(self)
                div.setObjectName("statTileDivider")
                div.setFixedWidth(1)
                row.addWidget(div)

            cell = QWidget(self)
            cell.setObjectName("statTile")
            cv = QVBoxLayout(cell)
            left = 0 if i == 0 else Sizing.SPACE_XL
            cv.setContentsMargins(left, Sizing.SPACE_XS,
                                  Sizing.SPACE_XL, Sizing.SPACE_XS)
            cv.setSpacing(Sizing.SPACE_XXS)

            val = QLabel(value, cell)
            val.setObjectName("statTileValueAccent" if accent
                              else "statTileValue")
            cv.addWidget(val)

            cv.addWidget(_stat_label(label, cell))

            row.addWidget(cell, stretch=1)
            self._values[label] = val

    def set_value(self, label: str, value: str):
        if label in self._values:
            self._values[label].setText(value)


class PrimaryButton(QPushButton):
    """Yellow accent CTA button."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("primaryCta")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(30)


class GhostButton(QPushButton):
    """Outlined secondary action button."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("ghostBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(30)


class LinkButton(QPushButton):
    """Inline text-only link button (accent on hover)."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("linkBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)


class KeyCaptureButton(QPushButton):
    """Click to record a hotkey. Esc cancels, Backspace/Delete clears."""

    binding_changed = Signal(str)

    def __init__(self, binding: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("keyCapture")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(140)
        self._binding = binding
        self._capturing = False
        self._render()
        self.clicked.connect(self._start_capture)

    def _start_capture(self):
        self._capturing = True
        self.setText("Press keys…")
        self.setProperty("capturing", "true")
        self.style().unpolish(self)
        self.style().polish(self)
        self.setFocus()

    def _stop_capture(self):
        self._capturing = False
        self.setProperty("capturing", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self._render()

    def _render(self):
        self.setText(self._binding or "Unbound")

    def binding(self) -> str:
        return self._binding

    def set_binding(self, binding: str):
        self._binding = binding
        self._render()

    def event(self, event):
        # While recording, the keys belong to this button: without this a
        # window shortcut (the search bar's Ctrl+K) fires instead and the
        # combination can never be bound.
        # Qt calls event() while the button is still being constructed.
        if (getattr(self, "_capturing", False)
                and event.type() == QEvent.Type.ShortcutOverride):
            event.accept()
            return True
        return super().event(event)

    def focusOutEvent(self, event):
        if getattr(self, "_capturing", False):
            self._stop_capture()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if not self._capturing:
            return super().keyPressEvent(event)
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._stop_capture()
            return
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self._binding = ""
            self._stop_capture()
            self.binding_changed.emit(self._binding)
            return
        # Need a non-modifier key.
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt,
                   Qt.Key.Key_Meta):
            return
        mods = event.modifiers()
        parts = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        key_name = QKeySequence(key).toString()
        if key_name:
            parts.append(key_name)
        self._binding = "+".join(parts)
        self._stop_capture()
        self.binding_changed.emit(self._binding)


class PageHeader(QWidget):
    """Page title on the left, optional action buttons on the right."""

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("pageHeader")

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, Sizing.SPACE_LG)
        row.setSpacing(Sizing.SPACE_MD)

        from . import seasonal
        self.plain_title = title
        self._title = _title_label(seasonal.title(title), self, pixel=3,
                                   section=False)
        row.addWidget(self._title)
        row.addStretch(1)
        self._row = row

        self._actions_row = QHBoxLayout()
        self._actions_row.setSpacing(Sizing.SPACE_SM)
        row.addLayout(self._actions_row)

    def add_action(self, widget: QWidget):
        self._actions_row.addWidget(widget)

    def add_badge(self, widget: QWidget):
        """A small plate right after the title."""
        self._row.insertWidget(1, widget, 0, Qt.AlignmentFlag.AlignVCenter)

    def rebuild_brand(self):
        """The season was switched (skins._rebrand_running_app)."""
        from . import seasonal
        set_title(self._title, seasonal.title(self.plain_title))


def windows_logo_pixmap(size: int = 18) -> "QPixmap":
    """Painter-drawn Windows 4-pane logo (no PNG/SVG asset needed)."""
    from PySide6.QtCore import QRectF, Qt as _Qt
    from PySide6.QtGui import QColor, QPainter, QPixmap

    pix = QPixmap(size, size)
    pix.fill(_Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(_Qt.PenStyle.NoPen)
    p.setBrush(QColor("#00A4EF"))                       # Microsoft blue
    gap = max(1.0, size / 14.0)
    pane = (size - gap) / 2.0
    p.drawRect(QRectF(0,            0,            pane, pane))
    p.drawRect(QRectF(pane + gap,   0,            pane, pane))
    p.drawRect(QRectF(0,            pane + gap,   pane, pane))
    p.drawRect(QRectF(pane + gap,   pane + gap,   pane, pane))
    p.end()
    return pix


class SettingRow(QWidget):
    """Preference row: title + control on one line. `leading_icon` flags
    rows that reach outside the macro."""

    def __init__(self, title: str, control: QWidget,
                 parent: QWidget | None = None,
                 leading_icon=None, rail: int | None = None):
        super().__init__(parent)
        self.setObjectName("settingRow")
        self.title_text = title
        # `rail` fixes the row's width so every trailing control lands on the
        # same vertical line instead of the panel's right edge. Without it a
        # wide panel opens a 200-400px gap between a label and its own switch
        # and the eye re-acquires the pairing on every row. A MINIMUM, not a
        # maximum: a label longer than the rail pushes the row out rather than
        # being clipped, which matters at larger font scales.
        if rail:
            self.setMinimumWidth(int(rail))
            self.setSizePolicy(QSizePolicy.Policy.Fixed,
                               QSizePolicy.Policy.Preferred)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, Sizing.SPACE_SM, 0, Sizing.SPACE_SM)
        outer.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(Sizing.SPACE_LG)

        if leading_icon is not None:
            icon_lbl = QLabel(self)
            icon_lbl.setPixmap(leading_icon)
            icon_lbl.setFixedSize(leading_icon.size())
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            title_row.addWidget(icon_lbl,
                                alignment=Qt.AlignmentFlag.AlignVCenter)
            # Tighter gap so icon+title read as one unit.
            title_row.setSpacing(Sizing.SPACE_SM)

        title_lbl = QLabel(title, self)
        title_lbl.setObjectName("settingTitle")
        title_row.addWidget(title_lbl, stretch=1)
        title_row.addWidget(control, alignment=Qt.AlignmentFlag.AlignVCenter)
        # AlignVCenter stops the row growing to the control, so state the
        # height the control needs. sizeHint() is -1 on a control sized with
        # setFixedSize (Toggle), and Qt uses an explicit minimumHeight in
        # place of minimumSizeHint, so reading sizeHint alone floors the row
        # BELOW its own content instead of above it.
        self.setMinimumHeight(max(control.sizeHint().height(),
                                  control.minimumSizeHint().height(),
                                  control.minimumHeight())
                              + 2 * Sizing.SPACE_SM)
        outer.addLayout(title_row)


class Squares(QWidget):
    """A small number picked with squares: a click fills them up to that one,
    a click on the last filled one takes it back."""
    valueChanged = Signal(int)
    _SIDE, _GAP = 18, 6

    def __init__(self, most: int, value: int = 0, parent: QWidget | None = None):
        super().__init__(parent)
        self._most, self._value = most, value
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(self._most * (self._SIDE + self._GAP) - self._GAP, self._SIDE)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def value(self) -> int:
        return self._value

    def setValue(self, value: int):
        value = max(0, min(self._most, int(value)))
        if value != self._value:
            self._value = value
            self.update()
            self.valueChanged.emit(value)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        n = min(self._most, int(event.position().x()) // (self._SIDE + self._GAP) + 1)
        self.setValue(n - 1 if n == self._value else n)

    def keyPressEvent(self, event):
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step is None:
            return super().keyPressEvent(event)
        self.setValue(self._value + step)

    def paintEvent(self, _event):
        p = QPainter(self)
        for n in range(self._most):
            x = n * (self._SIDE + self._GAP)
            on = n < self._value
            p.fillRect(x, 0, self._SIDE, self._SIDE,
                       QColor(Colors.ACCENT if on else Colors.TEXT_TERTIARY))
            if not on:
                p.fillRect(x + 2, 2, self._SIDE - 4, self._SIDE - 4, QColor(Colors.BG_BASE))
        p.end()


class Toggle(QAbstractButton):
    """Sliding switch: painted track + animated thumb."""

    _W, _H, _MARGIN = 46, 26, 3
    # Voxel runs a tighter grid, so the switch shrinks with it.
    _VOX_W, _VOX_H, _VOX_MARGIN = 34, 18, 3

    def __init__(self, default: bool = False,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("toggle")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._apply_metrics()

        self._pos = 1.0 if default else 0.0
        self.setChecked(default)

        # Monochrome on-state; accent is reserved for primary actions.
        self._track_off = QColor(Colors.BG_HOVER)
        self._track_on = QColor("#d8d8dc")
        self._thumb_off = QColor(Colors.TEXT_TERTIARY)
        self._thumb_on = QColor(Colors.BG_BASE)

        self._anim = QPropertyAnimation(self, b"thumbPos", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _apply_metrics(self):
        from .skins import is_voxel
        if is_voxel():
            self._w, self._h, self._margin = (
                self._VOX_W, self._VOX_H, self._VOX_MARGIN)
        else:
            self._w, self._h, self._margin = self._W, self._H, self._MARGIN
        self.setFixedSize(self._w, self._h)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        # setFixedSize alone leaves sizeHint at QSize(-1, -1), which any row
        # that sizes itself from its control reads as "no height needed".
        return QSize(self._w, self._h)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def refresh_theme(self):
        """Re-read theme colours after a live theme change."""
        self._track_off = QColor(Colors.BG_HOVER)
        self._thumb_off = QColor(Colors.TEXT_TERTIARY)
        self._thumb_on = QColor(Colors.BG_BASE)
        self._apply_metrics()
        self.update()

    def _animate(self, checked: bool):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def _get_pos(self) -> float:
        return self._pos

    def _set_pos(self, value: float):
        self._pos = value
        self.update()

    thumbPos = Property(float, _get_pos, _set_pos)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)

        # Paint the rect we were actually given: painting the class constants
        # instead means a short row slices the control flat.
        box = QRectF(self.rect())
        radius = box.height() / 2.0
        track = _lerp_color(self._track_off, self._track_on, self._pos)
        p.setBrush(track)
        p.drawRoundedRect(box, _rad(radius), _rad(radius))

        thumb_d = box.height() - 2 * self._margin
        travel = box.width() - 2 * self._margin - thumb_d
        x = box.x() + self._margin + self._pos * travel
        y = box.y() + self._margin
        thumb = _lerp_color(self._thumb_off, self._thumb_on, self._pos)
        p.setBrush(thumb)
        # A round knob inside a square track looks like a mistake, so the
        # voxel skin squares the knob too.
        if _rad(radius):
            p.drawEllipse(QRectF(x, y, thumb_d, thumb_d))
        else:
            p.drawRect(QRectF(x, y, thumb_d, thumb_d))


class IconlessTabBar(QWidget):
    """Horizontal text-only tab strip; active tab has a sliding underline."""

    selection_changed = Signal(str)

    def __init__(self, tabs, default=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("iconlessTabBar")
        self._buttons: dict[str, QPushButton] = {}
        self._current: str | None = None
        self._underline = QRectF()

        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(0)
        self._row.addStretch(1)

        self._anim = QPropertyAnimation(self, b"underlineGeom", self)
        self._anim.setDuration(Motion.QUICK)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.set_tabs(tabs, default)

    def set_tabs(self, tabs, default=None):
        """Rebuild the tab buttons (for dynamic tab sets)."""
        for btn in self._buttons.values():
            self._row.removeWidget(btn)
            btn.setParent(None)
            btn.deleteLater()
        self._buttons = {}

        bold = QFontMetrics(ui_font(Fonts.SIZE_SM, QFont.Weight.DemiBold))
        for i, label in enumerate(tabs):
            btn = QPushButton(label, self)
            btn.setObjectName("tabBtn")
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=label: self._emit(k))
            # The checked tab is set bolder than the face its hint is
            # measured in: room for the bold face, or it is cut short.
            btn.setMinimumWidth(bold.horizontalAdvance(label) + 2 * 16 + 6)
            self._row.insertWidget(i, btn)  # before trailing stretch
            self._buttons[label] = btn

        target = default if default in self._buttons else (tabs[0] if tabs else None)
        if target is not None:
            self._buttons[target].setChecked(True)
            self._current = target

    def _emit(self, label: str):
        self._current = label
        self._animate_to(label)
        self.selection_changed.emit(label)

    def _underline_rect(self, label: str) -> QRectF:
        b = self._buttons[label]
        g = b.geometry()
        return QRectF(g.x(), g.bottom() - 1, g.width(), 2)

    def _animate_to(self, label: str):
        if label not in self._buttons:
            return
        self._anim.stop()
        self._anim.setStartValue(self._underline)
        self._anim.setEndValue(self._underline_rect(label))
        self._anim.start()

    def _get_underline(self) -> QRectF:
        return self._underline

    def _set_underline(self, r: QRectF):
        self._underline = r
        self.update()

    underlineGeom = Property(QRectF, _get_underline, _set_underline)

    def showEvent(self, event):
        super().showEvent(event)
        if self._current and self._current in self._buttons:
            self._underline = self._underline_rect(self._current)
            self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if (self._current and self._current in self._buttons
                and self._anim.state() != QPropertyAnimation.State.Running):
            self._underline = self._underline_rect(self._current)
            self.update()

    def paintEvent(self, _event):
        if self._underline.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(Colors.ACCENT))
        p.drawRoundedRect(self._underline, _rad(1), _rad(1))

    def selected(self) -> str:
        for label, btn in self._buttons.items():
            if btn.isChecked():
                return label
        return ""


class Segmented(QWidget):
    """Mutually-exclusive selector: rounded track + sliding highlight pill.
    With `per_row` the options stand in rows of that many."""

    selection_changed = Signal(str)
    locked_clicked = Signal(str)     # a click on a locked option

    _INSET = 3  # gap between track edge and pill

    def __init__(self, options, default=None, parent: QWidget | None = None,
                 per_row: int = 0):
        super().__init__(parent)
        self.setObjectName("segmented")
        # Fixed size policy so neighbours can't squeeze button labels off.
        self.setSizePolicy(QSizePolicy.Policy.Fixed,
                           QSizePolicy.Policy.Fixed)
        grid = QGridLayout(self)
        grid.setContentsMargins(self._INSET, self._INSET,
                                self._INSET, self._INSET)
        grid.setSpacing(0)
        self._buttons: dict[str, QPushButton] = {}
        self._locked: set[str] = set()
        self._current: str | None = None
        self._pill = QRectF()
        self._pill_fill = "#e8e8ea"
        self.refresh_theme()

        for i, label in enumerate(options):
            btn = QPushButton(label, self)
            btn.setObjectName("segmentedItem")
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=label: self._on_click(k))
            grid.addWidget(btn, *divmod(i, per_row or len(options)))
            self._buttons[label] = btn

        self._anim = QPropertyAnimation(self, b"pillGeom", self)
        self._anim.setDuration(Motion.NORMAL)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        target = default if default in self._buttons else (
            options[0] if options else None)
        if target is not None:
            self._buttons[target].setChecked(True)
            self._current = target

    def refresh_theme(self):
        """A white pill is the v2 look; on voxel the selected segment is the
        accent block, which is the only saturated shape in the skin."""
        from .skins import is_voxel
        self._pill_fill = Colors.ACCENT if is_voxel() else "#e8e8ea"
        self.update()

    def set_locked(self, label: str, tooltip: str = ""):
        """Make one option unselectable. It stays in place, dimmed, and a
        click on it is reported through `locked_clicked` instead of
        selecting it."""
        btn = self._buttons.get(label)
        if btn is None:
            return
        self._locked.add(label)
        btn.setStyleSheet(f"color: {Colors.TEXT_TERTIARY};")
        btn.setCursor(Qt.CursorShape.ForbiddenCursor)
        if tooltip:
            btn.setToolTip(tooltip)
        if self._current == label:
            other = next((k for k in self._buttons
                          if k not in self._locked), None)
            if other is not None:
                self._buttons[other].setChecked(True)
                self._current = other
                self._pill = self._pill_rect(other)
                self.update()

    def _on_click(self, label: str):
        if label in self._locked:
            # The button toggled itself on the click; put the mark back.
            if self._current in self._buttons:
                self._buttons[self._current].setChecked(True)
            self.locked_clicked.emit(label)
            return
        if label == self._current:
            return
        self._current = label
        self._animate_to(label)
        self.selection_changed.emit(label)

    def _pill_rect(self, label: str) -> QRectF:
        return QRectF(self._buttons[label].geometry())

    def _animate_to(self, label: str):
        if label not in self._buttons:
            return
        self._anim.stop()
        self._anim.setStartValue(self._pill)
        self._anim.setEndValue(self._pill_rect(label))
        self._anim.start()

    def _get_pill(self) -> QRectF:
        return self._pill

    def _set_pill(self, r: QRectF):
        self._pill = r
        self.update()

    pillGeom = Property(QRectF, _get_pill, _set_pill)

    def showEvent(self, event):
        super().showEvent(event)
        if self._current:
            self._pill = self._pill_rect(self._current)
            self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if (self._current
                and self._anim.state() != QPropertyAnimation.State.Running):
            self._pill = self._pill_rect(self._current)
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)

        # Track. Cap the corner radius so the rounded ends do not grow with the
        # control height (which scales with the font at high display scaling)
        # and clip the labels. A fixed radius keeps a constant, small inset.
        track = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        track_r = min(track.height() / 2.0, float(Sizing.RADIUS_PILL or 11))
        p.setBrush(QColor(Colors.BG_OVERLAY))
        p.drawRoundedRect(track, _rad(track_r), _rad(track_r))

        # Sliding pill.
        if not self._pill.isNull():
            pill_r = min(self._pill.height() / 2.0,
                         float(Sizing.RADIUS_PILL or 11) - 2)
            p.setBrush(QColor(self._pill_fill))
            p.drawRoundedRect(self._pill, _rad(pill_r), _rad(pill_r))

    def selected(self) -> str:
        for label, btn in self._buttons.items():
            if btn.isChecked():
                return label
        return ""

    def set_selected(self, label: str):
        if label in self._locked:
            return
        if label in self._buttons and label != self._current:
            self._buttons[label].setChecked(True)
            self._current = label
            self._animate_to(label)

    def set_interactive(self, on: bool):
        """Enable at full opacity, or disable and dim."""
        self.setEnabled(bool(on))
        if on:
            self.setGraphicsEffect(None)
        else:
            eff = QGraphicsOpacityEffect(self)
            eff.setOpacity(0.38)
            self.setGraphicsEffect(eff)


class _AnimatedChip(QAbstractButton):
    """Chip that fades between colour states. `_go(bg, bd, fg, bold)`
    animates; `_set(...)` snaps instantly."""

    _HPAD = 14
    _VPAD = 4
    _MIN_H = 26

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setText(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        f = self.font()
        f.setPointSize(Fonts.SIZE_SM)
        self.setFont(f)
        self._hover = False
        self._bg = QColor(Colors.BG_OVERLAY)
        self._bd = QColor(Colors.BORDER_SUBTLE)
        self._fg = QColor(Colors.TEXT_SECONDARY)
        self._bold = False
        self._from = (QColor(self._bg), QColor(self._bd), QColor(self._fg))
        self._to = self._from
        self._anim = QPropertyAnimation(self, b"chipBlend", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _go(self, bg, bd, fg, bold: bool = False):
        self._from = (QColor(self._bg), QColor(self._bd), QColor(self._fg))
        self._to = (QColor(bg), QColor(bd), QColor(fg))
        self._bold = bold
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def _set(self, bg, bd, fg, bold: bool = False):
        self._bg, self._bd, self._fg = QColor(bg), QColor(bd), QColor(fg)
        self._from = self._to = (QColor(bg), QColor(bd), QColor(fg))
        self._bold = bold
        self.update()

    def _current_colors(self):
        """Subclasses return current (bg, bd, fg, bold) for theme refresh."""
        return None

    def refresh_theme(self):
        cols = self._current_colors()
        if cols:
            self._set(*cols)

    def _get_blend(self) -> float:
        return 0.0

    def _set_blend(self, t: float):
        self._bg = _lerp_color(self._from[0], self._to[0], t)
        self._bd = _lerp_color(self._from[1], self._to[1], t)
        self._fg = _lerp_color(self._from[2], self._to[2], t)
        self.update()

    chipBlend = Property(float, _get_blend, _set_blend)

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self.text()) + 2 * self._HPAD + 2,
                     max(self._MIN_H, fm.height() + 2 * self._VPAD))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_frame(p)
        self._paint_label(p, self.rect())

    def _paint_frame(self, p):
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        radius = 0.0  # sharp corners
        bg = QColor(self._bg)
        bd = QColor(self._bd)
        if self._hover:
            bg = bg.lighter(118)
            bd = bd.lighter(130)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, _rad(radius), _rad(radius))
        pen = QPen(bd)
        pen.setWidthF(1.0)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, _rad(radius), _rad(radius))

    def _paint_label(self, p, rect):
        f = self.font()
        f.setWeight(QFont.Weight.DemiBold if self._bold
                    else QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(self._fg)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())


class _CheckChip(_AnimatedChip):
    """Checkable animated chip - fades to the 'on' colours when checked."""

    @staticmethod
    def _off_cols():
        return (Colors.BG_OVERLAY, Colors.BORDER_SUBTLE,
                Colors.TEXT_SECONDARY, False)

    @staticmethod
    def _on_cols():
        return (Colors.BG_HOVER, Colors.TEXT_TERTIARY, Colors.TEXT_PRIMARY, True)

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self._set(*self._off_cols())
        self.toggled.connect(self._on_toggle)

    def _on_toggle(self, on: bool):
        self._go(*(self._on_cols() if on else self._off_cols()))

    def _current_colors(self):
        return self._on_cols() if self.isChecked() else self._off_cols()


class _OrderChip(_AnimatedChip):
    """Chip used by ClickOrderGrid. Behaves like a non-checkable button
    that the grid drives between off (plain name) and on (numbered) by
    setting the label text + animating to the on/off colours from
    _CheckChip's palette. The grid handles the ordinal renumbering. A
    sinner's chip wears their emblem."""

    _ICON = 18

    def __init__(self, name: str, parent: QWidget | None = None):
        super().__init__(name, parent)
        self._name = name
        self._rank: int | None = None
        from .giftart import sinner_icon
        pm = QPixmap(sinner_icon(name))
        self._emblem = (pm.scaled(self._ICON, self._ICON,
                                  Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
                        if not pm.isNull() else pm)
        self._set(*_CheckChip._off_cols())

    def name(self) -> str:
        return self._name

    def rank(self) -> int | None:
        return self._rank

    def set_rank(self, rank: int | None):
        """rank=None deselects, any positive int turns the chip on with
        a leading 'N. ' prefix on the label."""
        self._rank = rank
        if rank is None:
            self.setText(self._name)
            self._go(*_CheckChip._off_cols())
        else:
            self.setText(f"{rank}. {self._name}")
            self._go(*_CheckChip._on_cols())

    def _current_colors(self):
        return (_CheckChip._on_cols() if self._rank is not None
                else _CheckChip._off_cols())

    def sizeHint(self) -> QSize:
        f = QFont(self.font())
        f.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetrics(f)
        w = fm.horizontalAdvance(self.text()) + 2 * self._HPAD + 2
        if not self._emblem.isNull():
            w += self._ICON + Sizing.SPACE_SM
        return QSize(w, max(self._MIN_H, fm.height() + 2 * self._VPAD))

    def _paint_label(self, p, rect):
        if self._emblem.isNull():
            super()._paint_label(p, rect)
            return
        p.drawPixmap(rect.left() + self._HPAD,
                     rect.top() + (rect.height() - self._emblem.height()) // 2,
                     self._emblem)
        f = self.font()
        f.setWeight(QFont.Weight.DemiBold if self._bold
                    else QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(self._fg)
        p.drawText(rect.adjusted(self._HPAD + self._ICON + Sizing.SPACE_SM,
                                 0, -self._HPAD, 0),
                   int(Qt.AlignmentFlag.AlignLeft
                       | Qt.AlignmentFlag.AlignVCenter), self.text())


class ClickOrderGrid(QWidget):
    """Fixed grid of name chips that records the click order. Each chip
    is initially off; clicking an off chip turns it on and assigns the
    next ordinal (1, 2, ...). Clicking an on chip removes it and
    renumbers every higher-ranked chip down by 1 so the order stays
    1..N with no gaps.

    `names` is a flat list laid out left-to-right and wrapped to the width
    available; `rows`/`cols` are kept as the caller's shape hint but no
    longer pin a minimum width (a fixed column count made the last column
    unreachable off the right edge on narrow windows). `max_picks=None`
    means no cap; an explicit cap reverts any click that would push the
    count past it."""

    changed = Signal()

    def __init__(self, names, rows: int = 2, cols: int = 6,
                 max_picks: int | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("clickOrderGrid")
        self._rows = max(1, int(rows))
        self._cols = max(1, int(cols))
        self._max = max_picks if max_picks is None else max(0, int(max_picks))
        # Preserve insertion order so order() walks chips in the same
        # visual layout the grid presents.
        self._chips: dict[str, _OrderChip] = {}
        self._order: list[str] = []
        self._restoring = False  # suppress changed emits during set_order

        flow = FlowLayout(self, spacing=Sizing.SPACE_XS)
        for name in list(names)[:self._rows * self._cols]:
            chip = _OrderChip(name, self)
            chip.clicked.connect(lambda _c=False, n=name: self._toggle(n))
            flow.addWidget(chip)
            self._chips[name] = chip

    def _toggle(self, name: str):
        chip = self._chips.get(name)
        if chip is None:
            return
        if chip.rank() is not None:
            # ON -> OFF: drop from the order and renumber the rest.
            self._order.remove(name)
            chip.set_rank(None)
            for i, n in enumerate(self._order):
                self._chips[n].set_rank(i + 1)
        else:
            # OFF -> ON, but respect the cap by reverting silently.
            if self._max is not None and len(self._order) >= self._max:
                return
            self._order.append(name)
            chip.set_rank(len(self._order))
        if not self._restoring:
            self.changed.emit()

    def order(self) -> list:
        """Picked names in click order (length 0..max_picks)."""
        return list(self._order)

    def set_order(self, names):
        """Clear, then re-click each name in the given order. Unknown
        names are skipped; anything past max_picks (if set) is dropped.
        Programmatic - does not emit `changed`."""
        self._restoring = True
        try:
            self.clear()
            for n in names or []:
                if n in self._chips and self._chips[n].rank() is None:
                    if self._max is not None and len(self._order) >= self._max:
                        break
                    self._toggle(n)
        finally:
            self._restoring = False

    def clear(self):
        """Deselect every chip. Programmatic - does not emit `changed`."""
        for n in list(self._order):
            self._chips[n].set_rank(None)
        self._order.clear()


class _GridChipDelegate(QStyledItemDelegate):
    """Paints a fixed-column OrderedList cell as a rounded chip: a checkbox
    on the left and the label on the right, word-wrapping a long label to a
    second line instead of eliding it. The default list-mode delegate cuts
    names like "1. Don Quixote" to "1. Don ..."; this draws everything by
    hand so it wraps. The look mirrors the #orderedList QSS."""

    def paint(self, painter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cell = option.rect.adjusted(3, 2, -4, -2)

        checkable = bool(index.flags() & Qt.ItemFlag.ItemIsUserCheckable)
        cs = index.data(Qt.ItemDataRole.CheckStateRole)
        # CheckStateRole comes back as an int (2) or the enum depending on the
        # binding; accept either without converting (int() on some values can
        # fault) so the comparison is reliable.
        checked = cs == Qt.CheckState.Checked or cs == 2
        st = option.state
        hover = bool(st & QStyle.StateFlag.State_MouseOver)
        selected = bool(st & QStyle.StateFlag.State_Selected)

        # Chip body.
        bg = QColor(Colors.BG_OVERLAY if (hover or selected) else Colors.BG_RAISED)
        if selected:
            bd = QColor(Colors.ACCENT)
        elif hover:
            bd = QColor(Colors.BORDER_STRONG)
        else:
            bd = QColor(Colors.BORDER_SUBTLE)
        painter.setPen(QPen(bd, 1))
        painter.setBrush(bg)
        painter.drawRoundedRect(
            QRectF(cell).adjusted(0.5, 0.5, -0.5, -0.5),
            Sizing.RADIUS_SM, Sizing.RADIUS_SM)

        # Checkbox indicator.
        text_left = cell.left() + 12
        if checkable:
            box = QRect(cell.left() + 10, cell.center().y() - 8, 16, 16)
            if checked:
                painter.setPen(QPen(QColor("#d8d8dc"), 1))
                painter.setBrush(QColor("#d8d8dc"))
                painter.drawRoundedRect(box, _rad(4), _rad(4))
                painter.setPen(QPen(QColor(Colors.BG_BASE), 2))
                painter.drawLine(box.left() + 3, box.center().y() + 1,
                                 box.center().x(), box.bottom() - 3)
                painter.drawLine(box.center().x(), box.bottom() - 3,
                                 box.right() - 2, box.top() + 4)
            else:
                painter.setPen(QPen(QColor(Colors.BORDER_STRONG), 1))
                painter.setBrush(QColor(Colors.BG_OVERLAY))
                painter.drawRoundedRect(box, _rad(4), _rad(4))
            text_left = box.right() + 8

        # Label, word-wrapped, vertically centred. Excluded (unchecked)
        # sinners read dimmer so the ticked, ordered ones stand out.
        text_rect = QRect(text_left, cell.top(),
                          cell.right() - text_left - 6, cell.height())
        painter.setPen(QColor(Colors.TEXT_PRIMARY if (checked or not checkable)
                              else Colors.TEXT_TERTIARY))
        painter.setFont(option.font)
        flags = (int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                 | int(Qt.TextFlag.TextWordWrap))
        painter.drawText(text_rect, flags,
                         index.data(Qt.ItemDataRole.DisplayRole) or "")
        painter.restore()


class OrderedList(QListWidget):
    """Drag-to-reorder list backed by QListWidget's internal move. Drag
    a row up or down to reprioritise. Optionally checkable (for
    include/exclude, e.g. sinners); `icons` maps an item to the image
    shown before its label. Auto-renumbers and sizes to its content so
    the page scroll - not an internal scrollbar - handles overflow."""

    changed = Signal()

    def __init__(self, items, checkable: bool = False, checked=None,
                 wrap: bool = False, cols: int = 0, icons=None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("orderedList")
        self._checkable = checkable
        self._icons = dict(icons or {})
        if self._icons:
            self.setIconSize(QSize(26, 26))
        self._wrap = wrap or bool(cols)
        # Preferred fixed column count (e.g. 6 for the 12 sinners -> a 2x6
        # grid like the in-game roster). 0 means auto (pick from width).
        self._wrap_cols = cols
        self.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        # Fixed-grid cells are narrower, so allow text to wrap to two lines
        # (taller rows) instead of eliding long names like "Don Quixote".
        self._relaying = False     # re-entrancy guard for _relayout_wrap
        self._wrap_row_h = 52 if cols else 38
        self._wrap_min_cw = 150 if cols else 150  # floor width per cell
        self._wrap_pref_cw = 230   # auto mode: aim for roughly this
        if self._wrap:
            # Multi-column grid: items flow left-to-right and wrap, so a
            # long list fills the available width instead of forming a tall,
            # narrow column with empty space beside it. Cell width is
            # recomputed from the viewport (see _relayout_wrap) so columns
            # stretch to consume the full width evenly. Order is row-major.
            self.setFlow(QListWidget.Flow.LeftToRight)
            self.setWrapping(True)
            self.setResizeMode(QListWidget.ResizeMode.Adjust)
            self.setGridSize(QSize(self._wrap_pref_cw, self._wrap_row_h))
            if cols:
                # A custom delegate draws each cell and word-wraps long names
                # (e.g. "1. Don Quixote") to a second line; the default list
                # delegate would elide them. Per-item sizing (not uniform) so
                # the pinned cell sizes from _relayout_wrap take effect.
                self.setUniformItemSizes(False)
                self.setItemDelegate(_GridChipDelegate(self))
            else:
                self.setUniformItemSizes(True)
        self._populate(items, checked)
        self.itemChanged.connect(self._after)
        self.model().rowsMoved.connect(self._after)
        # InternalMove drag swallows the checkbox-indicator click, so
        # toggle inclusion explicitly on a plain click instead.
        if checkable:
            self.itemClicked.connect(self._toggle_item)

    def _toggle_item(self, item):
        new = (Qt.CheckState.Unchecked
               if item.checkState() == Qt.CheckState.Checked
               else Qt.CheckState.Checked)
        item.setCheckState(new)

    def _populate(self, items, checked):
        self.clear()
        for name in items:
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, name)
            icon = self._icons.get(name)
            if icon:
                it.setIcon(QIcon(icon))
            if self._checkable:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                inc = checked is None or name in checked
                it.setCheckState(Qt.CheckState.Checked if inc
                                 else Qt.CheckState.Unchecked)
            self.addItem(it)
        self._renumber()
        self._fit_height()

    def _after(self, *args):
        self._renumber()
        self._fit_height()
        self.changed.emit()

    def _renumber(self):
        self.blockSignals(True)
        rank = 0
        # Fixed-grid cells are tight and the custom delegate word-wraps, so
        # use a compact "1. Name" prefix (no padding spaces). Included sinners
        # get the rank number that the bot picks in; excluded ones show just
        # the name. The single-column list keeps the roomier format.
        compact = bool(self._wrap_cols)
        for i in range(self.count()):
            it = self.item(i)
            name = it.data(Qt.ItemDataRole.UserRole)
            if self._checkable:
                if it.checkState() == Qt.CheckState.Checked:
                    rank += 1
                    it.setText(f"{rank}. {name}" if compact
                               else f"  {rank}.   {name}")
                else:
                    it.setText(name if compact else f"  ·    {name}")
            else:
                it.setText(f"{i + 1}. {name}" if compact
                           else f"  {i + 1}.   {name}")
        self.blockSignals(False)

    def _fit_height(self):
        if self.count() == 0:
            return
        if self._wrap:
            self._relayout_wrap()
            return
        row_h = self.sizeHintForRow(0)
        if row_h <= 0:
            row_h = 34
        self.setFixedHeight(row_h * self.count() + 2 * self.frameWidth() + 6)

    def _relayout_wrap(self):
        """Recompute the grid so cells fill the viewport width evenly and
        the row has no trailing gap.

        Fixed-column mode (cols set, e.g. sinners): use that many columns so
        the layout reads as a tidy NxM grid (2x6 like the in-game roster).
        If the window is too narrow to give each cell a sane width, step down
        to a smaller divisor of the item count so the rows stay even.

        Auto mode: pick a column count near the preferred cell width."""
        if self._relaying:  # setSizeHint below re-fires itemChanged; guard it
            return
        vw = self.viewport().width()
        if vw <= 1:
            return
        n = self.count()
        # Reserve a few px so a row whose cells sum to exactly the viewport
        # width does not wrap the last cell (an off-by-one in the view's fit).
        avail = vw - 6
        if self._wrap_cols:
            # Largest divisor of n that is <= the preferred count and still
            # leaves cells at/above the floor width (keeps rows even).
            cols = 1
            for c in range(self._wrap_cols, 0, -1):
                if n % c == 0 and avail // c >= self._wrap_min_cw:
                    cols = c
                    break
        else:
            cols = max(1, (vw + self._wrap_pref_cw // 2) // self._wrap_pref_cw)
            cols = min(cols, n)
        cell_w = max(self._wrap_min_cw, avail // cols)
        self._relaying = True
        try:
            self._apply_grid(cell_w)
        finally:
            self._relaying = False
        # Trust the laid-out result for the height so the last row is never
        # clipped, even if the view placed a different number of columns.
        actual = self._actual_cols() or cols
        rows = (n + actual - 1) // actual
        self.setFixedHeight(rows * self._wrap_row_h + 2 * self.frameWidth() + 6)

    def _apply_grid(self, cell_w: int):
        self.setGridSize(QSize(cell_w, self._wrap_row_h))
        if self._wrap_cols:
            # Pin every item to the cell size (with word wrap on) so cells are
            # uniform and text wraps instead of eliding. Block signals: setting
            # a size hint emits itemChanged, which would recurse into here.
            hint = QSize(cell_w, self._wrap_row_h)
            self.blockSignals(True)
            for i in range(self.count()):
                self.item(i).setSizeHint(hint)
            self.blockSignals(False)
        self.doItemsLayout()

    def _actual_cols(self) -> int:
        """How many items the view actually placed on the first row."""
        if self.count() == 0:
            return 0
        y0 = self.visualItemRect(self.item(0)).y()
        cols = 0
        for i in range(self.count()):
            if self.visualItemRect(self.item(i)).y() == y0:
                cols += 1
            else:
                break
        return cols

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._wrap:
            # Column count depends on width; refit when it changes.
            self._relayout_wrap()

    def order(self) -> list:
        return [self.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.count())]

    def selection(self) -> list:
        return [self.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.count())
                if self.item(i).checkState() == Qt.CheckState.Checked]

    def set_state(self, order, included):
        self.blockSignals(True)
        self._populate(order, included)
        self.blockSignals(False)


# The card art on a pack tile (the bundled cards are 200 x 368), scaled to
# the width the grid gives its tiles and shared by every tile showing it.
PACK_ART_DEFAULT = 150
_pack_arts: dict = {}


def _trim_pack_art(width: int):
    """Drop the scalings at other widths once the grid has settled on one."""
    for key in [k for k in _pack_arts if k[1] != width]:
        del _pack_arts[key]


def _pack_art(path: str, width: int):
    key = (path, width)
    pm = _pack_arts.get(key)
    if pm is None:
        pm = QPixmap(path)
        if not pm.isNull():
            pm = pm.scaledToWidth(
                width, Qt.TransformationMode.SmoothTransformation)
        _pack_arts[key] = pm
    return None if pm.isNull() else pm


class PackTile(_AnimatedChip):
    """A pack as a card in a grid: its art, its name underneath and a
    tri-state tint. Clicking cycles neutral -> prioritise -> avoid ->
    neutral; a ribbon across the art names the state."""

    STATES = ("neutral", "priority", "avoid")
    _RIBBON = {"priority": "Prioritise", "avoid": "Avoid"}
    _PAD = 5
    _GAP = 4
    _LINES = 2
    _BAND = 20
    state_changed = Signal(str, str)  # (pack_name, new_state)

    @staticmethod
    def _cols(state):
        # Read fresh from Colors so the tiles follow a live theme change.
        return {
            "neutral":  (Colors.BG_OVERLAY, Colors.BORDER_SUBTLE,
                         Colors.TEXT_SECONDARY, False),
            "priority": (QColor(62, 213, 152, 40), Colors.SUCCESS,
                         Colors.SUCCESS, True),
            "avoid":    (QColor(245, 94, 94, 36), Colors.ERROR,
                         Colors.ERROR, True),
        }[state]

    def __init__(self, label: str, parent: QWidget | None = None,
                 icon: str = "", width: int = PACK_ART_DEFAULT):
        super().__init__(label, parent)
        self._idx = 0
        self._path = icon
        self._pix = None
        self._raw = ""
        self._art_w = int(width)
        self.rescale(self._art_w)
        self._set(*self._cols("neutral"))
        self.clicked.connect(self._cycle)

    def rescale(self, width: int):
        """Scale the art to `width`; the grid sets it from its own width."""
        self._art_w = max(40, int(width))
        self._pix = _pack_art(self._path, self._art_w) if self._path else None
        self.updateGeometry()
        self.update()

    def _art_size(self):
        if self._pix is not None:
            return self._pix.width(), self._pix.height()
        return self._art_w, round(self._art_w * 368 / 200)

    def sizeHint(self) -> QSize:
        w, h = self._art_size()
        names = self._LINES * self.fontMetrics().lineSpacing()
        return QSize(w + 2 * self._PAD,
                     self._PAD + h + self._GAP + names + self._PAD)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._paint_frame(p)
        w, h = self._art_size()
        x, y = (self.width() - w) // 2, self._PAD
        if self._pix is not None:
            p.drawPixmap(x, y, self._pix)
        else:
            p.fillRect(x, y, w, h, QColor(Colors.BG_PRESSED))
        state = self.STATES[self._idx]
        if state != "neutral":
            band = QRect(x, y + h - self._BAND, w, self._BAND)
            fill = QColor(self._bd)
            fill.setAlpha(232)
            p.fillRect(band, fill)
            f = self.font()
            f.setWeight(QFont.Weight.Bold)
            p.setFont(f)
            p.setPen(QColor("#0d0d0e" if state == "priority" else "#ffffff"))
            p.drawText(band, Qt.AlignmentFlag.AlignCenter, self._RIBBON[state])
        top = y + h + self._GAP
        name = QRect(self._PAD, top, self.width() - 2 * self._PAD,
                     self.height() - top - self._PAD)
        p.setClipRect(name)
        f = self.font()
        f.setWeight(QFont.Weight.DemiBold if self._bold
                    else QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(self._fg)
        p.drawText(name, Qt.AlignmentFlag.AlignHCenter
                   | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                   self.text())
        p.end()

    def _cycle(self):
        self._idx = (self._idx + 1) % len(self.STATES)
        self._go(*self._cols(self.STATES[self._idx]))
        self.state_changed.emit(self.text(), self.STATES[self._idx])

    def state(self) -> str:
        return self.STATES[self._idx]

    def set_state(self, state: str):
        if state in self.STATES:
            self._idx = self.STATES.index(state)
            self._set(*self._cols(self.STATES[self._idx]))

    def _current_colors(self):
        return self._cols(self.STATES[self._idx])


# Keys the CamelCase splitter cannot render readably.
# Pack keys are CamelCase with the lowercase joining words glued on
# ("NestWorkshopandTechnology"), which no case-boundary rule can split - it
# cannot tell "Workshopand" from a real word. These are spelled out rather than
# guessed at; everything else humanize_pack derives correctly.
_PACK_LABELS = {
    "FlatbrokeGamblers": "Flat-broke Gamblers",
    "HellsChicken": "Hell's Chicken",
    "NagelundHammer": "Nagel und Hammer",
    "FaithErosion": "Faith & Erosion",
    "Line4Sec3": "Line4 - Section 3",
    "Line4Sec4": "Line4 - Section 4",
    "NestWorkshopandTechnology": "Nest Workshop and Technology",
    "DregsoftheManor": "Dregs of the Manor",
    "FourHousesandGreed": "Four Houses and Greed",
    "BladeandArtwork": "Blade and Artwork",
    "MiracleinDistrict20": "Miracle in District 20",
    "MiracleinDistrict20BokGak": "Miracle in District 20 Bok Gak",
    "MurderontheWARPExpress": "Murder on the WARP Express",
    "TheNoonofViolet": "The Noon of Violet",
    "FullStoppedbyaBullet": "Full Stopped by a Bullet",
    "HatredandDespair": "Hatred and Despair",
    "TheDuskofAmber": "The Dusk of Amber",
    "TobeCleaved": "To be Cleaved",
    "TobePierced": "To be Pierced",
    "TobeCrushed": "To be Crushed",
    "SeasonoftheFlame": "Season of the Flame",
    "MountainofCorpsesSeaofBlood": "Mountain of Corpses Sea of Blood",
    "ThunderandLightning": "Thunder and Lightning",
    "BridleofInfinity": "Bridle of Infinity",
    "BearersofWeight": "Bearers of Weight",
    "PilgrimageofCompassion": "Pilgrimage of Compassion",
    "MidspringDream2": "Midspring Dream 2",
    "AnAnarchyofColors": "An Anarchy of Colors",
    "CreedofPreservation": "Creed of Preservation",
    "ReadventofGluttony": "Readvent of Gluttony",
    "TheWedgeDawnbreak": "The Wedge in the Wake of Dawnbreak",
}


def humanize_pack(name: str) -> str:
    """CamelCase pack key -> spaced label. 'TheForgotten' ->
    'The Forgotten', 'toClaimTheirBones' -> 'To Claim Their Bones'."""
    if name in _PACK_LABELS:
        return _PACK_LABELS[name]
    import re
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return s[:1].upper() + s[1:] if s else s


class StackPage(QWidget):
    """A stacked page that stops counting once hidden: a stacked layout's
    height-for-width is its tallest page's, whatever the size policies."""

    def heightForWidth(self, width):
        return -1 if self.isHidden() else super().heightForWidth(width)


class FloorPacks(QWidget):
    """Per-floor pack selector with a Global layer. A tab row switches
    between a "Global" tab and one tab per floor; each floor only lists the
    packs that can actually appear there. Each pack is a PackTile (neutral /
    prioritise / avoid) in a wrapping grid.

    The Global tab is a living default: a Global choice applies to every
    floor the pack can appear on, while an explicit (non-neutral) choice on a
    floor tab overrides the Global default for that one floor. A floor chip
    left neutral inherits the Global choice.

    `floor_data` maps floor number -> iterable of raw pack keys.
    Call set_data() to swap the dataset (e.g. on difficulty change).
    Selections (floor and Global) survive a swap where the pack still exists.

    `state()`        -> {floor: {raw_pack_key: 'priority'|'avoid'}} (per-floor)
    `global_state()` -> {raw_pack_key: 'priority'|'avoid'}          (Global)
    Prioritised packs come first in both, in the order they were picked: of
    two on offer the run takes the earlier one."""

    changed = Signal()
    PER_ROW = 6         # tiles to a row, whatever the width

    def __init__(self, floor_data: dict, banned=(),
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("floorPacks")
        self._art_w = PACK_ART_DEFAULT
        # chips: {floor: {raw_pack_key: PackTile}}; Global chips are tracked
        # separately so the per-floor state() stays floor-only.
        self._chips: dict[int, dict[str, PackTile]] = {}
        self._global_chips: dict[str, PackTile] = {}
        self._order: dict = {}      # floor (None: Global) -> packs as picked

        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(Sizing.SPACE_MD)

        self._tabs = IconlessTabBar([], default=None, parent=self)
        self._tabs.selection_changed.connect(self._on_tab)
        # Wrap the floor tabs in a horizontal scroller so a long floor list
        # (Extreme = 15 floors) stays fully reachable at any window width
        # instead of clipping the last tabs.
        tab_scroll = QScrollArea(self)
        tab_scroll.setObjectName("floorTabScroll")
        tab_scroll.setWidgetResizable(True)
        tab_scroll.setFrameShape(QFrame.Shape.NoFrame)
        tab_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tab_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        tab_scroll.setWidget(self._tabs)
        tab_scroll.setFixedHeight(46)
        col.addWidget(tab_scroll)
        self._tab_scroll = tab_scroll

        self._search = QLineEdit(self)
        self._search.setObjectName("textField")
        self._search.setPlaceholderText("Filter packs…")
        self._search.setMaximumWidth(320)
        self._search.textChanged.connect(self._apply_filter)
        col.addWidget(self._search)

        self._stack = QStackedWidget(self)
        self._stack.controller = self._tabs
        col.addWidget(self._stack)

        self.set_data(floor_data, banned)

    def set_tabs_visible(self, on: bool):
        """Hide the tab row when a floor bar outside drives show_floor()."""
        self._tab_scroll.setVisible(bool(on))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_tiles(event.size().width())

    def _fit_tiles(self, width=None):
        """Size the tiles so a row holds PER_ROW of them: the art is what
        is left of a sixth of the width once the gaps and the tiles' own
        padding are out, to a multiple of four so a window being dragged
        does not rescale every card at each pixel."""
        width = self.width() if width is None else int(width)
        page = self._stack.widget(0)
        if width <= 0 or page is None:
            return
        gap = page.layout().spacing()
        tile_w = (width - 2 - (self.PER_ROW - 1) * gap) // self.PER_ROW
        art_w = max(40, tile_w - 2 * PackTile._PAD)
        art_w -= art_w % 4
        if art_w == self._art_w:
            return
        self._art_w = art_w
        for chips in [self._global_chips] + list(self._chips.values()):
            for tile in chips.values():
                tile.rescale(art_w)
        _trim_pack_art(art_w)

    def show_floor(self, floor=None):
        """Show the Global page (None) or one floor's page."""
        label = "Global" if floor is None else "F%d" % int(floor)
        btn = self._tabs._buttons.get(label)
        if btn is None:
            return
        btn.setChecked(True)
        self._tabs._current = label
        self._on_tab(label)

    def _current_chips(self) -> dict:
        """Chips shown on the active tab. Stack index 0 is the Global tab;
        indices 1.. map to floors in _floor_order."""
        idx = self._stack.currentIndex()
        if idx <= 0:
            return self._global_chips
        order = getattr(self, "_floor_order", [])
        if 1 <= idx <= len(order):
            return self._chips.get(order[idx - 1], {})
        return {}

    def _apply_filter(self):
        q = self._search.text().strip().lower()
        for chip in self._current_chips().values():
            chip.setVisible(q in chip.text().lower() if q else True)

    def set_data(self, floor_data: dict, banned=(), banned_by_floor=None):
        """Rebuild the Global + floor tabs and chips from a new dataset.
        Preserves prior non-neutral selections (floor and Global) for packs
        that still exist. `banned_by_floor` gives a floor its own banned
        list (its difficulty's), else `banned` applies to every floor."""
        from .giftart import pack_icon
        prior = self.state() if self._chips else {}
        prior_global = self.global_state() if self._global_chips else {}
        banned_set = set(banned)
        banned_by_floor = banned_by_floor or {}

        # Tear down the existing stack + tabs.
        while self._stack.count():
            w = self._stack.widget(0)
            self._stack.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self._floor_order = sorted(floor_data)
        # "Global" first, then compact "F1".."F15" floor labels.
        self._tabs.set_tabs(
            ["Global"] + [f"F{f}" for f in self._floor_order],
            default="Global",
        )

        # Global page (stack index 0): the union of every pack that can appear
        # on any floor, in first-seen order. Starts all-neutral; the user opts
        # packs into a global default.
        union, seen = [], set()
        for floor in self._floor_order:
            for pack in floor_data[floor]:
                if pack not in seen:
                    seen.add(pack)
                    union.append(pack)
        global_page = StackPage(self._stack)
        gflow = FlowLayout(global_page, spacing=Sizing.SPACE_SM)
        self._global_chips = {}
        for pack in union:
            chip = PackTile(humanize_pack(pack), global_page,
                            icon=pack_icon(pack), width=self._art_w)
            chip._raw = pack
            if pack in prior_global:
                chip.set_state(prior_global[pack])
            chip.state_changed.connect(
                lambda _n, _s, raw=pack: self._on_tile(None, raw))
            gflow.addWidget(chip)
            self._global_chips[pack] = chip
        self._stack.addWidget(global_page)

        # Floor pages (stack indices 1..N).
        self._chips = {}
        for floor in self._floor_order:
            page = StackPage(self._stack)
            flow = FlowLayout(page, spacing=Sizing.SPACE_SM)
            self._chips[floor] = {}
            for pack in floor_data[floor]:
                chip = PackTile(humanize_pack(pack), page, icon=pack_icon(pack),
                                width=self._art_w)
                chip._raw = pack  # stash the original key for state()
                # Restore prior selection, else default banned -> avoid.
                if floor in prior and pack in prior[floor]:
                    chip.set_state(prior[floor][pack])
                elif pack in set(banned_by_floor.get(floor, banned_set)):
                    chip.set_state("avoid")
                chip.state_changed.connect(
                    lambda _n, _s, fl=floor, raw=pack: self._on_tile(fl, raw))
                flow.addWidget(chip)
                self._chips[floor][pack] = chip
            self._stack.addWidget(page)

        self._order = {None: self._prioritised(prior_global), **{
            floor: self._prioritised(prior.get(floor))
            for floor in self._floor_order}}

        # Land on the Global tab.
        self._show_index(0)

    def _on_tab(self, label: str):
        # "Global" (no floor number) is the first tab at stack index 0.
        digits = "".join(ch for ch in label if ch.isdigit())
        if not digits:
            self._show_index(0)
            self._apply_filter()
            return
        floor = int(digits)
        if floor in self._floor_order:
            self._show_index(1 + self._floor_order.index(floor))
            self._apply_filter()

    def _show_index(self, idx: int):
        """Only the shown page counts for the stack's height: the Global
        page lists every pack and would pad each floor to its height."""
        for i in range(self._stack.count()):
            pol = (QSizePolicy.Policy.Preferred if i == idx
                   else QSizePolicy.Policy.Ignored)
            self._stack.widget(i).setSizePolicy(pol, pol)
        self._stack.setCurrentIndex(idx)
        self._stack.updateGeometry()

    @staticmethod
    def _prioritised(picks) -> list:
        return [pack for pack, st in (picks or {}).items() if st == "priority"]

    def _picks(self, floor) -> dict:
        chips = self._global_chips if floor is None else self._chips[floor]
        out = {pack: "priority" for pack in self._order.get(floor, ())
               if pack in chips and chips[pack].state() == "priority"}
        out.update((pack, chip.state()) for pack, chip in chips.items()
                   if pack not in out and chip.state() != "neutral")
        return out

    def _on_tile(self, floor, pack: str):
        """A tile clicked: a pack prioritised now goes behind the others."""
        picks = self._prioritised(self._picks(floor))
        self._order[floor] = [k for k in picks if k != pack] + (
            [pack] if pack in picks else [])
        self.changed.emit()

    def state(self) -> dict:
        # Per-floor picks only; the Global layer is returned by global_state().
        return {floor: self._picks(floor) for floor in self._chips}

    def global_state(self) -> dict:
        """The Global layer: {raw_pack_key: 'priority'|'avoid'} for packs the
        user set on the Global tab. Applies to every floor the pack appears
        on, unless a floor tab overrides it."""
        return self._picks(None)

    def reset(self):
        """Every pick back to neutral, floor and Global, so a loaded setup
        starts from nothing rather than over the last one's picks."""
        self._order = {}
        for chips in [self._global_chips] + list(self._chips.values()):
            for chip in chips.values():
                if chip.state() != "neutral":
                    chip.set_state("neutral")

    def offered(self, saved: dict) -> dict:
        """The part of a saved state() dict this picker can show: a pack a
        floor's pool does not hold is saved, but never on a tile."""
        out = {}
        for floor_key, packs in (saved or {}).items():
            try:
                chips = self._chips.get(int(floor_key), {})
            except (TypeError, ValueError):
                continue
            if isinstance(packs, dict):
                out[floor_key] = {p: st for p, st in packs.items() if p in chips}
        return out

    def apply_global_state(self, saved: dict):
        """Restore the Global layer from a saved global_state() dict."""
        if not isinstance(saved, dict):
            return
        for pack, st in saved.items():
            chip = self._global_chips.get(pack)
            if chip is not None and st in ("priority", "avoid", "neutral"):
                chip.set_state(st)
        self._order[None] = self._prioritised(saved)

    def apply_state(self, saved: dict):
        """Restore selections from a saved state() dict. Floor keys may be
        ints or (JSON-round-tripped) strings."""
        if not isinstance(saved, dict):
            return
        for floor_key, packs in saved.items():
            try:
                floor = int(floor_key)
            except (TypeError, ValueError):
                continue
            chips = self._chips.get(floor, {})
            if not isinstance(packs, dict):
                continue
            for pack, st in packs.items():
                chip = chips.get(pack)
                if chip is not None and st in ("priority", "avoid", "neutral"):
                    chip.set_state(st)
            self._order[floor] = self._prioritised(packs)
