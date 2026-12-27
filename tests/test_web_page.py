# SPDX-License-Identifier: GPL-3.0-or-later
"""The built page: made from its sources as they are, and naming the same
packs, gifts and cards as the app does."""

import json
import os
import re

import pytest
from PySide6.QtWidgets import QApplication

from gui_v2.settings import SCALES
from gui_v2.web_window import _DOCK, _RAIL
from tools import build_web

_app = QApplication.instance() or QApplication([])
D = build_web.tables()


def flat(shelves) -> list:
    return [g for kw in shelves.values() for tier in kw.values() for g in tier]


def read(name: str) -> str:
    with open(os.path.join(build_web.WEB, name), encoding="utf-8") as f:
        return f.read()


def test_the_page_is_built_from_its_sources():
    built = read("index.html")
    assert built == build_web.page(D, build_web.sprites()), (
        "run tools/build_web.py")


def test_the_page_asks_nothing_of_the_net():
    built = re.sub(r"data:[a-z/0-9+-]+;base64,[A-Za-z0-9+/=]+", "", read("index.html"))
    left = {u for u in re.findall(r"https?://[^\s\"'`)<>]+", built)
            if not u.startswith("http://www.w3.org/")}
    assert not {u for u in left if re.search(
        r"(src|href|import|fetch|url)\s*[=(:]\s*[\"'`]?" + re.escape(u), built)}, left
    assert "@import" not in built and "fetch(" not in built


def test_every_picture_is_there():
    art = json.loads(read("art.js")[len("const ART="):].rstrip().rstrip(";"))
    assert set(D["nart"]) <= set(art["gift"])
    assert {k for pool in (D["pool"], D["npool"]) for f in pool.values() for k in f} <= set(art["pack"])
    assert {g["a"] for g in D["graces"]} == set(art["grace"])
    assert {c[1] for c in D["cards"]} == set(art["card"])
    assert {s[1] for s in D["sinners"]} == set(art["sin"]) == set(art["face"])
    assert all(v for part in art.values() if isinstance(part, dict) for v in part.values())


def test_the_basic_page_keeps_runs_and_configs_apart():
    """Run count and configs stood right under the runs and looked like a part of them."""
    src = read("src/pages1.js")
    page = src[src.index("function vBasic()"):src.index("const cfgList=")]
    frames = [c.split("$")[0] for c in re.findall(r'class="([^"]*\bbox\b[^"]*)"', page)]
    assert frames == ["box", "who box", "box", "box cfgs"]
    assert re.findall(r"<h3>([\w ]+)</h3>", page) == ["Custom runs", "Runs", "Configs"]


def test_only_the_run_in_use_is_lit():
    """The one on show was, applied or not, so Start seemed to play it."""
    src = read("src/pages1.js")
    page = src[src.index("function vBasic()"):src.index("const cfgList=")]
    assert re.findall(r"\$\{([^{}?]+)\?' (on|ajar)':''\}", page)[:2] == [
        ("p===q", "ajar"), ("S.applied===p.key", "on")]
    assert "'teamset '+s.run" in page               # the settings of the run on show


def test_the_four_numbers_are_in_sight():
    """They stood under the list of runs, out of sight after a few dozen."""
    title, stats = read("src/pages1.js"), read("src/pages3.js")
    assert "<h3>Overall stats</h3>${figs()}" in title
    runs = stats.split("function vRuns")[1].split("const vOverall")
    for page, first in ((runs[0], 'data-scroll="runs"'), (runs[1], 'data-scroll="ov"')):
        assert page.count("${figs()}") == 1
        assert page.index("${figs()}") < page.index(first)


def test_the_cell_of_a_lost_run_can_be_read():
    """Its name was dark on dark up to floor 3, its time light on honey on
    floor 5, and a run without a floor had no cell at all."""
    src, css = read("src/pages1.js"), read("src/style.css")
    assert "Math.min(Math.max(r.floors.length-1,0),4)" in src
    assert "lv<3?'x dry':lv>3?'x brim':'x'" in src
    assert ".cell.dry span{color:#fff6d8" in css
    assert ".cell.brim b{color:inherit}" in css


def test_a_tab_opens_the_page_used_last():
    ui, state = read("src/ui.js"), read("src/state.js")
    assert "${C('tab-'+v,m(n),'go '+openAt(v))}" in ui
    assert "'go '+(WENT.adv||'md-general')" in ui and "WENT[tabOf()]=at" in state


@pytest.mark.parametrize("name", ["del", "gclear", "gstart", "pkclear"])
def test_nothing_is_thrown_away_without_asking(name):
    """All tags or a config were gone with one click, right beside harmless buttons."""
    pages = "".join(read(f"src/pages{i}.js") for i in (1, 2, 3))
    state = read("src/state.js")
    assert f"'ask {name}'" in pages
    if name != "gstart":                            # nothing to lose: no question
        assert not re.search(rf"[,?]'{name}( '\+|')", pages)
    asks = state[state.index("const ASKS="):]
    question = re.search(rf"\b{name}:\(\)=>.*", asks).group(0)
    assert "loss:1" in question and "no:'Back'" in question


def test_playing_in_the_background_warns_before_it_turns_on():
    """In both windows with the same words, and with Keep it off as the button
    that Enter takes."""
    state = read("src/state.js")
    assert "if(p==='set.background'&&!S.set.background){ACT.ask('background');return}" in state
    asks = state[state.index("const ASKS="):]
    question = re.search(r"\bbackground:\{.*?loss:1\}", asks).group(0)
    assert "yes:['Turn on anyway','bgon']" in question and "no:'Keep it off'" in question
    with open(os.path.join(build_web.WEB, "..", "settings_page.py"), encoding="utf-8") as f:
        older = f.read()
    for words in re.findall(r'"([^"]+)"', question):
        assert words in older, words


def test_a_question_about_a_loss_waits_on_back():
    src = read("src/sheets.js")
    assert "a.loss?'loss':'main'" in src and "shut(a.no,a.loss?'main':'')" in src


def test_the_scale_goes_as_far_as_the_window_has_room():
    """The page never has less room than the smallest window gives it, also
    beside a closed column of tabs or above a row of them."""
    src, css, step = read("src/ui.js"), read("src/style.css"), SCALES.step
    assert (f"clamp(Math.floor(Math.min(innerWidth/(960+(beside(S.set.tabs)?SLIM:0)),"
            f"innerHeight/(600+(S.set.tabs==='Bottom'?DOCK:0)))*{100 // step})*{step},"
            f"{SCALES[0]},{SCALES[-1]})") in src
    assert "min-width:960px;min-height:600px" in css
    with open(os.path.join(build_web.WEB, "..", "web_window.py"), encoding="utf-8") as f:
        window = f.read()
    assert "w = 960 +" in window and "h = 600 +" in window
    assert f"SLIM={_RAIL}," in src and f".rail.slim{{width:{_RAIL}px" in css
    row = re.search(r"\n\.dock\{[^}]*height:(\d+)px", css).group(1)
    assert f"DOCK={_DOCK}," in src and int(row) == _DOCK
    side = re.search(r"SIDE=(\d+)", src).group(1)
    assert f".rail{{width:{side}px" in css and "innerWidth/zoom()<960+SIDE" in src
    sizes = re.search(r"const scaleRow=.*?\[0,([\d,]+)\]", src).group(1)
    assert {int(n) for n in sizes.split(",")} <= set(SCALES)


def test_every_size_rule_asks_for_the_room_of_the_page():
    """A rule that asked for the window's size would be wrong at any scale
    but 100%."""
    css = read("src/style.css")
    assert "@media" not in css
    assert not re.findall(r"[\d.]+(?:vh|vw)\b(?!/var\(--z)", css)
    assert "container-type:size" in css and css.count("@container") > 5


def test_the_arrow_keys_bring_a_whole_row_into_view():
    """A row that the edge of a list cuts is hidden, so a button in it was
    chosen without being seen."""
    events, state = read("src/events.js"), read("src/state.js")
    assert "if(best){bring(best);setCur(best)}" in events
    assert "if(e)bring(e);SEE=''" in state
    assert "e.matches(WHOLE)" in events[events.index("const bring="):events.index("function trim()")]


def test_a_run_without_a_row_of_its_own_leaves_room_for_one():
    """Its sinners were drawn bigger than those of the other runs."""
    src = read("src/pages3.js")
    teams = src[src.index("['Custom run teams'"):src.index("['Humanized input'")]
    assert "hl||r==='SAIKAI'?'':' lone'" in teams
    assert teams.count("r==='SAIKAI'?S_(") == teams.count("(hl?pickr(") == 1
    assert "$('.lone~.row',p)" in read("src/ui.js")


def test_the_dungeon_pages_carry_their_own_name():
    src = read("src/ui.js")
    head = src[src.index("const mdHead="):]
    assert "<h1>${jo('Mirror Dungeon')}</h1><span class=\"plate\"" in head


def test_market_gifts():
    from wbcore.market_catalog import MARKET_ACTIONS, load_market_catalog
    assert set(flat(D["shelf"])) == set(load_market_catalog())
    assert {a.lower() for a in D["order"]} <= set(MARKET_ACTIONS)


def test_gift_search():
    from wbcore.gift_catalog import load_catalog
    own = load_catalog()
    own = set(own) if not isinstance(own, dict) else set(own)
    assert set(flat(D["hunt"])) == own


@pytest.mark.parametrize("floor", range(1, 6))
def test_packs_of_a_floor(floor):
    from gui_v2.mirror_dungeon_page import _pack_search_names_for_floor
    from wbcore.utils.paths import FLOORS, HARD_FLOORS
    assert D["pool"][str(floor)] == list(HARD_FLOORS[floor])
    assert D["npool"][str(floor)] == list(FLOORS[floor])
    assert [x[0] for x in D["psearch"][str(floor)]] == list(
        _pack_search_names_for_floor(floor))


def test_packs_avoided_from_the_start():
    from wbcore.utils.paths import BANNED, HARD_BANNED
    assert D["ban"] == list(BANNED) and D["hban"] == list(HARD_BANNED)


def test_graces_cards_and_sinners():
    from gui_v2.mirror_dungeon_page import _CARD_NAMES, _GRACE_NAMES
    from gui_v2.run_config import _SINNER_INDEX
    assert [g["k"] for g in D["graces"]] == list(_GRACE_NAMES)
    assert [c[0] for c in D["cards"]] == list(_CARD_NAMES)
    assert [s[0] for s in D["sinners"]] == list(_SINNER_INDEX)


def test_presets():
    from gui_v2 import presets
    assert [p["key"] for p in D["presets"]] == [p["key"] for p in presets.PRESETS]
    assert [p["name"] for p in D["presets"]] == [p["title"] for p in presets.PRESETS]


def test_the_desc_sheet_and_the_countdown_say_the_same_about_mao():
    from gui_v2.run_config import MAO_LABEL
    from gui_v2.run_summary import md_summary
    said = [value for part in md_summary({"custom_run": True, "custom_strategy": MAO_LABEL})
            for name, value in part[1] if name == "Fights"]
    assert len(said) == 1 and said[0] in read("index.html")
