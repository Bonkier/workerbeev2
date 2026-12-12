# SPDX-License-Identifier: GPL-3.0-or-later
"""December snow (seasonal.JOLLYBEE): flakes falling behind the pages, and
snow built up along the top and bottom edges of the window.

Pixel art like the rest of the UI: the flakes are squares and little
round ones, the drifts step on a 3 px grid. Nothing moves while the window is
in the background (the bot runs for hours with the game in front of it),
and a frame repaints only the few pixels the flakes left and entered. The
flakes fall behind the page's cards and are neither drawn nor repainted
there: repainting a card for every flake that passed behind it made the
snow cost nearly three times as much."""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from . import seasonal

# Drift tones: the lit surface, the body, and the shade along the bottom of
# a drift (the underside, for the snow hanging from the top edge).
_SURFACE = "#ffffff"
_BODY = "#e3ebf6"
_SHADE = "#c2d0e3"
_ICE = "#b9d5f0"


class Snowfall:
    """The flakes over one widget. The widget calls step() on a timer and
    repaints the rects it returns, and paint() from its paintEvent. A
    flake is drawn only where step() last found it in the open."""

    # (share of the flakes, size in px (0: a round one, 5 px across),
    # alpha, fall speed in px/s, sway in px). Far flakes are small, dim and
    # slow.
    _LAYERS = ((0.42, 2, 150, (12.0, 20.0), (2.0, 4.0)),
               (0.38, 3, 215, (22.0, 32.0), (3.0, 6.0)),
               (0.20, 0, 245, (34.0, 48.0), (5.0, 9.0)))
    _AREA = 5500                    # px of the widget per flake
    _MOST = 220

    def __init__(self, seed=None):
        self._rng = random.Random(seed)
        self._flakes = []
        self._w = self._h = 0
        self._t = 0.0
        self._colours = {}

    def resize(self, w: int, h: int):
        w, h = max(0, int(w)), max(0, int(h))
        if (w, h) == (self._w, self._h):
            return
        self._w, self._h = w, h
        want = min(self._MOST, w * h // self._AREA)
        del self._flakes[want:]
        while len(self._flakes) < want:
            self._flakes.append(self._spawn(self._rng.uniform(-8.0, h)))
        for f in self._flakes:
            if f[0] >= w:
                f[0] = self._rng.uniform(0.0, max(1, w))

    def _spawn(self, y: float) -> list:
        roll = self._rng.random()
        for share, size, alpha, speed, sway in self._LAYERS:
            if roll < share:
                break
            roll -= share
        return [self._rng.uniform(0.0, max(1, self._w)), y,
                self._rng.uniform(*speed), self._rng.uniform(*sway),
                self._rng.uniform(0.6, 1.4), self._rng.uniform(0.0, 6.3),
                size, alpha, False]

    def _box(self, f) -> tuple:
        """(x, y, w, h) of a flake where it is now."""
        x = int(f[0] + f[3] * math.sin(self._t * f[4] + f[5]))
        y = int(f[1])
        size = f[6] or 5
        return (x, y, size, size)

    @staticmethod
    def _under(box, covers) -> bool:
        x, y, w, h = box
        return any(x < x1 and x + w > x0 and y < y1 and y + h > y0
                   for x0, y0, x1, y1 in covers)

    def step(self, dt: float, covers=()) -> list:
        """Move every flake on by dt seconds; the rects that changed. A
        flake touching one of the covers, (left, top, right, bottom)
        boxes, is behind it."""
        before = [self._box(f) for f in self._flakes]
        self._t += dt
        dirty = []
        for f, old in zip(self._flakes, before):
            was = f[8]
            f[1] += f[2] * dt
            if f[1] > self._h + 4:
                f[:] = self._spawn(-6.0)
            new = self._box(f)
            f[8] = shown = not self._under(new, covers)
            moved = new != old
            if was and (moved or not shown):
                dirty.append(QRect(*old))
            if shown and (moved or not was):
                dirty.append(QRect(*new))
        return dirty

    def _colour(self, alpha: int) -> QColor:
        col = self._colours.get(alpha)
        if col is None:
            col = QColor(seasonal.SNOW)
            col.setAlpha(alpha)
            self._colours[alpha] = col
        return col

    def paint(self, painter: QPainter, area: QRect):
        ax, ay = area.x(), area.y()
        ar, ab = ax + area.width(), ay + area.height()
        for f in self._flakes:
            if not f[8]:
                continue
            x, y, w, h = self._box(f)
            if x >= ar or x + w <= ax or y >= ab or y + h <= ay:
                continue
            col = self._colour(f[7])
            if f[6]:
                painter.fillRect(x, y, w, h, col)
            else:
                painter.fillRect(x + 1, y, 3, 5, col)
                painter.fillRect(x, y + 1, 5, 3, col)


class SnowEdge(QWidget):
    """Snow built up along the top or the bottom edge of the window, heaped
    in its corners, with icicles hanging off the top. It lies over
    everything, but every click goes through it. At launch it is a thin
    layer, and it builds up for a couple of minutes while the window is in
    use."""

    UNIT = 3
    _DEPTH = {"top": 24, "bottom": 30}
    _GROW_FROM = 0.35
    _GROW_SECONDS = 120.0
    _TICK = 500

    def __init__(self, side: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                          True)
        self._side = side
        self._armed = False
        self._fill = self._GROW_FROM
        self._target = []           # full height of each column, in units
        self._rate = []             # how far ahead of the rest it fills
        self._icicles = []          # (column, full length in units)
        self._shaped = -1           # the width the shape was worked out for
        self._watched = []          # widgets the icicles keep clear of
        self._drawn = None
        self._cache = None
        self._timer = QTimer(self)
        self._timer.setInterval(self._TICK)
        self._timer.timeout.connect(self._grow)
        self.hide()

    def depth(self) -> int:
        return self._DEPTH[self._side]

    def arm(self):
        """Let it show: the window calls this once the splash is gone."""
        self._armed = True
        self.refresh_theme()

    def refresh_theme(self):
        on = self._armed and seasonal.is_jollybee()
        self.setVisible(on)
        if on and self._fill < 1.0:
            self._timer.start()
        else:
            self._timer.stop()

    def watch(self, widgets):
        """Keep the icicles off these widgets, following them as they move."""
        for w in widgets:
            self._watched.append(w)
            w.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize,
                            QEvent.Type.Show, QEvent.Type.Hide):
            self._render()
        return False

    def showEvent(self, event):
        super().showEvent(event)
        self._render()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()

    def _shape(self):
        """The snow at full depth: flat runs a unit up or down from each
        other, heaped in the corners. Seeded, so it is the same snow every
        launch, and laid from the left, so a change of width leaves the
        left part as it was."""
        u = self.UNIT
        self._shaped = self.width()
        n = -(-max(0, self.width()) // u)
        top = self._side == "top"
        rng = random.Random(1225 if top else 2512)
        if top:
            low, high, heaps = 1, 2, ((4.0, 8), (4.0, 8))
        else:
            low, high, heaps = 1, 3, ((7.0, 34), (9.0, 46))
        level, left, rate = rng.randint(low, high), 0, 1.0
        target, rates = [], []
        for i in range(n):
            if left == 0:
                level = min(high, max(low, level + rng.choice((-1, 1))))
                left = rng.randint(3, 9)
                rate = rng.uniform(1.0, 1.3)
            left -= 1
            h = float(level)
            for (peak, reach), j in zip(heaps, (i, n - 1 - i)):
                if j < reach:
                    h = max(h, level + (peak - level) * (1.0 - j / reach) ** 2)
            target.append(h)
            rates.append(rate)
        self._target, self._rate = target, rates
        self._icicles = []
        if top:
            ice = random.Random(1612)
            i = ice.randint(10, 18)
            while i < n - 10:
                self._icicles.append((i, ice.randint(2, 4)))
                i += ice.randint(9, 28)

    def _heights(self) -> list:
        """Each column's height in units at the present depth."""
        if self._shaped != self.width():
            self._shape()
        f = self._fill
        return [int(t * min(1.0, f * r) + 0.5)
                for t, r in zip(self._target, self._rate)]

    def _clear(self) -> list:
        """The x ranges here, around each watched widget, without icicles."""
        out = []
        win = self.window()
        here = self.mapTo(win, QPoint(0, 0)).x()
        for w in self._watched:
            try:
                if w.isHidden():
                    continue
                left = w.mapTo(win, QPoint(0, 0)).x() - here
                width = w.width()
            except RuntimeError:
                continue
            out.append((left - 2 * self.UNIT, left + width + self.UNIT))
        return out

    def _icicles_now(self) -> list:
        """(column, length in units) of the icicles hanging at present."""
        if self._shaped != self.width():
            self._shape()
        u = self.UNIT
        clear = self._clear()
        out = []
        for col, full in self._icicles:
            length = int(full * self._fill + 0.5)
            x = col * u
            if length < 1 or any(a <= x + 2 * u and x <= b
                                 for a, b in clear):
                continue
            out.append((col, length))
        return out

    def _render(self):
        if self.width() <= 0 or self.height() <= 0:
            return
        heights = self._heights()
        icicles = self._icicles_now() if self._side == "top" else []
        state = (self.size(), heights, icicles)
        if state == self._drawn:
            return
        self._drawn = state
        dpr = self.devicePixelRatioF()
        pm = QPixmap(int(self.width() * dpr), int(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        u, h_px = self.UNIT, self.height()
        surface, body, shade = QColor(_SURFACE), QColor(_BODY), QColor(_SHADE)
        if self._side == "bottom":
            for i, h in enumerate(heights):
                if h <= 0:
                    continue
                x = i * u
                p.fillRect(x, h_px - h * u, u, h * u, body)
                p.fillRect(x, h_px - h * u, u, u, surface)
                if h >= 4:          # the heaps: shade along the foot
                    p.fillRect(x, h_px - u, u, u, shade)
        else:
            for i, h in enumerate(heights):
                if h <= 0:
                    continue
                x = i * u
                p.fillRect(x, 0, u, h * u, body)
                if h >= 2:
                    p.fillRect(x, (h - 1) * u, u, u, shade)
            ice = QColor(_ICE)
            ice.setAlpha(230)
            for col, length in icicles:
                x, y = col * u, heights[col] * u
                p.fillRect(x, y, 2 * u, u, ice)
                if length > 1:
                    p.fillRect(x, y + u, u, (length - 1) * u, ice)
                    p.fillRect(x, y + (length - 1) * u, u, u, surface)
        p.end()
        self._cache = pm
        self.update()

    def _grow(self):
        win = self.window()
        if not self.isVisible() or not win.isActiveWindow():
            return
        step = ((1.0 - self._GROW_FROM) * (self._TICK / 1000.0)
                / self._GROW_SECONDS)
        self._fill = min(1.0, self._fill + step)
        if self._fill >= 1.0:
            self._timer.stop()
        self._render()

    def paintEvent(self, _event):
        if self._cache is None:
            return
        p = QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.end()


__all__ = ["Snowfall", "SnowEdge"]
