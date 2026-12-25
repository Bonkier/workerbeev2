# SPDX-License-Identifier: GPL-3.0-or-later
"""A team is picked by what it is called in the game. That is its keyword,
or any other name its Edit Team Name window has."""
import copy
import itertools

import cv2
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from gui_v2 import run_config as RC
from gui_v2 import run_summary as RS
from gui_v2 import settings
from gui_v2 import web_state as W
from gui_v2.run_setup import keep_for_others
from tests.conftest import destroy
from wbcore import battle as BT
from wbcore import bot as B
from wbcore import lux as L
from wbcore import team_names as T
from wbcore.utils import params as p
from wbcore.utils import utils as U
from wbcore.utils.paths import PTH

_app = QApplication.instance() or QApplication([])
_RUNS = {RC.SAIKAI_LABEL: "Poise", RC.HOLLOW_LABEL: "Poise", RC.MAO_LABEL: "Rupture"}


# --- the names ------------------------------------------------------------
def test_every_name_has_its_two_pictures():
    keys = [T.key(name) for name in T.NAMES]
    assert len(T.NAMES) == len(set(keys)) == 62
    assert [name for name, k in zip(T.NAMES, keys)
            if not {f"{k}_team", f"{k}_current"} <= set(PTH)] == []
    assert (T.key("Öufi"), T.key("Walp. Night"), T.key("E.G.O Gear")) == (
        "oufi", "walp_night", "e_g_o_gear")
    for name in T.NAMES:
        tile, head = (cv2.imread(PTH[f"{T.key(name)}_{kind}"]) for kind in ("team", "current"))
        assert tile.shape[1] <= 142 and head.shape[1] <= 190, name



# --- picking the team -----------------------------------------------------
class _Display:
    width = 1920

    def __init__(self):
        self.canvas = np.full((1080, 1920, 3), 24, np.uint8)
        self.clicks, self.scrolls = [], []

    def paste(self, name, x, y):
        img = cv2.imread(PTH[name])
        h, w = img.shape[:2]
        self.canvas[y:y + h, x:x + w] = img

    def tile(self, name, n):
        """A name in the middle of the n-th tile of the list."""
        h, w = cv2.imread(PTH[f"{T.key(name)}_team"]).shape[:2]
        self.paste(f"{T.key(name)}_team", 196 - w // 2, 477 + 54 * n - h // 2)

    def headline(self, name):
        self.canvas[165:215, 330:530] = 24
        self.paste(f"{T.key(name)}_current", 337, 174)

    def screenshot(self, region):
        """This part of a window that is `width` wide."""
        x, y, w, h = (int(v) for v in region)
        img = cv2.resize(self.canvas, (self.width, self.width * 9 // 16),
                         interpolation=cv2.INTER_AREA) if self.width != 1920 else self.canvas
        return img[y:y + h, x:x + w].copy()

    def center(self, box):
        x, y, w, h = box
        return x + w // 2, y + h // 2

    def scroll(self, n):
        self.scrolls.append(n)

    getActiveWindowTitle = staticmethod(lambda: "LimbusCompany")
    get_position = staticmethod(lambda: (0, 0))
    moveTo = click = dragTo = staticmethod(lambda *a, **k: None)
    ImageNotFoundException = U.gui.ImageNotFoundException


@pytest.fixture
def screen(monkeypatch):
    display = _Display()
    U._reset_pipeline_cache()
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1920, 1080))
    monkeypatch.setattr(p, "TEAM", ["POISE"])
    monkeypatch.setattr(p, "TEAM_NAME", "")
    monkeypatch.setattr(p, "NAME_ORDER", 0)
    monkeypatch.setattr(p, "DUPLICATES", False)
    monkeypatch.setattr(U, "gui", display)
    monkeypatch.setattr(BT, "gui", display)
    monkeypatch.setattr(BT, "win_moveTo", lambda *a, **k: None)
    monkeypatch.setattr(BT, "win_click", lambda at, *a, **k: display.clicks.append(tuple(at)))
    monkeypatch.setattr(BT, "wait_still", lambda *a, **k: True)
    monkeypatch.setattr(BT, "wait_while_condition", lambda c, **k: not c())
    monkeypatch.setattr(BT.time, "sleep", lambda s: None)
    yield display
    U._reset_pipeline_cache()


@pytest.mark.parametrize("name", T.NAMES)
def test_a_team_is_found_by_its_name(screen, monkeypatch, name):
    others = [n for n in ("H Corp.", "Seven", "Heishou", "Slash", "The Pinky") if n != name]
    lines = [*others[:3], name, others[3]]
    for n, line in enumerate(lines):
        screen.tile(line, n)
    monkeypatch.setattr(p, "TEAM_NAME", name)
    BT.select_team()
    (x, y), = screen.clicks
    assert abs(x - 196) <= 3 and abs(y - (477 + 54 * lines.index(name))) <= 3


@pytest.mark.parametrize("width", [1920, 1280])
@pytest.mark.parametrize("shown", T.NAMES)
def test_a_tile_and_a_headline_say_one_name(screen, monkeypatch, shown, width):
    """SHI is in SLASH, OUFI nearly in BLOODFIEND, and five Corps. are one
    letter apart: none of them passes for another."""
    monkeypatch.setattr(p, "WINDOW", (0, 0, width, width * 9 // 16))
    screen.width = width
    screen.tile(shown, 2)
    screen.headline(shown)
    names = T.NAMES if width == 1920 else [n for n in T.NAMES if len(n) < 8]
    assert [n for n in names if BT._team_tiles(n)] == [n for n in names if n == shown]
    assert [n for n in names if BT._team_is_set(n)] == [n for n in names if n == shown]


def test_a_team_with_several_tags_goes_by_those_in_sight(screen):
    screen.paste("burn_team", 128, 520)
    screen.paste("shi_team", 180, 520)
    assert [n for n in T.NAMES if BT._team_tiles(n)] == ["Burn", "Shi"]


def test_a_team_without_a_name_of_its_own_goes_by_its_keyword(screen):
    screen.tile("Slash", 0)
    screen.tile("Poise", 3)
    BT.select_team()
    assert len(screen.clicks) == 1 and abs(screen.clicks[0][1] - 639) <= 3


@pytest.mark.parametrize("name", ["Rupture", "The Pequod", "N Corp."])
def test_the_team_that_is_set_already_is_not_looked_for(screen, monkeypatch, name):
    screen.headline(name)
    monkeypatch.setattr(p, "TEAM_NAME", name)
    BT.select_team()
    assert not screen.clicks and not screen.scrolls
    # H Corp. looks like N Corp., but it's another team.
    screen.headline("H Corp.")
    screen.tile(name, 2)
    BT.select_team()
    assert len(screen.clicks) == 1


def test_a_name_nobody_has_is_said(screen, monkeypatch, caplog):
    screen.tile("Poise", 1)
    monkeypatch.setattr(p, "TEAM_NAME", "Sisyphe")
    with caplog.at_level("WARNING"):
        BT.select_team()
    assert not screen.clicks and 'No team called "Sisyphe"' in caplog.text


# --- from the settings to the run ------------------------------------------
@pytest.mark.parametrize("run", _RUNS)
def test_a_custom_run_keeps_its_keyword_under_another_name(run):
    own, status = _RUNS[run], RC.RUN_SLOTS[run] + "_status"
    md = {"custom_run": True, "custom_strategy": run, "difficulty": "Hard"}
    team = lambda name: RC.build_md_run({**md, status: name}, {}, {})[1][0]
    first = lambda t: RC._STATUS_ORDER[t["affinity"][0]]
    assert (first(team(None)), team(None)["name"]) == (own, own)
    assert (first(team("Burn")), team("Burn")["name"]) == ("Burn", "Burn")
    for name in ("The Pequod", "Slash", "Mirror Dun.", "Envy"):
        assert (first(team(name)), team(name)["name"]) == (own, name)
        assert team(name)["affinity"] == team(None)["affinity"]
    assert team("Nobody")["name"] == own


def test_a_team_of_the_rotation_can_have_a_name_of_its_own():
    md = {"teams": [{"name": "A", "affinities": ["Wrath", "Burn"]},
                    {"name": "B", "affinities": ["Burn"], "ingame": "Mirror Dun."},
                    {"name": "C", "affinities": ["Slash"], "ingame": "gone"}]}
    teams = RC.build_md_run(md, {}, {})[1]
    assert [t["name"] for t in teams.values()] == ["Burn", "Mirror Dun.", "Slash"]


def test_luxcavation_can_have_one_for_each_kind():
    lux = {"exp_team": "Slash", "exp_name": "EXP Lux.", "thd_team": "Gloom", "thd_name": ""}
    name = lambda mode: next(iter(RC.build_lux_run(mode, lux, {}, {})[2].values()))["name"]
    assert (name("exp"), name("thread")) == ("EXP Lux.", "Gloom")
    rows = lambda mode: {k: v for _, l in RS.lux_summary(mode, lux) for k, v in l}
    assert rows("exp")["Team"] == "Slash, called EXP Lux. in the game"
    assert rows("thread")["Team"] == "Gloom"


def test_the_bot_takes_the_name_along(monkeypatch):
    for kept in ("TEAM", "TEAM_NAME", "NAME_ORDER", "DUPLICATES", "GIFTS", "SELECTED",
                 "SWAP_EXCLUDE", "PRIORITY_INPUT", "AVOID_INPUT", "PICK", "IGNORE", "PICK_ALL"):
        monkeypatch.setattr(p, kept, copy.copy(getattr(p, kept)))
    md = {"teams": [{"name": "B", "affinities": ["Burn"], "ingame": "The Index"}]}
    B.set_team(0, RC.build_md_run(md, {}, {})[1], [])
    assert (p.TEAM, p.TEAM_NAME) == (["BURN"], "The Index")
    L.team_setup(RC.build_lux_run("exp", {"exp_team": "Blunt", "exp_name": "Liu"}, {}, {})[2], 0)
    assert (p.TEAM, p.TEAM_NAME) == (["BLUNT"], "Liu")


def test_runs_share_a_team_when_it_has_the_same_name():
    run = lambda label, slot, name: RC.build_md_run(
        {"custom_run": True, "custom_strategy": label, slot + "_status": name,
         "mao_exclude": ["Faust", "Outis"]}, {}, {})[1]
    mao = run(RC.MAO_LABEL, "mao", "Heishou")
    for name, same in (("Heishou", True), ("Rupture", False)):
        hollow = run(RC.HOLLOW_LABEL, "hollow", name)
        before = list(hollow[0]["swap_exclude"])
        keep_for_others(hollow, [mao])
        assert (hollow[0]["swap_exclude"] != before) is same


# --- the pages --------------------------------------------------------------
@pytest.fixture
def pages():
    from gui_v2.luxcavation_page import LuxcavationPage
    from gui_v2.mirror_dungeon_page import MirrorDungeonPage
    from gui_v2.settings_page import SettingsPage
    made = MirrorDungeonPage(), SettingsPage(), LuxcavationPage()
    yield made
    destroy(*made)


def test_the_names_survive_the_page_and_the_settings(pages):
    md, own, lux = pages
    state = md.state()
    state["teams"] = [{"name": "A", "affinities": ["Glut.", "Burn"], "ingame": "Le Noir"},
                      {"name": "B", "affinities": ["Slash"]}]
    page = W.mirror_to_page(state)
    assert [t["as"] for t in page["teams"]] == ["Le Noir", ""]
    assert W.page_to_mirror(page, state)["teams"] == state["teams"]
    settings.save_section("mirror", W.page_to_mirror(page, state))
    md._restore_state()
    assert md.state()["teams"] == state["teams"]

    app = own.state()
    app["custom_teams"]["Hollow"]["keyword"] = "The House of Spiders"
    settings.save_section("app_settings", app)
    own._restore_state()
    assert own.custom_teams_config()["hollow_status"] == "The House of Spiders"

    shown = W.lux_to_page(lux.state())
    assert (shown["EXP"]["name"], shown["Thread"]["name"]) == ("", "")
    shown["EXP"]["name"], shown["Thread"]["name"] = "EXP Lux.", "Thread Lux."
    settings.save_section("lux", W.page_to_lux(shown, lux.state()))
    lux._restore_state()
    assert (lux.state()["exp_name"], lux.state()["thd_name"]) == ("EXP Lux.", "Thread Lux.")
    # A page or a config from before the names.
    for side in shown.values():
        if isinstance(side, dict):
            side.pop("name")
    settings.save_section("lux", {k: v for k, v in W.page_to_lux(shown, lux.state()).items()
                                  if not k.endswith("_name")})
    lux._restore_state()
    assert (lux.state()["exp_name"], lux.state()["thd_name"]) == ("", "")


def test_the_older_windows_dialog_has_every_name():
    from gui_v2.mirror_dungeon_page import TeamEditDialog
    team = {"name": "A", "affinities": ["Burn"], "ingame": "Testing"}
    box = TeamEditDialog(team)
    assert box.team() == team
    assert [box._ingame.itemText(i) for i in range(1, box._ingame.count())] == list(T.NAMES)
    box._ingame.setCurrentIndex(0)
    assert box.team() == {"name": "A", "affinities": ["Burn"]}
    destroy(box)


def test_the_summary_says_the_name_and_keeps_the_usual_gift():
    md = {"custom_run": True, "custom_strategy": RC.SAIKAI_LABEL, "saikai_status": "The Ring"}
    rows = {k: v for _, l in RS.md_summary(md) for k, v in l}
    assert rows["Team name"] == "The Ring" and rows["Starter gift"].startswith("Poise: ")


def test_the_page_offers_the_names_of_the_bots_table():
    import json
    import re
    from pathlib import Path
    page = (Path(RC.__file__).parent / "web/index.html").read_text(encoding="utf-8")
    shown = json.loads(re.search(r'"names": ?(\[\[.*?\]\]\])', page).group(1))
    assert [(g, tuple(names)) for g, names in shown] == list(T.GROUPS)
    assert list(itertools.chain(*(n for _, n in shown))) == list(T.NAMES)
