# SPDX-License-Identifier: GPL-3.0-or-later
"""Initializing-screen splash, crossfaded out when init finishes."""

import math
import os
import random

from PySide6.QtCore import (
    Property, QEasingCurve, QPropertyAnimation, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from . import pixel_look as px
from . import seasonal
from .lang import tr
from .spinner import Spinner
from .theme import Sizing
from .voxel import PixelWordmark, VoxelLogo


_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# Rotated through the subtitle slot. Keep each under ~40 chars to avoid wrap.
_LOADING_TIPS = (
    "Bees have five eyes",
    "Honey never spoils",
    "Queens lay 2,000 eggs a day",
    "Only female bees can sting",
    "Wings flap 230 times a second",
    "Bees recognise human faces",
    "Bees see ultraviolet light",
    "Waggle dances map flowers",
    "Bees have hair on their eyes",
    "Drones die after mating",
    "Bees predate flowers",
    "Honey is technically bee vomit",
    "Queens far outlive workers",
    "Bumblebees fly in light rain",
    "100 flowers per foraging trip",
    "Bees understand zero",
    "1 in 3 bites is bee pollinated",
    "The buzz is wings, not voice",
    "Bees navigate by the sun",
    "Worker = 1/12 tsp of honey ever",
)


def _read_version() -> str:
    for candidate in (
        os.path.join(_BASE_DIR, "version.json"),
        os.path.join(os.path.dirname(_BASE_DIR), "version.json"),
    ):
        try:
            with open(candidate, "r", encoding="utf-8") as f:
                v = f.read().strip()
                if v:
                    return v
        except Exception:
            continue
    return "dev"


def _load_app_icon(size: int = 72) -> QPixmap | None:
    """The .ico mark. The splash and the voxel sidebar both use the animated
    bee instead, but the legacy sidebar still brands with this."""
    icon_path = os.path.join(_BASE_DIR, "app_icon.ico")
    if not os.path.exists(icon_path):
        return None
    try:
        return QIcon(icon_path).pixmap(size, size)
    except Exception:
        return None


class _LoadingPane(QWidget):
    """Default splash content: icon left, text/progress right."""

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Sizing.SPACE_LG)
        # Full-width banner, not a square card.
        row.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        row.addWidget(VoxelLogo(72, self),
                      alignment=Qt.AlignmentFlag.AlignVCenter)

        # Title + subtitle + progress + status, filling remaining width.
        text_col = QVBoxLayout()
        text_col.setSpacing(Sizing.SPACE_SM)
        text_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        text_col.addWidget(PixelWordmark(4, self),
                           alignment=Qt.AlignmentFlag.AlignLeft)

        self.subtitle = QLabel("")
        self.subtitle.setObjectName("splashSubtitle")
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        text_col.addWidget(self.subtitle)

        # Tip rotation, paused when explicit subtitle text is pinned.
        self._tips = list(seasonal.tips(_LOADING_TIPS))
        random.shuffle(self._tips)
        self._tip_index = 0
        self._tips_pinned = False
        self._current_subtitle_raw = self._tips[0]
        self._apply_subtitle(self._tips[0])
        # Re-apply post-layout so elision uses the real label width (currently 0).
        # `self` as context: Qt drops the call if this pane is destroyed
        # first. Without it the callback ran on a deleted label.
        QTimer.singleShot(
            0, self, lambda: self._apply_subtitle(self._current_subtitle_raw))

        self._tip_timer = QTimer(self)
        self._tip_timer.setInterval(2500)
        self._tip_timer.timeout.connect(self._cycle_tip)
        self._tip_timer.start()

        text_col.addSpacing(Sizing.SPACE_SM)

        self.bar = QProgressBar(self)
        self.bar.setObjectName("splashBar")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setValue(0)
        # No fixed width; the bar stretches to fill the column.
        text_col.addWidget(self.bar)

        status_row = QHBoxLayout()
        status_row.setSpacing(Sizing.SPACE_SM)
        status_row.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.spinner = Spinner(self, size=12, line_width=2)
        status_row.addWidget(self.spinner)

        self.status = QLabel("Starting...")
        self.status.setObjectName("splashStatus")
        self.status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._status_raw = "Starting..."
        status_row.addWidget(self.status, stretch=1)
        text_col.addLayout(status_row)

        row.addLayout(text_col, stretch=1)

    def apply_status(self, text: str | None = None):
        """Set the status line, eliding only against the width the label
        really has. Callers reach this well before the first layout, when
        every widget is still at its default width, so the raw text is kept
        and re-elided on every resize instead of being clipped once."""
        if text is not None:
            self._status_raw = text
        raw = self._status_raw
        avail = self.status.width()
        fm = self.status.fontMetrics()
        if avail <= 0 or avail >= fm.horizontalAdvance(raw):
            self.status.setText(raw)
        else:
            # Middle, not right: the tail carries the download counter
            # ("118 / 240 MB"), which is the half worth keeping.
            self.status.setText(
                fm.elidedText(raw, Qt.TextElideMode.ElideMiddle, avail))
        self.status.setToolTip(raw)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        # Can fire mid-construction, before the labels exist, and re-eliding
        # changes a size hint - so only act on a real width change.
        if getattr(self, "_status_raw", None) is None:
            return
        if e.oldSize().width() == e.size().width():
            return
        self.apply_status()
        self._apply_subtitle(self._current_subtitle_raw)

    def _cycle_tip(self):
        if self._tips_pinned:
            return
        self._tip_index = (self._tip_index + 1) % len(self._tips)
        self._apply_subtitle(self._tips[self._tip_index])

    def _apply_subtitle(self, text: str):
        """Set the subtitle, right-eliding if it won't fit the label width."""
        self._current_subtitle_raw = text
        fm = self.subtitle.fontMetrics()
        avail = self.subtitle.width()
        if avail <= 0:
            avail = 220              # pre-layout fallback
        self.subtitle.setText(
            fm.elidedText(text, Qt.TextElideMode.ElideRight, avail)
        )

    def pin_subtitle(self, text: str):
        """Pin explicit subtitle; halts tip rotation until resume_tips()."""
        self._tips_pinned = True
        self._apply_subtitle(text)

    def resume_tips(self):
        self._tips_pinned = False
        self._apply_subtitle(self._tips[self._tip_index])


class _UpdatePromptPane(QWidget):
    """Update-available prompt: icon left; title, version diff/size, two buttons right."""

    update_now = Signal()
    update_skip = Signal()

    def __init__(self, current_version: str, new_version: str,
                 size_mb: int, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(Sizing.SPACE_LG)
        row.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        row.addWidget(VoxelLogo(72, self),
                      alignment=Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setSpacing(Sizing.SPACE_XS)
        col.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        title = QLabel("Update Available")
        title.setObjectName("splashTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        col.addWidget(title)

        meta = QLabel(
            f"v{current_version.lstrip('v')} → "
            f"{new_version.lstrip('v')} · {size_mb} MB"
        )
        meta.setObjectName("splashMeta")
        meta.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        col.addWidget(meta)

        col.addSpacing(Sizing.SPACE_SM)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(Sizing.SPACE_SM)
        btn_row.setAlignment(Qt.AlignmentFlag.AlignLeft)

        yes_btn = QPushButton("Update Now")
        yes_btn.setObjectName("splashPrimary")
        yes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        yes_btn.clicked.connect(self.update_now.emit)
        btn_row.addWidget(yes_btn)

        no_btn = QPushButton("Skip")
        no_btn.setObjectName("splashSecondary")
        no_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        no_btn.clicked.connect(self.update_skip.emit)
        btn_row.addWidget(no_btn)

        col.addLayout(btn_row)
        row.addLayout(col, stretch=1)


def _c(hex_str: str, alpha: int = 255) -> QColor:
    col = QColor(hex_str)
    col.setAlpha(max(0, min(255, alpha)))
    return col


class _BeeScenery(QWidget):
    """Pixel scenery band that scrolls right to left behind the splash.

    Everything is drawn from integers on a fixed pixel grid rather than from
    an image, so it scales with the splash without resampling and stays crisp.
    Three parallax layers plus drifting bees; the whole band fades out into the
    card's gradient at its bottom edge so there is no hard seam.
    """

    _UNIT = 3            # size of one drawn "pixel"
    _TICK = 66           # ms per frame (~15fps; it is meant to be slow)
    _SPAN = 240          # world width of one repeat, in units

    # (period in units, height in units, colour, speed multiplier)
    _HILLS = ((60, 8, "#2b2340", 0.35), (37, 5, "#3a2d55", 0.6))
    _SNOWY_HILLS = ((60, 8, "#2a3a60", 0.35), (37, 5, "#3d5180", 0.6))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self._TICK)
        self._timer.timeout.connect(self._advance)
        # December's flakes: x and y as fractions of the band, fall in px
        # per frame, sway phase, and whether it is a big one.
        rng = random.Random(12)
        self._flakes = [(rng.random(), rng.random(), rng.uniform(0.7, 1.8),
                         rng.uniform(0.0, 6.3), rng.random() < 0.3)
                        for _ in range(42)]

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def _advance(self):
        self._t += 1.0
        self.update()

    def _hive(self, p, x, y, u):
        """A skep hive: stacked bands, widest in the middle."""
        body = _c("#7a5a1f")
        dark = _c("#5d4416")
        for i, w in enumerate((3, 5, 6, 6, 5)):
            p.fillRect(int(x - w * u // 2), int(y + i * u),
                       int(w * u), u, body if i % 2 == 0 else dark)
        p.fillRect(int(x - u // 2), int(y + 5 * u), u, u, dark)

    def _flower(self, p, x, y, u, petal, bloom=1.0):
        """`bloom` 0..1 opens the head: bud, then side petals, then the top
        pair, so a row of them ripples open instead of appearing at once."""
        stem = _c("#3f6b32")
        p.fillRect(int(x), int(y), u, 4 * u, stem)
        p.fillRect(int(x - u), int(y + 2 * u), u, u, stem)   # leaf
        head_y = int(y - 2 * u)
        if bloom < 0.25:                      # closed bud
            p.fillRect(int(x), head_y + u, u, u, petal)
            return
        p.fillRect(int(x), head_y, u, u, _c("#f4c430"))      # centre
        p.fillRect(int(x - u), head_y, u, u, petal)
        p.fillRect(int(x + u), head_y, u, u, petal)
        if bloom > 0.55:
            p.fillRect(int(x), head_y - u, u, u, petal)
            p.fillRect(int(x), head_y + u, u, u, petal)
        if bloom > 0.8:
            p.fillRect(int(x - u), head_y - u, u, u, petal)
            p.fillRect(int(x + u), head_y - u, u, u, petal)

    def _grass(self, p, x, base, u, seed):
        """A tuft that leans with a slow breeze; the lean is a function of
        position so neighbouring tufts move together like a wave."""
        blade = _c("#2f5626")
        sway = math.sin(self._t * 0.05 + seed * 0.7)
        for i, h in enumerate((2, 3, 2)):
            bx = x + (i - 1) * u
            for row in range(h):
                lean = int(round(sway * (row / max(1, h - 1)) * u))
                p.fillRect(int(bx + lean), int(base - (row + 1) * u),
                           u, u, blade)

    def _bee(self, p, x, y, u):
        gold, dark = _c("#f4c430"), _c("#1b1608")
        p.fillRect(int(x), int(y), 2 * u, 2 * u, gold)
        p.fillRect(int(x + 2 * u), int(y), u, 2 * u, dark)
        p.fillRect(int(x + 3 * u), int(y), u, 2 * u, gold)
        p.fillRect(int(x - u), int(y), u, u, dark)          # head
        wing = _c("#cfe6ff", 150 if int(self._t) % 2 else 90)
        p.fillRect(int(x + u), int(y - u), 2 * u, u, wing)
        if seasonal.is_jollybee():
            red, white = _c(seasonal.CANDY), _c(seasonal.SNOW)
            # A candy cane held out in front, hook up.
            for i, (cx, cy) in enumerate(((-4, 1), (-4, 0), (-3, 0),
                                          (-2, 0), (-2, 1), (-2, 2),
                                          (-2, 3))):
                p.fillRect(int(x + cx * u), int(y + cy * u), u, u,
                           white if i % 2 else red)
            # A santa hat, its tip trailing behind.
            for cx, cy, wide, colour in ((-1, -1, 2, white), (-1, -2, 2, red),
                                         (0, -3, 1, red), (1, -3, 1, white)):
                p.fillRect(int(x + cx * u), int(y + cy * u), wide * u, u,
                           colour)

    # --- the December set: snowed in, pines strung with lights ---------
    def _snowcap(self, p, x, y, u):
        """Snow heaped on a hive's top band."""
        snow = _c("#b4c3e0")
        p.fillRect(int(x - 2 * u), int(y - u), 4 * u, u, snow)
        p.fillRect(int(x - u), int(y - 2 * u), 2 * u, u, snow)

    def _pine(self, p, x, base, u, phase):
        """A small pine dusted with snow, its lights blinking on `phase`."""
        green, snow = _c("#1f5a3a"), _c("#b4c3e0")
        rows = (1, 3, 5, 3, 5, 7)               # top down: two tiers
        top = base - (len(rows) + 1) * u
        for i, wd in enumerate(rows):
            p.fillRect(int(x - wd * u // 2), int(top + i * u), wd * u, u,
                       snow if i in (0, 3) else green)
        p.fillRect(int(x - u // 2), int(base - u), u, u, _c("#5d4416"))
        lights = ("#ff4d4d", "#ffd23f", "#6ec6ff")
        for k, (dx, dy) in enumerate(((-1, 2), (1, 2), (0, 4),
                                      (-2, 5), (2, 5))):
            if math.sin(self._t * 0.18 + phase + k * 1.7) > 0.2:
                p.fillRect(int(x + dx * u - u // 2), int(top + dy * u),
                           u, u, _c(lights[k % 3]))

    def _snowfall(self, p, w, floor, u):
        """Flakes drifting down to the ground, each at its own speed."""
        span = floor + 2 * u
        for fx, fy, speed, phase, big in self._flakes:
            y = (fy * span + self._t * speed) % span - u
            x = (fx * w - self._t * 0.4
                 + math.sin(self._t * 0.07 + phase) * 2 * u) % w
            size = u if big else max(1, u // 2)
            p.fillRect(int(x), int(y), size, size,
                       _c(seasonal.SNOW, 220 if big else 150))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        snowy = seasonal.is_jollybee()
        u = self._UNIT
        w, h = self.width(), self.height()
        # Ground sits well above the band's bottom edge: the fade below it is
        # what blends the scene into the card, so anything drawn at the very
        # bottom would be painted straight over.
        base = int(h * 0.62)

        hills = self._SNOWY_HILLS if snowy else self._HILLS
        for period, height, colour, speed in hills:
            off = (self._t * speed) % (period * u)
            col = _c(colour)
            # Moonlit snow, a shade off white so the wordmark reads over it.
            cap = _c("#5d6f99" if speed < 0.5 else "#8496c0")
            x = -off
            while x < w + period * u:
                for step in range(period):
                    # A rounded mound: tallest in the middle of the period.
                    frac = 1.0 - abs((step / period) * 2.0 - 1.0)
                    bar = int(height * u * frac)
                    if bar > 0:
                        p.fillRect(int(x + step * u), base - bar, u, bar, col)
                        if snowy:           # snow lying along the tops
                            p.fillRect(int(x + step * u), base - bar, u,
                                       min(bar, u), cap)
                x += period * u

        # Ground line, then grass across it (under snow in December).
        if snowy:
            p.fillRect(0, base, w, 2 * u, _c("#9fb0d2"))
        else:
            p.fillRect(0, base, w, u, _c("#243d1e"))
        tuft = 0
        gx = -((self._t * 1.0) % (6 * u))
        while gx < w and not snowy:
            self._grass(p, gx, base, u, tuft)
            gx += 6 * u
            tuft += 1

        # Foreground: hives and flowers, each blooming on its own phase.
        off = (self._t * 1.0) % (self._SPAN * u)
        x = -off
        while snowy and x < w + self._SPAN * u:
            # Hives under snow, and pines strung with lights where the
            # flowers grow the rest of the year.
            for at in (30, 150):
                self._hive(p, x + at * u, base - 5 * u, u)
                self._snowcap(p, x + at * u, base - 5 * u, u)
            for at, phase in ((78, 0.0), (96, 1.9), (196, 3.4), (214, 5.0)):
                self._pine(p, x + at * u, base, u, phase)
            x += self._SPAN * u
        while x < w + self._SPAN * u:
            self._hive(p, x + 30 * u, base - 5 * u, u)
            for at, colour, phase in ((78, "#e0609a", 0.0),
                                      (96, "#9a6fe0", 1.9),
                                      (196, "#e0609a", 3.4),
                                      (214, "#7fd4a0", 5.0)):
                bloom = (math.sin(self._t * 0.035 + phase) + 1.0) / 2.0
                self._flower(p, x + at * u, base - 3 * u, u,
                             _c(colour), bloom)
            self._hive(p, x + 150 * u, base - 5 * u, u)
            x += self._SPAN * u

        # Bees drifting across, each on its own sine.
        for i in range(3):
            speed = 1.6 + i * 0.5
            bx = w - ((self._t * speed) + i * 210) % (w + 120)
            by = (base * 0.35) + math.sin((self._t * 0.08) + i * 1.7) * 4 * u
            self._bee(p, bx, by, u)
        if snowy:
            self._snowfall(p, w, base, u)

        # Fade the band into whatever is below it, starting at the ground.
        top = int(h * 0.60)
        grad = QLinearGradient(0, top, 0, h)
        grad.setColorAt(0.0, QColor(0, 0, 0, 0))
        grad.setColorAt(0.65, QColor(0, 0, 0, 205))
        grad.setColorAt(1.0, QColor(0, 0, 0, 255))
        p.fillRect(0, top, w, h - top, grad)
        p.end()


class _SplashCard(QFrame):
    """Splash surface: a dusk gradient that fades to black at the bottom,
    with the scenery band riding along its top edge."""

    def paintEvent(self, event):
        p = QPainter(self)
        grad = QLinearGradient(0, 0, 0, self.height())
        if seasonal.is_jollybee():
            grad.setColorAt(0.0, QColor("#15224a"))
            grad.setColorAt(0.45, QColor("#0b1430"))
        else:
            grad.setColorAt(0.0, QColor("#1b1533"))
            grad.setColorAt(0.45, QColor("#120e20"))
        grad.setColorAt(1.0, QColor("#000000"))
        p.fillRect(self.rect(), grad)
        p.end()
        super().paintEvent(event)

# --- the new look ----------------------------------------------------------
_WIDE, _HIGH, _HIGH_ASKING = 640, 324, 300      # the panel inside its frame
_CELLS = 9


def _new_look() -> bool:
    try:
        from .skins import is_voxel
        return is_voxel()
    except Exception:
        return False


def _spoken(text: str) -> str:
    """The window's old headlines as a line of text: "CHECKING FOR UPDATES",
    "UPDATING  -  v1  ->  v2" with an arrow."""
    words = " ".join(str(text or "").split())
    words = words.replace(" - ", ", ").replace(" \u2192 ", " to ")
    if not any(w.isalpha() and w.islower() and w != "to"
               for w in words.replace(",", " ").split()):
        words = words[:1] + words[1:].lower()
    return words


class _PixelLoading(_LoadingPane):
    """Loading as the pages have it: a tip, the bee flying along nine cells
    that fill behind it, what is being done and the version."""

    def __init__(self, parent=None):
        QWidget.__init__(self, parent)
        self._tips = list(seasonal.tips(_LOADING_TIPS))
        random.shuffle(self._tips)
        self._tip_index = 0
        self._tips_pinned = False
        self._current_subtitle_raw = self._tips[0]
        self._status_raw = "Starting..."
        self._version = "v" + _read_version().lstrip("v")
        self._percent, self._flap, self._shown = 0.0, False, None
        self._tip_timer = QTimer(self)
        self._tip_timer.setInterval(2500)
        self._tip_timer.timeout.connect(self._cycle_tip)
        self._tip_timer.start()
        self._wings = QTimer(self)
        self._wings.setInterval(260)
        self._wings.timeout.connect(self._beat)
        self._wings.start()

    def _beat(self):
        self._flap = not self._flap
        self.update()

    def stop(self):
        """Nothing goes on any more: the bee holds still."""
        self._wings.stop()

    def status_text(self) -> str:
        return self._status_raw

    def apply_status(self, text: str | None = None):
        if text is not None and text != self._status_raw:
            self._status_raw = str(text)
            self.update()

    def _apply_subtitle(self, text: str):
        self._current_subtitle_raw = text
        self.update()

    def set_percent(self, percent: float):
        self._percent = max(0.0, min(100.0, float(percent)))
        now = (self._bee_x(), tuple(self._levels()))
        if now != self._shown:
            self._shown = now
            self.update()

    def _levels(self) -> list:
        done = self._percent / 100 * _CELLS
        return [max(0, min(5, int((done - i) * 5 + 1e-6)))
                for i in range(_CELLS)]

    def _bee_x(self) -> int:
        at = self._percent / 100 * _CELLS - 0.5
        return int(max(0.0, min(_CELLS - 1.0, at)) * 30 + 0.5) * 2

    def resizeEvent(self, event):
        QWidget.resizeEvent(self, event)

    def paintEvent(self, _event):
        p, lk = QPainter(self), px.look()
        font, w = lk.font(20), self.width()
        px.draw_text(p, 0, 0, px.elide(tr(_spoken(self._current_subtitle_raw)),
                                       font, w), font, lk.colour("m"))
        for i, level in enumerate(self._levels()):
            p.drawImage(60 * i, 68, px.honey(level))
        p.drawImage(self._bee_x(), 24, px.blown_up(px.gentleman(self._flap)))
        version = px.width(font, self._version)
        px.draw_text(p, w - round(version), 150, self._version, font,
                     lk.colour("m"))
        # The tail of the status carries the download's count: the middle of
        # a long one goes.
        px.draw_text(p, 0, 150, px.elide(tr(self._status_raw), font,
                                         w - version - 20, middle=True),
                     font, lk.colour("w"))
        p.end()


class _PixelRow(QPushButton):
    """One answer of the update question, with the bee beside the one the
    cursor is on."""

    def __init__(self, text: str, first: bool, parent=None):
        super().__init__(text, parent)
        self._first, self._flap = first, False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(296, 34)
        self.setFlat(True)

    def on_cursor(self) -> bool:
        rows = self.parentWidget().findChildren(_PixelRow)
        over = [r for r in rows if r.underMouse()]
        if over:
            return over[0] is self
        keys = [r for r in rows if r.hasFocus()]
        return keys[0] is self if keys else self._first

    def _all(self):
        for row in self.parentWidget().findChildren(_PixelRow):
            row.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._all()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._all()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._all()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        elif event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.focusNextPrevChild(event.key() == Qt.Key.Key_Down)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        p, lk, down = QPainter(self), px.look(), self.isDown()
        if self.on_cursor():
            px.block(p, 36, 3, 260, 30, lk.colour("c"), lk.colour("l"),
                     lk.colour("k"), 2, down)
            p.drawImage(0, 0, px.blown_up(px.bee(True, self._flap)))
        px.draw_text(p, 46, 7 if down else 5, tr(self.text()), lk.font(20),
                     lk.colour("w"))
        p.end()


class _PixelPrompt(QWidget):
    """The update question: which versions, how large, and the two answers."""

    update_now = Signal()
    update_skip = Signal()

    def __init__(self, current_version: str, new_version: str,
                 size_mb: int, parent=None):
        super().__init__(parent)
        self._meta = "v%s to v%s, %s MB" % (
            current_version.lstrip("v"), new_version.lstrip("v"), size_mb)
        self._flap = False
        self._rows = []
        for i, (text, signal) in enumerate((("Update now", self.update_now),
                                            ("Skip", self.update_skip))):
            row = _PixelRow(text, i == 0, self)
            row.move(0, 79 + 30 * i)
            row.clicked.connect(signal)
            self._rows.append(row)
        self._wings = QTimer(self)
        self._wings.setInterval(260)
        self._wings.timeout.connect(self._beat)
        self._wings.start()

    def _beat(self):
        self._flap = not self._flap
        for row in self._rows:
            row._flap = self._flap
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._rows[0].setFocus()

    def paintEvent(self, _event):
        p, lk = QPainter(self), px.look()
        px.draw_text(p, 10, 16, tr("Update available"), lk.font(30, True),
                     lk.colour("w"), 34)
        px.draw_text(p, 10, 50, tr(self._meta), lk.font(20), lk.colour("w"))
        p.drawImage(426, 0, px.blown_up(px.bee(True, self._flap), 8))
        p.end()


class SplashWidget(QWidget):
    """Splash container hosting one of two panes (loading / prompt)."""

    status_changed = Signal(str)
    update_now = Signal()
    update_skip = Signal()

    close_clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("root")
        self._animated_progress = 0.0
        self._progress_anim: QPropertyAnimation | None = None
        self._prompt_pane: _UpdatePromptPane | _PixelPrompt | None = None
        self._pixel = _new_look()
        if self._pixel:
            self._build_pixel()
        else:
            self._build_ui()
            self._build_close_btn()

    @staticmethod
    def best_size() -> QSize:
        """The size its window should have."""
        if _new_look():
            return QSize(_WIDE + 8, _HIGH + 8)
        return QSize(Sizing.SPLASH_W, Sizing.SPLASH_H)

    # --- the new look
    def _build_pixel(self):
        px.look(fresh=True)
        self._loading = _PixelLoading(self)
        self._close_btn = px.CloseButton(self)
        self._close_btn.clicked.connect(self.close_clicked)
        self._place()

    def _asking(self) -> bool:
        return self._prompt_pane is not None and self._loading.isHidden()

    def _panel(self) -> tuple:
        """Where the panel's ground is, in the middle of the window."""
        high = _HIGH_ASKING if self._asking() else _HIGH
        return ((self.width() - _WIDE) // 2, (self.height() - high) // 2,
                _WIDE, high)

    def _place(self):
        x, y, w, h = self._panel()
        self._loading.setGeometry(x + 40, y + 126, 564, 174)
        if self._prompt_pane is not None:
            self._prompt_pane.setGeometry(x + 30, y + 116, 574, h - 116)
        self._close_btn.move(x + w - 44, y)
        self._close_btn.raise_()
        self.update()

    def paintEvent(self, event):
        if not self._pixel:
            super().paintEvent(event)
            return
        p, lk = QPainter(self), px.look()
        x, y, w, h = self._panel()
        p.fillRect(self.rect(), lk.colour("k"))
        px.edge(p, x, y, w, h, lk.colour("w"))
        name, big = seasonal.brand_name(), lk.font(80, True)
        px.draw_text(p, x + 38, y + 42, name, big, lk.colour("b"), 78)
        px.draw_text(p, x + 38, y + 34, name, big, lk.colour("w"), 78,
                     px.season_marks(name, lk))
        p.end()

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._card = _SplashCard(self)
        self._card.setObjectName("splashCard")
        # Opaque bg: transparent tip / status labels would ghost otherwise.
        # WA_StyledBackground lets the card's QSS gradient repaint behind them.
        self._card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        card_lay = QVBoxLayout(self._card)
        # Tighter padding so the landscape splash isn't eaten by margins.
        card_lay.setContentsMargins(
            Sizing.SPACE_LG, Sizing.SPACE_LG, Sizing.SPACE_LG, Sizing.SPACE_SM
        )
        card_lay.setSpacing(0)

        # Scenery sits behind the panes, pinned to the card's top band.
        self._scenery = _BeeScenery(self._card)
        self._scenery.lower()

        self._stack = QStackedWidget(self._card)
        self._loading = _LoadingPane(self._stack)
        self._stack.addWidget(self._loading)
        card_lay.addWidget(self._stack, stretch=1)

        # Version footer; hidden on the update prompt (would duplicate the diff).
        self._ver = QLabel(f"v{_read_version().lstrip('v')}")
        self._ver.setObjectName("splashVersion")
        self._ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_lay.addWidget(self._ver)

        outer.addWidget(self._card)

    def _build_close_btn(self):
        """Floating close button, absolutely pinned over either pane."""
        self._close_btn = QPushButton("✕", self)
        self._close_btn.setObjectName("splashClose")
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.clicked.connect(self.close_clicked.emit)
        self._close_btn.raise_()
        self._reposition_close_btn()

    def _resize_scenery(self):
        band = max(48, int(self._card.height() * 0.55))
        self._scenery.setGeometry(0, 0, self._card.width(), band)

    def _reposition_close_btn(self):
        margin = Sizing.SPACE_MD
        self._close_btn.move(
            self.width() - self._close_btn.width() - margin,
            margin,
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._pixel:
            self._place()
            return
        if hasattr(self, "_close_btn"):
            self._reposition_close_btn()
        if hasattr(self, "_scenery"):
            self._resize_scenery()

    # Animated progress drives the loading bar.
    def _get_progress(self) -> float:
        return self._animated_progress

    def _set_progress(self, v: float):
        self._animated_progress = v
        if self._pixel:
            self._loading.set_percent(v)
        else:
            self._loading.bar.setValue(int(v))

    animatedProgress = Property(float, _get_progress, _set_progress)

    # Public API
    def set_status(self, text: str, percent: int | None = None):
        self._show_pane(self._loading)
        self._loading.apply_status(text)
        self.status_changed.emit(text)
        if percent is not None:
            self.animate_to(percent)

    def animate_to(self, percent: int):
        percent = max(0, min(100, int(percent)))
        if self._progress_anim is not None:
            self._progress_anim.stop()
        anim = QPropertyAnimation(self, b"animatedProgress", self)
        anim.setDuration(380)
        anim.setStartValue(self._animated_progress)
        anim.setEndValue(float(percent))
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._progress_anim = anim
        anim.start()

    def set_subtitle(self, text: str):
        """Pin subtitle text; tip rotation resumes on show_loading()."""
        self._loading.pin_subtitle(text)

    def show_update_prompt(self, current: str, new: str, size_mb: int):
        """Swap in the update prompt, wiring its buttons to update_now / update_skip."""
        if self._prompt_pane is not None:
            if not self._pixel:
                self._stack.removeWidget(self._prompt_pane)
            self._prompt_pane.hide()
            self._prompt_pane.deleteLater()
        if self._pixel:
            self._prompt_pane = _PixelPrompt(current, new, size_mb, self)
            self._prompt_pane.update_now.connect(self.update_now)
            self._prompt_pane.update_skip.connect(self.update_skip)
            self._show_pane(self._prompt_pane)
            return
        self._prompt_pane = _UpdatePromptPane(current, new, size_mb, self._stack)
        self._prompt_pane.update_now.connect(self.update_now.emit)
        self._prompt_pane.update_skip.connect(self.update_skip.emit)
        self._stack.addWidget(self._prompt_pane)
        self._stack.setCurrentWidget(self._prompt_pane)
        self._ver.hide()

    def _show_pane(self, pane: QWidget):
        if self._pixel:
            for other in (self._loading, self._prompt_pane):
                if other is not None:
                    other.setVisible(other is pane)
            self._place()
        elif self._stack.currentWidget() is not pane:
            self._stack.setCurrentWidget(pane)

    def show_loading(self):
        self._show_pane(self._loading)
        if not self._pixel:
            self._ver.show()
        self._loading.resume_tips()

    def set_subtle(self, text: str):
        # Back-compat for error display.
        if self._pixel:
            self._loading.apply_status(text)
        else:
            self._loading.status.setText(text)

    def stop_spinner(self):
        if self._pixel:
            self._loading.stop()
        else:
            self._loading.spinner.stop()
