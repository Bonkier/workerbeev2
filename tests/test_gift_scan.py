# SPDX-License-Identifier: GPL-3.0-or-later
"""The end-of-run gift scan: the shelf pages are captured until the bottom
and named off the shop, and the run record gets the result, after the
record when the naming outlasts the wait at the end of the run."""
import threading
import types

import numpy as np

from wbcore import shop as S
from wbcore.utils import params as p
from wbcore.utils import utils as U


def test_the_shelf_pages_are_captured_until_the_bottom(monkeypatch):
    pages = iter([np.full((4, 4, 3), v, np.uint8) for v in (10, 10, 20, 20, 30, 30, 30)])
    monkeypatch.setattr(S, "screenshot", lambda region=None: next(pages))
    at_bottom = iter([False, False, True])
    monkeypatch.setattr(S, "now_rgb", types.SimpleNamespace(
        button=lambda name, *a, **k: next(at_bottom) if name == "scroll.0" else True))
    drags = []
    monkeypatch.setattr(S, "browse_fast", lambda hook, up=False: drags.append(up))
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    frames = S._capture_shelf(1083)
    assert [int(f[0, 0, 0]) for f in frames] == [10, 20, 30] and drags == [False, False]


def test_a_pull_the_screen_shows_late_still_turns_the_page(monkeypatch):
    """An emulator moves the shelf 0.2 s after the pull. The picture before
    that passed for the end of the shelf: one page of two was named."""
    now, pulls = [0.0], []

    def shot(region=None):
        now[0] += 0.01
        page = sum(now[0] >= at + 0.2 for at in pulls)
        return np.full((4, 4, 3), 10 * (page + 1), np.uint8)
    monkeypatch.setattr(S, "screenshot", shot)
    for module in (S, U):
        monkeypatch.setattr(module, "time", types.SimpleNamespace(
            time=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
    monkeypatch.setattr(S, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(S, "win_dragTo", lambda *a, **k: pulls.append(now[0]))
    monkeypatch.setattr(S, "now_rgb", types.SimpleNamespace(
        button=lambda name, *a, **k: len(pulls) == 2 if name == "scroll.0" else True))
    frames = S._capture_shelf(1083)
    assert [int(f[0, 0, 0]) for f in frames] == [10, 20, 30]


def test_a_single_page_shelf_is_one_frame(monkeypatch):
    frame = np.zeros((4, 4, 3), np.uint8)
    monkeypatch.setattr(S, "screenshot", lambda region=None: frame)
    monkeypatch.setattr(S, "now_rgb", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(S, "browse_fast", lambda hook, up=False: (_ for _ in ()).throw(AssertionError("no drag")))
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    assert len(S._capture_shelf(1083)) == 1


def test_the_list_can_be_left_out(monkeypatch):
    monkeypatch.setattr(p, "GIFTS", [{"checks": ["x"]}], raising=False)
    monkeypatch.setattr(S, "_open_fuse_keyword", lambda checks: opened.append(checks))
    monkeypatch.setattr(S, "close_panel", lambda: None)
    for p.SKIP_GIFT_LIST, menus in ((True, 0), (False, 1)):
        monkeypatch.setattr(p, "SKIP_GIFT_LIST", p.SKIP_GIFT_LIST)
        opened = []
        assert S.scan_run_gifts() == [] and len(opened) == menus


def _naming(monkeypatch):
    """The scan's hand-over, stubbed: what reached the record now and what
    followed it, and a naming job started the way scan_run_gifts does."""
    sent = {"now": [], "late": []}
    monkeypatch.setattr(S.tele, "gifts", lambda items: sent["now"].append(items))
    monkeypatch.setattr(S.tele, "late_gifts",
                        lambda items, at: sent["late"].append((items, at)))
    monkeypatch.setitem(S._GIFT_SCAN, "job", None)
    monkeypatch.setitem(S._GIFT_SCAN, "late", None)

    def start(frames):
        job = {"items": None, "late": False, "at": 123.0}
        job["thread"] = threading.Thread(
            target=S._name_shelf_later,
            args=(frames, S.REG["fuse_shelf"], 1.0, {"holder"}, ["Blanket"], job))
        S._GIFT_SCAN["job"] = job
        job["thread"].start()
        return job
    return sent, start


def test_the_shelf_is_named_off_the_shop_and_handed_to_the_run_record(monkeypatch):
    frames = [np.zeros((482, 790, 3), np.uint8)]
    monkeypatch.setattr(S, "amplify", lambda img: img)
    monkeypatch.setattr(S, "_market_scan", lambda image, reg, names, **k: {"Blanket": (1000, 400)})
    monkeypatch.setattr(S.LocateRGB, "try_locate",
                        lambda *a, **k: (_ for _ in ()).throw(S.gui.ImageNotFoundException()))
    monkeypatch.setattr(S, "_badge_level", lambda crop, comp=1.0: 2)     # the ++ badge
    sent, start = _naming(monkeypatch)
    assert S.finish_gift_scan() == [] and sent["now"] == []              # nothing pending
    start(frames)
    assert S.finish_gift_scan(timeout=10) == [("Blanket", 2)]
    assert sent["now"] == [[("Blanket", 2)]]
    S.late_gift_scan()
    assert S.finish_gift_scan() == [] and sent["late"] == []             # handed over once


def test_gifts_still_being_named_follow_the_record(monkeypatch):
    """The VM names a shelf in two to four minutes; the run waits 20 s."""
    gate = threading.Event()

    def slow(*_a):
        gate.wait(10)
        return [("Blanket", 2)]
    monkeypatch.setattr(S, "_name_shelf", slow)
    sent, start = _naming(monkeypatch)
    job = start([None])
    assert S.finish_gift_scan(timeout=0.05) == [] and sent["now"] == []
    S.late_gift_scan()                                  # the record has gone out
    assert sent["late"] == []
    gate.set()
    job["thread"].join(5)
    assert sent["late"] == [([("Blanket", 2)], 123.0)] and sent["now"] == []
    assert S._GIFT_SCAN == {"job": None, "late": None}


def test_gifts_named_between_the_wait_and_the_record_follow_it_at_once(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(S, "_name_shelf", lambda *_a: gate.wait(10) and [("Blanket", 1)])
    sent, start = _naming(monkeypatch)
    job = start([None])
    assert S.finish_gift_scan(timeout=0.05) == []
    gate.set()
    job["thread"].join(5)
    assert sent["late"] == []                           # the record has not gone out
    S.late_gift_scan()
    assert sent["late"] == [([("Blanket", 1)], 123.0)] and sent["now"] == []
