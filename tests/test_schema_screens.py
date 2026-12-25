# SPDX-License-Identifier: GPL-3.0-or-later
"""Schema mode reads the kept pictures of the game as it did when they were
taken, also after they went through a window of another size."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from wbcore.schema import assets
from wbcore.schema import board as B
from wbcore.schema import fields as F
from wbcore.schema import hands as H
from wbcore.schema import layout as L
from wbcore.schema import menus as M
from wbcore.schema import strip as S
from wbcore.schema import vision as V
from wbcore.utils import params as p

FOLDER = Path(__file__).parent / "data" / "schema"
WANT = json.loads((FOLDER / "readings.json").read_text(encoding="utf-8"))
_CARDS = [
    ("cards", F.cards), ("picks", F.picks), ("craft", F.craft),
    ("slivers", F.slivers),
    ("left", lambda im: F.ratio(im, (440, 842, 100, 42), "blue", 18, 40)),
    ("full", lambda im: [F.full(im, c["x"]) for c in F.cards(im)]),
    ("select", lambda im: [i + 1 for i, c in enumerate(F.cards(im))
                           if F.uptie_now(im, c["x"])]),
]
READERS = {
    "map": [("board", F.board), ("schema", lambda im: F.schema(im)[0]),
            ("grid", lambda im: [c[:3] if isinstance(c, (list, tuple)) else c
                                 for c in (B.read(im) or [None, []])[1]])],
    "node_panel": [("kind", V.node_kind), ("advice", F.advice),
                   ("enemy", F.enemy)],
    "team": [("roster", F.roster)],
    "cards": _CARDS,
    "pack_choice": [
        ("packs", F.packs), ("room", F.room),
        ("left", lambda im: F.ratio(im, (190, 690, 80, 54), "white", 18, 60))],
    "fight": [("health", F.health), ("strip", lambda im: S.read(im))],
    "result": [("result", F.result)],
    "report": [("failed", F.failed)],
    "start_team": [("start", F.start)],
    "boss_reward4": [("rewards", F.rewards)],
    "lobby": [("paused", F.paused), ("standing", M.standing)],
}


def picture(name):
    return cv2.imread(str(next(FOLDER.glob(name + ".*"))))


def plain(v):
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [plain(x) for x in v]
    if hasattr(v, "item"):
        v = v.item()
    return round(v, 1) if isinstance(v, float) else v


def readings(im):
    im = L.old(im)[0]
    n = V.screen(im)
    out = {"screen": n}
    for key, read in READERS.get(n, ()):
        out[key] = plain(read(im))
    if n is None:
        out["menu"] = plain(M.screen(im))
    return out


def near(a, b, slack=0.0):
    """Equal, but for a little in what is measured and not read."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(near(a[k], b[k], slack) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(near(x, y, slack) for x, y in zip(a, b))
    if isinstance(a, float) and isinstance(b, (int, float)):
        return abs(a - b) <= max(3, slack * abs(a))
    return a == b


def through(im, w):
    """The picture as a window of this width would show it."""
    return cv2.resize(im, (w, w * 9 // 16), interpolation=(
        cv2.INTER_AREA if w < 1920 else cv2.INTER_CUBIC))


@pytest.mark.parametrize("name", sorted(WANT))
def test_a_picture_reads_as_stored(name):
    got = readings(picture(name))
    assert near(WANT[name], got), (name, got)


@pytest.mark.parametrize("width", [2560, 1600, 1280])
def test_every_screen_is_known_in_another_window_size(width):
    for name, want in WANT.items():
        got = readings(H.full(through(picture(name), width)))
        assert got["screen"] == want["screen"], name
        if want["screen"] is None:
            assert got["menu"][0] == want["menu"][0]
            assert np.allclose(got["menu"][1], want["menu"][1], atol=2)


@pytest.mark.parametrize("width", [2560, 1600, 1280])
def test_the_numbers_a_run_is_played_by_hold_in_another_window_size(width):
    for name, key in (("map1_die", "board"), ("map_schema2", "board"),
                      ("map1_die", "schema"), ("map_schema2", "schema"),
                      ("map1_die", "grid"), ("panel", "kind"),
                      ("panel", "advice"), ("panel_boss", "kind"),
                      ("team", "roster"), ("cards", "picks"),
                      ("cards", "craft"), ("report_failed", "failed"),
                      ("result_won", "result"), ("start_team", "start"),
                      ("lobby_open", "paused"), ("lobby_open", "standing"),
                      ("boss_reward4", "rewards"), ("boss_reward4_alone", "rewards")):
        got = readings(H.full(through(picture(name), width)))
        assert near(WANT[name][key], got[key]), (name, key, got[key])


@pytest.mark.parametrize("light", [.75, .85, .88, .9, .92, .95, 1.0, 1.1, 1.3])
def test_two_digits_that_touch_are_still_two(light):
    """While the panel fades in the 9 and the 5 of 595 run together; the
    recommended Craftpower was read as 5 then."""
    im = np.zeros((1080, 1920, 3), np.uint8)
    im[250:304, 1410:1660] = cv2.imread(str(FOLDER / "advice_595.webp"))
    im = np.clip(im * light, 0, 255).astype(np.uint8)
    assert F.advice(im)[1] == 595


def test_the_lobby_tells_an_open_run_and_the_pass():
    assert WANT["lobby_open"]["paused"] == 40
    assert WANT["lobby"]["paused"] is None
    assert WANT["lobby_open"]["standing"] == {
        "lv": 10, "have": 0, "need": 100, "week": 1000, "of": 1000}


def test_a_dimmed_menu_is_not_the_menu():
    assert M.screen(picture("menu"))[0] == "menu"
    assert M.screen((picture("menu") * .35).astype(np.uint8)) == (None, None)


def test_every_screen_has_somebody_who_handles_it():
    from wbcore.schema.player import OUTSIDE, SCREENS
    known = {*V.ORDER, "tutorial", "event", "notice"}
    assert known <= set(SCREENS) and set(OUTSIDE) <= set(SCREENS) | {"menu", "drive"}


def test_every_picture_the_readers_name_is_packed():
    """A missing template would only show on the screen that needs it."""
    import re
    here = Path(assets.__file__).parent
    names = set()
    for f in here.glob("*.py"):
        names |= set(re.findall(r'(?:picture|table|path)\("([^"]+)"',
                                f.read_text(encoding="utf-8")))
    assert len(names) > 8
    assert [n for n in sorted(names)
            if not (Path(assets.FOLDER) / n).is_file()] == []


# --- clicks and pictures of other windows ------------------------------

class _Backend:
    """Takes down what the backend would be told."""
    PauseException = H.gui.PauseException

    def __init__(self, window, shot=None):
        self.window, self.shot, self.did, self.at = window, shot, [], (0, 0)

    def getActiveWindowTitle(self):
        return p.LIMBUS_NAME

    def get_position(self):
        return self.at

    def click(self, x, y, tsize=None, **_):
        self.at = (round(x), round(y))
        self.did.append((round(x), round(y), tuple(round(v, 1) for v in tsize)))

    def screenshot(self, region=None):
        assert region == self.window
        return self.shot


@pytest.fixture
def window(monkeypatch):
    import threading
    monkeypatch.setattr(p, "stop_event", threading.Event(), raising=False)
    monkeypatch.setattr(p, "pause_event", threading.Event(), raising=False)
    p.pause_event.set()
    monkeypatch.setattr(H, "_left", [None])
    monkeypatch.setattr(H, "_moved", [None])
    monkeypatch.setattr(H, "_raw", [])

    def make(where, shot=None):
        gui = _Backend(where, shot)
        monkeypatch.setattr(p, "WINDOW", where, raising=False)
        monkeypatch.setattr(H, "gui", gui)
        return gui
    return make


def test_a_click_lands_in_a_smaller_window_elsewhere_on_the_screen(window):
    gui = window((100, 50, 1280, 720))
    H.click(960, 540, 14)
    H.click(0, 1080)
    assert gui.did[0] == (740, 410, (9.3, 9.3))
    assert gui.did[1][:2] == (100, 770)


def test_a_picture_comes_back_at_full_size(window):
    window((0, 0, 1600, 900), through(picture("team"), 1600))
    im = H.grab()
    assert im.shape == (1080, 1920, 3)
    assert V.screen(im) == "team"
    assert H.shown(im) is im


def test_a_moved_screen_is_put_back_and_the_click_goes_where_it_is_now(window):
    """The update of 2026-12-24 moved the pack choice: the readers get the
    old order, the click the new place, the debug picture the real screen."""
    old = picture("pack_choice")
    shot = np.zeros_like(old)
    for x, y, w, h, nx, ny, s in L.MOVED["pack_choice"]["blocks"]:
        part = cv2.resize(old[y:y + h, x:x + w], (round(w * s), round(h * s)))
        shot[ny:ny + part.shape[0], nx:nx + part.shape[1]] = part
    x, y, w, h = L.MOVED["pack_choice"]["mark"]
    shot[y:y + h, x:x + w] = L.MARK["pack_choice"][:, :, None]
    gui = window((0, 0, 1920, 1080), shot)
    im = H.grab()
    assert im is not shot and H.shown(im) is shot
    assert V.screen(im) == "pack_choice"
    H.click(120, 760)                   # a pack of the room, 108 px lower now
    assert gui.did[0][:2] == (120, 868)


def test_a_window_too_small_or_none_is_refused_in_plain_words(monkeypatch):
    def sized(w, h):
        def set_window():
            monkeypatch.setattr(p, "WINDOW", (0, 0, w, h), raising=False)
        return set_window

    def none():
        raise ZeroDivisionError
    monkeypatch.setattr(H.gui, "set_window", sized(1280, 720))
    H.ready()
    monkeypatch.setattr(H.gui, "set_window", sized(1152, 648))
    with pytest.raises(H.Refused, match=r"too small for Schemacraft \(1152 x 648\)"):
        H.ready()
    monkeypatch.setattr(H.gui, "set_window", none)
    with pytest.raises(H.Refused, match="Launch Limbus Company first"):
        H.ready()
