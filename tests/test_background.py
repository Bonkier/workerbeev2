# SPDX-License-Identifier: GPL-3.0-or-later
"""BlueStacks and MuMuPlayer played in the background: what reaches the phone
and what comes back from it, which phone is taken, and that such a run leaves
the mouse, the focus and the screen of the PC alone."""
import ctypes
import json
import os
import re
import socket
import struct
import threading
import time
import types

import numpy as np
import pytest

from wbcore.utils import background as BG
from wbcore.utils import doctor as D
from wbcore.utils import dxgi_capture
from wbcore.utils import envcheck
from wbcore.utils import game_window as G
from wbcore.utils import os_windows_backend as B
from wbcore.utils import params as p
from wbcore.utils import utils as U
from tests.test_doctor import SRC, fine

TITLE, TOUCH, KEYS = "BlueStacks App Player", "/dev/input/event4", "/dev/input/event2"
PLACE = (41, 35, 1760, 990)
IN_FRONT, UNDER = B.getActiveWindowTitle, B.title_at       # the other tests get answers of their own
# What BlueStacks 5.22.168 with Android 9 says, without most of its keys.
LISTING = """could not get driver version for /dev/input/mice, Not a typewriter
add device 1: /dev/input/event6
  name:     "Android Power Button"
  events:
    KEY (0001): KEY_POWER             KEY_WAKEUP
add device 2: /dev/input/event3
  name:     "AT Translated Set 2 keyboard"
  events:
    KEY (0001): KEY_ESC               KEY_1                 KEY_ENTER             KEY_SPACE
add device 4: /dev/input/event4
  name:     "BlueStacks Virtual Touch"
  events:
    ABS (0003): ABS_MT_POSITION_X     : value 0, min 0, max 32767, fuzz 0, flat 0, resolution 0
                ABS_MT_POSITION_Y     : value 0, min 0, max 32767, fuzz 0, flat 0, resolution 0
add device 5: /dev/input/event2
  name:     "AT Translated Set 2 keyboard"
  events:
    KEY (0001): KEY_ESC               KEY_1                 KEY_ENTER             KEY_SPACE
add device 6: /dev/input/event5
  name:     "VirtualBox mouse integration"
  events:
    KEY (0001): BTN_MOUSE             BTN_RIGHT             BTN_MIDDLE
    ABS (0003): ABS_X                 : value 0, min 0, max 65535, fuzz 0, flat 0, resolution 0
                ABS_Y                 : value 0, min 0, max 65535, fuzz 0, flat 0, resolution 0
"""
# The touch screen of 5.22.296 counts its fingers.
COUNTED = LISTING.replace("    ABS (0003): ABS_MT_POSITION_X ", """    KEY (0001): BTN_MOUSE             BTN_RIGHT             BTN_MIDDLE            BTN_TOUCH
    ABS (0003): ABS_MT_SLOT           : value 0, min 0, max 15, fuzz 0, flat 0, resolution 0
                ABS_MT_POSITION_X """).replace("add device 5", """                ABS_MT_TRACKING_ID    : value 0, min 0, max 65535, fuzz 0, flat 0, resolution 0
add device 5""")


class Adb:
    """An adb server with one phone, as far as WorkerBee talks to it."""

    def __init__(self):
        self.asked, self.got, self.refusal, self._lines = [], {}, "", []
        self.says = {"getevent -lp": LISTING.encode(), "head -c 5 /system/bin/cat": b"\x7fELF\x02",
                     "pidof " + BG._GAME: b"2811\n", "true": b""}
        self._door = socket.create_server(("127.0.0.1", 0))
        self.port = self._door.getsockname()[1]
        threading.Thread(target=self._welcome, daemon=True).start()

    def _welcome(self):
        while True:
            try:
                sock, _who = self._door.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(sock,), daemon=True).start()

    def _serve(self, sock):
        try:
            while True:
                what = BG._read(sock, int(BG._read(sock, 4), 16)).decode()
                self.asked.append(what)
                if self.refusal and not what.startswith("host:version"):
                    sock.sendall(b"FAIL%04x%s" % (len(self.refusal), self.refusal.encode()))
                    break
                sock.sendall(b"OKAY")
                if what.startswith("exec:cat > "):
                    self._lines.append(sock)
                    self._keep(sock, what[len("exec:cat > "):])
                    return
                if what.startswith("exec:"):
                    sock.sendall(self.says.get(what[5:], b"yes\n"))
                    break
                if not what.startswith("host:transport:"):
                    sock.sendall(b"00020 " if what == "host:version" else b"0002ok")
                    break
        except OSError:
            pass
        sock.close()

    def _keep(self, sock, path):
        try:
            while data := sock.recv(4096):
                self.got[path] = self.got.get(path, b"") + data
        except OSError:
            pass

    def hang_up(self):
        for sock in self._lines:
            sock.shutdown(socket.SHUT_RDWR)
            sock.close()
        self._lines.clear()

    def events(self, path, count, form="<qqHHi"):
        """The first `count` events that came in there, without their time."""
        end = time.time() + 3
        while len(self.got.get(path, b"")) < count * struct.calcsize(form) and time.time() < end:
            time.sleep(0.005)
        return [event[2:] for event in struct.iter_unpack(form, self.got.get(path, b""))]

    def close(self):
        self._door.close()
        self.hang_up()


@pytest.fixture
def adb(monkeypatch):
    server = Adb()
    monkeypatch.setattr(BG, "_SERVER", ("127.0.0.1", server.port))
    monkeypatch.setattr(BG.subprocess, "run", lambda *a, **k: pytest.fail("a real adb was started"))
    monkeypatch.setattr(p, "WINDOW", PLACE)
    monkeypatch.setattr(p, "LIMBUS_NAME", TITLE)
    monkeypatch.setattr(p, "pause_event", None, raising=False)
    monkeypatch.setattr(BG, "_NOW", {"window": 0, "hand": None, "eye": None, "last": None})
    yield server
    BG.let_go()
    server.close()


@pytest.fixture
def hand(adb):
    it = BG.BlueStacksHand(BG.Phone(5555))
    yield it
    it.close()


def _finger(x, y):
    """The four events of a finger at this place of the screen."""
    left, top, wide, high = PLACE
    return [(3, 0x35, round((x - left + .5) / wide * 32767)),
            (3, 0x36, round((y - top + .5) / high * 32767)), (0, 2, 0), (0, 0, 0)]


LIFTED = [(0, 2, 0), (0, 0, 0)]


# --- the hand ---------------------------------------------------------------------------

def test_the_touch_screen_and_the_keyboard_are_told_by_what_they_can():
    assert BG._devices(LISTING) == ((TOUCH, 32767, 32767, None), KEYS)
    assert BG._devices(COUNTED) == ((TOUCH, 32767, 32767, 15), KEYS)
    assert BG._devices("") == (None, None)


def test_a_click_is_one_finger_at_that_place(adb, hand):
    assert hand.position() == (41 + 880, 35 + 495)          # the middle, before it was anywhere
    hand.mouse_move_relative(100, -200)
    hand.mouse_press()
    hand.mouse_release()
    hand.mouse_release()                                    # it is up already
    assert hand.position() == (1021, 330)
    assert adb.events(TOUCH, 6) == _finger(1021, 330) + LIFTED


def test_a_screen_that_counts_its_fingers_gets_the_last_one(adb):
    adb.says["getevent -lp"] = COUNTED.encode()
    hand = BG.BlueStacksHand(BG.Phone(5555))
    hand.mouse_move_relative(5, 5)
    hand.mouse_press()
    hand.mouse_move_relative(30, 0)
    hand.mouse_release()
    hand.mouse_press()
    hand.close()                                            # with the finger down

    def frame(touch, *events):
        return [(3, 0x2f, 15), (3, 0x39, touch), *events, (3, 0x2f, 0), (0, 0, 0)]
    x, y, down, up = 41 + 885, 35 + 500, (1, 0x14a, 1), (1, 0x14a, 0)
    assert adb.events(TOUCH, 7 * 3 + 5 * 2) == (
        frame(0, *_finger(x, y)[:2], down) + frame(0, *_finger(x + 30, y)[:2], down) + frame(-1, up)
        + frame(1, *_finger(x + 30, y)[:2], down) + frame(-1, up))


def test_only_a_finger_that_is_down_is_reported_as_it_moves(adb, hand):
    hand.mouse_move_relative(5, 5)
    hand.mouse_press()
    hand.mouse_move_relative(30, 0)
    hand.mouse_move_relative(0, 40)
    hand.mouse_release()
    x, y = 41 + 885, 35 + 500
    assert adb.events(TOUCH, 14) == (
        _finger(x, y) + _finger(x + 30, y) + _finger(x + 30, y + 40) + LIFTED)


def test_the_pointer_stays_inside_the_game(adb, hand):
    hand.mouse_move_relative(-5000, -5000)
    assert hand.position() == (41, 35)
    hand.mouse_move_relative(9000, 9000)
    assert hand.position() == (41 + 1759, 35 + 989)
    hand.mouse_press()
    assert adb.events(TOUCH, 4)[:2] == [(3, 0x35, 32758), (3, 0x36, 32750)]


def test_the_other_button_does_nothing(adb, hand):
    hand.mouse_press("right")
    hand.mouse_release("right")
    hand.key_press("esc")
    hand.key_release("esc")
    assert adb.events(KEYS, 4) == [(1, 1, 1), (0, 0, 0), (1, 1, 0), (0, 0, 0)]
    assert TOUCH not in adb.got


def test_every_key_a_run_presses_is_on_the_board():
    pressed = set()
    for folder, _dirs, files in os.walk(SRC):
        for name in files:
            if name.endswith(".py"):
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                pressed.update(re.findall(r"""\bpress\(["'](\w+)["']""", text))
    assert {"esc", "enter", "space", "p"} <= pressed and pressed <= set(BG._KEYS)
    assert [BG._KEYS[key] for key in "1q az0m".replace(" ", "")] == [2, 16, 30, 44, 11, 50]


def test_an_android_of_32_bits_gets_shorter_events(adb):
    adb.says["head -c 5 /system/bin/cat"] = b"\x7fELF\x01"
    hand = BG.BlueStacksHand(BG.Phone(5555))
    hand.key_press("enter")
    assert adb.events(KEYS, 2, "<iiHHi") == [(1, 28, 1), (0, 0, 0)]
    hand.close()


def test_a_phone_without_that_screen_is_refused_and_the_log_says_what_it_has(adb, caplog):
    adb.says["getevent -lp"] = LISTING.replace("ABS_MT_POSITION_X", "ABS_MT_NEW").encode()
    with pytest.raises(BG.Unreachable, match="no touch screen"):
        BG.BlueStacksHand(BG.Phone(5555))
    assert "BlueStacks Virtual Touch" in caplog.text and "ABS_MT_NEW" in caplog.text
    assert "KEY_ESC" not in caplog.text                     # hundreds of those


def test_a_line_that_was_cut_is_opened_again_and_the_click_arrives(adb, hand):
    hand.key_press("p")
    assert adb.events(KEYS, 2) == [(1, 25, 1), (0, 0, 0)]
    adb.hang_up()                                           # another program restarted the server
    time.sleep(0.05)
    adb.asked.clear()
    hand.key_release("p")
    assert adb.events(KEYS, 4)[2:] == [(1, 25, 0), (0, 0, 0)]
    assert "host:connect:127.0.0.1:5555" in adb.asked


def test_a_phone_that_is_gone_ends_the_run_with_its_own_words(adb, hand, monkeypatch, caplog):
    hand.key_press("p")
    adb.events(KEYS, 2)
    adb.close()

    def gone(self, timer=6.0):
        raise OSError("no way")
    monkeypatch.setattr(BG.Phone, "reach", gone)
    monkeypatch.setattr(BG.Phone, "line", gone)
    time.sleep(0.05)
    with pytest.raises(BG.Unreachable) as caught:
        hand.key_release("p")
    assert D.kind_of("%s: %s" % (type(caught.value).__name__, caught.value)) == ("adb_lost", "")
    # A run tries again after a RuntimeError, 20 times.
    assert not isinstance(caught.value, RuntimeError)


# --- the picture ------------------------------------------------------------------------

def test_what_windows_draws_is_read_without_a_copy():
    canvas = BG._Canvas(20, 10)
    BG._gdi.SetPixel.argtypes = (BG._ANY, BG.ctypes.c_int, BG.ctypes.c_int, BG.w.DWORD)
    BG._gdi.SetPixel(canvas.dc, 3, 2, 0x00112233)           # 0x00BBGGRR
    BG._gdi.GdiFlush()
    assert canvas.pixels.shape == (10, 20, 4)
    assert canvas.pixels[2, 3, :3].tolist() == [0x11, 0x22, 0x33]
    assert not canvas.pixels[2, 4, :3].any()
    canvas.free()


class Canvas:
    """A picture whose every point says where it is: (x, y, shade)."""
    shade, order = 7, BG._Canvas.order

    def __init__(self, wide, high):
        self.size = wide, high
        self.pixels = np.zeros((high, wide, 4), np.uint8)
        self.pixels[..., 0] = np.arange(wide) % 251
        self.pixels[..., 1] = (np.arange(high) % 241)[:, None]

    def draw(self, _part):
        self.pixels[..., 2] = Canvas.shade
        return True

    def free(self):
        pass


@pytest.fixture
def eye(monkeypatch):
    """The eye on window 1 with the phone in 2, which stands at PLACE."""
    it = types.SimpleNamespace(rect=PLACE, small=False, open=True, back=[])
    monkeypatch.setattr(BG, "_Canvas", Canvas)
    monkeypatch.setattr(BG.game_window, "client_rect", lambda _part: (0, 0, 0, 0) if it.small else it.rect)
    monkeypatch.setattr(BG, "_user", types.SimpleNamespace(
        IsWindow=lambda _w: it.open, IsIconic=lambda _w: it.small, GetForegroundWindow=lambda: 9))

    def behind(window):
        it.back.append(window)
        it.small = False
    monkeypatch.setattr(BG, "behind", behind)
    monkeypatch.setattr(p, "WINDOW", PLACE)
    Canvas.shade = 7
    it.eye = BG.Eye(1, 2)
    yield it
    it.eye.close()
    it.eye.join(3)
    assert not it.eye.is_alive()


def test_a_look_is_that_part_of_the_game(eye):
    seen = eye.eye.look((41 + 300, 35 + 200, 60, 40))
    assert seen.shape == (40, 60, 3) and seen.dtype == np.uint8
    assert seen[0, 0].tolist() == [300 % 251, 200, 7] and seen[39, 59].tolist() == [359 % 251, 239, 7]


def test_what_is_past_the_game_is_black(eye):
    seen = eye.eye.look((41 - 10, 35 - 5, 30, 20))
    assert not seen[:5].any() and not seen[:, :10].any()
    assert seen[5, 10].tolist() == [0, 0, 7]
    below = eye.eye.look((41 + 1750, 35 + 980, 30, 20))
    assert below[0, 0, 2] == 7 and not below[10:].any() and not below[:, 10:].any()


def test_the_window_may_stand_somewhere_else_by_now(eye):
    eye.rect = (900, -400, 1760, 990)
    assert eye.eye.look((41 + 300, 35 + 200, 60, 40))[0, 0].tolist() == [300 % 251, 200, 7]


def test_a_window_of_another_size_still_gives_the_picture_the_run_measured(eye):
    eye.rect = (41, 35, 880, 495)
    time.sleep(0.1)
    seen = eye.eye.look((41 + 300, 35 + 200, 60, 40))
    assert seen.shape == (40, 60, 3) and abs(int(seen[0, 0, 0]) - 150) <= 1 and abs(int(seen[0, 0, 1]) - 100) <= 1


def test_a_look_is_never_older_than_its_limit(eye):
    eye.eye.look(PLACE)
    time.sleep(0.5)                                         # nobody looks: it rests
    Canvas.shade = 99
    assert eye.eye.look((200, 200, 10, 10))[0, 0, 2] == 99


def test_a_minimised_window_is_brought_back_behind_the_others(eye):
    eye.eye.look(PLACE)
    eye.small = True
    time.sleep(0.15)
    assert eye.eye.look((41 + 5, 35 + 5, 10, 10))[0, 0].tolist() == [5, 5, 7]
    assert eye.back == [1]


def test_a_look_at_a_closed_window_does_not_wait(eye):
    eye.eye.look(PLACE)
    eye.open, eye.rect = False, (0, 0, 0, 0)
    time.sleep(0.2)
    start = time.time()
    assert not eye.eye.look((200, 200, 10, 10)).any()
    assert time.time() - start < 1


# --- which phone, and when not --------------------------------------------------------------

def test_windows_stays_awake_for_as_long_as_the_run(eye, monkeypatch):
    """Nobody moves the mouse, so the display would go off, and then the PC."""
    asked = []
    monkeypatch.setattr(BG, "_awake", lambda state: asked.append((threading.current_thread(), state)))
    it = BG.Eye(1, 2)
    it.look(PLACE)
    # ES_CONTINUOUS | ES_DISPLAY_REQUIRED | ES_SYSTEM_REQUIRED hold for the thread that asked.
    assert asked == [(it, 0x80000003)]
    it.close()
    it.join(2)
    assert not it.is_alive() and len(asked) == 1


@pytest.fixture
def phones(adb, eye, monkeypatch):
    """Two BlueStacks open, the first in front."""
    it = types.SimpleNamespace(open=[(TITLE, 1, 2), (TITLE + " 1", 11, 12)], pc=0,
                               known={TITLE: {"adb": True, "port": 5555},
                                      TITLE + " 1": {"adb": True, "port": 5565}}, eye=eye)
    monkeypatch.setattr(BG.game_window, "phones", lambda: list(it.open))
    monkeypatch.setattr(BG.game_window, "program", lambda _window: G.BLUESTACKS)
    monkeypatch.setattr(BG.game_window, "pc_game", lambda: it.pc)
    monkeypatch.setattr(BG.game_window, "settings", lambda title: it.known[title])
    return it


def test_the_phone_in_front_is_taken_and_kept_for_the_run(phones, adb):
    assert BG.take() == (TITLE, 1, 2) and BG.on()
    hand = BG.hand()
    phones.open.reverse()                                   # the other one was clicked
    assert BG.take() == (TITLE, 1, 2) and BG.hand() is hand
    phones.open[1] = (TITLE, 1, 3)                          # its inner window was made anew
    assert BG.take() == (TITLE, 1, 3) and BG._NOW["eye"].part == 3
    BG.let_go()
    assert not BG.on() and BG.hand() is None and BG.look(PLACE) is None and BG.place() is None
    assert BG.played() == (TITLE, 1, 3)                     # what the debug tool has to look at
    phones.eye.open = False
    assert BG.played() is None


def test_the_phone_that_has_limbus_open_is_the_one(phones, adb, monkeypatch):
    run = BG.Phone.run
    monkeypatch.setattr(BG.Phone, "run", lambda self, command: b"" if "pidof" in command
                        and self.name.endswith("5555") else run(self, command))
    assert BG.take() == (TITLE + " 1", 11, 12)
    phones.open.pop()
    BG.let_go()
    with pytest.raises(BG.Unreachable) as caught:
        BG.take()
    assert D.kind_of(str(caught.value))[0] == "no_app"


def test_with_only_the_pc_game_open_the_mouse_is_used(phones, caplog, monkeypatch):
    monkeypatch.setattr(p, "BACKGROUND", True)
    phones.open, phones.pc = [], 5
    assert BG.take() is None and not BG.on()
    assert "uses the mouse" in caplog.text
    assert not p.BACKGROUND             # so that the overlay is drawn over the game as usual


def test_without_adb_the_run_says_what_to_switch_on(phones, adb, monkeypatch):
    del phones.open[1:]
    phones.known[TITLE] = {"adb": False}
    with pytest.raises(BG.Unreachable) as caught:
        BG.take()
    assert D.kind_of(str(caught.value))[0] == "adb_off"
    assert not adb.asked                                    # and nothing is started for it
    phones.known[TITLE] = {}                                # unknown: it is tried
    adb.refusal = "device unauthorized. This adb server's $ADB_VENDOR_KEYS is not set"
    with pytest.raises(BG.Unreachable) as caught:
        BG.take()
    assert D.kind_of(str(caught.value))[0] == "adb_asks"
    phones.pc = 5
    assert BG.take() is None                                # the PC version is open as well


# --- a run ----------------------------------------------------------------------------------

@pytest.fixture
def run(phones, adb, monkeypatch):
    """The input layer in a run that plays in the background."""
    monkeypatch.setattr(p, "BACKGROUND", True)
    monkeypatch.setattr(p, "MOUSE_SPEED", 400)
    monkeypatch.setattr(p, "pause_event", threading.Event(), raising=False)
    p.pause_event.set()
    monkeypatch.setattr(p, "stop_event", threading.Event(), raising=False)
    monkeypatch.setattr(p, "SCREEN", (41, 35, 1801, 1025), raising=False)
    monkeypatch.setattr(B, "user32", types.SimpleNamespace())           # whoever asks Windows fails
    monkeypatch.setattr(B, "_mouse_settings_active", False)
    monkeypatch.setattr(dxgi_capture, "grab", lambda *_a: pytest.fail("the screen was read"))
    monkeypatch.setattr(B, "screenshot_gdi", lambda *_a: pytest.fail("the screen was read"))
    assert BG.take()
    return phones


def test_clicks_and_looks_go_to_the_phone(run, adb):
    B.moveTo(500, 400)
    B.click()
    x, y = B.get_position()
    assert abs(x - 500) < 4 and abs(y - 400) < 4
    events = adb.events(TOUCH, 6)
    assert events[2:] == [(0, 2, 0), (0, 0, 0)] + LIFTED and abs(events[0][2] - (500.5 - 41) / 1760 * 32767) < 80
    B.press("esc")
    assert adb.events(KEYS, 4) == [(1, 1, 1), (0, 0, 0), (1, 1, 0), (0, 0, 0)]
    assert B.screenshot(region=(41 + 300, 35 + 200, 60, 40))[0, 0].tolist() == [300 % 251, 200, 7]


def test_a_drag_goes_there_step_by_step(run, adb):
    B.moveTo(300, 300)
    B.dragTo(900, 600, duration=0.1)
    time.sleep(0.05)
    events = adb.events(TOUCH, 10)
    across = [value for kind, code, value in events if (kind, code) == (3, 0x35)]
    assert len(across) > 4 and across == sorted(across) and events[-2:] == LIFTED
    assert abs(across[-1] - (900.5 - 41) / 1760 * 32767) < 80


def test_the_game_counts_as_in_front_until_it_is_paused_or_closed(run):
    assert IN_FRONT() == UNDER(500, 500) == TITLE and not BG.in_front()
    p.pause_event.clear()
    assert IN_FRONT() == UNDER(500, 500) == ""
    p.pause_event.set()
    p.stop_event.set()
    assert IN_FRONT() == ""
    p.stop_event.clear()
    assert IN_FRONT() == TITLE
    run.eye.open = False
    assert IN_FRONT() == ""


def test_stop_ends_a_run_at_once_on_a_screen_it_does_not_know(run, monkeypatch):
    from wbcore import bot
    looks = []

    def phase():
        looks.append(1)
        assert len(looks) < 9
        if len(looks) == 3:
            p.stop_event.set()
        return 0
    monkeypatch.setattr(bot, "dungeon_start", lambda: None)
    monkeypatch.setattr(bot, "now", types.SimpleNamespace(button=lambda *a, **k: False))
    monkeypatch.setattr(bot.gui, "getActiveWindowTitle", IN_FRONT)
    for name in ("pack", "move", "fight", "event", "grab_EGO", "confirm", "grab_card", "shop"):
        monkeypatch.setattr(bot, name, phase if name == "pack" else lambda: 0)
    for name in ("HARD", "EXTREME", "STUCK_FORFEIT", "PAST_FLOOR_5"):
        monkeypatch.setattr(p, name, False, raising=False)
    with pytest.raises(U.StopExecution):
        bot.main_loop()
    assert len(looks) == 3


def test_the_run_goes_on_at_once_after_a_pause(run, monkeypatch):
    done = []
    monkeypatch.setattr(U, "countdown", lambda n: done.append("countdown"))
    monkeypatch.setattr(U, "_count_pause", lambda _w: None)
    monkeypatch.setattr(U.gui, "set_window", lambda: done.append("window"))
    monkeypatch.setattr(U.QMetaObject, "invokeMethod", lambda *a: done.append(a[1]))
    monkeypatch.setattr(p, "APP", object())
    monkeypatch.setattr(p, "pause_event", types.SimpleNamespace(
        clear=lambda: None, wait=lambda: done.append("wait"), is_set=lambda: True))
    U.pause()
    assert done == ["to_pause", "wait", "window"]


def test_closing_the_game_at_the_end_closes_bluestacks(run, monkeypatch):
    left = []
    monkeypatch.setattr(BG, "leave", lambda: left.append(BG._NOW["window"]))
    monkeypatch.setattr(p, "APP", None)
    with pytest.raises(U.StopExecution):
        U.close_limbus()
    assert left == [1]


def test_the_window_is_measured_where_it_stands(run, monkeypatch):
    fitted = []
    monkeypatch.setattr(B.game_window, "fit", lambda *a, **k: fitted.append((a[2], k)))
    monkeypatch.setattr(B, "check_window", lambda: None)
    run.eye.rect = (-3000, 35, 1760, 990)                   # on a display that is switched off
    B.set_window()
    assert p.WINDOW == (-3000, 35, 1760, 990) and p.SCREEN == (-3000, 35, -1240, 1025)
    assert fitted == [(None, {"hidden": True})] and p.LIMBUS_NAME == TITLE


def test_with_the_switch_off_nothing_of_this_is_used(phones, monkeypatch):
    monkeypatch.setattr(p, "BACKGROUND", False)
    monkeypatch.setattr(BG, "take", lambda: pytest.fail("the phone was taken"))
    monkeypatch.setattr(B.game_window, "find", lambda: (TITLE, 0, 0))
    monkeypatch.setattr(B.game_window, "client_rect", lambda _window: (0, 0, 0, 0))
    with pytest.raises(ZeroDivisionError):
        B.set_window()
    assert not BG.on()


# --- MuMuPlayer -------------------------------------------------------------------------------

MUMU = "Android Device"


class Library:
    """MuMuPlayer's library with one phone. Every point of its picture says
    where it is: (x, y, the display it is of), red first and upside down."""

    def __init__(self):
        self.size, self.display, self.wrong, self.lines, self.did = (1600, 900), 0, [], 0, []

    def __getattribute__(self, name):
        it = object.__getattribute__(self, name)            # the real ones can be given types
        return type("Call", (), {"__call__": lambda _self, *a: it(*a)})() if name.startswith("nemu_") else it

    def nemu_connect(self, home, number):
        self.did.append(("connect", home, number))
        if "connect" in self.wrong:
            return 0
        self.wrong = [what for what in self.wrong if what != "line"]
        self.lines += 1
        return 1

    def nemu_disconnect(self, line):
        self.lines -= 1
        return 0

    def nemu_get_display_id(self, line, package, copy):
        return self.display if (line, package, copy) == (1, BG._GAME.encode(), 0) else -1

    def nemu_capture_display(self, line, display, size, wide, high, at):
        if "line" in self.wrong or not line:
            return 2
        wide.value, high.value = self.size
        if "capture" in self.wrong or display != max(0, self.display):
            return 4
        across, down = self.size
        if at and size >= across * down * 4:                # else only the size is told
            picture = np.ctypeslib.as_array((ctypes.c_uint8 * size).from_address(at)).reshape(down, across, 4)
            picture[..., 2] = np.arange(across) % 251
            picture[..., 1] = (np.arange(down)[::-1] % 241)[:, None]
            picture[..., 0] = 7 + display
        return 0

    def _input(self, *what):
        if "input" in self.wrong:
            self.wrong.remove("input")
            return 1722
        self.did.append(what)
        return 0

    def nemu_input_event_finger_touch_down(self, line, display, finger, x, y):
        return self._input("finger", display, finger, x, y)

    def nemu_input_event_finger_touch_up(self, line, display, finger):
        return self._input("lift", display, finger)

    def nemu_input_event_key_down(self, line, display, key):
        return self._input("down", key)

    def nemu_input_event_key_up(self, line, display, key):
        return self._input("up", key)


@pytest.fixture
def mumu(phones, monkeypatch):
    """The phones with MuMuPlayer among them, in front in window 21."""
    it = Library()
    phones.open.insert(0, (MUMU, 21, 22))
    monkeypatch.setattr(BG.game_window, "program", lambda window: "mumunxdevice.exe" if window == 21 else G.BLUESTACKS)
    monkeypatch.setattr(BG.game_window, "path", lambda _window: r"D:\MuMu\nx_device\12.0\shell\MuMuNxDevice.exe")
    monkeypatch.setattr(BG, "_mumu", lambda window: (r"D:\MuMu", "tool", window - 21))
    loaded = []
    monkeypatch.setattr(BG.ctypes, "CDLL", lambda path: loaded.append(path) or it)
    it.loaded, it.phones = loaded, phones
    return it


def test_mumuplayer_is_played_through_its_own_library(mumu, adb, monkeypatch):
    monkeypatch.setattr(p, "BACKGROUND", True)
    monkeypatch.setattr(B, "_advised_window_size", None)
    mumu.phones.eye.small = True                            # minimised, which it doesn't mind
    B.set_window()
    assert (p.LIMBUS_NAME, p.WINDOW, p.SCREEN) == (MUMU, (0, 0, 1600, 900), (0, 0, 1600, 900))
    assert mumu.loaded == [r"D:\MuMu\nx_device\12.0\shell\sdk\external_renderer_ipc.dll"]
    assert mumu.did == [("connect", r"D:\MuMu", 0)] and not adb.asked
    seen = B.screenshot(region=(300, 200, 60, 40))
    assert seen.shape == (40, 60, 3)
    assert seen[0, 0].tolist() == [300 % 251, 200, 7] and seen[39, 59].tolist() == [359 % 251, 239, 7]
    assert not mumu.phones.eye.back                         # nothing was brought back
    mumu.phones.open.reverse()                              # hidden by its own hotkey
    B.set_window()
    assert BG.on() and p.LIMBUS_NAME == MUMU and mumu.did == [("connect", r"D:\MuMu", 0)]
    BG.let_go()
    assert mumu.lines == 0


def test_its_library_is_beside_either_program(tmp_path):
    tool, phone = tmp_path / "nx_main" / "MuMuManager.exe", tmp_path / "shell" / "MuMuNxDevice.exe"
    beside = [one.parent / "sdk" / "external_renderer_ipc.dll" for one in (tool, phone)]
    for wanted in reversed(beside):
        wanted.parent.mkdir(parents=True)
        wanted.write_bytes(b"")
        assert BG._library(str(tool), str(phone)) == str(wanted)


def test_its_finger_and_keys_take_the_phone_s_own_places(mumu, monkeypatch):
    BG.take()
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1600, 900))
    hand = BG.hand()
    hand.mouse_move_relative(-800, -450)
    hand.mouse_press()
    hand.mouse_move_relative(1599, 899)
    hand.mouse_release()
    hand.mouse_release()
    hand.key_press("esc")
    hand.key_release("esc")
    assert mumu.did[1:] == [("finger", 0, 1, 0, 0), ("finger", 0, 1, 1599, 899), ("lift", 0, 1),
                            ("down", 1), ("up", 1)]
    hand._phone.size = 1920, 1080                           # the phone was made larger since
    hand._at = (100, 50)
    hand.mouse_press()
    assert mumu.did[-1] == ("finger", 0, 1, 120, 60)


def test_the_game_may_be_on_a_display_of_its_own(mumu):
    """It is with MuMuPlayer's setting that keeps apps running in the background."""
    mumu.display = 3
    BG.take()
    assert BG.look((0, 0, 9, 9)) is None                    # p.WINDOW is still BlueStacks' place
    assert BG._NOW["eye"].look(PLACE)[0, 0].tolist()[2] == 10
    mumu.display = 5                                        # the game was started again
    time.sleep(0.5)
    assert BG._NOW["eye"].look(PLACE)[0, 0].tolist()[2] == 12


def test_a_phone_that_was_turned_or_made_larger_is_measured_again(mumu, monkeypatch):
    BG.take()
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1600, 900))
    BG.look((0, 0, 9, 9))
    mumu.size = 1920, 1080
    time.sleep(0.5)
    seen = BG.look((0, 0, 1600, 900))
    assert BG.area() == (0, 0, 1920, 1080)
    assert abs(int(seen[100, 50, 0]) - 60) <= 1 and abs(int(seen[100, 50, 1]) - 120) <= 1


def test_a_lost_line_is_opened_once_more(mumu):
    BG.take()
    mumu.wrong = ["input"]
    BG.hand().key_press("p")
    assert mumu.did[1:] == [("connect", r"D:\MuMu", 0), ("down", 25)] and mumu.lines == 1
    mumu.wrong = ["input", "input"]
    with pytest.raises(BG.Unreachable) as caught:
        BG.hand().key_release("p")
    assert D.kind_of("%s: %s" % (type(caught.value).__name__, caught.value))[0] == "mumu_lost"
    mumu.wrong = ["connect", "input"]                       # it was closed
    with pytest.raises(BG.Unreachable):
        BG.hand().key_release("p")
    assert not BG._NOW["eye"].look(PLACE).any()


def test_the_picture_comes_back_over_a_new_line(mumu, monkeypatch):
    BG.take()
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1600, 900))
    assert BG.look((0, 0, 9, 9))[0, 0, 2] == 7
    mumu.wrong = ["line", "connect"]
    time.sleep(0.5)
    BG._NOW["eye"]._asked = time.perf_counter()             # somebody looks while it's gone
    time.sleep(0.3)
    mumu.wrong = ["line"]
    assert BG.look((0, 0, 9, 9))[0, 0, 2] == 7 and mumu.lines == 1
    BG.let_go()
    assert mumu.lines == 0
    tries = len(mumu.did)
    time.sleep(0.4)
    assert len(mumu.did) == tries                           # and nobody calls there again


def test_a_mumuplayer_without_the_game_leaves_the_others(mumu, monkeypatch):
    mumu.display = -1
    assert BG.take() == (TITLE, 1, 2) and mumu.lines == 0
    BG.let_go()
    del mumu.phones.open[1:]
    with pytest.raises(BG.Unreachable) as caught:
        BG.take()
    assert D.kind_of(str(caught.value))[0] == "no_app"
    monkeypatch.setattr(BG.ctypes, "CDLL", lambda _path: types.SimpleNamespace())       # a version without these
    with pytest.raises(BG.Unreachable) as caught:
        BG.take()
    assert D.kind_of(str(caught.value))[0] == "mumu_lost"


@pytest.mark.parametrize("program, home, tool", [
    (r"C:\Netease\MuMuPlayer\nx_device\12.0\shell\MuMuNxDevice.exe", r"C:\Netease\MuMuPlayer", "nx_main"),
    (r"D:\MuMuPlayer-12.0\shell\MuMuPlayer.exe", r"D:\MuMuPlayer-12.0", "shell")])
def test_the_phone_s_number_comes_from_mumuplayer_s_own_program(program, home, tool, monkeypatch):
    tool = os.path.join(home, tool, "MuMuManager.exe")
    row = {"index": "0", "main_wnd": "00C50748", "name": "a"}
    said, asked = [json.dumps(row)], []
    monkeypatch.setattr(BG.game_window, "path", lambda _window: program)
    monkeypatch.setattr(BG.os.path, "isfile", lambda path: path == tool)
    monkeypatch.setattr(BG.subprocess, "run", lambda words, **_k: asked.append(words) or types.SimpleNamespace(
        stdout=said[0].encode()))
    assert BG._mumu(0xC50748) == (home, tool, 0) and asked == [[tool, "info", "-v", "all"]]
    # Several of them, one of which is closed.
    said[0] = json.dumps({"0": {"index": "0"}, "1": row, "3": dict(row, index="3", main_wnd="0011")})
    assert BG._mumu(0x11) == (home, tool, 3)
    with pytest.raises(LookupError):
        BG._mumu(5)


def test_mumuplayer_s_program_gets_a_second_try_when_it_hangs(monkeypatch):
    hangs, asked = [1], []

    def run(words, timeout, **_k):
        asked.append(timeout)
        if hangs:
            hangs.pop()
            raise BG.subprocess.TimeoutExpired(words, timeout)
        return types.SimpleNamespace(stdout=b'{"index": "0"}')
    monkeypatch.setattr(BG.subprocess, "run", run)
    assert BG._tell("tool", "info") == {"index": "0"} and asked == [3, 10]
    hangs += [1, 1]
    with pytest.raises(BG._AMISS):
        BG._tell("tool", "info")


def test_closing_mumuplayer_needs_no_answer(mumu, monkeypatch, caplog):
    said = [b'{"errcode": 0, "errmsg": ""}', b'{"errcode": 2, "errmsg": "no"}', b"what"]
    asked = []
    monkeypatch.setattr(BG.subprocess, "run", lambda words, **_k: asked.append(words) or types.SimpleNamespace(
        stdout=said.pop(0)))
    BG.take()
    BG.leave()
    assert asked == [["tool", "control", "-v", "0", "shutdown"]] and not caplog.text.count("stays open")
    assert not BG.shut(21) and not BG.shut(21) and caplog.text.count("MuMuPlayer stays open") == 2
    assert not BG.shut(1) and len(asked) == 3               # BlueStacks is not asked that way


def test_the_debug_tool_gets_mumuplayer_s_picture_and_lets_go(mumu, monkeypatch):
    seen = BG.still(21, 22)
    assert seen.shape == (900, 1600, 3) and seen[200, 300].tolist() == [300 % 251, 200, 7] and mumu.lines == 0
    mumu.wrong = ["capture"]
    with pytest.raises(BG.Unreachable):
        BG.still(21, 22)
    rows = D.rows(_phone(phone="MuMuPlayer", adb=None))
    assert ("Play in the background", "on", True) in rows and not [row for row in rows if "Bridge" in row[0]]
    # BlueStacks' settings are not MuMuPlayer's.
    monkeypatch.setattr(D.game_window, "find", lambda: (MUMU, 21, 22))
    monkeypatch.setattr(D.game_window, "settings", lambda _title: pytest.fail("those were read"))
    monkeypatch.setattr(D.game_window, "emulator", lambda _window: "MuMuPlayer")
    monkeypatch.setattr(D, "_process", lambda _pid: {})
    assert D._read_game({})["adb"] is None
    monkeypatch.setattr(D.game_window, "find", lambda: (G.PC_GAME, 0, 0))
    monkeypatch.setattr(D.game_window, "phones", lambda: [(MUMU, 21, 22)])
    assert D._read_game({"background": True})["hwnd"] == 21                 # hidden
    assert D._read_game({"background": False}) == {"running": False}


# --- what the checks make of it ---------------------------------------------------------------

def _phone(**game):
    return fine(background=True, options=None, folder="", updated=None,
                game=dict({"phone": "BlueStacks", "adb": True, "hwnd": 1, "screen": 2}, **game))


def test_a_covered_or_minimised_phone_is_nothing_to_fix():
    for changed in ({}, {"minimised": True, "window": None, "front": False}, {"window": (-900, 40, 1760, 990)}):
        facts = _phone(**changed)
        facts["bridge"] = {"ok": False, "status": "missing"}
        facts["input"] = {"swapped": True, "p_key": False, "remote": True}
        assert D.review(facts) == [], changed
        rows = D.rows(facts)
        assert ("BlueStacks", "open", True) in rows and ("Play in the background", "on", True) in rows
        assert not [row for row in rows if row[2] is False]
        assert D._read_covered(facts) == []


def test_adb_that_is_off_is_found():
    [row] = D.review(_phone(adb=False))
    assert row["key"] == "adb" and row["level"] == "fail" and "Advanced" in row["steps"][0]
    assert ("Android Debug Bridge", "off", False) in D.rows(_phone(adb=False))
    assert D.review(dict(_phone(adb=False), background=False)) == []    # the mouse doesn't need it


def test_the_debug_tool_reads_the_window_itself(monkeypatch):
    frame = np.full((990, 1760, 3), 80, np.uint8)
    monkeypatch.setattr(BG, "still", lambda window, part: frame if (window, part) == (1, 2) else None)
    monkeypatch.setattr(envcheck, "capture_paths", lambda _r: pytest.fail("the screen was read"))
    seen = D._read_capture(_phone(window=PLACE))
    assert seen["via"] == "window" and seen["brightness"] == pytest.approx(80, abs=1)
    assert D._read_capture(_phone(screen=3, minimised=True, window=None)) is None


def test_the_start_check_does_not_mind_where_the_window_stands(run):
    assert envcheck.capture_paths(PLACE) == ("window", None)
    host = {"left": 0, "top": 0, "width": 1920, "height": 1080, "scale": 150, "hdr": True, "name": "x", "primary": True}
    report = {"window": {"left": -900, "top": 40, "width": 1920, "height": 1080}, "host": host,
              "monitors": [host], "capture_backend": "window",
              "capture": {"brightness": 70.0, "saturation": 90.0}}
    assert envcheck.issues(report) == []
    assert envcheck.issues(dict(report, capture_backend="gdi")) != []


def test_a_window_is_brought_back_without_the_focus(monkeypatch):
    done = []
    monkeypatch.setattr(BG, "_user", types.SimpleNamespace(
        ShowWindow=lambda *a: done.append(("show",) + a), SetWindowPos=lambda *a: done.append(("place",) + a)))
    BG.behind(7)
    # SW_SHOWNOACTIVATE, then HWND_BOTTOM with SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE.
    assert done == [("show", 7, 4), ("place", 7, 1, 0, 0, 0, 0, 0x13)]


def test_bluestacks_is_closed_by_messages_to_its_own_windows(run, monkeypatch):
    """Its X asks first. The Close in that question is clicked where it is
    drawn, in the innermost window at that point."""
    sent, shown = [], [[], [], [30]]
    spots = [None, (1372, 701), (1372, 692), (1372, 692)]            # it slides in
    monkeypatch.setattr(BG.game_window, "windows_beside", lambda _w: shown.pop(0) if len(shown) > 1 else shown[0])
    monkeypatch.setattr(BG, "exit_spot", lambda asked: spots.pop(0))
    monkeypatch.setattr(BG.game_window, "client_rect", lambda hwnd: (1088, 571, 350, 168))
    inside = {30: 31, 31: 31}

    def child(hwnd, _point, _skip):
        return inside.get(hwnd, 0)

    def across(_from, _to, ref, _count):
        ref._obj.x -= 200
        ref._obj.y -= 100
    monkeypatch.setattr(BG, "_user", types.SimpleNamespace(
        PostMessageW=lambda *a: sent.append(a), ChildWindowFromPointEx=child, MapWindowPoints=across,
        IsWindow=lambda _w: True, IsIconic=lambda _w: False))
    BG.leave()
    at = (692 - 571 - 100) << 16 | (1372 - 1088 - 200)
    assert sent == [(1, 0x10, 0, 0), (31, 0x200, 0, at), (31, 0x201, 1, at), (31, 0x202, 0, at)]


def _asked(games):
    """BlueStacks' question whether to close, plain or with a list of games."""
    picture = np.full((379, 390, 3) if games else (168, 350, 3), (78, 45, 45), np.uint8)
    top, left, right = (316, 203, 339) if games else (104, 247, 319)
    picture[top:top + 32, left:right] = 62, 85, 235
    picture[top + 11:top + 21, (left + right) // 2 - 20:(left + right) // 2 + 20:3] = 255
    picture[top:top + 32, left - 98:left - 16] = 255                 # Cancel
    if games:
        picture[180:210, 60:90] = 62, 85, 235                        # something red in a game's picture
    return picture, (742 + (left + right) / 2, 324 + top + 16)


@pytest.mark.parametrize("games", [False, True])
def test_the_close_button_is_told_by_its_red(games, monkeypatch):
    """With the list of games a fixed place was a game's row, which opened the store."""
    picture, middle = _asked(games)
    monkeypatch.setattr(BG.game_window, "client_rect", lambda _w: (742, 324) + picture.shape[1::-1])
    monkeypatch.setattr(BG, "whole", lambda _w: picture)
    assert BG.exit_spot(30) == pytest.approx(middle, abs=2)
    picture[(picture == (62, 85, 235)).all(axis=2)] = 78, 45, 45
    assert BG.exit_spot(30) is None
    monkeypatch.setattr(BG, "whole", lambda _w: None)
    assert BG.exit_spot(30) is None


def test_another_question_gets_no_click(run, monkeypatch, caplog):
    sent, clock = [], iter(range(0, 99, 2))
    monkeypatch.setattr(BG.game_window, "windows_beside", lambda _w: [30] if sent else [])
    monkeypatch.setattr(BG, "exit_spot", lambda _asked: None)
    monkeypatch.setattr(BG, "time", types.SimpleNamespace(time=lambda: next(clock), sleep=lambda _s: None))
    monkeypatch.setattr(BG, "_user", types.SimpleNamespace(
        PostMessageW=lambda *a: sent.append(a), IsWindow=lambda _w: True))
    BG.leave()
    assert sent == [(1, 0x10, 0, 0)] and "stays open" in caplog.text


@pytest.mark.parametrize("program, spot", [(G.BLUESTACKS, (1013, 655)), ("limbuscompany.exe", None)])
def test_after_alt_f4_only_bluestacks_is_answered(program, spot, monkeypatch):
    programs = {1: program, 30: program, 40: "discord.exe"}
    fronts = [1, 40, 30, 30, 30]
    monkeypatch.setattr(BG.game_window, "find", lambda: (TITLE, 1, 2))
    monkeypatch.setattr(BG.game_window, "program", programs.get)
    monkeypatch.setattr(BG, "exit_spot", lambda asked: {30: (1013, 655)}[asked])
    monkeypatch.setattr(BG, "_user", types.SimpleNamespace(
        GetForegroundWindow=lambda: fronts.pop(0), IsWindow=lambda _w: True))
    assert BG.exit_button() == spot


# --- the switch -----------------------------------------------------------------------------------

def test_the_switch_reaches_the_run_and_no_config_changes_it(monkeypatch):
    from gui_v2 import run_coordinator as RC
    saved = {"background": True, "dxgi_capture": False}
    monkeypatch.setattr(RC, "load_section", lambda name: saved)
    monkeypatch.setattr(p, "BACKGROUND", False)
    monkeypatch.setattr(p, "CAPTURE_DXGI", True)
    settings = {}
    RC.RunCoordinator._inject_global_settings(None, settings)
    assert p.BACKGROUND and not p.CAPTURE_DXGI and "background" not in settings
    # A scheduled config brings settings of its own, from before there was a switch.
    RC.RunCoordinator._inject_global_settings(None, {}, {"dxgi_capture": True})
    assert p.BACKGROUND and p.CAPTURE_DXGI
    saved["background"] = False
    RC.RunCoordinator._inject_global_settings(None, {}, {"background": True})
    assert not p.BACKGROUND


@pytest.mark.parametrize("answer, on", [("secondary", True), ("primary", False), (None, False)])
def test_the_older_window_warns_before_it_turns_on(monkeypatch, answer, on):
    from PySide6.QtWidgets import QApplication
    from gui_v2 import dialogs, settings_page as SP
    app = QApplication.instance() or QApplication([])
    assert app is not None
    stored, saved, asked = {"background": True}, [], []
    monkeypatch.setattr(SP, "load_section", lambda _name: dict(stored))
    monkeypatch.setattr(SP, "save_section", lambda _name, state: saved.append(state["background"]))

    def question(_parent, text, title, primary, secondary):
        asked.append((page._background.isChecked(), list(saved), "isn't safe" in text, title, primary, secondary))
        return answer
    monkeypatch.setattr(dialogs, "ask_choice", question)
    page = SP.SettingsPage()
    page._restore_state()
    assert page._background.isChecked() and not asked and not saved       # a saved "on" asks nothing
    page._background.click()
    assert saved == [False] and not asked                                 # nor does turning it off
    page._background.click()
    assert asked == [(False, [False], True, "Not recommended", "Keep it off", "Turn on anyway")]
    assert page._background.isChecked() is on and saved == [False, on]
    page.deleteLater()


@pytest.mark.parametrize("mine, theirs", [(True, {}), (True, {"background": False}), (False, {"background": True})])
def test_a_loaded_config_leaves_the_switch_as_it_is(tmp_path, monkeypatch, mine, theirs):
    from gui_v2 import settings as S
    for name, file in (("_CONFIG_DIR", ""), ("_CONFIG_PATH", "v2_ui.json"), ("_CONFIGS_PATH", "v2_configs.json")):
        monkeypatch.setattr(S, name, str(tmp_path / file))
    S.save_section("app_settings", {"mouse_speed": 150, **theirs})
    S.save_config("theirs")
    S.save_section("app_settings", {"mouse_speed": 100, "background": mine})
    assert S.load_config("theirs")
    app = S.load_section("app_settings")
    assert app["mouse_speed"] == 150 and app.get("background", False) is mine


def test_the_start_sheet_says_that_nothing_has_to_be_clicked(monkeypatch):
    from gui_v2 import run_coordinator as RC, start_overlay as SO
    saved = {"background": True}
    monkeypatch.setattr(RC, "load_section", lambda name: saved)
    monkeypatch.setattr(G, "phones", lambda: [(TITLE, 1, 2)])
    assert RC._hands_off()
    assert SO._what_now({"background": True}).startswith("Limbus Company can stay in the background. ")
    monkeypatch.setattr(G, "phones", list)                  # only the PC version is open
    assert not RC._hands_off()
    assert SO._what_now({"background": False}).startswith("Switch to Limbus Company now! ")
    saved.clear()
    monkeypatch.setattr(G, "phones", lambda: pytest.fail("nobody asked"))
    assert not RC._hands_off()


def test_the_overlay_is_only_up_while_bluestacks_is_in_front(run, monkeypatch):
    from gui_v2.overlay import RunOverlay
    assert RunOverlay._game_behind() and RunOverlay._game_rect() == PLACE
    run.eye.rect = (300, 200, 1760, 990)                    # moved during the run
    assert RunOverlay._game_rect() == (300, 200, 1760, 990)
    monkeypatch.setattr(BG, "in_front", lambda: True)
    assert not RunOverlay._game_behind()
    # A run that has yet to find its window: nothing is drawn over the others.
    BG.let_go()
    monkeypatch.setattr(BG, "in_front", lambda: False)
    assert RunOverlay._game_behind() and RunOverlay._game_rect() == PLACE
    monkeypatch.setattr(p, "BACKGROUND", False)             # the mouse plays
    assert not RunOverlay._game_behind()


def test_a_notice_may_lie_over_a_game_in_the_background(run):
    from gui_v2.dialogs import keep_behind_game
    windows = types.SimpleNamespace(FindWindowW=lambda *_a: 1, GetForegroundWindow=lambda: 1,
                                    SetWindowPos=lambda *_a: pytest.fail("the notice was moved"))
    assert keep_behind_game(types.SimpleNamespace(winId=lambda: 7), user32=windows) is False


def test_the_input_driver_is_not_checked_at_launch_then(monkeypatch):
    from gui_v2 import lghub_help, main_window as M, settings as S
    monkeypatch.setattr(S, "load_section", lambda name: {"background": True})
    monkeypatch.setattr(lghub_help, "StartupCheck", lambda _w: pytest.fail("it was checked"))
    M.MainWindow._startup_lghub_check(types.SimpleNamespace())


def test_pausing_by_the_key_holds_a_run_in_the_background(run):
    """The window in front has nothing to do with it, so the game coming to
    the front doesn't end the pause."""
    from gui_v2.automation_controller import AutomationController
    control = AutomationController()
    control._params = p
    control._active_window_title = lambda: TITLE
    control.toggle_pause()
    control._resume_if_focused()
    assert control._held and not p.pause_event.is_set()
    control.toggle_pause()
    assert p.pause_event.is_set() and not control._held
