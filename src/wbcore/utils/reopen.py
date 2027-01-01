# SPDX-License-Identifier: GPL-3.0-or-later
"""Auto open LC: a server error that Retry doesn't get past ends in Limbus
being closed and opened again, up to its lobby. The run goes on from there.

Only for the PC game, and only with WorkerBee open as administrator."""
import ctypes
import ctypes.wintypes as w
import logging
import socket
import time

from . import background, doctor, game_window, params as p, repairs
from . import os_windows_backend as gui
from .paths import REG
from .utils import (Interrupted, StopExecution, now, now_click, pause, screenshot,
                    wait_while_condition, win_click, win_moveTo)

PATIENCE = 30 * 60              # all tries together
PAUSES = (0, 30, 60, 120, 300)  # before each of them, the last one for all after it
AFTER = 180                     # a game that's gone this soon after the error went because of it
LOGIN = 300                     # from the window to the lobby
EXE = "limbuscompany.exe"
START = (960, 832)              # "Touch to start"
RETRY = (1100, 700)
_LIT = 190                      # the title's words read 235, under a window or while it fades in less

_user = ctypes.WinDLL("user32")
_kernel = ctypes.WinDLL("kernel32")
_user.PostMessageW.argtypes = (w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_void_p)
_kernel.OpenProcess.restype = w.HANDLE
_kernel.TerminateProcess.argtypes = (w.HANDLE, w.UINT)
_kernel.CloseHandle.argtypes = (w.HANDLE,)

_busy = False
_tried = 0.0                    # when Retry was last given up


def set_up(wanted: bool, online: bool) -> None:
    """For the run about to start: the switch, and Reconnect only when online."""
    p.AUTO_OPEN, p.WAIT_ONLINE = bool(wanted) and doctor.is_admin(), bool(online)
    global _tried
    p.SERVER_ERROR, p.AUTO_OPEN_OVER, _tried = 0.0, False, 0.0
    if wanted and not p.AUTO_OPEN:
        logging.info("Auto open LC needs WorkerBee open as administrator: off for this run.")


def on() -> bool:
    return (p.AUTO_OPEN and not p.AUTO_OPEN_OVER and not _busy
            and p.LIMBUS_NAME == game_window.PC_GAME and not background.on())


def lost() -> bool:
    """The game went away after a server error, or is back on its title."""
    if not on():
        return False
    if not game_window.pc_game():
        return time.time() - p.SERVER_ERROR < AFTER
    return at_title()


def at_title() -> bool:
    return bool(now.button("titleCaches"))


def _lit() -> bool:
    x, y, wide, high = REG["titleCaches"]
    words = screenshot(region=(x + 14, y + 14, wide - 28, high - 28))
    return float(words.max()) > _LIT


def retry() -> bool:
    """Press Retry on the game's error window, three times at most. True when
    the game got through. Without a connection the window goes for a moment
    and comes back."""
    global _tried
    for i in range(3):
        logging.info("Server error: pressing Retry (%d/3).", i + 1)
        p.SERVER_ERROR = time.time()
        _rest(6 if i else 2)
        win_click(*RETRY)
        _rest(1)
        if not _until(lambda: now.button("ServerError") or lost(), 10):
            _until(lambda: not now.button("connecting"), 30)
            if not now.button("ServerError") and not lost():
                logging.info("Server error: the connection is back.")
                return True
        p.SERVER_ERROR = time.time()
        if lost():
            break
    _tried = time.time()
    return False


def get_past() -> None:
    """For a step that asked the server for something: it goes on when Retry
    helps, and ends here when it doesn't."""
    if now.button("ServerError") and not retry():
        raise Interrupted("The connection broke")


def server_error() -> bool:
    """Retry on the game's error window, and when that doesn't help, Close.
    True when the run can go on: with the switch on that's also after opening
    the game again."""
    if time.time() - _tried > 20 and retry():
        return True
    if lost():
        return bring_back()
    p.SERVER_ERROR = time.time()
    if not now_click.button("ServerError"):
        return True
    logging.error("Server error happened")
    if on():
        return bring_back()
    doctor.raise_once("server", dump=False)
    return False


def bring_back() -> bool:
    """The game opened again and logged in, over and over for half an hour.
    False when it can't be done; the user is told then."""
    global _busy
    _busy, began, tries = True, time.time(), 0
    logging.warning("Auto open LC: the server error ended the game, opening it again.")
    try:
        _until(lambda: not game_window.pc_game() or _ready() and at_title(), 10)
        while time.time() - began < PATIENCE:
            _rest(PAUSES[min(tries, len(PAUSES) - 1)])
            tries += 1
            if p.WAIT_ONLINE and not _online():
                logging.info("Auto open LC: waiting for the internet.")
                if not _until(_online, PATIENCE - (time.time() - began), 10):
                    break
            if not (_ready() and at_title()):
                _close()
                logging.info("Auto open LC: starting Limbus (try %d).", tries)
                repairs.start_game(None)
                if not _until(game_window.pc_game, 180, 1):
                    logging.warning("Auto open LC: no window of Limbus came up.")
                    continue
            if _log_in():
                logging.info("Auto open LC: back in the lobby after %d s.", time.time() - began)
                p.SERVER_ERROR = 0.0
                return True
    finally:
        _busy = False
    logging.error("Auto open LC: no way back into the game after %d tries.", tries)
    p.AUTO_OPEN_OVER = True
    doctor.raise_once("server", dump=False)
    return False


def _stop() -> bool:
    return p.stop_event is not None and p.stop_event.is_set()


def _rest(seconds: float) -> None:
    wait_while_condition(lambda: True, timer=seconds)


def _until(there, timer: float, every: float = 0.5) -> bool:
    """Wait for it, looking every so often; False when it didn't come."""
    end = time.time() + timer
    while not there():
        if time.time() > end:
            return False
        _rest(every)
    return True


def _online() -> bool:
    try:
        socket.create_connection(("store.steampowered.com", 443), 5).close()
        return True
    except OSError:
        return False


def _ready() -> bool:
    """The game's window measured, without the notice about its size: while
    the game starts it isn't the final one."""
    hwnd = game_window.pc_game()
    if not hwnd:
        return False
    gui._advised_window_size = tuple(game_window.client_rect(hwnd)[2:])
    try:
        gui.set_window()
    except (ZeroDivisionError, gui.WindowError):
        return False
    return True


def _running() -> list:
    return [pid for pid, exe in doctor._processes() if exe.lower() == EXE]


def _close() -> None:
    """Steam doesn't start a game that is still there, with a window or without."""
    hwnd = game_window.pc_game()
    if hwnd:
        _user.PostMessageW(hwnd, 0x10, 0, None)         # WM_CLOSE
    if _until(lambda: not _running(), 12):
        return
    for pid in _running():
        logging.warning("Auto open LC: Limbus doesn't close by itself, ending it.")
        handle = _kernel.OpenProcess(1, False, pid)
        if handle:
            _kernel.TerminateProcess(handle, 1)
            _kernel.CloseHandle(handle)
    _until(lambda: not _running(), 10)
    _rest(3)


def _log_in() -> bool:
    """From the game's window to its lobby. Nothing but the title and Retry is
    clicked: a download or new terms are the user's to answer."""
    left, retries, clicked, raised, pulls = LOGIN, 0, 0.0, 0.0, 0
    while left > 0:
        _rest(1)
        left -= 1
        hwnd = game_window.pc_game()
        if not hwnd:
            logging.warning("Auto open LC: Limbus closed again.")
            return False
        if not _ready():
            continue
        if p.LIMBUS_NAME not in (win := gui.getActiveWindowTitle()):
            if pulls == 4:          # somebody is at the PC
                pause(win)
                pulls = 0
            elif time.time() - raised > 10:
                raised, pulls = time.time(), pulls + 1
                repairs.to_front(hwnd)
            continue
        try:
            if now.button("ServerError"):
                retries += 1
                if retries > 5:
                    return False
                _rest(5)
                win_click(*RETRY)
            elif at_title():
                if _lit() and time.time() - clicked > 8:
                    clicked = time.time()
                    win_click(*START)
                    win_moveTo(960, 1000)
            elif now.button("Drive"):
                _rest(2)
                return True
        except gui.PauseException:
            if _stop():
                raise StopExecution
    logging.warning("Auto open LC: the lobby didn't come up.")
    return False
