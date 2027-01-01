# SPDX-License-Identifier: GPL-3.0-or-later
"""The window's page and the settings file say the same thing in two ways:
what is translated for the page and back must come out unchanged."""

import json
import random
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from gui_v2 import presets, settings, themes
from gui_v2 import web_state as W
from gui_v2.run_config import _MARKET_MODES, RUN_SLOTS
from wbcore.market_catalog import MARKET_ACTIONS, load_market_catalog

_app = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parents[1]


def copy(x):
    return json.loads(json.dumps(x))


@pytest.fixture(scope="module")
def pages():
    from gui_v2.luxcavation_page import LuxcavationPage
    from gui_v2.mirror_dungeon_page import MirrorDungeonPage
    from gui_v2.settings_page import SettingsPage
    from tests.conftest import destroy
    out = MirrorDungeonPage(), SettingsPage(), LuxcavationPage()
    yield out
    destroy(*out)


@pytest.fixture
def md(pages):
    page = pages[0]
    settings.save_section("mirror", copy(page._defaults))
    page._restore_state()
    return page


def there_and_back(md):
    state = copy(md.state())
    page = copy(W.mirror_to_page(state))
    assert copy(W.page_to_mirror(page, state)) == state
    assert copy(W.tidy_mirror(page)) == page
    # Looked into as a saved config it reads the same as in effect.
    whole = copy(W.complete_mirror(state, md._defaults))
    assert copy(W.mirror_to_page(whole)) == page


def test_a_fresh_install(md):
    there_and_back(md)


@pytest.mark.parametrize("key", [p["key"] for p in presets.PRESETS])
def test_each_preset(md, key):
    assert presets.apply(key, md._defaults)
    md._restore_state()
    there_and_back(md)


def shuffled(md, seed):
    """Settings a player could have made on the page, by chance."""
    from gui_v2.mirror_dungeon_page import _pack_search_names_for_floor
    r = random.Random(seed)
    gifts = sorted(load_market_catalog())
    run = r.choice([None, *RUN_SLOTS])
    if run:
        md._custom_strategy.set_selected(run)
        md._custom_run.setChecked(True)
    md._on_hard_switch(r.randint(1, 5), True)
    was = copy(md.state())
    page = copy(W.mirror_to_page(was))
    for mode in _MARKET_MODES:
        if r.random() < .5:
            page["tags"][mode] = r.sample(gifts, r.randint(0, 5))
    for once, twice in (("keep_sell", "sell"), ("enhance1", "enhance2")):
        page["tags"][twice] = [g for g in page["tags"][twice]
                               if g not in page["tags"][once]]
    for floor in W.FLOORS:
        if r.random() < .4:
            page["ftags"][floor] = {
                m: r.sample(gifts, 2) if m in ("buy", "fuse") else []
                for m in _MARKET_MODES}
        for step in W.FLOOR_STEPS.values():
            page["fsteps"][floor][step] = r.choice(["On", "Off", "Default"])
        page["swapF"][floor] = r.random() < .7
        page["forfeit"][floor] = r.random() < .2
        pool = list(md._floor_packs._chips[int(floor)])
        picked = r.sample(pool, 5)
        page["packs"][floor] = {**{k: "priority" for k in picked[:2]},
                                **{k: "avoid" for k in picked[2:]}}
        if r.random() < .4:
            page["search"][floor] = {"on": r.random() < .7, "pack": W._search_key(
                r.choice(list(_pack_search_names_for_floor(int(floor)))))}
    page["packs"]["0"] = {
        k: r.choice(["priority", "avoid"])
        for k in r.sample(list(md._floor_packs._global_chips), 4)}
    for swap in page["sw"].values():
        swap["on"] = r.random() < .4
        r.shuffle(swap["order"])
        swap["n"] = {k: r.randint(0, 4) for k in swap["n"]}
    page["order"] = [r.choice(list(MARKET_ACTIONS)).capitalize()
                     for _ in range(r.randint(0, 6))]
    for k in ("winrate", "altf4", "bank_last", "last_card"):
        page["beh"][k] = r.random() < .5
    page["beh"]["pack_refreshes"] = r.randint(0, 99)
    page["beh"]["bonuses"] = r.randint(0, 3)
    page["beh"]["retry_count"] = r.randint(0, 99)
    page["buy"] = {"refresh": r.randint(0, 20), "until": r.random() < .5,
                   "fuel": r.random() < .5, "own": r.random() < .5}
    page["steps"] = {name: r.random() < .8 for name in page["steps"]}
    page["grace"] = {name: r.randint(0, 3) for name in page["grace"]}
    r.shuffle(page["cards"])
    page["loop"], page["runs"] = r.random() < .2, r.randint(1, 99)
    page["teams"] = [
        {"name": f"t{i}", "kw": r.sample(["Burn", "Bleed", "Gluttony", "Slash"],
                                         r.randint(1, 2)),
         "as": r.choice(["", "", "The Index", "Mirror Dun."])}
        for i in range(r.randint(1, 4))]
    return page, was


@pytest.mark.parametrize("seed", range(12))
def test_what_is_set_on_the_page_is_what_the_older_pages_read(md, seed):
    page, was = shuffled(md, seed)
    section = copy(W.page_to_mirror(page, was))
    settings.save_section("mirror", section)
    md._restore_state()
    got = copy(md.state())
    assert got == section
    wrong = W.differing(copy(W.tidy_mirror(page)), copy(W.mirror_to_page(got)))
    if W.slot_of(got) == "normal":
        wrong.pop("tags", None)     # other teams bring other starter tags
    assert wrong == {}


def test_settings_and_theme(pages):
    page = pages[1]
    state = copy(page.state())
    shown = copy(W.settings_to_page(state, themes.current_theme()))
    assert copy(W.page_to_settings(shown, state)) == state
    theme = themes.current_theme()
    assert all(W.page_to_theme(shown)[k] == v for k, v in theme.items())


def test_the_old_default_colours_are_the_pages_own():
    shown = W.theme_to_page({"preset": "WorkerBee Yellow",
                             "accent": themes.DEFAULT_ACCENT,
                             "background": themes.DEFAULT_BG,
                             "text": themes.DEFAULT_TEXT})
    assert (shown["accent"], shown["bg"], shown["text"]) == (
        "#FFD23F", "#161412", "#FFF6D8")


def test_a_custom_team_counts_as_set_up_when_it_was_set_by_hand(pages):
    state = copy(pages[1].state())
    run = next(iter(state["custom_teams"]))
    state["custom_teams"][run].update(configured=False, order=["Faust", "Gregor"])
    shown = copy(W.settings_to_page(state, {}))
    team = shown["teams"][run]
    team["order"].reverse()
    team["set"] = True                             # the page marks every change on the card
    after = W.page_to_settings(shown, state)
    assert after["custom_teams"][run]["configured"] is True
    assert not state["custom_teams"][run]["configured"]
    # A preset writes the card without setting it up, as in the older window.
    state["custom_teams"][run]["configured"] = True
    team["set"] = False
    assert W.page_to_settings(shown, state)["custom_teams"][run]["configured"] is False
    del team["set"]                                # not said: what it was, or a change
    assert W.page_to_settings(shown, state)["custom_teams"][run]["configured"] is True


def test_a_preset_applied_on_the_page_leaves_its_team_to_be_set_up():
    source = (ROOT / "gui_v2/web/src/state.js").read_text(encoding="utf-8")
    apply = source[source.index("function apply(key)"):source.index("/* lists that can be put")]
    assert "S.set.teams[p.run]={" in apply and "set:false" in apply


def test_luxcavation_and_the_queue(pages):
    from gui_v2.scheduler_page import SchedulerPage
    state = copy(pages[2].state())
    assert copy(W.page_to_lux(copy(W.lux_to_page(state)), state)) == state
    tasks = [SchedulerPage._coerce({"type": kind}) for kind in W.TASKS]
    shown = W.queue_to_page(tasks)
    assert [q["type"] for q in shown] == list(W.TASKS.values())
    assert W.page_to_queue(shown) == tasks


def test_a_loop_keeps_the_count_the_page_had(md):
    md.state()
    page = copy(W.mirror_to_page(dict(copy(md.state()), run_count=W.LOOP)))
    assert page["loop"] is True
    # The count typed before is the page's to remember.
    assert "runs" not in page
