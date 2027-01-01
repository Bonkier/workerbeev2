# SPDX-License-Identifier: GPL-3.0-or-later
"""Auto open LC: Limbus opened again after a server error. Nothing here starts
or closes a game, or asks the internet."""
import threading
import types
from pathlib import Path

import cv2
import numpy as np
import pytest

from src.wbcore import battle, bot, event, lux, shop
from src.wbcore.schema import player
from src.wbcore.utils import params as p, reopen as R, utils
from src.wbcore.utils.paths import PTH, REG
from src.wbcore.regionspec import Region, WindowGeometry
from src.wbcore.vision import Finder

_DATA = Path(__file__).parent / "data"


class Limbus:
    """The game as Windows shows it: what is on its screen after each step."""

    def __init__(self, m):
        self.t, self.up, self.screen = 1000.0, True, "error"
        self.did, self.online, self.comes, self.admin = [], True, ["title"], True
        self.front = True
        m.setattr(R, "time", types.SimpleNamespace(time=lambda: self.t))
        m.setattr(R, "wait_while_condition", self.wait)
        m.setattr(R, "now", types.SimpleNamespace(button=self.sees))
        m.setattr(R, "now_click", types.SimpleNamespace(button=self.close_error))
        m.setattr(R, "win_click", self.click)
        m.setattr(R, "win_moveTo", lambda *a: None)
        m.setattr(R, "_lit", lambda: self.screen == "title")
        m.setattr(R, "_online", lambda: self.online)
        m.setattr(R, "_ready", lambda: self.up)
        m.setattr(R, "_running", lambda: [7] if self.up else [])
        m.setattr(R, "_close", self.shut)
        m.setattr(R, "pause", lambda w: self.did.append("pause"))
        m.setattr(R.game_window, "pc_game", lambda: 5 if self.up else 0)
        m.setattr(R.repairs, "start_game", lambda f: self.start())
        m.setattr(R.repairs, "to_front", lambda h: self.did.append("front"))
        m.setattr(R.gui, "getActiveWindowTitle",
                  lambda: p.LIMBUS_NAME if self.front else "Notepad")
        m.setattr(R.doctor, "is_admin", lambda: self.admin)
        m.setattr(R.doctor, "raise_once", lambda kind, **k: self.did.append("told " + kind))
        m.setattr(R.background, "on", lambda: False)

    def wait(self, condition, timer=20, **_):
        if p.stop_event.is_set():
            raise utils.StopExecution
        self.t += timer
        return False

    def sees(self, name, *_a, **_k):
        return self.up and {"ServerError": "error", "Drive": "lobby",
                            "titleCaches": "title"}.get(name) in (self.screen, self.screen[4:])

    def close_error(self, name):
        if not self.sees(name):
            return False
        self.did.append("close")
        self.up = False
        return True

    def click(self, x, y):
        if (x, y) == R.START and self.screen == "title":
            self.did.append("log in")
            self.screen = self.after
        elif (x, y) == R.RETRY:
            self.did.append("retry")

    after = "lobby"

    def shut(self):
        self.did.append("shut")
        self.up = False

    def start(self):
        self.did.append("start")
        self.screen = self.comes.pop(0) if len(self.comes) > 1 else self.comes[0]
        self.up = self.screen != "nothing"


@pytest.fixture
def limbus(monkeypatch):
    for name in ("AUTO_OPEN", "WAIT_ONLINE", "SERVER_ERROR", "AUTO_OPEN_OVER"):
        monkeypatch.setattr(p, name, getattr(p, name))
    monkeypatch.setattr(p, "stop_event", threading.Event(), raising=False)
    monkeypatch.setattr(p, "LIMBUS_NAME", R.game_window.PC_GAME)
    monkeypatch.setattr(R, "_busy", False)
    game = Limbus(monkeypatch)
    R.set_up(True, True)
    return game


@pytest.fixture
def limbus_off(monkeypatch):
    """A run with Auto open LC off: nothing opens a game."""
    for name in ("AUTO_OPEN", "WAIT_ONLINE", "SERVER_ERROR", "AUTO_OPEN_OVER"):
        monkeypatch.setattr(p, name, getattr(p, name))
    monkeypatch.setattr(p, "stop_event", threading.Event(), raising=False)
    monkeypatch.setattr(p, "LIMBUS_NAME", R.game_window.PC_GAME)
    R.set_up(False, True)
    yield
    utils._reset_pipeline_cache()


def test_the_title_screen_is_known_by_its_words():
    sheet = cv2.imread(str(_DATA / "title_screen.png"))
    for part in (sheet[:80], sheet[80:]):
        frame = np.full((1080, 1920, 3), 40, np.uint8)
        frame[940:1020, 280:500] = part
        find = Finder(WindowGeometry.identity(), lambda r: frame[r.y:r.y + r.h, r.x:r.x + r.w])
        assert find.find(PTH["titleCaches"], Region(*REG["titleCaches"])) is not None


@pytest.mark.parametrize("share, lit", [(1, True), (.7, False), (.4, False)])
def test_a_title_under_another_window_is_not_clicked(monkeypatch, share, lit):
    """An agreement or a download question darkens what is behind it."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[940:1020, 280:500] = cv2.imread(str(_DATA / "title_screen.png"))[:80] * share
    monkeypatch.setattr(R, "screenshot", lambda region: frame[
        region[1]:region[1] + region[3], region[0]:region[0] + region[2]])
    assert R._lit() is lit


def test_the_game_comes_back_after_a_server_error(limbus):
    assert R.server_error() is True
    assert limbus.did == ["retry"] * 3 + ["close", "shut", "start", "log in"]
    assert limbus.screen == "lobby" and p.SERVER_ERROR == 0 and not R._busy


def test_a_retry_that_helps_is_all_it_takes(limbus):
    R.win_click = lambda *a: setattr(limbus, "screen", "lobby")
    assert R.server_error() is True and limbus.did == []


@pytest.mark.parametrize("how", ["off", "no admin", "emulator", "background"])
def test_without_the_switch_it_is_as_before(limbus, monkeypatch, how):
    limbus.admin = how != "no admin"
    R.set_up(how != "off", True)
    if how == "emulator":
        monkeypatch.setattr(p, "LIMBUS_NAME", "BlueStacks")
    if how == "background":
        monkeypatch.setattr(R.background, "on", lambda: True)
    assert R.server_error() is False
    assert limbus.did == ["retry"] * 3 + ["close", "told server"]
    assert not R.lost()


def test_a_game_back_on_its_title_is_only_logged_in(limbus):
    limbus.screen = "title"
    assert R.lost() and R.bring_back()
    assert limbus.did == ["log in"]


def test_a_game_that_was_closed_by_hand_stays_closed(limbus):
    limbus.up = False
    assert not R.lost()
    p.SERVER_ERROR = limbus.t - 20
    assert R.lost()
    p.SERVER_ERROR = limbus.t - R.AFTER - 1
    assert not R.lost()


def test_it_waits_for_the_internet(limbus, monkeypatch):
    limbus.up, limbus.online, was = False, False, limbus.wait

    def wait(*args, **more):
        limbus.online = limbus.t > 1300
        return was(*args, **more)
    monkeypatch.setattr(R, "wait_while_condition", wait)
    assert R.bring_back() and limbus.t > 1300 and limbus.did.count("start") == 1


def test_it_tries_again_and_gives_up_after_half_an_hour(limbus):
    limbus.up, limbus.comes = False, ["nothing", "title"]
    assert R.bring_back() and limbus.did.count("start") == 2
    limbus.up, limbus.comes, limbus.did, began = False, ["nothing"], [], limbus.t
    assert R.bring_back() is False
    assert R.PATIENCE <= limbus.t - began < R.PATIENCE + 600
    assert limbus.did[-1] == "told server" and p.AUTO_OPEN_OVER and not R.on()
    R.set_up(True, True)
    assert R.on()


def test_a_question_over_the_title_is_left_to_the_user(limbus):
    limbus.screen = "dim title"
    assert R.bring_back() is False and "log in" not in limbus.did


def test_another_program_in_front_gets_left_alone_in_the_end(limbus):
    limbus.up, limbus.front = False, False
    R.bring_back()
    first = limbus.did.index("pause")
    assert limbus.did[:first].count("front") == 4


def test_stop_ends_the_wait(limbus):
    p.stop_event.set()
    limbus.up = False
    with pytest.raises(utils.StopExecution):
        R.bring_back()
    assert not R._busy


def test_only_the_game_itself_gets_ended(monkeypatch):
    left, ended = [(3, "LimbusCompany.exe"), (4, "steam.exe"), (5, "WorkerBee_v2.exe")], []
    monkeypatch.setattr(R.doctor, "_processes", lambda: left)
    monkeypatch.setattr(R.game_window, "pc_game", lambda: 0)
    monkeypatch.setattr(R, "_until", lambda there, *a: there())
    monkeypatch.setattr(R, "_rest", lambda s: None)
    monkeypatch.setattr(R, "_kernel", types.SimpleNamespace(
        OpenProcess=lambda a, b, pid: pid, TerminateProcess=lambda h, c: ended.append(h),
        CloseHandle=lambda h: None))
    R._close()
    assert ended == [3]


# --- the window comes up at any moment ----------------------------------------

class Broken:
    """The real window of the error over a black screen, from 5 s into the
    turn until Retry number `helps`. Without a connection every Retry takes it
    away for two seconds."""

    def __init__(self, m, helps):
        self.t, self.helps, self.retries, self.did = 100.0, helps, 0, []
        self.away, self.frame = 105.0, np.zeros((1080, 1920, 3), np.uint8)
        self.window = cv2.imread(str(_DATA / "server_error_dark.png"))
        clock = types.SimpleNamespace(time=lambda: self.t, sleep=self.sleep)
        for module in (battle, utils, R):
            m.setattr(module, "time", clock)
            m.setattr(module, "win_moveTo", lambda *a, **k: None)
        m.setattr(R, "win_click", self.click)
        m.setattr(battle.gui, "mouseDown", lambda *a, **k: self.did.append("down"))
        m.setattr(battle.gui, "mouseUp", lambda *a, **k: self.did.append("up"))
        m.setattr(battle.gui, "screenshot", self.shot)
        m.setattr(battle.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
        m.setattr(p, "WINDOW", (0, 0, 1920, 1080))
        utils._reset_pipeline_cache()
        self.draw()

    def shot(self, _file=None, region=None, _all=False):
        x, y, w, h = (int(v) for v in region or (0, 0, 1920, 1080))
        return self.frame[y:y + h, x:x + w].copy()

    def draw(self):
        high, wide = self.window.shape[:2]
        self.frame[440:440 + high, 520:520 + wide] = self.window * (self.t >= self.away)

    def sleep(self, seconds):
        self.t += seconds
        self.draw()

    def click(self, x, y):
        assert (x, y) == R.RETRY and self.did[-1:] != ["down"] and self.t >= self.away
        self.retries += 1
        self.did.append("retry")
        self.away = self.t + 2 if self.retries != self.helps else 1e9
        self.draw()


@pytest.mark.parametrize("helps", [1, 3])
def test_an_error_in_the_middle_of_a_turn_gets_its_retry(monkeypatch, limbus_off, helps):
    """The hold looked for the next turn only: a minute and a half beside the window."""
    game = Broken(monkeypatch, helps)
    battle.hold_through_turn()
    assert game.did == ["down", "up"] + ["retry"] * helps
    assert game.t - 105 < (20, 50)[helps > 1]


def test_an_error_that_stays_ends_the_step(monkeypatch, limbus_off):
    game = Broken(monkeypatch, 99)
    with pytest.raises(utils.Interrupted):
        battle.hold_through_turn()
    assert game.retries == 3
    shut = []
    monkeypatch.setattr(R, "now_click", types.SimpleNamespace(button=lambda k: shut.append(k) or True))
    monkeypatch.setattr(R.doctor, "raise_once", lambda *a, **k: None)
    assert R.server_error() is False                        # the main loop doesn't begin anew
    assert game.retries == 3 and shut == ["ServerError"]


@pytest.mark.parametrize("helps", [1, 99])
def test_a_request_of_any_step_gets_its_retry(monkeypatch, limbus_off, helps):
    game = Broken(monkeypatch, helps)
    game.sleep(6)
    if helps == 1:
        utils.connection()
    else:
        with pytest.raises(utils.Interrupted):
            utils.connection()
    assert game.retries == min(helps, 3)


def test_no_step_of_the_shop_swallows_it(monkeypatch):
    def broken(*_a, **_k):
        raise utils.Interrupted("The connection broke")
    monkeypatch.setattr(shop, "connection", broken)
    monkeypatch.setattr(shop, "Action", lambda *a, **k: types.SimpleNamespace(execute=lambda c: True))
    with pytest.raises(utils.Interrupted):
        shop.conf_gift()
    monkeypatch.setitem(shop._TURNS, "broken", broken)
    with pytest.raises(utils.Interrupted):
        shop._take_turn("broken", [], [])


@pytest.mark.parametrize("back", [True, False])
def test_an_error_at_the_claim_is_not_the_end_of_it(monkeypatch, back):
    screens, did = ["victory", "error", "victory", "lobby"], []
    sees = {"victory": "victory", "ServerError": "error", "Drive": "lobby"}
    monkeypatch.setattr(bot, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: sees.get(name) == screens[0]))
    monkeypatch.setattr(bot, "chain_actions", lambda *a: did.append("claim") or screens.pop(0))
    monkeypatch.setattr(bot, "clear_lobby", lambda: False)
    monkeypatch.setattr(bot.reopen, "server_error",
                        lambda: did.append("error") or (screens.pop(0) and back))
    bot._walk_end([], {"victory": 0})
    assert did == ["claim", "error"] + ["claim"] * back


def test_the_missions_of_luxcavation_are_not_worth_the_run(monkeypatch):
    def broken():
        raise utils.Interrupted("The connection broke")
    did = []
    for name in ("team_setup", "wait_while_condition", "clear_lobby"):
        monkeypatch.setattr(lux, name, lambda *a, **k: None)
    monkeypatch.setattr(lux, "collect_dailies", broken)
    monkeypatch.setattr(lux, "_connected", lambda: did.append("connected"))
    monkeypatch.setattr(lux, "time", types.SimpleNamespace(sleep=lambda s: None))
    monkeypatch.setattr(lux.gui, "press", lambda *a: None)
    monkeypatch.setattr(p, "BONUS", 1)
    lux.grind_lux(0, 0, {})
    assert did == ["connected"]


# --- what a run does with it ---------------------------------------------------

def test_a_pause_over_a_lost_game_opens_it(limbus, monkeypatch):
    monkeypatch.setattr(R, "lost", lambda: True)
    monkeypatch.setattr(R, "bring_back", lambda: True)
    assert utils.pause("x") is True


@pytest.mark.parametrize("step", ["dungeon_start", "shop"])
def test_the_run_looks_at_the_screen_again(monkeypatch, step):
    """A step that was cut off ends in the main loop, which finds its way from the lobby."""
    steps, stuck = [], []

    def cut_off():
        steps.append(1)
        if len(steps) == 1:
            raise utils.Interrupted("Limbus was opened again")
        return False
    for name in ("dungeon_start", "pack", "move", "fight", "event", "grab_EGO", "confirm",
                 "grab_card", "shop"):
        monkeypatch.setattr(bot, name, lambda: False)
    monkeypatch.setattr(bot, step, cut_off)
    monkeypatch.setattr(bot, "handle_fuckup", lambda *a, **k: stuck.append(1))
    monkeypatch.setattr(bot, "dungeon_fail", lambda: None)
    monkeypatch.setattr(bot, "wait_while_condition", lambda *a, **k: True)
    monkeypatch.setattr(bot, "now", types.SimpleNamespace(
        button=lambda name, *a, **k: name == "defeat" and bool(steps)))
    monkeypatch.setattr(bot.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    for name, value in (("HARD", False), ("LVL", 1), ("MOVE_ANIMATION", False), ("FORFEITED", 0),
                        ("STUCK_FORFEIT", False), ("RUN_BATTLES_LOST", 0)):
        monkeypatch.setattr(p, name, value)
    assert bot._play() is False
    assert not stuck and len(steps) == (2 if step == "dungeon_start" else 1)


@pytest.mark.parametrize("error, lost, back, goes_on", [
    (False, False, True, True), (True, False, True, True), (True, False, False, False),
    (False, True, True, True)])
def test_luxcavation_goes_on(monkeypatch, error, lost, back, goes_on):
    did = []
    monkeypatch.setattr(lux, "now", types.SimpleNamespace(button=lambda name: error))
    monkeypatch.setattr(lux.reopen, "lost", lambda: lost)
    monkeypatch.setattr(lux.reopen, "server_error", lambda: did.append("error") or back)
    monkeypatch.setattr(lux.reopen, "bring_back", lambda: did.append("back") or back)
    if goes_on:
        lux._connected()
    else:
        with pytest.raises(RuntimeError):
            lux._connected()
    assert did == ["error"] * error + ["back"] * lost


@pytest.mark.parametrize("lost, last, back, told", [
    (True, "map", True, True), (False, "popup_again", True, True),
    (False, "map", True, False), (True, "map", False, False)])
def test_schemacraft_finds_its_way_from_the_menu(monkeypatch, lost, last, back, told):
    run = types.SimpleNamespace(
        last=last, save=lambda: None, tell=lambda t: None, known=0, mark=0, repeat=3, covers=2,
        menu=(1, 2), failed=[1], retried=[1], settled=True)
    monkeypatch.setattr(player.reopen, "lost", lambda: lost)
    monkeypatch.setattr(player.reopen, "on", lambda: True)
    monkeypatch.setattr(player.reopen, "bring_back", lambda: back)
    for name, do in (("close", lambda: None), ("ready", lambda: None), ("clock", lambda: 9.0)):
        monkeypatch.setattr(player.H, name, do)
    runner = next(c for c in vars(player).values()
                  if isinstance(c, type) and "back_in_game" in vars(c))
    assert runner.back_in_game(run) is told
    if told:
        assert (run.last, run.repeat, run.covers, run.failed, run.settled) == ("menu", 0, 0, [], False)


def test_every_step_knows_the_word_for_it():
    assert battle.Interrupted is event.Interrupted is lux.Interrupted is bot.Interrupted
    assert issubclass(bot.Interrupted, RuntimeError)
