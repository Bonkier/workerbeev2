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

from . import doctor, game_window
from .doctor import _Head, _Id, _kernel, _user

_user.LoadKeyboardLayoutW.restype = ctypes.c_void_p
_user.PostMessageW.argtypes = (w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_void_p)
_user.SetWindowLongPtrW.restype = ctypes.c_ssize_t
_user.SetWindowLongPtrW.argtypes = (w.HWND, ctypes.c_int, ctypes.c_ssize_t)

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


def _room(host) -> tuple:
    """The part of a display that no taskbar covers."""
    return host.get("work") or (host["left"], host["top"], host["width"], host["height"])


def plan_size(facts):
    """How the game gets a size a run can use: ("window", size) where that
    fits with its title bar, ("bare", size) where it only fits without one,
    else None. An emulator keeps its window's size itself."""
    game, host = facts["game"], facts.get("host")
    if not game.get("window") or not host or game.get("phone"):
        return None
    extra = _frame_of(game["hwnd"]) if game.get("framed") else None
    _left, _top, wide, high = _room(host)
    for size in SIZES:
        if extra and size[0] + extra[0] <= wide and size[1] + extra[1] <= high:
            return "window", size
        if size[0] <= host["width"] and size[1] <= host["height"]:
            return "bare", size
    return None


def fix_size(facts):
    kind, size = facts["plan"]
    return (bare_game if kind == "bare" else resize_game)(facts, size)


def resize_game(facts, size):
    """The game's window at that size, in the middle of its display."""
    hwnd, extra = facts["game"]["hwnd"], _frame_of(facts["game"]["hwnd"])
    left, top, wide, high = _room(facts["host"])
    outer = size[0] + extra[0], size[1] + extra[1]
    _user.SetWindowPos(w.HWND(hwnd), None, left + (wide - outer[0]) // 2,
                       top + (high - outer[1]) // 2, *outer, 0x0004 | 0x0010)
    time.sleep(0.6)


def bare_game(facts, size):
    """The game at exactly that size, without title bar and edges. In full
    screen it takes its display back at once, so it has to leave that first."""
    hwnd, host = facts["game"]["hwnd"], facts["host"]
    left, top, wide, high = _room(host)
    if wide < size[0] or high < size[1]:                # over the taskbar
        left, top, wide = host["left"], host["top"], host["width"]
    want = (left + (wide - size[0]) // 2, top, *size)

    def done() -> bool:
        style = _user.GetWindowLongPtrW(w.HWND(hwnd), -16)
        _user.SetWindowLongPtrW(w.HWND(hwnd), -16, style & ~0xCF0000 | 0x80000000)
        _user.SetWindowPos(w.HWND(hwnd), None, *want, 0x0004 | 0x0010 | 0x0020)
        time.sleep(0.8)
        return doctor.client_rect(hwnd) == want

    if done():
        return None
    for message, more in ((0x104, 0x201C0001), (0x105, 0xE01C0001 - 2 ** 32)):  # Alt + Enter
        _user.PostMessageW(hwnd, message, 13, more)
    for _ in range(30):
        if _user.GetWindowLongPtrW(w.HWND(hwnd), -16) & 0xC00000 == 0xC00000:
            break
        time.sleep(0.1)
    time.sleep(0.5)
    return None if done() else "The game didn't take the new size."


def fit_phone():
    """The emulator's window the way a run would have it."""
    title, window, screen = game_window.find()
    if title != game_window.PC_GAME:
        game_window.fit(window, screen)


def move_game(facts):
    """All of the game's window onto its display."""
    hwnd = facts["game"]["hwnd"]
    extra, (_x, _y, wide, high) = _frame_of(hwnd), facts["game"]["window"]
    left, top, room, tall = _room(facts["host"])
    if wide + extra[0] > room or high + extra[1] > tall:
        plan = plan_size(facts)
        if not plan:
            return "The window is bigger than the display. Pick a smaller size in the game."
        return fix_size({**facts, "plan": plan})
    _user.SetWindowPos(w.HWND(hwnd), None, left + (room - wide - extra[0]) // 2,
                       top + (tall - high - extra[1]) // 2, 0, 0, 0x0001 | 0x0004 | 0x0010)
    time.sleep(0.4)
    return None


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
    "resolution": ("Fix the size", fix_size,
                   "The game has a good size now. After a restart of the game, it may need this again."),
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
