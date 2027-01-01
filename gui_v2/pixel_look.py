# SPDX-License-Identifier: GPL-3.0-or-later
"""The look of the pages for what WorkerBee draws itself: the overlay over
the game, the start summary, the loading window and the dialogs.

One art pixel is two screen pixels, so every length is even. The letters, the
bee and the honey are drawn without smoothing; the game's own pictures are
not touched by any of it. Sprites and letters lie in ImageAssets/pixel."""

import json
import os
import re

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QImage,
    QKeySequence, QPainter,
)
from PySide6.QtWidgets import QPushButton, QScrollArea, QWidget

from . import lang, seasonal
from .lang import tr

_ASSETS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ImageAssets")
FOLDER = os.path.join(_ASSETS, "pixel")

# --- colours --------------------------------------------------------------
YELLOW, GROUND, TEXT = "#ffd23f", "#161412", "#fff6d8"
WINTER = "#10141e"              # the ground of December
WALL, RED = "#8a550a", "#ff6a5c"
# What the look before this one saved as its defaults: whoever never chose a
# colour gets the new ones.
OLD_DEFAULTS = {"accent": "#f4c430", "bg": "#0d0d0e", "text": "#f5f5f6"}


def mix(a: str, b: str, t: float) -> str:
    """`a` blended toward `b` by t, a channel at a time."""
    return "#" + "".join("%02x" % int(
        int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t + 0.5)
        for i in (1, 3, 5))


def _light(colour: str) -> float:
    return sum(part * (v / 12.92 if v <= 0.04045
                       else ((v + 0.055) / 1.055) ** 2.4)
               for part, v in ((n, int(colour[i:i + 2], 16) / 255)
                               for n, i in ((0.2126, 1), (0.7152, 3),
                                            (0.0722, 5))))


def apart(a: str, b: str) -> float:
    """The contrast of two colours, 1 to 21."""
    low, high = sorted((_light(a), _light(b)))
    return (high + 0.05) / (low + 0.05)


def clear(colour: str, ground: str, text: str) -> str:
    """The colour as it can be read on the ground: as it is, or as much
    nearer to the text's as that takes."""
    out = colour
    for i in range(1, 11):
        if apart(out, ground) >= 3:
            break
        out = mix(colour, text, i / 10)
    return out


def shade(colour: str) -> str:
    """The lower edge of something in that colour: darker, a little less
    strong and a touch warmer or colder."""
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    high, low = max(r, g, b), min(r, g, b)
    d, light = high - low, (high + low) / 2
    sat = d / (1 - abs(2 * light - 1)) if d else 0
    hue = (0 if not d else ((g - b) / d + 6) % 6 if high == r
           else (b - r) / d + 2 if high == g else (r - g) / d + 4)
    hue = (hue + (-0.1 if hue < 1.5 or hue > 5.5 else 0.1) + 6) % 6
    light *= 0.76
    span = sat * 0.85 * min(light, 1 - light)
    out = []
    for k in (0, 8, 4):
        q = (k + hue * 2) % 12
        out.append(light - span * max(-1, min(q - 3, 9 - q, 1)))
    return "#" + "".join("%02x" % int(v * 255 + 0.5) for v in out)


def _hex(value, default: str) -> str:
    col = QColor(str(value or ""))
    return col.name() if col.isValid() else default


def theme_colours(theme: dict) -> tuple:
    """(accent, ground, text) a saved theme stands for."""
    from .themes import PRESETS
    theme = theme or {}
    preset = theme.get("preset", "WorkerBee Yellow")
    accent = PRESETS.get(preset) or theme.get("accent")
    out = []
    for key, value, new in (("accent", accent, YELLOW),
                            ("bg", theme.get("bg"), GROUND),
                            ("text", theme.get("text"), TEXT)):
        value = _hex(value, new)
        out.append(new if value == OLD_DEFAULTS[key] else value)
    return tuple(out)


# --- letters --------------------------------------------------------------
PIXEL = "WorkerBee Pixel"
# Fonts are sized to run as wide as the pixel letters over this line, so
# that every layout keeps its measures.
_PROBE = ("Skill swaps Retries on defeat Pack Search hunts the pack on this "
          "floor Start Mirror Dungeon Settings Convert enkephalin to modules")
# By the name the settings keep: the family, how much larger than the pixel
# letters it is set, and the families and sizes of its titles, which it has
# only where those fonts lie beside the others.
_FACES = {
    PIXEL: {"family": PIXEL},
    "WorkerBee Roman": {
        "family": "WorkerBee Roman", "needs": ("Jacquard 12", "Jacquard 24"),
        "title": ("WorkerBee Figures", "Jacquard 12"),
        "count": ("WorkerBee Figures",), "logo": ("Jacquard 24",),
        "sizes": {40: 42.55, 50: 42.55, 60: 85.1, 70: 86.96, 80: 86.96,
                  100: 130.44}},
    "WorkerBee Street": {
        "family": "WorkerBee Street", "z": 1.4,
        "needs": ("Jersey 15", "Jersey 25"), "title": ("Jersey 15",),
        "count": ("Jersey 25",), "logo": ("Jersey 25",),
        "sizes": {40: 55.56, 50: 55.56, 60: 83.33, 70: 83.33, 80: 111.1,
                  100: 138.9}},
    "Segoe UI": {"family": "Segoe UI", "fit": True},
}
OWN = "Your own"
_ours = None        # the families that come with WorkerBee, by lower case


def load_fonts() -> None:
    """Hand the letters to Qt, once."""
    global _ours
    if _ours is not None:
        return
    _ours = {}
    folder = os.path.join(FOLDER, "fonts")
    try:
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith((".ttf", ".otf")):
                n = QFontDatabase.addApplicationFont(
                    os.path.join(folder, name))
                for family in QFontDatabase.applicationFontFamilies(n):
                    _ours[family.lower()] = family
    except OSError:
        pass


def installed(name: str) -> str:
    """The family of that name on this PC as it is spelled there, or ""."""
    load_fonts()
    want = str(name or "").strip().lower()
    if want in _ours or not want:
        return _ours.get(want, "")
    # The first look at the PC's own fonts takes a while.
    return next((f for f in QFontDatabase.families() if f.lower() == want), "")


def _sized(families, px: float, bold: bool, smooth: bool) -> QFont:
    font = QFont()
    font.setFamilies(list(families))
    if abs(px - round(px)) < 0.01:
        font.setPixelSize(max(1, int(round(px))))
    else:
        font.setPointSizeF(px * 0.75)
    font.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if not smooth:
        font.setStyleStrategy(QFont.StyleStrategy.NoAntialias)
    return font


def _runs(families, bold=False, text=_PROBE) -> float:
    return QFontMetricsF(
        _sized(families, 20, bold, True)).horizontalAdvance(text)


def _fitted(family: str, bold: bool, most: float, least: float = 0.7,
            text: str = _PROBE) -> float:
    """How much larger than the pixel letters that family has to be to run
    as wide as they do."""
    wide = _runs((family, PIXEL), bold, text)
    return min(most, max(least, _runs((PIXEL,), bold, text) / max(1, wide)))


class Look:
    """The colours and letters in effect."""

    def __init__(self, theme: dict | None = None, season: str = ""):
        load_fonts()
        theme = dict(theme or {})
        accent, ground, text = theme_colours(theme)
        self.season = season
        if season == seasonal.JOLLYBEE and ground == GROUND:
            ground = WINTER
        self.y, self.a = accent, mix(accent, "#000000", 0.18)
        self.k, self.w = ground, text
        self.d, self.e, self.m, self.t = (
            mix(ground, text, t) for t in (0.08, 0.24, 0.63, 0.78))
        self.b, self.r = WALL, clear(RED, ground, text)
        # A frame in the accent, its lower edge, and letters on the accent.
        self.c = clear(accent, ground, text)
        self.l = shade(self.c)
        self.i = (ground if apart(accent, ground) > apart(accent, text)
                  else text)
        self._colours, self._fonts = {}, {}
        self._choose(str(theme.get("font") or PIXEL),
                     str(theme.get("ownfont") or "").strip())
        self.key = (accent, ground, text, season, self.name, self._face["family"],
                    lang.code())

    def _choose(self, name: str, own: str):
        face = _FACES.get(name)
        if lang.code() == "vi" and not (face or {}).get("fit") and name != OWN:
            # It stacks its marks too high for the pixel letters.
            name, face = "Segoe UI", _FACES["Segoe UI"]
        if name == OWN:
            family = installed(own)
            face = {"family": family, "fit": True} if family else None
        elif face and not installed(face["family"]):
            face = None
        self.name = name if face else PIXEL
        self._face = face = face or _FACES[PIXEL]
        self.smooth = bool(face.get("fit"))
        self._z = self._zb = self._zn = face.get("z", 1.0)
        if self.smooth:
            self._z = _fitted(face["family"], False, 1.3)
            self._zb = _fitted(face["family"], True, 1.4)
            # The name is as wide as it is in the pixel letters.
            self._zn = _fitted(face["family"], True, 1.4, 0.6, "WorkerBee")
        self._titles = bool(face.get("needs")) and all(
            installed(f) for f in face["needs"])

    def font(self, size: int = 20, bold: bool = False) -> QFont:
        """The letters at one of the sizes of the pages: 20 for text, 30 for
        what stands out, 40 and 50 for titles, 60 for the countdown, 70 and
        more for the name."""
        got = self._fonts.get((size, bold))
        if got is None:
            face, families = self._face, []
            px = size * (self._z if size <= 20 else
                         self._zb if size < 70 else self._zn)
            heavy = bold or size > 20
            if size >= 40 and self._titles:
                part = "title" if size < 60 else "count" if size < 70 else "logo"
                families, px, heavy = list(face[part]), face["sizes"][size], False
            families += [face["family"], PIXEL]
            if lang.code() in lang.LETTERS:
                families.append(lang.LETTERS[lang.code()])
            got = _sized(dict.fromkeys(families), px, heavy, self.smooth)
            self._fonts[(size, bold)] = got
        return got

    def signs(self) -> QFont:
        """Icons, arrows and stars are always the pixel font's."""
        got = self._fonts.get("signs")
        if got is None:
            got = self._fonts["signs"] = _sized((PIXEL,), 20, False, False)
        return got

    def colour(self, tone: str, alpha: int = 255) -> QColor:
        """One of the tones by its letter, or any colour by its value."""
        got = self._colours.get((tone, alpha))
        if got is None:
            got = QColor(getattr(self, tone) if len(tone) == 1 else tone)
            got.setAlpha(max(0, min(255, alpha)))
            self._colours[(tone, alpha)] = got
        return got


_look = None


def look(fresh: bool = False, saved: dict | None = None) -> Look:
    """The look of the saved theme and the season. `fresh` reads the settings
    again (or takes the ones handed over): when a window opens, not while one
    paints."""
    global _look
    season = seasonal.active()
    if fresh or saved is not None or _look is None or _look.season != season:
        try:
            if saved is None:
                from .settings import load_settings
                saved = load_settings()
            theme = saved.get("theme")
        except Exception:
            theme = None
        new = Look(theme if isinstance(theme, dict) else {}, season)
        if _look is None or _look.key != new.key:
            _look = new
    return _look


# The signs drawn into the pixel font.
SIGNS = {name: chr(0xE000 + i) for i, name in enumerate((
    "fuse", "keep_fuse", "sell", "keep_sell", "buy", "enhance1", "enhance2",
    "swap", "grip", "cross", "plus", "lens", "gift", "one", "bolt", "skip",
    "trophy", "energy", "sparkle", "loop", "chest", "bank", "close", "hash",
    "dice", "door", "md", "exp", "thread", "wait", "trash", "pen", "copy",
    "up", "down", "shield", "heart", "wrench", "eye", "check", "refresh",
    "restart"))}


def width(font: QFont, text: str) -> float:
    return QFontMetricsF(font).horizontalAdvance(str(text))


def baseline(font: QFont, line: float) -> float:
    """How far below the top of a line of that height its letters stand."""
    fm = QFontMetricsF(font)
    up, down = round(fm.ascent()), round(fm.descent())
    return (line - up - down) // 2 + up


def draw_text(p: QPainter, x: float, y: float, text: str, font: QFont,
              colour: QColor, line: float = 24, marks: dict | None = None
              ) -> float:
    """One line of text whose top is y; returns how far it reaches. `marks`
    are the letters with a colour of their own, by their place."""
    text = str(text).replace(_NBSP, " ")
    p.setFont(font)
    at = y + baseline(font, line)
    if not marks:
        p.setPen(colour)
        p.drawText(QPointF(x, at), text)
        return x + width(font, text)
    for i, ch in enumerate(text):
        p.setPen(marks.get(i, colour))
        p.drawText(QPointF(x + width(font, text[:i]), at), ch)
    return x + width(font, text)


def season_marks(text: str, lk: Look) -> dict:
    """The letters of "Jolly" in turn in red and in the text's own colour."""
    return {i: lk.colour("r" if c == seasonal.CANDY else "w")
            for i, c in seasonal.letters(text).items()}


_NBSP = chr(0xA0)


# Chinese and Japanese break between any two signs, but no line begins with
# one of the first of these or ends with one of the others. Korean has spaces.
_EAST = "\u2e80-\u312f\u3190-\u31ff\u3400-\u9fff\uf900-\ufaff\uff00-\uff65"
_CLOSES = ("\u3001\u3002\uff0c\uff0e\uff1a\uff1b\uff01\uff1f\uff09\u300d\u300f\u3011\u3015\u300b\u3009"
           "\u30fc\u30fb\u3005\u3041\u3043\u3045\u3047\u3049\u3063\u3083\u3085\u3087\u30a1\u30a3\u30a5\u30a7\u30a9"
           "\u30c3\u30e3\u30e5\u30e7\u201d\u2019%.,:;!?)\\]")
_OPENS = "\uff08\u300c\u300e\u3010\u3014\u300a\u3008\u201c\u2018(\\["
_BREAKS = re.compile("(?<=[%s])(?<![%s])(?![%s ])|(?<![%s ])(?=[%s])(?![%s])" % (
    _EAST, _OPENS, _CLOSES, _OPENS, _EAST, _CLOSES))


def wrap(text: str, font: QFont, room: float, even: bool = False) -> list:
    """`text` in lines no wider than room. A word that alone is wider (a
    path in a traceback) goes on where the line ends, best behind one of its
    slashes; a space that must not break keeps its words together.
    `even` makes the lines about as long as each other instead of filling
    the first."""
    fm = QFontMetricsF(font)

    def wide(part):
        return fm.horizontalAdvance(part.replace(_NBSP, " "))

    def fill(limit):
        lines = []
        for part in str(text).replace("\t", "    ").split("\n"):
            lead = len(part) - len(part.lstrip(" "))
            now = ""
            for word, glue in ((bit, " " if not i else "") for w in part[lead:].split(" ")
                               for i, bit in enumerate(_BREAKS.split(w) if len(w) > 1 else [w])):
                word = " " * lead + word if not now and lead else word
                lead = 0
                more = now + glue + word if now else word
                if wide(more) <= limit:
                    now = more
                    continue
                if now and wide(word) > limit and ("\\" in word or "/" in word):
                    word = more
                elif now:
                    lines.append(now)
                while wide(word) > limit and len(word) > 1:
                    n = max(1, next((i for i in range(1, len(word) + 1)
                                     if wide(word[:i]) > limit), 2) - 1)
                    slash = max(word.rfind("\\", n // 2, n),
                                word.rfind("/", n // 2, n))
                    n = slash + 1 if slash > 0 else n
                    lines.append(word[:n])
                    word = word[n:]
                now = word
            lines.append(now)
        return lines

    lines = fill(room)
    widest = max((wide(w) for part in re.split("[ \n\t]+", str(text))
                  for w in _BREAKS.split(part)), default=0) if len(lines) > 1 else 0
    if even and len(lines) > 1:
        low = max(room / len(lines), widest)
        low, high = min(low, room), room
        while high - low > 2:
            mid = (low + high) / 2
            if len(fill(mid)) > len(lines):
                low = mid
            else:
                high = mid
        lines = fill(high)
    elif len(lines) > 1 and " " not in lines[-1].strip():
        # No single word on the last line when there is a way around it.
        for less in range(8, int(room / 4), 8):
            other = fill(room - less)
            if len(other) > len(lines) or room >= widest > room - less:
                break                       # nor by tearing one apart
            if " " in other[-1].strip():
                return other
    return lines


def elide(text: str, font: QFont, room: float, middle: bool = False) -> str:
    mode = Qt.TextElideMode.ElideMiddle if middle else Qt.TextElideMode.ElideRight
    return QFontMetricsF(font).elidedText(str(text), mode, room)


# --- pictures -------------------------------------------------------------
# QImage, never QPixmap: a pixmap in a module's cache outlives the
# application and crashes the interpreter on the way out.
_images: dict = {}
_EMPTY = QImage()


def sprite(name: str) -> QImage:
    """A sprite as it was drawn, one pixel to a pixel."""
    img = _images.get(name)
    if img is None:
        img = QImage(os.path.join(FOLDER, name + ".png"))
        if not img.isNull():
            img = img.convertToFormat(
                QImage.Format.Format_ARGB32_Premultiplied)
        _images[name] = img
    return img


def blown_up(name: str, k: int = 2, box: tuple | None = None,
             dpr: float = 1.0) -> QImage:
    """A sprite, or the box (x, y, w, h) of a sheet, k times its size."""
    key = (name, k, box, dpr)
    img = _images.get(key)
    if img is None:
        img = sprite(name)
        if box and not img.isNull():
            img = img.copy(*box)
        if not img.isNull():
            img = img.scaled(round(img.width() * k * dpr),
                             round(img.height() * k * dpr))
            img.setDevicePixelRatio(dpr)
        _images[key] = img
    return img


def honey(level: int, size: int = 32, failed: bool = False,
          dpr: float = 1.0) -> QImage:
    """A cell with 0 to 5 parts of honey in it, at twice its size."""
    level = max(0, min(5, int(level)))
    high = size * 9 // 8
    return blown_up("cell%s%d" % ("x" if failed else "", size), 2,
                    (level * size, 0, size, high), dpr)


def bee(small: bool = True, flap: bool = False) -> str:
    """The name of the bee's sprite for the season."""
    season = seasonal.active()
    if not small:
        return "hat24" if season == seasonal.JOLLYBEE else "bee24"
    if season == seasonal.JOLLYBEE:
        return "hatflap" if flap else "hat"
    return "flap" if flap else "bee"


def gentleman(flap: bool = False) -> str:
    """The bee that tells about bees, with its top hat and monocle."""
    return (("xgent" if seasonal.is_jollybee() else "gent")
            + ("flap" if flap else ""))


def _smooth(img: QImage, w: float, h: float, dpr: float) -> QImage:
    """`img` fitted into w x h, smooth, sharp on a scaled display."""
    # Halving first keeps large pictures from flickering into noise.
    want_w, want_h = max(1, round(w * dpr)), max(1, round(h * dpr))
    img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    out = img.scaled(want_w, want_h, Qt.AspectRatioMode.KeepAspectRatio,
                     Qt.TransformationMode.SmoothTransformation)
    out.setDevicePixelRatio(dpr)
    return out


def picture(path: str, w: float, h: float, dpr: float = 1.0) -> QImage:
    """One of the game's pictures, fitted into w x h; empty without one."""
    if not path:
        return _EMPTY
    key = (path, round(w), round(h), dpr)
    img = _images.get(key)
    if img is None:
        img = QImage(path)
        if not img.isNull():
            img = _smooth(img, w, h, dpr)
        _images[key] = img
    return img


_moved = None


def _outline(key: str, high: int) -> QImage:
    """The mask of a pack picture of that height."""
    global _moved
    if _moved is None:
        try:
            with open(os.path.join(FOLDER, "packs.json"), encoding="utf-8") as f:
                _moved = json.load(f).get("moved") or {}
        except (OSError, ValueError):
            _moved = {}
    mask = _images.get(("mask", high))
    if mask is None:
        mask = QImage(os.path.join(FOLDER, "pack%d.png" % high))
        _images[("mask", high)] = mask
    shift = _moved.get(key)
    if shift and not mask.isNull():
        back = QImage(mask.size(), QImage.Format.Format_Grayscale8)
        back.fill(0)
        p = QPainter(back)
        p.drawImage(int(shift[0]), int(shift[1]), mask)
        p.end()
        mask = back
    return mask


def pack_art(key: str, w: float, h: float, dpr: float = 1.0) -> QImage:
    """The card of a pack along its own outline, without the black it lies
    on; empty when there is none."""
    at = ("pack", key, round(w), round(h), dpr)
    img = _images.get(at)
    if img is None:
        img = _EMPTY
        try:
            from .giftart import pack_icon
            path = pack_icon(key) or pack_icon(PACK_LIKE.get(key, ""))
            src = QImage(path) if path else _EMPTY
            if not src.isNull():
                name = os.path.splitext(os.path.basename(path))[0]
                src = src.convertToFormat(QImage.Format.Format_ARGB32)
                mask = _outline(name, src.height())
                if mask.size() == src.size():
                    src.setAlphaChannel(mask)
                img = _smooth(src, w, h, dpr)
        except Exception:
            img = _EMPTY
        _images[at] = img
    return img


# Packs the game shows under one name and WorkerBee tells apart by section.
PACK_LIKE = {"Line4": "Line4Sec3"}


def _plain(text: str) -> str:
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


_pack_keys = None


def pack_key(name: str) -> str:
    """The key of a pack called by its key or by the name it is shown as, as
    the bot's log lines have it ("Line2 (slot 3, ...)"), or ""."""
    global _pack_keys
    if _pack_keys is None:
        _pack_keys = {}
        try:
            for f in sorted(os.listdir(os.path.join(_ASSETS, "packart"))):
                _pack_keys[_plain(f[:-4])] = f[:-4]
            _pack_keys.setdefault("line4", "Line4")
            from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
            for shown, key in PACK_SEARCH_KEYS.items():
                _pack_keys.setdefault(_plain(shown), key)
        except Exception:
            pass
    text = str(name or "")
    return (_pack_keys.get(_plain(text))
            or _pack_keys.get(_plain(text.split("(")[0])) or "")


_pack_names = None


def pack_name(key: str) -> str:
    """How the game writes a pack's name."""
    global _pack_names
    if _pack_names is None:
        _pack_names = {}
        try:
            from wbcore.pack_search_catalog import PACK_SEARCH_KEYS
            for shown, k in PACK_SEARCH_KEYS.items():
                _pack_names.setdefault(k, shown)
        except Exception:
            pass
    for k in (key, PACK_LIKE.get(key)):
        if k in _pack_names:
            return _pack_names[k]
    try:
        from .widgets import humanize_pack
        return humanize_pack(key)
    except Exception:
        return str(key)


# --- shapes ---------------------------------------------------------------
def edge(p: QPainter, x, y, w, h, colour: QColor, thick: int = 4):
    """The frame of a window: four bars around the box that leave its corners
    open."""
    x, y, w, h = int(x), int(y), int(w), int(h)
    p.fillRect(x, y - thick, w, thick, colour)
    p.fillRect(x, y + h, w, thick, colour)
    p.fillRect(x - thick, y, thick, h, colour)
    p.fillRect(x + w, y, thick, h, colour)


def rim(p: QPainter, x, y, w, h, colour: QColor, thick: int = 2):
    """A line just inside the box."""
    x, y, w, h = int(x), int(y), int(w), int(h)
    p.fillRect(x, y, w, thick, colour)
    p.fillRect(x, y + h - thick, w, thick, colour)
    p.fillRect(x, y + thick, thick, h - 2 * thick, colour)
    p.fillRect(x + w - thick, y + thick, thick, h - 2 * thick, colour)


def block(p: QPainter, x, y, w, h, frame: QColor, lower: QColor,
          face: QColor | None = None, foot: int = 2, down: bool = False):
    """A button, like the sign of a key: a frame, a lower edge `foot` high
    and an art pixel off every corner. Pressed, it is a step lower."""
    x, y, w, h = int(x), int(y), int(w), int(h)
    if down:
        y, h, foot = y + 2, h - 2, foot - 2
    low = h - foot - 2          # the frame's line above the lower edge
    p.fillRect(x + 2, y, w - 4, 2, frame)
    p.fillRect(x, y + 2, 2, low - 2, frame)
    p.fillRect(x + w - 2, y + 2, 2, low - 2, frame)
    if foot:
        p.fillRect(x, y + low, w, 2, frame)
        p.fillRect(x, y + low + 2, w, foot - 2, lower)
        p.fillRect(x + 2, y + h - 2, w - 4, 2, lower)
    else:
        p.fillRect(x + 2, y + low, w - 4, 2, frame)
    if face is not None:
        p.fillRect(x + 2, y + 2, w - 4, low - 2, face)


def key_width(lk: Look, name: str) -> int:
    return int(round(width(lk.font(20), name))) + 14


def draw_key(p: QPainter, lk: Look, x, y, name: str) -> int:
    """A key of the keyboard, 28 px high; returns its width."""
    w = key_width(lk, name)
    block(p, x, y, w, 28, lk.colour("m"), lk.colour("m"))
    draw_text(p, x + 7, y + 2, name, lk.font(20), lk.colour("w"), 22)
    return w


def draw_cross(p: QPainter, x, y, colour: QColor):
    """The 14 px cross that closes a window."""
    for dx, dy in ((0, 0), (10, 0), (0, 10), (10, 10), (2, 2), (8, 2),
                   (2, 8), (8, 8)):
        p.fillRect(int(x) + dx, int(y) + dy, 4, 4, colour)
    p.fillRect(int(x) + 4, int(y) + 4, 6, 6, colour)


# --- parts of a window ----------------------------------------------------
class Words(QWidget):
    """Text in the letters of the pages, wrapped to the width it gets.
    `pick` lets the mouse mark a part of it for Ctrl+C."""

    def __init__(self, text: str = "", parent: QWidget | None = None,
                 tone: str = "w", size: int = 20, bold: bool = False,
                 line: int = 24, lk: Look | None = None,
                 single: bool = False, pick: bool = False):
        super().__init__(parent)
        self._look = lk or look()
        self._text, self._tone = str(text), tone
        self._size, self._bold, self._line = size, bold, line
        self._single = single
        self._cut, self._marked = {}, (0, 0)
        self._by_panel = False
        policy = self.sizePolicy()
        policy.setHeightForWidth(not single)
        self.setSizePolicy(policy)
        if pick:
            self.setCursor(Qt.CursorShape.IBeamCursor)
            self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._pick = pick

    def text(self) -> str:
        return self._text

    def shown(self) -> str:
        """The text in the language that is set."""
        return tr(self._text)

    def setText(self, text: str):
        if str(text) != self._text:
            self._text = str(text)
            self._cut, self._marked = {}, (0, 0)
            self.updateGeometry()
            self.update()

    def _font(self):
        return self._look.font(self._size, self._bold)

    def lines(self, room: int) -> list:
        if self._single:
            return [elide(self.shown(), self._font(), room)]
        got = self._cut.get(room)
        if got is None:
            got = self._cut[room] = wrap(self.shown(), self._font(),
                                         max(20, room))
        return got

    def hasHeightForWidth(self) -> bool:
        return not self._single

    def heightForWidth(self, w: int) -> int:
        return self._line * len(self.lines(w))

    def natural(self) -> int:
        """The width of the text on lines of its own."""
        return max(int(width(self._font(), part) + 0.99)
                   for part in self.shown().split("\n"))

    def sizeHint(self) -> QSize:
        return QSize(self.natural(), self._line * (
            1 if self._single else self.shown().count("\n") + 1))

    def minimumSizeHint(self) -> QSize:
        return QSize(20, self._line)

    def paintEvent(self, _event):
        if not self._by_panel:
            p = QPainter(self)
            self.draw(p, 0, 0)
            p.end()

    def draw(self, p: QPainter, left: int, top: int):
        lk = self._look
        font, colour = self._font(), lk.colour(self._tone)
        title = self._single or self._size > 20
        marks = season_marks(self.shown(), lk) if title else None
        first, last = min(self._marked), max(self._marked)
        for i, (at, line) in enumerate(self._placed()):
            shown, y = line.replace(_NBSP, " "), top + i * self._line
            a, b = max(first, at) - at, min(last, at + len(line)) - at
            if a < b:
                x, end = width(font, shown[:a]), width(font, shown[:b])
                p.fillRect(left + round(x), y, round(end - x), self._line,
                           lk.colour("y"))
                draw_text(p, left, y, shown, font, colour, self._line,
                          {n: lk.colour("k") for n in range(a, b)})
                continue
            draw_text(p, left, y, shown, font, colour, self._line,
                      marks if line == self.shown() else None)

    # --- marking a part of it
    def _placed(self) -> list:
        """(where it starts in the text, the line) for every line."""
        out, at = [], 0
        text = self.shown().replace("\t", "    ")
        for line in self.lines(self.width()):
            found = text.find(line, at)
            at = found if found >= 0 else at
            out.append((at, line))
            at += len(line)
        return out

    def selected(self) -> str:
        first, last = min(self._marked), max(self._marked)
        return self.shown().replace("\t", "    ")[first:last].replace(
            _NBSP, " ")

    def _at(self, point) -> int:
        """The place in the text under that point of the widget."""
        lines = self._placed()
        i = max(0, min(len(lines) - 1, int(point.y() // self._line)))
        at, line = lines[i]
        fm, x = QFontMetricsF(self._font()), point.x()
        for n in range(len(line)):
            if x < (fm.horizontalAdvance(line[:n])
                    + fm.horizontalAdvance(line[:n + 1])) / 2:
                return at + n
        return at + len(line)

    def mousePressEvent(self, event):
        if not self._pick or event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._marked = (self._at(event.position()),) * 2
        self.update()

    def mouseMoveEvent(self, event):
        if self._pick and event.buttons() & Qt.MouseButton.LeftButton:
            self._marked = (self._marked[0], self._at(event.position()))
            self.update()

    def mouseDoubleClickEvent(self, event):
        if not self._pick:
            super().mouseDoubleClickEvent(event)
            return
        text = self.shown().replace("\t", "    ")
        a = b = self._at(event.position())
        while a > 0 and not text[a - 1].isspace():
            a -= 1
        while b < len(text) and not text[b].isspace():
            b += 1
        self._marked = (a, b)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._marked = (0, 0)
        self.update()

    def keyPressEvent(self, event):
        if self._pick and event.matches(QKeySequence.StandardKey.SelectAll):
            self._marked = (0, len(self.shown().replace("\t", "    ")))
            self.update()
        elif (self._pick and event.matches(QKeySequence.StandardKey.Copy)
                and self.selected()):
            QGuiApplication.clipboard().setText(self.selected())
        else:
            super().keyPressEvent(event)


class Sign(QWidget):
    """One of the icons drawn into the pixel font."""

    def __init__(self, name: str, parent: QWidget | None = None,
                 tone: str = "m", lk: Look | None = None):
        super().__init__(parent)
        self._look, self._sign, self._tone = lk or look(), SIGNS[name], tone
        self.setFixedSize(28, 24)

    def paintEvent(self, _event):
        p = QPainter(self)
        draw_text(p, 0, 0, self._sign, self._look.signs(),
                  self._look.colour(self._tone))
        p.end()


class Button(QPushButton):
    """A button of the pages: the main one yellow, the others in a frame
    that is yellow while the cursor is on it."""

    def __init__(self, text: str, parent: QWidget | None = None,
                 main: bool = False, lk: Look | None = None):
        super().__init__(text, parent)
        self._look, self._main, self._held = lk or look(), main, None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setFlat(True)
        if main:
            self.setDefault(True)

    def on_cursor(self) -> bool:
        """The cursor is where the mouse is, else on the button the keyboard
        has, else on the main one."""
        if not self.isEnabled():
            return False
        all_ = [b for b in self.window().findChildren(Button) if b.isVisible()]
        over = [b for b in all_ if b.underMouse()]
        if over:
            return over[0] is self
        keys = [b for b in all_ if b.hasFocus()]
        return keys[0] is self if keys else self._main

    def _all(self):
        for b in self.window().findChildren(Button):
            b.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._all()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._all()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._all()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._all()

    def sizeHint(self) -> QSize:
        wide = [self.text()] + ([self._held] if self._held else [])
        return QSize(max(int(width(self._look.font(20, True), tr(t)) + 0.99)
                         for t in wide) + 24, 34 if self._main else 32)

    def hold(self, other: str):
        """Keep room for the text it will show for a moment."""
        self._held = other
        self.updateGeometry()

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        lk, w, h = self._look, self.width(), self.height()
        on, down = self.on_cursor(), self.isDown()
        if self._main and self.isEnabled():
            frame, lower, face, ink, foot = "w" if on else "c", "l", "y", "i", 4
        elif on:
            frame, lower, face, ink, foot = "c", "l", "k", "w", 2
        else:
            ink = "w" if self.isEnabled() else "#8f8267"
            frame, lower, face, foot = "m", "m", None, 2
        block(p, 0, 0, w, h, lk.colour(frame), lk.colour(lower),
              face and lk.colour(face), foot, down)
        font, text = lk.font(20, True), tr(self.text())
        x = (w - round(width(font, text))) // 2
        draw_text(p, x, 6 if down else 4, text, font, lk.colour(ink))
        p.end()


class CloseButton(QPushButton):
    """The cross in the corner of a window."""

    def __init__(self, parent: QWidget | None = None, lk: Look | None = None):
        super().__init__(parent)
        self._look = lk or look()
        self.setFixedSize(44, 44)
        # The application's style has a size of its own for such buttons.
        self.setStyleSheet("min-width: 44px; max-width: 44px;"
                           " min-height: 44px; max-height: 44px;")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoDefault(False)
        self.setFlat(True)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, _event):
        p, lk, down = QPainter(self), self._look, self.isDown()
        if self.underMouse():
            block(p, 0, 0, 44, 44, lk.colour("c"), lk.colour("l"),
                  lk.colour("k"), 2, down)
        draw_cross(p, 15, 17 if down else 15, lk.colour("w"))
        p.end()


class Scroll(QScrollArea):
    """A part of a window that scrolls, with the narrow bar of the pages."""

    def __init__(self, parent: QWidget | None = None, lk: Look | None = None,
                 fill: str = ""):
        super().__init__(parent)
        lk = lk or look()
        self._most = 0
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setObjectName("pixelScroll")
        self.setStyleSheet(
            "QScrollArea#pixelScroll { background: %s; border: none; }"
            "QScrollBar:vertical { background: transparent; width: 8px;"
            " margin: 0; border: none; }"
            "QScrollBar::handle:vertical { background: %s; min-height: 32px;"
            " border: none; border-radius: 0; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,"
            " QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical"
            " { background: transparent; height: 0; border: none; }"
            % (fill or "transparent", lk.e))
        self.viewport().setAutoFillBackground(False)

    def set_body(self, body: QWidget):
        self.setWidget(body)
        body.setAutoFillBackground(False)       # setWidget switches it on

    def set_bar(self, wanted: bool):
        """No bar where all of it fits: its 8 px can wrap one more line, and
        then it would stay."""
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if wanted
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def body_height(self, w: int) -> int:
        """How high all of it is at that width."""
        body = self.widget()
        lay = body.layout() if body is not None else None
        if lay is not None:
            lay.invalidate()        # rows of it may have changed since
            lay.activate()
        if lay is not None and lay.hasHeightForWidth():
            return lay.totalHeightForWidth(w)
        return body.sizeHint().height() if body is not None else 0


class PixelPanel(QWidget):
    """A window's ground with the frame around it. The frame lies outside
    the ground, so the panel is four pixels larger on every side."""

    EDGE = 4

    def __init__(self, parent: QWidget | None = None, lk: Look | None = None):
        super().__init__(parent)
        self._look, self._title = lk or look(), None

    def set_title(self, words: Words):
        """Draw the title in its place: in some letters it reaches below its
        line, which a widget of that height would cut off."""
        self._title, words._by_panel = words, True

    def paintEvent(self, _event):
        p = QPainter(self)
        n = self.EDGE
        w, h = self.width() - 2 * n, self.height() - 2 * n
        p.fillRect(n, n, w, h, self._look.colour("k"))
        edge(p, n, n, w, h, self._look.colour("w"), n)
        if self._title is not None:
            self._title.draw(p, self._title.x(), self._title.y())
        p.end()
