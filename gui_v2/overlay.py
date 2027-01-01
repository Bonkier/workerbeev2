# SPDX-License-Identifier: GPL-3.0-or-later
"""Translucent click-through overlay drawn over the Limbus window during a run.

Three independent layers: HUD (phase/run counter/etc), Vision (labelled boxes
around located templates), Path (cursor target + traced path).

The window is frameless, top-most, input-transparent, and never takes focus.
It pins to params.WINDOW and hides while the WorkerBee window is foreground.

Incoming coords are LOGICAL 1920x1080, scaled to the live window at paint.
"""

import collections
import ctypes
import ctypes.wintypes
import logging
import math
import random
import re
import time

from PySide6.QtCore import Qt, QTimer, QRect, QRectF, QPointF
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QLinearGradient,
    QPainter, QPen, QPolygonF, QRegion,
)
from PySide6.QtWidgets import QWidget

from . import pixel_look as px
from . import seasonal
from .lang import tr
from .theme import Colors, Fonts

_LOGICAL_W, _LOGICAL_H = 1920.0, 1080.0
_MATCH_TTL = 1.6   # seconds a 'seen' box lingers before fading out
_SANS = Fonts.FAMILY.split(",")[0].strip()
_MONO = Fonts.FAMILY_MONO.split(",")[0].strip()

_BEE_PHRASES = (
    "pollinating...", "buzzing...", "making honey", "bzzzz",
    "hard at work", "found nectar!", "to the hive!", "tending the grind",
    "beep beep", "so many mirrors", "the grind never stops", "for the swarm",
    "sweet sweet EXP", "just one more run", "clicking away", "stay golden",
    "worker bee reporting", "honey incoming", "zoom zoom", "busy busy busy",
    "another floor down", "nectar acquired", "buzzin' along", "good luck!",
)


def _c(hex_str: str, alpha: int = 255) -> QColor:
    col = QColor(hex_str)
    col.setAlpha(max(0, min(255, alpha)))
    return col


def _new_look() -> bool:
    try:
        from .skins import is_voxel
        return is_voxel()
    except Exception:
        return False


# --- what a run is doing ---------------------------------------------------
def _number(value) -> int:
    m = re.search(r"\d+", str(value))
    return int(m.group()) if m else 0


class _Tale:
    """Where a run stands, followed from its events and its log lines. It
    begins with the summary the start was announced with, if there was one:
    Luxcavation sends no counter of its own."""

    def __init__(self, summary: dict | None = None):
        rows = {str(label): str(value)
                for _cap, group in (summary or {}).get("sections") or ()
                for label, value in group}
        title = str((summary or {}).get("title") or "").lower()
        self._told = ("", 0, 0)
        if "schema" in title:
            self._told = ("schema", 0, 0)
        elif title.startswith(("exp", "thread")):
            stage = rows.get("Stage", rows.get("Difficulty", ""))
            self._told = ("exp" if title.startswith("exp") else "thread",
                          _number(stage), _number(rows.get("Runs", "")))
        elif title:
            self._told = ("md", 0, 0)
        self.clear()

    def clear(self):
        # md, exp, thread, lux (which of the two is not known yet), convert,
        # schema, or "" before anything is known
        self.kind, self.stage, self.runs = self._told
        self.done, self.batch = 0, 1        # runs of Luxcavation
        self.schema = {}
        self.phase = "Starting"
        self._new_floor(0)

    def _new_floor(self, floor: int, pack: str = ""):
        self.floor, self.pack = floor, pack
        self.part, self._nodes, self._boss = 0.0, 0, False

    def event(self, ev: dict):
        kind = ev.get("kind")
        if kind == "phase":
            name = str(ev.get("name") or "")
            self.phase = name or self.phase
            if name == "Mirror Dungeon":
                self.kind = "md"
                self._new_floor(0)
            elif name == "Luxcavation" and self.kind not in ("exp", "thread"):
                self.kind = "lux"
            elif name == "Converting":
                self.kind = "convert"
        elif kind == "floor":
            self.kind = "md"
            floor, pack = _number(ev.get("floor")), str(ev.get("pack") or "")
            if floor and floor != self.floor:
                self._new_floor(floor)
            self.pack = pack or self.pack
        elif kind == "schema":
            self._schema(ev)
        elif kind == "schema_result":
            self.next_run()
        elif kind == "action":
            self._line(str(ev.get("text") or ""))

    def next_run(self):
        """What a Schema run knew ends with it. A dungeon begins with a phase
        of its own."""
        if self.kind == "schema":
            self.schema = {}
            self._new_floor(0)

    def _schema(self, ev: dict):
        self.kind = "schema"
        self.schema.update({k: v for k, v in ev.items()
                            if k != "kind" and v is not None})
        now = _number(self.schema.get("s", 0))
        if now != self.floor:
            self._new_floor(now)
        self.phase = str(ev.get("doing") or self.phase)
        # The way so far has a letter for each stop of a Schema ("b" for its
        # boss) and a "-" behind a lost fight.
        way = self.schema.get("path") or ()
        way = str(way[now - 1]).replace("-", "") if 0 < now <= len(way) else ""
        doing = str(ev.get("doing") or "").lower()
        if way:
            self.part = max(self.part, 0.8 if way[-1] == "b"
                            else min(0.7, len(way) / 10))
        elif "fight" in doing:
            self._node("boss" in doing, 9)

    def _node(self, boss: bool, usual: int):
        """One thing more on this floor: honey rises with each, up to the
        boss, who keeps the last of it."""
        self._nodes += 1
        self._boss = boss
        self.part = max(self.part, 0.8 if boss else
                        min(0.7, (self._nodes - 1) / usual))

    def _line(self, text: str):
        m = re.match(r"Floor (\d+)\b", text)
        if m:
            self.kind = "md"
            self.phase = "Floor %s" % m.group(1)
            if int(m.group(1)) != self.floor:
                self._new_floor(int(m.group(1)))
            return
        m = re.match(r"(EXP|Thread) Luxcavation: (?:stage|difficulty) (\d+)",
                     text)
        if m:
            self.kind, self.stage = m.group(1).lower(), int(m.group(2))
        m = re.search(r"\(batch (\d+)\)|batch set to (\d+)", text)
        if m:
            self.batch = max(1, int(m.group(1) or m.group(2)))
        m = re.match(r"Pack: (\w+)(?: \(slot .*)?$", text)
        if m and self.kind == "md" and px.pack_key(m.group(1)):
            self.pack = m.group(1)
        elif text.startswith("Entering "):
            self._node("boss" in text.lower(), 6)
        elif text.startswith("Battle is over"):
            self.phase = "Battle won"
            if self._boss:
                self.part = 1.0
            if self.kind in ("exp", "thread", "lux"):
                self.done += self.batch
        elif text.startswith("Run Completed"):
            self.part = 1.0
        for start, phase in self._PHASES:
            if re.match(start, text, re.IGNORECASE):
                self.phase = phase
                break

    # Every line of the log that begins like this puts the run there.
    _PHASES = (
        (r"Pack:|Packs? ?Search:|Packs on offer", "Picking pack"),
        (r"Entering .*boss", "Boss fight"), (r"Entering .*fight", "Fighting"),
        (r"Entering event", "Event"), (r"Entering shop", "Shop"),
        (r"Run completed", "Run complete"), (r"Run failed", "Run failed"),
        (r"Run forfeited", "Run forfeited"),
        (r"Converting enkephalin", "Converting"))

    def honey(self) -> list:
        """How full each of the five cells is: the floors of a dungeon, or
        the Schemas of a run."""
        if self.kind not in ("md", "schema"):
            return []
        of = _number(self.schema.get("of", 5)) if self.kind == "schema" else 5
        here = 5 if self.part >= 1 else 1 + int(self.part * 4)
        return [5 if n < self.floor else 0 if n > self.floor else here
                for n in range(1, max(1, min(5, of or 5)) + 1)]

    def heads(self) -> list:
        """The two lines that say where the run is, as (text, tone)."""
        if self.kind == "md":
            return [("Floor %d" % self.floor if self.floor else "No floor yet",
                     "w"),
                    (px.pack_name(px.pack_key(self.pack) or self.pack), "w")
                    if self.pack else ("No pack yet", "m")]
        if self.kind == "schema":
            now, of = self.floor, _number(self.schema.get("of", 5)) or 5
            power = self.schema.get("power")
            return [("Schema %d of %d" % (now, of) if now else "No map yet", "w"),
                    ("Craftpower {:,}".format(_number(power))
                     if power is not None else "No Craftpower yet",
                     "w" if power is not None else "m")]
        if self.kind in ("exp", "thread"):
            exp = self.kind == "exp"
            out = [("EXP Luxcavation" if exp else "Thread Luxcavation", "w")]
            if self.stage:
                out.append((("Stage %d" if exp else "Difficulty %d")
                            % self.stage, "w"))
            return out
        return [({"lux": "Luxcavation", "convert": "Convert Enkephalin"}.get(
            self.kind, "Starting"), "w")]

    def run_text(self, run) -> str:
        if self.kind in ("exp", "thread", "lux"):
            if self.runs:
                return "Run %d/%d" % (min(self.done + 1, self.runs), self.runs)
            return ""
        if not run or not run[0]:
            return ""
        i, of = run
        # An endless run is counted against 9999.
        return "Run %d" % i if not of or of >= 9999 else "Run %d/%d" % (i, of)

    def more(self) -> list:
        """What a Schema run knows beyond the usual rows."""
        s = self.schema if self.kind == "schema" else {}
        return [(label, str(s[key])) for label, key in (
            ("Team level", "level"), ("Rolls", "rolls"),
            ("Retries left", "retries")) if s.get(key) not in (None, "")]


# --- the new look ----------------------------------------------------------
class _Flight:
    """The bee's way round the box: a step each 50 ms, a lap in 17 seconds,
    just off its edge and buzzing 3 px to and fro."""

    OUT = 18

    def __init__(self):
        self.t = self.ph = self.tilt = 0.0
        self.face = self.to = 1.0
        self.x = self.y = 0.0
        self.trail = collections.deque(maxlen=18)
        self.say = self.last = ""
        self.n, self.begun, self.end, self.next = 0, 0, 0, 60

    @staticmethod
    def lap(t, w, h):
        d = t * 2 * (w + h)
        if d < w:
            return d, 0, 1, 0
        d -= w
        if d < h:
            return w, d, 0, 1
        d -= h
        if d < w:
            return w - d, h, -1, 0
        return 0, h - d + w, 0, -1

    def step(self, at, w, h):
        self.n += 1
        w, h = w + 2 * self.OUT, h + 2 * self.OUT
        self.t = (self.t + 0.003) % 1.0
        self.ph += 0.9
        x, y, dx, dy = self.lap(self.t, w, h)
        wob = math.sin(self.ph * 0.5) * 3
        self.x = x + at - self.OUT - dy * wob
        self.y = y + at - self.OUT + dx * wob
        if dx:
            self.to = float(dx)
        self.face += (self.to - self.face) * 0.1
        self.tilt += (dy * 0.6 - self.tilt) * 0.1
        self.trail.append((self.x, self.y))
        # It talks for 3.2 s, and only where the words lie beside the box.
        left = ((2 * w + h) / (2 * (w + h)) - self.t) / 0.003
        if self.say and self.n >= self.end:
            self.say = ""
            self.next = self.n + random.randint(100, 180)
        if not self.say and self.n >= self.next and left > 64:
            self.say = random.choice(
                [p for p in _BEE_PHRASES if p != self.last])
            self.last = self.say
            self.begun, self.end = self.n, self.n + 64

    def loudness(self) -> float:
        """How clearly the words stand, in four steps."""
        return math.ceil(max(0.0, min(1.0, (self.n - self.begun + 1) / 6,
                                      (self.end - self.n) / 10)) * 4) / 4


def _even(v) -> int:
    return int(math.floor(v / 2 + 0.5)) * 2


class _PixelHud:
    """The overlay as the pages draw it. It measures in units of the pages,
    one to a pixel of the screen (more on a scaled display, in whole art
    pixels), and repaints only what has changed since the frame before."""

    AT, WIDE, PAD = 44, 360, 14

    def __init__(self):
        self.flight = _Flight()
        self.scale = 1.0            # pixels of the screen to a unit
        self._box = self._note = None
        self._box_key = self._note_key = None
        self._was = []
        self._log, self._slide = (), 0
        self._start = None

    def unit(self, ov) -> float:
        """Logical pixels of Qt to a unit."""
        dpr = ov.devicePixelRatioF() or 1.0
        self.scale = max(1.0, math.floor(dpr * 2 + 0.25) / 2)
        return self.scale / dpr

    def tick(self, ov) -> QRegion:
        """One frame on; what has to be painted for it."""
        u = self.unit(ov)
        if ov._show_hud and ov._pending is None:
            lines = tuple(ov._actions)
            if lines != self._log:
                # A new line comes up from below in three steps.
                self._slide = 10 if self._log and lines else 0
                self._log = lines
            elif self._slide:
                self._slide = 4 if self._slide > 4 else 0
            self._draw_box(ov)
            self.flight.step(self.AT, self.WIDE, self._box_height())
        now = [(rect, key) for rect, key, _draw in self._scene(ov, u)]
        region = QRegion()
        for rect, key in self._was:
            if (rect, key) not in now:
                region += rect
        for rect, key in now:
            if (rect, key) not in self._was:
                region += rect
        self._was = now
        out = QRegion()
        for r in region:
            out += QRect(int(r.x() * u) - 1, int(r.y() * u) - 1,
                         int(r.width() * u) + 3, int(r.height() * u) + 3)
        return out

    def paint(self, ov, painter: QPainter, area: QRect):
        u = self.unit(ov)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.scale(u, u)
        area = QRect(int(area.x() / u) - 1, int(area.y() / u) - 1,
                     int(area.width() / u) + 3, int(area.height() / u) + 3)
        for rect, _key, draw in self._scene(ov, u):
            if rect.intersects(area):
                draw(painter)
        painter.restore()

    def _scene(self, ov, u) -> list:
        """Everything on the screen from back to front: where it is, what it
        depends on, how it is painted."""
        w, h = ov.width() / u, ov.height() / u
        lk = px.look()
        if ov._pending is not None:
            return self._start_sheet(ov, lk, w, h)
        out = []
        if ov._show_vision:
            out += self._seen(ov, lk, w, h)
        if ov._show_path:
            out += self._way(ov, lk, w, h)
        if ov._show_hud:
            at, box = self.AT, self._draw_box(ov)
            out.append((QRect(at, at, self.WIDE, self._box_height()),
                        ("box", box.cacheKey()),
                        lambda p: p.drawImage(at, at, box)))
            out.append(self._keys_note(ov, lk, w, h))
            out += self._bee(lk)
        return out

    # --- the box
    def _box_height(self) -> int:
        return round(self._box.height() / self._box.devicePixelRatio())

    def _draw_box(self, ov) -> QImage:
        lk, tale = px.look(), ov._tale
        target = ("%d, %d" % (int(ov._target[0]), int(ov._target[1]))
                  if ov._target else "-")
        rows = [("Phase", tr(tale.phase))] + tale.more() + [
            ("Target", target),
            ("Path tracer", tr("On" if ov._show_path else "Off")),
            ("Run time", "-" if ov._run_start is None
             else ov._fmt_elapsed(time.time() - ov._run_start))]
        need = _number(tale.schema.get("need") or 0)
        art = px.pack_key(tale.pack) if tale.kind == "md" else None
        parts = (ov._panel_alpha(), tr(tale.run_text(ov._run)),
                 tuple(tale.honey()), art,
                 tuple((tr(text), tone) for text, tone in tale.heads()), need,
                 tuple((tr(label), value) for label, value in rows),
                 tuple(ov._actions), self._slide)
        key = (lk.key, self.scale, parts)
        if key != self._box_key:
            self._box_key = key
            self._box = self._paint_box(lk, *parts)
        return self._box

    def _paint_box(self, lk, alpha, run, cells, art, heads, need, rows, log,
                   slide) -> QImage:
        pad, inner = self.PAD, self.WIDE - 2 * self.PAD
        plain, bold = lk.font(20), lk.font(20, True)
        left = 78 + 14 if art is not None else 0
        room = inner - left
        # Where everything lies, from the top.
        y = 10 + 34
        cells_y = y + 4
        now_y = cells_y + 72 + 8 if cells else y + 6
        lines = []
        for text, tone in heads:
            lines += [(line, tone) for line in
                      px.wrap(text, bold, room, even=True)[:2]]
        high = 24 * (len(lines) + len(rows))
        log_y = now_y + max(high, 144 if art is not None else 0) + 10
        total = log_y + 24 + 120 + 12

        s = self.scale
        img = QImage(round(self.WIDE * s), round(total * s),
                     QImage.Format.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(s)
        img.fill(lk.colour("k", alpha))
        p = QPainter(img)
        big, w, m = lk.font(30, True), lk.colour("w"), lk.colour("m")
        brand = seasonal.brand_name()
        end = px.draw_text(p, pad, 10, brand, big, w, 32,
                           px.season_marks(brand, lk))
        if run:
            at = self.WIDE - pad - round(px.width(big, run))
            if at >= end + 12:
                px.draw_text(p, at, 10, run, big, w, 32)
            else:
                px.draw_text(p, self.WIDE - pad - round(px.width(bold, run)),
                             10, run, bold, w, 32)
        for i, level in enumerate(cells):
            p.drawImage(pad + 66 * i, cells_y, px.honey(level, 32, dpr=s))
        if art is not None:
            card = px.pack_art(art, 78, 144, s) if art else QImage()
            if card.isNull():
                px.rim(p, pad, now_y, 78, 144, lk.colour("e"))
            else:
                cw, ch = (card.width() / card.devicePixelRatio(),
                          card.height() / card.devicePixelRatio())
                p.drawImage(QPointF(pad + round((78 - cw) / 2),
                                    now_y + round((144 - ch) / 2)), card)
        x, y = pad + left, now_y
        for i, (line, tone) in enumerate(lines):
            end = px.draw_text(p, x, y, line, bold, lk.colour(tone))
            if need and i == len(lines) - 1:
                # What the next fight asks for, beside what the team has.
                for word in ("recommended", "rec."):
                    text = "%s %s" % (tr(word), "{:,}".format(need))
                    if end + 10 + px.width(plain, text) <= self.WIDE - pad:
                        px.draw_text(p, end + 10, y, text, plain, m)
                        break
            y += 24
        value_x = x + 14 + round(max(px.width(plain, k) for k, _v in rows))
        for label, value in rows:
            px.draw_text(p, x, y, label, plain, m)
            px.draw_text(p, value_x, y, px.elide(
                value, plain, self.WIDE - pad - value_x), plain, w)
            y += 24
        px.draw_text(p, pad, log_y, tr("Recent"), plain, m)
        p.setClipRect(QRect(pad, log_y + 24, inner, 120))
        for i, line in enumerate(log):
            px.draw_text(p, pad, log_y + 24 + 24 * i + slide,
                         px.elide(line, plain, inner), plain,
                         w if i == len(log) - 1 else m)
        p.end()
        return img

    # --- the keys at the bottom
    def _keys_note(self, ov, lk, w, h) -> tuple:
        pause, stop = ov._keys
        key = (lk.key, self.scale, ov._panel_alpha(), pause, stop)
        if key != self._note_key:
            self._note_key = key
            font, s = lk.font(20), self.scale
            hold, end = tr("Pause"), tr("Stop")
            wide = (12 + px.key_width(lk, pause) + 8
                    + round(px.width(font, hold + " ")) + 16
                    + px.key_width(lk, stop) + 8
                    + round(px.width(font, end)) + 12)
            img = QImage(round(wide * s), round(40 * s),
                         QImage.Format.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(s)
            img.fill(lk.colour("k", ov._panel_alpha()))
            p = QPainter(img)
            x = 12 + px.draw_key(p, lk, 12, 6, pause) + 8
            px.draw_text(p, x, 7, hold, font, lk.colour("w"))
            x += round(px.width(font, hold + " ")) + 16
            x += px.draw_key(p, lk, x, 6, stop) + 8
            px.draw_text(p, x, 7, end, font, lk.colour("w"))
            p.end()
            self._note = img
        note, s = self._note, self.scale
        rect = QRect(int(w) - 16 - round(note.width() / s),
                     int(h) - 16 - round(note.height() / s),
                     round(note.width() / s), round(note.height() / s))
        return rect, ("note", note.cacheKey()), lambda p: p.drawImage(
            rect.topLeft(), note)

    # --- the bee, its trail and its words
    def _bee(self, lk) -> list:
        fly, out = self.flight, []
        x, y, n = _even(fly.x), _even(fly.y), len(fly.trail)
        dots, around = [], QRect()
        for i in range(8):
            j = n - 18 + i * 2
            if j < 0:
                continue
            size = 4 if i > 3 else 2
            box = QRect(_even(fly.trail[j][0]) - size // 2,
                        _even(fly.trail[j][1]) - size // 2, size, size)
            dots.append((box, lk.colour("y", round(255 * (i + 2) / 12))))
            around = around.united(box)
        if dots:
            out.append((around, ("trail", x, y), lambda p: [
                p.fillRect(box, colour) for box, colour in dots]))
        sheet = "flyx" if lk.season == seasonal.JOLLYBEE else "fly"
        column = 3 + max(-3, min(3, int(math.floor(fly.tilt / 0.2 + 0.5))))
        row = 0 if math.sin(fly.ph) > 0 else 1
        cell = px.blown_up(sheet, 2, (column * 40, row * 40, 40, 40),
                           self.scale)
        # It turns round by growing narrow and wide again.
        wide = max(8, 2 * _even(40 * abs(fly.face)))
        flip = fly.face < 0

        def bee(p):
            p.save()
            p.translate(x, y)
            if flip:
                p.scale(-1, 1)
            p.drawImage(QRectF(-wide / 2, -40, wide, 80), cell)
            p.restore()

        out.append((QRect(x - 40, y - 40, 80, 80),
                    ("bee", sheet, column, row, wide, flip), bee))
        if fly.say:
            out.append(self._words(lk, x + (50 if lk.season else 42), y - 14,
                                   tr(fly.say), fly.loudness()))
        return out

    @staticmethod
    def _words(lk, x, y, text, loud) -> tuple:
        font = lk.font(20)
        w, a = round(px.width(font, text)) + 20, round(255 * loud)
        ink, paper = lk.colour(px.GROUND, a), lk.colour(px.TEXT, a)

        def draw(p):
            px.edge(p, x, y, w, 28, ink)
            p.fillRect(x, y, w, 28, paper)
            p.setOpacity(loud)
            p.drawImage(x - 14, y + 8, px.blown_up("tail"))
            p.setOpacity(1.0)
            px.draw_text(p, x + 10, y + 2, text, font, ink)

        return (QRect(x - 14, y - 4, w + 18, 36), ("say", text, loud), draw)

    # --- what the macro sees and where it goes
    def _seen(self, ov, lk, w, h) -> list:
        sx, sy, now = w / _LOGICAL_W, h / _LOGICAL_H, time.time()
        latest = {}
        for name, region, t in ov._matches:
            if region:
                latest[(str(name), region)] = t
        out, font = [], lk.font(20)
        for (name, (x, y, bw, bh)), t in latest.items():
            a = math.ceil((1 - (now - t) / _MATCH_TTL) * 4) / 4
            if a <= 0:
                continue
            box = QRect(_even(x * sx), _even(y * sy),
                        max(4, _even(bw * sx)), max(4, _even(bh * sy)))
            label = QRect(box.x(), box.y() - 26 if box.y() >= 30
                          else box.bottom() + 3,
                          round(px.width(font, name)) + 12, 24)

            def draw(p, box=box, label=label, name=name, a=round(255 * a)):
                line = lk.colour("y", a)
                p.fillRect(box, lk.colour("y", round(a * 0.15)))
                px.rim(p, box.x(), box.y(), box.width(), box.height(), line)
                p.fillRect(label, lk.colour("k", a))
                px.draw_text(p, label.x() + 6, label.y(), name, font, line)

            out.append((box.united(label), ("see", name, a), draw))
        return out

    @staticmethod
    def _way(ov, lk, w, h) -> list:
        if not ov._target:
            return []
        sx, sy = w / _LOGICAL_W, h / _LOGICAL_H
        x, y = _even(ov._target[0] * sx), _even(ov._target[1] * sy)
        around, dots = QRect(x - 20, y - 20, 42, 42), []
        pts = [(a * sx, b * sy) for a, b in ov._path or ()]
        gone, wait = 0.0, 0.0
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            far = math.hypot(bx - ax, by - ay)
            while far and wait <= far:
                t = wait / far
                dots.append(QRect(_even(ax + (bx - ax) * t) - 2,
                                  _even(ay + (by - ay) * t) - 2, 4, 4))
                around = around.united(dots[-1])
                wait += 14
            wait -= far
            gone += far

        def draw(p):
            for dot in dots:
                p.fillRect(dot, lk.colour("w"))
            p.drawImage(x - 20, y - 20, px.blown_up("aim"))

        return [(around, ("way", x, y, len(dots), round(gone)), draw)]

    # --- before the run
    def _start_sheet(self, ov, lk, w, h) -> list:
        """The summary and the countdown, for a user who has already tabbed
        in. The overlay takes no clicks, so it names the stop key."""
        from .start_overlay import StartSheet
        pend = ov._pending
        key = (id(pend["summary"]), int(w), int(h), lk.key, self.scale)
        if self._start is None or self._start[0] != key:
            self._start = (key, StartSheet(
                pend["summary"], lk, 1160,
                "The run starts when the countdown ends. Press %s to cancel."
                % pend["cancel_key"], dpr=self.scale))
        sheet = self._start[1]
        x = _even((int(w) - sheet.width) / 2)
        y = _even((int(h) - sheet.height) / 2)
        seconds = max(0, int(pend["remaining"]))
        # On a small game all of it gets smaller, nothing is left out.
        share = min(1, (w - 40) / sheet.width, (h - 24) / sheet.height)
        dim = not ov._preview

        def draw(p):
            if dim:
                p.fillRect(QRect(0, 0, int(w) + 1, int(h) + 1),
                           QColor(0, 0, 0, 97))
            if share == 1:
                sheet.paint(p, x, y, seconds)
                return
            img = sheet.shrunk(share, seconds)
            size = img.deviceIndependentSize()
            p.drawImage(QPointF(round((w - size.width()) / 2),
                                round((h - size.height()) / 2)), img)

        return [(QRect(0, 0, int(w) + 1, int(h) + 1), ("start", key, seconds),
                 draw)]


class RunOverlay(QWidget):

    def __init__(self, owner_hwnd_getter=None, preview: bool = False):
        super().__init__(None)
        self._owner_hwnd = owner_hwnd_getter or (lambda: 0)
        # Preview: an ordinary window with a backdrop, so the HUD can be looked
        # at without starting a run and without a game to pin to.
        self._preview = bool(preview)

        if preview:
            self.setWindowTitle("WorkerBee overlay preview")
            self.resize(900, 560)
        else:
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
                | Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._show_hud = True
        self._show_vision = False
        self._show_path = False
        self._run_active = False
        # A start that is counting down: {summary, remaining,
        # cancel_key}. Drawn over the game so the summary and the time
        # left follow the user when they tab into it.
        self._pending = None
        self._capture_excluded = False

        # Capture self-test: SetWindowDisplayAffinity should hide us from
        # the bot's grab, but raw GDI BitBlt doesn't honor it on every
        # Windows build. After first show we paint a magenta sentinel and
        # grab via the bot's capture path - if it shows up, hide.
        # None = not tested; False = safe; True = visible -> stay hidden.
        self._capturable = None
        self._probe_scheduled = False
        self._probe_active = False

        self._phase = "Idle"
        self._floor = None
        self._pack = None
        self._actions = collections.deque(maxlen=5)
        self._run = None            # (i, total)
        self._run_start = None      # time.time() when the current run began
        self._target = None         # (x, y) logical
        self._path = []             # [(x, y)] logical
        self._matches = []          # [(name, (x, y, w, h), t)]
        self._dirty = True
        self._hud = _PixelHud()
        self._tale = _Tale()
        self._told, self._told_at = None, 0.0   # the start last announced
        self._keys = ("F9", "F2")               # pause and stop

        self._panel_rect = QRectF(16, 16, 330, 120)
        self._bee_t = 0.0
        self._bee_phase = 0.0
        self._bee_speech = None
        self._bee_speech_start = 0.0
        self._bee_speech_until = 0.0
        self._bee_next_speech = time.time() + 3.0
        self._bee_trail = collections.deque(maxlen=18)
        self._bee_face = 1.0          # smoothed facing (-1 left .. +1 right)
        self._bee_face_target = 1.0
        self._bee_tilt = 0.0          # smoothed vertical lean, radians

        self._alpha_cache = 218
        self._refresh_alpha()
        self._alpha_timer = QTimer(self)
        self._alpha_timer.setInterval(1500)
        self._alpha_timer.timeout.connect(self._refresh_alpha)
        self._alpha_timer.start()

        self._geo_timer = QTimer(self)
        self._geo_timer.setInterval(150)
        self._geo_timer.timeout.connect(self._track)
        self._geo_timer.start()

        self._paint_timer = QTimer(self)
        self._paint_timer.setInterval(50)   # 20fps; repaints only when needed
        self._paint_timer.timeout.connect(self._tick)
        self._paint_timer.start()

    def _panel_alpha(self) -> int:
        """Panel opacity, 0-255, from Settings. Cached: paint runs at 20fps and
        this would otherwise be a file read per frame. Refreshed on a slow
        timer so moving the slider still reaches the live overlay."""
        return self._alpha_cache

    # Fade profile for the panel: full strength behind the wordmark, thinning
    # toward the last row. Stepped rather than smoothly interpolated, so it
    # reads as pixel art like everything else on the HUD, and the steps land
    # on the row grid so each readout line sits on one flat tint.
    _FADE_FLOOR = 0.34      # bottom edge keeps this much of the set opacity
    _FADE_CURVE = 1.5       # >1 holds the top strong, then drops away

    def _fade(self, rect, top_alpha: float, hex_str: str = "#0e1013",
              head_h: float = 0.0, pitch: float = 0.0):
        """Top-to-bottom banded fade of one colour across rect.

        head_h is a first band held at full strength (the wordmark row);
        pitch is the height of each band after it. With pitch 0 the whole
        rect is one band, i.e. the old flat fill."""
        grad = QLinearGradient(rect.left(), rect.top(),
                               rect.left(), rect.bottom())
        h = max(1.0, rect.height())
        edges = [0.0]
        if pitch > 0.0:
            y = head_h
            while y < h - 0.5:
                edges.append(min(y / h, 1.0))
                y += pitch
        edges.append(1.0)

        n = max(1, len(edges) - 1)
        for i in range(n):
            t = 0.0 if n == 1 else i / (n - 1.0)
            k = 1.0 - (1.0 - self._FADE_FLOOR) * (t ** self._FADE_CURVE)
            col = _c(hex_str, int(round(top_alpha * k)))
            # Two stops per band so the step is hard, not interpolated.
            grad.setColorAt(edges[i], col)
            grad.setColorAt(max(edges[i], edges[i + 1] - 0.0001), col)
        return grad

    def _refresh_alpha(self):
        try:
            from .settings import load_settings
            saved = load_settings()
            app = saved.get("app_settings") or {}
            pct = app.get("overlay_opacity", 85)
            value = max(20, min(255, int(round(float(pct) * 2.55))))
            if _new_look():
                # The theme, its font and the keys, for the same reason.
                px.look(saved=saved)
                keys = app.get("shortcuts") or {}
                self._keys = (str(keys.get("pause") or "F9"),
                              str(keys.get("stop") or "F2"))
        except Exception:
            value = 218
        if value != self._alpha_cache:
            self._alpha_cache = value
            self._dirty = True

    def load_demo(self):
        """Plausible sample state, so the preview shows a populated HUD."""
        self._phase = "Floor 3"
        self._floor = "3"
        self._pack = "Hatred and Despair"
        self._run = (2, 5)
        self._run_start = time.time() - 754
        self._target = (1284, 622)
        self._actions.clear()
        for text in ("Picked pack: Hatred and Despair",
                     "Skill 2 -> Skill 3 (Ryoshu)",
                     "Won clash 4/4", "Claimed floor bonus",
                     "Entering Floor 3"):
            self._actions.append(text)
        self._show_hud = True
        self._tale = _Tale({"title": "Mirror Dungeon"})
        self._tale.event({"kind": "floor", "floor": 3,
                          "pack": "HatredandDespair"})
        self._tale.phase = "Fighting"
        self._dirty = True

    # --- external API ----------------------------------------------
    def set_toggles(self, hud: bool, vision: bool, path: bool):
        self._show_hud = bool(hud)
        self._show_vision = bool(vision)
        self._show_path = bool(path)
        self._dirty = True

    def set_pending(self, summary, seconds, cancel_key="F2"):
        """A start is counting down: show what will run and the time left.
        `summary` is the dict run_summary.md_start / lux_start builds."""
        self._pending = {"summary": dict(summary or {}),
                         "remaining": int(seconds),
                         "cancel_key": str(cancel_key or "F2")}
        self._dirty = True
        self._track()
        self.update()

    def set_pending_remaining(self, seconds: int):
        if self._pending is not None:
            self._pending["remaining"] = int(seconds)
            self._dirty = True
            self.update()

    def clear_pending(self):
        if self._pending is not None:
            self._told = self._pending["summary"]
            self._told_at = time.time()
            self._pending = None
            self._dirty = True
            self._track()
            self.update()

    def set_run_active(self, active: bool):
        self._run_active = bool(active)
        # What was announced just now is what starts now.
        fresh = active and time.time() - self._told_at < 5
        self._tale = _Tale(self._told if fresh else None)
        if active:
            self._run_start = time.time()
        else:
            self._matches.clear()
            self._path = []
            self._target = None
            self._bee_trail.clear()
            self._floor = None
            self._pack = None
            self._run_start = None
        self._dirty = True

    def on_event(self, ev: dict):
        """Telemetry events queued from the bot thread."""
        kind = ev.get("kind")
        self._tale.event(ev)
        if kind == "phase":
            self._phase = ev.get("name", "")
        elif kind == "action":
            text = ev.get("text", "")
            if text:
                self._actions.append(text)
                self._derive_from_action(text)
        elif kind == "run":
            new_run = (ev.get("i", 0), ev.get("total", 0))
            if self._run is None or new_run[0] != self._run[0]:
                self._run_start = time.time()
                self._tale.next_run()
            self._run = new_run
        elif kind == "match":
            self._matches.append(
                (ev.get("name", ""), ev.get("region"), time.time()))
            if len(self._matches) > 40:
                self._matches = self._matches[-40:]
        elif kind == "target":
            x, y = ev.get("x"), ev.get("y")
            self._target = (x, y) if x is not None and y is not None else None
            self._path = ev.get("path", []) or []
        elif kind == "schema":
            # The old look has a floor and a phase for it.
            self._phase = str(ev.get("doing") or self._phase)
            self._floor = str(ev.get("s") or self._floor or "-")
            if ev.get("sec") is not None:       # one taken over is older
                self._run_start = time.time() - float(ev["sec"])
        elif kind == "reset":
            self._tale.clear()
            self._phase = "Idle"
            self._floor = None
            self._pack = None
            self._actions.clear()
            self._run = None
            self._run_start = None
            self._target = None
            self._path = []
            self._matches.clear()
        self._dirty = True

    def _derive_from_action(self, text: str):
        """Extract phase/floor/pack from the bot's log lines."""
        low = text.lower()
        m = re.search(r"floor\s+(\d+)", low)
        if m:
            self._floor = m.group(1)
            self._phase = f"Floor {m.group(1)}"
        if "pack:" in low:
            self._pack = text.split(":", 1)[1].strip()
            self._phase = "Picking pack"
        elif "boss fight" in low:
            self._phase = "Boss fight"
        elif "entering" in low and "fight" in low:
            self._phase = "Fighting"
        elif "battle is over" in low:
            self._phase = "Battle won"
        elif "entering event" in low:
            self._phase = "Event"
        elif "entering shop" in low:
            self._phase = "Shop"
        elif "run completed" in low:
            self._phase = "Run complete"
        elif "run failed" in low:
            self._phase = "Run failed"
        elif "run forfeited" in low:
            self._phase = "Run forfeited"

    # --- geometry + visibility -------------------------------------
    def _track(self):
        if self._preview:
            return        # no game window to pin to
        pending = self._pending is not None
        if pending:
            # No run has started, so p.WINDOW is unset or stale: read the
            # game window live, and only cover it while it has focus.
            win = self._live_game_rect() if self._game_focused() else None
            wants = win is not None
        else:
            win = self._game_rect()
            wants = (
                self._run_active
                and (self._show_hud or self._show_vision or self._show_path)
                and win is not None
                and not self._workerbee_focused()
                and not self._game_behind()
                # Self-test found the bot can see us: stay hidden.
                and self._capturable is not True
            )
        if not wants:
            if self.isVisible():
                self.hide()
            return
        # p.WINDOW is physical px; divide by DPR for scaled displays.
        dpr = self._dpr()
        x, y = round(win[0] / dpr), round(win[1] / dpr)
        w, h = round(win[2] / dpr), round(win[3] / dpr)
        if (self.x(), self.y(), self.width(), self.height()) != (x, y, w, h):
            self.setGeometry(x, y, w, h)
        if not self.isVisible():
            self.show()
        # First time up over the game: schedule the capture self-test
        # (needs the window shown + composited first).
        # Not while a start is pending: the probe flashes a sentinel block.
        if (self._capturable is None and not self._probe_scheduled
                and not pending):
            self._probe_scheduled = True
            QTimer.singleShot(300, self._run_capture_probe)

    @staticmethod
    def _dpr() -> float:
        try:
            scr = QGuiApplication.primaryScreen()
            d = scr.devicePixelRatio() if scr is not None else 1.0
            return d if d and d > 0 else 1.0
        except Exception:
            return 1.0

    def showEvent(self, event):
        super().showEvent(event)
        # Exclude from capture so the bot's grab doesn't see our drawings.
        if not self._capture_excluded:
            self._capture_excluded = self._exclude_from_capture()

    def _exclude_from_capture(self) -> bool:
        try:
            import ctypes as _ct
            hwnd = int(self.winId())
            # WDA_EXCLUDEFROMCAPTURE (Win10 2004+): honored by DWM-based
            # capture but NOT reliably by raw GDI BitBlt - the self-test
            # guards against that.
            ok = _ct.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11)
            if not ok:
                # WDA_MONITOR fallback for very old builds.
                _ct.windll.user32.SetWindowDisplayAffinity(hwnd, 0x01)
            return True
        except Exception:
            return False

    # --- capture self-test -----------------------------------------
    def _probe_rect(self):
        """Sentinel rect overlapping the HUD and the bot's gate templates.
        Short (150px) so the calibration flash is unobtrusive."""
        from PySide6.QtCore import QRect
        w = min(360, self.width())
        h = min(150, self.height())
        return QRect(0, 0, max(1, w), max(1, h))

    def _run_capture_probe(self):
        # Paint the sentinel, then grab after DWM composites it.
        if self._capturable is not None or not self.isVisible():
            return
        self._probe_active = True
        self.repaint()
        QTimer.singleShot(140, self._finish_capture_probe)

    def _finish_capture_probe(self):
        try:
            seen = self._sentinel_in_bot_capture()
        except Exception as exc:
            # Fail safe: assume the bot can see us.
            logging.warning(
                "RunOverlay: capture self-test errored (%s); hiding overlay "
                "to be safe.", exc)
            seen = True
        self._probe_active = False
        self._capturable = bool(seen)
        if self._capturable:
            logging.warning(
                "RunOverlay: the bot's screen capture CAN see this overlay "
                "(SetWindowDisplayAffinity not honored here) - hiding the "
                "overlay so it cannot occlude template matching.")
            self.hide()
        else:
            logging.info(
                "RunOverlay: capture self-test passed - overlay is excluded "
                "from the bot's capture.")
            self.update()

    def _sentinel_in_bot_capture(self) -> bool:
        """True if the magenta sentinel shows up in the bot's grab."""
        import numpy as np
        from wbcore.utils.os_windows_backend import screenshot as bot_grab

        dpr = self._dpr()
        r = self._probe_rect()
        x = int(round((self.x() + r.x()) * dpr))
        y = int(round((self.y() + r.y()) * dpr))
        w = int(round(r.width() * dpr))
        h = int(round(r.height() * dpr))
        if w <= 0 or h <= 0:
            return False

        arr = bot_grab(region=(x, y, w, h))   # H x W x 3, BGR
        if arr is None or getattr(arr, "size", 0) == 0:
            return False
        b = arr[:, :, 0].astype(np.int16)
        g = arr[:, :, 1].astype(np.int16)
        red = arr[:, :, 2].astype(np.int16)
        # Near-magenta never occurs in the game's reds/golds/browns.
        magenta = (red > 180) & (b > 180) & (g < 90)
        return float(magenta.mean()) > 0.25

    @staticmethod
    def _game_rect():
        try:
            import wbcore.utils.params as p
            from wbcore.utils import background
            win = background.place() or p.WINDOW
        except Exception:
            return None
        if not win or len(win) != 4:
            return None
        x, y, w, h = (int(win[0]), int(win[1]), int(win[2]), int(win[3]))
        if w <= 1 or h <= 1:
            return None
        return x, y, w, h

    @staticmethod
    def _game_behind() -> bool:
        """Played in the background, with another window in front. A run that
        has yet to find its window counts as well."""
        try:
            from wbcore.utils import background, params as p
            return p.BACKGROUND and not background.in_front()
        except Exception:
            return False

    @staticmethod
    def _game():
        """(window, screen) of the game, both 0 without one."""
        try:
            from wbcore.utils import game_window
            return game_window.find()[1:]
        except Exception:
            return 0, 0

    def _game_focused(self) -> bool:
        try:
            hwnd = self._game()[0]
            return bool(hwnd) and int(
                ctypes.windll.user32.GetForegroundWindow()) == hwnd
        except Exception:
            return False

    def _live_game_rect(self):
        """The game's picture in physical px, read from the window
        itself. Unlike _game_rect this needs no run to have set p.WINDOW."""
        try:
            user32 = ctypes.windll.user32
            hwnd, screen = self._game()
            if not hwnd or user32.IsIconic(hwnd):
                return None
            rect = ctypes.wintypes.RECT()
            user32.GetClientRect(screen, ctypes.byref(rect))
            pt = ctypes.wintypes.POINT(0, 0)
            user32.ClientToScreen(screen, ctypes.byref(pt))
            w, h = rect.right - rect.left, rect.bottom - rect.top
            if w <= 1 or h <= 1:
                return None
            return int(pt.x), int(pt.y), int(w), int(h)
        except Exception:
            return None

    def _workerbee_focused(self) -> bool:
        try:
            fg = ctypes.windll.user32.GetForegroundWindow()
            return int(fg) == int(self._owner_hwnd() or 0)
        except Exception:
            return False

    def _tick(self):
        if not self.isVisible():
            return
        if self._matches:
            now = time.time()
            kept = [m for m in self._matches if now - m[2] <= _MATCH_TTL]
            if len(kept) != len(self._matches):
                self._matches = kept
                self._dirty = True
        if _new_look():
            self._dirty = False
            changed = self._hud.tick(self)
            if not changed.isEmpty():
                self.update(changed)
            return
        if self._show_hud:
            self._step_bee()
        # Repaint when transient content or the bee is animating.
        if (self._dirty or self._matches or self._path or self._target
                or self._show_hud):
            self._dirty = False
            self.update()

    # --- painting --------------------------------------------------
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._probe_active:
            # Calibration frame for the capture self-test.
            painter.fillRect(self._probe_rect(), QColor(255, 0, 255, 255))
            return
        w, h = self.width(), self.height()
        if self._preview:
            # Stand-in for the game behind the HUD, so the panel's translucency
            # and edge can actually be judged. It carries a bright band because
            # a flat dark backdrop is within a few values of the panel's own
            # fill, which hides exactly what this is here to show.
            back = QLinearGradient(0, 0, w * 0.25, h)
            back.setColorAt(0.0, QColor("#141014"))
            back.setColorAt(0.55, QColor("#3b352c"))
            back.setColorAt(1.0, QColor("#6a5c44"))
            painter.fillRect(0, 0, w, h, back)
            for gx in range(0, w, 32):
                painter.fillRect(gx, 0, 1, h, QColor(255, 255, 255, 8))
            for gy in range(0, h, 32):
                painter.fillRect(0, gy, w, 1, QColor(255, 255, 255, 8))
        if _new_look():
            self._hud.paint(self, painter, event.rect())
            return
        sx, sy = w / _LOGICAL_W, h / _LOGICAL_H
        if self._pending is not None:
            # Nothing is running yet: the summary stands alone.
            self._paint_pending(painter)
            return
        if self._show_vision:
            self._paint_matches(painter, sx, sy)
        if self._show_path:
            self._paint_path(painter, sx, sy)
        if self._show_hud:
            self._paint_hud(painter)
            self._paint_bee(painter)

    def _pending_rows(self, painter, sections, x, y, width) -> float:
        """Lay the summary out in two columns and return its height. With
        painter None it only measures, so the panel can be sized first."""
        from .voxel import draw_pixel_text
        gap, label_w = 30.0, 132.0
        col_w = (width - gap) / 2.0
        font = QFont(_SANS, 10)
        fm = QFontMetricsF(font)
        wrap = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                   | Qt.AlignmentFlag.AlignTop)
        def section(paint, cx, cy, caption, rows) -> float:
            if paint is not None:
                draw_pixel_text(paint, cx, cy, str(caption).upper(), 2,
                                Colors.TEXT_TERTIARY)
            used = 14.0 + 7.0
            for label, value in rows:
                value = str(value)
                need = fm.boundingRect(
                    QRectF(0, 0, col_w - label_w, 2000), wrap, value)
                rh = max(fm.height(), need.height())
                if paint is not None:
                    paint.setFont(font)
                    paint.setPen(QColor(Colors.TEXT_SECONDARY))
                    paint.drawText(QRectF(cx, cy + used, label_w, rh),
                                   wrap, str(label))
                    paint.setPen(QColor(Colors.TEXT_PRIMARY))
                    paint.drawText(
                        QRectF(cx + label_w, cy + used, col_w - label_w, rh),
                        wrap, value)
                used += rh + 3.0
            return used

        # Sections pair up across the two columns, and each pair starts on
        # the same line however tall the one beside it is.
        per_col = max(1, (len(sections) + 1) // 2)
        total = 0.0
        for r in range(per_col):
            pair = [sections[i] for i in (r, r + per_col) if i < len(sections)]
            if r:
                total += 16.0
            tall = max(section(None, 0, 0, cap, rows) for cap, rows in pair)
            if painter is not None:
                for c, (cap, rows) in enumerate(pair):
                    section(painter, x + c * (col_w + gap), y + total,
                            cap, rows)
            total += tall
        return total

    def _pending_gifts(self, painter, groups, x, y, width) -> float:
        """The gift art row: named tiles for the gifts searched for, bare
        thumbnails for market targets. Returns its height; with painter None
        it only measures."""
        from .voxel import draw_pixel_text
        from .start_overlay import (GIFT_THUMB, GIFT_TILE, GIFT_TILE_W,
                                    gift_image)
        gap = 30.0
        col_w = (width - gap) / 2.0
        font = QFont(_SANS, 9)
        fm = QFontMetricsF(font)
        centre = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignHCenter
                     | Qt.AlignmentFlag.AlignTop)
        tallest = 0.0
        for c, group in enumerate(groups[:2]):
            cx = x + c * (col_w + gap)
            if painter is not None:
                draw_pixel_text(painter, cx, y, str(group.get("caption", "")),
                                2, Colors.TEXT_TERTIARY)
                painter.setFont(font)
            top = y + 14.0 + 7.0
            names = list(group.get("names") or [])
            named = bool(group.get("named"))
            if not names:
                if painter is not None:
                    painter.setPen(QColor(Colors.TEXT_SECONDARY))
                    painter.drawText(QRectF(cx, top, col_w, fm.height()),
                                     int(Qt.AlignmentFlag.AlignLeft), "None")
                tallest = max(tallest, 21.0 + fm.height())
                continue

            size = GIFT_TILE if named else GIFT_THUMB
            step = (GIFT_TILE_W + 8) if named else (GIFT_THUMB + 6)
            limit = 3 if named else 8
            text_h = 0.0
            for i, name in enumerate(names[:limit]):
                tx = cx + i * step
                ax = tx + ((GIFT_TILE_W - size) / 2.0 if named else 0.0)
                if painter is not None:
                    art = gift_image(name, size)
                    if art is not None:
                        painter.drawImage(
                            int(ax + (size - art.width()) / 2),
                            int(top + (size - art.height()) / 2), art)
                    else:
                        painter.setPen(QPen(QColor(Colors.BORDER_STRONG), 1))
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                        painter.drawRect(QRectF(ax + 0.5, top + 0.5,
                                                size - 1, size - 1))
                if named:
                    box = QRectF(tx, top + size + 4, GIFT_TILE_W, 2000)
                    need = fm.boundingRect(box, centre, name).height()
                    text_h = max(text_h, need)
                    if painter is not None:
                        painter.setPen(QColor(Colors.TEXT_PRIMARY))
                        painter.drawText(
                            QRectF(tx, top + size + 4, GIFT_TILE_W, need),
                            centre, name)
            if len(names) > limit and painter is not None:
                painter.setPen(QColor(Colors.TEXT_SECONDARY))
                painter.drawText(
                    QRectF(cx + limit * step, top, 60, size),
                    int(Qt.AlignmentFlag.AlignLeft
                        | Qt.AlignmentFlag.AlignVCenter),
                    "+%d" % (len(names) - limit))
            tallest = max(tallest,
                          21.0 + size + ((4 + text_h) if named else 0.0))
        return tallest

    def _paint_pending(self, painter: QPainter):
        """The start overlay, over the game: the same summary and countdown
        the WorkerBee window shows, for a user who has already tabbed in.
        It cannot take clicks (the overlay is input-transparent), so the
        way out it names is the stop hotkey."""
        from . import seasonal
        from .voxel import draw_pixel_text, pixel_text_width
        from .start_overlay import pixel_safe
        pend = self._pending
        summary = pend["summary"]
        title = pixel_safe(summary.get("title", "")).upper()
        sub = pixel_safe(summary.get("subtitle") or "").upper()
        gifts = list(summary.get("gifts") or [])[:2]
        sections = list(summary.get("sections") or [])
        w, h = self.width(), self.height()
        if not self._preview:
            painter.fillRect(0, 0, w, h, QColor(0, 0, 0, 96))

        pad = 24.0
        count = str(max(0, int(pend["remaining"])))
        count_px = 5
        count_w = pixel_text_width("00", count_px)
        sub_h, hint_h = 21.0, 20.0

        def measure(width):
            inner = width - 2 * pad
            # The kind of run is the largest text on the panel: the countdown
            # is a size down, and the title only shrinks if it would not fit.
            title_px = next((px for px in (6, 5, 4)
                             if pixel_text_width(title, px)
                             <= inner - count_w - 24), 4)
            head_h = 14 + 10 + 7.0 * title_px + ((10 + sub_h) if sub else 0)
            gifts_h = (self._pending_gifts(None, gifts, 0, 0, inner)
                       if gifts else 0.0)
            body_h = self._pending_rows(None, sections, 0, 0, inner)
            ph = (pad + head_h + 12 + hint_h
                  + ((14 + gifts_h) if gifts else 0) + 16 + body_h + pad)
            return ph, inner, title_px, head_h, gifts_h

        # Wide enough that values rarely wrap, never wider than the game. A
        # panel too tall for the game's window is widened until it fits.
        pw = float(min(max(780, w * 0.46), 900, w - 40))
        size = measure(pw)
        for wider in range(int(pw) + 60, w - 39, 60):
            if size[0] <= h - 16:
                break
            trial = measure(float(wider))
            if trial[0] < size[0]:
                pw, size = float(wider), trial
        ph, inner, title_px, head_h, gifts_h = size
        title_h = 7.0 * title_px
        # Still too tall: the end is cut off, never the countdown.
        px, py = round((w - pw) / 2.0), max(0, round((h - ph) / 2.0))

        painter.setPen(QPen(_c(Colors.ACCENT, 170), 1))
        painter.setBrush(_c("#0e1013", 240))
        painter.drawRect(QRectF(px + 0.5, py + 0.5, pw - 1, ph - 1))

        x, y = px + pad, py + pad
        draw_pixel_text(painter, x, y, "STARTING IN", 2, Colors.TEXT_SECONDARY)
        draw_pixel_text(painter, x, y + 14 + 10, title, title_px,
                        Colors.TEXT_PRIMARY, letters=seasonal.letters(title))
        if sub:
            draw_pixel_text(painter, x, y + 14 + 10 + title_h + 10, sub, 3,
                            Colors.ACCENT)
        draw_pixel_text(painter,
                        px + pw - pad - pixel_text_width(count, count_px),
                        y, count, count_px, Colors.ACCENT)

        y += head_h + 12
        painter.setFont(QFont(_SANS, 10))
        painter.setPen(QColor(Colors.TEXT_SECONDARY))
        painter.drawText(
            QRectF(x, y, inner, hint_h),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "The run starts when the countdown ends. Press %s to cancel."
            % pend["cancel_key"])
        y += hint_h
        if gifts:
            y += 14
            self._pending_gifts(painter, gifts, x, y, inner)
            y += gifts_h
        self._pending_rows(painter, sections, x, y + 16, inner)

    def _paint_matches(self, painter: QPainter, sx: float, sy: float):
        now = time.time()
        font = QFont(_SANS, 9)
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        for name, region, t in self._matches:
            if not region:
                continue
            alpha = max(0.0, 1.0 - (now - t) / _MATCH_TTL)
            x, y, ww, hh = region
            box = QRectF(x * sx, y * sy, ww * sx, hh * sy)
            pen = QPen(_c(Colors.ACCENT, int(235 * alpha)))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.setBrush(_c(Colors.ACCENT, int(38 * alpha)))
            painter.drawRect(box)

            label = str(name)
            tw = fm.horizontalAdvance(label) + 12
            th = fm.height() + 4
            lx = box.left()
            ly = box.top() - th - 2
            if ly < 0:
                ly = box.top() + 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c("#0a0a0b", int(195 * alpha)))
            painter.drawRect(QRectF(lx, ly, tw, th))
            painter.setPen(_c(Colors.ACCENT, int(255 * alpha)))
            painter.drawText(QRectF(lx + 6, ly, tw, th),
                             Qt.AlignmentFlag.AlignVCenter
                             | Qt.AlignmentFlag.AlignLeft, label)

    def _paint_path(self, painter: QPainter, sx: float, sy: float):
        if self._path and len(self._path) >= 2:
            pen = QPen(_c(Colors.INFO, 205))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(
                QPolygonF([QPointF(px * sx, py * sy) for px, py in self._path]))
        if self._target:
            tx = self._target[0] * sx
            ty = self._target[1] * sy
            pen = QPen(_c(Colors.ERROR, 240))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            radius = 13.0
            painter.drawEllipse(QPointF(tx, ty), radius, radius)
            painter.drawLine(QPointF(tx - radius - 6, ty),
                             QPointF(tx + radius + 6, ty))
            painter.drawLine(QPointF(tx, ty - radius - 6),
                             QPointF(tx, ty + radius + 6))

    def _paint_hud(self, painter: QPainter):
        """Square panel, 1px edge, a filled header band with the wordmark in
        the 5x7 pixel face: the same shapes the app itself uses, so the HUD
        does not read as a different program sitting on the game."""
        margin = 16
        pad = 10
        pw = 330
        line_h = 20
        band_h = 22

        rows = 6  # phase, floor, pack, target, tracer, run time
        show_actions = len(self._actions) > 0
        if show_actions:
            rows += 1 + len(self._actions)
        panel_h = pad + band_h + rows * line_h + pad

        panel = QRectF(margin, margin, pw, panel_h)
        self._panel_rect = panel
        painter.setPen(Qt.PenStyle.NoPen)
        head_h = pad + band_h
        painter.setBrush(self._fade(panel, self._panel_alpha(),
                                    head_h=head_h, pitch=line_h))
        painter.drawRect(panel)

        # No header band: the wordmark sits straight on the panel, with the
        # run counter opposite it.
        from .voxel import draw_pixel_text, pixel_text_width
        head_y = panel.y() + pad
        from . import seasonal
        if seasonal.is_jollybee():
            used = draw_pixel_text(painter, panel.x() + pad, head_y,
                                   "JOLLY", 2, seasonal.CANDY,
                                   letters=seasonal.letters("JOLLY"))
            draw_pixel_text(painter, panel.x() + pad + used + 2, head_y,
                            "BEE", 2, seasonal.SNOW)
        else:
            draw_pixel_text(painter, panel.x() + pad, head_y,
                            "WORKERBEE", 2, Colors.TEXT_PRIMARY)
        if self._run:
            run_txt = f"RUN {self._run[0]}/{self._run[1]}"
            draw_pixel_text(
                painter,
                panel.right() - pad - pixel_text_width(run_txt, 2),
                head_y, run_txt, 2, Colors.ACCENT)

        # 1px edge last, so it sits over the fill.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        edge = panel.adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(self._fade(edge, 235, "#2b323a",
                                       head_h=head_h, pitch=line_h), 1))
        painter.drawRect(edge)

        x = margin + pad
        inner_w = pw - 2 * pad
        y = margin + pad + band_h

        self._hud_row(painter, x, y, inner_w, "Phase",
                      self._phase or "-", Colors.TEXT_PRIMARY)
        y += line_h
        self._hud_row(painter, x, y, inner_w, "Floor",
                      self._floor or "-", Colors.TEXT_PRIMARY, mono=True)
        y += line_h
        self._hud_row(painter, x, y, inner_w, "Pack",
                      self._pack or "-", Colors.ACCENT)
        y += line_h
        target_txt = ("-" if not self._target
                      else f"{int(self._target[0])}, {int(self._target[1])}")
        self._hud_row(painter, x, y, inner_w, "Target",
                      target_txt, Colors.TEXT_PRIMARY, mono=True)
        y += line_h
        tracer_on = self._show_path
        self._hud_row(painter, x, y, inner_w, "Path tracer",
                      "ON" if tracer_on else "OFF",
                      Colors.SUCCESS if tracer_on else Colors.TEXT_TERTIARY)
        y += line_h
        elapsed = ("-" if self._run_start is None
                   else self._fmt_elapsed(time.time() - self._run_start))
        self._hud_row(painter, x, y, inner_w, "Run time",
                      elapsed, Colors.TEXT_PRIMARY, mono=True)
        y += line_h

        if show_actions:
            draw_pixel_text(painter, x, y + 4, "RECENT", 2,
                            Colors.TEXT_TERTIARY)
            y += line_h
            painter.setFont(QFont(_SANS, 9))
            for text in self._actions:
                painter.setPen(_c(Colors.TEXT_SECONDARY, 255))
                elided = painter.fontMetrics().elidedText(
                    text, Qt.TextElideMode.ElideRight, int(inner_w))
                painter.drawText(QRectF(x, y, inner_w, line_h),
                                 Qt.AlignmentFlag.AlignVCenter
                                 | Qt.AlignmentFlag.AlignLeft, elided)
                y += line_h

    def _hud_row(self, painter, x, y, w, label, value, value_color,
                 mono=False):
        label_w = 96
        painter.setFont(QFont(_SANS, 9))
        painter.setPen(_c(Colors.TEXT_TERTIARY, 255))
        painter.drawText(QRectF(x, y, label_w, 20),
                         Qt.AlignmentFlag.AlignVCenter
                         | Qt.AlignmentFlag.AlignLeft, label)
        painter.setFont(QFont(_MONO if mono else _SANS, 10))
        painter.setPen(_c(value_color, 255))
        painter.drawText(QRectF(x + label_w, y, w - label_w, 20),
                         Qt.AlignmentFlag.AlignVCenter
                         | Qt.AlignmentFlag.AlignLeft, str(value))

    @staticmethod
    def _fmt_elapsed(secs: float) -> str:
        secs = int(max(0, secs))
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    # --- mascot bee ------------------------------------------------
    def _step_bee(self):
        self._bee_t = (self._bee_t + 0.003) % 1.0
        self._bee_phase += 0.9
        # Smoothed mirror/tilt so corner turns ease in and never flip upside down.
        _, _, dx, dy = self._bee_pos()
        if abs(dx) > 0.1:
            self._bee_face_target = 1.0 if dx > 0 else -1.0
        self._bee_face += (self._bee_face_target - self._bee_face) * 0.1
        tilt_target = max(-0.6, min(0.6, dy * 0.6))
        self._bee_tilt += (tilt_target - self._bee_tilt) * 0.1
        now = time.time()
        if self._bee_speech is not None:
            if now >= self._bee_speech_until:
                self._bee_speech = None
                self._bee_next_speech = now + random.uniform(5.0, 9.0)
        elif now >= self._bee_next_speech:
            self._bee_speech = random.choice(_BEE_PHRASES)
            self._bee_speech_start = now
            self._bee_speech_until = now + 3.2

    def _bee_orbit_rect(self) -> QRectF:
        # Orbit outside the panel, clamped so the sprite never clips edges.
        pad = 24.0
        r = self._panel_rect.adjusted(-14, -14, 14, 14)
        left = max(r.left(), pad)
        top = max(r.top(), pad)
        right = min(r.right(), self.width() - pad)
        bottom = min(r.bottom(), self.height() - pad)
        if right - left < 2:
            right = left + 2
        if bottom - top < 2:
            bottom = top + 2
        return QRectF(left, top, right - left, bottom - top)

    def _bee_pos(self):
        # Walk the orbit perimeter; returns (x, y, dx, dy).
        rect = self._bee_orbit_rect()
        x0, y0 = rect.left(), rect.top()
        w, h = rect.width(), rect.height()
        d = self._bee_t * (2 * (w + h))
        if d < w:
            return x0 + d, y0, 1.0, 0.0
        d -= w
        if d < h:
            return x0 + w, y0 + d, 0.0, 1.0
        d -= h
        if d < w:
            return x0 + w - d, y0 + h, -1.0, 0.0
        d -= w
        return x0, y0 + h - d, 0.0, -1.0

    def _paint_bee(self, painter: QPainter):
        px, py, dx, dy = self._bee_pos()
        # Buzz wobble perpendicular to travel.
        wob = math.sin(self._bee_phase * 0.5) * 3.0
        px += -dy * wob
        py += dx * wob
        # Clamp so the sprite stays inside the overlay.
        px = max(24.0, min(px, self.width() - 24.0))
        py = max(18.0, min(py, self.height() - 18.0))

        self._bee_trail.append((px, py))
        self._draw_trail(painter)

        if self._bee_speech:
            now = time.time()
            alpha = max(0.0, min(1.0,
                                 (now - self._bee_speech_start) / 0.3,
                                 (self._bee_speech_until - now) / 0.5))
            if alpha > 0.0:
                self._draw_speech(painter, px, py, self._bee_speech, alpha)
        self._draw_bee(painter, px, py)

    def _draw_trail(self, painter: QPainter):
        n = len(self._bee_trail)
        if n < 4:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        # Skip the two newest points so it starts just behind the bee.
        for i in range(0, n - 2, 2):
            tx, ty = self._bee_trail[i]
            frac = i / n
            painter.setBrush(_c(Colors.ACCENT, int(95 * frac)))
            r = 1.2 + 0.7 * frac
            painter.drawEllipse(QPointF(tx, ty), r, r)

    # Bee sprite on a block grid, drawn from a bitmap so it stays square at
    # any scale. Columns run tail -> head; "." is empty.
    _BEE_ROWS = (
        "....WW.WW....",
        "...WWWWWWW...",
        ".SBBYYBBYYHH.",
        "SSBBYYBBYYHE.",
        ".SBBYYBBYYHH.",
    )
    _BEE_PAL = {
        "Y": Colors.ACCENT,     # stripe
        "B": "#1a1608",         # stripe
        "H": "#1a1608",         # head
        "E": "#ffffff",         # eye, so the black head still reads
        "S": "#1a1608",         # stinger
        "W": "#dbe9ff",         # wing
    }
    # December: a santa hat, its tip trailing behind, and a candy cane held
    # out in front.
    _JOLLY_ROWS = (
        "........CRRR....",
        "....WW.WW.RRR...",
        "...WWWWWWWCCC...",
        ".SBBYYBBYYHH.RCR",
        "SSBBYYBBYYHE.C.C",
        ".SBBYYBBYYHH.R..",
        ".............C..",
        ".............R..",
    )
    _BEE_UNIT = 3

    def _draw_bee(self, painter: QPainter, x: float, y: float):
        painter.save()
        painter.translate(x, y)
        # scaleX through ~0 reads as the bee turning around.
        sign = 1.0 if self._bee_face >= 0 else -1.0
        painter.rotate(math.degrees(self._bee_tilt) * sign)
        sx = self._bee_face if abs(self._bee_face) > 0.14 else 0.14 * sign
        painter.scale(sx, 1.0)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)

        from . import seasonal
        jolly = seasonal.is_jollybee()
        u = self._BEE_UNIT
        rows = self._JOLLY_ROWS if jolly else self._BEE_ROWS
        pal = self._BEE_PAL
        if jolly:
            pal = dict(pal, R=seasonal.CANDY, C=seasonal.SNOW)
        # Centred on the bee itself: a hat goes above it, a cane beside it.
        wings = next(i for i, row in enumerate(rows) if "W" in row)
        ox = -len(self._BEE_ROWS[0]) * u / 2.0
        oy = -(len(self._BEE_ROWS) / 2.0 + wings) * u
        # Wings beat: the top and bottom rows only show on alternate frames.
        beat = math.sin(self._bee_phase) > 0
        for ry, row in enumerate(rows):
            for rx, ch in enumerate(row):
                if ch == ".":
                    continue
                if ch == "W":
                    # Wings sit above the body only; the outer row drops on
                    # alternate frames so they read as a beat.
                    if ry == wings and not beat:
                        continue
                    painter.setBrush(_c(pal["W"], 165))
                else:
                    painter.setBrush(_c(pal[ch], 255))
                painter.drawRect(QRectF(ox + rx * u, oy + ry * u, u, u))
        painter.restore()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    _SPEECH_U = 3          # block size of the bubble border

    def _draw_speech(self, painter: QPainter, x: float, y: float, text: str,
                     alpha: float = 1.0):
        """Classic pixel speech bubble: a blocky outline with stepped corners
        and a stepped tail, text in the same 5x7 face as everything else. Not
        a rounded rect - a rounded rect at this scale is exactly what the rest
        of the skin was built to avoid."""
        from .voxel import draw_pixel_text, pixel_text_width

        u = self._SPEECH_U
        pixel = 2
        text = text.upper()
        tw = pixel_text_width(text, pixel)
        th = 7 * pixel
        pad = 2 * u
        bw = tw + 2 * pad + 2 * u
        bh = th + 2 * pad + 2 * u
        tail_h = 3 * u

        bx = max(4.0, min(x - bw / 2.0, self.width() - bw - 4.0))
        gap = 12.0
        above = y - gap - bh - tail_h
        below = above < 4.0
        by = (y + gap + tail_h) if below else above
        by = min(by, self.height() - bh - tail_h - 4.0)

        ink = _c("#0e1013", int(255 * alpha))
        face = _c("#f2f2f4", int(240 * alpha))

        def blk(px, py, pw, ph, col):
            painter.fillRect(int(px), int(py), int(pw), int(ph), col)

        painter.setPen(Qt.PenStyle.NoPen)
        # Face first, inset by one block so the corners can step.
        blk(bx + u, by, bw - 2 * u, bh, face)
        blk(bx, by + u, bw, bh - 2 * u, face)
        # Border: each side short by one block at both ends, then the four
        # corner blocks placed diagonally - that step is what makes it read
        # as drawn on a pixel grid rather than a rectangle with a stroke.
        blk(bx + u, by, bw - 2 * u, u, ink)                    # top
        blk(bx + u, by + bh - u, bw - 2 * u, u, ink)           # bottom
        blk(bx, by + u, u, bh - 2 * u, ink)                    # left
        blk(bx + bw - u, by + u, u, bh - 2 * u, ink)           # right
        for cx, cy in ((bx + u, by + u), (bx + bw - 2 * u, by + u),
                       (bx + u, by + bh - 2 * u),
                       (bx + bw - 2 * u, by + bh - 2 * u)):
            blk(cx, cy, u, u, ink)

        # Tail: a stepped wedge from the bubble edge toward the bee. Anchored
        # near the bee's x so it points at whoever is talking.
        tail_x = bx + max(u * 2, min(x - bx - u * 1.5, bw - u * 5))
        for i in range(3):
            width = (3 - i) * u
            ty = (by - (i + 1) * u) if below else (by + bh + i * u)
            blk(tail_x, ty, width, u, ink)

        draw_pixel_text(painter, bx + u + pad, by + u + pad, text, pixel,
                        "#0e1013")
