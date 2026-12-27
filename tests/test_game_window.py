"""Which window the game is in, and which part of it: the PC version's own, or
an emulator's with the phone's screen between its bars."""
import types

import pytest

from wbcore.utils import game_window as G
from wbcore.utils import os_windows_backend as B
from wbcore.utils import params as p
from wbcore.utils import utils as U

PC, BLUE, SECOND = "LimbusCompany", "BlueStacks App Player", "BlueStacks App Player 1"
MUMU = "Android Device"
READ = G._tops
FULL_HD, WORK = (0, 0, 1920, 1080), (0, 0, 1920, 1032)
CONF = """bst.enable_esc_fullscreen="%d"
bst.instance.Pie64.display_name="BlueStacks App Player"
bst.instance.Pie64.fb_height="%d"
bst.instance.Pie64.fb_width="%d"
bst.instance.Rvc64.display_name="BlueStacks App Player 1"
bst.instance.Rvc64.fb_width="1280"
"""


@pytest.fixture
def desktop(monkeypatch):
    """Windows by number: title, program and place of each, and the place of
    the phone in it."""
    it = types.SimpleNamespace(title={}, program={}, area={}, parts={}, front=0,
                               conf="", zoomed=False, keys=[], moves=[], said=[], unseen=set())

    def add(hwnd, title, program, place, phone=None):
        it.title[hwnd], it.program[hwnd], it.area[hwnd] = title, program, place
        it.parts[hwnd] = [hwnd + 100] + ([hwnd + 200] if phone else [])
        it.area[hwnd + 100], it.area[hwnd + 200] = place, phone
    it.add = add

    def listed(windows, hidden):
        return [hwnd for hwnd in windows if hidden or hwnd not in it.unseen]

    def rect(hwnd, ref):
        ref._obj.left = ref._obj.top = 0
        ref._obj.right, ref._obj.bottom = it.area[hwnd][2:] if hwnd else (0, 0)
        return 1

    def place(hwnd, ref):
        ref._obj.x, ref._obj.y = it.area[hwnd][:2] if hwnd else (0, 0)
        return 1

    def move(hwnd, _behind, x, y, wide, high, how):
        left, top, was_wide, was_high = it.area[hwnd]
        left, top = (left, top) if how & 2 else (x, y)
        wide, high = (was_wide, was_high) if how & 1 else (wide, high)
        it.area[hwnd], it.area[hwnd + 200] = (left, top, wide, high), (left + 1, top + 33, wide - 34, high - 34)
        it.moves.append(it.area[hwnd])

    def press(key):
        it.keys.append(key)
        move(it.front, None, 9, 40, 1634, 934, 0)
    monkeypatch.setattr(G, "_user", types.SimpleNamespace(
        IsZoomed=lambda _hwnd: it.zoomed, SetWindowPos=move,
        ShowWindow=lambda _hwnd, how: setattr(it, "zoomed", how == 3)))
    monkeypatch.setattr(G.time, "sleep", lambda _s: None)
    monkeypatch.setattr(B, "press", press)
    monkeypatch.setattr(B, "_advised_window_size", None)
    user32 = types.SimpleNamespace(GetClientRect=rect, ClientToScreen=place)
    monkeypatch.setattr(B.ctypes, "windll", types.SimpleNamespace(user32=user32))
    monkeypatch.setattr(B, "get_virtual_screen_bounds", lambda: (0, 0, 1920, 1080))
    for name, does in {
            "pc_game": lambda: next((h for h, t in it.title.items() if t == PC), 0),
            "_front": lambda: it.front, "_title": it.title.get,
            "_tops": lambda hidden=False: listed(it.title, hidden),
            "_parts": lambda hwnd, hidden=False: listed(it.parts[hwnd], hidden),
            "_seen": lambda hwnd: hwnd not in it.unseen, "program": lambda hwnd: it.program.get(hwnd, ""), "_conf": lambda: it.conf,
            "client_rect": lambda hwnd: it.area.get(hwnd) or (0, 0, 0, 0), "_rects": lambda hwnd: (it.area[hwnd], FULL_HD, WORK),
            "_class": lambda hwnd: ("Qt5156QWindowIcon" if hwnd < 200 else "nemuwin"
                                    if it.program[hwnd % 100].startswith("mumu") else "BlueStacksApp")}.items():
        monkeypatch.setattr(G, name, does)
    monkeypatch.setattr(p, "LIMBUS_NAME", PC)
    monkeypatch.setattr(p, "WINDOW", (0, 0, 1920, 1080))
    monkeypatch.setattr(p, "WARNING", it.said.append)
    return it


def test_the_pc_version_comes_first(desktop):
    desktop.add(1, PC, "limbuscompany.exe", (10, 20, 1280, 720))
    desktop.add(2, BLUE, "hd-player.exe", (0, 0, 1634, 934), (0, 34, 1600, 900))
    B.set_window()
    assert p.LIMBUS_NAME == PC and p.WINDOW == (10, 20, 1280, 720)
    desktop.front = 2                           # both are open, and this one is played
    B.set_window()
    assert p.LIMBUS_NAME == BLUE and p.WINDOW == (0, 34, 1600, 900)
    desktop.front = 1
    B.set_window()
    assert p.LIMBUS_NAME == PC


def test_in_bluestacks_the_phone_s_screen_counts_without_the_bars(desktop):
    desktop.add(7, "Notes", "notepad.exe", (0, 0, 1900, 1000))
    desktop.add(5, "Settings", "hd-player.exe", (0, 0, 1664, 964))      # larger, and in front
    desktop.add(2, BLUE, "hd-player.exe", (100, 40, 1634, 934), (101, 73, 1600, 900))
    desktop.front = 5
    B.set_window()
    assert p.LIMBUS_NAME == BLUE and p.WINDOW == (101, 73, 1600, 900)
    assert not desktop.moves and not desktop.said


@pytest.mark.parametrize("window, phone, wanted", [
    # Win + up stretches the picture, the button in the title bar doesn't.
    ((0, 0, 1920, 1032), (1, 33, 1886, 998), (0, 0, 1808, 1032)),
    ((0, 0, 1920, 1032), (57, 33, 1774, 998), None),
    (FULL_HD, (0, 0, 1920, 1079), None),
    ((1500, 900, 310, 189), (1501, 933, 276, 155), (606, 278, 1314, 754)),
    ((9, 104, 1634, 934), (10, 137, 1600, 900), (9, 98, 1634, 934)),    # under the taskbar
])
def test_the_place_a_run_needs(window, phone, wanted):
    assert G._place(phone, window, FULL_HD, WORK) == wanted


def test_on_a_small_display_the_window_gets_all_there_is():
    left, top, wide, high = G._place((1, 33, 1332, 686), (0, 0, 1366, 720), (0, 0, 1366, 768),
                                     (0, 0, 1366, 720))
    assert (left, top, high) == (0, 0, 720) and G.right_shape(wide - 34, high - 34)


def test_the_pc_window_is_advised_about_once_per_size_and_never_moved(desktop):
    for size in ((1920, 1000), (1920, 1000), (1600, 1000), (1600, 1000), (1280, 720)):
        desktop.add(1, PC, "limbuscompany.exe", (0, 0) + size)
        B.set_window()
    assert [text.split(" is not")[0] for text in desktop.said] == [
        "Game window (1920 x 1000)", "Game window (1600 x 1000)"]
    assert not desktop.moves and not desktop.keys


def test_a_stretched_picture_is_put_right_at_the_start(desktop):
    desktop.add(2, BLUE, "hd-player.exe", (0, 0, 1920, 1032), (1, 33, 1886, 998))
    desktop.zoomed, desktop.conf = True, CONF % (1, 1080, 1920)
    B.set_window()
    assert p.WINDOW[:3] == (1, 33, 1774) and not desktop.zoomed and not desktop.said
    desktop.moves.clear()
    B.set_window()
    assert not desktop.moves


def test_fullscreen_ends_before_a_run_would_end_it(desktop):
    desktop.add(2, BLUE, "hd-player.exe", FULL_HD, (0, 0, 1920, 1079))
    desktop.front, desktop.conf = 2, CONF % (1, 1080, 1920)
    B.set_window()
    assert desktop.keys == ["esc"] and p.WINDOW == (10, 73, 1600, 900)
    desktop.add(2, BLUE, "hd-player.exe", FULL_HD, (0, 0, 1920, 1079))
    desktop.keys, desktop.conf = [], CONF % (0, 1080, 1920)         # switched off there
    B.set_window()
    assert not desktop.keys and not desktop.said and p.WINDOW[2:] == (1918, 1079)
    desktop.conf, desktop.front = CONF % (1, 1080, 1920), 0         # the key would go elsewhere
    B.set_window()
    assert not desktop.keys


def test_a_phone_of_another_shape_is_said_once_and_left_alone(desktop):
    desktop.add(2, BLUE, "hd-player.exe", (0, 0, 1234, 934), (1, 33, 1200, 900))
    desktop.conf = CONF % (1, 1200, 1600)
    B.set_window()
    B.set_window()
    assert not desktop.moves and len(desktop.said) == 1 and "(1600 x 1200) is not 16:9" in desktop.said[0]


def test_without_bluestacks_settings_the_window_keeps_its_size(desktop):
    desktop.add(2, BLUE, "hd-player.exe", (0, 0, 1234, 934), (1, 33, 1200, 900))
    B.set_window()                              # the phone may well be 4:3
    assert not desktop.moves and "(1200 x 900) is not 16:9" in desktop.said[0]


def test_closing_the_game_answers_the_question_of_bluestacks(desktop, monkeypatch):
    done = []
    for name in ("hotkey", "moveTo", "click", "restore_mouse_settings"):
        monkeypatch.setattr(U.gui, name, lambda *args, name=name: done.append((name,) + args))
    monkeypatch.setattr(U.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(p, "APP", None)
    desktop.add(1, PC, "limbuscompany.exe", (0, 0, 1920, 1080))
    desktop.front = 1
    with pytest.raises(U.StopExecution):
        U.close_limbus()
    assert done == [("hotkey", "alt", "f4"), ("restore_mouse_settings",)]
    done.clear()
    desktop.title.pop(1)
    desktop.add(2, BLUE, "hd-player.exe", (606, 278, 1314, 754), (607, 311, 1280, 720))
    desktop.add(6, "Close " + BLUE, "hd-player.exe", (1088, 571, 350, 168))
    desktop.front = 6
    monkeypatch.setattr(U.background, "_user", types.SimpleNamespace(
        GetForegroundWindow=lambda: desktop.front, IsWindow=lambda _w: True))
    monkeypatch.setattr(U.background, "exit_spot", lambda asked: {6: (1372, 692)}[asked])
    with pytest.raises(U.StopExecution):
        U.close_limbus()
    assert done == [("hotkey", "alt", "f4"), ("moveTo", 1372, 692), ("click",),
                    ("restore_mouse_settings",)]


def test_closing_the_game_closes_mumuplayer_by_its_own_command(desktop, monkeypatch):
    """Its X asks first, too, and nobody answered."""
    done, told = [], []
    for name in ("hotkey", "restore_mouse_settings"):
        monkeypatch.setattr(U.gui, name, lambda *args, name=name: done.append((name,) + args))
    monkeypatch.setattr(U.gui, "getActiveWindowTitle", lambda: p.LIMBUS_NAME)
    monkeypatch.setattr(U.background, "_mumu", lambda window: ("home", "tool", window + 1))
    monkeypatch.setattr(U.background, "_tell", lambda *words: told.append(words))
    monkeypatch.setattr(p, "APP", None)
    desktop.add(2, MUMU, "mumunxdevice.exe", (0, 0, 1600, 940), (0, 40, 1600, 900))
    with pytest.raises(U.StopExecution):
        U.close_limbus()
    assert told == [("tool", "control", "-v", "3", "shutdown")] and done == [("restore_mouse_settings",)]


def test_bluestacks_settings_are_told_by_the_window_s_title(monkeypatch):
    monkeypatch.setattr(G, "_conf", lambda: CONF % (0, 1080, 1920))
    assert G.settings(BLUE) == {"esc": False, "size": (1920, 1080)}
    assert G.settings(SECOND) == G.settings("another") == {"esc": False}    # half a size is none
    monkeypatch.setattr(G, "_conf", str)
    assert G.settings(BLUE) == {"esc": True}


def test_the_settings_tell_whether_and_where_adb_listens(monkeypatch):
    conf = CONF % (0, 1080, 1920) + """bst.enable_adb_access="0"
bst.instance.Pie64.adb_port="5555"
bst.instance.Pie64.status.adb_port="5565"
bst.instance.Rvc64.adb_port="5585"
"""
    monkeypatch.setattr(G, "_conf", lambda: conf)
    assert G.settings(BLUE) == {"esc": False, "adb": False, "size": (1920, 1080), "port": 5565}
    assert G.settings(SECOND) == {"esc": False, "adb": False, "port": 5585}


def test_only_the_phone_version_can_be_played_in_the_background(desktop):
    desktop.add(1, PC, "limbuscompany.exe", (0, 0, 1920, 1080))
    assert G.phones() == []
    desktop.add(3, MUMU, "mumunxdevice.exe", (0, 0, 1634, 934), (0, 0, 1600, 900))
    desktop.add(2, BLUE, "hd-player.exe", (0, 0, 1634, 934), (0, 0, 1600, 900))
    assert G.phones() == [(MUMU, 3, 203), (BLUE, 2, 202)]


def test_in_the_background_the_window_may_stand_anywhere(desktop):
    desktop.conf = CONF % (1, 1080, 1920)
    desktop.add(2, BLUE, "hd-player.exe", (1500, 700, 1634, 934), (1501, 733, 1600, 900))
    assert G.fit(2, 202, hidden=True) is None and not desktop.moves
    assert G.fit(2, 202) is None and desktop.moves          # the mouse needs all of it in view
    desktop.moves.clear()
    desktop.area[2], desktop.area[202] = (0, 0, 1920, 1032), (1, 33, 1886, 998)
    assert G.fit(2, 202, hidden=True) is None and desktop.moves     # stretched by Windows
    assert not desktop.keys


def test_of_two_phones_the_one_in_front_is_played(desktop):
    desktop.add(2, BLUE, "hd-player.exe", (0, 0, 1634, 934), (0, 0, 1600, 900))
    desktop.add(3, SECOND, "hd-player.exe", (0, 0, 1314, 754), (0, 0, 1280, 720))
    desktop.front = 3
    B.set_window()
    assert p.LIMBUS_NAME == SECOND and p.WINDOW == (0, 0, 1280, 720)
    desktop.front = 0
    B.set_window()
    assert p.LIMBUS_NAME == BLUE


def test_a_window_without_a_title_is_never_taken_for_the_name(desktop):
    desktop.add(2, "", "hd-player.exe", (0, 0, 1634, 934), (0, 0, 1600, 900))
    B.set_window()
    assert p.LIMBUS_NAME == PC                  # "" would be found in every title


def test_without_a_game_the_start_still_says_so(desktop):
    p.LIMBUS_NAME = BLUE                        # from a run before
    with pytest.raises(ZeroDivisionError):
        B.set_window()
    assert p.LIMBUS_NAME == PC


def test_the_windows_of_this_pc_can_be_read(monkeypatch):
    monkeypatch.setattr(G, "_tops", READ)
    tops = G._tops()
    title, window, screen = G.find()
    assert title and window in (0, *tops) and bool(screen) == bool(window)
    assert set(tops) <= set(G._tops(True)) and all(window for _title, window, _part in G.phones())
    assert all(G.program(hwnd) == G.program(hwnd).lower() for hwnd in tops[:5])
    assert G.emulator(0) == ""


@pytest.mark.parametrize("program", ["mumunxdevice.exe", "mumuplayer.exe"])
def test_mumuplayer_is_found_too_and_its_window_left_alone(desktop, program):
    desktop.add(4, "MuMuPlayer", "mumunxmain.exe", (0, 0, 1200, 800))           # its launcher
    desktop.add(2, MUMU, program, (164, 46, 1600, 940), (164, 86, 1600, 900))
    desktop.parts[2].append(302)                            # a second part of 192 x 108
    desktop.area[302] = (630, 370, 192, 108)
    desktop.front, desktop.conf = 2, CONF % (1, 1080, 1920)
    B.set_window()
    assert p.LIMBUS_NAME == MUMU and p.WINDOW == (164, 86, 1600, 900) and G.emulator(2) == "MuMuPlayer"
    assert not desktop.moves and not desktop.keys and not desktop.said
    desktop.area[202] = (0, 40, 1600, 1000)
    B.set_window()
    B.set_window()
    assert len(desktop.said) == 1 and "(1600 x 1000) is not 16:9" in desktop.said[0] and not desktop.moves


def test_mumuplayer_is_known_minimised_and_to_the_background_hidden(desktop):
    desktop.add(3, MUMU, "mumunxdevice.exe", (0, 0, 1600, 940), (0, 40, 1600, 900))
    desktop.add(2, BLUE, "hd-player.exe", (0, 0, 1634, 934), (0, 0, 1600, 900))
    desktop.parts[3].append(303)                            # a wider part of it that isn't shown
    desktop.area[303] = (0, 0, 1920, 1080)
    desktop.unseen = {303}
    assert G.find() == (MUMU, 3, 203)
    desktop.unseen = {203}                                  # minimised
    del desktop.parts[3][-1]
    assert G.find() == (MUMU, 3, 203) and G.phones() == [(MUMU, 3, 203), (BLUE, 2, 202)]
    desktop.unseen = {3, 103, 203}                          # hidden by its own hotkey
    assert G.find() == (BLUE, 2, 202) and G.phones() == [(BLUE, 2, 202), (MUMU, 3, 203)]
    desktop.unseen |= {2, 102, 202}                         # BlueStacks has no picture then
    assert G.find() == (PC, 0, 0) and G.phones() == [(MUMU, 3, 203)]


def test_of_two_emulators_the_one_in_front_is_played(desktop):
    desktop.add(2, BLUE, "hd-player.exe", (0, 0, 1634, 934), (1, 33, 1600, 900))
    desktop.add(3, MUMU, "mumunxdevice.exe", (100, 40, 1280, 760), (100, 80, 1280, 720))
    for front, title in ((3, MUMU), (2, BLUE)):
        desktop.front = front
        B.set_window()
        assert p.LIMBUS_NAME == title
