# SPDX-License-Identifier: GPL-3.0-or-later
"""What the debug tool can put right by itself.

Each function changes the one thing its finding in doctor.py is about, and
returns nothing, or a sentence when Windows would not let it. Whether it
worked is seen by looking again."""
import ctypes
import ctypes.wintypes as w
import logging
import os
import subprocess
import time

from . import doctor
from .doctor import _Head, _Id, _kernel, _user

_user.LoadKeyboardLayoutW.restype = ctypes.c_void_p
_user.PostMessageW.argtypes = (w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_void_p)

# The Windows settings page for what has to be done by hand after all.
SIZES = ((1920, 1080), (1280, 720))


def _open(target: str) -> None:
    """Open it as the user would, also when WorkerBee runs as administrator."""
    subprocess.Popen(["explorer.exe", target])


def start_game(_facts):
    _open("steam://rungameid/%d" % doctor.GAME_ID)


def start_ghub(facts):
    _open(facts["bridge"]["exe_path"])


def to_front(hwnd) -> bool:
    """That window in front, also when Windows would rather make its taskbar
    button blink."""
    if _user.IsIconic(w.HWND(hwnd)):
        _user.ShowWindow(w.HWND(hwnd), 9)
    mine = _kernel.GetCurrentThreadId()
    other = _user.GetWindowThreadProcessId(_user.GetForegroundWindow(), None)
    joined = other != mine and _user.AttachThreadInput(mine, other, True)
    _user.BringWindowToTop(w.HWND(hwnd))
    _user.SetForegroundWindow(w.HWND(hwnd))
    if joined:
        _user.AttachThreadInput(mine, other, False)
    return _user.GetForegroundWindow() == hwnd


def show_game(facts):
    to_front(facts["game"]["hwnd"])
    time.sleep(0.5)


def filter_settings(_facts):
    os.startfile("ms-settings:easeofaccess-colorfilter")


# --- the picture --------------------------------------------------------------

class _State(ctypes.Structure):
    _fields_ = [("head", _Head), ("value", ctypes.c_uint32)]


def hdr_off(facts):
    """HDR off on the game's display, on every one when the game is closed."""
    here = (facts.get("host") or {}).get("name")
    for row in doctor.colour_states():
        if row["hdr"] and (not here or row["name"] == here):
            state = _State()
            state.head = _Head(16 if row["new"] else 10, ctypes.sizeof(state),
                               _Id(*row["adapter"]), row["target"])
            _user.DisplayConfigSetDeviceInfo(ctypes.byref(state))
    time.sleep(2.5)                         # the display goes dark for a moment


def _frame_of(hwnd) -> tuple:
    """What the window's title bar and edges add to its inside."""
    rect = w.RECT()
    _user.GetWindowRect(w.HWND(hwnd), ctypes.byref(rect))
    _x, _y, wide, high = doctor.client_rect(hwnd)
    return rect.right - rect.left - wide, rect.bottom - rect.top - high


def plan_size(facts):
    """How the game gets a size a run can use: ("window", size) where the
    game is in a window that can take one, ("display", size) where it fills a
    display that is not 16:9 but could be, else None."""
    game, host = facts["game"], facts.get("host")
    if not game.get("window") or not host:
        return None
    if game.get("framed"):
        extra = _frame_of(game["hwnd"])
        work = host.get("work") or (host["left"], host["top"], host["width"], host["height"])
        size = next((s for s in SIZES if s[0] + extra[0] <= work[2] and s[1] + extra[1] <= work[3]),
                    None)
        return size and ("window", size)
    if abs(host["width"] * 9 - host["height"] * 16) <= 16:
        return None
    size = next((s for s in SIZES if s in display_sizes(host["name"])), None)
    return size and ("display", size)


def resize_game(facts, size):
    """The game's window at that size, in the middle of its display."""
    hwnd, extra = facts["game"]["hwnd"], _frame_of(facts["game"]["hwnd"])
    host = facts["host"]
    left, top, wide, high = host.get("work") or (
        host["left"], host["top"], host["width"], host["height"])
    outer = size[0] + extra[0], size[1] + extra[1]
    _user.SetWindowPos(w.HWND(hwnd), None, left + (wide - outer[0]) // 2,
                       top + (high - outer[1]) // 2, *outer, 0x0004 | 0x0010)
    time.sleep(0.6)


def move_game(facts):
    """All of the game's window onto its display."""
    hwnd, host = facts["game"]["hwnd"], facts["host"]
    extra, (_x, _y, wide, high) = _frame_of(hwnd), facts["game"]["window"]
    left, top, room, tall = host.get("work") or (
        host["left"], host["top"], host["width"], host["height"])
    if wide + extra[0] > room or high + extra[1] > tall:
        plan = plan_size(facts)
        if not plan or plan[0] != "window":
            return "The window is bigger than the display. Pick a smaller size in the game."
        resize_game(facts, plan[1])
        return None
    _user.SetWindowPos(w.HWND(hwnd), None, left + (room - wide - extra[0]) // 2,
                       top + (tall - high - extra[1]) // 2, 0, 0, 0x0001 | 0x0004 | 0x0010)
    time.sleep(0.4)
    return None


class _Mode(ctypes.Structure):
    _fields_ = [("device", ctypes.c_wchar * 32), ("spec", w.WORD), ("driver", w.WORD),
                ("size", w.WORD), ("extra", w.WORD), ("fields", w.DWORD),
                ("place", ctypes.c_byte * 16), ("old", ctypes.c_short * 5),
                ("form", ctypes.c_wchar * 32), ("pixels", w.WORD), ("bits", w.DWORD),
                ("width", w.DWORD), ("height", w.DWORD), ("flags", w.DWORD), ("rate", w.DWORD),
                ("rest", w.DWORD * 8)]


def _modes(name: str) -> list:
    out, i = [], 0
    while True:
        mode = _Mode()
        mode.size = ctypes.sizeof(mode)
        if not _user.EnumDisplaySettingsW(name, i, ctypes.byref(mode)):
            return out
        out.append(mode)
        i += 1


def display_sizes(name: str) -> set:
    """The sizes the display offers."""
    return {(mode.width, mode.height) for mode in _modes(name)}


def set_display(name: str, size, keep: bool = False) -> bool:
    """That size on the display. Until it is kept, Windows forgets it with
    `old_display`, and with the next start of the PC."""
    now = _Mode()
    now.size = ctypes.sizeof(now)
    _user.EnumDisplaySettingsW(name, -1, ctypes.byref(now))
    fits = [mode for mode in _modes(name) if (mode.width, mode.height) == tuple(size)
            and mode.bits == now.bits]
    if not fits:
        return False
    best = min(fits, key=lambda mode: abs(int(mode.rate) - int(now.rate)))
    best.fields = 0x00080000 | 0x00100000 | 0x00400000      # width, height, rate
    done = _user.ChangeDisplaySettingsExW(name, ctypes.byref(best), None, int(keep), None)
    logging.info("Debug tool: %s set to %d x %d: %s", name, *size, done)
    return done == 0


def old_display(name: str) -> None:
    _user.ChangeDisplaySettingsExW(name, None, None, 0, None)


# --- mouse and keyboard ---------------------------------------------------------

def mouse_buttons(_facts):
    _user.SystemParametersInfoW(0x21, 0, None, 3)


def filter_keys(_facts):
    keys = doctor.filter_keys()
    if keys is not None:
        keys.flags &= ~1
        _user.SystemParametersInfoW(0x33, keys.size, ctypes.byref(keys), 3)


def english_keys(facts):
    """An English keyboard for the game's window; the other windows keep theirs."""
    layout = _user.LoadKeyboardLayoutW("00000409", 0x80)
    _user.PostMessageW(facts["game"]["hwnd"], 0x50, 0, layout)
    time.sleep(0.4)


# --- the game's files --------------------------------------------------------------

def language_off(facts):
    """The game's custom language switched off: its settings file gets another
    name, and the language stays where it is."""
    file = facts["custom"]["file"]
    try:
        os.replace(file, file + ".off")
        os.utime(file + ".off")
    except OSError as exc:
        logging.warning("Debug tool: %s: %s", file, exc)
        return "Windows didn't allow changing that file. Start WorkerBee as administrator and try again."
    return None


# --- what each finding offers --------------------------------------------------------

# finding.fix -> (its button, what it calls, what to say once it's done).
# Those without a call are the window's own.
FIXES = {
    "start_game": ("Start the game", start_game,
                   "The game is starting. Once its main menu is there, press Check again."),
    "show_game": ("Bring it back", show_game, "The game is back on the screen."),
    "start_ghub": ("Start G HUB", start_ghub,
                   "G HUB is starting. Give it a few seconds, then press Check again."),
    "as_admin": ("Restart as administrator", None, ""),
    "language_off": ("Switch it off", language_off, "The custom language is off."),
    "hdr_off": ("Turn HDR off", hdr_off, "HDR is off now."),
    "filter_settings": ("Open that setting", filter_settings,
                        "Turn the filter off there, then press Check again."),
    "move_game": ("Move it back", move_game, "All of the game is on the screen now."),
    "resolution": ("Fix the size", None, "The game has a good size now."),
    "dxgi_on": ("Turn it on", None, "Capture through DXGI is on now."),
    "mouse_buttons": ("Swap them back", mouse_buttons, "The mouse buttons are back to normal."),
    "filter_keys": ("Turn them off", filter_keys, "Filter keys are off now."),
    "english_keys": ("Use an English keyboard", english_keys,
                     "The game has an English keyboard now."),
    "update": ("Update now", None, ""),
}
# "Start fixing" leaves these out: they lead somewhere else.
BY_HAND = {"as_admin", "filter_settings", "update"}
# What these start takes a while, so there is no look right after.
SLOW = {"start_game", "start_ghub", "filter_settings"}
