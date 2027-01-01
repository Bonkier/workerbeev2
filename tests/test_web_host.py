# SPDX-License-Identifier: GPL-3.0-or-later
"""The app behind the window's page: what the page reports is saved and done,
and what changes here reaches the page. The page itself is stood in for."""

import json
import logging
import threading
import types

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from gui_v2 import lang, presets, seasonal, settings, stats, themes, web_data, web_host
from tests.conftest import destroy

_app = QApplication.instance() or QApplication([])


class Page:
    """Hands over what waits in it and keeps what is pushed."""

    def __init__(self):
        self.box, self.got = [], []

    def __call__(self, script, back=None):
        if script == "HOST.take()":
            box, self.box = self.box, []
            back(json.dumps(box))
        else:
            assert script.startswith("HOST.push(") and script.endswith(")")
            self.got.append(json.loads(script[len("HOST.push("):-1]))

    def merged(self) -> dict:
        """Everything pushed since the last look, the later over the earlier."""
        out = {}
        for m in self.got:
            for k, v in m.items():
                if isinstance(v, dict) and isinstance(out.get(k), dict):
                    out[k] = {**out[k], **v}
                else:
                    out[k] = v
        self.got = []
        return out


class Coordinator(QObject):
    state_changed = Signal()

    def __init__(self):
        super().__init__()
        self.run = {"running": "", "scheduler": False, "run": 0, "of": 0,
                    "floor": 0, "pack": "", "phase": ""}
        self.muted, self.paused = [], 0

    def run_state(self):
        return self.run

    def mute_hotkeys(self, on):
        self.muted.append(on)

    def _toggle_pause(self):
        self.paused += 1


@pytest.fixture
def page():
    return Page()


@pytest.fixture
def host(page, tmp_path, monkeypatch):
    monkeypatch.setattr(web_data, "log_path", lambda: str(tmp_path / "game.log"))
    monkeypatch.setattr(stats, "_STATS_PATH", str(tmp_path / "v2_stats.json"))
    level = logging.getLogger().level
    pages = web_host.Pages(page)
    pages.bind(Coordinator())

    def say(*messages):
        page.box += [list(m) for m in messages]
        pages.ring()
        return page.merged()
    pages.say = say
    yield pages
    logging.getLogger().setLevel(level)
    destroy(pages)


@pytest.fixture
def open_page(host):
    """The page has reported and knows everything."""
    host.first = host.say(("hello", ""))
    return host


def mirror(host):
    return json.loads(json.dumps(host._shown))


def set_(host):
    return json.loads(json.dumps(host._sent))


def test_nothing_is_said_before_the_page_reports(host, page):
    host._tell_stats()
    host.rest(True)
    host.rest(False)
    assert page.got == []


def test_the_first_answer_has_everything(open_page):
    first = open_page.first
    assert set(first["part"]) == {"mirror", "set", "lux", "schema", "queue"}
    assert {"plate", "applied", "configs"} <= set(first["s"])
    assert {"version", "runs", "record", "overall", "schema", "lux", "tags",
            "order", "season", "monitors", "fonts", "token"} <= set(first["d"])
    assert first["d"]["version"].startswith("v")
    assert first["s"]["running"] is False


def test_a_setting_is_saved_at_once(open_page):
    m = mirror(open_page)
    m["runs"] = 7
    open_page.say(("state", [1, "mirror", m]))
    assert settings.load_section("mirror")["run_count"] == 7


def test_what_did_not_change_is_not_written(open_page, monkeypatch):
    written = []
    monkeypatch.setattr(web_host, "save_section", lambda k, v: written.append(k))
    open_page.say(("state", [2, "set", set_(open_page)]))
    assert written == []


def test_what_the_rules_change_comes_back(open_page, page):
    """A gift can be sold or kept, not both: the page is told."""
    m = mirror(open_page)
    m["tags"] = {**m["tags"], "sell": ["Golden Urn"], "keep_sell": ["Golden Urn"]}
    open_page.say(("state", [4, "mirror", m]))
    open_page.settle()
    back = page.merged()
    kept = back["part"]["mirror"]["tags"]
    assert not set(kept["sell"]) & set(kept["keep_sell"])
    assert back["at"] == {"mirror": 4}


def test_a_custom_run_brings_its_own_hard_floors(open_page):
    back = open_page.say(("act", [3, "script", "Hollow"]))
    assert back["ack"] == 3
    m = back["part"]["mirror"]
    assert m["custom"] is True and m["script"] == "Hollow" and m["hf"] == 5
    saved = settings.load_section("mirror")
    assert saved["custom_run"] is True and saved["hard_from_floor"] == 5
    back = open_page.say(("act", [4, "script", ""]))
    assert back["part"]["mirror"]["custom"] is False


def test_hard_from_a_floor(open_page):
    back = open_page.say(("act", [3, "diff", "Normal"]))
    assert back["part"]["mirror"]["hf"] == 6
    back = open_page.say(("act", [4, "hard", "3:1"]))
    assert back["part"]["mirror"]["hf"] == 3
    back = open_page.say(("act", [5, "hard", "3:0"]))
    assert back["part"]["mirror"]["hf"] == 4
    back = open_page.say(("act", [6, "hard", "5:0"]))
    assert back["part"]["mirror"]["hf"] == 6


def test_basic_or_advanced_is_kept_for_the_next_start(host):
    """The Mirror Dungeon tab opens the one that was used last."""
    assert host.say(("hello", ""))["adv"] is False
    host.say(("view", "dashboard"), ("view", "settings"))
    assert settings.load_section("md_view") == {}
    host.say(("view", "md-floors"), ("view", "help"))
    assert settings.load_section("md_view") == {"mode": "advanced"}
    assert host.say(("hello", ""))["adv"] is True
    host.say(("view", "md-basic"))
    assert settings.load_section("md_view") == {"mode": "basic"}


def test_a_config_leaves_basic_or_advanced_as_it_is(open_page):
    open_page.say(("view", "md-general"), ("act", [1, "save", "mine"]), ("view", "md-basic"))
    back = open_page.say(("act", [2, "load", "mine"]))
    assert back["s"]["plate"] == "mine"
    assert settings.load_section("md_view") == {"mode": "basic"}


@pytest.mark.parametrize("preset", [p["key"] for p in presets.PRESETS])
def test_a_preset_is_applied(open_page, preset):
    title = next(p["title"] for p in presets.PRESETS if p["key"] == preset)
    back = open_page.say(("act", [1, "apply", preset]))
    assert back["s"]["applied"] == preset and back["s"]["plate"] == title
    assert back["ack"] == 1 and set(back["part"]) >= {"mirror", "set"}
    # Any change after that makes it Custom.
    m = mirror(open_page)
    m["beh"]["skip"] = not m["beh"]["skip"]
    open_page.say(("state", [2, "mirror", m]))
    assert open_page._plate()["applied"] is None


def test_configs_are_saved_loaded_and_deleted(open_page):
    m = mirror(open_page)
    m["runs"] = 5
    back = open_page.say(("state", [1, "mirror", m]), ("act", [2, "save", "mine"]))
    assert [c["n"] for c in back["s"]["configs"]] == ["mine"]
    assert back["s"]["configs"][0]["m"]["runs"] == 5
    assert back["s"]["plate"] == "mine"
    m["runs"] = 9
    open_page.say(("state", [3, "mirror", m]))
    back = open_page.say(("act", [4, "load", "mine"]))
    assert back["part"]["mirror"]["runs"] == 5 and back["s"]["plate"] == "mine"
    back = open_page.say(("act", [5, "del", "mine"]))
    assert back["s"]["configs"] == [] and back["s"]["plate"] != "mine"


def test_a_config_from_another_time_does_not_stop_the_list(open_page):
    settings._save_configs({"old": {"mirror": {"custom_run": 3},
                                    "app_settings": {"custom_teams": [], "mouse_speed": "x"}},
                            "odd": {"mirror": "no"}})
    open_page.say(("act", [1, "save", "new"]))
    assert {c["n"] for c in open_page._configs()} == {"old", "odd", "new"}


def test_a_loaded_config_brings_its_queue(open_page):
    settings.save_section("scheduler", {"tasks": [
        {"id": "a", "type": "wait", "duration": "00:03:00"}]})
    settings.save_config("queued")
    settings.save_section("scheduler", {"tasks": []})
    back = open_page.say(("act", [1, "load", "queued"]))
    assert len(back["part"]["queue"]) == 1


def test_the_scale_is_saved_and_the_window_left_alone(open_page):
    asked = []
    open_page.window_asked.connect(asked.append)
    open_page.say(("state", [1, "set", {**set_(open_page), "scale": 115}]))
    assert settings.layout()["scale"] == 115
    open_page.say(("state", [2, "set", {**set_(open_page), "skip_ego": True}]))
    for wrong in (33, 205, -50, "125", None, True):
        open_page.say(("state", [3, "set", {**set_(open_page), "scale": wrong}]))
    assert settings.layout()["scale"] == 115
    open_page.say(("state", [4, "set", {**set_(open_page), "scale": 0}]))
    assert settings.layout()["scale"] == 0 and not asked


def test_the_place_of_the_tabs_is_saved(open_page):
    told = []
    open_page.laid_out.connect(lambda: told.append(settings.layout()["tabs"]))
    assert (set_(open_page)["tabs"], set_(open_page)["slim"]) == ("Top", False)
    left = {**set_(open_page), "tabs": "Left", "slim": True}
    open_page.say(("state", [1, "set", left]), ("state", [2, "set", left]))
    assert settings.layout() == {"scale": 0, "tabs": "Left", "slim": True, "lang": "Auto"}
    assert told == ["Left"]
    for wrong in ("left", "Middle", "", None, 1, ["Left"]):
        open_page.say(("state", [3, "set", {**left, "tabs": wrong, "slim": wrong or "no"}]))
    assert settings.layout()["tabs"] == "Left" and told == ["Left"]
    for place in ("Right", "Bottom", "Top"):
        open_page.say(("state", [4, "set", {**left, "tabs": place}]))
        assert settings.layout()["tabs"] == told[-1] == place


def test_another_language_comes_at_once(open_page):
    for own, code in (("ja", "ja"), ("en", None), ("de", "de"), ("Auto", None)):
        back = open_page.say(("state", [1, "set", {**set_(open_page), "lang": own}]))
        assert settings.layout()["lang"] == own
        assert (back["lang"] or {}).get("code") == code
        assert (lang.tr("Settings") == "Settings") == (code is None)


@pytest.mark.parametrize("saved", ({}, {"ui": {"scale": 75, "tabs": "Top", "slim": True}}))
def test_the_layout_stays_with_the_pc(open_page, saved):
    """A config may come from a friend with another display."""
    settings.save_config("theirs")
    configs = settings._load_configs()
    configs["theirs"].pop("ui", None)
    configs["theirs"].update(saved)
    settings._save_configs(configs)
    mine = {"scale": 125, "tabs": "Left", "slim": False, "lang": "ko"}
    settings.set_layout(mine)
    back = open_page.say(("act", [1, "load", "theirs"]))
    assert settings.layout() == mine
    assert {k: back["part"]["set"].get(k, v) for k, v in mine.items()} == mine


def test_a_layout_nobody_offers_counts_as_none():
    for wrong in ("150", 151, 1000, None, [100]):
        settings.save_section("ui", {"scale": wrong, "tabs": wrong, "slim": wrong, "lang": wrong})
        assert settings.layout() == {"scale": 0, "tabs": "Top", "slim": False, "lang": "Auto"}


def test_back_to_a_fresh_install(open_page):
    settings.set_layout({"scale": 150, "tabs": "Left", "slim": True})
    settings.save_section("discord", {"channel_id": "1"})
    m = mirror(open_page)
    m["runs"] = 44
    open_page.say(("state", [1, "mirror", m]), ("act", [2, "save", "kept"]))
    back = open_page.say(("act", [3, "defaults", ""]))
    assert back["part"]["mirror"]["runs"] == 1
    assert settings.layout() == {"scale": 0, "tabs": "Top", "slim": False, "lang": "Auto"}
    assert [c["n"] for c in back["s"]["configs"]] == ["kept"]
    assert settings.load_section("discord") == {"channel_id": "1"}


def test_an_act_that_fails_is_answered_all_the_same(open_page, monkeypatch, caplog):
    monkeypatch.setattr(web_host.presets, "apply", lambda *_: 1 / 0)
    assert open_page.say(("act", [9, "apply", "hollow"]))["ack"] == 9
    assert open_page.say(("act", [10, "no_such_act", ""]))["ack"] == 10


def test_messages_wait_while_a_dialog_is_open(open_page, page):
    order = []

    def dialog(_x):
        order.append("open")
        page.box.append(["view", "logs"])
        open_page.ring()                    # the page goes on meanwhile
        order.append(open_page._view)
    open_page._do_dialog = dialog
    open_page.say(("act", [1, "dialog", ""]))
    assert order == ["open", "dashboard"] and open_page._view == "logs"


def test_the_help_page_copies_the_name_to_add_on_discord(open_page, monkeypatch):
    kept = []
    clipboard = types.SimpleNamespace(setText=kept.append)
    monkeypatch.setattr("gui_v2.help_page.QGuiApplication", types.SimpleNamespace(clipboard=lambda: clipboard))
    open_page.say(("act", [1, "discname", ""]))
    assert kept == ["bnkir"]


def test_an_unreadable_message_is_dropped(open_page):
    open_page._taken("{nonsense")
    open_page._taken(None)
    assert open_page.say(("view", "help")) == {}


@pytest.mark.parametrize("what,signal", [
    ("md", lambda h: h.start_requested),
    ("EXP", lambda h: h._lux.start_exp_requested),
    ("Thread", lambda h: h._lux.start_thread_requested),
    ("schema", lambda h: h._schema.start_requested)])
def test_start(open_page, what, signal):
    heard = []
    signal(open_page).connect(lambda *_: heard.append(what))
    open_page.say(("act", [1, "start", what]))
    assert heard == [what]


def test_the_start_uses_what_was_set_a_moment_ago(open_page):
    counts = []
    open_page.start_requested.connect(lambda: counts.append(open_page._md.state()["run_count"]))
    m = mirror(open_page)
    m["runs"] = 12
    open_page.say(("state", [1, "mirror", m]), ("act", [2, "start", "md"]))
    assert counts == [12]


def test_stop_and_pause(open_page):
    heard = []
    open_page.stop_requested.connect(lambda: heard.append("stop"))
    open_page._sched.stop_requested.connect(lambda: heard.append("queue"))
    open_page.say(("act", [1, "stop", ""]))
    open_page._coord.run["scheduler"] = True
    open_page.say(("act", [2, "stop", ""]), ("act", [3, "pause", ""]))
    assert heard == ["stop", "queue"] and open_page._coord.paused == 1


def test_the_countdown_is_the_pages(open_page, page):
    count = open_page.start_overlay()
    heard = []
    count.start_now.connect(lambda: heard.append("now"))
    count.cancelled.connect(lambda: heard.append("cancel"))
    count.open({"kind": "exp"}, 10)
    count.set_remaining(9)
    assert [m["go"] for m in page.got] == [{"k": "EXP", "n": 10}, {"k": "EXP", "n": 9}]
    count.close_overlay()
    assert page.merged()["go"] is None
    open_page.say(("act", [1, "now", ""]), ("act", [2, "cancel", ""]))
    assert heard == ["now", "cancel"]


def test_what_is_running(open_page, page):
    open_page._coord.run.update(running="md", run=2, of=9999, floor=3, phase="Shop")
    open_page._tell_live()
    s = page.merged()["s"]
    assert s["running"] == "md"
    assert s["live"] == {"i": 2, "of": 0, "floor": 3, "phase": "Shop"}
    open_page._tell_live()
    assert page.got == []                       # nothing new, nothing said
    open_page._coord.run.update(running="convert", scheduler=True)
    open_page._tell_live()
    assert page.merged()["s"]["running"] == "sched"


def test_a_new_shortcut_works_at_once(open_page):
    s = set_(open_page)
    s["keys"] = {**s["keys"], "md": "Ctrl+Shift+F7"}
    open_page.say(("state", [1, "set", s]))
    assert settings.load_section("app_settings")["shortcuts"]["start_md"] == "Ctrl+Shift+F7"
    assert open_page._coord.muted == [False]


def test_hotkeys_rest_while_one_is_being_chosen(open_page):
    open_page.say(("act", [1, "mute", 1]))
    open_page.say(("act", [2, "mute", 0]))
    assert open_page._coord.muted == [True, False]


def test_colours_and_letters_reach_the_other_windows(open_page):
    from gui_v2 import pixel_look
    dressed = []
    open_page.dressed.connect(lambda: dressed.append(pixel_look.look().y.upper()))
    s = set_(open_page)
    s.update(theme="Custom", accent="#33AAFF")
    open_page.say(("state", [1, "set", s]))
    assert dressed == ["#33AAFF"]
    assert themes.current_theme()["accent"].upper() == "#33AAFF"


def test_the_season_can_be_switched_off(host, monkeypatch):
    kept = {"on": True}
    monkeypatch.setattr(seasonal, "season", lambda: "jollybee")
    monkeypatch.setattr(seasonal, "is_jollybee", lambda: kept["on"])
    monkeypatch.setattr(seasonal, "set_enabled", lambda on: kept.update(on=on))
    first = host.say(("hello", ""))
    assert first["part"]["set"]["jolly"] is True
    host.say(("state", [1, "set", {**set_(host), "jolly": False}]))
    assert kept["on"] is False


def test_the_legacy_look_is_kept_for_the_next_start(open_page):
    open_page.say(("state", [1, "set", {**set_(open_page), "legacy": True}]))
    assert settings.load_section("ui")["skin"] == "legacy"


def test_the_overlay_follows_its_switches(open_page):
    heard = []
    open_page._set.overlay_changed.connect(heard.append)
    s = set_(open_page)
    s["hud"] = not s["hud"]
    open_page.say(("state", [1, "set", s]))
    assert len(heard) == 1


def test_the_queue_gets_its_ids(open_page):
    back = open_page.say(("state", [1, "queue", [{"type": "Wait", "wait": 300}]]))
    assert back["part"]["queue"][0]["id"]
    saved, = settings.load_section("scheduler")["tasks"]
    assert (saved["type"], saved["duration"]) == ("wait", "00:05:00")


def test_the_log_is_read_only_while_it_is_on_screen(open_page, tmp_path):
    (tmp_path / "game.log").write_text(
        "24/12/2026 07:01:00 | root | INFO | a:1 | hello\n", encoding="utf-8")
    back = open_page.say(("view", "logs"))
    assert back["log"]["all"] and back["log"]["lines"][0][5] == "hello"
    assert open_page._tail.isActive() and logging.getLogger().level == logging.DEBUG
    open_page.say(("act", [1, "level", "WARNING"]))
    assert logging.getLogger().level == logging.INFO
    open_page.rest(True)
    assert not open_page._tail.isActive()
    open_page.rest(False)
    assert open_page._tail.isActive()
    open_page.say(("view", "help"))
    assert not open_page._tail.isActive()


def test_the_log_can_be_emptied(open_page, tmp_path):
    path = tmp_path / "game.log"
    path.write_text("24/12/2026 07:01:00 | root | INFO | a:1 | hello\n", encoding="utf-8")
    open_page.say(("view", "logs"))
    back = open_page.say(("act", [1, "clearfile", ""]))
    assert path.read_text(encoding="utf-8") == ""
    assert back["log"] == {"all": True, "lines": []}


@pytest.fixture
def explorer(monkeypatch):
    """What would have been opened in Explorer."""
    from gui_v2 import settings_page
    asked = []
    monkeypatch.setattr(settings_page.subprocess, "Popen", asked.append)
    monkeypatch.setattr(settings_page.os, "startfile", asked.append, raising=False)
    return asked


def test_a_click_on_the_log_opens_its_folder(open_page, tmp_path, explorer):
    open_page.say(("act", [1, "logdir", ""]))
    assert explorer == [str(tmp_path)]                      # no run yet, no file
    path = tmp_path / "game.log"
    path.write_text("x", encoding="utf-8")
    open_page.say(("act", [2, "logdir", ""]))
    assert explorer[1:] == ['explorer.exe /select,"%s"' % path]


def test_the_older_window_opens_it_as_well(tmp_path, explorer, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from gui_v2 import logs_page
    path = tmp_path / "game.log"
    path.write_text("24/12/2026 07:01:00 | root | INFO | a:1 | hello\n", encoding="utf-8")
    monkeypatch.setattr(logs_page, "_candidate_log_paths", lambda: [str(path)])
    shown = logs_page.LogsPage()
    shown._reload()
    assert "Click to open its folder." in shown._path_lbl.toolTip()
    QTest.mouseClick(shown._path_lbl, Qt.MouseButton.LeftButton)
    assert explorer == ['explorer.exe /select,"%s"' % path]
    destroy(shown)


def test_a_minimised_window_rests(open_page, page):
    open_page.rest(True)
    open_page.rest(True)
    assert [m["rest"] for m in page.got] == [True]
    assert not open_page._clock.isActive()
    page.got = []
    open_page.rest(False)
    assert page.merged()["rest"] is False and open_page._clock.isActive()


def test_the_last_change_is_saved_when_the_window_closes(open_page):
    m = mirror(open_page)
    m["runs"] = 31
    open_page.flush(json.dumps([["state", [1, "mirror", m]]]))
    assert settings.load_section("mirror")["run_count"] == 31


def test_the_token_never_reaches_the_page(host):
    host._set._discord_token.setText("not-for-the-page")
    host._set._discord_channel.setText("1234")
    first = host.say(("hello", ""))
    assert first["d"]["token"] is True and first["in"]["channel"] == "1234"
    assert "not-for-the-page" not in json.dumps(first)


def test_an_empty_token_field_keeps_the_token(open_page):
    open_page._set._discord_token.setText("kept")
    open_page._discord({"on": False, "every": 5, "token": "", "channel": "77"})
    assert open_page._set._discord_token.text() == "kept"
    open_page._discord({"on": False, "every": 5, "token": "", "channel": ""})
    assert open_page._set._discord_token.text() == ""


def test_places_to_go(open_page, page):
    open_page.navigate_to("mirror_dungeon")
    assert page.merged()["goto"][0] == "md-basic"
    open_page._reveal_team_settings("Hollow")
    assert page.merged()["goto"] == ["settings", "rtHollow", "Custom run teams", "Hollow"]


@pytest.mark.parametrize("act", ["wmin", "wmax", "wclose", "drag"])
def test_the_title_bar(open_page, act):
    asked = []
    open_page.window_asked.connect(asked.append)
    open_page.say(("act", [1, act, ""]))
    assert asked == [act]


def test_the_page_hears_once_that_it_fills_the_screen(open_page, page):
    for on in (False, True, True, False):
        open_page.fills(on)
    assert [m["full"] for m in page.got if "full" in m] == [True, False]


def test_files_go_where_the_window_said(open_page, monkeypatch, tmp_path):
    from gui_v2 import file_windows
    asked = []

    def save_as(_parent, title, name, _kinds):
        asked.append((title, name))
        return str(tmp_path / name)
    monkeypatch.setattr(file_windows, "save_as", save_as)
    monkeypatch.setattr(stats, "load_runs", lambda: [{}])
    monkeypatch.setattr(stats, "write_csv", lambda path: open(path, "w").write("csv"))
    monkeypatch.setattr(open_page, "_run_text", lambda i: "the log")
    open_page._runs = [{"ts": 0}]
    open_page.say(("act", [1, "csv", ""]), ("act", [2, "savelog", 0]),
                  ("act", [3, "cexport", "Mine"]))
    names = [name for _title, name in asked]
    assert names[0].startswith("workerbee_runs_") and names[1:] == ["workerbee_run.log", "Mine.json"]
    assert (tmp_path / names[0]).read_text() == "csv"
    assert (tmp_path / "workerbee_run.log").read_text() == "the log\n"
    monkeypatch.setattr(file_windows, "pick", lambda *_a: str(tmp_path / names[0]))
    told = []
    monkeypatch.setattr(open_page, "_notice", lambda text, title: told.append(text))
    open_page.say(("act", [4, "cimport", ""]))
    assert told == ["That file isn't a WorkerBee config."]


def test_a_closed_file_window_writes_nothing(open_page, monkeypatch):
    from gui_v2 import file_windows
    monkeypatch.setattr(file_windows, "save_as", lambda *_a: "")
    monkeypatch.setattr(file_windows, "pick", lambda *_a: "")
    monkeypatch.setattr(stats, "load_runs", lambda: [{}])
    monkeypatch.setattr(open_page, "_run_text", lambda i: "the log")
    monkeypatch.setattr(open_page, "_notice", lambda *a: pytest.fail(str(a)))
    open_page._runs = [{"ts": 0}]
    open_page.say(("act", [1, "csv", ""]), ("act", [2, "savelog", 0]),
                  ("act", [3, "cexport", "Mine"]), ("act", [4, "cimport", ""]))


def test_a_reloaded_page_is_told_again(open_page):
    open_page.say(("state", [8, "mirror", mirror(open_page)]))
    again = open_page.say(("hello", ""))
    assert set(again["part"]) == set(open_page.first["part"]) and again["at"] == {}


def test_nothing_is_said_to_a_page_that_is_gone(open_page, page):
    open_page.lost()
    open_page.rest(True)
    open_page.block(True)
    open_page.fills(True)
    open_page._tell_stats()
    assert page.got == []
    # The next one hears it all, and that it is out of sight behind a dialog.
    again = open_page.say(("hello", ""))
    assert again["rest"] is True and again["block"] is True and again["full"] is True
    assert set(again["part"]) == set(open_page.first["part"])


def test_a_new_page_has_everything_in_its_first_message(open_page, page):
    page.box.append(["hello", ""])
    open_page.ring()
    assert {"part", "s", "d"} <= set(page.got[0]) and "rest" not in page.got[0]


def test_every_act_of_the_page_is_known_here():
    """host.js sends them by name; one that is missing here does nothing."""
    import os
    import re
    from tools import build_web
    text = build_web.text("host.js")
    names = set(re.findall(r"\b(?:ask|send|rule)\('(\w+)'", text))
    assert names and not {n for n in names if not hasattr(web_host.Pages, "_do_" + n)}
    assert os.path.isfile(os.path.join(build_web.WEB, "index.html"))


def test_the_page_hears_of_the_bot_as_it_happens(open_page, page, monkeypatch):
    from gui_v2 import settings_page
    monkeypatch.setattr(settings_page, "_discord_bot", types.SimpleNamespace(state="refused"))
    open_page._set._discord_enable.setChecked(True)
    page.merged()
    t = threading.Thread(target=open_page._set._bot_state.emit)
    t.start()
    t.join()
    QApplication.processEvents()
    assert page.merged()["set"]["status"] == settings_page._BOT_STATES["refused"]
