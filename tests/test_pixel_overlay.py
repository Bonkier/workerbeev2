# SPDX-License-Identifier: GPL-3.0-or-later
"""The overlay over the game in the look of the pages: how it follows a run
from its events, what it repaints from one frame to the next, and the summary
it shows while a start counts down."""

import inspect
import time
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from gui_v2 import overlay as O
from gui_v2 import pixel_look as px
from gui_v2 import run_summary as R
from gui_v2 import seasonal, settings, skins
from gui_v2.start_overlay import StartSheet
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])

EXP = {"title": "EXP Luxcavation", "sections": [
    ("RUN", [("Runs", "5"), ("Stage", "9"), ("Team", "Slash")])]}


@pytest.fixture
def ov():
    px.look(fresh=True)
    made = O.RunOverlay()
    made.resize(1280, 720)
    yield made
    destroy(made)


def _send(ov, *events):
    for e in events:
        ov.on_event(e if isinstance(e, dict) else {"kind": "action", "text": e})


def _picture(ov) -> np.ndarray:
    """What it paints on black, as (height, width, 4)."""
    img = QImage(ov.width(), ov.height(), QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    ov.render(p, QPoint(0, 0))
    p.end()
    return np.frombuffer(img.constBits(), np.uint8).reshape(
        ov.height(), ov.width(), 4).copy()


def _rows(ov) -> dict:
    """The rows of the box as they would be painted now."""
    seen = {}

    def paint(_lk, _alpha, run, cells, art, heads, need, rows, log, _slide):
        seen.update(rows, run=run, cells=cells, art=art, need=need,
                    heads=[text for text, _tone in heads], log=log)
        return QImage(10, 10, QImage.Format.Format_ARGB32)

    ov._hud._box_key, ov._hud._paint_box = None, paint
    ov._hud._draw_box(ov)
    del ov._hud._paint_box
    ov._hud._box_key = None
    return seen


# --- following a run --------------------------------------------------------

def test_a_dungeon_fills_a_cell_for_every_floor(ov):
    ov.set_run_active(True)
    _send(ov, {"kind": "reset"}, {"kind": "phase", "name": "Mirror Dungeon"},
          {"kind": "run", "i": 2, "total": 5})
    now = _rows(ov)
    assert now["heads"] == ["No floor yet", "No pack yet"]
    assert now["cells"] == (0, 0, 0, 0, 0)
    assert now["run"] == "Run 2/5" and now["art"] == ""
    _send(ov, "Floor 3 (run floor-count now 3, HARD difficulty)",
          {"kind": "floor", "floor": 3, "pack": "MurderontheWARPExpress"})
    now = _rows(ov)
    assert now["heads"] == ["Floor 3", "Murder on the WARP Express"]
    assert now["cells"] == (5, 5, 1, 0, 0)
    assert now["art"] == "MurderontheWARPExpress"
    levels = []
    for line in ("Entering Normal fight", "Entering Event",
                 "Entering Risky fight", "Entering Shop",
                 "Entering Boss fight"):
        _send(ov, line)
        levels.append(_rows(ov)["cells"][2])
    assert levels == sorted(levels) and levels[-1] == 4
    assert _rows(ov)["Phase"] == "Boss fight"
    _send(ov, "Battle is over (run battles won: 9)")
    now = _rows(ov)
    assert now["cells"] == (5, 5, 5, 0, 0) and now["Phase"] == "Battle won"
    _send(ov, "Pack: Line2 (slot 3, 0.93)")
    assert _rows(ov)["Phase"] == "Picking pack"
    assert _rows(ov)["art"] == "Line2"


def test_the_box_says_everything_the_old_one_did(ov):
    ov.set_run_active(True)
    ov.set_toggles(True, False, True)
    _send(ov, {"kind": "phase", "name": "Mirror Dungeon"},
          {"kind": "run", "i": 1, "total": 9999},
          {"kind": "target", "x": 1284.4, "y": 622, "path": [(1, 2), (3, 4)]},
          *("Line %d" % i for i in range(7)))
    ov._run_start = time.time() - 7543
    now = _rows(ov)
    assert now["run"] == "Run 1"            # an endless one has no end
    assert now["Target"] == "1284, 622" and now["Path tracer"] == "On"
    assert now["Run time"] == "2:05:43"
    assert now["log"] == tuple("Line %d" % i for i in range(2, 7))
    ov.set_run_active(False)
    now = _rows(ov)
    assert now["Target"] == "-" and now["Run time"] == "-"


def test_luxcavation_counts_its_own_runs(ov):
    ov.set_pending(EXP, 3)
    ov.clear_pending()
    ov.set_run_active(True)
    _send(ov, {"kind": "reset"}, {"kind": "phase", "name": "Luxcavation"})
    now = _rows(ov)
    assert now["heads"] == ["EXP Luxcavation", "Stage 9"]
    assert now["run"] == "Run 1/5" and now["cells"] == () == tuple(
        ov._tale.honey())
    assert now["art"] is None               # no pack and no place for one
    _send(ov, "EXP Luxcavation: stage 9 entered (batch 3).",
          "Battle is over (run battles won: 1)")
    assert _rows(ov)["run"] == "Run 4/5"
    _send(ov, "Battle is over (run battles won: 2)")
    assert _rows(ov)["run"] == "Run 5/5"    # never past the last


def test_what_was_announced_long_ago_is_not_what_starts(ov):
    ov.set_pending(EXP, 3)
    ov.clear_pending()
    ov._told_at -= 60
    ov.set_run_active(True)
    _send(ov, {"kind": "phase", "name": "Converting"})
    assert _rows(ov)["heads"] == ["Convert Enkephalin"]
    _send(ov, "Thread Luxcavation: difficulty 50 entered (batch 1).")
    assert _rows(ov)["heads"] == ["Thread Luxcavation", "Difficulty 50"]


SCHEMA = {"kind": "schema", "s": 3, "of": 5, "power": 994, "need": 1595,
          "level": 55, "rolls": "3+1", "retries": 2, "doing": "Boss fight"}


def test_a_schema_run_fills_a_cell_for_every_schema(ov):
    ov.set_run_active(True)
    _send(ov, {"kind": "phase", "name": "In the lobby"},
          {"kind": "schema", "doing": "In the lobby"})
    now = _rows(ov)
    assert now["heads"] == ["No map yet", "No Craftpower yet"]
    assert now["Phase"] == "In the lobby" and now["need"] == 0
    _send(ov, {"kind": "run", "i": 1, "total": 2}, SCHEMA)
    now = _rows(ov)
    assert now["heads"] == ["Schema 3 of 5", "Craftpower 994"]
    assert now["need"] == 1595 and now["run"] == "Run 1/2"
    assert now["cells"] == (5, 5, 4, 0, 0) and now["art"] is None
    assert (now["Phase"], now["Team level"], now["Rolls"],
            now["Retries left"]) == ("Boss fight", "55", "3+1", "2")
    # Any of it may be missing, or nothing.
    _send(ov, {"kind": "schema"}, {"kind": "schema", "power": 1011})
    now = _rows(ov)
    assert now["heads"][1] == "Craftpower 1,011" and now["Rolls"] == "3+1"


def test_the_route_of_a_schema_run_is_its_honey(ov):
    ov.set_run_active(True)
    levels = []
    for way in ("", "f", "ffq", "ffqe", "ffqe-e", "ffqe-etr", "ffqe-etrb"):
        _send(ov, {"kind": "schema", "s": 2, "of": 5, "doing": "On the map",
                   "path": ["ffeb", way]})
        cells = _rows(ov)["cells"]
        assert cells[0] == 5 and cells[2:] == (0, 0, 0)
        levels.append(cells[1])
    assert levels == sorted(levels) and levels[0] == 1 and levels[-1] == 4


def test_the_next_schema_run_begins_with_nothing(ov):
    ov.set_run_active(True)
    for end in ({"kind": "schema_result", "ok": True, "s": 5},
                {"kind": "run", "i": 2, "total": 3}):
        _send(ov, {"kind": "run", "i": 1, "total": 3}, SCHEMA, end,
              {"kind": "schema_pass", "week": 4, "of": 10},
              {"kind": "schema", "doing": "Going on", "sec": 125})
        now = _rows(ov)
        assert now["heads"] == ["No map yet", "No Craftpower yet"]
        assert "Rolls" not in now and now["need"] == 0
        assert now["Run time"] == "02:05"   # one taken over is older


def test_the_old_look_has_a_floor_for_a_schema(ov):
    skins._apply(skins.LEGACY)
    try:
        ov.set_run_active(True)
        _send(ov, SCHEMA)
        assert (ov._floor, ov._phase) == ("3", "Boss fight")
        drawn = _picture(ov)
        assert ov._hud._box is None         # nothing of the new look
        assert drawn[..., :3].any()
    finally:
        skins._apply(skins.VOXEL)


def test_what_others_call_is_as_it_was():
    want = {"set_toggles": ["hud", "vision", "path"],
            "set_pending": ["summary", "seconds", "cancel_key"],
            "set_pending_remaining": ["seconds"], "clear_pending": [],
            "set_run_active": ["active"], "on_event": ["ev"],
            "load_demo": []}
    for name, args in want.items():
        assert list(inspect.signature(
            getattr(O.RunOverlay, name)).parameters)[1:] == args
    assert list(inspect.signature(O.RunOverlay).parameters) == [
        "owner_hwnd_getter", "preview"]


# --- painting ----------------------------------------------------------------

def test_a_frame_repaints_what_has_changed_and_no_more(ov, monkeypatch):
    clock = [time.time()]
    monkeypatch.setattr(O, "time", SimpleNamespace(time=lambda: clock[0]))
    ov.load_demo()
    ov.set_toggles(True, True, True)
    _send(ov, {"kind": "target", "x": 1284, "y": 622,
               "path": [(960, 1000), (1100, 720), (1284, 622)]},
          {"kind": "match", "name": "pause", "region": (1733, 26, 72, 72)})
    ov._hud.tick(ov)
    before, area = _picture(ov), []
    for n in range(90):
        clock[0] += 0.05
        if n == 30:
            _send(ov, "Entering Shop")      # a new line moves the list up
        if n == 60:
            ov._matches.clear()
        if n == 70:
            _send(ov, {"kind": "target", "x": 300, "y": 900, "path": []})
        region = ov._hud.tick(ov)
        after = _picture(ov)
        ys, xs = np.nonzero((before != after).any(axis=2))
        inside = np.zeros(before.shape[:2], bool)
        for r in region:
            inside[max(0, r.top()):r.bottom() + 1,
                   max(0, r.left()):r.right() + 1] = True
        assert inside[ys, xs].all(), "frame %d" % n
        area.append(inside.mean())
        before = after
    assert np.median(area) < 0.03           # the bee, its trail, its words
    # Once a second the clock moves on, and with a new line the list: the
    # box is all that is drawn anew then.
    assert 0.1 < area[30] and max(area) < 0.4


def test_nothing_is_repainted_when_there_is_nothing_to_see(ov):
    ov.set_toggles(False, False, False)
    ov._hud.tick(ov)
    assert ov._hud.tick(ov).isEmpty()
    assert not _picture(ov)[..., :3].any()


@pytest.mark.parametrize("season", ["off", "jollybee"])
def test_long_names_stay_inside_the_box(ov, season):
    seasonal.force(season)
    ov.set_run_active(True)
    _send(ov, {"kind": "phase", "name": "Mirror Dungeon"},
          {"kind": "run", "i": 1234, "total": 5678},
          {"kind": "floor", "floor": 5, "pack": "MurderontheWARPExpress"},
          "Pack Search: MurderontheWARPExpress found on look 12 of the list, "
          "184 px further down than the last time",
          {"kind": "phase", "name": "Waiting for something with a long name"})
    ov._hud._draw_box(ov)
    box = ov._hud._box
    assert (box.width(), ov._hud._box_height()) == (360, box.height())
    assert 44 + box.height() < 720
    ov._hud.flight.say = ""
    drawn = _picture(ov)
    # Right of the box and of the bee that flies along it is nothing.
    assert not drawn[:600, 44 + 360 + 60:, :3].any()
    assert drawn[44:44 + box.height(), 44:404, :3].any()


def test_the_cells_and_the_card_are_the_same_at_every_size_of_the_game(ov):
    ov.load_demo()
    ov._run_start = None
    ov._hud.tick(ov)
    boxes = []
    for size in ((1280, 720), (1920, 1080), (2560, 1440)):
        ov.resize(*size)
        boxes.append(_picture(ov)[60:480, 44:404])
    assert (boxes[0] == boxes[1]).all() and (boxes[1] == boxes[2]).all()


def test_the_note_names_the_keys_of_the_settings(ov, monkeypatch):
    asked = []
    real = px.draw_key
    monkeypatch.setattr(px, "draw_key", lambda p, lk, x, y, name: (
        asked.append(name) or real(p, lk, x, y, name)))
    _picture(ov)
    assert asked == ["F9", "F2"]
    settings.save_section("app_settings", {
        "shortcuts": {"pause": "Pause", "stop": "Ctrl+F4"},
        "overlay_opacity": 40})
    ov._refresh_alpha()
    _picture(ov)
    assert asked[2:] == ["Pause", "Ctrl+F4"] and ov._panel_alpha() == 102
    assert ov._hud._box.pixelColor(2, 2).alpha() == 102


def test_the_bee_flies_round_the_box_and_talks_beside_it():
    flight, spots, said = O._Flight(), [], set()
    text = QRect(58, 54, 332, 408)          # what is written in the box
    for _ in range(700):
        flight.step(44, 360, 430)
        spots.append((flight.x, flight.y))
        if flight.say:
            said.add(flight.say)
            assert 0 < flight.loudness() <= 1
            words = QRect(int(flight.x) + 28, int(flight.y) - 18, 220, 36)
            assert not words.intersects(text)
    xs, ys = zip(*spots)
    assert min(xs) < 44 and max(xs) > 404 and min(ys) < 44 and max(ys) > 474
    inside = QRect(50, 50, 348, 418)
    assert not any(inside.contains(int(x), int(y)) for x, y in spots)
    assert said and said <= set(O._BEE_PHRASES)


# --- before a run ------------------------------------------------------------

def _summaries():
    market = {"buy": ["g%d" % i for i in range(30)], "fuse": [],
              "enhance1": [], "enhance2": []}
    md = {"custom_run": False, "run_count": 9999, "retry_count": 3,
          "pack_refreshes": 7, "market_gifts": market,
          "gift_search": ["Spiderweb Entangled in Red", "Grand Welcome",
                          "Sharp Needle & Thread", "Torn Bandolier"]}
    app = {"mouse_speed": 100, "macro_profile": "Safe"}
    return {"md": R.md_start(md, app),
            "exp": R.lux_start("exp", {"exp_runs": 20, "exp_stage": 9}, app),
            "schema": R.schema_start({}, app)}


@pytest.mark.parametrize("kind", ["md", "exp", "schema"])
@pytest.mark.parametrize("size", [(800, 450), (1280, 720), (1920, 1080),
                                  (2560, 1440)])
def test_the_summary_fits_the_game(ov, kind, size):
    """The whole of it, in its frame: smaller on a small game."""
    ov.set_pending(_summaries()[kind], 10)
    ov.resize(*size)
    seen = _picture(ov)
    frame = QColor(px.TEXT)
    ys, xs = np.nonzero((seen[..., :3] == (
        frame.blue(), frame.green(), frame.red())).all(axis=2))
    left, right, top, low = xs.min(), xs.max(), ys.min(), ys.max()
    assert left >= 12 and top >= 6
    assert abs(left - (size[0] - 1 - right)) <= 3
    assert abs(top - (size[1] - 1 - low)) <= 3
    sheet = ov._hud._start[1]
    share = (right - left + 1) / (sheet.width + 8)
    assert abs((low - top + 1) / (sheet.height + 8) - share) < 0.01
    assert (share > 0.99) == (sheet.width <= size[0] - 40
                              and sheet.height <= size[1] - 24)


def test_no_word_of_the_summary_is_left_out_or_runs_over():
    summary = {"title": "Mirror Dungeon", "gifts": [], "sections": [
        ("RUN", [("Runs", "1")]), ("TEAM", [("Fights", "word " * 60)]),
        ("SHOP AND PACKS", [("Market", "shop " * 400)]),
        ("BEHAVIOUR", [("Mouse", "100% speed")])]}
    for kind in (summary, *_summaries().values()):
        sheet = StartSheet(kind, px.Look({}), 1160, "Press F2 to cancel.")
        ops = [op for op in sheet._head + sheet._body if len(op) == 7]
        assert not [op[2] for op in ops
                    if op[0] + px.width(op[3], op[2]) > sheet.inner + 1]
        assert max(op[1] + op[5] for op in ops) <= sheet.body_height + 8
    said = " ".join(op[2] for op in StartSheet(
        summary, px.Look({}), 1160, "")._body if len(op) == 7)
    assert said.count("word") == 60 and said.count("shop") == 400


def test_the_packs_stand_beside_their_floors():
    names = "Hell's Chicken, Line 2, SEA, Hatred and Despair, Faith & Erosion"
    five = ["HellsChicken", "Line2", "SEA", "HatredandDespair",
            "FaithErosion"]
    sheet = StartSheet({"title": "Mirror Dungeon", "sections": [
        ("SHOP AND PACKS", [("Packs", names)])]}, px.Look({}), 1160, "")
    if all(px.pack_key(n) for n in names.split(", ")):
        texts = [op[2] for op in sheet._body if len(op) == 7]
        assert [t for t in texts if t.startswith("F")] == [
            "F%d" % n for n in range(1, 6)]
    given = StartSheet({"title": "Mirror Dungeon", "packs": [
        (1, [five[1]]), (3, [five[1], five[3]]), (0, [five[3]])],
        "sections": [("SHOP AND PACKS", [("Packs", "4 prioritised")])]},
        px.Look({}), 1160, "")
    texts = [op[2] for op in given._body if len(op) == 7]
    assert texts[-4:] == ["4 prioritised", "F1", "F3", "All"]
    assert sum(len(op) == 3 for op in given._body) == 4


def test_the_countdown_only_repaints_when_it_changes(ov):
    ov.set_pending(_summaries()["md"], 10, "F4")
    ov._hud.tick(ov)
    assert ov._hud.tick(ov).isEmpty()
    ten = _picture(ov)
    ov.set_pending_remaining(5)
    assert not ov._hud.tick(ov).isEmpty()
    five = _picture(ov)
    assert (ten != five).any()
    changed = np.nonzero((ten != five).any(axis=2))
    assert np.ptp(changed[1]) < 128 and np.ptp(changed[0]) < 144
    ov.clear_pending()
    assert not ov._hud.tick(ov).isEmpty()
