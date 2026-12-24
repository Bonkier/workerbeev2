# SPDX-License-Identifier: GPL-3.0-or-later
"""A scheduled Mirror Dungeon task may name a preset or a saved config: it
plays what applying or loading that one would have played, and leaves the
pages alone."""
import copy
import types

import pytest
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

from gui_v2 import presets, run_setup, settings
from gui_v2 import run_coordinator as RC
from gui_v2 import web_state as W
from gui_v2.run_config import build_md_run
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])


@pytest.fixture
def pages():
    from gui_v2.mirror_dungeon_page import MirrorDungeonPage
    from gui_v2.settings_page import SettingsPage
    made = []

    def make():
        made.extend((MirrorDungeonPage(), SettingsPage()))
        return made[-2:]

    yield make
    destroy(*made)


def built(own):
    """The run of a setup, in a form two of them can be compared in: the order
    of the avoided packs and a floor's place numbers mean nothing by
    themselves."""
    _, teams, options, hard = copy.deepcopy(
        build_md_run(own["md"], own["sinners"], own["exclude"]))
    for team in teams.values():
        packs, places = team["priority"]
        for floor in range(1, 6):
            order = sorted((at[floor], pack) for pack, at in places.items()
                           if isinstance(at, dict) and floor in at)
            for i, (_, pack) in enumerate(order):
                places[pack][floor] = i
        team["avoid"] = sorted(team["avoid"][0]), {
            pack: sorted(on) if isinstance(on, (list, set, tuple)) else on
            for pack, on in team["avoid"][1].items()}
    options["market_gifts"] = {k: v for k, v in options["market_gifts"].items() if v}
    return teams, options, hard


def as_on_the_pages(md, own):
    return {"md": {**md.state(), **own.custom_teams_config()},
            "sinners": own.sinner_selection(), "exclude": own.sinner_exclusion()}


def test_what_a_task_can_play(pages):
    settings.save_config("Mine")
    keys = [key for key, _ in run_setup.choices()]
    assert keys[0] == "" and keys[-1] == "saved:Mine"
    assert keys[1:-1] == ["preset:" + p["key"] for p in presets.PRESETS]
    assert run_setup.name_of("saved:Mine") == "Mine"
    assert run_setup.name_of("preset:hollow") == presets.get("hollow")["title"]
    assert run_setup.name_of("") == run_setup.PAGE_NAME


@pytest.mark.parametrize("key", [p["key"] for p in presets.PRESETS])
def test_a_preset_plays_as_if_it_had_been_applied(pages, key):
    md, own = pages()
    before = copy.deepcopy(md.state())
    task = run_setup.find("preset:" + key, md._defaults, own.state())
    assert md.state() == before and not settings.load_section("mirror")
    assert presets.apply(key, md._defaults)
    assert built(task) == built(as_on_the_pages(*pages()))


def test_a_saved_config_plays_as_if_it_had_been_loaded(pages):
    md, own = pages()
    presets.apply("mao", md._defaults)
    app = settings.load_section("app_settings")
    app["custom_teams"]["Hard Mao"].update(order=["Outis", "Faust"], exclude=["Outis"],
                                           configured=True)
    app.update(mouse_speed=170, advanced={"skip_ego_battle": True}, monitor=1)
    settings.save_section("app_settings", app)
    settings.save_config("My Mao")
    settings.save_section("mirror", {})
    settings.save_section("app_settings", {"mouse_speed": 90, "advanced": {"debug_matches": True}})
    now = settings.load_section("app_settings")
    task = run_setup.find("saved:My Mao", md._defaults, now)
    assert task["md"]["mao_order"] == ["Outis", "Faust"]
    # The run's pace comes with the config, what belongs to this PC does not.
    assert task["app"]["mouse_speed"] == 170 and "monitor" not in task["app"]
    assert task["app"]["advanced"] == {"debug_matches": True, "skip_ego_battle": True}
    assert settings.load_config("My Mao")
    assert built(task) == built(as_on_the_pages(*pages()))


def test_a_team_set_up_by_hand_is_used_for_its_preset(pages):
    md, own = pages()
    app = own.state()
    app["custom_teams"]["Hollow"].update(keyword="Rupture", configured=True)
    assert run_setup.find("preset:hollow", md._defaults, app)["md"]["hollow_status"] == "Rupture"
    app["custom_teams"]["Hollow"]["configured"] = False
    assert run_setup.find("preset:hollow", md._defaults, app)["md"]["hollow_status"] == \
        presets.default_team("Hollow")["keyword"]


def test_a_config_that_is_gone(pages):
    md, own = pages()
    assert run_setup.find("saved:Gone", md._defaults, own.state()) is None
    assert run_setup.find("preset:gone", md._defaults, own.state()) is None


# --- the queue ----------------------------------------------------------

class _Controller:
    def __init__(self):
        self.started = []

    def is_running(self):
        return False

    def start_run(self, **run):
        self.started.append(run)

    def stop(self):
        pass


class _Coord(QObject):
    """RunCoordinator's scheduler on a bare object: building the real one
    would register global hotkeys."""
    state_changed = Signal()

    def __init__(self, md, own):
        super().__init__()
        self._ui, self._controller = QWidget(), _Controller()
        self._md, self._settings, self._scheduler = md, own, None
        self._wait_timer = QTimer(self)
        self._sched_queue, self._sched_idx, self._sched_active = [], 0, False
        self.said = []

    def _on_warning(self, text):
        self.said.append(text)

    def _settle(self):
        pass

    def _discord_notify(self, *a, **k):
        pass


for _name in ("_scheduler_start", "_scheduler_done", "_sched_run_current", "_sched_advance",
              "_sched_run_md", "_task_setup", "_teams_of_other_tasks", "_md_state",
              "_inject_global_settings", "_SCHED_LABELS"):
    setattr(_Coord, _name, getattr(RC.RunCoordinator, _name))


@pytest.fixture
def coord(pages):
    c = _Coord(*pages())
    yield c
    destroy(c._ui, c)


def md_task(config="", runs=1):
    return {"type": "md", "enabled": True, "runs": runs, **({"config": config} if config else {})}


def test_hollow_then_mao_then_hollow(coord):
    coord._scheduler_start([md_task("preset:hollow"), md_task("preset:mao", 2),
                            md_task("preset:hollow")])
    for _ in range(2):
        coord._sched_advance()
    runs = coord._controller.started
    assert [r["count"] for r in runs] == [1, 2, 1]
    assert [r["settings"].get("custom_strategy") or r["settings"].get("strategy")
            for r in runs][0] == [r["settings"].get("custom_strategy")
                                  or r["settings"].get("strategy") for r in runs][2]
    assert runs[0]["teams"] == runs[2]["teams"] != runs[1]["teams"]
    assert not coord.said and not settings.load_section("mirror")


def test_runs_with_the_same_team_leave_each_others_sinners_alone(coord):
    """The max-energy swap changes the team in the game for good, so a Hollow
    run must not trade away the four a Hard Mao run needs later."""
    app = coord._settings.state()
    app["custom_teams"]["Hollow"].update(keyword="Rupture", configured=True)
    settings.save_section("app_settings", app)
    coord._settings._restore_state()
    alone = run_setup.find("preset:mao", coord._md._defaults, coord._settings.state())
    needed = set(build_md_run(alone["md"], alone["sinners"], alone["exclude"])[1][0]["swap_exclude"])
    coord._scheduler_start([md_task("preset:hollow"), md_task("preset:mao")])
    assert needed <= set(coord._controller.started[0]["teams"][0]["swap_exclude"])
    # Another team in the game is nobody's business.
    app["custom_teams"]["Hollow"].update(keyword="Poise")
    settings.save_section("app_settings", app)
    coord._settings._restore_state()
    coord._sched_active = False
    coord._scheduler_start([md_task("preset:hollow"), md_task("preset:mao")])
    assert not needed <= set(coord._controller.started[1]["teams"][0]["swap_exclude"])


def test_a_task_without_a_config_plays_the_pages(coord):
    presets.apply("mao", coord._md._defaults)
    coord._md._restore_state()
    coord._scheduler_start([md_task(runs=3)])
    run, = coord._controller.started
    assert run["count"] == 3 and run["hard"]
    assert run["teams"][0]["affinity"] == [3]


def test_a_config_that_was_deleted_is_skipped_and_said(coord, caplog):
    coord._scheduler_start([md_task("saved:Gone"), md_task("preset:mao")])
    assert len(coord._controller.started) == 1
    said, = coord.said
    assert said.startswith("Scheduler: ") and '"Gone"' in said


def test_a_notice_of_the_scheduler_takes_no_focus(monkeypatch):
    shown = []
    monkeypatch.setattr(RC, "show_advisory", lambda ui, text, title: shown.append((title, text)))
    monkeypatch.setattr(RC, "show_notice", lambda *a, **k: shown.append("box"))
    me = types.SimpleNamespace(_ui=None, _discord_notify=lambda *a, **k: None,
                               _play_alert=lambda *a: None)
    RC.RunCoordinator._on_warning(me, "Scheduler: the config is gone.")
    assert shown == [("Scheduler", "The config is gone.")]


# --- both pages show it -------------------------------------------------

def test_the_choice_survives_the_page_and_the_settings_file():
    from gui_v2.scheduler_page import SchedulerPage
    task = SchedulerPage._coerce({"type": "md", "runs": 2, "config": "saved:Mine"})
    assert task["config"] == "saved:Mine"
    shown, = W.queue_to_page([task])
    assert shown["cfg"] == "saved:Mine" and W.page_to_queue([shown]) == [task]
    shown["cfg"] = ""
    assert "config" not in W.page_to_queue([shown])[0]
    # Only a Mirror Dungeon task has one.
    assert "config" not in SchedulerPage._coerce({"type": "exp", "config": "saved:Mine"})


def test_the_older_page_offers_and_shows_it():
    from gui_v2.scheduler_page import SchedulerPage
    settings.save_config("Mine")
    page = SchedulerPage()
    try:
        page._fill_configs()
        assert [page._md_config.itemData(i) for i in range(page._md_config.count())] == \
            [key for key, _ in run_setup.choices()]
        page._md_config.setCurrentIndex(page._md_config.findData("saved:Mine"))
        page._on_add_clicked()
        assert settings.load_section("scheduler")["tasks"][-1]["config"] == "saved:Mine"
    finally:
        destroy(page)
