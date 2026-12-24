# SPDX-License-Identifier: GPL-3.0-or-later
"""The starter-gift confirms: each GET dialog is cleared with Enter and the
loop leaves the moment the EGO Gift Search menu shows. Then the picks made
under BUILD > Starting gifts, taken by the row their art is on."""
import types

import cv2
import numpy as np
import pytest

from wbcore import bot as B
from wbcore import starter_gifts as SG
from wbcore.teams import TEAMS
from wbcore.utils import params as p


def _screen(monkeypatch, frames):
    """`frames`: the markers visible at each poll; sleeping moves to the next."""
    it = iter(frames)
    cur = {"v": next(it), "sleeps": 0, "clicks": []}
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name in cur["v"]))
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(
        button=lambda name, *a, **k: (cur["clicks"].append(name), name in cur["v"])[1]
        if name in cur["v"] else False))

    def tick(_s):
        cur["sleeps"] += 1
        cur["v"] = next(it, cur["v"])
    monkeypatch.setattr(B.time, "sleep", tick)
    return cur


def test_the_menu_showing_steadily_ends_the_wait(monkeypatch):
    cur = _screen(monkeypatch, [{"giftsearch"}])
    assert B._starter_get_dialog() is False
    assert cur["sleeps"] == 2                                # three polls, 0.2 s


def test_a_passing_menu_frame_does_not_end_the_wait(monkeypatch):
    cur = _screen(monkeypatch, [{"giftsearch"}, set(), {"packconfirm"}])
    assert B._starter_get_dialog() is True


def test_a_get_dialog_is_reported_at_once(monkeypatch):
    cur = _screen(monkeypatch, [{"packconfirm"}, {"giftsearch"}])
    assert B._starter_get_dialog() is True
    assert cur["sleeps"] == 0


def test_the_wait_polls_until_either_shows(monkeypatch):
    cur = _screen(monkeypatch, [set(), set(), set(), {"packconfirm"}])
    assert B._starter_get_dialog() is True and cur["sleeps"] == 3
    cur = _screen(monkeypatch, [set(), set(), {"giftsearch"}])
    assert B._starter_get_dialog() is False and cur["sleeps"] == 4


def test_the_wait_gives_up_after_its_timer(monkeypatch):
    clock = {"t": 0.0}
    monkeypatch.setattr(B.time, "time", lambda: clock.__setitem__("t", clock["t"] + 0.5) or clock["t"])
    cur = _screen(monkeypatch, [set()])
    assert B._starter_get_dialog(timer=2.0) is False
    assert cur["sleeps"] <= 4


def test_one_starter_gift_means_one_enter_then_the_search(monkeypatch):
    calls = {"enter": 0, "search": None, "waited": 0}
    dialogs = iter([True, False])
    monkeypatch.setattr(B, "_select_archetype_gifts", lambda *a, **k: None)
    monkeypatch.setattr(B, "_starter_get_dialog", lambda timer=3.0: next(dialogs))
    monkeypatch.setattr(B, "wait_while_condition",
                        lambda *a, **k: calls.__setitem__("waited", calls["waited"] + 1) or True)
    monkeypatch.setattr(B.gui, "press",
                        lambda key: calls.__setitem__("enter", calls["enter"] + (key == "enter")))
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    monkeypatch.setattr(B, "gift_search", lambda t: calls.__setitem__("search", list(t)))
    monkeypatch.setattr(p, "RUN_SCRIPT", "")
    monkeypatch.setattr(p, "GIFT_SEARCH", ["Carmilla"], raising=False)
    B.select_starting_gift()
    assert calls == {"enter": 1, "search": ["Carmilla"], "waited": 1}


def test_two_starter_gifts_mean_two_enters(monkeypatch):
    calls = {"enter": 0}
    dialogs = iter([True, True, False])
    monkeypatch.setattr(B, "_select_archetype_gifts", lambda *a, **k: None)
    monkeypatch.setattr(B, "_starter_get_dialog", lambda timer=3.0: next(dialogs))
    monkeypatch.setattr(B, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(B.gui, "press",
                        lambda key: calls.__setitem__("enter", calls["enter"] + (key == "enter")))
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    monkeypatch.setattr(B, "gift_search", lambda t: None)
    monkeypatch.setattr(p, "RUN_SCRIPT", "")
    monkeypatch.setattr(p, "GIFT_SEARCH", ["Carmilla"], raising=False)
    B.select_starting_gift()
    assert calls["enter"] == 2


def test_leaving_the_menu_returns_the_moment_the_dungeon_loads(monkeypatch):
    cur = _screen(monkeypatch, [{"loading"}])
    presses = []
    monkeypatch.setattr(B.gui, "press", lambda key: presses.append(key))
    assert B._leave_gift_menu() is True
    assert cur["sleeps"] == 0 and presses == []


def test_leaving_the_menu_confirms_each_dialog_as_it_shows(monkeypatch):
    cur = _screen(monkeypatch, [{"Confirm"}, set(), {"packconfirm"}, set(), {"PackChoice"}])
    presses = []
    clock = {"t": 0.0}
    monkeypatch.setattr(B.time, "time", lambda: clock.__setitem__("t", clock["t"] + 0.2) or clock["t"])
    monkeypatch.setattr(B.gui, "press", lambda key: presses.append(key))
    assert B._leave_gift_menu() is True
    assert presses == ["enter", "enter"]
    assert cur["sleeps"] == 4


def test_a_slow_connection_is_not_a_menu_that_stays(monkeypatch):
    cur = _screen(monkeypatch, [{"connecting"}] * 40 + [{"loading"}])
    clock = {"t": 0.0}
    monkeypatch.setattr(B.time, "time", lambda: clock.__setitem__("t", clock["t"] + 0.2) or clock["t"])
    monkeypatch.setattr(B.gui, "press", lambda key: None)
    assert B._leave_gift_menu(timer=2.0) is True
    assert cur["sleeps"] == 40


def test_the_starlight_question_is_answered_by_its_own_button(monkeypatch):
    cur = _screen(monkeypatch, [{"starlightConfirm"}, set(), {"loading"}])
    presses = []
    clock = {"t": 0.0}
    monkeypatch.setattr(B.time, "time", lambda: clock.__setitem__("t", clock["t"] + 0.2) or clock["t"])
    monkeypatch.setattr(B.gui, "press", lambda key: presses.append(key))
    assert B._leave_gift_menu() is True
    assert cur["clicks"] == ["starlightConfirm"] and presses == []


def test_a_lost_click_on_the_starlight_question_is_made_again(monkeypatch):
    """Under the pointer the button looks different: it has to go away before
    the button is found again."""
    state = {"t": 100.0, "clicks": 0, "over": False}
    monkeypatch.setattr(B.time, "time", lambda: state["t"])
    monkeypatch.setattr(B.time, "sleep", lambda s: state.__setitem__("t", state["t"] + s))
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "loading" and state["clicks"] == 2))
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "starlightConfirm" and not state["over"]
        and not state.update(over=True, clicks=state["clicks"] + 1)))
    monkeypatch.setattr(B, "win_moveTo", lambda *a, **k: state.update(over=False))
    assert B._leave_gift_menu() is True
    assert state["clicks"] == 2 and 101.2 <= state["t"] <= 101.4


def test_leaving_the_menu_gives_up_after_its_timer(monkeypatch):
    cur = _screen(monkeypatch, [set()])
    clock = {"t": 0.0}
    monkeypatch.setattr(B.time, "time", lambda: clock.__setitem__("t", clock["t"] + 0.5) or clock["t"])
    monkeypatch.setattr(B.gui, "press", lambda key: None)
    assert B._leave_gift_menu(timer=2.0) is False


SPOTS = {TEAMS[k.upper()]["checks"][2]: k for k in SG.STARTER_GIFTS}
SELECT = (1624, 882)


class _Game:
    """The archetype screen as clicks work it: a keyword's tile lists its
    gifts, a row is chosen and stays so, Select goes with a gift chosen.
    `drops` holds the numbers of the clicks the game does not take."""

    def __init__(self, keyword="", taken=(), drops=(), order=None):
        self.keyword, self.taken = keyword, set(taken)
        self.drops, self.order = set(drops), order or SG.STARTER_GIFTS
        self.clicks, self.up, self.readable = [], True, True

    def click(self, xy):
        self.clicks.append(xy)
        if len(self.clicks) in self.drops:
            return
        if xy == SELECT:
            self.up = self.up and not self.taken
        elif xy in SPOTS:
            if self.keyword != SPOTS[xy]:
                self.keyword, self.taken = SPOTS[xy], set()
        elif self.keyword:
            self.taken.add(SG.ROWS_Y.index(xy[1]))

    def listed(self):
        return list(self.order[self.keyword]) if self.keyword and self.readable else [None] * 3

    @property
    def rows(self):
        return [SG.ROWS_Y.index(y) for x, y in self.clicks if x == 1239]

    @property
    def keywords(self):
        return [SPOTS[c] for c in self.clicks if c in SPOTS]


@pytest.fixture
def game(monkeypatch):
    g = _Game()

    class Click:
        def __init__(self, click, ver=None):
            self.xy = click

        def execute(self, preset, ver=None):
            g.click(self.xy)
            return True
    monkeypatch.setattr(B, "ClickAction", Click)
    monkeypatch.setattr(B, "screenshot", lambda region=None: None)
    monkeypatch.setattr(B, "_region_changed", lambda before, region: False)
    monkeypatch.setattr(B, "wait_while_condition", lambda cond, *a, **k: not cond())
    monkeypatch.setattr(B, "_gift_menu_up", lambda: False)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "refuse" and g.up))
    monkeypatch.setattr(SG, "listed", lambda: g.listed())
    monkeypatch.setattr(SG, "row_taken", lambda row: g.readable and row in g.taken)
    monkeypatch.setattr(SG.time, "sleep", lambda s: None)
    monkeypatch.setattr(p, "GIFTS", [{"checks": ["Burn", "smallBurn", (315, 370),
                                                 "reBurn", "bigBurn", 0]}])
    monkeypatch.setattr(p, "BUFF", [0] * 10)
    monkeypatch.setattr(p, "STARTER_GIFT", "", raising=False)
    monkeypatch.setattr(p, "RUN_SCRIPT", "")
    return g


def _again(g):
    """The same screen, untouched."""
    g.keyword, g.taken, g.up = "", set(), True
    del g.clicks[:]


def test_a_fresh_screen_takes_one_click_a_step(game):
    B._select_archetype_gifts()
    assert game.clicks == [(315, 370), (1239, 395), SELECT] and not game.up


def test_a_gift_already_chosen_is_not_clicked_for_again(game):
    """A start begun over finds its keyword listed and its gift chosen, and
    clicks on them change nothing: only Select is left to do."""
    p.STARTER_GIFT = "Cigarette Holder"
    game.keyword, game.taken = "Poise", {0}
    B._select_archetype_gifts()
    assert game.clicks == [SELECT] and not game.up
    _again(game)
    game.keyword = "Poise"                                   # listed, nothing chosen yet
    B._select_archetype_gifts()
    assert game.clicks == [(1239, 395), SELECT] and not game.up


def test_a_dropped_click_is_made_again(game):
    p.STARTER_GIFT = "Stone Tomb"
    game.drops = {1, 3, 5}
    B._select_archetype_gifts()
    spot = TEAMS["POISE"]["checks"][2]
    assert game.clicks == [spot, spot, (1239, 549), (1239, 549), SELECT, SELECT]
    assert not game.up


def test_a_screen_select_does_not_leave_is_a_failed_start(game):
    game.drops = set(range(3, 99))
    with pytest.raises(RuntimeError, match="stayed up after Select"):
        B._select_archetype_gifts()
    assert game.clicks.count(SELECT) == 4


def test_another_keywords_list_is_never_picked_from(game):
    game.keyword = "Slash"
    game.drops = set(range(1, 99))
    with pytest.raises(RuntimeError, match="lists the Slash gifts, not the Burn ones"):
        B._select_archetype_gifts()
    assert game.keywords == ["Burn"] * 3 and game.rows == []


def test_gifts_that_do_not_read_leave_the_usual_rows(game, caplog):
    game.readable = False
    p.STARTER_GIFT = "Fiery Down"
    with caplog.at_level("WARNING"):
        B._select_archetype_gifts()
    assert "the Burn gifts do not read" in caplog.text
    assert "Fiery Down not seen among the Burn gifts" in caplog.text
    assert set(game.rows) == {0} and not game.up


def test_a_picked_starter_gift_is_taken_by_the_row_its_art_is_on(game):
    game.order = {**SG.STARTER_GIFTS,
                  "Burn": ("Pain of Stifled Rage", "Hellterfly's Dream", "Fiery Down")}
    p.STARTER_GIFT = "Fiery Down"
    B._select_archetype_gifts()
    assert game.keywords == ["Burn"] and game.rows == [2]
    _again(game)
    p.STARTER_GIFT = "Stone Tomb"                 # another keyword's gift: that keyword is listed
    B._select_archetype_gifts(team=p.GIFTS[0], row=lambda: 0)   # over the team and its row
    assert game.keywords == ["Poise"] and game.rows == [1]
    _again(game)
    p.STARTER_GIFT = ""
    B._select_archetype_gifts(row=lambda: None)   # no pick: the team's keyword and usual row
    assert game.keywords == ["Burn"] and game.rows == [0]
    _again(game)
    p.STARTER_GIFT = "Nope"                       # not a starter gift: as if nothing were picked
    B._select_archetype_gifts()
    assert game.keywords == ["Burn"] and game.rows == [0]


def test_the_graces_add_a_second_and_a_third_gift(game):
    for usual, star_shower, perfected, rows in (
            (0, 0, 0, [0]), (1, 0, 0, [1]), (1, 1, 0, [0, 1]), (1, 1, 1, [0, 1, 2]), (0, 0, 1, [0, 2])):
        _again(game)
        p.GIFTS[0]["checks"][5] = usual
        p.BUFF[3], p.BUFF[9] = star_shower, perfected
        B._select_archetype_gifts()
        assert game.rows == rows and not game.up


def test_hollows_own_gift_picked_under_build_keeps_the_runs_finder(game, monkeypatch):
    from wbcore import hollow as H
    monkeypatch.setattr(p, "RUN_SCRIPT", "hollow")
    p.STARTER_GIFT = "Torn Bandolier"
    assert B._starter_pick() == (None, None)
    B._select_archetype_gifts(H.starting_team(), H.starting_gift_row)
    assert game.keywords == ["Pierce"] and game.rows == [2]
    _again(game)
    B._select_archetype_gifts(H.starting_team(), lambda: None)     # art not seen
    assert game.rows == [1]                                        # Pierce's usual row
    p.STARTER_GIFT = "Stone Tomb"                             # any other pick is a pick
    assert B._starter_pick() == (TEAMS["POISE"], "Stone Tomb")
    monkeypatch.setattr(p, "RUN_SCRIPT", "")
    p.STARTER_GIFT = "Torn Bandolier"                         # outside Hollow too
    assert B._starter_pick() == (TEAMS["PIERCE"], "Torn Bandolier")


def test_a_start_whose_search_can_take_nothing_still_gets_into_the_dungeon(game, monkeypatch):
    """The second run of a tester short of Starlight: the search took none of
    its gifts, its arrow led back to the starter screen with the gift still
    chosen there, and every retry waited for a change that could not come."""
    from wbcore.utils import utils as U
    p.STARTER_GIFT = "Cigarette Holder"
    monkeypatch.setattr(p, "GIFT_SEARCH", ["Blanket"])
    monkeypatch.setattr(p, "GIFT_SEARCH_OVER", False)
    state = {"at": "starter", "search_on": True, "searches": 0, "path": []}

    def at(where):
        state["at"] = where
        state["path"].append(where)
        game.up = where == "starter"

    def select(xy):
        game.click(xy)
        if xy == SELECT and not game.up:
            at("search" if state["search_on"] else "loading")

    class Click:
        def __init__(self, click, ver=None):
            self.xy = click

        def execute(self, preset, ver=None):
            select(self.xy)
            return True

    def shows(name, *a, **k):
        if name == "loading" and state["at"] == "loading":
            at("dungeon")                                 # seen once, then through
            return True
        return {"starter": name in ("refuse",) or (name == "giftSearch" and state["search_on"]),
                "search": name in ("startGift", "refuse")}.get(state["at"], False)

    def press(name, *a, **k):
        if name == "giftSearch" and shows(name):
            state["search_on"] = False
            return True
        return False

    def click(x, y, *a, **k):
        assert (x, y) == (145, 68) and state["at"] == "search"
        at("starter")                                     # with the choice kept
    monkeypatch.setattr(B, "ClickAction", Click)
    monkeypatch.setattr(B, "now", types.SimpleNamespace(button=shows))
    monkeypatch.setattr(B, "loc", types.SimpleNamespace(button=shows))
    monkeypatch.setattr(B, "now_click", types.SimpleNamespace(button=press))
    monkeypatch.setattr(B, "win_click", click)
    monkeypatch.setattr(B, "_gift_menu_up", lambda: state["at"] == "search")
    monkeypatch.setattr(B, "_wait_gift_menu", lambda timer=8.0: state["at"] == "search")
    monkeypatch.setattr(B, "_click_keyword_tab", lambda kw, fixed=False: True)
    monkeypatch.setattr(B, "_starter_get_dialog", lambda timer=3.0: False)
    monkeypatch.setattr(B, "_leave_gift_menu", lambda timer=8.0: shows("loading"))
    monkeypatch.setattr(B, "_claim_earlier_reward", lambda: False)
    monkeypatch.setattr(B, "_diag_once", lambda *a, **k: None)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    monkeypatch.setattr(B.gui, "press", lambda key: None)

    def find(path, max_scrolls=6, wait=0.0):
        state["searches"] += 1
        return None                                       # there, and the game takes none
    monkeypatch.setattr(B, "_find_and_click_gift", find)
    assert B.dungeon_start() is True
    assert state["path"] == ["search", "starter", "loading", "dungeon"]
    assert state["searches"] == 1 and p.GIFT_SEARCH_OVER is True
    # The keyword and the row were clicked once, on the first pass alone.
    assert game.keywords == ["Poise"] and game.rows == [0]


def test_the_rows_taken_follow_the_graces():
    from wbcore import starter_gifts as SG
    assert SG.rows_taken(1) == [1]
    assert SG.rows_taken(1, star_shower=True) == [1, 0]
    assert SG.rows_taken(0, star_shower=True) == [0, 1]
    assert SG.rows_taken(2, star_shower=True) == [2, 0]
    assert SG.rows_taken(1, True, True) == [1, 0, 2]
    assert SG.rows_taken(2, False, True) == [2, 0]
    assert SG.taken("Stone Tomb", star_shower=True) == ["Stone Tomb", "Cigarette Holder"]
    assert SG.taken("Torn Bandolier") == ["Torn Bandolier"]
    assert SG.taken("") == [] and SG.taken("Nope", True, True) == []


def test_the_starter_table_and_the_usual_picks():
    from wbcore import gift_catalog
    from wbcore import starter_gifts as SG
    from wbcore.teams import TEAMS
    assert list(SG.STARTER_GIFTS) == ["Burn", "Bleed", "Tremor", "Rupture", "Sinking",
                                      "Poise", "Charge", "Slash", "Pierce", "Blunt"]
    for keyword, names in SG.STARTER_GIFTS.items():
        assert len(names) == 3 and TEAMS[keyword.upper()]["checks"][0] == keyword
        for name in names:
            assert gift_catalog.gift_info(name), name
    assert SG.usual_pick("Pierce") == "Plume of Proof"
    assert SG.usual_pick("Burn") == "Hellterfly's Dream"
    assert SG.usual_row("nope") == 0 and SG.usual_pick("nope") == ""
    assert SG.keyword_of("Torn Bandolier") == "Pierce" and SG.keyword_of("nope") == ""


ICONS = ((1235, 396), (1235, 555), (1235, 715))


def _screen_of(names, scale=1.0, frame=None):
    """The rows of the archetype screen with the art of `names` on them, as
    a window of `scale` shows it; returns the stand-in for screenshot."""
    from wbcore import gift_catalog
    canvas = np.full((1080, 1920, 3), (14, 17, 22), np.uint8)
    for name, (cx, cy) in zip(names, ICONS):
        if not name:
            continue
        art = cv2.imread(gift_catalog.gift_info(name)["path"])
        art = cv2.resize(art, None, fx=1.155, fy=1.155)
        h, w = art.shape[:2]
        canvas[cy - h // 2:cy - h // 2 + h, cx - w // 2:cx - w // 2 + w] = art
    if frame is not None:
        y = SG.ROWS_Y[frame]
        cv2.rectangle(canvas, (1166, y - 70), (1755, y + 75), (20, 160, 250), 7)
    if scale != 1.0:
        canvas = cv2.resize(canvas, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    def shot(region=(0, 0, 1920, 1080)):
        x, y, w, h = [int(round(v * scale)) for v in region]
        return canvas[y:y + h, x:x + w].copy()
    return shot


def test_the_listed_gifts_are_read_by_their_art(monkeypatch):
    monkeypatch.setattr(SG.time, "sleep", lambda s: None)
    for i, (keyword, names) in enumerate(SG.STARTER_GIFTS.items()):
        order = (names[2], names[0], names[1])               # the game reorders them now and then
        scale = (1.0, 1366 / 1920, 1280 / 1920)[i % 3]
        monkeypatch.setattr(SG, "screenshot", _screen_of(order, scale))
        assert SG.listed() == list(order), (keyword, scale)
    assert SG.keyword_listed() == "Blunt"
    assert [SG.find_row(n) for n in names] == [1, 2, 0]
    monkeypatch.setattr(SG, "screenshot", _screen_of(()))
    assert SG.listed() == [None] * 3 and SG.keyword_listed() == ""
    assert SG.find_row("Torn Bandolier", tries=2) is None


def test_a_row_that_does_not_read_is_known_by_the_other_two(monkeypatch):
    monkeypatch.setattr(SG.time, "sleep", lambda s: None)
    monkeypatch.setattr(SG, "screenshot", _screen_of(("Stone Tomb", None, "Old Wooden Doll")))
    assert SG.keyword_listed() == "Poise"
    assert SG.find_row("Cigarette Holder") == 1
    assert SG.find_row("Torn Bandolier", tries=2) is None
    # One gift of a keyword is not its list: it may be drawing in.
    monkeypatch.setattr(SG, "screenshot", _screen_of(("Stone Tomb", None, None)))
    assert SG.keyword_listed() == "" and SG.find_row("Cigarette Holder", tries=2) is None


def test_a_chosen_row_is_told_by_its_frame(monkeypatch):
    names = SG.STARTER_GIFTS["Poise"]
    for scale in (1.0, 1280 / 1920):
        for row in range(3):
            monkeypatch.setattr(SG, "screenshot", _screen_of(names, scale, frame=row))
            assert [SG.row_taken(i) for i in range(3)] == [i == row for i in range(3)]
    monkeypatch.setattr(SG, "screenshot", _screen_of(names))
    assert not any(SG.row_taken(i) for i in range(3))


def test_the_run_settings_and_the_overlay_carry_the_pick():
    from gui_v2 import run_summary as R
    from gui_v2.run_config import HOLLOW_LABEL, SAIKAI_LABEL, build_settings
    assert build_settings({"starter_gift": "Fiery Down"})["starter_gift"] == "Fiery Down"
    assert build_settings({})["starter_gift"] == ""
    md = {"starter_gift": "Stone Tomb"}
    hollow_md = {**md, "custom_run": True, "custom_strategy": HOLLOW_LABEL}
    bare_hollow = {"custom_run": True, "custom_strategy": HOLLOW_LABEL}
    assert dict(R.md_summary(md)[0][1])["Starter gift"] == "Poise: Stone Tomb"
    assert dict(R.md_summary({})[0][1])["Starter gift"] == "The usual pick for the team's keyword"
    saikai = dict(R.md_summary({"custom_run": True, "custom_strategy": SAIKAI_LABEL,
                                "saikai_status": "Sinking"})[0][1])
    assert saikai["Starter gift"] == "Sinking: Red Order (the usual pick)"
    hollow = R.md_summary(hollow_md)
    assert dict(hollow[0][1])["Starter gift"] == "Poise: Stone Tomb"      # the pick, not the run's own
    assert dict(R.md_summary(bare_hollow)[0][1])["Starter gift"] == "Pierce: Torn Bandolier (the run's own)"
    def market(m):
        return next(dict(rows)["Market"] for _t, rows in R.md_summary(m)
                    if "Market" in dict(rows))
    markets = [market(m) for m in (bare_hollow, hollow_md)]
    assert markets[0].startswith("Enhances Torn Bandolier on floor 1, then heals, then goes for Poise Rock")
    assert markets[1].startswith("Heals, then goes for Poise Rock")
    assert R.md_gifts(md)[0] == {"caption": "STARTER GIFT", "named": True, "names": ["Stone Tomb"]}
    assert R.md_gifts({})[0]["caption"] == "GIFT SEARCH"
    assert R.md_gifts(bare_hollow)[0] == {"caption": "STARTER GIFT", "named": True,
                                          "names": ["Torn Bandolier"]}
    assert R.md_gifts(hollow_md)[0]["names"] == ["Stone Tomb"]
